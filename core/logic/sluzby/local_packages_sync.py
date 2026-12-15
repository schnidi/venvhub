#----------------------------------------
# Súbor: core/logic/sluzby/local_packages_sync.py
#----------------------------------------

import os
import json
from core._path import Paths
from core.logic.vscode_user.sluzby.vs_code_json import VSCodeIntegration


class LocalPackagesSyncService:
    """
    Centrálna služba, ktorá zistí, aké lokálne balíčky sú pripojené
    do aktuálneho Venvu (čítaním venvhub.json) a následne
    tieto cesty synchronizuje s VS Code a Cursor AI (settings.json, tasks, keybindings).
    Plne multiplatformový pre Windows aj Linux.
    """

    @staticmethod
    def _find_site_packages_dir(venv_path: str) -> str | None:
        """
        Multiplatformové nájdenie site-packages.
        Windows: venv/Lib/site-packages
        Linux:   venv/lib/python3.x/site-packages alebo venv/lib/site-packages
        """
        if not venv_path or not os.path.exists(venv_path):
            return None

        # 1. Windows štandard
        win_path = os.path.join(venv_path, "Lib", "site-packages")
        if os.path.exists(win_path):
            return win_path

        # 2. Priamy lib/site-packages
        direct_lib = os.path.join(venv_path, "lib", "site-packages")
        if os.path.exists(direct_lib):
            return direct_lib

        # 3. Linux/POSIX štandard: lib/python3.X/site-packages
        lib_dir = os.path.join(venv_path, "lib")
        if os.path.exists(lib_dir):
            try:
                for entry in os.listdir(lib_dir):
                    if entry.startswith("python"):
                        candidate = os.path.join(lib_dir, entry, "site-packages")
                        if os.path.exists(candidate):
                            return candidate
            except OSError:
                pass

        return None

    @staticmethod
    def sync_venv_to_vscode(core, venv_path: str):
        if not core.active_project or not venv_path:
            return

        project_path = Paths.get_project_path(core.projects_root, core.active_project)

        # 1. Multiplatformové hľadanie venvhub.json v danom Venve
        site_packages_dir = LocalPackagesSyncService._find_site_packages_dir(venv_path)
        json_file = os.path.join(site_packages_dir, "venvhub.json") if site_packages_dir else ""

        target_paths = []

        # 2. Ak existuje, prečítame prepojené cesty
        if json_file and os.path.exists(json_file):
            try:
                with open(json_file, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                    # Zoberieme len reálne cesty k balíčkom
                    target_paths = list(data.values())
            except Exception as e:
                print(f"[LocalPackagesSync] Chyba pri čítaní {json_file}: {e}")

        # 3. Bezpečné získanie koreňa lokálnych balíčkov
        local_root = getattr(core, 'local_packages_root', '')

        # 4. Synchronizácia s IDE (VS Code aj Cursor)
        try:
            # Synchronizácia Python ciest (settings.json)
            VSCodeIntegration.sync_local_packages(
                project_path=project_path,
                selected_paths=target_paths,
                local_packages_root=local_root
            )
            
            # Synchronizácia úloh a skratiek (tasks.json a keybindings.json)
            VSCodeIntegration.sync_vscode_tasks_and_keybindings(
                project_path=project_path,
                selected_paths=target_paths,
                local_packages_root=local_root,
                log_callback=print
            )
            
        except Exception as e:
            print(f"[LocalPackagesSync] Chyba pri synchronizácii s IDE: {e}")