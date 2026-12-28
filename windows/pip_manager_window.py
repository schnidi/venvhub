#----------------------------------------
# Súbor: windows/pip_manager_window.py
# Správca balíčkov s asynchrónnym bezpečnostným indikátorom a dynamickou tabuľkou.
#----------------------------------------

import os
import warnings
from PyQt6.QtWidgets import QDialog, QTableWidgetItem, QHeaderView, QVBoxLayout
from PyQt6.QtGui import QPixmap, QColor, QIcon
from PyQt6 import uic
from PyQt6.QtCore import Qt, QObject, QThread, QTimer, pyqtSlot, pyqtSignal

from core._path import Paths
from windows.pip_package_widget import PipPackageWidget

from core.logic.button.pip.pip_list_worker import PipListWorker
from core.logic.button.pip.pip_worker_allupdate import PipWorkerAllUpdate
from core.logic.sluzby.security.security_worker import SecurityScanWorker
from core.logic.sluzby.windows_location import WindowLocation
from core.core_bridge import CoreBridge

from windows.custom_title_bar import CustomTitleBar
from windows.custom_message_box import CustomMessageBox


class FreezeWorker(QObject):
    """Asynchrónny robot, ktorý na pozadí generuje requirements.txt."""
    log_msg = pyqtSignal(str)
    finished_signal = pyqtSignal(bool)

    def __init__(self, venv_path, project_root, manager_type):
        super().__init__(None)
        self.venv_path = venv_path
        self.project_root = project_root
        self.manager_type = manager_type

    def run(self):
        success = False
        try:
            from core.logic.button.pip.freeze import FreezeHandler
            success = FreezeHandler.run(
                self.venv_path,
                self.project_root,
                self.manager_type,
                self.log_msg.emit
            )
        except Exception as e:
            self.log_msg.emit(f"CHYBA: {e}")
            success = False
        finally:
            self.finished_signal.emit(success)


class _PipWindowThread(QThread):
    """Jednotné vlákno bez moveToThread – drží worker mimo GUI referencií."""
    def __init__(self, worker):
        super().__init__(None)
        self._worker = worker

    def run(self):
        if self._worker is not None:
            self._worker.run()


class PipManagerWindow(QDialog):
    # Dobiehajúce vlákna po predčasnom zatvorení okna sa držia na hlavnom vlákne,
    # kým prirodzene neskončia, aby nikdy nevzniklo "QThread: Destroyed while thread is still running".
    _retiring_threads: list[tuple] = []

    def __init__(self, parent, venv_path, project_root):
        super().__init__(parent)
        self.core = getattr(parent, "core", None)
        self.venv_path = venv_path
        self.project_root = project_root

        self.thread: _PipWindowThread | None = None
        self.worker = None
        self.sec_worker: SecurityScanWorker | None = None
        self._pending_refresh = False
        self._is_closing = False
        self._sec_scan_generation = 0

        self._main_action_running = False
        self._widget_action_running = False

        # 1. Nastavíme okno bez rámov (Frameless)
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Dialog)

        # 2. Povolíme QSS rámček a definujeme presné meno pre CSS
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setObjectName("PipManagerWindow")

        uic.loadUi(Paths.get_ui_file_path("pip_manager_window.ui"), self)
        self.resize(1150, 720)
        self.setMinimumSize(900, 520)

        # 3. Vložíme Custom Title Bar
        self.title_bar = CustomTitleBar(self)
        self.main_layout.insertWidget(0, self.title_bar)
        self._default_close_tooltip = (
            self.title_bar.btn_close.toolTip()
            if hasattr(self.title_bar, "btn_close")
            else ""
        )

        # 4. Vložíme 1px okraj, inak obsah okna prekryje QSS rámček
        self.main_layout.setContentsMargins(1, 1, 1, 1)
        self.lbl_header.setContentsMargins(0, 10, 0, 0)

        # Nastavenie UI a signálov
        self.setup_ui()
        self.connect_signals()

        # Aplikujeme preklady a dynamické šírky stĺpcov
        self.retranslate_ui()

        # Prvé načítanie dát
        self.refresh_list()
        WindowLocation.restore_position(self, "pip_manager_window")

    def setup_ui(self):
        # 5 stĺpcov: Názov(0), Verzia(1), Najnovšia(2), Bezpečnosť(3), Akcie(4)
        self.table_packages.setColumnCount(5)

        header = self.table_packages.horizontalHeader()
        header.setStretchLastSection(False)

        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Interactive)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Interactive)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.Interactive)

        # Skrytý stĺpec pre interné akcie
        self.table_packages.setColumnHidden(4, True)

        if hasattr(self, "splitter"):
            self.splitter.setSizes([750, 330])

        self.actions_layout = QVBoxLayout(self.group_package_actions)
        self.actions_layout.setContentsMargins(0, 0, 0, 0)

        self.package_actions_widget = PipPackageWidget(self, self.venv_path)
        self.actions_layout.addWidget(self.package_actions_widget)
        self._bind_package_widget_lock()

    def _bind_package_widget_lock(self):
        """Sleduje štart a koniec operácií v PipPackageWidget bez úpravy jeho súboru."""
        widget = self.package_actions_widget
        orig_set_buttons_enabled = widget.set_buttons_enabled
        orig_on_op_finished = widget._on_operation_finished

        def _guarded_set_buttons_enabled(enabled: bool):
            orig_set_buttons_enabled(enabled)
            # PipPackageWidget volá set_buttons_enabled(False) s neprázdnym package_data
            # len pri spustení on_update / on_uninstall (po Yes) / on_install_specific.
            if (
                not enabled
                and widget.package_data is not None
                and not self._is_closing
                and not self._main_action_running
            ):
                self._widget_action_running = True
                self._update_action_lock_ui()

        def _guarded_on_op_finished(status):
            try:
                if not self._is_closing:
                    orig_on_op_finished(status)
            finally:
                self._widget_action_running = False
                if not self._is_closing:
                    self._update_action_lock_ui()

        widget.set_buttons_enabled = _guarded_set_buttons_enabled
        widget._on_operation_finished = _guarded_on_op_finished

    def is_package_action_running(self) -> bool:
        """True, ak beží akákoľvek akcia s balíčkami (okrem OSV scanu)."""
        return self._main_action_running or self._widget_action_running or self._pending_refresh

    def _update_action_lock_ui(self):
        """Zamkne/odomkne krížik, hlavné tlačidlá a panel akcií vybraného balíčka."""
        if self._is_closing:
            return

        locked = self.is_package_action_running()
        self.set_buttons_enabled(not locked)

        if hasattr(self, "title_bar") and self.title_bar is not None:
            btn_close = getattr(self.title_bar, "btn_close", None)
            if btn_close is not None:
                btn_close.setEnabled(not locked)
                if locked:
                    btn_close.setToolTip(
                        CoreBridge.translate(
                            "tip_close_blocked_pkg_action",
                            "Prebieha operácia s balíčkami, počkajte na dokončenie..."
                        )
                    )
                else:
                    btn_close.setToolTip(self._default_close_tooltip)

        if hasattr(self, "package_actions_widget") and self.package_actions_widget is not None:
            self.package_actions_widget.setEnabled(not locked)

    def retranslate_ui(self):
        """Preloží hlavné okno a dynamicky prispôsobí šírky stĺpcov dĺžke jazyka."""
        if self._is_closing:
            return

        CoreBridge.translate_window(self)

        self.group_package_actions.setTitle("")

        if hasattr(self, "title_bar"):
            self.title_bar.lbl_title.setText(self.windowTitle())

        venv_name = os.path.basename(self.venv_path)
        fmt_header = CoreBridge.translate("lbl_header_fmt", "Správca balíčkov pre: {0}")
        self.lbl_header.setText(fmt_header.format(venv_name))

        if hasattr(self, "package_actions_widget"):
            self.package_actions_widget.retranslate_ui()

        headers = [
            CoreBridge.translate("col_pkg_name", "Názov balíčka"),
            CoreBridge.translate("col_installed_ver", "Nainštalovaná verzia"),
            CoreBridge.translate("col_latest_ver", "Najnovšia verzia"),
            CoreBridge.translate("col_security", "Bezpečnosť"),
            CoreBridge.translate("col_actions", "Akcie"),
        ]

        for i, text in enumerate(headers):
            item = self.table_packages.horizontalHeaderItem(i)
            if item:
                item.setText(text)
            else:
                self.table_packages.setHorizontalHeaderItem(i, QTableWidgetItem(text))

        self._auto_adjust_columns()
        self._update_action_lock_ui()

    def _auto_adjust_columns(self):
        """Dynamicky dopočíta šírky stĺpcov podľa dĺžky prekladu s ochranným okrajom."""
        self.table_packages.resizeColumnToContents(1)
        self.table_packages.resizeColumnToContents(2)
        self.table_packages.resizeColumnToContents(3)

        self.table_packages.setColumnWidth(1, max(self.table_packages.columnWidth(1) + 25, 140))
        self.table_packages.setColumnWidth(2, max(self.table_packages.columnWidth(2) + 25, 140))
        self.table_packages.setColumnWidth(3, max(self.table_packages.columnWidth(3) + 20, 95))

    def connect_signals(self):
        self.btn_refresh.clicked.connect(self.refresh_list)
        self.btn_update_all.clicked.connect(self.on_update_all)
        self.btn_freeze.clicked.connect(self.on_freeze)
        self.table_packages.itemSelectionChanged.connect(self.on_package_selected)

    @staticmethod
    def _disconnect_all_signals(obj, signal_names: tuple[str, ...]):
        if obj is None:
            return
        for name in signal_names:
            sig = getattr(obj, name, None)
            if sig is not None:
                try:
                    with warnings.catch_warnings():
                        warnings.simplefilter("ignore", RuntimeWarning)
                        sig.disconnect()
                except (TypeError, RuntimeError):
                    pass

    @classmethod
    def _retire_running_thread(cls, thread: QThread | None, worker=None, signal_names: tuple[str, ...] = ()):
        if thread is None:
            return

        cls._disconnect_all_signals(worker, signal_names)
        cls._disconnect_all_signals(thread, ("finished",))

        if not thread.isRunning():
            if hasattr(thread, "_worker"):
                thread._worker = None
            return

        entry = (thread, worker)
        cls._retiring_threads.append(entry)

        def _finalize():
            QTimer.singleShot(0, lambda: cls._cleanup_retired_entry(entry, signal_names))

        thread.finished.connect(_finalize, Qt.ConnectionType.QueuedConnection)

    @classmethod
    def _cleanup_retired_entry(cls, entry: tuple, signal_names: tuple[str, ...]):
        thread, worker = entry
        try:
            if thread.isRunning():
                QTimer.singleShot(25, lambda: cls._cleanup_retired_entry(entry, signal_names))
                return
        except RuntimeError:
            pass

        cls._disconnect_all_signals(worker, signal_names)
        cls._disconnect_all_signals(thread, ("finished",))
        if hasattr(thread, "_worker"):
            thread._worker = None

        if entry in cls._retiring_threads:
            cls._retiring_threads.remove(entry)

    def _stop_main_thread(self):
        if self.thread is not None:
            self._retire_running_thread(
                self.thread,
                self.worker,
                ("finished", "error", "output_line", "log_msg", "finished_signal"),
            )
            self.thread = None
            self.worker = None

    def _stop_security_thread(self):
        if self.sec_worker is not None:
            self._sec_scan_generation += 1
            self._retire_running_thread(
                self.sec_worker,
                self.sec_worker,
                ("progress_msg", "finished_signal"),
            )
            self.sec_worker = None

    def safe_stop_thread(self):
        self._stop_main_thread()
        self._stop_security_thread()

    def _cleanup_before_close(self):
        if self._is_closing:
            return
        self._is_closing = True
        self._pending_refresh = False

        WindowLocation.save_position(self, "pip_manager_window")

        if hasattr(self, "title_bar") and self.title_bar is not None:
            if hasattr(self.title_bar, "cleanup"):
                self.title_bar.cleanup()

        self.safe_stop_thread()

    def closeEvent(self, event):
        if self.is_package_action_running():
            event.ignore()
            return
        self._cleanup_before_close()
        super().closeEvent(event)

    def reject(self):
        if self.is_package_action_running():
            return
        self._cleanup_before_close()
        super().reject()

    def _get_manager_type(self) -> str:
        return getattr(self.core, "package_manager", "pip") if self.core else "pip"

    def refresh_list(self):
        if self._is_closing:
            return

        self.safe_stop_thread()

        if hasattr(self, "package_actions_widget"):
            self.package_actions_widget.clear_data()

        self.group_package_actions.setTitle("")

        self.table_packages.setRowCount(1)
        msg_loading = CoreBridge.translate("msg_loading_pkgs", "🔄 Načítavam zoznam balíčkov, prosím čakajte...")
        loading_item = QTableWidgetItem(msg_loading)
        loading_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
        loading_item.setFlags(loading_item.flags() & ~Qt.ItemFlag.ItemIsSelectable)
        self.table_packages.setItem(0, 0, loading_item)
        self.table_packages.setSpan(0, 0, 1, self.table_packages.columnCount())

        self.log_output.append("\n--- " + msg_loading + " ---")
        self._main_action_running = True
        self._update_action_lock_ui()

        manager_type = self._get_manager_type()

        worker = PipListWorker(self.venv_path, manager_type)
        thread = _PipWindowThread(worker)

        self.worker = worker
        self.thread = thread

        worker.finished.connect(self.handle_load_finished, Qt.ConnectionType.QueuedConnection)
        worker.error.connect(self.handle_load_error, Qt.ConnectionType.QueuedConnection)
        thread.finished.connect(
            lambda t=thread, w=worker: self._on_task_finished(t, w),
            Qt.ConnectionType.QueuedConnection,
        )

        try:
            thread.start()
        except Exception as e:
            self._handle_thread_start_failure(thread, worker, e)

    def _handle_thread_start_failure(self, thread: _PipWindowThread, worker, err: Exception):
        self._disconnect_all_signals(worker, ("finished", "error", "output_line", "log_msg", "finished_signal"))
        self._disconnect_all_signals(thread, ("finished",))
        thread._worker = None
        if self.thread is thread:
            self.thread = None
        if self.worker is worker:
            self.worker = None
        self._main_action_running = False
        self._pending_refresh = False
        self._update_action_lock_ui()
        self.log_output.append(f"CHYBA: {err}")

    @pyqtSlot(list)
    def handle_load_finished(self, packages):
        if self._is_closing:
            return

        self.table_packages.setRowCount(0)
        self.table_packages.setRowCount(len(packages))

        pkg_tuples_for_audit = []

        for row, pkg in enumerate(packages):
            name = pkg["name"]
            ver = pkg["version"]
            latest = pkg["latest"]
            pkg_tuples_for_audit.append((name, ver))

            self.table_packages.setItem(row, 0, QTableWidgetItem(name))

            item_ver = QTableWidgetItem(ver)
            item_ver.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.table_packages.setItem(row, 1, item_ver)

            item_latest = QTableWidgetItem(latest)
            item_latest.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            if ver != latest:
                item_latest.setForeground(Qt.GlobalColor.red)
                tooltip = CoreBridge.translate("tip_newer_version", "Dostupná novšia verzia!")
                item_latest.setToolTip(tooltip)
            else:
                item_latest.setForeground(Qt.GlobalColor.green)
            self.table_packages.setItem(row, 2, item_latest)

            item_status = QTableWidgetItem()
            item_status.setIcon(self._create_color_box_icon("#7f8c8d", 12))
            item_status.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            item_status.setToolTip(CoreBridge.translate("tip_sec_checking", "Prebieha bezpečnostná kontrola..."))
            self.table_packages.setItem(row, 3, item_status)

            self.table_packages.item(row, 0).setData(Qt.ItemDataRole.UserRole, pkg)

        self._auto_adjust_columns()

        msg_success = CoreBridge.translate("msg_loaded_count", "Úspešne načítaných {0} balíčkov.").format(len(packages))
        self.log_output.append(msg_success)

        self._start_security_audit(pkg_tuples_for_audit)

    def _start_security_audit(self, packages: list[tuple[str, str]]):
        if self._is_closing:
            return

        self._stop_security_thread()

        self._sec_scan_generation += 1
        current_gen = self._sec_scan_generation

        # parent=None: zatvorenie okna nikdy nezničí bežiaci C++ QThread!
        sec_worker = SecurityScanWorker(
            venv_path=self.venv_path,
            core=self.core,
            packages=packages,
            parent=None,
        )
        self.sec_worker = sec_worker

        sec_worker.progress_msg.connect(self.append_log, Qt.ConnectionType.QueuedConnection)
        sec_worker.finished_signal.connect(
            lambda report, gen=current_gen: self._on_security_finished_guarded(report, gen),
            Qt.ConnectionType.QueuedConnection,
        )
        sec_worker.finished.connect(
            lambda w=sec_worker: self._on_security_thread_finished(w),
            Qt.ConnectionType.QueuedConnection,
        )
        sec_worker.start()

    def _on_security_finished_guarded(self, report: dict, generation: int):
        if self._is_closing or generation != self._sec_scan_generation:
            return
        self.handle_security_finished(report)

    def _on_security_thread_finished(self, worker: SecurityScanWorker):
        QTimer.singleShot(0, lambda: self._cleanup_security_worker(worker))

    def _cleanup_security_worker(self, worker: SecurityScanWorker):
        try:
            if worker.isRunning():
                QTimer.singleShot(25, lambda: self._cleanup_security_worker(worker))
                return
        except RuntimeError:
            pass
        self._disconnect_all_signals(worker, ("progress_msg", "finished_signal", "finished"))
        if self.sec_worker is worker:
            self.sec_worker = None

    @pyqtSlot(dict)
    def handle_security_finished(self, report: dict):
        if self._is_closing:
            return

        if report.get("status") == "ERROR":
            err = report.get("error_message", "Neznáma chyba auditu.")
            self.log_output.append(f"Audit bezpečnosti: {err}")
            return

        packages_data = report.get("packages", {})

        for row in range(self.table_packages.rowCount()):
            item_name = self.table_packages.item(row, 0)
            if not item_name:
                continue

            pkg_name = item_name.text().strip()
            info = packages_data.get(pkg_name) or packages_data.get(pkg_name.lower())

            item_status = self.table_packages.item(row, 3)
            if not item_status:
                item_status = QTableWidgetItem()
                item_status.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                self.table_packages.setItem(row, 3, item_status)

            if not info:
                item_status.setIcon(self._create_color_box_icon("#95a5a6", 12))
                item_status.setToolTip(CoreBridge.translate("tip_sec_not_scanned", "Neauditované"))
                continue

            status = info.get("status", "SAFE")
            severity = info.get("severity", "SAFE")
            fixed_in = info.get("fixed_version", "")
            vulns = info.get("vulns", [])

            if status == "VULNERABLE":
                if severity in ("CRITICAL", "HIGH"):
                    item_status.setIcon(self._create_color_box_icon("#e74c3c", 12))
                else:
                    item_status.setIcon(self._create_color_box_icon("#e67e22", 12))

                tip_parts = [
                    CoreBridge.translate("tip_sec_vuln_found", "Zistená zraniteľnosť!"),
                    CoreBridge.translate("tip_sec_severity", "Závažnosť: {0}").format(severity),
                    CoreBridge.translate("tip_sec_count", "Počet nálezov: {0}").format(len(vulns)),
                ]
                if fixed_in:
                    tip_parts.append(
                        CoreBridge.translate("tip_sec_fixed_in", "Opravené vo verzii: {0}").format(fixed_in)
                    )

                item_status.setToolTip("\n".join(tip_parts))
            else:
                item_status.setIcon(self._create_color_box_icon("#2ecc71", 12))
                item_status.setToolTip(CoreBridge.translate("tip_sec_safe", "Bezpečné (žiadne známe zraniteľnosti)"))

    @staticmethod
    def _create_color_box_icon(color_hex: str, size: int = 12) -> QIcon:
        pixmap = QPixmap(size, size)
        pixmap.fill(QColor(color_hex))
        return QIcon(pixmap)

    @pyqtSlot(str)
    def handle_load_error(self, error_message):
        if self._is_closing:
            return
        self.table_packages.setRowCount(0)
        self.log_output.append(f"CHYBA: {error_message}")
        title = CoreBridge.translate("title_error_loading", "Chyba pri načítavaní")
        CustomMessageBox.critical(self, title, error_message)

    def set_buttons_enabled(self, enabled: bool):
        self.btn_refresh.setEnabled(enabled)
        self.btn_update_all.setEnabled(enabled)
        self.btn_freeze.setEnabled(enabled)

    def on_package_selected(self):
        if self._is_closing or self.is_package_action_running():
            return
        selected_items = self.table_packages.selectedItems()
        self.group_package_actions.setTitle("")

        if not selected_items:
            self.package_actions_widget.clear_data()
            return

        row = selected_items[0].row()
        pkg_data = self.table_packages.item(row, 0).data(Qt.ItemDataRole.UserRole)

        if pkg_data:
            self.package_actions_widget.set_package_data(pkg_data)

    def on_update_all(self):
        if self._is_closing or self.is_package_action_running():
            return

        self._stop_main_thread()

        msg_start = CoreBridge.translate("msg_start_update_all", "\n--- Inicializujem hromadnú aktualizáciu ---")
        self.log_output.append(msg_start)
        self._pending_refresh = False
        self._main_action_running = True
        self._update_action_lock_ui()

        manager_type = self._get_manager_type()

        worker = PipWorkerAllUpdate(self.venv_path, manager_type, core=self.core)
        thread = _PipWindowThread(worker)

        self.worker = worker
        self.thread = thread

        worker.output_line.connect(self.append_log, Qt.ConnectionType.QueuedConnection)
        worker.finished.connect(self.handle_update_all_finished, Qt.ConnectionType.QueuedConnection)
        worker.error.connect(self.handle_update_error, Qt.ConnectionType.QueuedConnection)
        thread.finished.connect(
            lambda t=thread, w=worker: self._on_task_finished(t, w),
            Qt.ConnectionType.QueuedConnection,
        )

        try:
            thread.start()
        except Exception as e:
            self._handle_thread_start_failure(thread, worker, e)

    @pyqtSlot(str)
    def append_log(self, text):
        if not self._is_closing:
            self.log_output.append(text)

    @pyqtSlot(str)
    def handle_update_error(self, err_msg):
        if not self._is_closing:
            self.log_output.append(f"CHYBA: {err_msg}")

    @pyqtSlot(bool)
    def handle_update_all_finished(self, success):
        if self._is_closing:
            return
        if success:
            msg = CoreBridge.translate("msg_update_finished_refreshing", "Aktualizácia dokončená. Pripravujem obnovu zoznamu...")
            self.log_output.append(msg)
            self._pending_refresh = True
        else:
            msg = CoreBridge.translate("msg_update_finished_error", "Aktualizácia skončila s chybou.")
            self.log_output.append(msg)

    def on_freeze(self):
        if self._is_closing or self.is_package_action_running():
            return

        self._stop_main_thread()

        msg_start = CoreBridge.translate("msg_start_freeze", "\n--- Spúšťam asynchrónny export (Freeze) ---")
        self.log_output.append(msg_start)
        self._main_action_running = True
        self._update_action_lock_ui()

        manager_type = self._get_manager_type()

        worker = FreezeWorker(self.venv_path, self.project_root, manager_type)
        thread = _PipWindowThread(worker)

        self.worker = worker
        self.thread = thread

        worker.log_msg.connect(self.append_log, Qt.ConnectionType.QueuedConnection)
        worker.finished_signal.connect(self.handle_freeze_finished, Qt.ConnectionType.QueuedConnection)
        thread.finished.connect(
            lambda t=thread, w=worker: self._on_task_finished(t, w),
            Qt.ConnectionType.QueuedConnection,
        )

        try:
            thread.start()
        except Exception as e:
            self._handle_thread_start_failure(thread, worker, e)

    @pyqtSlot(bool)
    def handle_freeze_finished(self, success):
        # Tlačidlá aj krížik sa odomknú až po reálnom skončení vlákna v cleanup_thread()
        pass

    def _on_task_finished(self, thread: _PipWindowThread, worker):
        QTimer.singleShot(0, lambda: self.cleanup_thread(thread, worker))

    @pyqtSlot()
    def cleanup_thread(self, target_thread=None, target_worker=None):
        thread = target_thread if target_thread is not None else self.thread
        worker = target_worker if target_worker is not None else self.worker

        if thread is not None:
            try:
                if thread.isRunning():
                    QTimer.singleShot(10, lambda t=thread, w=worker: self.cleanup_thread(t, w))
                    return
            except RuntimeError:
                pass
            self._disconnect_all_signals(thread, ("finished",))
            if hasattr(thread, "_worker"):
                thread._worker = None

        self._disconnect_all_signals(
            worker,
            ("finished", "error", "output_line", "log_msg", "finished_signal"),
        )

        if self.thread is thread:
            self.thread = None
        if self.worker is worker:
            self.worker = None

        if not self._is_closing and self._pending_refresh:
            self._pending_refresh = False
            self.refresh_list()
            return

        self._main_action_running = False
        self._update_action_lock_ui()