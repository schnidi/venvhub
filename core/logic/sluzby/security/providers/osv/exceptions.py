from typing import Any, Callable
from .messages import OSVMessageKey, format_message


class OSVScanError(Exception):
    """Base exception for all pyosvscan errors."""

    def __init__(self, key: OSVMessageKey = OSVMessageKey.ERR_UNEXPECTED, **context: Any):
        self.key = key
        self.code = key.value
        self.context = context
        super().__init__(format_message(key, **context))

    def format_message(self, translator: Callable[[str, str], str] | None = None) -> str:
        """Format this exception using an optional external translator(key, default_text)."""
        return format_message(self.key, translator=translator, **self.context)


class OSVConnectionError(OSVScanError):
    """Raised when connection to OSV.dev API fails."""

    def __init__(self):
        super().__init__(OSVMessageKey.ERR_CONNECTION)


class OSVTimeoutError(OSVScanError):
    """Raised when an HTTP request to OSV.dev times out."""

    def __init__(self):
        super().__init__(OSVMessageKey.ERR_TIMEOUT)


class OSVAPIError(OSVScanError):
    """Raised when OSV.dev API returns an unexpected status code or malformed response."""

    def __init__(
        self,
        key: OSVMessageKey = OSVMessageKey.ERR_API_STATUS,
        **context: Any,
    ):
        super().__init__(key, **context)


class OSVBinaryNotFoundError(OSVScanError):
    """Raised when the osv-scanner executable cannot be found."""

    def __init__(self, binary_path: str):
        super().__init__(OSVMessageKey.ERR_BINARY_NOT_FOUND, path=binary_path)


class OSVDatabaseNotFoundError(OSVScanError):
    """Raised when the offline database archive (all.zip) is missing."""

    def __init__(self, db_path: str):
        super().__init__(OSVMessageKey.ERR_DB_NOT_FOUND, path=db_path)


class OSVCommandError(OSVScanError):
    """Raised when building or dispatching an osv-scanner CLI command fails."""

    def __init__(self, key: OSVMessageKey = OSVMessageKey.ERR_INVALID_COMMAND, **context: Any):
        super().__init__(key, **context)


class OSVExecutionError(OSVScanError):
    """Raised when the local osv-scanner process fails."""

    def __init__(self, returncode: int, error: str):
        super().__init__(OSVMessageKey.ERR_CLI_FAILED, returncode=returncode, error=error)


class OSVParseError(OSVScanError):
    """Raised when JSON output from osv-scanner or API cannot be parsed."""

    def __init__(self, error: str):
        super().__init__(OSVMessageKey.ERR_INVALID_JSON, error=error)


class OSVInputError(OSVScanError):
    """Raised when input path (venv, requirements file) or package list is invalid."""

    def __init__(self, key: OSVMessageKey, **context: Any):
        super().__init__(key, **context)