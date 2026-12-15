# -*- coding: utf-8 -*-
#-------------------------------------------------------------------------------
# Súbor: core/logic/sluzby/audit/pdf_audit_worker.py
# Asynchrónny QThread pracovník pre zber dát a prípravu HTML PDF auditu.
# Žije čisto v jadre (core/), úplne mimo GUI okien.
#-------------------------------------------------------------------------------

from typing import Any, Optional
from PyQt6.QtCore import QThread, pyqtSignal

from core.logic.sluzby.audit.audit_state import (
    PdfAuditEvent,
    PdfAuditState,
    PdfAuditTemplate,
)
from core.logic.sluzby.audit.pdf_audit import PdfAuditService


class PdfAuditWorker(QThread):
    """
    Vykonáva zber dát cez PackagesInfoService a prípravu HTML na vedľajšom vlákne.
    Emituje výhradne PdfAuditEvent objekty a pripravený payload pre render na hlavnom vlákne.
    """
    event_signal = pyqtSignal(object)       # PdfAuditEvent
    log_signal = pyqtSignal(str)            # textový riadok do logu
    payload_ready = pyqtSignal(dict)        # pripravený HTML + stylesheet payload
    failed_signal = pyqtSignal(object)      # PdfAuditEvent (chyba alebo zrušenie)

    def __init__(
        self,
        venv_path: str,
        output_pdf_path: str,
        core: Optional[Any] = None,
        template: PdfAuditTemplate = PdfAuditTemplate.STANDARD,
        parent=None,
    ):
        super().__init__(parent)
        self.venv_path = venv_path
        self.output_pdf_path = output_pdf_path
        self.core = core
        self.template = template
        self._is_cancelled = False

    def cancel(self) -> None:
        self._is_cancelled = True

    def run(self) -> None:
        def _on_event(ev: PdfAuditEvent) -> None:
            self.event_signal.emit(ev)
            self.log_signal.emit(ev.message)

        try:
            payload, last_ev = PdfAuditService.prepare_render_payload(
                venv_path=self.venv_path,
                output_pdf_path=self.output_pdf_path,
                core=self.core,
                template=self.template,
                event_callback=_on_event,
                log_callback=self.log_signal.emit,
                is_cancelled_fn=lambda: self._is_cancelled,
            )

            if payload is None:
                self.failed_signal.emit(last_ev)
                return

            self.payload_ready.emit(payload)

        except Exception as e:
            err_ev = PdfAuditService.emit_event(
                PdfAuditState.DATA_ERROR,
                event_callback=_on_event,
                progress_pct=100,
                err=str(e),
            )
            self.failed_signal.emit(err_ev)