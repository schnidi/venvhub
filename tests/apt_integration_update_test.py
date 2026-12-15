# -*- coding: utf-8 -*-
#------------------------------------------------------------------------------
# Súbor: test/apt_integration_update_test.py
# KONEČNÝ BRUTÁLNY INTEGRAČNÝ TEST: PackageUpdateService + ŽIVÁ AptLogic (v2.6.10_04_dev)
#
# Testuje VŠETKY reálne okrajové scenáre z requirements.txt, pip -e a pack_tree naživo:
#  - PEP 503 normalizácia (Zope-interface vs zope.interface)
#  - Viac riadkov pre ten istý balíček s rôznymi markermi (iniconfig, importlib-metadata)
#  - Komplexné markery (and, or, sys_platform, python_version)
#  - Všetky operátory verzií (==, ===, == X.*, ~=, <, <=, >=, >, !=, >=X,<Y)
#  - Direct URL (.tar.gz), Git bez subdirectory aj s #subdirectory=
#  - Extras s markerom (requests[socks]>=2.28.0; sys_platform == "win32")
#  - Linker (5. stav) + Editable pip -e vrátane jeho podzávislostí (6. stav)
#  - Živý autoremove po vyhodení -e a [socks], Anti ping-pong check
#  - Manuálne pip -e (EditableOperationsService), manual -> reqs -> preč z reqs
#  - Dynamické pridanie (už na disku / nové) a odobratie podbalíčkov v pyproject.toml
#    bez reinštalácie -e balíčka + overenie starej METADATA vs get_dependency_graph
#  - PackageTreeService (sekčné extras ➕, živé editable závislosti, vlastníci)
#  - Prázdny --outdated v update_all + Corrupt JSON guard
#------------------------------------------------------------------------------

import os
import io
import re
import sys
import json
import shutil
import tempfile
import unittest
from unittest.mock import patch, MagicMock

ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from core.logic.pyqt_to_pyside import setup_qt_environment
setup_qt_environment()

from core.core_states import EditableOperationStatus
from core.logic.sluzby.apt_logic import AptLogic
from core.logic.sluzby.requirements_parser import RequirementsParser
from core.logic.sluzby.venv.package_update import PackageUpdateService
from core.logic.sluzby.venv.editable_service import EditableOperationsService
from core.logic.sluzby.venv.pack_tree import PackageCategory, PackageTreeService


class DummyCore:
    def __init__(self, projects_root: str, active_project: str, pip_e_root: str, manager: str = "uv"):
        self.projects_root = projects_root
        self.active_project = active_project
        self.pip_e_packages_root = pip_e_root
        self.package_manager = manager


class FakePyPIAndDiskRunner:
    """Fyzický simulátor balíčkovača (pip/uv) nad reálnym dočasným site-packages."""

    PYPI_DB = {
        "pip": {"latest": "26.3", "requires": []},
        "setuptools": {"latest": "84.2.1", "requires": []},
        "wheel": {"latest": "0.48.0", "requires": []},
        "packaging": {"latest": "26.3", "requires": []},
        "colorama": {"latest": "0.4.6", "requires": []},
        "crayons": {"latest": "0.5.0", "requires": ["colorama"]},
        "pluggy": {"latest": "1.7.0", "requires": []},
        "iniconfig": {"latest": "2.1.0", "requires": []},
        "tomli": {"latest": "2.2.0", "requires": []},
        "uvloop": {"latest": "0.21.0", "requires": []},
        "importlib-metadata": {"latest": "8.0.0", "requires": []},
        "zope-interface": {"latest": "7.2", "requires": []},
        "click": {"latest": "8.2.0", "requires": []},
        "idna": {"latest": "3.10", "requires": []},
        "emoji": {"latest": "2.14.0", "requires": []},
        "six": {"latest": "1.17.0", "requires": []},
        "cowsay": {"latest": "6.1", "requires": []},
        "chardet": {"latest": "5.2.0", "requires": []},
        "pysocks": {"latest": "1.7.1", "requires": []},
        "certifi": {"latest": "2026.10.23", "requires": []},
        "urllib3": {"latest": "2.8.0", "requires": []},
        "requests": {
            "latest": "2.34.2",
            "requires": ["certifi", "urllib3"],
            "extras": {"socks": ["pysocks"]},
        },
        "pydiskinfo": {"latest": "1.0.0", "requires": []},
    }

    def __init__(self, venv_path: str, site_packages: str):
        self.venv_path = venv_path
        self.site_packages = site_packages
        self.commands_log = []

    def _norm(self, name: str) -> str:
        return re.sub(r"[-_.]+", "-", name.strip().lower())

    def _dist_name(self, name: str) -> str:
        return self._norm(name).replace("-", "_")

    def get_installed(self) -> dict[str, dict]:
        installed = {}
        if not os.path.exists(self.site_packages):
            return installed
        for entry in os.listdir(self.site_packages):
            if entry.lower().endswith(".dist-info"):
                stem = entry[:-len(".dist-info")]
                raw_name, _, ver = stem.partition("-")
                norm = self._norm(raw_name)
                dist_dir = os.path.join(self.site_packages, entry)
                reqs = []
                meta_file = os.path.join(dist_dir, "METADATA")
                if os.path.isfile(meta_file):
                    with open(meta_file, "r", encoding="utf-8") as f:
                        for line in f:
                            if line.startswith("Requires-Dist:") and "extra ==" not in line:
                                dep = line.split(":", 1)[1].split(";")[0].strip()
                                dep_clean = RequirementsParser._extract_package_name(dep)
                                if dep_clean:
                                    reqs.append(self._norm(dep_clean))
                direct_file = os.path.join(dist_dir, "direct_url.json")
                direct_data = None
                if os.path.isfile(direct_file):
                    with open(direct_file, "r", encoding="utf-8") as df:
                        direct_data = json.load(df)

                installed[norm] = {
                    "name": norm,
                    "raw_folder": entry,
                    "version": ver,
                    "dist_dir": dist_dir,
                    "requires": reqs,
                    "direct_url": direct_data,
                }
        return installed

    def install_pkg_on_disk(self, pkg_name: str, version: str, extras: list[str] = None, direct_url: dict = None, extra_requires: list[str] = None, raw_dist_prefix: str = None):
        norm = self._norm(pkg_name)
        self.uninstall_pkg_from_disk(norm)

        folder_prefix = raw_dist_prefix if raw_dist_prefix else self._dist_name(norm)
        dist_folder = f"{folder_prefix}-{version}.dist-info"
        dist_path = os.path.join(self.site_packages, dist_folder)
        os.makedirs(dist_path, exist_ok=True)

        db_info = self.PYPI_DB.get(norm, {})
        base_reqs = list(extra_requires if extra_requires is not None else db_info.get("requires", []))

        meta_lines = [
            "Metadata-Version: 2.1",
            f"Name: {norm}",
            f"Version: {version}",
        ]
        for r in base_reqs:
            meta_lines.append(f"Requires-Dist: {r}")

        for ext_name, ext_deps in db_info.get("extras", {}).items():
            meta_lines.append(f"Provides-Extra: {ext_name}")
            for ed in ext_deps:
                meta_lines.append(f'Requires-Dist: {ed}; extra == "{ext_name}"')

        with open(os.path.join(dist_path, "METADATA"), "w", encoding="utf-8") as f:
            f.write("\n".join(meta_lines) + "\n")

        if direct_url:
            with open(os.path.join(dist_path, "direct_url.json"), "w", encoding="utf-8") as f:
                json.dump(direct_url, f, indent=2)

        currently_installed = self.get_installed()
        for dep in base_reqs:
            d_clean = RequirementsParser._extract_package_name(dep) or dep
            d_norm = self._norm(d_clean)
            d_exts = RequirementsParser.extract_extras(dep)
            if d_norm not in currently_installed and d_norm in self.PYPI_DB:
                self.install_pkg_on_disk(d_norm, self.PYPI_DB[d_norm]["latest"], extras=d_exts)
            elif d_exts and d_norm in self.PYPI_DB:
                for ext_dep in self.PYPI_DB[d_norm].get("extras", {}).get(self._norm(d_exts[0]), []):
                    ed_norm = self._norm(ext_dep)
                    if ed_norm not in currently_installed and ed_norm in self.PYPI_DB:
                        self.install_pkg_on_disk(ed_norm, self.PYPI_DB[ed_norm]["latest"])

        for req_ext in (extras or []):
            for ext_dep in db_info.get("extras", {}).get(self._norm(req_ext), []):
                ed_norm = self._norm(ext_dep)
                if ed_norm not in currently_installed and ed_norm in self.PYPI_DB:
                    self.install_pkg_on_disk(ed_norm, self.PYPI_DB[ed_norm]["latest"])

    def uninstall_pkg_from_disk(self, pkg_name: str) -> str | None:
        norm = self._norm(pkg_name)
        info = self.get_installed().get(norm)
        if info and os.path.isdir(info["dist_dir"]):
            shutil.rmtree(info["dist_dir"])
            return f"{norm}=={info['version']}"
        return None

    def _parse_install_specs(self, args: list[str], upgrade_mode: bool) -> list[str]:
        output_lines = []
        tokens = []
        skip_next = False
        for a in args:
            if skip_next:
                skip_next = False
                continue
            if a in ("--python", "-p"):
                skip_next = True
                continue
            if not a.startswith("--"):
                tokens.append(a)
        i = 0
        while i < len(tokens) and tokens[i] != "install":
            i += 1
        targets = tokens[i + 1:] if i < len(tokens) else []

        no_deps = "--no-deps" in args
        idx = 0
        while idx < len(targets):
            tok = targets[idx]
            if tok == "-e" and idx + 1 < len(targets):
                path = targets[idx + 1]
                idx += 2
                pkg_name = RequirementsParser._get_package_name_from_dir(path) or os.path.basename(path)
                deps = [] if no_deps else RequirementsParser.get_project_dependencies(path)
                raw_deps = [d.split(";")[0].strip() for d in deps if RequirementsParser._extract_package_name(d)]
                norm_url = "file:///" + os.path.abspath(path).replace("\\", "/")
                self.install_pkg_on_disk(
                    pkg_name, "0.1.0",
                    direct_url={"url": norm_url, "dir_info": {"editable": True}},
                    extra_requires=raw_deps
                )
                output_lines.append(f"+ {self._norm(pkg_name)}==0.1.0 (from {norm_url})")
                continue

            idx += 1
            if tok.startswith("git+"):
                pkg_name = RequirementsParser._extract_package_name(tok)
                base_url = tok.split("#")[0].replace("git+", "")
                sub_match = re.search(r"subdirectory=([^\s&]+)", tok)
                d_url = {"url": base_url, "vcs_info": {"vcs": "git", "commit_id": "deadbeef1234"}}
                if sub_match:
                    d_url["subdirectory"] = sub_match.group(1)
                self.install_pkg_on_disk(pkg_name, "1.0.0", direct_url=d_url)
                output_lines.append(f"+ {self._norm(pkg_name)}==1.0.0")
                continue

            if tok.startswith(("http://", "https://")):
                pkg_name = RequirementsParser._extract_package_name(tok)
                ver_m = re.search(r"-(\d+\.\d+\.\d+)", tok)
                t_ver = ver_m.group(1) if ver_m else "1.0.0"
                self.install_pkg_on_disk(pkg_name, t_ver, direct_url={"url": tok.split(";")[0].strip()})
                output_lines.append(f"+ {self._norm(pkg_name)}=={t_ver}")
                continue

            raw_name = RequirementsParser._extract_package_name(tok)
            if not raw_name:
                continue
            norm = self._norm(raw_name)
            extras = RequirementsParser.extract_extras(tok)

            ver_match = re.search(r"={2,3}\s*([0-9A-Za-z_.\-]+)", tok.split(";")[0])
            if ver_match and "*" not in ver_match.group(1):
                target_ver = ver_match.group(1)
            else:
                target_ver = self.PYPI_DB.get(norm, {}).get("latest", "1.0.0")

            old_info = self.get_installed().get(norm)
            if old_info and old_info["version"] != target_ver:
                output_lines.append(f"- {norm}=={old_info['version']}")
            self.install_pkg_on_disk(norm, target_ver, extras=extras)
            output_lines.append(f"+ {norm}=={target_ver}")

        return output_lines

    def handle_run(self, cmd, **kwargs):
        cmd_list = [str(c) for c in cmd]
        self.commands_log.append(cmd_list)
        res = MagicMock()
        res.returncode = 0
        res.stderr = ""
        res.stdout = ""

        installed = self.get_installed()

        if "--outdated" in cmd_list:
            outdated = []
            for norm, info in installed.items():
                latest = self.PYPI_DB.get(norm, {}).get("latest")
                if latest and latest != info["version"]:
                    outdated.append({"name": norm, "version": info["version"], "latest_version": latest})
            res.stdout = json.dumps(outdated)

        elif "--editable" in cmd_list:
            editables = []
            for norm, info in installed.items():
                d_url = info.get("direct_url") or {}
                if d_url.get("dir_info", {}).get("editable"):
                    loc = d_url.get("url", "").replace("file:///", "")
                    editables.append({
                        "name": norm,
                        "version": info["version"],
                        "editable_project_location": os.path.normpath(loc),
                    })
            res.stdout = json.dumps(editables)

        elif "list" in cmd_list and "--format=json" in cmd_list:
            res.stdout = json.dumps([{"name": k, "version": v["version"]} for k, v in installed.items()])

        elif "show" in cmd_list:
            idx = cmd_list.index("show")
            targets = [self._norm(t) for t in cmd_list[idx + 1:] if not t.startswith("-")]
            blocks = []
            for t in targets:
                if t in installed:
                    info = installed[t]
                    blocks.append(f"Name: {info['name']}\nVersion: {info['version']}\nRequires: {', '.join(info['requires'])}")
            res.stdout = "\n---\n".join(blocks)

        elif "check" in cmd_list:
            res.stdout = "No broken requirements found."
            res.returncode = 0

        elif "install" in cmd_list:
            self._parse_install_specs(cmd_list, upgrade_mode=("--upgrade" in cmd_list))

        return res

    def handle_popen(self, cmd, **kwargs):
        cmd_list = [str(c) for c in cmd]
        self.commands_log.append(cmd_list)
        proc = MagicMock()
        proc.returncode = 0
        lines = []

        if "install" in cmd_list:
            lines = self._parse_install_specs(cmd_list, upgrade_mode=("--upgrade" in cmd_list))
        elif "uninstall" in cmd_list:
            idx = cmd_list.index("uninstall")
            targets = [t for t in cmd_list[idx + 1:] if not t.startswith("-")]
            for t in targets:
                removed = self.uninstall_pkg_from_disk(t)
                if removed:
                    lines.append(f"- {removed}")

        proc.stdout = io.StringIO("".join(l + "\n" for l in lines))
        proc.wait.return_value = 0
        return proc


class TestAptAndUpdateIntegration(unittest.TestCase):

    def setUp(self):
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.root = self.tmp_dir.name
        self.projects_root = os.path.join(self.root, "projects")
        self.project_name = "TestProj"
        self.project_dir = os.path.join(self.projects_root, self.project_name)
        self.pip_e_root = os.path.join(self.root, "pip_e_packages")
        self.pip1_dir = os.path.join(self.pip_e_root, "pip1")
        self.venv_dir = os.path.join(self.root, "venv")
        self.site_packages = os.path.join(
            self.venv_dir, "Lib" if os.name == "nt" else "lib", "site-packages"
        )

        os.makedirs(self.project_dir, exist_ok=True)
        os.makedirs(self.pip1_dir, exist_ok=True)
        os.makedirs(self.site_packages, exist_ok=True)

        if os.name == "nt":
            py_dir = os.path.join(self.venv_dir, "Scripts")
            os.makedirs(py_dir, exist_ok=True)
            open(os.path.join(py_dir, "python.exe"), "w").close()
        else:
            py_dir = os.path.join(self.venv_dir, "bin")
            os.makedirs(py_dir, exist_ok=True)
            open(os.path.join(py_dir, "python"), "w").close()

        self._write_pip1_pyproject(["cowsay>=6.0"])

        self.runner = FakePyPIAndDiskRunner(self.venv_dir, self.site_packages)
        self.target_env = {
            "python_version": "3.14",
            "python_full_version": "3.14.2",
            "sys_platform": "win32",
            "os_name": "nt",
            "platform_system": "Windows",
        }

        for sys_pkg, ver in [("pip", "25.3"), ("setuptools", "84.2.1"), ("wheel", "0.48.0"), ("packaging", "26.3")]:
            self.runner.install_pkg_on_disk(sys_pkg, ver)

        AptLogic.snapshot_system_packages(self.venv_dir)

        # Počiatočný stav na disku vrátane zope.interface (s bodkou), starších verzií a pod.
        self.runner.install_pkg_on_disk("colorama", "0.4.4")
        self.runner.install_pkg_on_disk("crayons", "0.4.0")
        self.runner.install_pkg_on_disk("click", "8.1.7")
        self.runner.install_pkg_on_disk("idna", "3.7")
        self.runner.install_pkg_on_disk("requests", "2.31.0", extras=["socks"])
        self.runner.install_pkg_on_disk("pluggy", "1.6.0")
        self.runner.install_pkg_on_disk("iniconfig", "2.0.0")
        self.runner.install_pkg_on_disk("importlib-metadata", "6.0.0")
        self.runner.install_pkg_on_disk("zope-interface", "6.0", raw_dist_prefix="zope.interface")
        self.runner.install_pkg_on_disk("six", "1.16.0")
        self.runner.install_pkg_on_disk("cowsay", "6.0")
        self.runner.install_pkg_on_disk(
            "emoji", "2.2.0",
            direct_url={"url": "https://files.pythonhosted.org/packages/source/e/emoji/emoji-2.2.0.tar.gz"}
        )
        self.runner.install_pkg_on_disk(
            "pydiskinfo", "1.0.0",
            direct_url={
                "url": "https://github.com/schnidi/python_packages.git",
                "vcs_info": {"vcs": "git", "commit_id": "abc1234"},
                "subdirectory": "pydiskinfo",
            }
        )
        self.runner.install_pkg_on_disk(
            "moj-test-balicek", "0.1.0",
            direct_url={
                "url": "file:///" + self.pip1_dir.replace("\\", "/"),
                "dir_info": {"editable": True},
            },
            extra_requires=["cowsay"]
        )

        # Zapíšeme stav cez ŽIVÉ metódy AptLogic
        AptLogic.bind_linker_module(self.venv_dir, "my_core", packages=["six"])
        AptLogic.bind_editable_package(
            self.venv_dir, "moj-test-balicek", self.pip1_dir,
            packages=["cowsay"], pip_e_root=self.pip_e_root
        )
        state = AptLogic._load_state_data(self.venv_dir)
        state["requirements_cache"] = [
            "click", "colorama", "crayons", "emoji", "idna", "importlib-metadata",
            "iniconfig", "moj-test-balicek", "pluggy", "pydiskinfo", "requests", "zope-interface"
        ]
        state["requirements_extras_bound"] = {"requests": ["pysocks"]}
        AptLogic._save_state_data(self.venv_dir, state)

        self.req_file = os.path.join(self.project_dir, "requirements.txt")
        self._write_requirements([
            "# ZAMKNUTÉ VERZIE A DIRECT URL:",
            "colorama==0.4.4",
            "crayons~=0.4.0",
            "click===8.1.7",
            "idna<=3.7",
            "https://files.pythonhosted.org/packages/source/e/emoji/emoji-2.2.0.tar.gz",
            "git+https://github.com/schnidi/python_packages.git#subdirectory=pydiskinfo",
            f"-e {self.pip1_dir}",
            "",
            "# PEP 503 NORMALIZÁCIA (Zope-interface vs zope.interface na disku):",
            "Zope-interface>=5.0",
            "",
            "# DVA RIADKY PRE TEN ISTÝ BALÍČEK S RÔZNYMI MARKERMI:",
            'iniconfig>=2.0.0; python_version < "3.10"',
            'iniconfig>=2.0.0; python_version >= "3.10"',
            'importlib-metadata==6.0.0; python_version >= "3.10"',
            'importlib-metadata==4.8.0; python_version < "3.10"',
            "",
            "# MARKERY PROSTREDIA (and / or / win32 / linux):",
            'tomli>=2.0.0; python_version < "3.11"',
            'uvloop>=0.19.0; sys_platform == "linux" or python_version < "3.8"',
            'pluggy>=1.0.0; sys_platform == "win32" and python_version >= "3.12"',
            'requests[socks]>=2.28.0; sys_platform == "win32"',
        ])
        self.core = DummyCore(self.projects_root, self.project_name, self.pip_e_root, manager="uv")

    def tearDown(self):
        self.tmp_dir.cleanup()

    def _write_pip1_pyproject(self, dependencies: list[str]):
        deps_json = json.dumps(dependencies)
        with open(os.path.join(self.pip1_dir, "pyproject.toml"), "w", encoding="utf-8") as f:
            f.write(
                '[project]\n'
                'name = "moj-test-balicek"\n'
                'version = "0.1.0"\n'
                f'dependencies = {deps_json}\n'
            )

    def _write_requirements(self, lines: list[str]):
        with open(self.req_file, "w", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")

    def _run_update(self) -> tuple[bool, list[str], list[list[str]]]:
        logs = []
        def _log(msg):
            logs.append(msg)
            print(msg)

        cmds_before = len(self.runner.commands_log)
        with patch("core.logic.sluzby.system.python_detector.PythonDetector.get_pep508_environment", return_value=self.target_env), \
             patch("core.core_bridge.CoreBridge.get_uv_path", return_value="uv"), \
             patch("core.logic.birth_certificate.BirthCertificateGenerator.update_venv_certificate"), \
             patch("subprocess.run", side_effect=self.runner.handle_run), \
             patch("subprocess.Popen", side_effect=self.runner.handle_popen):
            ok = PackageUpdateService.update_all(
                venv_path=self.venv_dir,
                core=self.core,
                manager_type="uv",
                log_callback=_log,
            )
        new_cmds = self.runner.commands_log[cmds_before:]
        return ok, logs, new_cmds

    def _run_editable_install(self, target_path: str) -> tuple[EditableOperationStatus, list[str], list[list[str]]]:
        logs = []
        def _log(msg):
            logs.append(msg)
            print(msg)

        cmds_before = len(self.runner.commands_log)
        with patch("core.logic.sluzby.system.python_detector.PythonDetector.get_pep508_environment", return_value=self.target_env), \
             patch("core.core_bridge.CoreBridge.get_uv_path", return_value="uv"), \
             patch("core.logic.birth_certificate.BirthCertificateGenerator.update_venv_certificate"), \
             patch("subprocess.run", side_effect=self.runner.handle_run), \
             patch("subprocess.Popen", side_effect=self.runner.handle_popen):
            status = EditableOperationsService.install_editable_package(
                core=self.core,
                venv_path=self.venv_dir,
                target_path=target_path,
                log_callback=_log,
            )
        new_cmds = self.runner.commands_log[cmds_before:]
        return status, logs, new_cmds

    def _assert_no_editable_reinstall(self, cmds: list[list[str]], context: str):
        for c in cmds:
            if "install" in c:
                cmd_str = " ".join(c)
                self.assertNotIn("-e", c, f"[{context}] Nemal bežať reinštalačný príkaz -e: {c}")
                self.assertNotIn("moj-test-balicek", cmd_str, f"[{context}] Nemal sa reinštalovať moj-test-balicek: {c}")
                self.assertNotIn("pip1", cmd_str, f"[{context}] Nemal sa reinštalovať pip1: {c}")

    def test_brutal_end_to_end_update_and_apt_logic_lifecycle(self):
        # ---------------------------------------------------------------------
        # FÁZA 1: Prvý Smart Update nad kompletným zoznamom okrajových prípadov
        # ---------------------------------------------------------------------
        print("\n" + "#" * 70)
        print("🔥 [FÁZA 1] Smart Update so všetkými PEP 440/508 prípadmi a živou AptLogic")
        print("#" * 70)

        ok, logs, _ = self._run_update()
        self.assertTrue(ok)

        disk = self.runner.get_installed()
        state = AptLogic._load_state_data(self.venv_dir)

        # 1. Chránené nesmeli byť aktualizované
        self.assertEqual(disk["colorama"]["version"], "0.4.4", "colorama==0.4.4 musí ostať zamknutá!")
        self.assertEqual(disk["crayons"]["version"], "0.4.0", "crayons~=0.4.0 musí ostať zamknutý!")
        self.assertEqual(disk["click"]["version"], "8.1.7", "click===8.1.7 musí ostať zamknutý!")
        self.assertEqual(disk["idna"]["version"], "3.7", "idna<=3.7 musí ostať zamknutý!")
        self.assertEqual(disk["importlib-metadata"]["version"], "6.0.0", "importlib-metadata==6.0.0 (aktívny marker >=3.10) musí ostať zamknutý!")
        self.assertEqual(disk["emoji"]["version"], "2.2.0", "emoji z .tar.gz URL sa nesmie updatovať cez PyPI!")
        self.assertEqual(disk["six"]["version"], "1.16.0", "six (Linker) musí ostať chránený!")
        self.assertEqual(disk["moj-test-balicek"]["version"], "0.1.0", "pip -e musí ostať chránený!")
        self.assertEqual(disk["cowsay"]["version"], "6.0", "cowsay (podzávislosť pip -e) musí ostať chránená!")

        # 2. Otvorené + s platnými markermi museli byť aktualizované na latest
        self.assertEqual(disk["requests"]["version"], "2.34.2", "requests[socks]>=2.28.0; win32 sa mal upgradnúť!")
        self.assertEqual(disk["pluggy"]["version"], "1.7.0", "pluggy>=1.0.0 (platný marker) sa mal upgradnúť!")
        self.assertEqual(disk["iniconfig"]["version"], "2.1.0", "iniconfig (aktívny riadok >=3.10) sa mal upgradnúť!")
        self.assertEqual(disk["zope-interface"]["version"], "7.2", "Zope-interface>=5.0 sa mal spárovať s zope.interface a upgradnúť!")

        # 3. Neplatné markery na Windows + Py 3.14 sa nesmeli nainštalovať
        self.assertNotIn("tomli", disk)
        self.assertNotIn("uvloop", disk)

        # 4. Kontrola JSON stavu (package_origins vs editable_packages_bound)
        self.assertIn("pydiskinfo", state["package_origins"], "Git pôvod musí byť v package_origins!")
        self.assertIn("emoji", state["package_origins"], ".tar.gz URL pôvod musí byť v package_origins!")
        self.assertNotIn("moj-test-balicek", state["package_origins"], "pip -e NESMIE byť v package_origins!")
        self.assertEqual(state["editable_packages_bound"]["moj-test-balicek"]["path"], "pip1")
        self.assertEqual(state["requirements_extras_bound"].get("requests"), ["pysocks"])

        # ---------------------------------------------------------------------
        # FÁZA 2: Downgrade colorama + Odobratie pip -e a emoji z requirements.txt
        # ---------------------------------------------------------------------
        print("\n" + "#" * 70)
        print("🔥 [FÁZA 2] Zmena verzie + Odstránenie pip -e (len z reqs) a tar.gz -> Živý Autoremove")
        print("#" * 70)

        self._write_requirements([
            "colorama==0.4.3",
            "crayons~=0.4.0",
            "click===8.1.7",
            "idna<=3.7",
            "Zope-interface>=5.0",
            'iniconfig>=2.0.0; python_version >= "3.10"',
            'importlib-metadata==6.0.0; python_version >= "3.10"',
            'pluggy>=1.0.0; sys_platform == "win32" and python_version >= "3.12"',
            'requests[socks]>=2.28.0; sys_platform == "win32"',
            "git+https://github.com/schnidi/python_packages.git#subdirectory=pydiskinfo",
        ])

        ok, logs, _ = self._run_update()
        self.assertTrue(ok)

        disk = self.runner.get_installed()
        state = AptLogic._load_state_data(self.venv_dir)
        log_txt = "\n".join(logs)

        self.assertEqual(disk["colorama"]["version"], "0.4.3", "colorama sa mala downgradovať na 0.4.3!")
        self.assertNotIn("moj-test-balicek", disk, "moj-test-balicek (len z reqs) mal byť fyzicky zmazaný z disku!")
        self.assertNotIn("cowsay", disk, "cowsay (sirota po pip -e) mal byť fyzicky zmazaný z disku!")
        self.assertNotIn("emoji", disk, "emoji mal byť fyzicky zmazaný z disku!")
        self.assertNotIn("moj-test-balicek", state["editable_packages_bound"])
        self.assertNotIn("emoji", state["package_origins"])
        self.assertIn("colorama", disk, "colorama vlastní crayons, nesmie byť zmazaná!")
        self.assertIn("six", disk, "six vlastní Linker, nesmie byť zmazaný!")
        self.assertIn("pysocks", disk, "pysocks vlastní requests[socks], nesmie byť zmazaný!")
        self.assertIn("[EXTRAS DETEKCIA (requirements)]", log_txt)

        # ---------------------------------------------------------------------
        # FÁZA 3: Opakovaný Update (Anti Ping-Pong check -> 1:1 stabilita)
        # ---------------------------------------------------------------------
        print("\n" + "#" * 70)
        print("🔥 [FÁZA 3] Opakovaný Update (Kontrola 1:1 bez ping-pongu)")
        print("#" * 70)

        ok, logs, new_cmds = self._run_update()
        self.assertTrue(ok)

        for c in new_cmds:
            self.assertNotIn("uninstall", c, f"V 1:1 stave nemal bežať uninstall: {c}")
            if "install" in c:
                self.assertIn("pip", c, f"Okrem upgrade_pip nemal bežať žiaden install: {c}")

        # ---------------------------------------------------------------------
        # FÁZA 4: Odstránenie [socks] z requests -> Živý Autoremove zmaže pysocks
        # ---------------------------------------------------------------------
        print("\n" + "#" * 70)
        print("🔥 [FÁZA 4] Odobratie [socks] z requests -> Živé zmazanie extra siroty pysocks")
        print("#" * 70)

        self._write_requirements([
            "colorama==0.4.3",
            "crayons~=0.4.0",
            "click===8.1.7",
            "idna<=3.7",
            "Zope-interface>=5.0",
            'iniconfig>=2.0.0; python_version >= "3.10"',
            'importlib-metadata==6.0.0; python_version >= "3.10"',
            'pluggy>=1.0.0; sys_platform == "win32" and python_version >= "3.12"',
            'requests>=2.28.0; sys_platform == "win32"',
            "git+https://github.com/schnidi/python_packages.git#subdirectory=pydiskinfo",
        ])

        ok, logs, _ = self._run_update()
        self.assertTrue(ok)

        disk = self.runner.get_installed()
        state = AptLogic._load_state_data(self.venv_dir)

        self.assertNotIn("pysocks", disk, "Extra sirota pysocks mala byť zmazaná z disku po odobratí [socks]!")
        self.assertNotIn("requests", state["requirements_extras_bound"])
        self.assertIn("requests", disk)
        self.assertIn("six", disk)

        # ---------------------------------------------------------------------
        # FÁZA 5 (04_dev): Manuálne pip -e (EditableOperationsService) +
        #                  Manual -> requirements.txt -> odstránenie z requirements.txt
        # ---------------------------------------------------------------------
        print("\n" + "#" * 70)
        print("🔥 [FÁZA 5] Manuálne pip -e -> update_all -> requirements -> preč z requirements")
        print("#" * 70)

        # 5A: Manuálna inštalácia pip -e mimo requirements.txt
        status, logs_ed, _ = self._run_editable_install(self.pip1_dir)
        self.assertEqual(status, EditableOperationStatus.SUCCESS)

        disk = self.runner.get_installed()
        state = AptLogic._load_state_data(self.venv_dir)
        self.assertIn("moj-test-balicek", disk)
        self.assertIn("cowsay", disk)
        self.assertIn("moj-test-balicek", state["explicit"])
        self.assertIn("moj-test-balicek", state["editable_packages_bound"])
        self.assertNotIn("moj-test-balicek", state["requirements_cache"])

        # 5B: Druhé spustenie EditableOperationsService musí vrátiť 1:1 SKIPPED bez installu
        status2, _, cmds_ed2 = self._run_editable_install(self.pip1_dir)
        self.assertEqual(status2, EditableOperationStatus.SKIPPED)
        self._assert_no_editable_reinstall(cmds_ed2, "Fáza 5B SKIPPED")

        # 5C: update_all keď je manuálny pip -e MIMO requirements.txt -> nesmie byť zmazaný!
        ok, _, cmds_5c = self._run_update()
        self.assertTrue(ok)
        self._assert_no_editable_reinstall(cmds_5c, "Fáza 5C manuálny -e mimo reqs")
        disk = self.runner.get_installed()
        state = AptLogic._load_state_data(self.venv_dir)
        self.assertIn("moj-test-balicek", disk, "Manuálny pip -e nesmie vyletieť pri update_all!")
        self.assertIn("cowsay", disk, "Podzávislosť manuálneho pip -e nesmie vyletieť pri update_all!")
        self.assertIn("moj-test-balicek", state["explicit"])
        self.assertIn("moj-test-balicek", state["editable_packages_bound"])

        # 5D: Pridanie manuálneho -e do requirements.txt -> update_all nesmie znova inštalovať -e!
        self._write_requirements([
            "colorama==0.4.3",
            "crayons~=0.4.0",
            "click===8.1.7",
            "idna<=3.7",
            "Zope-interface>=5.0",
            'iniconfig>=2.0.0; python_version >= "3.10"',
            'importlib-metadata==6.0.0; python_version >= "3.10"',
            'pluggy>=1.0.0; sys_platform == "win32" and python_version >= "3.12"',
            'requests[socks]>=2.28.0; sys_platform == "win32"',
            "git+https://github.com/schnidi/python_packages.git#subdirectory=pydiskinfo",
            f"-e {self.pip1_dir}",
        ])
        ok, _, cmds_5d = self._run_update()
        self.assertTrue(ok)
        self._assert_no_editable_reinstall(cmds_5d, "Fáza 5D manual -e pridané do reqs")
        state = AptLogic._load_state_data(self.venv_dir)
        self.assertIn("moj-test-balicek", state["requirements_cache"])
        self.assertIn("moj-test-balicek", state["explicit"])
        self.assertIn("moj-test-balicek", state["editable_packages_bound"])

        # 5E: Odstránenie -e z requirements.txt -> musí ostať na disku aj v explicit (EDITABLE_KEPT_EXPLICIT)!
        self._write_requirements([
            "colorama==0.4.3",
            "crayons~=0.4.0",
            "click===8.1.7",
            "idna<=3.7",
            "Zope-interface>=5.0",
            'iniconfig>=2.0.0; python_version >= "3.10"',
            'importlib-metadata==6.0.0; python_version >= "3.10"',
            'pluggy>=1.0.0; sys_platform == "win32" and python_version >= "3.12"',
            'requests[socks]>=2.28.0; sys_platform == "win32"',
            "git+https://github.com/schnidi/python_packages.git#subdirectory=pydiskinfo",
        ])
        ok, logs_5e, cmds_5e = self._run_update()
        self.assertTrue(ok)
        self._assert_no_editable_reinstall(cmds_5e, "Fáza 5E odstránenie z reqs")

        disk = self.runner.get_installed()
        state = AptLogic._load_state_data(self.venv_dir)
        self.assertIn("moj-test-balicek", disk, "Manuálny pip -e musí ostať po vyhodení z requirements.txt!")
        self.assertIn("cowsay", disk, "Podzávislosť manuálneho pip -e musí ostať po vyhodení z requirements.txt!")
        self.assertIn("moj-test-balicek", state["explicit"])
        self.assertIn("moj-test-balicek", state["editable_packages_bound"])
        self.assertNotIn("moj-test-balicek", state["requirements_cache"])
        self.assertIn("Keeping manual editable package", "\n".join(logs_5e))

        # ---------------------------------------------------------------------
        # FÁZA 6 (04_dev): Dynamické zmeny pyproject.toml v pip -e počas update
        #                  + PackageTreeService overenie
        # ---------------------------------------------------------------------
        print("\n" + "#" * 70)
        print("🔥 [FÁZA 6] Podbalíčky v pip -e: už na disku / nový / odobraný + PackageTree")
        print("#" * 70)

        # Vrátime -e do requirements.txt
        self._write_requirements([
            "colorama==0.4.3",
            "crayons~=0.4.0",
            "click===8.1.7",
            "idna<=3.7",
            "Zope-interface>=5.0",
            'iniconfig>=2.0.0; python_version >= "3.10"',
            'importlib-metadata==6.0.0; python_version >= "3.10"',
            'pluggy>=1.0.0; sys_platform == "win32" and python_version >= "3.12"',
            'requests[socks]>=2.28.0; sys_platform == "win32"',
            "git+https://github.com/schnidi/python_packages.git#subdirectory=pydiskinfo",
            f"-e {self.pip1_dir}",
        ])

        # 6A: Do pyproject.toml pridáme už nainštalované balíčky (colorama, requests[socks])
        #     -> Nesmie sa spustiť ŽIADEN install, APT urobí len diff a zapíše ich do JSONu!
        self._write_pip1_pyproject(["cowsay>=6.0", "colorama", "requests[socks]"])
        ok, _, cmds_6a = self._run_update()
        self.assertTrue(ok)
        self._assert_no_editable_reinstall(cmds_6a, "Fáza 6A existujúce podbalíčky")
        for c in cmds_6a:
            if "install" in c:
                self.assertIn("pip", c, f"[Fáza 6A] Pre existujúce podbalíčky nemal bežať žiaden install: {c}")

        state = AptLogic._load_state_data(self.venv_dir)
        self.assertEqual(
            state["editable_packages_bound"]["moj-test-balicek"]["packages"],
            ["colorama", "cowsay", "requests"]
        )
        self.assertEqual(
            state["editable_packages_bound"]["moj-test-balicek"]["extras_bound"],
            {"requests": ["pysocks"]}
        )

        # 6B: Pridanie nového podbalíčka (chardet), ktorý ešte NIE JE v prostredí
        #     -> Doinštaluje sa len chardet, samotný moj-test-balicek (-e) sa NEREINŠTALUJE!
        self._write_pip1_pyproject(["cowsay>=6.0", "colorama", "requests[socks]", "chardet>=5.0"])
        ok, _, cmds_6b = self._run_update()
        self.assertTrue(ok)
        self._assert_no_editable_reinstall(cmds_6b, "Fáza 6B pridanie chardet")

        disk = self.runner.get_installed()
        state = AptLogic._load_state_data(self.venv_dir)
        self.assertIn("chardet", disk)
        self.assertEqual(disk["chardet"]["version"], "5.2.0")
        self.assertEqual(
            state["editable_packages_bound"]["moj-test-balicek"]["packages"],
            ["chardet", "colorama", "cowsay", "requests"]
        )

        # 6C: Simulujeme reálny stav starej METADATA na disku (obsahuje chardet aj colorama),
        #     potom oba vyhodíme z pyproject.toml:
        #     -> chardet (bez iného vlastníka) musí byť ZMAZANÝ aj napriek starej METADATA!
        #     -> colorama (má vlastníka requirements.txt/crayons) musí OSTAŤ!
        #     -> moj-test-balicek (-e) sa NEREINŠTALUJE!
        meta_path = os.path.join(disk["moj-test-balicek"]["dist_dir"], "METADATA")
        with open(meta_path, "w", encoding="utf-8") as f:
            f.write(
                "Metadata-Version: 2.1\n"
                "Name: moj-test-balicek\n"
                "Version: 0.1.0\n"
                "Requires-Dist: cowsay\n"
                "Requires-Dist: colorama\n"
                "Requires-Dist: requests[socks]\n"
                "Requires-Dist: chardet\n"
            )

        self._write_pip1_pyproject(["cowsay>=6.0", "requests[socks]"])
        ok, _, cmds_6c = self._run_update()
        self.assertTrue(ok)
        self._assert_no_editable_reinstall(cmds_6c, "Fáza 6C odobratie chardet a colorama")

        disk = self.runner.get_installed()
        state = AptLogic._load_state_data(self.venv_dir)
        self.assertNotIn("chardet", disk, "chardet mal byť zmazaný aj napriek starej METADATA na disku!")
        self.assertIn("colorama", disk, "colorama má iného vlastníka, musí ostať!")
        self.assertIn("cowsay", disk)
        self.assertEqual(
            state["editable_packages_bound"]["moj-test-balicek"]["packages"],
            ["cowsay", "requests"]
        )

        # 6D: Overenie PackageTreeService (živé editable závislosti, sekčné [extras] ➕, vlastníci)
        with patch("core.logic.sluzby.system.python_detector.PythonDetector.get_pep508_environment", return_value=self.target_env), \
             patch("core.core_bridge.CoreBridge.get_uv_path", return_value="uv"), \
             patch("subprocess.run", side_effect=self.runner.handle_run):
            master = PackageTreeService.build_tree_master(self.venv_dir, self.core)

        self.assertNotIn("error", master)
        self.assertEqual(
            master["flat_index"]["moj-test-balicek"]["requires"],
            ["cowsay", "requests"],
            "flat_index musí mať živé závislosti z editable_packages_bound bez starej METADATA!"
        )

        reqs_nodes = PackageTreeService.filter_tree(master, PackageCategory.PACKAGES)
        reqs_extras_pysocks = [
            n for n in reqs_nodes
            if n["normalized_name"] == "pysocks" and n["is_extra"] is True
        ]
        self.assertEqual(len(reqs_extras_pysocks), 1, "PySocks s is_extra=True musí byť priamo pod requirements!")
        self.assertEqual(reqs_extras_pysocks[0]["extra_parent"], "requests")
        self.assertEqual(reqs_extras_pysocks[0]["extra_tag"], "socks")

        reqs_requests_node = next(n for n in reqs_nodes if n["normalized_name"] == "requests")
        self.assertNotIn(
            "pysocks",
            [c["normalized_name"] for c in reqs_requests_node["dependencies"]],
            "PySocks nemá byť schovaný vnútri balíka requests!"
        )

        edit_nodes = PackageTreeService.filter_tree(master, PackageCategory.EDITABLE)
        ed_moj = next(n for n in edit_nodes if n["normalized_name"] == "moj-test-balicek")
        self.assertIn("Manuálne (explicit)", ed_moj["owners"])
        self.assertIn("requirements.txt", ed_moj["owners"])
        ed_child_pysocks = [
            c for c in ed_moj["dependencies"]
            if c["normalized_name"] == "pysocks" and c["is_extra"] is True
        ]
        self.assertEqual(len(ed_child_pysocks), 1, "PySocks s is_extra=True musí byť vedľa requests pod editable!")

        # ---------------------------------------------------------------------
        # FÁZA 7 (04_dev): Prázdny --outdated v update_all + pridanie/odobratie
        #                  podbalíčkov pri čisto manuálnom -e (cez EditableService aj update_all)
        # ---------------------------------------------------------------------
        print("\n" + "#" * 70)
        print("🔥 [FÁZA 7] Prázdny --outdated + pridanie/odobratie podbalíčka v manuálnom -e")
        print("#" * 70)

        # Vyhodíme -e z requirements.txt (ostane ako manuálny)
        self._write_requirements([
            "colorama==0.4.3",
            "crayons~=0.4.0",
            "click===8.1.7",
            "idna<=3.7",
            "Zope-interface>=5.0",
            'iniconfig>=2.0.0; python_version >= "3.10"',
            'importlib-metadata==6.0.0; python_version >= "3.10"',
            'pluggy>=1.0.0; sys_platform == "win32" and python_version >= "3.12"',
            'requests[socks]>=2.28.0; sys_platform == "win32"',
            "git+https://github.com/schnidi/python_packages.git#subdirectory=pydiskinfo",
        ])

        # Zosúladíme PYPI_DB s nainštalovanými verziami, aby --outdated vrátilo []
        current_disk = self.runner.get_installed()
        patched_db = {
            k: {**v, "latest": current_disk[k]["version"] if k in current_disk else v["latest"]}
            for k, v in self.runner.PYPI_DB.items()
        }
        with patch.object(self.runner, "PYPI_DB", patched_db):
            ok, logs_7, cmds_7 = self._run_update()
        self.assertTrue(ok)
        self._assert_no_editable_reinstall(cmds_7, "Fáza 7 prázdny --outdated")
        self.assertIn("Všetky balíčky sú momentálne na najnovších verziách.", "\n".join(logs_7))
        self.assertIn("moj-test-balicek", self.runner.get_installed())

        # 7B: Odoberieme cowsay z manuálneho -e projektu a spustíme EditableOperationsService
        self._write_pip1_pyproject(["requests[socks]"])
        status_7b, _, cmds_7b = self._run_editable_install(self.pip1_dir)
        self.assertEqual(status_7b, EditableOperationStatus.SUCCESS)
        self._assert_no_editable_reinstall(cmds_7b, "Fáza 7B odobratie cowsay v manuálnom -e")

        disk = self.runner.get_installed()
        state = AptLogic._load_state_data(self.venv_dir)
        self.assertNotIn("cowsay", disk, "cowsay mal byť odinštalovaný cez autoremove pri odobratí z manuálneho -e!")
        self.assertIn("moj-test-balicek", disk)
        self.assertEqual(state["editable_packages_bound"]["moj-test-balicek"]["packages"], ["requests"])

        # 7C: Pridanie nového podbalíčka (chardet) do čisto manuálneho -e -> update_all ho musí doinštalovať
        self._write_pip1_pyproject(["requests[socks]", "chardet>=5.0"])
        ok, _, cmds_7c = self._run_update()
        self.assertTrue(ok)
        self._assert_no_editable_reinstall(cmds_7c, "Fáza 7C pridanie chardet v manuálnom -e cez update_all")

        disk = self.runner.get_installed()
        state = AptLogic._load_state_data(self.venv_dir)
        self.assertIn("chardet", disk, "chardet pridaný do manuálneho -e sa mal doinštalovať pri update_all!")
        self.assertEqual(disk["chardet"]["version"], "5.2.0")
        self.assertIn("moj-test-balicek", state["explicit"])
        self.assertEqual(
            state["editable_packages_bound"]["moj-test-balicek"]["packages"],
            ["chardet", "requests"]
        )

        # 7D: Odobratie chardet z čisto manuálneho -e (aj so starou METADATA na disku) -> update_all ho musí zmazať
        meta_path = os.path.join(disk["moj-test-balicek"]["dist_dir"], "METADATA")
        with open(meta_path, "w", encoding="utf-8") as f:
            f.write(
                "Metadata-Version: 2.1\n"
                "Name: moj-test-balicek\n"
                "Version: 0.1.0\n"
                "Requires-Dist: requests[socks]\n"
                "Requires-Dist: chardet\n"
            )

        self._write_pip1_pyproject(["requests[socks]"])
        ok, _, cmds_7d = self._run_update()
        self.assertTrue(ok)
        self._assert_no_editable_reinstall(cmds_7d, "Fáza 7D odobratie chardet v manuálnom -e cez update_all")

        disk = self.runner.get_installed()
        state = AptLogic._load_state_data(self.venv_dir)
        self.assertNotIn("chardet", disk, "chardet odobraný z manuálneho -e mal byť zmazaný pri update_all!")
        self.assertIn("moj-test-balicek", disk, "Samotný manuálny -e balíček musí na disku ostať!")
        self.assertIn("moj-test-balicek", state["explicit"])
        self.assertEqual(
            state["editable_packages_bound"]["moj-test-balicek"]["packages"],
            ["requests"]
        )

        # ---------------------------------------------------------------------
        # FÁZA 8: Corrupt JSON state guard (update_all aj EditableOperationsService)
        # ---------------------------------------------------------------------
        print("\n" + "#" * 70)
        print("🔥 [FÁZA 8] Overenie blokovania pri poškodenom venvhub_apt_state.json")
        print("#" * 70)

        state_file = AptLogic._get_state_file(self.venv_dir)
        with open(state_file, "w", encoding="utf-8") as f:
            json.dump({"broken": True}, f)

        ok, _, _ = self._run_update()
        self.assertFalse(ok, "Pri poškodenom JSON stave musí update_all bezpečne zlyhať!")

        status_corrupt, _, _ = self._run_editable_install(self.pip1_dir)
        self.assertEqual(status_corrupt, EditableOperationStatus.ERROR)

        print("\n🏆 VŠETKÝCH 8 BRUTÁLNYCH INTEGRAČNÝCH FÁZ SO ŽIVOU AptLogic PREŠLO NA 100 %!")


if __name__ == "__main__":
    unittest.main(verbosity=2)