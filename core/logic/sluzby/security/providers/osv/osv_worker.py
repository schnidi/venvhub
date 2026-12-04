#----------------------------------------------------
# Súbor: core/logic/sluzby/security/osv/osv_worker.py
# QThread pracovník pre beh auditu na pozadí.
# Chráni GUI pred zamrznutím.
#----------------------------------------------------

from PyQt6.QtCore import QThread, pyqtSignal

# RELATÍVNE IMPORTY S BODKOU:
from .osv_scanner import OSVScanner
from .osv_models import ScanReport


class OSVScanWorker(QThread):
    """
    Asynchrónny worker emitujúci signály pre pasívne UI.
    Vracia čistý slovník pre maximálne oddelenie od grafiky.
    """
    progress_msg = pyqtSignal(str)
    # finished_signal vracia čistý slovník: ScanReport.to_dict()
    finished_signal = pyqtSignal(dict)

    def __init__(self, core, venv_path: str, parent=None):
        super().__init__(parent)
        self.core = core
        self.venv_path = venv_path

    def run(self):
        # Spustenie auditu na pozadí s posielaním správ do logu
        report: ScanReport = OSVScanner.run_audit(
            core=self.core,
            venv_path=self.venv_path,
            progress_callback=self.progress_msg.emit
        )

        # Emitujeme čistý stavový slovník pre bezpečný a jednoduchý odber v GUI
        self.finished_signal.emit(report.to_dict())