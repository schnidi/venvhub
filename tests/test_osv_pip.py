import sys
from pathlib import Path

# Pridá root projektu do sys.path, aby fungovalo spustenie z ľubovoľného priečinka
ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from core.logic.sluzby.security.providers.osv import ScanStatus, scan_packages


def test_osv_pip_versions():
    test_packages = [
        ("pip", "26.0"),
        ("pip", "26.3"),
    ]

    report = scan_packages(
        packages=test_packages,
        offline=False,
        raise_on_error=False,
    )

    print("\n" + "=" * 70)
    print(f"CELKOVÝ STAV: {report.status.value} | Skenovaných: {report.total_scanned} | Zraniteľných: {report.vulnerable_count}")
    if report.error_message:
        print(f"CHYBA: {report.error_message}")
    print("=" * 70)

    by_version = {}

    for pkg in report.results:
        by_version[pkg.installed_version] = pkg
        print(f"\nBalíček: {pkg.package_name}=={pkg.installed_version}")
        print(f"  Stav:               {pkg.status.value}")
        print(f"  Max závažnosť:      {pkg.max_severity.value}")
        print(f"  Počet zraniteľností:{len(pkg.vulnerabilities)}")

        if not pkg.vulnerabilities:
            print("  -> Balíček je čistý (bez známych zraniteľností).")
            continue

        for idx, vuln in enumerate(pkg.vulnerabilities, start=1):
            print(f"\n  [{idx}] Názov / ID:     {vuln.vuln_id}")
            print(f"      CVE:            {vuln.cve_id or '-'}")
            print(f"      Závažnosť:      {vuln.severity.value}")
            print(f"      Opravené v:     {vuln.fixed_version or '(neuvedené)'}")
            print(f"      Popis:          {vuln.summary or '(bez popisu)'}")
            print(f"      URL:            {vuln.details_url}")

    print("\n" + "-" * 70)
    print("ZHRNUTIE:")
    for ver, pkg in by_version.items():
        if pkg.status == ScanStatus.SAFE:
            print(f"  OK / OPRAVENÝ: pip=={ver}")
        else:
            fixes = sorted({v.fixed_version for v in pkg.vulnerabilities if v.fixed_version})
            fix_txt = ", ".join(fixes) if fixes else "neuvedené"
            print(f"  ZRANITEĽNÝ:    pip=={ver} (oprava vo verzii: {fix_txt})")
    print("-" * 70)

    # Kontroly funkčnosti OSV modulu
    assert report.status != ScanStatus.ERROR, f"OSV zlyhal: {report.error_message}"
    assert "26.0" in by_version and "26.3" in by_version

    pkg_26_0 = by_version["26.0"]
    pkg_26_3 = by_version["26.3"]

    assert pkg_26_0.status == ScanStatus.VULNERABLE, "pip==26.0 mal byť označený ako VULNERABLE"
    assert len(pkg_26_0.vulnerabilities) > 0, "pip==26.0 musí obsahovať aspoň jednu zraniteľnosť"
    assert all(v.vuln_id and v.vuln_id != "UNKNOWN" for v in pkg_26_0.vulnerabilities), (
        "Niektorá zraniteľnosť má ID = UNKNOWN"
    )
    assert pkg_26_3.status == ScanStatus.SAFE, f"pip==26.3 mal byť SAFE, ale má: {pkg_26_3.status.value}"


if __name__ == "__main__":
    test_osv_pip_versions()