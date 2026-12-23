from enum import Enum


class TargetOS(str, Enum):
    """Supported operating systems."""
    WINDOWS = "windows"
    LINUX = "linux"
    MACOS = "macos"


class SeverityLevel(str, Enum):
    """Vulnerability severity level."""
    CRITICAL = "CRITICAL"
    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"
    UNKNOWN = "UNKNOWN"


class ScanStatus(str, Enum):
    """Overall status of a package or scan session."""
    SAFE = "SAFE"
    VULNERABLE = "VULNERABLE"
    ERROR = "ERROR"
    NO_PACKAGES = "NO_PACKAGES"


class OSVCommand(str, Enum):
    """Supported operations for the osv-scanner CLI binary."""
    SCAN_REQUIREMENTS = "scan_requirements"
    SCAN_LOCKFILE = "scan_lockfile"
    SCAN_DIR = "scan_dir"
    VERSION = "version"


class OSVFormat(str, Enum):
    """Supported output formats of osv-scanner."""
    JSON = "json"
    TABLE = "table"
    MARKDOWN = "markdown"
    SARIF = "sarif"
    GH_ANNOTATIONS = "gh-annotations"


class OSVVerbosity(str, Enum):
    """Console verbosity level for osv-scanner."""
    ERROR = "error"
    WARN = "warn"
    INFO = "info"