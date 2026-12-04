#----------------------------------------
# Súbor: core/logic/button/manager/row_actions.py
#----------------------------------------

import subprocess
import os
from core.logic.button.manager.actions import ActionHandler # Volá centrálny motor
from core._path import Paths

# --- PRIDANÉ IMPORTY PRE KONTROLU A HLÁŠKU ---
from core.logic.process_registry import process_registry
from windows.custom_message_box import CustomMessageBox
from PyQt6.QtWidgets import QMessageBox
from core.logic.sluzby.language_bridge import LanguageBridge # PREKLADACÍ SYSTÉM

class RowActionHandler:
    """
    Handler pre akcie v riadkoch tabuľky (Manager Window).
    Zabezpečuje, aby sa spúšťali konkrétne venvy nezávisle od globálneho nastavenia.
    """

    @staticmethod
    def run_venv(core, venv_path):
        """
        Zistí kontext z riadku, skontroluje bežiace procesy a zavolá centrálnu funkciu na spustenie.
        """
        project_path = Paths.get_project_path(core.projects_root, core.active_project)
        script_to_run = core.last_script or "main.py"
        
        # =====================================================================
        # --- KONTROLA: Beží už iný venv pre tento projekt? ---
        # =====================================================================
        all_venvs = core.get_venvs_for_project(core.active_project)
        running_others = []
        
        for v in all_venvs:
            # Ak to nie je tento venv (ktorý práve spúšťame) a je v stave "beží"
            if v['path'] != venv_path and process_registry.is_running(v['path']):
                running_others.append(v['name'])
                
        if running_others:
            names_str = ", ".join(running_others)
            
            title = LanguageBridge.translate("title_run_conflict_warning", "Upozornenie: Projekt už beží")
            msg_template = LanguageBridge.translate(
                "msg_run_conflict_warning",
                "Tento projekt už beží pod iným prostredím:\n• {0}\n\n"
                "Spustenie viacerých inštancií toho istého skriptu môže spôsobiť "
                "konflikty (napríklad obsadené porty alebo pády pri zápise do súborov).\n\n"
                "Chcete napriek tomu spustiť ďalšiu inštanciu?"
            )
            msg = msg_template.format(names_str)
            
            # Opýtame sa užívateľa (parent=None znamená, že vyskočí v strede obrazovky)
            reply = CustomMessageBox.question(None, title, msg)
            
            # Ak klikne na hocičo iné ako 'Yes', prerušíme spúšťanie
            if reply != QMessageBox.StandardButton.Yes:
                return 
        # =====================================================================

        # Rešpektuje nastavenie aplikácie a volá bezpečné low-level funkcie:
        if core.run_mode == "run_silent":
            ActionHandler.start_silent_process(project_path, venv_path, script_to_run)
        elif core.run_mode == "open_terminal":
            ActionHandler.open_terminal_only(project_path, venv_path)
        else:
            ActionHandler.start_terminal_process(project_path, venv_path, script_to_run)

    @staticmethod
    def stop_venv(venv_path):
        """
        Zavolá centrálnu funkciu na zastavenie.
        Vďaka zápisu vo funkcii start_terminal_process to konečne funguje.
        """
        ActionHandler.stop_single(venv_path)