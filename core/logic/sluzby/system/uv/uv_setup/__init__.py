import copy
from typing import Any, Callable, Mapping

from .enums import (
    NetworkMode,
    PackageManager,
    RunMode,
    TargetOS,
    UVBinaryStatus,
    UVMessageKey,
    UVSetupStatus,
)
from .exceptions import (
    UVBinaryUnavailableError,
    UVCachePathError,
    UVInvalidContextError,
    UVSetupError,
)
from .messages import format_message
from .models import (
    UVEnvDirective,
    UVHealthResult,
    UVRuntimeContext,
    UVSetupConfig,
    UVStateReport,
)
from .platform_utils import (
    find_uv_executable,
    get_default_uv_cache_dir,
    resolve_os,
)
from .state_manager import (
    ENV_UV_CACHE_DIR,
    ENV_UV_OFFLINE,
    MANAGED_ENV_VARS,
    UVStateManager,
)

# =========================================================================
# DUCK-TYPING METADATA (Zero dependency on host application)
# =========================================================================
PLUGIN_ID = "uv_setup"
DISPLAY_NAME = "UV Cache & Environment"
DESCRIPTION = "Manages UV_CACHE_DIR and UV_OFFLINE environment variables without altering uv commands."
WEBSITE_URL = "https://docs.astral.sh/uv/"
AUTH_TYPE = "NONE"

CONFIG_SCHEMA: list[dict[str, Any]] = [
    {
        "key": "custom_cache_enabled",
        "label_key": "uv_setup_custom_cache_enabled",
        "label_default": "Use custom UV cache directory",
        "field_type": "BOOLEAN",
        "default_value": False,
        "tooltip_key": "uv_setup_custom_cache_enabled_tip",
        "tooltip_default": (
            "Sets UV_CACHE_DIR via environment variable. Disabled automatically in portable mode."
        ),
    },
    {
        "key": "cache_dir_path",
        "label_key": "uv_setup_cache_dir_path",
        "label_default": "UV cache directory (UV_CACHE_DIR)",
        "field_type": "DIR_PATH",
        "default_value": "",
        "tooltip_key": "uv_setup_cache_dir_path_tip",
        "tooltip_default": (
            "Directory where uv stores downloaded wheels and build cache."
        ),
    },
    {
        "key": "offline",
        "label_key": "uv_setup_offline",
        "label_default": "Offline mode (cache only)",
        "field_type": "BOOLEAN",
        "default_value": False,
        "tooltip_key": "uv_setup_offline_tip",
        "tooltip_default": (
            "Sets UV_OFFLINE=1 so uv installs strictly from local cache without network access."
        ),
    },
    {
        "key": "uv_binary_path",
        "label_key": "uv_setup_binary_path",
        "label_default": "Custom uv executable (optional)",
        "field_type": "FILE_PATH",
        "default_value": "",
        "tooltip_key": "uv_setup_binary_path_tip",
        "tooltip_default": (
            "Leave empty to detect uv automatically from system PATH."
        ),
    },
    {
        "key": "reset_standard_action",
        "label_key": "uv_setup_btn_reset_standard",
        "label_default": "Reset UV to standard mode",
        "field_type": "BUTTON",
        "default_value": "",
        "action_id": "reset_to_standard",
        "tooltip_key": "uv_setup_btn_reset_standard_tip",
        "tooltip_default": (
            "Clears UV_CACHE_DIR and UV_OFFLINE overrides and returns to default uv behavior."
        ),
    },
]

__all__ = [
    "PLUGIN_ID",
    "DISPLAY_NAME",
    "DESCRIPTION",
    "WEBSITE_URL",
    "AUTH_TYPE",
    "CONFIG_SCHEMA",
    "ENV_UV_CACHE_DIR",
    "ENV_UV_OFFLINE",
    "MANAGED_ENV_VARS",
    "UVStateManager",
    "UVRuntimeContext",
    "UVSetupConfig",
    "UVEnvDirective",
    "UVHealthResult",
    "UVStateReport",
    "TargetOS",
    "RunMode",
    "PackageManager",
    "NetworkMode",
    "UVBinaryStatus",
    "UVSetupStatus",
    "UVMessageKey",
    "UVSetupError",
    "UVBinaryUnavailableError",
    "UVCachePathError",
    "UVInvalidContextError",
    "get_state_manager",
    "get_config_schema",
    "evaluate",
    "resolve_env",
    "build_subprocess_env",
    "apply_to_os_environ",
    "health_check",
    "reset_to_standard",
    "resolve_os",
    "find_uv_executable",
    "get_default_uv_cache_dir",
    "format_message",
]

_default_manager = UVStateManager()


def get_state_manager() -> UVStateManager:
    """Return the module-level stateful UVStateManager instance."""
    return _default_manager


def get_config_schema(
    context: Mapping[str, Any] | UVRuntimeContext | None = None,
) -> list[dict[str, Any]]:
    """
    Return UI config schema dynamically based on host context.
    Returns [] when package_manager is 'pip' so host UI renders nothing.
    Hides 'uv_binary_path' when host reports uv_status == UVBinaryStatus.READY.
    """
    schema = copy.deepcopy(CONFIG_SCHEMA)
    if context is not None:
        ctx = UVRuntimeContext.from_dict(context)
        if ctx.package_manager == PackageManager.PIP:
            return []
        if ctx.uv_status == UVBinaryStatus.READY:
            schema = [
                field for field in schema
                if field.get("key") != "uv_binary_path"
            ]
    return schema


def evaluate(
    context: Mapping[str, Any] | UVRuntimeContext | None = None,
    config: Mapping[str, Any] | UVSetupConfig | None = None,
    *,
    verify_binary: bool = True,
    create_cache_dir: bool = True,
    translator: Callable[[str, str], str] | None = None,
    progress_callback: Callable[[str], None] | None = None,
) -> UVStateReport:
    """Evaluate stateful UV configuration and return UVStateReport."""
    return _default_manager.evaluate(
        context=context,
        config=config,
        verify_binary=verify_binary,
        create_cache_dir=create_cache_dir,
        translator=translator,
        progress_callback=progress_callback,
    )


def resolve_env(
    context: Mapping[str, Any] | UVRuntimeContext | None = None,
    config: Mapping[str, Any] | UVSetupConfig | None = None,
    *,
    verify_binary: bool = True,
    translator: Callable[[str, str], str] | None = None,
) -> dict[str, Any]:
    """Return pure dict with UV_CACHE_DIR / UV_OFFLINE set & unset directives."""
    report = evaluate(
        context=context,
        config=config,
        verify_binary=verify_binary,
        translator=translator,
    )
    return report.to_dict()


def build_subprocess_env(
    base_env: Mapping[str, str] | None = None,
    context: Mapping[str, Any] | UVRuntimeContext | None = None,
    config: Mapping[str, Any] | UVSetupConfig | None = None,
    *,
    verify_binary: bool = True,
    translator: Callable[[str, str], str] | None = None,
) -> dict[str, str]:
    """Return a ready-to-use subprocess env dict with UV_* applied or cleaned."""
    return _default_manager.build_subprocess_env(
        base_env=base_env,
        context=context,
        config=config,
        verify_binary=verify_binary,
        translator=translator,
    )


def apply_to_os_environ(
    context: Mapping[str, Any] | UVRuntimeContext | None = None,
    config: Mapping[str, Any] | UVSetupConfig | None = None,
    *,
    verify_binary: bool = True,
    translator: Callable[[str, str], str] | None = None,
) -> UVStateReport:
    """Apply evaluated UV_CACHE_DIR / UV_OFFLINE directly to os.environ."""
    return _default_manager.apply_to_os_environ(
        context=context,
        config=config,
        verify_binary=verify_binary,
        translator=translator,
    )


def health_check(
    context: Mapping[str, Any] | UVRuntimeContext | None = None,
    config: Mapping[str, Any] | UVSetupConfig | None = None,
    *,
    create_cache_dir: bool = False,
    translator: Callable[[str, str], str] | None = None,
) -> UVHealthResult:
    """Check whether uv binary and custom cache directory are operational."""
    return _default_manager.health_check(
        context=context,
        config=config,
        create_cache_dir=create_cache_dir,
        translator=translator,
    )


def reset_to_standard(
    *,
    apply_os_environ: bool = False,
    translator: Callable[[str, str], str] | None = None,
) -> UVStateReport:
    """Reset plugin state and directives to standard uv behavior."""
    return _default_manager.reset_to_standard(
        apply_os_environ=apply_os_environ,
        translator=translator,
    )