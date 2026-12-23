"""OpenAI-compatible provider connectors (OpenAI, OpenRouter, local/custom)."""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import urlparse

import httpx
from pydantic_ai.models import Model

from .base import (
    ModelInfo,
    Provider,
    ProviderConfig,
    ProviderError,
    ProviderMeta,
)

_NON_CHAT_RE = re.compile(
    r"(?:^|[/:-])(?:embed|embedding|text-embedding|whisper|tts|dall-e|gpt-image|"
    r"moderation|omni-moderation|rerank|bge-|audio-transcribe|realtime)",
    re.IGNORECASE,
)

_REASONING_PREFIXES: tuple[tuple[str, list[str]], ...] = (
    ("o1", ["low", "medium", "high"]),
    ("o3", ["low", "medium", "high"]),
    ("o4", ["low", "medium", "high"]),
    ("gpt-5", ["low", "medium", "high"]),
    ("deepseek-r1", ["low", "medium", "high"]),
)

_KNOWN_OPENAI_CONTEXT: tuple[tuple[str, int], ...] = (
    ("gpt-5", 400000),
    ("o3", 200000),
    ("o4", 200000),
    ("o1", 200000),
    ("gpt-4.1", 1047576),
    ("gpt-4o", 128000),
    ("gpt-4-turbo", 128000),
)


def _is_local_url(base_url: str) -> bool:
    try:
        hostname = (urlparse(base_url).hostname or "").lower()
    except ValueError:
        return False
    return hostname in {"localhost", "127.0.0.1", "::1"} or hostname.endswith(".localhost")


def _clean_base_url(base_url: str) -> str:
    return base_url.rstrip("/")


def _status_error(provider_name: str, exc: httpx.HTTPStatusError) -> str:
    status = exc.response.status_code
    if status in (401, 403):
        return (
            f"{provider_name} rejected the API key (HTTP {status}). "
            "Check your key in Settings → LLM Provider."
        )
    if status == 404:
        return (
            f"The {provider_name} models endpoint was not found at that base URL. "
            "Check Settings → LLM Provider → Base URL (usually ending in /v1)."
        )
    if status == 429:
        return f"{provider_name} is rate limiting requests (HTTP 429). Try again shortly."
    return f"{provider_name} returned HTTP {status}."


def parse_openai_model(item: dict[str, Any]) -> ModelInfo:
    """Parse one item from an OpenAI-compatible `GET /models` response."""
    model_id = str(item.get("id") or "").strip()
    name = str(item.get("name") or model_id).strip()
    lower_id = model_id.lower()
    chat = not bool(_NON_CHAT_RE.search(lower_id))

    context_length = item.get("context_length") or item.get("max_context_length")
    if isinstance(context_length, bool) or not isinstance(context_length, int) or context_length <= 0:
        context_length = None
        for prefix, ctx in _KNOWN_OPENAI_CONTEXT:
            if lower_id.startswith(prefix) or f"/{prefix}" in lower_id:
                context_length = ctx
                break

    supported_params = item.get("supported_parameters")
    if isinstance(supported_params, list):
        params_set = {str(p).lower() for p in supported_params}
        supports_tools = "tools" in params_set or "tool_choice" in params_set
        supports_thinking = "reasoning" in params_set or "include_reasoning" in params_set
    else:
        supports_tools = chat
        supports_thinking = False

    reasoning_efforts: list[str] = []
    for prefix, efforts in _REASONING_PREFIXES:
        bare = lower_id.split("/", 1)[-1]
        if bare.startswith(prefix):
            supports_thinking = True
            reasoning_efforts = list(efforts)
            break
    if supports_thinking and not reasoning_efforts:
        reasoning_efforts = ["low", "medium", "high"]

    inputs = ["text"]
    arch = item.get("architecture")
    if isinstance(arch, dict):
        modalities = arch.get("input_modalities")
        if isinstance(modalities, list) and modalities:
            inputs = [str(m) for m in modalities if isinstance(m, str)]
    elif any(tag in lower_id for tag in ("gpt-4o", "gpt-4.1", "gpt-5", "vision", "-vl", "gemini", "claude-3", "claude-4")):
        inputs = ["text", "image"]

    family = str(item.get("owned_by") or "").strip() or (model_id.split("/", 1)[0] if "/" in model_id else None)
    return ModelInfo(
        id=model_id,
        name=name,
        family=family,
        inputs=inputs,
        supports_tools=supports_tools,
        supports_thinking=supports_thinking,
        context_length=context_length,
        reasoning_efforts=reasoning_efforts,
        chat=chat,
    )


class OpenAICompatibleProvider(Provider):
    """Any endpoint implementing OpenAI's `/v1/models` and `/v1/chat/completions`."""

    def __init__(
        self,
        meta: ProviderMeta,
        *,
        allow_local_no_key: bool = False,
        extra_headers: dict[str, str] | None = None,
    ) -> None:
        self.meta = meta  # type: ignore[misc]
        self._allow_local_no_key = allow_local_no_key
        self._extra_headers = dict(extra_headers or {})

    def validate(self, config: ProviderConfig) -> None:
        base_url = _clean_base_url(config.resolved_base_url(self.meta))
        if not base_url:
            raise ProviderError(
                f"{self.meta.name} needs a Base URL in Settings → LLM Provider."
            )
        if not config.api_key:
            if not self.meta.requires_api_key:
                return
            if self._allow_local_no_key and _is_local_url(base_url):
                return
            raise ProviderError(
                f"{self.meta.name} needs an API key. Add it in Settings → LLM Provider."
            )

    def _headers(self, config: ProviderConfig) -> dict[str, str]:
        headers = {"Content-Type": "application/json", **self._extra_headers}
        if config.api_key:
            headers["Authorization"] = f"Bearer {config.api_key}"
        return headers

    def _make_client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(timeout=httpx.Timeout(30.0, connect=10.0))

    async def list_models(self, config: ProviderConfig) -> list[ModelInfo]:
        self.validate(config)
        base_url = _clean_base_url(config.resolved_base_url(self.meta))
        headers = self._headers(config)
        try:
            async with self._make_client() as client:
                response = await client.get(f"{base_url}/models", headers=headers)
                response.raise_for_status()
                payload = response.json()
        except httpx.HTTPStatusError as exc:
            raise ProviderError(_status_error(self.meta.name, exc)) from exc
        except httpx.HTTPError as exc:
            detail = str(exc) or type(exc).__name__
            raise ProviderError(f"Could not reach {base_url}: {detail}") from exc
        except ValueError as exc:
            raise ProviderError(f"{base_url} returned an unexpected response: {exc}") from exc

        raw_models = payload.get("data") if isinstance(payload, dict) else None
        if not isinstance(raw_models, list):
            raise ProviderError(f"{base_url}/models did not return a model list.")

        models = [
            parse_openai_model(item)
            for item in raw_models
            if isinstance(item, dict) and item.get("id")
        ]
        return sorted(models, key=lambda model: (not model.chat, model.name.lower()))

    def build_model(self, config: ProviderConfig, model_id: str) -> Model:
        self.validate(config)
        from pydantic_ai.models.openai import OpenAIChatModel
        from pydantic_ai.providers.openai import OpenAIProvider

        base_url = _clean_base_url(config.resolved_base_url(self.meta))
        provider = OpenAIProvider(
            base_url=base_url,
            api_key=config.api_key or "local",
        )
        return OpenAIChatModel(model_id, provider=provider)


def OpenAIProviderConnector() -> OpenAICompatibleProvider:
    return OpenAICompatibleProvider(
        ProviderMeta(
            id="openai",
            name="OpenAI",
            description="OpenAI Chat Completions API (GPT-4.1, GPT-4o, GPT-5, o-series reasoning models).",
            default_base_url="https://api.openai.com/v1",
            docs_url="https://platform.openai.com/docs/models",
            requires_api_key=True,
        ),
    )


def OpenRouterProviderConnector() -> OpenAICompatibleProvider:
    return OpenAICompatibleProvider(
        ProviderMeta(
            id="openrouter",
            name="OpenRouter",
            description=(
                "Unified gateway for Claude, Gemini, DeepSeek, Llama, Qwen, and GPT models "
                "through a single OpenAI-compatible API key."
            ),
            default_base_url="https://openrouter.ai/api/v1",
            docs_url="https://openrouter.ai/docs",
            requires_api_key=True,
        ),
        extra_headers={"X-Title": "NoeSIS"},
    )


def CustomOpenAICompatProvider() -> OpenAICompatibleProvider:
    return OpenAICompatibleProvider(
        ProviderMeta(
            id="openai_compat",
            name="OpenAI-Compatible (Local / Custom)",
            description=(
                "Any OpenAI-compatible endpoint such as LM Studio, llama.cpp, vLLM, "
                "LocalAI, Together, Groq, or a self-hosted proxy."
            ),
            default_base_url="http://localhost:1234/v1",
            docs_url=None,
            requires_api_key=False,
        ),
        allow_local_no_key=True,
    )
