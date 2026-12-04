# VenvHub Pro - Release Notes (Changelog)

**Version:** v2.6.08-09  
*This release introduces a new modular package security audit (Online via OSV.dev and Offline via osv-scanner) with one-click vulnerability Quick-Fix, Proxmox-style virtual environment snapshots with safe Rollback, direct venv restoration from `pyproject.toml` in Manager, and an improved portable PEP 621 export.*

---

## 🚀 New Features and Improvements

### 1. Package Security Audit (`Security Audit`)
- **Security indicator in Package Manager:** Added a *Security* column to the package table featuring a color-coded status indicator (gray – checking, green – safe, orange – low/medium risk, red – high/critical risk) and a detailed tooltip.
- **New tree-based audit window:** Available from the venv context menu in Manager (`🛡️ Security Audit`), displaying packages and their individual CVE vulnerabilities in an expandable tree with filters (*All*, *Vulnerable*, *Safe*), search, and detailed descriptions.
- **Quick vulnerability fix (Quick-Fix):** In the vulnerable package detail panel, you can choose a target fixed version (including the automatically recommended highest safe version) and install it through a live log dialog, followed by an automatic re-audit.

### 2. Online / Offline Audit & Security Settings
- **OSV.dev and local scanner support:** In addition to free online auditing via Google OSV.dev, the app supports local offline auditing using `osv-scanner` and the `all.zip` database. If offline files are missing, it safely falls back to online checks.
- **New Settings section:** Added a *Security Audit* panel under the *Settings* tab in Manager to select the audit provider and configure offline tool paths, with encrypted key storage and portable USB mode support.

### 3. Container Snapshots (Rollback) & Restore from `pyproject.toml`
- **Snapshot management window:** Available from the venv context menu (`📷 Manage Snapshots (Rollback)`), allowing you to create TOML restore points, inspect differences against the current state (missing, version changes, extra on disk, Linker modules, APT state), and restore the environment in one click.
- **Safe restore with emergency rollback:** Before modifying the environment, all local paths are verified first (Pre-flight check) and a temporary backup is saved. If installation fails during restore, the venv is automatically reverted to its original state.
- **Direct restore from `pyproject.toml` in Manager:** Added `📥 Restore / Install from pyproject.toml...` to the venv context menu, syncing the selected venv with the chosen TOML file while streaming live output directly in Manager's log.

### 4. Improved `pyproject.toml` Export & Dependency Tree (`Venv Tree`)
- **Standardized Full-Lock export (PEP 621 + capsule):** Exports pinned project package versions, isolates local Linker modules under `[tool.venvhub.linker]`, uses portable relative paths for `pip -e`, automatically sanitizes the project name, detects the exact Python version from the venv, and includes `readme` only when a `README` file actually exists in the project.
- **Clearer `[extras]` in the tree:** Bound extras (e.g., `requests[socks]` and branch `➕ pysocks [extra: socks for requests]`) are clearly displayed with their parent package.

---

## 🛠️ Bug Fixes and Stability

### Snapshot Engine & Container Restore Fixes
- **Fixed uninstall blocking during snapshot restore:** Uninstalling extra packages during rollback is no longer blocked by `requirements.txt` APT protection, while standard manual uninstalls from the GUI remain protected.
- **Fixed system package checks during snapshot restore:** Diff and restore now track version changes on system tools (e.g., `pip`, `packaging`) as well, without attempting to uninstall them.
- **Fixed snapshot overwriting and Linker state corruption:** Snapshots with the same name are automatically numbered (`-1`, `-2`...) so older restore points are never overwritten; Linker restore strips version pins to prevent JSON state corruption.
- **Fixed UI freezing and duplicate logging in the snapshot window:** Diff calculation runs in the background off the GUI thread, and log messages are no longer duplicated.

### Security Audit, Configuration & GUI Fixes
- **Fixed overwriting security settings in configuration:** Saving the main configuration on app exit no longer erases the `"security"` section from `venv_hub_pro_config.json`.
- **Fixed offline audit and Windows console flicker:** Added support for the newer `osv-scalibr` engine (fixing exit code 127), suppressed flashing black CMD windows on Windows, and added automatic online fallback.
- **Fixed TOML export and `pip -e` portability:** Export includes all project-owned packages (not only manual ones), no longer fails on a missing `README.md` or special characters in project names, and stores relative paths for editable packages.
- **Fixed appearance and live translations:** Unified frameless window borders across QSS themes, fixed filter button text clipping, and ensured dynamic controls retranslate immediately when switching languages at runtime.

---

## 📁 Affected Files (Summary of Changes)

- `core/core_bridge.py`
- `core/logic/project_manager.py`
- `core/logic/sluzby/apt_logic.py`
- `core/logic/sluzby/packages/req_toml.py`
- `core/logic/sluzby/venv/editable_service.py`
- `core/logic/sluzby/venv/pack_inst_unis.py`
- `core/logic/sluzby/venv/pack_operation_state.py`
- `core/logic/sluzby/venv/pack_tree.py`
- `core/logic/sluzby/venv/venv_snapshot_engine.py`
- `core/logic/sluzby/security/security_contract.py`
- `core/logic/sluzby/security/security_registry.py`
- `core/logic/sluzby/security/security_vault.py`
- `core/logic/sluzby/security/security_worker.py`
- `core/logic/sluzby/security/providers/osv/`
- `core/logic/sluzby/security/providers/trivy/`
- `windows/manager.py`
- `windows/pip_manager_window.py`
- `windows/package_security_audit.py`
- `windows/security_window.py`
- `windows/snapshot_window.py`
- `windows/venv_tree_window.py`
- `ui/security_window.ui`
- `ui/snapshot_window.ui`
- `translations/sk_SK.json`, `translations/en_US.json`, `translations/ru_RU.json`