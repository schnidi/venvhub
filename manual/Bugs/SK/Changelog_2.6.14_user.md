# VenvHub Pro - Poznámky k vydaniu (Changelog)

**Verzia:** v2.6.14  
*Táto verzia je zameraná na opravy chýb a stabilitu: odstraňuje neznáme kódy a nesprávne odkazy v bezpečnostnom audite a PDF reportoch, opravuje detekciu a zobrazenie verzií Pythonu (vrátane 3.15+), rieši nestabilnú šírku plávajúcej mini-lišty, odstraňuje pády pri zatváraní okien a zabezpečuje plnú funkčnosť ciest s diakritikou na systéme Windows.*

---

## 🚀 Nové funkcie a vylepšenia

*(V tejto verzii nie sú žiadne nové funkcie – aktualizácia je výhradne zameraná na opravy chýb a stabilitu aplikácie).*

---

## 🛠️ Opravy chýb a stabilita

### Opravy bezpečnostného auditu balíčkov
- **Zobrazenie skutočných kódov zraniteľností:** V okne bezpečnostného auditu sa namiesto neznámych kódov (`UNKNOWN`) zobrazujú presné identifikátory bezpečnostných chýb (napr. `GHSA-...` a `CVE-...`) spolu s priamymi funkčnými odkazmi na podrobné bezpečnostné hlásenia.

### Opravy generovania PDF auditov
- **Presné identifikátory a odkazy v dokumente:** Sekcia bezpečnostného auditu v exportovanom PDF súbore teraz prehľadne vypisuje oficiálne identifikačné čísla chýb a webové odkazy na detaily zraniteľností priamo pod popisom balíčka.
- **Poriadok v systémových informáciách:** V sekcii o prostredí Pythonu sú presne rozpoznané všetky podrobnosti o interpretri aj správcovi balíčkov bez chybových alebo neznámych hodnôt (`UNKNOWN`).

### Opravy plávajúcej mini-lišty (ProjectMiniBar)
- **Žiadne preblikávanie ani zmena veľkosti:** Mini-lišta si zachováva stabilnú, pevnú šírku bez ohľadu na to, či prepínaš projekty s veľmi krátkym alebo dlhým názvom, alebo či prepínaš medzi jednoduchým a hromadným spúšťaním.
- **Kompletný názov v bublinovej nápovede:** Ak je názov projektu alebo virtuálneho prostredia príliš dlhý a na lište sa skráti, po nabehnutí myšou sa v bubline vždy zobrazí celý, neorezaný text `projekt (venv)`.

### Opravy stability a behu systému Windows
- **Odstránenie pádov pri zatváraní okien:** Opravená vážna chyba, ktorá pri zatvorení pomocných okien alebo pri ukončení aplikácie mohla na systéme Windows spôsobiť náhly pád programu.
- **Plná podpora diakritiky v cestách:** Opravená chyba príkazového riadka (`The system cannot find the path specified`), ktorá bránila spusteniu terminálu alebo aktivácii virtuálneho prostredia, ak mal projekt v názve alebo v ceste slovenské dĺžne a mäkčene (napr. `kópia`, `test-prostredie`). Skripty teraz používajú kódovanie UTF-8.

---

## 📁 Dotknuté súbory (Prehľad zmien)

- `core/logic/button/manager/actions.py`
- `core/logic/project_manager.py`
- `core/logic/sluzby/audit/pdf_audit.py`
- `core/logic/sluzby/packages/packages_info.py`
- `core/logic/sluzby/packages/req_toml.py`
- `core/logic/sluzby/security/security_registry.py`
- `core/logic/sluzby/security/security_worker.py`
- `core/logic/sluzby/system/python_detector.py`
- `core/logic/sluzby/windows_location.py`
- `windows/package_security_audit.py`
- `windows/widget.py`
- `tests/test_osv_pip.py`
- `tests/test_security_worker.py`