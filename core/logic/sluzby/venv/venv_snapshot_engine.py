# -*- coding: utf-8 -*-
#-------------------------------------------------------------------------------
# Súbor: core/logic/sluzby/venv/venv_snapshot_engine.py
# Proxmox-style snapshot engine pre venv kontajnery.
# Plná podpora rekonštrukcie stavu vrátane privátnych balíčkov (package_origins).
#-------------------------------------------------------------------------------

import os
import re
import json
from datetime import datetime
from typing import Optional, Callable, Any

from core.core_bridge import CoreBridge
from core.core_states import PackageOperationStatus, EditableOperationStatus, LinkerOperationStatus
from core.logic.sluzby.apt_logic import AptLogic
from core.logic.sluzby.packages.req_toml import ReqTomlService, TomlExportStatus
from core.logic.sluzby.venv.pack_operation_state import AptState, AptStatusEvent
from core.logic.sluzby.venv.pack_tree import PackageTreeService
from core.logic.sluzby.language_bridge import LanguageBridge


class VenvSnapshotEngine:
    SNAPSHOT_DIR_NAME = ".venvhub_snapshots"
    ROLLBACK_TOML_NAME = "_rollback_pre_apply.toml"
    APPLY_LOCK_NAME = "_snapshot_apply.lock"

    # ------------------------------------------------------------------
    # Pomocné
    # ------------------------------------------------------------------
    @staticmethod
    def _emit(
        state: AptState,
        log_callback: Optional[Callable[[str], None]] = None,
        status_callback: Optional[Callable[[AptStatusEvent], None]] = None,
        progress_pct: Optional[int] = None,
        data: Optional[dict] = None,
        **msg_kwargs
    ) -> AptStatusEvent:
        ctx = dict(data or {})
        for k, v in msg_kwargs.items():
            ctx.setdefault(k, v)
        msg = state.format_message(**msg_kwargs)
        event = AptStatusEvent(state=state, message=msg, progress_pct=progress_pct, data=ctx)
        if log_callback:
            try:
                log_callback(msg)
            except Exception:
                pass
        if status_callback:
            try:
                status_callback(event)
            except Exception:
                pass
        return event

    @staticmethod
    def _read_toml(path: str) -> Optional[dict]:
        try:
            try:
                import tomllib
            except ImportError:
                import tomli as tomllib
            with open(path, "rb") as f:
                return tomllib.load(f)
        except Exception:
            return None

    @staticmethod
    def _norm_name(spec: str) -> str:
        return AptLogic._normalize(AptLogic._extract_package_name(spec) or "")

    @classmethod
    def _parse_snapshot(cls, data: dict) -> tuple[list[str], dict[str, str], dict, dict]:
        venvhub = data.get("tool", {}).get("venvhub", {})
        deps = list(data.get("project", {}).get("dependencies", []))
        locked = {AptLogic._normalize(k): str(v) for k, v in venvhub.get("locked_versions", {}).items()}

        if not locked:
            for dep in deps:
                m = re.search(r"==\s*([^\s;,]+)", dep)
                name = cls._norm_name(dep)
                if m and name and " @ " not in dep:
                    locked[name] = m.group(1)

        return deps, locked, venvhub.get("state", {}), venvhub.get("linker", {})

    @staticmethod
    def _canon(obj: Any) -> Any:
        if isinstance(obj, dict):
            return {k: VenvSnapshotEngine._canon(v) for k, v in obj.items()}
        if isinstance(obj, list):
            return sorted((VenvSnapshotEngine._canon(x) for x in obj),
                          key=lambda v: json.dumps(v, sort_keys=True))
        return obj

    @classmethod
    def _state_from_capsule(cls, snap_state: dict, snap_linker: dict, current_state: dict) -> dict:
        N = AptLogic._normalize
        system_pkgs = list(snap_state.get("system_packages") or current_state.get("system_packages") or [])
        system_set = set(system_pkgs)

        def norm_map(m: dict) -> dict:
            return {N(k): sorted({N(c) for c in (v or [])}) for k, v in (m or {}).items()}

        linker = {}
        for mod_name, info in (snap_linker or {}).items():
            pkgs = [N(AptLogic._extract_package_name(p)) for p in info.get("packages", [])]
            extras = {
                N(AptLogic._extract_package_name(parent)): [N(AptLogic._extract_package_name(c)) for c in kids]
                for parent, kids in info.get("extras_bound", {}).items()
            }
            linker[mod_name] = AptLogic._clean_linker_entry(pkgs, extras, system_pkgs=system_set)

        # Zabezpečíme prenos evidencie pôvodu (package_origins)
        raw_origins = snap_state.get("package_origins", {})
        norm_origins = {N(k): str(v).strip() for k, v in raw_origins.items() if k and v}

        return {
            "system_packages": system_pkgs,
            "explicit": sorted({N(p) for p in snap_state.get("explicit", [])}),
            "explicit_extras_bound": norm_map(snap_state.get("explicit_extras_bound", {})),
            "requirements_cache": sorted({N(p) for p in snap_state.get("requirements_cache", [])}),
            "requirements_extras_bound": norm_map(snap_state.get("requirements_extras_bound", {})),
            "linker_packages_bound": linker,
            "editable_packages_bound": dict(snap_state.get("editable_packages_bound", {})),
            "package_origins": norm_origins,
        }

    @classmethod
    def _restore_state(cls, venv_path: str, snap_state: dict, snap_linker: dict) -> bool:
        with AptLogic._get_venv_lock(venv_path):
            current = AptLogic._load_state_data(venv_path)
            full_state = cls._state_from_capsule(snap_state, snap_linker, current)
            return AptLogic._save_state_data(venv_path, full_state)

    @staticmethod
    def _order_for_removal(names: list[str], graph: dict) -> list[str]:
        remaining, ordered = set(names), []
        while remaining:
            ready = sorted(
                n for n in remaining
                if not any(n in graph.get(p, []) for p in remaining if p != n)
            )
            if not ready:
                ready = sorted(remaining)
            ordered.extend(ready)
            remaining.difference_update(ready)
        return ordered

    @classmethod
    def _export_current_capsule(cls, venv_path: str, target_toml: str, core, log_callback=None) -> tuple[bool, str]:
        master_data = PackageTreeService.build_tree_master(venv_path, core)
        if "error" in master_data:
            return False, str(master_data["error"])

        project_name = getattr(core, "active_project", None) or "container"
        os.makedirs(os.path.dirname(os.path.abspath(target_toml)), exist_ok=True)

        status, result, _count = ReqTomlService.export_to_toml(
            venv_path=venv_path,
            target_file_path=target_toml,
            master_data=master_data,
            project_name=project_name,
            pin_exact=True,
            include_venvhub_capsule=True,
            log_callback=log_callback,
        )

        if status == TomlExportStatus.EMPTY:
            venv_name = os.path.basename(os.path.normpath(venv_path))
            capsule = ReqTomlService._build_venvhub_capsule_section(master_data, venv_name)
            try:
                with open(target_toml, "w", encoding="utf-8") as f:
                    f.write(f'[project]\nname = "{project_name}"\ndependencies = []\n' + capsule)
            except OSError as e:
                return False, str(e)
            status = TomlExportStatus.SUCCESS

        if status == TomlExportStatus.SUCCESS:
            return True, target_toml
        return False, str(result)

    @staticmethod
    def _pid_is_running(pid: int) -> bool:
        if pid <= 0:
            return False
        if os.name == "nt":
            import ctypes
            SYNCHRONIZE = 0x00100000
            handle = ctypes.windll.kernel32.OpenProcess(SYNCHRONIZE, False, pid)
            if handle:
                ctypes.windll.kernel32.CloseHandle(handle)
                return True
            return False
        try:
            os.kill(pid, 0)
        except OSError:
            return False
        return True

    @classmethod
    def _apply_lock_path(cls, venv_path: str) -> str:
        return os.path.join(cls.get_snapshot_dir(venv_path), cls.APPLY_LOCK_NAME)

    @classmethod
    def _acquire_apply_lock(cls, venv_path: str) -> tuple[bool, str]:
        snap_dir = cls.get_snapshot_dir(venv_path)
        try:
            os.makedirs(snap_dir, exist_ok=True)
        except OSError as e:
            return False, str(e)

        lock_path = cls._apply_lock_path(venv_path)

        def try_create() -> bool:
            flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY
            try:
                fd = os.open(lock_path, flags)
                try:
                    os.write(fd, str(os.getpid()).encode("utf-8"))
                finally:
                    os.close(fd)
                return True
            except FileExistsError:
                return False

        if try_create():
            return True, lock_path

        stale = False
        try:
            with open(lock_path, "r", encoding="utf-8") as f:
                old_pid = int((f.read() or "0").strip() or "0")
            stale = not cls._pid_is_running(old_pid)
        except (OSError, ValueError):
            stale = True

        if stale:
            try:
                os.remove(lock_path)
            except OSError:
                pass
            if try_create():
                return True, lock_path

        return False, LanguageBridge.translate("snap_err_apply_lock", "Prebieha iná obnova snapshotu (zámok je obsadený).")

    @classmethod
    def _release_apply_lock(cls, venv_path: str) -> None:
        try:
            os.remove(cls._apply_lock_path(venv_path))
        except OSError:
            pass

    @classmethod
    def _remove_file(cls, path: Optional[str]) -> None:
        if not path:
            return
        try:
            if os.path.isfile(path):
                os.remove(path)
        except OSError:
            pass

    @classmethod
    def _promote_rollback_backup(cls, venv_path: str, rollback_toml: str) -> str:
        snap_dir = cls.get_snapshot_dir(venv_path)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        visible = os.path.join(snap_dir, f"snapshot_pre_apply_recovery_{stamp}.toml")
        counter = 1
        while os.path.exists(visible):
            visible = os.path.join(snap_dir, f"snapshot_pre_apply_recovery_{stamp}-{counter}.toml")
            counter += 1
        try:
            os.replace(rollback_toml, visible)
            return visible
        except OSError:
            return rollback_toml

    # ------------------------------------------------------------------
    # PRE-FLIGHT CHECK
    # ------------------------------------------------------------------
    @classmethod
    def validate_snapshot_paths(cls, data: dict, core) -> list[str]:
        errors = []
        venvhub = data.get("tool", {}).get("venvhub", {}) if data else {}
        snap_state = venvhub.get("state", {}) if isinstance(venvhub, dict) else {}
        snap_linker = venvhub.get("linker", {}) if isinstance(venvhub, dict) else {}

        local_root = getattr(core, "local_packages_root", "")
        pip_e_root = getattr(core, "pip_e_packages_root", "")

        # 1. Kontrola Linker modulov
        if snap_linker:
            if not local_root or not os.path.isdir(local_root):
                errors.append(LanguageBridge.translate("snap_err_local_root_missing", "Koreňový priečinok lokálnych balíčkov (local_packages_root) neexistuje: '{0}'").format(local_root))
            else:
                for mod_name in snap_linker.keys():
                    mod_path = os.path.normpath(os.path.join(local_root, mod_name))
                    if not os.path.exists(mod_path):
                        errors.append(LanguageBridge.translate("snap_err_linker_not_found", "Linker modul '{0}': Priečinok na disku NEEXISTUJE:\n    {1}").format(mod_name, mod_path))
                    elif not os.path.isdir(mod_path):
                        errors.append(LanguageBridge.translate("snap_err_linker_not_dir", "Linker modul '{0}': Cesta nie je priečinok:\n    {1}").format(mod_name, mod_path))
                    else:
                        try:
                            if not os.listdir(mod_path):
                                errors.append(LanguageBridge.translate("snap_err_linker_empty", "Linker modul '{0}': Priečinok na disku je PRÁZDNY:\n    {1}").format(mod_name, mod_path))
                        except Exception as e:
                            errors.append(LanguageBridge.translate("snap_err_linker_unreadable", "Linker modul '{0}': Priečinok nie je čitateľný: {1}").format(mod_name, e))

        # 2. Kontrola pip -e balíčkov
        editable_bounds = snap_state.get("editable_packages_bound", {}) if isinstance(snap_state, dict) else {}
        if editable_bounds:
            if not pip_e_root or not os.path.isdir(pip_e_root):
                errors.append(LanguageBridge.translate("snap_err_pip_e_root_missing", "Koreňový priečinok editovateľných balíčkov (pip_e_packages_root) neexistuje: '{0}'").format(pip_e_root))
            else:
                for pkg_name, e_info in editable_bounds.items():
                    raw_path = e_info.get("path", "") if isinstance(e_info, dict) else str(e_info)
                    if not raw_path:
                        errors.append(LanguageBridge.translate("snap_err_editable_no_path", "Editovateľný balíček '{0}' nemá v snapshote definovanú cestu.").format(pkg_name))
                        continue

                    e_path = os.path.normpath(os.path.join(pip_e_root, raw_path)) if not os.path.isabs(raw_path) else os.path.normpath(raw_path)
                    if not os.path.exists(e_path):
                        errors.append(LanguageBridge.translate("snap_err_editable_not_found", "Editovateľný balíček '{0}': Priečinok na disku NEEXISTUJE:\n    {1}").format(pkg_name, e_path))
                    elif not os.path.isdir(e_path):
                        errors.append(LanguageBridge.translate("snap_err_editable_not_dir", "Editovateľný balíček '{0}': Cesta nie je priečinok:\n    {1}").format(pkg_name, e_path))
                    else:
                        try:
                            if not os.listdir(e_path):
                                errors.append(LanguageBridge.translate("snap_err_editable_empty", "Editovateľný balíček '{0}': Priečinok na disku je PRÁZDNY:\n    {1}").format(pkg_name, e_path))
                        except Exception as e:
                            errors.append(LanguageBridge.translate("snap_err_editable_unreadable", "Editovateľný balíček '{0}': Priečinok nie je čitateľný: {1}").format(pkg_name, e))

        return errors

    # ------------------------------------------------------------------
    # Zoznam snapshotov
    # ------------------------------------------------------------------
    @classmethod
    def get_snapshot_dir(cls, venv_path: str) -> str:
        return os.path.join(venv_path, cls.SNAPSHOT_DIR_NAME)

    @classmethod
    def list_snapshots(cls, venv_path: str) -> list[dict[str, Any]]:
        snap_dir = cls.get_snapshot_dir(venv_path)
        if not os.path.isdir(snap_dir):
            return []

        snapshots = []
        try:
            for filename in os.listdir(snap_dir):
                if not filename.lower().endswith(".toml") or filename.startswith("_"):
                    continue
                full_path = os.path.join(snap_dir, filename)
                data = cls._read_toml(full_path) or {}
                snapshots.append({
                    "filename": filename,
                    "path": full_path,
                    "timestamp": os.path.getmtime(full_path),
                    "package_count": len(data.get("project", {}).get("dependencies", [])),
                })
        except Exception:
            pass

        return sorted(snapshots, key=lambda x: x["timestamp"], reverse=True)

    # ------------------------------------------------------------------
    # Vytvorenie snapshotu
    # ------------------------------------------------------------------
    @classmethod
    def create_snapshot(cls, venv_path: str, snapshot_name: str, core, log_callback=None, status_callback=None) -> bool:
        cls._emit(AptState.SNAPSHOT_CREATING, log_callback, status_callback, progress_pct=5)

        try:
            snap_dir = cls.get_snapshot_dir(venv_path)
            os.makedirs(snap_dir, exist_ok=True)

            safe_name = "".join(c for c in snapshot_name if c.isalnum() or c in (" ", "-", "_")).strip().replace(" ", "_")
            if not safe_name:
                safe_name = "backup"
            base_name = f"snapshot_{safe_name}"
            target_toml = os.path.abspath(os.path.join(snap_dir, f"{base_name}.toml"))
            counter = 1
            while os.path.exists(target_toml):
                target_toml = os.path.abspath(os.path.join(snap_dir, f"{base_name}-{counter}.toml"))
                counter += 1

            cls._emit(AptState.SNAPSHOT_COLLECTING, log_callback, status_callback, progress_pct=15)
            cls._emit(AptState.SNAPSHOT_EXPORTING, log_callback, status_callback, progress_pct=60, file=os.path.basename(target_toml))
            ok, result = cls._export_current_capsule(venv_path, target_toml, core, log_callback=log_callback)
            if ok:
                cls._emit(AptState.SNAPSHOT_SUCCESS, log_callback, status_callback, progress_pct=100)
                return True

            cls._emit(AptState.SNAPSHOT_FAILED, log_callback, status_callback, progress_pct=100, err=result)
            return False

        except Exception as e:
            cls._emit(AptState.SNAPSHOT_FAILED, log_callback, status_callback, progress_pct=100, err=str(e))
            return False

    # ------------------------------------------------------------------
    # Diff: živý APT strom (PackageTree) vs. snapshot TOML kapsula
    # ------------------------------------------------------------------
    @classmethod
    def compute_diff(cls, venv_path: str, snapshot_toml_path: str, core) -> dict[str, Any]:
        data = cls._read_toml(snapshot_toml_path)
        if data is None:
            return {"error": LanguageBridge.translate("snap_err_cannot_read_toml", "Nemožno načítať TOML snapshot.")}

        snap_deps, snap_locked, snap_state, snap_linker = cls._parse_snapshot(data)
        missing_paths = cls.validate_snapshot_paths(data, core)

        master = PackageTreeService.build_tree_master(venv_path, core)
        if "error" in master:
            return {"error": master["error"], "missing_paths": missing_paths}

        flat_index = master.get("flat_index", {})
        current_state = master.get("state_data", {})
        system_now = set(current_state.get("system_packages") or [])
        system_snap = set(snap_state.get("system_packages") or [])

        raw_editable = snap_state.get("editable_packages_bound", {}) if isinstance(snap_state, dict) else {}
        editable_map = {AptLogic._normalize(k): v for k, v in raw_editable.items()}
        linker_map = {AptLogic._normalize(k): v for k, v in snap_linker.items()}
        venvhub_managed_names = set(editable_map.keys()) | set(linker_map.keys())

        # Načítanie package_origins zo snapshotu
        snap_origins = {AptLogic._normalize(k): str(v).strip() for k, v in snap_state.get("package_origins", {}).items() if k and v}

        to_install_standard: list[str] = []
        to_install_editable: list[tuple[str, str]] = []
        unchanged: list[str] = []
        missing: list[str] = []
        version_changes: list[dict] = []
        snap_dep_names = set()

        pip_e_root = getattr(core, "pip_e_packages_root", "")

        for norm_name, e_info in editable_map.items():
            snap_dep_names.add(norm_name)
            raw_path = e_info.get("path", "") if isinstance(e_info, dict) else str(e_info)
            e_target = os.path.normpath(os.path.join(pip_e_root, raw_path)) if not os.path.isabs(raw_path) else os.path.normpath(raw_path)

            curr_info = flat_index.get(norm_name, {})
            curr_loc = curr_info.get("editable_path", "") or curr_info.get("location", "")

            path_changed = bool(curr_loc and (os.path.normcase(os.path.normpath(curr_loc)) != os.path.normcase(e_target)))
            path_dead = not os.path.exists(e_target)

            if norm_name not in flat_index or path_dead or path_changed:
                to_install_editable.append((norm_name, e_target))
                if norm_name in flat_index and path_changed:
                    version_changes.append({
                        "name": norm_name,
                        "from": curr_loc or curr_info.get("version", "?"),
                        "to": e_target,
                        "spec": f"{norm_name} ({curr_loc} -> {e_target})"
                    })
                else:
                    missing.append(norm_name)
            else:
                unchanged.append(norm_name)

        for dep in snap_deps:
            name = cls._norm_name(dep)
            if not name or name in venvhub_managed_names:
                continue
            snap_dep_names.add(name)

            # AK má balíček direct URL (buď priamo v 'dep' s '@', alebo v package_origins):
            if " @ " in dep:
                clean_spec = dep
            elif name in snap_origins:
                clean_spec = f"{name} @ {snap_origins[name]}"
            else:
                target_ver = snap_locked.get(name)
                if not target_ver:
                    m = re.search(r"==\s*([^\s;,]+)", dep)
                    if m:
                        target_ver = m.group(1).strip()
                clean_spec = f"{name}=={target_ver}" if target_ver else name

            if name not in flat_index:
                to_install_standard.append(clean_spec)
                missing.append(clean_spec)
            else:
                curr_ver = flat_index[name].get("version")
                target_ver = snap_locked.get(name)
                if target_ver and curr_ver != target_ver:
                    to_install_standard.append(clean_spec)
                    version_changes.append({
                        "name": name,
                        "from": curr_ver or "?",
                        "to": target_ver,
                        "spec": clean_spec,
                    })
                else:
                    unchanged.append(name)

        for name, ver in snap_locked.items():
            if name in snap_dep_names or name in venvhub_managed_names:
                continue
            
            if name in snap_origins:
                clean_spec = f"{name} @ {snap_origins[name]}"
            else:
                clean_spec = f"{name}=={ver}"

            if name not in flat_index:
                to_install_standard.append(clean_spec)
                missing.append(clean_spec)
            elif flat_index[name].get("version") != ver:
                to_install_standard.append(clean_spec)
                version_changes.append({
                    "name": name,
                    "from": flat_index[name].get("version", "?"),
                    "to": ver,
                    "spec": clean_spec
                })
            else:
                unchanged.append(name)

        snap_all_names = set(snap_locked) | snap_dep_names | venvhub_managed_names
        to_remove = [
            name for name, info in flat_index.items()
            if not info.get("is_system") and name not in system_now and name not in snap_all_names
        ]

        snap_full_state = cls._state_from_capsule(snap_state, snap_linker, current_state) if snap_state else {}
        state_changes = [
            key for key, val in snap_full_state.items()
            if key != "system_packages" and cls._canon(val) != cls._canon(current_state.get(key, {} if isinstance(val, dict) else []))
        ]

        return {
            "to_install": sorted(list(set(to_install_standard))),
            "to_install_editable": to_install_editable,
            "missing": sorted(list(set(missing))),
            "version_changes": sorted(version_changes, key=lambda c: c["name"]),
            "to_remove": sorted(list(set(to_remove))),
            "unchanged": sorted(set(unchanged)),
            "state_changes": sorted(state_changes),
            "system_names": sorted(system_now | system_snap),
            "has_capsule": bool(snap_state),
            "snap_state": snap_state,
            "snap_linker": snap_linker,
            "missing_paths": missing_paths,
            "graph": master.get("graph", {}),
            "raw_toml_data": data,
        }

    # ------------------------------------------------------------------
    # Obnova zo snapshotu
    # ------------------------------------------------------------------
    @classmethod
    def apply_snapshot(
        cls,
        venv_path: str,
        snapshot_toml_path: str,
        core,
        log_callback=None,
        status_callback=None,
        _is_rollback: bool = False,
    ) -> bool:
        log = log_callback or (lambda _m: None)
        rollback_toml = None
        mutated = False
        lock_held = False

        def emit_fail(err: str) -> bool:
            if _is_rollback:
                return False
            cls._emit(AptState.SNAPSHOT_FAILED, log_callback, status_callback, progress_pct=100, err=err)
            return False

        def run_safety_rollback(err: str) -> bool:
            cls._emit(
                AptState.SNAPSHOT_ROLLBACK, log_callback, status_callback, progress_pct=90,
                err=err, file=os.path.basename(rollback_toml or ""),
            )
            rb_ok = cls.apply_snapshot(
                venv_path, rollback_toml, core, log_callback, status_callback, _is_rollback=True,
            )
            if rb_ok:
                cls._remove_file(rollback_toml)
                cls._emit(AptState.SNAPSHOT_ROLLBACK_SUCCESS, log_callback, status_callback, progress_pct=100, err=err)
            else:
                kept = cls._promote_rollback_backup(venv_path, rollback_toml) if rollback_toml else ""
                cls._emit(
                    AptState.SNAPSHOT_ROLLBACK_FAILED, log_callback, status_callback, progress_pct=100,
                    err=err, file=os.path.basename(kept) if kept else "",
                )
            return False

        def fail(err: str) -> bool:
            if mutated and rollback_toml and not _is_rollback:
                return run_safety_rollback(err)
            return emit_fail(err)

        try:
            cls._emit(AptState.SNAPSHOT_ANALYZING, log_callback, status_callback, progress_pct=10)

            diff = cls.compute_diff(venv_path, snapshot_toml_path, core)
            if "error" in diff:
                return fail(diff["error"])

            cls._emit(AptState.SNAPSHOT_VALIDATING, log_callback, status_callback, progress_pct=15)
            missing_paths = diff.get("missing_paths", [])
            if missing_paths:
                err_paths = "\n".join(f"  • {e}" for e in missing_paths)
                err_report = LanguageBridge.translate("snap_err_preflight_failed", "Overenie ciest zlyhalo (Pre-flight Check). Priečinok bol premenovaný alebo zmazaný:\n{0}").format(err_paths)
                return emit_fail(err_report)

            to_install = diff["to_install"]
            to_install_editable = diff.get("to_install_editable", [])
            to_remove = diff["to_remove"]
            snap_state, snap_linker = diff["snap_state"], diff["snap_linker"]
            state_changes = diff["state_changes"]

            cls._emit(
                AptState.SNAPSHOT_DIFF_RESULT, log_callback, status_callback, progress_pct=25,
                install=len(diff["missing"]), version=len(diff["version_changes"]), remove=len(to_remove),
                changes=len(state_changes), same=len(diff["unchanged"]),
            )

            if not to_install and not to_install_editable and not to_remove and not state_changes:
                if not _is_rollback:
                    cls._emit(AptState.SNAPSHOT_NOTHING, log_callback, status_callback, progress_pct=100)
                return True

            if not _is_rollback:
                ok_lock, lock_msg = cls._acquire_apply_lock(venv_path)
                if not ok_lock:
                    return emit_fail(lock_msg)
                lock_held = True

                rollback_toml = os.path.join(cls.get_snapshot_dir(venv_path), cls.ROLLBACK_TOML_NAME)
                cls._emit(
                    AptState.SNAPSHOT_ROLLBACK_SAVING, log_callback, status_callback, progress_pct=28,
                    file=os.path.basename(rollback_toml),
                )
                ok_bak, bak_result = cls._export_current_capsule(venv_path, rollback_toml, core, log_callback=log)
                if not ok_bak:
                    return emit_fail(LanguageBridge.translate("snap_err_backup_toml_failed", "Nepodarilo sa uložiť záložný TOML pred obnovou: {0}").format(bak_result))

            cls._emit(AptState.SNAPSHOT_APPLYING, log_callback, status_callback, progress_pct=30)
            mutated = True

            if snap_state:
                try:
                    cls._emit(AptState.SNAPSHOT_UPDATING, log_callback, status_callback, progress_pct=35)
                    if not cls._restore_state(venv_path, snap_state, snap_linker):
                        return fail(LanguageBridge.translate("snap_err_write_apt_state", "Zápis venvhub_apt_state.json zlyhal."))
                except RuntimeError as e:
                    return fail(str(e))
            else:
                cls._emit(AptState.SNAPSHOT_NO_CAPSULE, log_callback, status_callback, progress_pct=35)

            blocked: list[str] = []
            if to_remove:
                cls._emit(AptState.SNAPSHOT_REMOVING, log_callback, status_callback, progress_pct=45,
                          count=len(to_remove), pkgs=", ".join(to_remove))
                for pkg in cls._order_for_removal(to_remove, diff["graph"]):
                    if pkg not in AptLogic._collect_installed_versions(venv_path):
                        continue
                    
                    res = CoreBridge.uninstall_packages(
                        core, venv_path, [pkg], log, status_callback,
                        operation_state=AptState.SNAPSHOT_REMOVING
                    )
                    
                    if res == PackageOperationStatus.BLOCKED:
                        blocked.append(pkg)
                        cls._emit(AptState.SNAPSHOT_BLOCKED, log_callback, status_callback, pkg=pkg)
                    elif res == PackageOperationStatus.ERROR:
                        return fail(LanguageBridge.translate("snap_err_uninstall_failed", "Odinštalácia zlyhala: {0}").format(pkg))

            if to_install:
                sys_names = set(diff.get("system_names", []))
                sys_specs = [d for d in to_install if cls._norm_name(d) in sys_names]
                regular_specs = [d for d in to_install if d not in sys_specs]

                for batch, pct in ((regular_specs, 60), (sys_specs, 70)):
                    if not batch:
                        continue
                    cls._emit(AptState.SNAPSHOT_INSTALLING, log_callback, status_callback, progress_pct=pct,
                              count=len(batch), pkgs=", ".join(batch))
                    res = CoreBridge.install_packages(core, venv_path, batch, log, status_callback)
                    if res == PackageOperationStatus.ERROR:
                        return fail(LanguageBridge.translate("snap_err_install_failed", "Inštalácia zlyhala: {0}").format(", ".join(batch)))

            if to_install_editable:
                for pkg_name, e_path in to_install_editable:
                    cls._emit(AptState.SNAPSHOT_EDITABLE_INSTALLING, log_callback, status_callback, progress_pct=78, pkg=pkg_name)
                    res = CoreBridge.install_editable_package(core, venv_path, e_path, log, status_callback)
                    if res == EditableOperationStatus.ERROR:
                        return fail(LanguageBridge.translate("snap_err_editable_install_failed", "Inštalácia editovateľného balíčka zlyhala: {0}").format(pkg_name))

            # Synchronizácia Linker modulov
            if snap_state is not None:
                cls._emit(AptState.SNAPSHOT_LINKER_SYNC, log_callback, status_callback, progress_pct=85)
                local_root = getattr(core, "local_packages_root", "")
                selected_linker_items = []

                if snap_linker:
                    for mod_name in snap_linker.keys():
                        mod_path = os.path.normpath(os.path.join(local_root, mod_name))
                        selected_linker_items.append({
                            "name": mod_name,
                            "path": mod_path
                        })

                linker_result = CoreBridge.apply_local_links(core, venv_path, selected_linker_items, log, status_callback)
                
                if isinstance(linker_result, tuple):
                    l_stat = linker_result[0]
                    l_err = linker_result[1] if len(linker_result) > 1 else ""
                else:
                    l_stat = linker_result
                    l_err = LanguageBridge.translate(
                        "snap_err_linker_unknown_status", 
                        "Neznáma chyba (Linker status len ako Enum)"
                    )

                if l_stat in (LinkerOperationStatus.ERROR, LinkerOperationStatus.DEPENDENCY_ERROR, LinkerOperationStatus.MISSING_LOCAL_DEP):
                    return fail(LanguageBridge.translate("snap_err_linker_sync_failed", "Synchronizácia Linker modulov zlyhala: {0}").format(l_err))

            if snap_state:
                try:
                    cls._emit(AptState.SNAPSHOT_UPDATING, log_callback, status_callback, progress_pct=95)
                    if not cls._restore_state(venv_path, snap_state, snap_linker):
                        return fail(LanguageBridge.translate("snap_err_write_apt_state", "Zápis venvhub_apt_state.json zlyhal."))
                except RuntimeError as e:
                    return fail(str(e))

            if blocked:
                return fail(LanguageBridge.translate("snap_err_apt_blocked", "Blokované APT ochranou: {0}").format(", ".join(blocked)))

            if not _is_rollback:
                cls._remove_file(rollback_toml)
                cls._emit(AptState.SNAPSHOT_SUCCESS, log_callback, status_callback, progress_pct=100)
            return True

        except Exception as e:
            return fail(str(e))
        finally:
            if lock_held:
                cls._release_apply_lock(venv_path)