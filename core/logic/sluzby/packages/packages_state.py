# -*- coding: utf-8 -*-
#-------------------------------------------------------------------------------
# Súbor: core/logic/sluzby/packages/packages_state.py
# Stavy, typy zdrojov/licencií a lokalizované udalosti pre PackagesInfoService.
# 0 závislostí na Qt a windows/, preklady výhradne cez LanguageBridge.
#-------------------------------------------------------------------------------

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Optional

from core.logic.sluzby.language_bridge import LanguageBridge


class PackageSourceType(str, Enum):
    """Spôsob pôvodu balíčka v prostredí."""
    PYPI = "pypi"
    GIT = "git"
    URL = "url"
    LOCAL_ARCHIVE = "local_archive"
    EDITABLE = "editable"


class LicenseSourceType(str, Enum):
    """Zdroj, z ktorého bola vyčítaná licencia kódu alebo balíčka."""
    NONE = ""
    DIST_INFO = "dist_info"
    LOCAL_META = "local_meta.json"
    PYPROJECT_TOML = "pyproject.toml"
    SETUP_CFG = "setup.cfg"
    SETUP_PY = "setup.py"
    LICENSE_FILE = "license_file"


class PackagesInfoState(str, Enum):
    """Stavy zberu kompletného auditu prostredia."""
    IDLE = "IDLE"
    COLLECTING_RUNTIME = "COLLECTING_RUNTIME"
    COLLECTING_ENVIRONMENT = "COLLECTING_ENVIRONMENT"
    COLLECTING_APT_STATE = "COLLECTING_APT_STATE"
    COLLECTING_TREE = "COLLECTING_TREE"
    COLLECTING_INSTALLED = "COLLECTING_INSTALLED"
    SCANNING_DIST_INFO = "SCANNING_DIST_INFO"
    RUNNING_SECURITY = "RUNNING_SECURITY"
    MERGING_PACKAGES = "MERGING_PACKAGES"
    INSPECTING_LINKER = "INSPECTING_LINKER"
    INSPECTING_EDITABLE = "INSPECTING_EDITABLE"
    CHECKING_INTEGRITY = "CHECKING_INTEGRITY"
    COMPLETED = "COMPLETED"
    ERROR_VENV_NOT_FOUND = "ERROR_VENV_NOT_FOUND"
    ERROR_FAILED = "ERROR_FAILED"

    @property
    def default_template(self) -> tuple[str, str]:
        templates = {
            PackagesInfoState.IDLE: (
                "pkg_info_state_idle",
                "Zber dát prostredia je pripravený.",
            ),
            PackagesInfoState.COLLECTING_RUNTIME: (
                "pkg_info_state_runtime",
                "Zisťujem Python runtime, PEP-508 parametre a stav UV...",
            ),
            PackagesInfoState.COLLECTING_ENVIRONMENT: (
                "pkg_info_state_env",
                "Analyzujem prostredie, prenosnosť, disk a requirements.txt...",
            ),
            PackagesInfoState.COLLECTING_APT_STATE: (
                "pkg_info_state_apt",
                "Načítavam APT evidenciu (venvhub_apt_state.json)...",
            ),
            PackagesInfoState.COLLECTING_TREE: (
                "pkg_info_state_tree",
                "Zostavujem strom závislostí, vlastníkov a licencie balíčkov...",
            ),
            PackagesInfoState.COLLECTING_INSTALLED: (
                "pkg_info_state_installed",
                "Overujem nainštalované a zastarané verzie balíčkov...",
            ),
            PackagesInfoState.SCANNING_DIST_INFO: (
                "pkg_info_state_dist_info",
                "Čítam interné metadáta (.dist-info, INSTALLER, Git/URL pôvod)...",
            ),
            PackagesInfoState.RUNNING_SECURITY: (
                "pkg_info_state_security",
                "Spúšťam bezpečnostný audit cez zvoleného auditora...",
            ),
            PackagesInfoState.MERGING_PACKAGES: (
                "pkg_info_state_merge",
                "Zlučujem kompletný index všetkých balíčkov...",
            ),
            PackagesInfoState.INSPECTING_LINKER: (
                "pkg_info_state_linker",
                "Čítam metadáta, licencie a Git info Linker modulov...",
            ),
            PackagesInfoState.INSPECTING_EDITABLE: (
                "pkg_info_state_editable",
                "Čítam metadáta, licencie a Git info editovateľného kódu (pip -e)...",
            ),
            PackagesInfoState.CHECKING_INTEGRITY: (
                "pkg_info_state_check",
                "Kontrolujem integritu závislostí prostredia...",
            ),
            PackagesInfoState.COMPLETED: (
                "pkg_info_state_completed",
                "Audit dát prostredia bol úspešne dokončený ({count} balíčkov).",
            ),
            PackagesInfoState.ERROR_VENV_NOT_FOUND: (
                "pkg_info_err_venv_not_found",
                "Cesta k virtuálnemu prostrediu neexistuje: {venv}",
            ),
            PackagesInfoState.ERROR_FAILED: (
                "pkg_info_err_failed",
                "Zber dát prostredia zlyhal: {err}",
            ),
        }
        return templates.get(self, ("pkg_info_state_unknown", "Neznámy stav: {err}"))

    def format_message(self, **kwargs: Any) -> str:
        loc_key, default_tpl = self.default_template
        text = LanguageBridge.translate(loc_key, default_tpl)
        try:
            return text.format(**kwargs)
        except Exception:
            return text


@dataclass
class PackagesInfoEvent:
    """Stavová udalosť emitovaná počas zberu audit dát."""
    state: PackagesInfoState
    message: str
    progress_pct: Optional[int] = None
    data: dict[str, Any] = field(default_factory=dict)

    @property
    def is_error(self) -> bool:
        return self.state in (
            PackagesInfoState.ERROR_VENV_NOT_FOUND,
            PackagesInfoState.ERROR_FAILED,
        )

    @property
    def is_finished(self) -> bool:
        return self.state in (
            PackagesInfoState.COMPLETED,
            PackagesInfoState.ERROR_VENV_NOT_FOUND,
            PackagesInfoState.ERROR_FAILED,
        )