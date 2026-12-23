# -*- coding: utf-8 -*-
#-------------------------------------------------------------------------------
# Súbor: core/logic/sluzby/packages/packages_info.py
# Centrálny nízkoúrovňový zberateľ dát (Audit Inspector) pre virtuálne prostredie.
# 0 závislostí na GUI (Qt) a windows/. Stavové hlásenia riadi cez packages_state.py.
# Vracia kompletný JSON-kompatibilný slovník (alebo JSON / JSONL) v pamäti.
#-------------------------------------------------------------------------------

import ast
import configparser
import json
import os
import subprocess
from dataclasses import dataclass
from datetime import datetime
from email.parser import HeaderParser
from typing import Any, Callable, Optional

try:
    import tomllib
except ImportError:
    try:
        import tomli as tomllib
    except ImportError:
        tomllib = None

from core._path import Paths
from core.core_bridge import CoreBridge
from core.logic.birth_certificate import BirthCertificateGenerator
from core.logic.button.pip.load_list import LoadListHandler
from core.logic.commands.command_factory import PackageManagerFactory
from core.logic.sluzby.HDD_space import HDDSpaceLogic
from core.logic.sluzby.apt_logic import AptLogic
from core.logic.sluzby.packages.packages_state import (
    LicenseSourceType,
    PackageSourceType,
    PackagesInfoEvent,
    PackagesInfoState,
)
from core.logic.sluzby.portability.portability_guard import PortabilityGuardService
from core.logic.sluzby.requirements_parser import RequirementsParser
from core.logic.sluzby.security.security_registry import SecurityRegistry
from core.logic.sluzby.security.security_vault import SecurityVault
from core.logic.sluzby.system.python_detector import PythonDetector
from core.logic.sluzby.venv.pack_tree import PackageCategory, PackageTreeService


@dataclass
class _FallbackCore:
    """Minimálny fallback objekt, ak sa audit spustí bez inštancie ProjectCore."""
    package_manager: str = "pip"
    projects_root: str = ""
    active_project: str = ""
    pip_e_packages_root: str = ""
    local_packages_root: str = ""
    is_portable: bool = False


class PackagesInfoService:
    """
    Centralizovaný zberateľ dát o celom virtuálnom prostredí:
      1. Python runtime, PEP-508 prostredie, stav PIP/UV
      2. Prostredie, pyvenv.cfg, prenosnosť, veľkosť na disku, requirements.txt
      3. APT stav (venvhub_apt_state.json)
      4. Kompletný strom & flat_index balíčkov (PackageTreeService) + outdated verzie (LoadListHandler)
      5. Hĺbková inšpekcia .dist-info (METADATA, licencie, autori, INSTALLER, direct_url.json / Git adresy)
      6. Bezpečnostný audit od aktuálne zvoleného poskytovateľa (SecurityVault + SecurityRegistry)
      7. Vlastné dáta a licencie Linker modulov (venvhub.json + local_meta.json + LICENSE* + .git)
      8. Vlastné dáta a licencie pip -e projektov (pyproject.toml, setup.cfg, setup.py, LICENSE*, .git)
      9. Kontrola integrity závislostí (pip check / uv pip check)
    """

    SCHEMA_VERSION = "1.0"
    _LICENSE_FILENAMES = (
        "LICENSE", "LICENSE.txt", "LICENSE.md", "LICENSE.rst",
        "LICENCE", "LICENCE.txt", "LICENCE.md",
        "COPYING", "COPYING.txt", "COPYING.md",
    )

    @staticmethod
    def _emit_state(
        state: PackagesInfoState,
        status_callback: Optional[Callable[[PackagesInfoEvent], None]] = None,
        progress_pct: Optional[int] = None,
        data: Optional[dict[str, Any]] = None,
        **msg_kwargs: Any,
    ) -> PackagesInfoEvent:
        msg = state.format_message(**msg_kwargs)
        event = PackagesInfoEvent(
            state=state,
            message=msg,
            progress_pct=progress_pct,
            data=data or {},
        )
        if status_callback:
            try:
                status_callback(event)
            except Exception:
                pass
        return event

    # =========================================================================
    # VEREJNÉ API
    # =========================================================================

    @classmethod
    def collect_all(
        cls,
        venv_path: str,
        core: Optional[Any] = None,
        include_security: bool = True,
        include_outdated: bool = True,
        include_dependency_check: bool = True,
        include_hdd: bool = True,
        security_provider_id: Optional[str] = None,
        status_callback: Optional[Callable[[PackagesInfoEvent], None]] = None,
        security_log_callback: Optional[Callable[[str], None]] = None,
    ) -> dict[str, Any]:
        """
        Zozbiera všetky dostupné informácie o venv do jedného čistého slovníka v pamäti.
        Všetky hodnoty sú čisté Python typy pripravené priamo pre json.dumps / PDF modul.
        """
        norm_venv = os.path.normpath(venv_path) if venv_path else ""
        active_core = core if core is not None else _FallbackCore()
        manager_type = getattr(active_core, "package_manager", "pip") or "pip"

        if not norm_venv or not os.path.exists(norm_venv):
            err_event = cls._emit_state(
                PackagesInfoState.ERROR_VENV_NOT_FOUND,
                status_callback=status_callback,
                progress_pct=100,
                venv=norm_venv,
            )
            return {
                "schema_version": cls.SCHEMA_VERSION,
                "generated_at": datetime.now().isoformat(timespec="seconds"),
                "status": err_event.state.value,
                "error": err_event.message,
                "environment": {"venv_path": norm_venv},
            }

        try:
            site_pkgs = AptLogic._get_site_packages_dir(norm_venv)

            # 1. Runtime & Python info
            cls._emit_state(PackagesInfoState.COLLECTING_RUNTIME, status_callback, progress_pct=8)
            runtime_info = cls._collect_runtime_info(norm_venv, manager_type=manager_type)

            # 2. Environment, portability, HDD, requirements.txt
            cls._emit_state(PackagesInfoState.COLLECTING_ENVIRONMENT, status_callback, progress_pct=16)
            env_info = cls._collect_environment_info(norm_venv, active_core, manager_type, include_hdd)

            # 3. APT state (venvhub_apt_state.json)
            cls._emit_state(PackagesInfoState.COLLECTING_APT_STATE, status_callback, progress_pct=24)
            apt_state = cls._collect_apt_state(norm_venv)

            # 4. PackageTreeService (flat_index, licencie, vlastníci, graf)
            cls._emit_state(PackagesInfoState.COLLECTING_TREE, status_callback, progress_pct=34)
            tree_master = cls._collect_package_tree(norm_venv, active_core)
            flat_index = tree_master.get("flat_index", {}) or {}
            graph = tree_master.get("graph", {}) or {}
            counts = tree_master.get("counts", {}) or {}

            # 5. Zoznam nainštalovaných + outdated (LoadListHandler)
            cls._emit_state(PackagesInfoState.COLLECTING_INSTALLED, status_callback, progress_pct=46)
            installed_list = cls._collect_installed_list(norm_venv, manager_type, include_outdated)
            installed_map = {
                AptLogic._normalize(item.get("name", "")): item
                for item in installed_list
                if item.get("name")
            }

            # 6. Hĺbková inšpekcia .dist-info na disku
            cls._emit_state(PackagesInfoState.SCANNING_DIST_INFO, status_callback, progress_pct=56)
            dist_info_map = cls._scan_dist_info_directory(site_pkgs)

            # 7. Bezpečnostný skener (nezávislý od konkrétneho auditora)
            security_info: dict[str, Any] = {
                "scanned": False,
                "provider": {},
                "status": "SKIPPED",
                "error_message": "",
                "total_scanned": 0,
                "vulnerable_count": 0,
                "severity_counts": {
                    "CRITICAL": 0, "HIGH": 0, "MEDIUM": 0, "LOW": 0, "UNKNOWN": 0
                },
                "packages": {},
            }
            if include_security:
                cls._emit_state(PackagesInfoState.RUNNING_SECURITY, status_callback, progress_pct=68)
                pkg_tuples = cls._build_scan_package_tuples(installed_map, dist_info_map, flat_index)
                security_info = cls._collect_security_audit(
                    packages=pkg_tuples,
                    provider_id=security_provider_id,
                    progress_callback=security_log_callback,
                )

            # 8. Zlúčenie kompletných dát pre každý balíček
            cls._emit_state(PackagesInfoState.MERGING_PACKAGES, status_callback, progress_pct=78)
            packages_merged = cls._merge_packages_data(
                flat_index=flat_index,
                installed_map=installed_map,
                dist_info_map=dist_info_map,
                apt_state=apt_state,
                graph=graph,
                security_packages=security_info.get("packages", {}),
            )

            # 9. Linker moduly (vlastné metadáta a licencie, nie balíčkové závislosti)
            cls._emit_state(PackagesInfoState.INSPECTING_LINKER, status_callback, progress_pct=84)
            linker_modules = cls._collect_linker_modules(
                site_pkgs=site_pkgs,
                apt_state=apt_state,
                core=active_core,
            )

            # 10. pip -e projekty (vlastné metadáta a licencie zo zdrojového kódu)
            cls._emit_state(PackagesInfoState.INSPECTING_EDITABLE, status_callback, progress_pct=90)
            editable_projects = cls._collect_editable_projects(
                venv_path=norm_venv,
                manager_type=manager_type,
                core=active_core,
                apt_state=apt_state,
                dist_info_map=dist_info_map,
            )

            # 11. Kontrola integrity závislostí (pip check / uv pip check)
            dep_check = {
                "checked": False,
                "ok": None,
                "returncode": None,
                "output": "",
            }
            if include_dependency_check:
                cls._emit_state(PackagesInfoState.CHECKING_INTEGRITY, status_callback, progress_pct=95)
                dep_check = cls._run_dependency_check(norm_venv, manager_type)

            # 12. Súhrnné štatistiky
            summary = cls._build_summary(
                packages=packages_merged,
                tree_counts=counts,
                tree_total=tree_master.get("total_packages", len(packages_merged)),
                dependency_check=dep_check,
            )

            result = {
                "schema_version": cls.SCHEMA_VERSION,
                "generated_at": datetime.now().isoformat(timespec="seconds"),
                "status": PackagesInfoState.COMPLETED.value,
                "error": "",
                "environment": env_info,
                "runtime": runtime_info,
                "summary": summary,
                "apt_state": apt_state,
                "security": security_info,
                "linker_modules": linker_modules,
                "editable_projects": editable_projects,
                "packages": packages_merged,
                "dependency_graph": {
                    k: sorted(list(v)) if isinstance(v, (list, set, tuple)) else []
                    for k, v in graph.items()
                },
            }

            cls._emit_state(
                PackagesInfoState.COMPLETED,
                status_callback=status_callback,
                progress_pct=100,
                data={"total_packages": len(packages_merged)},
                count=len(packages_merged),
            )
            return result

        except Exception as e:
            err_event = cls._emit_state(
                PackagesInfoState.ERROR_FAILED,
                status_callback=status_callback,
                progress_pct=100,
                err=str(e),
            )
            return {
                "schema_version": cls.SCHEMA_VERSION,
                "generated_at": datetime.now().isoformat(timespec="seconds"),
                "status": err_event.state.value,
                "error": err_event.message,
                "environment": {"venv_path": norm_venv},
            }

    @classmethod
    def to_json(cls, data: dict[str, Any], indent: int = 2) -> str:
        """Serializuje kompletný audit slovník do JSON reťazca v pamäti."""
        return json.dumps(data, indent=indent, ensure_ascii=False, default=cls._json_default)

    @classmethod
    def to_jsonl(cls, data: dict[str, Any]) -> str:
        """Serializuje audit dáta do formátu JSON Lines v pamäti."""
        lines: list[str] = []

        def _append(record_type: str, payload: Any) -> None:
            lines.append(
                json.dumps(
                    {"record_type": record_type, "payload": payload},
                    ensure_ascii=False,
                    default=cls._json_default,
                )
            )

        _append(
            "meta",
            {
                "schema_version": data.get("schema_version"),
                "generated_at": data.get("generated_at"),
                "status": data.get("status"),
                "environment": data.get("environment"),
                "runtime": data.get("runtime"),
                "summary": data.get("summary"),
                "apt_state": data.get("apt_state"),
            },
        )

        sec = data.get("security", {})
        _append("security_summary", {k: v for k, v in sec.items() if k != "packages"})

        for mod in data.get("linker_modules", []):
            _append("linker_module", mod)

        for ed in data.get("editable_projects", []):
            _append("editable_project", ed)

        for _, pkg in sorted((data.get("packages") or {}).items()):
            _append("package", pkg)

        return "\n".join(lines)

    @staticmethod
    def _json_default(obj: Any) -> Any:
        if hasattr(obj, "value"):
            return obj.value
        if isinstance(obj, set):
            return sorted(list(obj))
        return str(obj)

    # =========================================================================
    # 1. RUNTIME & PYTHON
    # =========================================================================

    @classmethod
    def _collect_runtime_info(cls, venv_path: str, manager_type: str = "pip") -> dict[str, Any]:
        venv_python = Paths.get_venv_python_exe_path(venv_path)
        parent_python = ""
        try:
            parent_python = CoreBridge.resolve_parent_python(venv_path)
        except Exception:
            parent_python = ""

        probe_exe = venv_python if os.path.exists(venv_python) else parent_python
        pep508_env: dict[str, Any] = {}
        try:
            pep508_env = PythonDetector.get_pep508_environment(probe_exe) or {}
        except Exception:
            pep508_env = {}

        origin = "UNKNOWN"
        pip_status = "UNKNOWN"
        py_version = pep508_env.get("python_version") or ""
        try:
            installed_pys = CoreBridge.get_installed_pythons() or []
            norm_parent = os.path.normcase(os.path.realpath(os.path.normpath(parent_python))) if parent_python else ""
            for py_entry in installed_pys:
                entry_path = py_entry.get("path", "")
                if entry_path and norm_parent and os.path.normcase(os.path.realpath(entry_path)) == norm_parent:
                    orig_val = py_entry.get("origin")
                    pip_val = py_entry.get("pip_status")
                    origin = orig_val.value if hasattr(orig_val, "value") else str(orig_val or "UNKNOWN")
                    pip_status = pip_val.value if hasattr(pip_val, "value") else str(pip_val or "UNKNOWN")
                    if not py_version:
                        py_version = py_entry.get("version", "")
                    break
        except Exception:
            pass

        # Fallback pre origin (Windows aj Linux), ak parent_python nebol v cache zozname
        if origin == "UNKNOWN":
            if parent_python and os.path.isfile(parent_python):
                try:
                    runtimes_dir = Paths.get_python_runtimes_install_dir()
                    real_p = os.path.normcase(os.path.realpath(parent_python))
                    real_rt = os.path.normcase(os.path.realpath(runtimes_dir))
                    if runtimes_dir and os.path.commonpath([real_p, real_rt]) == real_rt:
                        origin = "LOCAL"
                    else:
                        origin = "SYSTEM"
                except Exception:
                    origin = "SYSTEM"
            elif venv_python and os.path.exists(venv_python):
                origin = "VENV"

        # Overenie balíčkového manažéra cez PackageManagerFactory (pip alebo uv podľa nastavení)
        if pip_status in ("UNKNOWN", "CHECKING") and venv_python and os.path.exists(venv_python):
            try:
                dispatcher = PackageManagerFactory.get_dispatcher(manager_type, venv_path)
                cmd = dispatcher.get("list_json")
                CREATE_NO_WINDOW = 0x08000000 if os.name == "nt" else 0
                res = subprocess.run(
                    cmd,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    creationflags=CREATE_NO_WINDOW,
                    timeout=5.0,
                )
                if res.returncode == 0:
                    pip_status = "OK"
                else:
                    out = (res.stderr or res.stdout or "").lower()
                    pip_status = "MISSING" if "no module named pip" in out else "ERROR"
            except Exception:
                pip_status = "ERROR"

        if not py_version:
            try:
                py_version = CoreBridge.get_venv_python_version(venv_path) or ""
            except Exception:
                py_version = ""

        uv_info = {"status": "UNKNOWN", "is_ready": False, "executable": None, "version": None}
        try:
            raw_uv = CoreBridge.get_uv_state() or {}
            uv_status = raw_uv.get("status")
            uv_info = {
                "status": uv_status.value if hasattr(uv_status, "value") else str(uv_status or "UNKNOWN"),
                "is_ready": bool(raw_uv.get("is_ready", False)),
                "executable": raw_uv.get("executable"),
                "version": raw_uv.get("version"),
            }
        except Exception:
            pass

        return {
            "venv_python_exe": venv_python,
            "venv_python_exists": os.path.exists(venv_python),
            "parent_python_exe": parent_python,
            "python_version": py_version,
            "python_full_version": pep508_env.get("python_full_version", py_version),
            "origin": origin,
            "pip_status": pip_status,
            "pep508_environment": pep508_env,
            "uv": uv_info,
        }

    # =========================================================================
    # 2. PROSTREDIE, PRENOSNOSŤ, HDD, REQUIREMENTS.TXT
    # =========================================================================

    @classmethod
    def _collect_environment_info(
        cls,
        venv_path: str,
        core: Any,
        manager_type: str,
        include_hdd: bool,
    ) -> dict[str, Any]:
        venv_name = os.path.basename(venv_path)
        projects_root = getattr(core, "projects_root", "") or ""
        active_project = getattr(core, "active_project", "") or ""
        project_path = (
            Paths.get_project_path(projects_root, active_project)
            if projects_root and active_project
            else ""
        )

        # Fallback názvu projektu z rodného listu len ak active_project chýba
        if not active_project:
            cert_path = os.path.join(venv_path, "venv_birth_certificate.json")
            if os.path.isfile(cert_path):
                try:
                    with open(cert_path, "r", encoding="utf-8") as f:
                        loaded_cert = json.load(f)
                        if isinstance(loaded_cert, dict) and loaded_cert.get("project_name"):
                            active_project = str(loaded_cert["project_name"])
                except Exception:
                    pass

        # pyvenv.cfg
        pyvenv_cfg: dict[str, str] = {}
        cfg_path = Paths.get_pyvenv_cfg_path(venv_path)
        if os.path.isfile(cfg_path):
            try:
                with open(cfg_path, "r", encoding="utf-8-sig", errors="replace") as f:
                    for line in f:
                        if "=" in line:
                            k, v = line.split("=", 1)
                            pyvenv_cfg[k.strip()] = v.strip()
            except Exception:
                pass

        # Prenosnosť
        is_portable_app = False
        is_system_venv = False
        portability_access = True
        try:
            is_portable_app = PortabilityGuardService.is_portable_mode()
            is_system_venv = PortabilityGuardService.is_system_venv(venv_path)
            portability_access = CoreBridge.verify_venv_access(venv_path)
        except Exception:
            pass

        # HDD priestor
        disk_info = {
            "size_bytes": 0,
            "size_formatted": "0.00 MB",
            "items_count": 0,
            "free_space_mb": 0.0,
        }
        if include_hdd:
            try:
                dir_info = HDDSpaceLogic.get_directory_info(venv_path)
                size_b = int(dir_info.get("size_bytes", 0))
                disk_info = {
                    "size_bytes": size_b,
                    "size_formatted": HDDSpaceLogic.format_bytes(size_b),
                    "items_count": len(dir_info.get("items", [])),
                    "free_space_mb": round(HDDSpaceLogic.get_free_space_mb(venv_path), 2),
                }
            except Exception:
                pass

        # requirements.txt
        req_info = {
            "exists": False,
            "path": "",
            "total_declared": 0,
            "locked_count": 0,
            "unlocked_count": 0,
            "specs": {},
        }
        req_file = Paths.get_requirements_txt_path(project_path) if project_path else ""
        if req_file and os.path.isfile(req_file):
            try:
                pip_e_root = getattr(core, "pip_e_packages_root", "") or ""
                parsed_specs = RequirementsParser.parse_requirements(
                    req_file, pip_e_root=pip_e_root, keep_markers=True
                )
                target_env = AptLogic._get_target_env(venv_path)
                locked = 0
                unlocked = 0
                for _, sp_list in parsed_specs.items():
                    if any(RequirementsParser.is_version_locked(s, target_env=target_env) for s in sp_list):
                        locked += 1
                    else:
                        unlocked += 1
                req_info = {
                    "exists": True,
                    "path": req_file,
                    "total_declared": len(parsed_specs),
                    "locked_count": locked,
                    "unlocked_count": unlocked,
                    "specs": parsed_specs,
                }
            except Exception:
                req_info["exists"] = True
                req_info["path"] = req_file

        return {
            "venv_name": venv_name,
            "venv_path": venv_path,
            "project_name": active_project,
            "project_path": project_path,
            "package_manager": manager_type,
            "is_portable_app": is_portable_app,
            "is_system_venv": is_system_venv,
            "portability_access_allowed": portability_access,
            "pyvenv_cfg": pyvenv_cfg,
            "disk": disk_info,
            "requirements_file": req_info,
        }

    # =========================================================================
    # 3. APT STAV, PACK_TREE, LOAD_LIST
    # =========================================================================

    @classmethod
    def _collect_apt_state(cls, venv_path: str) -> dict[str, Any]:
        try:
            data = AptLogic._load_state_data(venv_path)
            return {
                "valid": True,
                "error": "",
                "system_packages": list(data.get("system_packages") or []),
                "explicit": list(data.get("explicit") or []),
                "explicit_extras_bound": dict(data.get("explicit_extras_bound") or {}),
                "requirements_cache": list(data.get("requirements_cache") or []),
                "requirements_extras_bound": dict(data.get("requirements_extras_bound") or {}),
                "linker_packages_bound": dict(data.get("linker_packages_bound") or {}),
                "editable_packages_bound": dict(data.get("editable_packages_bound") or {}),
                "package_origins": dict(data.get("package_origins") or {}),
            }
        except Exception as e:
            return {
                "valid": False,
                "error": str(e),
                "system_packages": [],
                "explicit": [],
                "explicit_extras_bound": {},
                "requirements_cache": [],
                "requirements_extras_bound": {},
                "linker_packages_bound": {},
                "editable_packages_bound": {},
                "package_origins": {},
            }

    @classmethod
    def _collect_package_tree(cls, venv_path: str, core: Any) -> dict[str, Any]:
        try:
            master = PackageTreeService.build_tree_master(venv_path, core)
            if isinstance(master, dict) and "error" not in master:
                return master
        except Exception:
            pass
        return {}

    @classmethod
    def _collect_installed_list(
        cls,
        venv_path: str,
        manager_type: str,
        include_outdated: bool,
    ) -> list[dict[str, Any]]:
        if include_outdated:
            try:
                return LoadListHandler.get_packages(venv_path, manager_type=manager_type) or []
            except Exception:
                pass

        try:
            dispatcher = PackageManagerFactory.get_dispatcher(manager_type, venv_path)
            cmd = dispatcher.get("list_json")
            CREATE_NO_WINDOW = 0x08000000 if os.name == "nt" else 0
            res = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                creationflags=CREATE_NO_WINDOW,
                timeout=20,
            )
            if res.returncode == 0 and res.stdout.strip():
                raw = json.loads(res.stdout)
                return [
                    {"name": item["name"], "version": item["version"], "latest": item["version"]}
                    for item in raw
                    if "name" in item and "version" in item
                ]
        except Exception:
            pass
        return []

    # =========================================================================
    # 4. HĹBKOVÁ INŠPEKCIA .DIST-INFO NA DISKU (METADATA + DIRECT_URL + GIT)
    # =========================================================================

    @classmethod
    def _scan_dist_info_directory(cls, site_pkgs: str) -> dict[str, dict[str, Any]]:
        result: dict[str, dict[str, Any]] = {}
        if not site_pkgs or not os.path.isdir(site_pkgs):
            return result

        parser = HeaderParser()
        try:
            entries = sorted(os.listdir(site_pkgs))
        except OSError:
            return result

        for entry in entries:
            if not entry.lower().endswith(".dist-info"):
                continue

            dist_dir = os.path.join(site_pkgs, entry)
            if not os.path.isdir(dist_dir):
                continue

            stem = entry[:-len(".dist-info")]
            raw_name, _, folder_ver = stem.partition("-")
            norm_name = AptLogic._normalize(raw_name)
            if not norm_name:
                continue

            meta_info: dict[str, Any] = {
                "name": raw_name,
                "version": folder_ver,
                "license": "",
                "license_expression": "",
                "license_classifiers": [],
                "summary": "",
                "author": "",
                "author_email": "",
                "maintainer": "",
                "homepage": "",
                "project_urls": {},
                "requires_python": "",
                "classifiers": [],
                "provides_extras": [],
                "installer": "",
                "dist_info_dir": dist_dir,
                "source": {
                    "type": PackageSourceType.PYPI.value,
                    "origin": "",
                    "url": "",
                    "vcs": "",
                    "commit_id": "",
                    "requested_revision": "",
                    "subdirectory": "",
                    "archive_hash": "",
                    "editable": False,
                    "direct_url_raw": None,
                },
            }

            meta_file = os.path.join(dist_dir, "METADATA")
            if os.path.isfile(meta_file):
                try:
                    with open(meta_file, "r", encoding="utf-8", errors="replace") as f:
                        msg = parser.parse(f, headersonly=True)

                    meta_info["name"] = (msg.get("Name") or raw_name).strip()
                    meta_info["version"] = (msg.get("Version") or folder_ver).strip()
                    meta_info["summary"] = (msg.get("Summary") or "").strip()
                    meta_info["author"] = (msg.get("Author") or "").strip()
                    meta_info["author_email"] = (msg.get("Author-email") or "").strip()
                    meta_info["maintainer"] = (msg.get("Maintainer") or "").strip()
                    meta_info["homepage"] = (msg.get("Home-page") or "").strip()
                    meta_info["requires_python"] = (msg.get("Requires-Python") or "").strip()
                    meta_info["license_expression"] = (msg.get("License-Expression") or "").strip()

                    raw_license = (msg.get("License") or "").strip()
                    classifiers = [c.strip() for c in (msg.get_all("Classifier") or []) if c.strip()]
                    lic_classifiers = [c for c in classifiers if c.startswith("License ::")]

                    meta_info["classifiers"] = classifiers
                    meta_info["license_classifiers"] = lic_classifiers
                    meta_info["provides_extras"] = sorted(
                        {e.strip() for e in (msg.get_all("Provides-Extra") or []) if e.strip()}
                    )

                    proj_urls: dict[str, str] = {}
                    for u in (msg.get_all("Project-URL") or []):
                        if "," in u:
                            label, val = u.split(",", 1)
                            proj_urls[label.strip()] = val.strip()
                    meta_info["project_urls"] = proj_urls

                    if not meta_info["homepage"]:
                        for key_cand in ("Homepage", "Home", "Source", "Repository"):
                            for k, v in proj_urls.items():
                                if k.lower() == key_cand.lower():
                                    meta_info["homepage"] = v
                                    break
                            if meta_info["homepage"]:
                                break

                    if raw_license and raw_license.upper() != "UNKNOWN":
                        first_line = raw_license.splitlines()[0].strip()
                        meta_info["license"] = first_line if len(raw_license) > 120 else raw_license
                    elif meta_info["license_expression"]:
                        meta_info["license"] = meta_info["license_expression"]
                    elif lic_classifiers:
                        meta_info["license"] = lic_classifiers[-1].split("::")[-1].strip()
                except Exception:
                    pass

            installer_file = os.path.join(dist_dir, "INSTALLER")
            if os.path.isfile(installer_file):
                try:
                    with open(installer_file, "r", encoding="utf-8", errors="replace") as f:
                        meta_info["installer"] = f.read().strip()
                except Exception:
                    pass

            direct_file = os.path.join(dist_dir, "direct_url.json")
            if os.path.isfile(direct_file):
                try:
                    with open(direct_file, "r", encoding="utf-8") as df:
                        d_data = json.load(df)
                    meta_info["source"] = cls._parse_direct_url_json(d_data)
                except Exception:
                    pass

            result[norm_name] = meta_info

        return result

    @staticmethod
    def _parse_direct_url_json(d_data: dict[str, Any]) -> dict[str, Any]:
        url = str(d_data.get("url") or "").strip()
        sub = str(d_data.get("subdirectory") or "").strip()
        vcs_info = d_data.get("vcs_info") or {}
        dir_info = d_data.get("dir_info") or {}
        archive_info = d_data.get("archive_info") or {}

        is_editable = bool(dir_info.get("editable", False))
        vcs = str(vcs_info.get("vcs") or "").strip()
        commit_id = str(vcs_info.get("commit_id") or "").strip()
        req_rev = str(vcs_info.get("requested_revision") or "").strip()

        archive_hash = str(archive_info.get("hash") or "").strip()
        if not archive_hash and isinstance(archive_info.get("hashes"), dict):
            for k, v in archive_info["hashes"].items():
                archive_hash = f"{k}={v}"
                break

        source_type = PackageSourceType.PYPI.value
        origin = ""

        if is_editable:
            source_type = PackageSourceType.EDITABLE.value
            origin = url
        elif vcs:
            source_type = vcs if vcs else PackageSourceType.GIT.value
            rev = req_rev or commit_id
            base = f"{vcs}+{url}@{rev}" if rev else f"{vcs}+{url}"
            origin = f"{base}#subdirectory={sub}" if sub else base
        elif url.startswith("file://"):
            source_type = PackageSourceType.LOCAL_ARCHIVE.value
            origin = f"{url}#subdirectory={sub}" if sub else url
        elif url.startswith(("http://", "https://")):
            source_type = PackageSourceType.URL.value
            origin = f"{url}#subdirectory={sub}" if sub else url

        return {
            "type": source_type,
            "origin": origin,
            "url": url,
            "vcs": vcs,
            "commit_id": commit_id,
            "requested_revision": req_rev,
            "subdirectory": sub,
            "archive_hash": archive_hash,
            "editable": is_editable,
            "direct_url_raw": d_data,
        }

    # =========================================================================
    # 5. BEZPEČNOSTNÝ AUDIT (AGNOSTICKÝ VOČI KONKRÉTNEMU POSKYTOVATEĽOVI)
    # =========================================================================

    @staticmethod
    def _build_scan_package_tuples(
        installed_map: dict[str, dict[str, Any]],
        dist_info_map: dict[str, dict[str, Any]],
        flat_index: dict[str, dict[str, Any]],
    ) -> list[tuple[str, str]]:
        seen: dict[str, str] = {}
        for norm, item in installed_map.items():
            ver = str(item.get("version") or "").strip()
            if norm and ver:
                seen[norm] = ver
        for norm, info in dist_info_map.items():
            if norm not in seen and info.get("version"):
                seen[norm] = str(info["version"]).strip()
        for norm, info in flat_index.items():
            if norm not in seen and info.get("version"):
                seen[norm] = str(info["version"]).strip()
        return sorted(seen.items(), key=lambda x: x[0])

    @classmethod
    def _collect_security_audit(
        cls,
        packages: list[tuple[str, str]],
        provider_id: Optional[str] = None,
        progress_callback: Optional[Callable[[str], None]] = None,
    ) -> dict[str, Any]:
        active_id = provider_id or SecurityVault.get_active_provider()
        provider = SecurityRegistry.get_provider(active_id)

        auth_raw = provider.auth_type if provider else "NONE"
        auth_val = auth_raw.value if hasattr(auth_raw, "value") else str(auth_raw or "NONE")

        base_result: dict[str, Any] = {
            "scanned": False,
            "provider": {
                "id": active_id,
                "display_name": provider.display_name if provider else active_id,
                "description": provider.description if provider else "",
                "website_url": provider.website_url if provider else "",
                "auth_type": auth_val,
            },
            "status": "ERROR",
            "error_message": "",
            "total_scanned": len(packages),
            "vulnerable_count": 0,
            "severity_counts": {
                "CRITICAL": 0, "HIGH": 0, "MEDIUM": 0, "LOW": 0, "UNKNOWN": 0
            },
            "packages": {},
        }

        if not provider:
            base_result["error_message"] = f"Security provider '{active_id}' not registered."
            return base_result

        if not packages:
            base_result["scanned"] = True
            base_result["status"] = "SAFE"
            return base_result

        config = SecurityVault.get_provider_config(active_id)
        is_valid, err_msg = provider.validate_config(config)
        if not is_valid:
            base_result["error_message"] = err_msg
            return base_result

        try:
            raw_result = provider.scan_packages(
                packages=packages,
                config=config,
                progress_callback=progress_callback,
            ) or {}
            if hasattr(raw_result, "to_dict"):
                raw_result = raw_result.to_dict()
        except Exception as e:
            base_result["error_message"] = str(e)
            return base_result

        if not isinstance(raw_result, dict):
            base_result["error_message"] = "Invalid data format returned by security provider."
            return base_result

        version_map = {AptLogic._normalize(name): ver for name, ver in packages}
        norm_pkgs: dict[str, dict[str, Any]] = {}
        sev_counts = {"CRITICAL": 0, "HIGH": 0, "MEDIUM": 0, "LOW": 0, "UNKNOWN": 0}
        vuln_pkg_count = 0

        raw_packages = raw_result.get("packages") or []
        pkg_entries: list[tuple[str, dict[str, Any]]] = []
        if isinstance(raw_packages, list):
            for item in raw_packages:
                if isinstance(item, dict):
                    r_name = str(item.get("package_name") or item.get("name") or "")
                    if r_name:
                        pkg_entries.append((r_name, item))
        elif isinstance(raw_packages, dict):
            for r_name, item in raw_packages.items():
                if isinstance(item, dict):
                    pkg_entries.append((str(r_name), item))

        for raw_name, pkg_data in pkg_entries:
            norm_name = AptLogic._normalize(raw_name)
            p_status = str(pkg_data.get("status", "SAFE")).upper()

            raw_vulns = pkg_data.get("vulnerabilities") or pkg_data.get("vulns") or []
            vulns = [v.to_dict() if hasattr(v, "to_dict") else v for v in raw_vulns]

            if p_status == "VULNERABLE" or len(vulns) > 0:
                p_status = "VULNERABLE"
                raw_sev = pkg_data.get("max_severity") or pkg_data.get("severity") or ""
                if hasattr(raw_sev, "value"):
                    raw_sev = raw_sev.value
                p_sev = str(raw_sev or "UNKNOWN").upper()

                if p_sev == "UNKNOWN":
                    for v in vulns:
                        if isinstance(v, dict):
                            vs = str(v.get("severity") or "").upper()
                            if vs and vs != "UNKNOWN":
                                p_sev = vs
                                break

                fixed_ver = str(pkg_data.get("fixed_version") or "").strip()
                if not fixed_ver:
                    for v in vulns:
                        if isinstance(v, dict) and v.get("fixed_version"):
                            fixed_ver = str(v["fixed_version"]).strip()
                            break

                vuln_pkg_count += 1
                if p_sev in sev_counts:
                    sev_counts[p_sev] += 1
                else:
                    sev_counts["UNKNOWN"] += 1
            else:
                p_sev = "SAFE"
                fixed_ver = ""

            norm_pkgs[norm_name] = {
                "package_name": norm_name,
                "installed_version": pkg_data.get("installed_version") or version_map.get(norm_name, ""),
                "status": p_status,
                "severity": p_sev,
                "fixed_version": fixed_ver,
                "vuln_count": len(vulns),
                "vulns": vulns,
            }

        base_result["scanned"] = (raw_result.get("status") != "ERROR")
        base_result["status"] = str(raw_result.get("status", "SAFE")).upper()
        base_result["error_message"] = str(raw_result.get("error_message") or "")
        base_result["vulnerable_count"] = vuln_pkg_count
        base_result["severity_counts"] = sev_counts
        base_result["packages"] = norm_pkgs
        return base_result

    # =========================================================================
    # 6. ZLÚČENIE KOMPLETNÝCH DÁT BALÍČKOV
    # =========================================================================

    @classmethod
    def _merge_packages_data(
        cls,
        flat_index: dict[str, dict[str, Any]],
        installed_map: dict[str, dict[str, Any]],
        dist_info_map: dict[str, dict[str, Any]],
        apt_state: dict[str, Any],
        graph: dict[str, Any],
        security_packages: dict[str, dict[str, Any]],
    ) -> dict[str, dict[str, Any]]:
        all_norms = sorted(set(flat_index.keys()) | set(installed_map.keys()) | set(dist_info_map.keys()))

        sys_set = set(AptLogic._normalize(p) for p in apt_state.get("system_packages", []))
        exp_set = set(AptLogic._normalize(p) for p in apt_state.get("explicit", []))
        req_set = set(AptLogic._normalize(p) for p in apt_state.get("requirements_cache", []))
        ed_set = set(AptLogic._normalize(p) for p in apt_state.get("editable_packages_bound", {}).keys())
        origins_map = {
            AptLogic._normalize(k): v
            for k, v in (apt_state.get("package_origins") or {}).items()
        }

        linker_dep_set = set()
        for mod_info in (apt_state.get("linker_packages_bound") or {}).values():
            for p in mod_info.get("packages", []):
                linker_dep_set.add(AptLogic._normalize(p))
            for c_list in (mod_info.get("extras_bound") or {}).values():
                for c in c_list:
                    linker_dep_set.add(AptLogic._normalize(c))

        merged: dict[str, dict[str, Any]] = {}

        for norm in all_norms:
            fi = flat_index.get(norm, {})
            inst = installed_map.get(norm, {})
            di = dist_info_map.get(norm, {})
            sec = security_packages.get(norm, {})

            raw_name = fi.get("name") or inst.get("name") or di.get("name") or norm
            version = str(fi.get("version") or inst.get("version") or di.get("version") or "")
            latest = str(inst.get("latest") or version)
            is_outdated = bool(version and latest and version != latest)

            license_val = fi.get("license") or di.get("license") or ""
            summary_val = fi.get("summary") or di.get("summary") or ""
            homepage_val = fi.get("homepage") or di.get("homepage") or ""

            source_info = dict(di.get("source") or {})
            if not source_info.get("origin"):
                if fi.get("origin"):
                    source_info["origin"] = fi["origin"]
                elif norm in origins_map:
                    source_info["origin"] = origins_map[norm]
                    if source_info.get("type", PackageSourceType.PYPI.value) == PackageSourceType.PYPI.value:
                        source_info["type"] = (
                            PackageSourceType.GIT.value
                            if origins_map[norm].startswith("git+")
                            else PackageSourceType.URL.value
                        )

            owners = list(fi.get("owners") or [])
            is_orphan = (
                not owners
                and norm not in sys_set
                and norm not in exp_set
                and norm not in req_set
                and norm not in ed_set
                and norm not in linker_dep_set
                and not fi.get("parents")
            )

            requires_list = sorted(list(fi.get("requires") or graph.get(norm) or []))
            parents_list = sorted(list(fi.get("parents") or []))

            merged[norm] = {
                "name": raw_name,
                "normalized_name": norm,
                "display_name": fi.get("display_name") or f"{raw_name} ({version})",
                "version": version,
                "latest_version": latest,
                "is_outdated": is_outdated,
                "license": license_val,
                "license_expression": di.get("license_expression", ""),
                "license_classifiers": list(di.get("license_classifiers") or []),
                "summary": summary_val,
                "author": di.get("author", ""),
                "author_email": di.get("author_email", ""),
                "maintainer": di.get("maintainer", ""),
                "homepage": homepage_val,
                "project_urls": dict(di.get("project_urls") or {}),
                "requires_python": di.get("requires_python", ""),
                "classifiers": list(di.get("classifiers") or []),
                "installer": di.get("installer", ""),
                "dist_info_dir": di.get("dist_info_dir", ""),
                "source": source_info,
                "apt": {
                    "owners": owners,
                    "is_system": norm in sys_set,
                    "is_explicit": bool(fi.get("is_explicit") or norm in exp_set),
                    "is_requirement": bool(fi.get("is_requirement") or norm in req_set),
                    "is_editable": bool(fi.get("is_editable") or norm in ed_set),
                    "is_linker_dep": norm in linker_dep_set,
                    "is_orphan": is_orphan,
                    "is_bound_extra_child": bool(fi.get("is_bound_extra_child", False)),
                    "extra_parent": fi.get("extra_parent", ""),
                    "extra_tag": fi.get("extra_tag", ""),
                    "extras_bound": list(fi.get("extras_bound") or []),
                    "extras_tags": list(fi.get("extras_tags") or []),
                },
                "dependencies": {
                    "requires": requires_list,
                    "parents": parents_list,
                    "provides_extras": list(di.get("provides_extras") or []),
                },
                "security": {
                    "status": sec.get("status", "UNKNOWN"),
                    "max_severity": sec.get("severity", "UNKNOWN"),
                    "fixed_version": sec.get("fixed_version", ""),
                    "vuln_count": int(sec.get("vuln_count", 0)),
                    "vulns": list(sec.get("vulns") or []),
                },
            }

        return merged

    # =========================================================================
    # 7. LINKER MODULY (VLASTNÉ METADÁTA, LICENCIE, IDE INTEGRÁCIA, GIT)
    # =========================================================================

    @classmethod
    def _collect_linker_modules(
        cls,
        site_pkgs: str,
        apt_state: dict[str, Any],
        core: Any,
    ) -> list[dict[str, Any]]:
        linked_map: dict[str, str] = {}
        venvhub_json = os.path.join(site_pkgs, "venvhub.json") if site_pkgs else ""

        if venvhub_json and os.path.isfile(venvhub_json):
            try:
                with open(venvhub_json, "r", encoding="utf-8") as f:
                    raw = json.load(f)
                if isinstance(raw, dict):
                    linked_map = {str(k): str(v) for k, v in raw.items()}
            except Exception:
                pass

        linker_bounds = apt_state.get("linker_packages_bound") or {}
        local_root = getattr(core, "local_packages_root", "") or ""
        all_module_names = sorted(set(linked_map.keys()) | set(linker_bounds.keys()))

        modules_out: list[dict[str, Any]] = []
        for mod_name in all_module_names:
            raw_path = linked_map.get(mod_name, "")
            if not raw_path and local_root:
                cand = os.path.join(local_root, mod_name)
                if os.path.isdir(cand):
                    raw_path = cand

            disk_path = os.path.normpath(raw_path) if raw_path else ""
            exists = bool(disk_path and os.path.isdir(disk_path))

            local_meta: dict[str, Any] = {}
            if exists:
                meta_path = os.path.join(disk_path, "local_meta.json")
                if os.path.isfile(meta_path):
                    try:
                        with open(meta_path, "r", encoding="utf-8") as f:
                            loaded = json.load(f)
                        if isinstance(loaded, dict):
                            local_meta = loaded
                    except Exception:
                        pass

            lic_val = str(local_meta.get("license") or "").strip()
            lic_source = LicenseSourceType.LOCAL_META.value if lic_val else LicenseSourceType.NONE.value
            lic_file = ""
            if exists:
                detected_lic, detected_file = cls._detect_license_in_directory(disk_path)
                lic_file = detected_file
                if not lic_val and detected_lic:
                    lic_val = detected_lic
                    lic_source = LicenseSourceType.LICENSE_FILE.value

            vsc_int = local_meta.get("vscode_integration") or {}
            if not isinstance(vsc_int, dict):
                vsc_int = {}

            apt_entry = linker_bounds.get(mod_name) or {}

            modules_out.append({
                "module_name": mod_name,
                "disk_path": disk_path,
                "exists": exists,
                "name": str(local_meta.get("name") or mod_name),
                "version": str(local_meta.get("version") or ""),
                "short_description": str(local_meta.get("short_description") or ""),
                "description": str(local_meta.get("description") or ""),
                "author": str(local_meta.get("author") or ""),
                "license": lic_val,
                "license_source": lic_source,
                "license_file": lic_file,
                "homepage": str(local_meta.get("homepage") or local_meta.get("url") or ""),
                "vscode_integration": {
                    "extensions": list(vsc_int.get("extensions") or []),
                    "settings_keys": sorted(list((vsc_int.get("settings") or {}).keys())),
                    "tasks_labels": [
                        t.get("label") for t in (vsc_int.get("tasks") or [])
                        if isinstance(t, dict) and t.get("label")
                    ],
                    "keybindings_count": len(vsc_int.get("keybindings") or []),
                },
                "git": cls._read_git_info(disk_path) if exists else {
                    "is_git_repo": False, "remote_url": "", "branch": "", "commit": ""
                },
                "apt_bound_packages": list(apt_entry.get("packages") or []),
                "apt_bound_extras": dict(apt_entry.get("extras_bound") or {}),
                "raw_local_meta": local_meta,
            })

        return modules_out

    # =========================================================================
    # 8. PIP -E PROJEKTY (VLASTNÉ METADÁTA, LICENCIE, GIT ZO ZDROJOVÉHO KÓDU)
    # =========================================================================

    @classmethod
    def _collect_editable_projects(
        cls,
        venv_path: str,
        manager_type: str,
        core: Any,
        apt_state: dict[str, Any],
        dist_info_map: dict[str, dict[str, Any]],
    ) -> list[dict[str, Any]]:
        pip_e_root = getattr(core, "pip_e_packages_root", "") or ""
        ed_bounds = apt_state.get("editable_packages_bound") or {}

        live_editables: dict[str, dict[str, Any]] = {}
        try:
            for item in AptLogic.get_editable_packages(venv_path, manager_type=manager_type) or []:
                norm = AptLogic._normalize(item.get("name", ""))
                if norm:
                    live_editables[norm] = item
        except Exception:
            pass

        all_norms = sorted(set(ed_bounds.keys()) | set(live_editables.keys()))
        results: list[dict[str, Any]] = []

        for norm in all_norms:
            live_item = live_editables.get(norm, {})
            bound_item = ed_bounds.get(norm, {})
            dist_item = dist_info_map.get(norm, {})

            stored_path = str(bound_item.get("path") or "")
            raw_loc = str(live_item.get("editable_project_location") or "")
            resolved_bound = (
                AptLogic.get_resolved_editable_path(stored_path, pip_e_root=pip_e_root or None)
                if stored_path
                else ""
            )

            disk_path = ""
            if raw_loc:
                disk_path = os.path.normpath(raw_loc)
            elif resolved_bound:
                disk_path = os.path.normpath(resolved_bound)
            elif dist_item.get("source", {}).get("url", "").startswith("file://"):
                file_url = dist_item["source"]["url"]
                disk_path = os.path.normpath(file_url.replace("file:///", "").replace("file://", ""))

            exists = bool(disk_path and os.path.isdir(disk_path))
            src_meta = cls._read_editable_source_metadata(disk_path) if exists else {}

            lic_val = src_meta.get("license") or dist_item.get("license") or ""
            lic_source = (
                src_meta.get("license_source")
                or (LicenseSourceType.DIST_INFO.value if dist_item.get("license") else LicenseSourceType.NONE.value)
            )
            lic_file = src_meta.get("license_file", "")

            results.append({
                "package_name": live_item.get("name") or dist_item.get("name") or src_meta.get("name") or norm,
                "normalized_name": norm,
                "installed_version": str(live_item.get("version") or dist_item.get("version") or ""),
                "source_version": src_meta.get("version", ""),
                "disk_path": disk_path,
                "stored_path": stored_path,
                "exists": exists,
                "name": src_meta.get("name") or dist_item.get("name") or norm,
                "description": src_meta.get("description") or dist_item.get("summary") or "",
                "license": lic_val,
                "license_source": lic_source,
                "license_file": lic_file,
                "authors": src_meta.get("authors") or ([dist_item["author"]] if dist_item.get("author") else []),
                "maintainers": src_meta.get("maintainers") or ([dist_item["maintainer"]] if dist_item.get("maintainer") else []),
                "requires_python": src_meta.get("requires_python") or dist_item.get("requires_python") or "",
                "homepage": src_meta.get("homepage") or dist_item.get("homepage") or "",
                "urls": src_meta.get("urls") or dist_item.get("project_urls") or {},
                "keywords": src_meta.get("keywords", []),
                "classifiers": src_meta.get("classifiers") or dist_item.get("classifiers") or [],
                "build_backend": src_meta.get("build_backend", ""),
                "manifest_files": src_meta.get("manifest_files", []),
                "git": cls._read_git_info(disk_path) if exists else {
                    "is_git_repo": False, "remote_url": "", "branch": "", "commit": ""
                },
                "apt_bound_packages": list(bound_item.get("packages") or []),
                "apt_bound_extras": dict(bound_item.get("extras_bound") or {}),
            })

        return results

    @classmethod
    def _read_editable_source_metadata(cls, project_dir: str) -> dict[str, Any]:
        """Prečíta vlastné metadáta a licenciu zo zdrojového kódu pip -e projektu."""
        meta: dict[str, Any] = {
            "name": "",
            "version": "",
            "description": "",
            "license": "",
            "license_source": LicenseSourceType.NONE.value,
            "license_file": "",
            "authors": [],
            "maintainers": [],
            "requires_python": "",
            "homepage": "",
            "urls": {},
            "keywords": [],
            "classifiers": [],
            "build_backend": "",
            "manifest_files": [],
        }
        if not project_dir or not os.path.isdir(project_dir):
            return meta

        for fname in ("pyproject.toml", "setup.cfg", "setup.py", "requirements.txt"):
            if os.path.isfile(os.path.join(project_dir, fname)):
                meta["manifest_files"].append(fname)

        # 1. pyproject.toml (PEP 621 + Poetry fallback)
        pyproject_file = os.path.join(project_dir, "pyproject.toml")
        if os.path.isfile(pyproject_file) and tomllib is not None:
            try:
                with open(pyproject_file, "rb") as f:
                    toml_data = tomllib.load(f)

                build_sys = toml_data.get("build-system") or {}
                if isinstance(build_sys, dict):
                    meta["build_backend"] = str(build_sys.get("build-backend") or "")

                proj = toml_data.get("project") or {}
                if isinstance(proj, dict) and proj:
                    meta["name"] = str(proj.get("name") or "")
                    meta["version"] = str(proj.get("version") or "")
                    meta["description"] = str(proj.get("description") or "")
                    meta["requires_python"] = str(proj.get("requires-python") or "")
                    meta["keywords"] = [str(k) for k in (proj.get("keywords") or []) if k]
                    meta["classifiers"] = [str(c) for c in (proj.get("classifiers") or []) if c]

                    urls = proj.get("urls") or {}
                    if isinstance(urls, dict):
                        meta["urls"] = {str(k): str(v) for k, v in urls.items()}
                        for k, v in meta["urls"].items():
                            if k.lower() in ("homepage", "home"):
                                meta["homepage"] = v
                                break

                    for role_key, target_key in (("authors", "authors"), ("maintainers", "maintainers")):
                        people = proj.get(role_key) or []
                        formatted_people = []
                        for p in people:
                            if isinstance(p, dict):
                                p_name = str(p.get("name") or "").strip()
                                p_mail = str(p.get("email") or "").strip()
                                if p_name and p_mail:
                                    formatted_people.append(f"{p_name} <{p_mail}>")
                                elif p_name or p_mail:
                                    formatted_people.append(p_name or p_mail)
                            elif isinstance(p, str) and p.strip():
                                formatted_people.append(p.strip())
                        meta[target_key] = formatted_people

                    lic_field = proj.get("license")
                    if isinstance(lic_field, str) and lic_field.strip():
                        meta["license"] = lic_field.strip()
                        meta["license_source"] = LicenseSourceType.PYPROJECT_TOML.value
                    elif isinstance(lic_field, dict):
                        if lic_field.get("text"):
                            raw_t = str(lic_field["text"]).strip()
                            meta["license"] = raw_t.splitlines()[0].strip() if len(raw_t) > 120 else raw_t
                            meta["license_source"] = LicenseSourceType.PYPROJECT_TOML.value
                        elif lic_field.get("file"):
                            meta["license_file"] = str(lic_field["file"]).strip()

                    if not meta["license"] and meta["classifiers"]:
                        lic_cls = [c for c in meta["classifiers"] if c.startswith("License ::")]
                        if lic_cls:
                            meta["license"] = lic_cls[-1].split("::")[-1].strip()
                            meta["license_source"] = LicenseSourceType.PYPROJECT_TOML.value

                poetry = (toml_data.get("tool") or {}).get("poetry") or {}
                if isinstance(poetry, dict) and poetry:
                    if not meta["name"]:
                        meta["name"] = str(poetry.get("name") or "")
                    if not meta["version"]:
                        meta["version"] = str(poetry.get("version") or "")
                    if not meta["description"]:
                        meta["description"] = str(poetry.get("description") or "")
                    if not meta["license"] and poetry.get("license"):
                        meta["license"] = str(poetry.get("license"))
                        meta["license_source"] = LicenseSourceType.PYPROJECT_TOML.value
                    if not meta["authors"] and isinstance(poetry.get("authors"), list):
                        meta["authors"] = [str(a) for a in poetry["authors"] if a]
                    if not meta["homepage"] and poetry.get("homepage"):
                        meta["homepage"] = str(poetry["homepage"])
            except Exception:
                pass

        # 2. setup.cfg fallback
        setup_cfg = os.path.join(project_dir, "setup.cfg")
        if os.path.isfile(setup_cfg):
            try:
                cp = configparser.ConfigParser(interpolation=None)
                cp.read(setup_cfg, encoding="utf-8")
                if not meta["name"]:
                    meta["name"] = cp.get("metadata", "name", fallback="").strip()
                if not meta["version"]:
                    meta["version"] = cp.get("metadata", "version", fallback="").strip()
                if not meta["description"]:
                    meta["description"] = cp.get("metadata", "description", fallback="").strip()
                if not meta["license"]:
                    cfg_lic = cp.get("metadata", "license", fallback="").strip()
                    if cfg_lic:
                        meta["license"] = cfg_lic
                        meta["license_source"] = LicenseSourceType.SETUP_CFG.value
                if not meta["authors"]:
                    auth = cp.get("metadata", "author", fallback="").strip()
                    mail = cp.get("metadata", "author_email", fallback="").strip()
                    if auth and mail:
                        meta["authors"] = [f"{auth} <{mail}>"]
                    elif auth or mail:
                        meta["authors"] = [auth or mail]
                if not meta["homepage"]:
                    meta["homepage"] = cp.get("metadata", "url", fallback="").strip()
                if not meta["requires_python"]:
                    meta["requires_python"] = cp.get("options", "python_requires", fallback="").strip()
            except Exception:
                pass

        # 3. setup.py fallback (bezpečný AST scan bez spustenia kódu)
        setup_py = os.path.join(project_dir, "setup.py")
        if os.path.isfile(setup_py):
            setup_kwargs = cls._extract_setup_py_metadata(setup_py)
            if not meta["name"] and setup_kwargs.get("name"):
                meta["name"] = setup_kwargs["name"]
            if not meta["version"] and setup_kwargs.get("version"):
                meta["version"] = setup_kwargs["version"]
            if not meta["description"] and setup_kwargs.get("description"):
                meta["description"] = setup_kwargs["description"]
            if not meta["license"] and setup_kwargs.get("license"):
                meta["license"] = setup_kwargs["license"]
                meta["license_source"] = LicenseSourceType.SETUP_PY.value
            if not meta["homepage"] and setup_kwargs.get("url"):
                meta["homepage"] = setup_kwargs["url"]
            if not meta["requires_python"] and setup_kwargs.get("python_requires"):
                meta["requires_python"] = setup_kwargs["python_requires"]
            if not meta["authors"] and setup_kwargs.get("author"):
                auth = setup_kwargs["author"]
                mail = setup_kwargs.get("author_email", "")
                meta["authors"] = [f"{auth} <{mail}>" if mail else auth]

        # 4. Súbor LICENSE* priamo v priečinku projektu
        detected_lic, detected_file = cls._detect_license_in_directory(project_dir, preferred_file=meta["license_file"])
        if detected_file and not meta["license_file"]:
            meta["license_file"] = detected_file
        if not meta["license"] and detected_lic:
            meta["license"] = detected_lic
            meta["license_source"] = LicenseSourceType.LICENSE_FILE.value

        return meta

    @staticmethod
    def _extract_setup_py_metadata(setup_py_path: str) -> dict[str, str]:
        extracted: dict[str, str] = {}
        target_keys = {"name", "version", "description", "license", "author", "author_email", "url", "python_requires"}
        try:
            with open(setup_py_path, "r", encoding="utf-8", errors="replace") as f:
                tree = ast.parse(f.read(), filename=setup_py_path)
            for node in ast.walk(tree):
                if isinstance(node, ast.Call):
                    func_name = ""
                    if isinstance(node.func, ast.Name):
                        func_name = node.func.id
                    elif isinstance(node.func, ast.Attribute):
                        func_name = node.func.attr
                    if func_name == "setup":
                        for kw in node.keywords:
                            if kw.arg in target_keys and isinstance(kw.value, ast.Constant) and isinstance(kw.value.value, str):
                                extracted[kw.arg] = kw.value.value.strip()
                        break
        except Exception:
            pass
        return extracted

    @classmethod
    def _detect_license_in_directory(
        cls,
        directory: str,
        preferred_file: str = "",
    ) -> tuple[str, str]:
        """Zistí typ licencie z LICENSE* súboru v priečinku."""
        if not directory or not os.path.isdir(directory):
            return "", ""

        candidates: list[str] = []
        if preferred_file:
            candidates.append(preferred_file)
        candidates.extend(cls._LICENSE_FILENAMES)

        chosen_path = ""
        chosen_name = ""
        try:
            dir_files = {f.lower(): f for f in os.listdir(directory) if os.path.isfile(os.path.join(directory, f))}
            for cand in candidates:
                real_name = dir_files.get(cand.lower())
                if real_name:
                    chosen_name = real_name
                    chosen_path = os.path.join(directory, real_name)
                    break
        except OSError:
            return "", ""

        if not chosen_path:
            return "", ""

        try:
            with open(chosen_path, "r", encoding="utf-8", errors="replace") as f:
                snippet = f.read(4000)
        except OSError:
            return "", chosen_name

        low = snippet.lower()
        if "gnu affero general public license" in low and "version 3" in low:
            return "AGPL-3.0", chosen_name
        if "gnu general public license" in low:
            if "version 3" in low:
                return "GPL-3.0", chosen_name
            if "version 2" in low:
                return "GPL-2.0", chosen_name
            return "GPL", chosen_name
        if "gnu lesser general public license" in low:
            return "LGPL", chosen_name
        if "apache license" in low and "version 2.0" in low:
            return "Apache-2.0", chosen_name
        if "mozilla public license version 2.0" in low:
            return "MPL-2.0", chosen_name
        if "permission is hereby granted, free of charge" in low:
            return "MIT", chosen_name
        if "redistribution and use in source and binary forms" in low:
            if "neither the name of" in low:
                return "BSD-3-Clause", chosen_name
            return "BSD-2-Clause", chosen_name
        if "permission to use, copy, modify, and/or distribute this software for any purpose" in low:
            return "ISC", chosen_name
        if "free and unencumbered software released into the public domain" in low:
            return "Unlicense", chosen_name

        return f"Custom ({chosen_name})", chosen_name

    @staticmethod
    def _read_git_info(directory: str) -> dict[str, Any]:
        """Prečíta .git/HEAD a .git/config priamo zo súborov bez spúšťania git procesu."""
        info = {"is_git_repo": False, "remote_url": "", "branch": "", "commit": ""}
        if not directory or not os.path.isdir(directory):
            return info

        git_entry = os.path.join(directory, ".git")
        git_dir = ""
        if os.path.isdir(git_entry):
            git_dir = git_entry
        elif os.path.isfile(git_entry):
            try:
                with open(git_entry, "r", encoding="utf-8", errors="replace") as f:
                    line = f.read().strip()
                if line.lower().startswith("gitdir:"):
                    raw_gitdir = line.split(":", 1)[1].strip()
                    git_dir = raw_gitdir if os.path.isabs(raw_gitdir) else os.path.normpath(os.path.join(directory, raw_gitdir))
            except OSError:
                pass

        if not git_dir or not os.path.isdir(git_dir):
            return info

        info["is_git_repo"] = True

        head_file = os.path.join(git_dir, "HEAD")
        if os.path.isfile(head_file):
            try:
                with open(head_file, "r", encoding="utf-8", errors="replace") as f:
                    head_val = f.read().strip()
                if head_val.startswith("ref:"):
                    ref_rel = head_val.split(":", 1)[1].strip()
                    info["branch"] = ref_rel.replace("refs/heads/", "")
                    ref_path = os.path.join(git_dir, *ref_rel.split("/"))
                    if os.path.isfile(ref_path):
                        with open(ref_path, "r", encoding="utf-8", errors="replace") as rf:
                            info["commit"] = rf.read().strip()
                else:
                    info["commit"] = head_val
            except OSError:
                pass

        cfg_file = os.path.join(git_dir, "config")
        if os.path.isfile(cfg_file):
            try:
                cp = configparser.ConfigParser(interpolation=None)
                cp.read(cfg_file, encoding="utf-8")
                for sec in cp.sections():
                    if sec.strip() in ('remote "origin"', "remote 'origin'") or sec.strip().startswith("remote "):
                        url_val = cp.get(sec, "url", fallback="").strip()
                        if url_val:
                            info["remote_url"] = url_val
                            if "origin" in sec:
                                break
            except Exception:
                pass

        return info

    # =========================================================================
    # 9. KONTROLA INTEGRITY A SÚHRNY
    # =========================================================================

    @staticmethod
    def _run_dependency_check(venv_path: str, manager_type: str) -> dict[str, Any]:
        try:
            dispatcher = PackageManagerFactory.get_dispatcher(manager_type, venv_path)
            cmd = dispatcher.get("check")
            CREATE_NO_WINDOW = 0x08000000 if os.name == "nt" else 0
            res = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                creationflags=CREATE_NO_WINDOW,
                timeout=25,
            )
            out = (res.stdout + "\n" + res.stderr).strip()
            return {
                "checked": True,
                "ok": (res.returncode == 0),
                "returncode": res.returncode,
                "output": out,
            }
        except Exception as e:
            return {
                "checked": False,
                "ok": None,
                "returncode": None,
                "output": str(e),
            }

    @staticmethod
    def _build_summary(
        packages: dict[str, dict[str, Any]],
        tree_counts: dict[Any, int],
        tree_total: int,
        dependency_check: dict[str, Any],
    ) -> dict[str, Any]:
        license_summary: dict[str, int] = {}
        source_summary: dict[str, int] = {}
        outdated_count = 0

        for pkg in packages.values():
            if pkg.get("is_outdated"):
                outdated_count += 1

            lic = pkg.get("license") or "UNKNOWN"
            license_summary[lic] = license_summary.get(lic, 0) + 1

            src_type = (pkg.get("source") or {}).get("type") or PackageSourceType.PYPI.value
            source_summary[src_type] = source_summary.get(src_type, 0) + 1

        def _cat_count(cat: PackageCategory, default: int = 0) -> int:
            return int(tree_counts.get(cat.value, tree_counts.get(cat, default)))

        return {
            "total_packages": int(tree_total or len(packages)),
            "outdated_count": outdated_count,
            "category_counts": {
                "all": _cat_count(PackageCategory.ALL, len(packages)),
                "packages": _cat_count(PackageCategory.PACKAGES),
                "explicit": _cat_count(PackageCategory.EXPLICIT),
                "editable": _cat_count(PackageCategory.EDITABLE),
                "linker": _cat_count(PackageCategory.LINKER),
                "system": _cat_count(PackageCategory.SYSTEM),
                "orphans": _cat_count(PackageCategory.ORPHANS),
            },
            "license_summary": dict(sorted(license_summary.items(), key=lambda x: (-x[1], x[0].lower()))),
            "source_summary": dict(sorted(source_summary.items(), key=lambda x: (-x[1], x[0]))),
            "dependency_check": dependency_check,
        }