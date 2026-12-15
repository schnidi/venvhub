#----------------------------------------------------
# Súbor: core/logic/vscode_user/ide_detector.py
# Pamäťový manažér stavu IDE pre GUI s 2s scanerom na pozadí.
# Thread-safe verzia s bezpečným ukončovaním.
#----------------------------------------------------

import threading
from core.logic.vscode_user.sluzby.ide_paths import IDEPaths


class IDEDetector:
    """
    Bleskový detektor dostupnosti systémových inštalácií VS Code a Cursor AI.
    Stav drží v pamäti (RAM) pre okamžitý prístup bez zaťažovania disku.
    """

    # --- ZÁMOK PRE THREAD-SAFETY ---
    _lock = threading.Lock()

    # --- PAMÄŤOVÉ PREMENNÉ (STAVY V RAM) ---
    vs_code_system: bool = False
    cursor_system: bool = False

    vs_code_path: str | None = None
    cursor_path: str | None = None

    _was_checked: bool = False

    # --- PREMENNÉ PRE 2s SCANNER ---
    _stop_event = threading.Event()
    _scan_thread: threading.Thread | None = None

    @classmethod
    def detect_all(cls, force_refresh: bool = False):
        """
        Vykoná kompletnú multiplatformovú detekciu cez IDEPaths
        a bezpečne zapíše stavy priamo do pamäte triedy.
        """
        with cls._lock:
            if cls._was_checked and not force_refresh:
                return

        # Získanie ciest robíme mimo zámku, aby sme neblokovali GUI, ak to trvá dlhšie
        try:
            paths_data = IDEPaths.get_paths()
        except Exception:
            paths_data = {}

        vscode_info = paths_data.get("vscode", {})
        cursor_info = paths_data.get("cursor", {})

        with cls._lock:
            cls.vs_code_path = vscode_info.get("exe_path")
            cls.vs_code_system = bool(vscode_info.get("is_ready"))

            cls.cursor_path = cursor_info.get("exe_path")
            cls.cursor_system = bool(cursor_info.get("is_ready"))

            cls._was_checked = True

    # =========================================================================
    # --- VEREJNÉ METÓDY PRE CELÚ APLIKÁCIU A GUI ---
    # =========================================================================
    @classmethod
    def is_vscode_available(cls) -> bool:
        """Vráti True, ak je VS Code nainštalovaný v systéme."""
        with cls._lock:
            if not cls._was_checked:
                need_check = True
            else:
                need_check = False
                res = cls.vs_code_system

        if need_check:
            cls.detect_all()
            with cls._lock:
                return cls.vs_code_system
        return res

    @classmethod
    def is_cursor_available(cls) -> bool:
        """Vráti True, ak je Cursor AI nainštalovaný v systéme."""
        with cls._lock:
            if not cls._was_checked:
                need_check = True
            else:
                need_check = False
                res = cls.cursor_system

        if need_check:
            cls.detect_all()
            with cls._lock:
                return cls.cursor_system
        return res

    @classmethod
    def get_vscode_executable(cls) -> str:
        """Vráti cestu k binárke VS Code alebo predvolený 'code' príkaz."""
        with cls._lock:
            if not cls._was_checked:
                need_check = True
            else:
                need_check = False
                res = cls.vs_code_path or "code"

        if need_check:
            cls.detect_all()
            with cls._lock:
                return cls.vs_code_path or "code"
        return res

    @classmethod
    def get_cursor_executable(cls) -> str:
        """Vráti cestu k binárke Cursor alebo predvolený 'cursor' príkaz."""
        with cls._lock:
            if not cls._was_checked:
                need_check = True
            else:
                need_check = False
                res = cls.cursor_path or "cursor"

        if need_check:
            cls.detect_all()
            with cls._lock:
                return cls.cursor_path or "cursor"
        return res

    @classmethod
    def reset_cache(cls):
        """Vynuluje stav v pamäti."""
        with cls._lock:
            cls._was_checked = False
            cls.vs_code_path = None
            cls.cursor_path = None
            cls.vs_code_system = False
            cls.cursor_system = False

    # =========================================================================
    # --- 2s SCANNER NA POZADÍ ---
    # =========================================================================
    @classmethod
    def start_listening(cls):
        """
        1. Okamžitý scan pri štarte (T = 0s).
        2. Spustenie samostatného vlákna na pozadí každé 2s.
        """
        cls.detect_all(force_refresh=True)

        if cls._scan_thread and cls._scan_thread.is_alive():
            return

        cls._stop_event.clear()

        def _loop():
            # Čaká 2 sekundy, ale ak príde stop_event, ukončí sa okamžite
            while not cls._stop_event.wait(timeout=2.0):
                cls.detect_all(force_refresh=True)

        cls._scan_thread = threading.Thread(
            target=_loop, 
            daemon=True, 
            name="IDEDetectorScanner"
        )
        cls._scan_thread.start()

    @classmethod
    def stop_listening(cls):
        """Zastaví bežiaci scan a počká na bezpečné ukončenie vlákna."""
        cls._stop_event.set()
        if cls._scan_thread and cls._scan_thread.is_alive():
            cls._scan_thread.join(timeout=1.0)
        cls._scan_thread = None