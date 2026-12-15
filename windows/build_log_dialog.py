#----------------------------------------
# Súbor: windows/build_log_dialog.py
# 100 % riadené externým QSS (0 inline štýlov).
#----------------------------------------

from PyQt6.QtWidgets import QDialog, QVBoxLayout, QTextEdit, QPushButton, QLabel, QWidget
from PyQt6.QtCore import Qt
from core.logic.py_installer.worker import PyInstallerWorker
from core.logic.language_manager import LanguageManager

# Import našej titulkovej lišty
from windows.custom_title_bar import CustomTitleBar


class BuildLogDialog(QDialog):
    def __init__(self, parent, command_list, project_path):
        super().__init__(parent)
        self.command_list = command_list
        self.project_path = project_path  # Uloženie cesty k projektu
        
        self.setWindowTitle(LanguageManager.get("title_build_log", "PyInstaller Build Log"))
        self.resize(700, 500)
        self.setObjectName("BuildLogDialog")
        
        # 1. Zrušíme štandardný Windows rám
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Dialog)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        
        # 2. Hlavný layout okna bez okrajov pre titulkovú lištu
        self.main_layout = QVBoxLayout(self)
        self.main_layout.setContentsMargins(1, 1, 1, 1)
        self.main_layout.setSpacing(0)
        
        # 3. Vložíme našu Custom Title Bar a skryjeme nepotrebné tlačidlá
        self.title_bar = CustomTitleBar(self)
        self.title_bar.setObjectName("build_title_bar")
        self.title_bar.btn_minimize.hide()
        self.title_bar.btn_maximize.hide()
        self.title_bar.btn_about.hide()
        self.main_layout.addWidget(self.title_bar)
        
        # 4. Vnútorný kontajner s okrajmi pre samotný obsah logu
        self.content_widget = QWidget()
        self.content_widget.setObjectName("build_content_widget")
        layout = QVBoxLayout(self.content_widget)
        layout.setContentsMargins(15, 15, 15, 15)
        layout.setSpacing(10)
        
        # Info Label (štýlovaný cez #lbl_build_status a property build_status)
        self.lbl_status = QLabel(LanguageManager.get("lbl_build_running", "Prebieha Build..."), self)
        self.lbl_status.setObjectName("lbl_build_status")
        self._set_status_property("running")
        layout.addWidget(self.lbl_status)

        # Log Console (štýlovaná cez #txt_build_log)
        self.text_log = QTextEdit(self)
        self.text_log.setObjectName("txt_build_log")
        self.text_log.setReadOnly(True)
        layout.addWidget(self.text_log)

        # Close/Cancel Button
        self.btn_close = QPushButton(LanguageManager.get("btn_cancel_or_close", "Zrušiť / Zavrieť"), self)
        self.btn_close.setObjectName("btn_build_close")
        self.btn_close.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_close.clicked.connect(self.on_close_click)
        layout.addWidget(self.btn_close)
        
        # Pridáme vnútorný kontajner do hlavného layoutu pod lištu
        self.main_layout.addWidget(self.content_widget)

        # Worker
        self.worker = PyInstallerWorker(self.command_list, self.project_path)
        self.worker.log_signal.connect(self.append_log)
        self.worker.finished_signal.connect(self.on_finished)
        
        # Štart
        self.worker.start()

    def _set_status_property(self, status: str):
        """Nastaví dynamickú vlastnosť pre QSS selektory a obnoví štýl."""
        self.lbl_status.setProperty("build_status", status)
        self.lbl_status.style().unpolish(self.lbl_status)
        self.lbl_status.style().polish(self.lbl_status)

    def append_log(self, text):
        self.text_log.append(text)
        sb = self.text_log.verticalScrollBar()
        sb.setValue(sb.maximum())

    def on_finished(self, success):
        if success:
            self.lbl_status.setText(LanguageManager.get("lbl_build_done", "✅ HOTOVO - ÚSPEŠNÉ"))
            self._set_status_property("success")
        else:
            self.lbl_status.setText(LanguageManager.get("lbl_build_failed", "❌ CHYBA - NEÚSPEŠNÉ"))
            self._set_status_property("error")
        
        self.btn_close.setText(LanguageManager.get("btn_close_dialog", "Zavrieť"))

    def on_close_click(self):
        if self.worker.isRunning():
            self.worker.kill()
            self.text_log.append("\n" + LanguageManager.get("msg_build_interrupted", "--- PROCES BOL PRERUŠENÝ POUŽÍVATEĽOM ---"))
        self.accept()