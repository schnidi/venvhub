#----------------------------------------------------
# Súbor: tests/uv_setup_test.py
# Bezhlavý (headless) test pluginu uv_setup a servisnej vrstvy UVMenuService.
# Spustenie:
#   python tests/uv_setup_test.py
# alebo:
#   pytest tests/uv_setup_test.py -v
#----------------------------------------------------

import os
import sys
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from core.logic.sluzby.system.uv import uv_setup
from core.logic.sluzby.system.uv.uv_setup import (
    UVStateManager,
    UVSetupStatus,
    UVSetupError,
    UVMessageKey,
    TargetOS,
    get_default_uv_cache_dir,
)


FAKE_UV_BIN = r"C:\fake\uv.exe" if sys.platform == "win32" else "/fake/uv"


class Test01PluginIsolation(unittest.TestCase):
    """Overí, že uv_setup je 100 % izolovaný od VenvHubu a Qt (pripravený na PyPI)."""

    def test_import_from_project_does_not_drag_core_or_qt(self):
        probe = (
            "import sys; "
            f"sys.path.insert(0, {str(PROJECT_ROOT)!r}); "
            "import core.logic.sluzby.system.uv.uv_setup as p; "
            "loaded = list(sys.modules.keys()); "
            "forbidden = [m for m in loaded if "
            "m.startswith(('PyQt6', 'PySide6', 'core._path', 'core.logic.path_logic', "
            "'core.logic.sluzby.language_bridge', 'core.logic.sluzby.system.uv.uv_menu_service'))]; "
            "assert not forbidden, f'Nežiadúce moduly načítané pri importe pluginu: {forbidden}'; "
            "print(p.PLUGIN_ID)"
        )
        proc = subprocess.run(
            [sys.executable, "-c", probe],
            cwd=str(PROJECT_ROOT),
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, msg=proc.stderr or proc.stdout)
        self.assertEqual(proc.stdout.strip(), "uv_setup")

    def test_standalone_pypi_import_without_core_package(self):
        uv_parent_dir = PROJECT_ROOT / "core" / "logic" / "sluzby" / "system" / "uv"
        probe = (
            "import sys; "
            f"sys.path.insert(0, {str(uv_parent_dir)!r}); "
            "import uv_setup; "
            "rep = uv_setup.evaluate({'os': 'linux', 'run_mode': 'static', 'package_manager': 'pip'}, verify_binary=False); "
            "assert rep.status.value == 'INACTIVE'; "
            "print('OK')"
        )
        with tempfile.TemporaryDirectory() as empty_cwd:
            proc = subprocess.run(
                [sys.executable, "-c", probe],
                cwd=empty_cwd,
                capture_output=True,
                text=True,
                check=False,
            )
        self.assertEqual(proc.returncode, 0, msg=proc.stderr or proc.stdout)
        self.assertEqual(proc.stdout.strip(), "OK")


class Test02UVSetupPluginLogic(unittest.TestCase):
    """Testy vstupov (kontext + config) a výstupov nízkoúrovňového pluginu uv_setup."""

    def setUp(self):
        self.manager = UVStateManager()

    @patch("core.logic.sluzby.system.uv.uv_setup.state_manager.probe_uv_version", return_value=(True, "uv 0.6.0", ""))
    @patch("core.logic.sluzby.system.uv.uv_setup.state_manager.find_uv_executable", return_value=FAKE_UV_BIN)
    def test_pip_mode_is_inactive_and_hides_schema(self, _mock_find, _mock_probe):
        ctx = {"os": "windows", "run_mode": "static", "package_manager": "pip"}

        schema = uv_setup.get_config_schema(ctx)
        self.assertEqual(schema, [])

        report = self.manager.evaluate(context=ctx, config={"custom_cache_enabled": True, "offline": True})
        self.assertEqual(report.status, UVSetupStatus.INACTIVE)
        self.assertFalse(report.should_show_ui)
        self.assertFalse(report.is_uv_active)
        self.assertEqual(report.directive.set_env, {})
        self.assertIn("UV_CACHE_DIR", report.directive.unset_env)
        self.assertIn("UV_OFFLINE", report.directive.unset_env)

        env = self.manager.build_subprocess_env(
            base_env={"PATH": "/bin", "UV_CACHE_DIR": "/old", "UV_OFFLINE": "1"},
            context=ctx,
        )
        self.assertNotIn("UV_CACHE_DIR", env)
        self.assertNotIn("UV_OFFLINE", env)
        self.assertEqual(env["PATH"], "/bin")

    @patch("core.logic.sluzby.system.uv.uv_setup.state_manager.probe_uv_version", return_value=(True, "uv 0.6.0", ""))
    @patch("core.logic.sluzby.system.uv.uv_setup.state_manager.find_uv_executable", return_value=FAKE_UV_BIN)
    def test_static_uv_custom_cache_and_offline_dictate(self, _mock_find, _mock_probe):
        with tempfile.TemporaryDirectory() as tmp_cache:
            ctx = {"os": "linux", "run_mode": "static", "package_manager": "uv", "network_mode": "online"}
            cfg = {"custom_cache_enabled": True, "cache_dir_path": tmp_cache, "offline": True}

            schema = uv_setup.get_config_schema(ctx)
            self.assertGreater(len(schema), 0)

            report = self.manager.evaluate(context=ctx, config=cfg)
            self.assertEqual(report.status, UVSetupStatus.ACTIVE)
            self.assertTrue(report.should_show_ui)
            self.assertTrue(report.custom_cache_active)
            self.assertTrue(report.offline_active)
            self.assertFalse(report.is_fallback_active)

            expected_dir = os.path.abspath(tmp_cache)
            self.assertEqual(report.directive.set_env.get("UV_CACHE_DIR"), expected_dir)
            self.assertEqual(report.directive.set_env.get("UV_OFFLINE"), "1")

            env = self.manager.build_subprocess_env(base_env={"PATH": "/usr/bin"}, context=ctx, config=cfg)
            self.assertEqual(env["UV_CACHE_DIR"], expected_dir)
            self.assertEqual(env["UV_OFFLINE"], "1")

            cfg_online = {"custom_cache_enabled": True, "cache_dir_path": tmp_cache, "offline": False}
            env_online = self.manager.build_subprocess_env(base_env=env, context=ctx, config=cfg_online)
            self.assertEqual(env_online["UV_CACHE_DIR"], expected_dir)
            self.assertNotIn("UV_OFFLINE", env_online)

    @patch("core.logic.sluzby.system.uv.uv_setup.state_manager.probe_uv_version", return_value=(True, "uv 0.6.0", ""))
    @patch("core.logic.sluzby.system.uv.uv_setup.state_manager.find_uv_executable", return_value=FAKE_UV_BIN)
    def test_portable_guard_blocks_custom_cache_by_default(self, _mock_find, _mock_probe):
        with tempfile.TemporaryDirectory() as tmp_cache:
            ctx = {"os": "windows", "run_mode": "portable", "package_manager": "uv"}
            cfg = {"custom_cache_enabled": True, "cache_dir_path": tmp_cache, "offline": True}

            report = self.manager.evaluate(context=ctx, config=cfg)
            self.assertEqual(report.status, UVSetupStatus.PORTABLE_GUARD)
            self.assertTrue(report.should_show_ui)
            self.assertFalse(report.custom_cache_active)
            self.assertTrue(report.offline_active)
            self.assertNotIn("UV_CACHE_DIR", report.directive.set_env)
            self.assertIn("UV_CACHE_DIR", report.directive.unset_env)
            self.assertEqual(report.directive.set_env.get("UV_OFFLINE"), "1")

    @patch("core.logic.sluzby.system.uv.uv_setup.state_manager.find_uv_executable", return_value="")
    def test_fallback_to_standard_when_uv_binary_missing(self, _mock_find):
        with tempfile.TemporaryDirectory() as tmp_cache:
            ctx = {"os": "linux", "run_mode": "static", "package_manager": "uv"}
            cfg = {"custom_cache_enabled": True, "cache_dir_path": tmp_cache, "offline": True}

            report = self.manager.evaluate(context=ctx, config=cfg)
            self.assertEqual(report.status, UVSetupStatus.STANDARD_FALLBACK)
            self.assertTrue(report.is_fallback_active)
            self.assertFalse(report.is_uv_active)
            self.assertEqual(report.directive.set_env, {})
            self.assertIn("UV_CACHE_DIR", report.directive.unset_env)
            self.assertIn("UV_OFFLINE", report.directive.unset_env)

    @patch("core.logic.sluzby.system.uv.uv_setup.state_manager.probe_uv_version", return_value=(False, "", "segfault"))
    @patch("core.logic.sluzby.system.uv.uv_setup.state_manager.find_uv_executable", return_value=FAKE_UV_BIN)
    def test_fallback_to_standard_when_uv_execution_fails(self, _mock_find, _mock_probe):
        ctx = {"os": "macos", "run_mode": "static", "package_manager": "uv"}
        report = self.manager.evaluate(context=ctx, config={"offline": True})

        self.assertEqual(report.status, UVSetupStatus.STANDARD_FALLBACK)
        self.assertTrue(report.is_fallback_active)
        self.assertEqual(report.directive.set_env, {})

    @patch("core.logic.sluzby.system.uv.uv_setup.state_manager.probe_uv_version", return_value=(True, "uv 0.6.0", ""))
    @patch("core.logic.sluzby.system.uv.uv_setup.state_manager.find_uv_executable", return_value=FAKE_UV_BIN)
    def test_fallback_when_cache_path_is_invalid_file(self, _mock_find, _mock_probe):
        with tempfile.NamedTemporaryFile(delete=False) as tmp_file:
            bad_path = tmp_file.name

        try:
            ctx = {"os": "linux", "run_mode": "static", "package_manager": "uv"}
            cfg = {"custom_cache_enabled": True, "cache_dir_path": bad_path, "offline": False}

            report = self.manager.evaluate(context=ctx, config=cfg)
            self.assertEqual(report.status, UVSetupStatus.STANDARD_FALLBACK)
            self.assertTrue(report.is_fallback_active)
            self.assertFalse(report.custom_cache_active)
            self.assertIn("UV_CACHE_DIR", report.directive.unset_env)
            self.assertNotIn("UV_CACHE_DIR", report.directive.set_env)
        finally:
            if os.path.exists(bad_path):
                os.remove(bad_path)

    def test_multi_os_context_resolution(self):
        self.assertEqual(uv_setup.resolve_os("win32"), TargetOS.WINDOWS)
        self.assertEqual(uv_setup.resolve_os("darwin"), TargetOS.MACOS)
        self.assertEqual(uv_setup.resolve_os("posix"), TargetOS.LINUX)

        self.assertTrue(get_default_uv_cache_dir(TargetOS.WINDOWS).lower().endswith(os.path.join("uv", "cache")))
        self.assertTrue(get_default_uv_cache_dir(TargetOS.MACOS).endswith(os.path.join("Caches", "uv")))
        self.assertTrue(get_default_uv_cache_dir(TargetOS.LINUX).endswith("uv"))

    @patch("core.logic.sluzby.system.uv.uv_setup.state_manager.probe_uv_version", return_value=(True, "uv 0.6.0", ""))
    @patch("core.logic.sluzby.system.uv.uv_setup.state_manager.find_uv_executable", return_value=FAKE_UV_BIN)
    def test_stateful_transitions_and_reset_to_standard(self, _mock_find, _mock_probe):
        with tempfile.TemporaryDirectory() as tmp_cache:
            r1 = self.manager.evaluate(
                context={"os": "linux", "run_mode": "static", "package_manager": "uv"},
                config={"custom_cache_enabled": True, "cache_dir_path": tmp_cache, "offline": True},
            )
            self.assertEqual(r1.status, UVSetupStatus.ACTIVE)
            self.assertTrue(r1.custom_cache_active)

            r2 = self.manager.reset_to_standard()
            self.assertFalse(r2.custom_cache_active)
            self.assertFalse(r2.offline_active)
            self.assertEqual(r2.directive.set_env, {})
            self.assertIn("UV_CACHE_DIR", r2.directive.unset_env)
            self.assertIn("UV_OFFLINE", r2.directive.unset_env)

    def test_custom_translator_callback(self):
        def fake_sk_translator(key: str, default: str) -> str:
            if key == UVMessageKey.ERR_CACHE_PATH_EMPTY.value:
                return "Chýba cesta ku cache!"
            return default

        err = UVSetupError(UVMessageKey.ERR_CACHE_PATH_EMPTY)
        self.assertEqual(err.format_message(translator=fake_sk_translator), "Chýba cesta ku cache!")


class Test03ServiceLayerAndDynamicMenu(unittest.TestCase):
    """Testy servisnej vrstvy (UVMenuService + UVVault + UVPluginAdapter) bez zásahu do reálneho configu."""

    def test_dynamic_menu_lifecycle(self):
        from core.logic.sluzby.system.uv.uv_menu_service import UVMenuService

        with tempfile.TemporaryDirectory() as tmp_dir:
            fake_config_file = os.path.join(tmp_dir, "config.json")
            custom_cache_dir = os.path.join(tmp_dir, "my_uv_cache")
            os.makedirs(custom_cache_dir, exist_ok=True)

            with (
                patch("core._path.Paths.get_config_file_path", return_value=fake_config_file),
                patch(
                    "core.logic.path_logic.portable.PortablePathLogic.encode_path",
                    side_effect=lambda p: f"UUID_ENC::{p}",
                ),
                patch(
                    "core.logic.path_logic.portable.PortablePathLogic.resolve_path",
                    side_effect=lambda p: (p.replace("UUID_ENC::", ""), True),
                ),
                patch(
                    "core.logic.sluzby.language_bridge.LanguageBridge.translate",
                    side_effect=lambda _k, default: default,
                ),
                patch(
                    "core.logic.sluzby.system.uv.uv_setup.state_manager.find_uv_executable",
                    return_value=FAKE_UV_BIN,
                ),
                patch(
                    "core.logic.sluzby.system.uv.uv_setup.state_manager.probe_uv_version",
                    return_value=(True, "uv 0.6.0", ""),
                ),
            ):
                pip_ctx = {"os": "windows", "run_mode": "static", "package_manager": "pip"}
                self.assertFalse(UVMenuService.has_menu_data(context=pip_ctx))
                pip_menu = UVMenuService.get_menu_data(context=pip_ctx)
                self.assertFalse(pip_menu["has_data"])
                self.assertEqual(pip_menu["fields"], [])

                uv_ctx = {"os": "windows", "run_mode": "static", "package_manager": "uv"}
                self.assertTrue(UVMenuService.has_menu_data(context=uv_ctx))

                saved_menu = UVMenuService.save_menu_data(
                    {
                        "custom_cache_enabled": True,
                        "cache_dir_path": custom_cache_dir,
                        "offline": True,
                        "reset_standard_action": "ignored_button_value",
                    },
                    context=uv_ctx,
                    apply_env=False,
                )
                self.assertTrue(saved_menu["has_data"])
                self.assertEqual(saved_menu["status"], "ACTIVE")
                self.assertEqual(saved_menu["active_cache_dir"], os.path.abspath(custom_cache_dir))

                with open(fake_config_file, "r", encoding="utf-8") as f:
                    stored_json = json.load(f)
                uv_stored = stored_json["system"]["uv_setup"]
                self.assertEqual(uv_stored["cache_dir_path"], f"UUID_ENC::{custom_cache_dir}")
                self.assertNotIn("reset_standard_action", uv_stored)

                proc_env = UVMenuService.get_uv_process_env(base_env={"PATH": "/bin"}, context=uv_ctx)
                self.assertEqual(proc_env["UV_CACHE_DIR"], os.path.abspath(custom_cache_dir))
                self.assertEqual(proc_env["UV_OFFLINE"], "1")

                reset_menu = UVMenuService.trigger_action("reset_to_standard", context=uv_ctx)
                self.assertTrue(reset_menu["has_data"])
                proc_env_after = UVMenuService.get_uv_process_env(base_env=proc_env, context=uv_ctx)
                self.assertNotIn("UV_CACHE_DIR", proc_env_after)
                self.assertNotIn("UV_OFFLINE", proc_env_after)


class Test04OfflineAndCustomBinary(unittest.TestCase):
    """Testy offline režimu (UV_OFFLINE=1), vlastnej cesty k uv a reálnej uv binárky."""

    def test_offline_sync_into_os_environ_and_switch_back_online(self):
        manager = UVStateManager()
        with (
            patch("core.logic.sluzby.system.uv.uv_setup.state_manager.find_uv_executable", return_value=FAKE_UV_BIN),
            patch("core.logic.sluzby.system.uv.uv_setup.state_manager.probe_uv_version", return_value=(True, "uv 0.6.0", "")),
        ):
            orig_offline = os.environ.get("UV_OFFLINE")
            orig_cache = os.environ.get("UV_CACHE_DIR")
            try:
                ctx = {"os": "windows", "run_mode": "static", "package_manager": "uv"}

                rep_off = manager.apply_to_os_environ(context=ctx, config={"offline": True})
                self.assertTrue(rep_off.offline_active)
                self.assertEqual(os.environ.get("UV_OFFLINE"), "1")

                rep_on = manager.apply_to_os_environ(context=ctx, config={"offline": False})
                self.assertFalse(rep_on.offline_active)
                self.assertNotIn("UV_OFFLINE", os.environ)
            finally:
                if orig_offline is None:
                    os.environ.pop("UV_OFFLINE", None)
                else:
                    os.environ["UV_OFFLINE"] = orig_offline
                if orig_cache is None:
                    os.environ.pop("UV_CACHE_DIR", None)
                else:
                    os.environ["UV_CACHE_DIR"] = orig_cache

    def test_custom_uv_binary_path_valid_and_invalid(self):
        manager = UVStateManager()
        with tempfile.TemporaryDirectory() as tmp_dir:
            ext = ".exe" if sys.platform == "win32" else ""
            fake_custom_uv = os.path.join(tmp_dir, f"custom_uv{ext}")
            with open(fake_custom_uv, "w", encoding="utf-8") as f:
                f.write("stub")
            if sys.platform != "win32":
                os.chmod(fake_custom_uv, 0o755)

            ctx = {"os": sys.platform, "run_mode": "static", "package_manager": "uv"}

            with patch("core.logic.sluzby.system.uv.uv_setup.state_manager.probe_uv_version", return_value=(True, "uv 0.6.1", "")):
                rep_ok = manager.evaluate(context=ctx, config={"uv_binary_path": fake_custom_uv})
                self.assertEqual(rep_ok.status, UVSetupStatus.ACTIVE)
                self.assertEqual(rep_ok.uv_executable, os.path.abspath(fake_custom_uv))

            rep_bad = manager.evaluate(
                context=ctx,
                config={"uv_binary_path": os.path.join(tmp_dir, f"missing{ext}"), "offline": True},
            )
            self.assertEqual(rep_bad.status, UVSetupStatus.STANDARD_FALLBACK)
            self.assertTrue(rep_bad.is_fallback_active)
            self.assertEqual(rep_bad.directive.set_env, {})

    def test_real_uv_respects_cache_dir_and_offline_env(self):
        uv_exe = shutil.which("uv") or uv_setup.find_uv_executable()
        if not uv_exe:
            self.skipTest("Skutočné uv nie je na tomto PC nainštalované.")

        with tempfile.TemporaryDirectory() as tmp_cache:
            ctx = {"run_mode": "static", "package_manager": "uv"}

            env_cache = uv_setup.build_subprocess_env(
                base_env=os.environ,
                context=ctx,
                config={
                    "custom_cache_enabled": True,
                    "cache_dir_path": tmp_cache,
                    "offline": False,
                    "uv_binary_path": uv_exe,
                },
            )
            proc_cache = subprocess.run(
                [uv_exe, "cache", "dir"],
                env=env_cache,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc_cache.returncode, 0, msg=proc_cache.stderr)
            self.assertEqual(
                os.path.normcase(os.path.abspath(proc_cache.stdout.strip())),
                os.path.normcase(os.path.abspath(tmp_cache)),
            )

            env_offline = uv_setup.build_subprocess_env(
                base_env=os.environ,
                context=ctx,
                config={
                    "custom_cache_enabled": True,
                    "cache_dir_path": tmp_cache,
                    "offline": True,
                    "uv_binary_path": uv_exe,
                },
            )
            proc_off = subprocess.run(
                [
                    uv_exe,
                    "pip",
                    "install",
                    "--dry-run",
                    "--python",
                    sys.executable,
                    "venvhub-offline-probe-nonexistent==99.99.99",
                ],
                env=env_offline,
                capture_output=True,
                text=True,
                check=False,
            )
            combined_out = (proc_off.stdout + "\n" + proc_off.stderr).lower()
            self.assertNotEqual(proc_off.returncode, 0, msg="Offline režim mal zablokovať inštaláciu mimo cache.")
            self.assertTrue(
                any(word in combined_out for word in ("offline", "cache", "network")),
                msg=f"Neočakávaný výstup uv v offline režime:\n{proc_off.stdout}\n{proc_off.stderr}",
            )


if __name__ == "__main__":
    unittest.main(verbosity=2)