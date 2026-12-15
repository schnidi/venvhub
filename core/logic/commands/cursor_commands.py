#-------------------------------------------------------------------------------
# Súbor: core/logic/commands/cursor_commands.py
# CLI príkazový dispečer pre AI editor Cursor.
#-------------------------------------------------------------------------------

from core.logic.commands.base_ide_commands import BaseIDECommandDispatcher


class CursorAICommandDispatcher(BaseIDECommandDispatcher):
    """
    Dispečer pre generovanie CLI príkazov AI editora Cursor.
    Dedič spoločnej základne BaseIDECommandDispatcher.
    """
    DEFAULT_EXE_WIN = "cursor.cmd"
    DEFAULT_EXE_LIN = "cursor"
    ERR_KEY_INVALID_CMD = "cursor_cmd_err_invalid"