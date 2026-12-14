"""Typed provider errors (T-014).

Messages are fixed, user-safe strings. They never include the prompt, model
output, URL, headers, HTTP body, or exception text; the request ID is the only
correlator.
"""


class ProviderError(Exception):
    """Base provider failure carrying a stable code and a request ID."""

    code: str
    provider: str
    request_id: str
    retryable: bool

    def __init__(
        self,
        code: str,
        provider: str,
        request_id: str,
        retryable: bool,
        message: str,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.provider = provider
        self.request_id = request_id
        self.retryable = retryable


class ProviderTimeoutError(ProviderError):
    """The provider did not answer within the request timeout."""

    def __init__(self, provider: str, request_id: str) -> None:
        super().__init__(
            "E_PROVIDER_TIMEOUT",
            provider,
            request_id,
            True,
            "The inference provider timed out.",
        )


class ProviderUnavailableError(ProviderError):
    """The provider could not be reached or returned a server error."""

    def __init__(self, provider: str, request_id: str) -> None:
        super().__init__(
            "E_PROVIDER_UNAVAILABLE",
            provider,
            request_id,
            True,
            "The inference provider is unavailable.",
        )


class ProviderResponseError(ProviderError):
    """The provider returned an unusable or malformed response."""

    def __init__(self, provider: str, request_id: str) -> None:
        super().__init__(
            "E_PROVIDER_RESPONSE",
            provider,
            request_id,
            False,
            "The inference provider returned an invalid response.",
        )


class ProviderConfigurationError(ProviderError):
    """The provider is misconfigured or not available; never retried."""

    def __init__(
        self,
        provider: str,
        request_id: str,
        message: str = "The inference provider is not configured correctly.",
    ) -> None:
        super().__init__("E_PROVIDER_CONFIGURATION", provider, request_id, False, message)
