#----------------------------------------
# Súbor: core/logic/button/manager/actions.py
#----------------------------------------
import subprocess
import os
import tempfile
import shutil
import shlex
import psutil
from core.logic.process_registry import process_registry
from core._path import Paths
from core.logic.containers.logic.check_multi_venv import MultiVenvChecker
from core.core_bridge import CoreBridge
from core.logic.sluzby.system.os_detector import OSDetector
from core.logic.sluzby.system.os_detector_states import OSType, OSKey

CREATE_NO_WINDOW = 0x08000000
CREATE_NEW_CONSOLE = 0x00000010


class ActionHandler:

    # ==========================================================
    # --- NÍZKOÚROVŇOVÝ MOTOR (volajú ho ostatné súbory) ---
    # ==========================================================

    @staticmethod
    def _build_run_bat(project_path: str, activate_bat: str, script_to_run: str = None) -> str:
        fd, bat_path = tempfile.mkstemp(suffix=".bat", prefix="venvhub_run_")
        # --- OPRAVA PRE UNICODE/UTF-8 V NÁZVCH CESTIEB NA WINDOWSE ---
        # Používame UTF-8 s BOM (utf-8-sig) namiesto 'mbcs', aby cmd.exe správne
        # interpretoval diakritiku, medzery a špeciálne znaky v názvoch projektov/venv.
        with os.fdopen(fd, "w", encoding="utf-8-sig") as f:
            f.write("@echo off\r\n")
            f.write("chcp 65001 >nul\r\n")
            f.write(f'cd /d "{project_path}"\r\n')
            f.write(f'call "{activate_bat}"\r\n')
            if script_to_run:
                f.write(f'python "{script_to_run}"\r\n')
        return bat_path

    @staticmethod
    def _build_run_sh(project_path: str, activate_script: str, script_to_run: str = None) -> str:
        shell_name = OSDetector.get(OSKey.SHELL) or "bash"
        shell_bin = shutil.which(shell_name) or shutil.which("bash") or "/bin/sh"

        fd, sh_path = tempfile.mkstemp(suffix=".sh", prefix="venvhub_run_")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(f"#!{shell_bin}\n")
            f.write(f"cd {shlex.quote(project_path)} || exit 1\n")
            f.write(f"source {shlex.quote(activate_script)}\n")
            if script_to_run:
                f.write(f"python {shlex.quote(script_to_run)}\n")
            f.write(f"exec {shlex.quote(shell_bin)}\n")

        os.chmod(sh_path, 0o700)
        return sh_path

    @staticmethod
    def _build_linux_terminal_cmd(sh_path: str) -> list[str] | None:
        shell_bin = shutil.which(OSDetector.get(OSKey.SHELL) or "bash") or shutil.which("bash") or "bash"
        candidates = [
            ("konsole", ["konsole", "--nofork", "-e", shell_bin, sh_path]),
            ("xfce4-terminal", ["xfce4-terminal", "--disable-server", "-x", shell_bin, sh_path]),
            ("mate-terminal", ["mate-terminal", "--disable-factory", "-x", shell_bin, sh_path]),
            ("alacritty", ["alacritty", "-e", shell_bin, sh_path]),
            ("kitty", ["kitty", shell_bin, sh_path]),
            ("xterm", ["xterm", "-e", shell_bin, sh_path]),
            ("gnome-terminal", ["gnome-terminal", "--wait", "--", shell_bin, sh_path]),
            ("x-terminal-emulator", ["x-terminal-emulator", "-e", shell_bin, sh_path]),
        ]
        for exe, cmd in candidates:
            if shutil.which(exe):
                return cmd
        return None

    @staticmethod
    def start_terminal_process(project_path: str, venv_path: str, script_to_run: str):
        """Univerzálna funkcia na spustenie procesu v novom termináli."""
        if not all([project_path, venv_path, script_to_run]): return
        if not CoreBridge.verify_venv_access(venv_path): return

        process_registry.cleanup_dead_processes(venv_path)
        if process_registry.is_running(venv_path):
            print(f"PROCES IGNOROVANÝ: Proces pre {os.path.basename(venv_path)} už beží.")
            return

        os_type = OSDetector.get(OSKey.OS_TYPE)
        activate_script = Paths.get_venv_activate_bat_path(venv_path)

        if os_type == OSType.WINDOWS.value:
            bat_path = ActionHandler._build_run_bat(project_path, activate_script, script_to_run)
            cmd = f'cmd.exe /k "{bat_path}"'
            process = subprocess.Popen(cmd, creationflags=CREATE_NEW_CONSOLE)
            process_registry.register(venv_path, pid=process.pid, process_type='terminal')

        elif os_type == OSType.LINUX.value:
            sh_path = ActionHandler._build_run_sh(project_path, activate_script, script_to_run)
            cmd = ActionHandler._build_linux_terminal_cmd(sh_path)
            if not cmd:
                print("CHYBA: Nenašiel sa žiadny podporovaný terminál (xterm, konsole, gnome-terminal, ...).")
                return
            process = subprocess.Popen(cmd, cwd=project_path, start_new_session=True)
            process_registry.register(venv_path, pid=process.pid, process_type='terminal')

        elif os_type == OSType.MACOS.value:
            sh_path = ActionHandler._build_run_sh(project_path, activate_script, script_to_run)
            apple_script = (
                f'tell application "Terminal"\n'
                f'    do script {shlex.quote(sh_path)}\n'
                f'    activate\n'
                f'end tell'
            )
            subprocess.Popen(["osascript", "-e", apple_script], cwd=project_path)

    @staticmethod
    def start_silent_process(project_path: str, venv_path: str, script_to_run: str):
        """Univerzálna funkcia na spustenie procesu na pozadí."""
        if not all([project_path, venv_path, script_to_run]): return
        if not CoreBridge.verify_venv_access(venv_path): return

        process_registry.cleanup_dead_processes(venv_path)
        if process_registry.is_running(venv_path):
            print(f"PROCES IGNOROVANÝ (SILENT): Proces pre {os.path.basename(venv_path)} už beží.")
            return

        python_exe = Paths.get_venv_python_exe_path(venv_path)
        script_path = Paths.get_script_in_project_path(project_path, script_to_run)
        if not os.path.exists(script_path): return

        popen_kwargs = {"cwd": project_path}
        if OSDetector.get(OSKey.OS_TYPE) == OSType.WINDOWS.value:
            popen_kwargs["creationflags"] = CREATE_NO_WINDOW
        else:
            popen_kwargs["start_new_session"] = True

        process = subprocess.Popen([python_exe, script_path], **popen_kwargs)
        process_registry.register(venv_path, pid=process.pid, process_type='silent')

    @staticmethod
    def open_terminal_only(project_path: str, venv_path: str):
        """Univerzálna funkcia na otvorenie aktivovaného terminálu."""
        if not all([project_path, venv_path]): return
        if not CoreBridge.verify_venv_access(venv_path): return

        os_type = OSDetector.get(OSKey.OS_TYPE)
        activate_script = Paths.get_venv_activate_bat_path(venv_path)

        if os_type == OSType.WINDOWS.value:
            bat_path = ActionHandler._build_run_bat(project_path, activate_script, script_to_run=None)
            cmd = f'cmd.exe /k "{bat_path}"'
            process = subprocess.Popen(cmd, creationflags=CREATE_NEW_CONSOLE)
            process_registry.register(venv_path, pid=process.pid, process_type='terminal')

        elif os_type == OSType.LINUX.value:
            sh_path = ActionHandler._build_run_sh(project_path, activate_script, script_to_run=None)
            cmd = ActionHandler._build_linux_terminal_cmd(sh_path)
            if not cmd:
                print("CHYBA: Nenašiel sa žiadny podporovaný terminál (xterm, konsole, gnome-terminal, ...).")
                return
            process = subprocess.Popen(cmd, cwd=project_path, start_new_session=True)
            process_registry.register(venv_path, pid=process.pid, process_type='terminal')

        elif os_type == OSType.MACOS.value:
            sh_path = ActionHandler._build_run_sh(project_path, activate_script, script_to_run=None)
            apple_script = (
                f'tell application "Terminal"\n'
                f'    do script {shlex.quote(sh_path)}\n'
                f'    activate\n'
                f'end tell'
            )
            subprocess.Popen(["osascript", "-e", apple_script], cwd=project_path)

    @staticmethod
    def stop_single(venv_path):
        """Zastaví konkrétny proces podľa venv_path."""
        if venv_path:
            process_registry.kill_and_unregister(venv_path)

    # ==========================================================
    # --- VYSOKOÚROVŇOVÉ FUNKCIE (volá ich dispatcher a iní) ---
    # ==========================================================

    @staticmethod
    def run_single_terminal(core):
        """Spustí terminál pre globálne aktívny projekt."""
        ActionHandler.start_terminal_process(
            project_path=Paths.get_project_path(core.projects_root, core.active_project),
            venv_path=core.active_venv_path,
            script_to_run=core.last_script
        )

    @staticmethod
    def run_single_silent(core):
        """Spustí na pozadí globálne aktívny projekt."""
        ActionHandler.start_silent_process(
            project_path=Paths.get_project_path(core.projects_root, core.active_project),
            venv_path=core.active_venv_path,
            script_to_run=core.last_script
        )

    @staticmethod
    def stop_multiple(core, group_name):
        """Zastaví všetky procesy, ktoré patria danej skupine."""
        group_members = core.multi_groups.get(group_name, [])
        if not group_members: return

        print(f"--- Zastavujem multi-run skupinu: {group_name} ---")
        for member in group_members:
            venv_path = member.get("venv_path")
            if venv_path:
                if MultiVenvChecker.is_owner(venv_path, group_name):
                    process_registry.kill_and_unregister(venv_path)
                    MultiVenvChecker.remove_owner(venv_path)

        print(f"--- Zastavenie skupiny {group_name} dokončené ---")