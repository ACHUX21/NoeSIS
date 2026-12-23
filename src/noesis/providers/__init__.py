"""Provider registry.

Only providers registered here are offered by the settings UI and the chat API.
"""

from .base import (
    BalanceBar,
    ModelInfo,
    Provider,
    ProviderBalance,
    ProviderConfig,
    ProviderError,
    ProviderMeta,
)
from .ollama import OllamaCloudProvider
from .openai_compat import (
    CustomOpenAICompatProvider,
    OpenAICompatibleProvider,
    OpenAIProviderConnector,
    OpenRouterProviderConnector,
)

_PROVIDERS: dict[str, Provider] = {}


def register(provider: Provider) -> None:
    _PROVIDERS[provider.meta.id] = provider


def get_provider(provider_id: str) -> Provider:
    try:
        return _PROVIDERS[provider_id]
    except KeyError:
        known = ", ".join(sorted(_PROVIDERS)) or "none"
        raise ProviderError(f"Unknown provider '{provider_id}' (registered: {known})") from None


def list_providers() -> list[ProviderMeta]:
    return sorted(
        (provider.meta for provider in _PROVIDERS.values()),
        key=lambda meta: meta.name.lower(),
    )


register(OllamaCloudProvider())
register(OpenAIProviderConnector())
register(OpenRouterProviderConnector())
register(CustomOpenAICompatProvider())

__all__ = [
    "BalanceBar",
    "CustomOpenAICompatProvider",
    "ModelInfo",
    "OpenAICompatibleProvider",
    "OpenAIProviderConnector",
    "OpenRouterProviderConnector",
    "Provider",
    "ProviderBalance",
    "ProviderConfig",
    "ProviderError",
    "ProviderMeta",
    "get_provider",
    "list_providers",
    "register",
]
