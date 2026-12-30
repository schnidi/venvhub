from enum import Enum


class TargetOS(str, Enum):
    """Supported operating systems."""
    WINDOWS = "windows"
    LINUX = "linux"
    MACOS = "macos"


class RunMode(str, Enum):
    """Application runtime mode passed by host core."""
    PORTABLE = "portable"
    STATIC = "static"


class PackageManager(str, Enum):
    """Active package manager selected in host core."""
    UV = "uv"
    PIP = "pip"


class NetworkMode(str, Enum):
    """Network mode for uv operations."""
    ONLINE = "online"
    OFFLINE = "offline"


class UVBinaryStatus(str, Enum):
    """Host-reported availability state of the uv binary."""
    UNKNOWN = "unknown"
    READY = "ready"
    NOT_FOUND = "not_found"
    ERROR = "error"


class UVSetupStatus(str, Enum):
    """Evaluated operational state of the uv_setup plugin."""
    ACTIVE = "ACTIVE"
    INACTIVE = "INACTIVE"
    PORTABLE_GUARD = "PORTABLE_GUARD"
    STANDARD_FALLBACK = "STANDARD_FALLBACK"
    ERROR = "ERROR"


class UVMessageKey(str, Enum):
    """Unified translation keys for pyuvsetup statuses, logs, and errors."""

    # Operational states
    STATUS_INACTIVE_PIP = "uv_setup_status_inactive_pip"
    STATUS_ACTIVE_CUSTOM_CACHE = "uv_setup_status_active_custom_cache"
    STATUS_ACTIVE_STANDARD_CACHE = "uv_setup_status_active_standard_cache"
    STATUS_PORTABLE_GUARD = "uv_setup_status_portable_guard"
    STATUS_FALLBACK_NO_UV = "uv_setup_status_fallback_no_uv"
    STATUS_FALLBACK_INVALID_CACHE = "uv_setup_status_fallback_invalid_cache"
    STATUS_RESET_STANDARD = "uv_setup_status_reset_standard"

    # Errors
    ERR_BINARY_NOT_FOUND = "uv_setup_err_binary_not_found"
    ERR_BINARY_EXEC_FAILED = "uv_setup_err_binary_exec_failed"
    ERR_CACHE_PATH_EMPTY = "uv_setup_err_cache_path_empty"
    ERR_CACHE_PATH_INVALID = "uv_setup_err_cache_path_invalid"
    ERR_CACHE_NOT_WRITABLE = "uv_setup_err_cache_not_writable"
    ERR_INVALID_CONTEXT = "uv_setup_err_invalid_context"
    ERR_UNEXPECTED = "uv_setup_err_unexpected"

    # Progress / Logs
    LOG_EVALUATING = "uv_setup_log_evaluating"
    LOG_HEALTH_OK = "uv_setup_log_health_ok"
    LOG_OFFLINE_ENABLED = "uv_setup_log_offline_enabled"
    LOG_ONLINE_ENABLED = "uv_setup_log_online_enabled"