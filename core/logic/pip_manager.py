#----------------------------------------------------
# Súbor: core/logic/pip_manager.py
# Centrálna fasáda a spúšťač úloh pre balíčky (PyPI, pip -e, requirements)
# Bezpečné riadenie vlákien cez QThread a weakref bez držania GUI widgetov vo vlákne.
#----------------------------------------------------

import weakref
from PyQt6.QtCore import QObject, QThread, QTimer, Qt, pyqtSignal

from core.core_bridge import CoreBridge
from core.core_states import (
    PackageOperationStatus,
    EditableOperationStatus,
    RequirementsOperationStatus,
)


class PipSignalEmitter(QObject):
    log_message = pyqtSignal(str)
    finished = pyqtSignal()
    finished_with_status = pyqtSignal(PackageOperationStatus)


class EditableSignalEmitter(QObject):
    log_message = pyqtSignal(str)
    packages_loaded = pyqtSignal(list)
    finished_with_status = pyqtSignal(EditableOperationStatus)


class RequirementsSignalEmitter(QObject):
    log_message = pyqtSignal(str)
    finished = pyqtSignal()
    finished_with_status = pyqtSignal(RequirementsOperationStatus)


class UniversalPackageWorker:
    """Univerzálny worker pre bežné PyPI balíčky (bez referencií na GUI)."""
    def __init__(self, operation: str, core, venv_path: str, packages: list[str], manager_type: str = "pip"):
        self.operation = operation
        self.core = core
        self.venv_path = venv_path
        self.packages = packages
        self.manager_type = manager_type

        self.signals = PipSignalEmitter()
        self.status = PackageOperationStatus.ERROR

    def run(self):
        try:
            if self.operation == "install":
                self.status = CoreBridge.install_packages(
                    core=self.core,
                    venv_path=self.venv_path,
                    packages=self.packages,
                    log_callback=self.signals.log_message.emit
                )
            elif self.operation == "uninstall":
                self.status = CoreBridge.uninstall_packages(
                    core=self.core,
                    venv_path=self.venv_path,
                    packages=self.packages,
                    log_callback=self.signals.log_message.emit
                )
        except Exception as e:
            self.signals.log_message.emit(
                CoreBridge.translate("err_critical", "KRITICKÁ CHYBA: {0}").format(str(e))
            )
            self.status = PackageOperationStatus.ERROR
        finally:
            self.signals.log_message.emit(CoreBridge.translate("msg_done", "--- HOTOVO ---"))
            self.signals.finished_with_status.emit(self.status)
            self.signals.finished.emit()


class UniversalEditableWorker:
    """Univerzálny worker pre editovateľné balíčky (pip -e)."""
    def __init__(self, operation: str, core, venv_path: str, target_or_pkg: str = "", manager_type: str = "pip"):
        self.operation = operation
        self.core = core
        self.venv_path = venv_path
        self.target_or_pkg = target_or_pkg
        self.manager_type = manager_type

        self.signals = EditableSignalEmitter()
        self.status = EditableOperationStatus.ERROR

    def run(self):
        try:
            if self.operation == "list":
                pkgs = CoreBridge.list_editable_packages(self.venv_path, self.manager_type)
                self.signals.packages_loaded.emit(pkgs)
            elif self.operation == "install":
                self.status = CoreBridge.install_editable_package(
                    core=self.core,
                    venv_path=self.venv_path,
                    target_path=self.target_or_pkg,
                    log_callback=self.signals.log_message.emit
                )
                self.signals.finished_with_status.emit(self.status)
            elif self.operation == "uninstall":
                self.status = CoreBridge.uninstall_editable_package(
                    core=self.core,
                    venv_path=self.venv_path,
                    package_name=self.target_or_pkg,
                    log_callback=self.signals.log_message.emit
                )
                self.signals.finished_with_status.emit(self.status)
        except Exception as e:
            self.signals.log_message.emit(
                CoreBridge.translate("err_critical", "KRITICKÁ CHYBA: {0}").format(str(e))
            )
            self.status = EditableOperationStatus.ERROR
            self.signals.finished_with_status.emit(self.status)
        finally:
            self.signals.log_message.emit(CoreBridge.translate("msg_done", "--- HOTOVO ---"))


class RequirementsInstallWorker:
    """Deleguje inštaláciu requirements.txt na centrálnu službu cez CoreBridge."""
    def __init__(self, venv_path, project_root, manager_type="pip", core=None):
        self.venv_path = venv_path
        self.project_root = project_root
        self.manager_type = manager_type
        self.core = core
        self.signals = RequirementsSignalEmitter()
        self.status = RequirementsOperationStatus.ERROR

    def run(self):
        try:
            self.status = CoreBridge.sync_requirements(
                core=self.core,
                venv_path=self.venv_path,
                project_root=self.project_root,
                log_callback=self.signals.log_message.emit
            )
        except Exception as e:
            self.signals.log_message.emit(
                CoreBridge.translate("err_critical", "KRITICKÁ CHYBA: {0}").format(str(e))
            )
            self.status = RequirementsOperationStatus.ERROR
        finally:
            self.signals.log_message.emit(CoreBridge.translate("msg_done", "--- HOTOVO ---"))
            self.signals.finished_with_status.emit(self.status)
            self.signals.finished.emit()


class UpdateAllWorker:
    def __init__(self, venv_path, manager_type="pip", core=None):
        self.venv_path = venv_path
        self.manager_type = manager_type
        self.core = core
        self.signals = PipSignalEmitter()
        self.success = False

    def run(self):
        try:
            self.success = CoreBridge.update_all_packages(
                venv_path=self.venv_path,
                core=self.core,
                manager_type=self.manager_type,
                log_callback=self.signals.log_message.emit
            )
        except Exception as e:
            self.signals.log_message.emit(
                CoreBridge.translate("err_critical", "KRITICKÁ CHYBA: {0}").format(str(e))
            )
            self.success = False
        finally:
            self.signals.finished.emit()


class _SafeLogRelay(QObject):
    """
    Sprostredkovateľ logov žijúci výhradne na hlavnom GUI vlákne.
    Drží len slabú referenciu (weakref) na log_widget a pri jeho zničení
    okamžite prestane posielať text, aby nevznikol Use-After-Free.
    """
    def __init__(self, log_widget):
        super().__init__(None)
        self._widget_ref = weakref.ref(log_widget)
        self._alive = True
        if hasattr(log_widget, "destroyed"):
            log_widget.destroyed.connect(self._on_widget_destroyed)

    def _on_widget_destroyed(self, *args):
        self._alive = False
        self._widget_ref = None

    def append_log(self, message: str):
        if not self._alive or self._widget_ref is None:
            return
        widget = self._widget_ref()
        if widget is None:
            self._alive = False
            return
        try:
            widget.append(message)
        except RuntimeError:
            self._alive = False
            self._widget_ref = None

    def dispose(self):
        self._alive = False
        widget = self._widget_ref() if self._widget_ref is not None else None
        if widget is not None and hasattr(widget, "destroyed"):
            try:
                widget.destroyed.disconnect(self._on_widget_destroyed)
            except (TypeError, RuntimeError):
                pass
        self._widget_ref = None


class _PipRunnerThread(QThread):
    """Samostatné Qt vlákno bez akejkoľvek väzby na GUI widgety."""
    def __init__(self, worker):
        super().__init__(None)
        self._worker = worker

    def is_alive(self) -> bool:
        return self.isRunning()

    def run(self):
        if self._worker is not None:
            self._worker.run()


class PipManager:
    _current_thread: _PipRunnerThread | None = None
    _current_worker = None
    _current_relay: _SafeLogRelay | None = None

    @staticmethod
    def is_busy() -> bool:
        return bool(PipManager._current_thread and PipManager._current_thread.isRunning())

    @staticmethod
    def _disconnect_worker_signals(worker):
        if not worker or not hasattr(worker, "signals"):
            return
        emitter = worker.signals
        for sig_name in ("log_message", "finished", "finished_with_status", "packages_loaded"):
            sig = getattr(emitter, sig_name, None)
            if sig is not None:
                try:
                    sig.disconnect()
                except (TypeError, RuntimeError):
                    pass

    @staticmethod
    def _cleanup_task(thread: _PipRunnerThread, worker, relay: _SafeLogRelay | None):
        """Prebehne výhradne na hlavnom vlákne po riadnom dobehnutí OS vlákna."""
        if thread is not None:
            try:
                if thread.isRunning():
                    thread.quit()
                thread.wait()
            except RuntimeError:
                pass

        if relay is not None:
            relay.dispose()

        PipManager._disconnect_worker_signals(worker)

        if PipManager._current_thread is thread:
            PipManager._current_thread = None
        if PipManager._current_worker is worker:
            PipManager._current_worker = None
        if PipManager._current_relay is relay:
            PipManager._current_relay = None

        if hasattr(thread, "_worker"):
            thread._worker = None

    @staticmethod
    def _run_pip_task(worker, log_widget=None):
        if PipManager.is_busy():
            msg = CoreBridge.translate("msg_busy", "!!! Už prebieha iná operácia, počkajte na jej dokončenie. !!!")
            if log_widget and hasattr(log_widget, "append"):
                try:
                    log_widget.append(msg)
                except RuntimeError:
                    pass
            return

        relay = None
        if log_widget and hasattr(log_widget, "append"):
            relay = _SafeLogRelay(log_widget)
            worker.signals.log_message.connect(relay.append_log, Qt.ConnectionType.QueuedConnection)

        thread = _PipRunnerThread(worker)

        PipManager._current_worker = worker
        PipManager._current_thread = thread
        PipManager._current_relay = relay

        def on_thread_finished():
            # Odloženie na ďalší krok event loopu zaručí, že všetky queued signály
            # (napr. finished_with_status) boli ešte pred odpojením doručené do okien.
            QTimer.singleShot(0, lambda: PipManager._cleanup_task(thread, worker, relay))

        thread.finished.connect(on_thread_finished, Qt.ConnectionType.QueuedConnection)
        thread.start()

    @staticmethod
    def shutdown(timeout_ms: int = 3000):
        """Bezpečne počká na dokončenie bežiacej pip operácie pred ukončením aplikácie."""
        thread = PipManager._current_thread
        if thread is not None:
            try:
                if thread.isRunning():
                    thread.wait(timeout_ms)
            except RuntimeError:
                pass
            PipManager._cleanup_task(thread, PipManager._current_worker, PipManager._current_relay)

    # --- ŠTANDARDNÉ BALÍČKY (PyPI) ---
    @staticmethod
    def install_package(venv_path, package_name, log_widget, manager_type="pip", core=None, on_finished=None):
        if not core:
            if log_widget:
                log_widget.append(CoreBridge.translate("err_core_missing", "❌ KRITICKÁ CHYBA: Chýba objekt 'core'."))
            return

        worker = UniversalPackageWorker("install", core, venv_path, [package_name], manager_type)
        if on_finished:
            worker.signals.finished_with_status.connect(on_finished, Qt.ConnectionType.QueuedConnection)
        PipManager._run_pip_task(worker, log_widget)

    @staticmethod
    def uninstall_package(venv_path, package_name, log_widget, manager_type="pip", core=None, on_finished=None):
        if not core:
            if log_widget:
                log_widget.append(CoreBridge.translate("err_core_missing", "❌ KRITICKÁ CHYBA: Chýba objekt 'core'."))
            return

        worker = UniversalPackageWorker("uninstall", core, venv_path, [package_name], manager_type)
        if on_finished:
            worker.signals.finished_with_status.connect(on_finished, Qt.ConnectionType.QueuedConnection)
        PipManager._run_pip_task(worker, log_widget)

    @staticmethod
    def install_requirements(venv_path, project_root, log_widget, manager_type="pip", core=None, on_finished=None):
        """Asynchrónna synchronizácia requirements.txt cez REQUIREMENTS_SYNC službu."""
        worker = RequirementsInstallWorker(venv_path, project_root, manager_type, core)
        if on_finished:
            worker.signals.finished_with_status.connect(on_finished, Qt.ConnectionType.QueuedConnection)
        PipManager._run_pip_task(worker, log_widget)

    @staticmethod
    def update_all_packages(venv_path, log_widget, manager_type="pip", core=None):
        worker = UpdateAllWorker(venv_path, manager_type, core=core)
        PipManager._run_pip_task(worker, log_widget)

    # --- EDITOVATEĽNÉ BALÍČKY (pip -e) ---
    @staticmethod
    def list_editable_packages(venv_path, manager_type, on_loaded, log_widget=None):
        worker = UniversalEditableWorker("list", core=None, venv_path=venv_path, manager_type=manager_type)
        if on_loaded:
            worker.signals.packages_loaded.connect(on_loaded, Qt.ConnectionType.QueuedConnection)
        PipManager._run_pip_task(worker, log_widget)

    @staticmethod
    def install_editable(core, venv_path, target_path, log_widget, manager_type="pip"):
        worker = UniversalEditableWorker("install", core, venv_path, target_or_pkg=target_path, manager_type=manager_type)
        PipManager._run_pip_task(worker, log_widget)

    @staticmethod
    def uninstall_editable(core, venv_path, package_name, log_widget, manager_type="pip"):
        worker = UniversalEditableWorker("uninstall", core, venv_path, target_or_pkg=package_name, manager_type=manager_type)
        PipManager._run_pip_task(worker, log_widget)