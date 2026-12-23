#----------------------------------------
# Súbor: windows/widget.py
#----------------------------------------

import os
import json
import html
from PyQt6.QtWidgets import QWidget, QVBoxLayout, QApplication, QSizePolicy, QToolTip
from PyQt6 import uic
from PyQt6.QtCore import Qt, QTimer, QSize, QEvent
from PyQt6.QtGui import QGuiApplication, QIcon

from windows.quick_settings import QuickSettingsWindow
from core.logic.button.widget.open_manager import OpenManagerHandler
from core.logic.language_manager import LanguageManager
from core._path import Paths
from core.logic.button.widget.widget_dispatcher import WidgetDispatcher
from core.logic.sluzby.windows_location import WindowLocation
from core.logic.box.ide_settings import IDESettingsHandler
from core.logic.sluzby.system.os_detector import OSDetector, OSType


class ProjectMiniBar(QWidget):
    # Pevná šírka priestoru pre názov projektu (lbl_info) aj výber skupiny (combo_multi_group) v px
    INFO_AREA_WIDTH = 180

    def __init__(self, core):
        super().__init__()
        self.core = core
        self._in_move_sync = False
        self._fixed_bar_width = None
        self._full_status_text = ""

        if OSDetector.get_type() != OSType.WINDOWS and self.core.app_mode == 'multi':
            self.core.app_mode = 'single'
            self.core.save_config()

        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint)
        self.setObjectName("ProjectMiniBar")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(1, 1, 1, 1)

        LanguageManager.load_language(self.core.language)

        self.manager_window = None
        self.settings_window = QuickSettingsWindow(self.core, parent=self)
        self.settings_offset = None

        self.settings_window.status_changed.connect(self.update_status)
        self.settings_window.language_changed.connect(self.on_language_changed)
        self.settings_window.vscode_user_changed.connect(self.on_qs_vscode_user_changed)

        # --- PREPOJENIE PRE VENV ---
        self.settings_window.venv_changed.connect(self.on_qs_venv_changed)

        # --- PASÍVNY LISTENER PRE IDE (VS Code / Cursor) ---
        IDESettingsHandler.connect_ide_changed(self.on_ide_state_changed)

        self.timer = QTimer(self)
        self.timer.timeout.connect(self.update_status)
        self.timer.start(2000)

        # Spoločná logika vykresľovania/rebuildu pri štarte aj zmene témy
        self.rebuild_ui()
        WindowLocation.restore_position(self, "widget_minibar")

    def eventFilter(self, obj, event):
        """Zobrazí kompletný neorezaný text (projekt + venv) v tooltipe nad lbl_info."""
        if (
            hasattr(self, 'bar_widget')
            and self.bar_widget is not None
            and hasattr(self.bar_widget, 'lbl_info')
            and obj == self.bar_widget.lbl_info
        ):
            ev_type = event.type()
            if ev_type == QEvent.Type.ToolTip:
                tip_text = self._full_status_text or self.get_full_status_text()
                if tip_text:
                    safe_html = f"<span>{html.escape(tip_text)}</span>"
                    QToolTip.showText(event.globalPos(), safe_html)
                    return True
            elif ev_type == QEvent.Type.Leave:
                QToolTip.hideText()
        return super().eventFilter(obj, event)

    def on_ide_state_changed(self, payload=None):
        """Pasívny listener: Z jadra prišla správa o zmene IDE – aplikujeme stav na tlačidlo."""
        if hasattr(self, 'bar_widget') and self.bar_widget is not None and hasattr(self.bar_widget, 'btn_vscode'):
            IDESettingsHandler.apply_ide_button_state(self.bar_widget.btn_vscode, self.core)

    def on_qs_venv_changed(self):
        """Vyvolá sa, keď používateľ zmení Venv v rýchlych nastaveniach. Zaktualizuje hlavného Správcu."""
        if hasattr(self, 'manager_window') and self.manager_window:
            self.manager_window.refresh_table()

    def _apply_mode_visibility(self, mode):
        """Nastaví viditeľnosť prvkov pre zadaný režim ('single' alebo 'multi')."""
        if not hasattr(self, 'bar_widget') or self.bar_widget is None:
            return

        if mode == 'multi':
            self.bar_widget.lbl_info.hide()
            self.bar_widget.combo_multi_group.show()
            self.bar_widget.btn_mgr.hide()
            self.bar_widget.btn_vscode.hide()
        else:
            self.bar_widget.lbl_info.show()
            self.bar_widget.combo_multi_group.hide()
            self.bar_widget.btn_mgr.show()
            self.bar_widget.btn_vscode.show()

        if OSDetector.get_type() != OSType.WINDOWS:
            self.bar_widget.btn_toggle_mode.hide()
        else:
            self.bar_widget.btn_toggle_mode.show()

    def _measure_constant_bar_width(self):
        """Zmeria šírku layoutu pre Single aj Multi režim a vráti väčšiu z nich."""
        bar_layout = self.bar_widget.layout()
        root_layout = self.layout()

        was_updates_enabled = self.updatesEnabled()
        self.setUpdatesEnabled(False)
        try:
            # Uvoľníme prípadnú predchádzajúcu pevnú šírku (napr. pri zmene skinu)
            self.setMinimumWidth(0)
            self.setMaximumWidth(16777215)

            # 1. Meranie pre Single režim
            self._apply_mode_visibility('single')
            if bar_layout is not None:
                bar_layout.invalidate()
                bar_layout.activate()
            root_layout.invalidate()
            root_layout.activate()
            w_single = self.sizeHint().width()

            # 2. Meranie pre Multi režim (na Windows, kde je Multi povolený)
            w_multi = 0
            if OSDetector.get_type() == OSType.WINDOWS:
                self._apply_mode_visibility('multi')
                if bar_layout is not None:
                    bar_layout.invalidate()
                    bar_layout.activate()
                root_layout.invalidate()
                root_layout.activate()
                w_multi = self.sizeHint().width()

            # 3. Obnovenie viditeľnosti pre aktuálne aktívny režim
            self._apply_mode_visibility(self.core.app_mode)
            if bar_layout is not None:
                bar_layout.invalidate()
                bar_layout.activate()
            root_layout.invalidate()
            root_layout.activate()

            return int(max(w_single, w_multi))
        finally:
            self.setUpdatesEnabled(was_updates_enabled)

    def rebuild_ui(self):
        """Jednotná logika vykresľovania/zostavenia widgetu pri štarte a pri rebuilde (zmene témy)."""
        old_widget = getattr(self, 'bar_widget', None)
        was_pin_checked = old_widget.btn_pin.isChecked() if old_widget is not None else True

        # 1. Postavíme úplne nový bar_widget
        new_widget = QWidget()
        uic.loadUi(Paths.get_ui_file_path("widget.ui"), new_widget)

        # Pevná šírka oblasti textu a comboboxu, aby názov nikdy nerozťahoval lištu
        new_widget.lbl_info.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Preferred)
        new_widget.lbl_info.setFixedWidth(self.INFO_AREA_WIDTH)
        new_widget.lbl_info.installEventFilter(self)

        new_widget.combo_multi_group.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Preferred)
        new_widget.combo_multi_group.setFixedWidth(self.INFO_AREA_WIDTH)

        # 2. Vymeníme starý widget za nový priamo v layout-e MiniBaru
        if old_widget is not None:
            if hasattr(old_widget, 'lbl_info'):
                old_widget.lbl_info.removeEventFilter(self)
            self.layout().replaceWidget(old_widget, new_widget)
            old_widget.hide()
            old_widget.deleteLater()
        else:
            self.layout().addWidget(new_widget)

        self.bar_widget = new_widget
        self.bar_widget.show()

        # 2b. Polish/Show event pre aplikovanie štýlu (fonty, paddingy tlačidiel)
        self.bar_widget.ensurePolished()
        for child in self.bar_widget.findChildren(QWidget):
            child.ensurePolished()
        QApplication.processEvents()

        # 3. Znovu nastavíme jazyk, prepojíme signály a obnovíme stav UI
        self.apply_language()
        self.connect_bar_signals()
        self.bar_widget.btn_pin.setChecked(was_pin_checked)
        self.update_ui_for_mode()

        # 3b. Aplikujeme stav IDE tlačidla
        IDESettingsHandler.apply_ide_button_state(self.bar_widget.btn_vscode, self.core)

        # 4. Výpočet a zamknutie konštantnej šírky pre oba režimy (Single aj Multi)
        self._fixed_bar_width = self._measure_constant_bar_width()
        self.setFixedWidth(self._fixed_bar_width)

        self.layout().activate()
        self.adjustSize()
        QApplication.processEvents()

        # 4b. Orezanie textu podľa výslednej šírky lbl_info v pixeloch
        self.update_status()

        # 5. Zosúladenie šírky panelu nastavení, ak je otvorený
        if hasattr(self, 'settings_window') and self.settings_window and self.settings_window.isVisible():
            self.settings_window.setFixedWidth(self._fixed_bar_width)

    def on_skin_changed(self):
        """Vyvolá sa po zmene témy v Rýchlych nastaveniach / Manager okne."""
        self.rebuild_ui()

    def toggle_stay_on_top(self, checked):
        """Zapne alebo vypne 'Vždy na vrchu' PRE OBE OKNÁ ZÁROVEŇ."""
        if checked:
            self.setWindowFlags(self.windowFlags() | Qt.WindowType.WindowStaysOnTopHint)
        else:
            self.setWindowFlags(self.windowFlags() & ~Qt.WindowType.WindowStaysOnTopHint)
        self.show()

        settings_was_visible = self.settings_window.isVisible()

        if checked:
            self.settings_window.setWindowFlags(self.settings_window.windowFlags() | Qt.WindowType.WindowStaysOnTopHint)
        else:
            self.settings_window.setWindowFlags(self.settings_window.windowFlags() & ~Qt.WindowType.WindowStaysOnTopHint)

        if settings_was_visible:
            self.settings_window.show()

    def on_qs_vscode_user_changed(self):
        """Vyvolá sa, keď sa zmení profil v Rýchlych nastaveniach."""
        if hasattr(self, 'manager_window') and self.manager_window:
            self.manager_window.populate_vscode_users_combo()

            if hasattr(self.manager_window, 'vscode_user_window') and self.manager_window.vscode_user_window:
                self.manager_window.vscode_user_window.refresh_profiles_list()

    def connect_bar_signals(self):
        self.bar_widget.btn_play.clicked.connect(lambda: WidgetDispatcher.handle_play(self))
        self.bar_widget.btn_stop.clicked.connect(lambda: WidgetDispatcher.handle_stop(self))

        # --- PREPOJENIE TLAČIDLA IDE ---
        self.bar_widget.btn_vscode.clicked.connect(lambda: WidgetDispatcher.handle_vscode(self))

        self.bar_widget.btn_open_mgr.clicked.connect(lambda: OpenManagerHandler.run(self))
        self.bar_widget.btn_pin.toggled.connect(self.toggle_stay_on_top)
        self.bar_widget.btn_mgr.clicked.connect(self.toggle_settings)
        self.bar_widget.btn_close.clicked.connect(self.close)

        self.bar_widget.btn_toggle_mode.clicked.connect(self.toggle_app_mode)
        self.bar_widget.combo_multi_group.currentTextChanged.connect(self.on_multi_group_changed)

    def closeEvent(self, event):
        """Vyvolá sa pri zatvorení MiniBaru (krížikom)."""
        if hasattr(self, 'timer') and self.timer is not None and self.timer.isActive():
            self.timer.stop()

        QToolTip.hideText()
        if hasattr(self, 'bar_widget') and self.bar_widget is not None and hasattr(self.bar_widget, 'lbl_info'):
            self.bar_widget.lbl_info.removeEventFilter(self)

        WindowLocation.save_position(self, "widget_minibar")

        # Odhlásenie z odberu IDE signálu
        IDESettingsHandler.disconnect_ide_changed(self.on_ide_state_changed)

        if hasattr(self, 'settings_window') and self.settings_window:
            self.settings_window.close()

        if hasattr(self, 'manager_window') and self.manager_window:
            self.manager_window.close()

        QApplication.quit()
        event.accept()

    def toggle_app_mode(self):
        if OSDetector.get_type() != OSType.WINDOWS:
            self.core.app_mode = "single"
            self.core.save_config()
            return

        if self.core.app_mode == "single":
            self.core.app_mode = "multi"
        else:
            self.core.app_mode = "single"
        self.core.save_config()
        if self.core.app_mode == "multi":
            self.populate_multi_groups_combo()
        self.update_ui_for_mode()
        self.update_status()
        if self.manager_window:
            self.manager_window.config_changed.emit()

    def update_ui_for_mode(self):
        if OSDetector.get_type() != OSType.WINDOWS:
            self.core.app_mode = 'single'

        self._apply_mode_visibility(self.core.app_mode)

        if self.core.app_mode == 'multi':
            self.populate_multi_groups_combo()

    def populate_multi_groups_combo(self):
        self.bar_widget.combo_multi_group.blockSignals(True)
        self.bar_widget.combo_multi_group.clear()
        groups = list(self.core.multi_groups.keys())
        if not groups:
            self.bar_widget.combo_multi_group.addItem(LanguageManager.get("msg_no_groups", "Žiadne skupiny"))
        else:
            self.bar_widget.combo_multi_group.addItems(groups)

        current_group = self.core.active_multi_group
        if current_group in groups:
            self.bar_widget.combo_multi_group.setCurrentText(current_group)
        elif groups:
            self.bar_widget.combo_multi_group.setCurrentText(groups[0])
            self.on_multi_group_changed(groups[0])

        self.bar_widget.combo_multi_group.blockSignals(False)

    def on_multi_group_changed(self, group_name):
        if group_name and group_name in self.core.multi_groups and self.core.active_multi_group != group_name:
            self.core.active_multi_group = group_name
            self.core.save_config()
            self.update_status()

    def get_full_status_text(self):
        """Vráti PLNÝ text pre lbl_info (projekt + venv)."""
        proj = self.core.active_project or LanguageManager.get("msg_select_project", "Vyberte projekt")
        v_path = self.core.active_venv_path
        v_name = "---"
        if v_path and self.core.active_project:
            base_name = os.path.basename(v_path)
            prefix = f"{self.core.active_project}_"
            if base_name.startswith(prefix):
                v_name = base_name[len(prefix):]
            else:
                v_name = base_name
        return f"{proj} ({v_name})"

    def update_status(self):
        if not hasattr(self, 'bar_widget') or self.bar_widget is None:
            return

        if self.core.app_mode == 'multi':
            active_group_name = self.core.active_multi_group
            self.bar_widget.lbl_dot.setStyleSheet("color: #e74c3c;")
            tip_msg = LanguageManager.get(
                "tip_active_group",
                "Aktívna skupina: {0}"
            ).format(active_group_name)
            self.bar_widget.combo_multi_group.setToolTip(tip_msg)
            return

        # Uložíme pôvodný kompletný text ešte pred skrátením pre tooltip
        full_text = self.get_full_status_text()
        self._full_status_text = full_text

        avail_w = self.bar_widget.lbl_info.contentsRect().width()
        if avail_w <= 0:
            avail_w = self.INFO_AREA_WIDTH

        font_metrics = self.bar_widget.lbl_info.fontMetrics()
        elided_text = font_metrics.elidedText(full_text, Qt.TextElideMode.ElideMiddle, int(avail_w))
        self.bar_widget.lbl_info.setText(elided_text)
        self.bar_widget.lbl_info.setToolTip(full_text)

        v_path = self.core.active_venv_path
        exists = v_path and os.path.exists(v_path)
        color = "#2ecc71" if exists else "#e74c3c"
        self.bar_widget.lbl_dot.setStyleSheet(f"color: {color};")

    def on_language_changed(self, lang_code):
        LanguageManager.load_language(lang_code)
        self.apply_language()

        if self.settings_window:
            self.settings_window.retranslate_ui()

        if self.manager_window:
            self.manager_window.retranslate_ui()

        self.update_status()

    def apply_language(self, init=False):
        LanguageManager.translate_ui(self.bar_widget)
        self.bar_widget.btn_toggle_mode.setText("")

        if hasattr(self, 'settings_window') and self.settings_window and self.settings_window.isVisible():
            self.bar_widget.btn_mgr.setText("▼")
        else:
            self.bar_widget.btn_mgr.setText("⚙")

        self.bar_widget.btn_pin.setToolTip(LanguageManager.get("btn_pin_tooltip", "Stále navrchu"))
        self.bar_widget.btn_toggle_mode.setToolTip(LanguageManager.get("btn_toggle_mode_tooltip", "Prepnúť režim Single/Multi"))
        self.bar_widget.lbl_info.setText(LanguageManager.get("lbl_info", "Načítavam..."))

        IDESettingsHandler.apply_ide_button_state(self.bar_widget.btn_vscode, self.core)

        if self.core.app_mode == 'multi' and self.bar_widget.combo_multi_group.count() > 0:
            if not list(self.core.multi_groups.keys()):
                self.bar_widget.combo_multi_group.setItemText(0, LanguageManager.get("msg_no_groups", "Žiadne skupiny"))

    def get_position(self):
        pos = self.pos()
        return [pos.x(), pos.y()]

    def toggle_settings(self):
        """Vyroluje alebo skryje panel rýchlych nastavení. S nulovou medzerou (bezšvovo)."""
        if self.settings_window.isVisible():
            self.settings_window.hide()
            self.bar_widget.btn_mgr.setText("⚙")
            self.settings_offset = None
        else:
            self.settings_window.populate_panel()

            screen = QGuiApplication.screenAt(self.geometry().center()) or self.screen() or QGuiApplication.primaryScreen()
            screen_geo = screen.availableGeometry()
            bar_geo = self.geometry()

            # Skutočná plná výška obsahu
            ideal_h = self.settings_window.sizeHint().height()

            space_below = (screen_geo.y() + screen_geo.height()) - (bar_geo.y() + bar_geo.height())
            space_above = bar_geo.y() - screen_geo.y()

            if space_below >= ideal_h:
                # Plné zobrazenie pod MiniBarom bez posuvníka
                pos_y = bar_geo.y() + bar_geo.height()
                win_h = ideal_h
                needs_scroll = False
            elif space_above >= ideal_h:
                # Plné zobrazenie nad MiniBarom bez posuvníka
                pos_y = bar_geo.y() - ideal_h
                win_h = ideal_h
                needs_scroll = False
            else:
                # Malý monitor: nezmestí sa, výška sa prispôsobí a povolí sa posuvník
                needs_scroll = True
                if space_below >= space_above:
                    pos_y = bar_geo.y() + bar_geo.height()
                    win_h = max(150, space_below - 5)
                else:
                    win_h = max(150, space_above - 5)
                    pos_y = bar_geo.y() - win_h

            if hasattr(self.settings_window, 'scroll_area'):
                if needs_scroll:
                    self.settings_window.scroll_area.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
                else:
                    self.settings_window.scroll_area.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

            self.settings_window.setFixedHeight(win_h)

            settings_pos = self.pos()
            settings_pos.setY(pos_y)

            self.settings_window.move(settings_pos)
            target_w = self._fixed_bar_width if self._fixed_bar_width else bar_geo.width()
            self.settings_window.setFixedWidth(target_w)
            self.settings_window.show()
            self.bar_widget.btn_mgr.setText("▼")

            self.settings_offset = self.settings_window.pos() - self.pos()

    def moveEvent(self, event):
        super().moveEvent(event)
        if getattr(self, "_in_move_sync", False):
            return
        if getattr(self, "settings_offset", None) is not None and hasattr(self, "settings_window") and self.settings_window.isVisible():
            target_pos = self.pos() + self.settings_offset
            self.settings_window.move(target_pos)

            # KĽÚČOVÉ PRE LINUX:
            # Ak správca okien zastavil settings_window na doraze (actual_y != target_y),
            # MiniBar sa okamžite zosúladí a nepodbehne za/pod Quick okno!
            actual_y = self.settings_window.y()
            if actual_y != target_pos.y():
                corrected_y = actual_y - self.settings_offset.y()
                if self.y() != corrected_y:
                    self._in_move_sync = True
                    try:
                        self.move(self.x(), corrected_y)
                    finally:
                        self._in_move_sync = False

    def mousePressEvent(self, event):
        WindowLocation.drag_press(self, event)

    def mouseMoveEvent(self, event):
        WindowLocation.drag_move(self, event)

    def mouseReleaseEvent(self, event):
        WindowLocation.drag_release(self, event)

    def on_config_changed(self):
        """Vyvolá sa, ak sa zmení hlavná konfigurácia napr. zo Správcu."""
        if self.core.app_mode == 'multi':
            self.populate_multi_groups_combo()
        self.update_status()

        IDESettingsHandler.apply_ide_button_state(self.bar_widget.btn_vscode, self.core)

        if hasattr(self, 'settings_window') and self.settings_window:
            self.settings_window.populate_vscode_users_combo()

            if self.settings_window.isVisible():
                self.settings_window.populate_panel()

            if self.core.active_venv_path:
                from core.logic.sluzby.local_packages_sync import LocalPackagesSyncService
                LocalPackagesSyncService.sync_venv_to_vscode(self.core, self.core.active_venv_path)