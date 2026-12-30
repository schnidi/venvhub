<div align="center">

<img src="https://raw.githubusercontent.com/schnidi/venvhub/main/core/themes/program_icon/icon-04.svg" width="120" height="120" alt="VenvHub Pro Logo" />

# VenvHub Pro
**Cross-Platform Python Environment Manager & Orchestrator (Windows & Linux)**


<!-- Verzia, Licencia a Systém -->
[![GitHub Release](https://img.shields.io/github/v/release/schnidi/venvhub?style=flat-square&color=blue)](https://github.com/schnidi/venvhub/releases)
[![License: AGPL v3](https://img.shields.io/badge/License-AGPL_v3-blue.svg?style=flat-square)](https://www.gnu.org/licenses/agpl-3.0)
[![Platform](https://img.shields.io/badge/platform-Windows%20%7C%20Linux-lightgrey?style=flat-square)](#)

<!-- Python Stack & GUI -->
[![Python Versions](https://img.shields.io/badge/python-3.10%20%7C%203.11%20%7C%203.12%20%7C%203.13%20%7C%203.14%20%7C%203.15-3776AB?style=flat-square&logo=python&logoColor=white)](#)
[![GUI Framework](https://img.shields.io/badge/GUI-PyQt6%20%7C%20PySide6-41CD52?style=flat-square&logo=qt&logoColor=white)](#)
[![Package Manager](https://img.shields.io/badge/Engine-UV%20%26%20Pip-DE5DE8?style=flat-square&logo=astral&logoColor=white)](#)

<!-- Kľúčové technológie z manuálu -->
[![IDE Integration](https://img.shields.io/badge/Integration-VS%20Code%20%26%20Cursor-007ACC?style=flat-square&logo=visualstudiocode&logoColor=white)](#)
[![Security](https://img.shields.io/badge/Security-OSV.dev%20CVE%20Audit-critical?style=flat-square)](#)
[![Snapshots](https://img.shields.io/badge/Snapshots-Atomic%20Rollback-8A2BE2?style=flat-square)](#)
[![Turnkey Presets](https://img.shields.io/badge/Linker-50%2B%20Turnkey%20Presets-FF6F00?style=flat-square)](#)

<!-- GitHub Komunita -->
[![GitHub Stars](https://img.shields.io/github/stars/schnidi/venvhub?style=flat-square&color=gold)](https://github.com/schnidi/venvhub/stargazers)
[![GitHub Issues](https://img.shields.io/github/issues/schnidi/venvhub?style=flat-square&color=red)](https://github.com/schnidi/venvhub/issues)
[![Download Latest Release](https://img.shields.io/badge/Download-Latest_Release-2ea44f?style=flat-square&logo=github)](https://github.com/schnidi/venvhub/releases/latest)

[![Website](https://img.shields.io/badge/Website-schnidi.github.io-blue?style=flat-square)](https://schnidi.github.io/venvhub/?lang=en)
[![Docs](https://img.shields.io/badge/Docs-Online_Manual-2ea44f?style=flat-square)](https://schnidi.github.io/venvhub/manual/index-manual.html?lang=en&ch=instalacia)

</div>

---

## Overview
VenvHub Pro is a standalone Python environment manager and orchestrator for Windows and Linux. It combines APT-style `pip` and `uv` package management, atomic snapshots, CVE security scanning, PDF audits, and an interactive dependency tree with `pyproject.toml` export. Through its Local Linker, you can share custom libraries across projects without copying or apply 50+ modular Python presets and IDE toolkits that automatically manage dependencies, editor extensions, tasks, and keybindings—alongside isolated VS Code and Cursor AI profiles and `.vscode`/`.cursor` workspace sync for both system and portable installations.

> **Platform Support:**  
> - **Windows:** Full feature set (including Multi-run, Container Autostart, PyInstaller Builder and Local Python).  
> - **Linux:** Core environment, package, snapshot, PDF audit, and IDE management (Windows-specific tabs such as Multi-run, Container Autostart, PyInstaller Builder and Local Python are hidden until native Linux support is added).

- **Version:** v2.6.14
- **Developer:** Ing. Viliam Schneider
- **Partner / Deployed at:** Seal and Lube, spol. s r.o.

---

## Screenshot

![VenvHub widget](assets/pictures/widget.jpg)


![VenvHub quick setup](assets/pictures/quick_setup.jpg)


![VenvHub Manager](assets/pictures/manager.jpg)


![VenvHub Interactive Dependency Tree Window](assets/pictures/tree2.png)


![VenvHub Snapshot Window](assets/pictures/snapshot.png)


![VenvHub Security audit Window](assets/pictures/secu1.png)


---

### Key Features

#### APT-Style Package Manager & State-Aware Orchestration
Forget messy virtual environments. VenvHub introduces an action-triggered, state-aware reconciliation engine inspired by Linux's `apt-get autoremove`. It maintains a hidden state file (`venvhub_apt_state.json`) inside your Venv to track exactly what you installed explicitly versus what was pulled in as a dependency.

* **GUI Action Interceptor:** When you install or uninstall packages directly through the VenvHub GUI, a background `AptListener` intercepts the command, updates the explicit state, and immediately triggers an `autoremove` to clean up any orphaned dependencies left behind by uninstalled packages.
* **External CLI Self-Healing:** What if you open a terminal outside VenvHub and manually type `pip install requests`? VenvHub doesn't break. The next time you trigger an APT-aware action in the GUI (like an update or sync), VenvHub performs a differential scan. It detects the manually installed package, realizes it's not an orphan, safely registers it to the "explicit" list (Self-Healing), and continues working flawlessly.
* **Requirements.txt Differential Sync:** Synchronization is an on-demand action, not a real-time background task. If you delete or comment out a line in your `requirements.txt`, you simply click the "Sync/Install Requirements" button in VenvHub. The engine calculates a "diff" against its last known cached state, installs any new additions, and safely triggers an `autoremove` on the packages (and their sub-dependencies) that fell out of the file.
* **Path Auto-Correction:** Before executing any Pip installer logic from a requirements file, the parser detects and automatically fixes broken Windows backslashes (`\`) inside `-e` (editable) local paths to prevent terminal crashes.

#### Dual Package Engine: Standard Pip & Ultra-Fast UV
Work the way you prefer. VenvHub Pro provides native, flexible support for both standard Python **Pip** and Astral's Rust-powered **UV** package manager:

* **Freedom of Choice:** Choose between the established standard `pip` or leverage `uv` for 10–100× faster package resolution and installation. You can switch between them at any time in the settings.
* **Adaptive Backend Logic:** The entire internal engine—including package installation, uninstallation, dependency verification, and requirements synchronization—automatically switches its command dispatchers and behavior based on your selected manager.
* **Zero Lock-In:** You are never forced into a specific ecosystem. Your environments remain standard, compatible Python virtual environments regardless of the engine you select.

---

#### Dual-IDE Integration (VS Code & Cursor AI)
Native and simultaneous support for both Visual Studio Code and **Cursor AI**. VenvHub dynamically synchronizes Python interpreter paths, local package paths, tasks, and keybindings into both `.vscode` and `.cursor` workspaces without conflicts.

---

#### Environment Separation Architecture
Physically separates your source code from your virtual environments. Projects stay clean while all Venvs are centrally managed in a dedicated "Venv Hub" folder. You can safely delete a Venv anytime without touching your code.

---

#### Mini-Bar & Quick Settings
A floating toolbar that provides maximum control in minimal screen space. Quickly switch projects, environments, launch scripts, and change languages or themes—without ever opening the main Manager window.

---

#### Container & Autostart (Venv Orchestrator)
Group Venvs (e.g., Frontend, Backend, Database) into "Containers." VenvHub launches them in a precise order:
* **8-Way Sequence Engine:** Combine time delays, signal Anchors (Hooks), and auto-restarts.
* **Signal Anchors (Hooks):** *Note: To use the "Anchor" wait feature, you must insert a small snippet into your target Python script that sends a ready signal back to VenvHub once the program successfully loads.*
* **Live RAM Monitor:** Tracks and displays the memory usage of running containers in real-time.
* **Intelligent Watchdog:** Monitors PIDs in the background. If a process crashes, it can intelligently respawn it (up to 3 times before applying a fatal block).

---

#### PyInstaller Builder with Auto-Injector
A visual tool for creating `.exe` files. Not only does it generate a "Birth Certificate" (JSON metadata about the Python version and packages) and bundle the lightning-fast `uv.exe` installer, but its **Auto-Injector** also detects which VenvHub Local Packages your project uses and dynamically injects their source code and assets into the build (via `--paths` and `--add-data`).

---

#### Local Linker – Share Code Across Projects Without Copying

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

#### What Does the Linker Do Completely on Its Own?

* **Automatic Dependency Installation:** If your shared library requires third-party packages (e.g., `requests`), the Linker automatically downloads and installs them into your project's active virtual environment.

* **Turnkey Tech Presets & Stacks:** Need a complete environment for Data Science, FastAPI, or Machine Learning? Linker modules can serve as full-featured technology presets. With a single click, you install all essential packages, configure matching editor extensions, and add workflow tasks—with the freedom to cleanly unlink them anytime.

* **Project Integrity Shield:** VenvHub prevents accidental deletion of dependencies required by your linked libraries, protecting your project from broken environments.

* **Instant VS Code & Cursor AI Configuration:** Autocompletion (IntelliSense/Pylance) and linting work right out of the box. Custom tasks and keybindings defined by the library are automatically injected into your editor workspace.

* **Clean Unlinking (Autoremove):** When you unlink a library, the Linker safely removes orphaned dependencies that are no longer used by any project and cleans up editor settings without touching your custom configurations.

* **USB & Portable Ready:** Moving your projects on a USB drive across different machines? If drive letters change (e.g., from `D:\` to `E:\`), the Linker automatically repairs all paths without manual intervention.

* **PyInstaller (.exe) Ready:** When building an executable `.exe` from your project, the Linker automatically bundles all linked code and related assets into the build—no manual path configuration needed.

---

### Turnkey Tech Presets & IDE Workspaces (1-Click Ecosystem)

Setting up a specialized Python project traditionally requires repetitive configuration: searching for compatible libraries, debugging dependency conflicts, finding the right extensions in VS Code or Cursor AI, and configuring linters, formatters, tasks, and keybindings.

VenvHub Pro completely eliminates this overhead. Built directly on top of the **Linker Architecture**, the system provides over 50 pre-configured, modular **Technology Presets** and **IDE Toolkits**.

> **Source & Module Directory:**  
> All ready-to-use modules are maintained in [`linker_modules/`](https://github.com/schnidi/venvhub/tree/main/linker_modules) inside the project repository, or locally in your VenvHub installation folder under `linker_modules/presets/` and `linker_modules/vscode/`.

#### 💡 How It Works in 3 Steps:
1. **Select & Check:** In the VenvHub Manager, choose your project and simply check the desired Presets (e.g., `preset_web_api_fastapi`) and IDE Toolkits (e.g., `vscode_icons`, `vscode_python_ruff_modern`).
2. **Instant Configuration:** VenvHub's engine immediately pulls and installs all required dependencies into your active environment using the ultra-fast `uv` or standard `pip` installer. Concurrently, it configures your editor workspace (`.vscode/settings.json`), installs IDE extensions silently via CLI, and sets up project tasks.
3. **Clean Unlinking (Zero-Footprint Autoremove):** When your project or experiment is finished, simply uncheck the modules. VenvHub safely purges orphaned packages through its APT Reconciliation engine and cleanly removes editor settings without altering your custom code.

---

#### IDE Toolkits (VS Code & Cursor AI Configuration)

These modules directly configure your editor environment, silently install official extensions, and set up optimal workspace preferences:

<details>
<summary><b>Expand IDE Toolkits Table (12 modules)</b></summary>

| Folder / Module | Installed Extensions (Extension IDs) | Editor Configuration & Benefits |
| :--- | :--- | :--- |
| `vscode_icons`<br>`vscode_theme_icons` | `PKief.material-icon-theme`<br>`vscode-icons-team.vscode-icons` | Sets `workbench.iconTheme` to Material Icons, registers the dedicated shortcut (`Ctrl+K I`), and enables adaptive folder/file iconography. |
| `vscode_python_core` | `ms-python.python`<br>`ms-python.vscode-pylance`<br>`ms-python.debugpy` | Core Python foundation: automatic binding to the active venv interpreter, Pylance IntelliSense, and integrated Debugpy debugging. |
| `vscode_python_ruff_modern` | `charliermarsh.ruff` | Configures Ruff as the default editor formatter (`editor.defaultFormatter`), enables format-on-save, and automates import organization. |
| `vscode_python_classic_formatters` | `ms-python.black-formatter`<br>`ms-python.isort`<br>`ms-python.flake8` | Classic tooling: independent linting via Flake8, import sorting via isort, and code formatting via Black. |
| `vscode_jupyter_data` | `ms-toolsai.jupyter`<br>`ms-toolsai.jupyter-keymap`<br>`ms-toolsai.vscode-jupyter-cell-tags`<br>`ms-toolsai.data-wrangler` | Complete interactive `.ipynb` notebook workflow, in-editor cell execution, and visual DataFrame exploration with Data Wrangler. |
| `vscode_docker_devops` | `ms-azuretools.vscode-docker` | Syntax highlighting and linting for Dockerfile/compose files, container and image management directly from the sidebar. |
| `vscode_git_pro` | `eamodio.gitlens`<br>`donjayamanne.githistory` | Inline git-blame annotations, visual branch comparison, commit exploration, and complete repository history tracking. |
| `vscode_database_sql` | `mtxr.sqltools`<br>`ckolkman.vscode-postgres`<br>`qwtel.sqlite-viewer` | In-editor SQLite and PostgreSQL database inspection, visual table browsing, and interactive SQL query execution. |
| `vscode_web_api_tools` | `humao.rest-client`<br>`42crunch.vscode-openapi` | Native HTTP/REST testing from `.http` files, request replay, and OpenAPI/Swagger schema validation. |
| `vscode_django_web` | `batisteo.vscode-django` | Full syntax support, tags, filters, and code completion for Django HTML templates (`{% %}`, `{{ }}`). |
| `vscode_docs_markdown` | `yzhang.markdown-all-in-one`<br>`shd101wyy.markdown-preview-enhanced` | Live bi-directional markdown preview, automatic Table of Contents (TOC) generation, and KaTeX math formula rendering. |
| `vscode_productivity_lens` | `gruntfuggly.todo-tree`<br>`alefragnani.Bookmarks` | Centralized `TODO:` / `FIXME:` tree viewer and numbered line bookmarking for rapid code navigation. |

</details>

---

#### Technology Presets (Python Environment Stacks)

These presets automatically install cohesive sets of libraries into your virtual environment with verified compatibility:

<details>
<summary><b>Expand Technology Presets Table (48 presets)</b></summary>

| Category | Folder / Module | Included Python Packages | Primary Focus & Description |
| :--- | :--- | :--- | :--- |
| **AI, ML & NLP** | `preset_ml_starter` | `scikit-learn`, `numpy`, `pandas`, `joblib`, `scipy` | Foundational machine learning algorithms, regression, classification, and model persistence. |
| | `preset_deep_learning_pytorch` | `torch`, `torchvision`, `torchaudio`, `accelerate` | GPU-accelerated deep neural networks and distributed model training. |
| | `preset_deep_learning_jax` | `jax`, `jaxlib`, `flax`, `optax` | Google's high-performance numerical computing and differentiable programming stack. |
| | `preset_llm_app_starter` | `langchain`, `langchain-community`, `llama-index`, `openai`, `tiktoken` | Context-aware LLM orchestration, RAG architectures, and vector embeddings. |
| | `preset_nlp_transformers` | `transformers`, `datasets`, `tokenizers`, `huggingface-hub`, `sentencepiece` | State-of-the-art transformer models (LLaMA, BERT, Mistral, Whisper). |
| | `preset_nlp_toolkit` | `spacy`, `nltk`, `gensim`, `textblob` | Classical NLP pipelines, POS tagging, lemmatization, and sentiment analysis. |
| **Data & Analytics** | `preset_data_science_starter` | `pandas`, `numpy`, `matplotlib`, `seaborn`, `openpyxl` | Core tabular data manipulation, spreadsheet import/export, and standard charts. |
| | `preset_data_science_full` | `pandas`, `polars`, `numpy`, `scipy`, `seaborn`, `plotly`, `statsmodels` | Comprehensive data science suite featuring the ultra-fast Polars engine. |
| | `preset_data_engineering` | `polars`, `pyarrow`, `duckdb`, `sqlalchemy`, `pydantic` | High-speed ETL pipelines, columnar storage (Parquet), and in-process SQL analysis. |
| | `preset_visualization_suite` | `plotly`, `seaborn`, `matplotlib`, `bokeh`, `altair` | High-impact static, dynamic, and interactive analytical plotting. |
| | `preset_interactive_dashboard` | `streamlit`, `dash`, `panel`, `watchdog` | Pure Python web applications and analytical dashboards without frontend code. |
| | `preset_jupyterlab_full` | `jupyterlab`, `ipywidgets`, `nbformat`, `notebook` | Complete notebook research environment with interactive UI widgets. |
| | `preset_financial_analysis` | `yfinance`, `ta`, `pandas-datareader`, `quantstats` | Market data acquisition, algorithmic trading indicators, and portfolio performance analysis. |
| | `preset_financial_llm` | `yfinance`, `langchain`, `chromadb`, `pydantic` | AI-powered analysis of SEC filings, earnings calls, and financial reports. |
| | `preset_time_series_classic` | `statsmodels`, `prophet`, `pmdarima`, `sktime` | Traditional forecasting, seasonal decomposition, and auto-ARIMA algorithms. |
| | `preset_time_series_deep_learning` | `darts`, `neuralprophet`, `torch` | Neural-network-driven time series modeling and sequential forecasting. |
| **Web & APIs** | `preset_web_api_fastapi` | `fastapi`, `uvicorn[standard]`, `pydantic`, `httpx`, `python-multipart` | High-performance asynchronous RESTful APIs with auto-generated Swagger UI. |
| | `preset_web_app_django` | `django`, `django-environ`, `psycopg2-binary`, `pillow` | Enterprise-grade full-stack web framework with integrated ORM and admin interface. |
| | `preset_web_app_flask` | `flask`, `flask-sqlalchemy`, `flask-login`, `python-dotenv` | Lightweight, modular web services and microservice endpoints. |
| | `preset_async_backend` | `aiohttp`, `anyio`, `asyncpg`, `aioredis`, `uvloop` | Asynchronous event-loop architecture, WebSockets, and non-blocking database operations. |
| | `preset_full_stack_reflex` | `reflex` | Full-stack reactive web applications written entirely in pure Python. |
| | `preset_web_scraping` | `beautifulsoup4`, `scrapy`, `playwright`, `selenium`, `lxml` | Automated web extraction, DOM parsing, and headless browser automation. |
| **Vision & Media** | `preset_computer_vision` | `opencv-python`, `pillow`, `numpy` | Image filtering, morphological operations, matrix transformations, and camera streaming. |
| | `preset_computer_vision_full` | `opencv-python-headless`, `albumentations`, `ultralytics`, `timm` | Real-time YOLO object detection, instance segmentation, and advanced augmentations. |
| | `preset_audio_processing` | `librosa`, `soundfile`, `pydub`, `scipy` | Audio feature extraction, spectrogram generation, and format conversion. |
| | `preset_video_processing` | `moviepy`, `opencv-python`, `imageio`, `ffmpeg-python` | Programmatic video editing, frame processing, and dynamic clipping. |
| **Science & Research** | `preset_scientific_computing_scipy` | `scipy`, `numpy`, `sympy`, `mpmath` | Numerical calculus, linear algebra routines, and symbolic mathematics. |
| | `preset_astronomy_astrophysics` | `astropy`, `astroquery`, `sunpy`, `photutils` | FITS image handling, celestial coordinate conversion, and stellar photometry. |
| | `preset_bioinformatics` | `biopython`, `pysam`, `scanpy` | FASTA/FASTQ sequence alignment, genome annotation, and single-cell RNA analysis. |
| | `preset_climate_earth_science` | `xarray`, `netcdf4`, `cartopy`, `cftime` | Multidimensional climate arrays, NetCDF geospatial modeling, and global mapping. |
| | `preset_geospatial_analysis` | `geopandas`, `shapely`, `fiona`, `pyproj` | Vector spatial layers, shapefile operations, and geographic projection transformations. |
| | `preset_computational_chemistry` | `rdkit`, `ase`, `mendeleev` | Cheminformatics, molecular descriptors, SMILES parsing, and atomic simulation. |
| | `preset_physics_simulation` | `scipy`, `matplotlib`, `vpython`, `pymunk` | Particle dynamics, rigid-body physics, and 2D/3D numerical simulations. |
| **Cloud & DevOps** | `preset_aws_cloud` | `boto3`, `botocore`, `s3transfer`, `awscli` | Amazon Web Services SDK integration (S3, SQS, DynamoDB, Lambda, IAM). |
| | `preset_messaging_kafka` | `kafka-python`, `confluent-kafka` | Event-driven pub/sub messaging and high-throughput streaming pipelines. |
| | `preset_security_toolkit` | `scapy`, `cryptography`, `paramiko`, `pyopenssl` | Packet inspection, custom protocol crafting, cryptography, and automated SSH tunnels. |
| | `preset_system_monitoring` | `psutil`, `prometheus-client`, `rich` | Hardware telemetry, process monitoring, and Prometheus metric exporters. |
| | `preset_devops_toolkit` | `click`, `rich`, `invoke`, `pyyaml`, `docker` | Infrastructure automation, CLI development, and Docker engine control. |
| **Apps & Quality** | `preset_gui_development` | `PyQt6`, `PySide6`, `customtkinter` | Cross-platform desktop GUIs with responsive windows and modern widgets. |
| | `preset_game_dev_pygame` | `pygame-ce`, `numpy` | 2D game loops, sprite management, and sound effects using Pygame Community Edition. |
| | `preset_game_dev_arcade` | `arcade`, `pytiled-parser` | Modern hardware-accelerated 2D game framework with Tiled map integration. |
| | `preset_desktop_automation` | `pyautogui`, `keyboard`, `mouse`, `pygetwindow` | OS-level input simulation, mouse clicks, keypress automation, and window control. |
| | `preset_pdf_documents` | `pypdf`, `pdfplumber`, `reportlab`, `fpdf2` | PDF parsing, table extraction, document merging, and dynamic invoice generation. |
| | `preset_modern_dev_ruff` | `ruff`, `pre-commit` | Blazing-fast Rust-based linting and code formatting pipeline. |
| | `preset_testing_suite` | `pytest`, `pytest-cov`, `pytest-mock` | Standard unit testing, fixture management, and test coverage calculation. |
| | `preset_testing_full` | `pytest`, `pytest-cov`, `pytest-xdist`, `hypothesis`, `tox` | Multi-process testing, property-based verification, and multi-version test orchestration. |
| | `preset_documentation_site` | `mkdocs`, `mkdocs-material`, `mkdocstrings[python]` | Static technical documentation built directly from source code docstrings. |
| | `preset_dev_essentials` | `requests`, `python-dotenv`, `pydantic`, `rich`, `loguru` | Standard starter kit for robust logging, configuration, and API communication. |

</details>

---

#### Editable Installs (`pip -e`)
Share your custom code and libraries across multiple projects without constantly copying them:
* **Editable Packages Manager:** A dedicated UI for managing `pip install -e` projects, fully protected by the APT logic (preventing accidental uninstallation of shared core libraries).

#### Portable Mode & Hardware Locking (Security)
Working from a USB drive? VenvHub tracks drives using exact **Volume UUIDs**, so it doesn't get confused if Windows assigns a different drive letter.
* **Machine ID Lock:** If you plug your USB drive into a different PC, VenvHub calculates a SHA-256 hardware hash. For security reasons, it *blocks* the execution of System Venvs (preventing critical C-library and absolute path crashes on the foreign PC), while allowing pure Embed Venvs to run anywhere.

---

#### Isolated IDE User Profiles
Each profile has its own extensions, settings, and keybindings. Ideal for teamwork or switching between different types of projects. Profiles are fully portable on your USB drive, and with just one click, you can import your current Windows system settings (`%APPDATA%`) directly into a portable profile.

---

#### Local Embeddable Runtimes
Download "Local" Python versions from official ZIP archives directly via the UI. VenvHub automatically "hacks" and fixes them (installs Pip, unlocks `site-packages` in the `._pth` file) so they behave like full installations—without ever touching your Windows Registry.

---

#### Frameless UI & Dual-Theme System
A beautiful, modern user interface without classic Windows borders (custom title bar), featuring a responsive 3-zone Drag & Drop table system. It runs on a robust Compatibility Bridge supporting both PyQt6 and PySide6. You can even let AI recolor your QSS skins and import them with a single click.

---

#### Secure Execution & Background Services
* **Smart WinAdmin (UAC):** The system only requests Administrator privileges exactly when needed (e.g., writing to protected system folders like `C:\Program Files`) and streams live progress back to the UI.
* **GitHub Auto-Updater:** A silent background thread checks the GitHub API for new releases and notifies you with a title bar icon if an update is available.
  
---

#### Interactive Dependency Tree & TOML Exporter (Venv Tree)
A dedicated interactive visualization tool for your virtual environments that completely replaces confusing flat package lists:

- **Source & Ownership Hierarchy:** Instead of one big list, packages are grouped into distinct roots:
  - **Local Linker Modules:** Modules connected via the VenvHub Linker.
  - **Editable Projects (`pip -e`):** Local repository-linked packages on your drive.
  - **Project Requirements:** Root packages declared in your `requirements.txt`.
  - **Manual / Explicit:** Ad-hoc packages installed directly by you.
  - **System Packages:** Isolated base environment tools protected from deletion.
  - **True Orphans:** Unused packages detected and ready for cleanup.
- **Deep Inspector Side Panel:** Click any package to instantly see who keeps it alive (exact owners and reverse dependencies), direct requirements, bound `[extras]` (e.g., `requests[socks] -> pysocks`), license, and disk paths.
- **PEP 621 `pyproject.toml` Exporter:** Export dependencies to a clean, modern `pyproject.toml` using checkboxes. Automatically preserves Git repository URLs (PEP 610) instead of raw version numbers.
- **Real-Time Search & Filters:** Live search that auto-expands branches, category counter buttons, and on-the-fly language switching.

---

#### PDF Environment Audit Export
Generates a clean A4 PDF document from the selected virtual environment with a complete technical, licensing, and security report. Data collection runs in the background with progress tracking and cancellation support, and the PDF styling is controlled by an external QSS stylesheet from `themes/pdf_qss/` (`standard.qss` by default).

- **What's Included in the Generated PDF:**
  - **Environment & Disk Identification:** Venv name and path, project, package manager (`pip`/`uv`), portable mode, Portability Guard status, environment disk size, and free disk space.
  - **Summary & Dependency Integrity:** Package counts by source and category (`requirements.txt`, manual, `pip -e`, Linker, system, orphans), outdated package count, and dependency conflict check results.
  - **Python Runtime:** Python version, interpreter origin, `pip` and `uv` status, PEP 508 parameters, and `pyvenv.cfg` contents.
  - **Security Audit:** Selected scanner, vulnerable package counts by severity (`CRITICAL`, `HIGH`, `MEDIUM`, `LOW`, `UNKNOWN`), and a table of detected CVEs with fixed versions.
  - **Local Linker & Editable Projects (`pip -e`):** List of connected modules and local projects including licenses, authors, manifests, disk paths, Git repository info (branch/commit), and linked VS Code extensions/tasks.
  - **`requirements.txt` & APT State:** Overview of declared/locked packages, `[extras]` bindings, and `package_origins` (Git/URL source).
  - **License Summary & Full Package Table:** Percentage breakdown of licenses across the environment and a detailed listing of all packages (current vs. latest version, license, origin, owners, dependencies, and vulnerability status).

---

#### Environment Snapshots (Venv Snapshot Engine)
Stuck in dependency hell or worried about breaking a stable environment before testing an update? VenvHub Pro introduces a robust **Snapshot & Rollback Engine** inspired by enterprise container management.

Here is how it protects your work:

1. **Snapshot Creation (The Full-State Capsule)**
   * **More than just `requirements.txt`:** Standard requirement files often miss critical context. The snapshot engine generates a dedicated `.toml` file (stored in `.venvhub_snapshots/`) carrying the complete **VenvHub Capsule**:
     - Exact pinned versions (`==`) of all installed packages.
     - **Hidden APT State** (`venvhub_apt_state.json`) – tracking whether a package was installed explicitly, via requirements, or as a transitive dependency.
     - **Local Linker Modules** active at that moment, including their schemas and bindings.
     - **Editable Projects (`pip -e`)** and their precise disk paths.

2. **Intelligent Diff (Asynchronous Analysis)**
   - Clicking a snapshot instantly triggers an asynchronous background worker (`_SnapshotDiffWorker`) that compares the disk against the snapshot without freezing the UI, organizing changes into 6 clear categories:
     - 🟢 **Missing packages** (ready to install).
     - 🔵 **Version changes** (package exists, but version differs).
     - 🔴 **Extra packages** (present on disk, but not in snapshot – candidates for cleanup).
     - 🔗 **Linker modules** (active local modules).
     - 🟡 **APT state changes** (metadata and ownership updates).
     - ⚪ **Unchanged packages** (everything matches).

3. **Pre-Flight Path Validation**
   - Before executing any rollback, a strict pre-flight check validates that all directories for Linker modules and `pip -e` projects still exist on disk. 
   - If a development folder was accidentally deleted or moved in the meantime, the restoration halts safely with a detailed error report, preventing environment corruption.

4. **Atomic Rollback with Safety Guardrails**
   - **Automatic Pre-Apply Backup:** Before modifying a single file, the engine automatically generates a hidden restore point (`_rollback_pre_apply.toml`).
   - **Auto-Rollback Safety Net:** If a package installation fails due to a network drop or syntax error during rollback, the system automatically triggers an emergency self-revert, restoring your venv back to its exact working state prior to the operation.
   - **Exclusive Apply Lock:** Prevents overlapping snapshot operations on the same environment.

5. **Native Linker & APT State Synchronization**
   - Rolling back does more than just run `pip install`. It leverages `CoreBridge` and `AptLogic` to completely reconcile your environment:
     - Safely removes obsolete packages while respecting system library protections.
     - Reinstalls standard, editable, and missing dependencies.
     - Re-links local code via `CoreBridge.apply_local_links` and fetches any external dependencies required by your shared modules.
     - Perfectly restores your hidden APT tracking metadata.

---

#### Dependency Security Auditing (Security Auditing Engine)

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

### Full Documentation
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

### Installation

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

### Architecture

#### Dual-Framework Bridge
Written for PyQt6 but includes a Compatibility Bridge (`pyqt_to_pyside.py`) using `MetaPathFinder` . If the environment has PySide6, the bridge silently intercepts all PyQt6 imports and redirects them to PySide6 at runtime.

#### Self-Replication (Dogfooding)
VenvHub Pro can compile itself using its own PyInstaller Builder . This guarantees the builder is production-ready and capable of packaging even complex applications.

#### Build Process
*   UI files (`*.ui`) are loaded dynamically 
*   PyInstaller builds with either PyQt6 or PySide6 (hidden imports needed for PySide6) 
*   NSIS installer script wraps the built `dist/VenvHubPro` folder

---

### Contact / Kontakt
*   **Bug Reports & Feature Requests:** Please open an Issue right here on GitHub.
*   **Business Inquiries & Collaboration:** Please visit my [GitHub Profile](https://github.com/schnidi) where you can find my verified contact details.
