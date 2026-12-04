#----------------------------------------------------
# Súbor: core/logic/sluzby/security/providers/osv/osv_offline_client.py
# Nízkoúrovňový offline spúšťač nástroja osv-scanner.
# Plne riadený cez OSVCommandDispatcher a OSVCommand Enum.
#----------------------------------------------------

import os
import sys
import json
import shutil
import tempfile
import subprocess
from typing import Any

from core.logic.sluzby.language_bridge import LanguageBridge
from .osv_enum import OSVCommand, OSVFormat
from .osv_commands import OSVCommandDispatcher
from .osv_models import (
    VulnerabilityRecord,
    SeverityLevel,
    PackageScanResult,
    ScanStatus
)


class OSVOfflineClient:
    """Spúšťa lokálnu binárku osv-scanner s parametrami poskladanými cez dispečer."""

    @classmethod
    def run_offline_scan(
        cls,
        packages: list[tuple[str, str]],
        binary_path: str,
        db_cache_dir: str,
        extra_args: str = ""
    ) -> tuple[bool, list[PackageScanResult] | str]:
        """
        Vykoná offline audit balíčkov.
        Vracia: (True, [PackageScanResult, ...]) alebo (False, "Chybová správa").
        """
        if not packages:
            return True, []

        # 1. Overenie existencie binárky
        if not binary_path or not os.path.isfile(binary_path):
            err = LanguageBridge.translate(
                "osv_err_binary_not_found",
                "Spustiteľný súbor nástroja OSV-Scanner nebol nájdený na ceste: '{0}'"
            ).format(binary_path)
            return False, err

        # 2. Príprava prostredia offline databázy
        cache_root = cls._prepare_cache_environment(db_cache_dir)
        if not cache_root:
            err = LanguageBridge.translate(
                "osv_err_db_not_found",
                "V zadanom priečinku '{0}' sa nenašiel súbor offline databázy 'all.zip'."
            ).format(db_cache_dir)
            return False, err

        # 3. Vytvorenie dočasného requirements.txt s okamžitým zápisom na disk
        temp_req_path = ""
        try:
            with tempfile.NamedTemporaryFile(mode="w", suffix="_requirements.txt", delete=False, encoding="utf-8") as f:
                temp_req_path = f.name
                for name, ver in packages:
                    f.write(f"{name}=={ver}\n")
                
                f.flush()
                os.fsync(f.fileno())

            # 4. Príprava prostredia procesu
            env = os.environ.copy()
            env["OSV_SCANNER_LOCAL_DB_CACHE_DIRECTORY"] = cache_root
            env["OSV_SCALIBR_LOCAL_DB_CACHE_DIRECTORY"] = cache_root
            # Vynútenie UTC zabráni pádu stacku pri volaní časových zón vo Windows
            env["TZ"] = "UTC"

            # 5. Zostavenie príkazu cez DISPEČER a ENUM
            dispatcher = OSVCommandDispatcher(binary_path)
            cmd = dispatcher.get(
                OSVCommand.SCAN_REQUIREMENTS,
                file_path=temp_req_path,
                offline=True,
                format=OSVFormat.JSON,
                extra_args=extra_args
            )

            # Potlačenie bliknutia čiernej konzoly na Windows
            creation_flags = 0
            if sys.platform == "win32":
                creation_flags = subprocess.CREATE_NO_WINDOW

            # 6. Spustenie procesu
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                env=env,
                creationflags=creation_flags,
                encoding="utf-8",
                errors="replace"
            )

            # OSV-scanner vracia 0 (čisté) alebo 1 (našiel zraniteľnosti)
            if proc.returncode not in (0, 1):
                raw_err = proc.stderr.strip() or proc.stdout.strip()
                err = LanguageBridge.translate(
                    "osv_err_cli_failed",
                    "OSV-Scanner zlyhal s kódom {0}: {1}"
                ).format(proc.returncode, raw_err)
                return False, err

            # 7. Spracovanie JSON výstupu
            stdout_text = proc.stdout.strip()
            if not stdout_text:
                return True, cls._build_all_safe_results(packages)

            try:
                data = json.loads(stdout_text)
            except Exception as e:
                err = LanguageBridge.translate(
                    "osv_err_invalid_json",
                    "Nepodarilo sa rozparsovať výstup z OSV-Scanneru: {0}"
                ).format(str(e))
                return False, err

            parsed_results = cls._parse_osv_scanner_json(data, packages)
            return True, parsed_results

        except Exception as ex:
            err = LanguageBridge.translate(
                "osv_err_offline_exec",
                "Chyba pri spúšťaní offline auditu: {0}"
            ).format(str(ex))
            return False, err

        finally:
            if temp_req_path and os.path.exists(temp_req_path):
                try:
                    os.remove(temp_req_path)
                except OSError:
                    pass

    @classmethod
    def _prepare_cache_environment(cls, search_dir: str) -> str:
        """Nájde all.zip a pripraví koreňový priečinok vyrovnávacej pamäte."""
        if not search_dir or not os.path.exists(search_dir):
            return ""

        found_zip = None
        for root, _, files in os.walk(search_dir):
            for f in files:
                if f.lower() == "all.zip":
                    found_zip = os.path.abspath(os.path.join(root, f))
                    break
            if found_zip:
                break

        if not found_zip:
            return ""

        cur_dir = os.path.dirname(found_zip)
        parent_dir = os.path.dirname(cur_dir)
        
        if os.path.basename(parent_dir).lower() in ("osv-scanner", "osv-scalibr"):
            cache_root = os.path.dirname(parent_dir)
        else:
            cache_root = parent_dir

        for engine_folder in ("osv-scanner", "osv-scalibr"):
            target_pypi = os.path.join(cache_root, engine_folder, "PyPI")
            target_zip = os.path.join(target_pypi, "all.zip")
            if not os.path.exists(target_zip):
                try:
                    os.makedirs(target_pypi, exist_ok=True)
                    try:
                        os.link(found_zip, target_zip)
                    except Exception:
                        shutil.copyfile(found_zip, target_zip)
                except Exception:
                    pass

        local_appdata = os.environ.get("LOCALAPPDATA")
        if local_appdata:
            for engine_folder in ("osv-scalibr", "osv-scanner"):
                appdata_pypi = os.path.join(local_appdata, engine_folder, "PyPI")
                appdata_zip = os.path.join(appdata_pypi, "all.zip")
                if not os.path.exists(appdata_zip):
                    try:
                        os.makedirs(appdata_pypi, exist_ok=True)
                        try:
                            os.link(found_zip, appdata_zip)
                        except Exception:
                            shutil.copyfile(found_zip, appdata_zip)
                    except Exception:
                        pass

        return cache_root

    @classmethod
    def _parse_osv_scanner_json(
        cls,
        json_data: dict[str, Any],
        requested_packages: list[tuple[str, str]]
    ) -> list[PackageScanResult]:
        """Rozparsuje JSON strom z osv-scanneru do našich modelov."""
        results_map: dict[str, list[VulnerabilityRecord]] = {
            name.lower(): [] for name, _ in requested_packages
        }

        for res_block in json_data.get("results", []):
            for pkg_block in res_block.get("packages", []):
                pkg_info = pkg_block.get("package", {})
                pkg_name = pkg_info.get("name", "").lower()

                vulns = []
                for v in pkg_block.get("vulnerabilities", []):
                    vuln_id = v.get("id", "UNKNOWN")
                    summary = v.get("summary") or v.get("details", "")
                    summary = " ".join(summary.split()) if summary else ""

                    aliases = v.get("aliases", [])
                    cve_id = next((a for a in aliases if a.upper().startswith("CVE-")), "")

                    severity = cls._extract_severity(v)
                    details_url = f"https://osv.dev/vulnerability/{vuln_id}"

                    fixed_version = ""
                    for affected in v.get("affected", []):
                        for pkg_range in affected.get("ranges", []):
                            for event in pkg_range.get("events", []):
                                if "fixed" in event:
                                    fixed_version = event["fixed"]
                                    break
                            if fixed_version:
                                break
                        if fixed_version:
                            break

                    vulns.append(VulnerabilityRecord(
                        vuln_id=vuln_id,
                        cve_id=cve_id,
                        severity=severity,
                        summary=summary,
                        fixed_version=fixed_version,
                        details_url=details_url
                    ))

                if pkg_name in results_map:
                    results_map[pkg_name].extend(vulns)

        final_results = []
        for pkg_name, pkg_version in requested_packages:
            vuln_records = results_map.get(pkg_name.lower(), [])
            status = ScanStatus.VULNERABLE if vuln_records else ScanStatus.SAFE
            final_results.append(
                PackageScanResult(
                    package_name=pkg_name,
                    installed_version=pkg_version,
                    status=status,
                    vulnerabilities=vuln_records
                )
            )

        return final_results

    @staticmethod
    def _build_all_safe_results(packages: list[tuple[str, str]]) -> list[PackageScanResult]:
        return [
            PackageScanResult(
                package_name=name,
                installed_version=ver,
                status=ScanStatus.SAFE,
                vulnerabilities=[]
            )
            for name, ver in packages
        ]

    @staticmethod
    def _extract_severity(v_data: dict[str, Any]) -> SeverityLevel:
        db_spec = v_data.get("database_specific", {})
        if isinstance(db_spec, dict):
            raw = str(db_spec.get("severity", "")).upper()
            if raw in ("CRITICAL", "HIGH", "LOW"):
                return SeverityLevel(raw)
            if raw in ("MODERATE", "MEDIUM"):
                return SeverityLevel.MEDIUM

        for sev in v_data.get("severity", []):
            score_str = str(sev.get("score", "")).strip()
            try:
                val = float(score_str)
                if val >= 9.0: return SeverityLevel.CRITICAL
                if val >= 7.0: return SeverityLevel.HIGH
                if val >= 4.0: return SeverityLevel.MEDIUM
                if val > 0.0: return SeverityLevel.LOW
            except ValueError:
                pass

        return SeverityLevel.UNKNOWN