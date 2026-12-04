#-------------------------------------------------------------------------------
# Súbor: core/logic/sluzby/security/providers/osv/osv_enum.py
# Dátové enumerácie (Enums) pre príkazy a parametre nástroja OSV-Scanner.
# ZÁVISLOSTI: 0 (Čistý Python, pripravené pre CLI aj interný dispečer).
#-------------------------------------------------------------------------------

from enum import Enum


class OSVCommand(str, Enum):
    """Kľúče podporovaných operácií pre OSV-Scanner."""
    SCAN_REQUIREMENTS = "scan_requirements"  # Skenovanie zoznamu balíčkov (-r / --requirements)
    SCAN_LOCKFILE = "scan_lockfile"          # Skenovanie uzamknutého súboru závislostí (-L / --lockfile)
    SCAN_DIR = "scan_dir"                    # Rekurzívne skenovanie priečinka (-D / --directory)
    VERSION = "version"                      # Zistenie nainštalovanej verzie binárky (--version)


class OSVFormat(str, Enum):
    """Podporované výstupné formáty nástroja osv-scanner."""
    JSON = "json"
    TABLE = "table"
    MARKDOWN = "markdown"
    SARIF = "sarif"
    GH_ANNOTATIONS = "gh-annotations"


class OSVVerbosity(str, Enum):
    """Úroveň podrobnosti konzolového logovania."""
    ERROR = "error"
    WARN = "warn"
    INFO = "info"