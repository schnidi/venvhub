#-------------------------------------------------------------------------------
# Súbor: windows/manager.py
# Hlavné riadiace okno MasterManager pre správu projektov, virtuálnych prostredí,
# balíčkov, profilov a nastavení aplikácie VenvHub Pro.
# Plne prepojené na mostík jadra CoreBridge a jazykový mostík LanguageBridge.
#-------------------------------------------------------------------------------

import os
import warnings
from PyQt6.QtWidgets import (
    QApplication,
    QWidget,
    QFileDialog,
    QTableWidgetItem,
    QHeaderView,
    QTextEdit,
    QTreeWidgetItem,
    QInputDialog,
    QMessageBox,
    QTreeWidgetItemIterator,
    QMenu,
    QScrollArea,
    QFrame,
    QVBoxLayout,
)
from PyQt6 import uic
from PyQt6.QtCore import pyqtSignal, Qt, QThread, QTimer

from core._path import Paths
from core.core_bridge import CoreBridge
from core.logic.sluzby.language_bridge import LanguageBridge
from core.logic.sluzby.system.os_detector import OSDetector
from core.logic.sluzby.system.os_detector_states import OSType, OSKey

from core.logic.button.manager.create import CreateVenvHandler
from core.logic.button.manager.activate import ActivateHandler
from core.logic.button.manager.delete import DeleteHandler
from core.logic.button.manager.row_actions import RowActionHandler
from core.logic.pip_manager import PipManager

from windows.pip_manager_window import PipManagerWindow
from core.logic.button.manager.clone import CloneHandler
from core.logic.skin_manager import SkinManager
from windows.builder_window import BuilderWindow

from windows.custom_title_bar import CustomTitleBar
from core.logic.button.manager.py_launcher import ScriptLauncherHandler
from core.logic.sluzby.drag_and_drop import AdvancedDragDropTable

from windows.python_ver import PythonVerWindow
from windows.autostart_window import AutostartWindow
from windows.pip_e_window import PipEWindow
from windows.local_packages_window import LocalPackagesWindow

from windows.vscode_user import VSCodeUserWindow
from core.logic.vscode_user.profile_manager import VSCodeProfileManager
from core.logic.vscode_user.start_vs_code_user import VSCodeLauncher
from core.logic.sluzby.windows_location import WindowLocation
from core.logic.box.ide_settings import IDESettingsHandler

from windows.custom_message_box import CustomMessageBox
from windows.venv_tree_window import VenvTreeWindow
from windows.package_security_audit import PackageSecurityAuditDialog
from windows.security_window import SecurityWindow
from windows.uv_setup_window import UVSetupWindow

from core.logic.button.manager.pdf_audit import PdfAuditHandler


class _RestoreTomlWorker(QThread):
    log_signal = pyqtSignal(str)
    finished_signal = pyqtSignal(bool)

    def __init__(self, venv_path: str, toml_path: str, core):
        super().__init__(None)
        self.venv_path = venv_path
        self.toml_path = toml_path
        self.core = core

    def run(self):
        from core.logic.sluzby.venv.venv_snapshot_engine import VenvSnapshotEngine
        try:
            success = VenvSnapshotEngine.apply_snapshot(
                venv_path=self.venv_path,
                snapshot_toml_path=self.toml_path,
                core=self.core,
                log_callback=self.log_signal.emit,
                status_callback=None,
            )
        except Exception as e:
            self.log_signal.emit(f"❌ {e}")
            success = False
        self.finished_signal.emit(success)


class MasterManager(QWidget):
    """
    Hlavné okno aplikácie poskytujúce správu prostredí, multi-run skupín,
    autostartu, vzhľadu a systémových nastavení.
    """
    config_changed = pyqtSignal()
    theme_changed = pyqtSignal()
    _retiring_workers: list[QThread] = []

    def __init__(self, core):
        super().__init__()
        self.core = core
        self._is_shutting_down = False

        self.setWindowFlags(Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        uic.loadUi(Paths.get_ui_file_path("manager.ui"), self)

        # Dynamická výmena tabuľky za pokročilú drag & drop tabuľku
        old_table = self.table_group_members
        parent_layout = old_table.parentWidget().layout()
        self.table_group_members = AdvancedDragDropTable(self.group_multi_members, orientation="vertical")
        self.table_group_members.setObjectName("table_group_members")
        self.table_group_members.setColumnCount(3)
        parent_layout.replaceWidget(old_table, self.table_group_members)
        old_table.hide()
        old_table.deleteLater()

        self.pip_window = None
        self.local_pkg_window = None
        self.pip_e_window = None
        self.vscode_user_window = None
        self.venv_tree_window = None
        self.sec_audit_window = None
        self._snapshot_window = None
        self._restore_worker: _RestoreTomlWorker | None = None

        self.title_bar = CustomTitleBar(self)
        self.title_bar_layout.addWidget(self.title_bar)

        self.main_layout_manager.setContentsMargins(1, 1, 1, 1)
        self.setWindowTitle(LanguageBridge.translate("manager_window_title", "VenvHub Pro - Správca"))

        self.selected_venv_path = None

        self.py_list = []
        self.refresh_python_combo()

        if not hasattr(self, 'log_output'):
            self.log_output = QTextEdit(self)
            self.log_output.setReadOnly(True)
            self.main_layout.addWidget(self.log_output)

        self.setup_table_style()
        self.init_connections()
        self.setup_multi_run_tab()

        self.builder_window = BuilderWindow(self.core, self)
        self.builder_v_layout.addWidget(self.builder_window)

        self.python_ver_window = PythonVerWindow(self)
        self.local_python_v_layout.addWidget(self.python_ver_window)

        # Inicializácia a vloženie AutostartWindow
        self.autostart_window = AutostartWindow(self.core, self)
        self.container_v_layout.addWidget(self.autostart_window)

        self.config_changed.connect(self.autostart_window.sync_with_core)

        # Inicializácia a vloženie UVSetupWindow a SecurityWindow pod Správcu balíčkov
        self.security_window = SecurityWindow(self.core, self)
        self.uv_setup_window = UVSetupWindow(self.core, self)
        if hasattr(self, "group_package_manager"):
            pkg_layout = self.group_package_manager.parentWidget().layout()
            if pkg_layout:
                idx = pkg_layout.indexOf(self.group_package_manager)
                if idx != -1:
                    pkg_layout.insertWidget(idx + 1, self.security_window)
                    pkg_layout.insertWidget(idx + 1, self.uv_setup_window)
                else:
                    pkg_layout.addWidget(self.uv_setup_window)
                    pkg_layout.addWidget(self.security_window)
        elif hasattr(self, "settings_v_layout"):
            self.settings_v_layout.addWidget(self.uv_setup_window)
            self.settings_v_layout.addWidget(self.security_window)

        # Zabalenie záložky Nastavenia do QScrollArea (aby mal jazdec a nerozťahoval okno mimo plochu)
        self._wrap_settings_tab_in_scroll_area()

        # Pasívny listener pre zmenu stavu IDE v riadkoch tabuľky
        IDESettingsHandler.connect_ide_changed(self.on_ide_state_changed)

        app = QApplication.instance()
        if app is not None:
            app.aboutToQuit.connect(self._final_shutdown)

        self.retranslate_ui()
        self.refresh_ui_from_config()

        if OSDetector.get(OSKey.OS_TYPE) != OSType.WINDOWS.value:
            self.tab_widget.setTabVisible(1, False)  # Hromadné Spúšťanie (Multi-run)
            self.tab_widget.setTabVisible(2, False)  # Kontajner / Autostart
            self.tab_widget.setTabVisible(4, False)  # PyInstaller Builder
            self.tab_widget.setTabVisible(5, False)  # Local Python (Embed)
            self.tab_widget.setCurrentIndex(0)

        WindowLocation.restore_position(self, "manager_window")
        self.resize(950, 700)

    def _wrap_settings_tab_in_scroll_area(self):
        """Obalí obsah záložky Nastavenia do QScrollArea, aby mal posuvník a nerozťahoval okno mimo obrazovku."""
        if not hasattr(self, "tab_widget") or self.tab_widget.count() <= 3:
            return

        settings_tab = self.tab_widget.widget(3)
        if settings_tab is None:
            return

        existing_scroll = settings_tab.findChild(QScrollArea)
        if existing_scroll is not None:
            existing_scroll.setWidgetResizable(True)
            existing_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
            existing_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
            return

        orig_layout = settings_tab.layout()
        if orig_layout is None:
            return

        scroll_area = QScrollArea(settings_tab)
        scroll_area.setObjectName("settings_scroll_area")
        scroll_area.setWidgetResizable(True)
        scroll_area.setFrameShape(QFrame.Shape.NoFrame)
        scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        scroll_area.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        scroll_area.setStyleSheet("#settings_scroll_area { background: transparent; border: none; }")

        scroll_content = QWidget(scroll_area)
        scroll_content.setObjectName("settings_scroll_content")
        scroll_content.setStyleSheet("#settings_scroll_content { background: transparent; }")

        scroll_layout = QVBoxLayout(scroll_content)
        scroll_layout.setContentsMargins(orig_layout.contentsMargins())
        scroll_layout.setSpacing(orig_layout.spacing())

        while orig_layout.count() > 0:
            item = orig_layout.takeAt(0)
            if item is None:
                continue
            w = item.widget()
            if w is not None:
                scroll_layout.addWidget(w)
            elif item.layout() is not None:
                scroll_layout.addLayout(item.layout())
            elif item.spacerItem() is not None:
                scroll_layout.addItem(item.spacerItem())

        scroll_area.setWidget(scroll_content)

        orig_layout.setContentsMargins(0, 0, 0, 0)
        orig_layout.setSpacing(0)
        orig_layout.addWidget(scroll_area)

    def on_ide_state_changed(self, payload=None):
        """Aktualizuje ikony a stavy tlačidiel editora vo všetkých riadkoch tabuľky venvov."""
        if self._is_shutting_down:
            return
        for row in range(self.table_venvs.rowCount()):
            act = self.table_venvs.cellWidget(row, 3)
            if act and hasattr(act, "btn_vscode"):
                IDESettingsHandler.apply_ide_button_state(act.btn_vscode, self.core)

    @staticmethod
    def _disconnect_worker_signals(worker: QThread, signal_names: tuple[str, ...]):
        if worker is None:
            return
        for name in signal_names:
            sig = getattr(worker, name, None)
            if sig is not None:
                try:
                    with warnings.catch_warnings():
                        warnings.simplefilter("ignore", RuntimeWarning)
                        sig.disconnect()
                except (TypeError, RuntimeError):
                    pass

    @classmethod
    def _retire_restore_worker(cls, worker: _RestoreTomlWorker | None):
        if worker is None:
            return
        cls._disconnect_worker_signals(worker, ("log_signal", "finished_signal", "finished"))

        if not worker.isRunning():
            try:
                worker.wait()
            except RuntimeError:
                pass
            return

        if worker not in cls._retiring_workers:
            cls._retiring_workers.append(worker)

        def _cleanup():
            try:
                if worker.isRunning():
                    worker.wait(100)
                    if worker.isRunning():
                        return
                else:
                    worker.wait()
            except RuntimeError:
                pass
            cls._disconnect_worker_signals(worker, ("log_signal", "finished_signal", "finished"))
            if worker in cls._retiring_workers:
                cls._retiring_workers.remove(worker)

        worker.finished.connect(lambda: QTimer.singleShot(0, _cleanup), Qt.ConnectionType.QueuedConnection)

    def _close_auxiliary_windows(self):
        """Bezpečne zatvorí dočasné podokná pri skrytí alebo vypnutí Správcu."""
        for attr in (
            "pip_window",
            "local_pkg_window",
            "pip_e_window",
            "vscode_user_window",
            "venv_tree_window",
            "sec_audit_window",
            "_snapshot_window",
        ):
            win = getattr(self, attr, None)
            if win is not None:
                try:
                    if win.close():
                        setattr(self, attr, None)
                except RuntimeError:
                    setattr(self, attr, None)

    def _final_shutdown(self):
        """Úplné uvoľnenie spojení a vlákien pri vypínaní celej aplikácie."""
        if self._is_shutting_down:
            return
        self._is_shutting_down = True

        self._close_auxiliary_windows()
        IDESettingsHandler.disconnect_ide_changed(self.on_ide_state_changed)

        if self._restore_worker is not None:
            self._retire_restore_worker(self._restore_worker)
            self._restore_worker = None

        if hasattr(self, "python_ver_window") and self.python_ver_window is not None:
            self.python_ver_window.cleanup()

        if hasattr(self, "title_bar") and self.title_bar is not None:
            if hasattr(self.title_bar, "cleanup"):
                self.title_bar.cleanup()

        if hasattr(self, "autostart_window") and self.autostart_window is not None:
            try:
                self.config_changed.disconnect(self.autostart_window.sync_with_core)
            except (TypeError, RuntimeError):
                pass

    def showEvent(self, event):
        super().showEvent(event)
        if not self._is_shutting_down:
            self.on_ide_state_changed()

    def closeEvent(self, event):
        """
        Uloží pozíciu okna a zatvorí dočasné podokná.
        Keďže OpenManagerHandler drží MasterManager ako opakovane zobrazované okno,
        trvalé spojenia odpájame až pri vypnutí celej aplikácie.
        """
        WindowLocation.save_position(self, "manager_window")
        self._close_auxiliary_windows()

        if hasattr(self, "python_ver_window") and self.python_ver_window is not None:
            self.python_ver_window._stop_check_thread()

        if self._restore_worker is not None:
            self._retire_restore_worker(self._restore_worker)
            self._restore_worker = None

        app = QApplication.instance()
        if app is not None and app.closingDown():
            self._final_shutdown()

        event.accept()

    def retranslate_ui(self):
        """Preloží všetky textové prvky okna cez LanguageBridge."""
        if self._is_shutting_down:
            return

        LanguageBridge.translate_window(self)

        title_text = LanguageBridge.translate("manager_window_title", "VenvHub Pro - Správca")
        self.setWindowTitle(title_text)

        if hasattr(self, "title_bar") and self.title_bar:
            self.title_bar.lbl_title.setText(title_text)

        self.tab_widget.setTabText(0, LanguageBridge.translate("tab_venvs", "Správa Venvs"))
        self.tab_widget.setTabText(1, LanguageBridge.translate("tab_multi", "Hromadné Spúšťanie (Multi-run)"))
        self.tab_widget.setTabText(2, LanguageBridge.translate("tab_container", "Kontajner / Autostart"))
        self.tab_widget.setTabText(3, LanguageBridge.translate("tab_settings", "Nastavenia"))
        self.tab_widget.setTabText(4, LanguageBridge.translate("tab_builder", "PyInstaller Builder"))
        self.tab_widget.setTabText(5, LanguageBridge.translate("tab_local_python", "Local Python"))

        if hasattr(self, "autostart_window") and self.autostart_window:
            self.autostart_window.retranslate_ui()

        if hasattr(self, "security_window") and self.security_window:
            self.security_window.retranslate_ui()

        if hasattr(self, "uv_setup_window") and self.uv_setup_window:
            self.uv_setup_window.retranslate_ui()

        if hasattr(self, "lbl_manager_script"):
            self.lbl_manager_script.setText(LanguageBridge.translate("lbl_manager_script", "Spúšťací skript:"))
        if hasattr(self, "edit_manager_script"):
            self.edit_manager_script.setPlaceholderText(LanguageBridge.translate("ph_manager_script", "napr. main.py"))

        self.table_venvs.horizontalHeaderItem(0).setText(LanguageBridge.translate("col_venv_name_1", "Názov venv"))
        self.table_venvs.horizontalHeaderItem(1).setText(LanguageBridge.translate("col_version", "Verzia"))
        self.table_venvs.horizontalHeaderItem(2).setText(LanguageBridge.translate("col_status", "Stav"))
        self.table_venvs.horizontalHeaderItem(3).setText(LanguageBridge.translate("col_actions", "Akcie"))
        self.group_pip.setTitle(LanguageBridge.translate("group_pip", "Pip Manažér (vyberte venv v tabuľke)"))
        self.lbl_selected_venv.setText(LanguageBridge.translate("lbl_selected_venv_none", "Zvolený: ---"))
        self.group_multi_groups.setTitle(LanguageBridge.translate("group_multi_groups", "Skupiny"))
        self.group_multi_available.setTitle(LanguageBridge.translate("group_multi_available", "Dostupné projekty"))
        self.btn_save_group.setText(LanguageBridge.translate("btn_save_group", "Uložiť zmeny v skupine"))
        self.tree_all_projects.headerItem().setText(0, LanguageBridge.translate("col_project_venv", "Projekt / Venv"))

        if not self.table_group_members.horizontalHeaderItem(0):
            self.table_group_members.setHorizontalHeaderLabels(["", "", ""])
        self.table_group_members.horizontalHeaderItem(0).setText(LanguageBridge.translate("col_project", "Projekt"))
        self.table_group_members.horizontalHeaderItem(1).setText(LanguageBridge.translate("col_venv_name", "Venv"))
        self.table_group_members.horizontalHeaderItem(2).setText(LanguageBridge.translate("col_script", "Spúšťací skript"))

        current_group_item = self.list_multi_groups.currentItem()
        if current_group_item:
            group_name = current_group_item.text()
            self.group_multi_members.setTitle(
                LanguageBridge.translate("fmt_group_members", "Členovia skupiny: {0}").format(group_name)
            )
        else:
            self.group_multi_members.setTitle(LanguageBridge.translate("fmt_group_members_none", "Členovia skupiny: ---"))

        self.group_paths.setTitle(LanguageBridge.translate("group_paths", "Základné cesty"))
        if hasattr(self, "lbl_pip_e_pkg"):
            self.lbl_pip_e_pkg.setText(LanguageBridge.translate("lbl_pip_e_pkg", "Lokálne balíčky (pip -e):"))
        if hasattr(self, "lbl_active_ide"):
            self.lbl_active_ide.setText(LanguageBridge.translate("lbl_active_ide", "Predvolený editor (IDE):"))
        if hasattr(self, "lbl_portable_vscode"):
            self.lbl_portable_vscode.setText(LanguageBridge.translate("lbl_portable_vscode", "Prenosný VS Code:"))
        if hasattr(self, "lbl_portable_cursor"):
            self.lbl_portable_cursor.setText(LanguageBridge.translate("lbl_portable_cursor", "Prenosný Cursor:"))

        self.group_themes.setTitle(LanguageBridge.translate("group_themes", "Vzhľad aplikácie (Skiny)"))
        self.lbl_active_theme.setText(LanguageBridge.translate("lbl_active_theme", "Aktívna téma:"))
        self.btn_import_theme.setText(LanguageBridge.translate("btn_import_theme", "Importovať tému..."))

        if hasattr(self, "group_package_manager"):
            self.group_package_manager.setTitle(
                LanguageBridge.translate("group_pkg_manager", "Správca balíčkov (Rýchlosť inštalácie)")
            )
            self.lbl_pkg_manager.setText(LanguageBridge.translate("lbl_pkg_manager", "Predvolený inštalátor:"))
            self.combo_pkg_manager.setItemText(0, LanguageBridge.translate("opt_pip", "Základný (Pip)"))
            self.combo_pkg_manager.setItemText(1, LanguageBridge.translate("opt_uv", "Ultra rýchly (UV - Astral)"))

        if hasattr(self, "combo_active_ide"):
            IDESettingsHandler.populate_combo(self.combo_active_ide, self.core)

        self.refresh_table()
        self.populate_projects_tree()
        self.populate_multi_groups_list()

        if hasattr(self, "python_ver_window") and self.python_ver_window:
            self.python_ver_window.retranslate_ui()
        if hasattr(self, "vscode_user_window") and self.vscode_user_window and self.vscode_user_window.isVisible():
            self.vscode_user_window.retranslate_ui()
        if hasattr(self, "local_pkg_window") and self.local_pkg_window and self.local_pkg_window.isVisible():
            self.local_pkg_window.retranslate_ui()
        if self.pip_window and self.pip_window.isVisible():
            self.pip_window.retranslate_ui()
        if hasattr(self, "venv_tree_window") and self.venv_tree_window and self.venv_tree_window.isVisible():
            self.venv_tree_window.retranslate_ui()
        if hasattr(self, "sec_audit_window") and self.sec_audit_window and self.sec_audit_window.isVisible():
            self.sec_audit_window.retranslate_ui()
        if hasattr(self, "builder_window") and self.builder_window:
            self.builder_window.retranslate_ui()

    def init_connections(self):
        """Prepojí signály tlačidiel, comboboxov a tabuliek."""
        self.btn_set_proj.clicked.connect(self.select_projects_root)
        self.btn_set_hub.clicked.connect(self.select_hub_root)
        self.btn_refresh_projs.clicked.connect(self.refresh_projects_combo)
        self.combo_projs.currentTextChanged.connect(self.on_project_changed)

        if hasattr(self, "btn_set_local_pkg"):
            self.btn_set_local_pkg.clicked.connect(self.select_local_pkg_root)

        if hasattr(self, "btn_set_pip_e_pkg"):
            self.btn_set_pip_e_pkg.clicked.connect(self.select_pip_e_root)

        if hasattr(self, "btn_manage_vscode_users"):
            self.btn_manage_vscode_users.clicked.connect(self.open_vscode_user_window)

        if hasattr(self, "combo_vscode_user"):
            self.combo_vscode_user.currentIndexChanged.connect(self.on_vscode_user_changed)

        if hasattr(self, "combo_active_ide"):
            def on_ide_changed(idx):
                IDESettingsHandler.handle_selection_change(self.combo_active_ide, self.core, self.config_changed)
                self.populate_vscode_users_combo()

            self.combo_active_ide.currentIndexChanged.connect(on_ide_changed)

        if hasattr(self, "btn_set_portable_vscode"):
            self.btn_set_portable_vscode.clicked.connect(
                lambda: IDESettingsHandler.browse_portable_path(
                    self, self.core, "vscode", self.edit_portable_vscode, self.combo_active_ide, self.config_changed
                )
            )
        if hasattr(self, "btn_set_portable_cursor"):
            self.btn_set_portable_cursor.clicked.connect(
                lambda: IDESettingsHandler.browse_portable_path(
                    self, self.core, "cursor", self.edit_portable_cursor, self.combo_active_ide, self.config_changed
                )
            )

        self.btn_create_venv.clicked.connect(lambda: CreateVenvHandler.run(self, self.core, self.py_list))
        self.table_venvs.itemSelectionChanged.connect(self.on_venv_selected)

        if hasattr(self, "btn_browse_script"):
            self.btn_browse_script.clicked.connect(lambda: ScriptLauncherHandler.browse_script(self, self.core))
        if hasattr(self, "edit_manager_script"):
            self.edit_manager_script.textChanged.connect(
                lambda text: ScriptLauncherHandler.manual_text_changed(text, self.core, self)
            )

        self.btn_pip_install.clicked.connect(self.run_pip_install)
        self.btn_pip_uninstall.clicked.connect(self.run_pip_uninstall)
        self.btn_pip_reqs.clicked.connect(self.run_pip_reqs)
        self.btn_pip_upgrade_all.clicked.connect(self.run_pip_upgrade_all)

        self.btn_add_group.clicked.connect(self.add_new_multi_group)
        self.list_multi_groups.currentItemChanged.connect(self.on_multi_group_selected)
        self.tree_all_projects.itemChanged.connect(self.on_project_tree_item_changed)

        self.btn_save_group.clicked.connect(lambda: self.save_current_group(silent=False))
        self.table_group_members.order_changed.connect(lambda: self.save_current_group(silent=True))

        self.btn_remove_group.clicked.connect(self.remove_selected_group)

        self.table_venvs.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.table_venvs.customContextMenuRequested.connect(self.open_pip_manager_context)
        self.table_venvs.doubleClicked.connect(self.open_pip_manager_doubleclick)

        self.btn_import_theme.clicked.connect(self.import_skin)
        self.combo_themes.currentIndexChanged.connect(self.on_theme_changed)

        if hasattr(self, "combo_pkg_manager"):
            self.combo_pkg_manager.currentIndexChanged.connect(self.on_package_manager_changed)

        self.tab_widget.currentChanged.connect(self.on_tab_changed)

    def refresh_python_combo(self):
        """Načíta nainštalované Python runtimy cez CoreBridge a naplní rozbaľovací zoznam."""
        current_selection = self.combo_py.currentText()
        self.combo_py.blockSignals(True)
        self.combo_py.clear()

        self.py_list = CoreBridge.get_installed_pythons()
        self.combo_py.addItems([p["display"] for p in self.py_list])

        idx = self.combo_py.findText(current_selection)
        if idx != -1:
            self.combo_py.setCurrentIndex(idx)
        self.combo_py.blockSignals(False)

    def on_tab_changed(self, index: int):
        """Slot pri prepnutí záložky."""
        if index == 0:
            self.refresh_python_combo()

    def open_pip_manager(self):
        """Otvorí samostatné okno správcu balíčkov pre zvolený venv s kontrolou prenosnosti."""
        if not self.selected_venv_path:
            title = LanguageBridge.translate("title_error", "Chyba")
            msg = LanguageBridge.translate("msg_no_venv_selected_for_pip", "Nie je vybrané žiadne prostredie.")
            CustomMessageBox.warning(self, title, msg)
            return

        if not CoreBridge.verify_venv_access(self.selected_venv_path):
            CustomMessageBox.show_portability_blocked(self, os.path.basename(self.selected_venv_path))
            return

        project_root = Paths.get_project_path(self.core.projects_root, self.core.active_project)
        if self.pip_window is not None:
            self.pip_window.close()
            self.pip_window = None

        self.pip_window = PipManagerWindow(self, self.selected_venv_path, project_root)
        self.pip_window.show()
        self.pip_window.raise_()
        self.pip_window.activateWindow()

    def open_package_security_audit(self):
        """Otvorí okno bezpečnostného auditu pre zvolený venv."""
        if not self.selected_venv_path:
            CustomMessageBox.warning(
                self,
                LanguageBridge.translate("title_error", "Chyba"),
                LanguageBridge.translate("msg_select_venv_first", "Najprv vyberte prostredie v tabuľke."),
            )
            return

        if not CoreBridge.verify_venv_access(self.selected_venv_path):
            CustomMessageBox.show_portability_blocked(self, os.path.basename(self.selected_venv_path))
            return

        if self.sec_audit_window is not None:
            self.sec_audit_window.close()
            self.sec_audit_window = None

        self.sec_audit_window = PackageSecurityAuditDialog(self, self.core, self.selected_venv_path)
        self.sec_audit_window.show()
        self.sec_audit_window.raise_()
        self.sec_audit_window.activateWindow()

    def open_snapshot_window(self):
        """Otvorí okno pre správu snapshotov (Proxmox-style Rollback) pre vybraný venv."""
        if not self.selected_venv_path:
            CustomMessageBox.warning(
                self,
                LanguageBridge.translate("title_error", "Chyba"),
                LanguageBridge.translate("msg_select_venv_first", "Najprv vyberte prostredie v tabuľke."),
            )
            return

        if not CoreBridge.verify_venv_access(self.selected_venv_path):
            CustomMessageBox.show_portability_blocked(self, os.path.basename(self.selected_venv_path))
            return

        from windows.snapshot_window import SnapshotWindow
        if self._snapshot_window is not None:
            self._snapshot_window.close()
            self._snapshot_window = None

        self._snapshot_window = SnapshotWindow(self, self.core, self.selected_venv_path)
        self._snapshot_window.show()
        self._snapshot_window.raise_()
        self._snapshot_window.activateWindow()

    def restore_venv_from_toml(self):
        """Otvorí dialóg na výber pyproject.toml a obnoví venv priamo v manažéri."""
        if self._restore_worker is not None and self._restore_worker.isRunning():
            CustomMessageBox.warning(
                self,
                LanguageBridge.translate("title_warning", "Upozornenie"),
                LanguageBridge.translate("msg_restore_running", "Obnova prostredia už prebieha."),
            )
            return

        if not self.selected_venv_path:
            CustomMessageBox.warning(
                self,
                LanguageBridge.translate("title_error", "Chyba"),
                LanguageBridge.translate("msg_select_venv_first", "Najprv vyberte prostredie v tabuľke."),
            )
            return

        if not CoreBridge.verify_venv_access(self.selected_venv_path):
            CustomMessageBox.show_portability_blocked(self, os.path.basename(self.selected_venv_path))
            return

        toml_filter = LanguageBridge.translate("toml_restore_filter", "TOML súbory (*.toml);;Všetky súbory (*.*)")
        toml_path, _ = QFileDialog.getOpenFileName(
            self,
            LanguageBridge.translate("dlg_select_toml_restore", "Vyberte pyproject.toml na obnovu"),
            "",
            toml_filter,
        )
        if not toml_path:
            return

        venv_name = os.path.basename(self.selected_venv_path)
        log_start = LanguageBridge.translate(
            "toml_restore_log_start", "📥 [VENV RESTORE] Štartujem obnovu prostredia '{name}'"
        ).format(name=venv_name)
        log_cfg = LanguageBridge.translate(
            "toml_restore_log_cfg", "📄 Konfigurácia: {path}"
        ).format(path=toml_path)

        self.log_output.append(f"\n{'=' * 60}")
        self.log_output.append(log_start)
        self.log_output.append(log_cfg)
        self.log_output.append(f"{'=' * 60}\n")

        worker = _RestoreTomlWorker(self.selected_venv_path, toml_path, self.core)
        self._restore_worker = worker

        worker.log_signal.connect(self._append_restore_log, Qt.ConnectionType.QueuedConnection)
        worker.finished_signal.connect(self._on_restore_toml_finished, Qt.ConnectionType.QueuedConnection)
        worker.finished.connect(
            lambda w=worker: QTimer.singleShot(0, lambda: self._cleanup_restore_worker(w)),
            Qt.ConnectionType.QueuedConnection,
        )
        worker.start()

    def _cleanup_restore_worker(self, worker: _RestoreTomlWorker):
        try:
            if worker.isRunning():
                worker.wait()
        except RuntimeError:
            pass
        self._disconnect_worker_signals(worker, ("log_signal", "finished_signal", "finished"))
        if self._restore_worker is worker:
            self._restore_worker = None

    def _append_restore_log(self, msg: str):
        if self._is_shutting_down:
            return
        sb = self.log_output.verticalScrollBar()
        prev_val = sb.value()
        at_bottom = prev_val >= sb.maximum() - 4
        self.log_output.append(msg)
        if at_bottom:
            sb.setValue(sb.maximum())
        else:
            sb.setValue(prev_val)

    def _on_restore_toml_finished(self, success: bool):
        if self._is_shutting_down:
            return
        if success:
            log_ok = LanguageBridge.translate(
                "toml_restore_log_success", "\n✅ [VENV RESTORE] Prostredie bolo úspešne obnovené a zosúladené."
            )
            self.log_output.append(log_ok)
            self.refresh_table()
            CustomMessageBox.information(
                self,
                LanguageBridge.translate("title_success", "Úspech"),
                LanguageBridge.translate(
                    "msg_toml_restore_success",
                    "Prostredie bolo úspešne zosúladené s vybraným pyproject.toml.",
                ),
            )
        else:
            log_fail = LanguageBridge.translate(
                "toml_restore_log_failed", "\n❌ [VENV RESTORE] Obnova prostredia zlyhala. Pozrite si výpis vyššie."
            )
            self.log_output.append(log_fail)
            CustomMessageBox.critical(
                self,
                LanguageBridge.translate("title_error", "Chyba"),
                LanguageBridge.translate(
                    "msg_toml_restore_failed",
                    "Obnova prostredia zlyhala. Podrobnosti nájdete v logu.",
                ),
            )

    def open_local_packages_window(self):
        """Otvorí okno správy lokálnych balíčkov VenvHub."""
        if not self.selected_venv_path:
            CustomMessageBox.warning(
                self,
                LanguageBridge.translate("title_error", "Chyba"),
                LanguageBridge.translate("msg_select_venv_first", "Najprv vyberte prostredie v tabuľke."),
            )
            return

        if not CoreBridge.verify_venv_access(self.selected_venv_path):
            CustomMessageBox.show_portability_blocked(self, os.path.basename(self.selected_venv_path))
            return

        local_root = getattr(self.core, "local_packages_root", "")
        if not local_root or not os.path.exists(local_root):
            CustomMessageBox.warning(
                self,
                LanguageBridge.translate("title_warning", "Upozornenie"),
                LanguageBridge.translate(
                    "msg_set_local_pkg_root",
                    "Prejdite na záložku 'Nastavenia' a zvoľte platnú zložku pre 'Lokálne balíčky'.",
                ),
            )
            return

        if self.local_pkg_window is not None:
            self.local_pkg_window.close()
            self.local_pkg_window = None

        self.local_pkg_window = LocalPackagesWindow(self, self.selected_venv_path)
        self.local_pkg_window.show()
        self.local_pkg_window.raise_()
        self.local_pkg_window.activateWindow()

    def open_pip_e_window(self):
        """Otvorí okno správy editovateľných balíčkov (pip -e)."""
        if not self.selected_venv_path:
            CustomMessageBox.warning(
                self,
                LanguageBridge.translate("title_error", "Chyba"),
                LanguageBridge.translate("msg_select_venv_first", "Najprv vyberte prostredie v tabuľke."),
            )
            return

        if not CoreBridge.verify_venv_access(self.selected_venv_path):
            CustomMessageBox.show_portability_blocked(self, os.path.basename(self.selected_venv_path))
            return

        if self.pip_e_window is not None:
            self.pip_e_window.close()
            self.pip_e_window = None

        self.pip_e_window = PipEWindow(self, self.selected_venv_path)
        self.pip_e_window.show()
        self.pip_e_window.raise_()
        self.pip_e_window.activateWindow()

    def open_venv_tree_window(self):
        """Otvorí okno stromu závislostí pre vybraný venv."""
        if not self.selected_venv_path:
            CustomMessageBox.warning(
                self,
                LanguageBridge.translate("title_error", "Chyba"),
                LanguageBridge.translate("msg_select_venv_first", "Najprv vyberte prostredie v tabuľke."),
            )
            return

        if not CoreBridge.verify_venv_access(self.selected_venv_path):
            CustomMessageBox.show_portability_blocked(self, os.path.basename(self.selected_venv_path))
            return

        if self.venv_tree_window is not None:
            self.venv_tree_window.close()
            self.venv_tree_window = None

        self.venv_tree_window = VenvTreeWindow(self, self.selected_venv_path)
        self.venv_tree_window.show()
        self.venv_tree_window.raise_()
        self.venv_tree_window.activateWindow()

    def open_vscode_user_window(self):
        """Otvorí okno správy profilov editora pre aktívne IDE."""
        if self.vscode_user_window is not None:
            if not self.vscode_user_window.close():
                self.vscode_user_window.show()
                self.vscode_user_window.raise_()
                self.vscode_user_window.activateWindow()
                return
            self.vscode_user_window = None

        self.vscode_user_window = VSCodeUserWindow(self.core, self)
        self.vscode_user_window.profiles_changed.connect(self.on_vscode_profiles_changed_externally)

        self.vscode_user_window.show()
        self.vscode_user_window.raise_()
        self.vscode_user_window.activateWindow()

    def on_vscode_profiles_changed_externally(self):
        """Slot vyvolaný po zmene profilov vo VSCodeUserWindow."""
        self.populate_vscode_users_combo()
        self.config_changed.emit()

    def populate_vscode_users_combo(self):
        """Naplní rozbaľovací zoznam profilov pre zvolený editor."""
        if not hasattr(self, "combo_vscode_user"):
            return

        self.combo_vscode_user.blockSignals(True)
        self.combo_vscode_user.clear()
        self.combo_vscode_user.addItem(LanguageBridge.translate("vscode_user_none", "--- Žiadny ---"), "")

        root_path = getattr(self.core, "vscode_users_root", "")
        active_ide = getattr(self.core, "active_ide", "vscode")

        if root_path and os.path.exists(root_path):
            profiles_dir = VSCodeProfileManager.get_ide_profiles_dir(root_path, active_ide)
            if os.path.exists(profiles_dir):
                profiles = VSCodeProfileManager.get_profiles(profiles_dir)
                for p in profiles:
                    display_text = f"{p['display_name']} ({p['id']})"
                    self.combo_vscode_user.addItem(display_text, p["id"])

        active_user = self.core.get_active_ide_user()
        idx = self.combo_vscode_user.findData(active_user)
        if idx != -1:
            self.combo_vscode_user.setCurrentIndex(idx)
        else:
            self.combo_vscode_user.setCurrentIndex(0)

        self.combo_vscode_user.blockSignals(False)

    def on_vscode_user_changed(self, index: int):
        """Slot pri výbere iného profilu používateľa."""
        if index == -1 or not hasattr(self, "combo_vscode_user"):
            return

        selected_user_id = self.combo_vscode_user.itemData(index)

        if selected_user_id != self.core.get_active_ide_user():
            self.core.set_active_ide_user(selected_user_id)
            self.core.save_config()
            self.config_changed.emit()

            if hasattr(self, "vscode_user_window") and self.vscode_user_window and self.vscode_user_window.isVisible():
                self.vscode_user_window.refresh_profiles_list()

    def open_pip_manager_context(self, position):
        """Zobrazí kontextové menu po kliknutí pravým tlačidlom na riadok tabuľky venvov."""
        index = self.table_venvs.indexAt(position)
        if not index.isValid():
            return
        self.table_venvs.selectRow(index.row())
        self.on_venv_selected()
        if self.selected_venv_path:
            menu = QMenu(self)
            action_manage = menu.addAction(
                LanguageBridge.translate("ctx_manage_packages", "📦 Spravovať balíčky (Pip Manager)")
            )
            action_manage.triggered.connect(self.open_pip_manager)

            action_local_pkg = menu.addAction(LanguageBridge.translate("ctx_local_packages", "🔗 Lokálne balíčky"))
            action_local_pkg.triggered.connect(self.open_local_packages_window)

            action_pip_e = menu.addAction(
                LanguageBridge.translate("ctx_pip_e_packages", "✏️ Lokálne balíčky (pip -e)")
            )
            action_pip_e.triggered.connect(self.open_pip_e_window)

            menu.addSeparator()
            # --- STROM ZÁVISLOSTÍ ---
            action_tree = menu.addAction(
                LanguageBridge.translate("ctx_venv_tree", "🌳 Strom závislostí (Venv Tree)")
            )
            action_tree.triggered.connect(self.open_venv_tree_window)

            # --- BEZPEČNOSTNÝ AUDIT (PRIAMO POD STROMOM ZÁVISLOSTÍ) ---
            action_audit = menu.addAction(
                LanguageBridge.translate("ctx_package_security_audit", "🛡️ Bezpečnostný audit (Security Audit)")
            )
            action_audit.triggered.connect(self.open_package_security_audit)

            # --- PDF AUDIT (kompletný výpis auditu) ---
            action_pdf_audit = menu.addAction(
                LanguageBridge.translate("audit_pdf_ctx_menu", "📄 Generovať PDF Audit...")
            )
            action_pdf_audit.triggered.connect(
                lambda: PdfAuditHandler.run(self, self.core, self.selected_venv_path)
            )

            menu.addSeparator()
            action_clone = menu.addAction(
                LanguageBridge.translate("ctx_clone_venv", "🐑 Klonovať / Zálohovať Venv")
            )
            action_clone.triggered.connect(lambda: CloneHandler.run(self, self.core, self.selected_venv_path))
            action_snapshots = menu.addAction(
                LanguageBridge.translate("ctx_snapshots_venv", "📷 Správa snapshotov (Rollback)")
            )
            action_snapshots.triggered.connect(self.open_snapshot_window)
            action_restore_toml = menu.addAction(
                LanguageBridge.translate("ctx_restore_toml", "📥 Obnoviť / Inštalovať z pyproject.toml...")
            )
            action_restore_toml.triggered.connect(self.restore_venv_from_toml)
            menu.exec(self.table_venvs.viewport().mapToGlobal(position))

    def open_pip_manager_doubleclick(self, index):
        """Otvorí Pip Manager pri dvojkliku na riadok venvu."""
        if index.isValid():
            self.on_venv_selected()
            self.open_pip_manager()

    def setup_multi_run_tab(self):
        """Nastaví stĺpce a zoznamy v záložke Multi-run."""
        self.populate_multi_groups_list()
        self.populate_projects_tree()
        header = self.table_group_members.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)

    def populate_multi_groups_list(self):
        """Naplní zoznam multi-run skupín."""
        self.list_multi_groups.clear()
        groups = self.core.multi_groups.keys()
        self.list_multi_groups.addItems(sorted(list(groups)))

    def populate_projects_tree(self):
        """Naplní stromovú štruktúru projektov a ich priradených venvov."""
        self.tree_all_projects.clear()
        projects = self.core.get_projects()
        project_data = self.core.project_data if hasattr(self.core, "project_data") else {}

        for proj_name in projects:
            project_item = QTreeWidgetItem(self.tree_all_projects, [proj_name])
            project_item.setFlags(project_item.flags() & ~Qt.ItemFlag.ItemIsSelectable)

            saved_script = "main.py"
            if proj_name in project_data:
                saved_script = project_data[proj_name].get("script", "main.py")

            venvs = self.core.get_venvs_for_project(proj_name)
            for venv in venvs:
                venv_item_text = f"{venv['name']} (Python {venv['version']})"
                venv_item = QTreeWidgetItem(project_item, [venv_item_text])
                venv_item.setFlags(venv_item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                venv_item.setCheckState(0, Qt.CheckState.Unchecked)
                venv_item.setData(
                    0,
                    Qt.ItemDataRole.UserRole,
                    {
                        "project": proj_name,
                        "venv_name": venv["name"],
                        "venv_path": venv["path"],
                        "script_to_run": saved_script,
                    },
                )
        self.tree_all_projects.expandAll()

    def add_new_multi_group(self):
        """Zobrazí dialóg a pridá novú prázdnu skupinu."""
        title = LanguageBridge.translate("title_new_group", "Nová Skupina")
        label = LanguageBridge.translate("lbl_enter_group_name", "Zadajte názov pre novú skupinu:")
        text, ok = QInputDialog.getText(self, title, label)
        if ok and text:
            if text in self.core.multi_groups:
                CustomMessageBox.warning(
                    self,
                    LanguageBridge.translate("title_error", "Chyba"),
                    LanguageBridge.translate("msg_group_exists", "Skupina už existuje."),
                )
                return
            self.core.multi_groups[text] = []
            self.core.save_config()
            self.populate_multi_groups_list()

            items = self.list_multi_groups.findItems(text, Qt.MatchFlag.MatchExactly)
            if items:
                self.list_multi_groups.setCurrentItem(items[0])

            self.config_changed.emit()

    def on_multi_group_selected(self, current_item, previous_item):
        """Slot pri výbere inej skupiny zo zoznamu."""
        self.tree_all_projects.blockSignals(True)
        if not current_item:
            self.table_group_members.setRowCount(0)
            self.group_multi_members.setTitle(LanguageBridge.translate("fmt_group_members_none", "Členovia skupiny: ---"))
            self.uncheck_all_projects()
            self.tree_all_projects.blockSignals(False)
            return

        group_name = current_item.text()
        self.group_multi_members.setTitle(
            LanguageBridge.translate("fmt_group_members", "Členovia skupiny: {0}").format(group_name)
        )
        members = self.core.multi_groups.get(group_name, [])
        self.table_group_members.setRowCount(len(members))

        readonly_flags = (
            Qt.ItemFlag.ItemIsSelectable
            | Qt.ItemFlag.ItemIsEnabled
            | Qt.ItemFlag.ItemIsDragEnabled
            | Qt.ItemFlag.ItemIsDropEnabled
        )
        editable_flags = readonly_flags | Qt.ItemFlag.ItemIsEditable

        for row, member in enumerate(members):
            p_item = QTableWidgetItem(member.get("project"))
            v_item = QTableWidgetItem(member.get("venv_name"))
            s_item = QTableWidgetItem(member.get("script_to_run", "main.py"))

            p_item.setFlags(readonly_flags)
            v_item.setFlags(readonly_flags)
            s_item.setFlags(editable_flags)

            self.table_group_members.setItem(row, 0, p_item)
            self.table_group_members.setItem(row, 1, v_item)
            self.table_group_members.setItem(row, 2, s_item)

        member_paths = {m["venv_path"] for m in members}
        it = QTreeWidgetItemIterator(self.tree_all_projects)
        while it.value():
            item = it.value()
            d = item.data(0, Qt.ItemDataRole.UserRole)
            if d:
                item.setCheckState(0, Qt.CheckState.Checked if d["venv_path"] in member_paths else Qt.CheckState.Unchecked)
            it += 1
        self.tree_all_projects.blockSignals(False)

    def on_project_tree_item_changed(self, item, column):
        """Slot po zaškrtnutí / odškrtnutí projektu v strome."""
        venv_data = item.data(0, Qt.ItemDataRole.UserRole)
        if not venv_data:
            return
        is_checked = item.checkState(0) == Qt.CheckState.Checked

        readonly_flags = (
            Qt.ItemFlag.ItemIsSelectable
            | Qt.ItemFlag.ItemIsEnabled
            | Qt.ItemFlag.ItemIsDragEnabled
            | Qt.ItemFlag.ItemIsDropEnabled
        )
        editable_flags = readonly_flags | Qt.ItemFlag.ItemIsEditable

        if is_checked:
            if self.find_row_by_venv_path(venv_data["venv_path"]) is None:
                row = self.table_group_members.rowCount()
                self.table_group_members.insertRow(row)

                p = QTableWidgetItem(venv_data["project"])
                v = QTableWidgetItem(venv_data["venv_name"])
                script_val = venv_data.get("script_to_run", "main.py")
                s = QTableWidgetItem(script_val)

                p.setFlags(readonly_flags)
                v.setFlags(readonly_flags)
                s.setFlags(editable_flags)

                self.table_group_members.setItem(row, 0, p)
                self.table_group_members.setItem(row, 1, v)
                self.table_group_members.setItem(row, 2, s)
        else:
            row = self.find_row_by_venv_path(venv_data["venv_path"])
            if row is not None:
                self.table_group_members.removeRow(row)

    def find_row_by_venv_path(self, venv_path: str) -> int | None:
        """Nájde riadok v tabuľke členov skupiny podľa cesty k venvu."""
        for row in range(self.table_group_members.rowCount()):
            p_name = self.table_group_members.item(row, 0).text()
            v_name = self.table_group_members.item(row, 1).text()

            full_name = f"{p_name}_{v_name}"
            check_path = Paths.get_venv_path(self.core.venv_hub_root, full_name)

            if check_path == venv_path:
                return row
        return None

    def save_current_group(self, silent: bool = False):
        """Uloží členov aktuálne otvorenej skupiny do konfigurácie."""
        cur = self.list_multi_groups.currentItem()
        if not cur:
            if not silent:
                CustomMessageBox.warning(
                    self,
                    LanguageBridge.translate("title_error", "Chyba"),
                    LanguageBridge.translate("msg_no_group_selected_save", "Nie je vybraná žiadna skupina na uloženie."),
                )
            return

        group_name = cur.text()
        new_members = []

        for row in range(self.table_group_members.rowCount()):
            p_name = self.table_group_members.item(row, 0).text()
            v_name = self.table_group_members.item(row, 1).text()
            s_name = self.table_group_members.item(row, 2).text()

            full_venv_name = f"{p_name}_{v_name}"
            venv_path = Paths.get_venv_path(self.core.venv_hub_root, full_venv_name)

            member_data = {
                "project": p_name,
                "venv_name": v_name,
                "venv_path": venv_path,
                "script_to_run": s_name,
            }
            new_members.append(member_data)

        self.core.multi_groups[group_name] = new_members
        self.core.save_config()
        self.config_changed.emit()

        if not silent:
            CustomMessageBox.information(
                self,
                LanguageBridge.translate("title_saved", "Uložené"),
                LanguageBridge.translate("msg_group_saved", "Skupina bola uložená."),
            )

    def uncheck_all_projects(self):
        """Odškrtne všetky prvky v strome projektov."""
        it = QTreeWidgetItemIterator(self.tree_all_projects)
        while it.value():
            if it.value().data(0, Qt.ItemDataRole.UserRole):
                it.value().setCheckState(0, Qt.CheckState.Unchecked)
            it += 1

    def remove_selected_group(self):
        """Vymaže označenú skupinu z konfigurácie."""
        cur = self.list_multi_groups.currentItem()
        if not cur:
            return
        group_name = cur.text()
        title = LanguageBridge.translate("title_delete", "Zmazať?")
        msg = LanguageBridge.translate("msg_delete_group_confirm", "Zmazať skupinu {group}?").format(group=group_name)

        if CustomMessageBox.question(self, title, msg) == QMessageBox.StandardButton.Yes:
            if group_name in self.core.multi_groups:
                del self.core.multi_groups[group_name]
                self.core.save_config()
                self.populate_multi_groups_list()
                self.config_changed.emit()

    def setup_table_style(self):
        """Nastaví proporcie stĺpcov tabuľky venvov."""
        header = self.table_venvs.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.Fixed)
        self.table_venvs.setColumnWidth(3, 200)

    def run_pip_install(self):
        """Spustí inštaláciu balíčka do zvoleného venvu."""
        pkg = self.edit_pip_pkg.text().strip()
        if self.selected_venv_path and pkg:
            self.btn_pip_install.setEnabled(False)
            self.btn_pip_uninstall.setEnabled(False)

            PipManager.install_package(
                self.selected_venv_path,
                pkg,
                self.log_output,
                self.core.package_manager,
                core=self.core,
                on_finished=self._on_manager_package_op_finished,
            )
            self.edit_pip_pkg.clear()

    def run_pip_uninstall(self):
        """Spustí odinštalovanie balíčka zo zvoleného venvu."""
        pkg = self.edit_pip_pkg.text().strip()
        if self.selected_venv_path and pkg:
            self.btn_pip_install.setEnabled(False)
            self.btn_pip_uninstall.setEnabled(False)

            PipManager.uninstall_package(
                self.selected_venv_path,
                pkg,
                self.log_output,
                self.core.package_manager,
                core=self.core,
                on_finished=self._on_manager_package_op_finished,
            )
            self.edit_pip_pkg.clear()

    def _on_manager_package_op_finished(self, status):
        """Vyhodnotenie výsledku operácie s balíčkom v okne Manažéra."""
        if self._is_shutting_down:
            return
        self.btn_pip_install.setEnabled(True)
        self.btn_pip_uninstall.setEnabled(True)

        from core.core_states import PackageOperationStatus
        if status in (PackageOperationStatus.SUCCESS, PackageOperationStatus.SUCCESS_WITH_CONFLICTS):
            self.refresh_table()
        elif status == PackageOperationStatus.BLOCKED:
            CustomMessageBox.warning(
                self,
                LanguageBridge.translate("title_warning", "Upozornenie"),
                LanguageBridge.translate(
                    "msg_op_blocked",
                    "Operácia bola zablokovaná systémovou ochranou.\nSkontrolujte log pre viac informácií.",
                ),
            )

    def run_pip_reqs(self):
        """Spustí inštaláciu požiadaviek zo súboru requirements.txt."""
        if self.selected_venv_path:
            project_path = Paths.get_project_path(self.core.projects_root, self.core.active_project)
            PipManager.install_requirements(
                self.selected_venv_path, project_path, self.log_output, self.core.package_manager, core=self.core
            )

    def run_pip_upgrade_all(self):
        """Spustí hromadnú aktualizáciu všetkých zastaraných balíčkov."""
        if self.selected_venv_path:
            PipManager.update_all_packages(
                self.selected_venv_path, self.log_output, self.core.package_manager, core=self.core
            )

    def refresh_ui_from_config(self):
        """Načíta všetky hodnoty z objektu core a nastaví ich do polí rozhrania."""
        self.edit_proj.setText(self.core.projects_root)
        self.edit_hub.setText(self.core.venv_hub_root)

        if hasattr(self, "edit_local_pkg"):
            self.edit_local_pkg.setText(getattr(self.core, "local_packages_root", ""))

        if hasattr(self, "edit_pip_e_pkg"):
            self.edit_pip_e_pkg.setText(getattr(self.core, "pip_e_packages_root", ""))

        if hasattr(self, "edit_manager_script"):
            self.edit_manager_script.blockSignals(True)
            self.edit_manager_script.setText(self.core.last_script)
            self.edit_manager_script.blockSignals(False)

        if hasattr(self, "edit_portable_vscode"):
            self.edit_portable_vscode.setPlaceholderText(
                LanguageBridge.translate("ph_portable_ide", "Predvolene: Systémová inštalácia")
            )
        if hasattr(self, "edit_portable_cursor"):
            self.edit_portable_cursor.setPlaceholderText(
                LanguageBridge.translate("ph_portable_ide", "Predvolene: Systémová inštalácia")
            )

        self.refresh_projects_combo()
        self.populate_themes_combo()
        self.populate_package_manager_combo()
        self.populate_vscode_users_combo()

        if hasattr(self, "combo_active_ide"):
            IDESettingsHandler.populate_combo(self.combo_active_ide, self.core)

        if hasattr(self, "uv_setup_window") and self.uv_setup_window:
            self.uv_setup_window.refresh_from_service()

    def select_projects_root(self):
        """Otvorí dialóg pre výber koreňového priečinka projektov."""
        path = QFileDialog.getExistingDirectory(
            self, LanguageBridge.translate("dialog_select_projects_root", "Vyberte priečinok projektov")
        )
        if path:
            self.core.projects_root = path
            self.core.save_config()
            self.refresh_ui_from_config()
            self.populate_projects_tree()

    def select_hub_root(self):
        """Otvorí dialóg pre výber priečinka Venv Hub."""
        path = QFileDialog.getExistingDirectory(
            self, LanguageBridge.translate("dialog_select_hub_root", "Vyberte priečinok Venv Hub")
        )
        if path:
            self.core.venv_hub_root = path
            self.core.save_config()
            self.refresh_ui_from_config()
            self.populate_projects_tree()

    def select_local_pkg_root(self):
        """Otvorí dialóg pre výber priečinka lokálnych balíčkov."""
        path = QFileDialog.getExistingDirectory(
            self, LanguageBridge.translate("dialog_select_local_pkg_root", "Vyberte priečinok s lokálnymi balíčkami")
        )
        if path:
            self.core.local_packages_root = path
            self.core.save_config()
            self.refresh_ui_from_config()

    def select_pip_e_root(self):
        """Otvorí dialóg pre výber priečinka Pip-e balíčkov."""
        path = QFileDialog.getExistingDirectory(
            self, LanguageBridge.translate("dialog_select_pip_e_root", "Vyberte priečinok pre Pip-e balíčky")
        )
        if path:
            self.core.pip_e_packages_root = path
            self.core.save_config()
            self.refresh_ui_from_config()

    def refresh_projects_combo(self):
        """Obnoví rozbaľovací zoznam projektov."""
        self.combo_projs.blockSignals(True)
        self.combo_projs.clear()
        projs = self.core.get_projects()
        self.combo_projs.addItems(projs)
        if self.core.active_project in projs:
            self.combo_projs.setCurrentText(self.core.active_project)
        elif projs:
            self.core.active_project = projs[0]
            self.combo_projs.setCurrentText(projs[0])
        self.combo_projs.blockSignals(False)
        self.on_project_changed(self.combo_projs.currentText())
        self.populate_projects_tree()

    def on_project_changed(self, text: str):
        """Slot po zmene aktívneho projektu v rozbaľovacom zozname."""
        if text:
            self.core.active_project = text
            self.core.save_config()
            if hasattr(self, "edit_manager_script"):
                self.edit_manager_script.blockSignals(True)
                self.edit_manager_script.setText(self.core.last_script)
                self.edit_manager_script.blockSignals(False)
            self.refresh_table()
            self.config_changed.emit()

    def on_venv_selected(self):
        """Slot po označení riadku venvu v tabuľke."""
        sel = self.table_venvs.selectionModel().selectedRows()
        if not sel:
            self.selected_venv_path = None
            self.lbl_selected_venv.setText(LanguageBridge.translate("lbl_selected_venv_none", "Zvolený: ---"))
            return
        row = sel[0].row()
        name = self.table_venvs.item(row, 0).text()
        ver = self.table_venvs.item(row, 1).text()
        self.selected_venv_path = Paths.get_venv_path(self.core.venv_hub_root, f"{self.core.active_project}_{name}")
        self.lbl_selected_venv.setText(
            LanguageBridge.translate("fmt_selected_venv", "Zvolený: {0} (Python {1})").format(name, ver)
        )

    def _on_row_set_default(self, venv_path: str):
        if not self._is_shutting_down:
            ActivateHandler.set_default(self.core, venv_path, self)

    def _on_row_run(self, venv_path: str):
        if not self._is_shutting_down:
            ActivateHandler.set_default(self.core, venv_path, self)
            RowActionHandler.run_venv(self.core, venv_path)

    def _on_row_delete(self, venv_path: str):
        if not self._is_shutting_down:
            DeleteHandler.run(self.core, venv_path, self)

    def refresh_table(self):
        """Znovu načíta a vykreslí tabuľku virtuálnych prostredí pre aktívny projekt."""
        if self._is_shutting_down:
            return

        self.selected_venv_path = None
        self.lbl_selected_venv.setText(LanguageBridge.translate("lbl_selected_venv_none", "Zvolený: ---"))
        venvs = self.core.get_venvs_for_active_project()
        self.table_venvs.setRowCount(0)

        default_venv_path = self.core.get_project_default_venv()

        for v in venvs:
            row = self.table_venvs.rowCount()
            self.table_venvs.insertRow(row)
            self.table_venvs.setItem(row, 0, QTableWidgetItem(v["name"]))
            ver_item = QTableWidgetItem(v["version"])
            ver_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.table_venvs.setItem(row, 1, ver_item)

            is_def = v["path"] == default_venv_path
            stat_item = QTableWidgetItem("★" if is_def else "")
            stat_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.table_venvs.setItem(row, 2, stat_item)

            act = QWidget()
            uic.loadUi(Paths.get_ui_file_path("venv_actions.ui"), act)
            act.rb_default.setChecked(is_def)

            # Akcie obnovujúce tabuľku spúšťame mimo stacku clicked signálu
            act.rb_default.clicked.connect(
                lambda ch=False, p=v["path"]: QTimer.singleShot(0, lambda: self._on_row_set_default(p))
            )

            IDESettingsHandler.apply_ide_button_state(act.btn_vscode, self.core)
            act.btn_vscode.clicked.connect(
                lambda ch=False, p=v["path"]: QTimer.singleShot(0, lambda: self.launch_vscode_for_venv(p))
            )

            act.btn_run.clicked.connect(
                lambda ch=False, p=v["path"]: QTimer.singleShot(0, lambda: self._on_row_run(p))
            )

            act.btn_stop.clicked.connect(lambda ch=False, p=v["path"]: RowActionHandler.stop_venv(p))
            act.btn_venv_update.clicked.connect(
                lambda ch=False, p=v["path"]: PipManager.update_all_packages(
                    p, self.log_output, self.core.package_manager, core=self.core
                )
            )
            act.btn_delete.clicked.connect(
                lambda ch=False, p=v["path"]: QTimer.singleShot(0, lambda: self._on_row_delete(p))
            )
            self.table_venvs.setCellWidget(row, 3, act)

    def launch_vscode_for_venv(self, venv_path: str):
        """Nastaví vybraný venv ako predvolený a otvorí projekt v aktívnom editore (VS Code / Cursor)."""
        if self._is_shutting_down:
            return
        ActivateHandler.set_default(self.core, venv_path, self)

        project_path = Paths.get_project_path(self.core.projects_root, self.core.active_project)
        success, err_msg = VSCodeLauncher.launch(self.core, project_path, venv_path)

        if not success:
            CustomMessageBox.warning(self, LanguageBridge.translate("title_error", "Chyba"), err_msg)

    def populate_themes_combo(self):
        """Naplní rozbaľovací zoznam dostupnými témami."""
        self.combo_themes.blockSignals(True)
        self.combo_themes.clear()
        self.combo_themes.addItem(LanguageBridge.translate("theme_default", "Default"), "default")
        skins = SkinManager.get_available_skins()
        for f, d in skins.items():
            self.combo_themes.addItem(d, f)
        idx = self.combo_themes.findData(self.core.active_theme)
        self.combo_themes.setCurrentIndex(idx if idx != -1 else 0)
        self.combo_themes.blockSignals(False)

    def on_theme_changed(self, index: int):
        """Slot po výbere inej grafickej témy."""
        if index == -1:
            return
        theme = self.combo_themes.itemData(index)
        if SkinManager.apply_skin(theme):
            self.core.active_theme = theme
            self.core.save_config()
            self.config_changed.emit()
            self.theme_changed.emit()

    def import_skin(self):
        """Otvorí dialóg na import externého QSS súboru témy."""
        new = SkinManager.import_new_skin(self)
        if new:
            self.populate_themes_combo()

    def populate_package_manager_combo(self):
        """Naplní ComboBox pre výber inštalátora (Pip / UV)."""
        if not hasattr(self, "combo_pkg_manager"):
            return

        self.combo_pkg_manager.blockSignals(True)
        self.combo_pkg_manager.clear()

        self.combo_pkg_manager.addItem(LanguageBridge.translate("opt_pip", "Základný (Pip)"), "pip")
        self.combo_pkg_manager.addItem(LanguageBridge.translate("opt_uv", "Ultra rýchly (UV - Astral)"), "uv")

        idx = self.combo_pkg_manager.findData(self.core.package_manager)
        if idx != -1:
            self.combo_pkg_manager.setCurrentIndex(idx)

        self.combo_pkg_manager.blockSignals(False)

    def on_package_manager_changed(self, index: int):
        """Slot po prepnutí balíčkovacieho inštalátora (s overením cez CoreBridge)."""
        if index == -1 or not hasattr(self, "combo_pkg_manager"):
            return

        selected_manager = self.combo_pkg_manager.itemData(index)

        if selected_manager == "uv":
            active_venv = self.core.active_venv_path
            if active_venv:
                parent_py = CoreBridge.resolve_parent_python(active_venv)
                CoreBridge.set_active_python(parent_py)
            else:
                CoreBridge.set_active_python(None)

            if not CoreBridge.is_uv_installed():
                title = LanguageBridge.translate("title_uv_missing", "UV nie je nainštalované")
                active_py_name = os.path.basename(CoreBridge.get_active_python())

                os_type = OSDetector.get_type()
                if os_type == OSType.WINDOWS:
                    msg = LanguageBridge.translate(
                        "msg_uv_missing_for_active",
                        "Nástroj 'uv' nebol pre aktívny Python ({0}) nájdený.\n\n"
                        "Ak chcete využívať inštalátor UV, nainštalujte ho najprv do vášho aktívneho prostredia,\n"
                        "alebo preň v systéme Windows nakonfigurujte premennú PATH.",
                    ).format(active_py_name)
                elif os_type == OSType.LINUX:
                    msg = LanguageBridge.translate(
                        "msg_uv_missing_for_active_linux",
                        "Nástroj 'uv' nebol pre aktívny Python ({0}) nájdený.\n\n"
                        "Ak chcete využívať inštalátor UV, nainštalujte ho najprv do vášho aktívneho prostredia,\n"
                        "alebo ho nainštalujte do systému (napr. ~/.local/bin) a overte premennú PATH.",
                    ).format(active_py_name)
                else:
                    msg = LanguageBridge.translate(
                        "msg_uv_missing_for_active_macos",
                        "Nástroj 'uv' nebol pre aktívny Python ({0}) nájdený.\n\n"
                        "Ak chcete využívať inštalátor UV, nainštalujte ho najprv do vášho aktívneho prostredia,\n"
                        "alebo ho v systéme pridajte do premennej PATH.",
                    ).format(active_py_name)

                CustomMessageBox.warning(self, title, msg)

                self.combo_pkg_manager.blockSignals(True)
                self.combo_pkg_manager.setCurrentIndex(self.combo_pkg_manager.findData("pip"))
                self.combo_pkg_manager.blockSignals(False)
                return

        self.core.package_manager = selected_manager
        self.core.save_config()

        if hasattr(self, "uv_setup_window") and self.uv_setup_window:
            self.uv_setup_window.refresh_from_service()