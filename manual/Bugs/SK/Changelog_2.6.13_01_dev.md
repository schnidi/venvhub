# VenvHub Pro - Poznámky k vydaniu (Changelog)

**Verzia:** v2.6.13_01_dev  
**Vývojová vetva:** Multiplatformové opravy GUI okien (`widget.py`, `vscode_user.py`, `local_packages_window.py`), OS-špecifická hláška pre chýbajúce `uv` v `manager.py` a lokalizačné kľúče (SK/EN/RU)  
*Tento dokument nadväzuje na verziu `v2.6.13_00_dev` a nahrádza ho. Zaznamenáva prispôsobenie mini-widgetu pre non-Windows systémy, náhradu `os.startfile` pri otváraní priečinka profilu, opravu hľadania `venvhub.json` v `lib/pythonX.Y/site-packages` na Linuxe a oddelenie hlášky pre chýbajúce `uv` podľa detekovaného OS.*

---

## 🚀 Nové funkcie a architektonické vylepšenia

### Vynútenie `single` režimu a skrytie prepínača režimov mimo Windows (`windows/widget.py`)
- **Účel:** Zabezpečiť, aby na systémoch Linux a macOS nebolo dostupné multi-run prepínanie a aplikácia bežala bezpečne v `single` režime s využitím pamäťového detektora OS (`0 ms`).
- **Riešenie:**
  - Do pôvodnej stabilnej verzie `ProjectMiniBar` integrovaný `OSDetector` a `OSType`.
  - V `__init__`, `toggle_app_mode()` a `update_ui_for_mode()` vynútený režim `self.core.app_mode = 'single'` pre každý OS okrem `OSType.WINDOWS`.
  - V `update_ui_for_mode()` sa tlačidlo `btn_toggle_mode` na non-Windows systémoch skrýva (`hide()`) a na Windows zobrazuje (`show()`).

### Multiplatformové otváranie priečinka profilu IDE (`windows/vscode_user.py`)
- **Účel:** Odstrániť závislosť na Windows-only funkcii `os.startfile()` v okne správy profilov editora (`VSCodeUserWindow`).
- **Riešenie:**
  - Doplnené importy `subprocess` a `OSDetector`, `OSType`.
  - V metóde `on_open_folder()` sa cieľový priečinok profilu otvára podľa `OSDetector.get_type()`:
    - `OSType.WINDOWS`: pôvodné `os.startfile(profile_path)`.
    - `OSType.MACOS`: `subprocess.Popen(["open", profile_path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)`.
    - `OSType.LINUX` / ostatné POSIX: `subprocess.Popen(["xdg-open", profile_path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)`.
  - Pridané zachytenie výnimiek cez `try/except` s výpisom chyby do logu okna (`self.log_message`).

### OS-špecifická hláška pre chýbajúce `uv` (`windows/manager.py` + `translations/*.json`)
- **Účel:** Nezmiešavať Windows a Linux inštrukcie do jedného všeobecného textu a zachovať pôvodnú Windows hlášku nedotknutú.
- **Riešenie:**
  - V `MasterManager.on_package_manager_changed()` doplnené vetvenie cez `OSDetector.get_type()`:
    - `OSType.WINDOWS`: ponechaný pôvodný prekladový kľúč `msg_uv_missing_for_active` a pôvodný Windows text (`PATH` vo Windows).
    - `OSType.LINUX`: samostatný kľúč `msg_uv_missing_for_active_linux` s textom pre Linux (`~/.local/bin`, premenná `PATH`).
    - `OSType.MACOS` / ostatné: samostatný kľúč `msg_uv_missing_for_active_macos`.
  - Pripravené prekladové kľúče `msg_uv_missing_for_active_linux` a `msg_uv_missing_for_active_macos` v jazykoch **SK**, **EN** a **RU**.

---

## 🐛 Opravy chýb a stabilita

### Oprava cesty k `venvhub.json` na Linuxe v okne lokálnych balíčkov (`windows/local_packages_window.py`)
- **Príznak:** Metóda `_get_state_file_path()` na Linuxe skladala cestu `venv/lib/site-packages/venvhub.json` namiesto `venv/lib/pythonX.Y/site-packages/venvhub.json`. Navyše volaním `os.makedirs(site_packages_dir, exist_ok=True)` vytvárala prázdny falošný priečinok `venv/lib/site-packages`.
- **Dôsledok v jadre:** Existencia tohto prázdneho priečinka `venv/lib/site-packages` na disku spôsobovala, že `AptLogic._get_site_packages_dir()` (ktorý na Linuxe kontroluje `lib/site-packages` pred `glob` vyhľadávaním `lib/python*/site-packages`) sa zastavil na prázdnom priečinku, nenašiel tam `venvhub_apt_state.json` (uložený v `lib/python3.15/site-packages`) a `LocalLinkerService` následne vyhodil chybu `APT: CORRUPT`.
- **Riešenie:**
  - V `_get_state_file_path()` použitý `OSDetector.get_type() == OSType.WINDOWS` pre cestu `Lib/site-packages/venvhub.json`.
  - Mimo Windows sa prioritne prehľadá `lib/python*/site-packages` (priečinky začínajúce na `python`) a až ako fallback sa vráti `lib/site-packages/venvhub.json`.
  - Odstránené `os.makedirs(...)` z `_get_state_file_path()`, aby čítanie stavu nikdy nevytváralo neexistujúce priečinky.

### Oprava pádu `AttributeError` pri otváraní priečinka profilu na Linuxe (`windows/vscode_user.py`)
- **Príznak:** Kliknutie na otvorenie priečinka profilu mimo Windows zlyhalo, pretože `os.startfile` existuje iba na Windows.
- **Riešenie:** Nahradené natívnym spustením `xdg-open` (Linux) / `open` (macOS) cez `subprocess.Popen` podľa `OSDetector.get_type()`.

---

## 🐧 Poznámka k štruktúre `site-packages` na Linuxe (`lib/pythonX.Y/site-packages`)

Na Linuxových venvoch ležia dáta balíčkov a stavové súbory VenvHub (`venvhub.json`, `venvhub_links.pth`, `venvhub_apt_state.json`) v priečinku `lib/pythonX.Y/site-packages/` (napr. `lib/python3.15/site-packages/`):
1. **Zvyškové prázdne `lib/site-packages`:** Ak bol v testovacom venve predtým spustený starý kód `LocalPackagesWindow`, zostal po ňom prázdny priečinok `lib/site-packages`. Ten treba z testovacieho venvu vymazať, inak zmätie súčasnú kontrolu v `AptLogic._get_site_packages_dir()` aj `LocalPackagesSyncService._find_site_packages_dir()`.
2. **Prekladové kľúče podľa OS:** Použitie oddelených kľúčov (`msg_uv_missing_for_active` pre Windows vs. `msg_uv_missing_for_active_linux` pre Linux) zabraňuje tomu, aby existujúci Windows preklad v JSON súbore prepísal Linuxovú hlášku.

---

## 🔮 TODO & Architektonické úlohy

### 1. Multiplatformové opravy GUI okien a lokalizácia hlášok (DOKONČENÉ V TEJTO ETAPE)
- [x] Integrovať `OSDetector` do stabilnej verzie `windows/widget.py` (`single` režim a skrytie `btn_toggle_mode` mimo Windows).
- [x] Nahradiť `os.startfile` v `windows/vscode_user.py` (`on_open_folder`) pomocou `OSDetector` + `subprocess.Popen`.
- [x] Opraviť `_get_state_file_path()` v `windows/local_packages_window.py` pre `lib/pythonX.Y/site-packages` bez vytvárania prázdneho `lib/site-packages`.
- [x] Rozdeliť hlášku chýbajúceho `uv` v `windows/manager.py` podľa `OSDetector` (`msg_uv_missing_for_active`, `msg_uv_missing_for_active_linux`, `msg_uv_missing_for_active_macos`) a pripraviť SK/EN/RU preklady.

### 2. Zjednotenie priority hľadania `site-packages` v jadre *(nová úloha z diagnostiky)*
- [ ] V `core/logic/sluzby/apt_logic.py` (`_get_site_packages_dir`) a `core/logic/sluzby/local_packages_sync.py` (`_find_site_packages_dir`) obrátiť poradie kontroly na Linuxe: prioritne hľadať `lib/python*/site-packages` a `lib/site-packages` použiť až ako fallback.

### 3. Dopracovanie správania okien pre natívny Linux Wayland *(prenesené z v2.6.12_05_dev)*
- [ ] Rozhodnúť a implementovať spôsob záchrany `ProjectMiniBar` na Waylande (pridanie `QSystemTrayIcon` alebo `hide()`/`show()` reset v `bring_to_front()`).
- [ ] Zvážiť na Linuxe ponechanie systémového rámu pre hlavné okná (`MasterManager`) namiesto `FramelessWindowHint`, aby compositor chránil záhlavie pred lištou.
- [ ] Vyriešiť umiestňovanie `QuickSettingsWindow` pod Waylandom (vnorenie do layoutu alebo `Popup` režim bez závislosti na globálnom `move()`).

### 4. Audit a dopracovanie zostávajúcich modulov pre Linux/macOS *(prenesené z v2.6.12_04_dev)*
- [ ] Overiť `core/logic/sluzby/win_admin.py` a `windows/python_ver.py`, aby importy pri inicializácii `MasterManager` nevyvolali chybu na Linuxe/macOS.
- [ ] Overiť multi-OS správanie v `vs_code_json.py`, `ide_paths.py`, `copy_del.py` a `local_packages_sync.py`.
- [ ] Dopracovať multiplatformovú podporu v `PyInstaller Builder` (`BuilderWindow` – prípony binárok bez `.exe`, `.icns`/`.png` ikony) pred opätovným sprístupnením záložky `4`.
- [ ] Skontrolovať aj prípadný problém s `pip -e` cestou / správou na Linuxe (`windows/pip_e_window.py`, `core/logic/pip_manager.py`, `core/logic/sluzby/venv/editable_service.py`).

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

### Scenár 1: `ProjectMiniBar` na Linuxe (`windows/widget.py`)
1. Spustite aplikáciu na Linuxe (prípadne s manuálne nastaveným `"app_mode": "multi"` v konfigurácii).
2. **Overenie:**
   - Aplikácia prepne režim na `single`, skryje tlačidlo `btn_toggle_mode` a nezobrazuje multi-run rozhranie.
   - Na Windows zostáva prepínač režimu viditeľný a funkčný.

### Scenár 2: Otvorenie priečinka profilu IDE (`windows/vscode_user.py`)
1. V okne `VSCodeUserWindow` na Linuxe vyberte existujúci profil a kliknite na tlačidlo otvorenia priečinka.
2. **Overenie:**
   - Otvorí sa systémový správca súborov priamo v priečinku profilu cez `xdg-open` (na macOS cez `open`, na Windows cez `os.startfile`) bez pádu na `AttributeError`.
   - Pri chýbajúcom priečinku sa do logu zapíše upozornenie bez pádu okna.

### Scenár 3: Čítanie a zápis prelinkovaných balíčkov na Linuxe (`windows/local_packages_window.py`)
1. Overte, že v testovacom Linuxovom venve neexistuje prázdny priečinok `lib/site-packages` (existuje iba `lib/pythonX.Y/site-packages`).
2. Otvorte okno `LocalPackagesWindow`, zaškrtnite lokálny modul a potvrďte prelinkovanie.
3. **Overenie:**
   - Súbor `venvhub.json` sa uloží do `lib/pythonX.Y/site-packages/venvhub.json`, nevznikne prázdny `lib/site-packages` a po opätovnom otvorení okna zostane modul označený ako `✅ Prelinkované`.

### Scenár 4: Hláška chýbajúceho `uv` podľa OS (`windows/manager.py`)
1. V nastaveniach prepnite správcu balíčkov na `UV` v prostredí, kde `CoreBridge.is_uv_installed()` vráti `False`.
2. **Overenie:**
   - Na Linuxe sa zobrazí hláška pre kľúč `msg_uv_missing_for_active_linux` bez zmienky o systéme Windows.
   - Na Windows zostáva pôvodná hláška pod kľúčom `msg_uv_missing_for_active`.

---

## 📁 Modifikované a novovytvorené súbory

- `windows/widget.py` *(Zosúladená pôvodná stabilná verzia s `OSDetector` kontrolou pre vynútenie `single` režimu a skrytie `btn_toggle_mode` mimo Windows.)*
- `windows/vscode_user.py` *(Nahradené `os.startfile` v `on_open_folder()` multiplatformovým spustením cez `OSDetector` a `subprocess.Popen`.)*
- `windows/local_packages_window.py` *(Opravené `_get_state_file_path()` pre `lib/pythonX.Y/site-packages` cez `OSDetector`, odstránené `os.makedirs`.)*
- `windows/manager.py` *(Rozdelená hláška pre chýbajúce `uv` v `on_package_manager_changed()` podľa `OSDetector.get_type()`.)*
- `translations/sk_SK.json`, `translations/en_US.json`, `translations/ru_RU.json` *(Pripravené nové prekladové kľúče `msg_uv_missing_for_active_linux` a `msg_uv_missing_for_active_macos`.)*
- `Changelog_2.6.13_01_dev.md` *(Tento dokument; nahrádza a premazáva `Changelog_2.6.13_00_dev.md`.)*