# VenvHub Pro - Poznámky k vydaniu (Changelog)

**Verzia:** v2.6.13_00_dev  
**Vývojová vetva:** Robustná správa a liečenie UV cache na Linuxe (`uv_commands.py`), rozšírenie CLI dispečera o operácie cache a centralizovaná detekcia binárky cez `UVDetector`  
*Tento dokument nadväzuje na verziu `v2.6.12_05_dev`. Zaznamenáva vyriešenie problému s prístupovými právami UV cache na Linuxe, zavedenie proaktívnej samoliečby archívov balíčkov, rozšírenie dispečera príkazov o natívnu správu cache a integráciu systémových detektorov OS a UV binárky.*

---

## 🚀 Nové funkcie a architektonické vylepšenia

### Proaktívna oprava a liečenie UV cache na Linuxe (`core/logic/commands/uv_commands.py`)
- **Účel:** Zabrániť zlyhaniam inštalácií balíčkov na distribúciách Linuxu, kde UV cache ukladá stiahnuté súbory s reštriktívnymi právami (stav `--w-------` – zápis bez oprávnenia na čítanie), čo viedlo k `Permission Denied` chybám pri extrakcii alebo zostavovaní balíčkov.
- **Riešenie:**
  - Vytvorená privátna metóda `_ensure_linux_cache_healthy()`, volaná priamo počas inicializácie `UvCommandDispatcher.__init__()`.
  - Kontrola platformy cez `OSDetector.get_type() == OSType.LINUX` – na Windows a macOS nedochádza k žiadnemu zbytočnému I/O zaťaženiu.
  - Dynamické zistenie presnej systémovej cesty k cache pomocou natívneho príkazu `uv cache dir`.
  - Rekurzívny prechod podadresára `archive-v0` a oprava práv cez `os.chmod` pridaním bitových masiek `stat.S_IRUSR | stat.S_IWUSR` (čítanie a zápis pre vlastníka) a `stat.S_IXUSR` pre adresáre.
  - Záchranný mechanizmus: ak prechod zlyhá na neočakávanej výnimke, dispečer vykoná bezpečný fallback cez `uv cache clean`.

### Nové natívne príkazy pre správu UV cache (`core/logic/commands/uv_commands.py`)
- **Účel:** Sprístupniť priamu správu úložiska UV cache z dispečera bez nutnosti manuálneho skladania CLI argumentov v iných častiach kódu.
- **Riešenie:**
  - Do registru `self._commands` boli pridané tri nové akcie:
    - `"clean_cache"`: Zostaví príkaz `[uv, "cache", "clean"]` (s voliteľným filtrom balíčka).
    - `"prune_cache"`: Zostaví príkaz `[uv, "cache", "prune"]` na odstránenie neplatných a starých záznamov.
    - `"cache_dir"`: Zostaví príkaz `[uv, "cache", "dir"]` pre zistenie presného umiestnenia úložiska.

### Centralizovaná detekcia binárky `uv` (`core/logic/commands/uv_commands.py`)
- **Účel:** Odstrániť naivnú kontrolu prítomnosti súboru v `Scripts`/`bin` a zabezpečiť spoľahlivé nájdenie binárky naprieč virtuálnymi prostrediami a systémovými cestami.
- **Riešenie:**
  - Integrácia systémovej služby `UVDetector.get_uv_path(self.python_exe)`.
  - Uloženie cesty do inštrukčného atribútu `self.uv_exe`, ktorý dispečer opakovane používa pre volania cache operácií mimo kontextu `pip` subpríkazu.

---

## 🐛 Opravy chýb a stabilita

### Oprava zlyhaní inštalácie z dôvodu zablokovaných práv cache na Linuxe (`uv_commands.py`)
- **Príznak:** Počas opakovaných inštalácií alebo buildov na Linuxe dochádzalo k pádom `uv` s chybou `PermissionDenied` na súboroch v zložke cache `archive-v0`.
- **Riešenie:** Proaktívna kontrola a normalizácia prístupových práv pri štarte dispečera v `_ensure_linux_cache_healthy()`.

### Odstránenie platformovo obmedzenej detekcie executables (`uv_commands.py`)
- **Príznak:** Pôvodná implementácia spoliehala len na lokálne overenie `os.name == 'nt'`, čo nebralo do úvahy špecifické umiestnenia nástroja `uv` spravovaného cez izolované inštalátory (napr. `cargo`, `pipx` či standalone inštalátor).
- **Riešenie:** Delegovanie detekcie na `UVDetector`, ktorý rieši priority hľadania správne podľa platformy.

---

## 🐧 Poznámka k správe UV cache na Linuxe

Na Linuxových systémoch Astral UV využíva centralizovanú cache (`$XDG_CACHE_HOME/uv` alebo `~/.cache/uv`), ktorá používa hardlinky a symlinky na urýchlenie inštalácií do venvov:
1. **Práva súborov:** Ak procesy bežia pod špecifickými umaskami alebo ak dôjde k prerušeniu sťahovania, archívy v `archive-v0` mohli stratiť flag na čítanie (`S_IRUSR`), čo znemožnilo overenie hashov a čítanie archívu.
2. **Prečo nestačí zmazanie celej cache:** Úplné mazanie cache pri každom štarte by degradovalo hlavnú výhodu UV (extrémna rýchlosť vďaka lokálnemu deduplikovanému úložisku). Preto implementovaná metóda cieli iba na normalizáciu bitových masiek súborov a úplné čistenie volá až v prípade kritického zlyhania.

---

## 🔮 TODO & Architektonické úlohy

### 1. Robustnosť UV Manažéra a správa cache (DOKONČENÉ V TEJTO ETAPE)
- [x] Integrovať `UVDetector` a `OSDetector` do `core/logic/commands/uv_commands.py`.
- [x] Implementovať samoliečebnú procedúru `_ensure_linux_cache_healthy()` pre Linux.
- [x] Rozšíriť slovník dispečera o `clean_cache`, `prune_cache` a `cache_dir`.
- [x] Uložiť `self.uv_exe` ako atribút inštancie pre opakované použitie v interných príkazoch.

### 2. Dopracovanie správania okien pre natívny Linux Wayland *(prenesené z v2.6.12_05_dev)*
- [ ] Rozhodnúť a implementovať spôsob záchrany `ProjectMiniBar` na Waylande (pridanie `QSystemTrayIcon` alebo `hide()`/`show()` reset v `bring_to_front()`).
- [ ] Zvážiť na Linuxe ponechanie systémového rámu pre hlavné okná (`MasterManager`) namiesto `FramelessWindowHint`, aby compositor chránil záhlavie pred lištou.
- [ ] Vyriešiť umiestňovanie `QuickSettingsWindow` pod Waylandom (vnorenie do layoutu alebo `Popup` režim bez závislosti na globálnom `move()`).

### 3. Audit a dopracovanie zostávajúcich modulov pre Linux/macOS *(prenesené z v2.6.12_04_dev)*
- [ ] Overiť `core/logic/sluzby/win_admin.py` a `windows/python_ver.py`, aby importy pri inicializácii `MasterManager` nevyvolali chybu na Linuxe/macOS.
- [ ] Overiť multi-OS správanie v `vs_code_json.py`, `ide_paths.py`, `copy_del.py` a `local_packages_sync.py`.
- [ ] Dopracovať multiplatformovú podporu v `PyInstaller Builder` (`BuilderWindow` – prípony binárok bez `.exe`, `.icns`/`.png` ikony) pred opätovným sprístupnením záložky `4`.
- [ ] Zovšeobecniť prekladovú hlášku pre chýbajúce `uv` v `windows/manager.py` (odstrániť zmienku výhradne o systéme Windows).

### 4. Správa balíčka ReportLab pre PDF Audit *(prenesené z v2.6.12_03_dev)*
- [ ] Overiť prítomnosť knižnice `reportlab` v koreňovom `requirements.txt` projektu VenvHub Pro a overiť korektné pribalenie fontov a modulov pri kompilácii cez PyInstaller.

### 5. Rozšírenie externých PDF QSS štýlopisov *(prenesené z v2.6.12_03_dev)*
- [ ] Doplniť chýbajúce šablóny `compact.qss`, `security.qss` a `dark.qss` do priečinka `themes/pdf_qss/`.
- [ ] Implementovať prepínač PDF šablóny v používateľskom rozhraní.

### 6. Lokalizačné slovníky (`translations/*.json`) *(prenesené z v2.6.12_03_dev)*
- [ ] Doplniť prekladové reťazce pre auditné kľúče `pkg_info_*`, `audit_pdf_*` a IDE kľúče `err_*` / `msg_*` do súborov `translations/sk_SK.json`, `translations/en_US.json` a `translations/ru_RU.json`.

---

## 🧪 Testovacie scenáre a overenie funkčnosti (QA)

### Scenár 1: Inicializácia `UvCommandDispatcher` na Linuxe a oprava práv cache
1. Na Linuxe v testovacom prostredí manuálne nastavte súborom v UV cache reštriktívne práva pomocou príkazu `chmod -R 0200 ~/.cache/uv/archive-v0/`.
2. V kóde inicializujte `UvCommandDispatcher(venv_path)`.
3. **Overenie:**
   - Metóda `_ensure_linux_cache_healthy()` zistí cestu cez `uv cache dir` a rekurzívne opraví práva na `stat.S_IRUSR | stat.S_IWUSR` (a `stat.S_IXUSR` pre zložky).
   - Následná inštalácia alebo overenie balíčkov nezlyhá na chybe `PermissionDenied`.

### Scenár 2: Vykonávanie nových príkazov správy cache
1. Vyvolajte príkazy pre cache: `dispatcher.get("clean_cache", package_name="requests")`, `dispatcher.get("prune_cache")` a `dispatcher.get("cache_dir")`.
2. **Overenie:**
   - Získané zoznamy tokenov presne zodpovedajú:
     - pre `clean_cache` -> `[<uv_exe>, "cache", "clean", "requests"]`
     - pre `prune_cache` -> `[<uv_exe>, "cache", "prune"]`
     - pre `cache_dir` -> `[<uv_exe>, "cache", "dir"]`

### Scenár 3: Zachovanie multiplatformovej kompatibility na Windows
1. Spustite aplikáciu na systéme Windows.
2. **Overenie:**
   - Podmienka `OSDetector.get_type() != OSType.LINUX` zabezpečí okamžité preskočenie `_ensure_linux_cache_healthy()` bez spúšťania subprocesov a bez zbytočného I/O zaťaženia.
   - Štandardné príkazy (`install`, `list`, `freeze`) pokračujú v generovaní príkazov s `uv pip --python <cesta_k_python.exe>`.

---

## 📁 Modifikované a novovytvorené súbory

- `core/logic/commands/uv_commands.py` *(Pridaná metóda `_ensure_linux_cache_healthy()`, integrácia `UVDetector` a `OSDetector`, zavedené príkazy `clean_cache`, `prune_cache`, `cache_dir` a zafixovaný inštrukčný atribút `self.uv_exe`).*
- `Changelog_2.6.13_00_dev.md` *(Tento dokument; nahrádza a premazáva `Changelog_2.6.12_05_dev.md`).*