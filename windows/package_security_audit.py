#----------------------------------------------------
# Súbor: windows/package_security_audit.py
# Bezrámové okno bezpečnostného auditu (Tree View so Splitterom).
# 100 % riadené externým QSS (0 inline štýlov, 0 hardcoded farieb).
# 100 % textov cez LanguageBridge.
#----------------------------------------------------

import os
import re
from typing import Any
from PyQt6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QLineEdit, QTreeWidget, QTreeWidgetItem, QSplitter,
    QTextEdit, QComboBox, QButtonGroup, QHeaderView, QWidget,
    QSizePolicy, QMessageBox
)
from PyQt6.QtCore import Qt, pyqtSlot, QThread, pyqtSignal

from core.logic.sluzby.language_bridge import LanguageBridge
from windows.custom_title_bar import CustomTitleBar
from windows.custom_message_box import CustomMessageBox
from core.logic.sluzby.windows_location import WindowLocation

from core.logic.sluzby.security.security_worker import SecurityScanWorker
from core.logic.sluzby.venv.pack_inst_unis import PackageOperationsService
from core.core_states import PackageOperationStatus


def _tr(key: str, default: str, **kwargs) -> str:
    """Interná pomocná funkcia volajúca výhradne LanguageBridge.translate."""
    val = LanguageBridge.translate(key, default)
    if kwargs:
        try:
            return val.format(**kwargs)
        except Exception:
            pass
    return val


def _parse_semver(v_str: str):
    """Pomocná funkcia pre správne matematické zotriedenie verzií."""
    try:
        from packaging.version import parse
        return parse(v_str)
    except Exception:
        parts = re.findall(r'\d+', str(v_str))
        return tuple(map(int, parts)) if parts else (0,)


# =============================================================================
# WORKER A VYSKAKOVACIE OKNO SO ŽIVÝM LOGOM
# =============================================================================

class _QuickFixWorker(QThread):
    """Asynchrónny inštalátor streamujúci každý riadok výstupu cez signál."""
    log_line = pyqtSignal(str)
    finished_status = pyqtSignal(object)

    def __init__(self, core, venv_path: str, target_spec: str, parent=None):
        super().__init__(parent)
        self.core = core
        self.venv_path = venv_path
        self.target_spec = target_spec

    def run(self):
        status = PackageOperationsService.install_packages(
            core=self.core,
            venv_path=self.venv_path,
            packages=[self.target_spec],
            log_callback=self.log_line.emit
        )
        self.finished_status.emit(status)


class SecurityFixLogDialog(QDialog):
    """
    Bezrámové vyskakovacie okno zobrazujúce živý priebeh inštalácie (pip + apt log).
    Plne štylovateľné cez QSS ID #SecurityFixLogDialog.
    """
    def __init__(self, parent, core, venv_path: str, target_spec: str):
        super().__init__(parent)
        self.core = core
        self.venv_path = venv_path
        self.target_spec = target_spec
        self.result_status = PackageOperationStatus.ERROR

        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Dialog)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setObjectName("SecurityFixLogDialog")
        self.resize(750, 480)

        self.main_layout = QVBoxLayout(self)
        self.main_layout.setContentsMargins(1, 1, 1, 1)
        self.main_layout.setSpacing(0)

        # Titulková lišta
        self.title_bar = CustomTitleBar(self)
        self.title_bar.setFixedHeight(35)
        self.title_bar.lbl_title.setText(_tr("sec_log_win_title", "Priebeh inštalácie opravy"))
        self.title_bar.btn_minimize.hide()
        self.title_bar.btn_maximize.hide()
        self.title_bar.btn_about.hide()
        self.main_layout.addWidget(self.title_bar)

        # Obsah
        content_widget = QWidget()
        content_layout = QVBoxLayout(content_widget)
        content_layout.setContentsMargins(15, 12, 15, 15)
        content_layout.setSpacing(10)

        self.lbl_target = QLabel(_tr("sec_log_header", "📦 Inštalácia opravného balíčka: {target}", target=target_spec))
        content_layout.addWidget(self.lbl_target)

        # Konzolový výstup (štýlovaný cez QSS QTextEdit)
        self.txt_log = QTextEdit()
        self.txt_log.setReadOnly(True)
        content_layout.addWidget(self.txt_log, 1)

        # Spodná lišta
        bottom_bar = QHBoxLayout()
        self.lbl_status = QLabel(_tr("sec_log_running", "⏳ Prebieha inštalácia, čakajte prosím..."))
        bottom_bar.addWidget(self.lbl_status)
        bottom_bar.addStretch()

        self.btn_close = QPushButton(_tr("btn_close_dialog", "Zavrieť"))
        self.btn_close.setEnabled(False)
        self.btn_close.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_close.clicked.connect(self.accept)
        bottom_bar.addWidget(self.btn_close)

        content_layout.addLayout(bottom_bar)
        self.main_layout.addWidget(content_widget, 1)

        self.worker = _QuickFixWorker(self.core, self.venv_path, self.target_spec, parent=self)
        self.worker.log_line.connect(self._append_log)
        self.worker.finished_status.connect(self._on_worker_finished)
        self.worker.start()

    @pyqtSlot(str)
    def _append_log(self, text: str):
        self.txt_log.append(text)
        self.txt_log.ensureCursorVisible()

    @pyqtSlot(object)
    def _on_worker_finished(self, status: PackageOperationStatus):
        self.result_status = status
        self.btn_close.setEnabled(True)

        if status == PackageOperationStatus.SUCCESS:
            self.lbl_status.setText(_tr("sec_log_done_success", "✅ Inštalácia bola úspešne dokončená."))
        else:
            self.lbl_status.setText(_tr("sec_log_done_error", "❌ Inštalácia zlyhala. Skontrolujte log vyššie."))


# =============================================================================
# HLAVNÉ OKNO AUDITU
# =============================================================================

class PackageSecurityAuditDialog(QDialog):
    """
    Moderné rozbaľovacie okno bezpečnostného auditu.
    Strom vľavo, detail zraniteľnosti s výberom verzií vpravo.
    Plne riadené témami cez externé QSS.
    """

    def __init__(self, parent, core, venv_path: str):
        super().__init__(parent)
        self.core = core
        self.venv_path = venv_path
        self.venv_name = os.path.basename(venv_path) if venv_path else "---"

        if LanguageBridge._provider is None and self.core:
            lang_mgr = getattr(self.core, "language_manager", None) or getattr(self.core, "lang_manager", None)
            if lang_mgr:
                LanguageBridge.register_provider(lang_mgr)

        self.scan_worker = None
        self.master_report = None
        self.current_filter = "ALL"
        self._current_selected_pkg = None

        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Dialog)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setObjectName("PackageSecurityAuditDialog")
        self.resize(1180, 720)
        self.setMinimumSize(950, 520)

        self.main_layout = QVBoxLayout(self)
        self.main_layout.setContentsMargins(1, 1, 1, 1)
        self.main_layout.setSpacing(0)

        # 1. Custom Title Bar
        self.title_bar = CustomTitleBar(self)
        self.title_bar.setFixedHeight(35)
        self.title_bar.btn_minimize.show()
        self.title_bar.btn_maximize.show()
        self.title_bar.btn_about.hide()
        self.main_layout.addWidget(self.title_bar, 0)

        # 2. Obsahový kontajner
        self.content_widget = QWidget()
        self.content_layout = QVBoxLayout(self.content_widget)
        self.content_layout.setContentsMargins(15, 12, 15, 15)
        self.content_layout.setSpacing(10)
        self.main_layout.addWidget(self.content_widget, 1)

        self._build_ui()
        self._connect_signals()
        self.retranslate_ui()

        LanguageBridge.connect_language_changed(self.retranslate_ui)

        WindowLocation.restore_position(self, "package_security_audit_dialog")
        self.start_scan()

    def closeEvent(self, event):
        LanguageBridge.disconnect_language_changed(self.retranslate_ui)
        WindowLocation.save_position(self, "package_security_audit_dialog")

        # Ukončíme bežiaci audit na pozadí, ak okno zatvoríš počas skenovania
        if self.scan_worker and self.scan_worker.isRunning():
            self.scan_worker.quit()
            self.scan_worker.wait(1000)

        event.accept()

    def _build_ui(self):
        # --- HORNÁ LIŠTA: Filtre + Akcie ---
        self.top_bar = QHBoxLayout()
        self.top_bar.setSpacing(6)

        self.btn_group_filter = QButtonGroup(self)
        self.btn_group_filter.setExclusive(True)

        self.btn_filter_all = QPushButton()
        self.btn_filter_vuln = QPushButton()
        self.btn_filter_safe = QPushButton()

        filter_buttons = [
            (self.btn_filter_all, "ALL"),
            (self.btn_filter_vuln, "VULN"),
            (self.btn_filter_safe, "SAFE")
        ]

        for btn, f_code in filter_buttons:
            btn.setCheckable(True)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setProperty("filter_code", f_code)
            btn.setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
            self.btn_group_filter.addButton(btn)
            self.top_bar.addWidget(btn)

        self.btn_filter_all.setChecked(True)
        self.top_bar.addStretch()

        self.btn_rescan = QPushButton()
        self.btn_rescan.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_rescan.setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
        self.top_bar.addWidget(self.btn_rescan)

        self.content_layout.addLayout(self.top_bar)

        # --- LIŠTA VYHĽADÁVANIA A ROZBAĽOVANIA ---
        search_bar = QHBoxLayout()
        search_bar.setSpacing(8)

        self.lbl_search = QLabel()
        search_bar.addWidget(self.lbl_search)

        self.edit_search = QLineEdit()
        self.edit_search.setClearButtonEnabled(True)
        search_bar.addWidget(self.edit_search)

        self.btn_expand_all = QPushButton()
        self.btn_collapse_all = QPushButton()
        for b in (self.btn_expand_all, self.btn_collapse_all):
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            search_bar.addWidget(b)

        self.content_layout.addLayout(search_bar)

        # --- SPLITTER: Strom vľavo, Detail vpravo ---
        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

        # STROM (čistý, štýlovaný cez QSS QTreeWidget)
        self.tree_widget = QTreeWidget()
        self.tree_widget.setAlternatingRowColors(True)
        splitter.addWidget(self.tree_widget)

        # BOČNÝ PANEL S DETAILOM A MOŽNOSŤAMI OPRAVY
        self.detail_panel = QWidget()
        detail_layout = QVBoxLayout(self.detail_panel)
        detail_layout.setContentsMargins(10, 0, 0, 0)
        detail_layout.setSpacing(8)

        self.lbl_detail_title = QLabel()
        detail_layout.addWidget(self.lbl_detail_title)

        # Textový detail (čistý, štýlovaný cez QSS QTextEdit)
        self.txt_detail = QTextEdit()
        self.txt_detail.setReadOnly(True)
        detail_layout.addWidget(self.txt_detail, 1)

        # VÝBER VERZIE (COMBOBOX)
        self.panel_fix_selection = QWidget()
        fix_selection_layout = QVBoxLayout(self.panel_fix_selection)
        fix_selection_layout.setContentsMargins(0, 0, 0, 0)
        fix_selection_layout.setSpacing(6)

        self.lbl_select_ver = QLabel()
        fix_selection_layout.addWidget(self.lbl_select_ver)

        self.combo_fix_versions = QComboBox()
        fix_selection_layout.addWidget(self.combo_fix_versions)

        # AKČNÉ TLAČIDLO NA AKTUALIZÁCIU
        self.btn_fix_package = QPushButton()
        self.btn_fix_package.setObjectName("btn_fix_package")
        self.btn_fix_package.setCursor(Qt.CursorShape.PointingHandCursor)
        fix_selection_layout.addWidget(self.btn_fix_package)

        self.panel_fix_selection.setVisible(False)
        detail_layout.addWidget(self.panel_fix_selection, 0)

        self.detail_panel.setMinimumWidth(320)
        self.detail_panel.setMaximumWidth(500)
        splitter.addWidget(self.detail_panel)

        splitter.setStretchFactor(0, 6)
        splitter.setStretchFactor(1, 4)
        self.content_layout.addWidget(splitter, 1)

        # --- DOLNÁ LIŠTA: Stav + Poskytovateľ ---
        bottom_bar = QHBoxLayout()
        self.lbl_status = QLabel()
        bottom_bar.addWidget(self.lbl_status)
        bottom_bar.addStretch()

        self.lbl_provider_info = QLabel()
        bottom_bar.addWidget(self.lbl_provider_info)

        self.content_layout.addLayout(bottom_bar)

    def _connect_signals(self):
        self.btn_filter_all.clicked.connect(lambda: self._set_filter("ALL"))
        self.btn_filter_vuln.clicked.connect(lambda: self._set_filter("VULN"))
        self.btn_filter_safe.clicked.connect(lambda: self._set_filter("SAFE"))

        self.btn_rescan.clicked.connect(self.start_scan)
        self.edit_search.textChanged.connect(self._filter_tree)
        self.btn_expand_all.clicked.connect(self.tree_widget.expandAll)
        self.btn_collapse_all.clicked.connect(self.tree_widget.collapseAll)
        self.tree_widget.itemSelectionChanged.connect(self._on_tree_selection_changed)

        self.btn_fix_package.clicked.connect(self._on_fix_button_clicked)
        self.combo_fix_versions.currentIndexChanged.connect(self._on_combo_version_changed)

    def retranslate_ui(self, *args, **kwargs):
        title = _tr("sec_audit_win_title", "Bezpečnostný audit prostredia")
        self.setWindowTitle(title)
        if hasattr(self, 'title_bar'):
            self.title_bar.lbl_title.setText(title)

        self.btn_rescan.setText(_tr("btn_sec_audit_rescan", "🔄 Spustiť audit znova"))
        self.btn_expand_all.setText(_tr("tree_btn_expand", "➕ Rozbaliť"))
        self.btn_collapse_all.setText(_tr("tree_btn_collapse", "➖ Zbaliť"))
        self.lbl_search.setText(_tr("sec_audit_lbl_search", "Hľadať balíček:"))
        self.edit_search.setPlaceholderText(_tr("sec_audit_ph_search", "Filtrovať balíčky alebo CVE..."))
        self.lbl_detail_title.setText(_tr("sec_audit_detail_title", "Detail bezpečnostného rozboru"))
        self.lbl_select_ver.setText(_tr("sec_audit_lbl_select_ver", "Zvoľte cieľovú verziu na inštaláciu:"))
        self.lbl_provider_info.setText(_tr("sec_audit_provider_info", "Zdroj dát: OSV.dev (Open Source Vulnerabilities)"))

        headers = [
            _tr("col_sec_item", "Položka / Balíček (Zraniteľnosť)"),
            _tr("col_sec_risk", "Stav / Závažnosť"),
            _tr("col_sec_fixed_in", "Opravené vo verzii")
        ]
        self.tree_widget.setHeaderLabels(headers)
        self.tree_widget.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.tree_widget.header().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.tree_widget.header().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)

        self._update_filter_button_texts()

        if self.master_report:
            self.render_tree()
            self._on_tree_selection_changed()

    def _update_filter_button_texts(self):
        total = self.master_report.get("total_scanned", 0) if self.master_report else 0
        vuln = self.master_report.get("vulnerable_count", 0) if self.master_report else 0
        safe = max(0, total - vuln)

        self.btn_filter_all.setText(f"{_tr('sec_filter_all', 'Všetky')} ({total})")
        self.btn_filter_vuln.setText(f"⚠️ {_tr('sec_filter_vuln', 'Zraniteľné')} ({vuln})")
        self.btn_filter_safe.setText(f"✅ {_tr('sec_filter_safe', 'Bezpečné')} ({safe})")

        for btn in (self.btn_filter_all, self.btn_filter_vuln, self.btn_filter_safe, self.btn_rescan):
            btn.updateGeometry()

        if hasattr(self, 'top_bar') and self.top_bar:
            self.top_bar.activate()

    @staticmethod
    def _extract_vuln_display_info(v: dict[str, Any]) -> tuple[str, str, str]:
        """Vráti (primary_id, display_id, details_url) s podporou nových aj starších kľúčov."""
        vuln_id = str(v.get("vuln_id") or v.get("id") or "").strip()
        cve_id = str(v.get("cve_id") or v.get("cve") or "").strip()

        primary_id = vuln_id or cve_id or "UNKNOWN"
        if vuln_id and cve_id and cve_id.upper() != vuln_id.upper():
            display_id = f"{vuln_id} ({cve_id})"
        else:
            display_id = primary_id

        url = str(v.get("details_url") or v.get("url") or "").strip()
        if not url and primary_id != "UNKNOWN":
            url = f"https://osv.dev/vulnerability/{primary_id}"

        return primary_id, display_id, url

    # =========================================================================
    # LOGIKA AUDITU
    # =========================================================================

    def start_scan(self):
        if self.scan_worker and self.scan_worker.isRunning():
            return

        self.btn_rescan.setEnabled(False)
        self.tree_widget.clear()
        self.txt_detail.clear()
        self.panel_fix_selection.setVisible(False)
        self.lbl_status.setText(_tr("sec_audit_running", "⏳ Prebieha bezpečnostný audit prostredia..."))

        self.scan_worker = SecurityScanWorker(
            venv_path=self.venv_path,
            core=self.core,
            parent=self
        )
        self.scan_worker.progress_msg.connect(lambda msg: self.lbl_status.setText(msg))
        self.scan_worker.finished_signal.connect(self._on_scan_finished)
        self.scan_worker.start()

    @pyqtSlot(dict)
    def _on_scan_finished(self, report_dict: dict):
        self.btn_rescan.setEnabled(True)
        self.master_report = report_dict

        status = report_dict.get("status", "ERROR")
        error_msg = report_dict.get("error_message", "")
        vuln_count = report_dict.get("vulnerable_count", 0)
        total_scanned = report_dict.get("total_scanned", 0)

        if status == "ERROR":
            self.lbl_status.setText(_tr("sec_audit_err_occurred", "❌ Audit zlyhal: {err}", err=error_msg))
            CustomMessageBox.critical(self, _tr("title_error", "Chyba"), error_msg)
            return

        self._update_filter_button_texts()

        if vuln_count == 0:
            self.lbl_status.setText(_tr(
                "sec_audit_all_safe_fmt",
                "✅ Všetkých {total} skontrolovaných balíčkov je BEZ známych zraniteľností.",
                total=total_scanned
            ))
        else:
            self.lbl_status.setText(_tr(
                "sec_audit_vuln_found_fmt",
                "⚠️ Pozor! Nájdené zraniteľnosti v {vuln} z {total} balíčkov.",
                vuln=vuln_count, total=total_scanned
            ))

        self.render_tree()

    def _set_filter(self, filter_code: str):
        self.current_filter = filter_code
        self.render_tree()

    def render_tree(self):
        if not self.master_report:
            return

        self.tree_widget.clear()
        self.txt_detail.clear()
        self.panel_fix_selection.setVisible(False)

        raw_packages = self.master_report.get("packages", {})
        packages_list = []

        if isinstance(raw_packages, dict):
            for k, val in raw_packages.items():
                if isinstance(val, dict):
                    p_name = val.get("package_name") or k
                    p_ver = val.get("installed_version") or val.get("version") or ""
                    p_vulns = val.get("vulns") or val.get("vulnerabilities") or []
                    p_status = val.get("status", "SAFE")
                    packages_list.append({
                        "package_name": p_name,
                        "installed_version": p_ver,
                        "status": p_status,
                        "vulns": p_vulns
                    })

        sorted_packages = sorted(
            packages_list,
            key=lambda p: (
                p.get("status") != "VULNERABLE" and len(p.get("vulns", [])) == 0,
                p.get("package_name", "").lower()
            )
        )

        for pkg in sorted_packages:
            vulns = pkg.get("vulns", [])
            is_vuln = (pkg.get("status") == "VULNERABLE") or len(vulns) > 0

            if self.current_filter == "VULN" and not is_vuln:
                continue
            if self.current_filter == "SAFE" and is_vuln:
                continue

            pkg_name = pkg.get("package_name", "")
            pkg_ver = pkg.get("installed_version", "")

            # Koreňový záznam balíčka (0 inline farieb – čisté emoji a text)
            if not is_vuln:
                title_text = f"📦 {pkg_name} (v{pkg_ver})"
                status_text = _tr("sec_badge_safe", "🟢 BEZPEČNÝ")
                fixed_display = "-"
                root_item = QTreeWidgetItem([title_text, status_text, fixed_display])
            else:
                title_text = f"⚠️ {pkg_name} (v{pkg_ver})"
                status_text = _tr("sec_badge_vuln_count", "🔴 {count} zraniteľností", count=len(vulns))

                all_fixed = [str(v.get("fixed_version")).strip() for v in vulns if v.get("fixed_version")]
                sorted_fixed = sorted(list(set(all_fixed)), key=_parse_semver, reverse=True)
                top_fixed = sorted_fixed[0] if sorted_fixed else _tr("sec_fixed_unknown", "Neznáma")
                fixed_display = f"⬆️ {top_fixed}" if sorted_fixed else top_fixed

                root_item = QTreeWidgetItem([title_text, status_text, fixed_display])

                # Podpoložky: jednotlivé zraniteľnosti balíčka
                for v in vulns:
                    _, display_id, _ = self._extract_vuln_display_info(v)
                    sev = str(v.get("severity", "UNKNOWN")).upper()
                    f_ver = str(v.get("fixed_version") or "").strip()
                    f_ver_disp = f_ver if f_ver else _tr("sec_fixed_unknown", "Neznáma")

                    sev_text = self._get_severity_badge_text(sev)
                    child_title = f"  └─ 🛡️ {display_id}"
                    child_item = QTreeWidgetItem([child_title, sev_text, f_ver_disp])

                    child_item.setData(0, Qt.ItemDataRole.UserRole, {
                        "type": "cve",
                        "package_name": pkg_name,
                        "installed_version": pkg_ver,
                        "cve_data": v
                    })
                    root_item.addChild(child_item)

            root_item.setData(0, Qt.ItemDataRole.UserRole, {
                "type": "package",
                "package_data": pkg
            })

            self.tree_widget.addTopLevelItem(root_item)
            if is_vuln:
                root_item.setExpanded(True)

    def _get_severity_badge_text(self, severity_str: str) -> str:
        sev = str(severity_str).upper()
        if sev == "CRITICAL":
            return _tr("sec_badge_critical", "🔴 KRITICKÉ")
        elif sev == "HIGH":
            return _tr("sec_badge_high", "🟠 VYSOKÉ")
        elif sev == "MEDIUM":
            return _tr("sec_badge_medium", "🟡 STREDNÉ")
        elif sev == "LOW":
            return _tr("sec_badge_low", "🔵 NÍZKE")
        return _tr("sec_badge_unknown", "⚪ NEZNÁME")

    def _filter_tree(self, text: str):
        query = text.strip().lower()
        for i in range(self.tree_widget.topLevelItemCount()):
            item = self.tree_widget.topLevelItem(i)
            self._filter_item_recursive(item, query)

    def _filter_item_recursive(self, item: QTreeWidgetItem, query: str) -> bool:
        item_text = item.text(0).lower()
        matches = query in item_text

        child_matches = False
        for c in range(item.childCount()):
            if self._filter_item_recursive(item.child(c), query):
                child_matches = True

        visible = matches or child_matches or not query
        item.setHidden(not visible)
        if visible and child_matches:
            item.setExpanded(True)
        return visible

    # =========================================================================
    # INTERAKTÍVNY BOČNÝ PANEL S VÝBEROM VERZIE (100 % SÉMANTICKÉ HTML)
    # =========================================================================

    def _on_tree_selection_changed(self):
        items = self.tree_widget.selectedItems()
        if not items:
            self.txt_detail.clear()
            self.panel_fix_selection.setVisible(False)
            return

        item_data = items[0].data(0, Qt.ItemDataRole.UserRole)
        if not isinstance(item_data, dict):
            return

        itype = item_data.get("type")

        # --- A. KLIKNUTIE NA KONKRÉTNE CVE / ZRANITEĽNOSŤ ---
        if itype == "cve":
            pkg_name = item_data.get("package_name")
            inst_ver = item_data.get("installed_version")
            v = item_data.get("cve_data", {})

            primary_id, display_id, url = self._extract_vuln_display_info(v)
            sev = v.get("severity", "UNKNOWN")
            fixed_ver = str(v.get("fixed_version") or "").strip()
            summary = v.get("summary") or _tr("sec_desc_no_summary", "Popis nie je k dispozícii.")

            sev_text = self._get_severity_badge_text(sev)
            url_html = f'<a href="{url}">{url}</a>' if url else "-"

            # Čisté sémantické HTML bez jediného inline štýlu
            html = f"""
            <h3>🛡️ {display_id}</h3>
            <p>
                {_tr('col_sec_package', 'Balíček')}: <b>{pkg_name}</b> (v{inst_ver})<br>
                {_tr('col_sec_risk', 'Závažnosť')}: <b>{sev_text}</b>
            </p>
            <hr>
            <p><b>{_tr('col_sec_summary', 'Detailný popis zraniteľnosti:')}</b></p>
            <p>{summary}</p>
            <hr>
            <p><b>{_tr('col_sec_fixed_in', 'Opravené vo verzii:')}</b>
                <b>{fixed_ver if fixed_ver else _tr('sec_fixed_unknown', 'Neznáma')}</b>
            </p>
            <p><b>{_tr('sec_detail_web_link', 'Web odkaz:')}</b> {url_html}</p>
            """
            self.txt_detail.setHtml(html)

            self._current_selected_pkg = pkg_name
            if fixed_ver and fixed_ver != _tr('sec_fixed_unknown', 'Neznáma'):
                self.combo_fix_versions.blockSignals(True)
                self.combo_fix_versions.clear()
                self.combo_fix_versions.addItem(f"{fixed_ver} ({primary_id})", fixed_ver)
                self.combo_fix_versions.blockSignals(False)

                self._update_button_text(pkg_name, fixed_ver)
                self.panel_fix_selection.setVisible(True)
            else:
                self.panel_fix_selection.setVisible(False)

        # --- B. KLIKNUTIE NA CELÝ BALÍČEK ---
        elif itype == "package":
            pkg = item_data.get("package_data", {})
            pkg_name = pkg.get("package_name")
            inst_ver = pkg.get("installed_version")
            vulns = pkg.get("vulns", [])

            self._current_selected_pkg = pkg_name

            if not vulns:
                html = f"""
                <h3>📦 {pkg_name}</h3>
                <p>{_tr('sec_detail_installed_ver', 'Nainštalovaná verzia:')} <b>v{inst_ver}</b></p>
                <hr>
                <p><b>{_tr('sec_detail_safe_desc', 'Neboli nájdené žiadne evidované zraniteľnosti.')}</b></p>
                <p>{_tr('sec_detail_safe_info', 'Tento balíček je vo vašom prostredí bezpečný podľa aktuálnej databázy OSV.dev.')}</p>
                """
                self.txt_detail.setHtml(html)
                self.panel_fix_selection.setVisible(False)
            else:
                all_fixed = [str(v.get("fixed_version")).strip() for v in vulns if v.get("fixed_version")]
                unique_fixed = sorted(list(set(all_fixed)), key=_parse_semver, reverse=True)

                t_sev_tag = _tr('sec_detail_severity_tag', 'závažnosť')
                t_fix_tag = _tr('sec_detail_fix_tag', 'oprava')

                vulns_list_html = "<ul>"
                for v in vulns:
                    _, display_id, _ = self._extract_vuln_display_info(v)
                    sev = v.get("severity", "UNKNOWN")
                    fv = str(v.get("fixed_version") or "").strip() or "-"
                    vulns_list_html += f"<li><b>{display_id}</b> ({t_sev_tag}: {sev}) → {t_fix_tag}: <b>{fv}</b></li>"
                vulns_list_html += "</ul>"

                top_ver = unique_fixed[0] if unique_fixed else _tr('sec_fixed_unknown', 'Neznáma')

                html = f"""
                <h3>⚠️ {pkg_name}</h3>
                <p>{_tr('sec_detail_installed_ver', 'Nainštalovaná verzia:')} <b>v{inst_ver}</b></p>
                <hr>
                <p><b>{_tr('sec_detail_found_vulns', 'Nájdených zraniteľností: {count}', count=len(vulns))}</b></p>
                <p><b>{_tr('sec_detail_top_rec_ver', '🛡️ Najvyššia odporúčaná verzia: v{ver}', ver=top_ver)}</b></p>
                {vulns_list_html}
                <hr>
                <p><small>{_tr('sec_detail_choose_ver_hint', 'Môžete nainštalovať najvyššiu verziu, alebo si nižšie vybrať konkrétnu nižšiu opravnú verziu.')}</small></p>
                <p><small>{_tr('sec_detail_click_cve_hint', 'Kliknutím na konkrétnu zraniteľnosť v strome vľavo zobrazíte jej plný popis.')}</small></p>
                """
                self.txt_detail.setHtml(html)

                if unique_fixed:
                    self.combo_fix_versions.blockSignals(True)
                    self.combo_fix_versions.clear()

                    self.combo_fix_versions.addItem(_tr("sec_opt_recommended", "{ver}  ⭐ (Odporúčaná - rieši všetky chyby)", ver=unique_fixed[0]), unique_fixed[0])
                    for ver in unique_fixed[1:]:
                        self.combo_fix_versions.addItem(_tr("sec_opt_alternative", "{ver}  (Alternatívna oprava)", ver=ver), ver)

                    self.combo_fix_versions.blockSignals(False)
                    self._update_button_text(pkg_name, unique_fixed[0])
                    self.panel_fix_selection.setVisible(True)
                else:
                    self.panel_fix_selection.setVisible(False)

    def _on_combo_version_changed(self, idx: int):
        if idx < 0 or not self._current_selected_pkg:
            return
        ver = self.combo_fix_versions.currentData()
        self._update_button_text(self._current_selected_pkg, ver)

    def _update_button_text(self, pkg_name: str, ver: str):
        self.btn_fix_package.setText(f"⬆️ {_tr('sec_btn_install_fix', 'Aktualizovať {pkg} na verziu {ver}', pkg=pkg_name, ver=ver)}")

    def _on_fix_button_clicked(self):
        if not self._current_selected_pkg:
            return
        chosen_ver = self.combo_fix_versions.currentData()
        if not chosen_ver:
            return
        target_spec = f"{self._current_selected_pkg}=={chosen_ver}"
        self._apply_package_fix(target_spec)

    def _apply_package_fix(self, target_spec: str):
        """Otvorí vyskakovací dialóg so živým logom a po úspechu znova spustí audit."""
        msg_confirm = _tr(
            "sec_confirm_install_fix",
            "Prajete si nainštalovať opravnú verziu balíčka:\n'{target}'?",
            target=target_spec
        )

        ans = CustomMessageBox.question(self, _tr("title_confirm", "Potvrdenie"), msg_confirm)
        if ans not in (True, QMessageBox.StandardButton.Yes):
            return

        log_dlg = SecurityFixLogDialog(self, self.core, self.venv_path, target_spec)
        log_dlg.exec()

        if log_dlg.result_status == PackageOperationStatus.SUCCESS:
            self.start_scan()