#----------------------------------------
# Súbor: core/logic/containers/button/autostart_actions.py
#----------------------------------------

import os
import threading
from PyQt6.QtCore import QThread, QTimer, Qt, pyqtSignal

from core.logic.language_manager import LanguageManager
from core.logic.containers.box.json_projects import AutostartJsonManager
from core.core_bridge import CoreBridge


class AutostartLaunchWorker(QThread):
    """
    Vlákno pre sekvenčné spúšťanie projektov (Hlavný dirigent skupín).
    Zabezpečuje absolútne prísnu postupnosť krokov pomocou SekvenceStart
    a kooperatívne zastavenie bez nebezpečného terminate().
    """
    log_signal = pyqtSignal(str)

    def __init__(self, core, group_name):
        super().__init__(None)
        self.core = core
        self.group_name = group_name
        self._cancel_event = threading.Event()
        self._runner_lock = threading.Lock()
        self.runner = None

    @property
    def is_cancelled(self) -> bool:
        return self._cancel_event.is_set()

    @is_cancelled.setter
    def is_cancelled(self, value: bool):
        if value:
            self._cancel_event.set()
        else:
            self._cancel_event.clear()

    def cancel(self):
        """Vyvolá sa pri stlačení tlačidla STOP (thread-safe)."""
        self._cancel_event.set()
        with self._runner_lock:
            if self.runner is not None:
                self.runner.cancel()

    def run(self):
        runner = None
        try:
            if self._cancel_event.is_set():
                return

            members = self.core.multi_groups.get(self.group_name, [])
            if not members:
                self.log_signal.emit(
                    LanguageManager.get("msg_group_empty", "Skupina '{0}' je prázdna.").format(self.group_name)
                )
                return

            json_data = AutostartJsonManager.load_group(self.group_name)

            self.log_signal.emit(
                LanguageManager.get("msg_starting_group_sequence", "--- Štartujem sekvenciu skupiny: {0} ---").format(
                    self.group_name
                )
            )

            # Reset respawn počítadiel pre celú skupinu pri štarte sekvencie
            try:
                from core.logic.containers.logic.respawn_multi import RespawnManager
                venv_paths = [m.get("venv_path") for m in members if m.get("venv_path")]
                RespawnManager.reset_counts(venv_paths)
            except Exception:
                pass

            from core.logic.containers.logic.sekvence_start import SekvenceStart
            runner = SekvenceStart(self.core, self.group_name)
            runner.log_signal.connect(self.log_signal.emit, Qt.ConnectionType.DirectConnection)

            with self._runner_lock:
                self.runner = runner
                if self._cancel_event.is_set():
                    runner.cancel()

            for member in members:
                if self._cancel_event.is_set() or runner.is_cancelled:
                    self.log_signal.emit(
                        LanguageManager.get("msg_sequence_interrupted", "⏹️ Štartovacia sekvencia bola prerušená používateľom.")
                    )
                    break

                uspech = runner.spusti_projekt(member, json_data)
                if not uspech:
                    break

            if not self._cancel_event.is_set() and not runner.is_cancelled:
                self.log_signal.emit(
                    LanguageManager.get("msg_group_sequence_done", "--- Sekvencia štartu skupiny dokončená ---")
                )
        except Exception as e:
            self.log_signal.emit(f"❌ CHYBA sekvencie '{self.group_name}': {e}")
        finally:
            with self._runner_lock:
                self.runner = None
            if runner is not None:
                try:
                    runner.log_signal.disconnect(self.log_signal.emit)
                except (TypeError, RuntimeError):
                    pass


class AutostartActionHandler:
    # Dobiehajúce vlákna po STOP sa držia na hlavnom vlákne až do ich riadneho konca,
    # bez používania deštruktívneho terminate().
    _retiring_threads: list[QThread] = []

    @staticmethod
    def _disconnect_thread_signals(thread: QThread, signal_names: tuple[str, ...]):
        if thread is None:
            return
        for name in signal_names:
            sig = getattr(thread, name, None)
            if sig is not None:
                try:
                    sig.disconnect()
                except (TypeError, RuntimeError):
                    pass

    @classmethod
    def _retire_thread(cls, thread: QThread, signal_names: tuple[str, ...], on_done=None):
        if thread is None:
            return

        cls._disconnect_thread_signals(thread, signal_names)

        if not thread.isRunning():
            try:
                thread.wait()
            except RuntimeError:
                pass
            if on_done:
                on_done()
            return

        if thread not in cls._retiring_threads:
            cls._retiring_threads.append(thread)

        def _finalize():
            QTimer.singleShot(0, lambda: cls._cleanup_retired_thread(thread, signal_names, on_done))

        thread.finished.connect(_finalize, Qt.ConnectionType.QueuedConnection)

    @classmethod
    def _cleanup_retired_thread(cls, thread: QThread, signal_names: tuple[str, ...], on_done=None):
        try:
            if thread.isRunning():
                thread.wait(100)
                if thread.isRunning():
                    return
            else:
                thread.wait()
        except RuntimeError:
            pass

        cls._disconnect_thread_signals(thread, signal_names + ("finished",))
        if thread in cls._retiring_threads:
            cls._retiring_threads.remove(thread)

        if on_done:
            on_done()

    @classmethod
    def _cleanup_launch_thread(cls, core, thread: AutostartLaunchWorker):
        try:
            if thread.isRunning():
                thread.wait()
        except RuntimeError:
            pass

        cls._disconnect_thread_signals(thread, ("log_signal", "finished"))

        if hasattr(core, "_active_autostart_threads") and thread in core._active_autostart_threads:
            core._active_autostart_threads.remove(thread)

    @staticmethod
    def start_group(core, group_name, log_callback=None):
        # 1. KONTROLA PRÍSTUPU PRE VŠETKY VENVY V SKUPINE
        members = core.multi_groups.get(group_name, [])
        for m in members:
            venv_path = m.get("venv_path")
            if venv_path and not CoreBridge.verify_venv_access(venv_path):
                v_name = os.path.basename(venv_path)
                if log_callback:
                    default_msg = f"🛑 FATAL: Štart skupiny zablokovaný! Venv '{v_name}' patrí inému PC."
                    raw_msg = CoreBridge.translate("group_start_blocked_log", default_msg)
                    try:
                        formatted_msg = raw_msg.format(venv_name=v_name)
                    except Exception:
                        formatted_msg = raw_msg
                    log_callback(formatted_msg)
                return  # Zablokuje štart celej skupiny

        # 2. SPUSTENIE ŠTARTOVACIEHO VLÁKNA
        thread = AutostartLaunchWorker(core, group_name)
        if log_callback:
            thread.log_signal.connect(log_callback, Qt.ConnectionType.QueuedConnection)

        if not hasattr(core, "_active_autostart_threads"):
            core._active_autostart_threads = []
        core._active_autostart_threads.append(thread)

        thread.finished.connect(
            lambda t=thread, c=core: QTimer.singleShot(
                0, lambda: AutostartActionHandler._cleanup_launch_thread(c, t)
            ),
            Qt.ConnectionType.QueuedConnection,
        )
        thread.start()

    @classmethod
    def stop_group(cls, core, group_name):
        # 1. KOOPERATÍVNE ZASTAVENIE RIADIACEHO VLÁKNA (bez terminate!)
        if hasattr(core, "_active_autostart_threads"):
            for thread in list(core._active_autostart_threads):
                if thread.group_name == group_name:
                    thread.cancel()
                    core._active_autostart_threads.remove(thread)
                    cls._retire_thread(thread, ("log_signal", "finished"))

        # 1.5. BEZPEČNÉ ODPOJENIE A DOBEHNUTIE AKTÍVNYCH RESPAWN WORKEROV PRE TÚTO SKUPINU
        members = core.multi_groups.get(group_name, [])
        venv_paths = [m.get("venv_path") for m in members if m.get("venv_path")]

        try:
            from core.logic.containers.logic.respawn_multi import RespawnManager
            from core.logic.button.manager.actions import ActionHandler

            for worker in list(RespawnManager._active_workers):
                if worker.group_name == group_name:
                    RespawnManager._active_workers.remove(worker)
                    try:
                        worker.requestInterruption()
                    except Exception:
                        pass

                    def _ensure_stopped(c=core, g=group_name, vp=venv_paths):
                        ActionHandler.stop_multiple(c, g)
                        RespawnManager.reset_counts(vp)

                    cls._retire_thread(
                        worker,
                        ("log_signal", "finished"),
                        on_done=_ensure_stopped,
                    )

            # Vynulujeme počítadlá pádov, aby mali programy pri ďalšom štarte čistý štart
            RespawnManager.reset_counts(venv_paths)
        except Exception:
            pass

        # 2. ZABIJEME VŠETKY UŽ BEŽIACE PROCESY
        from core.logic.button.manager.actions import ActionHandler
        ActionHandler.stop_multiple(core, group_name)