#----------------------------------------------------
# Súbor: core/logic/sluzby/system/uv/uv_vault.py
# Úložisko konfigurácie pre uv_setup plugin.
# Kompatibilné s Portable (USB) aj inštalovanou verziou cez PortablePathLogic.
#----------------------------------------------------

import json
import os
from typing import Any

from core._path import Paths
from core.logic.path_logic.portable import PortablePathLogic


class UVVault:
    """Číta a ukladá konfiguráciu uv_setup do hlavného configu aplikácie."""

    _SECTION_ROOT = "system"
    _SECTION_KEY = "uv_setup"

    @classmethod
    def _load_main_config(cls) -> dict[str, Any]:
        config_path = Paths.get_config_file_path()
        if not os.path.exists(config_path):
            return {}
        try:
            with open(config_path, "r", encoding="utf-8") as f:
                data = json.load(f)
                return data if isinstance(data, dict) else {}
        except Exception:
            return {}

    @classmethod
    def _save_main_config(cls, data: dict[str, Any]) -> bool:
        config_path = Paths.get_config_file_path()
        try:
            os.makedirs(os.path.dirname(config_path), exist_ok=True)
            with open(config_path, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=4, ensure_ascii=False)
            return True
        except Exception:
            return False

    @classmethod
    def load_config(cls) -> dict[str, Any]:
        """Načíta uloženú konfiguráciu a preloží portable cesty (*_path) na aktuálne písmeno disku."""
        cfg = cls._load_main_config()
        raw_section = cfg.get(cls._SECTION_ROOT, {}).get(cls._SECTION_KEY, {})
        if not isinstance(raw_section, dict):
            return {}

        resolved: dict[str, Any] = {}
        for key, value in raw_section.items():
            val = value
            if isinstance(val, str) and key.endswith("_path") and val:
                resolved_path, _ = PortablePathLogic.resolve_path(val)
                if resolved_path:
                    val = resolved_path
            resolved[key] = val

        return resolved

    @classmethod
    def save_config(cls, config_data: dict[str, Any]) -> bool:
        """Zakóduje portable cesty (*_path) cez UUID a uloží konfiguráciu."""
        cfg = cls._load_main_config()
        if cls._SECTION_ROOT not in cfg or not isinstance(cfg[cls._SECTION_ROOT], dict):
            cfg[cls._SECTION_ROOT] = {}

        to_store: dict[str, Any] = {}
        for key, value in config_data.items():
            if isinstance(value, str) and key.endswith("_path") and value:
                to_store[key] = PortablePathLogic.encode_path(value)
            else:
                to_store[key] = value

        cfg[cls._SECTION_ROOT][cls._SECTION_KEY] = to_store
        return cls._save_main_config(cfg)

    @classmethod
    def clear_config(cls) -> bool:
        """Vymaže uloženú konfiguráciu (reset do štandardného režimu)."""
        cfg = cls._load_main_config()
        system_sec = cfg.get(cls._SECTION_ROOT)
        if isinstance(system_sec, dict) and cls._SECTION_KEY in system_sec:
            system_sec.pop(cls._SECTION_KEY, None)
            return cls._save_main_config(cfg)
        return True