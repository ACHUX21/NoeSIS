"""Ollama provider — Ollama Cloud by default, any Ollama server by base URL."""

import asyncio
from typing import Any
from urllib.parse import urlparse

import httpx
from pydantic_ai.models import Model

from .base import (
    BalanceBar,
    ModelInfo,
    Provider,
    ProviderBalance,
    ProviderConfig,
    ProviderError,
    ProviderMeta,
)

# Ollama's OpenAI-compatible endpoint accepts these; `none` turns thinking off.
DEFAULT_EFFORTS = ["low", "medium", "high", "none"]
# gpt-oss takes effort levels but cannot disable reasoning.
GPT_OSS_EFFORTS = ["low", "medium", "high"]
# DeepSeek fallback ladder when `/api/show` omits `thinking`.
DEEPSEEK_EFFORTS = ["low", "medium", "high", "max", "none"]

# Canonical display order. `none` (thinking off) goes last.
EFFORT_ORDER = {"low": 0, "medium": 1, "high": 2, "max": 3, "none": 4}

# Fallback for servers that don't report `thinking` in `/api/show` (older
# Ollama versions). Preferred source is the API's own `thinking.values`.
EFFORTS_BY_PREFIX: tuple[tuple[str, list[str]], ...] = (
    ("gpt-oss", GPT_OSS_EFFORTS),
    ("deepseek", DEEPSEEK_EFFORTS),
)


class OllamaCloudProvider(Provider):
    meta = ProviderMeta(
        id="ollama",
        name="Ollama Cloud",
        description=(
            "Models hosted on ollama.com, authenticated with an Ollama API key. "
            "Works with a local Ollama server too — point the base URL at "
            "http://localhost:11434."
        ),
        default_base_url="https://ollama.com",
        docs_url="https://docs.ollama.com/cloud",
        requires_api_key=True,
    )

    # -- configuration -----------------------------------------------------

    def _resolve_base_url(self, config: ProviderConfig) -> str:
        base_url = config.resolved_base_url(self.meta)
        if base_url.lower().endswith("/v1"):
            base_url = base_url[:-3].rstrip("/")
        return base_url

    def _is_cloud(self, base_url: str) -> bool:
        hostname = urlparse(base_url).hostname or ""
        return hostname == "ollama.com" or hostname.endswith(".ollama.com")

    def validate(self, config: ProviderConfig) -> None:
        base_url = self._resolve_base_url(config)
        if self._is_cloud(base_url) and not config.api_key:
            raise ProviderError(
                "Ollama Cloud needs an API key. Create one at "
                "ollama.com/settings/keys, then add it in Settings → LLM Provider."
            )

    def _headers(self, config: ProviderConfig) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if config.api_key:
            headers["Authorization"] = f"Bearer {config.api_key}"
        return headers

    def _make_client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(timeout=httpx.Timeout(30.0, connect=10.0))

    # -- model discovery ---------------------------------------------------

    async def list_models(self, config: ProviderConfig) -> list[ModelInfo]:
        self.validate(config)
        base_url = self._resolve_base_url(config)
        headers = self._headers(config)

        try:
            async with self._make_client() as client:
                response = await client.get(f"{base_url}/api/tags", headers=headers)
                response.raise_for_status()
                tags = response.json().get("models") or []

                semaphore = asyncio.Semaphore(6)

                async def enrich(tag: dict[str, Any]) -> ModelInfo:
                    async with semaphore:
                        name = tag.get("model") or tag.get("name") or ""
                        try:
                            show_response = await client.post(
                                f"{base_url}/api/show",
                                json={"model": name},
                                headers=headers,
                            )
                            show_response.raise_for_status()
                            show = show_response.json()
                        except (httpx.HTTPError, ValueError):
                            show = {}
                    return parse_model(tag, show)

                models = await asyncio.gather(*(enrich(tag) for tag in tags))
        except httpx.HTTPStatusError as exc:
            raise ProviderError(_status_error(exc)) from exc
        except httpx.HTTPError as exc:
            detail = str(exc) or type(exc).__name__
            raise ProviderError(f"Could not reach {base_url}: {detail}") from exc
        except ValueError as exc:
            raise ProviderError(f"{base_url} returned an unexpected response: {exc}") from exc

        return sorted(models, key=lambda model: (not model.chat, model.name.lower()))

    # -- agent model -------------------------------------------------------

    def build_model(self, config: ProviderConfig, model_id: str) -> Model:
        self.validate(config)
        from pydantic_ai.models.ollama import OllamaModel
        from pydantic_ai.providers.ollama import OllamaProvider as PydanticOllamaProvider

        base_url = self._resolve_base_url(config)
        provider = PydanticOllamaProvider(
            base_url=f"{base_url}/v1",
            api_key=config.api_key or "ollama",
        )
        return OllamaModel(model_id, provider=provider)

    # -- usage limits ------------------------------------------------------

    async def balance(self, config: ProviderConfig) -> ProviderBalance | None:
        """Remaining session/weekly quota (legacy plans) or credits."""
        base_url = self._resolve_base_url(config)
        if self._is_cloud(base_url):
            self.validate(config)

        try:
            async with self._make_client() as client:
                response = await client.get(
                    f"{base_url}/api/balance",
                    headers=self._headers(config),
                )
                if response.status_code in (404, 405):
                    return None
                response.raise_for_status()
                return parse_balance(response.json())
        except httpx.HTTPStatusError as exc:
            raise ProviderError(_status_error(exc)) from exc
        except httpx.HTTPError as exc:
            detail = str(exc) or type(exc).__name__
            raise ProviderError(f"Could not reach {base_url}: {detail}") from exc
        except ValueError as exc:
            raise ProviderError(
                f"{base_url} returned an unexpected balance response: {exc}"
            ) from exc


def _status_error(exc: httpx.HTTPStatusError) -> str:
    status = exc.response.status_code
    if status in (401, 403):
        return (
            "Ollama rejected the API key. Create a new key at "
            "ollama.com/settings/keys and update it in Settings → LLM Provider."
        )
    if status == 404:
        return (
            "The Ollama API was not found at that base URL. "
            "Check Settings → LLM Provider → Base URL."
        )
    if status == 429:
        return "Ollama is rate limiting requests (HTTP 429). Try again shortly."
    return f"Ollama returned HTTP {status}."


def _percent(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return max(0.0, min(100.0, float(value)))


def parse_balance(payload: dict[str, Any]) -> ProviderBalance | None:
    """Normalize `/api/balance` for legacy (session/weekly) and credit plans."""
    included = payload.get("included")
    if not isinstance(included, dict):
        return None

    purchased = payload.get("purchased")
    purchased_usd = (
        float(purchased["balance_usd"])
        if isinstance(purchased, dict)
        and isinstance(purchased.get("balance_usd"), (int, float))
        and not isinstance(purchased.get("balance_usd"), bool)
        else None
    )

    bars: list[BalanceBar] = []
    for key, label in (("session", "Session"), ("weekly", "Weekly")):
        block = included.get(key)
        if not isinstance(block, dict):
            continue
        remaining = _percent(block.get("remaining_percent"))
        if remaining is None:
            continue
        resets_at = block.get("resets_at")
        bars.append(
            BalanceBar(
                id=key,
                label=label,
                remaining_percent=remaining,
                resets_at=resets_at if isinstance(resets_at, str) else None,
            )
        )

    if bars:
        return ProviderBalance(plan="legacy", bars=bars, purchased_balance_usd=purchased_usd)

    allowance = included.get("allowance_usd")
    remaining = included.get("balance_usd")
    if (
        isinstance(allowance, (int, float))
        and not isinstance(allowance, bool)
        and allowance > 0
        and isinstance(remaining, (int, float))
        and not isinstance(remaining, bool)
    ):
        period = included.get("period")
        until = period.get("until") if isinstance(period, dict) else None
        bars.append(
            BalanceBar(
                id="included",
                label="Included",
                remaining_percent=max(0.0, min(100.0, remaining / allowance * 100)),
                resets_at=until if isinstance(until, str) else None,
            )
        )
        return ProviderBalance(
            plan="credits", bars=bars, purchased_balance_usd=purchased_usd
        )

    return None


def parse_model(tag: dict[str, Any], show: dict[str, Any]) -> ModelInfo:
    """Combine a `/api/tags` entry with its `/api/show` details."""
    details = show.get("details") or tag.get("details") or {}
    capabilities = set(show.get("capabilities") or [])
    model_info = show.get("model_info") or {}

    name = tag.get("name") or tag.get("model") or ""
    model_id = tag.get("model") or name

    context_length = None
    for key, value in model_info.items():
        if key.endswith(".context_length") and isinstance(value, int):
            context_length = value
            break

    api_efforts = reasoning_efforts_from_show(show)
    thinking = "thinking" in capabilities or bool(api_efforts)
    efforts = api_efforts or (reasoning_efforts(model_id) if thinking else [])

    return ModelInfo(
        id=model_id,
        name=name,
        family=details.get("family"),
        parameter_size=details.get("parameter_size"),
        quantization=details.get("quantization_level"),
        size_bytes=tag.get("size"),
        modified_at=tag.get("modified_at"),
        inputs=["text"] + (["image"] if "vision" in capabilities else []),
        supports_tools="tools" in capabilities,
        supports_thinking=thinking,
        context_length=context_length,
        reasoning_efforts=efforts,
        chat="completion" in capabilities if capabilities else True,
    )


def reasoning_efforts_from_show(show: dict[str, Any]) -> list[str]:
    """Read a model's thinking ladder from its `/api/show` payload.

    Ollama reports `thinking: {"values": [...], "default": ...}`. Values can be
    effort strings (`low`, `medium`, `high`, `max`) or booleans for models that
    only support on/off. Duplicates collapse and unknown levels are preserved.
    """
    thinking = show.get("thinking")
    if not isinstance(thinking, dict):
        return []
    values = thinking.get("values")
    if not isinstance(values, list):
        return []

    efforts: list[str] = []
    for value in values:
        effort = _normalize_effort(value)
        if effort and effort not in efforts:
            efforts.append(effort)
    return sorted(efforts, key=lambda effort: EFFORT_ORDER.get(effort, len(EFFORT_ORDER)))


def _normalize_effort(value: Any) -> str | None:
    if isinstance(value, bool):
        # Boolean thinking models expose on/off only. Map "on" to high so the
        # value remains a valid OpenAI-compatible reasoning_effort.
        return "high" if value else "none"
    if not isinstance(value, str):
        return None
    effort = value.strip().lower()
    if effort in ("off", "false", "disabled"):
        return "none"
    if effort in ("on", "true", "enabled"):
        return "high"
    return effort or None


def reasoning_efforts(model_id: str) -> list[str]:
    """Fallback ladder for servers that omit `thinking` from `/api/show`."""
    name = model_id.lower()
    for prefix, efforts in EFFORTS_BY_PREFIX:
        if name.startswith(prefix):
            return list(efforts)
    return list(DEFAULT_EFFORTS)
