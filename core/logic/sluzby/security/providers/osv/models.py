from dataclasses import dataclass, field
from .enums import ScanStatus, SeverityLevel


@dataclass
class VulnerabilityRecord:
    """Represents a single vulnerability entry (CVE/GHSA/PYSEC)."""
    vuln_id: str
    cve_id: str = ""
    severity: SeverityLevel = SeverityLevel.UNKNOWN
    summary: str = ""
    fixed_version: str = ""
    details_url: str = ""

    def to_dict(self) -> dict:
        return {
            "vuln_id": self.vuln_id,
            "cve_id": self.cve_id,
            "severity": self.severity.value,
            "summary": self.summary,
            "fixed_version": self.fixed_version,
            "details_url": self.details_url,
        }


@dataclass
class PackageScanResult:
    """Audit result for a single Python package."""
    package_name: str
    installed_version: str
    status: ScanStatus = ScanStatus.SAFE
    vulnerabilities: list[VulnerabilityRecord] = field(default_factory=list)

    @property
    def max_severity(self) -> SeverityLevel:
        """Return the highest severity level found for this package."""
        if not self.vulnerabilities:
            return SeverityLevel.UNKNOWN

        order = (
            SeverityLevel.CRITICAL,
            SeverityLevel.HIGH,
            SeverityLevel.MEDIUM,
            SeverityLevel.LOW,
            SeverityLevel.UNKNOWN,
        )
        present = {v.severity for v in self.vulnerabilities}
        for level in order:
            if level in present:
                return level
        return SeverityLevel.UNKNOWN

    def to_dict(self) -> dict:
        return {
            "package_name": self.package_name,
            "installed_version": self.installed_version,
            "status": self.status.value,
            "max_severity": self.max_severity.value,
            "vulnerabilities": [v.to_dict() for v in self.vulnerabilities],
        }


@dataclass
class ScanReport:
    """Complete vulnerability scan report."""
    status: ScanStatus = ScanStatus.SAFE
    total_scanned: int = 0
    vulnerable_count: int = 0
    results: list[PackageScanResult] = field(default_factory=list)
    error_message: str = ""

    def to_dict(self) -> dict:
        return {
            "status": self.status.value,
            "total_scanned": self.total_scanned,
            "vulnerable_count": self.vulnerable_count,
            "has_vulnerabilities": self.vulnerable_count > 0,
            "error_message": self.error_message,
            "packages": [p.to_dict() for p in self.results],
        }