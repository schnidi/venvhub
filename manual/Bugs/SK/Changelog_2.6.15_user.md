# VenvHub Pro - Poznámky k vydaniu (Changelog)

**Verzia:** v2.6.15  
*Táto verzia prináša úplne prepracovaný dozorný systém (Watchdog) pre automatické zaznamenávanie chýb a pádov do trvalých reportov a rieši kritické opravy stability a pádov v Správcovi balíčkov.*

---

## 🚀 Nové funkcie a vylepšenia

### 1. Nový systém diagnostiky pádov (`Watchdog` & Crash Reporter)
- **Izolovaný dozor nad aplikáciou:** Dozorca beží v samostatnom procese oddelene od grafického rozhrania. Spoľahlivo zachytí a zaprotokoluje akékoľvek zlyhanie – vrátane chýb hneď pri štarte aplikácie, výnimiek v grafickom rozhraní či tvrdých pádov natívnych systémových knižníc.
- **Trvalé JSON protokoly (`errors/`):** Pri každom páde systém automaticky vygeneruje podrobný štruktúrovaný protokol `crash_*.json` s technickým kontextom (lokálne premenné, stav vlákien) aj čitateľný súhrn v dennom logu. Protokoly staršie ako 30 dní sa automaticky premazávajú.
- **Systémové crash dialógy:** Ak dôjde ku kritickému pádu, zobrazí sa natívne okno operačného systému (Windows, Linux, macOS) s informáciou o chybe a možnosťou okamžite otvoriť priečinok so záznamom.

---

## 🛠️ Opravy chýb a stabilita

### Správca balíčkov (`Pip Manager`)
- **Ochrana pred predčasným zatvorením okna:** Počas prebiehajúcej inštalácie, odinštalovania, hromadnej aktualizácie alebo exportu balíčkov je zatvorenie okna (krížik, kláves `Esc`, `Alt+F4`) dočasne uzamknuté. Tým sa zabránilo predčasnému zrušeniu objektov a pádom rozhrania.
- **Odstránenie zamŕzania pri ukončovaní vlákien:** Nahradené blokujúce volania `wait()` neblokujúcim plánovaním. Aplikácia po dokončení úloh nezamŕza a uvoľnenie zdrojov prebieha hladko na pozadí.

### Diagnostika a zaznamenávanie chýb
- **Odstránenie maskovania chýb starými logmi:** Odstránená chyba, kedy staršie systémové záznamy prepisovali alebo skresľovali informácie o novom páde. Každý beh má teraz pridelené vlastné izolované ID.
- **Koniec falošným hláseniam o pôvode pádu:** Diagnostika natívnych pádov už neoznačuje náhodné spiace vlákna na pozadí, ale presne identifikuje vlákno, v ktorom chyba skutočne nastala.
- **Zachytenie tichých pádov v GUI:** Ošetrené situácie, kedy grafické rozhranie po vnútornej chybe skončilo s nulovým kódom – dozorca takúto udalosť správne vyhodnotí a zaznamená.

---

## 📁 Dotknuté súbory (Prehľad zmien)

- `core/errors/crash_states.py`
- `core/errors/crash_logger.py`
- `core/errors/watchdog.py`
- `main.py`
- `app_main.py`
- `windows/pip_manager_window.py`