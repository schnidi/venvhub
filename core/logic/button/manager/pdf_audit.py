# -*- coding: utf-8 -*-
#-------------------------------------------------------------------------------
# Súbor: core/logic/button/manager/pdf_audit.py
# Akčný handler pre generovanie PDF auditu z kontextového menu.
# Všetky správy a stavy idú z audit_state.py cez PdfAuditWorker / DialogBridge.
#-------------------------------------------------------------------------------

import os
from datetime import datetime
from PyQt6.QtCore import Qt, QUrl
from PyQt6.QtGui import QDesktopServices
from PyQt6.QtWidgets import QFileDialog, QMessageBox

from core._path import Paths
from core.core_bridge import CoreBridge
from core.logic.sluzby.audit.audit_state import (
    PdfAuditEvent,
    PdfAuditState,
    PdfAuditTemplate,
)
from core.logic.sluzby.audit.pdf_audit import PdfAuditService
from core.logic.sluzby.audit.pdf_audit_worker import PdfAuditWorker
from core.logic.sluzby.dialog_bridge import DialogBridge
from core.logic.sluzby.language_bridge import LanguageBridge


class PdfAuditHandler:
    """Spúšťač generovania PDF auditu pre zvolený venv."""

    _worker: PdfAuditWorker | None = None

    @classmethod
    def run(
        cls,
        parent,
        core,
        venv_path: str,
        template: PdfAuditTemplate = PdfAuditTemplate.STANDARD,
    ) -> None:
        if cls._worker is not None and cls._worker.isRunning():
            DialogBridge.warning(
                parent,
                LanguageBridge.translate("audit_pdf_dlg_warn_title", "Upozornenie"),
                LanguageBridge.translate("audit_pdf_msg_running", "Generovanie PDF auditu už prebieha."),
            )
            return

        if not venv_path or not os.path.exists(venv_path):
            DialogBridge.warning(
                parent,
                LanguageBridge.translate("audit_pdf_dlg_err_title", "Chyba"),
                LanguageBridge.translate("audit_pdf_msg_select_venv", "Najprv vyberte platné virtuálne prostredie."),
            )
            return

        if not CoreBridge.verify_venv_access(venv_path):
            DialogBridge.show_portability_blocked(parent, os.path.basename(venv_path))
            return

        venv_name = os.path.basename(venv_path)
        timestamp = datetime.now().strftime("%Y%m%d_%H%M")
        default_filename = f"{venv_name}_audit_{timestamp}.pdf"

        projects_root = getattr(core, "projects_root", "") if core else ""
        active_project = getattr(core, "active_project", "") if core else ""
        if projects_root and active_project:
            base_dir = Paths.get_project_path(projects_root, active_project)
        else:
            base_dir = os.path.dirname(venv_path)

        default_path = os.path.join(base_dir, default_filename)
        output_path, _ = QFileDialog.getSaveFileName(
            parent,
            LanguageBridge.translate("audit_pdf_dlg_save_title", "Uložiť PDF Audit prostredia"),
            default_path,
            LanguageBridge.translate("audit_pdf_dlg_save_filter", "PDF súbory (*.pdf)"),
        )
        if not output_path:
            return

        if not output_path.lower().endswith(".pdf"):
            output_path += ".pdf"

        progress_dialog = DialogBridge.progress_dialog(parent)
        progress_dialog.setWindowTitle(
            LanguageBridge.translate("audit_pdf_dlg_progress_title", "Generovanie PDF auditu")
        )
        progress_dialog.set_message(
            LanguageBridge.translate("audit_pdf_dlg_progress_init", "Pripravujem audit prostredia: {name}...").format(
                name=venv_name
            )
        )
        progress_dialog.set_progress_mode(indeterminate=False)
        progress_dialog.enable_cancel_button()

        worker = PdfAuditWorker(
            venv_path=venv_path,
            output_pdf_path=output_path,
            core=core,
            template=template,
        )
        cls._worker = worker

        def _on_event(ev: PdfAuditEvent) -> None:
            progress_dialog.set_message(ev.message)
            if ev.progress_pct is not None:
                progress_dialog.set_progress_value(ev.progress_pct)

        def _on_failed(ev: PdfAuditEvent) -> None:
            if ev.state == PdfAuditState.CANCELLED:
                progress_dialog.reject()
                return
            progress_dialog.reject()
            DialogBridge.critical(
                parent,
                LanguageBridge.translate("audit_pdf_dlg_err_title", "Chyba"),
                ev.message,
            )

        def _on_payload_ready(payload: dict) -> None:
            result = PdfAuditService.render_payload(payload, event_callback=_on_event)
            progress_dialog.accept()

            if result.is_success:
                reply = DialogBridge.question(
                    parent,
                    LanguageBridge.translate("audit_pdf_dlg_success_title", "PDF Audit dokončený"),
                    LanguageBridge.translate(
                        "audit_pdf_msg_success_open",
                        "{msg}\n\nChcete vygenerovaný PDF súbor teraz otvoriť?",
                    ).format(msg=result.message),
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                )
                if reply == QMessageBox.StandardButton.Yes:
                    QDesktopServices.openUrl(QUrl.fromLocalFile(result.output_path))
            else:
                DialogBridge.critical(
                    parent,
                    LanguageBridge.translate("audit_pdf_dlg_err_title", "Chyba"),
                    result.message,
                )

        def _cleanup_worker() -> None:
            if cls._worker is worker:
                cls._worker = None
            worker.deleteLater()

        worker.event_signal.connect(_on_event, Qt.ConnectionType.QueuedConnection)
        worker.log_signal.connect(progress_dialog.add_log_message, Qt.ConnectionType.QueuedConnection)
        worker.failed_signal.connect(_on_failed, Qt.ConnectionType.QueuedConnection)
        worker.payload_ready.connect(_on_payload_ready, Qt.ConnectionType.QueuedConnection)
        progress_dialog.cancelled.connect(worker.cancel)
        worker.finished.connect(_cleanup_worker)

        worker.start()
        progress_dialog.exec()