from typing import Any, Callable

from .enums import UVMessageKey


DEFAULT_MESSAGES: dict[str, str] = {
    # Operational states
    UVMessageKey.STATUS_INACTIVE_PIP.value: (
        "Package manager is set to 'pip'. UV environment setup is inactive."
    ),
    UVMessageKey.STATUS_ACTIVE_CUSTOM_CACHE.value: (
        "UV setup active. UV_CACHE_DIR is set to '{path}'."
    ),
    UVMessageKey.STATUS_ACTIVE_STANDARD_CACHE.value: (
        "UV setup active in standard cache mode."
    ),
    UVMessageKey.STATUS_PORTABLE_GUARD.value: (
        "Portable mode detected. Custom UV_CACHE_DIR override is disabled for safety."
    ),
    UVMessageKey.STATUS_FALLBACK_NO_UV.value: (
        "UV binary is unavailable or failed health check ({error}). "
        "Switched to standard fallback mode."
    ),
    UVMessageKey.STATUS_FALLBACK_INVALID_CACHE.value: (
        "Custom UV cache directory '{path}' is unusable ({error}). "
        "Switched to standard UV cache mode."
    ),
    UVMessageKey.STATUS_RESET_STANDARD.value: (
        "UV environment configuration was reset to standard defaults."
    ),

    # Errors
    UVMessageKey.ERR_BINARY_NOT_FOUND.value: (
        "UV executable was not found (checked: '{path}')."
    ),
    UVMessageKey.ERR_BINARY_EXEC_FAILED.value: (
        "UV health check failed with exit code {returncode}: {error}"
    ),
    UVMessageKey.ERR_CACHE_PATH_EMPTY.value: (
        "Custom cache is enabled, but cache directory path is empty."
    ),
    UVMessageKey.ERR_CACHE_PATH_INVALID.value: (
        "Cache directory path '{path}' is invalid or unreachable: {error}"
    ),
    UVMessageKey.ERR_CACHE_NOT_WRITABLE.value: (
        "Cache directory '{path}' is not writable: {error}"
    ),
    UVMessageKey.ERR_INVALID_CONTEXT.value: (
        "Invalid runtime context provided: {error}"
    ),
    UVMessageKey.ERR_UNEXPECTED.value: (
        "Unexpected UV setup error: {error}"
    ),

    # Progress / Logs
    UVMessageKey.LOG_EVALUATING.value: "Evaluating UV environment state...",
    UVMessageKey.LOG_HEALTH_OK.value: "UV binary verified ({version}).",
    UVMessageKey.LOG_OFFLINE_ENABLED.value: "UV offline mode active (UV_OFFLINE=1).",
    UVMessageKey.LOG_ONLINE_ENABLED.value: "UV online mode active (UV_OFFLINE unset).",
}


def format_message(
    key: UVMessageKey | str,
    translator: Callable[[str, str], str] | None = None,
    **kwargs: Any,
) -> str:
    """
    Resolve and format a message by key.
    If an external translator(key, default_text) is provided, it localizes
    the template before formatting.
    """
    key_str = key.value if isinstance(key, UVMessageKey) else str(key)
    default_text = DEFAULT_MESSAGES.get(key_str, key_str)
    template = translator(key_str, default_text) if translator else default_text

    if not kwargs:
        return template

    try:
        return template.format(**kwargs)
    except (KeyError, IndexError, ValueError):
        try:
            return default_text.format(**kwargs)
        except (KeyError, IndexError, ValueError):
            return default_text