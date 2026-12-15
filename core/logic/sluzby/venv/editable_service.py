#----------------------------------------------------
# Súbor: core/logic/sluzby/venv/editable_service.py
# Dedikovaná LAZY služba pre správu editovateľných balíčkov (pip -e)
# ČISTÝ ORCHESTRÁTOR – VŠETKY VÝKONNÉ OPERÁCIE DELEGUJE NA AptLogic
#----------------------------------------------------

from typing import Callable, Optional

from core.core_states import EditableOperationStatus
from core.logic.sluzby.language_bridge import LanguageBridge
from core.logic.sluzby.venv.pack_operation_state import AptState, AptStatusEvent
from core.logic.sluzby.apt_logic import AptLogic
from core.logic.birth_certificate import BirthCertificateGenerator


class EditableOperationsService:
    """
    Tenký orchestrátor pre prácu s editovateľnými balíčkami (pip install -e / uv pip install -e).
    Všetky kontroly, inštalácie, odinštalácie aj zmeny stavu sú riadené centrálne v AptLogic.
    """

    @classmethod
    def _create_rich_status_handler(cls, log_callback: Callable[[str], None]) -> Callable[[AptStatusEvent], None]:
        """
        Formátuje štruktúrované udalosti z AptLogic do prehľadného stromového výstupu.
        """
        def _handler(event: AptStatusEvent):
            # A) DETAIL SIRÔT (Autoremove)
            if event.state == AptState.REMOVING_ORPHANS:
                orphans = event.get("orphans", [])
                mgr = event.get("manager", "PIP")

                t_title = LanguageBridge.translate("pack_tree_autoremove_detail", "🧹 [DETAIL AUTOREMOVE ({0})]").format(mgr)
                t_count = LanguageBridge.translate("pack_tree_orphans_count", "Počet nájdených sirôt na zmazanie: {0}").format(len(orphans))
                t_list = LanguageBridge.translate("pack_tree_orphans_list", "Zoznam: {0}").format(", ".join(orphans))

                log_callback(f"   ┌─ {t_title}")
                log_callback(f"   ├─ {t_count}")
                log_callback(f"   └─ {t_list}")

            # B) BEZPEČNOSTNÁ STOPKA
            elif event.state == AptState.FAILED and event.get("can_uninstall") is False:
                pkg = event.get("target_package", "?")
                reasons = event.get("block_reasons_list", [])
                if not reasons:
                    reasons = [event.data]

                t_title = LanguageBridge.translate("pack_tree_safety_guard", "🛑 [DETAIL BEZPEČNOSTNEJ OCHRANY]")
                t_pkg = LanguageBridge.translate("pack_tree_target_pkg", "Cieľový balíček: {0}").format(pkg)

                items_to_log = [t_pkg]

                for idx, r in enumerate(reasons, 1):
                    r_code = r.get("block_reason", event.get("block_reason", "UNKNOWN"))
                    t_reason = LanguageBridge.translate("pack_tree_block_reason", "Dôvod zablokovania: {0}").format(r_code)

                    if "broken_dependents" in r:
                        dep_str = ", ".join(r.get("broken_dependents", []))
                        detail = LanguageBridge.translate("pack_tree_broken_deps", "Balíček vyžadujú tieto komponenty: {0}").format(dep_str)
                    elif "required_by_linker_modules" in r:
                        mod_str = ", ".join(r.get("required_by_linker_modules", []))
                        detail = LanguageBridge.translate("pack_tree_linker_required", "Vyžadované Linker modulmi: {0}").format(mod_str)
                    elif "required_by_editable" in r:
                        ed_str = ", ".join(r.get("required_by_editable", []))
                        detail = LanguageBridge.translate("pack_tree_editable_required", "Vyžadované editovateľným projektom (pip -e): {0}").format(ed_str)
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

            # C) DETAILNÁ INŠPEKCIA EDITOVATEĽNÉHO BALÍČKA A JEHO ZÁVISLOSTÍ
            elif event.state == AptState.ANALYZING and "declared_dependencies" in event.data:
                pkg = event.get("package", "?")
                loc = event.get("path", "")
                deps_analysis = event.get("deps_analysis", [])

                t_title = LanguageBridge.translate("edit_tree_inspect_title", "🔬 [INŠPEKCIA EDITOVATEĽNÉHO BALÍČKA]")
                t_pkg = LanguageBridge.translate("pack_tree_package", "Balíček: {0}").format(pkg)
                t_loc = LanguageBridge.translate("edit_tree_location", "Umiestnenie na disku: {0}").format(loc)
                t_deps_head = LanguageBridge.translate("edit_tree_deps_head", "📋 [ANALÝZA INTERNÝCH ZÁVISLOSTÍ VO VENV]")

                log_callback(f"   ┌─ {t_title}")
                log_callback(f"   ├─ {t_pkg}")
                log_callback(f"   ├─ {t_loc}")
                log_callback(f"   ├─ {t_deps_head}")

                if deps_analysis:
                    for d in deps_analysis:
                        action = d.get("action")
                        inst_ver = d.get("installed_version")
                        spec = d.get("spec", d.get("package", "?"))

                        if action == "MISSING":
                            status_text = LanguageBridge.translate("edit_dep_missing", "nie je vo venv -> 🔻 CHÝBA (bude sa inštalovať)")
                        elif action == "MISMATCH":
                            status_text = LanguageBridge.translate(
                                "edit_dep_mismatch",
                                "na disku {0} (požadované: {1}) -> ⚡ ZMENA VERZIE"
                            ).format(inst_ver, spec)
                        else:
                            status_text = LanguageBridge.translate(
                                "edit_dep_ok",
                                "na disku {0} -> ✅ VYHOVUJE"
                            ).format(inst_ver)

                        log_callback(f"   │  • {spec}: {status_text}")

                        extras_items = d.get("extras_items", [])
                        if extras_items:
                            extras_detail = []
                            for ex in extras_items:
                                if ex.get("is_installed"):
                                    k_status = LanguageBridge.translate("edit_extra_present", "✅ na disku {0}").format(ex.get("installed_version"))
                                else:
                                    k_status = LanguageBridge.translate("edit_extra_missing", "🔻 CHÝBA")
                                extras_detail.append(f"{ex.get('package')} ({k_status})")
                            log_callback(f"   │     └─ extra [{', '.join(d.get('extras', []))}] -> {', '.join(extras_detail)}")
                else:
                    log_callback("   │  • " + LanguageBridge.translate("edit_no_internal_deps", "žiadne interné závislosti v setup.py/pyproject.toml"))

                actions = [d.get("action") for d in deps_analysis]
                changes_count = actions.count("MISSING") + actions.count("MISMATCH")

                if changes_count > 0:
                    t_summary = LanguageBridge.translate(
                        "edit_summary_changes",
                        "Výsledok inšpekcie: Vyžaduje inštaláciu / zmenu {0} závislostí"
                    ).format(changes_count)
                else:
                    t_summary = LanguageBridge.translate(
                        "edit_summary_all_ok",
                        "Výsledok inšpekcie: Všetky závislosti sú na disku plne splnené"
                    )

                log_callback(f"   └─ {t_summary}")

            # D) STAV 1:1 PRESKOČENIE
            elif event.state == AptState.COMPLETED_SKIPPED and "path" in event.data:
                pkg = event.get("package", "?")
                loc = event.get("path", "")

                t_title = LanguageBridge.translate("pack_tree_disk_status", "🎯 [STAV BALÍČKA NA DISKU]")
                t_pkg = LanguageBridge.translate("pack_tree_package", "Balíček: {0}").format(pkg)
                t_loc = LanguageBridge.translate("edit_tree_location", "Umiestnenie na disku: {0}").format(loc)
                t_res = LanguageBridge.translate("pack_tree_result_satisfied", "Výsledok: 1:1 zhoda – inštalácia nie je potrebná")

                log_callback(f"   ┌─ {t_title}")
                log_callback(f"   ├─ {t_pkg}")
                log_callback(f"   ├─ {t_loc}")
                log_callback(f"   └─ {t_res}")

        return _handler

    @classmethod
    def list_editable_packages(cls, venv_path: str, manager_type: str = "pip") -> list[dict]:
        """Získa zoznam editovateľných balíčkov delegovaním na AptLogic."""
        return AptLogic.get_editable_packages(venv_path, manager_type)

    @classmethod
    def install_editable_package(
        cls,
        core,
        venv_path: str,
        target_path: str,
        log_callback: Callable[[str], None] = print,
        status_callback: Optional[Callable[[AptStatusEvent], None]] = None
    ) -> EditableOperationStatus:
        rich_handler = cls._create_rich_status_handler(log_callback)

        def _unified_status(ev: AptStatusEvent):
            rich_handler(ev)
            if status_callback:
                try:
                    status_callback(ev)
                except Exception:
                    pass

        log_callback("\n" + "=" * 55)
        result_event = AptLogic.install_editable_package(
            core=core,
            venv_path=venv_path,
            target_path=target_path,
            log_callback=log_callback,
            status_callback=_unified_status
        )

        if result_event.state == AptState.FAILED and result_event.get("reason") == "invalid_project":
            return EditableOperationStatus.INVALID_PROJECT

        if result_event.is_error:
            return EditableOperationStatus.ERROR

        if result_event.state == AptState.COMPLETED_SKIPPED:
            BirthCertificateGenerator.update_venv_certificate(venv_path)
            return EditableOperationStatus.SKIPPED

        if result_event.state == AptState.COMPLETED_WARNING:
            BirthCertificateGenerator.update_venv_certificate(venv_path)
            return EditableOperationStatus.SUCCESS_WITH_CONFLICTS

        if result_event.state == AptState.COMPLETED_SUCCESS:
            BirthCertificateGenerator.update_venv_certificate(venv_path)
            return EditableOperationStatus.SUCCESS

        return EditableOperationStatus.ERROR

    @classmethod
    def uninstall_editable_package(
        cls,
        core,
        venv_path: str,
        package_name: str,
        log_callback: Callable[[str], None] = print,
        status_callback: Optional[Callable[[AptStatusEvent], None]] = None
    ) -> EditableOperationStatus:
        """
        Odinštaluje editovateľný balíček VÝHRADNE cez centrálne jadro AptLogic.uninstall_package.
        """
        rich_handler = cls._create_rich_status_handler(log_callback)
        corrupt_detected = False

        def _unified_status(ev: AptStatusEvent):
            nonlocal corrupt_detected
            if ev.state == AptState.CORRUPT_STATE:
                corrupt_detected = True
            rich_handler(ev)
            if status_callback:
                try:
                    status_callback(ev)
                except Exception:
                    pass

        if not package_name:
            return EditableOperationStatus.SKIPPED

        norm_name = AptLogic._normalize(package_name)
        log_callback("\n" + "=" * 55)
        log_callback(LanguageBridge.translate("edit_uninstall_start", "🗑️ [EditableService] Spúšťam previerku odinštalovania balíčka: '{0}'...").format(norm_name))

        # 1. APT BEZPEČNOSTNÁ PREVIERKA (GUARD + KONTROLA INTEGRITY STAVU)
        is_safe, err_msg = AptLogic.verify_uninstall_safety(venv_path, core, norm_name, status_callback=_unified_status)
        if not is_safe:
            if corrupt_detected:
                log_callback(err_msg)
                return EditableOperationStatus.ERROR
            log_callback(LanguageBridge.translate("edit_uninstall_blocked", "🛑 [EditableService] STOP: {0}").format(err_msg))
            return EditableOperationStatus.BLOCKED

        # 2. DELEGÁCIA NA CENTRÁLNE JADRO AptLogic
        success = AptLogic.uninstall_package(
            venv_path=venv_path,
            core=core,
            pkg_name=norm_name,
            log_callback=log_callback,
            status_callback=_unified_status
        )

        if success:
            BirthCertificateGenerator.update_venv_certificate(venv_path)
            msg_done = LanguageBridge.translate("edit_uninstall_done", "✅ [EditableService] Balíček '{0}' a jeho nepoužívané závislosti boli úspešne odstránené.").format(norm_name)
            log_callback(msg_done)
            _unified_status(AptStatusEvent(
                state=AptState.COMPLETED_SUCCESS,
                message="",
                progress_pct=100,
                data={"package": norm_name}
            ))
            return EditableOperationStatus.SUCCESS

        return EditableOperationStatus.ERROR