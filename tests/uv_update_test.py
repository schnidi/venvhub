# -*- coding: utf-8 -*-
#----------------------------------------------------
# Súbor: test/uv_update_test.py
# Overovací testovací skript pre PackageUpdateService & RequirementsParser
# Spustenie z rootu: python test/uv_update_test.py
#----------------------------------------------------

import os
import sys
import json
import tempfile
import unittest
from unittest.mock import patch, MagicMock

# Pridanie koreňového adresára projektu do sys.path
ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from core.logic.sluzby.requirements_parser import RequirementsParser
from core.logic.sluzby.venv.package_update import PackageUpdateService
from core.logic.sluzby.venv.pack_operation_state import AptState, AptStatusEvent


class DummyCore:
    """Simulovaný core objekt aplikácie."""
    def __init__(self, projects_root: str, active_project: str):
        self.projects_root = projects_root
        self.active_project = active_project
        self.package_manager = "uv"
        self.pip_e_packages_root = ""


class TestPackageUpdateAndParser(unittest.TestCase):

    def setUp(self):
        # Simulované PEP 508 prostredie (Windows + Python 3.14.2)
        self.target_env_win314 = {
            "python_version": "3.14",
            "python_full_version": "3.14.2",
            "sys_platform": "win32",
            "os_name": "nt",
            "platform_system": "Windows",
        }

    # =========================================================================
    # TEST 1: VŠETKY OKRAJOVÉ SCENÁRE PEP 440 A PEP 508 V PARSERI
    # =========================================================================
    def test_01_parser_pep440_and_pep508_version_locking(self):
        print("\n" + "=" * 65)
        print("🧪 [TEST 1] Overujem RequirementsParser.is_version_locked (PEP 440 / PEP 508)")
        print("=" * 65)

        cases = [
            # (riadok, očakávaný_zámok, popis)
            ("colorama==0.4.4", True, "Presná rovnosť (==)"),
            ("click===8.1.7", True, "Arbitrárna rovnosť (===)"),
            ("colorama==0.4.*", True, "Wildcard rovnosť s horným stropom (== 0.4.*)"),
            ("crayons<0.5.0", True, "Horný strop (<)"),
            ("idna<=3.7", True, "Horný strop (<=)"),
            ("colorama~=0.4.4", True, "Kompatibilné vydanie (~= strop 0.5)"),
            ("requests>=2.0,<3.0", True, "Kombinovaný rozsah s horným stropom"),
            ("git+https://github.com/schnidi/python_packages.git#subdirectory=pydiskinfo", True, "Git VCS zdroj"),
            ("-e pip1", True, "Editovateľný projekt (-e)"),
            ("pkg @ https://example.com/pkg-1.0.whl", True, "PEP 508 direct URL reference"),

            # Otvorené verzie (NESMÚ byť zamknuté -> majú sa updatovať)
            ("cowsay", False, "Čistý balíček bez verzie"),
            ("colorama>=0.4.0", False, "Dolná hranica (>=)"),
            ("six>1.15.0", False, "Dolná hranica (>)"),
            ("certifi!=2024.2.2", False, "Iba vylúčenie jednej verzie (!=)"),

            # PEP 508 Markery prostredia (NESMÚ zmiasť detekciu operátorov!)
            ('iniconfig>=2.0.0; python_version < "3.10"', False, "Neplatný marker (< 3.10 na Py 3.14) -> neblokuje"),
            ('tomli>=2.0.0; python_version < "3.11"', False, "Neplatný marker (< 3.11 na Py 3.14) -> neblokuje"),
            ('uvloop>=0.19.0; sys_platform == "linux" or python_version < "3.8"', False, "Neplatný marker (linux na win32) -> neblokuje"),
            ('pluggy>=1.0.0; sys_platform == "win32" and python_version >= "3.12"', False, "Platný marker s ==/=<, ale otvorená verzia (>=") ,
            ('colorama==0.4.4; sys_platform == "win32"', True, "Platný marker a zamknutá verzia (==)"),
        ]

        for line, expected, desc in cases:
            result = RequirementsParser.is_version_locked(line, target_env=self.target_env_win314)
            icon = "🔒 LOCKED" if result else "🔓 OPEN  "
            print(f"  {icon} | {desc:<52} | {line}")
            self.assertEqual(result, expected, f"Chyba pri '{line}' ({desc}): očakávané {expected}, dostal som {result}")

        print("✅ [TEST 1] Všetkých 19 PEP 440 / PEP 508 prípadov prešlo na 100 %.")

    # =========================================================================
    # TEST 2: KOMPLETNÝ TRACE UPDATE_ALL (FILTRE + STREAM + INSTALL_SYNC + RICH HANDLER)
    # =========================================================================
    def test_02_update_all_full_flow_and_filters(self):
        print("\n" + "=" * 65)
        print("🧪 [TEST 2] Simulujem kompletný beh PackageUpdateService.update_all (UV)")
        print("=" * 65)

        with tempfile.TemporaryDirectory() as tmp_dir:
            project_dir = os.path.join(tmp_dir, "projects", "DemoProject")
            venv_dir = os.path.join(tmp_dir, "venvs", "demo_venv")
            os.makedirs(project_dir, exist_ok=True)
            os.makedirs(venv_dir, exist_ok=True)

            req_file = os.path.join(project_dir, "requirements.txt")
            with open(req_file, "w", encoding="utf-8") as f:
                f.write("\n".join([
                    "colorama==0.4.4",                                              # Zamknutý ==
                    "crayons~=0.4.0",                                               # Zamknutý ~=
                    'pluggy>=1.0.0; sys_platform == "win32" and python_version >= "3.12"', # Otvorený >= s platným markerom
                    'iniconfig>=2.0.0; python_version < "3.10"',                    # Neplatný marker na 3.14
                    "requests[socks]>=2.28.0",                                      # Otvorený >= s extras
                    "certifi",                                                      # Otvorený bez verzie
                ]))

            core = DummyCore(projects_root=os.path.join(tmp_dir, "projects"), active_project="DemoProject")

            # Falošný výstup z `uv pip list --outdated --format=json`
            outdated_json = json.dumps([
                {"name": "colorama", "version": "0.4.4", "latest_version": "0.4.6"},
                {"name": "crayons", "version": "0.4.0", "latest_version": "0.5.0"},
                {"name": "pluggy", "version": "1.6.0", "latest_version": "1.7.0"},
                {"name": "requests", "version": "2.31.0", "latest_version": "2.34.2"},
                {"name": "certifi", "version": "2024.0.0", "latest_version": "2026.10.23"},
                {"name": "my-linker-dep", "version": "1.0.0", "latest_version": "2.0.0"},
                {"name": "moj-test-balicek", "version": "0.1.0", "latest_version": "0.2.0"},
                {"name": "cowsay", "version": "6.0", "latest_version": "6.1"},
            ])

            # Zaznamenáme všetky príkazy, ktoré PackageUpdateService pošle do dispečera
            captured_calls = {}
            logs = []
            events = []

            def fake_log(msg):
                logs.append(msg)
                print(msg)

            def fake_status(ev: AptStatusEvent):
                events.append(ev)

            # Mock dispečera
            mock_dispatcher = MagicMock()
            def dispatcher_get(action, **kwargs):
                captured_calls.setdefault(action, []).append(kwargs)
                return ["dummy_cmd", action]
            mock_dispatcher.get.side_effect = dispatcher_get

            # Mock subprocess.run (upgrade_pip + list_outdated_json)
            def fake_run(cmd, **kwargs):
                res = MagicMock()
                res.returncode = 0
                res.stderr = ""
                if "list_outdated_json" in cmd:
                    res.stdout = outdated_json
                else:
                    res.stdout = ""
                return res

            # Mock subprocess.Popen (Krok 4: upgrade_multiple)
            def fake_popen(cmd, **kwargs):
                proc = MagicMock()
                proc.returncode = 0
                proc.stdout = iter([
                    "Using Python 3.14.2 environment at: " + venv_dir + "\n",
                    "Resolved 6 packages in 150ms\n",
                    "Installed 4 packages in 85ms\n",
                    "+ certifi==2026.10.23\n",
                    "+ pluggy==1.7.0\n",
                    "+ requests==2.34.2\n",
                    "+ urllib3==2.8.0\n",
                ])
                proc.wait.return_value = 0
                return proc

            # Mock AptLogic.install_sync (Krok 5), aby sme videli rich_handler pre EXTRAS_SYNCING
            def fake_install_sync(core, venv_path, log_callback=None, req_file_path=None, status_callback=None):
                if log_callback:
                    log_callback("📦 [APT: STATE 1 - DIFF] Comparing requirements.txt requirements against JSON state...")
                    log_callback("✅ [APT: STATE 2 - INSTALL] All required packages and versions are intact.")
                if status_callback:
                    status_callback(AptStatusEvent(
                        state=AptState.EXTRAS_SYNCING,
                        message="",
                        data={
                            "parent": "requests",
                            "requested_extras": ["socks"],
                            "resolved_children": ["pysocks"],
                            "context": "requirements",
                        }
                    ))
                if log_callback:
                    log_callback("🔗 [APT: STATE 3 - EXTRAS] Bound extras for 'requests': pysocks")
                    log_callback("--- Running UV dependency integrity check... ---")
                    log_callback("✅ [APT: DONE] Full state cycle completed successfully.")
                return True

            with patch("core.logic.sluzby.venv.package_update.Paths.get_project_path", return_value=project_dir), \
                 patch("core.logic.sluzby.venv.package_update.Paths.get_requirements_txt_path", return_value=req_file), \
                 patch("core.logic.sluzby.venv.package_update.PackageManagerFactory.get_dispatcher", return_value=mock_dispatcher), \
                 patch("core.logic.sluzby.venv.package_update.subprocess.run", side_effect=fake_run), \
                 patch("core.logic.sluzby.venv.package_update.subprocess.Popen", side_effect=fake_popen), \
                 patch("core.logic.sluzby.venv.package_update.AptLogic._load_state_data", return_value={}), \
                 patch("core.logic.sluzby.venv.package_update.AptLogic._get_target_env", return_value=self.target_env_win314), \
                 patch("core.logic.sluzby.venv.package_update.AptLogic.get_all_linker_required_packages", return_value={"my-linker-dep"}), \
                 patch("core.logic.sluzby.venv.package_update.AptLogic.get_editable_packages", return_value=[{"name": "moj-test-balicek"}]), \
                 patch("core.logic.sluzby.venv.package_update.AptLogic.get_all_editable_required_packages", return_value={"cowsay"}), \
                 patch("core.logic.sluzby.venv.package_update.AptLogic.install_sync", side_effect=fake_install_sync) as mock_sync:

                result = PackageUpdateService.update_all(
                    venv_path=venv_dir,
                    core=core,
                    manager_type="uv",
                    log_callback=fake_log,
                    status_callback=fake_status
                )

            # -----------------------------------------------------------------
            # OVERENIA (ASSERTS)
            # -----------------------------------------------------------------
            self.assertTrue(result, "update_all mal vrátiť True")

            # 1. Overenie, či boli zavolané všetky fázy dispečera
            self.assertIn("upgrade_pip", captured_calls, "Chýba Krok 1: upgrade_pip")
            self.assertIn("list_outdated_json", captured_calls, "Chýba Krok 2: list_outdated_json")
            self.assertIn("upgrade_multiple", captured_calls, "Chýba Krok 4: upgrade_multiple")

            # 2. Overenie presného zoznamu balíčkov, ktoré prešli cez APT ochranné filtre do Krok 4
            upgraded_pkgs = set(captured_calls["upgrade_multiple"][0]["packages"])
            expected_upgraded = {"pluggy", "requests", "certifi"}
            self.assertEqual(
                upgraded_pkgs, expected_upgraded,
                f"Zlé filtrovanie! Očakávané na upgrade: {expected_upgraded}, skutočne poslané: {upgraded_pkgs}"
            )

            # 3. Overenie, že zakázané/chránené balíčky sa tam nedostali
            for forbidden in ("colorama", "crayons", "my-linker-dep", "moj-test-balicek", "cowsay"):
                self.assertNotIn(forbidden, upgraded_pkgs, f"Chránený balíček '{forbidden}' sa nemal upgradovať!")

            # 4. Overenie, že sa zavolal Krok 5 (AptLogic.install_sync) s req_file_path
            mock_sync.assert_called_once()
            self.assertEqual(mock_sync.call_args.kwargs.get("req_file_path"), req_file)

            # 5. Overenie jednotného vizuálu (čiara, hlavička, stromček, extras detekcia, DONE)
            full_output = "\n".join(logs)
            self.assertIn("=" * 55, full_output, "Chýba 55-znaková deliaca čiara")
            self.assertIn("[PackageUpdateService]", full_output, "Chýba hlavička služby")
            self.assertIn("┌─ certifi==2026.10.23", full_output, "Chýba stromčekové formátovanie prvého riadku")
            self.assertIn("└─ urllib3==2.8.0", full_output, "Chýba stromčekové formátovanie posledného riadku")
            self.assertIn("[EXTRAS DETEKCIA (requirements)]", full_output, "Chýba rich handler pre EXTRAS_SYNCING")
            self.assertIn("--- DONE ---", full_output, "Chýba záverečná značka --- DONE ---")

            print("\n✅ [TEST 2] Kompletný tok, filtre aj vizuálny výstup prešli na 100 %.")

    # =========================================================================
    # TEST 3: SCENÁR KEĎ SÚ VŠETKY BALÍČKY NAJNOVŠIE (PRESKOČENIE KROKU 4)
    # =========================================================================
    def test_03_update_all_when_nothing_outdated(self):
        print("\n" + "=" * 65)
        print("🧪 [TEST 3] Simulujem beh PackageUpdateService, keď sú všetky balíčky aktuálne")
        print("=" * 65)

        with tempfile.TemporaryDirectory() as tmp_dir:
            project_dir = os.path.join(tmp_dir, "projects", "DemoProject")
            venv_dir = os.path.join(tmp_dir, "venvs", "demo_venv")
            os.makedirs(project_dir, exist_ok=True)
            os.makedirs(venv_dir, exist_ok=True)
            req_file = os.path.join(project_dir, "requirements.txt")
            with open(req_file, "w", encoding="utf-8") as f:
                f.write("pluggy>=1.0.0\n")

            core = DummyCore(projects_root=os.path.join(tmp_dir, "projects"), active_project="DemoProject")
            mock_dispatcher = MagicMock()
            mock_dispatcher.get.side_effect = lambda action, **kw: ["dummy_cmd", action]

            def fake_run(cmd, **kwargs):
                res = MagicMock()
                res.returncode = 0
                res.stderr = ""
                res.stdout = "[]" if "list_outdated_json" in cmd else ""
                return res

            logs = []
            with patch("core.logic.sluzby.venv.package_update.Paths.get_project_path", return_value=project_dir), \
                 patch("core.logic.sluzby.venv.package_update.Paths.get_requirements_txt_path", return_value=req_file), \
                 patch("core.logic.sluzby.venv.package_update.PackageManagerFactory.get_dispatcher", return_value=mock_dispatcher), \
                 patch("core.logic.sluzby.venv.package_update.subprocess.run", side_effect=fake_run), \
                 patch("core.logic.sluzby.venv.package_update.AptLogic._load_state_data", return_value={}), \
                 patch("core.logic.sluzby.venv.package_update.AptLogic.install_sync", return_value=True) as mock_sync:

                result = PackageUpdateService.update_all(
                    venv_path=venv_dir,
                    core=core,
                    manager_type="uv",
                    log_callback=lambda m: (logs.append(m), print(m))[1]
                )

            self.assertTrue(result)
            mock_sync.assert_called_once()
            self.assertIn("--- DONE ---", "\n".join(logs))
            print("✅ [TEST 3] Vetva bez zastaraných balíčkov prešla na 100 %.")


if __name__ == "__main__":
    unittest.main(verbosity=2)