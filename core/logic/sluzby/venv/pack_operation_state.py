# -*- coding: utf-8 -*-
#----------------------------------------------------
# Súbor: core/logic/sluzby/venv/pack_operation_state.py
# Stavový model pre balíčkové služby (pack_inst_unis, package_update).
#----------------------------------------------------

from enum import Enum
from dataclasses import dataclass, field
from typing import Any, Optional
from core.logic.sluzby.language_bridge import LanguageBridge


class AptState(str, Enum):
    """Kanonické stavy životného cyklu APT jadra."""
    IDLE = "IDLE"
    ANALYZING = "ANALYZING"
    VERIFYING_SAFETY = "VERIFYING_SAFETY"
    DIFF_CALCULATING = "DIFF_CALCULATING"
    INSTALLING = "INSTALLING"
    EXTRAS_SYNCING = "EXTRAS_SYNCING"
    EDITABLE_SYNCING = "EDITABLE_SYNCING"
    STATE_UPDATING = "STATE_UPDATING"
    GRAPH_BUILDING = "GRAPH_BUILDING"
    ORPHANS_CALCULATING = "ORPHANS_CALCULATING"
    REMOVING_ORPHANS = "REMOVING_ORPHANS"
    CHECKING_INTEGRITY = "CHECKING_INTEGRITY"
    COMPLETED_SUCCESS = "COMPLETED_SUCCESS"
    COMPLETED_SKIPPED = "COMPLETED_SKIPPED"
    COMPLETED_WARNING = "COMPLETED_WARNING"
    CORRUPT_STATE = "CORRUPT_STATE"
    FAILED = "FAILED"
    SNAPSHOT_CREATING = "SNAPSHOT_CREATING"
    SNAPSHOT_COLLECTING = "SNAPSHOT_COLLECTING"
    SNAPSHOT_EXPORTING = "SNAPSHOT_EXPORTING"
    SNAPSHOT_ANALYZING = "SNAPSHOT_ANALYZING"
    SNAPSHOT_VALIDATING = "SNAPSHOT_VALIDATING"
    SNAPSHOT_DIFF_RESULT = "SNAPSHOT_DIFF_RESULT"
    SNAPSHOT_APPLYING = "SNAPSHOT_APPLYING"
    SNAPSHOT_REMOVING = "SNAPSHOT_REMOVING"
    SNAPSHOT_INSTALLING = "SNAPSHOT_INSTALLING"
    SNAPSHOT_EDITABLE_INSTALLING = "SNAPSHOT_EDITABLE_INSTALLING"
    SNAPSHOT_LINKER_SYNC = "SNAPSHOT_LINKER_SYNC"
    SNAPSHOT_UPDATING = "SNAPSHOT_UPDATING"
    SNAPSHOT_NO_CAPSULE = "SNAPSHOT_NO_CAPSULE"
    SNAPSHOT_BLOCKED = "SNAPSHOT_BLOCKED"
    SNAPSHOT_NOTHING = "SNAPSHOT_NOTHING"
    SNAPSHOT_SUCCESS = "SNAPSHOT_SUCCESS"
    SNAPSHOT_FAILED = "SNAPSHOT_FAILED"
    SNAPSHOT_ROLLBACK_SAVING = "SNAPSHOT_ROLLBACK_SAVING"
    SNAPSHOT_ROLLBACK = "SNAPSHOT_ROLLBACK"
    SNAPSHOT_ROLLBACK_SUCCESS = "SNAPSHOT_ROLLBACK_SUCCESS"
    SNAPSHOT_ROLLBACK_FAILED = "SNAPSHOT_ROLLBACK_FAILED"
    EDITABLE_KEPT_EXPLICIT = "EDITABLE_KEPT_EXPLICIT"
    EDITABLE_UNBOUND = "EDITABLE_UNBOUND"
    

    @property
    def default_template(self) -> tuple[str, str]:
        templates = {
            AptState.IDLE: ("apt_state_idle", "Package management system is idle."),
            AptState.ANALYZING: ("apt_state_analyzing", "🔬 Analyzing state: {pkg}"),
            AptState.VERIFYING_SAFETY: ("apt_state_verifying_safety", "🛡️ Verifying safety for package '{pkg}'..."),
            AptState.DIFF_CALCULATING: ("apt_state_diff_calculating", "📦 [APT: STATE 1 - DIFF] Comparing requirements.txt with JSON state..."),
            AptState.INSTALLING: ("apt_state_installing", "🚀 [APT: STATE 2 - INSTALL] Installing requirements ({count}): {pkgs}"),
            AptState.EXTRAS_SYNCING: ("apt_state_extras_syncing", "🔗 [APT: STATE 3 - EXTRAS] Bound extras for '{parent}': {children}"),
            AptState.EDITABLE_SYNCING: ("apt_state_editable_syncing", "📂 [APT: STATE - EDITABLE] Bound dependencies for '{pkg}': {children}"),
            AptState.STATE_UPDATING: ("apt_state_updating", "💾 Updating venvhub_apt_state.json..."),
            AptState.GRAPH_BUILDING: ("apt_state_graph_building", "📊 Building environment dependency graph..."),
            AptState.ORPHANS_CALCULATING: ("apt_state_orphans_calculating", "🔍 Analyzing dependency tree and finding orphan packages..."),
            AptState.REMOVING_ORPHANS: ("apt_state_removing_orphans", "🗑️ [APT-{mgr}] Autoremove: Removing orphan packages: {pkgs}"),
            AptState.CHECKING_INTEGRITY: ("apt_state_checking_integrity", "--- Running {mgr} dependency integrity check... ---"),
            AptState.COMPLETED_SUCCESS: ("apt_state_completed_success", "✅ [APT: DONE] Status cycle completed successfully."),
            AptState.COMPLETED_SKIPPED: ("apt_state_completed_skipped", "ℹ️ Package '{pkg}' is already satisfied. Skipping."),
            AptState.COMPLETED_WARNING: ("apt_state_completed_warning", "⚠️ [{mgr} Check] Dependency conflicts detected:\n{output}"),
            AptState.CORRUPT_STATE: ("apt_state_corrupt", "🛑 [APT: CORRUPT] Invalid state for venv '{venv}'. Recreate the environment."),
            AptState.FAILED: ("apt_state_failed", "❌ [APT: ERROR] {err}"),
            AptState.SNAPSHOT_CREATING: ("snap_creating", "📸 Vytváram snapshot stavu venv kontajnera..."),
            AptState.SNAPSHOT_COLLECTING: ("snap_collecting", "🌳 Zbieram strom balíčkov a APT stav venvu do pamäte..."),
            AptState.SNAPSHOT_EXPORTING: ("snap_exporting", "📝 Zapisujem TOML kapsulu snapshotu: {file}"),
            AptState.SNAPSHOT_ANALYZING: ("snap_analyzing", "🔍 Analyzujem rozdiely (Diff) voči snapshotu..."),
            AptState.SNAPSHOT_VALIDATING: ("snap_validating", "🔍 Overujem dostupnosť ciest pre editovateľné a lokálne balíčky (Pre-flight Check)..."),
            AptState.SNAPSHOT_DIFF_RESULT: ("snap_diff_result", "📊 Diff voči snapshotu: doinštalovať {install}, zmena verzie {version}, odstrániť {remove}, zmeny APT stavu {changes}, nezmenené {same}"),
            AptState.SNAPSHOT_APPLYING: ("snap_applying", "⚙️ Aplikujem stav snapshotu do venv kontajnera..."),
            AptState.SNAPSHOT_REMOVING: ("snap_removing", "🗑️ Odstraňujem balíčky mimo snapshotu ({count}): {pkgs}"),
            AptState.SNAPSHOT_INSTALLING: ("snap_installing", "📦 Inštalujem balíčky podľa snapshotu ({count}): {pkgs}"),
            AptState.SNAPSHOT_EDITABLE_INSTALLING: ("snap_editable_inst", "📂 Inštalujem editovateľný balíček (pip -e) zo snapshotu: {pkg}"),
            AptState.SNAPSHOT_LINKER_SYNC: ("snap_linker_sync", "🔗 Obnovujem lokálne prepojenia Linkera zo snapshotu..."),
            AptState.SNAPSHOT_UPDATING: ("snap_state_restoring", "💾 Obnovujem venvhub_apt_state.json z kapsuly snapshotu..."),
            AptState.SNAPSHOT_NO_CAPSULE: ("snap_no_capsule", "⚠️ Snapshot neobsahuje VenvHub kapsulu – APT stav sa neobnoví, mení sa len obsah disku."),
            AptState.SNAPSHOT_BLOCKED: ("snap_blocked", "🛑 Odinštalácia '{pkg}' bola zablokovaná ochranou APT."),
            AptState.SNAPSHOT_NOTHING: ("snap_nothing", "ℹ️ Kontajner už presne zodpovedá snapshotu. Nie je čo meniť."),
            AptState.SNAPSHOT_SUCCESS: ("snap_success", "✅ Obnova kontajnera zo snapshotu úspešne dokončená."),
            AptState.SNAPSHOT_FAILED: ("snap_failed", "❌ Operácia so snapshotom zlyhala: {err}"),
            AptState.SNAPSHOT_ROLLBACK_SAVING: ("snap_rollback_saving", "💾 Ukladám záložný TOML stavu pred obnovou: {file}"),
            AptState.SNAPSHOT_ROLLBACK: ("snap_rollback", "↩️ Obnova zo snapshotu zlyhala ({err}). Vraciam kontajner do stavu pred operáciou..."),
            AptState.SNAPSHOT_ROLLBACK_SUCCESS: ("snap_rollback_success", "↩️ Kontajner bol vrátený do pôvodného stavu. Obnova zo snapshotu zlyhala: {err}"),
            AptState.SNAPSHOT_ROLLBACK_FAILED: ("snap_rollback_failed", "❌ Obnova zo snapshotu zlyhala: {err}. Návrat do pôvodného stavu tiež zlyhal. Záloha: {file}"),
            AptState.EDITABLE_KEPT_EXPLICIT: ("apt_state_editable_kept_explicit", "🛡️ [APT: STATE - EDITABLE] Keeping manual editable package '{pkg}' (owned by explicit)."),
            AptState.EDITABLE_UNBOUND: ("apt_state_editable_unbound", "🔓 [APT: STATE - EDITABLE] Unbound editable '{pkg}' (released: {children})"),
        }
        return templates.get(self, ("apt_state_unknown", "Unknown state: {err}"))

    def format_message(self, **kwargs) -> str:
        """Formátuje správu výhradne cez CoreBridge."""
        loc_key, default_tpl = self.default_template
        val = LanguageBridge.translate(loc_key, default_tpl)
        try:
            return val.format(**kwargs)
        except Exception:
            return val


@dataclass
class AptStatusEvent:
    """Štruktúrovaná stavová udalosť pre externých pozorovateľov."""
    state: AptState
    message: str
    progress_pct: Optional[int] = None
    data: dict[str, Any] = field(default_factory=dict)

    def get(self, key: str, default=None) -> Any:
        return self.data.get(key, default)

    @property
    def is_error(self) -> bool:
        return self.state in (
            AptState.FAILED,
            AptState.CORRUPT_STATE,
            AptState.SNAPSHOT_FAILED,
            AptState.SNAPSHOT_ROLLBACK_SUCCESS,
            AptState.SNAPSHOT_ROLLBACK_FAILED,
        )

    @property
    def is_finished(self) -> bool:
        return self.state in (
            AptState.COMPLETED_SUCCESS, 
            AptState.COMPLETED_SKIPPED, 
            AptState.COMPLETED_WARNING, 
            AptState.CORRUPT_STATE,
            AptState.FAILED,
            AptState.SNAPSHOT_NOTHING,
            AptState.SNAPSHOT_SUCCESS,
            AptState.SNAPSHOT_FAILED,
            AptState.SNAPSHOT_ROLLBACK_SUCCESS,
            AptState.SNAPSHOT_ROLLBACK_FAILED,
        )