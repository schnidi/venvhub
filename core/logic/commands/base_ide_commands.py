#-------------------------------------------------------------------------------
# Súbor: core/logic/commands/base_ide_commands.py
# Spoločná základná trieda pre CLI dispečery editorov (VS Code, Cursor AI).
# ZÁVISLOSTI: 0 (čisté generovanie argumentov bez vedľajších efektov).
#-------------------------------------------------------------------------------

import os
from typing import Callable, Any
from core.logic.language_manager import LanguageManager


class BaseIDECommandDispatcher:
    """
    Abstraktná základná trieda pre generovanie CLI príkazov editorov rodiny VS Code.
    Generuje čistý zoznam argumentov (list[str]) pre spúšťanie a správu rozšírení.
    """

    DEFAULT_EXE_WIN: str = "code.cmd"
    DEFAULT_EXE_LIN: str = "code"
    ERR_KEY_INVALID_CMD: str = "ide_cmd_err_invalid"

    def __init__(self, custom_executable: str = None):
        fallback_exe = self.DEFAULT_EXE_WIN if os.name == "nt" else self.DEFAULT_EXE_LIN
        self.executable = custom_executable or fallback_exe

        self._commands: dict[str, Callable[..., list[str]]] = {
            "launch_project": self._build_launch_project_command,
            "launch_file": self._build_launch_file_command,
            "install_extension": self._build_install_extension_command,
            "uninstall_extension": self._build_uninstall_extension_command,
            "list_extensions": self._build_list_extensions_command,
            "version": lambda **kwargs: [self.executable, "--version"],
        }

    # =========================================================================
    # BUILDERY PRE SPÚŠŤANIE PROJEKTOV A SÚBOROV
    # =========================================================================
    def _build_launch_project_command(self, **kwargs: Any) -> list[str]:
        """Zostaví príkaz pre otvorenie celého projektu s voliteľným profilom."""
        project_path = kwargs.get("project_path", "")
        user_data_dir = kwargs.get("user_data_dir")
        extensions_dir = kwargs.get("extensions_dir")
        extra_args = kwargs.get("extra_args", [])

        cmd = [self.executable]

        # Izolácia profilu (ak je definovaná, editor si priečinok vytvorí)
        if user_data_dir:
            cmd.extend(["--user-data-dir", user_data_dir])

        if extensions_dir:
            cmd.extend(["--extensions-dir", extensions_dir])

        if extra_args:
            cmd.extend(extra_args)

        if project_path:
            cmd.append(project_path)

        return cmd

    def _build_launch_file_command(self, **kwargs: Any) -> list[str]:
        """Zostaví príkaz pre otvorenie konkrétneho súboru (voliteľne aj s číslom riadku)."""
        file_path = kwargs.get("file_path", "")
        line_number = kwargs.get("line_number")
        user_data_dir = kwargs.get("user_data_dir")
        extensions_dir = kwargs.get("extensions_dir")

        cmd = [self.executable]

        if user_data_dir:
            cmd.extend(["--user-data-dir", user_data_dir])

        if extensions_dir:
            cmd.extend(["--extensions-dir", extensions_dir])

        if line_number:
            cmd.extend(["-g", f"{file_path}:{line_number}"])
        elif file_path:
            cmd.append(file_path)

        return cmd

    # =========================================================================
    # BUILDERY PRE SPRÁVU ROZŠÍRENÍ (S PODPOROU PROFILOV)
    # =========================================================================
    def _build_install_extension_command(self, **kwargs: Any) -> list[str]:
        """Zostaví príkaz na inštaláciu rozšírenia (s voliteľným cieľovým profilom)."""
        cmd = [self.executable, "--install-extension", kwargs["extension_id"]]
        
        extensions_dir = kwargs.get("extensions_dir")
        if extensions_dir:
            cmd.extend(["--extensions-dir", extensions_dir])

        if kwargs.get("force", False):
            cmd.append("--force")

        return cmd

    def _build_uninstall_extension_command(self, **kwargs: Any) -> list[str]:
        """Zostaví príkaz na odinštalovanie rozšírenia."""
        cmd = [self.executable, "--uninstall-extension", kwargs["extension_id"]]
        
        extensions_dir = kwargs.get("extensions_dir")
        if extensions_dir:
            cmd.extend(["--extensions-dir", extensions_dir])

        return cmd

    def _build_list_extensions_command(self, **kwargs: Any) -> list[str]:
        """Zostaví príkaz pre výpis nainštalovaných rozšírení."""
        cmd = [self.executable, "--list-extensions"]
        
        extensions_dir = kwargs.get("extensions_dir")
        if extensions_dir:
            cmd.extend(["--extensions-dir", extensions_dir])

        if kwargs.get("show_versions", False):
            cmd.append("--show-versions")

        return cmd

    # =========================================================================
    # ROZHRANIE PRE VOLANIE
    # =========================================================================
    def get(self, command_key: str, **kwargs: Any) -> list[str]:
        """Vráti hotový poskladaný zoznam CLI argumentov podľa kľúča."""
        if command_key not in self._commands:
            err_msg = LanguageManager.get(
                self.ERR_KEY_INVALID_CMD,
                "Príkaz '{cmd}' neexistuje v dispečeri."
            ).format(cmd=command_key)
            raise KeyError(err_msg)

        return self._commands[command_key](**kwargs)