"""
Súbor: core/errors/watchdog.py
Nadradený strážny proces (Supervisor).
Vyhodnocuje stavy, pre každý pád zachová permanentný JSON (aj pri C/C++ páde),
zapisuje finálny textový log a zobrazuje multi-OS dialóg.
"""

from __future__ import annotations

import ctypes
import json
import linecache
import os
import platform
import shutil
import signal
import subprocess
import sys
import threading
import uuid
from collections import deque
from dataclasses import asdict, fields
from datetime import datetime, timedelta
from typing import Any

from core._path import Paths
from core.errors.crash_states import (
    ENV_FATAL_LOG,
    ENV_STATE_FILE,
    POSIX_FATAL_SIGNALS,
    POSIX_INTERRUPT_SIGNALS,
    WIN_NTSTATUS_MAP,
    CrashPayload,
    CrashState,
)


def _decode_exit_code(exit_code: int) -> tuple[CrashState, str]:
    if exit_code == 0:
        return CrashState.OK, "0 (OK)"

    if os.name != "nt" and exit_code < 0:
        sig_num = -exit_code
        try:
            sig_name = signal.Signals(sig_num).name
        except ValueError:
            sig_name = f"SIGNAL_{sig_num}"

        if sig_name in POSIX_FATAL_SIGNALS:
            return CrashState.NATIVE_CRASH, f"{sig_name} (signal {sig_num})"
        if sig_name in POSIX_INTERRUPT_SIGNALS:
            return CrashState.INTERRUPTED, f"{sig_name} (signal {sig_num})"
        return CrashState.ABNORMAL_EXIT, f"{sig_name} (signal {sig_num})"

    if os.name == "nt":
        u32 = exit_code & 0xFFFFFFFF
        if u32 in WIN_NTSTATUS_MAP:
            state, label = WIN_NTSTATUS_MAP[u32]
            return state, f"{label} (0x{u32:08X})"
        if u32 >= 0x80000000:
            return CrashState.NATIVE_CRASH, f"WIN_FATAL (0x{u32:08X})"
        return CrashState.ABNORMAL_EXIT, f"Exit kód {exit_code} (0x{u32:08X})"

    return CrashState.ABNORMAL_EXIT, f"Exit kód {exit_code}"


def _read_payload(path: str) -> CrashPayload | None:
    if not path or not os.path.exists(path):
        return None
    try:
        with open(path, "r", encoding="utf-8") as f:
            data: dict[str, Any] = json.load(f)
        valid = {f.name for f in fields(CrashPayload)}
        return CrashPayload(**{k: v for k, v in data.items() if k in valid})
    except Exception:
        return None


def _write_payload_atomic(path: str, payload: CrashPayload) -> bool:
    tmp_path = f"{path}.tmp.{os.getpid()}"
    try:
        parent = os.path.dirname(path)
        if parent:
            os.makedirs(parent, exist_ok=True)
        with open(tmp_path, "w", encoding="utf-8") as f:
            json.dump(asdict(payload), f, ensure_ascii=False, indent=2)
            f.flush()
        os.replace(tmp_path, path)
        return True
    except Exception:
        try:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)
        except Exception:
            pass
        return False


def _parse_faulthandler_file_line(stripped: str) -> tuple[str, int, str, str]:
    try:
        after_file = stripped[6:]
        file_part, rest = after_file.split('", line ', 1)
        if " in " in rest:
            line_part, func_part = rest.split(" in ", 1)
        else:
            line_part, func_part = rest, ""
        lineno = int(line_part.strip())
        funcname = func_part.strip()
        code_line = linecache.getline(file_part, lineno).strip()
        return file_part, lineno, funcname, code_line
    except Exception:
        return "", 0, "", ""


def _extract_native_origin(fatal_c_text: str) -> tuple[str, int, str, str, str]:
    """
    Parsuje výlučne blok 'Current thread ...' z faulthandler výpisu.
    Nikdy si nevymýšľa miesto z iného vlákna.
    Vráti: (súbor, riadok, funkcia, kód, presné_id_alebo_meno_vlákna).
    """
    in_current_thread = False
    thread_label = ""

    for line in fatal_c_text.splitlines():
        stripped = line.strip()
        if stripped.startswith("Current thread "):
            in_current_thread = True
            parts = stripped.split()
            tid = parts[2] if len(parts) > 2 else ""
            if "[" in stripped and "]" in stripped:
                start = stripped.find("[") + 1
                end = stripped.find("]", start)
                tname = stripped[start:end].strip()
                thread_label = f"{tname} ({tid})" if tid else tname
            else:
                thread_label = tid
            continue

        if in_current_thread:
            if (
                stripped == ""
                or stripped.startswith("Thread ")
                or stripped.startswith("Current thread's C stack")
            ):
                in_current_thread = False
                continue
            if stripped.startswith('File "') and '", line ' in stripped:
                return (*_parse_faulthandler_file_line(stripped), thread_label)

    return "", 0, "", "", thread_label


def _open_error_dir(error_dir: str) -> None:
    if not os.path.exists(error_dir):
        return
    try:
        if sys.platform == "win32":
            os.startfile(error_dir)
        elif sys.platform == "darwin":
            subprocess.Popen(["open", error_dir])
        else:
            if shutil.which("xdg-open"):
                subprocess.Popen(["xdg-open", error_dir])
    except Exception:
        pass


def _show_native_crash_dialog(summary: str, error_dir: str) -> None:
    title = "VenvHub Pro - Kritický pád aplikácie"
    body = (
        "V aplikácii VenvHub Pro došlo k neočakávanému ukončeniu.\n\n"
        f"{summary}\n\n"
        f"Záznamy o páde:\n{error_dir}\n\n"
        "Chcete otvoriť priečinok s logmi?"
    )

    if sys.platform == "win32":
        flags = 0x00000010 | 0x00000004 | 0x00001000
        choice = ctypes.windll.user32.MessageBoxW(0, body, title, flags)
        if choice == 6:
            _open_error_dir(error_dir)
        return

    if sys.platform == "darwin" and shutil.which("osascript"):
        try:
            escaped_body = body.replace("\\", "\\\\").replace('"', '\\"')
            escaped_title = title.replace("\\", "\\\\").replace('"', '\\"')
            script = (
                f'display dialog "{escaped_body}" with title "{escaped_title}" '
                f'with icon stop buttons {{"Zavrieť", "Otvoriť logy"}} default button "Otvoriť logy"'
            )
            res = subprocess.run(["osascript", "-e", script], capture_output=True, text=True)
            if "Otvoriť logy" in res.stdout:
                _open_error_dir(error_dir)
            return
        except Exception:
            pass

    if sys.platform.startswith("linux") and (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
        try:
            if shutil.which("zenity"):
                res = subprocess.run([
                    "zenity", "--question", "--title", title, "--text", body,
                    "--ok-label=Otvoriť logy", "--cancel-label=Zavrieť", "--width=520",
                ])
                if res.returncode == 0:
                    _open_error_dir(error_dir)
                return
            if shutil.which("kdialog"):
                res = subprocess.run([
                    "kdialog", "--title", title, "--yesno", body,
                    "--yes-label", "Otvoriť logy", "--no-label", "Zavrieť",
                ])
                if res.returncode == 0:
                    _open_error_dir(error_dir)
                return
        except Exception:
            pass

    print(f"\n{'='*60}\n{title}\n{body}\n{'='*60}\n", file=sys.stderr)


def _prune_old_logs(error_dir: str, keep_days: int = 30) -> None:
    cutoff = datetime.now() - timedelta(days=keep_days)
    try:
        for name in os.listdir(error_dir):
            if name.startswith("crash_") and (name.endswith(".log") or name.endswith(".json")):
                path = os.path.join(error_dir, name)
                mtime = datetime.fromtimestamp(os.path.getmtime(path))
                if mtime < cutoff:
                    os.remove(path)
    except Exception:
        pass


def _resolve_final_state(
    payload: CrashPayload | None,
    fatal_c_text: str,
    exit_code: int,
) -> tuple[CrashState, str]:
    code_state, code_desc = _decode_exit_code(exit_code)

    if fatal_c_text.strip():
        return CrashState.NATIVE_CRASH, code_desc

    if payload is not None:
        if code_state == CrashState.NATIVE_CRASH:
            return CrashState.NATIVE_CRASH, code_desc
        try:
            return CrashState(payload.state), code_desc
        except ValueError:
            return CrashState.ABNORMAL_EXIT, code_desc

    return code_state, code_desc


def _finalize_payload(
    run_id: str,
    final_state: CrashState,
    exit_code: int,
    code_desc: str,
    duration: float,
    worker_pid: int,
    payload: CrashPayload | None,
    fatal_c_text: str,
    console_lines: list[str],
) -> CrashPayload:
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    if payload is None:
        n_file, n_line, n_func, n_code, n_thread = _extract_native_origin(fatal_c_text)
        return CrashPayload(
            report_id=run_id,
            state=int(final_state),
            state_name=final_state.name,
            timestamp=now_str,
            pid=worker_pid,
            thread_name=n_thread,
            crash_file=n_file,
            crash_line=n_line,
            crash_func=n_func,
            crash_code=n_code,
            exit_code=exit_code,
            exit_desc=code_desc,
            os_info=platform.platform(),
            python_version=platform.python_version(),
            uptime_sec=round(duration, 3),
            native_dump=fatal_c_text.strip(),
            console_tail=console_lines[-80:],
        )

    payload.report_id = payload.report_id or run_id
    payload.state = int(final_state)
    payload.state_name = final_state.name
    payload.exit_code = exit_code
    payload.exit_desc = code_desc
    if fatal_c_text.strip():
        payload.native_dump = fatal_c_text.strip()
        if not payload.crash_file:
            n_file, n_line, n_func, n_code, n_thread = _extract_native_origin(fatal_c_text)
            payload.crash_file = n_file
            payload.crash_line = n_line
            payload.crash_func = n_func
            payload.crash_code = n_code
            if not payload.thread_name:
                payload.thread_name = n_thread
    payload.console_tail = console_lines[-80:]
    return payload


def _save_crash_artifacts(
    error_dir: str,
    run_id: str,
    duration: float,
    payload: CrashPayload,
    console_lines: list[str],
) -> str:
    now = datetime.now()
    short_id = run_id.split("_")[-1]

    json_file = os.path.join(
        error_dir, f"crash_{now.strftime('%Y-%m-%d_%H-%M-%S')}_{short_id}.json"
    )
    _write_payload_atomic(json_file, payload)

    log_file = os.path.join(error_dir, f"crash_{now.strftime('%Y-%m-%d')}.log")
    time_str = now.strftime("%H:%M:%S")

    sections: list[str] = [
        f"\n{'='*72}",
        f"[{time_str}] STAV PÁDU: {payload.state_name} ({payload.state}) | Exit: {payload.exit_desc} | Beh: {duration:.2f}s",
        f"Report ID: {payload.report_id} | JSON: {os.path.basename(json_file)}",
        f"OS: {payload.os_info} | Python: {payload.python_version}",
        f"Worker PID: {payload.pid} | Vlákno: {payload.thread_name or '(neznáme)'}",
    ]

    if payload.exc_type:
        sections.append(f"Výnimka: {payload.exc_type}: {payload.exc_value}")
    if payload.crash_file:
        loc = f"{payload.crash_file}:{payload.crash_line}"
        if payload.crash_func:
            loc += f" v {payload.crash_func}()"
        sections.append(f"Súbor pádu: {loc}")
    if payload.crash_code:
        sections.append(f"Riadok kódu: {payload.crash_code}")

    sections.append(f"{'='*72}")

    if payload.detailed_traceback:
        sections.append("\n--- Detailný traceback + lokálne premenné ---")
        sections.append(payload.detailed_traceback.rstrip())
    if payload.secondary_errors:
        sections.append("\n--- Sekundárne chyby pri ukončovaní ---")
        sections.extend(payload.secondary_errors)
    if payload.all_threads_dump:
        sections.append("\n--- Stav všetkých vlákien ---")
        sections.append(payload.all_threads_dump)
    if payload.native_dump:
        sections.append("\n--- Natívny C/C++ dump (faulthandler) ---")
        sections.append(payload.native_dump)
    if console_lines:
        sections.append("\n--- Posledný výstup konzoly ([OUT]/[ERR]) ---")
        sections.extend(console_lines)

    report_text = "\n".join(sections) + "\n"

    try:
        os.makedirs(error_dir, exist_ok=True)
        with open(log_file, "a", encoding="utf-8") as f:
            f.write(report_text)
            f.flush()
    except Exception:
        pass

    dialog_lines = [f"Stav: {payload.state_name} | Exit: {payload.exit_desc}"]
    if duration < 2.0:
        dialog_lines.append(f"Havária okamžite po štarte ({duration:.2f}s)")
    if payload.thread_name:
        dialog_lines.append(f"Vlákno: {payload.thread_name}")
    if payload.crash_file:
        func_part = f" ({payload.crash_func})" if payload.crash_func else ""
        dialog_lines.append(f"Súbor: {payload.crash_file}:{payload.crash_line}{func_part}")
        if payload.crash_code:
            dialog_lines.append(f"Kód: {payload.crash_code}")

    if payload.exc_type:
        dialog_lines.append(f"Chyba: {payload.exc_type}: {payload.exc_value}")
        dialog_lines.extend(payload.detailed_traceback.splitlines()[:10])
    elif payload.native_dump:
        dialog_lines.extend(payload.native_dump.splitlines()[:15])
    elif console_lines:
        dialog_lines.extend(console_lines[-15:])

    return "\n".join(dialog_lines)


def run_watchdog() -> None:
    error_dir = Paths.get_errors_dir()
    os.makedirs(error_dir, exist_ok=True)
    _prune_old_logs(error_dir)

    run_id = f"{os.getpid()}_{uuid.uuid4().hex[:8]}"
    tmp_state_file = os.path.join(error_dir, f".tmp_state_{run_id}.json")
    tmp_fatal_file = os.path.join(error_dir, f".tmp_fatal_{run_id}.log")

    if getattr(sys, "frozen", False):
        cmd = [sys.executable, "--worker"] + [a for a in sys.argv[1:] if a != "--worker"]
    else:
        cmd = [sys.executable, os.path.abspath(sys.argv[0]), "--worker"] + [
            a for a in sys.argv[1:] if a != "--worker"
        ]

    env = os.environ.copy()
    env["PYTHONUNBUFFERED"] = "1"
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    env[ENV_STATE_FILE] = tmp_state_file
    env[ENV_FATAL_LOG] = tmp_fatal_file

    output_buffer: deque[str] = deque(maxlen=250)
    buffer_lock = threading.Lock()
    interrupted_by_signal = False
    proc: subprocess.Popen | None = None

    def _handle_stop_signal(signum, _frame):
        nonlocal interrupted_by_signal
        interrupted_by_signal = True
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
            except Exception:
                pass

    for sig_name in ("SIGINT", "SIGTERM"):
        sig = getattr(signal, sig_name, None)
        if sig is not None:
            try:
                signal.signal(sig, _handle_stop_signal)
            except (ValueError, OSError):
                pass

    def _drain_stream(pipe, tag: str, target_stream) -> None:
        try:
            for line in iter(pipe.readline, ""):
                clean = line.rstrip("\r\n")
                if clean:
                    with buffer_lock:
                        output_buffer.append(f"[{tag}] {clean}")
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

    start_time = datetime.now()
    worker_pid = 0
    try:
        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
            env=env,
        )
        worker_pid = proc.pid
        t_out = threading.Thread(
            target=_drain_stream, args=(proc.stdout, "OUT", sys.stdout), daemon=True, name="WatchdogStdout"
        )
        t_err = threading.Thread(
            target=_drain_stream, args=(proc.stderr, "ERR", sys.stderr), daemon=True, name="WatchdogStderr"
        )
        t_out.start()
        t_err.start()

        while True:
            try:
                exit_code = proc.wait()
                break
            except KeyboardInterrupt:
                interrupted_by_signal = True
                if proc.poll() is None:
                    proc.terminate()
                    try:
                        exit_code = proc.wait(timeout=3.0)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                        exit_code = proc.wait()
                else:
                    exit_code = proc.returncode
                break

        t_out.join(timeout=1.0)
        t_err.join(timeout=1.0)

    except Exception as e:
        fail_payload = CrashPayload(
            report_id=run_id,
            state=int(CrashState.WATCHDOG_LAUNCH_FAILED),
            state_name=CrashState.WATCHDOG_LAUNCH_FAILED.name,
            timestamp=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            exc_type=type(e).__name__,
            exc_value=str(e),
            exit_code=1,
            exit_desc="LAUNCH_FAILED",
            os_info=platform.platform(),
            python_version=platform.python_version(),
        )
        summary = _save_crash_artifacts(error_dir, run_id, 0.0, fail_payload, [])
        _show_native_crash_dialog(summary, error_dir)
        sys.exit(1)

    duration = (datetime.now() - start_time).total_seconds()

    raw_payload = _read_payload(tmp_state_file)
    fatal_c_text = ""
    if os.path.exists(tmp_fatal_file):
        try:
            with open(tmp_fatal_file, "r", encoding="utf-8", errors="replace") as f:
                fatal_c_text = f.read()
        except Exception:
            pass

    for tmp in (tmp_state_file, tmp_fatal_file):
        try:
            if os.path.exists(tmp):
                os.remove(tmp)
        except Exception:
            pass

    if interrupted_by_signal:
        sys.exit(0)

    final_state, code_desc = _resolve_final_state(raw_payload, fatal_c_text, exit_code)

    if final_state in (CrashState.OK, CrashState.INTERRUPTED):
        sys.exit(0)

    with buffer_lock:
        console_lines = list(output_buffer)

    final_payload = _finalize_payload(
        run_id=run_id,
        final_state=final_state,
        exit_code=exit_code,
        code_desc=code_desc,
        duration=duration,
        worker_pid=worker_pid,
        payload=raw_payload,
        fatal_c_text=fatal_c_text,
        console_lines=console_lines,
    )

    summary = _save_crash_artifacts(
        error_dir=error_dir,
        run_id=run_id,
        duration=duration,
        payload=final_payload,
        console_lines=console_lines,
    )
    _show_native_crash_dialog(summary, error_dir)
    sys.exit(exit_code if exit_code != 0 else 1)