#----------------------------------------------------
# Súbor: core/logic/vscode_user/system_sync.py
# Bezpečný asynchrónny import systémového profilu IDE.
# Plne multiplatformový cez IDEPaths (Linux aj Windows).
#----------------------------------------------------

import os
import threading
from PyQt6.QtCore import QObject, pyqtSignal, pyqtSlot

from core.logic.sluzby.copy_del import CopyDelService
from core.logic.vscode_user.sluzby.ide_paths import IDEPaths
from core.logic.vscode_user.ide_state import SyncState, IDEMessages


class SystemSyncWorker(QObject):
    log_msg = pyqtSignal(str)
    progress_percent = pyqtSignal(int)
    finished = pyqtSignal(bool, str)

    def __init__(self, profile_dir: str, is_new_profile: bool = False, ide_type: str = "vscode"):
        super().__init__(None)
        self.profile_dir = profile_dir
        self.is_new_profile = is_new_profile
        self.ide_type = ide_type  # 'vscode' alebo 'cursor'
        self._cancel_event = threading.Event()

    @property
    def _is_cancelled(self) -> bool:
        return self._cancel_event.is_set()

    @_is_cancelled.setter
    def _is_cancelled(self, value: bool):
        if value:
            self._cancel_event.set()
        else:
            self._cancel_event.clear()

    @pyqtSlot()
    def cancel(self):
        """Thread-safe zrušenie operácie."""
        self._cancel_event.set()

    def _is_cancel_requested(self) -> bool:
        return self._cancel_event.is_set()

    def run(self):
        try:
            # 1. Cieľové cesty profilu získané cez zjednotený IDEPaths
            subdirs = IDEPaths.get_profile_subdirs(self.profile_dir)
            target_user_data = subdirs["user_data_dir"]
            target_extensions = subdirs["extensions_dir"]

            # 2. Získanie systémových ciest cez IDEPaths (funguje na Linuxe aj Windows)
            ide_key = "cursor" if str(self.ide_type).lower().endswith("cursor") else "vscode"
            paths_data = IDEPaths.get_paths()
            ide_info = paths_data.get(ide_key, {})

            sys_user_data = ide_info.get("system_user_data_dir")
            sys_extensions = ide_info.get("system_extensions_dir")
            ide_name = ide_info.get("display_name", "VS Code")

            if not sys_user_data:
                self.log_msg.emit(IDEMessages.get(IDEMessages.ERR_SYSTEM_VARS))
                self._handle_failure({"reason": SyncState.ERROR.value})
                return

            # Kontrola fyzickej existencie systémových nastavení na disku
            if not os.path.exists(sys_user_data):
                err_msg = IDEMessages.get(
                    IDEMessages.MSG_SRC_NOT_FOUND,
                    ide=ide_name,
                    path=sys_user_data
                )
                self.log_msg.emit(err_msg)
                self._handle_failure({"reason": SyncState.SRC_NOT_FOUND.value})
                return

            if self._is_cancel_requested():
                self._handle_failure({"reason": SyncState.CANCELLED.value})
                return

            # 3. Kopírovanie User Data (nastavenia, kľúčové skratky, snippets)
            self.log_msg.emit(IDEMessages.get(IDEMessages.MSG_PROC_USER_DATA))

            res_user = CopyDelService.safe_copy_with_rollback(
                src_path=sys_user_data,
                dst_path=target_user_data,
                is_cancelled_func=self._is_cancel_requested,
                log_func=self.log_msg.emit,
                progress_func=self.progress_percent.emit,
                delete_full_dst_on_rollback=True,
            )

            if not res_user.get("success"):
                self._handle_failure(res_user)
                return

            if self._is_cancel_requested():
                self._handle_failure({"reason": SyncState.CANCELLED.value})
                return

            # 4. Kopírovanie Extensions (ak v systéme existujú)
            if sys_extensions and os.path.exists(sys_extensions):
                self.log_msg.emit(IDEMessages.get(IDEMessages.MSG_PROC_EXTENSIONS))

                res_ext = CopyDelService.safe_copy_with_rollback(
                    src_path=sys_extensions,
                    dst_path=target_extensions,
                    is_cancelled_func=self._is_cancel_requested,
                    log_func=self.log_msg.emit,
                    progress_func=self.progress_percent.emit,
                    delete_full_dst_on_rollback=True,
                )

                if not res_ext.get("success"):
                    self._handle_failure(res_ext)
                    return
            else:
                self.log_msg.emit(IDEMessages.get(IDEMessages.MSG_NO_EXTENSIONS))

            # 5. Úspešné dokončenie
            self.log_msg.emit(IDEMessages.get(IDEMessages.MSG_IMPORT_SUCCESS))
            self.finished.emit(True, SyncState.OK.value)

        except Exception as e:
            self.log_msg.emit(f"❌ CHYBA: {e}")
            self._handle_failure({"reason": SyncState.ERROR.value})

    def _handle_failure(self, result: dict):
        reason = result.get("reason", SyncState.ERROR.value)
        if reason == SyncState.CANCELLED.value:
            if self.is_new_profile:
                self.log_msg.emit(IDEMessages.get(IDEMessages.MSG_REMOVING_PROFILE))
                CopyDelService.safe_delete_with_progress(self.profile_dir)
            self.finished.emit(False, SyncState.CANCELLED.value)
        else:
            if self.is_new_profile:
                CopyDelService.safe_delete_with_progress(self.profile_dir)
            self.finished.emit(False, reason)
