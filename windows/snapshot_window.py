# -*- coding: utf-8 -*-
#-------------------------------------------------------------------------------
# Súbor: windows/snapshot_window.py
# Profesionálne bezrámové okno pre správu Proxmox-style snapshotov kontajnera (Venv).
# Architektúra presne zhodná s venv_tree_window (Asynchrónny Diff cez QThread).
#-------------------------------------------------------------------------------

import os
from datetime import datetime
from PyQt6.QtWidgets import (
    QDialog, QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, 
    QTextEdit, QTableWidgetItem, QHeaderView, QInputDialog, QMessageBox
)
from PyQt6.QtCore import Qt, QThread, pyqtSignal, pyqtSlot
from PyQt6 import uic

from core._path import Paths
from core.logic.sluzby.language_bridge import LanguageBridge
from core.logic.sluzby.windows_location import WindowLocation
from core.logic.sluzby.venv.venv_snapshot_engine import VenvSnapshotEngine
from core.logic.sluzby.venv.pack_operation_state import AptStatusEvent

from windows.custom_title_bar import CustomTitleBar
from windows.custom_message_box import CustomMessageBox


def _tr(key: str, default: str, **kwargs) -> str:
    val = LanguageBridge.translate(key, default)
    if kwargs:
        try:
            return val.format(**kwargs)
        except Exception:
            pass
    return val


# =============================================================================
# ASYNCHRÓNNY WORKER PRE DIFF (NEBLOKUJE GUI)
# =============================================================================
class _SnapshotDiffWorker(QThread):
    diff_ready = pyqtSignal(dict, dict)  # (diff_data, snap_data)
    diff_error = pyqtSignal(str)

    def __init__(self, venv_path: str, snap_data: dict, core):
        super().__init__()
        self.venv_path = venv_path
        self.snap_data = snap_data
        self.core = core

    def run(self):
        try:
            toml_path = self.snap_data["path"]
            diff = VenvSnapshotEngine.compute_diff(self.venv_path, toml_path, self.core)
            if "error" in diff:
                self.diff_error.emit(str(diff["error"]))
            else:
                self.diff_ready.emit(diff, self.snap_data)
        except Exception as e:
            self.diff_error.emit(str(e))


# =============================================================================
# WORKER PRE VYTVORENIE A OBNOVU SNAPSHOTU
# =============================================================================
class _SnapshotActionWorker(QThread):
    log_signal = pyqtSignal(str)
    status_signal = pyqtSignal(object)
    finished_signal = pyqtSignal(bool)

    def __init__(self, action_type: str, venv_path: str, core, snapshot_name: str = "", snapshot_toml_path: str = ""):
        super().__init__()
        self.action_type = action_type
        self.venv_path = venv_path
        self.core = core
        self.snapshot_name = snapshot_name
        self.snapshot_toml_path = snapshot_toml_path

    def run(self):
        success = False
        try:
            if self.action_type == "create":
                success = VenvSnapshotEngine.create_snapshot(
                    venv_path=self.venv_path,
                    snapshot_name=self.snapshot_name,
                    core=self.core,
                    log_callback=self.log_signal.emit,
                    status_callback=self.status_signal.emit
                )
            elif self.action_type == "apply":
                success = VenvSnapshotEngine.apply_snapshot(
                    venv_path=self.venv_path,
                    snapshot_toml_path=self.snapshot_toml_path,
                    core=self.core,
                    log_callback=self.log_signal.emit,
                    status_callback=self.status_signal.emit
                )
        except Exception as e:
            err_lbl = _tr("win_snap_dlg_err_title", "Chyba")
            self.log_signal.emit(f"❌ {err_lbl}: {str(e)}")
            success = False

        self.finished_signal.emit(success)


# =============================================================================
# VYSKAKOVACIE OKNO SO ŽIVÝM LOGOM
# =============================================================================
class SnapshotActionLogDialog(QDialog):
    def __init__(self, parent, worker: _SnapshotActionWorker, title: str, header_text: str):
        super().__init__(parent)
        self.worker = worker
        self.success = False

        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Dialog)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setObjectName("SnapshotActionLogDialog")
        self.resize(750, 480)

        self.main_layout = QVBoxLayout(self)
        self.main_layout.setContentsMargins(1, 1, 1, 1)
        self.main_layout.setSpacing(0)

        self.title_bar = CustomTitleBar(self)
        self.title_bar.setFixedHeight(35)
        self.title_bar.lbl_title.setText(title)
        self.title_bar.btn_minimize.hide()
        self.title_bar.btn_maximize.hide()
        self.title_bar.btn_about.hide()
        self.main_layout.addWidget(self.title_bar)

        content_widget = QWidget()
        content_layout = QVBoxLayout(content_widget)
        content_layout.setContentsMargins(15, 12, 15, 15)
        content_layout.setSpacing(10)

        self.lbl_header = QLabel(header_text)
        self.lbl_header.setStyleSheet("font-weight: bold; font-size: 13px;")
        content_layout.addWidget(self.lbl_header)

        self.txt_log = QTextEdit()
        self.txt_log.setReadOnly(True)
        self.txt_log.setStyleSheet(
            "background-color: #1e1e1e; color: #d4d4d4; font-family: Consolas; font-size: 12px; padding: 6px;"
        )
        content_layout.addWidget(self.txt_log, 1)

        bottom_bar = QHBoxLayout()
        self.lbl_status = QLabel(_tr("win_snap_log_running", "⏳ Prebieha operácia, čakajte prosím..."))
        bottom_bar.addWidget(self.lbl_status)
        bottom_bar.addStretch()

        self.btn_close = QPushButton(_tr("win_snap_btn_close", "Zavrieť"))
        self.btn_close.setEnabled(False)
        self.btn_close.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_close.clicked.connect(self.accept)
        bottom_bar.addWidget(self.btn_close)

        content_layout.addLayout(bottom_bar)
        self.main_layout.addWidget(content_widget, 1)

        self.worker.log_signal.connect(self._append_log)
        self.worker.finished_signal.connect(self._on_worker_finished)
        self.worker.start()

    @pyqtSlot(str)
    def _append_log(self, text: str):
        self.txt_log.append(text)
        self.txt_log.ensureCursorVisible()

    @pyqtSlot(bool)
    def _on_worker_finished(self, success: bool):
        self.success = success
        self.btn_close.setEnabled(True)
        if success:
            self.lbl_status.setText(_tr("win_snap_log_success", "✅ Operácia bola úspešne dokončená."))
        else:
            self.lbl_status.setText(_tr("win_snap_log_error", "❌ Operácia zlyhala. Skontrolujte log vyššie."))

    def closeEvent(self, event):
        if self.worker.isRunning():
            event.ignore()
            return
        event.accept()


# =============================================================================
# HLAVNÉ OKNO SNAPSHOTOV
# =============================================================================
class SnapshotWindow(QDialog):
    def __init__(self, parent, core, venv_path: str):
        super().__init__(parent)
        self.core = core
        self.venv_path = venv_path
        self.venv_name = os.path.basename(venv_path)

        if LanguageBridge._provider is None and self.core:
            lang_mgr = getattr(self.core, "language_manager", None) or getattr(self.core, "lang_manager", None)
            if lang_mgr:
                LanguageBridge.register_provider(lang_mgr)

        self.snapshots_list = []
        self.current_worker = None
        self.diff_worker = None
        self._last_diff_data = None
        self._last_snap_data = None

        uic.loadUi(Paths.get_ui_file_path("snapshot_window.ui"), self)

        self.setObjectName("SnapshotWindow")
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Dialog)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)

        self.resize(1150, 720)
        self.setMinimumSize(900, 520)

        self.title_bar = CustomTitleBar(self)
        self.title_bar.setFixedHeight(35)
        self.title_bar.btn_minimize.show()
        self.title_bar.btn_maximize.show()
        self.title_bar.btn_about.hide()

        self.main_layout.insertWidget(0, self.title_bar)
        self.main_layout.setContentsMargins(1, 1, 1, 1)

        self._setup_ui()
        self._connect_signals()
        self.retranslate_ui()

        LanguageBridge.connect_language_changed(self.retranslate_ui)
        WindowLocation.restore_position(self, "snapshot_window")

        self.refresh_snapshots_list()

    def closeEvent(self, event):
        LanguageBridge.disconnect_language_changed(self.retranslate_ui)
        WindowLocation.save_position(self, "snapshot_window")
        if self.current_worker and self.current_worker.isRunning():
            self.current_worker.quit()
            self.current_worker.wait(1000)
        if self.diff_worker and self.diff_worker.isRunning():
            self.diff_worker.quit()
            self.diff_worker.wait(500)
        event.accept()

    def _setup_ui(self):
        header = self.table_snapshots.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)

        if hasattr(self, 'splitter'):
            self.splitter.setSizes([450, 700])

    def retranslate_ui(self, *args, **kwargs):
        title = _tr("win_snap_title", "Správa snapshotov kontajnera (Venv): {name}", name=self.venv_name)
        self.setWindowTitle(title)
        if hasattr(self, 'title_bar'):
            self.title_bar.lbl_title.setText(title)

        if hasattr(self, 'lbl_header'):
            self.lbl_header.setText(_tr("win_snap_lbl_header", "Body obnovy (Snapshoty) pre venv: {name}", name=self.venv_name))
        if hasattr(self, 'btn_create_snapshot'):
            self.btn_create_snapshot.setText(_tr("win_snap_btn_create", "📷 Vytvoriť nový snapshot"))
        if hasattr(self, 'btn_refresh'):
            self.btn_refresh.setText("🔄")
        if hasattr(self, 'lbl_detail_title'):
            self.lbl_detail_title.setText(_tr("win_snap_detail_title", "Analýza rozdielov (Diff) a obsah snapshotu"))
        if hasattr(self, 'btn_delete_snapshot'):
            self.btn_delete_snapshot.setText(_tr("win_snap_btn_delete", "❌ Zmazať snapshot"))
        if hasattr(self, 'btn_apply_snapshot'):
            self.btn_apply_snapshot.setText(_tr("win_snap_btn_apply", "🔄 Obnoviť kontajner (Rollback)"))
        if hasattr(self, 'btn_close'):
            self.btn_close.setText(_tr("win_snap_btn_close", "Zavrieť"))

        if hasattr(self, 'table_snapshots'):
            self.table_snapshots.setHorizontalHeaderLabels([
                _tr("win_snap_col_name", "Názov / Dátum"),
                _tr("win_snap_col_count", "Balíčkov")
            ])

        # Ak už máme načítaný diff, okamžite ho prekreslíme v novom jazyku
        if getattr(self, '_last_diff_data', None) and getattr(self, '_last_snap_data', None):
            self._on_diff_ready(self._last_diff_data, self._last_snap_data)

    def _connect_signals(self):
        self.btn_create_snapshot.clicked.connect(self.create_new_snapshot)
        self.btn_refresh.clicked.connect(self.refresh_snapshots_list)
        self.btn_delete_snapshot.clicked.connect(self.delete_selected_snapshot)
        self.btn_apply_snapshot.clicked.connect(self.apply_selected_snapshot)
        self.btn_close.clicked.connect(self.accept)
        self.table_snapshots.itemSelectionChanged.connect(self.on_snapshot_selected)

    def _get_selected_snapshot(self):
        selected = self.table_snapshots.selectedItems()
        if not selected:
            return None
        row = selected[0].row()
        item = self.table_snapshots.item(row, 0)
        return item.data(Qt.ItemDataRole.UserRole) if item else None

    def refresh_snapshots_list(self, *args):
        table = self.table_snapshots
        table.blockSignals(True)
        table.setRowCount(0)
        self.txt_detail.clear()
        self._last_diff_data = None
        self._last_snap_data = None

        self.snapshots_list = VenvSnapshotEngine.list_snapshots(self.venv_path)

        for snap in self.snapshots_list:
            row = table.rowCount()
            table.insertRow(row)

            dt_str = datetime.fromtimestamp(snap["timestamp"]).strftime("%Y-%m-%d %H:%M:%S")
            item_name = QTableWidgetItem(f"{snap['filename']} ({dt_str})")
            item_name.setData(Qt.ItemDataRole.UserRole, snap)

            item_count = QTableWidgetItem(str(snap["package_count"]))
            item_count.setTextAlignment(Qt.AlignmentFlag.AlignCenter)

            table.setItem(row, 0, item_name)
            table.setItem(row, 1, item_count)
        table.blockSignals(False)

        if self.snapshots_list:
            table.selectRow(0)
        else:
            self.lbl_status.setText(_tr("win_snap_empty_list", "Žiadne uložené snapshoty. Vytvorte prvý kliknutím hore."))

    def on_snapshot_selected(self):
        snap_data = self._get_selected_snapshot()
        if not snap_data:
            self.txt_detail.clear()
            self._last_diff_data = None
            self._last_snap_data = None
            return

        if self.diff_worker and self.diff_worker.isRunning():
            self.diff_worker.quit()
            self.diff_worker.wait()

        filename = snap_data['filename']
        self.lbl_status.setText(_tr("win_snap_diff_wait", "⏳ Zisťujem čerstvý stav disku a rozdiely pre {name}...", name=filename))
        
        calc_msg = _tr("win_snap_diff_calc", "⏳ Analyzujem stav na disku a počítam rozdiely...")
        self.txt_detail.setHtml(f"<i>{calc_msg}</i>")

        self.diff_worker = _SnapshotDiffWorker(self.venv_path, snap_data, self.core)
        self.diff_worker.diff_ready.connect(self._on_diff_ready)
        self.diff_worker.diff_error.connect(self._on_diff_error)
        self.diff_worker.start()

    @pyqtSlot(dict, dict)
    def _on_diff_ready(self, diff: dict, snap_data: dict):
        self._last_diff_data = diff
        self._last_snap_data = snap_data

        missing = diff.get("missing", [])
        version_changes = diff.get("version_changes", [])
        to_remove = diff.get("to_remove", [])
        unchanged = diff.get("unchanged", [])
        state_changes = diff.get("state_changes", [])
        
        # Linker moduly prítomné v snapshote
        snap_linker = diff.get("snap_linker", {})
        linker_modules = sorted(list(snap_linker.keys())) if isinstance(snap_linker, dict) else []

        txt_none = _tr("win_snap_diff_none", "Žiadne")
        txt_ver_extra = _tr("win_snap_diff_ver_extras", "(zmena extras / zdroja)")

        ver_html = "<br>".join(
            f"{c['name']}: {c['from']} → {c['to']}" if c["from"] != c["to"]
            else f"{c['name']}: {c['from']} {txt_ver_extra}"
            for c in version_changes
        )
        created = datetime.fromtimestamp(snap_data["timestamp"]).strftime("%Y-%m-%d %H:%M:%S")

        txt_date = _tr("win_snap_diff_date", "Dátum vytvorenia:")
        txt_miss = _tr("win_snap_diff_missing", "🟢 Chýbajúce / na doinštalovanie ({count}):", count=len(missing))
        txt_ver = _tr("win_snap_diff_ver_change", "🔵 Zmena verzie ({count}):", count=len(version_changes))
        txt_rem = _tr("win_snap_diff_remove", "🔴 Navyše na disku / na vymazanie ({count}):", count=len(to_remove))
        txt_linker = _tr("win_snap_diff_linker", "🔗 Linker moduly ({count}):", count=len(linker_modules))
        txt_apt = _tr("win_snap_diff_apt_change", "🟡 Zmeny APT stavu ({count}):", count=len(state_changes))
        txt_unch = _tr("win_snap_diff_unchanged", "⚪ Nezmenené balíčky ({count}):", count=len(unchanged))

        html = f"""
        <h3>📄 {snap_data['filename']}</h3>
        <p><b>{txt_date}</b> {created}</p>
        <hr style="border: 0; border-top: 1px solid #333333;">
        <p><b style="color: #2ecc71;">{txt_miss}</b><br>
        {', '.join(missing) if missing else f'<i>{txt_none}</i>'}</p>

        <p><b style="color: #3498db;">{txt_ver}</b><br>
        {ver_html if version_changes else f'<i>{txt_none}</i>'}</p>

        <p><b style="color: #e74c3c;">{txt_rem}</b><br>
        {', '.join(to_remove) if to_remove else f'<i>{txt_none}</i>'}</p>

        <p><b style="color: #9b59b6;">{txt_linker}</b><br>
        {', '.join(linker_modules) if linker_modules else f'<i>{txt_none}</i>'}</p>

        <p><b style="color: #f1c40f;">{txt_apt}</b><br>
        {', '.join(state_changes) if state_changes else f'<i>{txt_none}</i>'}</p>

        <p><b style="color: #aaaaaa;">{txt_unch}</b><br>
        {', '.join(unchanged) if unchanged else f'<i>{txt_none}</i>'}</p>
        """
        self.txt_detail.setHtml(html)
        self.lbl_status.setText(_tr("win_snap_diff_ready", "✅ Analýza rozdielov pre {name} pripravená.", name=snap_data['filename']))

    @pyqtSlot(str)
    def _on_diff_error(self, err_msg: str):
        self.txt_detail.setPlainText(f"Error: {err_msg}")
        self.lbl_status.setText(_tr("win_snap_diff_err", "❌ Chyba pri výpočte rozdielov."))

    def _run_worker_with_progress(self, worker: _SnapshotActionWorker, title: str, message: str):
        self.current_worker = worker
        log_dialog = SnapshotActionLogDialog(self, worker, title, message)
        log_dialog.exec()
        self.refresh_snapshots_list()

    def create_new_snapshot(self):
        default_name = datetime.now().strftime("%Y%m%d_%H%M")
        title = _tr("win_snap_dlg_new_title", "Nový snapshot")
        msg = _tr("win_snap_dlg_new_msg", "Zadajte názov alebo poznámku pre snapshot:")

        name, ok = QInputDialog.getText(self, title, msg, text=default_name)
        if not ok or not name.strip():
            return

        worker = _SnapshotActionWorker(
            action_type="create",
            venv_path=self.venv_path,
            core=self.core,
            snapshot_name=name.strip()
        )
        self._run_worker_with_progress(
            worker, 
            _tr("win_snap_log_create_title", "Vytváranie nového snapshotu"), 
            _tr("win_snap_log_create_header", "📷 Ukladám aktuálny stav kontajnera do TOML kapsuly...")
        )

    def apply_selected_snapshot(self):
        snap_data = self._get_selected_snapshot()
        if not snap_data:
            return

        title = _tr("win_snap_dlg_confirm", "Potvrdenie")
        msg = _tr(
            "win_snap_dlg_apply_msg", 
            "Naozaj chcete vykonať obnovu (Rollback) kontajnera zo snapshotu:\n'{name}'?\n\nBalíčky v tomto venv budú presne zosúladené so stavom v snapshote.",
            name=snap_data['filename']
        )
        
        if CustomMessageBox.question(self, title, msg) != QMessageBox.StandardButton.Yes:
            return

        worker = _SnapshotActionWorker(
            action_type="apply",
            venv_path=self.venv_path,
            core=self.core,
            snapshot_toml_path=snap_data["path"]
        )
        self._run_worker_with_progress(
            worker, 
            _tr("win_snap_log_apply_title", "Prebieha obnova kontajnera (Rollback)"), 
            _tr("win_snap_log_apply_header", "🔄 Zosúlaďujem balíčky a APT stav podľa zvoleného snapshotu...")
        )

    def delete_selected_snapshot(self):
        snap_data = self._get_selected_snapshot()
        if not snap_data:
            return

        title = _tr("win_snap_dlg_del_title", "Zmazať?")
        msg = _tr("win_snap_dlg_del_msg", "Naozaj chcete natrvalo odstrániť snapshot '{name}'?", name=snap_data['filename'])
        
        if CustomMessageBox.question(self, title, msg) != QMessageBox.StandardButton.Yes:
            return

        try:
            if os.path.exists(snap_data["path"]):
                os.remove(snap_data["path"])
            self.refresh_snapshots_list()
        except Exception as e:
            err_title = _tr("win_snap_dlg_err_title", "Chyba")
            CustomMessageBox.critical(self, err_title, str(e))