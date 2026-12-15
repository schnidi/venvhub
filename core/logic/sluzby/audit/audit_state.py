# -*- coding: utf-8 -*-
#-------------------------------------------------------------------------------
# Súbor: core/logic/sluzby/audit/audit_state.py
# Centrálne stavy, šablóny a lokalizované udalosti pre PDF audit.
# Všetky prekladové kľúče majú prefix 'audit_pdf_' a idú cez LanguageBridge.
# 0 závislostí na CoreBridge, Qt a windows/.
#-------------------------------------------------------------------------------

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Optional

from core.logic.sluzby.language_bridge import LanguageBridge
from core.logic.sluzby.packages.packages_state import PackagesInfoState


class PdfAuditTemplate(str, Enum):
    """
    Šablóny PDF auditu mapované priamo na themes/pdf_qss/<value>.qss
    a zoznam sekcií v PdfAuditService.
    """
    STANDARD = "standard"
    COMPACT = "compact"
    SECURITY = "security"
    DARK = "dark"

    @property
    def label_template(self) -> tuple[str, str]:
        labels = {
            PdfAuditTemplate.STANDARD: ("audit_pdf_tpl_standard", "Štandardný kompletný audit"),
            PdfAuditTemplate.COMPACT: ("audit_pdf_tpl_compact", "Kompaktný prehľad"),
            PdfAuditTemplate.SECURITY: ("audit_pdf_tpl_security", "Bezpečnostný & Licenčný audit"),
            PdfAuditTemplate.DARK: ("audit_pdf_tpl_dark", "Tmavá téma (Dark)"),
        }
        return labels.get(self, ("audit_pdf_tpl_standard", self.value))

    def get_label(self) -> str:
        key, default = self.label_template
        return LanguageBridge.translate(key, default)


class PdfAuditState(str, Enum):
    """Stavy priebehu a výsledkov generovania PDF auditu."""
    IDLE = "IDLE"
    LOADING_TEMPLATE = "LOADING_TEMPLATE"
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
    BUILDING_HTML = "BUILDING_HTML"
    RENDERING_PDF = "RENDERING_PDF"
    SUCCESS = "SUCCESS"
    CANCELLED = "CANCELLED"
    TEMPLATE_NOT_FOUND = "TEMPLATE_NOT_FOUND"
    DATA_ERROR = "DATA_ERROR"
    WRITE_ERROR = "WRITE_ERROR"
    QT_UNAVAILABLE = "QT_UNAVAILABLE"

    @property
    def default_template(self) -> tuple[str, str]:
        templates = {
            PdfAuditState.IDLE: (
                "audit_pdf_state_idle",
                "PDF audit je pripravený.",
            ),
            PdfAuditState.LOADING_TEMPLATE: (
                "audit_pdf_state_loading_tpl",
                "Načítavam šablónu štýlov '{tpl}.qss'...",
            ),
            PdfAuditState.COLLECTING_RUNTIME: (
                "audit_pdf_state_runtime",
                "Zisťujem Python runtime, PEP-508 parametre a stav UV...",
            ),
            PdfAuditState.COLLECTING_ENVIRONMENT: (
                "audit_pdf_state_env",
                "Analyzujem prostredie, prenosnosť, disk a requirements.txt...",
            ),
            PdfAuditState.COLLECTING_APT_STATE: (
                "audit_pdf_state_apt",
                "Načítavam APT evidenciu prostredia...",
            ),
            PdfAuditState.COLLECTING_TREE: (
                "audit_pdf_state_tree",
                "Zostavujem strom závislostí, vlastníkov a licencie balíčkov...",
            ),
            PdfAuditState.COLLECTING_INSTALLED: (
                "audit_pdf_state_installed",
                "Overujem nainštalované a zastarané verzie balíčkov...",
            ),
            PdfAuditState.SCANNING_DIST_INFO: (
                "audit_pdf_state_dist_info",
                "Čítam interné metadáta balíčkov (.dist-info, Git/URL pôvod)...",
            ),
            PdfAuditState.RUNNING_SECURITY: (
                "audit_pdf_state_security",
                "Spúšťam bezpečnostný audit cez zvoleného auditora...",
            ),
            PdfAuditState.MERGING_PACKAGES: (
                "audit_pdf_state_merge",
                "Zlučujem kompletný index balíčkov...",
            ),
            PdfAuditState.INSPECTING_LINKER: (
                "audit_pdf_state_linker",
                "Čítam metadáta, licencie a Git info Linker modulov...",
            ),
            PdfAuditState.INSPECTING_EDITABLE: (
                "audit_pdf_state_editable",
                "Čítam metadáta, licencie a Git info editovateľného kódu (pip -e)...",
            ),
            PdfAuditState.CHECKING_INTEGRITY: (
                "audit_pdf_state_check",
                "Kontrolujem integritu závislostí prostredia...",
            ),
            PdfAuditState.BUILDING_HTML: (
                "audit_pdf_state_html",
                "Zostavujem štruktúru audit reportu...",
            ),
            PdfAuditState.RENDERING_PDF: (
                "audit_pdf_state_render",
                "Vykresľujem a zapisujem PDF dokument...",
            ),
            PdfAuditState.SUCCESS: (
                "audit_pdf_state_success",
                "PDF audit bol úspešne vygenerovaný ({pages} str.): {path}",
            ),
            PdfAuditState.CANCELLED: (
                "audit_pdf_state_cancelled",
                "Generovanie PDF auditu bolo zrušené používateľom.",
            ),
            PdfAuditState.TEMPLATE_NOT_FOUND: (
                "audit_pdf_err_tpl_missing",
                "Štýlopis šablóny '{tpl}.qss' sa nenašiel v: {dirs}",
            ),
            PdfAuditState.DATA_ERROR: (
                "audit_pdf_err_data",
                "Chyba pri zbere audit dát: {err}",
            ),
            PdfAuditState.WRITE_ERROR: (
                "audit_pdf_err_write",
                "Chyba pri zápise PDF súboru: {err}",
            ),
            PdfAuditState.QT_UNAVAILABLE: (
                "audit_pdf_err_qt",
                "Grafický PDF engine (Qt) nie je dostupný: {err}",
            ),
        }
        return templates.get(self, ("audit_pdf_state_unknown", "Neznámy stav PDF auditu."))

    def format_message(self, **kwargs: Any) -> str:
        loc_key, default_tpl = self.default_template
        text = LanguageBridge.translate(loc_key, default_tpl)
        try:
            return text.format(**kwargs)
        except Exception:
            return text

    @property
    def is_error(self) -> bool:
        return self in (
            PdfAuditState.TEMPLATE_NOT_FOUND,
            PdfAuditState.DATA_ERROR,
            PdfAuditState.WRITE_ERROR,
            PdfAuditState.QT_UNAVAILABLE,
        )

    @property
    def is_finished(self) -> bool:
        return self.is_error or self in (PdfAuditState.SUCCESS, PdfAuditState.CANCELLED)


# Čisté mapovanie stavov zberača na stavy PDF auditu (bez if/elif reťazcov)
PACKAGES_TO_AUDIT_STATE: dict[PackagesInfoState, PdfAuditState] = {
    PackagesInfoState.IDLE: PdfAuditState.IDLE,
    PackagesInfoState.COLLECTING_RUNTIME: PdfAuditState.COLLECTING_RUNTIME,
    PackagesInfoState.COLLECTING_ENVIRONMENT: PdfAuditState.COLLECTING_ENVIRONMENT,
    PackagesInfoState.COLLECTING_APT_STATE: PdfAuditState.COLLECTING_APT_STATE,
    PackagesInfoState.COLLECTING_TREE: PdfAuditState.COLLECTING_TREE,
    PackagesInfoState.COLLECTING_INSTALLED: PdfAuditState.COLLECTING_INSTALLED,
    PackagesInfoState.SCANNING_DIST_INFO: PdfAuditState.SCANNING_DIST_INFO,
    PackagesInfoState.RUNNING_SECURITY: PdfAuditState.RUNNING_SECURITY,
    PackagesInfoState.MERGING_PACKAGES: PdfAuditState.MERGING_PACKAGES,
    PackagesInfoState.INSPECTING_LINKER: PdfAuditState.INSPECTING_LINKER,
    PackagesInfoState.INSPECTING_EDITABLE: PdfAuditState.INSPECTING_EDITABLE,
    PackagesInfoState.CHECKING_INTEGRITY: PdfAuditState.CHECKING_INTEGRITY,
    PackagesInfoState.COMPLETED: PdfAuditState.BUILDING_HTML,
    PackagesInfoState.ERROR_VENV_NOT_FOUND: PdfAuditState.DATA_ERROR,
    PackagesInfoState.ERROR_FAILED: PdfAuditState.DATA_ERROR,
}


@dataclass
class PdfAuditEvent:
    """Stavová udalosť priebehu generovania PDF auditu."""
    state: PdfAuditState
    message: str
    progress_pct: Optional[int] = None
    data: dict[str, Any] = field(default_factory=dict)

    @property
    def is_error(self) -> bool:
        return self.state.is_error

    @property
    def is_finished(self) -> bool:
        return self.state.is_finished


@dataclass(frozen=True)
class PdfAuditResult:
    """Finálny výsledok generovania PDF súboru."""
    state: PdfAuditState
    message: str
    output_path: str = ""
    template: PdfAuditTemplate = PdfAuditTemplate.STANDARD
    page_count: int = 0

    @property
    def is_success(self) -> bool:
        return self.state == PdfAuditState.SUCCESS