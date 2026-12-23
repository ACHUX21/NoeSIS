"""Provider connector interfaces.

To add a provider:
  1. Create a module under `noesis/providers/` with a `Provider` subclass and its `meta`.
  2. Register an instance in `noesis/providers/__init__.py`.
  3. Implement `list_models`, `build_model` and (optionally) `validate`.

Everything above the provider layer (settings UI, config store, chat API) works
with the `Provider`/`ModelInfo` contracts, so no other code needs to change.
"""

from abc import ABC, abstractmethod
from typing import ClassVar

from pydantic import BaseModel, Field
from pydantic_ai.models import Model


class ProviderError(RuntimeError):
    """A provider could not be reached or is misconfigured."""


class BalanceBar(BaseModel):
    """One quota window (e.g. a session or weekly limit)."""

    id: str
    label: str
    remaining_percent: float
    resets_at: str | None = None


class ProviderBalance(BaseModel):
    """Remaining usage reported by a provider."""

    plan: str | None = None
    bars: list[BalanceBar] = Field(default_factory=list)
    purchased_balance_usd: float | None = None


class ProviderMeta(BaseModel):
    """Static, displayable description of a provider."""

    id: str
    name: str
    description: str
    default_base_url: str | None = None
    docs_url: str | None = None
    requires_api_key: bool = True


class ProviderConfig(BaseModel):
    """Per-provider credentials, stored by the config store."""

    api_key: str | None = None
    base_url: str | None = None

    def resolved_base_url(self, meta: ProviderMeta) -> str:
        return (self.base_url or meta.default_base_url or "").rstrip("/")


class ModelInfo(BaseModel):
    """What the UI needs to know about one model."""

    id: str
    name: str
    family: str | None = None
    parameter_size: str | None = None
    quantization: str | None = None
    size_bytes: int | None = None
    modified_at: str | None = None
    inputs: list[str] = Field(default_factory=lambda: ["text"])
    supports_tools: bool = False
    supports_thinking: bool = False
    context_length: int | None = None
    reasoning_efforts: list[str] = Field(default_factory=list)
    chat: bool = True


class Provider(ABC):
    """One backend that can list models and build a PydanticAI model."""

    meta: ClassVar[ProviderMeta]

    @abstractmethod
    async def list_models(self, config: ProviderConfig) -> list[ModelInfo]:
        """Fetch the models available to this account/endpoint."""

    @abstractmethod
    def build_model(self, config: ProviderConfig, model_id: str) -> Model:
        """Build the PydanticAI model used by the agent."""

    async def balance(self, config: ProviderConfig) -> ProviderBalance | None:
        """Return remaining usage/credits when the provider exposes them."""
        return None

    def validate(self, config: ProviderConfig) -> None:
        """Raise `ProviderError` when the configuration cannot work.

        The default implementation only enforces the API key requirement.
        """
        if self.meta.requires_api_key and not config.api_key:
            raise ProviderError(
                f"{self.meta.name} needs an API key. "
                "Add it in Settings → LLM Provider."
            )
