#----------------------------------------------------
# Súbor: core/logic/sluzby/security/security_worker.py
# Autonómny bezpečnostný worker pre VenvHub.
# Podporuje unifikované knižnice (ScanReport/List) aj starší Dict formát.
#----------------------------------------------------

import os
import traceback
from typing import Optional, Any
from PyQt6.QtCore import QThread, pyqtSignal

from core.logic.sluzby.security.security_vault import SecurityVault
from core.logic.sluzby.security.security_registry import SecurityRegistry
from core.logic.button.pip.load_list import LoadListHandler


class SecurityScanWorker(QThread):
    progress_msg = pyqtSignal(str)
    packages_loaded = pyqtSignal(list)   # HNEĎ odovzdá načítané balíčky oknu
    finished_signal = pyqtSignal(dict)   # Odovzdá finálne vyhodnotenie zraniteľností

    def __init__(
        self,
        venv_path: str,
        core: Optional[Any] = None,
        provider_id: Optional[str] = None,
        packages: Optional[list[tuple[str, str]]] = None,
        parent=None
    ):
        super().__init__(parent)
        self.venv_path = venv_path
        self.core = core
        self.provider_id = provider_id or SecurityVault.get_active_provider()
        self.packages = packages

    def run(self):
        try:
            # 1. Získanie zoznamu balíčkov
            scan_packages: list[tuple[str, str]] = []

            if self.packages:
                scan_packages = self.packages
            else:
                self.progress_msg.emit("Načítavam zoznam balíčkov z prostredia...")
                manager_type = getattr(self.core, "package_manager", "pip") if self.core else "pip"
                raw_list = LoadListHandler.get_packages(self.venv_path, manager_type) or []

                for item in raw_list:
                    name = str(item.get("name", "")).strip()
                    ver = str(item.get("version", "")).strip()
                    if name and ver:
                        scan_packages.append((name, ver))

            # Ak sa nenašli žiadne balíčky
            if not scan_packages:
                self.finished_signal.emit({
                    "status": "EMPTY",
                    "error_message": "Vo virtuálnom prostredí sa nenašli žiadne balíčky.",
                    "provider_id": self.provider_id,
                    "total_scanned": 0,
                    "vulnerable_count": 0,
                    "packages": {}
                })
                return

            # 2. OKAMŽITE pošleme balíčky do okna, aby naplnilo tabuľku
            self.packages_loaded.emit(scan_packages)

            # 3. Získanie poskytovateľa auditu z registra
            provider = SecurityRegistry.get_provider(self.provider_id)
            if not provider:
                self._emit_error(f"Poskytovateľ auditu '{self.provider_id}' nie je registrovaný.")
                return

            config = SecurityVault.get_provider_config(self.provider_id)
            is_valid, err_msg = provider.validate_config(config)
            if not is_valid:
                self._emit_error(f"Neplatná konfigurácia pre {provider.display_name}: {err_msg}")
                return

            self.progress_msg.emit(f"Spúšťam audit ({len(scan_packages)} balíčkov) cez {provider.display_name}...")

            # 4. Samotný audit cez providera
            raw_result = provider.scan_packages(
                packages=scan_packages,
                config=config,
                progress_callback=self.progress_msg.emit
            )

            # Ak poskytovateľ vrátil priamo objekt ScanReport namiesto slovníka
            if hasattr(raw_result, "to_dict"):
                raw_result = raw_result.to_dict()

            if not isinstance(raw_result, dict):
                self._emit_error("Poskytovateľ vrátil neplatný dátový formát.")
                return

            if raw_result.get("status") == "ERROR":
                self._emit_error(raw_result.get("error_message", "Chyba audítora."))
                return

            # 5. Bezpečná normalizácia výstupu (podpora pre List zo ScanReport aj Dict)
            raw_packages = raw_result.get("packages", [])
            vuln_lookup: dict[str, dict] = {}

            if isinstance(raw_packages, list):
                for item in raw_packages:
                    if isinstance(item, dict):
                        p_name = str(item.get("package_name", "")).strip().lower()
                        if p_name:
                            vuln_lookup[p_name] = item
            elif isinstance(raw_packages, dict):
                for k, item in raw_packages.items():
                    if isinstance(item, dict):
                        vuln_lookup[str(k).strip().lower()] = item

            # 6. Zjednotenie VŠETKÝCH balíčkov (bezpečné aj zraniteľné)
            unified_packages = {}
            vuln_count = 0

            for pkg_name, installed_ver in scan_packages:
                low_name = pkg_name.lower()
                vuln_info = vuln_lookup.get(low_name)

                # Overenie zraniteľnosti
                is_vuln = False
                vulns_list = []
                if vuln_info:
                    status_val = str(vuln_info.get("status", "")).upper()
                    vulns_list = vuln_info.get("vulnerabilities") or vuln_info.get("vulns") or []
                    if status_val == "VULNERABLE" or len(vulns_list) > 0:
                        is_vuln = True

                if is_vuln and vuln_info:
                    vuln_count += 1

                    # Vyhľadanie opravenej verzie (fixed_version)
                    fixed_ver = vuln_info.get("fixed_version", "")
                    if not fixed_ver and vulns_list:
                        for v in vulns_list:
                            f = v.get("fixed_version") if isinstance(v, dict) else getattr(v, "fixed_version", "")
                            if f:
                                fixed_ver = f
                                break

                    # Získanie závažnosti (podpora max_severity aj severity)
                    sev = vuln_info.get("max_severity") or vuln_info.get("severity") or "MEDIUM"
                    if hasattr(sev, "value"):
                        sev = sev.value

                    unified_packages[low_name] = {
                        "package_name": pkg_name,
                        "installed_version": installed_ver,
                        "status": "VULNERABLE",
                        "severity": str(sev).upper(),
                        "fixed_version": str(fixed_ver),
                        "vulns": [v.to_dict() if hasattr(v, "to_dict") else v for v in vulns_list]
                    }
                else:
                    unified_packages[low_name] = {
                        "package_name": pkg_name,
                        "installed_version": installed_ver,
                        "status": "SAFE",
                        "severity": "SAFE",
                        "fixed_version": "",
                        "vulns": []
                    }

            final_payload = {
                "status": "VULNERABLE" if vuln_count > 0 else "SAFE",
                "error_message": "",
                "provider_id": self.provider_id,
                "total_scanned": len(scan_packages),
                "vulnerable_count": vuln_count,
                "packages": unified_packages
            }

            self.progress_msg.emit(f"Audit dokončený. Nájdených zraniteľností: {vuln_count}")
            self.finished_signal.emit(final_payload)

        except Exception as e:
            tb = traceback.format_exc()
            self._emit_error(f"{str(e)}\n{tb}")

    def _emit_error(self, message: str):
        self.progress_msg.emit(f"CHYBA: {message}")
        self.finished_signal.emit({
            "status": "ERROR",
            "error_message": message,
            "provider_id": self.provider_id,
            "total_scanned": 0,
            "vulnerable_count": 0,
            "packages": {}
        })