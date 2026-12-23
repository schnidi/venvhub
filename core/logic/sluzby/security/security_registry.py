#----------------------------------------------------
# Súbor: core/logic/sluzby/security/security_registry.py
# 100 % generický register. 0 závislostí na konkrétnych pluginoch.
#----------------------------------------------------

import importlib
import pkgutil
import inspect
from typing import Dict, Optional, Any
from importlib.metadata import entry_points

import core.logic.sluzby.security.providers as providers_pkg


class PluginAdapter:
    """Univerzálny adaptér – číta metadáta a schému priamo z pluginu."""

    def __init__(self, target: Any):
        self._target = target

        # Plugin sa predstaví sám cez svoje premenné alebo metódy:
        self.provider_id = getattr(target, "PLUGIN_ID", None) or getattr(target, "provider_id", "")
        self.display_name = getattr(target, "DISPLAY_NAME", None) or getattr(target, "display_name", self.provider_id)
        self.description = getattr(target, "DESCRIPTION", None) or getattr(target, "description", "")
        self.website_url = getattr(target, "WEBSITE_URL", None) or getattr(target, "website_url", "")
        self.auth_type = getattr(target, "AUTH_TYPE", None) or getattr(target, "auth_type", "NONE")
        self.config_schema = getattr(target, "CONFIG_SCHEMA", None) or getattr(target, "config_schema", [])

    @property
    def required_config_keys(self) -> list[str]:
        auth = str(self.auth_type).upper()
        if "API_KEY" in auth:
            return ["api_key"]
        elif "CREDENTIALS" in auth:
            return ["username", "password", "server_url"]
        return []

    def validate_config(self, config: dict[str, Any]) -> tuple[bool, str]:
        if hasattr(self._target, "validate_config"):
            return self._target.validate_config(config)
        for key in self.required_config_keys:
            if not config.get(key):
                return False, f"Chýba povinné pole konfigurácie: '{key}'"
        return True, ""

    def scan_packages(
        self,
        packages: list[tuple[str, str]],
        config: Optional[dict[str, Any]] = None,
        progress_callback: Optional[Any] = None
    ) -> dict[str, Any]:
        fn = getattr(self._target, "scan_packages", None)
        if not fn and hasattr(self._target, "__call__"):
            fn = self._target

        if not fn:
            return {
                "status": "ERROR",
                "error_message": "Plugin neobsahuje funkciu scan_packages.",
                "packages": []
            }

        report = fn(
            packages=packages,
            progress_callback=progress_callback,
            raise_on_error=False,
            **(config or {})
        )
        return report.to_dict() if hasattr(report, "to_dict") else report


class SecurityRegistry:
    """Čistý dynamický register bez jediného natvrdo napísaného názvu."""

    _providers: Dict[str, PluginAdapter] = {}
    _is_loaded = False

    @classmethod
    def _discover_plugins(cls):
        if cls._is_loaded:
            return

        # 1. Štandardné Python Entry Points pre externé pip pluginy
        try:
            eps = entry_points(group="venvhub.security_plugins")
            for ep in eps:
                try:
                    plugin_module = ep.load()
                    adapter = PluginAdapter(plugin_module)
                    if adapter.provider_id:
                        cls._providers[adapter.provider_id] = adapter
                except Exception as e:
                    print(f"[SecurityRegistry] Chyba pri načítaní entry_point {ep.name}: {e}")
        except Exception:
            pass

        # 2. Prehľadanie lokálnej zložky providers/ (pre skopírované moduly)
        for module_info in pkgutil.walk_packages(providers_pkg.__path__, providers_pkg.__name__ + "."):
            try:
                module = importlib.import_module(module_info.name)

                # Ak je v súbore trieda:
                for _, obj in inspect.getmembers(module, inspect.isclass):
                    if hasattr(obj, "scan_packages") and (hasattr(obj, "PLUGIN_ID") or hasattr(obj, "provider_id")):
                        instance = obj()
                        adapter = PluginAdapter(instance)
                        if adapter.provider_id:
                            cls._providers[adapter.provider_id] = adapter
                            break

                # Ak je plugin priamo modul s funkciou:
                if hasattr(module, "scan_packages") and (hasattr(module, "PLUGIN_ID") or hasattr(module, "provider_id")):
                    adapter = PluginAdapter(module)
                    if adapter.provider_id and adapter.provider_id not in cls._providers:
                        cls._providers[adapter.provider_id] = adapter

            except Exception as e:
                print(f"[SecurityRegistry] Chyba pri načítaní modulu {module_info.name}: {e}")

        cls._is_loaded = True

    @classmethod
    def get_all_providers(cls) -> Dict[str, PluginAdapter]:
        cls._discover_plugins()
        return cls._providers

    @classmethod
    def get_provider(cls, provider_id: str) -> Optional[PluginAdapter]:
        cls._discover_plugins()
        return cls._providers.get(provider_id)

    @classmethod
    def get_providers_metadata(cls) -> list[dict[str, Any]]:
        cls._discover_plugins()
        metadata = []
        for pid, provider in cls._providers.items():
            auth_val = (
                provider.auth_type.value
                if hasattr(provider.auth_type, "value")
                else str(provider.auth_type)
            )
            metadata.append({
                "id": provider.provider_id,
                "display_name": provider.display_name,
                "description": provider.description,
                "website_url": provider.website_url,
                "auth_type": auth_val
            })
        return metadata

    @classmethod
    def get_provider_form_schema(cls, provider_id: str) -> list[dict[str, Any]]:
        from core.logic.sluzby.security.security_vault import SecurityVault

        provider = cls.get_provider(provider_id)
        if not provider:
            return []

        saved_config = SecurityVault.get_provider_config(provider_id)
        form_fields = []
        for field_def in provider.config_schema:
            field_dict = field_def.to_dict() if hasattr(field_def, "to_dict") else dict(field_def)
            key = field_dict.get("key")
            field_dict["current_value"] = saved_config.get(key, field_dict.get("default_value", ""))
            form_fields.append(field_dict)

        return form_fields