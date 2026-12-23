# -*- coding: utf-8 -*-
#-------------------------------------------------------------------------------
# Súbor: core/logic/sluzby/audit/pdf_audit.py
# Vektorový PDF generátor postavený na ReportLab.
# Číta dáta z PackagesInfoService, prekladá cez LanguageBridge ('audit_pdf_*')
# a štýly (farby, fonty, veľkosti v pt, paddingy) načítava výhradne z themes/pdf_qss/.
#-------------------------------------------------------------------------------

import html
import os
import re
from typing import Any, Callable, Optional

from core._path import Paths
from core.logic.sluzby.audit.audit_state import (
    PACKAGES_TO_AUDIT_STATE,
    PdfAuditEvent,
    PdfAuditResult,
    PdfAuditState,
    PdfAuditTemplate,
)
from core.logic.sluzby.language_bridge import LanguageBridge
from core.logic.sluzby.packages.packages_info import PackagesInfoService
from core.logic.sluzby.packages.packages_state import PackagesInfoEvent


class _QssThemeReader:
    """Načíta CSS pravidlá zo súboru themes/pdf_qss/*.qss do podoby pre ReportLab."""

    def __init__(self, qss_text: str):
        self.rules: dict[str, dict[str, str]] = {}
        self._parse(qss_text or "")

    def _parse(self, text: str) -> None:
        cleaned = re.sub(r"/\*.*?\*/", "", text, flags=re.DOTALL)
        for match in re.finditer(r"([^{}]+)\{([^{}]*)\}", cleaned):
            raw_selectors = match.group(1)
            body = match.group(2)
            props: dict[str, str] = {}
            for decl in body.split(";"):
                if ":" not in decl:
                    continue
                k, v = decl.split(":", 1)
                props[k.strip().lower()] = v.strip()
            for sel in raw_selectors.split(","):
                sel_key = " ".join(sel.strip().split())
                if sel_key:
                    self.rules.setdefault(sel_key, {}).update(props)

    def get(self, *selectors: str) -> dict[str, str]:
        merged: dict[str, str] = {}
        for sel in selectors:
            if sel in self.rules:
                merged.update(self.rules[sel])
        return merged

    @staticmethod
    def to_pt(val: Optional[str], default: float) -> float:
        if not val:
            return default
        m = re.search(r"([0-9]+(?:\.[0-9]+)?)\s*(pt|px)?", val.strip().lower())
        if not m:
            return default
        num = float(m.group(1))
        unit = m.group(2) or "pt"
        return num * 0.75 if unit == "px" else num

    @staticmethod
    def to_hex(val: Optional[str], default: str) -> str:
        if not val:
            return default
        m = re.search(r"#[0-9a-fA-F]{6}", val)
        return m.group(0) if m else default

    @staticmethod
    def parse_border(val: Optional[str], default_w: float, default_hex: str) -> tuple[float, str]:
        if not val:
            return default_w, default_hex
        return _QssThemeReader.to_pt(val, default_w), _QssThemeReader.to_hex(val, default_hex)

    @staticmethod
    def parse_padding_vh(val: Optional[str], default_v: float, default_h: float) -> tuple[float, float]:
        if not val:
            return default_v, default_h
        parts = val.strip().split()
        if len(parts) == 1:
            v = _QssThemeReader.to_pt(parts[0], default_v)
            return v, v
        v = _QssThemeReader.to_pt(parts[0], default_v)
        h = _QssThemeReader.to_pt(parts[1], default_h)
        return v, h


class PdfAuditService:
    """
    Služba na zostavenie a vyexportovanie kompletného PDF auditu pre zvolený venv.
    Rodný list (birth_certificate) je zámerne vynechaný.
    """

    PDF_QSS_DIR_NAME = "pdf_qss"
    _FONTS_REGISTERED = False
    _FONT_REGULAR = "Helvetica"
    _FONT_BOLD = "Helvetica-Bold"
    _FONT_MONO = "Courier"

    _TEMPLATE_SECTIONS: dict[PdfAuditTemplate, tuple[str, ...]] = {
        PdfAuditTemplate.STANDARD: (
            "header",
            "identification",
            "summary",
            "runtime",
            "security",
            "linker",
            "editable",
            "requirements_apt",
            "licenses",
            "packages_full",
        ),
        PdfAuditTemplate.COMPACT: (
            "header",
            "identification",
            "summary",
            "security",
            "linker",
            "editable",
            "licenses",
        ),
        PdfAuditTemplate.SECURITY: (
            "header",
            "identification",
            "security",
            "licenses",
            "packages_flagged",
        ),
        PdfAuditTemplate.DARK: (
            "header",
            "identification",
            "summary",
            "runtime",
            "security",
            "linker",
            "editable",
            "requirements_apt",
            "licenses",
            "packages_full",
        ),
    }

    _SECTION_BUILDERS: dict[str, str] = {
        "header": "_add_section_header",
        "identification": "_add_section_identification",
        "summary": "_add_section_summary",
        "runtime": "_add_section_runtime",
        "security": "_add_section_security",
        "linker": "_add_section_linker",
        "editable": "_add_section_editable",
        "requirements_apt": "_add_section_requirements_apt",
        "licenses": "_add_section_licenses",
        "packages_full": "_add_section_packages_full",
        "packages_flagged": "_add_section_packages_flagged",
    }

    # =========================================================================
    # ŠABLÓNY A EXTERNÉ QSS (themes/pdf_qss/)
    # =========================================================================

    @classmethod
    def get_available_templates(cls) -> list[dict[str, Any]]:
        templates = []
        for tpl in PdfAuditTemplate:
            qss_path = cls.resolve_template_stylesheet_path(tpl)
            templates.append({
                "template": tpl,
                "id": tpl.value,
                "label": tpl.get_label(),
                "stylesheet_path": qss_path or "",
                "stylesheet_exists": bool(qss_path),
            })
        return templates

    @classmethod
    def get_pdf_qss_search_dirs(cls) -> list[str]:
        candidates = [
            os.path.join(Paths.get_user_themes_dir(), cls.PDF_QSS_DIR_NAME),
            os.path.join(Paths.get_app_root_path(), Paths.THEMES_DIR_NAME, cls.PDF_QSS_DIR_NAME),
            os.path.join(Paths.get_base_path(), Paths.THEMES_DIR_NAME, cls.PDF_QSS_DIR_NAME),
            os.path.join(Paths.get_themes_dir(), cls.PDF_QSS_DIR_NAME),
        ]
        unique: list[str] = []
        for p in candidates:
            norm = os.path.normpath(p)
            if norm not in unique:
                unique.append(norm)
        return unique

    @classmethod
    def resolve_template_stylesheet_path(cls, template: PdfAuditTemplate) -> Optional[str]:
        filenames = (f"{template.value}.qss", f"{template.value}.css")
        for directory in cls.get_pdf_qss_search_dirs():
            for fname in filenames:
                candidate = os.path.join(directory, fname)
                if os.path.isfile(candidate):
                    return candidate
        return None

    @classmethod
    def load_template_stylesheet(cls, template: PdfAuditTemplate) -> Optional[str]:
        path = cls.resolve_template_stylesheet_path(template)
        if not path:
            return None
        try:
            with open(path, "r", encoding="utf-8-sig") as f:
                return f.read()
        except OSError:
            return None

    # =========================================================================
    # STAVOVÁ PIPELINE
    # =========================================================================

    @staticmethod
    def emit_event(
        state: PdfAuditState,
        event_callback: Optional[Callable[[PdfAuditEvent], None]] = None,
        progress_pct: Optional[int] = None,
        data: Optional[dict[str, Any]] = None,
        **msg_kwargs: Any,
    ) -> PdfAuditEvent:
        event = PdfAuditEvent(
            state=state,
            message=state.format_message(**msg_kwargs),
            progress_pct=progress_pct,
            data=data or {},
        )
        if event_callback:
            try:
                event_callback(event)
            except Exception:
                pass
        return event

    @classmethod
    def prepare_render_payload(
        cls,
        venv_path: str,
        output_pdf_path: str,
        core: Optional[Any] = None,
        template: PdfAuditTemplate = PdfAuditTemplate.STANDARD,
        event_callback: Optional[Callable[[PdfAuditEvent], None]] = None,
        log_callback: Optional[Callable[[str], None]] = None,
        is_cancelled_fn: Optional[Callable[[], bool]] = None,
    ) -> tuple[Optional[dict[str, Any]], PdfAuditEvent]:
        """Zozbiera dáta cez PackagesInfoService a pripraví payload pre PDF render."""
        def _cancelled() -> bool:
            return bool(is_cancelled_fn and is_cancelled_fn())

        cls.emit_event(
            PdfAuditState.LOADING_TEMPLATE,
            event_callback=event_callback,
            progress_pct=3,
            tpl=template.value,
        )
        stylesheet_text = cls.load_template_stylesheet(template)
        if stylesheet_text is None:
            searched = ", ".join(cls.get_pdf_qss_search_dirs())
            err_ev = cls.emit_event(
                PdfAuditState.TEMPLATE_NOT_FOUND,
                event_callback=event_callback,
                progress_pct=100,
                tpl=template.value,
                dirs=searched,
            )
            return None, err_ev

        if _cancelled():
            return None, cls.emit_event(PdfAuditState.CANCELLED, event_callback=event_callback, progress_pct=100)

        def _on_collect_status(pkg_ev: PackagesInfoEvent) -> None:
            mapped_state = PACKAGES_TO_AUDIT_STATE.get(pkg_ev.state, PdfAuditState.COLLECTING_RUNTIME)
            scaled_pct = int(5 + ((pkg_ev.progress_pct or 0) * 0.85))
            cls.emit_event(
                mapped_state,
                event_callback=event_callback,
                progress_pct=scaled_pct,
                data=pkg_ev.data,
                err=pkg_ev.message,
            )
            if log_callback:
                try:
                    log_callback(mapped_state.format_message(err=pkg_ev.message))
                except Exception:
                    pass

        audit_data = PackagesInfoService.collect_all(
            venv_path=venv_path,
            core=core,
            include_security=True,
            include_outdated=True,
            include_dependency_check=True,
            include_hdd=True,
            status_callback=_on_collect_status,
            security_log_callback=log_callback,
        )

        if _cancelled():
            return None, cls.emit_event(PdfAuditState.CANCELLED, event_callback=event_callback, progress_pct=100)

        if not audit_data or audit_data.get("error"):
            err_ev = cls.emit_event(
                PdfAuditState.DATA_ERROR,
                event_callback=event_callback,
                progress_pct=100,
                err=str((audit_data or {}).get("error") or "Unknown error"),
            )
            return None, err_ev

        ready_ev = cls.emit_event(
            PdfAuditState.BUILDING_HTML,
            event_callback=event_callback,
            progress_pct=92,
        )
        venv_name = (audit_data.get("environment") or {}).get("venv_name") or os.path.basename(venv_path)
        footer_left = cls._tr(
            "audit_pdf_footer_left_fmt",
            "VenvHub Pro Audit Report — {venv}",
        ).format(venv=venv_name)

        payload = {
            "output_path": output_pdf_path,
            "template": template,
            "audit_data": audit_data,
            "stylesheet": stylesheet_text,
            "footer_left": footer_left,
        }
        return payload, ready_ev

    @classmethod
    def render_payload(
        cls,
        payload: dict[str, Any],
        event_callback: Optional[Callable[[PdfAuditEvent], None]] = None,
    ) -> PdfAuditResult:
        output_pdf_path = payload.get("output_path", "")
        template = payload.get("template", PdfAuditTemplate.STANDARD)

        cls.emit_event(
            PdfAuditState.RENDERING_PDF,
            event_callback=event_callback,
            progress_pct=96,
        )

        state, pages, err = cls.render_data_to_pdf(
            audit_data=payload.get("audit_data") or {},
            output_pdf_path=output_pdf_path,
            template=template,
            stylesheet_text=payload.get("stylesheet", ""),
            footer_left_text=payload.get("footer_left", ""),
        )

        if state == PdfAuditState.SUCCESS:
            abs_path = os.path.abspath(output_pdf_path)
            ev = cls.emit_event(
                PdfAuditState.SUCCESS,
                event_callback=event_callback,
                progress_pct=100,
                data={"output_path": abs_path, "page_count": pages},
                pages=pages,
                path=abs_path,
            )
            return PdfAuditResult(
                state=PdfAuditState.SUCCESS,
                message=ev.message,
                output_path=abs_path,
                template=template,
                page_count=pages,
            )

        ev = cls.emit_event(
            state,
            event_callback=event_callback,
            progress_pct=100,
            err=err,
        )
        return PdfAuditResult(
            state=state,
            message=ev.message,
            output_path=output_pdf_path,
            template=template,
            page_count=0,
        )

    @classmethod
    def generate_pdf(
        cls,
        venv_path: str,
        output_pdf_path: str,
        core: Optional[Any] = None,
        template: PdfAuditTemplate = PdfAuditTemplate.STANDARD,
        event_callback: Optional[Callable[[PdfAuditEvent], None]] = None,
        log_callback: Optional[Callable[[str], None]] = None,
    ) -> PdfAuditResult:
        payload, prep_event = cls.prepare_render_payload(
            venv_path=venv_path,
            output_pdf_path=output_pdf_path,
            core=core,
            template=template,
            event_callback=event_callback,
            log_callback=log_callback,
        )
        if payload is None:
            return PdfAuditResult(
                state=prep_event.state,
                message=prep_event.message,
                output_path=output_pdf_path,
                template=template,
                page_count=0,
            )
        return cls.render_payload(payload, event_callback=event_callback)

    # =========================================================================
    # REPORTLAB FONTY A RENDEROVANIE DO PDF
    # =========================================================================

    @classmethod
    def _ensure_fonts_registered(cls) -> None:
        if cls._FONTS_REGISTERED:
            return

        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.ttfonts import TTFont

        sans_candidates = [
            ("C:/Windows/Fonts/arial.ttf", "C:/Windows/Fonts/arialbd.ttf"),
            ("C:/Windows/Fonts/calibri.ttf", "C:/Windows/Fonts/calibrib.ttf"),
            ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
            ("/Library/Fonts/Arial.ttf", "/Library/Fonts/Arial Bold.ttf"),
        ]
        for reg_p, bold_p in sans_candidates:
            if os.path.isfile(reg_p):
                try:
                    pdfmetrics.registerFont(TTFont("VenvHubSans", reg_p))
                    if os.path.isfile(bold_p):
                        pdfmetrics.registerFont(TTFont("VenvHubSans-Bold", bold_p))
                    else:
                        pdfmetrics.registerFont(TTFont("VenvHubSans-Bold", reg_p))
                    cls._FONT_REGULAR = "VenvHubSans"
                    cls._FONT_BOLD = "VenvHubSans-Bold"
                    break
                except Exception:
                    pass

        mono_candidates = [
            "C:/Windows/Fonts/consola.ttf",
            "C:/Windows/Fonts/cour.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
        ]
        cls._FONT_MONO = cls._FONT_REGULAR
        for mono_p in mono_candidates:
            if os.path.isfile(mono_p):
                try:
                    pdfmetrics.registerFont(TTFont("VenvHubMono", mono_p))
                    cls._FONT_MONO = "VenvHubMono"
                    break
                except Exception:
                    pass

        cls._FONTS_REGISTERED = True

    @classmethod
    def _build_theme_styles(cls, stylesheet_text: str) -> dict[str, Any]:
        from reportlab.lib import colors
        from reportlab.lib.styles import ParagraphStyle

        qss = _QssThemeReader(stylesheet_text)

        body_r = qss.get("body", "body, p, li")
        kicker_r = qss.get(".report-kicker")
        title_r = qss.get(".report-title")
        sub_r = qss.get(".report-subtitle")
        callout_t_r = qss.get(".callout-table")
        callout_c_r = qss.get(".callout-cell")
        h2_r = qss.get("h2.section-title")
        h3_r = qss.get("h3.subsection-title")
        note_r = qss.get(".section-note")
        tbl_r = qss.get("table.data-table")
        th_r = qss.get("table.data-table th")
        td_r = qss.get("table.data-table td")
        odd_r = qss.get("tr.odd td")
        even_r = qss.get("tr.even td")
        kv_key_r = qss.get("td.kv-key")
        mono_r = qss.get(".mono")
        muted_r = qss.get(".muted")
        foot_t_r = qss.get(".pdf-footer-table")
        foot_l_r = qss.get(".pdf-footer-left")

        td_size = qss.to_pt(td_r.get("font-size"), 8.0)
        th_size = qss.to_pt(th_r.get("font-size"), 8.0)
        mono_size = qss.to_pt(mono_r.get("font-size"), 7.5)
        h2_size = qss.to_pt(h2_r.get("font-size"), 11.5)
        h3_size = qss.to_pt(h3_r.get("font-size"), 9.5)

        body_bg = qss.to_hex(body_r.get("background-color"), "#ffffff")
        th_bg = qss.to_hex(th_r.get("background-color"), "#0b1a30")
        th_fg = qss.to_hex(th_r.get("color"), "#ffffff")
        td_fg = qss.to_hex(td_r.get("color") or body_r.get("color"), "#1f2937")
        odd_bg = qss.to_hex(odd_r.get("background-color"), body_bg)
        even_bg = qss.to_hex(even_r.get("background-color"), "#f8fafc")
        border_w, border_hex = qss.parse_border(tbl_r.get("border"), 0.5, "#cbd5e1")
        th_pad_v, th_pad_h = qss.parse_padding_vh(th_r.get("padding"), 4.5, 5.0)
        td_pad_v, td_pad_h = qss.parse_padding_vh(td_r.get("padding"), 4.0, 5.0)

        callout_bg = qss.to_hex(callout_c_r.get("background-color") or callout_t_r.get("background-color"), "#f0f9ff")
        callout_fg = qss.to_hex(callout_c_r.get("color"), "#0369a1")
        callout_lw, callout_lhex = qss.parse_border(callout_c_r.get("border-left"), 3.0, "#0284c7")
        callout_pv, callout_ph = qss.parse_padding_vh(callout_c_r.get("padding"), 7.0, 10.0)

        foot_line_w, foot_line_hex = qss.parse_border(foot_t_r.get("border-top"), 0.6, "#cbd5e1")

        badges: dict[str, tuple[str, str]] = {}
        badge_defaults = {
            "SAFE": ("#dcfce7", "#166534"),
            "VULNERABLE": ("#fee2e2", "#991b1b"),
            "CRITICAL": ("#fee2e2", "#991b1b"),
            "HIGH": ("#ffedd5", "#9a3412"),
            "MEDIUM": ("#fef9c3", "#854d0e"),
            "LOW": ("#e0f2fe", "#075985"),
            "UNKNOWN": ("#f1f5f9", "#334155"),
            "OUTDATED": ("#fef3c7", "#92400e"),
        }
        for key, (def_bg, def_fg) in badge_defaults.items():
            sel = f".badge-{key.lower()}"
            r = qss.get(sel)
            if key == "CRITICAL" and sel not in qss.rules:
                r = qss.get(".badge-vulnerable, .badge-critical")
            elif key == "VULNERABLE" and sel not in qss.rules:
                r = qss.get(".badge-vulnerable, .badge-critical")
            badges[key] = (
                qss.to_hex(r.get("background-color"), def_bg),
                qss.to_hex(r.get("color"), def_fg),
            )

        return {
            "page_bg": colors.HexColor(body_bg),
            "muted_hex": qss.to_hex(muted_r.get("color"), "#4b5563"),
            "th_bg": colors.HexColor(th_bg),
            "odd_bg": colors.HexColor(odd_bg),
            "even_bg": colors.HexColor(even_bg),
            "border_w": border_w,
            "border_col": colors.HexColor(border_hex),
            "th_pad_v": th_pad_v,
            "th_pad_h": th_pad_h,
            "td_pad_v": td_pad_v,
            "td_pad_h": td_pad_h,
            "callout_bg": colors.HexColor(callout_bg),
            "callout_border": colors.HexColor(callout_lhex),
            "callout_border_w": callout_lw,
            "callout_pv": callout_pv,
            "callout_ph": callout_ph,
            "footer_size": qss.to_pt(foot_l_r.get("font-size"), 8.0),
            "footer_col": colors.HexColor(qss.to_hex(foot_l_r.get("color"), "#6b7280")),
            "footer_line_w": foot_line_w,
            "footer_line_col": colors.HexColor(foot_line_hex),
            "badges": badges,
            "p_kicker": ParagraphStyle(
                "PdfKicker",
                fontName=cls._FONT_BOLD,
                fontSize=qss.to_pt(kicker_r.get("font-size"), 8.5),
                leading=qss.to_pt(kicker_r.get("font-size"), 8.5) + 2.5,
                textColor=colors.HexColor(qss.to_hex(kicker_r.get("color"), "#0284c7")),
            ),
            "p_title": ParagraphStyle(
                "PdfTitle",
                fontName=cls._FONT_BOLD,
                fontSize=qss.to_pt(title_r.get("font-size"), 18.0),
                leading=qss.to_pt(title_r.get("font-size"), 18.0) + 3.0,
                textColor=colors.HexColor(qss.to_hex(title_r.get("color"), "#0f172a")),
            ),
            "p_subtitle": ParagraphStyle(
                "PdfSubtitle",
                fontName=cls._FONT_REGULAR,
                fontSize=qss.to_pt(sub_r.get("font-size"), 9.0),
                leading=qss.to_pt(sub_r.get("font-size"), 9.0) + 2.5,
                textColor=colors.HexColor(qss.to_hex(sub_r.get("color"), "#64748b")),
            ),
            "p_callout": ParagraphStyle(
                "PdfCallout",
                fontName=cls._FONT_REGULAR,
                fontSize=qss.to_pt(callout_c_r.get("font-size"), 8.5),
                leading=qss.to_pt(callout_c_r.get("font-size"), 8.5) + 3.0,
                textColor=colors.HexColor(callout_fg),
            ),
            "p_h2": ParagraphStyle(
                "PdfH2",
                fontName=cls._FONT_BOLD,
                fontSize=h2_size,
                leading=h2_size + 3.0,
                textColor=colors.HexColor(qss.to_hex(h2_r.get("color"), "#0f172a")),
                keepWithNext=True,
            ),
            "p_h3": ParagraphStyle(
                "PdfH3",
                fontName=cls._FONT_BOLD,
                fontSize=h3_size,
                leading=h3_size + 2.5,
                textColor=colors.HexColor(qss.to_hex(h3_r.get("color"), "#334155")),
                keepWithNext=True,
            ),
            "p_note": ParagraphStyle(
                "PdfNote",
                fontName=cls._FONT_REGULAR,
                fontSize=qss.to_pt(note_r.get("font-size"), 8.5),
                leading=qss.to_pt(note_r.get("font-size"), 8.5) + 2.5,
                textColor=colors.HexColor(qss.to_hex(note_r.get("color"), "#475569")),
                keepWithNext=True,
            ),
            "p_th": ParagraphStyle(
                "PdfTH",
                fontName=cls._FONT_BOLD,
                fontSize=th_size,
                leading=th_size + 2.5,
                textColor=colors.HexColor(th_fg),
            ),
            "p_td": ParagraphStyle(
                "PdfTD",
                fontName=cls._FONT_REGULAR,
                fontSize=td_size,
                leading=td_size + 2.5,
                textColor=colors.HexColor(td_fg),
                splitLongWords=1,
            ),
            "p_kv_key": ParagraphStyle(
                "PdfKVKey",
                fontName=cls._FONT_BOLD,
                fontSize=td_size,
                leading=td_size + 2.5,
                textColor=colors.HexColor(qss.to_hex(kv_key_r.get("color"), td_fg)),
                splitLongWords=1,
            ),
            "p_mono": ParagraphStyle(
                "PdfMono",
                fontName=cls._FONT_MONO,
                fontSize=mono_size,
                leading=mono_size + 2.2,
                textColor=colors.HexColor(td_fg),
                splitLongWords=1,
            ),
        }

    @classmethod
    def render_data_to_pdf(
        cls,
        audit_data: dict[str, Any],
        output_pdf_path: str,
        template: PdfAuditTemplate = PdfAuditTemplate.STANDARD,
        stylesheet_text: str = "",
        footer_left_text: str = "",
    ) -> tuple[PdfAuditState, int, str]:
        try:
            from reportlab.lib.pagesizes import A4
            from reportlab.pdfgen import canvas as rl_canvas
            from reportlab.platypus import SimpleDocTemplate
        except Exception as e:
            return PdfAuditState.WRITE_ERROR, 0, str(e)

        abs_out = os.path.abspath(output_pdf_path)
        out_dir = os.path.dirname(abs_out)
        if out_dir:
            try:
                os.makedirs(out_dir, exist_ok=True)
            except OSError as e:
                return PdfAuditState.WRITE_ERROR, 0, str(e)

        cls._ensure_fonts_registered()
        styles = cls._build_theme_styles(stylesheet_text)

        left_m = 36
        right_m = 36
        top_m = 36
        bottom_m = 46
        usable_w = A4[0] - left_m - right_m

        elements: list[Any] = []
        section_keys = cls._TEMPLATE_SECTIONS[template]
        for key in section_keys:
            method_name = cls._SECTION_BUILDERS[key]
            getattr(cls, method_name)(audit_data, elements, styles, usable_w)

        footer_page_tpl = cls._tr("audit_pdf_footer_page_fmt", "Strana {page} z {total}")
        page_counter = {"total": 0}

        class _NumberedAuditCanvas(rl_canvas.Canvas):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, **kwargs)
                self._saved_page_states = []

            def showPage(self):
                self._saved_page_states.append(dict(self.__dict__))
                self._startPage()

            def save(self):
                num_pages = len(self._saved_page_states)
                page_counter["total"] = num_pages
                for state in self._saved_page_states:
                    self.__dict__.update(state)
                    self._draw_page_chrome(num_pages)
                    super().showPage()
                super().save()

            def _draw_page_chrome(self, total_pages: int):
                self.saveState()
                self.setFont(cls._FONT_REGULAR, styles["footer_size"])
                self.setFillColor(styles["footer_col"])
                self.setStrokeColor(styles["footer_line_col"])
                self.setLineWidth(styles["footer_line_w"])
                self.line(left_m, 34, A4[0] - right_m, 34)
                if footer_left_text:
                    self.drawString(left_m, 22, footer_left_text)
                self.drawRightString(
                    A4[0] - right_m,
                    22,
                    footer_page_tpl.format(page=self._pageNumber, total=total_pages),
                )
                self.restoreState()

        try:
            doc = SimpleDocTemplate(
                abs_out,
                pagesize=A4,
                leftMargin=left_m,
                rightMargin=right_m,
                topMargin=top_m,
                bottomMargin=bottom_m,
                title=footer_left_text or cls._tr("audit_pdf_doc_title", "VenvHub Pro — Audit Report"),
            )
            doc.build(elements, canvasmaker=_NumberedAuditCanvas)
            return PdfAuditState.SUCCESS, max(1, page_counter["total"]), ""
        except Exception as e:
            return PdfAuditState.WRITE_ERROR, 0, str(e)

    # =========================================================================
    # POMOCNÉ METÓDY PRE PREKLADY, REPORTLAB MARKUP A TABUĽKY
    # =========================================================================

    @staticmethod
    def _tr(key: str, default: str) -> str:
        return LanguageBridge.translate(key, default)

    @staticmethod
    def _esc(value: Any) -> str:
        if value is None:
            return ""
        return html.escape(str(value), quote=False)

    @classmethod
    def _yes_no(cls, flag: bool) -> str:
        return cls._tr("audit_pdf_val_yes", "Áno") if flag else cls._tr("audit_pdf_val_no", "Nie")

    @classmethod
    def _badge_markup(cls, label: str, styles: dict[str, Any], badge_key: Optional[str] = None) -> str:
        key = (badge_key or label or "UNKNOWN").upper()
        bg_hex, fg_hex = styles["badges"].get(key, styles["badges"]["UNKNOWN"])
        return (
            f'<font backColor="{bg_hex}" color="{fg_hex}">'
            f'<b>&nbsp;{cls._esc(label)}&nbsp;</b>'
            f'</font>'
        )

    @classmethod
    def _make_styled_table(cls, data_rows: list[list[Any]], col_widths: list[float], styles: dict[str, Any]):
        from reportlab.platypus import Table, TableStyle

        t = Table(data_rows, colWidths=col_widths, repeatRows=1)
        cmds = [
            ("BACKGROUND", (0, 0), (-1, 0), styles["th_bg"]),
            ("TOPPADDING", (0, 0), (-1, 0), styles["th_pad_v"]),
            ("BOTTOMPADDING", (0, 0), (-1, 0), styles["th_pad_v"]),
            ("LEFTPADDING", (0, 0), (-1, -1), styles["td_pad_h"]),
            ("RIGHTPADDING", (0, 0), (-1, -1), styles["td_pad_h"]),
            ("TOPPADDING", (0, 1), (-1, -1), styles["td_pad_v"]),
            ("BOTTOMPADDING", (0, 1), (-1, -1), styles["td_pad_v"]),
            ("GRID", (0, 0), (-1, -1), styles["border_w"], styles["border_col"]),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ]
        for r_idx in range(1, len(data_rows)):
            bg = styles["even_bg"] if r_idx % 2 == 0 else styles["odd_bg"]
            cmds.append(("BACKGROUND", (0, r_idx), (-1, r_idx), bg))

        t.setStyle(TableStyle(cmds))
        return t

    @classmethod
    def _add_kv_section(
        cls,
        title_text: str,
        col1_hdr: str,
        col2_hdr: str,
        pairs: list[tuple[str, Any]],
        elements: list[Any],
        styles: dict[str, Any],
        usable_w: float,
    ) -> None:
        from reportlab.platypus import CondPageBreak, Paragraph, Spacer

        elements.append(CondPageBreak(130))
        elements.append(Paragraph(cls._esc(title_text), styles["p_h2"]))
        elements.append(Spacer(1, 5))

        rows: list[list[Any]] = [
            [Paragraph(cls._esc(col1_hdr), styles["p_th"]), Paragraph(cls._esc(col2_hdr), styles["p_th"])]
        ]
        for k, v in pairs:
            rows.append([
                Paragraph(cls._esc(k), styles["p_kv_key"]),
                Paragraph(cls._esc(v), styles["p_td"]),
            ])

        key_w = 165.0
        elements.append(cls._make_styled_table(rows, [key_w, usable_w - key_w], styles))
        elements.append(Spacer(1, 12))

    # =========================================================================
    # STAVAČE JEDNOTLIVÝCH SEKCIÍ (BEZ BIRTH CERTIFICATE!)
    # =========================================================================

    @classmethod
    def _add_section_header(cls, data: dict[str, Any], elements: list[Any], styles: dict[str, Any], usable_w: float) -> None:
        from reportlab.platypus import Paragraph, Spacer, Table, TableStyle

        env = data.get("environment") or {}
        venv_name = env.get("venv_name") or "-"
        project_name = env.get("project_name") or "-"
        generated_at = data.get("generated_at") or "-"

        kicker = cls._esc(cls._tr("audit_pdf_hdr_kicker", "VENVHUB PRO — KOMPLETNÝ AUDIT PROSTREDIA"))
        subtitle = cls._esc(
            cls._tr("audit_pdf_hdr_subtitle_fmt", "Projekt: {project} | Generované: {dt}").format(
                project=project_name, dt=generated_at
            )
        )
        callout = cls._esc(
            cls._tr(
                "audit_pdf_hdr_callout",
                "Tento dokument predstavuje kompletný technický, licenčný a bezpečnostný audit "
                "virtuálneho prostredia zostavený zo živých dát, metadát balíčkov, Linkera, "
                "pip -e projektov a zvoleného bezpečnostného skenera.",
            )
        )

        elements.append(Paragraph(kicker, styles["p_kicker"]))
        elements.append(Spacer(1, 2))
        elements.append(Paragraph(cls._esc(venv_name), styles["p_title"]))
        elements.append(Spacer(1, 2))
        elements.append(Paragraph(subtitle, styles["p_subtitle"]))
        elements.append(Spacer(1, 8))

        callout_tab = Table([[Paragraph(callout, styles["p_callout"])]], colWidths=[usable_w])
        callout_tab.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, -1), styles["callout_bg"]),
            ("LINELEFT", (0, 0), (0, -1), styles["callout_border_w"], styles["callout_border"]),
            ("TOPPADDING", (0, 0), (-1, -1), styles["callout_pv"]),
            ("BOTTOMPADDING", (0, 0), (-1, -1), styles["callout_pv"]),
            ("LEFTPADDING", (0, 0), (-1, -1), styles["callout_ph"]),
            ("RIGHTPADDING", (0, 0), (-1, -1), styles["callout_ph"]),
        ]))
        elements.append(callout_tab)
        elements.append(Spacer(1, 14))

    @classmethod
    def _add_section_identification(cls, data: dict[str, Any], elements: list[Any], styles: dict[str, Any], usable_w: float) -> None:
        env = data.get("environment") or {}
        disk = env.get("disk") or {}

        disk_str = f"{disk.get('size_formatted', '0.00 MB')} ({disk.get('items_count', 0)})"
        free_str = f"{disk.get('free_space_mb', 0.0)} MB"

        pairs = [
            (cls._tr("audit_pdf_lbl_venv_name", "Názov prostredia"), env.get("venv_name") or "-"),
            (cls._tr("audit_pdf_lbl_venv_path", "Cesta k prostrediu"), env.get("venv_path") or "-"),
            (cls._tr("audit_pdf_lbl_project", "Projekt"), env.get("project_name") or "-"),
            (cls._tr("audit_pdf_lbl_project_path", "Cesta k projektu"), env.get("project_path") or "-"),
            (cls._tr("audit_pdf_lbl_pkg_manager", "Správca balíčkov"), str(env.get("package_manager") or "pip").upper()),
            (cls._tr("audit_pdf_lbl_portable_mode", "Portable režim aplikácie"), cls._yes_no(bool(env.get("is_portable_app")))),
            (cls._tr("audit_pdf_lbl_system_venv", "Systémový typ venvu"), cls._yes_no(bool(env.get("is_system_venv")))),
            (cls._tr("audit_pdf_lbl_portability_ok", "Prístup (Portability Guard)"), cls._yes_no(bool(env.get("portability_access_allowed", True)))),
            (cls._tr("audit_pdf_lbl_disk_size", "Veľkosť prostredia na disku"), disk_str),
            (cls._tr("audit_pdf_lbl_disk_free", "Voľné miesto na disku"), free_str),
            (cls._tr("audit_pdf_lbl_generated_at", "Dátum a čas auditu"), data.get("generated_at") or "-"),
        ]
        cls._add_kv_section(
            cls._tr("audit_pdf_sec_ident_title", "1. Identifikácia prostredia a disku"),
            cls._tr("audit_pdf_col_parameter", "Parameter"),
            cls._tr("audit_pdf_col_value", "Hodnota"),
            pairs, elements, styles, usable_w,
        )

    @classmethod
    def _add_section_summary(cls, data: dict[str, Any], elements: list[Any], styles: dict[str, Any], usable_w: float) -> None:
        summary = data.get("summary") or {}
        cats = summary.get("category_counts") or {}
        srcs = summary.get("source_summary") or {}
        dep_chk = summary.get("dependency_check") or {}

        if dep_chk.get("checked"):
            dep_status = (
                cls._tr("audit_pdf_dep_check_ok", "OK (bez konfliktov)")
                if dep_chk.get("ok")
                else cls._tr("audit_pdf_dep_check_fail", "Konflikty zistené")
            )
            if dep_chk.get("output"):
                dep_status = f"{dep_status} — {dep_chk['output']}"
        else:
            dep_status = cls._tr("audit_pdf_dep_check_skipped", "Nekontrolované")

        src_text = ", ".join(f"{k}: {v}" for k, v in srcs.items()) if srcs else "-"

        pairs = [
            (cls._tr("audit_pdf_sum_total", "Celkový počet balíčkov"), str(summary.get("total_packages", 0))),
            (cls._tr("audit_pdf_sum_outdated", "Zastarané balíčky (dostupná novšia verzia)"), str(summary.get("outdated_count", 0))),
            (cls._tr("audit_pdf_sum_reqs", "Projektové požiadavky (requirements.txt)"), str(cats.get("packages", 0))),
            (cls._tr("audit_pdf_sum_explicit", "Manuálne (explicit)"), str(cats.get("explicit", 0))),
            (cls._tr("audit_pdf_sum_editable", "Editovateľné projekty (pip -e)"), str(cats.get("editable", 0))),
            (cls._tr("audit_pdf_sum_linker", "Linker závislosti"), str(cats.get("linker", 0))),
            (cls._tr("audit_pdf_sum_system", "Systémové balíčky venvu"), str(cats.get("system", 0))),
            (cls._tr("audit_pdf_sum_orphans", "Siroty (bez vlastníka)"), str(cats.get("orphans", 0))),
            (cls._tr("audit_pdf_sum_sources", "Rozloženie podľa pôvodu"), src_text),
            (cls._tr("audit_pdf_sum_dep_check", "Kontrola integrity (check)"), dep_status),
        ]
        cls._add_kv_section(
            cls._tr("audit_pdf_sec_summary_title", "2. Súhrn prostredia a integrita závislostí"),
            cls._tr("audit_pdf_col_metric", "Ukazovateľ"),
            cls._tr("audit_pdf_col_value", "Hodnota"),
            pairs, elements, styles, usable_w,
        )

    @classmethod
    def _add_section_runtime(cls, data: dict[str, Any], elements: list[Any], styles: dict[str, Any], usable_w: float) -> None:
        rt = data.get("runtime") or {}
        env = data.get("environment") or {}
        uv = rt.get("uv") or {}
        pep508 = rt.get("pep508_environment") or {}
        pyvenv = env.get("pyvenv_cfg") or {}

        pep_str = (
            f"sys_platform={pep508.get('sys_platform', '-')}, "
            f"os={pep508.get('os_name', '-')}, "
            f"arch={pep508.get('platform_machine', '-')}, "
            f"impl={pep508.get('implementation_name', '-')}"
        ) if pep508 else "-"

        cfg_str = ", ".join(f"{k}={v}" for k, v in pyvenv.items()) if pyvenv else "-"
        uv_str = f"{uv.get('status', 'UNKNOWN')} | v{uv.get('version') or '-'} | {uv.get('executable') or '-'}"

        pairs = [
            (cls._tr("audit_pdf_rt_py_ver", "Verzia Pythonu"), rt.get("python_full_version") or rt.get("python_version") or "-"),
            (cls._tr("audit_pdf_rt_origin", "Pôvod interpretra"), rt.get("origin") or "UNKNOWN"),
            (cls._tr("audit_pdf_rt_pip_status", "Stav PIP"), rt.get("pip_status") or "UNKNOWN"),
            (cls._tr("audit_pdf_rt_venv_exe", "Interpreter vo venv"), rt.get("venv_python_exe") or "-"),
            (cls._tr("audit_pdf_rt_parent_exe", "Rodičovský interpreter"), rt.get("parent_python_exe") or "-"),
            (cls._tr("audit_pdf_rt_uv", "UV nástroj"), uv_str),
            (cls._tr("audit_pdf_rt_pep508", "PEP 508 parametre"), pep_str),
            (cls._tr("audit_pdf_rt_pyvenv_cfg", "Konfigurácia pyvenv.cfg"), cfg_str),
        ]
        cls._add_kv_section(
            cls._tr("audit_pdf_sec_runtime_title", "3. Python Runtime a prostredie (PEP 508)"),
            cls._tr("audit_pdf_col_parameter", "Parameter"),
            cls._tr("audit_pdf_col_value", "Hodnota"),
            pairs, elements, styles, usable_w,
        )

    @classmethod
    def _add_section_security(cls, data: dict[str, Any], elements: list[Any], styles: dict[str, Any], usable_w: float) -> None:
        from reportlab.platypus import CondPageBreak, Paragraph, Spacer

        sec = data.get("security") or {}
        prov = sec.get("provider") or {}
        sev_counts = sec.get("severity_counts") or {}
        sec_pkgs = sec.get("packages") or {}

        prov_name = prov.get("display_name") or prov.get("id") or "-"
        prov_web = prov.get("website_url") or ""
        prov_text = f"{prov_name} ({prov.get('id', '-')})"
        if prov_web:
            prov_text += f" — {prov_web}"

        sev_summary = (
            f"CRITICAL: {sev_counts.get('CRITICAL', 0)} | "
            f"HIGH: {sev_counts.get('HIGH', 0)} | "
            f"MEDIUM: {sev_counts.get('MEDIUM', 0)} | "
            f"LOW: {sev_counts.get('LOW', 0)} | "
            f"UNKNOWN: {sev_counts.get('UNKNOWN', 0)}"
        )

        pairs = [
            (cls._tr("audit_pdf_sec_provider", "Zvolený auditor"), prov_text),
            (cls._tr("audit_pdf_sec_status", "Celkový stav auditu"), str(sec.get("status") or "SKIPPED")),
            (cls._tr("audit_pdf_sec_scanned", "Skenovaných balíčkov"), str(sec.get("total_scanned", 0))),
            (cls._tr("audit_pdf_sec_vuln_pkgs", "Zraniteľných balíčkov"), str(sec.get("vulnerable_count", 0))),
            (cls._tr("audit_pdf_sec_sev_dist", "Rozloženie závažnosti"), sev_summary),
        ]
        if sec.get("error_message"):
            pairs.append((cls._tr("audit_pdf_sec_error", "Poznámka / Chyba skenera"), sec["error_message"]))

        cls._add_kv_section(
            cls._tr("audit_pdf_sec_security_title", "4. Bezpečnostný audit a zraniteľnosti"),
            cls._tr("audit_pdf_col_parameter", "Parameter"),
            cls._tr("audit_pdf_col_value", "Hodnota"),
            pairs, elements, styles, usable_w,
        )

        vuln_rows: list[list[Any]] = []
        muted = styles["muted_hex"]
        for pkg_name in sorted(sec_pkgs.keys()):
            p_info = sec_pkgs[pkg_name] or {}
            if str(p_info.get("status", "")).upper() != "VULNERABLE":
                continue
            inst_ver = p_info.get("installed_version") or "-"
            for raw_v in (p_info.get("vulns") or []):
                v = raw_v.to_dict() if hasattr(raw_v, "to_dict") else raw_v
                if not isinstance(v, dict):
                    continue
                v_id = str(v.get("vuln_id") or v.get("id") or "").strip()
                c_id = str(v.get("cve_id") or v.get("cve") or "").strip()
                if v_id and c_id and c_id.upper() != v_id.upper():
                    id_markup = f"{cls._esc(v_id)}<br/>{cls._esc(c_id)}"
                else:
                    id_markup = cls._esc(v_id or c_id or "UNKNOWN")

                sev = str(v.get("severity") or p_info.get("severity") or "UNKNOWN").upper()
                fix_ver = str(v.get("fixed_version") or p_info.get("fixed_version") or "").strip() or "-"
                v_summary = cls._esc(v.get("summary") or "-")
                v_url = str(v.get("details_url") or v.get("url") or "").strip()
                if v_url:
                    v_summary += f'<br/><font color="{muted}">{cls._esc(v_url)}</font>'

                vuln_rows.append([
                    Paragraph(f"<b>{cls._esc(pkg_name)}</b><br/><font color=\"{muted}\">{cls._esc(inst_ver)}</font>", styles["p_td"]),
                    Paragraph(cls._badge_markup(sev, styles), styles["p_td"]),
                    Paragraph(id_markup, styles["p_mono"]),
                    Paragraph(cls._esc(fix_ver), styles["p_mono"]),
                    Paragraph(v_summary, styles["p_td"]),
                ])

        if vuln_rows:
            elements.append(CondPageBreak(120))
            elements.append(Paragraph(cls._esc(cls._tr("audit_pdf_sec_findings_title", "Nájdené zraniteľnosti")), styles["p_h3"]))
            elements.append(Spacer(1, 4))
            hdr = [
                Paragraph(cls._esc(cls._tr("audit_pdf_col_package", "Balíček")), styles["p_th"]),
                Paragraph(cls._esc(cls._tr("audit_pdf_col_severity", "Závažnosť")), styles["p_th"]),
                Paragraph(cls._esc(cls._tr("audit_pdf_col_vuln_id", "ID / CVE")), styles["p_th"]),
                Paragraph(cls._esc(cls._tr("audit_pdf_col_fixed_in", "Opravené v")), styles["p_th"]),
                Paragraph(cls._esc(cls._tr("audit_pdf_col_description", "Popis")), styles["p_th"]),
            ]
            widths = [95.0, 70.0, 110.0, 62.0, usable_w - 337.0]
            elements.append(cls._make_styled_table([hdr] + vuln_rows, widths, styles))
            elements.append(Spacer(1, 12))
        else:
            ok_msg = cls._tr("audit_pdf_sec_no_vulns", "V prostredí neboli detegované žiadne známe zraniteľnosti.")
            elements.append(Paragraph(cls._esc(ok_msg), styles["p_note"]))
            elements.append(Spacer(1, 10))

    @classmethod
    def _add_section_linker(cls, data: dict[str, Any], elements: list[Any], styles: dict[str, Any], usable_w: float) -> None:
        from reportlab.platypus import CondPageBreak, Paragraph, Spacer

        modules = data.get("linker_modules") or []
        title = cls._tr("audit_pdf_sec_linker_title", "5. Lokálny Linker — vlastné moduly a licencie")
        elements.append(CondPageBreak(120))
        elements.append(Paragraph(cls._esc(title), styles["p_h2"]))
        elements.append(Spacer(1, 5))

        if not modules:
            empty_msg = cls._tr("audit_pdf_linker_empty", "Žiadne pripojené Linker moduly.")
            elements.append(Paragraph(cls._esc(empty_msg), styles["p_note"]))
            elements.append(Spacer(1, 10))
            return

        hdr = [
            Paragraph(cls._esc(cls._tr("audit_pdf_col_module", "Modul")), styles["p_th"]),
            Paragraph(cls._esc(cls._tr("audit_pdf_col_license", "Licencia")), styles["p_th"]),
            Paragraph(cls._esc(cls._tr("audit_pdf_col_meta_git", "Popis, autor a Git")), styles["p_th"]),
            Paragraph(cls._esc(cls._tr("audit_pdf_col_ide_int", "IDE & Cesta")), styles["p_th"]),
        ]
        rows = [hdr]
        muted = styles["muted_hex"]

        for mod in modules:
            name = mod.get("name") or mod.get("module_name") or "-"
            ver = mod.get("version") or "-"
            lic = mod.get("license") or cls._tr("audit_pdf_val_unspecified", "Neuvedená")
            if mod.get("license_source"):
                lic = f"{lic}<br/><font color=\"{muted}\">({mod['license_source']})</font>"

            info_parts = []
            desc = mod.get("short_description") or mod.get("description") or ""
            if desc:
                info_parts.append(cls._esc(desc))
            if mod.get("author"):
                info_parts.append(f"{cls._esc(cls._tr('audit_pdf_lbl_author', 'Autor'))}: {cls._esc(mod['author'])}")
            git = mod.get("git") or {}
            if git.get("is_git_repo"):
                git_txt = git.get("remote_url") or "-"
                if git.get("branch"):
                    git_txt += f" [{git['branch']}]"
                if git.get("commit"):
                    git_txt += f" @{git['commit'][:8]}"
                info_parts.append(f'<font color="{muted}">Git: {cls._esc(git_txt)}</font>')

            vsc = mod.get("vscode_integration") or {}
            ide_parts = []
            if mod.get("disk_path"):
                ide_parts.append(f'<font color="{muted}">{cls._esc(mod["disk_path"])}</font>')
            if vsc.get("extensions"):
                ide_parts.append(f"Ext: {cls._esc(', '.join(vsc['extensions']))}")
            if vsc.get("tasks_labels"):
                ide_parts.append(f"Tasks: {cls._esc(', '.join(vsc['tasks_labels']))}")

            rows.append([
                Paragraph(f"<b>{cls._esc(name)}</b><br/><font color=\"{muted}\">v{cls._esc(ver)}</font>", styles["p_td"]),
                Paragraph(lic, styles["p_td"]),
                Paragraph("<br/>".join(info_parts) if info_parts else "-", styles["p_td"]),
                Paragraph("<br/>".join(ide_parts) if ide_parts else "-", styles["p_td"]),
            ])

        widths = [105.0, 85.0, 170.0, usable_w - 360.0]
        elements.append(cls._make_styled_table(rows, widths, styles))
        elements.append(Spacer(1, 12))

    @classmethod
    def _add_section_editable(cls, data: dict[str, Any], elements: list[Any], styles: dict[str, Any], usable_w: float) -> None:
        from reportlab.platypus import CondPageBreak, Paragraph, Spacer

        projects = data.get("editable_projects") or []
        title = cls._tr("audit_pdf_sec_editable_title", "6. Editovateľné projekty (pip -e) — metadáta a licencie")
        elements.append(CondPageBreak(120))
        elements.append(Paragraph(cls._esc(title), styles["p_h2"]))
        elements.append(Spacer(1, 5))

        if not projects:
            empty_msg = cls._tr("audit_pdf_editable_empty", "Žiadne nainštalované editovateľné (pip -e) projekty.")
            elements.append(Paragraph(cls._esc(empty_msg), styles["p_note"]))
            elements.append(Spacer(1, 10))
            return

        hdr = [
            Paragraph(cls._esc(cls._tr("audit_pdf_col_project_pkg", "Projekt / Balíček")), styles["p_th"]),
            Paragraph(cls._esc(cls._tr("audit_pdf_col_license", "Licencia")), styles["p_th"]),
            Paragraph(cls._esc(cls._tr("audit_pdf_col_source_meta", "Autori, popis a manifesty")), styles["p_th"]),
            Paragraph(cls._esc(cls._tr("audit_pdf_col_path_git", "Cesta a Git")), styles["p_th"]),
        ]
        rows = [hdr]
        muted = styles["muted_hex"]

        for ed in projects:
            name = ed.get("name") or ed.get("package_name") or "-"
            inst_v = ed.get("installed_version") or "-"
            src_v = ed.get("source_version") or ""
            ver_disp = f"{inst_v} / src: {src_v}" if src_v and src_v != inst_v else inst_v

            lic = ed.get("license") or cls._tr("audit_pdf_val_unspecified", "Neuvedená")
            if ed.get("license_source"):
                lic = f"{lic}<br/><font color=\"{muted}\">({ed['license_source']})</font>"

            meta_parts = []
            if ed.get("description"):
                meta_parts.append(cls._esc(ed["description"]))
            if ed.get("authors"):
                meta_parts.append(f"{cls._esc(cls._tr('audit_pdf_lbl_authors', 'Autori'))}: {cls._esc(', '.join(ed['authors']))}")
            if ed.get("requires_python"):
                meta_parts.append(f"Python: {cls._esc(ed['requires_python'])}")
            if ed.get("manifest_files"):
                meta_parts.append(f"Manifest: {cls._esc(', '.join(ed['manifest_files']))}")

            path_parts = []
            if ed.get("disk_path"):
                path_parts.append(f'<font color="{muted}">{cls._esc(ed["disk_path"])}</font>')
            git = ed.get("git") or {}
            if git.get("is_git_repo"):
                git_txt = git.get("remote_url") or "-"
                if git.get("branch"):
                    git_txt += f" [{git['branch']}]"
                if git.get("commit"):
                    git_txt += f" @{git['commit'][:8]}"
                path_parts.append(f'<font color="{muted}">Git: {cls._esc(git_txt)}</font>')

            rows.append([
                Paragraph(f"<b>{cls._esc(name)}</b><br/><font color=\"{muted}\">v{cls._esc(ver_disp)}</font>", styles["p_td"]),
                Paragraph(lic, styles["p_td"]),
                Paragraph("<br/>".join(meta_parts) if meta_parts else "-", styles["p_td"]),
                Paragraph("<br/>".join(path_parts) if path_parts else "-", styles["p_td"]),
            ])

        widths = [110.0, 85.0, 165.0, usable_w - 360.0]
        elements.append(cls._make_styled_table(rows, widths, styles))
        elements.append(Spacer(1, 12))

    @classmethod
    def _add_section_requirements_apt(cls, data: dict[str, Any], elements: list[Any], styles: dict[str, Any], usable_w: float) -> None:
        env = data.get("environment") or {}
        req = env.get("requirements_file") or {}
        apt = data.get("apt_state") or {}

        req_desc = (
            f"{req.get('path', '-')} | "
            f"{cls._tr('audit_pdf_req_declared', 'Deklarované')}: {req.get('total_declared', 0)}, "
            f"{cls._tr('audit_pdf_req_locked', 'Zamknuté')}: {req.get('locked_count', 0)}, "
            f"{cls._tr('audit_pdf_req_unlocked', 'Otvorené')}: {req.get('unlocked_count', 0)}"
        ) if req.get("exists") else cls._tr("audit_pdf_req_missing", "Súbor requirements.txt nebol nájdený")

        def _fmt_list(items: list[str]) -> str:
            return ", ".join(sorted(items)) if items else "-"

        def _fmt_bounds(bounds: dict[str, list[str]]) -> str:
            if not bounds:
                return "-"
            return "; ".join(f"{p} -> [{', '.join(kids)}]" for p, kids in sorted(bounds.items()))

        origins = apt.get("package_origins") or {}
        origins_str = "; ".join(f"{k}: {v}" for k, v in sorted(origins.items())) if origins else "-"

        pairs = [
            ("requirements.txt", req_desc),
            (cls._tr("audit_pdf_apt_valid", "APT stav (venvhub_apt_state.json)"), cls._yes_no(bool(apt.get("valid")))),
            ("system_packages", _fmt_list(apt.get("system_packages") or [])),
            ("explicit", _fmt_list(apt.get("explicit") or [])),
            ("explicit_extras_bound", _fmt_bounds(apt.get("explicit_extras_bound") or {})),
            ("requirements_cache", _fmt_list(apt.get("requirements_cache") or [])),
            ("requirements_extras_bound", _fmt_bounds(apt.get("requirements_extras_bound") or {})),
            ("package_origins", origins_str),
        ]
        cls._add_kv_section(
            cls._tr("audit_pdf_sec_apt_title", "7. Stav requirements.txt a APT evidencie"),
            cls._tr("audit_pdf_col_category", "Kategória"),
            cls._tr("audit_pdf_col_items", "Položky / Konfigurácia"),
            pairs, elements, styles, usable_w,
        )

    @classmethod
    def _add_section_licenses(cls, data: dict[str, Any], elements: list[Any], styles: dict[str, Any], usable_w: float) -> None:
        from reportlab.platypus import CondPageBreak, Paragraph, Spacer

        summary = data.get("summary") or {}
        lic_map = summary.get("license_summary") or {}
        total = max(1, int(summary.get("total_packages") or len(data.get("packages") or {}) or 1))

        title = cls._tr("audit_pdf_sec_licenses_title", "8. Súhrn licencií balíčkov v prostredí")
        elements.append(CondPageBreak(120))
        elements.append(Paragraph(cls._esc(title), styles["p_h2"]))
        elements.append(Spacer(1, 5))

        if not lic_map:
            empty_msg = cls._tr("audit_pdf_licenses_empty", "Žiadne dáta o licenciách.")
            elements.append(Paragraph(cls._esc(empty_msg), styles["p_note"]))
            elements.append(Spacer(1, 10))
            return

        hdr = [
            Paragraph(cls._esc(cls._tr("audit_pdf_col_license", "Licencia")), styles["p_th"]),
            Paragraph(cls._esc(cls._tr("audit_pdf_col_count", "Počet balíčkov")), styles["p_th"]),
            Paragraph(cls._esc(cls._tr("audit_pdf_col_share", "Podiel")), styles["p_th"]),
        ]
        rows = [hdr]
        for lic_name, cnt in lic_map.items():
            pct = (cnt / total) * 100.0
            rows.append([
                Paragraph(f"<b>{cls._esc(lic_name)}</b>", styles["p_td"]),
                Paragraph(str(cnt), styles["p_mono"]),
                Paragraph(f"{pct:.1f}%", styles["p_mono"]),
            ])

        widths = [usable_w - 180.0, 90.0, 90.0]
        elements.append(cls._make_styled_table(rows, widths, styles))
        elements.append(Spacer(1, 12))

    @classmethod
    def _add_packages_table(
        cls,
        data: dict[str, Any],
        title_text: str,
        filter_fn: Callable[[dict[str, Any]], bool],
        elements: list[Any],
        styles: dict[str, Any],
        usable_w: float,
    ) -> None:
        from reportlab.platypus import CondPageBreak, Paragraph, Spacer

        pkgs_dict = data.get("packages") or {}
        elements.append(CondPageBreak(140))
        elements.append(Paragraph(cls._esc(title_text), styles["p_h2"]))
        elements.append(Spacer(1, 5))

        hdr = [
            Paragraph("#", styles["p_th"]),
            Paragraph(cls._esc(cls._tr("audit_pdf_col_package_author", "Balíček & Autor")), styles["p_th"]),
            Paragraph(cls._esc(cls._tr("audit_pdf_col_ver_license", "Verzia & Licencia")), styles["p_th"]),
            Paragraph(cls._esc(cls._tr("audit_pdf_col_source_owners", "Pôvod, vlastníci & závislosti")), styles["p_th"]),
            Paragraph(cls._esc(cls._tr("audit_pdf_col_security", "Bezpečnosť")), styles["p_th"]),
        ]
        rows = [hdr]
        muted = styles["muted_hex"]
        counter = 0

        for norm_name in sorted(pkgs_dict.keys()):
            pkg = pkgs_dict[norm_name]
            if not filter_fn(pkg):
                continue
            counter += 1

            # 1. Balíček & Autor & Homepage
            name = pkg.get("name") or norm_name
            name_lines = [f"<b>{cls._esc(name)}</b>"]
            if pkg.get("author"):
                name_lines.append(f'<font color="{muted}">{cls._esc(pkg["author"])}</font>')
            if pkg.get("homepage"):
                name_lines.append(f'<font color="{muted}">{cls._esc(pkg["homepage"])}</font>')

            # 2. Verzia & Outdated & Licencia
            ver = pkg.get("version") or "-"
            latest = pkg.get("latest_version") or ver
            lic = pkg.get("license") or cls._tr("audit_pdf_val_unspecified", "Neuvedená")
            ver_lines = [f"<b>{cls._esc(ver)}</b>"]
            if pkg.get("is_outdated"):
                ver_lines.append(cls._badge_markup(f"→ {latest}", styles, badge_key="OUTDATED"))
            ver_lines.append(f'<font color="{muted}">{cls._esc(lic)}</font>')

            # 3. Pôvod, Vlastníci & Závislosti
            src = pkg.get("source") or {}
            src_type = str(src.get("type") or "pypi").upper()
            src_header = f"<b>{cls._esc(src_type)}</b>"
            if pkg.get("installer"):
                src_header += f' <font color="{muted}">({cls._esc(pkg["installer"])})</font>'

            detail_lines = [src_header]
            if src.get("origin"):
                detail_lines.append(f'<font color="{muted}">{cls._esc(src["origin"])}</font>')
            if src.get("commit_id"):
                detail_lines.append(f'<font color="{muted}">commit: {cls._esc(src["commit_id"][:10])}</font>')

            apt = pkg.get("apt") or {}
            deps = pkg.get("dependencies") or {}
            owners = apt.get("owners") or []
            owners_txt = (
                cls._esc(", ".join(owners))
                if owners
                else cls._esc(cls._tr("audit_pdf_owner_transitive", "Tranzitívna / Bez vlastníka"))
            )
            detail_lines.append(owners_txt)
            if apt.get("is_orphan"):
                detail_lines.append(cls._badge_markup("ORPHAN", styles, badge_key="HIGH"))
            if deps.get("requires"):
                detail_lines.append(f'<font color="{muted}">Req: {cls._esc(", ".join(deps["requires"]))}</font>')
            if deps.get("parents"):
                detail_lines.append(f'<font color="{muted}">Used by: {cls._esc(", ".join(deps["parents"]))}</font>')

            # 4. Bezpečnosť
            sec = pkg.get("security") or {}
            sec_status = str(sec.get("status") or "UNKNOWN").upper()
            if sec_status == "VULNERABLE":
                max_sev = str(sec.get("max_severity") or "VULNERABLE").upper()
                sec_lines = [
                    cls._badge_markup(max_sev, styles),
                    f'<font color="{muted}">{sec.get("vuln_count", 0)} CVE</font>',
                ]
                if sec.get("fixed_version"):
                    sec_lines.append(f'fix: {cls._esc(sec["fixed_version"])}')
            else:
                sec_lines = [cls._badge_markup(sec_status, styles)]

            rows.append([
                Paragraph(f"{counter:02d}", styles["p_mono"]),
                Paragraph("<br/>".join(name_lines), styles["p_td"]),
                Paragraph("<br/>".join(ver_lines), styles["p_td"]),
                Paragraph("<br/>".join(detail_lines), styles["p_td"]),
                Paragraph("<br/>".join(sec_lines), styles["p_td"]),
            ])

        if counter == 0:
            empty_msg = cls._tr("audit_pdf_pkgs_empty", "Žiadne balíčky nezodpovedajú tomuto filtru.")
            elements.append(Paragraph(cls._esc(empty_msg), styles["p_note"]))
            elements.append(Spacer(1, 10))
            return

        # 5 čistých širokých stĺpcov na A4 (523 pt): nič sa neláme po písmenkách
        widths = [26.0, 130.0, 105.0, usable_w - 335.0, 74.0]
        elements.append(cls._make_styled_table(rows, widths, styles))
        elements.append(Spacer(1, 12))

    @classmethod
    def _add_section_packages_full(cls, data: dict[str, Any], elements: list[Any], styles: dict[str, Any], usable_w: float) -> None:
        title = cls._tr("audit_pdf_sec_packages_full_title", "9. Kompletný audit všetkých balíčkov v prostredí")
        cls._add_packages_table(data, title, lambda pkg: True, elements, styles, usable_w)

    @classmethod
    def _add_section_packages_flagged(cls, data: dict[str, Any], elements: list[Any], styles: dict[str, Any], usable_w: float) -> None:
        title = cls._tr("audit_pdf_sec_packages_flagged_title", "5. Zraniteľné, zastarané a neštandardné balíčky")
        cls._add_packages_table(
            data,
            title,
            lambda pkg: (
                str((pkg.get("security") or {}).get("status", "")).upper() == "VULNERABLE"
                or bool(pkg.get("is_outdated"))
                or bool((pkg.get("apt") or {}).get("is_orphan"))
                or (pkg.get("source") or {}).get("type", "pypi") != "pypi"
            ),
            elements,
            styles,
            usable_w,
        )