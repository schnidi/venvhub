from typing import Any, Callable

from .enums import UVMessageKey
from .messages import format_message


class UVSetupError(Exception):
    """Base exception for all uv_setup errors."""

    def __init__(self, key: UVMessageKey = UVMessageKey.ERR_UNEXPECTED, **context: Any):
        self.key = key
        self.code = key.value
        self.context = context
        super().__init__(format_message(key, **context))

    def format_message(self, translator: Callable[[str, str], str] | None = None) -> str:
        """Format this exception using an optional translator(key, default_text)."""
        return format_message(self.key, translator=translator, **self.context)


class UVBinaryUnavailableError(UVSetupError):
    """Raised when uv binary is missing or fails to execute."""

    def __init__(self, key: UVMessageKey = UVMessageKey.ERR_BINARY_NOT_FOUND, **context: Any):
        super().__init__(key, **context)


class UVCachePathError(UVSetupError):
    """Raised when the configured cache directory is invalid or not writable."""

    def __init__(self, key: UVMessageKey = UVMessageKey.ERR_CACHE_PATH_INVALID, **context: Any):
        super().__init__(key, **context)


class UVInvalidContextError(UVSetupError):
    """Raised when runtime context passed from host core cannot be interpreted."""

    def __init__(self, error: str):
        super().__init__(UVMessageKey.ERR_INVALID_CONTEXT, error=error)