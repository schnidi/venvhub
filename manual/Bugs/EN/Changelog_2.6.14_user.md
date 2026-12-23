# VenvHub Pro - Release Notes (Changelog)

**Version:** v2.6.14  
*This version focuses on bug fixes and stability: it removes unknown codes and incorrect links in the security audit and PDF reports, fixes the detection and display of Python versions (including 3.15+), resolves the unstable width of the floating mini-bar, eliminates crashes when closing windows, and ensures full functionality for paths containing diacritics on Windows.*

---

## 🚀 New Features and Improvements

*(There are no new features in this version – the update is solely focused on bug fixes and application stability).*

---

## 🛠️ Bug Fixes and Stability

### Package Security Audit Fixes
- **Display of actual vulnerability identifiers:** The security audit window now displays precise vulnerability identifiers (e.g., `GHSA-...` and `CVE-...`) instead of unknown codes (`UNKNOWN`), along with direct, functional links to detailed security advisories.

### PDF Audit Generation Fixes
- **Precise identifiers and links in the document:** The security audit section in the exported PDF file now clearly lists official advisory IDs and web links to vulnerability details directly below the package description.
- **Proper system information:** In the Python environment section, all interpreter and package manager details are accurately identified without error or unknown (`UNKNOWN`) values.

### Floating Mini-Bar Fixes (ProjectMiniBar)
- **No flickering or resizing:** The mini-bar maintains a stable, fixed width regardless of whether you switch between projects with very short or long names, or toggle between single and batch launching.
- **Complete name in tooltip:** If a project or virtual environment name is too long and gets truncated on the bar, hovering over it will always display the full, uncropped text `project (venv)` in a tooltip.

### Windows Stability and Runtime Fixes
- **Elimination of crashes when closing windows:** Fixed a critical bug on Windows that could cause the application to abruptly crash when closing secondary windows or exiting the app.
- **Full support for diacritics in paths:** Fixed a command-line error (`The system cannot find the path specified`) that prevented terminal launch or virtual environment activation if the project name or path contained accented characters/diacritics (e.g., `kópia`, `test-prostredie`). Scripts now use UTF-8 encoding.

---

## 📁 Affected Files (Overview of Changes)

- `core/logic/button/manager/actions.py`
- `core/logic/project_manager.py`
- `core/logic/sluzby/audit/pdf_audit.py`
- `core/logic/sluzby/packages/packages_info.py`
- `core/logic/sluzby/packages/req_toml.py`
- `core/logic/sluzby/security/security_registry.py`
- `core/logic/sluzby/security/security_worker.py`
- `core/logic/sluzby/system/python_detector.py`
- `core/logic/sluzby/windows_location.py`
- `windows/package_security_audit.py`
- `windows/widget.py`
- `tests/test_osv_pip.py`
- `tests/test_security_worker.py`