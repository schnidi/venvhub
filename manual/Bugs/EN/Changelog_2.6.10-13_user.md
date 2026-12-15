# VenvHub Pro - Release Notes (Changelog)

**Version:** v2.6.10 – v2.6.13  
*This comprehensive changelog covers all key enhancements, features, and bug fixes from development versions `v2.6.10` through `v2.6.13`. This release introduces full support for Git repositories and monorepos, intelligent version protection during updates, vector PDF environment audits, massive cross-platform expansion for Linux, an autonomous crash watchdog, unified integration for VS Code and Cursor AI, and reliable window position restoration.*

---

## 🚀 New Features and Enhancements

### 1. Advanced Git Package, Monorepo, and Origin Management (`package_origins`)
- **Support for Git subdirectory packages:** VenvHub fully supports installing packages from monorepos using the `#subdirectory=` specification (e.g., `git+https://...#subdirectory=pydiskinfo`). The package is correctly identified by its real distribution name rather than the repository name.
- **Package origin tracking in snapshots and TOML exports:** The system automatically tracks the origin of each package via `direct_url.json`. When creating or restoring snapshots or exporting to `pyproject.toml`, package URLs are preserved without erroneous fallback to non-existent PyPI packages.
- **Portability protection for local editable projects (`pip -e`):** Local editable project paths are strictly separated from external URLs, keeping projects 100% portable across different drives, machines, and operating systems.
- **Origin display in Dependency Tree:** In the package details pane of the tree, the exact origin is instantly visible – public PyPI index or a specific Git/URL repository with its commit ID.

### 2. Smart Updates and Pinned Version Protection (Anti Ping-Pong)
- **Respecting pinned versions (PEP 440 & PEP 508):** The Smart Update feature reliably detects packages with upper-bound version constraints (`==`, `<=`, `~=`, ranges, wildcards). These packages are protected from unwanted upgrades and subsequent downgrade cycles ("ping-pong effect").
- **Sub-dependency protection for local `-e` packages:** Changes and requirements in `pyproject.toml` of editable projects are fully synchronized directly during updates without unnecessarily reinstalling the package itself.
- **Clear view of optional `[extras]`:** Packages linked via extras (e.g., `pysocks` for `requests[socks]`) are displayed directly at the section level in the dependency tree with clear badges.

### 3. Professional Vector PDF Environment Audit (ReportLab)
- **Vector PDF report export:** Directly from the Venv Manager context menu, users can generate a comprehensive technical, licensing, and security audit of the virtual environment.
- **Typography and scalability:** Documents utilize system TrueType fonts with full Unicode/diacritic support, automatic table header repetition across multi-page tables, and two-pass page numbering.
- **Styling via external QSS stylesheets:** The report visual theme (colors, font sizes, grids, vulnerability highlighting) is driven by the external stylesheet `themes/pdf_qss/standard.qss`.
- **Deep inspection:** The report aggregates information on the Python runtime, disk usage, package licenses, Git metadata, Linker bindings, and vulnerabilities reported by the security auditor.

### 4. Full Cross-Platform Support (Linux and Windows)
- **Low-level memory OS detector (`OSDetector`):** Lightning-fast platform detection without loading heavy Qt libraries.
- **Platform-adaptive interface:** Windows-only tabs (Multi-run, Container Autostart, PyInstaller Builder) are automatically hidden on Linux until full native support is finalized.
- **Native terminal and script execution:** Running projects on Linux automatically detects available terminal emulators (`konsole`, `xfce4-terminal`, `gnome-terminal`, `alacritty`, `kitty`, etc.) and generates `.sh` launcher scripts with environment activation.
- **Cross-platform `site-packages` structure:** Accurate resolution and state writing within the Linux `lib/pythonX.Y/site-packages/` layout without creating extraneous empty directories.
- **Cross-platform directory opening:** Opening profiles and files leverages native OS tools (`xdg-open` on Linux, `os.startfile` on Windows).

### 5. UV Cache Self-Healing and Package Manager Support on Linux
- **Automatic cache permission repair:** Resolves installation failures caused by restricted file permissions in `~/.cache/uv/archive-v0/` – VenvHub automatically normalizes file permissions on dispatcher startup.
- **New UV cache management commands:** Direct support for locating the cache path, pruning outdated entries, and safely freeing up disk space.
- **Localized missing `uv` instructions:** Linux users receive tailored Linux installation commands instead of Windows paths when `uv` is not found.

### 6. Unified Integration for VS Code and Cursor AI
- **Cross-platform path contract (`ide_paths.py`):** Autonomous detection of editor binaries from system `PATH`, standard paths, Flatpak, Snap, and AppImage installations.
- **Proper interpreter configuration:** Configuration in `.vscode/settings.json` and `.cursor/settings.json` automatically writes the correct Python interpreter path (`bin/python` on Linux, `Scripts/python.exe` on Windows).
- **Extension profile isolation:** Editor extension installation supports a dedicated `--extensions-dir` parameter, preventing project extensions from polluting system-wide editor installations.

### 7. Instant Startup, New Theme Architecture, and Crash Watchdog
- **Instant SplashScreen display:** The splash screen appears immediately upon launch with the selected theme and language without freezing; core engine initialization runs asynchronously in the background.
- **100% clean external QSS themes:** All inline styles and hardcoded colors (`setStyleSheet`) have been removed from the GUI. Status indicators (e.g., build states) now rely on dynamic Qt properties, and inspector panels have transitioned to clean semantic HTML.
- **Autonomous Crash Watchdog & CrashLogger:** A standalone watchdog process monitors application health. In the event of an unexpected Python crash or low-level C/C++ library failure, it intercepts the crash, writes a detailed report to the `errors/` directory, and displays a native system dialog with an option to inspect the crash log.

### 8. Reliable Window Geometry and Position Restoration (`WindowLocation`)
- **Instant position persistence:** Window coordinates on both Windows and Linux are saved immediately upon completing mouse move operations, as well as on every window hide/close event (including closing via `Esc`).
- **Coordinate corruption prevention:** The system ignores minimized states and enforces the stable `xcb` backend (XWayland) on Linux, ensuring windows do not open at random off-screen coordinates or behind system panels.
- **Full window integration:** Position memory has been extended across `PipEWindow`, `VSCodeUserWindow`, `PipManagerWindow`, and `VenvTreeWindow`.

---

## 🛠️ Bug Fixes and Stability

- **Fixed false package retention during uninstall:** State persistence before triggering `autoremove` has been reordered; freed packages and orphans are now completely and reliably uninstalled.
- **Fixed Git origin persistence issues:** Removed stale dead URLs in `package_origins` after package removal and restored backward compatibility for legacy environments lacking this key.
- **Fixed unintended removal of manual `-e` packages:** Manually installed editable projects are no longer erroneously purged during `requirements.txt` synchronization.
- **Fixed crash on missing Windows environment variables on Linux:** Eliminated `os.environ['APPDATA']` and `USERPROFILE` calls from IDE profile synchronization and core utilities.
- **Fixed PySide6 shutdown crash:** Safe teardown of top-level windows and Qt objects before calling `sys.exit()` eliminated `Bus error` and `Aborted` crashes during process termination on Linux.
- **Fixed profile folder opening failure:** Replaced the Windows-only `os.startfile` call with cross-platform native file manager dispatch.
- **Fixed localization inconsistencies in the tree:** Resolved hardcoded prepositions and dependency descriptors in the tree; all strings now fully respond to runtime language changes via `LanguageBridge`.

---

## 📁 Affected Files (Overview of Changes)

- `core/_path.py`
- `core/core_bridge.py`
- `core/core_states.py`
- `core/errors/crash_logger.py`
- `core/errors/watchdog.py`
- `core/logic/button/manager/actions.py`
- `core/logic/button/manager/clone.py`
- `core/logic/button/manager/create.py`
- `core/logic/button/manager/pdf_audit.py`
- `core/logic/commands/base_ide_commands.py`
- `core/logic/commands/cursor_commands.py`
- `core/logic/commands/uv_commands.py`
- `core/logic/commands/vscode_commands.py`
- `core/logic/sluzby/about_logic.py`
- `core/logic/sluzby/apt_logic.py`
- `core/logic/sluzby/apt_state.py`
- `core/logic/sluzby/audit/__init__.py`
- `core/logic/sluzby/audit/audit_state.py`
- `core/logic/sluzby/audit/pdf_audit.py`
- `core/logic/sluzby/audit/pdf_audit_worker.py`
- `core/logic/sluzby/local_packages_sync.py`
- `core/logic/sluzby/packages/packages_info.py`
- `core/logic/sluzby/packages/packages_state.py`
- `core/logic/sluzby/packages/req_toml.py`
- `core/logic/sluzby/requirements_parser.py`
- `core/logic/sluzby/system/os_detector.py`
- `core/logic/sluzby/system/os_detector_states.py`
- `core/logic/sluzby/venv/editable_service.py`
- `core/logic/sluzby/venv/linker_service.py`
- `core/logic/sluzby/venv/pack_inst_unis.py`
- `core/logic/sluzby/venv/pack_operation_state.py`
- `core/logic/sluzby/venv/pack_tree.py`
- `core/logic/sluzby/venv/package_update.py`
- `core/logic/sluzby/venv/venv_snapshot_engine.py`
- `core/logic/sluzby/windows_location.py`
- `core/logic/vscode_user/ide_detector.py`
- `core/logic/vscode_user/ide_state.py`
- `core/logic/vscode_user/profile_manager.py`
- `core/logic/vscode_user/sluzby/apt_ide_logic.py`
- `core/logic/vscode_user/sluzby/ide_paths.py`
- `core/logic/vscode_user/sluzby/vs_code_json.py`
- `core/logic/vscode_user/start_vs_code_user.py`
- `core/logic/vscode_user/system_sync.py`
- `main.py`
- `themes/pdf_qss/standard.qss`
- `translations/en_US.json`
- `translations/ru_RU.json`
- `translations/sk_SK.json`
- `windows/about_dialog.py`
- `windows/build_log_dialog.py`
- `windows/custom_title_bar.py`
- `windows/local_packages_window.py`
- `windows/manager.py`
- `windows/pip_e_window.py`
- `windows/pip_manager_window.py`
- `windows/progress_dialog.py`
- `windows/quick_settings.py`
- `windows/snapshot_window.py`
- `windows/splash_screen.py`
- `windows/venv_tree_window.py`
- `windows/widget.py`