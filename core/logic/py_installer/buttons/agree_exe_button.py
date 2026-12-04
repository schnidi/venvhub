#----------------------------------------------------
# Súbor: core/logic/py_installer/buttons/agree_exe_button.py
#----------------------------------------------------

import subprocess
import os
from PyQt6.QtWidgets import QMessageBox
from PyQt6.QtCore import Qt, QThread, pyqtSignal

from core._path import Paths
from core.core_bridge import CoreBridge
from core.core_states import PackageOperationStatus
from core.logic.language_manager import LanguageManager
from windows.build_log_dialog import BuildLogDialog
from windows.progress_dialog import ProgressDialog
from windows.custom_message_box import CustomMessageBox

# --- BEZPEČNÝ IMPORT PRE UV.EXE KONTROLU ---
try:
    from core.logic.box.uv_exe_install import UVExeInstaller
    UV_INSTALLER_AVAILABLE = True
except ImportError:
    UV_INSTALLER_AVAILABLE = False


class _PackageInstallWorker(QThread):
    """
    Vlákno na pozadí, ktoré deleguje inštaláciu cez CoreBridge (AptLogic / PackageOperationsService)
    a posiela formátovaný log priamo do ProgressDialogu.
    """
    log_message = pyqtSignal(str)
    finished_status = pyqtSignal(object)

    def __init__(self, core, venv_path: str, package_name: str, parent=None):
        super().__init__(parent)
        self.core = core
        self.venv_path = venv_path
        self.package_name = package_name
        self.result_status = PackageOperationStatus.ERROR

    def run(self):
        try:
            self.result_status = CoreBridge.install_packages(
                core=self.core,
                venv_path=self.venv_path,
                packages=[self.package_name],
                log_callback=self.log_message.emit
            )
        except Exception as e:
            self.log_message.emit(f"❌ Kritická chyba pri inštalácii {self.package_name}: {e}")
            self.result_status = PackageOperationStatus.ERROR

        self.finished_status.emit(self.result_status)


class AgreeExeButtonHandler:

    @staticmethod
    def show_custom_message(parent, title, text, icon, buttons=QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No):
        """Pomocná metóda na vytvorenie bezrámového a štýlovateľného hlásenia cez CustomMessageBox."""
        dialog = CustomMessageBox(parent, title, text, icon, buttons)
        dialog.exec()
        return dialog.result

    @staticmethod
    def run(window):
        # 1. KONTROLA VYBRANÉHO SKRIPTU
        script_name = window.combo_script.currentText()
        if not script_name:
            title = LanguageManager.get("title_error", "Chyba")
            msg = LanguageManager.get("msg_no_script_selected", "Nie je vybraný žiadny spúšťací skript pre build.")
            AgreeExeButtonHandler.show_custom_message(
                window, title, msg, QMessageBox.Icon.Warning, QMessageBox.StandardButton.Ok
            )
            return

        # 2. KONTROLA VYBRANÉHO VENVU
        venv_path = window.combo_venv.currentData()
        if not venv_path:
            AgreeExeButtonHandler.show_custom_message(
                window, 
                LanguageManager.get("title_error", "Chyba"), 
                LanguageManager.get("msg_no_venv_selected", "Nie je vybraný žiadny Venv."),
                QMessageBox.Icon.Warning,
                QMessageBox.StandardButton.Ok
            )
            return
            
        python_exe = Paths.get_venv_python_exe_path(venv_path)

        # 3. KONTROLA PYINSTALLERU CEZ CORE SLUŽBY
        if not AgreeExeButtonHandler.check_pyinstaller_installed(python_exe):
            msg = LanguageManager.get(
                "msg_pyinstaller_missing", 
                "V prostredí '{0}' chýba balíček PyInstaller.\n\nChcete ho teraz nainštalovať?"
            ).format(os.path.basename(venv_path))
            
            reply = AgreeExeButtonHandler.show_custom_message(
                window, 
                LanguageManager.get("title_pyinstaller_missing", "Chýba PyInstaller"), 
                msg, 
                QMessageBox.Icon.Question
            )
            if reply == QMessageBox.StandardButton.Yes:
                if not AgreeExeButtonHandler.install_pyinstaller(window, venv_path):
                    return 
            else:
                return 

        # 4. KONTROLA A INŠTALÁCIA UV (AK JE VYŽIADANÉ)
        if hasattr(window, 'chk_pack_uv') and window.chk_pack_uv.isChecked():
            uv_present = False
            if UV_INSTALLER_AVAILABLE:
                uv_present = UVExeInstaller.is_uv_in_venv(venv_path)
            else:
                # Fallback kontrola prítomnosti uv.exe v priečinku Scripts / bin
                uv_name = "uv.exe" if os.name == 'nt' else "uv"
                uv_bin_dir = "Scripts" if os.name == 'nt' else "bin"
                uv_present = os.path.exists(os.path.join(venv_path, uv_bin_dir, uv_name))

            if not uv_present:
                msg_uv = LanguageManager.get(
                    "msg_uv_missing", 
                    "Nástroj 'uv' nie je v tomto prostredí, ale vyžiadali ste jeho pribalenie do .exe.\n\nChcete ho teraz stiahnuť a nainštalovať? (Vyžaduje internet)"
                )
                
                reply_uv = AgreeExeButtonHandler.show_custom_message(
                    window, 
                    LanguageManager.get("title_uv_missing_no_uv", "Chýba UV"), 
                    msg_uv, 
                    QMessageBox.Icon.Question
                )
                
                if reply_uv == QMessageBox.StandardButton.Yes:
                    success = AgreeExeButtonHandler.install_uv_to_venv_async(window, venv_path)
                    if not success:
                        AgreeExeButtonHandler.show_custom_message(
                            window,
                            LanguageManager.get("title_network_install_error", "Chyba siete / Inštalácie"),
                            LanguageManager.get("msg_download_uv_failed_simple", "Nepodarilo sa stiahnuť UV do Venvu. Skontrolujte pripojenie k internetu a výstupný log."),
                            QMessageBox.Icon.Critical,
                            QMessageBox.StandardButton.Ok
                        )
                        return
                else:
                    return

        # 5. GENEROVANIE A SPUSTENIE PYINSTALLER PRÍKAZU
        if hasattr(window, 'get_final_parsed_command'):
            cmd_list = window.get_final_parsed_command()
        else:
            return

        if not cmd_list:
            AgreeExeButtonHandler.show_custom_message(
                window,
                LanguageManager.get("title_error", "Chyba"),
                LanguageManager.get("msg_cmd_gen_failed", "Nepodarilo sa vygenerovať príkaz."),
                QMessageBox.Icon.Critical,
                QMessageBox.StandardButton.Ok
            )
            return

        project_name = window.combo_project.currentText()
        project_path = Paths.get_project_path(window.core.projects_root, project_name)

        # Spustenie samotného zostavenia (build okno)
        log_dialog = BuildLogDialog(window, cmd_list, project_path)
        log_dialog.exec()

    @staticmethod
    def check_pyinstaller_installed(python_exe: str) -> bool:
        """Rýchla overovacia kontrola, či je PyInstaller funkčný a importovateľný."""
        if not python_exe or not os.path.exists(python_exe):
            return False
        try:
            creation_flags = 0x08000000 if os.name == 'nt' else 0
            result = subprocess.run(
                [python_exe, "-c", "import PyInstaller"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=creation_flags
            )
            return result.returncode == 0
        except Exception:
            return False

    @classmethod
    def _run_package_install(cls, window, venv_path: str, package_name: str, title: str, message: str) -> bool:
        """
        Univerzálny spúšťač inštalácie cez novú službu CoreBridge s napojením na ProgressDialog.
        """
        progress = ProgressDialog(window)
        progress.setWindowTitle(title)
        progress.set_message(message)
        progress.set_progress_mode(indeterminate=True)

        worker = _PackageInstallWorker(window.core, venv_path, package_name)
        worker.log_message.connect(progress.add_log_message)

        # Po dokončení práce zavrieme okno progressu
        worker.finished_status.connect(lambda status: progress.accept())

        worker.start()
        progress.exec()
        worker.wait()

        # Úspech je ak služba skončila SUCCESS alebo SKIPPED (už bol prítomný)
        return worker.result_status in (PackageOperationStatus.SUCCESS, PackageOperationStatus.SKIPPED)

    @classmethod
    def install_pyinstaller(cls, window, venv_path: str) -> bool:
        """Inštalácia balíčka PyInstaller cez APT systém jadra s plným Progress logom."""
        title = LanguageManager.get("title_installing_pyinstaller", "Inštalácia PyInstaller")
        msg = LanguageManager.get("msg_installing_pyinstaller", "Sťahujem a inštalujem balíček PyInstaller do prostredia...")

        success = cls._run_package_install(window, venv_path, "pyinstaller", title, msg)
        
        python_exe = Paths.get_venv_python_exe_path(venv_path)
        is_ready = cls.check_pyinstaller_installed(python_exe)

        if not success or not is_ready:
            cls.show_custom_message(
                window,
                LanguageManager.get("title_install_error", "Chyba inštalácie"),
                LanguageManager.get("msg_install_pyinstaller_failed_simple", "Inštalácia balíčka PyInstaller zlyhala. Skontrolujte pripojenie k internetu a výstupný log."),
                QMessageBox.Icon.Critical,
                QMessageBox.StandardButton.Ok
            )
            return False
        return True

    @classmethod
    def install_uv_to_venv_async(cls, window, venv_path: str) -> bool:
        """Inštalácia balíčka UV cez APT systém jadra s plným Progress logom."""
        title = LanguageManager.get("title_installing_uv", "Inštalácia UV")
        msg = LanguageManager.get("msg_installing_uv", "Sťahujem a inštalujem inštalátor UV (Astral) do prostredia...")

        cls._run_package_install(window, venv_path, "uv", title, msg)

        # Overenie prítomnosti binárky
        if UV_INSTALLER_AVAILABLE:
            return UVExeInstaller.is_uv_in_venv(venv_path)

        uv_name = "uv.exe" if os.name == 'nt' else "uv"
        uv_bin_dir = "Scripts" if os.name == 'nt' else "bin"
        return os.path.exists(os.path.join(venv_path, uv_bin_dir, uv_name))