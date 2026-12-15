"""
Súbor: core/errors/watchdog.py
Samostatný strážny proces (Supervisor / Watchdog).
Dohliada na beh hlavného jadra VenvHub Pro, zachováva živé výpisy do konzoly
a garantuje zachytenie akéhokoľvek tvrdého pádu.
"""

import os
import sys
import time
import subprocess
import ctypes
import threading
from collections import deque
from datetime import datetime

from core._path import Paths


def _show_native_crash_dialog(error_message: str, error_dir: str):
    """
    Zobrazí natívne chybové okno bez závislosti na Qt.
    """
    title = "VenvHub Pro - Kritický pád aplikácie"
    
    body = (
        "V aplikácii VenvHub Pro došlo k neočakávanému ukončeniu (havárii jadra).\n\n"
        f"Podrobnosti chyby:\n{error_message}\n\n"
        f"Záznamy o páde boli uložené v:\n{error_dir}\n\n"
        "Chcete otvoriť priečinok s chybovým záznamom (logom)?"
    )

    if os.name == "nt":
        # MB_ICONERROR (0x10) | MB_YESNO (0x04) | MB_SYSTEMMODAL (0x1000)
        MB_FLAGS = 0x00000010 | 0x00000004 | 0x00001000
        choice = ctypes.windll.user32.MessageBoxW(0, body, title, MB_FLAGS)
        # IDYES == 6
        if choice == 6:
            try:
                if os.path.exists(error_dir):
                    os.startfile(error_dir)
            except Exception:
                pass
    else:
        print(f"\n{'='*60}\n{title}\n{body}\n{'='*60}\n", file=sys.stderr)


def _has_real_fatal_c_crash(fatal_log_path: str) -> bool:
    """Overí, či súbor fatal_c_crashes.log obsahuje reálny C++ pád."""
    try:
        with open(fatal_log_path, "r", encoding="utf-8", errors="replace") as f:
            lines = [line.strip() for line in f.readlines() if line.strip()]
        if not lines:
            return False
        if lines[-1].startswith("--- ŠTART APLIKÁCIE:"):
            return False
        return True
    except Exception:
        return False


def _cleanup_empty_fatal_log(error_dir: str) -> None:
    """Zmaže prázdny fatal_c_crashes.log (0 B), ak nenastal žiadny C++ pád."""
    try:
        fatal_log = os.path.join(error_dir, "fatal_c_crashes.log")
        if os.path.exists(fatal_log) and os.path.getsize(fatal_log) == 0:
            os.remove(fatal_log)
    except Exception:
        pass


def _has_new_python_traceback(log_path: str, size_before: int) -> bool:
    """Overí, či počas tohto behu pribudol do crash_*.log reálny Python traceback."""
    try:
        if not os.path.exists(log_path):
            return False
        current_size = os.path.getsize(log_path)
        if current_size <= size_before:
            return False
        with open(log_path, "r", encoding="utf-8", errors="replace") as f:
            f.seek(size_before)
            new_chunk = f.read()
        return "KRITICKÝ PÁD APLIKÁCIE" in new_chunk
    except Exception:
        return False


def _write_console_crash_log(error_dir: str, exit_code: int, captured_lines: list[str]) -> None:
    """Zapíše zachytený stdout/stderr výstup do denného crash_YYYY-MM-DD.log súboru."""
    if not captured_lines:
        return

    date_str = datetime.now().strftime("%Y-%m-%d")
    time_str = datetime.now().strftime("%H:%M:%S")
    log_file = os.path.join(error_dir, f"crash_{date_str}.log")
    console_text = "\n".join(captured_lines).strip()
    if not console_text:
        return

    crash_msg = (
        f"\n{'='*60}\n"
        f"[{time_str}] PÁD ZACHYTENÝ Z KONZOLY (Exit kód: {exit_code})\n"
        f"{'='*60}\n"
        f"{console_text}\n"
    )

    try:
        os.makedirs(error_dir, exist_ok=True)
        with open(log_file, "a", encoding="utf-8") as f:
            f.write(crash_msg)
            f.flush()
    except Exception:
        pass


def _find_latest_crash_log(error_dir: str) -> str:
    """Nájde najnovší skutočný crash log (najprv C++ ak nastal, inak Python crash_*.log)."""
    if not os.path.exists(error_dir):
        return ""

    try:
        fatal_log = os.path.join(error_dir, "fatal_c_crashes.log")
        if os.path.exists(fatal_log) and _has_real_fatal_c_crash(fatal_log):
            with open(fatal_log, "r", encoding="utf-8", errors="replace") as f:
                lines = f.readlines()
                snippet = "".join(lines[-25:]).strip()
                return f"[fatal_c_crashes.log]\n{snippet}"

        # Hľadáme Python denné crash logy (crash_YYYY-MM-DD.log)
        py_logs = [
            os.path.join(error_dir, f)
            for f in os.listdir(error_dir)
            if f.startswith("crash_") and f.endswith(".log")
        ]

        if not py_logs:
            return ""

        py_logs.sort(key=lambda p: os.path.getmtime(p), reverse=True)
        latest_file = py_logs[0]

        with open(latest_file, "r", encoding="utf-8", errors="replace") as f:
            lines = f.readlines()
            snippet = "".join(lines[-25:]).strip()
            return f"[{os.path.basename(latest_file)}]\n{snippet}"
    except Exception:
        pass

    return ""


def run_watchdog():
    """
    Hlavná slučka Dozorcu.
    Spustí jadro s parametrom --worker, nechá konzolové výpisy tiecť naživo
    a stráži exit kód.
    """
    error_dir = Paths.get_errors_dir()

    if getattr(sys, 'frozen', False):
        cmd = [sys.executable, "--worker"] + [arg for arg in sys.argv[1:] if arg != "--worker"]
    else:
        cmd = [sys.executable, sys.argv[0], "--worker"] + [arg for arg in sys.argv[1:] if arg != "--worker"]

    today_log = os.path.join(error_dir, f"crash_{datetime.now().strftime('%Y-%m-%d')}.log")
    today_log_size_before = os.path.getsize(today_log) if os.path.exists(today_log) else 0

    fatal_log = os.path.join(error_dir, "fatal_c_crashes.log")
    fatal_log_size_before = os.path.getsize(fatal_log) if os.path.exists(fatal_log) else 0

    env = os.environ.copy()
    env["PYTHONUNBUFFERED"] = "1"
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"

    start_time = datetime.now()
    output_buffer: deque[str] = deque(maxlen=150)
    buffer_lock = threading.Lock()

    def _drain_stream(pipe, target_stream):
        try:
            for line in iter(pipe.readline, ""):
                clean = line.rstrip("\r\n")
                if clean:
                    with buffer_lock:
                        output_buffer.append(clean)
                if target_stream is not None:
                    try:
                        target_stream.write(line)
                        target_stream.flush()
                    except Exception:
                        pass
        except Exception:
            pass
        finally:
            try:
                pipe.close()
            except Exception:
                pass

    try:
        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
            env=env
        )
        t_out = threading.Thread(target=_drain_stream, args=(proc.stdout, sys.stdout), daemon=True, name="WatchdogStdout")
        t_err = threading.Thread(target=_drain_stream, args=(proc.stderr, sys.stderr), daemon=True, name="WatchdogStderr")
        t_out.start()
        t_err.start()

        proc.wait()
        t_out.join(timeout=1.0)
        t_err.join(timeout=1.0)
        exit_code = proc.returncode

    except Exception as e:
        _show_native_crash_dialog(f"Dozorca nedokázal spustiť jadro aplikácie: {e}", error_dir)
        sys.exit(1)

    duration = (datetime.now() - start_time).total_seconds()

    if exit_code == 0:
        _cleanup_empty_fatal_log(error_dir)
        sys.exit(0)

    with buffer_lock:
        captured_lines = list(output_buffer)
    captured_text = "\n".join(captured_lines).strip()

    fatal_grew = os.path.exists(fatal_log) and os.path.getsize(fatal_log) > fatal_log_size_before and _has_real_fatal_c_crash(fatal_log)
    has_py_tb = _has_new_python_traceback(today_log, today_log_size_before)

    if captured_text and not fatal_grew and not has_py_tb:
        _write_console_crash_log(error_dir, exit_code, captured_lines)

    _cleanup_empty_fatal_log(error_dir)

    log_snippet = _find_latest_crash_log(error_dir)

    if not log_snippet and captured_text:
        log_snippet = "\n".join(captured_lines[-25:]).strip()

    if not log_snippet:
        log_snippet = f"Proces skončil s chybovým kódom: {exit_code} (0x{exit_code & 0xFFFFFFFF:08X})"

    if duration < 2.0:
        log_snippet = f"[Havária okamžite po štarte ({duration:.2f}s)]\n" + log_snippet

    _show_native_crash_dialog(log_snippet, error_dir)
    sys.exit(exit_code)