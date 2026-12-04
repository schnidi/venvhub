#----------------------------------------------------
# Súbor: core/logic/sluzby/security/security_contract.py
# Oficiálny kontrakt a dátový štandard pre bezpečnostné moduly VenvHub.
# 0 závislostí na Qt, sieti a jadre.
#----------------------------------------------------

from abc import ABC, abstractmethod
from enum import Enum
from typing import Callable, Optional, Any
from dataclasses import dataclass
from core.logic.sluzby.language_bridge import LanguageBridge


class AuthType(str, Enum):
    """Typ autentifikácie, ktorú poskytovateľ vyžaduje."""
    NONE = "NONE"                    # Verejné API bez prihlásenia (napr. OSV.dev)
    API_KEY = "API_KEY"              # Vyžaduje iba API token / kľúč (napr. Snyk, Safety)
    CREDENTIALS = "CREDENTIALS"      # Vyžaduje meno, heslo a prípadne URL (privátny server)


class SecuritySeverity(str, Enum):
    """Zjednotená úroveň závažnosti pre všetky moduly a UI."""
    SAFE = "SAFE"
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"
    UNKNOWN = "UNKNOWN"


class SecurityScanStatus(str, Enum):
    """Celkový stav auditu balíčka alebo relácie."""
    SAFE = "SAFE"
    VULNERABLE = "VULNERABLE"
    ERROR = "ERROR"


class UIFieldType(str, Enum):
    """Typ ovládacieho prvku, ktorý má GUI dynamicky vykresliť."""
    TEXT = "TEXT"                  # Obyčajný riadok (URL, server...)
    PASSWORD = "PASSWORD"          # Skrytý text (API kľúč, token, heslo)
    BOOLEAN = "BOOLEAN"            # Zaškrtávacie políčko (napr. Offline režim)
    DIRECTORY_PATH = "DIR_PATH"    # Výber priečinka (cesta + tlačidlo prehľadávať)
    FILE_PATH = "FILE_PATH"        # Výber súboru
    ACTION_BUTTON = "BUTTON"       # Akčné tlačidlo (napr. 'Stiahnuť/Aktualizovať DB')


@dataclass
class ConfigField:
    """Metadáta jedného konfiguračného poľa pre pasívne GUI."""
    key: str                                    # Kľúč v JSON konfigurácii (napr. 'api_key')
    label_key: str                              # Prekladový kľúč pre UI label (napr. 'sec_lbl_api_key')
    field_type: UIFieldType = UIFieldType.TEXT  # Aký widget má GUI zvoliť
    default_value: Any = ""                     # Predvolená hodnota
    tooltip_key: str = ""                       # Nápoveda pri prejdení myšou
    action_id: Optional[str] = None             # ID akcie, ak ide o tlačidlo
    label_default: str = ""                     # Záložný text pre preklad
    tooltip_default: str = ""                   # Záložný tooltip pre preklad

    def to_dict(self) -> dict[str, Any]:
        """Čistý slovník bez väzby na objekty pre GUI."""
        return {
            "key": self.key,
            "label_key": self.label_key,
            "field_type": self.field_type.value,
            "default_value": self.default_value,
            "tooltip_key": self.tooltip_key,
            "action_id": self.action_id,
            "label_default": self.label_default,
            "tooltip_default": self.tooltip_default
        }


class SecurityProviderContract(ABC):
    """
    Abstraktný kontrakt, ktorý MUSÍ splniť každý bezpečnostný plugin
    (OSV, Snyk, Safety, firemný skener...).
    """

    # =========================================================================
    # 1. METADÁTA PRE UI A SETUP
    # =========================================================================

    @property
    @abstractmethod
    def provider_id(self) -> str:
        """Unikátny identifikátor modulu (napr. 'osv', 'snyk', 'safety')."""
        pass

    @property
    @abstractmethod
    def display_name(self) -> str:
        """Čitateľný názov pre zobrazenie v UI (napr. 'OSV.dev Vulnerability DB')."""
        pass

    @property
    @abstractmethod
    def description(self) -> str:
        """Krátky popis zdroja dát."""
        pass

    @property
    def website_url(self) -> str:
        """Odkaz na web alebo registráciu služby."""
        return ""

    # =========================================================================
    # 2. AUTENTIFIKÁCIA A DYNAMICKÁ KONFIGURÁCIA (Pre GUI)
    # =========================================================================

    @property
    @abstractmethod
    def auth_type(self) -> AuthType:
        """Definuje spôsob prihlásenia (NONE, API_KEY, CREDENTIALS)."""
        pass

    @property
    def config_schema(self) -> list[ConfigField]:
        """
        Zoznam polí, ktoré si GUI dynamicky vyžiada na vykreslenie.
        Predvolene vráti prázdny zoznam (vhodné pre pluginy bez nastavení).
        """
        return []

    @property
    def required_config_keys(self) -> list[str]:
        """
        Zoznam kľúčov, ktoré modul vyžaduje v konfigurácii:
        - Pre NONE: []
        - Pre API_KEY: ['api_key']
        - Pre CREDENTIALS: ['username', 'password', 'server_url']
        """
        if self.auth_type == AuthType.API_KEY:
            return ["api_key"]
        elif self.auth_type == AuthType.CREDENTIALS:
            return ["username", "password", "server_url"]
        return []

    def validate_config(self, config: dict[str, Any]) -> tuple[bool, str]:
        """
        Overí, či predaná konfigurácia obsahuje všetky povinné kľúče.
        Vracia: (True, "") alebo (False, "Chýba API kľúč...").
        """
        for key in self.required_config_keys:
            if not config.get(key):
                err_msg = LanguageBridge.translate(
                    "sec_err_missing_config_key",
                    "Chýba povinné konfiguračné pole: '{key}' pre modul {display_name}."
                ).format(key=key, display_name=self.display_name)
                return False, err_msg
        return True, ""

    # =========================================================================
    # 3. VÝKONNÁ METÓDA AUDITU
    # =========================================================================

    @abstractmethod
    def scan_packages(
        self,
        packages: list[tuple[str, str]],
        config: Optional[dict[str, Any]] = None,
        progress_callback: Optional[Callable[[str], None]] = None
    ) -> dict[str, Any]:
        """
        Vykoná audit zoznamu balíčkov: [("requests", "2.25.1"), ("flask", "1.1.2")].
        """
        pass