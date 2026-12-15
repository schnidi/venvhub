# -*- coding: utf-8 -*-
#----------------------------------------------------
# Súbor: core/logic/sluzby/venv/pack_inst_unis.py
# Štíhly orchestrátor pre manuálnu inštaláciu a odinštaláciu balíčkov.
#----------------------------------------------------

import os
import subprocess
from typing import Callable, Optional

from core._path import Paths
from core.core_states import PackageOperationStatus
from core.logic.sluzby.language_bridge import LanguageBridge
from core.logic.sluzby.apt_logic import AptLogic
from core.logic.sluzby.requirements_parser import RequirementsParser
from core.logic.sluzby.venv.pack_operation_state import AptState, AptStatusEvent
from core.logic.commands.command_factory import PackageManagerFactory
from core.logic.birth_certificate import BirthCertificateGenerator


class PackageOperationsService:
    """
    Štíhly worker/orchestrátor pre manuálnu inštaláciu a odinštalovanie balíčkov vo venv.
    Všetky APT pravidlá deleguje na AptLogic, parsovanie na RequirementsParser a stavy berie z pack_operation_state.
    """

    @classmethod
    def _create_rich_status_handler(cls, log_callback: Callable[[str], None]) -> Callable[[AptStatusEvent], None]:
        """Formátuje štruktúrované udalosti do vizuálneho stromu."""
        def _handler(event: AptStatusEvent):
            # 1. ANALÝZA BALÍČKA
            if event.state == AptState.ANALYZING:
                pkg = event.get("target_package", "?")
                raw_spec = event.get("raw_spec", pkg)
                inst_ver = event.get("installed_version")
                is_inst = event.get("is_installed", False)
                req_extras = event.get("requested_extras", [])

                t_title = LanguageBridge.translate("pack_tree_analyzing_title", "🔬 [DETAIL ANALÝZY POŽIADAVKY]")
                t_pkg = LanguageBridge.translate("pack_tree_target_pkg", "Cieľový balíček: {0}").format(pkg)
                t_spec = LanguageBridge.translate("pack_tree_raw_spec", "Vstupná požiadavka: {0}").format(raw_spec)

                if is_inst:
                    t_disk = LanguageBridge.translate("pack_tree_disk_present", "Stav na disku: Nainštalovaný (verzia {0})").format(inst_ver)
                else:
                    t_disk = LanguageBridge.translate("pack_tree_disk_missing", "Stav na disku: Nenájdený (vyžaduje sa inštalácia)")

                ext_str = ", ".join(req_extras) if req_extras else LanguageBridge.translate("pack_tree_no_extras", "žiadne")
                t_ext = LanguageBridge.translate("pack_tree_extras_requested", "Požadované extras: [{0}]").format(ext_str)

                log_callback(f"   ┌─ {t_title}")
                log_callback(f"   ├─ {t_pkg}")
                log_callback(f"   ├─ {t_spec}")
                log_callback(f"   ├─ {t_disk}")
                log_callback(f"   └─ {t_ext}")

            # 2. DETAIL O PRESKOČENÍ (1:1 zhoda)
            elif event.state == AptState.COMPLETED_SKIPPED:
                pkg = event.get("target_package", "?")
                ver = event.get("installed_version", "?")
                spec = event.get("requested_spec", "")

                t_title = LanguageBridge.translate("pack_tree_disk_status", "🎯 [STAV BALÍČKA NA DISKU]")
                t_pkg = LanguageBridge.translate("pack_tree_package", "Balíček: {0}").format(pkg)
                t_ver = LanguageBridge.translate("pack_tree_installed_ver", "Nainštalovaná verzia: {0}").format(ver)
                t_req = LanguageBridge.translate("pack_tree_requirement", "Požiadavka: {0}").format(spec)
                t_res = LanguageBridge.translate("pack_tree_result_satisfied", "Výsledok: 1:1 zhoda – inštalácia nie je potrebná")

                log_callback(f"   ┌─ {t_title}")
                log_callback(f"   ├─ {t_pkg}")
                log_callback(f"   ├─ {t_ver}")
                log_callback(f"   ├─ {t_req}")
                log_callback(f"   └─ {t_res}")

            # 3. BEZPEČNOSTNÁ KONTROLA PRED ODINŠTALÁCIOU
            elif event.state == AptState.VERIFYING_SAFETY:
                pkg = event.get("target_package", "?")
                t_title = LanguageBridge.translate("pack_tree_safety_check_title", "🛡️ [BEZPEČNOSTNÁ KONTROLA]")
                t_pkg = LanguageBridge.translate("pack_tree_target_pkg", "Testovaný balíček: {0}").format(pkg)
                t_info = LanguageBridge.translate("pack_tree_safety_info", "Overujem systémový stav, závislosti venvu, requirements.txt a Linker...")

                log_callback(f"   ┌─ {t_title}")
                log_callback(f"   ├─ {t_pkg}")
                log_callback(f"   └─ {t_info}")

            # 4. BEZPEČNOSTNÁ STOPKA
            elif event.state == AptState.FAILED and event.get("can_uninstall") is False:
                pkg = event.get("target_package", "?")
                reasons = event.get("block_reasons_list", []) or [event.data]

                t_title = LanguageBridge.translate("pack_tree_safety_guard", "🛑 [DETAIL BEZPEČNOSTNEJ OCHRANY]")
                t_pkg = LanguageBridge.translate("pack_tree_target_pkg", "Cieľový balíček: {0}").format(pkg)
                items_to_log = [t_pkg]

                for idx, r in enumerate(reasons, 1):
                    r_code = r.get("block_reason", event.get("block_reason", "UNKNOWN"))
                    t_reason = LanguageBridge.translate("pack_tree_block_reason", "Dôvod zablokovania: {0}").format(r_code)

                    if "broken_dependents" in r:
                        detail = LanguageBridge.translate("pack_tree_broken_deps", "Balíček vyžadujú tieto komponenty: {0}").format(", ".join(r.get("broken_dependents", [])))
                    elif "required_by_linker_modules" in r:
                        detail = LanguageBridge.translate("pack_tree_linker_required", "Vyžadované Linker modulmi: {0}").format(", ".join(r.get("required_by_linker_modules", [])))
                    elif "required_by_editable" in r:
                        detail = LanguageBridge.translate("pack_tree_editable_required", "Vyžadované editovateľným projektom (pip -e): {0}").format(", ".join(r.get("required_by_editable", [])))
                    elif r_code == "EXPLICIT_EXTRA_BOUND":
                        detail = LanguageBridge.translate("pack_tree_explicit_bound_parent", "Balíček je naviazaný cez extra na manuálny balíček: {0}").format(r.get("bound_parent"))
                    elif "bound_parent" in r:
                        detail = LanguageBridge.translate("pack_tree_extra_bound_parent", "Balíček je naviazaný cez extra na požiadavku: {0}").format(r.get("bound_parent"))
                    elif "defined_in_file" in r:
                        detail = LanguageBridge.translate("pack_tree_locked_in_reqs", "Natvrdo zapísaný v: {0}").format(r.get("defined_in_file"))
                    elif r_code == "SYSTEM_PACKAGE":
                        detail = LanguageBridge.translate("pack_tree_system_pkg_protected", "Systémový balíček prostredia (súčasť základu venvu).")
                    else:
                        detail = LanguageBridge.translate("pack_tree_core_protected", "Chránené jadrom systému.")

                    if len(reasons) > 1:
                        items_to_log.append(f"[{idx}] {t_reason}")
                        items_to_log.append(f"    └─ {detail}")
                    else:
                        items_to_log.append(t_reason)
                        items_to_log.append(detail)

                log_callback(f"   ┌─ {t_title}")
                for item in items_to_log[:-1]:
                    log_callback(f"   ├─ {item}")
                log_callback(f"   └─ {items_to_log[-1]}")

            # 5. FRONTA INŠTALÁCIE
            elif event.state == AptState.INSTALLING:
                pkgs_queue = event.get("packages_queue", [])
                mgr = event.get("package_manager", "pip").upper()
                if len(pkgs_queue) > 1:
                    t_queue = LanguageBridge.translate("pack_tree_install_queue", "📋 [{0}] Fronta balíčkov na inštaláciu ({1}):").format(mgr, len(pkgs_queue))
                    log_callback(f"   ┌─ {t_queue}")
                    for p in pkgs_queue:
                        log_callback(f"   │  • {p}")
                    log_callback("   └───────────────────────────────")

            # 6. EXTRAS VÄZBY
            elif event.state == AptState.EXTRAS_SYNCING:
                parent = event.get("parent", "?")
                req_extras = event.get("requested_extras", [])
                children = event.get("resolved_children", [])
                ctx = event.get("context", "general")

                t_title = LanguageBridge.translate("pack_tree_extras_detected", "🧬 [EXTRAS DETEKCIA ({0})]").format(ctx)
                t_parent = LanguageBridge.translate("pack_tree_parent_pkg", "Rodičovský balíček: {0}").format(parent)
                t_req_ext = LanguageBridge.translate("pack_tree_extras_requested", "Požadované prívlastky: [{0}]").format(", ".join(req_extras))
                kids_str = ", ".join(children) if children else LanguageBridge.translate("pack_tree_no_extra_children", "žiadne ďalšie")
                t_children = LanguageBridge.translate("pack_tree_children_bound", "Naviazané závislosti na disku: {0}").format(kids_str)

                log_callback(f"   ┌─ {t_title}")
                log_callback(f"   ├─ {t_parent}")
                log_callback(f"   ├─ {t_req_ext}")
                log_callback(f"   └─ {t_children}")

            # 7. ZÁPIS STAVU DO JSON-U
            elif event.state == AptState.STATE_UPDATING:
                t_title = LanguageBridge.translate("pack_tree_state_update", "💾 [EVIDENCIA APT STAVU]")
                t_file = LanguageBridge.translate("pack_tree_state_file", "Cieľ: site-packages/venvhub_apt_state.json")
                t_act = LanguageBridge.translate("pack_tree_state_action", "Akcia: Synchronizácia kľúčov 'explicit', 'package_origins' a extras")

                log_callback(f"   ┌─ {t_title}")
                log_callback(f"   ├─ {t_file}")
                log_callback(f"   └─ {t_act}")

            # 8. GRAF ZÁVISLOSTÍ
            elif event.state == AptState.GRAPH_BUILDING:
                t_title = LanguageBridge.translate("pack_tree_graph_title", "📊 [STAVBA GRAFU ZÁVISLOSTÍ]")
                t_info = LanguageBridge.translate("pack_tree_graph_info", "Analyzujem vzájomné prepojenia nainštalovaných balíčkov...")

                log_callback(f"   ┌─ {t_title}")
                log_callback(f"   └─ {t_info}")

            # 9. DETAIL SIRÔT (Autoremove)
            elif event.state == AptState.REMOVING_ORPHANS:
                orphans = event.get("orphans", [])
                mgr = event.get("manager", "PIP")

                t_title = LanguageBridge.translate("pack_tree_autoremove_detail", "🧹 [DETAIL AUTOREMOVE ({0})]").format(mgr)
                t_count = LanguageBridge.translate("pack_tree_orphans_count", "Počet nájdených sirôt na zmazanie: {0}").format(len(orphans))
                t_list = LanguageBridge.translate("pack_tree_orphans_list", "Zoznam: {0}").format(", ".join(orphans))

                log_callback(f"   ┌─ {t_title}")
                log_callback(f"   ├─ {t_count}")
                log_callback(f"   └─ {t_list}")

        return _handler

    @classmethod
    def _make_unified_status(
        cls,
        log_callback: Callable[[str], None],
        status_callback: Optional[Callable[[AptStatusEvent], None]]
    ) -> Callable[[AptStatusEvent], None]:
        rich_handler = cls._create_rich_status_handler(log_callback)

        def _unified_status(ev: AptStatusEvent):
            rich_handler(ev)
            if status_callback:
                try:
                    status_callback(ev)
                except Exception:
                    pass

        return _unified_status

    @classmethod
    def _emit_state(
        cls,
        state: AptState,
        unified_status: Callable[[AptStatusEvent], None],
        log_callback: Optional[Callable[[str], None]] = None,
        progress_pct: Optional[int] = None,
        data: Optional[dict] = None,
        **msg_kwargs
    ) -> AptStatusEvent:
        msg = state.format_message(**msg_kwargs)
        ctx_data = dict(data) if data else {}
        for k, v in msg_kwargs.items():
            ctx_data.setdefault(k, v)

        event = AptStatusEvent(
            state=state,
            message=msg,
            progress_pct=progress_pct,
            data=ctx_data
        )
        unified_status(event)
        if log_callback and msg:
            log_callback(msg)
        return event

    @classmethod
    def _run_subprocess(cls, cmd: list[str], log_callback: Callable[[str], None]) -> int:
        CREATE_NO_WINDOW = 0x08000000 if os.name == 'nt' else 0
        env = os.environ.copy()
        env["PYTHONUNBUFFERED"] = "1"
        env["PYTHONIOENCODING"] = "utf-8"
        env["PYTHONUTF8"] = "1"


        process = subprocess.Popen(
            cmd,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
            creationflags=CREATE_NO_WINDOW
        )
        for line in process.stdout:
            clean_l = line.strip()
            if clean_l:
                log_callback(f"  {clean_l}")
        return process.wait()

    @classmethod
    def _check_integrity(
        cls,
        dispatcher,
        manager_type: str,
        unified_status: Callable[[AptStatusEvent], None],
        log_callback: Callable[[str], None]
    ) -> Optional[str]:
        cls._emit_state(
            AptState.CHECKING_INTEGRITY,
            unified_status,
            log_callback=log_callback,
            progress_pct=85,
            mgr=manager_type.upper(),
            data={"package_manager": manager_type}
        )
        CREATE_NO_WINDOW = 0x08000000 if os.name == 'nt' else 0
        env = os.environ.copy()
        env["PYTHONIOENCODING"] = "utf-8"
        env["PYTHONUTF8"] = "1"

        check_proc = subprocess.run(
            dispatcher.get("check"),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
            creationflags=CREATE_NO_WINDOW
        )
        if check_proc.returncode != 0:
            return (check_proc.stdout + "\n" + check_proc.stderr).strip()
        return None

    @classmethod
    def _warn_requirements_override(
        cls,
        core,
        venv_path: str,
        items_to_check: list[tuple[str, str, list[str]]],
        log_callback: Callable[[str], None]
    ):
        try:
            project_path = Paths.get_project_path(core.projects_root, core.active_project)
            req_file = Paths.get_requirements_txt_path(project_path)
            if not os.path.exists(req_file):
                return

            pip_e_root = getattr(core, 'pip_e_packages_root', '') or ''
            target_env = AptLogic._get_target_env(venv_path)
            req_map = RequirementsParser.parse_requirements(req_file, pip_e_root=pip_e_root, keep_markers=True)

            for norm_name, raw_spec, _ in items_to_check:
                if norm_name not in req_map:
                    continue

                valid_specs = [
                    sp for sp in req_map[norm_name]
                    if RequirementsParser.is_marker_valid(sp, target_env=target_env)
                ]
                if not valid_specs:
                    continue

                is_explicit_spec = (
                    RequirementsParser.has_version_specifier(raw_spec)
                    or RequirementsParser.is_version_locked(raw_spec, target_env=target_env)
                )
                if is_explicit_spec and not any(RequirementsParser.is_same_spec(raw_spec, sp) for sp in valid_specs):
                    w_title = LanguageBridge.translate("pack_warn_override_title", "⚠️  [UPOZORNENIE: OVERRIDE]")
                    w_req = LanguageBridge.translate("pack_warn_override_req", "Balíček '{0}' má v requirements.txt verziu: '{1}'").format(norm_name, ", ".join(valid_specs))
                    w_man = LanguageBridge.translate("pack_warn_override_manual", "Manuálne inštalujete odlišnú verziu: '{0}'").format(raw_spec)
                    w_temp = LanguageBridge.translate("pack_warn_override_temp", "Táto zmena je dočasná a pri synchronizácii requirements.txt sa vráti späť.")

                    log_callback(w_title)
                    log_callback(f"   ├─ {w_req}")
                    log_callback(f"   ├─ {w_man}")
                    log_callback(f"   └─ {w_temp}")
        except Exception:
            pass

    @classmethod
    def install_packages(
        cls, 
        core, 
        venv_path: str, 
        packages: list[str], 
        log_callback: Callable[[str], None],
        status_callback: Optional[Callable[[AptStatusEvent], None]] = None
    ) -> PackageOperationStatus:
        unified_status = cls._make_unified_status(log_callback, status_callback)

        log_callback("\n" + "=" * 55)
        log_callback(LanguageBridge.translate("pack_start_install", "📦 [PackService] ŠTART INŠTALÁCIE: {0}").format(", ".join(packages)))

        with AptLogic._get_venv_lock(venv_path):
            # 0. KONTROLA INTEGRITY STAVU
            try:
                AptLogic._load_state_data(venv_path)
            except RuntimeError as e:
                cls._emit_state(
                    AptState.CORRUPT_STATE,
                    unified_status,
                    log_callback=log_callback,
                    progress_pct=100,
                    venv=os.path.basename(os.path.normpath(venv_path)),
                    data={"reason": "corrupt_state", "error": str(e)}
                )
                return PackageOperationStatus.ERROR

            # 1. PRÍPRAVA BALÍČKOV A EXTRAS
            items_to_check = []
            for pkg in packages:
                clean_name = AptLogic._extract_package_name(pkg)
                if not clean_name:
                    continue
                norm_name = AptLogic._normalize(clean_name)
                extras = RequirementsParser.extract_extras(pkg)
                items_to_check.append((norm_name, pkg, extras))

            if not items_to_check:
                return PackageOperationStatus.SKIPPED

            # 2. APT STAV 1:1 DIFF KONTROLA
            can_skip, _ = AptLogic.check_install_necessity(
                venv_path, core, items_to_check, log_callback=log_callback, status_callback=unified_status
            )
            if can_skip:
                log_callback(LanguageBridge.translate("pack_apt_skipped", "✅ [APT: STAV 1] Všetky požiadavky sú už splnené. Inštalácia sa preskakuje."))
                return PackageOperationStatus.SKIPPED

            # 3. UPOZORNENIE OVERRIDE PROTI REQUIREMENTS.TXT
            cls._warn_requirements_override(core, venv_path, items_to_check, log_callback)

            # 4. FYZICKÁ INŠTALÁCIA
            manager_type = getattr(core, "package_manager", "pip")
            dispatcher = PackageManagerFactory.get_dispatcher(manager_type, venv_path)
            cls._emit_state(
                AptState.INSTALLING,
                unified_status,
                log_callback=log_callback,
                progress_pct=30,
                count=len(packages),
                pkgs=", ".join(packages),
                data={"packages_queue": packages, "package_manager": manager_type}
            )

            try:
                rc = cls._run_subprocess(dispatcher.get("install_multiple_exact", packages=packages), log_callback)
                if rc != 0:
                    err_code = LanguageBridge.translate("pack_apt_err_code", "❌ [APT: CHYBA] Inštalátor zlyhal (kód {0}). Stav JSON ostáva nezmenený.").format(rc)
                    cls._emit_state(AptState.FAILED, unified_status, log_callback=log_callback, progress_pct=100, err=err_code, data={"exit_code": rc})
                    return PackageOperationStatus.ERROR
            except Exception as e:
                err_crash = LanguageBridge.translate("pack_apt_err_crash", "❌ [APT: KRITICKÁ CHYBA] Subproces havaroval: {0}").format(str(e))
                cls._emit_state(AptState.FAILED, unified_status, log_callback=log_callback, progress_pct=100, err=err_crash, data={"exception": str(e)})
                return PackageOperationStatus.ERROR

            # 5. RESOLVE A BIND EXTRAS
            for norm_name, _, extras in items_to_check:
                if extras:
                    AptLogic.resolve_and_bind_extras(
                        venv_path=venv_path,
                        parent_pkg=norm_name,
                        requested_extras=extras,
                        context="explicit",
                        status_callback=unified_status
                    )

            # 6. ZÁPIS DO APT STAVU (explicit + package_origins)
            cls._emit_state(AptState.STATE_UPDATING, unified_status, log_callback=log_callback, progress_pct=75)
            for norm_name, raw_spec, _ in items_to_check:
                is_version_change = RequirementsParser.has_version_specifier(raw_spec)
                if is_version_change and AptLogic.is_subpackage_or_managed(venv_path, core, norm_name):
                    log_callback(LanguageBridge.translate(
                        "pack_apt_subpkg_updated",
                        "ℹ️ [APT: GUARD] Verzia podbalíčka '{0}' upravená. Zostáva ako automatická závislosť (nie explicit)."
                    ).format(norm_name))
                else:
                    AptLogic.mark_as_explicit(venv_path, norm_name)
                    log_callback(LanguageBridge.translate(
                        "pack_apt_explicit_registered",
                        "✅ [APT] Balíček '{0}' zaregistrovaný ako manuálny (explicit)."
                    ).format(norm_name))

            # 7. INTEGRITA + RODNÝ LIST
            conflicts = cls._check_integrity(dispatcher, manager_type, unified_status, log_callback)
            BirthCertificateGenerator.update_venv_certificate(venv_path)

            if conflicts:
                cls._emit_state(
                    AptState.COMPLETED_WARNING,
                    unified_status,
                    log_callback=log_callback,
                    progress_pct=100,
                    mgr=manager_type.upper(),
                    output=conflicts,
                    data={"package_manager": manager_type, "conflicts": conflicts}
                )
                return PackageOperationStatus.SUCCESS_WITH_CONFLICTS

            cls._emit_state(AptState.COMPLETED_SUCCESS, unified_status, log_callback=log_callback, progress_pct=100, data={"package_manager": manager_type})
            return PackageOperationStatus.SUCCESS

    @classmethod
    def uninstall_packages(
        cls, 
        core, 
        venv_path: str, 
        packages: list[str], 
        log_callback: Callable[[str], None],
        status_callback: Optional[Callable[[AptStatusEvent], None]] = None,
        operation_state: AptState = AptState.IDLE
    ) -> PackageOperationStatus:
        unified_status = cls._make_unified_status(log_callback, status_callback)

        log_callback("\n" + "=" * 55)
        log_callback(LanguageBridge.translate("pack_start_uninstall", "🗑️ [PackService] ŠTART ODINŠTALÁCIE: {0}").format(", ".join(packages)))

        with AptLogic._get_venv_lock(venv_path):
            # 0. KONTROLA INTEGRITY STAVU
            try:
                AptLogic._load_state_data(venv_path)
            except RuntimeError as e:
                cls._emit_state(
                    AptState.CORRUPT_STATE,
                    unified_status,
                    log_callback=log_callback,
                    progress_pct=100,
                    venv=os.path.basename(os.path.normpath(venv_path)),
                    data={"reason": "corrupt_state", "error": str(e)}
                )
                return PackageOperationStatus.ERROR

            clean_names = list(dict.fromkeys(
                AptLogic._normalize(c)
                for pkg in packages
                if (c := AptLogic._extract_package_name(pkg))
            ))
            if not clean_names:
                return PackageOperationStatus.SKIPPED

            manager_type = getattr(core, "package_manager", "pip")
            released_reqs = []

            # 1. KONTROLA BEZPEČNOSTI PRED ZMAZANÍM
            if operation_state != AptState.SNAPSHOT_REMOVING:
                for norm_name in clean_names:
                    is_safe, _ = AptLogic.verify_uninstall_safety(
                        venv_path, core, norm_name, status_callback=unified_status
                    )
                    if not is_safe:
                        return PackageOperationStatus.BLOCKED
                    released_reqs.extend(AptLogic.get_requires_for_package(venv_path, norm_name, manager_type))

            # 2. FYZICKÁ ODINŠTALÁCIA
            dispatcher = PackageManagerFactory.get_dispatcher(manager_type, venv_path)
            log_callback(LanguageBridge.translate("pack_apt_uninstall", "🚀 Spúšťam fyzickú odinštaláciu: {0}").format(", ".join(clean_names)))

            try:
                rc = cls._run_subprocess(dispatcher.get("uninstall_multiple", packages=clean_names), log_callback)
                if rc != 0:
                    err_un_code = LanguageBridge.translate("pack_apt_uninst_err_code", "❌ [APT: CHYBA] Odinštalácia zlyhala (kód {0}). Stav JSON ostáva nezmenený.").format(rc)
                    cls._emit_state(AptState.FAILED, unified_status, log_callback=log_callback, progress_pct=100, err=err_un_code, data={"exit_code": rc})
                    return PackageOperationStatus.ERROR
            except Exception as e:
                err_crash = LanguageBridge.translate("pack_apt_err_crash", "❌ [APT: KRITICKÁ CHYBA] Subproces havaroval: {0}").format(str(e))
                cls._emit_state(AptState.FAILED, unified_status, log_callback=log_callback, progress_pct=100, err=err_crash, data={"exception": str(e)})
                return PackageOperationStatus.ERROR

            # 3. VYHLADENIE ZO STAVU (SCRUB)
            cls._emit_state(AptState.STATE_UPDATING, unified_status, log_callback=log_callback, progress_pct=65)
            for norm_name in clean_names:
                released_reqs.extend(AptLogic.scrub_package_completely(venv_path, norm_name))

            # 4. AUTOREMOVE SIRÔT
            AptLogic.autoremove(
                core,
                venv_path,
                log_callback=log_callback,
                status_callback=unified_status,
                released_packages=list(dict.fromkeys(released_reqs))
            )

            # 5. INTEGRITA + RODNÝ LIST
            conflicts = None
            if operation_state != AptState.SNAPSHOT_REMOVING:
                conflicts = cls._check_integrity(dispatcher, manager_type, unified_status, log_callback)

            BirthCertificateGenerator.update_venv_certificate(venv_path)

            if conflicts:
                cls._emit_state(
                    AptState.COMPLETED_WARNING,
                    unified_status,
                    log_callback=log_callback,
                    progress_pct=100,
                    mgr=manager_type.upper(),
                    output=conflicts,
                    data={"package_manager": manager_type, "conflicts": conflicts}
                )
                return PackageOperationStatus.SUCCESS_WITH_CONFLICTS

            log_callback(LanguageBridge.translate("pack_apt_uninst_done", "✅ [APT] Odinštalácia a čistenie úspešne dokončené."))
            cls._emit_state(AptState.COMPLETED_SUCCESS, unified_status, log_callback=None, progress_pct=100, data={"package_manager": manager_type})
            return PackageOperationStatus.SUCCESS