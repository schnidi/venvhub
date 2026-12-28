"""
Súbor: core/errors/crash_logger.py
Zachytávanie pádov vo worker procese (main, vlákna, unraisable, sys.exit, C/C++).
"""

from __future__ import annotations

import atexit
import faulthandler
import json
import linecache
import os
import platform
import sys
import threading
import time
import traceback
import uuid
from dataclasses import asdict
from datetime import datetime

from core._path import Paths
from core.errors.crash_states import (
    ENV_FATAL_LOG,
    ENV_STATE_FILE,
    CrashPayload,
    CrashState,
)


class CrashLogger:
    _lock = threading.Lock()
    _fatal_fd: int | None = None
    _fatal_log_path: str | None = None
    _state_file_path: str | None = None
    _start_monotonic: float = time.monotonic()
    _primary_payload: CrashPayload | None = None

    @staticmethod
    def _safe_repr(obj: object, max_len: int = 180) -> str:
        try:
            r = repr(obj)
        except Exception as e:
            return f"<repr failed: {type(e).__name__}>"
        if len(r) > max_len:
            return r[:max_len] + "...(truncated)"
        return r

    @staticmethod
    def _safe_exc_message(exc_value: object, max_len: int = 500) -> str:
        try:
            msg = str(exc_value)
        except Exception:
            msg = CrashLogger._safe_repr(exc_value, max_len=max_len)
        if len(msg) > max_len:
            return msg[:max_len] + "...(truncated)"
        return msg

    @staticmethod
    def _extract_crash_origin(exc_value, exc_tb) -> tuple[str, int, str, str]:
        if isinstance(exc_value, SyntaxError) and getattr(exc_value, "filename", None):
            filename = exc_value.filename or ""
            lineno = exc_value.lineno or 0
            code_line = (exc_value.text or "").strip() or (
                linecache.getline(filename, lineno).strip() if filename and lineno else ""
            )
            return filename, lineno, "", code_line

        if exc_tb is None:
            return "", 0, "", ""
        tb = exc_tb
        while tb.tb_next is not None:
            tb = tb.tb_next
        frame = tb.tb_frame
        filename = frame.f_code.co_filename
        lineno = tb.tb_lineno
        funcname = frame.f_code.co_name
        code_line = linecache.getline(filename, lineno).strip()
        return filename, lineno, funcname, code_line

    @classmethod
    def _format_detailed_traceback(cls, exc_type, exc_value, exc_tb) -> str:
        basic = "".join(traceback.format_exception(exc_type, exc_value, exc_tb))
        if exc_tb is None:
            return basic

        frame_blocks = []
        tb = exc_tb
        depth = 0
        while tb is not None and depth < 30:
            frame = tb.tb_frame
            code = frame.f_code
            locals_lines = []
            try:
                items = list(frame.f_locals.items())[:15]
                for name, val in items:
                    if name.startswith("__") and name.endswith("__"):
                        continue
                    locals_lines.append(f"      {name} = {cls._safe_repr(val)}")
            except Exception:
                pass

            header = f"  Frame {code.co_filename}:{tb.tb_lineno} in {code.co_name}()"
            if locals_lines:
                frame_blocks.append(header + "\n" + "\n".join(locals_lines))
            else:
                frame_blocks.append(header)

            tb = tb.tb_next
            depth += 1

        if not frame_blocks:
            return basic

        return (
            f"{basic}\n"
            f"--- Lokálne premenné v zásobníku ---\n"
            + "\n".join(frame_blocks)
        )

    @staticmethod
    def _dump_all_threads() -> str:
        frames = sys._current_frames()
        thread_names = {t.ident: t.name for t in threading.enumerate()}
        blocks = []
        for tid, frame in frames.items():
            tname = thread_names.get(tid, f"Unknown-{tid}")
            stack_str = "".join(traceback.format_stack(frame))
            blocks.append(f"[Vlákno: {tname} (id={tid})]\n{stack_str.rstrip()}")
        return "\n\n".join(blocks)

    @classmethod
    def _build_payload(
        cls,
        state: CrashState,
        exc_type,
        exc_value,
        exc_tb,
        thread_name: str,
        exit_code: int | None = None,
    ) -> CrashPayload:
        crash_file, crash_line, crash_func, crash_code = cls._extract_crash_origin(exc_value, exc_tb)
        return CrashPayload(
            report_id=f"{os.getpid()}_{uuid.uuid4().hex[:8]}",
            state=int(state),
            state_name=state.name,
            timestamp=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            pid=os.getpid(),
            thread_name=thread_name,
            crash_file=crash_file,
            crash_line=crash_line,
            crash_func=crash_func,
            crash_code=crash_code,
            exc_type=getattr(exc_type, "__name__", str(exc_type)),
            exc_value=cls._safe_exc_message(exc_value, max_len=500),
            exit_code=exit_code,
            os_info=platform.platform(),
            python_version=platform.python_version(),
            uptime_sec=round(time.monotonic() - cls._start_monotonic, 3),
            detailed_traceback=cls._format_detailed_traceback(exc_type, exc_value, exc_tb),
            all_threads_dump=cls._dump_all_threads(),
        )

    @staticmethod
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

    @classmethod
    def _record_crash(
        cls,
        state: CrashState,
        exc_type,
        exc_value,
        exc_tb,
        thread_name: str = "MainThread",
        exit_code: int | None = None,
    ) -> None:
        with cls._lock:
            if cls._primary_payload is None:
                cls._primary_payload = cls._build_payload(
                    state, exc_type, exc_value, exc_tb, thread_name, exit_code=exit_code
                )
            else:
                crash_file, crash_line, crash_func, _ = cls._extract_crash_origin(exc_value, exc_tb)
                loc = f" @ {crash_file}:{crash_line} ({crash_func})" if crash_file else ""
                summary = (
                    f"[{state.name} | {thread_name}{loc}] "
                    f"{getattr(exc_type, '__name__', exc_type)}: {cls._safe_exc_message(exc_value, 200)}"
                )
                cls._primary_payload.secondary_errors.append(summary)

            payload = cls._primary_payload

            if cls._state_file_path and cls._write_payload_atomic(cls._state_file_path, payload):
                return

            cls._write_standalone_files(payload)

    @classmethod
    def _write_standalone_files(cls, payload: CrashPayload) -> None:
        try:
            error_dir = Paths.get_errors_dir()
            os.makedirs(error_dir, exist_ok=True)

            now = datetime.now()
            json_path = os.path.join(
                error_dir, f"crash_{now.strftime('%Y-%m-%d_%H-%M-%S')}_{payload.report_id}.json"
            )
            cls._write_payload_atomic(json_path, payload)

            log_file = os.path.join(error_dir, f"crash_{now.strftime('%Y-%m-%d')}.log")
            lines = [
                f"\n{'='*70}",
                f"[{payload.timestamp}] STAV: {payload.state_name} ({payload.state}) | Vlákno: {payload.thread_name} | PID: {payload.pid}",
                f"OS: {payload.os_info} | Python: {payload.python_version} | Uptime: {payload.uptime_sec}s",
            ]
            if payload.crash_file:
                lines.append(f"Súbor: {payload.crash_file}:{payload.crash_line} v {payload.crash_func}()")
            if payload.crash_code:
                lines.append(f"Kód:   {payload.crash_code}")
            lines.extend([
                f"{'='*70}",
                payload.detailed_traceback.rstrip(),
            ])
            if payload.all_threads_dump:
                lines.append("\n--- Stav všetkých vlákien ---")
                lines.append(payload.all_threads_dump)
            lines.append("")
            with open(log_file, "a", encoding="utf-8") as f:
                f.write("\n".join(lines) + "\n")
                f.flush()
        except Exception as e:
            print(f"NEPODARILO SA ZAPÍSAŤ CRASH LOG: {e}", file=sys.stderr)

    @classmethod
    def log_current_exception(cls, thread_name: str = "MainThread") -> None:
        exc_type, exc_value, exc_tb = sys.exc_info()
        if exc_type is not None:
            cls._record_crash(
                CrashState.PYTHON_EXCEPTION, exc_type, exc_value, exc_tb, thread_name=thread_name
            )

    @classmethod
    def handle_main_exception(cls, exc_type, exc_value, exc_traceback) -> None:
        if issubclass(exc_type, KeyboardInterrupt):
            sys.__excepthook__(exc_type, exc_value, exc_traceback)
            return

        if issubclass(exc_type, SystemExit):
            exit_code = getattr(exc_value, "code", 0)
            if exit_code in (0, None):
                sys.__excepthook__(exc_type, exc_value, exc_traceback)
                return
            code_int = exit_code if isinstance(exit_code, int) else 1
            cls._record_crash(
                CrashState.SYSTEM_EXIT_ERROR,
                exc_type,
                exc_value,
                exc_traceback,
                thread_name="MainThread",
                exit_code=code_int,
            )
            sys.__excepthook__(exc_type, exc_value, exc_traceback)
            return

        cls._record_crash(
            CrashState.PYTHON_EXCEPTION,
            exc_type,
            exc_value,
            exc_traceback,
            thread_name="MainThread",
        )
        sys.__excepthook__(exc_type, exc_value, exc_traceback)

    @classmethod
    def handle_thread_exception(cls, args) -> None:
        tname = args.thread.name if args.thread else "WorkerThread"
        cls._record_crash(
            CrashState.THREAD_EXCEPTION,
            args.exc_type,
            args.exc_value,
            args.exc_traceback,
            thread_name=tname,
        )

    @classmethod
    def handle_unraisable(cls, unraisable) -> None:
        cls._record_crash(
            CrashState.UNRAISABLE_EXCEPTION,
            unraisable.exc_type,
            unraisable.exc_value,
            unraisable.exc_traceback,
            thread_name=threading.current_thread().name,
        )
        sys.__unraisablehook__(unraisable)

    @classmethod
    def _cleanup_fatal_log(cls) -> None:
        try:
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
        if not os.environ.get(ENV_FATAL_LOG) and cls._fatal_log_path and os.path.exists(cls._fatal_log_path):
            try:
                if os.path.getsize(cls._fatal_log_path) == 0:
                    os.remove(cls._fatal_log_path)
            except Exception:
                pass

    @classmethod
    def setup(cls) -> None:
        cls._start_monotonic = time.monotonic()
        cls._state_file_path = os.environ.get(ENV_STATE_FILE) or None

        sys.excepthook = cls.handle_main_exception
        threading.excepthook = cls.handle_thread_exception
        if hasattr(sys, "unraisablehook"):
            sys.unraisablehook = cls.handle_unraisable

        fatal_log = os.environ.get(ENV_FATAL_LOG)
        if not fatal_log:
            error_dir = Paths.get_errors_dir()
            os.makedirs(error_dir, exist_ok=True)
            fatal_log = os.path.join(error_dir, "fatal_c_crashes.log")
        cls._fatal_log_path = fatal_log

        try:
            os.makedirs(os.path.dirname(fatal_log), exist_ok=True)
            cls._fatal_fd = os.open(
                fatal_log,
                os.O_WRONLY | os.O_CREAT | os.O_APPEND | getattr(os, "O_BINARY", 0),
            )
            faulthandler.enable(file=cls._fatal_fd, all_threads=True)
            atexit.register(cls._cleanup_fatal_log)
        except Exception as e:
            print(f"Faulthandler chyba: {e}", file=sys.stderr)