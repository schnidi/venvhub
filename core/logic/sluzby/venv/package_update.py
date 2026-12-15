#----------------------------------------------------
# Súbor: core/logic/sluzby/venv/package_update.py
# NENORMÁLNA LOGIKA PRE UPDATE: Plne integrovaná s APT jadrom.
#----------------------------------------------------

import os
import re
import json
import subprocess
from typing import Callable, Optional
from core._path import Paths
from core.logic.sluzby.language_bridge import LanguageBridge
from core.logic.commands.command_factory import PackageManagerFactory
from core.logic.sluzby.apt_logic import AptLogic
from core.logic.sluzby.requirements_parser import RequirementsParser
from core.logic.sluzby.venv.pack_operation_state import AptState, AptStatusEvent
from core.logic.birth_certificate import BirthCertificateGenerator


class PackageUpdateService:
    """
    Inteligentná služba pre hromadnú aktualizáciu balíčkov.
    Namiesto "slepého" pip upgrade aplikuje prísne pravidlá APT jadra:
    1. Parser: Zistí, čo je pripnuté v requirements.txt cez RequirementsParser.is_version_locked.
    2. Linker: Chráni lokálne vývojové balíčky a ich závislosti (5. stav APT).
    3. Pip-e: Chráni editovateľné projekty aj ich naviazané podzávislosti (6. stav APT).
    4. Install Sync: Na záver odovzdá riadenie AptLogic.install_sync, ktorý dorieši
       nové prídavky, zmaže výpadky (autoremove) a skontroluje stromy závislostí.
    """

    @classmethod
    def _create_rich_status_handler(cls, log_callback: Callable[[str], None]) -> Callable[[AptStatusEvent], None]:
        def _handler(event: AptStatusEvent):
            if event.state == AptState.EXTRAS_SYNCING:
                parent = event.get("parent", "?")
                req_extras = event.get("requested_extras", [])
                children = event.get("resolved_children", [])
                ctx = event.get("context", "requirements")

                t_title = LanguageBridge.translate("pack_tree_extras_detected", "🧬 [EXTRAS DETEKCIA ({0})]").format(ctx)
                t_parent = LanguageBridge.translate("pack_tree_parent_pkg", "Rodičovský balíček: {0}").format(parent)
                t_req_ext = LanguageBridge.translate("pack_tree_extras_requested", "Požadované prívlastky: [{0}]").format(", ".join(req_extras))
                kids_str = ", ".join(children) if children else LanguageBridge.translate("pack_tree_no_extra_children", "žiadne ďalšie")
                t_children = LanguageBridge.translate("pack_tree_children_bound", "Naviazané deti na disku: {0}").format(kids_str)

                log_callback(f"   ┌─ {t_title}")
                log_callback(f"   ├─ {t_parent}")
                log_callback(f"   ├─ {t_req_ext}")
                log_callback(f"   └─ {t_children}")

            elif event.state == AptState.REMOVING_ORPHANS:
                orphans = event.get("orphans", [])
                mgr = event.get("manager", "PIP")

                t_title = LanguageBridge.translate("pack_tree_autoremove_detail", "🧹 [DETAIL AUTOREMOVE ({0})]").format(mgr)
                t_count = LanguageBridge.translate("pack_tree_orphans_count", "Počet nájdených sirôt na zmazanie: {0}").format(len(orphans))
                t_list = LanguageBridge.translate("pack_tree_orphans_list", "Zoznam: {0}").format(", ".join(orphans))

                log_callback(f"   ┌─ {t_title}")
                log_callback(f"   ├─ {t_count}")
                log_callback(f"   └─ {t_list}")

            elif event.state == AptState.INSTALLING:
                pkgs_queue = event.get("packages_queue", [])
                if len(pkgs_queue) > 1:
                    t_queue = LanguageBridge.translate("pack_tree_install_queue", "📋 Fronta balíčkov na inštaláciu ({0}):").format(len(pkgs_queue))
                    log_callback(f"   ┌─ {t_queue}")
                    for p in pkgs_queue:
                        log_callback(f"   │  • {p}")
                    log_callback("   └───────────────────────────────")

        return _handler

    @classmethod
    def _format_stream_line(cls, line: str, log_callback: Callable[[str], None], buffer: list):
        clean_l = line.strip()
        if not clean_l:
            return

        if clean_l.startswith(("+ ", "- ", "~ ")):
            buffer.append(clean_l)
        else:
            if buffer:
                cls._flush_tree_buffer(buffer, log_callback)
            log_callback(f"  {clean_l}")

    @classmethod
    def _flush_tree_buffer(cls, buffer: list, log_callback: Callable[[str], None]):
        if not buffer:
            return
        total = len(buffer)
        for i, item in enumerate(buffer):
            prefix = "  └─ " if i == total - 1 else ("  ┌─ " if i == 0 else "  ├─ ")
            clean_item = re.sub(r"^[\+\-\~]\s*", "", item)
            log_callback(f"{prefix}{clean_item}")
        buffer.clear()

    @classmethod
    def update_all(
        cls, 
        venv_path: str, 
        core=None, 
        manager_type: str = "pip", 
        log_callback: Optional[Callable[[str], None]] = None,
        status_callback: Optional[Callable[[AptStatusEvent], None]] = None
    ) -> bool:
        if log_callback is None:
            log_callback = print

        rich_handler = cls._create_rich_status_handler(log_callback)

        def _unified_status(ev: AptStatusEvent):
            rich_handler(ev)
            if status_callback:
                try:
                    status_callback(ev)
                except Exception:
                    pass

        if core is None:
            err_core = LanguageBridge.translate("err_core_missing", "❌ KRITICKÁ CHYBA: Chýba objekt 'core'. Aktualizácia prerušená.")
            log_callback(err_core)
            _unified_status(AptStatusEvent(state=AptState.FAILED, message=err_core, data={"reason": "core_missing"}))
            log_callback("--- DONE ---")
            return False

        try:
            AptLogic._load_state_data(venv_path)
        except RuntimeError as e:
            err_msg = str(e)
            log_callback(err_msg)
            _unified_status(AptStatusEvent(state=AptState.FAILED, message=err_msg, data={"reason": "corrupt_state"}))
            log_callback("--- DONE ---")
            return False

        project_path = Paths.get_project_path(core.projects_root, core.active_project) if hasattr(core, 'projects_root') else ""
        req_file = Paths.get_requirements_txt_path(project_path) if project_path else ""

        CREATE_NO_WINDOW = 0x08000000 if os.name == 'nt' else 0
        dispatcher = PackageManagerFactory.get_dispatcher(manager_type, venv_path)

        log_callback("\n" + "=" * 55)
        log_callback(LanguageBridge.translate(
            "update_apt_start", 
            "🔄 [PackageUpdateService] ŠTART INTELIGENTNEJ AKTUALIZÁCIE: {0}"
        ).format(manager_type.upper()))

        # KROK 1: Aktualizácia balíčkovacieho jadra (pip/uv)
        msg_step1 = LanguageBridge.translate("update_step1", "📦 Krok 1: Aktualizácia balíčkovacieho jadra...")
        log_callback(msg_step1)
        _unified_status(AptStatusEvent(state=AptState.INSTALLING, message=msg_step1, progress_pct=5, data={"target": manager_type}))
        subprocess.run(dispatcher.get("upgrade_pip"), capture_output=True, creationflags=CREATE_NO_WINDOW)

        # KROK 2: Získanie zoznamu zastaraných balíčkov
        msg_step2 = LanguageBridge.translate("update_step2", "🔍 Krok 2: Hľadám zastarané balíčky na webe...")
        log_callback(msg_step2)
        _unified_status(AptStatusEvent(state=AptState.ANALYZING, message=msg_step2, progress_pct=15))

        res_outdated = subprocess.run(dispatcher.get("list_outdated_json"), capture_output=True, text=True, creationflags=CREATE_NO_WINDOW)
        if res_outdated.returncode != 0:
            err_outdated = LanguageBridge.translate("update_err_outdated", "❌ Chyba pri hľadaní aktualizácií:\n{0}").format(res_outdated.stderr.strip())
            log_callback(err_outdated)
            _unified_status(AptStatusEvent(state=AptState.FAILED, message=err_outdated, data={"stderr": res_outdated.stderr}))
            log_callback("--- DONE ---")
            return False

        try:
            outdated_data = json.loads(res_outdated.stdout)
        except json.JSONDecodeError:
            outdated_data = []

        if not outdated_data:
            log_callback(LanguageBridge.translate("update_all_latest", "✅ Všetky balíčky sú momentálne na najnovších verziách."))
            log_callback(LanguageBridge.translate("update_step3_sync", "\n🧹 Krok 3: Spúšťam APT synchronizáciu (Diff, Autoremove, Check)..."))
            success = AptLogic.install_sync(core=core, venv_path=venv_path, log_callback=log_callback, req_file_path=req_file, status_callback=_unified_status)
            if success:
                BirthCertificateGenerator.update_venv_certificate(venv_path)
                log_callback(LanguageBridge.translate("update_apt_success", "✅ [PackageUpdateService] Aktualizácia balíčkov a prostredie sú plne zosynchronizované."))
                _unified_status(AptStatusEvent(state=AptState.COMPLETED_SUCCESS, message="", progress_pct=100))
                log_callback("--- DONE ---")
                return True
            else:
                log_callback(LanguageBridge.translate("update_apt_failed", "❌ [PackageUpdateService] Aktualizácia balíčkov zlyhala."))
                log_callback("--- DONE ---")
                return False

        outdated_pkgs = [AptLogic._normalize(item['name']) for item in outdated_data]
        allowed_to_upgrade = set(outdated_pkgs)

        protected_by_reqs = []
        protected_by_linker = []
        protected_by_pipe = []

        # ==========================================================
        # KROK 3: APT OCHRANNÉ FILTRE (Využívajú priamo RequirementsParser)
        # ==========================================================
        log_callback(LanguageBridge.translate("update_step3", "🧠 Krok 3: Aplikujem APT pravidlá a reštrikcie..."))

        # A) Ochrana zamknutých balíčkov podľa PEP 440 a PEP 508 cez RequirementsParser.is_version_locked
        pip_e_root = getattr(core, 'pip_e_packages_root', '')
        target_env = AptLogic._get_target_env(venv_path)
        raw_reqs = RequirementsParser.parse_requirements(req_file, pip_e_root=pip_e_root, keep_markers=True) if os.path.exists(req_file) else {}

        for req_norm, spec_list in raw_reqs.items():
            for spec_line in (spec_list if isinstance(spec_list, list) else [spec_list]):
                if RequirementsParser.is_version_locked(spec_line, target_env=target_env):
                    if req_norm in allowed_to_upgrade:
                        allowed_to_upgrade.remove(req_norm)
                        clean_spec = str(spec_line).split(";")[0].strip()
                        protected_by_reqs.append((req_norm, clean_spec))
                        msg_prot_req = LanguageBridge.translate(
                            "update_protect_req", 
                            "   🛡️ Ochrana: Preskakujem '{0}' (Verzia je pevne limitovaná v requirements.txt: {1})"
                        ).format(req_norm, clean_spec)
                        log_callback(msg_prot_req)
                        break

        # B) Ochrana Linker modulov a ich závislostí (5. stav APT)
        linker_pkgs = AptLogic.get_all_linker_required_packages(venv_path)
        for l_pkg in linker_pkgs:
            if l_pkg in allowed_to_upgrade:
                allowed_to_upgrade.remove(l_pkg)
                protected_by_linker.append(l_pkg)
                msg_prot_link = LanguageBridge.translate(
                    "update_protect_linker", 
                    "   🔗 Ochrana: Preskakujem '{0}' (Spravované lokálnym Linker vývojovým modulom)"
                ).format(l_pkg)
                log_callback(msg_prot_link)

        # C) Ochrana editovateľných balíčkov a ich vnútorných závislostí (6. stav APT)
        editable_pkgs = AptLogic.get_editable_packages(venv_path, manager_type)
        editable_deps = AptLogic.get_all_editable_required_packages(venv_path)
        all_editable_protected = {AptLogic._normalize(p.get("name", "")) for p in editable_pkgs if p.get("name")}
        all_editable_protected.update(editable_deps)

        for e_pkg_name in all_editable_protected:
            if e_pkg_name in allowed_to_upgrade:
                allowed_to_upgrade.remove(e_pkg_name)
                protected_by_pipe.append(e_pkg_name)
                msg_prot_pipe = LanguageBridge.translate(
                    "update_protect_pipe", 
                    "   ✏️ Ochrana: Preskakujem '{0}' (Lokálny editovateľný balíček pip -e alebo jeho závislosť)"
                ).format(e_pkg_name)
                log_callback(msg_prot_pipe)

        # ==========================================================
        # KROK 4: Bezpečná aktualizácia povolených balíčkov
        # ==========================================================
        if allowed_to_upgrade:
            msg_step4 = LanguageBridge.translate("update_step4", "🚀 Krok 4: Sťahujem a aktualizujem {0} povolených balíčkov: {1}").format(
                len(allowed_to_upgrade), ', '.join(sorted(allowed_to_upgrade))
            )
            log_callback(msg_step4)

            _unified_status(AptStatusEvent(
                state=AptState.INSTALLING,
                message=msg_step4,
                progress_pct=35,
                data={
                    "upgrading_packages": sorted(list(allowed_to_upgrade)),
                    "protected_by_requirements": protected_by_reqs,
                    "protected_by_linker": protected_by_linker,
                    "protected_by_pipe": protected_by_pipe
                }
            ))
            
            cmd_upgrade = dispatcher.get("upgrade_multiple", packages=list(allowed_to_upgrade))

            env = os.environ.copy()
            env["PYTHONIOENCODING"] = "utf-8"
            env["PYTHONUTF8"] = "1"

            proc = subprocess.Popen(
                cmd_upgrade, 
                stdout=subprocess.PIPE, 
                stderr=subprocess.STDOUT, 
                text=True, 
                encoding='utf-8', 
                bufsize=1, 
                env=env, 
                creationflags=CREATE_NO_WINDOW
            )
            line_buf = []
            for line in proc.stdout:
                cls._format_stream_line(line, log_callback, line_buf)
            cls._flush_tree_buffer(line_buf, log_callback)
            proc.wait()

            if proc.returncode != 0:
                err_download = LanguageBridge.translate("update_err_download", "❌ Chyba počas sťahovania aktualizácií.")
                log_callback(err_download)
                _unified_status(AptStatusEvent(state=AptState.FAILED, message=err_download, data={"exit_code": proc.returncode}))
                log_callback("--- DONE ---")
                return False
        else:
            log_callback(LanguageBridge.translate("update_all_protected", "ℹ️ Všetky zastarané balíčky sú chránené APT pravidlami. Sťahovanie preskočené."))

        # ==========================================================
        # KROK 5: FINÁLNA APT SYNCHRONIZÁCIA (Magic Krok)
        # ==========================================================
        log_callback(LanguageBridge.translate("update_step5", "\n🧹 Krok 5: Odovzdávam riadenie APT jadru (Diff, Autoremove a Integrálny Check)..."))
        
        success = AptLogic.install_sync(
            core=core, 
            venv_path=venv_path, 
            log_callback=log_callback, 
            req_file_path=req_file,
            status_callback=_unified_status
        )

        if success:
            BirthCertificateGenerator.update_venv_certificate(venv_path)
            log_callback(LanguageBridge.translate(
                "update_apt_success", 
                "✅ [PackageUpdateService] Aktualizácia balíčkov a prostredie sú plne zosynchronizované."
            ))
            _unified_status(AptStatusEvent(state=AptState.COMPLETED_SUCCESS, message="", progress_pct=100))
            log_callback("--- DONE ---")
            return True
        else:
            log_callback(LanguageBridge.translate(
                "update_apt_failed", 
                "❌ [PackageUpdateService] Aktualizácia balíčkov zlyhala."
            ))
            log_callback("--- DONE ---")
            return False