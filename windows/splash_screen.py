"""
Súbor: windows/splash_screen.py
Úvodná obrazovka (Splash Screen) aplikácie VenvHub Pro.
Číta verziu z assets/about.json cez AboutLogic a preklady cez LanguageBridge.
"""

import os
from PyQt6.QtWidgets import QWidget, QVBoxLayout, QLabel, QProgressBar, QApplication
from PyQt6.QtCore import Qt, QSize, pyqtSlot
from PyQt6.QtGui import QIcon, QFont

from core._path import Paths
from core.logic.sluzby.about_logic import AboutLogic
from core.logic.sluzby.language_bridge import LanguageBridge


class SplashScreen(QWidget):
    """Bezrámové úvodné okno s logom, verziou a indikátorom načítavania."""

    def __init__(self):
        super().__init__()

        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint |
            Qt.WindowType.SplashScreen |
            Qt.WindowType.WindowStaysOnTopHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setObjectName("SplashScreen")

        self.setFixedSize(480, 280)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(30, 30, 30, 25)
        layout.setSpacing(12)

        # 1. LOGO
        self.lbl_logo = QLabel(self)
        self.lbl_logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._load_app_logo()
        layout.addWidget(self.lbl_logo)

        # 2. TITULOK A VERZIA (z assets/about.json cez AboutLogic)
        version = AboutLogic.get_app_version()
        self.lbl_title = QLabel(f"VenvHub Pro  v{version}", self)
        self.lbl_title.setObjectName("lbl_splash_title")
        self.lbl_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title_font = QFont("Segoe UI", 16, QFont.Weight.Bold)
        self.lbl_title.setFont(title_font)
        layout.addWidget(self.lbl_title)

        layout.addStretch()

        # 3. TEXT AKTIVITY (preložený cez LanguageBridge)
        initial_text = LanguageBridge.translate("splash_starting", "Spúšťam systém...")
        self.lbl_status = QLabel(initial_text, self)
        self.lbl_status.setObjectName("lbl_splash_status")
        self.lbl_status.setAlignment(Qt.AlignmentFlag.AlignCenter)
        status_font = QFont("Segoe UI", 10)
        self.lbl_status.setFont(status_font)
        layout.addWidget(self.lbl_status)

        # 4. PROGRESS BAR
        self.progress_bar = QProgressBar(self)
        self.progress_bar.setObjectName("splash_progress_bar")
        self.progress_bar.setFixedHeight(8)
        self.progress_bar.setTextVisible(False)
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(5)
        layout.addWidget(self.progress_bar)

        self._center_on_screen()

    def _load_app_logo(self):
        candidates = [
            Paths.get_icon_path("app.ico"),
            os.path.join(Paths.get_themes_dir(), "icon", "app.ico"),
            Paths.get_app_icon_path()
        ]
        for path in candidates:
            if os.path.exists(path):
                icon = QIcon(path)
                pixmap = icon.pixmap(QSize(64, 64))
                if not pixmap.isNull():
                    self.lbl_logo.setPixmap(pixmap)
                    return
        self.lbl_logo.hide()

    def _center_on_screen(self):
        screen = QApplication.primaryScreen()
        if screen:
            geo = screen.availableGeometry()
            x = (geo.width() - self.width()) // 2
            y = (geo.height() - self.height()) // 2
            self.move(x, y)

    @pyqtSlot(str, int)
    def set_progress(self, message: str, percent: int):
        """Bezpečne aktualizuje text a percentá na hlavnom Qt vlákne."""
        self.lbl_status.setText(message)
        self.progress_bar.setValue(percent)
        self.repaint()