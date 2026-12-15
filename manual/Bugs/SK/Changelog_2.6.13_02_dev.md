# VenvHub Pro - Poznámky k vydaniu (Changelog)

**Verzia:** v2.6.13_02_dev  
**Vývojová vetva:** Spoľahlivé ukladanie a obnova pozícií okien pre Windows a Linux (`xcb`), bezpečné ukončenie `PySide6` v `main.py` a napojenie chýbajúcich okien na `WindowLocation`  
*Tento dokument nadväzuje na verziu `v2.6.13_01_dev` a nahrádza ho. Zaznamenáva opravu služby `WindowLocation` pre ukladanie polôh okien na Windows aj Linuxe, vynútenie `xcb` namiesto `wayland` a bezpečné uvoľnenie okien v `main.py`, ako aj napojenie štyroch okien (`PipEWindow`, `VSCodeUserWindow`, `PipManagerWindow`, `VenvTreeWindow`) na pamäť pozícií.*

---

## 🚀 Nové funkcie a architektonické vylepšenia

### Vylepšenie ukladania a obnovy pozícií okien (`core/logic/sluzby/windows_location.py`)
- **Účel:** Zabezpečiť, aby sa pozícia okien ukladala spoľahlivo na Windows aj na Linuxe (`xcb`), a nie iba v ojedinelých prípadoch pri `closeEvent()`.
- **Riešenie:**
  - `WindowLocation.restore_position()` a `save_position()` ukladajú identifikátor okna na inštanciu (`top._wl_window_name`), pričom počiatočné umiestnenie pri štarte je chránené príznakom `_wl_restoring`.
  - Na Windows v `_WindowsNativeMoveFilter` a `_WindowGuard` doplnené okamžité uloženie pozície po skončení natívneho presunu okna (`WM_EXITSIZEMOVE` a `NonClientAreaMouseButtonRelease` → `_finish_system_move()`).
  - V `WindowLocation.drag_release()` doplnené okamžité uloženie po pustení myši.
  - V `_WindowGuard.eventFilter()` doplnené uloženie pri `QEvent.Type.Close` aj `QEvent.Type.Hide` – vďaka tomu si pozíciu zapamätajú aj `QDialog` okná zatvorené klávesom `Esc` (`reject()`), cez `accept()` alebo cez `hide()`.
  - V `save_position()` zavedené bezpečnostné filtre:
    - ignorovanie minimalizovaných (`isMinimized()`, na Windows aj ochrana proti súradniciam `<= -30000`), maximalizovaných a fullscreen okien,
    - preskočenie zápisu pri aktívnom čistom `wayland` plugine (`platformName().startswith("wayland")`),
    - zápis do `window_positions.json` iba v prípade reálnej zmeny `(x, y)`.

### Napojenie ďalších aplikačných okien na `WindowLocation` (`windows/*.py`)
- **Účel:** Odstrániť ignorovanie polohy pri oknách, ktoré doteraz `WindowLocation` vôbec nevyužívali.
- **Napojené okná:**
  - `windows/pip_e_window.py` (`PipEWindow`) → kľúč `"pip_e_window"` (`restore_position` v `__init__`, `save_position` v `closeEvent`).
  - `windows/vscode_user.py` (`VSCodeUserWindow`) → kľúč `"vscode_user_window"` (`restore_position` v `__init__`, `save_position` v `closeEvent` aj `reject`).
  - `windows/pip_manager_window.py` (`PipManagerWindow`) → kľúč `"pip_manager_window"` (`restore_position` v `__init__`, `save_position` v `_cleanup_before_close` pre `closeEvent` aj `reject`).
  - `windows/venv_tree_window.py` (`VenvTreeWindow`) → kľúč `"venv_tree_window"` (`restore_position` v `__init__`, `save_position` v `closeEvent`).
  - *(Existujúce okná `widget_minibar`, `manager_window`, `local_packages_window`, `snapshot_window` a `package_security_audit_dialog` si túto integráciu zachovávajú a automaticky využívajú aj nové zachytenie `Close`/`Hide` v `WindowLocation`.)*

### Vynútenie `xcb` na Linuxe a bezpečný teardown `PySide6` (`main.py`)
- **Účel:** Zabezpečiť na Linux desktopoch zhodné správanie okien ako na Windows (namiesto obmedzení Waylandu) a zabrániť pádom `PySide6` pri ukončovaní procesu.
- **Riešenie:**
  - V `main.py` na Linuxe (`OSDetector.get_type() == OSType.LINUX`), ak je `QT_QPA_PLATFORM` prázdne alebo začína na `"wayland"`, sa explicitne prepíše na `"xcb"` (namiesto pasívneho `setdefault`).
  - Po skončení `app.exec()` doplnené bezpečné zastavenie `IDEDetector.stop_listening()`, uvoľnenie `manager_window`, `settings_window` a `widget` cez `deleteLater()`, `app.processEvents()`, `del app` a `gc.collect()` ešte pred `sys.exit(exit_code)`.

---

## 🐛 Opravy chýb a stabilita

### Oprava nezapisovania pozícií okien po presune na Windows a pri zatváraní dialógov (`windows_location.py`)
- **Príznak:** Na Windows sa pri natívnom presune okna za titulkovú lištu neaktualizovali súradnice v `window_positions.json` a pri dialógoch zatvorených cez `Esc` / `hide()` sa `closeEvent()` nevykonal, takže zostali staré súradnice zo štartu.
- **Riešenie:** Zachytenie `WM_EXITSIZEMOVE`, `NonClientAreaMouseButtonRelease`, `drag_release`, `Close` a `Hide` priamo v `WindowLocation` a `_WindowGuard`.

### Oprava rozhádzaných okien na Linuxe pod Waylandom (`main.py`)
- **Príznak:** Na natívnom Waylande compositor ignoroval `move(x, y)` a vracal súradnice `(0, 0)`, pričom `os.environ.setdefault("QT_QPA_PLATFORM", "xcb")` neprepísalo existujúcu systémovú premennú `QT_QPA_PLATFORM=wayland`.
- **Riešenie:** Explicitné prepísanie `wayland` → `xcb` ešte pred inicializáciou `QApplication`.

### Oprava pádov pri vypínaní aplikácie v režime `PySide6` (`main.py`)
- **Príznak:** V `fatal_c_crashes.log` dochádzalo pri ukončovaní Pythonu k `Bus error` / `Aborted` v `PySide::destroyQCoreApplicationEv()` → `Shiboken::BindingManager::visitAllPyObjects` → `QObject::~QObject` / `QWidget::~QWidget`.
- **Riešenie:** Riadené uvoľnenie hlavných okien, zastavenie `IDEDetector` a `gc.collect()` ešte pred ukončením hlavného vlákna a volaním `sys.exit()`.

### Oprava syntaktickej chyby odsadenia (`windows/pip_e_window.py`)
- **Príznak:** `IndentationError` na riadkoch 217–218 v metóde `closeEvent()` pri doplnení ukladania polohy.
- **Riešenie:** Upravené správne 8-medzerové odsadenie tela metódy `closeEvent()`.

---

## 🐧 Poznámka k správe okien na Windows a Linuxe (`xcb`)

1. **Windows vs. Linux (`xcb`) ukladanie pozícií:**
   - Na Windows sa poloha ukladá ihneď po pustení myši (`WM_EXITSIZEMOVE` / `drag_release`) aj pri zatvorení/skrytí okna.
   - Na Linuxe (`xcb`) sa úmyselne nepoužíva žiadny polling časovač na pozadí – poloha okna sa uloží čisto pri jeho zatvorení alebo skrytí (`Close` / `Hide`) a po `drag_release`.
2. **Prečo nestačil čistý Wayland:**
   - Natívny Wayland protokol zámerne neumožňuje aplikáciám čítať globálnu polohu okien ani volať `move(x, y)` pre top-level okná. Prepnutím Qt na `xcb` (XWayland) fungujú súradnice, `WindowLocation` aj `WindowStaysOnTopHint` konzistentne s Windowsom.

---

## 🔮 TODO & Architektonické úlohy

### 1. Ukladanie pozícií okien a multiplatformová stabilita štartu/vypnutia (DOKONČENÉ V TEJTO ETAPE)
- [x] Opraviť `core/logic/sluzby/windows_location.py` (`WM_EXITSIZEMOVE`, `drag_release`, `Close`/`Hide`, ochrana minimalizácie a Waylandu).
- [x] Napojiť `windows/pip_e_window.py` (`"pip_e_window"`) a opraviť odsadenie `closeEvent()`.
- [x] Napojiť `windows/vscode_user.py` (`"vscode_user_window"`).
- [x] Napojiť `windows/pip_manager_window.py` (`"pip_manager_window"`).
- [x] Napojiť `windows/venv_tree_window.py` (`"venv_tree_window"`).
- [x] Vynútiť `xcb` na Linuxe pri štarte a pridať čistý shutdown okien + `IDEDetector.stop_listening()` do `main.py`.

### 2. Zjednotenie priority hľadania `site-packages` v jadre *(prenesené z v2.6.13_01_dev – voliteľná poistka)*
- [ ] V `core/logic/sluzby/apt_logic.py` (`_get_site_packages_dir`) a `core/logic/sluzby/local_packages_sync.py` (`_find_site_packages_dir`) obrátiť poradie kontroly na Linuxe: prioritne hľadať `lib/python*/site-packages` a `lib/site-packages` použiť až ako fallback.

### 3. Voliteľné vylepšenia pre prostredia bez XWaylandu *(prenesené z v2.6.12_05_dev)*
- [ ] Ak by aplikácia musela bežať na čistom Waylande bez `xcb`, zvážiť `QSystemTrayIcon` pre záchranu `ProjectMiniBar` a vnorenie/popup režim pre `QuickSettingsWindow`.

### 4. Audit a dopracovanie zostávajúcich modulov pre Linux/macOS *(prenesené z v2.6.12_04_dev)*
- [ ] Overiť `core/logic/sluzby/win_admin.py` a `windows/python_ver.py`, aby importy pri inicializácii `MasterManager` nevyvolali chybu na Linuxe/macOS.
- [ ] Overiť multi-OS správanie v `vs_code_json.py`, `ide_paths.py`, `copy_del.py` a `local_packages_sync.py`.
- [ ] Dopracovať multiplatformovú podporu v `PyInstaller Builder` (`BuilderWindow` – prípony binárok bez `.exe`, `.icns`/`.png` ikony) pred opätovným sprístupnením záložky `4`.
- [ ] Skontrolovať prípadný problém s `pip -e` cestou / správou na Linuxe (`core/logic/pip_manager.py`, `core/logic/sluzby/venv/editable_service.py`).

### 5. Správa balíčka ReportLab pre PDF Audit *(prenesené z v2.6.12_03_dev)*
- [ ] Overiť prítomnosť knižnice `reportlab` v koreňovom `requirements.txt` projektu VenvHub Pro a overiť korektné pribalenie fontov a modulov pri kompilácii cez PyInstaller.

### 6. Rozšírenie externých PDF QSS štýlopisov *(prenesené z v2.6.12_03_dev)*
- [ ] Doplniť chýbajúce šablóny `compact.qss`, `security.qss` a `dark.qss` do priečinka `themes/pdf_qss/`.
- [ ] Implementovať prepínač PDF šablóny v používateľskom rozhraní.

### 7. Lokalizačné slovníky (`translations/*.json`) *(prenesené z v2.6.12_03_dev)*
- [ ] Zapísať nové kľúče `msg_uv_missing_for_active_linux` a `msg_uv_missing_for_active_macos` do `translations/sk_SK.json`, `translations/en_US.json` a `translations/ru_RU.json`.
- [ ] Doplniť zostávajúce prekladové reťazce pre auditné kľúče `pkg_info_*`, `audit_pdf_*` a IDE kľúče `err_*` / `msg_*` do súborov `translations/sk_SK.json`, `translations/en_US.json` a `translations/ru_RU.json`.

---

## 🧪 Testovacie scenáre a overenie funkčnosti (QA)

### Scenár 1: Zapisovanie a obnova pozícií na Windows (`windows_location.py` + napojené okná)
1. Spustite aplikáciu na Windows, postupne otvorte a presuňte okná: `widget_minibar`, `manager_window`, `local_packages_window`, `pip_e_window`, `vscode_user_window`, `pip_manager_window`, `venv_tree_window`.
2. Okná zatvorte krížikom aj klávesom `Esc`, prípadne okno minimalizujte a zavrite.
3. **Overenie:**
   - V `window_positions.json` sa uložia reálne súradnice `x, y` pre každé okno (bez hodnôt `-32000`).
   - Po opätovnom otvorení sa všetky okná vykreslia na svojich posledných uložených pozíciách.

### Scenár 2: Zapisovanie a obnova pozícií na Linuxe pod `xcb` (`main.py` + `windows_location.py`)
1. Spustite `python main.py` na Linuxe (bez manuálneho nastavovania premennej v termináli).
2. Presuňte `ProjectMiniBar`, `MasterManager` aj dialógové okná (`PipEWindow`, `VSCodeUserWindow`, `PipManagerWindow`, `VenvTreeWindow`, `LocalPackagesWindow`) a zatvorte ich.
3. **Overenie:**
   - `main.py` prepíše prípadný `wayland` na `xcb`.
   - Po zatvorení alebo skrytí ktoréhokoľvek okna sa jeho pozícia zapíše do `window_positions.json` a po ďalšom otvorení sa správne obnoví.

### Scenár 3: Čisté ukončenie aplikácie v `PySide6` režime (`main.py`)
1. Otvorte a zatvorte viacero okien a následne aplikáciu ukončite krížikom na `ProjectMiniBar`.
2. **Overenie:**
   - Proces sa ukončí s návratovým kódom `0` bez pádu `Bus error` / `Aborted` v `fatal_c_crashes.log`.

---

## 📁 Modifikované a novovytvorené súbory

- `core/logic/sluzby/windows_location.py` *(Pridané ukladanie po `WM_EXITSIZEMOVE`, `NonClientAreaMouseButtonRelease`, `drag_release`, `Close` a `Hide`; doplnená ochrana proti minimalizácii, maximalizácii a čistému Waylandu.)*
- `main.py` *(Prepísanie `QT_QPA_PLATFORM=wayland` na `xcb` na Linuxe; bezpečné zastavenie `IDEDetector` a uvoľnenie okien pred `sys.exit()`.)*
- `windows/pip_e_window.py` *(Napojené na `WindowLocation` pod kľúčom `"pip_e_window"` a opravené odsadenie v `closeEvent()`.)*
- `windows/vscode_user.py` *(Napojené na `WindowLocation` pod kľúčom `"vscode_user_window"` v `__init__`, `closeEvent()` a `reject()`.)*
- `windows/pip_manager_window.py` *(Napojené na `WindowLocation` pod kľúčom `"pip_manager_window"` v `__init__` a `_cleanup_before_close()`.)*
- `windows/venv_tree_window.py` *(Napojené na `WindowLocation` pod kľúčom `"venv_tree_window"` v `__init__` a `closeEvent()`.)*
- `Changelog_2.6.13_02_dev.md` *(Tento dokument; nahrádza a premazáva `Changelog_2.6.13_01_dev.md`.)*