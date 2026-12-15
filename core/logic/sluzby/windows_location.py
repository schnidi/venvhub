#----------------------------------------
# Súbor: core/logic/sluzby/windows_location.py
#----------------------------------------

import os
import sys
import json
import weakref
from PyQt6.QtWidgets import QWidget
from PyQt6.QtCore import (
    QObject,
    QEvent,
    QPoint,
    QRect,
    Qt,
    QTimer,
    QAbstractNativeEventFilter,
)
from PyQt6.QtGui import QGuiApplication

try:
    from PyQt6 import sip
except ImportError:
    sip = None

from core._path import Paths
from core.logic.sluzby.system.os_detector import OSDetector
from core.logic.sluzby.system.os_detector_states import OSType, OSKey


if sys.platform == "win32":
    import ctypes
    import ctypes.wintypes as _wintypes

    class _WinPOINT(ctypes.Structure):
        _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]

    class _WinMINMAXINFO(ctypes.Structure):
        _fields_ = [
            ("ptReserved", _WinPOINT),
            ("ptMaxSize", _WinPOINT),
            ("ptMaxPosition", _WinPOINT),
            ("ptMinTrackSize", _WinPOINT),
            ("ptMaxTrackSize", _WinPOINT),
        ]

    class _WinRECT(ctypes.Structure):
        _fields_ = [
            ("left", ctypes.c_long),
            ("top", ctypes.c_long),
            ("right", ctypes.c_long),
            ("bottom", ctypes.c_long),
        ]

    class _WinMONITORINFO(ctypes.Structure):
        _fields_ = [
            ("cbSize", ctypes.c_ulong),
            ("rcMonitor", _WinRECT),
            ("rcWork", _WinRECT),
            ("dwFlags", ctypes.c_ulong),
        ]

    _user32 = ctypes.windll.user32
    _user32.MonitorFromWindow.argtypes = [_wintypes.HWND, _wintypes.DWORD]
    _user32.MonitorFromWindow.restype = _wintypes.HMONITOR
    _user32.GetMonitorInfoW.argtypes = [_wintypes.HMONITOR, ctypes.POINTER(_WinMONITORINFO)]
    _user32.GetMonitorInfoW.restype = _wintypes.BOOL


class _WindowsNativeMoveFilter(QAbstractNativeEventFilter):
    """
    Na Windows zachytí:
    - WM_GETMINMAXINFO: aby maximalizované FramelessWindowHint okno neprekrylo taskbar,
    - WM_ENTERSIZEMOVE / WM_EXITSIZEMOVE: návrat title baru nad panel po skončení systémového presunu
      a uloženie novej polohy okna.
    """

    WM_GETMINMAXINFO = 0x0024
    WM_ENTERSIZEMOVE = 0x0231
    WM_EXITSIZEMOVE = 0x0232
    MONITOR_DEFAULTTONEAREST = 2
    QWIDGETSIZE_MAX = 16777215

    def __init__(self):
        super().__init__()
        self._guards: weakref.WeakSet["_WindowGuard"] = weakref.WeakSet()

    def register(self, guard: "_WindowGuard"):
        self._guards.add(guard)

    def nativeEventFilter(self, eventType, message):
        if sys.platform != "win32" or not message or bytes(eventType) != b"windows_generic_MSG":
            return False, 0

        try:
            msg = _wintypes.MSG.from_address(int(message))
            if msg.message not in (
                self.WM_GETMINMAXINFO,
                self.WM_ENTERSIZEMOVE,
                self.WM_EXITSIZEMOVE,
            ):
                return False, 0

            hwnd = int(msg.hwnd or 0)
            for guard in list(self._guards):
                target = guard.target
                if (
                    target is None
                    or not target.testAttribute(Qt.WidgetAttribute.WA_WState_Created)
                    or int(target.winId()) != hwnd
                ):
                    continue

                if msg.message == self.WM_GETMINMAXINFO:
                    if (
                        not target.isFullScreen()
                        and bool(target.windowFlags() & Qt.WindowType.FramelessWindowHint)
                    ):
                        hmon = _user32.MonitorFromWindow(
                            _wintypes.HWND(hwnd), self.MONITOR_DEFAULTTONEAREST
                        )
                        if hmon:
                            mi = _WinMONITORINFO()
                            mi.cbSize = ctypes.sizeof(_WinMONITORINFO)
                            if _user32.GetMonitorInfoW(hmon, ctypes.byref(mi)):
                                mmi = _WinMINMAXINFO.from_address(int(msg.lParam))
                                work = mi.rcWork
                                mon = mi.rcMonitor
                                mmi.ptMaxPosition.x = work.left - mon.left
                                mmi.ptMaxPosition.y = work.top - mon.top
                                mmi.ptMaxSize.x = work.right - work.left
                                mmi.ptMaxSize.y = work.bottom - work.top

                                dpr = max(float(target.devicePixelRatioF()), 1.0)
                                if target.minimumWidth() > 0:
                                    mmi.ptMinTrackSize.x = max(
                                        mmi.ptMinTrackSize.x, round(target.minimumWidth() * dpr)
                                    )
                                if target.minimumHeight() > 0:
                                    mmi.ptMinTrackSize.y = max(
                                        mmi.ptMinTrackSize.y, round(target.minimumHeight() * dpr)
                                    )
                                if target.maximumWidth() < self.QWIDGETSIZE_MAX:
                                    mmi.ptMaxTrackSize.x = round(target.maximumWidth() * dpr)
                                if target.maximumHeight() < self.QWIDGETSIZE_MAX:
                                    mmi.ptMaxTrackSize.y = round(target.maximumHeight() * dpr)
                                return True, 0
                    break

                if target.isVisible():
                    if msg.message == self.WM_ENTERSIZEMOVE:
                        guard._in_system_move = True
                    else:
                        guard._in_system_move = False
                        QTimer.singleShot(0, guard._finish_system_move)
                    break
        except Exception:
            pass

        return False, 0


class _WindowGuard(QObject):
    """Strážca okien udržujúci custom title bar v dostupnej pracovnej ploche a ukladajúci polohu pri zatvorení."""

    def __init__(self, target_window: QWidget, is_windows: bool = False):
        super().__init__(target_window)
        self._target_ref = weakref.ref(target_window)
        self._is_windows = is_windows
        self._adjusting = False
        self._in_system_move = False
        self._app_signals_connected = False

        app = QGuiApplication.instance()
        if app is not None:
            app.screenAdded.connect(self._schedule_clamp)
            app.screenRemoved.connect(self._schedule_clamp)
            app.primaryScreenChanged.connect(self._schedule_clamp)
            app.aboutToQuit.connect(self._disconnect_app_signals)
            self._app_signals_connected = True

        target_window.destroyed.connect(self._on_target_destroyed)

    @property
    def target(self):
        ref = getattr(self, "_target_ref", None)
        return ref() if ref is not None else None

    def _disconnect_app_signals(self, *args):
        if not getattr(self, "_app_signals_connected", False):
            return
        self._app_signals_connected = False

        if sys.is_finalizing():
            return
        if sip is not None and sip.isdeleted(self):
            return

        try:
            if QGuiApplication.closingDown():
                return
            app = QGuiApplication.instance()
            if app is None:
                return
            if sip is not None and sip.isdeleted(app):
                return
            for sig, slot in (
                (app.screenAdded, self._schedule_clamp),
                (app.screenRemoved, self._schedule_clamp),
                (app.primaryScreenChanged, self._schedule_clamp),
                (app.aboutToQuit, self._disconnect_app_signals),
            ):
                try:
                    sig.disconnect(slot)
                except (TypeError, RuntimeError):
                    pass
        except RuntimeError:
            pass

    def _on_target_destroyed(self, *args):
        try:
            self._target_ref = None
        except Exception:
            pass
        self._disconnect_app_signals()

    def _schedule_clamp(self, *args):
        if sys.is_finalizing():
            return
        if sip is not None and sip.isdeleted(self):
            return
        if QGuiApplication.closingDown():
            return
        if self.target is not None:
            QTimer.singleShot(0, self._clamp_widget)

    def _save_now(self):
        target = self.target
        if target is None or getattr(target, "_wl_restoring", False):
            return
        WindowLocation._save_if_named(target)

    def _finish_system_move(self):
        self._clamp_widget()
        self._save_now()

    def eventFilter(self, obj, event):
        target = self.target
        if target is None:
            return False

        try:
            if obj is target and not getattr(self, "_adjusting", False):
                etype = event.type()
                if etype == QEvent.Type.Destroy:
                    self._on_target_destroyed()
                    return False
                if etype in (QEvent.Type.Show, QEvent.Type.Resize):
                    self._clamp_widget()
                elif etype in (QEvent.Type.Close, QEvent.Type.Hide):
                    self._save_now()
                elif etype == QEvent.Type.Move:
                    # Počas ťahania myšou nezasahujeme do pohybu
                    if getattr(target, "_wl_manual_dragging", False) or getattr(target, "_wl_is_dragging", False):
                        return super().eventFilter(obj, event)
                    if not getattr(self, "_is_windows", False) or not getattr(self, "_in_system_move", False):
                        self._clamp_widget()
                elif etype == QEvent.Type.NonClientAreaMouseButtonRelease and getattr(self, "_is_windows", False):
                    self._in_system_move = False
                    QTimer.singleShot(0, self._finish_system_move)
            return super().eventFilter(obj, event)
        except RuntimeError:
            return False

    def _clamp_widget(self):
        if sys.is_finalizing() or (sip is not None and sip.isdeleted(self)):
            return
        target = self.target
        if target is None or (sip is not None and sip.isdeleted(target)):
            return
        try:
            if not target.isVisible():
                return
            if target.isMaximized() or target.isFullScreen():
                return

            nx, ny = WindowLocation._clamp_coordinates(
                target,
                target.x(),
                target.y(),
                allow_seam_crossing=False,
            )
            if nx != target.x() or ny != target.y():
                self._adjusting = True
                try:
                    target.move(nx, ny)
                finally:
                    self._adjusting = False
        except RuntimeError:
            pass


class WindowLocation:
    """
    Univerzálna služba na ukladanie, načítavanie, ťahanie a ochranu pozícií okien
    naprieč jedným alebo viacerými monitormi (Windows aj Linux).
    """

    _win_native_filter = None

    @staticmethod
    def _get_file_path():
        base_dir = os.path.dirname(Paths.get_config_file_path())
        return os.path.join(base_dir, "window_positions.json")

    @staticmethod
    def _load_all() -> dict:
        path = WindowLocation._get_file_path()
        if os.path.exists(path):
            try:
                with open(path, 'r', encoding='utf-8') as f:
                    return json.load(f)
            except Exception:
                pass
        return {}

    @staticmethod
    def _save_all(data: dict):
        path = WindowLocation._get_file_path()
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, 'w', encoding='utf-8') as f:
                json.dump(data, f, indent=4)
        except Exception:
            pass

    @staticmethod
    def _save_if_named(widget: QWidget):
        if widget is None:
            return
        top = widget.window() or widget
        name = getattr(top, "_wl_window_name", None)
        if not name:
            return
        WindowLocation.save_position(top, name)

    @staticmethod
    def save_position(widget: QWidget, window_name: str):
        if widget is None or not window_name:
            return
        top = widget.window() or widget
        top._wl_window_name = window_name
        try:
            if top.isMinimized() or top.isMaximized() or top.isFullScreen():
                return
            x, y = top.x(), top.y()
            if sys.platform == "win32" and (x <= -30000 or y <= -30000):
                return
            plat = (QGuiApplication.platformName() or "").lower()
            if plat.startswith("wayland"):
                return
            data = WindowLocation._load_all()
            new_pos = {"x": x, "y": y}
            if data.get(window_name) == new_pos:
                return
            data[window_name] = new_pos
            WindowLocation._save_all(data)
        except RuntimeError:
            pass

    # =========================================================================
    # OBNOVA POZÍCIE A GUARD (Windows + Linux)
    # =========================================================================

    @staticmethod
    def _ensure_windows_native_filter(guard: _WindowGuard):
        if sys.platform != "win32":
            return
        app = QGuiApplication.instance()
        if app is None:
            return
        if WindowLocation._win_native_filter is None:
            flt = _WindowsNativeMoveFilter()
            app.installNativeEventFilter(flt)
            WindowLocation._win_native_filter = flt
        WindowLocation._win_native_filter.register(guard)

    @staticmethod
    def guard(widget: QWidget):
        """Pripojí strážcu pracovnej plochy pre Windows aj Linux."""
        if widget is None:
            return

        top = widget.window() or widget
        os_type = OSDetector.get(OSKey.OS_TYPE)
        is_windows = (os_type == OSType.WINDOWS.value)

        existing = getattr(top, "_wl_guard", None)
        if existing is None:
            g = _WindowGuard(top, is_windows=is_windows)
            top.installEventFilter(g)
            top._wl_guard = g
            existing = g

        if is_windows:
            WindowLocation._ensure_windows_native_filter(existing)

    @staticmethod
    def clamp_to_workspace(widget: QWidget):
        """Okamžite vráti okno tak, aby bol custom title bar v dostupnej pracovnej ploche."""
        if widget is None:
            return
        top = widget.window() or widget
        if top.isMaximized() or top.isFullScreen():
            return
        nx, ny = WindowLocation._clamp_coordinates(
            top, top.x(), top.y(), allow_seam_crossing=False
        )
        if nx != top.x() or ny != top.y():
            top.move(nx, ny)

    @staticmethod
    def restore_position(widget: QWidget, window_name: str):
        if widget is None:
            return
        top = widget.window() or widget
        top._wl_window_name = window_name
        WindowLocation.guard(top)
        data = WindowLocation._load_all()
        if window_name in data:
            pos = data[window_name]
            x, y = pos.get("x"), pos.get("y")
            if x is not None and y is not None:
                nx, ny = WindowLocation._clamp_coordinates(
                    top, int(x), int(y), allow_seam_crossing=False
                )
                top._wl_restoring = True
                try:
                    top.move(nx, ny)
                finally:
                    top._wl_restoring = False

    # =========================================================================
    # ŤAHANIE OKIEN (oddelená vetva WIN vs. LIN)
    # =========================================================================

    @staticmethod
    def drag_press(widget: QWidget, event):
        if event.button() != Qt.MouseButton.LeftButton:
            return
        top = widget.window() or widget
        if widget is not top:
            top._wl_drag_source = weakref.ref(widget)
        else:
            top._wl_drag_source = None
        WindowLocation.guard(top)
        global_pt = event.globalPosition().toPoint()
        top._wl_drag_old_pos = global_pt
        top._wl_drag_start_local = event.position().toPoint()
        top._wl_drag_start_global = global_pt
        top._wl_drag_start_win_pos = top.pos()
        top._wl_manual_dragging = False
        top._wl_is_dragging = True

    @staticmethod
    def drag_move(widget: QWidget, event):
        top = widget.window() or widget
        old_pos = getattr(top, "_wl_drag_old_pos", None)
        if not old_pos or top.isMaximized() or top.isFullScreen():
            return

        os_type = OSDetector.get(OSKey.OS_TYPE)
        if os_type == OSType.WINDOWS.value:
            WindowLocation._drag_move_windows(top, event, old_pos)
        elif os_type == OSType.LINUX.value:
            WindowLocation._drag_move_linux(top, event, old_pos)

    @staticmethod
    def _drag_move_windows(top: QWidget, event, old_pos):
        """
        Windows vetva: úplne voľný pohyb 1:1 s myšou bez obmedzení a bez trhania.
        Doraz do bezpečnej pracovnej plochy sa uplatní až pri drag_release.
        """
        start_local = getattr(top, "_wl_drag_start_local", None)
        if start_local is not None:
            if (event.position().toPoint() - start_local).manhattanLength() < 4:
                return
            top._wl_drag_start_local = None

        cur_global = event.globalPosition().toPoint()
        start_global = getattr(top, "_wl_drag_start_global", cur_global)
        start_win_pos = getattr(top, "_wl_drag_start_win_pos", top.pos())
        desired = start_win_pos + (cur_global - start_global)

        top._wl_manual_dragging = True
        try:
            top.move(desired)
        finally:
            top._wl_manual_dragging = False
        top._wl_drag_old_pos = cur_global

    @staticmethod
    def _drag_move_linux(top: QWidget, event, old_pos):
        """Linux vetva: pôvodný priamy presun s okamžitým orezaním."""
        start_local = getattr(top, "_wl_drag_start_local", None)
        if start_local is not None:
            if (event.position().toPoint() - start_local).manhattanLength() < 4:
                return
            top._wl_drag_start_local = None

        WindowLocation._drag_move_manual(top, event)

    @staticmethod
    def _drag_move_manual(top: QWidget, event):
        cur_global = event.globalPosition().toPoint()
        start_global = getattr(top, "_wl_drag_start_global", cur_global)
        start_win_pos = getattr(top, "_wl_drag_start_win_pos", top.pos())
        desired = start_win_pos + (cur_global - start_global)

        top._wl_manual_dragging = True
        try:
            nx, ny = WindowLocation._clamp_coordinates(
                top, desired.x(), desired.y(), allow_seam_crossing=True
            )
            if nx != top.x() or ny != top.y():
                top.move(nx, ny)
        finally:
            top._wl_manual_dragging = False
        top._wl_drag_old_pos = cur_global

    @staticmethod
    def drag_release(widget: QWidget, event):
        top = widget.window() or widget
        was_dragging = getattr(top, "_wl_is_dragging", False)

        top._wl_is_dragging = False
        top._wl_drag_old_pos = None
        top._wl_drag_start_local = None
        top._wl_drag_start_global = None
        top._wl_drag_start_win_pos = None
        top._wl_drag_source = None
        top._wl_manual_dragging = False

        if was_dragging and not top.isMaximized() and not top.isFullScreen():
            WindowLocation.clamp_to_workspace(top)
            WindowLocation._save_if_named(top)

    # =========================================================================
    # MULTI-MONITOR HELPERY A VÝPOČET HRANÍC
    # =========================================================================

    @staticmethod
    def _find_title_bar(widget: QWidget):
        bar = getattr(widget, "title_bar", None)
        if isinstance(bar, QWidget):
            return bar
        for child in widget.findChildren(QWidget):
            if child.__class__.__name__ == "CustomTitleBar":
                return child
        drag_src_ref = getattr(widget, "_wl_drag_source", None)
        drag_src = drag_src_ref() if callable(drag_src_ref) else drag_src_ref
        if isinstance(drag_src, QWidget) and widget.isAncestorOf(drag_src):
            return drag_src
        return None

    @staticmethod
    def _pick_target_screen(widget: QWidget, rect: QRect):
        screens = QGuiApplication.screens()
        if not screens:
            return None

        best_screen = None
        best_area = 0
        for s in screens:
            inter = s.geometry().intersected(rect)
            if inter.isValid():
                area = inter.width() * inter.height()
                if area > best_area:
                    best_area = area
                    best_screen = s

        if best_screen is not None:
            return best_screen

        center = rect.center()
        best_dist2 = None
        for s in screens:
            avail = s.availableGeometry()
            cx = max(avail.x(), min(center.x(), avail.x() + avail.width() - 1))
            cy = max(avail.y(), min(center.y(), avail.y() + avail.height() - 1))
            dist2 = (center.x() - cx) ** 2 + (center.y() - cy) ** 2
            if best_dist2 is None or dist2 < best_dist2:
                best_dist2 = dist2
                best_screen = s

        return best_screen or widget.screen() or QGuiApplication.primaryScreen()

    @staticmethod
    def _clamp_coordinates(
        widget: QWidget,
        x: int,
        y: int,
        allow_seam_crossing: bool = False,
    ) -> tuple[int, int]:
        w = widget.width() if widget.width() > 0 else max(widget.sizeHint().width(), 1)
        h = widget.height() if widget.height() > 0 else max(widget.sizeHint().height(), 1)

        title_bar = WindowLocation._find_title_bar(widget)
        if title_bar is not None:
            if widget.isVisible() and title_bar.isVisible():
                rel = title_bar.mapTo(widget, QPoint(0, 0))
                bar_offset_x = max(0, rel.x())
                bar_offset_y = max(0, rel.y())
                bar_w = title_bar.width() if title_bar.width() > 0 else w
            else:
                margins = widget.contentsMargins()
                bar_offset_x = margins.left()
                bar_offset_y = margins.top()
                bar_w = max(w - margins.left() - margins.right(), 1)
            bar_h = max(title_bar.height(), title_bar.sizeHint().height(), 32)
        else:
            bar_offset_x = 0
            bar_offset_y = 0
            bar_w = w
            bar_h = min(40, h)

        bar_x = x + bar_offset_x
        bar_y = y + bar_offset_y
        bar_rect = QRect(bar_x, bar_y, bar_w, bar_h)

        screens = QGuiApplication.screens()
        screen = WindowLocation._pick_target_screen(widget, bar_rect)
        if not screen:
            return x, y

        avail = screen.availableGeometry()
        geom = screen.geometry()

        probe_h = max(bar_h, 1)
        probe_w = max(bar_w, 1)

        has_left_neighbor = any(
            s is not screen
            and s.geometry().intersects(QRect(geom.x() - 8, bar_y, 8, probe_h))
            for s in screens
        )
        has_right_neighbor = any(
            s is not screen
            and s.geometry().intersects(QRect(geom.x() + geom.width(), bar_y, 8, probe_h))
            for s in screens
        )
        has_top_neighbor = allow_seam_crossing and any(
            s is not screen
            and s.geometry().intersects(QRect(bar_x, geom.y() - 8, probe_w, 8))
            for s in screens
        )
        has_bottom_neighbor = allow_seam_crossing and any(
            s is not screen
            and s.geometry().intersects(QRect(bar_x, geom.y() + geom.height(), probe_w, 8))
            for s in screens
        )

        # 1) Vertikálny doraz: title bar musí byť vždy prístupný
        if title_bar is not None:
            min_y = avail.y()
            max_y = max(min_y, avail.y() + avail.height() - bar_h)
        else:
            min_y = avail.y()
            eff_h = h if h <= avail.height() else bar_h
            max_y = max(min_y, avail.y() + avail.height() - eff_h)

        # KĽÚČOVÁ OCHRANA: Zohľadnenie pripojeného Quick okna ako jedného pevného bloku
        settings_win = getattr(widget, "settings_window", None)
        settings_offset = getattr(widget, "settings_offset", None)
        if settings_win is not None and getattr(settings_win, "isVisible", lambda: False)() and settings_offset is not None:
            sw_h = settings_win.height()
            off_y = settings_offset.y()
            if off_y < 0:
                # Quick okno je NAD widgetom -> widget sa zastaví tak, aby Quick okno nenarazilo do stropu
                min_y = max(min_y, avail.y() - off_y)
            else:
                # Quick okno je POD widgetom -> widget sa zastaví tak, aby Quick okno neprešlo cez spodok
                max_y = min(max_y, avail.y() + avail.height() - off_y - sw_h)

        if not has_top_neighbor:
            bar_y = max(min_y, bar_y)
        if not has_bottom_neighbor:
            bar_y = min(max_y, bar_y)

        # 2) Horizontálny doraz: minimálne 120 px lišty musí ostať na obrazovke
        min_visible = min(120, bar_w) if title_bar is not None else (
            bar_w if bar_w <= avail.width() else min(120, bar_w)
        )
        min_x = avail.x() - bar_w + min_visible
        max_x = avail.x() + avail.width() - min_visible

        # Horizontálna ochrana pripojeného Quick okna
        if settings_win is not None and getattr(settings_win, "isVisible", lambda: False)() and settings_offset is not None:
            sw_w = settings_win.width()
            off_x = settings_offset.x()
            if off_x < 0:
                min_x = max(min_x, avail.x() - off_x)
            if off_x + sw_w > w:
                max_x = min(max_x, avail.x() + avail.width() - (off_x + sw_w))

        if not has_left_neighbor:
            bar_x = max(min_x, bar_x)
        if not has_right_neighbor:
            bar_x = min(max_x, bar_x)

        return bar_x - bar_offset_x, bar_y - bar_offset_y