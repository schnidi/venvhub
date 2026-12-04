#----------------------------------------------------
# Súbor: core/logic/sluzby/security/osv/osv_scanner.py
# Riadiaca logika bezpečnostného auditu.
# Využíva LanguageBridge pre všetky textové výstupy.
#----------------------------------------------------

import os
from core.logic.sluzby.language_bridge import LanguageBridge
from core.logic.button.pip.load_list import LoadListHandler
from core.logic.sluzby.apt_logic import AptLogic

# RELATÍVNE IMPORTY:
from .osv_client import OSVClient
from .osv_models import (
    ScanReport,
    ScanStatus
)


class OSVScanner:
    @staticmethod
    def run_audit(core, venv_path: str, progress_callback=None) -> ScanReport:
        if not venv_path or not os.path.exists(venv_path):
            err_msg = LanguageBridge.translate(
                "osv_err_venv_not_found", 
                "Zadaná cesta k virtuálnemu prostrediu (venv) neexistuje."
            )
            return ScanReport(
                status=ScanStatus.ERROR,
                error_message=err_msg
            )

        if progress_callback:
            progress_callback(
                LanguageBridge.translate(
                    "osv_log_loading_pkgs", 
                    "Načítavam zoznam balíčkov z prostredia..."
                )
            )

        manager_type = getattr(core, "package_manager", "pip")
        raw_packages = LoadListHandler.get_packages(venv_path, manager_type=manager_type)

        if not raw_packages:
            no_pkgs_msg = LanguageBridge.translate(
                "osv_err_no_pkgs_found", 
                "Vo virtuálnom prostredí sa nenašli žiadne nainštalované balíčky."
            )
            return ScanReport(
                status=ScanStatus.NO_PACKAGES,
                total_scanned=0,
                vulnerable_count=0,
                error_message=no_pkgs_msg
            )

        clean_packages_to_scan = []
        for pkg in raw_packages:
            norm_name = AptLogic._normalize(pkg.get("name", ""))
            version = str(pkg.get("version", "")).strip()

            if not norm_name or not version:
                continue

            clean_packages_to_scan.append((norm_name, version))

        if not clean_packages_to_scan:
            filtered_msg = LanguageBridge.translate(
                "osv_err_filtered_empty", 
                "Po odfiltrovaní nástrojov jadra nezostali žiadne balíčky na audit."
            )
            return ScanReport(
                status=ScanStatus.NO_PACKAGES,
                total_scanned=0,
                vulnerable_count=0,
                error_message=filtered_msg
            )

        if progress_callback:
            sending_msg = LanguageBridge.translate(
                "osv_log_sending_fmt",
                "Odosielam {count} balíčkov na audit do OSV.dev..."
            ).format(count=len(clean_packages_to_scan))
            progress_callback(sending_msg)

        success, client_data = OSVClient.query_packages_batch(clean_packages_to_scan)

        if not success:
            return ScanReport(
                status=ScanStatus.ERROR,
                total_scanned=len(clean_packages_to_scan),
                error_message=str(client_data)
            )

        results_list = client_data
        vulnerable_results = [r for r in results_list if r.status == ScanStatus.VULNERABLE]
        final_status = ScanStatus.VULNERABLE if vulnerable_results else ScanStatus.SAFE

        if progress_callback:
            progress_callback(
                LanguageBridge.translate(
                    "osv_log_done", 
                    "Spracovanie odpovede z OSV.dev dokončené."
                )
            )

        return ScanReport(
            status=final_status,
            total_scanned=len(clean_packages_to_scan),
            vulnerable_count=len(vulnerable_results),
            results=results_list
        )