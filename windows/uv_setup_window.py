#-------------------------------------------------------------------------------
# Súbor: windows/uv_setup_window.py
# Pasívne dynamické GUI pre nastavenia uv_setup pluginu v Setup menu.
# Bez vnútorných textových hlášok (žiadne skákanie UI); prípadné upozornenia cez box.
#-------------------------------------------------------------------------------

from typing import Any
from PyQt6.QtCore import Qt, QTimer, pyqtSignal
from PyQt6.QtWidgets import (
    QCheckBox,
    QFileDialog,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from core.core_bridge import CoreBridge
from core.logic.sluzby.language_bridge import LanguageBridge
from windows.custom_message_box import CustomMessageBox


class UVSetupWindow(QWidget):
    """
    Dynamický kontajner vkladajúci sa pod výber balíčkovacieho manažéra (pip / uv).
    Zobrazí sa len vtedy, keď UVMenuService vráti has_data=True.
    """

    env_updated = pyqtSignal(dict)

    def __init__(self, core, parent=None):
        super().__init__(parent)
        self.core = core
        self._is_updating = False
        self._current_schema_keys: list[str] = []
        self._field_controls: dict[str, dict[str, Any]] = {}
        self._row_count = 0
        self._has_buttons = False

        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

        self._outer_layout = QVBoxLayout(self)
        self._outer_layout.setContentsMargins(0, 4, 0, 4)
        self._outer_layout.setSpacing(0)

        self.group_box = QGroupBox(self)
        self.group_box.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

        self._group_layout = QVBoxLayout(self.group_box)
        self._group_layout.setContentsMargins(12, 22, 12, 14)
        self._group_layout.setSpacing(10)

        self._fields_layout = QVBoxLayout()
        self._fields_layout.setContentsMargins(0, 2, 0, 2)
        self._fields_layout.setSpacing(8)
        self._group_layout.addLayout(self._fields_layout)

        self._actions_layout = QHBoxLayout()
        self._actions_layout.setContentsMargins(0, 4, 0, 2)
        self._actions_layout.setSpacing(8)
        self._group_layout.addLayout(self._actions_layout)

        self._outer_layout.addWidget(self.group_box)
        self.setMinimumHeight(0)
        self.setMaximumHeight(0)
        self.setVisible(False)

    def showEvent(self, event):
        super().showEvent(event)
        if self.isVisible() and self._current_schema_keys:
            QTimer.singleShot(0, self._sync_dynamic_height)

    def _build_context(self) -> dict[str, Any]:
        """Zoberie aktuálny stav z RAM (aktívny správca balíčkov)."""
        return {
            "package_manager": getattr(self.core, "package_manager", "pip"),
        }

    def retranslate_ui(self):
        """Obnoví preložené texty z UVMenuService."""
        self.refresh_from_service(sync_env=False)

    def refresh_from_service(self, *, sync_env: bool = True):
        """Načíta dáta z UVMenuService; ak has_data=False, box skryje."""
        ctx = self._build_context()
        menu = CoreBridge.get_uv_menu_data(
            core=self.core,
            context=ctx,
            verify_binary=True,
            create_cache_dir=False,
        )

        if sync_env:
            CoreBridge.sync_uv_os_environ(core=self.core, context=ctx)

        self._apply_menu_payload(menu, show_popup=False)

    def _apply_menu_payload(
        self,
        menu: dict[str, Any],
        *,
        show_popup: bool = False,
        popup_on_success: bool = False,
    ):
        if not menu.get("has_data", False):
            self.setVisible(False)
            self.setMinimumHeight(0)
            self.setMaximumHeight(0)
            self._notify_scroll_parent()
            self.env_updated.emit(menu)
            return

        raw_title = str(menu.get("title", "")).replace("&", "&&")
        self.group_box.setTitle(raw_title)

        fields: list[dict[str, Any]] = menu.get("fields", [])
        new_keys = [str(f.get("key", "")) for f in fields]

        self._is_updating = True
        try:
            if new_keys != self._current_schema_keys:
                self._rebuild_widgets(fields)
                self._current_schema_keys = new_keys
            else:
                self._update_widgets_in_place(fields)
        finally:
            self._is_updating = False

        self.setMaximumHeight(16777215)
        self.setVisible(True)
        self._sync_dynamic_height()
        QTimer.singleShot(0, self._sync_dynamic_height)
        self.env_updated.emit(menu)

        if show_popup:
            status_code = str(menu.get("status", "")).upper()
            status_msg = str(menu.get("status_message", "")).strip()
            box_title = str(menu.get("title", "UV Setup")).replace("&&", "&")
            if status_msg:
                if status_code in ("STANDARD_FALLBACK", "ERROR", "PORTABLE_GUARD"):
                    CustomMessageBox.warning(self, box_title, status_msg)
                elif popup_on_success:
                    CustomMessageBox.information(self, box_title, status_msg)

    def _sync_dynamic_height(self):
        """Vypočíta a nastaví pevnú minimálnu výšku podľa aktuálneho počtu polí."""
        if not self.isVisible() and not self._current_schema_keys:
            return

        self._fields_layout.activate()
        self._actions_layout.activate()
        self._group_layout.activate()
        self._outer_layout.activate()

        rows_h = self._row_count * 38
        btn_h = 44 if self._has_buttons else 0
        chrome_h = 54

        computed_h = chrome_h + rows_h + btn_h
        hint_h = self._group_layout.sizeHint().height()
        group_h = max(computed_h, hint_h)

        self.group_box.setMinimumHeight(group_h)
        self.setMinimumHeight(group_h + 10)
        self.setMaximumHeight(group_h + 10)

        self.group_box.updateGeometry()
        self.updateGeometry()
        self._notify_scroll_parent()

    def _notify_scroll_parent(self):
        parent = self.parentWidget()
        while parent is not None:
            if parent.layout() is not None:
                parent.layout().activate()
            parent.updateGeometry()
            if parent.objectName() == "settings_scroll_content":
                parent.adjustSize()
                break
            parent = parent.parentWidget()

    @staticmethod
    def _clear_layout(layout):
        while layout.count() > 0:
            item = layout.takeAt(0)
            if item is None:
                continue
            sub_layout = item.layout()
            if sub_layout is not None:
                UVSetupWindow._clear_layout(sub_layout)
                sub_layout.deleteLater()
                continue
            w = item.widget()
            if w is not None:
                w.setParent(None)
                w.deleteLater()

    def _rebuild_widgets(self, fields: list[dict[str, Any]]):
        self._field_controls.clear()
        self._clear_layout(self._fields_layout)
        self._clear_layout(self._actions_layout)

        self._row_count = 0
        self._has_buttons = False

        for field in fields:
            key = str(field.get("key", ""))
            ftype = str(field.get("field_type", "TEXT")).upper()
            label_text = str(field.get("label", key))
            tooltip = str(field.get("tooltip", ""))
            current_val = field.get("current_value", "")
            enabled = bool(field.get("enabled", True))

            if ftype == "BOOLEAN":
                self._row_count += 1
                row_l = QHBoxLayout()
                row_l.setContentsMargins(0, 0, 0, 0)
                row_l.setSpacing(8)

                lbl_w = QLabel(label_text, self.group_box)
                lbl_w.setMinimumHeight(26)
                lbl_w.setToolTip(tooltip)
                lbl_w.show()

                cb = QCheckBox("", self.group_box)
                cb.setFixedHeight(26)
                cb.setChecked(bool(current_val))
                cb.setToolTip(tooltip)
                cb.setEnabled(enabled)
                cb.toggled.connect(lambda _chk, k=key: self._on_value_changed())
                cb.show()

                row_l.addWidget(lbl_w, 1)
                row_l.addWidget(cb, 0, Qt.AlignmentFlag.AlignRight)
                self._fields_layout.addLayout(row_l)

                self._field_controls[key] = {"type": ftype, "label": lbl_w, "widget": cb}

            elif ftype in ("DIR_PATH", "FILE_PATH"):
                self._row_count += 1
                row_l = QHBoxLayout()
                row_l.setContentsMargins(0, 0, 0, 0)
                row_l.setSpacing(6)

                lbl_w = QLabel(label_text, self.group_box)
                lbl_w.setMinimumWidth(220)
                lbl_w.setMinimumHeight(28)
                lbl_w.setToolTip(tooltip)
                lbl_w.show()

                edit = QLineEdit(str(current_val or ""), self.group_box)
                edit.setMinimumHeight(28)
                edit.setToolTip(tooltip)
                edit.setEnabled(enabled)
                edit.editingFinished.connect(self._on_value_changed)
                edit.show()

                btn = QPushButton("...", self.group_box)
                btn.setFixedSize(44, 28)
                btn.setEnabled(enabled)
                btn.clicked.connect(
                    lambda _chk=False, k=key, ft=ftype, e=edit, lbl=label_text: self._browse_path(k, ft, e, lbl)
                )
                btn.show()

                row_l.addWidget(lbl_w)
                row_l.addWidget(edit, 1)
                row_l.addWidget(btn)
                self._fields_layout.addLayout(row_l)

                self._field_controls[key] = {
                    "type": ftype,
                    "label": lbl_w,
                    "widget": edit,
                    "button": btn,
                }

            elif ftype == "BUTTON":
                self._has_buttons = True
                action_id = str(field.get("action_id") or key)
                btn = QPushButton(label_text, self.group_box)
                btn.setMinimumHeight(32)
                btn.setMinimumWidth(190)
                btn.setToolTip(tooltip)
                btn.setEnabled(enabled)
                btn.clicked.connect(lambda _chk=False, aid=action_id: self._on_action_clicked(aid))
                btn.show()

                self._actions_layout.addWidget(btn)
                self._field_controls[key] = {"type": ftype, "widget": btn}

            else:
                self._row_count += 1
                row_l = QHBoxLayout()
                row_l.setContentsMargins(0, 0, 0, 0)
                row_l.setSpacing(6)

                lbl_w = QLabel(label_text, self.group_box)
                lbl_w.setMinimumWidth(220)
                lbl_w.setMinimumHeight(28)
                lbl_w.setToolTip(tooltip)
                lbl_w.show()

                edit = QLineEdit(str(current_val or ""), self.group_box)
                edit.setMinimumHeight(28)
                if ftype == "PASSWORD":
                    edit.setEchoMode(QLineEdit.EchoMode.Password)
                edit.setToolTip(tooltip)
                edit.setEnabled(enabled)
                edit.editingFinished.connect(self._on_value_changed)
                edit.show()

                row_l.addWidget(lbl_w)
                row_l.addWidget(edit, 1)
                self._fields_layout.addLayout(row_l)

                self._field_controls[key] = {"type": ftype, "label": lbl_w, "widget": edit}

        if self._has_buttons:
            self._actions_layout.addStretch(1)

    def _update_widgets_in_place(self, fields: list[dict[str, Any]]):
        for field in fields:
            key = str(field.get("key", ""))
            ctrl = self._field_controls.get(key)
            if not ctrl:
                continue

            ftype = ctrl["type"]
            label_text = str(field.get("label", key))
            tooltip = str(field.get("tooltip", ""))
            current_val = field.get("current_value", "")
            enabled = bool(field.get("enabled", True))
            widget = ctrl["widget"]

            if ftype == "BOOLEAN":
                ctrl["label"].setText(label_text)
                ctrl["label"].setToolTip(tooltip)
                widget.setChecked(bool(current_val))
                widget.setToolTip(tooltip)
                widget.setEnabled(enabled)
            elif ftype == "BUTTON":
                widget.setText(label_text)
                widget.setToolTip(tooltip)
                widget.setEnabled(enabled)
            else:
                if "label" in ctrl:
                    ctrl["label"].setText(label_text)
                    ctrl["label"].setToolTip(tooltip)
                if not widget.hasFocus():
                    widget.setText(str(current_val or ""))
                widget.setToolTip(tooltip)
                widget.setEnabled(enabled)
                if "button" in ctrl:
                    ctrl["button"].setEnabled(enabled)

    def _collect_form_values(self) -> dict[str, Any]:
        values: dict[str, Any] = {}
        for key, ctrl in self._field_controls.items():
            ftype = ctrl["type"]
            w = ctrl["widget"]
            if ftype == "BOOLEAN":
                values[key] = w.isChecked()
            elif ftype != "BUTTON":
                values[key] = w.text().strip()
        return values

    def _browse_path(self, _key: str, field_type: str, edit: QLineEdit, title: str):
        start_dir = edit.text().strip()
        if field_type == "DIR_PATH":
            chosen = QFileDialog.getExistingDirectory(self, title, start_dir)
        else:
            chosen, _ = QFileDialog.getOpenFileName(
                self,
                title,
                start_dir,
                LanguageBridge.translate("all_files_filter", "Všetky súbory (*.*)"),
            )

        if chosen:
            edit.setText(chosen)
            self._on_value_changed()

    def _on_value_changed(self):
        if self._is_updating:
            return
        values = self._collect_form_values()
        menu = CoreBridge.save_uv_menu_data(
            values,
            core=self.core,
            context=self._build_context(),
            apply_env=True,
        )
        self._apply_menu_payload(menu, show_popup=True, popup_on_success=False)

    def _on_action_clicked(self, action_id: str):
        if self._is_updating:
            return
        menu = CoreBridge.trigger_uv_menu_action(
            action_id,
            core=self.core,
            context=self._build_context(),
        )
        self._apply_menu_payload(menu, show_popup=True, popup_on_success=True)