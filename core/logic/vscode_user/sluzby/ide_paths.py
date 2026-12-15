#----------------------------------------------------
# Súbor: core/logic/vscode_user/sluzby/ide_paths.py
# Nízkoúrovňová služba pre detekciu ciest na disku.
# Napojená striktne na pamäťový JSON OSDetector.
# ŽIADNE FALLBACKY: Buď nájde platný OS stav v RAM, alebo spadne.
#----------------------------------------------------

import os
import shutil

from core.logic.sluzby.system.os_detector import OSDetector
from core.logic.sluzby.system.os_detector_states import OSType, OSKey


class IDEPaths:
    """
    Čistý nízkoúrovňový detektor ciest pre editory VS Code a Cursor AI.
    Plní kontrakt: na vstupe berie parametre od jadra, na výstupe dáva kompletný stavový slovník ciest.
    """

    CANDIDATES_WIN = {
        "vscode": ["code.cmd", "code.exe", "Code.exe"],
        "cursor": ["cursor.cmd", "cursor.exe", "Cursor.exe"]
    }

    CANDIDATES_LIN = {
        "vscode": ["code"],
        "cursor": ["cursor", "Cursor"]
    }

    # =========================================================================
    # SEKCIA 1: STRIKTNÁ OS DETEKCIA (CEZ OSDetector, 0 FALLBACKOV)
    # =========================================================================
    @staticmethod
    def resolve_os(target_os: str | OSType | None = None) -> OSType:
        """
        Získa typ OS výhradne z pamäťového JSON-u OSDetector alebo zo zadaného parametra.
        ŽIADEN FALLBACK na os.name! Ak stav v pamäti neexistuje alebo nie je platný, vyhodí výnimku.
        """
        if target_os is not None:
            if isinstance(target_os, OSType):
                if target_os == OSType.UNKNOWN:
                    raise RuntimeError("[IDEPaths] Kritická chyba: Zadaný cieľový OS je OSType.UNKNOWN.")
                return target_os

            val = str(target_os).strip().lower()
            if val in ("windows", "win", "nt"):
                return OSType.WINDOWS
            elif val in ("linux", "lin", "posix"):
                return OSType.LINUX
            elif val in ("macos", "darwin", "mac"):
                return OSType.MACOS

            raise RuntimeError(f"[IDEPaths] Kritická chyba: Neplatný alebo nepodporovaný cieľový OS: '{target_os}'")

        # Čítanie priamo z pamäťového stavu v RAM
        os_type = OSDetector.get_type()
        if os_type == OSType.UNKNOWN:
            raise RuntimeError(
                "[IDEPaths] Kritická chyba: OSDetector nemá inicializované JSON dáta v pamäti "
                "alebo systém nebol rozpoznaný (OSType.UNKNOWN). Aplikácia nemôže pokračovať."
            )

        return os_type

    @classmethod
    def _get_candidates(cls, ide_key: str, current_os: OSType) -> list[str]:
        if current_os == OSType.WINDOWS:
            return cls.CANDIDATES_WIN.get(ide_key, [])
        elif current_os in (OSType.LINUX, OSType.MACOS):
            return cls.CANDIDATES_LIN.get(ide_key, [])
        
        raise RuntimeError(f"[IDEPaths] Neznámy typ OS pre kandidátov binárok: {current_os}")

    # =========================================================================
    # SEKCIA 2: DETEKCIA EXECUTABLE (PORTABLE / WINDOWS / LINUX)
    # =========================================================================
    @staticmethod
    def find_executable_in_dir(directory: str, candidates: list[str]) -> str | None:
        """Vyhľadá binárku v koreni, bin/ alebo resources/app/bin/ zadaného priečinka."""
        if not directory or not os.path.exists(directory):
            return None

        subdirs = ["", "bin", os.path.join("resources", "app", "bin")]
        for sub in subdirs:
            base_dir = os.path.join(directory, sub) if sub else directory
            for cand in candidates:
                cand_path = os.path.join(base_dir, cand)
                if os.path.isfile(cand_path):
                    return os.path.normpath(cand_path)

        return None

    @classmethod
    def _find_system_executable_win(cls, key: str, candidates: list[str]) -> str | None:
        # 1. Systémová PATH
        for cand in candidates:
            found = shutil.which(cand)
            if found and os.path.isfile(found):
                return os.path.normpath(found)

        # 2. Register: App Paths
        reg_exe = "Cursor.exe" if key == "cursor" else "Code.exe"
        reg_path = cls._check_registry_app_paths(reg_exe)
        if reg_path and os.path.exists(reg_path):
            parent = os.path.dirname(reg_path)
            found = cls.find_executable_in_dir(parent, candidates)
            if found:
                return found
            if os.path.isfile(reg_path):
                return os.path.normpath(reg_path)

        # 3. Register: Uninstall sekcia
        reg_search_name = "Cursor" if key == "cursor" else "Visual Studio Code"
        reg_cli_name = "cursor.cmd" if key == "cursor" else "code.cmd"
        reg_uninstall = cls._check_registry_uninstall(reg_search_name, reg_cli_name)
        if reg_uninstall and os.path.exists(reg_uninstall):
            return os.path.normpath(reg_uninstall)

        # 4. Štandardné inštalačné priečinky na disku
        local_appdata = os.environ.get("LOCALAPPDATA", "")
        program_files = os.environ.get("ProgramFiles", "C:\\Program Files")

        if key == "cursor":
            search_dirs = [
                os.path.join(local_appdata, "Programs", "cursor"),
                os.path.join(local_appdata, "Programs", "Cursor"),
                os.path.join(program_files, "Cursor"),
            ]
        else:
            search_dirs = [
                os.path.join(local_appdata, "Programs", "Microsoft VS Code"),
                os.path.join(program_files, "Microsoft VS Code"),
            ]

        for s_dir in search_dirs:
            found = cls.find_executable_in_dir(s_dir, candidates)
            if found:
                return found

        return None

    @classmethod
    def _find_system_executable_lin(cls, key: str, candidates: list[str]) -> str | None:
        # 1. Systémová PATH
        for cand in candidates:
            found = shutil.which(cand)
            if found and os.path.isfile(found):
                return os.path.normpath(found)

        home = os.path.expanduser("~")

        # 2. Priame cesty a vyhľadávacie priečinky
        if key == "cursor":
            direct_paths = [
                "/usr/bin/cursor",
                "/usr/local/bin/cursor",
                "/opt/cursor/cursor",
                "/opt/Cursor/cursor",
                os.path.join(home, ".local", "bin", "cursor"),
                os.path.join(home, "Applications", "cursor.AppImage"),
                os.path.join(home, "Applications", "Cursor.AppImage"),
            ]
            search_dirs = [
                "/opt/cursor",
                "/opt/Cursor",
                "/usr/share/cursor",
                os.path.join(home, ".local", "share", "cursor"),
            ]
        else:
            direct_paths = [
                "/usr/bin/code",
                "/usr/local/bin/code",
                "/snap/bin/code",
                "/var/lib/flatpak/exports/bin/com.visualstudio.code",
                os.path.join(home, ".local", "bin", "code"),
                os.path.join(home, ".local", "share", "flatpak", "exports", "bin", "com.visualstudio.code"),
            ]
            search_dirs = [
                "/usr/share/code",
                "/usr/lib/code",
                "/opt/visual-studio-code",
                os.path.join(home, ".local", "share", "code"),
            ]

        for p in direct_paths:
            if os.path.isfile(p):
                return os.path.normpath(p)

        for s_dir in search_dirs:
            found = cls.find_executable_in_dir(s_dir, candidates)
            if found:
                return found

        return None

    @staticmethod
    def _check_registry_app_paths(exe_name: str) -> str | None:
        try:
            import winreg
            sub_key = rf"Software\Microsoft\Windows\CurrentVersion\App Paths\{exe_name}"
            for root in [winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE]:
                try:
                    with winreg.OpenKey(root, sub_key) as key:
                        val, _ = winreg.QueryValueEx(key, "")
                        if val and os.path.exists(val):
                            return val
                except Exception:
                    pass
        except ImportError:
            pass
        return None

    @staticmethod
    def _check_registry_uninstall(search_name: str, cli_name: str) -> str | None:
        try:
            import winreg
            roots = [
                (winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Uninstall"),
                (winreg.HKEY_LOCAL_MACHINE, r"Software\Microsoft\Windows\CurrentVersion\Uninstall"),
                (winreg.HKEY_LOCAL_MACHINE, r"Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"),
            ]
            for root_key, sub_path in roots:
                try:
                    with winreg.OpenKey(root_key, sub_path) as parent_key:
                        num_subkeys = winreg.QueryInfoKey(parent_key)[0]
                        for i in range(num_subkeys):
                            try:
                                key_name = winreg.EnumKey(parent_key, i)
                                with winreg.OpenKey(parent_key, key_name) as app_key:
                                    try:
                                        disp_name, _ = winreg.QueryValueEx(app_key, "DisplayName")
                                    except Exception:
                                        disp_name = ""

                                    if search_name.lower() in str(disp_name).lower():
                                        try:
                                            install_loc, _ = winreg.QueryValueEx(app_key, "InstallLocation")
                                        except Exception:
                                            install_loc = ""

                                        if install_loc and os.path.exists(install_loc):
                                            cli_path = os.path.join(install_loc, "bin", cli_name)
                                            if os.path.isfile(cli_path):
                                                return cli_path
                                            res_cli = os.path.join(install_loc, "resources", "app", "bin", cli_name)
                                            if os.path.isfile(res_cli):
                                                return res_cli
                                            return install_loc
                            except Exception:
                                continue
                except Exception:
                    pass
        except ImportError:
            pass
        return None

    # =========================================================================
    # SEKCIA 3: DETEKCIA A PRÁCA S PROFILMI
    # =========================================================================
    @staticmethod
    def _get_win_system_profile_paths(key: str) -> tuple[str, str]:
        userprofile = os.environ.get("USERPROFILE", os.path.expanduser("~"))
        appdata = os.environ.get("APPDATA", os.path.join(userprofile, "AppData", "Roaming"))

        if key == "cursor":
            return os.path.join(appdata, "Cursor", "User"), os.path.join(userprofile, ".cursor", "extensions")
        return os.path.join(appdata, "Code", "User"), os.path.join(userprofile, ".vscode", "extensions")

    @staticmethod
    def _get_lin_system_profile_paths(key: str) -> tuple[str, str]:
        home = os.path.expanduser("~")
        xdg_config = os.environ.get("XDG_CONFIG_HOME", os.path.join(home, ".config"))

        if key == "cursor":
            return os.path.join(xdg_config, "Cursor", "User"), os.path.join(home, ".cursor", "extensions")
        return os.path.join(xdg_config, "Code", "User"), os.path.join(home, ".vscode", "extensions")

    @classmethod
    def get_ide_profiles_dir(cls, root_path: str, ide_type: str = "vscode") -> str:
        """Vráti cestu k priečinku profilov pre dané IDE (root/vscode alebo root/cursor)."""
        if not root_path:
            return ""
        key = "cursor" if str(ide_type).lower().endswith("cursor") else "vscode"
        norm = os.path.normpath(root_path)
        if os.path.basename(norm).lower() == key:
            return norm
        target_dir = os.path.join(norm, key)
        try:
            os.makedirs(target_dir, exist_ok=True)
        except OSError:
            pass
        return target_dir

    @classmethod
    def get_profile_dir(cls, root_path: str, user_id: str, ide_type: str = "vscode") -> str:
        """Vráti cestu ku konkrétnemu profilu používateľa."""
        if not root_path or not user_id:
            return ""
        ide_dir = cls.get_ide_profiles_dir(root_path, ide_type)
        return os.path.join(ide_dir, user_id)

    @staticmethod
    def get_profile_subdirs(profile_dir: str) -> dict[str, str]:
        """Jednotné mapovanie podadresárov ľubovoľného profilu."""
        data_dir = os.path.join(profile_dir, "data")
        return {
            "root": profile_dir,
            "data_dir": data_dir,
            "user_data_dir": os.path.join(data_dir, "User"),
            "extensions_dir": os.path.join(data_dir, "extensions"),
            "meta_path": os.path.join(profile_dir, "meta.json"),
        }

    # =========================================================================
    # SEKCIA 4: HLAVNÝ VÝSTUPNÝ KONTRAKT (JEDNOTNÝ SLOVNÍK)
    # =========================================================================
    @classmethod
    def get_paths(
        cls,
        target_os: str | OSType | None = None,
        portable_path: str = "",
        users_root: str = "",
        active_user_id: str = ""
    ) -> dict:
        """
        Hlavný kontrakt modulu.
        Prebehne systém a vráti kompletný slovník stavu pre VS Code a Cursor AI.
        """
        current_os = cls.resolve_os(target_os)
        result = {
            "os": current_os.value,
            "vscode": {},
            "cursor": {}
        }

        for ide_key in ("vscode", "cursor"):
            candidates = cls._get_candidates(ide_key, current_os)

            # 1. Hľadanie spustiteľného súboru (Portable -> Systém)
            exe_source, exe_path = "not_found", None
            if portable_path and os.path.exists(portable_path):
                port_exe = cls.find_executable_in_dir(portable_path, candidates)
                if port_exe:
                    exe_source, exe_path = "portable", port_exe

            if not exe_path:
                if current_os == OSType.WINDOWS:
                    sys_exe = cls._find_system_executable_win(ide_key, candidates)
                elif current_os in (OSType.LINUX, OSType.MACOS):
                    sys_exe = cls._find_system_executable_lin(ide_key, candidates)
                else:
                    raise RuntimeError(f"[IDEPaths] Nepodporovaný operačný systém: {current_os}")

                if sys_exe:
                    exe_source, exe_path = "system", sys_exe

            # 2. Systémové cesty (vždy k dispozícii pre sync / import)
            if current_os == OSType.WINDOWS:
                sys_user_data, sys_extensions = cls._get_win_system_profile_paths(ide_key)
            elif current_os in (OSType.LINUX, OSType.MACOS):
                sys_user_data, sys_extensions = cls._get_lin_system_profile_paths(ide_key)
            else:
                raise RuntimeError(f"[IDEPaths] Nepodporovaný operačný systém pre profily: {current_os}")

            # 3. Určenie profilových ciest pre spustenie
            profile_dir = ""
            if users_root and active_user_id:
                cand_dir = cls.get_profile_dir(users_root, active_user_id, ide_key)
                if os.path.exists(cand_dir):
                    profile_dir = cand_dir

            if profile_dir:
                subdirs = cls.get_profile_subdirs(profile_dir)
                prof_source = "custom"
                launch_user_data = subdirs["data_dir"]
                launch_extensions = subdirs["extensions_dir"]
            else:
                prof_source = "system_default"
                launch_user_data = sys_user_data
                launch_extensions = sys_extensions

            display_name = "Cursor AI" if ide_key == "cursor" else "VS Code"
            is_ready = bool(exe_path and os.path.isfile(exe_path))

            result[ide_key] = {
                # Stav spustiteľného súboru
                "exe_path": exe_path,
                "executable": exe_path,
                "exe_source": exe_source,
                "status": exe_source,
                "is_ready": is_ready,
                "display_name": display_name,
                "ide_type": ide_key,

                # Cesty pre CLI spustenie (prepínače --user-data-dir a --extensions-dir)
                "user_data_dir": launch_user_data,
                "extensions_dir": launch_extensions,
                "profile_source": prof_source,

                # Custom profil adresár
                "profile_dir": profile_dir,

                # Systémové adresáre (pre sync a import)
                "system_user_data_dir": sys_user_data,
                "system_extensions_dir": sys_extensions,
            }

        return result