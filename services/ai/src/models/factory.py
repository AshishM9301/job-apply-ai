"""Inference provider factory (T-014)."""

from config.settings import Settings
from models.errors import ProviderConfigurationError
from models.mock import MockProvider
from models.ollama import OllamaProvider
from models.types import ChatProvider

_REQUEST_ID = "startup"

_VLLM_DEFERRED_MESSAGE = (
    "The vLLM provider is deferred by the owner decision D-009; use mock or ollama."
)


def create_provider(settings: Settings) -> ChatProvider:
    """Build the provider selected by settings, failing fast when incomplete."""
    provider = settings.inference_provider
    if provider == "mock":
        return MockProvider()
    if provider == "ollama":
        if settings.inference_base_url is None or settings.inference_model is None:
            raise ProviderConfigurationError("ollama", _REQUEST_ID)
        return OllamaProvider(
            base_url=str(settings.inference_base_url),
            model=settings.inference_model,
            max_retries=settings.inference_max_retries,
            retry_backoff_ms=settings.inference_retry_backoff_ms,
            context_tokens=settings.inference_context_tokens,
            max_output_tokens=settings.inference_max_output_tokens,
            health_timeout_seconds=settings.inference_health_timeout_seconds,
        )
    if provider == "vllm":
        raise ProviderConfigurationError("vllm", _REQUEST_ID, _VLLM_DEFERRED_MESSAGE)
    raise ProviderConfigurationError(str(provider), _REQUEST_ID)
