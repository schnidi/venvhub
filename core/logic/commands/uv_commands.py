#-------------------------------------------------------------------------------
# Súbor: core/logic/commands/uv_commands.py
# Príkazový dispečer pre balíčkovací manažér UV (Astral).
# ZÁVISLOSTI: 0 na CoreBridge (používa LanguageBridge a priamu detekciu cesty)
#-------------------------------------------------------------------------------

from typing import Callable, Any
import os
import stat
import shutil
import subprocess

from core._path import Paths
from core.logic.sluzby.language_bridge import LanguageBridge
from core.logic.sluzby.venv.uv_detector import UVDetector
from core.logic.sluzby.system.os_detector import OSDetector
from core.logic.sluzby.system.os_detector_states import OSType


class UvCommandDispatcher:
    """
    Dispečer príkazov pre 'uv pip'.
    Dynamicky skladá CLI príkazy s parametrom '--python' smerujúcim na vybraný interpreter.
    Proaktívne zabezpečuje integritu cache na Linuxe bez zásahu do AptLogic.
    """

    def __init__(self, venv_path: str):
        python_exe_path = Paths.get_venv_python_exe_path(venv_path)
        if not venv_path or not os.path.exists(python_exe_path):
            err_msg = LanguageBridge.translate(
                "uv_cmd_err_no_python", "Cesta k python.exe neexistuje: {path}"
            ).format(path=python_exe_path)
            raise ValueError(err_msg)
            
        self.python_exe = python_exe_path
        
        # 1. Zistenie cesty k UV cez nízkoúrovňový UVDetector
        detected_uv = UVDetector.get_uv_path(self.python_exe)
        if detected_uv and os.path.exists(detected_uv):
            self.uv_exe = os.path.normpath(detected_uv)
        else:
            uv_candidate = os.path.join(venv_path, Paths.VENV_SCRIPTS_DIR_NAME, "uv.exe" if os.name == 'nt' else "uv")
            if os.path.exists(uv_candidate):
                self.uv_exe = os.path.normpath(uv_candidate)
            else:
                self.uv_exe = shutil.which("uv.exe" if os.name == 'nt' else "uv") or "uv"
        
        # 2. Proaktívna kontrola cache na Linuxe (0 ms na Windows, žiadne hádanie ciest)
        self._ensure_linux_cache_healthy()

        # 3. Bázy príkazov
        self.uv_base = [self.uv_exe, "pip"]
        self.python_arg = ["--python", self.python_exe]
        self.base_pip = [self.python_exe, "-m", "pip"]
        
        self._commands: dict[str, Callable[..., list[str]]] = {
            "install": lambda **kwargs: 
                self.uv_base + ["install"] + [kwargs['package_name']] + self.python_arg,
            
            "install_specific": lambda **kwargs: 
                self.uv_base + ["install"] + [f"{kwargs['package_name']}=={kwargs['version']}"] + self.python_arg,

            "install_multiple_exact": lambda **kwargs: 
                self.uv_base + ["install"] + kwargs['packages'] + self.python_arg,

            "uninstall": lambda **kwargs: 
                self.uv_base + ["uninstall"] + [kwargs['package_name']] + self.python_arg,

            "upgrade": lambda **kwargs: 
                self.uv_base + ["install", "--upgrade"] + [kwargs['package_name']] + self.python_arg,

            "upgrade_multiple": lambda **kwargs: 
                self.uv_base + ["install", "--upgrade"] + kwargs['packages'] + self.python_arg,
            
            "upgrade_pip": lambda **kwargs: 
                self.uv_base + ["install", "--upgrade", "pip"] + self.python_arg,

            "install_requirements": lambda **kwargs: 
                self.uv_base + ["install", "-r", Paths.get_requirements_txt_path(kwargs['project_root'])] + self.python_arg,
            
            "install_req_file": lambda **kwargs: 
                self.uv_base + ["install", "-r", kwargs['file_path']] + self.python_arg,
                
            "install_editable": lambda **kwargs: 
                self.uv_base + ["install", "-e", kwargs['path']] + self.python_arg,

            "freeze": lambda **kwargs: 
                self.uv_base + ["freeze"] + self.python_arg,

            "list": lambda **kwargs: 
                self.uv_base + ["list"] + self.python_arg,

            "list_json": lambda **kwargs: 
                self.uv_base + ["list", "--format=json"] + self.python_arg,

            "list_editable_json": lambda **kwargs: 
                self.uv_base + ["list", "--editable", "--format=json"] + self.python_arg,

            "list_outdated": lambda **kwargs: 
                self.uv_base + ["list", "--outdated"] + self.python_arg,

            "list_outdated_json": lambda **kwargs: 
                self.uv_base + ["list", "--outdated", "--format=json"] + self.python_arg,
                
            "show": lambda **kwargs: 
                self.uv_base + ["show"] + [kwargs['package_name']] + self.python_arg,

            "search": lambda **kwargs: 
                ["echo", LanguageBridge.translate("uv_cmd_no_search", "UV nepodporuje 'search'.")],
            
            "check": lambda **kwargs: 
                self.uv_base + ["check"] + self.python_arg,

            "show_multiple": lambda **kwargs: 
                self.uv_base + ["show"] + kwargs['packages'] + self.python_arg,

            "uninstall_multiple": lambda **kwargs: 
                self.uv_base + ["uninstall"] + kwargs['packages'] + self.python_arg,

            "compile_hashes": lambda **kwargs: 
                self.uv_base + ["compile", kwargs['src_file'], "--generate-hashes", "-o", kwargs['dst_file']] + self.python_arg,

            # Natívne príkazy pre UV cache
            "clean_cache": lambda **kwargs: 
                [self.uv_exe, "cache", "clean"] + ([kwargs['package_name']] if kwargs.get('package_name') else []),

            "prune_cache": lambda **kwargs: 
                [self.uv_exe, "cache", "prune"],

            "cache_dir": lambda **kwargs: 
                [self.uv_exe, "cache", "dir"],
        }

    def _ensure_linux_cache_healthy(self) -> None:
        """
        Proaktívne overí a opraví práva v cache na Linuxe.
        Používa priamo binárku uv na zistenie cesty k cache (0 hádania).
        Odstraňuje stav '--w-------' a nastavuje korektný režim na čítanie pre vlastníka.
        """
        if OSDetector.get_type() != OSType.LINUX:
            return

        try:
            CREATE_NO_WINDOW = 0x08000000 if os.name == 'nt' else 0
            res = subprocess.run(
                [self.uv_exe, "cache", "dir"],
                capture_output=True,
                text=True,
                timeout=2.0,
                creationflags=CREATE_NO_WINDOW
            )
            if res.returncode != 0 or not res.stdout.strip():
                return

            cache_dir = res.stdout.strip()
            archive_dir = os.path.join(cache_dir, "archive-v0")
            target_scan = archive_dir if os.path.isdir(archive_dir) else cache_dir

            if not os.path.isdir(target_scan):
                return

            # Prejdeme archívy v cache a uistíme sa, že vlastník má práva na čítanie aj zápis
            for root, dirs, files in os.walk(target_scan):
                for d in dirs:
                    p = os.path.join(root, d)
                    try:
                        os.chmod(p, os.stat(p).st_mode | stat.S_IRUSR | stat.S_IWUSR | stat.S_IXUSR)
                    except OSError:
                        pass
                for f in files:
                    p = os.path.join(root, f)
                    try:
                        st = os.stat(p)
                        if not (st.st_mode & stat.S_IRUSR):
                            os.chmod(p, st.st_mode | stat.S_IRUSR | stat.S_IWUSR)
                    except OSError:
                        pass

        except Exception:
            # Ak by čokoľvek zlyhalo, záchranná brzda je natívne prečistenie cez uv
            try:
                subprocess.run([self.uv_exe, "cache", "clean"], capture_output=True, timeout=3.0)
            except Exception:
                pass

    def get(self, command_key: str, **kwargs: Any) -> list[str]:
        if command_key not in self._commands:
            err_msg = LanguageBridge.translate(
                "uv_cmd_err_invalid", "Príkaz '{cmd}' neexistuje."
            ).format(cmd=command_key)
            raise KeyError(err_msg)
        return self._commands[command_key](**kwargs)
