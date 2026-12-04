#-------------------------------------------------------------------------------
# Súbor: windows/security_window.py
# Bezpečnostné okno: Čisté nastavenia a konfigurácia audítorov (bez tabuľky).
#-------------------------------------------------------------------------------

import os
from typing import Any
from PyQt6.QtWidgets import (
    QWidget, QLabel, QLineEdit, QCheckBox, QPushButton,
    QHBoxLayout, QFileDialog
)
from PyQt6 import uic
from PyQt6.QtCore import pyqtSignal

from core._path import Paths
from core.logic.sluzby.language_bridge import LanguageBridge
from core.logic.sluzby.security.security_registry import SecurityRegistry
from core.logic.sluzby.security.security_vault import SecurityVault
from core.logic.sluzby.security.security_contract import UIFieldType
from windows.custom_message_box import CustomMessageBox


class SecurityWindow(QWidget):
    settings_saved = pyqtSignal(str)

    def __init__(self, core, parent=None, venv_path: str = ""):
        super().__init__(parent)
        self.core = core
        self.parent_obj = parent

        # Načítanie základného UI
        uic.loadUi(Paths.get_ui_file_path("security_window.ui"), self)

        self._current_controls: dict[str, tuple[str, Any]] = {}

        self.populate_providers_combo()
        self._connect_signals()
        self.retranslate_ui()

    def _connect_signals(self):
        self.combo_security_provider.currentIndexChanged.connect(self._on_provider_changed)
        self.btn_save_security.clicked.connect(self.save_settings)

    def retranslate_ui(self):
        self.group_security.setTitle(
            LanguageBridge.translate("sec_group_title", "Bezpečnostný audit (Nastavenia audítorov)")
        )
        self.lbl_security_provider.setText(
            LanguageBridge.translate("sec_lbl_provider", "Poskytovateľ auditu:")
        )
        self.btn_save_security.setText(
            LanguageBridge.translate("sec_btn_save", "Uložiť nastavenia auditu")
        )
        self._on_provider_changed()

    # =========================================================================
    # FORMULÁR NASTAVENÍ A POSKYTOVATEĽA (DYNAMICKÉ POLIA)
    # =========================================================================

    def populate_providers_combo(self):
        self.combo_security_provider.blockSignals(True)
        self.combo_security_provider.clear()

        providers = SecurityRegistry.get_providers_metadata()
        active_id = SecurityVault.get_active_provider()

        active_idx = 0
        for idx, p in enumerate(providers):
            self.combo_security_provider.addItem(p["display_name"], p["id"])
            if p["id"] == active_id:
                active_idx = idx

        if self.combo_security_provider.count() > 0:
            self.combo_security_provider.setCurrentIndex(active_idx)

        self.combo_security_provider.blockSignals(False)

    def _on_provider_changed(self):
        provider_id = self.combo_security_provider.currentData()
        if not provider_id:
            return

        provider = SecurityRegistry.get_provider(provider_id)
        if provider:
            desc_text = provider.description
            if provider.website_url:
                web_lbl = LanguageBridge.translate("sec_lbl_web", "Web:")
                desc_text += f"\n{web_lbl} {provider.website_url}"
            self.lbl_provider_desc.setText(desc_text)
        else:
            self.lbl_provider_desc.setText("")

        self._render_dynamic_fields(provider_id)

    def _clear_dynamic_layout(self):
        layout = self.dynamic_form_layout
        while layout.count() > 0:
            item = layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.hide()
                widget.deleteLater()
            sub_layout = item.layout()
            if sub_layout is not None:
                while sub_layout.count() > 0:
                    sub_item = sub_layout.takeAt(0)
                    w = sub_item.widget()
                    if w is not None:
                        w.hide()
                        w.deleteLater()
                sub_layout.deleteLater()
        self._current_controls.clear()

    def _render_dynamic_fields(self, provider_id: str):
        self._clear_dynamic_layout()
        schema = SecurityRegistry.get_provider_form_schema(provider_id)

        if not schema:
            info_lbl = QLabel(
                LanguageBridge.translate(
                    "sec_msg_no_config_needed",
                    "Tento poskytovateľ nevyžaduje žiadnu dodatočnú konfiguráciu."
                )
            )
            info_lbl.setStyleSheet("color: #777777; font-style: italic;")
            self.dynamic_form_layout.addRow(info_lbl)
            return

        for field in schema:
            key = field["key"]
            f_type = field["field_type"]
            label_text = LanguageBridge.translate(
                field["label_key"],
                field.get("label_default", field["label_key"])
            )
            current_val = field.get("current_value", field.get("default_value", ""))

            tooltip = ""
            if field.get("tooltip_key"):
                tooltip = LanguageBridge.translate(
                    field["tooltip_key"],
                    field.get("tooltip_default", "")
                )

            label_widget = QLabel(label_text)
            if tooltip:
                label_widget.setToolTip(tooltip)

            if f_type == UIFieldType.BOOLEAN.value:
                chk = QCheckBox()
                chk.setChecked(bool(current_val))
                if tooltip: chk.setToolTip(tooltip)
                self.dynamic_form_layout.addRow(label_widget, chk)
                self._current_controls[key] = (f_type, chk)

            elif f_type == UIFieldType.PASSWORD.value:
                edit = QLineEdit(str(current_val) if current_val else "")
                edit.setEchoMode(QLineEdit.EchoMode.Password)
                if tooltip: edit.setToolTip(tooltip)
                self.dynamic_form_layout.addRow(label_widget, edit)
                self._current_controls[key] = (f_type, edit)

            elif f_type == UIFieldType.TEXT.value:
                edit = QLineEdit(str(current_val) if current_val else "")
                if tooltip: edit.setToolTip(tooltip)
                self.dynamic_form_layout.addRow(label_widget, edit)
                self._current_controls[key] = (f_type, edit)

            elif f_type == UIFieldType.DIRECTORY_PATH.value:
                row_widget = QWidget()
                row_layout = QHBoxLayout(row_widget)
                row_layout.setContentsMargins(0, 0, 0, 0)
                edit = QLineEdit(str(current_val) if current_val else "")
                if tooltip: edit.setToolTip(tooltip)
                btn = QPushButton("...")
                btn.setMaximumWidth(40)
                btn.clicked.connect(lambda ch=False, e=edit, t=label_text: self._browse_directory(e, t))
                row_layout.addWidget(edit)
                row_layout.addWidget(btn)
                self.dynamic_form_layout.addRow(label_widget, row_widget)
                self._current_controls[key] = (f_type, edit)

            elif f_type == UIFieldType.FILE_PATH.value:
                row_widget = QWidget()
                row_layout = QHBoxLayout(row_widget)
                row_layout.setContentsMargins(0, 0, 0, 0)
                edit = QLineEdit(str(current_val) if current_val else "")
                if tooltip: edit.setToolTip(tooltip)
                btn = QPushButton("...")
                btn.setMaximumWidth(40)
                btn.clicked.connect(lambda ch=False, e=edit, t=label_text: self._browse_file(e, t))
                row_layout.addWidget(edit)
                row_layout.addWidget(btn)
                self.dynamic_form_layout.addRow(label_widget, row_widget)
                self._current_controls[key] = (f_type, edit)

            elif f_type == UIFieldType.ACTION_BUTTON.value:
                btn_action = QPushButton(label_text)
                action_id = field.get("action_id", "")
                btn_action.clicked.connect(lambda ch=False, a_id=action_id: self._trigger_provider_action(a_id))
                self.dynamic_form_layout.addRow("", btn_action)

    def _browse_directory(self, target_line_edit: QLineEdit, title: str):
        initial_dir = target_line_edit.text().strip() or os.getcwd()
        selected = QFileDialog.getExistingDirectory(self, title, initial_dir)
        if selected:
            target_line_edit.setText(selected)

    def _browse_file(self, target_line_edit: QLineEdit, title: str):
        initial_dir = os.path.dirname(target_line_edit.text().strip()) if target_line_edit.text().strip() else os.getcwd()
        selected, _ = QFileDialog.getOpenFileName(
            self,
            title,
            initial_dir,
            "Spustiteľné súbory (*.exe);;Všetky súbory (*.*)"
        )
        if selected:
            target_line_edit.setText(selected)

    def _trigger_provider_action(self, action_id: str):
        pass

    def save_settings(self):
        provider_id = self.combo_security_provider.currentData()
        if not provider_id:
            return

        collected_data = {}
        for key, (f_type, widget) in self._current_controls.items():
            if f_type == UIFieldType.BOOLEAN.value:
                collected_data[key] = widget.isChecked()
            elif f_type in (
                UIFieldType.TEXT.value,
                UIFieldType.PASSWORD.value,
                UIFieldType.DIRECTORY_PATH.value,
                UIFieldType.FILE_PATH.value,
            ):
                collected_data[key] = widget.text().strip()

        SecurityVault.set_active_provider(provider_id)
        SecurityVault.save_provider_config(provider_id, collected_data)

        CustomMessageBox.information(
            self,
            LanguageBridge.translate("title_saved", "Uložené"),
            LanguageBridge.translate("sec_msg_settings_saved", "Nastavenia bezpečnostného auditu boli úspešne uložené.")
        )
        self.settings_saved.emit(provider_id)