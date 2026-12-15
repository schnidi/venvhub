#----------------------------------------
# Súbor: core/logic/vscode_user/profile_manager.py
#----------------------------------------

import os
import json
import re
from PyQt6.QtCore import QObject, pyqtSignal
from core.logic.sluzby.copy_del import CopyDelService
from core.logic.vscode_user.sluzby.ide_paths import IDEPaths
from core.logic.vscode_user.ide_state import ProfileState, IDEMessages


class ProfileDeleteWorker(QObject):
    log_msg = pyqtSignal(str)
    progress_percent = pyqtSignal(int)
    finished = pyqtSignal(bool, str)

    def __init__(self, target_dir: str):
        super().__init__()
        self.target_dir = target_dir

    def run(self):
        result = CopyDelService.safe_delete_with_progress(
            target_path=self.target_dir,
            log_func=self.log_msg.emit,
            progress_func=self.progress_percent.emit
        )
        self.finished.emit(result["success"], result.get("error", ""))


class VSCodeProfileManager:
    @staticmethod
    def get_profiles(root_path: str) -> list[dict]:
        profiles = []
        if not root_path or not os.path.exists(root_path):
            return profiles

        for item in os.listdir(root_path):
            profile_dir = os.path.join(root_path, item)
            if os.path.isdir(profile_dir):
                subdirs = IDEPaths.get_profile_subdirs(profile_dir)
                meta_path = subdirs["meta_path"]
                display_name = item 
                if os.path.exists(meta_path):
                    try:
                        with open(meta_path, 'r', encoding='utf-8') as f:
                            meta = json.load(f)
                            display_name = meta.get("display_name", item)
                    except Exception:
                        pass
                
                profiles.append({"id": item, "display_name": display_name, "path": profile_dir})
        return sorted(profiles, key=lambda x: x["id"].lower())

    @staticmethod
    def create_profile(root_path: str, user_id: str, display_name: str) -> dict:
        if not root_path or not os.path.exists(root_path):
            return {
                "success": False,
                "state": ProfileState.ERR_ROOT_NOT_EXIST.value,
                "error": IDEMessages.get(IDEMessages.ERR_ROOT_NOT_EXIST)
            }

        safe_id = re.sub(r'[^a-zA-Z0-9_\-]', '', user_id.strip())
        if not safe_id:
            return {
                "success": False,
                "state": ProfileState.ERR_INVALID_ID.value,
                "error": IDEMessages.get(IDEMessages.ERR_INVALID_ID)
            }

        profile_dir = os.path.join(root_path, safe_id)
        if os.path.exists(profile_dir):
            return {
                "success": False,
                "state": ProfileState.ERR_ID_EXISTS.value,
                "error": IDEMessages.get(IDEMessages.ERR_ID_EXISTS, safe_id)
            }

        subdirs = IDEPaths.get_profile_subdirs(profile_dir)
        try:
            os.makedirs(profile_dir)
            os.makedirs(subdirs["user_data_dir"])
            os.makedirs(subdirs["extensions_dir"])

            with open(subdirs["meta_path"], 'w', encoding='utf-8') as f:
                json.dump({"display_name": display_name.strip() or safe_id}, f, ensure_ascii=False, indent=4)

            return {
                "success": True,
                "state": ProfileState.SUCCESS.value,
                "id": safe_id,
                "path": profile_dir
            }
        except Exception as e:
            return {
                "success": False,
                "state": ProfileState.ERR_CREATE_PROFILE.value,
                "error": IDEMessages.get(IDEMessages.ERR_CREATE_PROFILE, str(e))
            }

    @staticmethod
    def get_ide_profiles_dir(root_path: str, ide_type: str = "vscode") -> str:
        """Vráti cestu k priečinku profilov pre konkrétne IDE."""
        return IDEPaths.get_ide_profiles_dir(root_path, ide_type)

    @staticmethod
    def delete_profile(root_path: str, user_id: str) -> dict:
        profile_dir = os.path.join(root_path, user_id)
        return CopyDelService.safe_delete_with_progress(profile_dir)