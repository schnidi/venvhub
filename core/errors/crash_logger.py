"""
Súbor: core/errors/crash_logger.py
Tento modul slúži na globálne zachytávanie neošetrených výnimiek ("tvrdých pádov") 
aplikácie, vrátane chýb v hlavnom vlákne, vedľajších vláknach a natívnych C/C++ pádoch pamäte.
"""

import os
import sys
import atexit
import threading
import traceback
from datetime import datetime
from core._path import Paths


class CrashLogger:
    """
    Správca logovania kritických chýb a neočakávaných ukončení aplikácie.
    Nahrádza systémové handlery a faulthandler pre bezpečný zápis do súborov.
    """

    _fatal_fd = None
    _fatal_log_path = None

    @staticmethod
    def _write_crash_to_file(exc_type, exc_value, exc_traceback, thread_name="MainThread"):
        """
        Sformátuje výpis chyby (traceback) a zapíše ho do .log súboru 
        pomenovaného podľa aktuálneho dátumu.
        """
        error_dir = Paths.get_errors_dir()
        date_str = datetime.now().strftime("%Y-%m-%d")
        time_str = datetime.now().strftime("%H:%M:%S")

        log_file = os.path.join(error_dir, f"crash_{date_str}.log")

        tb_lines = traceback.format_exception(exc_type, exc_value, exc_traceback)
        tb_text = "".join(tb_lines)

        crash_msg = (
            f"\n{'='*60}\n"
            f"[{time_str}] KRITICKÝ PÁD APLIKÁCIE (Vlákno: {thread_name})\n"
            f"{'='*60}\n"
            f"{tb_text}\n"
        )

        try:
            with open(log_file, "a", encoding="utf-8") as f:
                f.write(crash_msg)
                f.flush()
        except Exception as e:
            print(f"NEPODARILO SA ZAPÍSAŤ CRASH LOG: {e}")
            print(crash_msg)

    @classmethod
    def log_current_exception(cls, thread_name="MainThread"):
        """
        Explicitne zapíše aktuálne prebiehajúcu výnimku (z bloku except)
        do denného crash_YYYY-MM-DD.log súboru.
        """
        exc_type, exc_value, exc_tb = sys.exc_info()
        if exc_type is not None:
            cls._write_crash_to_file(exc_type, exc_value, exc_tb, thread_name=thread_name)

    @staticmethod
    def handle_main_exception(exc_type, exc_value, exc_traceback):
        """
        Záchytný bod pre tvrdé pády A AJ chybové sys.exit() volania v hlavnom vlákne.
        """
        if issubclass(exc_type, KeyboardInterrupt):
            sys.__excepthook__(exc_type, exc_value, exc_traceback)
            return

        if issubclass(exc_type, SystemExit):
            exit_code = getattr(exc_value, 'code', 0)
            if exit_code in (0, None):
                sys.__excepthook__(exc_type, exc_value, exc_traceback)
                return

            error_dir = Paths.get_errors_dir()
            date_str = datetime.now().strftime("%Y-%m-%d")
            time_str = datetime.now().strftime("%H:%M:%S")
            log_file = os.path.join(error_dir, f"crash_{date_str}.log")

            tb_lines = traceback.format_exception(exc_type, exc_value, exc_traceback)
            tb_text = "".join(tb_lines)

            msg = (
                f"\n[{time_str}] CHYBOVÉ UKONČENIE APLIKÁCIE (sys.exit(kód={exit_code}))\n"
                f"Miesto volania na riadku:\n{tb_text}\n"
            )
            try:
                with open(log_file, "a", encoding="utf-8") as f:
                    f.write(msg)
                    f.flush()
            except Exception:
                pass
            sys.__excepthook__(exc_type, exc_value, exc_traceback)
            return

        CrashLogger._write_crash_to_file(exc_type, exc_value, exc_traceback, thread_name="MainThread")
        sys.__excepthook__(exc_type, exc_value, exc_traceback)

    @staticmethod
    def handle_thread_exception(args):
        """
        Záchytný bod pre neošetrené výnimky vo vedľajších (pracovných) vláknach.
        """
        CrashLogger._write_crash_to_file(args.exc_type, args.exc_value, args.exc_traceback, thread_name=args.thread.name)

    @classmethod
    def _cleanup_fatal_log(cls):
        """Pri normálnom ukončení zatvorí faulthandler a zmaže prázdny fatal_c_crashes.log."""
        try:
            import faulthandler
            if faulthandler.is_enabled():
                faulthandler.disable()
        except Exception:
            pass

        if cls._fatal_fd is not None:
            try:
                os.close(cls._fatal_fd)
            except Exception:
                pass
            cls._fatal_fd = None

        if cls._fatal_log_path and os.path.exists(cls._fatal_log_path):
            try:
                if os.path.getsize(cls._fatal_log_path) == 0:
                    os.remove(cls._fatal_log_path)
            except Exception:
                pass

    @classmethod
    def setup(cls):
        """
        Aktivuje globálne odchytávanie prepísaním systémových hookov a faulthandlera.
        """
        sys.excepthook = cls.handle_main_exception
        threading.excepthook = cls.handle_thread_exception

        import faulthandler
        error_dir = Paths.get_errors_dir()
        fatal_log = os.path.join(error_dir, "fatal_c_crashes.log")
        cls._fatal_log_path = fatal_log

        try:
            cls._fatal_fd = os.open(
                fatal_log,
                os.O_WRONLY | os.O_CREAT | os.O_APPEND | getattr(os, "O_BINARY", 0)
            )
            faulthandler.enable(file=cls._fatal_fd, all_threads=True)
            atexit.register(cls._cleanup_fatal_log)
        except Exception as e:
            print(f"Faulthandler chyba: {e}")