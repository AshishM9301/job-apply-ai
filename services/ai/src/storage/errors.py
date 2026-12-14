"""Typed storage errors. Messages never contain values, keys, URLs, or driver text."""

from collections.abc import Awaitable, Callable


async def guarded[T](operation: Callable[[], Awaitable[T]]) -> T:
    """Run a store call, translating driver failures into a user-safe error.

    Validation errors are programming/input errors and are propagated as-is.
    """
    try:
        return await operation()
    except (InvalidKeyError, InvalidTTLError):
        raise
    except StorageUnavailableError:
        raise
    except Exception:
        raise StorageUnavailableError() from None


class InvalidKeyError(ValueError):
    """An identifier failed validation before it reached a key builder."""

    def __init__(self) -> None:
        super().__init__("Invalid identifier.")
        self.name = "InvalidKeyError"


class InvalidTTLError(ValueError):
    """A non-positive or out-of-range TTL was supplied."""

    def __init__(self) -> None:
        super().__init__("Invalid retention interval.")
        self.name = "InvalidTTLError"


class StorageUnavailableError(Exception):
    """Storage is unreachable; callers may retry without exposing details."""

    def __init__(self) -> None:
        super().__init__("Storage is temporarily unavailable.")
        self.name = "StorageUnavailableError"
