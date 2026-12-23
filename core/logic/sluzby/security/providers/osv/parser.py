import re
from typing import Any
from .enums import ScanStatus, SeverityLevel
from .models import PackageScanResult, ScanReport, VulnerabilityRecord


_PEP503_RE = re.compile(r"[-_.]+")


def normalize_package_name(name: str) -> str:
    """Normalize Python package name according to PEP 503 (e.g. 'Foo_Bar' -> 'foo-bar')."""
    return _PEP503_RE.sub("-", name.strip()).lower()


def extract_fixed_version(vuln_data: dict[str, Any], target_pkg: str = "") -> str:
    """Extract the fixed version for the target package from an OSV record."""
    norm_target = normalize_package_name(target_pkg) if target_pkg else ""

    for affected in vuln_data.get("affected") or []:
        pkg_info = affected.get("package") or {}
        aff_pkg = normalize_package_name(str(pkg_info.get("name", "")))

        if norm_target and aff_pkg and aff_pkg != norm_target:
            continue

        for pkg_range in affected.get("ranges") or []:
            for event in pkg_range.get("events") or []:
                if "fixed" in event:
                    fix_val = str(event["fixed"]).strip()
                    if fix_val and len(fix_val) < 35:
                        return fix_val

    return ""


def _parse_severity_label(raw: Any) -> SeverityLevel | None:
    label = str(raw).strip().upper()
    if label in ("CRITICAL", "HIGH", "LOW"):
        return SeverityLevel(label)
    if label in ("MODERATE", "MEDIUM"):
        return SeverityLevel.MEDIUM
    return None


def extract_severity(vuln_data: dict[str, Any]) -> SeverityLevel:
    """Extract severity level from database_specific, ecosystem_specific, or CVSS score/vector."""
    db_spec = vuln_data.get("database_specific")
    if isinstance(db_spec, dict):
        parsed = _parse_severity_label(db_spec.get("severity", ""))
        if parsed:
            return parsed

    for affected in vuln_data.get("affected") or []:
        eco_spec = affected.get("ecosystem_specific")
        if isinstance(eco_spec, dict):
            parsed = _parse_severity_label(eco_spec.get("severity", ""))
            if parsed:
                return parsed

    for sev in vuln_data.get("severity") or []:
        score_str = str(sev.get("score", "")).strip()
        if not score_str:
            continue

        try:
            val = float(score_str)
            if val >= 9.0:
                return SeverityLevel.CRITICAL
            if val >= 7.0:
                return SeverityLevel.HIGH
            if val >= 4.0:
                return SeverityLevel.MEDIUM
            if val > 0.0:
                return SeverityLevel.LOW
        except ValueError:
            pass

        vec = score_str.upper()
        if "CVSS:" in vec:
            if "PR:N" in vec and ("C:H/I:H/A:H" in vec or ("/A:H" in vec and "/C:H" in vec)):
                return SeverityLevel.CRITICAL
            if "/C:H" in vec or "/I:H" in vec or "/A:H" in vec or "/VC:H" in vec or "/VI:H" in vec or "/VA:H" in vec:
                return SeverityLevel.HIGH
            if "/C:L" in vec or "/I:L" in vec or "/A:L" in vec or "/VC:L" in vec or "/VI:L" in vec or "/VA:L" in vec:
                return SeverityLevel.MEDIUM
            return SeverityLevel.LOW

    return SeverityLevel.UNKNOWN


def parse_vulnerability(vuln_data: dict[str, Any], target_pkg: str = "") -> VulnerabilityRecord:
    """Parse a single full OSV vulnerability JSON object into VulnerabilityRecord."""
    vuln_id = str(vuln_data.get("id", "UNKNOWN"))

    raw_summary = vuln_data.get("summary") or vuln_data.get("details") or ""
    summary = " ".join(str(raw_summary).split())

    aliases = vuln_data.get("aliases") or []
    cve_id = next((str(a) for a in aliases if str(a).upper().startswith("CVE-")), "")

    return VulnerabilityRecord(
        vuln_id=vuln_id,
        cve_id=cve_id,
        severity=extract_severity(vuln_data),
        summary=summary,
        fixed_version=extract_fixed_version(vuln_data, target_pkg=target_pkg),
        details_url=f"https://osv.dev/vulnerability/{vuln_id}",
    )


def parse_osv_scanner_json(
    json_data: dict[str, Any],
    requested_packages: list[tuple[str, str]],
) -> list[PackageScanResult]:
    """Parse the JSON output tree returned by the osv-scanner CLI binary."""
    results_map: dict[str, list[VulnerabilityRecord]] = {
        normalize_package_name(name): [] for name, _ in requested_packages
    }

    for res_block in json_data.get("results") or []:
        for pkg_block in res_block.get("packages") or []:
            pkg_info = pkg_block.get("package") or {}
            pkg_name = str(pkg_info.get("name", ""))
            norm_name = normalize_package_name(pkg_name)

            if norm_name not in results_map:
                continue

            for raw_vuln in pkg_block.get("vulnerabilities") or []:
                results_map[norm_name].append(parse_vulnerability(raw_vuln, target_pkg=pkg_name))

    final_results: list[PackageScanResult] = []
    for pkg_name, pkg_version in requested_packages:
        vulns = results_map.get(normalize_package_name(pkg_name), [])
        status = ScanStatus.VULNERABLE if vulns else ScanStatus.SAFE
        final_results.append(
            PackageScanResult(
                package_name=pkg_name,
                installed_version=pkg_version,
                status=status,
                vulnerabilities=vulns,
            )
        )

    return final_results


def build_safe_results(packages: list[tuple[str, str]]) -> list[PackageScanResult]:
    """Build SAFE results for all requested packages (e.g. empty osv-scanner output)."""
    return [
        PackageScanResult(
            package_name=name,
            installed_version=ver,
            status=ScanStatus.SAFE,
            vulnerabilities=[],
        )
        for name, ver in packages
    ]


def build_scan_report(results: list[PackageScanResult]) -> ScanReport:
    """Aggregate a list of PackageScanResult items into a ScanReport."""
    if not results:
        return ScanReport(status=ScanStatus.NO_PACKAGES, total_scanned=0, vulnerable_count=0)

    vulnerable_count = sum(1 for r in results if r.status == ScanStatus.VULNERABLE)
    status = ScanStatus.VULNERABLE if vulnerable_count > 0 else ScanStatus.SAFE

    return ScanReport(
        status=status,
        total_scanned=len(results),
        vulnerable_count=vulnerable_count,
        results=results,
    )