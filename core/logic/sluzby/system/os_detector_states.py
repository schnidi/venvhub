#-------------------------------------------------------------------------------
# Súbor: core/logic/sluzby/system/os_detector_states.py
# Katalóg diskrétnych stavov a normalizovaných kľúčov pre detekciu operačného systému.
# ZÁVISLOSTI: 0 (Iba čistá štandardná knižnica Enum bez Qt a CoreBridge).
#-------------------------------------------------------------------------------

from enum import Enum


class OSType(str, Enum):
    """Diskrétne typy operačného systému."""
    WINDOWS = "windows"
    LINUX = "linux"
    MACOS = "macos"
    UNKNOWN = "unknown"


class OSKey(str, Enum):
    """Štandardizované kľúče pre pamäťový JSON (slovník) v OSDetector."""
    OS_TYPE = "os_type"          # Hodnota OSType (napr. "windows", "linux")
    NAME = "name"                # Čitateľný názov ("Windows", "Linux", "macOS")
    FAMILY = "family"            # Rodina OS ("nt" pre Windows, "posix" pre Unix)
    SCRIPTS_DIR = "scripts_dir"  # Názov priečinka binárok vo venv ("Scripts" / "bin")
    EXE_SUFFIX = "exe_suffix"    # Prípona binárok (".exe" / "")
    BAT_SUFFIX = "bat_suffix"    # Prípona dávkových skriptov (".bat" / "")
    SHELL = "shell"              # Predvolený interpreter príkazov ("cmd.exe" / "bash" / "zsh")