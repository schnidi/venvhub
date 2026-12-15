#-------------------------------------------------------------------------------
# Súbor: core/logic/commands/vscode_commands.py
# CLI príkazový dispečer pre Visual Studio Code.
#-------------------------------------------------------------------------------

from core.logic.commands.base_ide_commands import BaseIDECommandDispatcher


class VSCodeCommandDispatcher(BaseIDECommandDispatcher):
    """
    Dispečer pre generovanie CLI príkazov editora Visual Studio Code.
    Dedič spoločnej základne BaseIDECommandDispatcher.
    """
    DEFAULT_EXE_WIN = "code.cmd"
    DEFAULT_EXE_LIN = "code"
    ERR_KEY_INVALID_CMD = "vscode_cmd_err_invalid"