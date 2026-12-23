import os
import sys
from pathlib import Path
from .enums import TargetOS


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


def detect_host_os() -> TargetOS:
    """Internal fallback OS detection via sys.platform."""
    plat = sys.platform.lower()
    if plat.startswith("win"):
        return TargetOS.WINDOWS
    if plat == "darwin":
        return TargetOS.MACOS
    return TargetOS.LINUX


def resolve_os(os_hint: str | TargetOS | None = None) -> TargetOS:
    """
    Resolve target OS from an optional hint provided by a host application.
    Falls back to internal sys.platform detection if os_hint is None or unknown.
    """
    if isinstance(os_hint, TargetOS):
        return os_hint

    if isinstance(os_hint, str):
        cleaned = os_hint.strip().lower()
        if cleaned in _OS_ALIASES:
            return _OS_ALIASES[cleaned]

    return detect_host_os()


def is_windows(target_os: TargetOS | str | None = None) -> bool:
    return resolve_os(target_os) == TargetOS.WINDOWS


def get_system_cache_dirs(target_os: TargetOS | str | None = None) -> list[str]:
    """Return platform-specific local cache directories used by osv-scanner/osv-scalibr."""
    resolved = resolve_os(target_os)
    dirs: list[str] = []

    if resolved == TargetOS.WINDOWS:
        local_appdata = os.environ.get("LOCALAPPDATA")
        if local_appdata:
            dirs.append(local_appdata)
    elif resolved == TargetOS.MACOS:
        dirs.append(str(Path.home() / "Library" / "Caches"))
        xdg = os.environ.get("XDG_CACHE_HOME")
        if xdg:
            dirs.append(xdg)
    else:  # Linux
        xdg = os.environ.get("XDG_CACHE_HOME")
        dirs.append(xdg if xdg else str(Path.home() / ".cache"))

    return dirs


def is_executable_binary(file_path: str, target_os: TargetOS | str | None = None) -> bool:
    """Check whether file_path is a valid executable binary for the target OS."""
    if not file_path or not os.path.isfile(file_path):
        return False

    if is_windows(target_os):
        return file_path.lower().endswith(".exe")

    return os.access(file_path, os.X_OK) or not file_path.lower().endswith(".exe")


def get_venv_python_executable(venv_path: str, target_os: TargetOS | str | None = None) -> str:
    """Locate the Python executable inside a virtual environment for the given OS."""
    resolved = resolve_os(target_os)
    base = Path(venv_path)

    if resolved == TargetOS.WINDOWS:
        candidates = [
            base / "Scripts" / "python.exe",
            base / "python.exe",
        ]
    else:
        candidates = [
            base / "bin" / "python3",
            base / "bin" / "python",
        ]

    for candidate in candidates:
        if candidate.is_file():
            return str(candidate)

    return ""