"""
Súbor: windows/custom_title_bar.py
Univerzálna titulková lišta, ktorú používajú okná v aplikácii.
"""

import os
import weakref
from PyQt6.QtWidgets import QWidget
from PyQt6 import uic
from PyQt6.QtCore import Qt, QSize, QUrl
from PyQt6.QtGui import QIcon, QDesktopServices

from core._path import Paths
from core.logic.sluzby.about_logic import AboutLogic
from core.logic.sluzby.github_update import GitHubUpdate
from core.logic.language_manager import LanguageManager
from core.logic.sluzby.windows_location import WindowLocation


class CustomTitleBar(QWidget):
    """Univerzálna titulková lišta, ktorú používajú okná v aplikácii."""

    def __init__(self, parent):
        super().__init__(parent)
        self._parent_ref = weakref.ref(parent) if parent is not None else None
        self._is_destroyed = False

        uic.loadUi(Paths.get_ui_file_path("custom_title_bar.ui"), self)
        self.lbl_icon.setScaledContents(False)

        if parent is not None:
            WindowLocation.guard(parent)

        if hasattr(self, "btn_update_github"):
            self.btn_update_github.hide()

        self.connect_signals()
        self.setup_from_parent()

        if parent is not None and hasattr(parent, "windowTitleChanged"):
            parent.windowTitleChanged.connect(self._on_parent_title_changed)

        self.refresh_update_button()

        # Použitie weakref pre globálny signál jazyka + stráženie jednorazového odpojenia
        self_ref = weakref.ref(self)
        lang_disconnected = [False]

        def _disconnect_lang():
            if not lang_disconnected[0]:
                lang_disconnected[0] = True
                LanguageManager.disconnect_language_changed(_on_language_changed)

        def _on_language_changed(lang_code: str = None):
            bar = self_ref()
            if bar is None or bar._is_destroyed:
                _disconnect_lang()
                return
            try:
                bar.retranslate_ui(lang_code)
            except RuntimeError:
                bar._is_destroyed = True
                _disconnect_lang()

        self._disconnect_lang_fn = _disconnect_lang
        LanguageManager.connect_language_changed(_on_language_changed)

        def _on_destroyed(*_args):
            _disconnect_lang()

        self.destroyed.connect(_on_destroyed)

    @property
    def parent_window(self):
        return self._parent_ref() if self._parent_ref is not None else None

    def cleanup(self):
        """Bezpečne odpojí signály pri zatváraní okna."""
        if self._is_destroyed:
            return
        self._is_destroyed = True

        disconnect_fn = getattr(self, "_disconnect_lang_fn", None)
        if disconnect_fn is not None:
            disconnect_fn()

        parent = self.parent_window
        if parent is not None and hasattr(parent, "windowTitleChanged"):
            try:
                parent.windowTitleChanged.disconnect(self._on_parent_title_changed)
            except (TypeError, RuntimeError):
                pass

    def _on_parent_title_changed(self, title: str):
        if self._is_destroyed:
            return
        try:
            self.lbl_title.setText(title)
        except RuntimeError:
            self._is_destroyed = True

    def connect_signals(self):
        """Prepojenie tlačidiel lišty s funkciami rodičovského okna bez cyklických väzieb."""
        self.btn_minimize.clicked.connect(self._on_minimize_clicked)
        self.btn_maximize.clicked.connect(self.toggle_maximize_restore)
        self.btn_close.clicked.connect(self._on_close_clicked)
        self.btn_about.clicked.connect(self.show_about_dialog)

        if hasattr(self, "btn_update_github"):
            self.btn_update_github.clicked.connect(self.open_update_url)

    def _on_minimize_clicked(self):
        parent = self.parent_window
        if parent is not None and not self._is_destroyed:
            parent.showMinimized()

    def _on_close_clicked(self):
        parent = self.parent_window
        if parent is not None and not self._is_destroyed:
            parent.close()

    def set_title(self, text: str):
        """Priame manuálne nastavenie textu do lišty."""
        if not self._is_destroyed:
            self.lbl_title.setText(text)

    def setup_from_parent(self):
        """Prevezme titulok a ikony pre panel z rodičovského okna."""
        if self._is_destroyed:
            return
        parent = self.parent_window
        if parent is not None and parent.windowTitle():
            self.lbl_title.setText(parent.windowTitle())

        icon_path = Paths.get_icon_path("app.ico")
        if os.path.exists(icon_path):
            icon = QIcon(icon_path)
            size = 30
            self.lbl_icon.setFixedSize(size, size)
            smooth_pixmap = icon.pixmap(size, size)
            self.lbl_icon.setPixmap(smooth_pixmap)
        else:
            self.lbl_icon.hide()

        about_icon_path = Paths.get_icon_path("about.svg")
        if os.path.exists(about_icon_path) and hasattr(self, "btn_about"):
            self.btn_about.setIcon(QIcon(about_icon_path))
            self.btn_about.setIconSize(QSize(18, 18))

    def retranslate_ui(self, lang_code: str = None):
        """Znovu nastaví preložiteľné texty titulkovej lišty po zmene jazyka."""
        if self._is_destroyed:
            return

        LanguageManager.translate_ui(self)

        parent = self.parent_window
        if parent is not None and parent.windowTitle():
            self.lbl_title.setText(parent.windowTitle())

        self.refresh_update_button()

    def refresh_update_button(self):
        """Prečíta stav aktualizácie priamo z pamäte (GitHubUpdate) a nastaví UI."""
        if self._is_destroyed or not hasattr(self, "btn_update_github"):
            return

        has_update = GitHubUpdate.get_status()
        if has_update:
            self.btn_update_github.show()
        else:
            self.btn_update_github.hide()

    def open_update_url(self):
        """Otvorí webovú stránku projektu v predvolenom prehliadači."""
        if self._is_destroyed:
            return
        url_str = GitHubUpdate.get_download_url()
        QDesktopServices.openUrl(QUrl(url_str))

    def show_about_dialog(self):
        if self._is_destroyed:
            return
        parent = self.parent_window
        if parent is not None:
            AboutLogic.show_about_dialog(parent)

    def toggle_maximize_restore(self):
        if self._is_destroyed:
            return
        parent = self.parent_window
        if parent is None:
            return
        if parent.isMaximized():
            parent.showNormal()
            self.btn_maximize.setText("🗖")
        else:
            parent.showMaximized()
            self.btn_maximize.setText("🗗")

    def mousePressEvent(self, event):
        if not self._is_destroyed:
            WindowLocation.drag_press(self, event)

    def mouseMoveEvent(self, event):
        if not self._is_destroyed:
            WindowLocation.drag_move(self, event)

    def mouseReleaseEvent(self, event):
        if not self._is_destroyed:
            WindowLocation.drag_release(self, event)

    def mouseDoubleClickEvent(self, event):
        if not self._is_destroyed and event.button() == Qt.MouseButton.LeftButton:
            self.toggle_maximize_restore()