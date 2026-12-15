#----------------------------------------------------
# Súbor: core/logic/vscode_user/ide_state.py
# Stavový model a lokalizačné správy pre IDE subsystém.
#----------------------------------------------------

from enum import Enum
from core.logic.language_manager import LanguageManager


class ProfileState(str, Enum):
    SUCCESS = "success"
    ERR_ROOT_NOT_EXIST = "err_root_dir_not_exist"
    ERR_INVALID_ID = "err_invalid_profile_id"
    ERR_ID_EXISTS = "err_profile_id_exists"
    ERR_CREATE_PROFILE = "err_create_profile"


class LaunchState(str, Enum):
    SUCCESS = "success"
    ERR_PROJECT_NOT_EXIST = "err_project_path_not_exist"
    ERR_BLOCKED_PORTABILITY = "blocked_by_portability"
    ERR_IDE_NOT_FOUND = "err_ide_not_found"
    ERR_LAUNCH_FAILED = "err_launch_vscode"


class SyncState(str, Enum):
    OK = "OK"
    CANCELLED = "CANCELLED"
    SRC_NOT_FOUND = "SRC_NOT_FOUND"
    ERROR = "ERROR"


class IDEMessages:
    # profile_manager
    ERR_ROOT_NOT_EXIST = ("err_root_dir_not_exist", "Koreňový priečinok neexistuje.")
    ERR_INVALID_ID = ("err_invalid_profile_id", "Neplatné ID profilu.")
    ERR_ID_EXISTS = ("err_profile_id_exists", "Profil s ID '{0}' už existuje.")
    ERR_CREATE_PROFILE = ("err_create_profile", "Chyba pri vytváraní: {0}")

    # start_vs_code_user
    ERR_PROJECT_NOT_EXIST = ("err_project_path_not_exist", "Cesta k projektu neexistuje.")
    ERR_BLOCKED_PORTABILITY = ("blocked_by_portability", "Zablokované ochranou prenosnosti.")
    ERR_IDE_NOT_FOUND = ("err_ide_not_found", "Editor {0} sa nenašiel v systéme ani na prenosnom disku.")
    ERR_LAUNCH_FAILED = ("err_launch_vscode", "Nepodarilo sa spustiť {0}:\n{1}")

    # system_sync
    ERR_SYSTEM_VARS = ("err_system_vars", "❌ CHYBA: Nepodarilo sa získať systémové premenné.")
    MSG_SRC_NOT_FOUND = ("msg_system_settings_not_found", "❌ Systémové nastavenia pre {ide} neboli nájdené v: {path}")
    MSG_PROC_USER_DATA = ("msg_processing_user_data", "\n⏳ Spracovávam nastavenia (User data)...")
    MSG_PROC_EXTENSIONS = ("msg_processing_extensions", "\n⏳ Spracovávam rozšírenia (Extensions)...")
    MSG_NO_EXTENSIONS = ("msg_no_extensions_found", "ℹ️ Žiadne rozšírenia na import neboli nájdené.")
    MSG_IMPORT_SUCCESS = ("msg_import_success", "🎉 Import zo systému úspešne dokončený!")
    MSG_REMOVING_PROFILE = ("msg_removing_incomplete_profile", "🧹 Odstraňujem neúplný profil...")

    @classmethod
    def get(cls, msg_tuple: tuple[str, str], *args, **kwargs) -> str:
        """
        Získa lokalizovaný reťazec z LanguageManager podľa kľúča
        a aplikuje formátovanie argumentov.
        """
        key, default = msg_tuple
        text = LanguageManager.get(key, default)
        if args or kwargs:
            try:
                return text.format(*args, **kwargs)
            except Exception:
                return default.format(*args, **kwargs)
        return text