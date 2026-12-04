#----------------------------------------
# Súbor: core/logic/vscode_user/system_sync.py
#----------------------------------------

import os
import threading
from PyQt6.QtCore import QObject, pyqtSignal, pyqtSlot
from core.logic.sluzby.copy_del import CopyDelService
from core.logic.language_manager import LanguageManager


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
        """Thread-safe zrušenie operácie bez zásahu do Qt event loopu."""
        self._cancel_event.set()

    def _is_cancel_requested(self) -> bool:
        return self._cancel_event.is_set()

    def run(self):
        try:
            target_user_data = os.path.join(self.profile_dir, "data", "User")
            target_extensions = os.path.join(self.profile_dir, "data", "extensions")

            appdata = os.environ.get("APPDATA")
            userprofile = os.environ.get("USERPROFILE")

            if not appdata or not userprofile:
                self.log_msg.emit(
                    LanguageManager.get("err_system_vars", "❌ CHYBA: Nepodarilo sa získať systémové premenné.")
                )
                self._handle_failure({"reason": "ERROR"})
                return

            # Dynamický výber ciest podľa typu editora
            if self.ide_type == "cursor":
                sys_user_data = os.path.join(appdata, "Cursor", "User")
                sys_extensions = os.path.join(userprofile, ".cursor", "extensions")
                ide_name = "Cursor"
            else:
                sys_user_data = os.path.join(appdata, "Code", "User")
                sys_extensions = os.path.join(userprofile, ".vscode", "extensions")
                ide_name = "VS Code"

            # Kontrola existencie zdrojových priečinkov
            if not os.path.exists(sys_user_data):
                err_msg = LanguageManager.get(
                    "msg_system_settings_not_found",
                    "❌ Systémové nastavenia pre {ide} neboli nájdené v: {path}",
                ).format(ide=ide_name, path=sys_user_data)
                self.log_msg.emit(err_msg)
                self._handle_failure({"reason": "SRC_NOT_FOUND"})
                return

            if self._is_cancel_requested():
                self._handle_failure({"reason": "CANCELLED"})
                return

            # 1. User Data
            self.log_msg.emit(
                LanguageManager.get("msg_processing_user_data", "\n⏳ Spracovávam nastavenia (User data)...")
            )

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
                self._handle_failure({"reason": "CANCELLED"})
                return

            # 2. Extensions (iba ak existujú)
            if os.path.exists(sys_extensions):
                self.log_msg.emit(
                    LanguageManager.get("msg_processing_extensions", "\n⏳ Spracovávam rozšírenia (Extensions)...")
                )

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
                self.log_msg.emit(
                    LanguageManager.get("msg_no_extensions_found", "ℹ️ Žiadne rozšírenia na import neboli nájdené.")
                )

            # Úspešné ukončenie
            self.log_msg.emit(
                LanguageManager.get("msg_import_success", "🎉 Import zo systému úspešne dokončený!")
            )
            self.finished.emit(True, "OK")

        except Exception as e:
            self.log_msg.emit(f"❌ CHYBA: {e}")
            self._handle_failure({"reason": "ERROR"})

    def _handle_failure(self, result: dict):
        reason = result.get("reason", "UNKNOWN_ERROR")
        if reason == "CANCELLED":
            if self.is_new_profile:
                self.log_msg.emit(
                    LanguageManager.get("msg_removing_incomplete_profile", "🧹 Odstraňujem neúplný profil...")
                )
                CopyDelService.safe_delete_with_progress(self.profile_dir)
            self.finished.emit(False, "CANCELLED")
        else:
            if self.is_new_profile:
                CopyDelService.safe_delete_with_progress(self.profile_dir)
            self.finished.emit(False, reason)