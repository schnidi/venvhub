# VenvHub Pro - Release Notes (Changelog)

**Version:** v2.6.16  
*This release introduces advanced environment configuration for the modern `uv` tool, a strict offline mode for package installations, smooth scrolling in the Settings tab for smaller displays, and significant stability hardening across the application core.*

---

## 🚀 New Features and Improvements

### 1. New `uv` Environment Configuration in Settings
- **Smart Dynamic Menu:** A new section for configuring the `uv` tool has been added directly to the *Settings* tab. This panel is displayed only when `uv` is selected as the active package manager. If you use standard `pip`, these settings remain hidden to save screen space.
- **Custom Cache Directory:** Users can easily change the location of the `uv` cache folder. This allows moving large cache data to another drive or sharing a unified cache across multiple projects.
- **Strict Offline Mode (Local Cache Only):** Added a one-click toggle to enable offline mode. In this mode, `uv` installs packages exclusively from the local cache without making any network requests. This ensures lightning-fast installations without an internet connection and prevents unintended data downloads.
- **Support for Custom and Portable `uv` Binaries:** If you have `uv` downloaded as a standalone executable (e.g., on a USB drive) and not installed globally on your system, you can simply set the path to this executable in the settings. The application will start using it immediately.
- **Safe Reset to Defaults:** A built-in restore button allows you to revert all `uv` settings back to verified system defaults at any time.

### 2. Smooth Scrolling for the Settings Tab (Scroll Area)
- **Support for Smaller Displays and Laptops:** The entire content of the *Settings* tab is now equipped with a smooth vertical scrollbar. The application window no longer expands beyond the screen borders, keeping all options comfortably accessible even on lower-resolution displays.

---

## 🛠️ Bug Fixes and Stability

### UI and Form Controls
- **Fixed Button and Row Distortion:** Resolved graphical stretching of UI controls and path selection button (`...`) clipping across various GUI library versions (PySide6 / PyQt6).
- **Eliminated UI Jumping:** Status and confirmation messages have been routed to standard modal dialogs, preventing the configuration panel from abruptly resizing or shifting when toggling options.

### Core Stability and Safety
- **Complete System Service Isolation:** Overhauled the communication architecture between UI windows and the application core. All primary services (package management, environment detection, file synchronization, and portability) are now safely initialized before background tasks are launched. This completely prevents race conditions and crashes during concurrent process execution.
- **Safe Dialogs on Virtual Environment Launch:** Warning prompts triggered when attempting to re-launch an active virtual environment are now tied to the central communication bridge, guaranteeing reliable dialog rendering across all operating systems (Windows, Linux).

---

## 📁 Affected Files (Overview of Changes)

### 🆕 New Files
- `core/logic/sluzby/system/uv/__init__.py`
- `core/logic/sluzby/system/uv/uv_vault.py`
- `core/logic/sluzby/system/uv/uv_adapter.py`
- `core/logic/sluzby/system/uv/uv_menu_service.py`
- `core/logic/sluzby/system/uv/uv_setup/__init__.py`
- `core/logic/sluzby/system/uv/uv_setup/enums.py`
- `core/logic/sluzby/system/uv/uv_setup/exceptions.py`
- `core/logic/sluzby/system/uv/uv_setup/messages.py`
- `core/logic/sluzby/system/uv/uv_setup/models.py`
- `core/logic/sluzby/system/uv/uv_setup/platform_utils.py`
- `core/logic/sluzby/system/uv/uv_setup/state_manager.py`
- `windows/uv_setup_window.py`
- `tests/uv_setup_test.py`

### ✏️ Modified Existing Files
- `core/core_states.py`
- `core/core_bridge.py`
- `core/logic/button/manager/row_actions.py`
- `app_main.py`
- `windows/manager.py`