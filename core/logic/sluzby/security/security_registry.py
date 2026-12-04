#----------------------------------------------------
# Súbor: core/logic/sluzby/security/security_registry.py
# Plne automatický register pluginov (Auto-Discovery).
# Most pre pasívne GUI s nulovou závislosťou na grafike.
#----------------------------------------------------

import importlib
import pkgutil
import inspect
from typing import Dict, Optional, Any
from core.logic.sluzby.security.security_contract import SecurityProviderContract
import core.logic.sluzby.security.providers as providers_pkg


class SecurityRegistry:
    """Plne automatický register (Auto-Discovery)."""
    
    _providers: Dict[str, SecurityProviderContract] = {}
    _is_loaded = False

    @classmethod
    def _discover_plugins(cls):
        """Automaticky prehľadá priečinok a načíta všetky pluginy."""
        if cls._is_loaded:
            return

        # Prehľadá všetky priečinky a súbory v zložke 'providers'
        for module_info in pkgutil.walk_packages(providers_pkg.__path__, providers_pkg.__name__ + "."):
            try:
                # Dynamicky načíta modul (napr. core.logic...providers.snyk.snyk_provider)
                module = importlib.import_module(module_info.name)
                
                # Prehľadá všetky triedy v module
                for name, obj in inspect.getmembers(module, inspect.isclass):
                    # Ak trieda dedí z Kontraktu a nie je to samotný abstraktný Kontrakt
                    if issubclass(obj, SecurityProviderContract) and obj is not SecurityProviderContract:
                        instance = obj()
                        cls._providers[instance.provider_id] = instance
            except Exception as e:
                print(f"[SecurityRegistry] Chyba pri načítaní pluginu {module_info.name}: {e}")

        cls._is_loaded = True

    @classmethod
    def get_all_providers(cls) -> Dict[str, SecurityProviderContract]:
        cls._discover_plugins()
        return cls._providers

    @classmethod
    def get_provider(cls, provider_id: str) -> Optional[SecurityProviderContract]:
        cls._discover_plugins()
        return cls._providers.get(provider_id)

    # =========================================================================
    # METÓDY PRE PASÍVNE GUI (DÁTA BEZ GRAFIKY)
    # =========================================================================

    @classmethod
    def get_providers_metadata(cls) -> list[dict[str, Any]]:
        """
        Vráti zoznam všetkých dostupných pluginov pre naplnenie roletky (QComboBox).
        """
        cls._discover_plugins()
        metadata = []
        for pid, provider in cls._providers.items():
            metadata.append({
                "id": provider.provider_id,
                "display_name": provider.display_name,
                "description": provider.description,
                "website_url": provider.website_url,
                "auth_type": provider.auth_type.value
            })
        return metadata

    @classmethod
    def get_provider_form_schema(cls, provider_id: str) -> list[dict[str, Any]]:
        """
        Vráti pre daného poskytovateľa presnú schému formulára vrátane
        aktuálne uložených hodnôt vytiahnutých z Trezora (SecurityVault).
        """
        from core.logic.sluzby.security.security_vault import SecurityVault

        provider = cls.get_provider(provider_id)
        if not provider:
            return []

        # Načítame existujúce uložené hodnoty z Vaultu
        saved_config = SecurityVault.get_provider_config(provider_id)
        
        form_fields = []
        for field_def in provider.config_schema:
            field_dict = field_def.to_dict()
            # Spojíme definíciu s aktuálne uloženou hodnotou
            field_dict["current_value"] = saved_config.get(
                field_def.key, 
                field_def.default_value
            )
            form_fields.append(field_dict)

        return form_fields