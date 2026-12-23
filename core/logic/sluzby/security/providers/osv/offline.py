import json
import os
import shutil
import subprocess
import sys
import tempfile

from .commands import OSVCommandDispatcher
from .enums import OSVCommand, OSVFormat, TargetOS
from .exceptions import (
    OSVBinaryNotFoundError,
    OSVDatabaseNotFoundError,
    OSVExecutionError,
    OSVParseError,
    OSVScanError,
)
from .messages import OSVMessageKey
from .models import PackageScanResult
from .parser import build_safe_results, parse_osv_scanner_json
from .platform_utils import get_system_cache_dirs, is_executable_binary, resolve_os


class OSVOfflineClient:
    """Runs the local osv-scanner CLI binary in offline mode."""

    DEFAULT_ECOSYSTEM = "PyPI"

    @classmethod
    def run_offline_scan(
        cls,
        packages: list[tuple[str, str]],
        binary_path: str,
        db_cache_dir: str,
        extra_args: str = "",
        ecosystem: str = DEFAULT_ECOSYSTEM,
        target_os: TargetOS | str | None = None,
    ) -> list[PackageScanResult]:
        """Run an offline vulnerability scan against a local all.zip OSV database."""
        if not packages:
            return []

        resolved_os = resolve_os(target_os)

        if not is_executable_binary(binary_path, resolved_os):
            raise OSVBinaryNotFoundError(binary_path)

        cache_root = cls._prepare_cache_environment(
            db_cache_dir,
            ecosystem=ecosystem,
            target_os=resolved_os,
        )
        if not cache_root:
            raise OSVDatabaseNotFoundError(db_cache_dir)

        temp_req_path = ""
        try:
            with tempfile.NamedTemporaryFile(
                mode="w",
                suffix="_requirements.txt",
                delete=False,
                encoding="utf-8",
            ) as tmp_file:
                temp_req_path = tmp_file.name
                for name, ver in packages:
                    tmp_file.write(f"{name.strip()}=={ver.strip()}\n")
                tmp_file.flush()
                os.fsync(tmp_file.fileno())

            env = os.environ.copy()
            env["OSV_SCANNER_LOCAL_DB_CACHE_DIRECTORY"] = cache_root
            env["OSV_SCALIBR_LOCAL_DB_CACHE_DIRECTORY"] = cache_root
            env["TZ"] = "UTC"

            dispatcher = OSVCommandDispatcher(binary_path, target_os=resolved_os)
            cmd = dispatcher.get(
                OSVCommand.SCAN_REQUIREMENTS,
                file_path=temp_req_path,
                offline=True,
                format=OSVFormat.JSON,
                extra_args=extra_args,
            )

            creation_flags = (
                getattr(subprocess, "CREATE_NO_WINDOW", 0)
                if sys.platform == "win32"
                else 0
            )

            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                env=env,
                creationflags=creation_flags,
                encoding="utf-8",
                errors="replace",
            )

            # osv-scanner returns 0 (clean) or 1 (vulnerabilities found)
            if proc.returncode not in (0, 1):
                raw_err = proc.stderr.strip() or proc.stdout.strip()
                raise OSVExecutionError(proc.returncode, raw_err)

            stdout_text = proc.stdout.strip()
            if not stdout_text:
                return build_safe_results(packages)

            try:
                data = json.loads(stdout_text)
            except json.JSONDecodeError as e:
                raise OSVParseError(str(e)) from e

            return parse_osv_scanner_json(data, packages)

        except OSVScanError:
            raise
        except Exception as ex:
            raise OSVScanError(OSVMessageKey.ERR_OFFLINE_EXEC, error=str(ex)) from ex
        finally:
            if temp_req_path and os.path.exists(temp_req_path):
                try:
                    os.remove(temp_req_path)
                except OSError:
                    pass

    @classmethod
    def _prepare_cache_environment(
        cls,
        search_dir: str,
        ecosystem: str,
        target_os: TargetOS,
    ) -> str:
        """Locate all.zip and ensure expected cache structure for osv-scanner/osv-scalibr."""
        if not search_dir or not os.path.isdir(search_dir):
            return ""

        found_zip = ""
        for root, _, files in os.walk(search_dir):
            for filename in files:
                if filename.lower() == "all.zip":
                    found_zip = os.path.abspath(os.path.join(root, filename))
                    break
            if found_zip:
                break

        if not found_zip:
            return ""

        cur_dir = os.path.dirname(found_zip)
        if os.path.basename(cur_dir).lower() == ecosystem.lower():
            parent_dir = os.path.dirname(cur_dir)
            if os.path.basename(parent_dir).lower() in ("osv-scanner", "osv-scalibr"):
                cache_root = os.path.dirname(parent_dir)
            else:
                cache_root = parent_dir
        else:
            cache_root = cur_dir

        target_roots = [cache_root, *get_system_cache_dirs(target_os)]
        for root_dir in target_roots:
            for engine_folder in ("osv-scanner", "osv-scalibr"):
                target_eco_dir = os.path.join(root_dir, engine_folder, ecosystem)
                target_zip = os.path.join(target_eco_dir, "all.zip")
                if not os.path.exists(target_zip):
                    try:
                        os.makedirs(target_eco_dir, exist_ok=True)
                        try:
                            os.link(found_zip, target_zip)
                        except OSError:
                            shutil.copyfile(found_zip, target_zip)
                    except OSError:
                        pass

        return cache_root