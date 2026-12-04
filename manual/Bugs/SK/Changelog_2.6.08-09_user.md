# VenvHub Pro - Poznámky k vydaniu (Changelog)

**Verzia:** v2.6.08-09  
*Táto verzia prináša nový modulárny bezpečnostný audit balíčkov (Online cez OSV.dev aj Offline cez osv-scanner) s rýchlou opravou zraniteľností jedným kliknutím, Proxmox-štýl snapshoty virtuálnych prostredí s bezpečnou obnovou (Rollback), priamu obnovu venvu zo súboru pyproject.toml v Správcovi a vylepšený prenosný export do štandardu PEP 621.*

---

## 🚀 Nové funkcie a vylepšenia

### 1. Bezpečnostný audit balíčkov (`Security Audit`)
- **Indikátor bezpečnosti v Správcovi balíčkov:** V tabuľke balíčkov pribudol stĺpec *Bezpečnosť* s farebným stavovým štvorčekom (sivá – kontrola, zelená – bezpečný, oranžová – nízke/stredné riziko, červená – vysoké/kritické riziko) a podrobným tooltipom.
- **Nové stromové okno auditu:** Cez kontextové menu venvu v Správcovi (`🛡️ Bezpečnostný audit`) sa otvorí prehľadný strom rozdelený na balíčky a ich konkrétne CVE zraniteľnosti, s filtrami (*Všetky*, *Zraniteľné*, *Bezpečné*), vyhľadávaním a detailným popisom chyby.
- **Rýchla oprava zraniteľností (Quick-Fix):** V detaile zraniteľného balíčka si môžeš vybrať cieľovú opravnú verziu (vrátane automaticky odporúčanej najvyššej bezpečnej verzie) a nainštalovať ju cez okno so živým logom, po ktorom sa automaticky spustí opätovný audit.

### 2. Online / Offline audit a Nastavenia bezpečnosti
- **Podpora OSV.dev a lokálneho skenera:** Okrem bezplatného online auditu cez Google OSV.dev aplikácia podporuje aj lokálny offline audit cez `osv-scanner` a stiahnutú databázu `all.zip`. Ak offline súbory chýbajú, systém sa bezpečne prepne na online kontrolu.
- **Nová sekcia v Nastaveniach:** V záložke *Nastavenia* pribudol panel *Bezpečnostný audit* na výber poskytovateľa auditu a zadanie ciest k offline nástroju, so šifrovaným ukladaním kľúčov a podporou prenosného USB režimu.

### 3. Snapshoty kontajnerov (Rollback) a obnova z `pyproject.toml`
- **Okno správy snapshotov:** Cez kontextové menu venvu (`📷 Správa snapshotov (Rollback)`) môžeš vytvárať body obnovy v TOML formáte, prezerať si rozdiely oproti aktuálnemu stavu (chýbajúce, zmena verzie, navyše na disku, Linker moduly, APT stav) a vrátiť prostredie späť jedným kliknutím.
- **Bezpečná obnova so záchranným návratom:** Pred úpravou prostredia sa najprv skontrolujú všetky lokálne cesty (Pre-flight check) a uloží sa dočasná záloha. Ak inštalácia počas obnovy zlyhá, venv sa automaticky vráti do pôvodného stavu.
- **Obnova priamo z `pyproject.toml` v Správcovi:** Kontextové menu venvu obsahuje novú položku `📥 Obnoviť / Inštalovať z pyproject.toml...`, ktorá zosúladí zvolený venv podľa vybraného TOML súboru so živým výpisom priamo v logu Správcu.

### 4. Vylepšený export `pyproject.toml` a Strom závislostí (`Venv Tree`)
- **Štandardizovaný Full-Lock export (PEP 621 + kapsula):** Exportér ukladá zamknuté verzie projektových balíčkov, oddeľuje lokálne Linker moduly do sekcie `[tool.venvhub.linker]`, používa prenosné relatívne cesty pre `pip -e`, automaticky čistí názov projektu, dopĺňa presnú verziu Pythonu z venvu a zapisuje `readme` iba vtedy, ak v projekte reálne existuje.
- **Prehľadnejšie `[extras]` v strome:** Viazané rozšírenia (napr. `requests[socks]` a vetva `➕ pysocks [extra: socks pre requests]`) sa zobrazujú prehľadne s presným označením rodiča.

---

## 🛠️ Opravy chýb a stabilita

### Opravy v snapshot engine a obnove kontajnerov
- **Oprava blokovania odinštalácie pri obnove snapshotu:** Odinštalovanie nadbytočných balíčkov počas rollbacku už nie je blokované ochranou `requirements.txt`, zatiaľ čo bežné manuálne mazanie z GUI zostáva naďalej chránené.
- **Oprava kontroly systémových balíčkov:** Diff aj obnova teraz sledujú zmeny verzií aj pri systémových nástrojoch (napr. `pip`, `packaging`), bez pokusu o ich odinštalovanie.
- **Oprava prepisovania snapshotov a Linker stavu:** Snapshoty s rovnakým názvom sa automaticky číslujú (`-1`, `-2`...), aby sa staršie body obnovy neprepísali; obnova Linkera čistí verzie a predchádza poškodeniu stavového JSONu.
- **Oprava zamŕzania a duplicitného logovania:** Výpočet rozdielov (Diff) beží na pozadí mimo GUI vlákna a správy v logu sa už nevypisujú dvakrát.

### Opravy v bezpečnostnom audite, konfigurácii a GUI
- **Oprava premazávania nastavení bezpečnosti:** Ukladanie hlavnej konfigurácie pri vypnutí aplikácie už neprepíše sekciu `"security"` v `venv_hub_pro_config.json`.
- **Oprava offline auditu a Windows konzoly:** Pridaná podpora novšieho `osv-scalibr` enginu (oprava chyby kódu 127), odstránené preblikávanie čierneho CMD okna a doplnený automatický fallback na internet.
- **Oprava exportu do TOML a `pip -e` ciest:** Export zahŕňa všetky vlastnené balíčky projektu (nielen manuálne), nezlyháva pri chýbajúcom `README.md` ani na špeciálnych znakoch v názve projektu a ukladá relatívne cesty pre editovateľné balíčky.
- **Oprava vzhľadu a živých prekladov:** Zjednotené orámovanie bezrámových okien v QSS témach, opravené orezávanie tlačidiel filtrov a okamžitý preklad dynamických prvkov pri zmene jazyka za behu.

---

## 📁 Dotknuté súbory (Prehľad zmien)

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