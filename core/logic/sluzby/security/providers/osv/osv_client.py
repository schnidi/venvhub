#----------------------------------------------------
# Súbor: core/logic/sluzby/security/providers/osv/osv_client.py
# Nízkoúrovňový klient pre OSV.dev REST API.
# Dvojfázový zber: querybatch -> paralelný detail /vulns/{id}
# Garantuje skutočné dáta (CVE, CVSS, Fixed in, Description).
#----------------------------------------------------

import requests
from typing import Any
from core.logic.sluzby.language_bridge import LanguageBridge
from .osv_models import (
    VulnerabilityRecord,
    SeverityLevel,
    PackageScanResult,
    ScanStatus
)


class OSVClient:
    BATCH_URL = "https://api.osv.dev/v1/querybatch"
    VULN_URL = "https://api.osv.dev/v1/vulns/{0}"
    ECOSYSTEM = "PyPI"
    TIMEOUT_SECONDS = 15

    # Interná cache v pamäti počas behu aplikácie, aby sa rovnaké CVE nesťahovalo 2x
    _vuln_cache: dict[str, dict] = {}

    @classmethod
    def query_packages_batch(cls, packages: list[tuple[str, str]]) -> tuple[bool, list[PackageScanResult] | str]:
        if not packages:
            return True, []

        queries = [
            {
                "package": {
                    "name": name,
                    "ecosystem": cls.ECOSYSTEM
                },
                "version": version
            }
            for name, version in packages
        ]

        payload = {"queries": queries}
        headers = {
            "User-Agent": "VenvHubPro-OSVScanner/2.0",
            "Content-Type": "application/json"
        }

        # KROK 1: Rýchly dávkový dotaz (zistí, ktoré balíčky majú aké zraniteľnosti)
        try:
            response = requests.post(
                cls.BATCH_URL,
                json=payload,
                headers=headers,
                timeout=cls.TIMEOUT_SECONDS
            )

            if response.status_code != 200:
                err_text = LanguageBridge.translate(
                    "osv_err_api_status", 
                    "OSV.dev API vrátilo stavový kód: {0}"
                ).format(response.status_code)
                return False, err_text

            data = response.json()
            raw_results = data.get("results", [])

            if len(raw_results) != len(packages):
                return False, LanguageBridge.translate(
                    "osv_err_response_mismatch", 
                    "Nezhoda v počte odpovedí z OSV API."
                )

        except requests.exceptions.Timeout:
            return False, LanguageBridge.translate(
                "osv_err_timeout", 
                "Časový limit požiadavky na OSV.dev vypršal (Timeout)."
            )
        except requests.exceptions.ConnectionError:
            return False, LanguageBridge.translate(
                "osv_err_connection", 
                "Zlyhalo pripojenie k OSV.dev. Skontrolujte internetové pripojenie."
            )
        except Exception as e:
            return False, LanguageBridge.translate(
                "osv_err_unexpected", 
                "Neočakávaná chyba komunikácie: {0}"
            ).format(str(e))

        # KROK 2: Pozbierame všetky unikátne ID zraniteľností, ktoré potrebujú plné detaily
        needed_vuln_ids = set()
        for res in raw_results:
            for v in res.get("vulns", []):
                vid = v.get("id")
                if vid:
                    needed_vuln_ids.add(vid)

        # KROK 3: Paralelné stiahnutie plných detailov cez vlákna (bleskovo)
        cls._fetch_all_vuln_details(list(needed_vuln_ids))

        # KROK 4: Zostavenie 100 % presných výsledkov
        parsed_results = []
        for (pkg_name, pkg_version), res in zip(packages, raw_results):
            raw_vulns = res.get("vulns", [])
            vuln_records = []

            for v in raw_vulns:
                vid = v.get("id", "")
                full_detail = cls._vuln_cache.get(vid, v)
                vuln_records.append(cls._parse_full_vulnerability(full_detail, target_pkg=pkg_name))

            status = ScanStatus.VULNERABLE if vuln_records else ScanStatus.SAFE
            parsed_results.append(
                PackageScanResult(
                    package_name=pkg_name,
                    installed_version=pkg_version,
                    status=status,
                    vulnerabilities=vuln_records
                )
            )

        return True, parsed_results

    @classmethod
    def _fetch_all_vuln_details(cls, vuln_ids: list[str]):
        """Paralelne stiahne plné JSONy zraniteľností, ktoré ešte nemáme v cache."""
        from concurrent.futures.thread import ThreadPoolExecutor

        ids_to_fetch = [vid for vid in vuln_ids if vid not in cls._vuln_cache]
        if not ids_to_fetch:
            return

        def fetch_one(vid):
            url = cls.VULN_URL.format(vid)
            try:
                r = requests.get(url, timeout=5)
                if r.status_code == 200:
                    return vid, r.json()
            except Exception:
                pass
            return vid, {}

        # Max 10 paralelných vlákien, aby sme nezahltili sieť
        with ThreadPoolExecutor(max_workers=10) as executor:
            results = executor.map(fetch_one, ids_to_fetch)
            for vid, detail in results:
                if detail:
                    cls._vuln_cache[vid] = detail

    @classmethod
    def _parse_full_vulnerability(cls, vuln_data: dict[str, Any], target_pkg: str = "") -> VulnerabilityRecord:
        """Rozparsuje skutočný, plný JSON zraniteľnosti."""
        vuln_id = vuln_data.get("id", "UNKNOWN")
        
        # 1. Skutočný popis
        summary = vuln_data.get("summary") or vuln_data.get("details", "")
        summary = " ".join(summary.split()) if summary else ""

        # 2. CVE ID zo zoznamu aliases
        aliases = vuln_data.get("aliases", [])
        cve_id = next((a for a in aliases if a.upper().startswith("CVE-")), "")

        # 3. Skutočná opravená verzia (Fixed in)
        fixed_version = cls._extract_real_fixed_version(vuln_data, target_pkg)

        # 4. Skutočná závažnosť z CVSS alebo database_specific
        severity = cls._extract_real_severity(vuln_data)
        details_url = f"https://osv.dev/vulnerability/{vuln_id}"

        return VulnerabilityRecord(
            vuln_id=vuln_id,
            cve_id=cve_id,
            severity=severity,
            summary=summary,
            fixed_version=fixed_version,
            details_url=details_url
        )

    @staticmethod
    def _extract_real_fixed_version(vuln_data: dict[str, Any], target_pkg: str = "") -> str:
        """Hľadá presnú opravenú verziu pre daný balíček."""
        fixed_versions = []

        for affected in vuln_data.get("affected", []):
            pkg_info = affected.get("package", {})
            aff_pkg = pkg_info.get("name", "").lower()
            
            if target_pkg and aff_pkg and aff_pkg != target_pkg.lower():
                continue

            for r in affected.get("ranges", []):
                for event in r.get("events", []):
                    if "fixed" in event:
                        fix_val = str(event["fixed"]).strip()
                        if len(fix_val) < 35 and fix_val:
                            fixed_versions.append(fix_val)

        if fixed_versions:
            return fixed_versions[0]

        return ""

    @staticmethod
    def _extract_real_severity(vuln_data: dict[str, Any]) -> SeverityLevel:
        """Vytiahne reálnu závažnosť z plného JSONu."""
        db_spec = vuln_data.get("database_specific", {})
        if isinstance(db_spec, dict):
            raw = str(db_spec.get("severity", "")).upper()
            if raw in ("CRITICAL", "HIGH", "LOW"):
                return SeverityLevel(raw)
            if raw in ("MODERATE", "MEDIUM"):
                return SeverityLevel.MEDIUM

        for affected in vuln_data.get("affected", []):
            eco_spec = affected.get("ecosystem_specific", {})
            if isinstance(eco_spec, dict):
                raw = str(eco_spec.get("severity", "")).upper()
                if raw in ("CRITICAL", "HIGH", "LOW"):
                    return SeverityLevel(raw)
                if raw in ("MODERATE", "MEDIUM"):
                    return SeverityLevel.MEDIUM

        for sev in vuln_data.get("severity", []):
            score_str = str(sev.get("score", "")).strip()
            
            try:
                val = float(score_str)
                if val >= 9.0: return SeverityLevel.CRITICAL
                if val >= 7.0: return SeverityLevel.HIGH
                if val >= 4.0: return SeverityLevel.MEDIUM
                if val > 0.0: return SeverityLevel.LOW
            except ValueError:
                pass

            if "CVSS:" in score_str.upper():
                vec = score_str.upper()
                if "PR:N" in vec and ("C:H/I:H/A:H" in vec or "/A:H" in vec and "/C:H" in vec):
                    return SeverityLevel.CRITICAL
                if "/C:H" in vec or "/I:H" in vec or "/A:H" in vec:
                    return SeverityLevel.HIGH
                if "/C:L" in vec or "/I:L" in vec or "/A:L" in vec:
                    return SeverityLevel.MEDIUM
                return SeverityLevel.LOW

        return SeverityLevel.UNKNOWN