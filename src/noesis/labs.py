"""Narrow local lab runner. Never execute archive Dockerfiles or Compose.

Only reviewed recipes or service-generated profiles can run, using local image
digests. Rootless Docker is preferred; rootful execution requires consent.
Agents cannot write recipes, add mounts, change privileges, publish externally,
choose commands, pull images, or control unrelated labs.
"""

import asyncio
import json
import logging
import os
import re
import secrets
from pathlib import Path
from urllib.parse import urlparse

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from typing import Literal

from .memory import MemoryConflict

logger = logging.getLogger(__name__)


async def is_loopback_port_down(
    lab_url: str | None,
    *,
    retries: int = 8,
    delay: float = 0.05,
) -> bool:
    """Verify via TCP connect that a previously active 127.0.0.1 lab port is closed."""
    if not lab_url:
        return True
    try:
        parsed = urlparse(lab_url)
    except ValueError:
        return True
    if parsed.scheme != "http" or parsed.hostname != "127.0.0.1" or not parsed.port:
        return True
    port = parsed.port
    for attempt in range(max(1, retries)):
        try:
            _, writer = await asyncio.wait_for(
                asyncio.open_connection("127.0.0.1", port),
                timeout=0.25,
            )
        except OSError:
            return True
        except asyncio.TimeoutError:
            # Timed out accepting; treat as still bound unless a retry refuses.
            pass
        else:
            writer.close()
            try:
                await writer.wait_closed()
            except OSError:
                pass
        if attempt + 1 < retries:
            await asyncio.sleep(delay)
    return False


class LoopbackForwarder:
    """Small in-process relay: host loopback -> isolated container IP/port."""

    def __init__(self, target_host, target_port):
        self.target = (target_host, target_port)
        self.server = None
        self.clients = set()

    async def start(self):
        self.server = await asyncio.start_server(self._client, "127.0.0.1", 0)
        port = self.server.sockets[0].getsockname()[1]
        return f"http://127.0.0.1:{port}"

    async def _client(self, reader, writer):
        if len(self.clients) >= 128:
            writer.close()
            return
        task = asyncio.current_task()
        self.clients.add(task)
        remote_writer = None
        pipes = []
        try:
            remote_reader, remote_writer = await asyncio.wait_for(
                asyncio.open_connection(*self.target), timeout=5,
            )
            async def pipe(source, sink):
                try:
                    while data := await asyncio.wait_for(source.read(65536), timeout=120):
                        sink.write(data)
                        await sink.drain()
                finally:
                    sink.close()
            pipes = [asyncio.create_task(pipe(reader, remote_writer)),
                     asyncio.create_task(pipe(remote_reader, writer))]
            await asyncio.gather(*pipes)
        except (OSError, asyncio.TimeoutError):
            pass
        finally:
            for pipe_task in pipes:
                pipe_task.cancel()
            await asyncio.gather(*pipes, return_exceptions=True)
            writer.close()
            if remote_writer:
                remote_writer.close()
            self.clients.discard(task)

    async def close(self):
        server, self.server = self.server, None
        if server:
            server.close()
        clients = list(self.clients)
        for task in clients:
            task.cancel()
        await asyncio.gather(*clients, return_exceptions=True)
        if server:
            await server.wait_closed()


class LabRecipe(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    source_revision: str = Field(pattern=r"^[a-f0-9]{40}$")
    source_path: str
    image: str = Field(min_length=1, max_length=300)
    port: int = Field(ge=1, le=65535, strict=True)
    user: str = Field(pattern=r"^[1-9][0-9]{3,5}:[1-9][0-9]{3,5}$")
    flag_environment: str = Field(pattern=r"^[A-Z][A-Z0-9_]{0,40}$")
    flag_contract: Literal["reads_generated_flag_environment"]
    runtime_reviewed: bool
    licensing_reviewed: bool
    review_notes: str = Field(min_length=20, max_length=2000)
    source: Literal["reviewed_recipe", "auto_profile", "ai_planned"] = "reviewed_recipe"
    command: list[str] | None = Field(default=None, max_length=20)
    extra_env: dict[str, str] = Field(default_factory=dict)
    flag_file: str | None = Field(default=None, max_length=200)
    read_only: bool = True
    memory_mb: int = Field(default=256, ge=128, le=2048, strict=True)
    pids_limit: int = Field(default=128, ge=32, le=1024, strict=True)

    @field_validator("image")
    @classmethod
    def image_identity(cls, value):
        if re.fullmatch(r"sha256:[a-f0-9]{64}", value):
            return value
        if re.fullmatch(r"[a-z0-9][a-z0-9.:/_-]*@sha256:[a-f0-9]{64}", value):
            return value
        raise ValueError("Images must be pinned local IDs or repository digests.")

    @field_validator("runtime_reviewed", "licensing_reviewed", mode="before")
    @classmethod
    def reviewed(cls, value):
        if not isinstance(value, bool):
            raise ValueError("Review flags must be booleans.")
        return value

    @field_validator("command")
    @classmethod
    def fixed_command(cls, value):
        if value is not None and any(not item or len(item) > 200 or any(ord(c) < 32 for c in item)
                                     for item in value):
            raise ValueError("Command entries must be bounded printable strings.")
        return value

    @model_validator(mode="after")
    def review_required_for_recipe(self):
        if self.source == "reviewed_recipe":
            if not (self.runtime_reviewed and self.licensing_reviewed):
                raise ValueError("Explicit operator review is required for a reusable recipe.")
            if self.port < 1024:
                raise ValueError("Reviewed recipes must use an unprivileged container port.")
        return self


class BundleRecipe(BaseModel):
    """A closed, application-owned topology, never an arbitrary Compose plan."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    adapter_id: Literal["lactf-2025-cache-it-v1"]
    web: LabRecipe
    db_image: str
    redis_image: str

    @field_validator("db_image", "redis_image")
    @classmethod
    def pinned_dependency(cls, value):
        return LabRecipe.image_identity(value)

    @model_validator(mode="after")
    def reviewed_topology(self):
        from .lab_adapters import CACHE_PATH, CACHE_REVISION
        if ((self.web.source_path, self.web.source_revision) != (CACHE_PATH, CACHE_REVISION)
                or self.web.port != 5000 or self.web.user != "10000:10000"
                or self.web.command is not None or not self.web.read_only
                or self.web.flag_environment != "FLAG"):
            raise ValueError("The web service does not match the closed adapter topology.")
        return self

    @property
    def source(self):
        return self.adapter_id


class DynamicServiceRecipe(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    name: str = Field(pattern=r"^[a-z][a-z0-9-]{0,24}$")
    runtime: Literal["python", "node", "php", "nginx", "static", "redis", "mariadb", "postgres"]
    image: str = Field(min_length=1, max_length=300)
    port: int | None = Field(default=None, ge=1, le=65535, strict=True)
    public: bool = False
    command: list[str] | None = Field(default=None, max_length=20)
    env: dict[str, str] = Field(default_factory=dict)
    flag_env: str = Field(default="FLAG", pattern=r"^[A-Z][A-Z0-9_]{0,40}$")
    flag_file: str | None = Field(default=None, max_length=200)
    receives_flag: bool = True
    memory_mb: int = Field(default=384, ge=128, le=2048, strict=True)
    pids_limit: int = Field(default=128, ge=32, le=1024, strict=True)
    read_only: bool = False

    @field_validator("image")
    @classmethod
    def service_image_identity(cls, value):
        return LabRecipe.image_identity(value)


class DynamicBundleRecipe(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    source_revision: str = Field(pattern=r"^[a-f0-9]{40}$")
    source_path: str
    summary: str = Field(min_length=1, max_length=600)
    services: list[DynamicServiceRecipe] = Field(min_length=1, max_length=4)
    source: Literal["ai_planned"] = "ai_planned"

    @model_validator(mode="after")
    def validate_dynamic_topology(self):
        names = [s.name for s in self.services]
        if len(set(names)) != len(names):
            raise ValueError("Service names must be unique.")
        public_svcs = [s for s in self.services if s.public]
        if len(public_svcs) != 1 or public_svcs[0].port is None:
            raise ValueError("Exactly one public service with a listening port is required.")
        return self


class LocalLabs:
    def __init__(self, recipes: Path, allow_rootful: bool = True):
        self.recipes = recipes
        self.rootless_socket = Path(f"/run/user/{os.getuid()}/docker.sock")
        self.rootful_socket = Path("/var/run/docker.sock")
        self.allow_rootful = allow_rootful
        self.socket = self.rootless_socket if self.rootless_socket.is_socket() else self.rootful_socket
        self.forwards = {}

    @property
    def runtime_mode(self):
        if self.rootless_socket.is_socket():
            return "rootless"
        return "rootful_hardened" if self.allow_rootful else "unavailable"

    def can_contact_docker(self) -> bool:
        if not self.socket.is_socket():
            return False
        if self.socket == self.rootful_socket and not self.allow_rootful:
            return False
        return True

    def recipe(self, source):
        key = source["source_identity_hash"]
        if not re.fullmatch(r"[a-f0-9]{64}", key):
            raise MemoryConflict("Invalid source identity.")
        path = self.recipes / (key + ".json")
        if not path.is_file() or path.is_symlink():
            raise MemoryConflict("This archive challenge needs an auto-build profile or a reviewed local launch recipe.")
        try:
            if path.stat().st_size > 16384:
                raise ValueError("Recipe too large.")
            recipe = LabRecipe.model_validate_json(path.read_text("utf-8"))
        except (ValueError, OSError):
            raise MemoryConflict("The local launch recipe is invalid.") from None
        if recipe.source != "reviewed_recipe":
            raise MemoryConflict("Only a reviewed operator recipe can be loaded from disk.")
        if (recipe.source_revision, recipe.source_path) != (source["revision"], source["path"]):
            raise MemoryConflict("The recipe does not match this pinned challenge.")
        return recipe

    @staticmethod
    def names(live_id):
        if not re.fullmatch(r"live_[a-f0-9]{32}", live_id):
            raise MemoryConflict("Invalid lab identity.")
        suffix = live_id.removeprefix("live_")
        return "noesis-ctf-" + suffix, "noesis-net-" + suffix

    async def _docker(self, *args, timeout=20, quiet_failure=False):
        if not self.socket.is_socket():
            raise MemoryConflict("A local Docker runtime is required for challenge preparation.")
        if self.socket == self.rootful_socket and not self.allow_rootful:
            raise MemoryConflict("Rootful Docker is disabled for archive labs; configure rootless Docker.")
        process = await asyncio.create_subprocess_exec(
            "docker", "--host", "unix://" + str(self.socket), *args,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
        )
        async def bounded_read(stream, limit):
            chunks = bytearray()
            while chunk := await stream.read(65536):
                chunks.extend(chunk)
                if len(chunks) > limit:
                    raise MemoryConflict("Managed lab output exceeded its safety limit.")
            return bytes(chunks)
        try:
            async def collect():
                reads = [asyncio.create_task(bounded_read(process.stdout, 262144)),
                         asyncio.create_task(bounded_read(process.stderr, 262144))]
                try:
                    output, _ = await asyncio.gather(*reads)
                    await process.wait()
                    return output
                finally:
                    for read in reads:
                        read.cancel()
                    await asyncio.gather(*reads, return_exceptions=True)
            output = await asyncio.wait_for(collect(), timeout=timeout)
        except BaseException:
            if process.returncode is None:
                process.kill()
            await process.communicate()
            raise
        if process.returncode:
            # Docker output may include source text or environment secrets.
            if not quiet_failure:
                logger.warning("Docker %s failed (%s)", args[0] if args else "command", process.returncode)
            raise MemoryConflict("Managed lab operation failed. No unrestricted Docker operation was attempted.")
        return output.decode()

    async def check(self):
        if self.socket == self.rootful_socket and not self.allow_rootful:
            raise MemoryConflict("Rootful Docker is disabled for archive labs; configure rootless Docker.")
        options = json.loads(await self._docker("info", "--format", "{{json .SecurityOptions}}"))
        if not any("seccomp" in option for option in options):
            raise MemoryConflict("The lab runtime must enforce seccomp.")
        if self.socket == self.rootless_socket and not any("rootless" in option for option in options):
            raise MemoryConflict("The rootless lab runtime could not be verified.")
        return self.runtime_mode

    async def build_image(self, live_id, dockerfile, context, *, network, service="web"):
        """Build a service-generated Dockerfile only; no repository build file."""
        await self.check()
        if network not in {"none", "default"}:
            raise MemoryConflict("Unsupported build network policy.")
        self.names(live_id)
        if not re.fullmatch(r"[a-z][a-z0-9-]{0,24}", service):
            raise MemoryConflict("Unsupported service name.")
        tag = f"noesis-auto-{live_id.removeprefix('live_')}:{'candidate' if service == 'web' else service}"
        await self._docker(
            "build", "--quiet", f"--network={network}", "--label", f"noesis.live={live_id}",
            "--file", str(dockerfile), "--tag", tag, str(context), timeout=420,
        )
        image = (await self._docker("image", "inspect", "--format", "{{.Id}}", tag)).strip()
        if not re.fullmatch(r"sha256:[a-f0-9]{64}", image):
            raise MemoryConflict("The generated image identity could not be verified.")
        return image

    async def _start_forwarder(self, live_id, target_host, target_port):
        await self.stop_forwarder(live_id)
        forwarder = LoopbackForwarder(target_host, target_port)
        self.forwards[live_id] = forwarder
        return await forwarder.start()

    async def stop_forwarder(self, live_id):
        forwarder = self.forwards.pop(live_id, None)
        if forwarder:
            await forwarder.close()

    async def launch(self, live_id, recipe, flag, *, on_progress=None):
        if isinstance(recipe, BundleRecipe):
            return await self._launch_bundle(live_id, recipe, flag, on_progress=on_progress)
        if isinstance(recipe, DynamicBundleRecipe):
            return await self._launch_dynamic_bundle(live_id, recipe, flag, on_progress=on_progress)
        await self.check()
        container, network = self.names(live_id)
        # Never fetch an image as a side effect of launching a challenge.
        await self._docker("image", "inspect", "--format", "{{.Id}}", recipe.image)
        await self._docker("network", "create", "--internal", "--label", f"noesis.live={live_id}", network)
        try:
            args = [
                "run", "--detach", "--pull=never", "--name", container,
                "--label", f"noesis.live={live_id}", "--network", network,
                "--cap-drop=ALL", "--security-opt=no-new-privileges:true",
                "--user", recipe.user, "--memory=" + str(recipe.memory_mb) + "m",
                "--memory-swap=" + str(recipe.memory_mb) + "m", "--cpus=1",
                "--pids-limit=" + str(recipe.pids_limit), "--restart=no", "--log-driver=none",
                "--shm-size=128m", "--tmpfs", "/tmp:rw,noexec,nosuid,size=64m",
                "--publish", f"127.0.0.1::{recipe.port}",
                "--env", f"{recipe.flag_environment}={flag}", "--env", f"FLAG={flag}",
            ]
            if recipe.flag_file:
                args.extend(["--env", f"NOESIS_FLAG_FILE={recipe.flag_file}"])
            for key, value in recipe.extra_env.items():
                args.extend(["--env", f"{key}={value}"])
            args.extend([recipe.image, *(recipe.command or [])])
            if recipe.read_only:
                args[7:7] = ["--read-only"]
            await self._docker(*args)
            details = json.loads(await self._docker(
                "inspect", "--format", "{{json .}}", container,
            ))
            if details["Config"]["Labels"].get("noesis.live") != live_id or not details["State"]["Running"]:
                raise MemoryConflict("Managed lab did not remain running.")
            ports = details["NetworkSettings"]["Ports"].get(f"{recipe.port}/tcp")
            if ports and len(ports) == 1 and ports[0]["HostIp"] == "127.0.0.1" and ports[0]["HostPort"].isdigit():
                return "http://127.0.0.1:" + ports[0]["HostPort"]
            # Docker does not publish host ports on --internal networks. Use a
            # loopback-only in-process relay to the isolated container instead.
            network = details["NetworkSettings"]["Networks"].get(network)
            if not network or not network.get("IPAddress"):
                raise MemoryConflict("Lab network isolation could not be verified.")
            return await self._start_forwarder(live_id, network["IPAddress"], recipe.port)
        except BaseException:
            try:
                await self.stop(live_id)
            except MemoryConflict:
                pass  # Caller retains an uncertain/failed launch for cleanup.
            raise

    async def _wait_dependency(self, container, kind):
        command = ("healthcheck.sh", "--connect", "--innodb_initialized") if kind == "db" else ("redis-cli", "ping")
        for _ in range(90):
            try:
                result = await self._docker("exec", container, *command, timeout=5, quiet_failure=True)
                if kind == "db" or result.strip() == "PONG":
                    return
            except MemoryConflict:
                pass
            await asyncio.sleep(0.5)
        raise MemoryConflict(f"The isolated {kind} service did not pass its readiness check.")

    async def _launch_bundle(self, live_id, recipe, flag, *, on_progress):
        await self.check()
        container, network = self.names(live_id)
        # Resolve all local image identities before any resource is created.
        for image in (recipe.web.image, recipe.db_image, recipe.redis_image):
            await self._docker("image", "inspect", "--format", "{{.Id}}", image)
        password = secrets.token_hex(24)
        await self._docker("network", "create", "--internal", "--label", f"noesis.live={live_id}", network)
        try:
            for service, image, memory, pids, environment, data_tmpfs in (
                ("db", recipe.db_image, 512, 128, {
                    "MARIADB_RANDOM_ROOT_PASSWORD": "1", "MARIADB_DATABASE": "cacheit",
                    "MARIADB_USER": "noesis", "MARIADB_PASSWORD": password,
                }, [
                    "/var/lib/mysql:rw,noexec,nosuid,size=256m,uid=10000,gid=10000",
                    "/run/mysqld:rw,noexec,nosuid,size=8m,uid=10000,gid=10000",
                ]),
                ("redis", recipe.redis_image, 128, 64, {}, [
                    "/data:rw,noexec,nosuid,size=32m,uid=10000,gid=10000",
                ]),
                ("web", recipe.web.image, 384, 128, {
                    "DATABASE_HOST": "db", "DATABASE_USER": "noesis",
                    "DATABASE_PASSWORD": password, "DATABASE_NAME": "cacheit",
                    "CACHE_REDIS_HOST": "redis", "FLAG": flag,
                }, []),
            ):
                if on_progress:
                    await on_progress("launching", f"Starting and checking {service} in the private lab network…")
                name = container if service == "web" else container + "-" + service
                args = [
                    "run", "--detach", "--pull=never", "--name", name,
                    "--label", f"noesis.live={live_id}", "--network", network, "--network-alias", service,
                    "--read-only", "--cap-drop=ALL", "--security-opt=no-new-privileges:true",
                    "--user", "10000:10000", f"--memory={memory}m", f"--memory-swap={memory}m",
                    "--cpus=1", f"--pids-limit={pids}", "--restart=no", "--log-driver=none",
                    "--tmpfs", "/tmp:rw,noexec,nosuid,size=64m",
                ]
                for mount in data_tmpfs:
                    args.extend(["--tmpfs", mount])
                for key, value in environment.items():
                    args.extend(["--env", f"{key}={value}"])
                await self._docker(*args, image)
                if service != "web":
                    await self._wait_dependency(name, service)
            # Assert the whole topology is still running and has no persistent
            # or host-backed data mounts before exposing only the web relay.
            web_ip = None
            for name in (container, container + "-db", container + "-redis"):
                details = json.loads(await self._docker("inspect", "--format", "{{json .}}", name))
                if (details["Config"]["Labels"].get("noesis.live") != live_id or not details["State"]["Running"]
                        or any(mount["Type"] != "tmpfs" for mount in details.get("Mounts", []))):
                    raise MemoryConflict("Multi-service runtime ownership, mounts, or readiness could not be verified.")
                if name == container:
                    web_ip = details["NetworkSettings"]["Networks"].get(network, {}).get("IPAddress")
            if not web_ip:
                raise MemoryConflict("The isolated web-service address could not be verified.")
            return await self._start_forwarder(live_id, web_ip, 5000)
        except BaseException:
            try:
                await self.stop(live_id)
            except MemoryConflict:
                pass
            raise

    async def _launch_dynamic_bundle(self, live_id, recipe: DynamicBundleRecipe, flag, *, on_progress):
        await self.check()
        container_base, network = self.names(live_id)
        for svc in recipe.services:
            await self._docker("image", "inspect", "--format", "{{.Id}}", svc.image)

        def order_key(svc: DynamicServiceRecipe) -> int:
            if svc.runtime in {"mariadb", "postgres", "redis"}:
                return 0
            if not svc.public:
                return 1
            return 2

        ordered = sorted(recipe.services, key=order_key)
        await self._docker("network", "create", "--internal", "--label", f"noesis.live={live_id}", network)
        created_names: list[tuple[str, DynamicServiceRecipe]] = []
        try:
            for svc in ordered:
                if on_progress:
                    await on_progress("launching", f"Starting {svc.name} ({svc.runtime}) on isolated network…")
                name = container_base if svc.public else f"{container_base}-{svc.name}"
                args = [
                    "run", "--detach", "--pull=never", "--name", name,
                    "--label", f"noesis.live={live_id}", "--network", network, "--network-alias", svc.name,
                    "--cap-drop=ALL", "--security-opt=no-new-privileges:true",
                    "--user", "10000:10000", f"--memory={svc.memory_mb}m", f"--memory-swap={svc.memory_mb}m",
                    "--cpus=1", f"--pids-limit={svc.pids_limit}", "--restart=no", "--log-driver=none",
                    "--shm-size=128m", "--tmpfs", "/tmp:rw,noexec,nosuid,size=64m",
                ]
                if svc.read_only:
                    args.append("--read-only")
                if svc.runtime == "redis":
                    args.extend(["--tmpfs", "/data:rw,noexec,nosuid,size=32m,uid=10000,gid=10000"])
                elif svc.runtime == "mariadb":
                    args.extend([
                        "--tmpfs", "/var/lib/mysql:rw,noexec,nosuid,size=256m,uid=10000,gid=10000",
                        "--tmpfs", "/run/mysqld:rw,noexec,nosuid,size=8m,uid=10000,gid=10000",
                    ])
                elif svc.runtime == "postgres":
                    args.extend([
                        "--tmpfs", "/var/lib/postgresql/data:rw,noexec,nosuid,size=256m,uid=10000,gid=10000",
                        "--tmpfs", "/var/run/postgresql:rw,noexec,nosuid,size=8m,uid=10000,gid=10000",
                    ])
                for key, value in svc.env.items():
                    args.extend(["--env", f"{key}={value}"])
                if svc.receives_flag:
                    args.extend(["--env", f"NOESIS_FLAG={flag}", "--env", f"FLAG={flag}"])
                    if svc.flag_env not in {"NOESIS_FLAG", "FLAG"}:
                        args.extend(["--env", f"{svc.flag_env}={flag}"])
                    if svc.flag_file:
                        args.extend(["--env", f"NOESIS_FLAG_FILE={svc.flag_file}"])
                await self._docker(*args, svc.image, *(svc.command or []))
                created_names.append((name, svc))
                if svc.runtime == "redis":
                    await self._wait_dependency(name, "redis")
                elif svc.runtime == "mariadb":
                    await self._wait_dependency(name, "db")

            public_ip = None
            public_port = None
            for name, svc in created_names:
                details = json.loads(await self._docker("inspect", "--format", "{{json .}}", name))
                if (
                    details["Config"]["Labels"].get("noesis.live") != live_id
                    or not details["State"]["Running"]
                    or any(mount["Type"] != "tmpfs" for mount in details.get("Mounts", []))
                ):
                    exit_code = details["State"].get("ExitCode")
                    state_err = details["State"].get("Error") or ""
                    raise MemoryConflict(
                        f"Service '{svc.name}' ({svc.runtime}) exited (code={exit_code}) or failed isolation checks. {state_err}".strip()
                    )
                if svc.public:
                    public_ip = details["NetworkSettings"]["Networks"].get(network, {}).get("IPAddress")
                    public_port = svc.port
            if not public_ip or not public_port:
                raise MemoryConflict("The isolated public service address could not be verified.")
            return await self._start_forwarder(live_id, public_ip, public_port)
        except BaseException:
            try:
                await self.stop(live_id)
            except MemoryConflict:
                pass
            raise

    async def stop(self, live_id):
        await self.stop_forwarder(live_id)
        container, network = self.names(live_id)
        # Only resources bearing this exact generated ownership label may be
        # removed. Remove dynamically named service containers first, then
        # the isolated network and images carrying this exact label.
        all_containers = (await self._docker(
            "container", "ls", "--all", "--quiet",
            "--filter", f"label=noesis.live={live_id}",
        )).split()
        for cid in set(all_containers):
            if re.fullmatch(r"[a-f0-9]{12,64}", cid):
                await self._docker("container", "rm", "--force", cid)
        for kind, name in (("container", container), ("container", container + "-redis"),
                           ("container", container + "-db"), ("network", network)):
            ids = (await self._docker(
                kind, "ls", *(["--all"] if kind == "container" else []), "--quiet",
                "--filter", f"name=^{name}$", "--filter", f"label=noesis.live={live_id}",
            )).split()
            if not ids:
                continue
            if len(ids) != 1:
                raise MemoryConflict("Managed lab ownership is ambiguous; cleanup was not confirmed.")
            await self._docker(kind, "rm", *(["--force"] if kind == "container" else []), ids[0])
        images = (await self._docker(
            "image", "ls", "--quiet", "--filter", f"label=noesis.live={live_id}",
        )).split()
        for image in set(images):
            if re.fullmatch(r"[a-f0-9]{12,64}", image):
                await self._docker("image", "rm", "--force", image)

    async def verify_down(self, live_id: str, lab_url: str | None = None) -> dict:
        """Verify that no managed Docker resources or loopback listeners remain."""
        self.names(live_id)
        remaining_containers: list[str] = []
        remaining_networks: list[str] = []
        remaining_volumes: list[str] = []
        docker_checked = False
        if self.can_contact_docker():
            docker_checked = True
            remaining_containers = sorted(set((await self._docker(
                "container", "ls", "--all", "--quiet",
                "--filter", f"label=noesis.live={live_id}",
            )).split()))
            remaining_networks = sorted(set((await self._docker(
                "network", "ls", "--quiet",
                "--filter", f"label=noesis.live={live_id}",
            )).split()))
            remaining_volumes = sorted(set((await self._docker(
                "volume", "ls", "--quiet",
                "--filter", f"label=noesis.live={live_id}",
            )).split()))
        forwarder_active = live_id in self.forwards
        port_down = await is_loopback_port_down(lab_url)
        docker_down = not (remaining_containers or remaining_networks or remaining_volumes)
        app_down = (not forwarder_active) and port_down
        return {
            "verified": docker_down and app_down,
            "docker_checked": docker_checked,
            "docker_down": docker_down,
            "app_down": app_down,
            "forwarder_active": forwarder_active,
            "lab_url_reachable": not port_down,
            "remaining_containers": remaining_containers,
            "remaining_networks": remaining_networks,
            "remaining_volumes": remaining_volumes,
        }
