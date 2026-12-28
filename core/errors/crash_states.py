"""
Súbor: core/errors/crash_states.py
Čisté definície stavov, konštánt a dátového modelu bez aplikačnej logiky.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import IntEnum

ENV_STATE_FILE = "VENVHUB_CRASH_STATE_FILE"
ENV_FATAL_LOG = "VENVHUB_CRASH_FATAL_LOG"


class CrashState(IntEnum):
    OK = 0
    INTERRUPTED = 1

    PYTHON_EXCEPTION = 10
    THREAD_EXCEPTION = 11
    UNRAISABLE_EXCEPTION = 12
    SYSTEM_EXIT_ERROR = 13

    NATIVE_CRASH = 20

    ABNORMAL_EXIT = 30
    WATCHDOG_LAUNCH_FAILED = 40


WIN_NTSTATUS_MAP: dict[int, tuple[CrashState, str]] = {
    0xC0000005: (CrashState.NATIVE_CRASH, "STATUS_ACCESS_VIOLATION"),
    0xC00000FD: (CrashState.NATIVE_CRASH, "STATUS_STACK_OVERFLOW"),
    0xC0000409: (CrashState.NATIVE_CRASH, "STATUS_STACK_BUFFER_OVERRUN"),
    0xC0000094: (CrashState.NATIVE_CRASH, "STATUS_INTEGER_DIVIDE_BY_ZERO"),
    0xC000001D: (CrashState.NATIVE_CRASH, "STATUS_ILLEGAL_INSTRUCTION"),
    0xC0000374: (CrashState.NATIVE_CRASH, "STATUS_HEAP_CORRUPTION"),
    0xC0000008: (CrashState.NATIVE_CRASH, "STATUS_INVALID_HANDLE"),
    0x80000003: (CrashState.NATIVE_CRASH, "STATUS_BREAKPOINT"),
    0xE06D7363: (CrashState.NATIVE_CRASH, "MSVC_CPP_EXCEPTION"),
    0xC000013A: (CrashState.INTERRUPTED, "STATUS_CONTROL_C_EXIT"),
    0x40010004: (CrashState.INTERRUPTED, "DBG_TERMINATE_PROCESS"),
}

POSIX_FATAL_SIGNALS: frozenset[str] = frozenset({
    "SIGSEGV", "SIGABRT", "SIGFPE", "SIGILL", "SIGBUS", "SIGSYS", "SIGTRAP"
})

POSIX_INTERRUPT_SIGNALS: frozenset[str] = frozenset({
    "SIGINT", "SIGTERM", "SIGHUP", "SIGQUIT"
})


@dataclass
class CrashPayload:
    report_id: str = ""
    state: int = int(CrashState.OK)
    state_name: str = "OK"
    timestamp: str = ""
    pid: int = 0
    thread_name: str = ""
    crash_file: str = ""
    crash_line: int = 0
    crash_func: str = ""
    crash_code: str = ""
    exc_type: str = ""
    exc_value: str = ""
    exit_code: int | None = None
    exit_desc: str = ""
    os_info: str = ""
    python_version: str = ""
    uptime_sec: float = 0.0
    detailed_traceback: str = ""
    all_threads_dump: str = ""
    native_dump: str = ""
    console_tail: list[str] = field(default_factory=list)
    secondary_errors: list[str] = field(default_factory=list)