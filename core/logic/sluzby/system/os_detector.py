#-------------------------------------------------------------------------------
# Súbor: core/logic/sluzby/system/os_detector.py
# Nízkoúrovňový detektor operačného systému s pamäťovým JSON-om (0 ms).
# Ukladá stav priamo do RAM bez potreby CoreBridge, Qt či behu na pozadí.
# ZÁVISLOSTI: 0 (Iba sys, os a vlastné os_detector_states).
#-------------------------------------------------------------------------------

import sys
import os
from typing import Any
from core.logic.sluzby.system.os_detector_states import OSType, OSKey


class OSDetector:
    """
    Statický pamäťový detektor operačného systému.
    Pri štarte raz vyhodnotí systém a celú konfiguráciu drží v pamäťovom JSON-e.
    """

    # Pamäťový JSON (slovník) držaný priamo v RAM
    _state: dict[str, str] = {}
    _os_type: OSType = OSType.UNKNOWN
    _is_detected: bool = False

    @classmethod
    def detect(cls) -> dict[str, str]:
        """
        Zistí operačný systém priamo z nízkoúrovňových C premenných interpretera (sys.platform, os.name).
        Okamžite naplní pamäťový JSON a vráti ho.
        """
        platform_str = sys.platform.lower()

        if platform_str.startswith("win") or os.name == "nt":
            os_type = OSType.WINDOWS
            name = "Windows"
            family = "nt"
            scripts_dir = "Scripts"
            exe_suffix = ".exe"
            bat_suffix = ".bat"
            shell = "cmd.exe"

        elif platform_str.startswith("linux"):
            os_type = OSType.LINUX
            name = "Linux"
            family = "posix"
            scripts_dir = "bin"
            exe_suffix = ""
            bat_suffix = ""
            shell = "bash"

        elif platform_str == "darwin":
            os_type = OSType.MACOS
            name = "macOS"
            family = "posix"
            scripts_dir = "bin"
            exe_suffix = ""
            bat_suffix = ""
            shell = "zsh"

        else:
            os_type = OSType.UNKNOWN
            name = platform_str
            family = os.name
            scripts_dir = "bin"
            exe_suffix = ""
            bat_suffix = ""
            shell = "sh"

        cls._os_type = os_type
        cls._state = {
            OSKey.OS_TYPE.value: os_type.value,
            OSKey.NAME.value: name,
            OSKey.FAMILY.value: family,
            OSKey.SCRIPTS_DIR.value: scripts_dir,
            OSKey.EXE_SUFFIX.value: exe_suffix,
            OSKey.BAT_SUFFIX.value: bat_suffix,
            OSKey.SHELL.value: shell,
        }
        cls._is_detected = True

        return dict(cls._state)

    @classmethod
    def get_state(cls) -> dict[str, str]:
        """Vráti kompletný pamäťový JSON (slovník) so všetkými kľúčmi."""
        if not cls._is_detected:
            cls.detect()
        return dict(cls._state)

    @classmethod
    def get_type(cls) -> OSType:
        """Vráti diskrétny stav operačného systému (OSType Enum)."""
        if not cls._is_detected:
            cls.detect()
        return cls._os_type

    @classmethod
    def get(cls, key: OSKey | str, default: Any = "") -> str:
        """
        Vráti konkrétnu hodnotu z pamäťového JSON-u podľa kľúča (OSKey Enum alebo str).
        Príklad: OSDetector.get(OSKey.SCRIPTS_DIR) -> "Scripts" alebo "bin"
        """
        if not cls._is_detected:
            cls.detect()
        key_str = key.value if isinstance(key, OSKey) else str(key)
        return cls._state.get(key_str, default)