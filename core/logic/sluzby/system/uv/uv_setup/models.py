from dataclasses import dataclass, field
from typing import Any, Mapping, MutableMapping

from .enums import NetworkMode, PackageManager, RunMode, TargetOS, UVBinaryStatus, UVSetupStatus
from .platform_utils import (
    resolve_network_mode,
    resolve_os,
    resolve_package_manager,
    resolve_run_mode,
    resolve_uv_binary_status,
)


def _as_bool(value: Any, default: bool = False) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    if isinstance(value, str):
        cleaned = value.strip().lower()
        if cleaned in ("1", "true", "yes", "on"):
            return True
        if cleaned in ("0", "false", "no", "off", ""):
            return False
    return default


@dataclass
class UVRuntimeContext:
    """
    Runtime context passed from host core RAM state:
    - os / target_os
    - run_mode (portable / static)
    - package_manager (uv / pip)
    - network_mode (online / offline)
    - uv_status (unknown / ready / not_found / error)
    - uv_executable / uv_version
    """
    target_os: TargetOS = field(default_factory=resolve_os)
    run_mode: RunMode = RunMode.STATIC
    package_manager: PackageManager = PackageManager.PIP
    network_mode: NetworkMode = NetworkMode.ONLINE
    uv_status: UVBinaryStatus = UVBinaryStatus.UNKNOWN
    uv_executable: str = ""
    uv_version: str = ""

    @classmethod
    def from_dict(cls, data: Mapping[str, Any] | "UVRuntimeContext" | None = None) -> "UVRuntimeContext":
        if isinstance(data, UVRuntimeContext):
            return data
        if not data:
            return cls()

        os_val = data.get("os") if "os" in data else data.get("target_os")
        target_os = resolve_os(os_val)

        if "run_mode" in data:
            run_mode = resolve_run_mode(data["run_mode"])
        elif "mode" in data:
            run_mode = resolve_run_mode(data["mode"])
        elif "portable" in data:
            run_mode = RunMode.PORTABLE if _as_bool(data["portable"]) else RunMode.STATIC
        elif "is_portable" in data:
            run_mode = RunMode.PORTABLE if _as_bool(data["is_portable"]) else RunMode.STATIC
        else:
            run_mode = RunMode.STATIC

        if "package_manager" in data:
            pkg_mgr = resolve_package_manager(data["package_manager"])
        elif "manager" in data:
            pkg_mgr = resolve_package_manager(data["manager"])
        elif "uv" in data:
            pkg_mgr = PackageManager.UV if _as_bool(data["uv"]) else PackageManager.PIP
        else:
            pkg_mgr = PackageManager.PIP

        if "network_mode" in data:
            net_mode = resolve_network_mode(data["network_mode"])
        elif "offline" in data:
            net_mode = NetworkMode.OFFLINE if _as_bool(data["offline"]) else NetworkMode.ONLINE
        elif "inline" in data:
            net_mode = NetworkMode.ONLINE if _as_bool(data["inline"]) else NetworkMode.OFFLINE
        else:
            net_mode = NetworkMode.ONLINE

        if "uv_status" in data:
            uv_status = resolve_uv_binary_status(data["uv_status"])
        elif "uv_state" in data:
            uv_status = resolve_uv_binary_status(data["uv_state"])
        elif "uv_binary_status" in data:
            uv_status = resolve_uv_binary_status(data["uv_binary_status"])
        else:
            uv_status = UVBinaryStatus.UNKNOWN

        uv_executable = ""
        for key in ("uv_executable", "uv_path", "uv_exe"):
            if data.get(key):
                uv_executable = str(data[key]).strip()
                break

        uv_version = str(data.get("uv_version") or "").strip()

        return cls(
            target_os=target_os,
            run_mode=run_mode,
            package_manager=pkg_mgr,
            network_mode=net_mode,
            uv_status=uv_status,
            uv_executable=uv_executable,
            uv_version=uv_version,
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "os": self.target_os.value,
            "run_mode": self.run_mode.value,
            "package_manager": self.package_manager.value,
            "network_mode": self.network_mode.value,
            "uv_status": self.uv_status.value,
            "uv_executable": self.uv_executable,
            "uv_version": self.uv_version,
        }


@dataclass
class UVSetupConfig:
    """User configuration managed by dynamic UI / vault."""
    custom_cache_enabled: bool = False
    cache_dir_path: str = ""
    offline: bool = False
    uv_binary_path: str = ""
    allow_portable_cache: bool = False

    @classmethod
    def from_dict(cls, data: Mapping[str, Any] | "UVSetupConfig" | None = None) -> "UVSetupConfig":
        if isinstance(data, UVSetupConfig):
            return data
        if not data:
            return cls()

        return cls(
            custom_cache_enabled=_as_bool(data.get("custom_cache_enabled"), False),
            cache_dir_path=str(data.get("cache_dir_path") or "").strip(),
            offline=_as_bool(data.get("offline"), False),
            uv_binary_path=str(data.get("uv_binary_path") or "").strip(),
            allow_portable_cache=_as_bool(data.get("allow_portable_cache"), False),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "custom_cache_enabled": self.custom_cache_enabled,
            "cache_dir_path": self.cache_dir_path,
            "offline": self.offline,
            "uv_binary_path": self.uv_binary_path,
            "allow_portable_cache": self.allow_portable_cache,
        }


@dataclass
class UVEnvDirective:
    """
    Dictate-not-parameter directive for uv:
    defines which env variables must be set and which must be removed.
    """
    set_env: dict[str, str] = field(default_factory=dict)
    unset_env: list[str] = field(default_factory=list)

    def apply_to_mapping(self, env: MutableMapping[str, str]) -> None:
        """Mutate an existing environment mapping (e.g. os.environ or subprocess env)."""
        for key in self.unset_env:
            env.pop(key, None)
        for key, value in self.set_env.items():
            env[key] = value

    def build_env(self, base_env: Mapping[str, str] | None = None) -> dict[str, str]:
        """Return a new environment dictionary without mutating the input."""
        merged = dict(base_env) if base_env is not None else {}
        self.apply_to_mapping(merged)
        return merged

    def to_dict(self) -> dict[str, Any]:
        return {
            "set_env": dict(self.set_env),
            "unset_env": list(self.unset_env),
        }


@dataclass
class UVHealthResult:
    """Result of uv binary and cache directory verification."""
    uv_available: bool = False
    uv_executable: str = ""
    uv_version: str = ""
    cache_path_valid: bool = True
    cache_path_resolved: str = ""
    error_message: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "uv_available": self.uv_available,
            "uv_executable": self.uv_executable,
            "uv_version": self.uv_version,
            "cache_path_valid": self.cache_path_valid,
            "cache_path_resolved": self.cache_path_resolved,
            "error_message": self.error_message,
        }


@dataclass
class UVStateReport:
    """Complete stateful evaluation report returned to host application."""
    status: UVSetupStatus
    should_show_ui: bool
    is_uv_active: bool
    is_fallback_active: bool
    custom_cache_active: bool
    offline_active: bool
    active_cache_dir: str = ""
    uv_executable: str = ""
    uv_version: str = ""
    reason_key: str = ""
    message: str = ""
    context: UVRuntimeContext = field(default_factory=UVRuntimeContext)
    config: UVSetupConfig = field(default_factory=UVSetupConfig)
    directive: UVEnvDirective = field(default_factory=UVEnvDirective)

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status.value,
            "should_show_ui": self.should_show_ui,
            "is_uv_active": self.is_uv_active,
            "is_fallback_active": self.is_fallback_active,
            "custom_cache_active": self.custom_cache_active,
            "offline_active": self.offline_active,
            "active_cache_dir": self.active_cache_dir,
            "uv_executable": self.uv_executable,
            "uv_version": self.uv_version,
            "reason_key": self.reason_key,
            "message": self.message,
            "context": self.context.to_dict(),
            "config": self.config.to_dict(),
            "directive": self.directive.to_dict(),
        }