import json
import subprocess
import sys
from pathlib import Path
from typing import Callable, Any

from .commands import OSVCommandDispatcher
from .enums import (
    OSVCommand,
    OSVFormat,
    OSVVerbosity,
    ScanStatus,
    SeverityLevel,
    TargetOS,
)
from .exceptions import (
    OSVAPIError,
    OSVBinaryNotFoundError,
    OSVCommandError,
    OSVConnectionError,
    OSVDatabaseNotFoundError,
    OSVExecutionError,
    OSVInputError,
    OSVParseError,
    OSVScanError,
    OSVTimeoutError,
)
from .messages import OSVMessageKey, format_message
from .models import PackageScanResult, ScanReport, VulnerabilityRecord
from .offline import OSVOfflineClient
from .online import OSVOnlineClient
from .parser import build_scan_report
from .platform_utils import get_venv_python_executable, resolve_os

# =========================================================================
# VENVHUB DUCK-TYPING METADÁTA (Čistý slovník bez závislosti na VenvHube)
# =========================================================================
PLUGIN_ID = "osv"
DISPLAY_NAME = "OSV.dev Vulnerability DB"
DESCRIPTION = "Open Source Vulnerabilities databáza (Google / OpenSSF)."
WEBSITE_URL = "https://osv.dev"
AUTH_TYPE = "NONE"

CONFIG_SCHEMA = [
    {
        "key": "offline",
        "label_key": "sec_osv_offline",
        "label_default": "Offline režim (lokálna DB)",
        "field_type": "BOOLEAN",
        "default_value": False,
        "tooltip_key": "sec_osv_offline_tip",
        "tooltip_default": "Umožňuje audit bez pripojenia k internetu pomocou lokálnej databázy."
    },
    {
        "key": "binary_path",
        "label_key": "sec_osv_bin_path",
        "label_default": "Cesta k osv-scanner binárke",
        "field_type": "FILE_PATH",
        "default_value": "",
        "tooltip_key": "sec_osv_bin_tip",
        "tooltip_default": "Vyberte spustiteľný súbor osv-scanner (napr. osv-scanner.exe)."
    },
    {
        "key": "db_path",
        "label_key": "sec_osv_db_path",
        "label_default": "Cesta k lokálnej databáze (all.zip)",
        "field_type": "DIR_PATH",
        "default_value": "",
        "tooltip_key": "sec_osv_db_tip",
        "tooltip_default": "Priečinok obsahujúci archív all.zip stiahnutý z osv.dev."
    }
]

__all__ = [
    "PLUGIN_ID",
    "DISPLAY_NAME",
    "DESCRIPTION",
    "WEBSITE_URL",
    "AUTH_TYPE",
    "CONFIG_SCHEMA",
    "scan_packages",
    "scan_requirements",
    "scan_venv",
    "resolve_os",
    "format_message",
    "OSVOnlineClient",
    "OSVOfflineClient",
    "OSVCommandDispatcher",
    "ScanReport",
    "PackageScanResult",
    "VulnerabilityRecord",
    "TargetOS",
    "SeverityLevel",
    "ScanStatus",
    "OSVCommand",
    "OSVFormat",
    "OSVVerbosity",
    "OSVMessageKey",
    "OSVScanError",
    "OSVConnectionError",
    "OSVTimeoutError",
    "OSVAPIError",
    "OSVBinaryNotFoundError",
    "OSVDatabaseNotFoundError",
    "OSVCommandError",
    "OSVExecutionError",
    "OSVParseError",
    "OSVInputError",
]


def _emit_progress(
    callback: Callable[[str], None] | None,
    key: OSVMessageKey,
    translator: Callable[[str, str], str] | None = None,
    **kwargs: Any,
) -> None:
    if callback:
        callback(format_message(key, translator=translator, **kwargs))


def scan_packages(
    packages: list[tuple[str, str]],
    *,
    offline: bool = False,
    binary_path: str = "",
    db_path: str = "",
    extra_args: str = "",
    ecosystem: str = "PyPI",
    target_os: TargetOS | str | None = None,
    progress_callback: Callable[[str], None] | None = None,
    translator: Callable[[str, str], str] | None = None,
    raise_on_error: bool = True,
    **_kwargs: Any,  # Bezpečne pohltí dodatočné parametre z konfigurácie
) -> ScanReport:
    """
    Scan a list of (package_name, version) tuples against OSV.dev.
    Uses online REST API by default, or local osv-scanner when offline=True.
    """
    clean_packages = [
        (str(name).strip(), str(ver).strip())
        for name, ver in packages
        if str(name).strip() and str(ver).strip()
    ]

    if not clean_packages:
        err_msg = (
            format_message(OSVMessageKey.ERR_NO_PACKAGES, translator=translator)
            if not raise_on_error
            else ""
        )
        return ScanReport(
            status=ScanStatus.NO_PACKAGES,
            total_scanned=0,
            vulnerable_count=0,
            error_message=err_msg,
        )

    try:
        if offline:
            _emit_progress(
                progress_callback,
                OSVMessageKey.LOG_OFFLINE_START,
                translator=translator,
                count=len(clean_packages),
            )
            results = OSVOfflineClient.run_offline_scan(
                packages=clean_packages,
                binary_path=binary_path,
                db_cache_dir=db_path,
                extra_args=extra_args,
                ecosystem=ecosystem,
                target_os=target_os,
            )
        else:
            _emit_progress(
                progress_callback,
                OSVMessageKey.LOG_SENDING,
                translator=translator,
                count=len(clean_packages),
            )
            results = OSVOnlineClient.query_packages_batch(
                clean_packages,
                ecosystem=ecosystem,
            )

        _emit_progress(progress_callback, OSVMessageKey.LOG_DONE, translator=translator)
        return build_scan_report(results)

    except OSVScanError as err:
        if raise_on_error:
            raise
        return ScanReport(
            status=ScanStatus.ERROR,
            total_scanned=len(clean_packages),
            vulnerable_count=0,
            error_message=err.format_message(translator=translator),
        )


def scan_requirements(
    file_path: str,
    *,
    offline: bool = False,
    binary_path: str = "",
    db_path: str = "",
    extra_args: str = "",
    target_os: TargetOS | str | None = None,
    progress_callback: Callable[[str], None] | None = None,
    translator: Callable[[str, str], str] | None = None,
    raise_on_error: bool = True,
    **_kwargs: Any,
) -> ScanReport:
    """Parse pinned packages (name==version) from a requirements.txt file and scan them."""
    req_file = Path(file_path)
    if not req_file.is_file():
        err = OSVInputError(OSVMessageKey.ERR_FILE_NOT_FOUND, path=file_path)
        if raise_on_error:
            raise err
        return ScanReport(
            status=ScanStatus.ERROR,
            error_message=err.format_message(translator=translator),
        )

    packages: list[tuple[str, str]] = []
    for raw_line in req_file.read_text(encoding="utf-8-sig").splitlines():
        line = raw_line.split("#", 1)[0].split(";", 1)[0].strip()
        if not line or line.startswith(("-", "--")):
            continue

        for sep in ("===", "=="):
            if sep in line:
                name, ver = line.split(sep, 1)
                name = name.split("[", 1)[0].strip()
                ver = ver.strip()
                if name and ver:
                    packages.append((name, ver))
                break

    return scan_packages(
        packages,
        offline=offline,
        binary_path=binary_path,
        db_path=db_path,
        extra_args=extra_args,
        target_os=target_os,
        progress_callback=progress_callback,
        translator=translator,
        raise_on_error=raise_on_error,
        **_kwargs,
    )


def scan_venv(
    venv_path: str,
    *,
    offline: bool = False,
    binary_path: str = "",
    db_path: str = "",
    extra_args: str = "",
    target_os: TargetOS | str | None = None,
    progress_callback: Callable[[str], None] | None = None,
    translator: Callable[[str, str], str] | None = None,
    raise_on_error: bool = True,
    **_kwargs: Any,
) -> ScanReport:
    """Inspect installed packages in a virtual environment and scan them against OSV.dev."""
    python_exe = get_venv_python_executable(venv_path, target_os=target_os)
    if not python_exe:
        err = OSVInputError(OSVMessageKey.ERR_VENV_NOT_FOUND, path=venv_path)
        if raise_on_error:
            raise err
        return ScanReport(
            status=ScanStatus.ERROR,
            error_message=err.format_message(translator=translator),
        )

    _emit_progress(
        progress_callback,
        OSVMessageKey.LOG_LOADING_PACKAGES,
        translator=translator,
    )

    probe_script = (
        "import importlib.metadata, json; "
        "print(json.dumps(["
        "(d.metadata.get('Name', ''), d.version) "
        "for d in importlib.metadata.distributions() "
        "if d.metadata.get('Name') and d.version"
        "]))"
    )

    creation_flags = (
        getattr(subprocess, "CREATE_NO_WINDOW", 0)
        if sys.platform == "win32"
        else 0
    )

    try:
        proc = subprocess.run(
            [python_exe, "-c", probe_script],
            capture_output=True,
            text=True,
            creationflags=creation_flags,
            encoding="utf-8",
            errors="replace",
        )
        if proc.returncode != 0:
            raise OSVExecutionError(proc.returncode, proc.stderr.strip() or proc.stdout.strip())
        raw_list = json.loads(proc.stdout.strip() or "[]")
        packages = [(str(name), str(ver)) for name, ver in raw_list]
    except OSVScanError as err:
        if raise_on_error:
            raise
        return ScanReport(
            status=ScanStatus.ERROR,
            error_message=err.format_message(translator=translator),
        )
    except Exception as ex:
        err = OSVScanError(OSVMessageKey.ERR_UNEXPECTED, error=str(ex))
        if raise_on_error:
            raise err from ex
        return ScanReport(
            status=ScanStatus.ERROR,
            error_message=err.format_message(translator=translator),
        )

    return scan_packages(
        packages,
        offline=offline,
        binary_path=binary_path,
        db_path=db_path,
        extra_args=extra_args,
        target_os=target_os,
        progress_callback=progress_callback,
        translator=translator,
        raise_on_error=raise_on_error,
        **_kwargs,
    )