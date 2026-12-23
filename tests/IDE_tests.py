# -----------------------------------------------------------------------------
# Súbor: tests/IDE_tests.py
# Komplexná multiplatformová testovacia sada (Windows & Linux) pre IDE subsystém:
#   0. Aktivácia PyQt6 -> PySide6 mosta (pyqt_to_pyside.py)
#   1. Stavový model a lokalizácia (ide_state.py)
#   2. Multiplatformová detekcia ciest a profilov (ide_paths.py)
#   3. Pamäťový detektor a 2s scanner na pozadí (ide_detector.py)
#   4. Správa profilov - vytváranie, načítanie, mazanie (profile_manager.py)
#   5. Asynchrónny import zo systémového IDE do profilu (system_sync.py)
#   6. Spúšťanie editorov VS Code / Cursor AI (start_vs_code_user.py)
#   7. Správa, liečenie a čistenie rozšírení (apt_ide_logic.py)
#   8. Synchronizácia konfigurácií .vscode a .cursor (vs_code_json.py)
#
# Spustenie:
#   python tests\IDE_tests.py
#   alebo (ak existuje tests/__init__.py):
#   python -m unittest tests.IDE_tests -v
# -----------------------------------------------------------------------------

import os
import sys
import json
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch, MagicMock

# =============================================================================
# SEKCIA 0: PRÍPRAVA CESTY PROJEKTU A AKTIVÁCIA Qt MOSTA (PyQt6 / PySide6)
# =============================================================================

# Zabezpečenie koreňovej cesty projektu v sys.path pri priamom spustení súboru
PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

# MUSÍ byť zavolané pred akýmkoľvek importom modulov, ktoré importujú PyQt6
from core.logic.pyqt_to_pyside import setup_qt_environment
setup_qt_environment()

# Následné importy jadra a testovaných IDE modulov (už cez funkčný Qt most)
from core.core_states import IDEType
from core.logic.sluzby.copy_del import CopyDelService
from core.logic.sluzby.system.os_detector_states import OSType
from core.logic.vscode_user.ide_state import (
    ProfileState,
    LaunchState,
    SyncState,
    IDEMessages,
)
from core.logic.vscode_user.sluzby.ide_paths import IDEPaths
from core.logic.vscode_user.ide_detector import IDEDetector
from core.logic.vscode_user.profile_manager import (
    VSCodeProfileManager,
    ProfileDeleteWorker,
)
from core.logic.vscode_user.system_sync import SystemSyncWorker
from core.logic.vscode_user.start_vs_code_user import VSCodeLauncher
from core.logic.vscode_user.sluzby.apt_ide_logic import AptIDELogic
from core.logic.vscode_user.sluzby.vs_code_json import VSCodeIntegration


# =============================================================================
# SEKCIA 1: STAVOVÝ MODEL A LOKALIZAČÉ SPRÁVY (ide_state.py)
# =============================================================================

class TestIDEStateAndMessages(unittest.TestCase):
    """Testy pre stavové enumy a formátovanie lokalizovaných správ v IDEMessages."""

    def test_enums_contain_expected_values(self):
        """Overí, že všetky stavové enumy (ProfileState, LaunchState, SyncState) majú očakávané reťazcové hodnoty."""
        # Kontrola stavov profilu
        self.assertEqual(ProfileState.SUCCESS.value, "success")
        self.assertEqual(ProfileState.ERR_ROOT_NOT_EXIST.value, "err_root_dir_not_exist")
        self.assertEqual(ProfileState.ERR_INVALID_ID.value, "err_invalid_profile_id")
        self.assertEqual(ProfileState.ERR_ID_EXISTS.value, "err_profile_id_exists")

        # Kontrola stavov spúšťača editora
        self.assertEqual(LaunchState.ERR_PROJECT_NOT_EXIST.value, "err_project_path_not_exist")
        self.assertEqual(LaunchState.ERR_BLOCKED_PORTABILITY.value, "blocked_by_portability")
        self.assertEqual(LaunchState.ERR_IDE_NOT_FOUND.value, "err_ide_not_found")

        # Kontrola stavov systémového syncu
        self.assertEqual(SyncState.OK.value, "OK")
        self.assertEqual(SyncState.CANCELLED.value, "CANCELLED")
        self.assertEqual(SyncState.SRC_NOT_FOUND.value, "SRC_NOT_FOUND")
        self.assertEqual(SyncState.ERROR.value, "ERROR")

    def test_ide_messages_get_with_formatting_and_fallback(self):
        """Overí načítanie prekladu z LanguageManager, formátovanie argumentov a fallback pri chybe šablóny."""
        # 1. Štandardné formátovanie pozičných aj pomenovaných argumentov
        with patch("core.logic.vscode_user.ide_state.LanguageManager.get", side_effect=lambda k, d: d):
            msg_pos = IDEMessages.get(IDEMessages.ERR_ID_EXISTS, "tester")
            self.assertIn("tester", msg_pos)

            msg_kw = IDEMessages.get(IDEMessages.MSG_SRC_NOT_FOUND, ide="Cursor AI", path="/tmp/cursor")
            self.assertIn("Cursor AI", msg_kw)
            self.assertIn("/tmp/cursor", msg_kw)

        # 2. Simulácia poškodeného prekladu -> bezpečný fallback na default šablónu
        with patch("core.logic.vscode_user.ide_state.LanguageManager.get", return_value="Chybný formát {neexistuje}"):
            msg_fallback = IDEMessages.get(IDEMessages.ERR_ID_EXISTS, "moje_id")
            self.assertEqual(msg_fallback, "Profil s ID 'moje_id' už existuje.")


# =============================================================================
# SEKCIA 2: MULTIPLATFORMOVÁ DETEKCIA CIEST A PROFILOV (ide_paths.py)
# =============================================================================

class TestIDEPathsMultiOS(unittest.TestCase):
    """Testy nízkoúrovňovej detekcie ciest na Windows aj Linuxe cez IDEPaths."""

    def setUp(self):
        """Vytvorí dočasný pracovný adresár pre simuláciu systémových a prenosných ciest."""
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.root = self.tmp_dir.name

    def tearDown(self):
        """Vyčistí dočasný adresár po každom teste."""
        self.tmp_dir.cleanup()

    def test_resolve_os_explicit_and_strict_ram_mode(self):
        """Overí prísnu detekciu OS bez fallbackov na os.name: platné vstupy, RAM stav aj vyhodenie RuntimeError."""
        # Explicitné textové aj enumové vstupy
        self.assertEqual(IDEPaths.resolve_os("windows"), OSType.WINDOWS)
        self.assertEqual(IDEPaths.resolve_os("win"), OSType.WINDOWS)
        self.assertEqual(IDEPaths.resolve_os("linux"), OSType.LINUX)
        self.assertEqual(IDEPaths.resolve_os("posix"), OSType.LINUX)
        self.assertEqual(IDEPaths.resolve_os("macos"), OSType.MACOS)
        self.assertEqual(IDEPaths.resolve_os(OSType.WINDOWS), OSType.WINDOWS)

        # Neplatné alebo neznáme OS musia striktne zhodiť RuntimeError
        with self.assertRaises(RuntimeError):
            IDEPaths.resolve_os(OSType.UNKNOWN)
        with self.assertRaises(RuntimeError):
            IDEPaths.resolve_os("amiga_os")

        # Čítanie priamo z pamäte OSDetector
        with patch("core.logic.vscode_user.sluzby.ide_paths.OSDetector.get_type", return_value=OSType.LINUX):
            self.assertEqual(IDEPaths.resolve_os(None), OSType.LINUX)

        with patch("core.logic.vscode_user.sluzby.ide_paths.OSDetector.get_type", return_value=OSType.UNKNOWN):
            with self.assertRaises(RuntimeError):
                IDEPaths.resolve_os(None)

    def test_find_executable_in_dir_checks_all_subdirs(self):
        """Overí hľadanie binárky v koreni, v podpriečinku bin/ a v resources/app/bin/."""
        # Prázdny alebo neexistujúci priečinok vráti None
        self.assertIsNone(IDEPaths.find_executable_in_dir("", ["code"]))
        self.assertIsNone(IDEPaths.find_executable_in_dir(os.path.join(self.root, "missing"), ["code"]))

        # Vytvorenie binárky v resources/app/bin/
        app_bin = os.path.join(self.root, "portable_ide", "resources", "app", "bin")
        os.makedirs(app_bin, exist_ok=True)
        exe_file = os.path.join(app_bin, "code.cmd")
        with open(exe_file, "w", encoding="utf-8") as f:
            f.write("@echo off")

        found = IDEPaths.find_executable_in_dir(
            os.path.join(self.root, "portable_ide"),
            ["code.cmd", "code.exe"]
        )
        self.assertEqual(found, os.path.normpath(exe_file))

    def test_windows_system_detection_via_disk_and_registry(self):
        """Overí vyhľadanie VS Code a Cursor na Windows cez inštalačné priečinky aj simulované Windows registre."""
        local_appdata = os.path.join(self.root, "LocalAppData")
        program_files = os.path.join(self.root, "ProgramFiles")

        # 1. Simulácia VS Code v LocalAppData/Programs/Microsoft VS Code/bin/code.cmd
        vscode_bin = os.path.join(local_appdata, "Programs", "Microsoft VS Code", "bin")
        os.makedirs(vscode_bin, exist_ok=True)
        vscode_exe = os.path.join(vscode_bin, "code.cmd")
        with open(vscode_exe, "w", encoding="utf-8") as f:
            f.write("echo code")

        # 2. Simulácia Cursor cez mockovaný register App Paths
        cursor_dir = os.path.join(self.root, "RegCursor")
        os.makedirs(cursor_dir, exist_ok=True)
        cursor_exe = os.path.join(cursor_dir, "Cursor.exe")
        with open(cursor_exe, "w", encoding="utf-8") as f:
            f.write("exe")

        # Vytvorenie falošného modulu winreg (funguje aj pri spustení testov na Linuxe)
        mock_winreg = MagicMock()
        mock_winreg.HKEY_CURRENT_USER = 1
        mock_winreg.HKEY_LOCAL_MACHINE = 2
        key_ctx = MagicMock()
        key_ctx.__enter__.return_value = key_ctx
        mock_winreg.OpenKey.return_value = key_ctx
        mock_winreg.QueryValueEx.return_value = (cursor_exe, 1)

        env = {
            "LOCALAPPDATA": local_appdata,
            "ProgramFiles": program_files,
            "USERPROFILE": os.path.join(self.root, "WinUser"),
            "APPDATA": os.path.join(self.root, "WinUser", "AppData", "Roaming"),
        }

        with patch.dict(os.environ, env, clear=False), \
             patch("core.logic.vscode_user.sluzby.ide_paths.shutil.which", return_value=None), \
             patch.dict(sys.modules, {"winreg": mock_winreg}):

            # Test vyhľadania VS Code z disku
            with patch.object(IDEPaths, "_check_registry_app_paths", return_value=None), \
                 patch.object(IDEPaths, "_check_registry_uninstall", return_value=None):
                found_vscode = IDEPaths._find_system_executable_win("vscode", IDEPaths.CANDIDATES_WIN["vscode"])
                self.assertEqual(found_vscode, os.path.normpath(vscode_exe))

            # Test vyhľadania Cursor cez Windows register (normcase ošetrí case-insensitive NTFS na Windows)
            found_cursor = IDEPaths._find_system_executable_win("cursor", IDEPaths.CANDIDATES_WIN["cursor"])
            self.assertIsNotNone(found_cursor)
            self.assertEqual(os.path.normcase(found_cursor), os.path.normcase(os.path.normpath(cursor_exe)))

    def test_linux_system_detection_via_path_and_standard_dirs(self):
        """Overí vyhľadanie VS Code a Cursor na Linuxe cez PATH, priame cesty a ~/.local/share."""
        home_dir = os.path.join(self.root, "lin_home")
        local_cursor_bin = os.path.join(home_dir, ".local", "share", "cursor", "bin")
        os.makedirs(local_cursor_bin, exist_ok=True)
        cursor_exe = os.path.join(local_cursor_bin, "cursor")
        with open(cursor_exe, "w", encoding="utf-8") as f:
            f.write("#!/bin/sh\n")

        # Simulácia existencie systémového /usr/bin/code cez shutil.which
        fake_sys_code = os.path.join(self.root, "usr_bin_code")
        with open(fake_sys_code, "w", encoding="utf-8") as f:
            f.write("#!/bin/sh\n")

        def fake_which(cmd):
            return fake_sys_code if cmd == "code" else None

        with patch("core.logic.vscode_user.sluzby.ide_paths.os.path.expanduser", return_value=home_dir), \
             patch("core.logic.vscode_user.sluzby.ide_paths.shutil.which", side_effect=fake_which):
            found_vscode = IDEPaths._find_system_executable_lin("vscode", IDEPaths.CANDIDATES_LIN["vscode"])
            self.assertEqual(found_vscode, os.path.normpath(fake_sys_code))

            # Pre Cursor simulujeme, že priame systémové cesty (/usr/bin/cursor a pod.) neexistujú, ale lokálny ~/.local/share/cursor áno
            real_isfile = os.path.isfile

            def selective_isfile(path):
                if path.startswith(("/usr/", "/opt/", "/snap/", "/var/")):
                    return False
                return real_isfile(path)

            with patch("core.logic.vscode_user.sluzby.ide_paths.os.path.isfile", side_effect=selective_isfile):
                found_cursor = IDEPaths._find_system_executable_lin("cursor", IDEPaths.CANDIDATES_LIN["cursor"])
                self.assertEqual(found_cursor, os.path.normpath(cursor_exe))

    def test_system_profile_paths_windows_and_linux(self):
        """Overí správne konštruovanie systémových ciest pre User data a Extensions na Windows aj Linuxe."""
        # Windows cesty
        win_env = {
            "USERPROFILE": os.path.join(self.root, "Users", "Janko"),
            "APPDATA": os.path.join(self.root, "Users", "Janko", "AppData", "Roaming"),
        }
        with patch.dict(os.environ, win_env, clear=False):
            v_user, v_ext = IDEPaths._get_win_system_profile_paths("vscode")
            c_user, c_ext = IDEPaths._get_win_system_profile_paths("cursor")
            self.assertTrue(v_user.endswith(os.path.join("Code", "User")))
            self.assertTrue(v_ext.endswith(os.path.join(".vscode", "extensions")))
            self.assertTrue(c_user.endswith(os.path.join("Cursor", "User")))
            self.assertTrue(c_ext.endswith(os.path.join(".cursor", "extensions")))

        # Linux cesty (rešpektovanie XDG_CONFIG_HOME)
        lin_home = os.path.join(self.root, "home", "janko")
        xdg_cfg = os.path.join(self.root, "custom_xdg")
        with patch("core.logic.vscode_user.sluzby.ide_paths.os.path.expanduser", return_value=lin_home), \
             patch.dict(os.environ, {"XDG_CONFIG_HOME": xdg_cfg}, clear=False):
            lv_user, lv_ext = IDEPaths._get_lin_system_profile_paths("vscode")
            lc_user, lc_ext = IDEPaths._get_lin_system_profile_paths("cursor")
            self.assertEqual(lv_user, os.path.join(xdg_cfg, "Code", "User"))
            self.assertEqual(lv_ext, os.path.join(lin_home, ".vscode", "extensions"))
            self.assertEqual(lc_user, os.path.join(xdg_cfg, "Cursor", "User"))
            self.assertEqual(lc_ext, os.path.join(lin_home, ".cursor", "extensions"))

    def test_get_paths_contract_portable_custom_and_not_found(self):
        """Overí kompletný výstupný kontrakt get_paths(): prioritu portable nad system, custom profil aj not_found."""
        portable_dir = os.path.join(self.root, "portable_vscode")
        os.makedirs(portable_dir, exist_ok=True)
        port_exe = os.path.join(portable_dir, "code")
        with open(port_exe, "w", encoding="utf-8") as f:
            f.write("#!/bin/sh")

        users_root = os.path.join(self.root, "profiles")
        custom_profile = os.path.join(users_root, "vscode", "dev1")
        subdirs = IDEPaths.get_profile_subdirs(custom_profile)
        os.makedirs(subdirs["user_data_dir"], exist_ok=True)
        os.makedirs(subdirs["extensions_dir"], exist_ok=True)

        # Simulujeme Linux, kde VS Code má portable binárku + custom profil, zatiaľ čo Cursor chýba
        with patch.object(IDEPaths, "_find_system_executable_lin", return_value=None):
            data = IDEPaths.get_paths(
                target_os=OSType.LINUX,
                portable_path=portable_dir,
                users_root=users_root,
                active_user_id="dev1",
            )

        self.assertEqual(data["os"], "linux")

        # Kontrola VS Code (portable + custom profil)
        vsc = data["vscode"]
        self.assertTrue(vsc["is_ready"])
        self.assertEqual(vsc["exe_source"], "portable")
        self.assertEqual(vsc["exe_path"], os.path.normpath(port_exe))
        self.assertEqual(vsc["profile_source"], "custom")
        self.assertEqual(vsc["user_data_dir"], subdirs["data_dir"])
        self.assertEqual(vsc["extensions_dir"], subdirs["extensions_dir"])

        # Kontrola Cursor AI (nenájdený -> not_found + fallback na system_default cesty)
        cur = data["cursor"]
        self.assertFalse(cur["is_ready"])
        self.assertEqual(cur["exe_source"], "not_found")
        self.assertIsNone(cur["exe_path"])
        self.assertEqual(cur["profile_source"], "system_default")
        self.assertEqual(cur["display_name"], "Cursor AI")


# =============================================================================
# SEKCIA 3: PAMÄŤOVÝ DETEKTOR A 2s SCANNER NA POZADÍ (ide_detector.py)
# =============================================================================

class TestIDEDetector(unittest.TestCase):
    """Testy pre thread-safe pamäťovú cache a scanner vlákno triedy IDEDetector."""

    def setUp(self):
        """Pred každým testom vyčistí cache a zastaví prípadný bežiaci scanner."""
        IDEDetector.stop_listening()
        IDEDetector.reset_cache()

    def tearDown(self):
        """Po každom teste bezpečne zastaví scanner a resetuje stav v RAM."""
        IDEDetector.stop_listening()
        IDEDetector.reset_cache()

    def test_lazy_detection_caching_and_fallbacks(self):
        """Overí lenivú detekciu, cachovanie výsledkov v RAM a fallback príkazy 'code' / 'cursor'."""
        fake_paths = {
            "vscode": {"exe_path": "/opt/vscode/code", "is_ready": True},
            "cursor": {"exe_path": None, "is_ready": False},
        }

        with patch("core.logic.vscode_user.ide_detector.IDEPaths.get_paths", return_value=fake_paths) as mock_get:
            # Prvé volanie spustí detekciu
            self.assertTrue(IDEDetector.is_vscode_available())
            self.assertEqual(IDEDetector.get_vscode_executable(), "/opt/vscode/code")
            # Druhé volanie už použije cache v RAM
            self.assertFalse(IDEDetector.is_cursor_available())
            self.assertEqual(IDEDetector.get_cursor_executable(), "cursor")
            self.assertEqual(mock_get.call_count, 1)

            # Force refresh vynúti opätovné načítanie
            IDEDetector.detect_all(force_refresh=True)
            self.assertEqual(mock_get.call_count, 2)

        # Reset cache vynuluje stav
        IDEDetector.reset_cache()
        self.assertFalse(IDEDetector._was_checked)
        self.assertIsNone(IDEDetector.vs_code_path)

    def test_detect_all_handles_exception_gracefully(self):
        """Overí, že výnimka pri detekcii ciest nezrúti aplikáciu a nastaví oba editory ako nedostupné."""
        with patch("core.logic.vscode_user.ide_detector.IDEPaths.get_paths", side_effect=RuntimeError("OS error")):
            self.assertFalse(IDEDetector.is_vscode_available())
            self.assertFalse(IDEDetector.is_cursor_available())
            self.assertEqual(IDEDetector.get_vscode_executable(), "code")

    def test_background_scanner_start_and_stop(self):
        """Overí spustenie vlákna na pozadí pri start_listening() a čisté ukončenie cez stop_listening()."""
        fake_paths = {
            "vscode": {"exe_path": "code.cmd", "is_ready": True},
            "cursor": {"exe_path": "cursor.cmd", "is_ready": True},
        }
        with patch("core.logic.vscode_user.ide_detector.IDEPaths.get_paths", return_value=fake_paths):
            IDEDetector.start_listening()
            self.assertIsNotNone(IDEDetector._scan_thread)
            self.assertTrue(IDEDetector._scan_thread.is_alive())
            self.assertTrue(IDEDetector.is_cursor_available())

            IDEDetector.stop_listening()
            self.assertIsNone(IDEDetector._scan_thread)


# =============================================================================
# SEKCIA 4: SPRÁVA POUŽÍVATEĽSKÝCH PROFILOV (profile_manager.py)
# =============================================================================

class TestProfileManager(unittest.TestCase):
    """Testy vytvárania, načítavania, validácie a mazania profilov cez VSCodeProfileManager."""

    def setUp(self):
        """Pripraví dočasný koreňový adresár pre profily."""
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.root = self.tmp_dir.name

    def tearDown(self):
        """Odstráni dočasný koreňový adresár."""
        self.tmp_dir.cleanup()

    def test_create_profile_success_and_id_sanitization(self):
        """Overí vytvorenie štruktúry profilu (data/User, data/extensions, meta.json) a sanitizáciu ID."""
        res = VSCodeProfileManager.create_profile(self.root, "  Jan Novak!@# ", "Ján Novák")
        self.assertTrue(res["success"])
        self.assertEqual(res["state"], ProfileState.SUCCESS.value)
        self.assertEqual(res["id"], "JanNovak")

        subdirs = IDEPaths.get_profile_subdirs(res["path"])
        self.assertTrue(os.path.isdir(subdirs["user_data_dir"]))
        self.assertTrue(os.path.isdir(subdirs["extensions_dir"]))
        self.assertTrue(os.path.isfile(subdirs["meta_path"]))

        with open(subdirs["meta_path"], "r", encoding="utf-8") as f:
            meta = json.load(f)
        self.assertEqual(meta["display_name"], "Ján Novák")

        # Prázdny display_name použije ako zálohu safe_id
        res2 = VSCodeProfileManager.create_profile(self.root, "work_01", "   ")
        self.assertTrue(res2["success"])
        with open(IDEPaths.get_profile_subdirs(res2["path"])["meta_path"], "r", encoding="utf-8") as f:
            self.assertEqual(json.load(f)["display_name"], "work_01")

    def test_create_profile_error_states(self):
        """Overí všetky chybové stavy pri vytváraní profilu: chýbajúci root, neplatné ID, duplicita, OSError."""
        # 1. Koreňový adresár neexistuje
        res_no_root = VSCodeProfileManager.create_profile(os.path.join(self.root, "missing"), "user1", "User 1")
        self.assertFalse(res_no_root["success"])
        self.assertEqual(res_no_root["state"], ProfileState.ERR_ROOT_NOT_EXIST.value)

        # 2. Neplatné ID po odfiltrovaní znakov
        res_bad_id = VSCodeProfileManager.create_profile(self.root, "!@#$%^ ", "Bad")
        self.assertFalse(res_bad_id["success"])
        self.assertEqual(res_bad_id["state"], ProfileState.ERR_INVALID_ID.value)

        # 3. Duplicitné ID
        VSCodeProfileManager.create_profile(self.root, "alpha", "Alpha")
        res_dup = VSCodeProfileManager.create_profile(self.root, "alpha", "Alpha 2")
        self.assertFalse(res_dup["success"])
        self.assertEqual(res_dup["state"], ProfileState.ERR_ID_EXISTS.value)

        # 4. Chyba zápisu na disk (OSError)
        with patch("core.logic.vscode_user.profile_manager.os.makedirs", side_effect=OSError("Disk plný")):
            res_os = VSCodeProfileManager.create_profile(self.root, "beta", "Beta")
            self.assertFalse(res_os["success"])
            self.assertEqual(res_os["state"], ProfileState.ERR_CREATE_PROFILE.value)

    def test_get_profiles_sorting_and_corrupt_meta_fallback(self):
        """Overí zoznam profilov, abecedné triedenie bez ohľadu na veľkosť písmen a odolnosť voči poškodenému meta.json."""
        # Neexistujúci root -> prázdny zoznam
        self.assertEqual(VSCodeProfileManager.get_profiles(os.path.join(self.root, "nope")), [])

        VSCodeProfileManager.create_profile(self.root, "z_user", "Zed")
        VSCodeProfileManager.create_profile(self.root, "A_user", "Adam")

        # Profil s poškodeným meta.json a bežný súbor, ktorý sa má ignorovať
        corrupt_dir = os.path.join(self.root, "broken_meta")
        os.makedirs(corrupt_dir, exist_ok=True)
        with open(IDEPaths.get_profile_subdirs(corrupt_dir)["meta_path"], "w", encoding="utf-8") as f:
            f.write("{invalid json")
        with open(os.path.join(self.root, "readme.txt"), "w", encoding="utf-8") as f:
            f.write("ignore me")

        profiles = VSCodeProfileManager.get_profiles(self.root)
        self.assertEqual([p["id"] for p in profiles], ["A_user", "broken_meta", "z_user"])
        self.assertEqual(profiles[0]["display_name"], "Adam")
        self.assertEqual(profiles[1]["display_name"], "broken_meta")

    def test_delete_profile_and_worker(self):
        """Overí fyzické zmazanie profilu aj emitovanie signálov cez ProfileDeleteWorker."""
        vscode_profiles_dir = VSCodeProfileManager.get_ide_profiles_dir(self.root, "vscode")
        created = VSCodeProfileManager.create_profile(vscode_profiles_dir, "temp_user", "Temp")
        self.assertTrue(created["success"])

        # Priame zmazanie cez manažéra
        del_res = VSCodeProfileManager.delete_profile(vscode_profiles_dir, "temp_user")
        self.assertTrue(del_res["success"])
        self.assertFalse(os.path.exists(created["path"]))

        # Zmazanie cez asynchrónneho workera s kontrolou signálu finished
        created2 = VSCodeProfileManager.create_profile(vscode_profiles_dir, "worker_user", "Worker")
        worker = ProfileDeleteWorker(created2["path"])
        finished_events = []
        worker.finished.connect(lambda ok, err: finished_events.append((ok, err)))
        worker.run()

        self.assertEqual(len(finished_events), 1)
        self.assertTrue(finished_events[0][0])
        self.assertFalse(os.path.exists(created2["path"]))


# =============================================================================
# SEKCIA 5: ASYNCHRÓNNY IMPORT ZO SYSTÉMOVÉHO IDE DO PROFILU (system_sync.py)
# =============================================================================

class TestSystemSyncWorker(unittest.TestCase):
    """Testy kopírovania nastavení a rozšírení zo systémového VS Code / Cursor do vybraného profilu."""

    def setUp(self):
        """Pripraví dočasné adresáre pre systémové IDE dáta a cieľový profil."""
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.root = self.tmp_dir.name
        self.profile_dir = os.path.join(self.root, "target_profile")
        os.makedirs(self.profile_dir, exist_ok=True)

        self.sys_user_data = os.path.join(self.root, "system_ide", "User")
        self.sys_extensions = os.path.join(self.root, "system_ide", "extensions")

    def tearDown(self):
        """Vyčistí dočasné adresáre po teste."""
        self.tmp_dir.cleanup()

    def _create_sample_system_ide(self, with_extensions: bool = True):
        """Pomocná metóda na vytvorenie realistických systémových súborov nastavení a rozšírení."""
        os.makedirs(os.path.join(self.sys_user_data, "snippets"), exist_ok=True)
        with open(os.path.join(self.sys_user_data, "settings.json"), "w", encoding="utf-8") as f:
            json.dump({"editor.fontSize": 14}, f)
        with open(os.path.join(self.sys_user_data, "snippets", "python.json"), "w", encoding="utf-8") as f:
            f.write("{}")

        if with_extensions:
            ext_folder = os.path.join(self.sys_extensions, "ms-python.python-2024.0.0")
            os.makedirs(ext_folder, exist_ok=True)
            with open(os.path.join(ext_folder, "package.json"), "w", encoding="utf-8") as f:
                f.write('{"name": "python"}')

    def test_sync_success_copies_user_data_and_extensions_for_cursor(self):
        """Overí kompletný import nastavení aj rozšírení zo systémového Cursor AI do profilu."""
        self._create_sample_system_ide(with_extensions=True)

        mock_paths = {
            "cursor": {
                "display_name": "Cursor AI",
                "system_user_data_dir": self.sys_user_data,
                "system_extensions_dir": self.sys_extensions,
            }
        }

        worker = SystemSyncWorker(self.profile_dir, is_new_profile=True, ide_type="cursor")
        logs, finished = [], []
        worker.log_msg.connect(logs.append)
        worker.finished.connect(lambda ok, reason: finished.append((ok, reason)))

        with patch("core.logic.vscode_user.system_sync.IDEPaths.get_paths", return_value=mock_paths):
            worker.run()

        self.assertEqual(finished, [(True, SyncState.OK.value)])

        # Overenie fyzicky skopírovaných súborov v cieľovom profile
        subdirs = IDEPaths.get_profile_subdirs(self.profile_dir)
        copied_settings = os.path.join(subdirs["user_data_dir"], "settings.json")
        copied_ext = os.path.join(subdirs["extensions_dir"], "ms-python.python-2024.0.0", "package.json")
        self.assertTrue(os.path.isfile(copied_settings))
        self.assertTrue(os.path.isfile(copied_ext))

    def test_sync_success_without_system_extensions_dir(self):
        """Overí úspešný import aj v prípade, že systémový priečinok rozšírení neexistuje."""
        self._create_sample_system_ide(with_extensions=False)

        mock_paths = {
            "vscode": {
                "display_name": "VS Code",
                "system_user_data_dir": self.sys_user_data,
                "system_extensions_dir": os.path.join(self.root, "non_existent_exts"),
            }
        }

        worker = SystemSyncWorker(self.profile_dir, is_new_profile=False, ide_type="vscode")
        logs, finished = [], []
        worker.log_msg.connect(logs.append)
        worker.finished.connect(lambda ok, reason: finished.append((ok, reason)))

        with patch("core.logic.vscode_user.system_sync.IDEPaths.get_paths", return_value=mock_paths):
            worker.run()

        self.assertEqual(finished, [(True, SyncState.OK.value)])
        self.assertTrue(os.path.isfile(os.path.join(IDEPaths.get_profile_subdirs(self.profile_dir)["user_data_dir"], "settings.json")))

    def test_sync_missing_source_and_new_profile_cleanup(self):
        """Overí detekciu chýbajúceho zdroja (SRC_NOT_FOUND) a zmazanie neúplného nového profilu."""
        mock_paths = {
            "vscode": {
                "display_name": "VS Code",
                "system_user_data_dir": os.path.join(self.root, "missing_sys_user"),
                "system_extensions_dir": self.sys_extensions,
            }
        }

        # Nový profil sa musí pri zlyhaní automaticky vymazať
        worker_new = SystemSyncWorker(self.profile_dir, is_new_profile=True, ide_type="vscode")
        res_new = []
        worker_new.finished.connect(lambda ok, reason: res_new.append((ok, reason)))
        with patch("core.logic.vscode_user.system_sync.IDEPaths.get_paths", return_value=mock_paths):
            worker_new.run()

        self.assertEqual(res_new, [(False, SyncState.SRC_NOT_FOUND.value)])
        self.assertFalse(os.path.exists(self.profile_dir))

        # Existujúci profil sa pri chybe nesmie vymazať
        os.makedirs(self.profile_dir, exist_ok=True)
        worker_existing = SystemSyncWorker(self.profile_dir, is_new_profile=False, ide_type="vscode")
        res_existing = []
        worker_existing.finished.connect(lambda ok, reason: res_existing.append((ok, reason)))
        with patch("core.logic.vscode_user.system_sync.IDEPaths.get_paths", return_value=mock_paths):
            worker_existing.run()

        self.assertEqual(res_existing, [(False, SyncState.SRC_NOT_FOUND.value)])
        self.assertTrue(os.path.exists(self.profile_dir))

    def test_sync_cancellation_and_system_vars_error(self):
        """Overí thread-safe zrušenie importu cez cancel() aj chybu chýbajúcich systémových premenných."""
        self._create_sample_system_ide(with_extensions=False)
        mock_paths = {
            "vscode": {
                "display_name": "VS Code",
                "system_user_data_dir": self.sys_user_data,
                "system_extensions_dir": self.sys_extensions,
            }
        }

        # 1. Zrušenie ešte pred kopírovaním + automatický rollback nového profilu
        worker = SystemSyncWorker(self.profile_dir, is_new_profile=True, ide_type="vscode")
        worker.cancel()
        self.assertTrue(worker._is_cancelled)
        worker._is_cancelled = False
        self.assertFalse(worker._is_cancelled)
        worker.cancel()

        res_cancel = []
        worker.finished.connect(lambda ok, reason: res_cancel.append((ok, reason)))
        with patch("core.logic.vscode_user.system_sync.IDEPaths.get_paths", return_value=mock_paths):
            worker.run()

        self.assertEqual(res_cancel, [(False, SyncState.CANCELLED.value)])
        self.assertFalse(os.path.exists(self.profile_dir))

        # 2. Chýbajúca systémová premenná (sys_user_data == None)
        os.makedirs(self.profile_dir, exist_ok=True)
        worker_err = SystemSyncWorker(self.profile_dir, is_new_profile=True, ide_type="vscode")
        res_err = []
        worker_err.finished.connect(lambda ok, reason: res_err.append((ok, reason)))
        with patch("core.logic.vscode_user.system_sync.IDEPaths.get_paths", return_value={"vscode": {"display_name": "VS Code"}}):
            worker_err.run()

        self.assertEqual(res_err, [(False, SyncState.ERROR.value)])
        self.assertFalse(os.path.exists(self.profile_dir))


# =============================================================================
# SEKCIA 6: SPÚŠŤANIE EDITORA VS CODE / CURSOR AI (start_vs_code_user.py)
# =============================================================================

class TestVSCodeLauncher(unittest.TestCase):
    """Testy pre multiplatformové spúšťanie projektu vo VS Code a Cursor AI cez VSCodeLauncher."""

    def setUp(self):
        """Pripraví dočasný projekt, virtuálne prostredie a mockovaný core objekt."""
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.root = self.tmp_dir.name
        self.project_dir = os.path.join(self.root, "my_project")
        self.venv_dir = os.path.join(self.root, "venvs", "my_venv")
        os.makedirs(self.project_dir, exist_ok=True)
        os.makedirs(self.venv_dir, exist_ok=True)

        self.core = SimpleNamespace(
            active_ide=IDEType.VSCODE,
            portable_vscode_path="",
            portable_cursor_path="",
            vscode_users_root=os.path.join(self.root, "ide_users"),
            get_active_ide_user=lambda: "dev_user",
        )

    def tearDown(self):
        """Uprace dočasné súbory po teste."""
        self.tmp_dir.cleanup()

    def test_launch_validation_errors(self):
        """Overí blokovanie štartu pri chýbajúcom projekte, ochrane prenosnosti alebo chýbajúcom editore."""
        # 1. Neexistujúca cesta k projektu
        ok, msg = VSCodeLauncher.launch(self.core, os.path.join(self.root, "missing"), self.venv_dir)
        self.assertFalse(ok)
        self.assertEqual(msg, IDEMessages.get(IDEMessages.ERR_PROJECT_NOT_EXIST))

        # 2. Zablokované ochranou prenosnosti
        with patch("core.logic.vscode_user.start_vs_code_user.CoreBridge.verify_venv_access", return_value=False):
            ok, msg = VSCodeLauncher.launch(self.core, self.project_dir, self.venv_dir)
            self.assertFalse(ok)
            self.assertEqual(msg, IDEMessages.get(IDEMessages.ERR_BLOCKED_PORTABILITY))

        # 3. Editor nenájdený
        not_found_paths = {"vscode": {"is_ready": False, "exe_source": "not_found", "display_name": "VS Code"}}
        with patch("core.logic.vscode_user.start_vs_code_user.CoreBridge.verify_venv_access", return_value=True), \
             patch("core.logic.vscode_user.start_vs_code_user.VSCodeIntegration.set_default_interpreter"), \
             patch("core.logic.vscode_user.start_vs_code_user.IDEPaths.get_paths", return_value=not_found_paths):
            ok, msg = VSCodeLauncher.launch(self.core, self.project_dir, self.venv_dir)
            self.assertFalse(ok)
            self.assertIn("VS Code", msg)

    def test_launch_success_windows_and_linux_modes(self):
        """Overí úspešné zostavenie príkazu a spustenie procesu pre Windows (VS Code) aj Linux (Cursor AI)."""
        ext_dir = os.path.join(self.root, "prof_ext")
        user_data_dir = os.path.join(self.root, "prof_data")

        # --- Scenár A: Windows + VS Code ---
        win_paths = {
            "vscode": {
                "is_ready": True,
                "exe_source": "system",
                "exe_path": "C:\\VSCode\\bin\\code.cmd",
                "user_data_dir": user_data_dir,
                "extensions_dir": ext_dir,
                "display_name": "VS Code",
            }
        }
        with patch("core.logic.vscode_user.start_vs_code_user.CoreBridge.verify_venv_access", return_value=True), \
             patch("core.logic.vscode_user.start_vs_code_user.VSCodeIntegration.set_default_interpreter") as mock_interp, \
             patch("core.logic.vscode_user.start_vs_code_user.IDEPaths.get_paths", return_value=win_paths), \
             patch("core.logic.vscode_user.start_vs_code_user.AptIDELogic.verify_and_heal_profile_on_launch") as mock_heal, \
             patch("core.logic.vscode_user.start_vs_code_user.os.name", "nt"), \
             patch("core.logic.vscode_user.start_vs_code_user.subprocess.Popen") as mock_popen:

            ok, err = VSCodeLauncher.launch(self.core, self.project_dir, self.venv_dir)
            self.assertTrue(ok)
            self.assertEqual(err, "")
            mock_interp.assert_called_once_with(self.project_dir, self.venv_dir)
            mock_heal.assert_called_once()
            self.assertTrue(os.path.isdir(ext_dir))

            _, kwargs = mock_popen.call_args
            self.assertTrue(kwargs["shell"])
            self.assertEqual(kwargs["creationflags"], 0x08000000)

        # --- Scenár B: Linux + Cursor AI + chyba pri Popen ---
        self.core.active_ide = IDEType.CURSOR
        lin_paths = {
            "cursor": {
                "is_ready": True,
                "exe_source": "system",
                "exe_path": "/usr/bin/cursor",
                "user_data_dir": user_data_dir,
                "extensions_dir": ext_dir,
                "display_name": "Cursor AI",
            }
        }
        with patch("core.logic.vscode_user.start_vs_code_user.CoreBridge.verify_venv_access", return_value=True), \
             patch("core.logic.vscode_user.start_vs_code_user.VSCodeIntegration.set_default_interpreter"), \
             patch("core.logic.vscode_user.start_vs_code_user.IDEPaths.get_paths", return_value=lin_paths), \
             patch("core.logic.vscode_user.start_vs_code_user.AptIDELogic.verify_and_heal_profile_on_launch"), \
             patch("core.logic.vscode_user.start_vs_code_user.os.name", "posix"), \
             patch("core.logic.vscode_user.start_vs_code_user.subprocess.Popen") as mock_popen_lin:

            ok_lin, err_lin = VSCodeLauncher.launch(self.core, self.project_dir, self.venv_dir)
            self.assertTrue(ok_lin)
            self.assertEqual(err_lin, "")
            _, kwargs_lin = mock_popen_lin.call_args
            self.assertFalse(kwargs_lin["shell"])
            self.assertEqual(kwargs_lin["creationflags"], 0)

        # Zlyhanie Popen vráti lokalizovanú chybu spustenia
        with patch("core.logic.vscode_user.start_vs_code_user.CoreBridge.verify_venv_access", return_value=True), \
             patch("core.logic.vscode_user.start_vs_code_user.VSCodeIntegration.set_default_interpreter"), \
             patch("core.logic.vscode_user.start_vs_code_user.IDEPaths.get_paths", return_value=lin_paths), \
             patch("core.logic.vscode_user.start_vs_code_user.AptIDELogic.verify_and_heal_profile_on_launch"), \
             patch("core.logic.vscode_user.start_vs_code_user.subprocess.Popen", side_effect=OSError("Permission denied")):
            ok_fail, err_fail = VSCodeLauncher.launch(self.core, self.project_dir, self.venv_dir)
            self.assertFalse(ok_fail)
            self.assertIn("Cursor AI", err_fail)
            self.assertIn("Permission denied", err_fail)


# =============================================================================
# SEKCIA 7: SPRÁVA, LIEČENIE A ČISTENIE ROZŠÍRENÍ (apt_ide_logic.py)
# =============================================================================

class TestAptIDELogic(unittest.TestCase):
    """Testy pre kumulatívnu správu rozšírení, tracker účtenku, liečenie a autoremove v AptIDELogic."""

    def setUp(self):
        """Pripraví virtuálne cesty profilu, rozšírení a lokálnych Linker balíčkov."""
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.root = self.tmp_dir.name

        self.users_root = os.path.join(self.root, "users")
        self.profile_dir = os.path.join(self.users_root, "vscode", "dev")
        subdirs = IDEPaths.get_profile_subdirs(self.profile_dir)
        self.user_data_dir = subdirs["data_dir"]
        self.extensions_dir = subdirs["extensions_dir"]
        os.makedirs(self.user_data_dir, exist_ok=True)
        os.makedirs(self.extensions_dir, exist_ok=True)

        self.core = SimpleNamespace(
            active_ide="vscode",
            portable_vscode_path="",
            vscode_users_root=self.users_root,
            get_active_ide_user=lambda: "dev",
        )

    def tearDown(self):
        """Uprace dočasný pracovný adresár."""
        self.tmp_dir.cleanup()

    def test_find_site_packages_dir_windows_and_linux(self):
        """Overí detekciu site-packages v štruktúre Windows (Lib/site-packages) aj Linux (lib/python3.x/site-packages)."""
        # Windows štruktúra
        win_venv = os.path.join(self.root, "win_venv")
        win_sp = os.path.join(win_venv, "Lib", "site-packages")
        os.makedirs(win_sp, exist_ok=True)
        self.assertEqual(AptIDELogic._find_site_packages_dir(win_venv), win_sp)

        # Linux štruktúra
        lin_venv = os.path.join(self.root, "lin_venv")
        lin_sp = os.path.join(lin_venv, "lib", "python3.11", "site-packages")
        os.makedirs(lin_sp, exist_ok=True)
        self.assertEqual(AptIDELogic._find_site_packages_dir(lin_venv), lin_sp)

        # Neexistujúci venv
        self.assertIsNone(AptIDELogic._find_site_packages_dir(os.path.join(self.root, "missing_venv")))

    def test_get_installed_extensions_on_disk_parses_versions(self):
        """Overí parsovanie priečinkov rozšírení na disku (odstránenie verzie a ignorovanie skrytých priečinkov)."""
        os.makedirs(os.path.join(self.extensions_dir, "ms-python.python-2024.4.1"), exist_ok=True)
        os.makedirs(os.path.join(self.extensions_dir, "Charliermarsh.Ruff-0.1.5-win32-x64"), exist_ok=True)
        os.makedirs(os.path.join(self.extensions_dir, ".obsolete"), exist_ok=True)

        installed = AptIDELogic._get_installed_extensions_on_disk(self.extensions_dir)
        self.assertEqual(installed, {
            "ms-python.python": "ms-python.python-2024.4.1",
            "charliermarsh.ruff": "Charliermarsh.Ruff-0.1.5-win32-x64",
        })

    def test_sync_ide_extensions_cumulative_install_and_tracker(self):
        """Overí kumulatívnu synchronizáciu: doinštaluje len chýbajúce rozšírenia a zachová explicitné pluginy."""
        # Už nainštalované rozšírenie na disku (používateľské + jedno balíčkové)
        os.makedirs(os.path.join(self.extensions_dir, "user.theme-1.0.0"), exist_ok=True)
        os.makedirs(os.path.join(self.extensions_dir, "ms-python.python-2024.1.0"), exist_ok=True)

        # Príprava balíčka, ktorý vyžaduje ms-python.python (už je) a charliermarsh.ruff (chýba)
        pkg_dir = os.path.join(self.root, "pkgs", "my_linter_pkg")
        os.makedirs(pkg_dir, exist_ok=True)
        with open(os.path.join(pkg_dir, "local_meta.json"), "w", encoding="utf-8") as f:
            json.dump({"vscode_integration": {"extensions": ["MS-Python.Python", "charliermarsh.ruff"]}}, f)

        packages_to_link = {"my_linter_pkg": {"path": pkg_dir}}

        fake_paths = {
            "vscode": {
                "exe_path": "code",
                "user_data_dir": self.user_data_dir,
                "extensions_dir": self.extensions_dir,
                "display_name": "VS Code",
            }
        }

        mock_proc = MagicMock()
        mock_proc.stdout.readline.side_effect = ["Installing charliermarsh.ruff...\n", ""]
        mock_proc.returncode = 0

        logs = []
        with patch("core.logic.vscode_user.sluzby.apt_ide_logic.IDEPaths.get_paths", return_value=fake_paths), \
             patch("core.logic.vscode_user.sluzby.apt_ide_logic.subprocess.Popen", return_value=mock_proc) as mock_popen:
            AptIDELogic.sync_ide_extensions(self.core, packages_to_link, log_callback=logs.append)

        # Inštalátor sa musel spustiť IBA raz (pre chýbajúci charliermarsh.ruff)
        self.assertEqual(mock_popen.call_count, 1)
        cmd_str = " ".join(mock_popen.call_args[0][0]) if isinstance(mock_popen.call_args[0][0], list) else str(mock_popen.call_args[0][0])
        self.assertIn("charliermarsh.ruff", cmd_str)

        # Kontrola uloženej účtenky (tracker)
        tracker_path = os.path.join(self.user_data_dir, AptIDELogic.TRACKER_FILE_NAME)
        self.assertTrue(os.path.isfile(tracker_path))
        with open(tracker_path, "r", encoding="utf-8") as f:
            tracker = json.load(f)

        self.assertIn("user.theme", tracker["explicit"])
        self.assertEqual(tracker["linked_by_venvhub"]["my_linter_pkg"], ["ms-python.python", "charliermarsh.ruff"])

    def test_clean_orphaned_extensions_deletes_only_orphans(self):
        """Overí, že clean_orphaned_extensions zmaže len osirelé pluginy a chráni explicitné aj linkované."""
        explicit_dir = os.path.join(self.extensions_dir, "user.keep-1.0.0")
        linked_dir = os.path.join(self.extensions_dir, "pkg.keep-2.0.0")
        orphan_dir = os.path.join(self.extensions_dir, "old.orphan-0.9.0")
        for d in (explicit_dir, linked_dir, orphan_dir):
            os.makedirs(d, exist_ok=True)

        tracker_path = os.path.join(self.user_data_dir, AptIDELogic.TRACKER_FILE_NAME)
        AptIDELogic._save_tracker(tracker_path, {
            "explicit": ["user.keep"],
            "linked_by_venvhub": {"pkgA": ["pkg.keep"]},
        })

        fake_paths = {
            "vscode": {
                "exe_path": "code",
                "user_data_dir": self.user_data_dir,
                "extensions_dir": self.extensions_dir,
                "display_name": "VS Code",
            }
        }

        logs = []
        with patch("core.logic.vscode_user.sluzby.apt_ide_logic.IDEPaths.get_paths", return_value=fake_paths), \
             patch("core.logic.vscode_user.sluzby.apt_ide_logic.subprocess.run") as mock_run:
            AptIDELogic.clean_orphaned_extensions(self.core, log_callback=logs.append)

        mock_run.assert_called_once()
        self.assertTrue(os.path.exists(explicit_dir))
        self.assertTrue(os.path.exists(linked_dir))
        self.assertFalse(os.path.exists(orphan_dir))

        # Druhé volanie už nemá žiadne siroty na mazanie
        logs_second = []
        with patch("core.logic.vscode_user.sluzby.apt_ide_logic.IDEPaths.get_paths", return_value=fake_paths):
            AptIDELogic.clean_orphaned_extensions(self.core, log_callback=logs_second.append)
        self.assertTrue(any("Žiadne osirelé" in l or "no_orphans" in l or "✅" in l for l in logs_second))

    def test_verify_and_heal_profile_on_launch(self):
        """Overí bleskovú kontrolu venvhub.json pred štartom editora pre Linux aj Windows venv."""
        lin_venv = os.path.join(self.root, "heal_venv")
        sp_dir = os.path.join(lin_venv, "lib", "python3.12", "site-packages")
        os.makedirs(sp_dir, exist_ok=True)

        pkg_path = os.path.join(self.root, "local_pkgs", "pkg_one")
        with open(os.path.join(sp_dir, "venvhub.json"), "w", encoding="utf-8") as f:
            json.dump({"pkg_one": pkg_path}, f)

        with patch.object(AptIDELogic, "sync_ide_extensions") as mock_sync:
            AptIDELogic.verify_and_heal_profile_on_launch(self.core, lin_venv, dispatcher=MagicMock())
            mock_sync.assert_called_once()
            passed_map = mock_sync.call_args[0][1]
            self.assertEqual(passed_map, {"pkg_one": {"name": "pkg_one", "path": pkg_path}})


# =============================================================================
# SEKCIA 8: SYNCHRONIZÁCIA KONFIGURÁCIÍ .vscode A .cursor (vs_code_json.py)
# =============================================================================

class TestVSCodeIntegration(unittest.TestCase):
    """Testy správy settings.json, tasks.json, keybindings.json a opravy ciest pre .vscode aj .cursor."""

    def setUp(self):
        """Vytvorí dočasný priečinok projektu, venvu a lokálnych balíčkov."""
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.root = self.tmp_dir.name
        self.project_dir = os.path.join(self.root, "project")
        self.venv_root = os.path.join(self.root, "venvs")
        self.venv_path = os.path.join(self.venv_root, "app_env")
        self.local_pkgs_root = os.path.join(self.root, "local_packages")

        os.makedirs(self.project_dir, exist_ok=True)
        os.makedirs(self.venv_path, exist_ok=True)
        os.makedirs(self.local_pkgs_root, exist_ok=True)

    def tearDown(self):
        """Vyčistí dočasný pracovný priestor."""
        self.tmp_dir.cleanup()

    def test_initialize_set_and_remove_interpreter_dual_ide(self):
        """Overí inicializáciu, prepísanie a odstránenie interpretra naraz v .vscode aj .cursor."""
        fake_py_lin = os.path.join(self.venv_path, "bin", "python")

        with patch("core.logic.vscode_user.sluzby.vs_code_json.Paths.get_python_executable_path", return_value=fake_py_lin):
            # 1. Inicializácia zapíše počiatočný interpreter
            VSCodeIntegration.initialize_project_settings(self.project_dir, self.venv_path)

            for ide_dir in (".vscode", ".cursor"):
                s_path = os.path.join(self.project_dir, ide_dir, "settings.json")
                self.assertTrue(os.path.isfile(s_path))
                data = VSCodeIntegration._load_json(s_path)
                self.assertEqual(data["python.defaultInterpreterPath"], fake_py_lin.replace("\\", "/"))
                self.assertTrue(data["python.terminal.activateEnvironment"])

                # Pridáme vlastné používateľské nastavenie a zastaraný envFile
                data["editor.tabSize"] = 2
                data["python.envFile"] = ".env"
                VSCodeIntegration._save_json(s_path, data)

            # 2. Druhá inicializácia nesmie prepísať existujúci interpreter
            other_venv = os.path.join(self.venv_root, "other_env")
            with patch("core.logic.vscode_user.sluzby.vs_code_json.Paths.get_python_executable_path", return_value=os.path.join(other_venv, "bin", "python")):
                VSCodeIntegration.initialize_project_settings(self.project_dir, other_venv)
                data_after_init = VSCodeIntegration._load_json(os.path.join(self.project_dir, ".vscode", "settings.json"))
                self.assertEqual(data_after_init["python.defaultInterpreterPath"], fake_py_lin.replace("\\", "/"))

            # 3. set_default_interpreter prepíše interpreter a vymaže python.envFile
            new_py_win = os.path.join(other_venv, "Scripts", "python.exe")
            with patch("core.logic.vscode_user.sluzby.vs_code_json.Paths.get_python_executable_path", return_value=new_py_win):
                VSCodeIntegration.set_default_interpreter(self.project_dir, other_venv)
                for ide_dir in (".vscode", ".cursor"):
                    data = VSCodeIntegration._load_json(os.path.join(self.project_dir, ide_dir, "settings.json"))
                    self.assertEqual(data["python.defaultInterpreterPath"], new_py_win.replace("\\", "/"))
                    self.assertNotIn("python.envFile", data)
                    self.assertEqual(data["editor.tabSize"], 2)

            # 4. remove_vscode_sync odstráni len venv väzby a zachová editor.tabSize
            VSCodeIntegration.remove_vscode_sync(self.project_dir)
            for ide_dir in (".vscode", ".cursor"):
                s_path = os.path.join(self.project_dir, ide_dir, "settings.json")
                data = VSCodeIntegration._load_json(s_path)
                self.assertNotIn("python.defaultInterpreterPath", data)
                self.assertEqual(data, {"editor.tabSize": 2})

            # Ak zmiznú aj používateľské kľúče a znova odstránime väzby, prázdne súbory sa zmažú
            for ide_dir in (".vscode", ".cursor"):
                s_path = os.path.join(self.project_dir, ide_dir, "settings.json")
                VSCodeIntegration._save_json(s_path, {"python.defaultInterpreterPath": "x"})
            VSCodeIntegration.remove_vscode_sync(self.project_dir)
            self.assertFalse(os.path.exists(os.path.join(self.project_dir, ".vscode")))
            self.assertFalse(os.path.exists(os.path.join(self.project_dir, ".cursor")))

    def test_repair_portable_path_windows_and_linux(self):
        """Overí automatickú opravu ciest interpretra a site-packages pri zmene umiestnenia projektu/USB disku."""
        # Simulácia starých ciest z iného USB disku (napr. E:/.../app_env)
        old_settings = {
            "python.defaultInterpreterPath": "E:/OldDrive/venvs/app_env/Scripts/python.exe",
            "python.venvPath": "E:/OldDrive/venvs",
            "python.analysis.extraPaths": [
                "E:/OldDrive/venvs/app_env/Lib/site-packages/my_pkg",
                "/custom/unchanged/path",
            ],
        }
        vsc_dir = os.path.join(self.project_dir, ".vscode")
        os.makedirs(vsc_dir, exist_ok=True)
        VSCodeIntegration._save_json(os.path.join(vsc_dir, "settings.json"), old_settings)

        # Test opravy pre Linux cieľ
        new_lin_py = os.path.join(self.venv_path, "bin", "python")
        with patch("core.logic.vscode_user.sluzby.vs_code_json.Paths.get_python_executable_path", return_value=new_lin_py), \
             patch("core.logic.vscode_user.sluzby.vs_code_json.os.name", "posix"):
            VSCodeIntegration.repair_portable_path(self.project_dir, self.venv_path, self.local_pkgs_root)

        repaired = VSCodeIntegration._load_json(os.path.join(vsc_dir, "settings.json"))
        self.assertEqual(repaired["python.defaultInterpreterPath"], new_lin_py.replace("\\", "/"))
        self.assertEqual(
            repaired["python.analysis.extraPaths"][0],
            os.path.join(self.venv_path, "lib", "site-packages", "my_pkg").replace("\\", "/"),
        )
        self.assertEqual(repaired["python.analysis.extraPaths"][1], "/custom/unchanged/path")

    def test_sync_local_packages_updates_extra_paths(self):
        """Overí čistenie starých ciest lokálnych balíčkov a pridanie novo vybraných ciest do extraPaths."""
        pkg_a = os.path.join(self.local_pkgs_root, "pkg_a")
        pkg_b = os.path.join(self.local_pkgs_root, "pkg_b")
        os.makedirs(pkg_a, exist_ok=True)
        os.makedirs(pkg_b, exist_ok=True)

        # Prednastavíme starý balíček + vlastnú externú cestu
        vsc_dir = os.path.join(self.project_dir, ".vscode")
        os.makedirs(vsc_dir, exist_ok=True)
        VSCodeIntegration._save_json(os.path.join(vsc_dir, "settings.json"), {
            "python.analysis.extraPaths": [
                pkg_a.replace("\\", "/"),
                "/external/shared/lib",
            ]
        })

        # Synchronizujeme iba pkg_b -> pkg_a sa odstráni, externá cesta ostane
        VSCodeIntegration.sync_local_packages(self.project_dir, [pkg_b], self.local_pkgs_root)
        updated = VSCodeIntegration._load_json(os.path.join(vsc_dir, "settings.json"))
        self.assertEqual(updated["python.analysis.extraPaths"], ["/external/shared/lib", pkg_b.replace("\\", "/")])

    def test_sync_tasks_keybindings_and_settings_with_tracker_isolation(self):
        """Overí injekciu tasks/keybindings/settings cez tracker a bezpečné odstránenie pri deaktivácii balíčka."""
        # Používateľom ručne vytvorené konfigurácie v .vscode, ktoré sa nikdy nesmú zmazať
        vsc_dir = os.path.join(self.project_dir, ".vscode")
        os.makedirs(vsc_dir, exist_ok=True)
        VSCodeIntegration._save_json(os.path.join(vsc_dir, "tasks.json"), {
            "version": "2.0.0",
            "tasks": [{"label": "User Build", "type": "shell", "command": "make"}],
        })
        VSCodeIntegration._save_json(os.path.join(vsc_dir, "keybindings.json"), [
            {"key": "ctrl+alt+u", "command": "user.customCommand"}
        ])
        VSCodeIntegration._save_json(os.path.join(vsc_dir, "settings.json"), {
            "user.keepMe": True
        })

        # Príprava balíčka pkg_tools s tasks, keybindings a settings
        pkg_tools = os.path.join(self.local_pkgs_root, "pkg_tools")
        os.makedirs(pkg_tools, exist_ok=True)
        with open(os.path.join(pkg_tools, "local_meta.json"), "w", encoding="utf-8") as f:
            json.dump({
                "vscode_integration": {
                    "tasks": [{"label": "Run Tool", "type": "shell", "command": "tool"}],
                    "keybindings": [{"key": "ctrl+shift+t", "command": "tool.run"}],
                    "settings": {"tool.enabled": True},
                }
            }, f)

        logs = []
        # 1. Aktivácia balíčka -> injekcia do .vscode aj .cursor
        VSCodeIntegration.sync_vscode_tasks_and_keybindings(
            self.project_dir, [pkg_tools], self.local_pkgs_root, log_callback=logs.append
        )

        for ide_dir in (".vscode", ".cursor"):
            tasks = VSCodeIntegration._load_json(os.path.join(self.project_dir, ide_dir, "tasks.json"))
            keys = VSCodeIntegration._load_json(os.path.join(self.project_dir, ide_dir, "keybindings.json"))
            settings = VSCodeIntegration._load_json(os.path.join(self.project_dir, ide_dir, "settings.json"))
            tracker = VSCodeIntegration._load_json(os.path.join(self.project_dir, ide_dir, "venvhub_tracker.json"))

            self.assertTrue(any(t["label"] == "Run Tool" for t in tasks["tasks"]))
            self.assertTrue(any(k["command"] == "tool.run" for k in keys))
            self.assertTrue(settings["tool.enabled"])
            self.assertIn("pkg_tools", tracker)

        # 2. Deaktivácia balíčka -> zmažú sa len položky balíčka, používateľské zostanú a v .cursor sa prázdne JSONy vymažú
        VSCodeIntegration.sync_vscode_tasks_and_keybindings(
            self.project_dir, [], self.local_pkgs_root, log_callback=logs.append
        )

        # Kontrola .vscode (používateľské položky prežili)
        vsc_tasks = VSCodeIntegration._load_json(os.path.join(vsc_dir, "tasks.json"))
        vsc_keys = VSCodeIntegration._load_json(os.path.join(vsc_dir, "keybindings.json"))
        vsc_settings = VSCodeIntegration._load_json(os.path.join(vsc_dir, "settings.json"))
        self.assertEqual([t["label"] for t in vsc_tasks["tasks"]], ["User Build"])
        self.assertEqual([k["command"] for k in vsc_keys], ["user.customCommand"])
        self.assertEqual(vsc_settings, {"user.keepMe": True})
        self.assertFalse(os.path.exists(os.path.join(vsc_dir, "venvhub_tracker.json")))

        # Kontrola .cursor (keďže bol prázdny, tasks/keybindings/tracker sa z disku odstránili)
        cur_dir = os.path.join(self.project_dir, ".cursor")
        self.assertFalse(os.path.exists(os.path.join(cur_dir, "tasks.json")))
        self.assertFalse(os.path.exists(os.path.join(cur_dir, "keybindings.json")))
        self.assertFalse(os.path.exists(os.path.join(cur_dir, "venvhub_tracker.json")))


if __name__ == "__main__":
    unittest.main(verbosity=2)