#-------------------------------------------------------------------------------
# Súbor: core/logic/sluzby/security/providers/osv/osv_commands.py
# Príkazový dispečer pre binárku nástroja OSV-Scanner.
# Skladá zoznam argumentov na základe OSVCommand Enumu.
# ZÁVISLOSTI: 0 na Qt a GUI (využíva LanguageBridge pre chybové hlášky).
#-------------------------------------------------------------------------------

import os
import sys
import shlex
from typing import Callable, Any, Union
from core.logic.sluzby.language_bridge import LanguageBridge
from .osv_enum import OSVCommand, OSVFormat, OSVVerbosity


class OSVCommandDispatcher:
    """
    Dispečer pre dynamické skladanie CLI príkazov nástroja osv-scanner.
    Podporuje volanie cez Enum (OSVCommand) aj klasický reťazec.
    """

    def __init__(self, binary_path: str):
        if not binary_path or not os.path.isfile(binary_path):
            err_msg = LanguageBridge.translate(
                "osv_cmd_err_no_binary",
                "Spustiteľný súbor nástroja OSV-Scanner neexistuje: {path}"
            ).format(path=binary_path)
            raise ValueError(err_msg)

        self.binary_path = os.path.abspath(binary_path)

        # Mapa príkazov: kľúčom je buď hodnota z OSVCommand, alebo názov stringu
        self._commands: dict[str, Callable[..., list[str]]] = {
            OSVCommand.SCAN_REQUIREMENTS.value: self._build_scan_requirements,
            OSVCommand.SCAN_LOCKFILE.value: self._build_scan_lockfile,
            OSVCommand.SCAN_DIR.value: self._build_scan_dir,
            OSVCommand.VERSION.value: self._build_version,
        }

    # =========================================================================
    # INTERNÉ STAVAČE PRÍKAZOV
    # =========================================================================

    def _build_base_flags(
        self,
        offline: bool = True,
        output_format: Union[OSVFormat, str] = OSVFormat.JSON,
        verbosity: Union[OSVVerbosity, str, None] = None,
        config_path: str = "",
        all_packages: bool = False
    ) -> list[str]:
        """Zostaví spoločné základné prepínače pre všetky typy skenu."""
        flags = [self.binary_path]

        if offline:
            flags.append("--offline")

        fmt_val = output_format.value if isinstance(output_format, OSVFormat) else str(output_format)
        flags.append(f"--format={fmt_val}")

        if verbosity:
            verb_val = verbosity.value if isinstance(verbosity, OSVVerbosity) else str(verbosity)
            flags.append(f"--verbosity={verb_val}")

        if config_path and os.path.isfile(config_path):
            flags.extend(["--config", os.path.abspath(config_path)])

        if all_packages:
            flags.append("--all-packages")

        return flags

    def _build_scan_requirements(self, **kwargs: Any) -> list[str]:
        file_path = kwargs.get("file_path", "")
        if not file_path:
            raise ValueError("Parameter 'file_path' je povinný pre skenovanie requirements.")

        base = self._build_base_flags(
            offline=kwargs.get("offline", True),
            output_format=kwargs.get("format", OSVFormat.JSON),
            verbosity=kwargs.get("verbosity"),
            config_path=kwargs.get("config_path", ""),
            all_packages=kwargs.get("all_packages", False)
        )
        base.extend(["-r", os.path.abspath(file_path)])
        return base

    def _build_scan_lockfile(self, **kwargs: Any) -> list[str]:
        lock_path = kwargs.get("lock_path", "")
        if not lock_path:
            raise ValueError("Parameter 'lock_path' je povinný pre skenovanie lockfile.")

        base = self._build_base_flags(
            offline=kwargs.get("offline", True),
            output_format=kwargs.get("format", OSVFormat.JSON),
            verbosity=kwargs.get("verbosity"),
            config_path=kwargs.get("config_path", ""),
            all_packages=kwargs.get("all_packages", False)
        )
        base.extend(["-L", os.path.abspath(lock_path)])
        return base

    def _build_scan_dir(self, **kwargs: Any) -> list[str]:
        dir_path = kwargs.get("dir_path", "")
        if not dir_path:
            raise ValueError("Parameter 'dir_path' je povinný pre skenovanie priečinka.")

        base = self._build_base_flags(
            offline=kwargs.get("offline", True),
            output_format=kwargs.get("format", OSVFormat.JSON),
            verbosity=kwargs.get("verbosity"),
            config_path=kwargs.get("config_path", ""),
            all_packages=kwargs.get("all_packages", False)
        )
        base.extend(["-D", os.path.abspath(dir_path)])
        return base

    def _build_version(self, **kwargs: Any) -> list[str]:
        return [self.binary_path, "--version"]

    # =========================================================================
    # VEREJNÉ ROZHRANIE
    # =========================================================================

    def get(self, command: Union[OSVCommand, str], **kwargs: Any) -> list[str]:
        """
        Vráti poskladaný zoznam argumentov pre zadaný príkaz.
        Príklad: dispatcher.get(OSVCommand.SCAN_REQUIREMENTS, file_path="temp.txt")
        """
        cmd_key = command.value if isinstance(command, OSVCommand) else str(command)

        if cmd_key not in self._commands:
            err_msg = LanguageBridge.translate(
                "osv_cmd_err_invalid",
                "Neznámy príkaz pre OSV dispečer: '{cmd}'"
            ).format(cmd=cmd_key)
            raise KeyError(err_msg)

        # Extra CLI argumenty zadané používateľom v okne nastavení
        extra_args = kwargs.pop("extra_args", "")
        cmd = self._commands[cmd_key](**kwargs)

        if extra_args:
            tokens = shlex.split(extra_args, posix=(sys.platform != "win32"))
            cmd.extend(t.strip('"') for t in tokens)

        return cmd