#----------------------------------------------------
# Súbor: windows/local_packages_window.py
# Správa lokálnych balíčkov s asynchrónnym linkerom
# a vyskakovacím akčným oknom (LanguageBridge)
#----------------------------------------------------

import os
import json
from PyQt6.QtWidgets import (
    QDialog, QTableWidgetItem, QHeaderView, QWidget, QVBoxLayout, 
    QHBoxLayout, QLabel, QPushButton, QTextEdit, QTableWidget
)
from PyQt6 import uic
from PyQt6.QtCore import Qt, QThread, pyqtSignal, pyqtSlot, QTimer

from core._path import Paths
from core.logic.sluzby.language_bridge import LanguageBridge
from core.logic.sluzby.windows_location import WindowLocation
from core.logic.sluzby.system.os_detector import OSDetector, OSType
from windows.custom_title_bar import CustomTitleBar
from windows.custom_message_box import CustomMessageBox

from core.core_bridge import CoreBridge
from core.core_states import LinkerOperationStatus


def _tr(key: str, default: str, **kwargs) -> str:
    val = LanguageBridge.translate(key, default)
    if kwargs:
        try:
            return val.format(**kwargs)
        except Exception:
            pass
    return val


# =============================================================================
# WORKER PRE LINKOVANIE A INŠTALÁCIU ZÁVISLOSTÍ
# =============================================================================
class LinkerWorker(QThread):
    log_signal = pyqtSignal(str)
    finished_signal = pyqtSignal(LinkerOperationStatus, str)

    def __init__(self, core, venv_path, selected_items):
        super().__init__()
        self.core = core
        self.venv_path = venv_path
        self.selected_items = selected_items

    def run(self):
        status, error_msg = CoreBridge.apply_local_links(
            self.core, 
            self.venv_path, 
            self.selected_items, 
            self.log_signal.emit
        )
        self.finished_signal.emit(status, error_msg)


# =============================================================================
# VYSKAKOVACIE OKNO SO ŽIVÝM LOGOM PRE DANÚ AKCIU
# =============================================================================
class LinkerActionLogDialog(QDialog):
    def __init__(self, parent, worker: LinkerWorker, title: str, header_text: str):
        super().__init__(parent)
        self.worker = worker
        self.status = LinkerOperationStatus.ERROR
        self.error_msg = ""

        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Dialog)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setObjectName("LinkerActionLogDialog")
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
        self.title_bar.btn_close.setEnabled(False)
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
        content_layout.addWidget(self.txt_log, 1)

        bottom_bar = QHBoxLayout()
        self.lbl_status = QLabel(_tr("local_pkg_log_running", "⏳ Prebieha operácia, čakajte prosím..."))
        bottom_bar.addWidget(self.lbl_status)
        bottom_bar.addStretch()

        self.btn_ok = QPushButton(_tr("btn_ok", "OK"))
        self.btn_ok.setObjectName("btn_ok")
        self.btn_ok.setMinimumWidth(90)
        self.btn_ok.setEnabled(False)
        self.btn_ok.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_ok.clicked.connect(self.accept)
        bottom_bar.addWidget(self.btn_ok)

        content_layout.addLayout(bottom_bar)
        self.main_layout.addWidget(content_widget, 1)

        self.worker.log_signal.connect(self._append_log)
        self.worker.finished_signal.connect(self._on_worker_finished)
        self.worker.start()

    @pyqtSlot(str)
    def _append_log(self, text: str):
        self.txt_log.append(text)
        self.txt_log.ensureCursorVisible()

    @pyqtSlot(LinkerOperationStatus, str)
    def _on_worker_finished(self, status: LinkerOperationStatus, error_msg: str):
        self.status = status
        self.error_msg = error_msg
        
        self.btn_ok.setEnabled(True)
        self.btn_ok.setFocus()
        self.title_bar.btn_close.setEnabled(True)

        if status in (LinkerOperationStatus.SUCCESS, LinkerOperationStatus.NO_CHANGES):
            self.lbl_status.setText(_tr("local_pkg_log_success", "✅ Operácia bola úspešne dokončená."))
        else:
            self.lbl_status.setText(_tr("local_pkg_log_error", "❌ Operácia zlyhala. Skontrolujte log vyššie."))

    def closeEvent(self, event):
        if self.worker.isRunning():
            event.ignore()
            return
        event.accept()


# =============================================================================
# HLAVNÉ OKNO SPRÁVY LOKÁLNYCH BALÍČKOV
# =============================================================================
class LocalPackagesWindow(QDialog):
    def __init__(self, parent, venv_path):
        super().__init__(parent)
        self.core = parent.core
        self.venv_path = venv_path
        self.venv_name = os.path.basename(venv_path)
        
        if LanguageBridge._provider is None and self.core:
            lang_mgr = getattr(self.core, "language_manager", None) or getattr(self.core, "lang_manager", None)
            if lang_mgr:
                LanguageBridge.register_provider(lang_mgr)

        self.linker_thread = None
        
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Dialog)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setObjectName("LocalPackagesWindow")
        
        uic.loadUi(Paths.get_ui_file_path("local_packages_window.ui"), self)
        
        self.resize(1150, 720)
        self.setMinimumSize(900, 520)

        self.title_bar = CustomTitleBar(self)
        self.title_bar.setFixedHeight(35)
        self.title_bar.btn_minimize.show()
        self.title_bar.btn_maximize.show()
        self.title_bar.btn_about.hide()

        self.main_layout.insertWidget(0, self.title_bar)
        self.main_layout.setContentsMargins(1, 1, 1, 1)
        
        self.setup_ui()
        self.connect_signals()
        self.retranslate_ui()
        
        LanguageBridge.connect_language_changed(self.retranslate_ui)
        WindowLocation.restore_position(self, "local_packages_window")
        self.refresh_list()

    def setup_ui(self):
        self.table_packages.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table_packages.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)

        self.table_packages.setWordWrap(True)
        v_header = self.table_packages.verticalHeader()
        v_header.setDefaultSectionSize(34)
        v_header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)

        header = self.table_packages.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Fixed)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Fixed)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)

        self.table_packages.setColumnWidth(0, 240)
        self.table_packages.setColumnWidth(1, 90)
        self.table_packages.setColumnWidth(2, 130)

        if hasattr(self, 'log_output'):
            self.log_output.setFixedHeight(120)

    def retranslate_ui(self, *args, **kwargs):
        title = _tr("win_local_pkg_title", "Lokálne balíčky: {name}", name=self.venv_name)
        self.setWindowTitle(title)
        if hasattr(self, 'title_bar'):
            self.title_bar.lbl_title.setText(title)

        if hasattr(self, 'lbl_header'):
            self.lbl_header.setText(_tr("local_pkg_header", "Lokálne balíčky pre: {name}", name=self.venv_name))
            
        if hasattr(self, 'btn_refresh'):
            self.btn_refresh.setText(_tr("local_pkg_btn_refresh", "🔄 Obnoviť"))
            
        if hasattr(self, 'btn_apply'):
            self.btn_apply.setText(_tr("local_pkg_btn_apply", "💾 Uložiť zmeny (Prelinkovať)"))

        if hasattr(self, 'table_packages'):
            self.table_packages.setHorizontalHeaderLabels([
                _tr("col_local_pkg_name", "Názov balíčka"),
                _tr("col_local_pkg_version", "Verzia"),
                _tr("col_local_pkg_status", "Stav"),
                _tr("col_local_pkg_description", "Stručný popis")
            ])

    def connect_signals(self):
        self.btn_refresh.clicked.connect(self.refresh_list)
        self.btn_apply.clicked.connect(self.apply_changes)

    @pyqtSlot(str)
    def log(self, message):
        self.log_output.append(message)
        scrollbar = self.log_output.verticalScrollBar()
        scrollbar.setValue(scrollbar.maximum())

    def _set_ui_locked(self, locked: bool):
        self.btn_refresh.setEnabled(not locked)
        self.btn_apply.setEnabled(not locked)
        self.table_packages.setEnabled(not locked)

    def _get_state_file_path(self):
        if OSDetector.get_type() == OSType.WINDOWS:
            site_packages_dir = os.path.join(self.venv_path, "Lib", "site-packages")
            return os.path.join(site_packages_dir, "venvhub.json")

        lib_dir = os.path.join(self.venv_path, "lib")
        if os.path.isdir(lib_dir):
            try:
                for entry in sorted(os.listdir(lib_dir)):
                    if entry.startswith("python"):
                        candidate = os.path.join(lib_dir, entry, "site-packages")
                        if os.path.isdir(candidate):
                            return os.path.join(candidate, "venvhub.json")
            except OSError:
                pass

        return os.path.join(self.venv_path, "lib", "site-packages", "venvhub.json")

    def _adjust_row_heights(self):
        self.table_packages.resizeRowsToContents()
        for r in range(self.table_packages.rowCount()):
            if self.table_packages.rowHeight(r) < 34:
                self.table_packages.setRowHeight(r, 34)

    def refresh_list(self):
        self.table_packages.setRowCount(0)
        local_root = getattr(self.core, 'local_packages_root', "")
        
        if not local_root or not os.path.exists(local_root):
            self.log(_tr("local_pkg_err_no_root", "⚠️ Upozornenie: Cesta k lokálnym balíčkom nie je nastavená alebo neexistuje."))
            return
            
        state_path = self._get_state_file_path()
        linked_packages = set()
        if os.path.exists(state_path):
            try:
                with open(state_path, 'r', encoding='utf-8') as f:
                    linked_packages = set(json.load(f).keys())
            except Exception as e:
                self.log(_tr("local_pkg_err_read", "Chyba pri čítaní stavového súboru: {error}", error=str(e)))

        self.log(_tr("local_pkg_log_loading", "🔄 Načítavam dostupné lokálne balíčky..."))
        loaded_count = 0
        
        for item in os.listdir(local_root):
            pkg_path = os.path.join(local_root, item)
            if os.path.isdir(pkg_path):
                meta_path = os.path.join(pkg_path, "local_meta.json")
                if os.path.exists(meta_path):
                    try:
                        with open(meta_path, 'r', encoding='utf-8') as f:
                            meta = json.load(f)
                            
                        display_name = meta.get("name", item)
                        pkg_version = meta.get("version", "1.0.0")
                        pkg_desc = str(meta.get("short_description", ""))
                        is_linked = item in linked_packages
                        
                        self._add_row_to_table(display_name, pkg_version, pkg_path, is_linked, pkg_desc)
                        loaded_count += 1
                    except Exception as e:
                        self.log(f"⚠️ Chyba pri čítaní {meta_path}: {e}")

        QTimer.singleShot(0, self._adjust_row_heights)
        self.log(_tr("local_pkg_log_loaded", "✅ Boli úspešne načítané {count} lokálne balíčky.", count=loaded_count))

    def _add_row_to_table(self, display_name, version, full_path, is_linked, description):
        row = self.table_packages.rowCount()
        self.table_packages.insertRow(row)
        
        item_name = QTableWidgetItem(display_name)
        item_name.setFlags(item_name.flags() | Qt.ItemFlag.ItemIsUserCheckable)
        item_name.setCheckState(Qt.CheckState.Checked if is_linked else Qt.CheckState.Unchecked)
        item_name.setData(Qt.ItemDataRole.UserRole, os.path.normpath(full_path))
        self.table_packages.setItem(row, 0, item_name)
        
        item_ver = QTableWidgetItem(version)
        item_ver.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
        self.table_packages.setItem(row, 1, item_ver)
        
        status_text = _tr("local_pkg_status_linked", "✅ Prelinkované") if is_linked else "-"
        item_status = QTableWidgetItem(status_text)
        item_status.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
        self.table_packages.setItem(row, 2, item_status)
        
        item_desc = QTableWidgetItem(description)
        self.table_packages.setItem(row, 3, item_desc)

    def apply_changes(self):
        if self.linker_thread and self.linker_thread.isRunning():
            return
            
        selected_items_data = []
        for row in range(self.table_packages.rowCount()):
            item_name = self.table_packages.item(row, 0)
            if item_name.checkState() == Qt.CheckState.Checked:
                selected_items_data.append({
                    'name': item_name.text(), 
                    'path': item_name.data(Qt.ItemDataRole.UserRole)
                })

        self.log(_tr("local_pkg_log_start_apply", "⚙️ Spúšťam prelinkovanie a kontrolu závislostí..."))
        self._set_ui_locked(True)

        self.linker_thread = LinkerWorker(self.core, self.venv_path, selected_items_data)
        self.linker_thread.log_signal.connect(self.log, Qt.ConnectionType.QueuedConnection)

        dlg_title = _tr("local_pkg_action_title", "Prebieha prelinkovanie balíčkov")
        dlg_header = _tr("local_pkg_action_header", "🔗 Zapisujem prelinkovania a inštalujem závislosti...")
        
        dialog = LinkerActionLogDialog(self, self.linker_thread, dlg_title, dlg_header)
        dialog.exec()

        status = dialog.status
        error_msg = dialog.error_msg

        if self.linker_thread:
            self.linker_thread.wait(1000)
            self.linker_thread = None

        self._set_ui_locked(False)

        if status in (LinkerOperationStatus.SUCCESS, LinkerOperationStatus.NO_CHANGES):
            self.refresh_list()
        elif status == LinkerOperationStatus.MISSING_LOCAL_DEP:
            self.refresh_list()
            title = _tr("title_error", "Chyba")
            CustomMessageBox.critical(self, title, error_msg)
        elif status == LinkerOperationStatus.DEPENDENCY_ERROR:
            self.refresh_list()
            title = _tr("title_warning", "Upozornenie")
            display_msg = error_msg if error_msg else _tr(
                "msg_dep_install_err", 
                "Inštalácia externých závislostí zlyhala.\nSkontrolujte log pre viac informácií."
            )
            CustomMessageBox.warning(self, title, display_msg)
        elif status == LinkerOperationStatus.ERROR:
            self.refresh_list()
            title = _tr("title_critical_error", "Kritická chyba")
            CustomMessageBox.critical(self, title, error_msg)

    def closeEvent(self, event):
        LanguageBridge.disconnect_language_changed(self.retranslate_ui)
        WindowLocation.save_position(self, "local_packages_window")
        if self.linker_thread and self.linker_thread.isRunning():
            self.linker_thread.quit()
            self.linker_thread.wait(1000)
        super().closeEvent(event)