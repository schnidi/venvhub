# VenvHub Pro - Poznámky k vydaniu (Changelog)

**Verzia:** v2.6.16  
*Táto verzia prináša pokročilú konfiguráciu prostredia pre moderný nástroj `uv`, zavedenie offline režimu inštalácií balíčkov, plynulé posúvanie záložky Nastavenia pre menšie obrazovky a rozsiahle spevnenie vnútornej stability aplikačného jadra.*

---

## 🚀 Nové funkcie a vylepšenia

### 1. Nová konfigurácia prostredia `uv` v Nastaveniach
- **Inteligentné dynamické menu:** Priamo v záložke *Nastavenia* pribudla nová sekcia pre konfiguráciu nástroja `uv`. Panel sa zobrazuje iba vtedy, keď máte ako správcu balíčkov zvolený nástroj `uv`. Ak používate štandardný `pip`, nastavenia zostávajú skryté a zbytočne nezaberajú miesto.
- **Vlastný priečinok vyrovnávacej pamäte (Cache):** Používatelia môžu jednoducho zmeniť umiestnenie priečinka cache pre `uv`. To umožňuje presunúť objemné dáta na iný disk alebo využívať jednotnú cache naprieč viacerými projektmi.
- **Prísny offline režim (Iba z lokálnej cache):** Pribudla možnosť jedným kliknutím aktivovať offline režim. Nástroj `uv` v tomto stave inštaluje balíčky výhradne z lokálne uloženej cache bez akéhokoľvek sieťového dopytovania. To zaručuje bleskovú prácu bez internetového pripojenia a chráni pred nechceným sťahovaním dát.
- **Podpora vlastnej a prenosnej binárky `uv`:** Ak máte nástroj `uv` stiahnutý ako samostatný spustiteľný súbor (napr. na USB kľúči) a nemáte ho nainštalovaný v systéme, stačí v nastaveniach zvoliť cestu k tomuto súboru. Aplikácia ho začne okamžite používať.
- **Bezpečný reset do východzieho stavu:** Vstavané tlačidlo obnovenia kedykoľvek vráti všetky nastavenia `uv` do overených predvolených hodnôt systému.

### 2. Pohodlné posúvanie záložky Nastavenia (Scroll Area)
- **Podpora menších obrazoviek a notebookov:** Celý obsah záložky *Nastavenia* bol vybavený plynulým vertikálnym posuvníkom. Okno aplikácie sa už nerozťahuje mimo plochu obrazovky a všetky voľby sú komfortne dostupné aj pri nižšom rozlíšení displeja.

---

## 🛠️ Opravy chýb a stabilita

### Vzhľad a ovládanie formulárov
- **Odstránenie deformácie tlačidiel a riadkov:** Opravené grafické stláčanie ovládacích prvkov a orezávanie tlačidiel pre výber cesty (`...`) na rôznych verziách grafických knižníc (PySide6 / PyQt6).
- **Zamedzenie poskakovania rozhrania:** Stavové a potvrdzovacie správy boli presmerované do štandardných dialógových okien, vďaka čomu už konfigurácia pri prepínaní možností vizuálne neposkakuje a drží stabilnú výšku.

### Vnútorná stabilita a bezpečnosť jadra
- **Úplná izolácia systémových služieb:** Prepracovaný systém komunikácie medzi oknami a jadrom aplikácie. Všetky hlavné služby (správa balíčkov, detekcia prostredí, synchronizácia súborov a prenosnosť) sú po novom bezpečne inicializované ešte pred štartom úloh na pozadí. Tým sa úplne predišlo náhodným zlyhaniam pri súbežnom behu procesov.
- **Bezpečné dialógy pri spúšťaní virtuálnych prostredí:** Varovné hlásenie pri pokuse o opätovné spustenie virtuálneho prostredia bolo napojené na centrálny komunikačný mostík, čo garantuje stabilné zobrazenie dialógu na všetkých operačných systémoch (Windows, Linux).

---

## 📁 Dotknuté súbory (Prehľad zmien)

### 🆕 Nové súbory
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

### ✏️ Upravené existujúce súbory
- `core/core_states.py`
- `core/core_bridge.py`
- `core/logic/button/manager/row_actions.py`
- `app_main.py`
- `windows/manager.py`