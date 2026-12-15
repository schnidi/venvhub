#----------------------------------------
# Súbor: core/logic/vscode_user/start_vs_code_user.py
#----------------------------------------

import os
import subprocess
from core.core_states import IDEType
from core.core_bridge import CoreBridge
from core.logic.vscode_user.sluzby.vs_code_json import VSCodeIntegration
from core.logic.commands.vscode_commands import VSCodeCommandDispatcher
from core.logic.commands.cursor_commands import CursorAICommandDispatcher
from core.logic.vscode_user.sluzby.apt_ide_logic import AptIDELogic
from core.logic.vscode_user.sluzby.ide_paths import IDEPaths
from core.logic.vscode_user.ide_state import LaunchState, IDEMessages


class VSCodeLauncher:
    """
    Univerzálna logika pre spustenie aktívneho editora (VS Code / Cursor AI).
    Využíva nízkoúrovňový slovník stavu z IDEPaths a stavové hlášky z IDEState.
    """

    @staticmethod
    def launch(core, project_path: str, venv_path: str) -> tuple[bool, str]:
        """Dynamicky spustí zvolený editor s príslušným profilom."""
        if not project_path or not os.path.exists(project_path):
            return False, IDEMessages.get(IDEMessages.ERR_PROJECT_NOT_EXIST)

        # 0. KONTROLA PRENOSNOSTI PRE VENV
        if venv_path and not CoreBridge.verify_venv_access(venv_path):
            return False, IDEMessages.get(IDEMessages.ERR_BLOCKED_PORTABILITY)

        # 1. Zosynchronizujeme predvolený Venv pre projekt
        if venv_path and os.path.exists(venv_path):
            VSCodeIntegration.set_default_interpreter(project_path, venv_path)

        active_ide = getattr(core, "active_ide", IDEType.VSCODE)
        portable_path = getattr(core, f"portable_{active_ide}_path", "")
        users_root = getattr(core, "vscode_users_root", "")
        active_user_id = core.get_active_ide_user() if hasattr(core, "get_active_ide_user") else getattr(core, "active_vscode_user", "")

        ide_key = "cursor" if str(active_ide).lower().endswith("cursor") else "vscode"

        # 2. Získanie stavového slovníka z IDEPaths
        paths_data = IDEPaths.get_paths(
            portable_path=portable_path,
            users_root=users_root,
            active_user_id=active_user_id
        )
        ide_state = paths_data.get(ide_key, {})

        # Kontrola, či binárka fyzicky existuje
        if not ide_state.get("is_ready") or ide_state.get("exe_source") == "not_found":
            ide_display_name = ide_state.get("display_name", "VS Code")
            return False, IDEMessages.get(IDEMessages.ERR_IDE_NOT_FOUND, ide_display_name)

        executable = ide_state["exe_path"]
        user_data_dir = ide_state["user_data_dir"]
        extensions_dir = ide_state["extensions_dir"]

        if extensions_dir:
            os.makedirs(extensions_dir, exist_ok=True)

        # 3. Vytvorenie dispečera s overenou binárkou podľa typu editora
        if ide_key == "cursor":
            dispatcher = CursorAICommandDispatcher(custom_executable=executable)
        else:
            dispatcher = VSCodeCommandDispatcher(custom_executable=executable)

        # 4. Blesková poistka pred spustením (kontrola rozšírení z balíčkov)
        AptIDELogic.verify_and_heal_profile_on_launch(core, venv_path, dispatcher)

        # 5. Poskladanie finálneho príkazu cez príslušný dispečer
        cmd = dispatcher.get(
            "launch_project",
            project_path=project_path,
            user_data_dir=user_data_dir,
            extensions_dir=extensions_dir
        )

        # 6. Spustenie procesu
        try:
            is_windows = (os.name == "nt")
            creationflags = 0x08000000 if is_windows else 0

            subprocess.Popen(
                cmd,
                shell=is_windows,
                creationflags=creationflags
            )
            return True, ""
        except Exception as e:
            ide_display_name = ide_state.get("display_name", "VS Code")
            return False, IDEMessages.get(IDEMessages.ERR_LAUNCH_FAILED, ide_display_name, str(e))