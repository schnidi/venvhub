# -*- coding: utf-8 -*-
#-------------------------------------------------------------------------------
# Súbor: core/logic/sluzby/packages/req_toml.py
# Nízkoúrovňová služba pre export skutočného full-locku do pyproject.toml.
#-------------------------------------------------------------------------------

import os
import json
import re
from datetime import datetime
from enum import Enum
from typing import Optional, Callable, Any

from core._path import Paths
from core.logic.sluzby.apt_logic import AptLogic
from core.logic.sluzby.language_bridge import LanguageBridge
from core.core_bridge import CoreBridge


def _tr(key: str, default: str, **kwargs) -> str:
    text = LanguageBridge.translate(key, default)
    if kwargs:
        try:
            return text.format(**kwargs)
        except Exception:
            pass
    return text


class TomlExportStatus(str, Enum):
    SUCCESS = "SUCCESS"
    EMPTY = "EMPTY"
    NO_VENV = "NO_VENV"
    WRITE_ERROR = "WRITE_ERROR"


class ReqTomlService:

    @staticmethod
    def _get_full_python_version(venv_path: Optional[str]) -> str:
        """Získa presnú plnú verziu Pythonu (napr. 3.13.3) z pyvenv.cfg so zálohou na CoreBridge."""
        if not venv_path:
            return ""

        cfg_path = Paths.get_pyvenv_cfg_path(venv_path)
        if os.path.isfile(cfg_path):
            try:
                with open(cfg_path, "r", encoding="utf-8-sig", errors="replace") as f:
                    content = f.read()
                match = re.search(r'^version\s*=\s*(\d+\.\d+(?:\.\d+)?)', content, re.MULTILINE)
                if not match:
                    match = re.search(r'^version_info\s*=\s*(\d+\.\d+(?:\.\d+)?)', content, re.MULTILINE)
                if match:
                    return match.group(1)
            except Exception:
                pass

        try:
            return str(CoreBridge.get_venv_python_version(venv_path) or "").strip()
        except Exception:
            return ""

    @staticmethod
    def _get_direct_url_spec(dist_info_path: str, norm_pkg_name: str) -> Optional[str]:
        direct_url_file = os.path.join(dist_info_path, "direct_url.json")
        if not os.path.exists(direct_url_file):
            return None

        try:
            with open(direct_url_file, "r", encoding="utf-8") as f:
                data = json.load(f)

            url = data.get("url", "")
            vcs_info = data.get("vcs_info", {})
            sub = data.get("subdirectory", "")

            if vcs_info:
                vcs_type = vcs_info.get("vcs", "git")
                rev = vcs_info.get("requested_revision") or vcs_info.get("commit_id")
                base = f"{vcs_type}+{url}@{rev}" if rev else f"{vcs_type}+{url}"
                full = f"{base}#subdirectory={sub}" if sub else base
                return f"{norm_pkg_name} @ {full}"

            if url.startswith(("http://", "https://", "file://")):
                full = f"{url}#subdirectory={sub}" if sub else url
                return f"{norm_pkg_name} @ {full}"
        except Exception:
            pass

        return None

    @classmethod
    def _find_dist_info_dir(cls, site_pkgs: str, norm_pkg_name: str) -> Optional[str]:
        if not site_pkgs or not os.path.exists(site_pkgs):
            return None
        try:
            for entry in os.listdir(site_pkgs):
                if entry.lower().endswith(".dist-info"):
                    stem = entry[:-len(".dist-info")]
                    raw_name, _, _ = stem.partition("-")
                    if AptLogic._normalize(raw_name) == norm_pkg_name:
                        return os.path.join(site_pkgs, entry)
        except Exception:
            pass
        return None

    @classmethod
    def build_dependencies_list(
        cls,
        venv_path: str,
        master_data: dict,
        selected_packages: Optional[list[str]] = None,
        pin_exact: bool = True
    ) -> list[str]:
        flat_index = master_data.get("flat_index", {})
        state_data = master_data.get("state_data", {})
        site_pkgs = AptLogic._get_site_packages_dir(venv_path)

        dependencies = []
        op = "==" if pin_exact else ">="

        req_cache = set(AptLogic._normalize(p) for p in state_data.get("requirements_cache", []))
        explicit_pkgs = set(AptLogic._normalize(p) for p in state_data.get("explicit", []))
        editable_bounds = state_data.get("editable_packages_bound", {})
        linker_bounds = state_data.get("linker_packages_bound", {})
        req_extras = state_data.get("requirements_extras_bound", {})
        exp_extras = state_data.get("explicit_extras_bound", {})
        package_origins = state_data.get("package_origins", {})
        pip_e_root = master_data.get("pip_e_root", "")

        try:
            system_pkgs = AptLogic.ensure_system_packages(venv_path)
        except Exception:
            system_pkgs = set()

        installed_versions = AptLogic._collect_installed_versions(venv_path)

        extras_by_parent: dict[str, set[str]] = {}
        for parent, kids in req_extras.items():
            extras_by_parent.setdefault(AptLogic._normalize(parent), set()).update(
                [AptLogic._normalize(k) for k in kids]
            )
        for parent, kids in exp_extras.items():
            extras_by_parent.setdefault(AptLogic._normalize(parent), set()).update(
                [AptLogic._normalize(k) for k in kids]
            )

        linker_exclusive_pkgs = set()
        for mod_info in linker_bounds.values():
            for p in mod_info.get("packages", []):
                linker_exclusive_pkgs.add(AptLogic._normalize(p))
            for c_list in mod_info.get("extras_bound", {}).values():
                for c in c_list:
                    linker_exclusive_pkgs.add(AptLogic._normalize(c))

        graph = master_data.get("graph") or AptLogic.get_dependency_graph(venv_path) or {}
        project_roots = req_cache | explicit_pkgs | {AptLogic._normalize(k) for k in editable_bounds.keys()}

        if selected_packages is not None and len(selected_packages) > 0:
            project_roots = {AptLogic._normalize(p) for p in selected_packages}

        full_project_packages = set()
        queue = list(project_roots)
        visited = set()

        while queue:
            curr = queue.pop(0)
            norm_curr = AptLogic._normalize(curr)
            if norm_curr in visited or norm_curr in system_pkgs:
                continue
            visited.add(norm_curr)
            full_project_packages.add(norm_curr)

            for dep in graph.get(norm_curr, []):
                norm_dep = AptLogic._normalize(dep)
                if norm_dep not in visited and norm_dep not in system_pkgs:
                    queue.append(norm_dep)

            for kid in extras_by_parent.get(norm_curr, []):
                norm_kid = AptLogic._normalize(kid)
                if norm_kid not in visited and norm_kid not in system_pkgs:
                    queue.append(norm_kid)

            if norm_curr in editable_bounds:
                e_info = editable_bounds[norm_curr]
                for p in e_info.get("packages", []):
                    queue.append(p)
                for c_list in e_info.get("extras_bound", {}).values():
                    for c in c_list:
                        queue.append(c)

        final_targets = set()
        for pkg in full_project_packages:
            if pkg in system_pkgs:
                continue
            if pkg in linker_exclusive_pkgs and pkg not in project_roots:
                parents = graph.get(pkg, [])
                if not any(p in project_roots for p in parents):
                    continue
            final_targets.add(pkg)

        for norm in sorted(final_targets):
            info = flat_index.get(norm, {})
            raw_pkg_name = info.get("name") or norm

            if norm in editable_bounds:
                portable_rel_path = f"file://./packages/{raw_pkg_name}"
                dependencies.append(f"{raw_pkg_name} @ {portable_rel_path}")
                continue

            bound_kids = extras_by_parent.get(norm, set())
            extras_suffix = ""
            if bound_kids:
                extras_map = AptLogic.get_extras_map_from_metadata(venv_path, norm)
                active_extras = set()
                for extra_name, extra_pkgs in extras_map.items():
                    norm_extra_pkgs = {AptLogic._normalize(p) for p in extra_pkgs}
                    if norm_extra_pkgs and (norm_extra_pkgs & bound_kids):
                        active_extras.add(extra_name)

                if active_extras:
                    extras_suffix = f"[{','.join(sorted(active_extras))}]"

            pkg_spec_base = f"{raw_pkg_name}{extras_suffix}"

            dist_info = cls._find_dist_info_dir(site_pkgs, norm)
            if dist_info:
                direct_spec = cls._get_direct_url_spec(dist_info, pkg_spec_base)
                if direct_spec:
                    if "@ file://" in direct_spec:
                        dependencies.append(f"{pkg_spec_base} @ file://./packages/{raw_pkg_name}")
                    else:
                        dependencies.append(direct_spec)
                    continue

            # Fallback na package_origins, ak by dist-info chýbal
            if norm in package_origins:
                dependencies.append(f"{pkg_spec_base} @ {package_origins[norm]}")
                continue

            version = info.get("version") or installed_versions.get(norm)
            if version and version != "unknown":
                dependencies.append(f"{pkg_spec_base}{op}{version}")
            else:
                dependencies.append(pkg_spec_base)

        return dependencies

    @staticmethod
    def _format_toml_array(items: list[str], indent_spaces: int = 4) -> str:
        if not items:
            return "[]"
        pad = " " * indent_spaces
        lines = ["[\n"]
        for item in sorted(items):
            lines.append(f'{pad}"{item}",\n')
        lines.append(" " * max(0, indent_spaces - 4) + "]")
        return "".join(lines)

    @classmethod
    def _build_venvhub_capsule_section(
        cls,
        master_data: dict,
        venv_name: str,
        venv_path: Optional[str] = None,
    ) -> str:
        state_data = master_data.get("state_data", {})
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        py_full_ver = cls._get_full_python_version(venv_path)

        system_pkgs = state_data.get("system_packages") or []
        explicit_pkgs = state_data.get("explicit", [])
        req_cache = state_data.get("requirements_cache", [])
        exp_extras = state_data.get("explicit_extras_bound", {})
        req_extras = state_data.get("requirements_extras_bound", {})
        linker_bounds = state_data.get("linker_packages_bound", {})
        editable_bounds = state_data.get("editable_packages_bound", {})
        package_origins = state_data.get("package_origins", {})
        flat_index = master_data.get("flat_index", {})

        out = []
        out.append("\n# =============================================================================")
        out.append("# VENVHUB GENETIC CAPSULE (Iba pre VenvHub Pro - ostatné nástroje ignorujú)")
        out.append("# =============================================================================\n")

        out.append("[tool.venvhub]")
        out.append('schema_version = "1.0"')
        out.append(f'generated_at = "{now_str}"')
        out.append(f'source_venv = "{venv_name}"')
        if py_full_ver:
            out.append(f'python_version = "{py_full_ver}"')
        out.append("")

        out.append("# --- ODSEPAROVANÝ LOKÁLNY LINKER (Závislosti vývojových modulov) ---")
        if not linker_bounds:
            out.append("[tool.venvhub.linker]\n")
        else:
            for mod_name, mod_info in sorted(linker_bounds.items()):
                out.append(f'[tool.venvhub.linker."{mod_name}"]')
                pkgs = mod_info.get("packages", [])

                locked_mod_pkgs = []
                for p in pkgs:
                    norm_p = AptLogic._normalize(p)
                    ver = flat_index.get(norm_p, {}).get("version", "")
                    locked_mod_pkgs.append(f"{p}=={ver}" if ver and ver != "unknown" else p)

                out.append(f"packages = {cls._format_toml_array(locked_mod_pkgs, indent_spaces=4)}")

                ex_bound = mod_info.get("extras_bound", {})
                if ex_bound:
                    out.append(f'[tool.venvhub.linker."{mod_name}".extras_bound]')
                    for p_pkg, c_list in sorted(ex_bound.items()):
                        c_fmt = ", ".join([f'"{c}"' for c in sorted(c_list)])
                        out.append(f'"{p_pkg}" = [{c_fmt}]')
                out.append("")

        out.append("[tool.venvhub.state]")
        out.append(f"system_packages = {cls._format_toml_array(system_pkgs)}")
        out.append(f"explicit = {cls._format_toml_array(explicit_pkgs)}")
        out.append(f"requirements_cache = {cls._format_toml_array(req_cache)}\n")

        out.append("[tool.venvhub.state.explicit_extras_bound]")
        for parent, kids in sorted(exp_extras.items()):
            kids_fmt = ", ".join([f'"{k}"' for k in sorted(kids)])
            out.append(f'"{parent}" = [{kids_fmt}]')
        out.append("")

        out.append("[tool.venvhub.state.requirements_extras_bound]")
        for parent, kids in sorted(req_extras.items()):
            kids_fmt = ", ".join([f'"{k}"' for k in sorted(kids)])
            out.append(f'"{parent}" = [{kids_fmt}]')
        out.append("")

        out.append("# --- Editovateľné balíčky (pip -e) s relatívnymi cestami ---")
        if not editable_bounds:
            out.append("[tool.venvhub.state.editable_packages_bound]\n")
        else:
            for e_name, e_info in sorted(editable_bounds.items()):
                out.append(f'[tool.venvhub.state.editable_packages_bound."{e_name}"]')
                out.append(f'path = "{e_info.get("path", "")}"')
                e_pkgs = e_info.get("packages", [])
                out.append(f"packages = {cls._format_toml_array(e_pkgs, indent_spaces=4)}")

                e_ex = e_info.get("extras_bound", {})
                if e_ex:
                    out.append(f'[tool.venvhub.state.editable_packages_bound."{e_name}".extras_bound]')
                    for p_pkg, c_list in sorted(e_ex.items()):
                        c_fmt = ", ".join([f'"{c}"' for c in sorted(c_list)])
                        out.append(f'"{p_pkg}" = [{c_fmt}]')
                out.append("")

        out.append("# --- Evidencia pôvodu balíčkov (Git / URL / Archívy mimo PyPI) ---")
        out.append("[tool.venvhub.state.package_origins]")
        if package_origins:
            for p_norm, origin_spec in sorted(package_origins.items()):
                out.append(f'"{p_norm}" = "{origin_spec}"')
        out.append("")

        out.append("# --- Kompletný odtlačok všetkých nainštalovaných verzií na disku ---")
        out.append("[tool.venvhub.locked_versions]")
        for norm_p, p_info in sorted(flat_index.items()):
            p_ver = p_info.get("version", "")
            if p_ver and p_ver != "unknown":
                out.append(f'"{norm_p}" = "{p_ver}"')
        out.append("")

        return "\n".join(out)

    @classmethod
    def export_to_toml(
        cls,
        venv_path: str,
        target_file_path: str,
        master_data: dict,
        project_name: str = "my-project",
        selected_packages: Optional[list[str]] = None,
        pin_exact: bool = True,
        include_venvhub_capsule: bool = True,
        log_callback: Optional[Callable[[str], None]] = None
    ) -> tuple[TomlExportStatus, str, int]:
        def _log(msg):
            if log_callback:
                log_callback(msg)

        if not venv_path or not os.path.exists(venv_path):
            err_no_venv = _tr("toml_export_err_no_venv", "Venv neexistuje: {path}", path=venv_path)
            return TomlExportStatus.NO_VENV, err_no_venv, 0

        _log(_tr("toml_export_log_gathering", "🔍 [TOML Full-Lock] Zbieram kompletný strom závislostí z venvu..."))

        try:
            deps = cls.build_dependencies_list(
                venv_path=venv_path,
                master_data=master_data,
                selected_packages=selected_packages,
                pin_exact=pin_exact
            )
        except Exception as e:
            err_build = _tr("toml_export_err_build", "Chyba pri zostavovaní závislostí: {err}", err=str(e))
            _log(f"❌ [TOML Export] {err_build}")
            return TomlExportStatus.WRITE_ERROR, err_build, 0

        if not deps:
            _log(_tr("toml_export_log_empty", "⚠️ [TOML Export] Nenašli sa žiadne vhodné balíčky na export."))
            err_empty = _tr("toml_export_err_empty_desc", "Neboli vybrané ani nájdené žiadne balíčky.")
            return TomlExportStatus.EMPTY, err_empty, 0

        deps_formatted = "\n".join([f'    "{d}",' for d in deps])
        venv_name = os.path.basename(os.path.normpath(venv_path))

        abs_target_path = os.path.abspath(target_file_path)
        target_dir = os.path.dirname(abs_target_path)

        has_readme = any(os.path.isfile(os.path.join(target_dir, f)) for f in ["README.md", "README.rst", "README.txt", "README"])
        readme_line = 'readme = "README.md"\n' if has_readme else ""

        clean_name = re.sub(r"[^a-zA-Z0-9._-]+", "-", project_name).strip("-._")
        if not clean_name:
            clean_name = "project"

        py_ver = CoreBridge.get_venv_python_version(venv_path)
        requires_py_line = f'requires-python = ">={py_ver}"\n' if py_ver else ""

        toml_content = f"""[build-system]
requires = ["setuptools>=61.0"]
build-backend = "setuptools.build_meta"

[project]
name = "{clean_name}"
version = "0.1.0"
description = "Exported from VenvHub Pro (Full Locked Environment)"
{readme_line}{requires_py_line}dependencies = [
{deps_formatted}
]
"""

        if include_venvhub_capsule:
            capsule = cls._build_venvhub_capsule_section(master_data, venv_name, venv_path=venv_path)
            toml_content += capsule

        try:
            abs_target_path = os.path.abspath(target_file_path)
            target_dir = os.path.dirname(abs_target_path)
            os.makedirs(target_dir, exist_ok=True)

            with open(abs_target_path, "w", encoding="utf-8") as f:
                f.write(toml_content)

            success_msg = _tr(
                "toml_export_log_success",
                "✅ [TOML Export] Súbor '{filename}' úspešne vytvorený ({count} zamknutých balíčkov + VenvHub kapsula).",
                filename=os.path.basename(abs_target_path),
                count=len(deps)
            )
            _log(success_msg)
            return TomlExportStatus.SUCCESS, abs_target_path, len(deps)

        except Exception as e:
            err_msg = _tr("toml_export_err_write", "Chyba pri zápise do súboru: {err}", err=str(e))
            _log(f"❌ [TOML Export] {err_msg}")
            return TomlExportStatus.WRITE_ERROR, err_msg, 0

    @classmethod
    def load_state_from_toml(cls, toml_file_path: str) -> Optional[dict]:
        if not toml_file_path or not os.path.isfile(toml_file_path):
            return None

        try:
            import tomllib
            with open(toml_file_path, "rb") as f:
                data = tomllib.load(f)
            return data.get("tool", {}).get("venvhub", {}).get("state")
        except Exception:
            pass

        try:
            import tomli
            with open(toml_file_path, "rb") as f:
                data = tomli.load(f)
            return data.get("tool", {}).get("venvhub", {}).get("state")
        except Exception:
            pass

        return None