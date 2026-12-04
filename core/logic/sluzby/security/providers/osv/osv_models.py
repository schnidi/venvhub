#----------------------------------------------------
# Súbor: core/logic/sluzby/security/osv/osv_models.py
# Dátové štruktúry a stavové modely pre OSV.dev sken
# 0 závislostí na Qt a sieti.
#----------------------------------------------------

from dataclasses import dataclass, field
from enum import Enum


class SeverityLevel(str, Enum):
    """Úroveň závažnosti zraniteľnosti."""
    CRITICAL = "CRITICAL"
    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"
    UNKNOWN = "UNKNOWN"


class ScanStatus(str, Enum):
    """Celkový stav výsledku skenu balíčka alebo celej relácie."""
    SAFE = "SAFE"
    VULNERABLE = "VULNERABLE"
    ERROR = "ERROR"
    NO_PACKAGES = "NO_PACKAGES"


@dataclass
class VulnerabilityRecord:
    """Reprezentácia jednej konkrétnej zraniteľnosti (CVE/GHSA)."""
    vuln_id: str                      # napr. GHSA-xxxx alebo OSV-xxxx
    cve_id: str = ""                  # odvodené CVE ID ak existuje (napr. CVE-2023-xxxx)
    severity: SeverityLevel = SeverityLevel.UNKNOWN
    summary: str = ""                 # Krátky popis zraniteľnosti
    fixed_version: str = ""           # Opravená verzia (napr. "2.31.0") alebo "Neznáma"
    details_url: str = ""             # Odkaz na detail zraniteľnosti na osv.dev

    def to_dict(self) -> dict:
        return {
            "vuln_id": self.vuln_id,
            "cve_id": self.cve_id,
            "severity": self.severity.value,
            "summary": self.summary,
            "fixed_version": self.fixed_version,
            "details_url": self.details_url
        }


@dataclass
class PackageScanResult:
    """Výsledok auditu jedného balíčka."""
    package_name: str
    installed_version: str
    status: ScanStatus = ScanStatus.SAFE
    vulnerabilities: list[VulnerabilityRecord] = field(default_factory=list)

    @property
    def max_severity(self) -> SeverityLevel:
        """Vráti najvyššiu nájdenú úroveň závažnosti pre balíček."""
        if not self.vulnerabilities:
            return SeverityLevel.UNKNOWN

        order = [
            SeverityLevel.CRITICAL,
            SeverityLevel.HIGH,
            SeverityLevel.MEDIUM,
            SeverityLevel.LOW,
            SeverityLevel.UNKNOWN
        ]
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
            "vulnerabilities": [v.to_dict() for v in self.vulnerabilities]
        }


@dataclass
class ScanReport:
    """Kompletný report odovzdávaný priamo do UI okna."""
    status: ScanStatus = ScanStatus.SAFE
    total_scanned: int = 0
    vulnerable_count: int = 0
    results: list[PackageScanResult] = field(default_factory=list)
    error_message: str = ""

    def to_dict(self) -> dict:
        """Pripravený slovníkový stav pre pasívne GUI."""
        return {
            "status": self.status.value,
            "total_scanned": self.total_scanned,
            "vulnerable_count": self.vulnerable_count,
            "has_vulnerabilities": self.vulnerable_count > 0,
            "error_message": self.error_message,
            "packages": [p.to_dict() for p in self.results]
        }