# VenvHub Pro
## Ultimate Python Environment Manager & Orchestrator for Windows

### 📝 Overview
VenvHub Pro is a comprehensive, IDE-agnostic management tool for Python developers. It solves real-world problems like dependency hell, project portability, microservice orchestration, and .exe packaging—replacing multiple tools with one smooth, asynchronous, responsive application.

**Version:** v2.6.09  
**Developer:** Ing. Viliam Schneider  
**Partner / Deployed at:** Seal and Lube, spol. s r.o.

---

## Screenshot

![VenvHub widget](assets/pictures/widget.jpg)


![VenvHub quick setup](assets/pictures/quick_setup.jpg)


![VenvHub Manager](assets/pictures/manager.jpg)


![VenvHub Interactive Dependency Tree Window](assets/pictures/tree2.png)


![VenvHub Snapshot Window](assets/pictures/snapshot.png)


![VenvHub Security audit Window](assets/pictures/secu1.png)


---

### ✨ Key Features

#### 📦 APT-Style Package Manager & State-Aware Orchestration
Forget messy virtual environments. VenvHub introduces an action-triggered, state-aware reconciliation engine inspired by Linux's `apt-get autoremove`. It maintains a hidden state file (`venvhub_apt_state.json`) inside your Venv to track exactly what you installed explicitly versus what was pulled in as a dependency.

* **GUI Action Interceptor:** When you install or uninstall packages directly through the VenvHub GUI, a background `AptListener` intercepts the command, updates the explicit state, and immediately triggers an `autoremove` to clean up any orphaned dependencies left behind by uninstalled packages.
* **External CLI Self-Healing:** What if you open a terminal outside VenvHub and manually type `pip install requests`? VenvHub doesn't break. The next time you trigger an APT-aware action in the GUI (like an update or sync), VenvHub performs a differential scan. It detects the manually installed package, realizes it's not an orphan, safely registers it to the "explicit" list (Self-Healing), and continues working flawlessly.
* **Requirements.txt Differential Sync:** Synchronization is an on-demand action, not a real-time background task. If you delete or comment out a line in your `requirements.txt`, you simply click the "Sync/Install Requirements" button in VenvHub. The engine calculates a "diff" against its last known cached state, installs any new additions, and safely triggers an `autoremove` on the packages (and their sub-dependencies) that fell out of the file.
* **Path Auto-Correction:** Before executing any Pip installer logic from a requirements file, the parser detects and automatically fixes broken Windows backslashes (`\`) inside `-e` (editable) local paths to prevent terminal crashes.

#### 📦 Dual Package Engine: Standard Pip & Ultra-Fast UV
Work the way you prefer. VenvHub Pro provides native, flexible support for both standard Python **Pip** and Astral's Rust-powered **UV** package manager:

* **Freedom of Choice:** Choose between the established standard `pip` or leverage `uv` for 10–100× faster package resolution and installation. You can switch between them at any time in the settings.
* **Adaptive Backend Logic:** The entire internal engine—including package installation, uninstallation, dependency verification, and requirements synchronization—automatically switches its command dispatchers and behavior based on your selected manager.
* **Zero Lock-In:** You are never forced into a specific ecosystem. Your environments remain standard, compatible Python virtual environments regardless of the engine you select.

---

#### 🤖 Dual-IDE Integration (VS Code & Cursor AI)
Native and simultaneous support for both Visual Studio Code and **Cursor AI**. VenvHub dynamically synchronizes Python interpreter paths, local package paths, tasks, and keybindings into both `.vscode` and `.cursor` workspaces without conflicts.

---

#### 📁 Environment Separation Architecture
Physically separates your source code from your virtual environments. Projects stay clean while all Venvs are centrally managed in a dedicated "Venv Hub" folder. You can safely delete a Venv anytime without touching your code.

---

#### 🚀 Mini-Bar & Quick Settings
A floating toolbar that provides maximum control in minimal screen space. Quickly switch projects, environments, launch scripts, and change languages or themes—without ever opening the main Manager window.

---

#### 🔄 Container & Autostart (Venv Orchestrator)
Group Venvs (e.g., Frontend, Backend, Database) into "Containers." VenvHub launches them in a precise order:
* **8-Way Sequence Engine:** Combine time delays, signal Anchors (Hooks), and auto-restarts.
* **Signal Anchors (Hooks):** *Note: To use the "Anchor" wait feature, you must insert a small snippet into your target Python script that sends a ready signal back to VenvHub once the program successfully loads.*
* **Live RAM Monitor:** Tracks and displays the memory usage of running containers in real-time.
* **Intelligent Watchdog:** Monitors PIDs in the background. If a process crashes, it can intelligently respawn it (up to 3 times before applying a fatal block).

---

#### 🛠 PyInstaller Builder with Auto-Injector
A visual tool for creating `.exe` files. Not only does it generate a "Birth Certificate" (JSON metadata about the Python version and packages) and bundle the lightning-fast `uv.exe` installer, but its **Auto-Injector** also detects which VenvHub Local Packages your project uses and dynamically injects their source code and assets into the build (via `--paths` and `--add-data`).

---

#### 🔗 Local Linker – Share Code Across Projects Without Copying

Do you write custom libraries or utility functions that you use across multiple projects? 
Forget about constantly copying files back and forth or dealing with fragile path configurations.

**The Linker in VenvHub Pro lets you link your shared code to any project with a single click.**

#### 💡 How Does It Work in Practice? (Real-World Example)

Imagine having a local folder called `MyTools` containing helper functions for database access and sending emails.

1. In VenvHub, select your project and **check the `MyTools` module**.
2. **That's it!** In your project code, you can immediately write:

```python
from MyTools import send_email
```

3. If you change a single line of code in `MyTools`, **the change is instantly reflected across all your projects** without reinstalling anything.

####  From Development to Production: Zero Import Rewrites!

What if you finish the project and want to deliver it to a client or push it to GitHub as a standalone package without external disk dependencies?

1. **Copy** the `MyTools` folder directly into the root of your project.
2. **Uncheck** (unlink) the module in VenvHub.
3. **Done! Not a single line of code needs to change.** All imports like `from MyTools import ...` continue to work immediately because Python automatically starts reading them directly from the project root.

#### ✨ What Does the Linker Do Completely on Its Own?

* **Automatic Dependency Installation:** If your shared library requires third-party packages (e.g., `requests`), the Linker automatically downloads and installs them into your project's active virtual environment.

* **Turnkey Tech Presets & Stacks:** Need a complete environment for Data Science, FastAPI, or Machine Learning? Linker modules can serve as full-featured technology presets. With a single click, you install all essential packages, configure matching editor extensions, and add workflow tasks—with the freedom to cleanly unlink them anytime.

* **Project Integrity Shield:** VenvHub prevents accidental deletion of dependencies required by your linked libraries, protecting your project from broken environments.

* **Instant VS Code & Cursor AI Configuration:** Autocompletion (IntelliSense/Pylance) and linting work right out of the box. Custom tasks and keybindings defined by the library are automatically injected into your editor workspace.

* **Clean Unlinking (Autoremove):** When you unlink a library, the Linker safely removes orphaned dependencies that are no longer used by any project and cleans up editor settings without touching your custom configurations.

* **USB & Portable Ready:** Moving your projects on a USB drive across different machines? If drive letters change (e.g., from `D:\` to `E:\`), the Linker automatically repairs all paths without manual intervention.

* **PyInstaller (.exe) Ready:** When building an executable `.exe` from your project, the Linker automatically bundles all linked code and related assets into the build—no manual path configuration needed.

---

#### 🔗 Editable Installs (`pip -e`)
Share your custom code and libraries across multiple projects without constantly copying them:
* **Editable Packages Manager:** A dedicated UI for managing `pip install -e` projects, fully protected by the APT logic (preventing accidental uninstallation of shared core libraries).

#### 🧳 Portable Mode & Hardware Locking (Security)
Working from a USB drive? VenvHub tracks drives using exact **Volume UUIDs**, so it doesn't get confused if Windows assigns a different drive letter.
* **Machine ID Lock:** If you plug your USB drive into a different PC, VenvHub calculates a SHA-256 hardware hash. For security reasons, it *blocks* the execution of System Venvs (preventing critical C-library and absolute path crashes on the foreign PC), while allowing pure Embed Venvs to run anywhere.

---

#### 💻 Isolated IDE User Profiles
Each profile has its own extensions, settings, and keybindings. Ideal for teamwork or switching between different types of projects. Profiles are fully portable on your USB drive, and with just one click, you can import your current Windows system settings (`%APPDATA%`) directly into a portable profile.

---

#### 🐍 Local Embeddable Runtimes
Download "Local" Python versions from official ZIP archives directly via the UI. VenvHub automatically "hacks" and fixes them (installs Pip, unlocks `site-packages` in the `._pth` file) so they behave like full installations—without ever touching your Windows Registry.

---

#### 🎨 Frameless UI & Dual-Theme System
A beautiful, modern user interface without classic Windows borders (custom title bar), featuring a responsive 3-zone Drag & Drop table system. It runs on a robust Compatibility Bridge supporting both PyQt6 and PySide6. You can even let AI recolor your QSS skins and import them with a single click.

---

#### 🛡️ Secure Execution & Background Services
* **Smart WinAdmin (UAC):** The system only requests Administrator privileges exactly when needed (e.g., writing to protected system folders like `C:\Program Files`) and streams live progress back to the UI.
* **GitHub Auto-Updater:** A silent background thread checks the GitHub API for new releases and notifies you with a title bar icon if an update is available.
  
---

#### 🌳 Interactive Dependency Tree & TOML Exporter (Venv Tree)
A dedicated interactive visualization tool for your virtual environments that completely replaces confusing flat package lists:

- **Source & Ownership Hierarchy:** Instead of one big list, packages are grouped into distinct roots:
  - 📁 **Local Linker Modules:** Modules connected via the VenvHub Linker.
  - 📁 **Editable Projects (`pip -e`):** Local repository-linked packages on your drive.
  - 📁 **Project Requirements:** Root packages declared in your `requirements.txt`.
  - 📁 **Manual / Explicit:** Ad-hoc packages installed directly by you.
  - 📁 **System Packages:** Isolated base environment tools protected from deletion.
  - 📁 **True Orphans:** Unused packages detected and ready for cleanup.
- **Deep Inspector Side Panel:** Click any package to instantly see who keeps it alive (exact owners and reverse dependencies), direct requirements, bound `[extras]` (e.g., `requests[socks] -> pysocks`), license, and disk paths.
- **PEP 621 `pyproject.toml` Exporter:** Export dependencies to a clean, modern `pyproject.toml` using checkboxes. Automatically preserves Git repository URLs (PEP 610) instead of raw version numbers.
- **Real-Time Search & Filters:** Live search that auto-expands branches, category counter buttons, and on-the-fly language switching.

---

#### 📸 Environment Snapshots (Venv Snapshot Engine)
Stuck in dependency hell or worried about breaking a stable environment before testing an update? VenvHub Pro introduces a robust **Snapshot & Rollback Engine** inspired by enterprise container management.

Here is how it protects your work:

1. **📷 Snapshot Creation (The Full-State Capsule)**
   * **More than just `requirements.txt`:** Standard requirement files often miss critical context. The snapshot engine generates a dedicated `.toml` file (stored in `.venvhub_snapshots/`) carrying the complete **VenvHub Capsule**:
     - Exact pinned versions (`==`) of all installed packages.
     - **Hidden APT State** (`venvhub_apt_state.json`) – tracking whether a package was installed explicitly, via requirements, or as a transitive dependency.
     - **Local Linker Modules** active at that moment, including their schemas and bindings.
     - **Editable Projects (`pip -e`)** and their precise disk paths.

2. **🔍 Intelligent Diff (Asynchronous Analysis)**
   - Clicking a snapshot instantly triggers an asynchronous background worker (`_SnapshotDiffWorker`) that compares the disk against the snapshot without freezing the UI, organizing changes into 6 clear categories:
     - 🟢 **Missing packages** (ready to install).
     - 🔵 **Version changes** (package exists, but version differs).
     - 🔴 **Extra packages** (present on disk, but not in snapshot – candidates for cleanup).
     - 🔗 **Linker modules** (active local modules).
     - 🟡 **APT state changes** (metadata and ownership updates).
     - ⚪ **Unchanged packages** (everything matches).

3. **🛡️ Pre-Flight Path Validation**
   - Before executing any rollback, a strict pre-flight check validates that all directories for Linker modules and `pip -e` projects still exist on disk. 
   - If a development folder was accidentally deleted or moved in the meantime, the restoration halts safely with a detailed error report, preventing environment corruption.

4. **🔄 Atomic Rollback with Safety Guardrails**
   - **Automatic Pre-Apply Backup:** Before modifying a single file, the engine automatically generates a hidden restore point (`_rollback_pre_apply.toml`).
   - **Auto-Rollback Safety Net:** If a package installation fails due to a network drop or syntax error during rollback, the system automatically triggers an emergency self-revert, restoring your venv back to its exact working state prior to the operation.
   - **Exclusive Apply Lock:** Prevents overlapping snapshot operations on the same environment.

5. **🧩 Native Linker & APT State Synchronization**
   - Rolling back does more than just run `pip install`. It leverages `CoreBridge` and `AptLogic` to completely reconcile your environment:
     - Safely removes obsolete packages while respecting system library protections.
     - Reinstalls standard, editable, and missing dependencies.
     - Re-links local code via `CoreBridge.apply_local_links` and fetches any external dependencies required by your shared modules.
     - Perfectly restores your hidden APT tracking metadata.

---

#### 🛡️ Dependency Security Auditing (Security Auditing Engine)

A module designed to scan virtual environments for known vulnerabilities (CVEs, GHSA), built on a modular provider architecture.

* **Provider Architecture:** 
  - The system uses a standardized interface for security backends. The primary built-in source is **Google OSV.dev**, while the architecture allows for implementing additional providers.
* **Online and Offline Modes:**
  - **Online Audit:** Sends the list of installed packages and versions to the OSV.dev API. For flagged vulnerabilities, it fetches detailed records in parallel, including CVSS scores and fixed versions.
  - **Offline Audit:** Allows running the `osv-scanner` binary locally against a downloaded vulnerability database archive (`all.zip`) without requiring an internet connection.
* **Automatic Fallback:**
  - If offline mode is selected in the settings but the local binary or database files are missing, the system automatically detects the absence and falls back to an online audit.
* **Asynchronous Processing:**
  - Scans run in the background to keep the user interface fully responsive. Progress is reported via status messages, returning a structured summary of each package's status (`SAFE` / `VULNERABLE`) along with severity levels and recommended updates upon completion.

---

### 📚 Full Documentation
This README provides an overview. The complete user manual is included directly in the application as offline HTML help files (within the `manual/` directory) for immediate access, covering:
*   Installation & First Run
*   Mini-Bar & Quick Settings
*   Environment Manager
*   Pip Package Manager
*   Multi-Run (Batch Launching)
*   PyInstaller Builder
*   Settings & Themes
*   Local Python Runtimes
*   Container & Autostart
*   Local Packages (Linker)
*   Editable Packages (pip -e)
*   VS Code User Profiles
*   VS Code Integration
*   Architecture & Compilation


---

### 🔧 Installation

#### Classic Windows Installer
*   Standard installation (e.g., `C:\Program Files\VenvHubPro`)
*   Data stored in `%APPDATA%\VenvHubPro\`
*   Per-user settings and themes

#### Portable Version
*   Extract to any folder (including USB drives) 
*   All data stored alongside the executable
*   Recognized by presence of `_is_portable.ini` marker file
*   Auto-corrects drive letter changes

---

### 🏗️ Architecture

#### Dual-Framework Bridge
Written for PyQt6 but includes a Compatibility Bridge (`pyqt_to_pyside.py`) using `MetaPathFinder` . If the environment has PySide6, the bridge silently intercepts all PyQt6 imports and redirects them to PySide6 at runtime.

#### Self-Replication (Dogfooding)
VenvHub Pro can compile itself using its own PyInstaller Builder . This guarantees the builder is production-ready and capable of packaging even complex applications.

#### Build Process
*   UI files (`*.ui`) are loaded dynamically 
*   PyInstaller builds with either PyQt6 or PySide6 (hidden imports needed for PySide6) 
*   NSIS installer script wraps the built `dist/VenvHubPro` folder

---

### 📬 Contact / Kontakt
*   **Bug Reports & Feature Requests:** Please open an Issue right here on GitHub.
*   **Business Inquiries & Collaboration:** Please visit my [GitHub Profile](https://github.com/schnidi) where you can find my verified contact details.
