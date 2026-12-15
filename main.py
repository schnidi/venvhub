"""
Súbor: main.py
Hlavný spúšťací modul aplikácie VenvHub Pro.

ARCHITEKTÚRA ŠTARTU A UKONČENIA:
1. Multiprocessing SafeGuard & OS Detection:
   - Okamžitá aktivácia freeze_support() pre zabránenie rekurzívnemu
     spúšťaniu okien vedľajšími procesmi na Windows.
   - Nastavenie kódovania UTF-8 pre I/O kanály a konzolu.
2. T-Križovatka (Watchdog / Worker):
   - Supervisor (dozorca) dohliada na worker proces a chráni pred pádmi.
3. SingleInstance Safe-Gate (Kľúčová ochrana pred duplicitným Splash Screenom):
   - Overenie jedinej bežiacej inštancie prebieha OKAMŽITE po vytvorení
     QApplication, EŠTE PRED vytvorením Splash Screenu.
   - Ak už inštancia beží, druhá inštancia pošle signál existujúcej,
     vôbec nezobrazí Splash Screen a okamžite sa ukončí.
4. Okamžitý Splash Screen:
   - Načítanie témy a jazyka z konfigurácie a zobrazenie okna.
5. Asynchrónna inicializácia:
   - Blokujúce operácie (skenovanie IDE, Pythonov a venvov) bežia
     na pozadí v QThread (_StartupWorker).
6. Bezpečné ukončenie (Safe Teardown):
   - Ošetrenie vyprázdňovania streamov (flush) pred zlyhaním na neplatných
     konzolových handle-och (prevencia OSError: [Errno 22] Invalid argument).
"""

import os
import sys
import json
import threading
import multiprocessing

# 0. Zabezpečenie správneho správania multiprocessing na Windows pri freeze/spawn
multiprocessing.freeze_support()

# 1. Zabezpečenie koreňa aplikácie v sys.path pre čisté importy hneď od riadku 0
current_dir = os.path.dirname(os.path.abspath(__file__))
if current_dir not in sys.path:
    sys.path.insert(0, current_dir)

# =========================================================================
# 0. BLESKOVÁ DETEKCIA OPERAČNÉHO SYSTÉMU (0 ms, drží stav v RAM JSON-e)
# =========================================================================
from core.logic.sluzby.system.os_detector import OSDetector
from core.logic.sluzby.system.os_detector_states import OSType, OSKey

OSDetector.detect()

# =========================================================================
# 1. NASTAVENIE PROSTREDIA PODĽA OS (oddelené vetvy WINDOWS / LINUX)
# =========================================================================
if OSDetector.get_type() == OSType.WINDOWS:
    import ctypes
    ctypes.windll.kernel32.SetConsoleOutputCP(65001)
    ctypes.windll.kernel32.SetConsoleCP(65001)

    handle = ctypes.windll.kernel32.GetStdHandle(-11)  # STD_OUTPUT_HANDLE
    mode = ctypes.c_ulong()
    if ctypes.windll.kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
        ctypes.windll.kernel32.SetConsoleMode(handle, mode.value | 0x0004)

elif OSDetector.get_type() == OSType.LINUX:
    qpa = os.environ.get("QT_QPA_PLATFORM", "")
    if not qpa or qpa.startswith("wayland"):
        os.environ["QT_QPA_PLATFORM"] = "xcb"

if sys.stdout and hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
if sys.stderr and hasattr(sys.stderr, "reconfigure"):
    try:
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass

os.environ["PYTHONUTF8"] = "1"
os.environ["PYTHONIOENCODING"] = "utf-8"

# =========================================================================
# T-KRIŽOVATKA: SUPERVISOR (DOZORCA) VS. ROBOTNÍK (JADRO)
# =========================================================================
if "--worker" not in sys.argv:
    from core.errors.watchdog import run_watchdog
    run_watchdog()
    sys.exit(0)
else:
    sys.argv.remove("--worker")

# =========================================================================
# AKTIVÁCIA VNÚTORNEJ OCHRANY PÁDOV (CrashLogger + faulthandler)
# =========================================================================
from core.errors.crash_logger import CrashLogger
CrashLogger.setup()

# =========================================================================
# ZÁKLADNÝ ŠTART QT (Iba čisté priradenie mostíka, žiadne okná ani skenery!)
# =========================================================================
from core.logic.pyqt_to_pyside import setup_qt_environment
setup_qt_environment()

from PyQt6.QtWidgets import QApplication
from PyQt6.QtCore import (
    QTimer,
    QThread,
    pyqtSignal,
    QEventLoop,
    QCoreApplication,
    QEvent,
)


def _exit_log(msg: str):
    """Pomocné logovanie krokov pri korektnom ukončovaní aplikácie."""
    try:
        print(f"[EXIT-DEBUG] {msg}", flush=True)
    except Exception:
        pass


class _StartupWorker(QThread):
    """
    Vykonáva všetky blokujúce operácie mimo hlavného GUI vlákna,
    aby Splash Screen nezamrzol a plynulo sa prekresľoval.
    """
    progress_signal = pyqtSignal(str, int)
    ready_signal = pyqtSignal(object)
    error_signal = pyqtSignal(str)

    def run(self):
        """Kroky inicializácie v pozadí: detekcia editorov a jadra projektov."""
        from core.logic.sluzby.language_bridge import LanguageBridge
        try:
            # 1. Štart detektora editorov
            self.progress_signal.emit(
                LanguageBridge.translate("splash_ide_scan", "Hľadám nainštalované editory (VS Code / Cursor)..."),
                35
            )
            from core.logic.vscode_user.ide_detector import IDEDetector
            IDEDetector.start_listening()

            # 2. Skenovanie disku, venvov a Pythonov (ProjectCore)
            self.progress_signal.emit(
                LanguageBridge.translate("splash_python_scan", "Skenujem Python prostredia a konfiguráciu..."),
                65
            )
            from core.logic.project_manager import ProjectCore
            core = ProjectCore()

            self.ready_signal.emit(core)
        except Exception as e:
            CrashLogger.log_current_exception(thread_name="StartupWorker")
            self.error_signal.emit(str(e))


def main():
    """Hlavný vstupný bod a riadenie životného cyklu aplikácie."""
    app = QApplication(sys.argv)

    # Globálny stav behu pre teardown
    state = {
        "core": None,
        "widget": None,
        "worker": None,
    }

    def bring_to_front():
        """Vyvolanie bežiaceho okna do popredia pri pokuse o druhé spustenie."""
        win = state.get("widget")
        if win:
            win.show()
            win.raise_()
            win.activateWindow()
            if hasattr(win, "manager_window") and win.manager_window:
                win.manager_window.show()
                win.manager_window.raise_()
                win.manager_window.activateWindow()

    # =========================================================================
    # 1. OKAMŽITÁ KONTROLA SINGLE INSTANCE (PRED ZOBRAZENÍM SPLASH SCREENU)
    # Zabraňuje zobrazeniu druhého Splash Screenu, ak používateľ klikne viackrát.
    # =========================================================================
    from core.single_instance import SingleInstance, SingleInstanceError
    APP_ID = "VenvHubPro_Single_Instance_Lock"
    checker = SingleInstance(APP_ID, bring_to_front)

    try:
        if checker.is_running():
            # Druhá inštancia iba prebudila prvú a končí bez kreslenia UI
            sys.exit(0)
    except SingleInstanceError as e:
        print(f"[ERROR] Zlyhala kontrola inštancie: {e}", file=sys.stderr)
        sys.exit(1)

    app._single_instance = checker

    # =========================================================================
    # 2. RÝCHLE PREČÍTANIE TÉMY A JAZYKA Z JSON CONFIGU
    # =========================================================================
    from core._path import Paths
    from core.logic.skin_manager import SkinManager

    active_theme = "default"
    saved_language = "auto"
    cfg_file = Paths.get_config_file_path()
    if os.path.exists(cfg_file):
        try:
            with open(cfg_file, "r", encoding="utf-8-sig") as f:
                cfg_data = json.load(f)
                active_theme = cfg_data.get("active_theme", "default")
                saved_language = cfg_data.get("language", "auto")
        except Exception:
            pass

    if active_theme and active_theme != "default":
        SkinManager.apply_skin(active_theme)

    # =========================================================================
    # 3. PREKLADY CEZ SAMOSTATNÝ MOST LanguageBridge (0 závislostí na CoreBridge)
    # =========================================================================
    from core.logic.sluzby.language.language_manager import LanguageManager
    from core.logic.sluzby.language_bridge import LanguageBridge

    lang_manager = LanguageManager()
    LanguageBridge.register_provider(lang_manager)
    LanguageBridge.load_language(saved_language)

    # =========================================================================
    # 4. JEDINÉ ZOBRAZENIE A VYKRESLENIE SPLASH SCREENU
    # =========================================================================
    
    
    # -------------------------------------------------------------------------
    # DIAGNOSTICKÝ PREPÍNAČ (DEBUG LOG NA PLOCHU)
    # Nastav na True, ak potrebuješ overiť PID, PPID a argumenty štartu.
    # Nastav na False pre bežnú produkčnú prevádzku (nič sa na disk nezapisuje).
    # -------------------------------------------------------------------------
    DEBUG_SPLASH_LOG = False

    if DEBUG_SPLASH_LOG:
        desktop_log = os.path.join(os.path.expanduser("~"), "Desktop", "splash_debug.log")
        try:
            with open(desktop_log, "a", encoding="utf-8") as f:
                f.write(f"PID: {os.getpid()} | PPID: {os.getppid()} | ARGV: {sys.argv}\n")
        except Exception:
            pass
    # -------------------------------------------------------------------------

    from windows.splash_screen import SplashScreen
    splash = SplashScreen()
    splash.show()
    splash.set_progress(
        LanguageBridge.translate("splash_starting", "Štartujem VenvHub Pro..."),
        15
    )
    app.processEvents(QEventLoop.ProcessEventsFlag.ExcludeUserInputEvents)

    def _register_bridges_and_dialogs():
        """Registrácia interných služieb do CoreBridge pred zobrazením dialógov."""
        from core.core_states import CoreService
        from core.core_bridge import CoreBridge
        from core.logic.vscode_user.sluzby.ide_paths import IDEPaths
        CoreBridge.register_service(CoreService.LANGUAGE, lang_manager)
        CoreBridge.register_service(CoreService.IDE_PATHS, IDEPaths)

        from core.logic.sluzby.dialog_bridge import DialogBridge
        from windows.custom_message_box import CustomMessageBox
        from windows.progress_dialog import ProgressDialog
        DialogBridge.register_provider(CustomMessageBox, ProgressDialog)

        from core.logic.sluzby.about_logic import AboutLogic
        from windows.about_dialog import AboutDialog
        AboutLogic.register_about_dialog(AboutDialog)

        CoreBridge.audit_services()

    def _on_startup_error(err_msg: str):
        """Spracovanie chyby zo spúšťacieho vlákna a korektné zatvorenie."""
        _register_bridges_and_dialogs()
        from core.logic.sluzby.dialog_bridge import DialogBridge
        splash.close()
        splash.deleteLater()
        msg = LanguageBridge.translate("err_startup_failed", "Chyba pri štarte aplikácie:\n{0}").format(err_msg)
        DialogBridge.critical(None, "VenvHub Pro", msg)
        app.exit(1)

    def _on_core_ready(core):
        """Aktivácia UI po úspešnom dokončení práce _StartupWorker."""
        state["core"] = core

        splash.set_progress(
            LanguageBridge.translate("splash_services", "Inicializujem služby jadra..."),
            75
        )
        app.processEvents(QEventLoop.ProcessEventsFlag.ExcludeUserInputEvents)

        # Registrácia dialógov a CoreBridge po dokončení skenovania
        _register_bridges_and_dialogs()

        # Kontrola aktualizácií na pozadí (neblokuje GUI)
        def check_task():
            try:
                from core.logic.sluzby.github_update import GitHubUpdate
                GitHubUpdate.check_for_updates()
            except Exception:
                pass

        threading.Thread(target=check_task, daemon=True, name="StartupGitHubUpdateCheck").start()

        # Vytvorenie hlavného MiniBaru
        splash.set_progress(
            LanguageBridge.translate("splash_creating_ui", "Vytváram rozhranie MiniBaru..."),
            88
        )
        app.processEvents(QEventLoop.ProcessEventsFlag.ExcludeUserInputEvents)

        from windows.widget import ProjectMiniBar
        widget = ProjectMiniBar(core)
        state["widget"] = widget

        # Autostart kontajnerov (iba Windows)
        if OSDetector.get_type() == OSType.WINDOWS:
            splash.set_progress(
                LanguageBridge.translate("splash_autostart", "Aktivujem autostart kontajnery..."),
                96
            )
            app.processEvents(QEventLoop.ProcessEventsFlag.ExcludeUserInputEvents)

            from core.logic.containers.logic.autostart_boot import AutostartBooter
            AutostartBooter.run_autostart_groups(core)

        splash.set_progress(
            LanguageBridge.translate("splash_ready", "Pripravené!"),
            100
        )
        app.processEvents(QEventLoop.ProcessEventsFlag.ExcludeUserInputEvents)

        # Najprv zobraziť hlavné okno, až potom zatvoriť a zmazať Splash Screen
        widget.show()
        splash.close()
        splash.deleteLater()

    def _start_background_phase():
        """Spustenie asynchrónneho robotníka na skenovanie a prípravu prostredia."""
        worker = _StartupWorker()
        state["worker"] = worker
        worker.progress_signal.connect(splash.set_progress)
        worker.ready_signal.connect(_on_core_ready)
        worker.error_signal.connect(_on_startup_error)
        worker.finished.connect(worker.deleteLater)
        worker.start()

    # Pozdržanie štartu robotníka o 1000 ms, aby Splash Screen bezpečne zbehol plynulý render
    QTimer.singleShot(1000, _start_background_phase)

    # Hlavná slučka udalostí Qt
    exit_code = app.exec()
    _exit_log(f"1. app.exec() skoncilo, exit_code={exit_code}")

    # =========================================================================
    # BEZPEČNÉ UVOĽNENIE ZDROJOV A VYČISTENIE PAMÄTE (SAFE TEARDOWN)
    # =========================================================================
    if state["worker"] is not None:
        try:
            if state["worker"].isRunning():
                _exit_log("2a. StartupWorker este bezi, cakam na ukoncenie...")
                state["worker"].quit()
                state["worker"].wait(2000)
        except RuntimeError:
            pass
    _exit_log("2. StartupWorker skontrolovany")

    if state["core"] and state["widget"]:
        try:
            state["core"].last_pos = state["widget"].get_position()
            state["core"].save_config()
            _exit_log("3. Konfig ulozeny")
        except Exception as e:
            _exit_log(f"3. Chyba pri ukladani konfigu: {e}")

    try:
        from core.logic.vscode_user.ide_detector import IDEDetector
        IDEDetector.stop_listening()
        _exit_log("4. IDEDetector zastaveny")
    except Exception as e:
        _exit_log(f"4. Chyba IDEDetector.stop_listening(): {e}")

    # Bezpečné zatvorenie všetkých Qt okien
    widget = state.get("widget")
    if widget is not None:
        try:
            for attr in ("manager_window", "settings_window"):
                sub = getattr(widget, attr, None)
                if sub is not None:
                    _exit_log(f"5a. Zatvaram widget.{attr}: {type(sub).__name__}")
                    sub.close()
                    sub.deleteLater()
                    setattr(widget, attr, None)
            _exit_log(f"5b. Zatvaram hlavny widget: {type(widget).__name__}")
            widget.close()
            widget.deleteLater()
        except RuntimeError as e:
            _exit_log(f"5. RuntimeError pri zatvarani widgetu: {e}")

    try:
        top_widgets = list(app.topLevelWidgets())
        _exit_log(f"5c. TopLevelWidgets pred cistenim ({len(top_widgets)}): {[type(w).__name__ for w in top_widgets]}")
        for top in top_widgets:
            try:
                top.close()
                top.deleteLater()
            except RuntimeError:
                pass
    except Exception as e:
        _exit_log(f"5c. Chyba topLevelWidgets: {e}")

    # Uvoľnenie QLocalServer zo SingleInstance pred definitívnym ukončením Qt
    si = getattr(app, "_single_instance", None)
    if si is not None:
        for method_name in ("close", "cleanup", "stop"):
            if hasattr(si, method_name):
                try:
                    getattr(si, method_name)()
                    _exit_log(f"6. SingleInstance.{method_name}() zavolane")
                except Exception as e:
                    _exit_log(f"6. Chyba SingleInstance.{method_name}(): {e}")
                break
        app._single_instance = None
    else:
        _exit_log("6. SingleInstance nebolo nastavene")

    state.clear()
    widget = None

    # Spracovanie zostávajúcich DeferredDelete udalostí
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    app.processEvents()
    _exit_log("7. DeferredDelete + processEvents hotove")

    try:
        remaining = [type(w).__name__ for w in app.topLevelWidgets()]
        _exit_log(f"8. Zostavajuce topLevelWidgets po cisteni ({len(remaining)}): {remaining}")
    except Exception as e:
        _exit_log(f"8. Chyba pri kontrole topLevelWidgets: {e}")

    import gc
    collected = gc.collect()
    _exit_log(f"9. gc.collect() hotovy (collected={collected})")

    _exit_log(f"10. Volam sys.exit({exit_code}) - bez del app")

    # =========================================================================
    # BEZPEČNÉ FLUSHOVANIE ŠTANDARDNÝCH VÝSTUPOV (OPRAVA PRE OSError 22)
    # Na Windows/watchdog pipes môže byť handle zatvorený alebo neplatný.
    # =========================================================================
    try:
        if sys.stdout:
            sys.stdout.flush()
    except (OSError, ValueError):
        pass

    try:
        if sys.stderr:
            sys.stderr.flush()
    except (OSError, ValueError):
        pass

    sys.exit(exit_code)


if __name__ == "__main__":
    main()