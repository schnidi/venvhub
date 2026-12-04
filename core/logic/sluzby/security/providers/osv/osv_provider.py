#----------------------------------------------------
# Súbor: core/logic/sluzby/security/providers/osv/osv_provider.py
# Oficiálna implementácia OSV.dev spĺňajúca SecurityProviderContract.
# Podporuje Online režim (API) aj Offline režim (osv-scanner).
# Má automatický fallback na net, ak chýba lokálna binárka alebo DB.
#----------------------------------------------------

import os
from typing import Optional, Any, Callable
from core.logic.sluzby.security.security_contract import (
    SecurityProviderContract,
    AuthType,
    ConfigField,
    UIFieldType
)
from .osv_client import OSVClient
from .osv_offline_client import OSVOfflineClient
from .osv_models import ScanStatus
from core.logic.sluzby.language_bridge import LanguageBridge


class OSVProvider(SecurityProviderContract):
    """Poskytovateľ auditu Google OSV.dev (Online REST API + Lokálny Offline sken)."""

    # Vyhradený priečinok iba pre tento skener
    DEFAULT_BIN_DIR = os.path.join("assets", "bin", "osv-scanner")

    # =========================================================================
    # PREPÍNAČ PRE ZOBRAZENIE EXTRA CLI BOXU (True / False alebo 1 / 0)
    # =========================================================================
    SHOW_EXTRA_CLI = False

    @property
    def provider_id(self) -> str:
        return "osv"

    @property
    def display_name(self) -> str:
        return "OSV.dev Vulnerability DB"

    @property
    def description(self) -> str:
        return LanguageBridge.translate(
            "osv_provider_desc",
            "Otvorená databáza zraniteľností spravovaná Google a Open Source komunitou."
        )

    @property
    def website_url(self) -> str:
        return "https://osv.dev"

    @property
    def auth_type(self) -> AuthType:
        # OSV nevyžaduje žiadny API kľúč
        return AuthType.NONE

    # =========================================================================
    # DYNAMICKÁ SCHÉMA PRE GUI (Nastavenia offline režimu)
    # =========================================================================

    @property
    def config_schema(self) -> list[ConfigField]:
        fields = [
            ConfigField(
                key="use_offline",
                label_key="osv_cfg_use_offline",
                label_default="Použiť lokálny offline audit (bez internetu)",
                field_type=UIFieldType.BOOLEAN,
                default_value=False,
                tooltip_key="osv_tip_use_offline",
                tooltip_default="Umožňuje auditovať balíčky lokálne pomocou osv-scanner a stiahnutej DB."
            ),
            ConfigField(
                key="binary_path",
                label_key="osv_cfg_binary_path",
                label_default="Cesta k spustiteľnému súboru osv-scanner (.exe)",
                field_type=UIFieldType.FILE_PATH,
                default_value="",
                tooltip_key="osv_tip_binary_path",
                tooltip_default="Vyberte binárku nástroja osv-scanner."
            ),
            ConfigField(
                key="offline_db_path",
                label_key="osv_cfg_db_path",
                label_default="Priečinok s offline databázou (all.zip)",
                field_type=UIFieldType.DIRECTORY_PATH,
                default_value="",
                tooltip_key="osv_tip_db_path",
                tooltip_default="Priečinok obsahujúci archív all.zip stiahnutý z OSV.dev."
            )
        ]

        # Ak je prepínač zapnutý, box sa pridá do okna
        if self.SHOW_EXTRA_CLI:
            fields.append(
                ConfigField(
                    key="extra_args",
                    label_key="osv_cfg_extra_args",
                    label_default="Extra CLI príkazy pre osv-scanner",
                    field_type=UIFieldType.TEXT,
                    default_value="",
                    tooltip_key="osv_tip_extra_args",
                    tooltip_default="Voliteľné argumenty pre osv-scanner.exe, napr. --verbosity=info"
                )
            )

        return fields

    # =========================================================================
    # VÝKONNÁ METÓDA (Rozhodovanie: Offline vs Online Fallback)
    # =========================================================================

    def scan_packages(
        self,
        packages: list[tuple[str, str]],
        config: Optional[dict[str, Any]] = None,
        progress_callback: Optional[Callable[[str], None]] = None
    ) -> dict[str, Any]:
        cfg = config or {}
        use_offline = cfg.get("use_offline", False)

        resolved_bin = self._resolve_binary_path(cfg.get("binary_path", "").strip())
        db_path = cfg.get("offline_db_path", "").strip()

        # Ak používateľ zvolil offline, overíme či existujú súbory
        if use_offline:
            if not resolved_bin or not os.path.isfile(resolved_bin):
                if progress_callback:
                    progress_callback(
                        LanguageBridge.translate(
                            "osv_log_fallback_no_bin",
                            "Lokálny nástroj osv-scanner nebol nájdený. Prepínam na audit cez internet..."
                        )
                    )
                return self._run_online_scan(packages, progress_callback)

            if not db_path or not os.path.isdir(db_path):
                if progress_callback:
                    progress_callback(
                        LanguageBridge.translate(
                            "osv_log_fallback_no_db",
                            "Priečinok s offline databázou neexistuje. Prepínam na audit cez internet..."
                        )
                    )
                return self._run_online_scan(packages, progress_callback)

            # Binárka aj DB sú v poriadku -> spustíme offline sken
            extra_args = cfg.get("extra_args", "").strip()
            return self._run_offline_scan(packages, resolved_bin, db_path, progress_callback, extra_args)

        # Inak predvolene beží rýchly internetový online sken
        return self._run_online_scan(packages, progress_callback)

    def _resolve_binary_path(self, user_custom_path: str) -> str:
        """Presná kontrola existencie bez hádania."""
        # 1. Ak používateľ zadal presnú cestu ručne cez výber súboru
        if user_custom_path:
            return user_custom_path if os.path.isfile(user_custom_path) else ""

        # 2. Ak nezadal nič, pozrieme sa do vyhradeného priečinka assets/bin/osv-scanner/
        if os.path.isdir(self.DEFAULT_BIN_DIR):
            for filename in os.listdir(self.DEFAULT_BIN_DIR):
                full_path = os.path.join(self.DEFAULT_BIN_DIR, filename)
                if os.path.isfile(full_path) and filename.lower().endswith(".exe"):
                    return full_path

        return ""

    def _run_online_scan(self, packages, progress_callback) -> dict[str, Any]:
        if progress_callback:
            progress_callback(
                LanguageBridge.translate("osv_log_sending", "Odosielam {0} balíčkov do OSV.dev API...").format(len(packages))
            )
        success, client_data = OSVClient.query_packages_batch(packages)
        return self._format_response(success, client_data)

    def _run_offline_scan(self, packages, binary_path, db_path, progress_callback, extra_args="") -> dict[str, Any]:
        if progress_callback:
            progress_callback(
                LanguageBridge.translate("osv_log_offline_start", "Spúšťam lokálny offline audit ({0} balíčkov)...").format(len(packages))
            )
        success, client_data = OSVOfflineClient.run_offline_scan(
            packages=packages,
            binary_path=binary_path,
            db_cache_dir=db_path,
            extra_args=extra_args
        )
        return self._format_response(success, client_data)

    def _format_response(self, success: bool, client_data: Any) -> dict[str, Any]:
        if not success:
            return {
                "status": "ERROR",
                "error_message": str(client_data),
                "packages": {}
            }

        normalized = {}
        has_vuln = False
        for pkg_res in client_data:
            is_vuln = (pkg_res.status == ScanStatus.VULNERABLE)
            if is_vuln:
                has_vuln = True

            vulns_list = []
            fixed_versions = set()
            for v in pkg_res.vulnerabilities:
                vulns_list.append({
                    "id": v.vuln_id,
                    "cve": v.cve_id,
                    "severity": v.severity.value,
                    "summary": v.summary,
                    "fixed_version": v.fixed_version,
                    "url": v.details_url
                })
                if v.fixed_version:
                    fixed_versions.add(v.fixed_version)

            first_fix = list(fixed_versions)[0] if fixed_versions else ""
            normalized[pkg_res.package_name] = {
                "status": "VULNERABLE" if is_vuln else "SAFE",
                "severity": pkg_res.max_severity.value,
                "fixed_version": first_fix,
                "vulns": vulns_list
            }

        return {
            "status": "VULNERABLE" if has_vuln else "SAFE",
            "error_message": "",
            "packages": normalized
        }