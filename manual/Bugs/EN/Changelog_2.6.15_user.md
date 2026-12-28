# VenvHub Pro - Release Notes (Changelog)

**Version:** v2.6.15  
*This release introduces a fully redesigned supervisor system (Watchdog) for automated error tracking and crash reporting, alongside critical stability and crash fixes in Pip Manager.*

---

## 🚀 New Features & Enhancements

### 1. New Crash Diagnostic System (`Watchdog` & Crash Reporter)
- **Isolated Application Supervisor:** The watchdog runs in a separate process, independent of the graphical user interface. It reliably catches and logs any failure—including early startup errors, unhandled GUI slot exceptions, and hard crashes from native system libraries.
- **Persistent JSON Reports (`errors/`):** For every crash, the system automatically generates a detailed, structured `crash_*.json` report containing technical runtime context (local variables, thread stack traces) along with a human-readable entry in the daily crash log. Logs older than 30 days are cleaned up automatically.
- **Native OS Crash Dialogs:** If a critical crash occurs, a native platform dialog (Windows, Linux, macOS) is displayed with error details and a one-click shortcut to open the crash report directory.

---

## 🛠️ Bug Fixes & Stability

### Pip Package Manager (`Pip Manager`)
- **Premature Window Close Prevention:** While an installation, uninstallation, bulk update, or dependency freeze is in progress, closing the window (close button, `Esc` key, `Alt+F4`) is temporarily locked. This prevents premature GUI resource destruction and subsequent application crashes.
- **UI Freeze Removal on Thread Teardown:** Replaced blocking `wait()` calls with non-blocking deferred cleanup. The application no longer hangs upon completing background tasks, and thread resources are freed smoothly in the background.

### Diagnostics & Crash Reporting
- **Eliminated Crash Masking by Stale Logs:** Fixed an issue where older system logs could overwrite or distort diagnostic data for new crashes. Each application run now operates with an isolated run identifier.
- **Accurate Crash Origin Identification:** Native crash parsing now isolates the specific failing thread instead of picking arbitrary idle background threads, preventing false crash origin reporting.
- **Catching Silent GUI Failures:** Resolved scenarios where internal GUI slot exceptions allowed the application to exit with a zero status code; the watchdog now detects, evaluates, and logs these events accurately.

---

## 📁 Modified Files (Overview)

- `core/errors/crash_states.py`
- `core/errors/crash_logger.py`
- `core/errors/watchdog.py`
- `main.py`
- `app_main.py`
- `windows/pip_manager_window.py`