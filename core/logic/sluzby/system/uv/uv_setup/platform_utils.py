from enum import Enum
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

from .enums import NetworkMode, PackageManager, RunMode, TargetOS, UVBinaryStatus


_OS_ALIASES: dict[str, TargetOS] = {
    "win": TargetOS.WINDOWS,
    "win32": TargetOS.WINDOWS,
    "windows": TargetOS.WINDOWS,
    "nt": TargetOS.WINDOWS,
    "lin": TargetOS.LINUX,
    "linux": TargetOS.LINUX,
    "linux2": TargetOS.LINUX,
    "posix": TargetOS.LINUX,
    "mac": TargetOS.MACOS,
    "macos": TargetOS.MACOS,
    "darwin": TargetOS.MACOS,
    "osx": TargetOS.MACOS,
}

_PORTABLE_TRUE_ALIASES = {"portable", "embed", "embedded", "usb", "removable", "true", "1", "yes"}
_STATIC_ALIASES = {"static", "local", "station", "workstation", "installed", "false", "0", "no"}
_OFFLINE_ALIASES = {"offline", "cache_only", "local_only", "true", "1", "yes"}
_ONLINE_ALIASES = {"online", "inline", "network", "false", "0", "no"}
_UV_READY_ALIASES = {
    "ready",
    "available",
    "found",
    "installed",
    "ok",
    "bundled",
    "active_venv",
    "standalone",
    "system_path",
}
_UV_NOT_FOUND_ALIASES = {"not_found", "notfound", "missing", "unavailable", "absent"}
_UV_ERROR_ALIASES = {"error", "failed", "broken", "invalid"}
_UV_UNKNOWN_ALIASES = {"unknown", "unset", ""}


def detect_host_os() -> TargetOS:
    """Internal fallback OS detection via sys.platform."""
    plat = sys.platform.lower()
    if plat.startswith("win"):
        return TargetOS.WINDOWS
    if plat == "darwin":
        return TargetOS.MACOS
    return TargetOS.LINUX


def resolve_os(os_hint: str | TargetOS | None = None) -> TargetOS:
    """Resolve target OS from optional host hint or fall back to sys.platform."""
    if isinstance(os_hint, TargetOS):
        return os_hint

    if isinstance(os_hint, str):
        cleaned = os_hint.strip().lower()
        if cleaned in _OS_ALIASES:
            return _OS_ALIASES[cleaned]

    return detect_host_os()


def is_windows(target_os: TargetOS | str | None = None) -> bool:
    return resolve_os(target_os) == TargetOS.WINDOWS


def resolve_run_mode(value: Any) -> RunMode:
    """Resolve portable vs static runtime mode."""
    if isinstance(value, RunMode):
        return value
    if isinstance(value, bool):
        return RunMode.PORTABLE if value else RunMode.STATIC
    if isinstance(value, str):
        cleaned = value.strip().lower()
        if cleaned in _PORTABLE_TRUE_ALIASES:
            return RunMode.PORTABLE
        if cleaned in _STATIC_ALIASES:
            return RunMode.STATIC
    return RunMode.STATIC


def resolve_package_manager(value: Any) -> PackageManager:
    """Resolve selected package manager ('uv' or 'pip')."""
    if isinstance(value, PackageManager):
        return value
    if isinstance(value, str):
        cleaned = value.strip().lower()
        if cleaned == "pip":
            return PackageManager.PIP
        if cleaned == "uv":
            return PackageManager.UV
    return PackageManager.PIP


def resolve_network_mode(value: Any) -> NetworkMode:
    """Resolve offline vs online/inline mode."""
    if isinstance(value, NetworkMode):
        return value
    if isinstance(value, bool):
        return NetworkMode.OFFLINE if value else NetworkMode.ONLINE
    if isinstance(value, str):
        cleaned = value.strip().lower()
        if cleaned in _OFFLINE_ALIASES:
            return NetworkMode.OFFLINE
        if cleaned in _ONLINE_ALIASES:
            return NetworkMode.ONLINE
    return NetworkMode.ONLINE


def resolve_uv_binary_status(value: Any) -> UVBinaryStatus:
    """Resolve host-provided UV binary state into UVBinaryStatus enum."""
    if isinstance(value, UVBinaryStatus):
        return value
    if isinstance(value, Enum):
        for candidate in (getattr(value, "value", None), getattr(value, "name", None)):
            if isinstance(candidate, str):
                resolved = resolve_uv_binary_status(candidate)
                if resolved != UVBinaryStatus.UNKNOWN:
                    return resolved
        return UVBinaryStatus.UNKNOWN
    if isinstance(value, str):
        cleaned = value.strip().lower()
        if cleaned in _UV_READY_ALIASES:
            return UVBinaryStatus.READY
        if cleaned in _UV_NOT_FOUND_ALIASES:
            return UVBinaryStatus.NOT_FOUND
        if cleaned in _UV_ERROR_ALIASES:
            return UVBinaryStatus.ERROR
        if cleaned in _UV_UNKNOWN_ALIASES:
            return UVBinaryStatus.UNKNOWN
    return UVBinaryStatus.UNKNOWN


def get_default_uv_cache_dir(target_os: TargetOS | str | None = None) -> str:
    """Return the standard OS-specific cache directory used by uv."""
    resolved = resolve_os(target_os)
    if resolved == TargetOS.WINDOWS:
        local_appdata = os.environ.get("LOCALAPPDATA")
        if local_appdata:
            return str(Path(local_appdata) / "uv" / "cache")
        return str(Path.home() / "AppData" / "Local" / "uv" / "cache")

    if resolved == TargetOS.MACOS:
        return str(Path.home() / "Library" / "Caches" / "uv")

    xdg_cache = os.environ.get("XDG_CACHE_HOME")
    base = Path(xdg_cache) if xdg_cache else (Path.home() / ".cache")
    return str(base / "uv")


def is_executable_binary(file_path: str, target_os: TargetOS | str | None = None) -> bool:
    """Check whether file_path points to an executable uv binary."""
    if not file_path or not os.path.isfile(file_path):
        return False

    if is_windows(target_os):
        return file_path.lower().endswith((".exe", ".cmd", ".bat"))

    return os.access(file_path, os.X_OK)


def find_uv_executable(
    explicit_path: str = "",
    target_os: TargetOS | str | None = None,
) -> str:
    """
    Locate the uv executable:
    1. Explicit path if provided
    2. System PATH (shutil.which)
    3. Common user/system uv installation paths
    """
    resolved_os = resolve_os(target_os)
    cleaned_explicit = (explicit_path or "").strip()

    if cleaned_explicit:
        abs_explicit = os.path.abspath(os.path.expanduser(cleaned_explicit))
        if is_executable_binary(abs_explicit, resolved_os):
            return abs_explicit
        return ""

    bin_name = "uv.exe" if resolved_os == TargetOS.WINDOWS else "uv"
    on_path = shutil.which("uv") or shutil.which(bin_name)
    if on_path and is_executable_binary(on_path, resolved_os):
        return os.path.abspath(on_path)

    home = Path.home()
    if resolved_os == TargetOS.WINDOWS:
        candidates = [
            home / ".local" / "bin" / "uv.exe",
            home / ".cargo" / "bin" / "uv.exe",
        ]
        local_appdata = os.environ.get("LOCALAPPDATA")
        if local_appdata:
            candidates.append(Path(local_appdata) / "Programs" / "uv" / "uv.exe")
    elif resolved_os == TargetOS.MACOS:
        candidates = [
            home / ".local" / "bin" / "uv",
            home / ".cargo" / "bin" / "uv",
            Path("/opt/homebrew/bin/uv"),
            Path("/usr/local/bin/uv"),
        ]
    else:
        candidates = [
            home / ".local" / "bin" / "uv",
            home / ".cargo" / "bin" / "uv",
            Path("/usr/local/bin/uv"),
            Path("/usr/bin/uv"),
        ]

    for candidate in candidates:
        cand_str = str(candidate)
        if is_executable_binary(cand_str, resolved_os):
            return os.path.abspath(cand_str)

    return ""


def probe_uv_version(uv_executable: str, timeout: float = 3.0) -> tuple[bool, str, str]:
    """
    Run `uv --version` to verify the binary is functional.
    Returns (is_ok, version_string, error_message).
    """
    if not uv_executable or not os.path.isfile(uv_executable):
        return False, "", "Executable does not exist."

    creation_flags = (
        getattr(subprocess, "CREATE_NO_WINDOW", 0)
        if sys.platform == "win32"
        else 0
    )

    try:
        proc = subprocess.run(
            [uv_executable, "--version"],
            capture_output=True,
            text=True,
            timeout=timeout,
            creationflags=creation_flags,
            encoding="utf-8",
            errors="replace",
        )
        if proc.returncode != 0:
            err = (proc.stderr or proc.stdout or "").strip() or f"exit code {proc.returncode}"
            return False, "", err

        ver = (proc.stdout or "").strip()
        return True, ver, ""
    except subprocess.TimeoutExpired:
        return False, "", "Timed out while checking uv binary."
    except OSError as exc:
        return False, "", str(exc)


def validate_writable_directory(
    dir_path: str,
    create_if_missing: bool = True,
    target_os: TargetOS | str | None = None,
) -> tuple[bool, str, str]:
    """
    Validate that dir_path exists (or can be created) and is writable.
    Returns (is_valid, resolved_abs_path, error_message).
    """
    raw = (dir_path or "").strip()
    if not raw:
        return False, "", "Empty path."

    try:
        expanded = os.path.expanduser(raw)
        abs_path = os.path.abspath(expanded)

        if is_windows(target_os):
            drive, _ = os.path.splitdrive(abs_path)
            if drive and not os.path.exists(drive + os.sep):
                return False, "", f"Drive '{drive}' is not available."

        if os.path.exists(abs_path):
            if not os.path.isdir(abs_path):
                return False, "", f"Path exists and is not a directory: '{abs_path}'"
        else:
            if not create_if_missing:
                return False, "", f"Directory does not exist: '{abs_path}'"
            os.makedirs(abs_path, exist_ok=True)

        # Real write probe to avoid false positives from read-only mounts/ACLs
        fd, probe_file = tempfile.mkstemp(prefix=".uv_probe_", dir=abs_path)
        try:
            os.close(fd)
        finally:
            if os.path.exists(probe_file):
                os.remove(probe_file)

        return True, abs_path, ""
    except OSError as exc:
        return False, "", str(exc)