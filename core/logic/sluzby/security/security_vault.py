#----------------------------------------------------
# Súbor: core/logic/sluzby/security/security_vault.py
# Bezpečný trezor pre ukladanie konfigurácií a kľúčov modulov.
# Plne kompatibilný s Portable (USB) aj inštalovanou verziou.
# Dynamicky riadi a prekladá zmeny písmen diskov (UUID).
#----------------------------------------------------

import os
import json
import base64
import hashlib
from typing import Any
from core._path import Paths
from core.logic.path_logic.portable import PortablePathLogic


class SecurityVault:
    """Trezor pre trvalé ukladanie konfigurácií, tokenov a portable ciest bezpečnostných pluginov."""

    # Unikátna soľ aplikácie pre odvodenie šifrovacieho kľúča
    _APP_SALT = b"VenvHubPro_Security_Vault_Salt_2025"

    @classmethod
    def _derive_key(cls) -> bytes:
        """Odvodí interný symetrický kľúč pre zašifrovanie tokenov na USB/disku."""
        raw_seed = b"VenvHubPro_Portable_Secure_Seed_MasterKey"
        return hashlib.sha256(raw_seed + cls._APP_SALT).digest()

    @classmethod
    def _encrypt_val(cls, text: str) -> str:
        """Zašifruje citlivý reťazec (API kľúč, heslo) do nečitateľného formátu."""
        if not text:
            return ""
        key = cls._derive_key()
        text_bytes = text.encode("utf-8")
        # Rýchla prúdová XOR šifra s hash kľúčom
        encrypted = bytearray()
        for i, b in enumerate(text_bytes):
            encrypted.append(b ^ key[i % len(key)])
        b64 = base64.b64encode(encrypted).decode("ascii")
        return f"ENC:{b64}"

    @classmethod
    def _decrypt_val(cls, encrypted_text: str) -> str:
        """Dešifruje reťazec späť do čistého textu pre interné použitie v API."""
        if not encrypted_text or not encrypted_text.startswith("ENC:"):
            return encrypted_text  # Ak nie je šifrovaný, vráti pôvodný
        b64 = encrypted_text[4:]
        try:
            raw_bytes = base64.b64decode(b64.encode("ascii"))
            key = cls._derive_key()
            decrypted = bytearray()
            for i, b in enumerate(raw_bytes):
                decrypted.append(b ^ key[i % len(key)])
            return decrypted.decode("utf-8")
        except Exception:
            return ""

    @classmethod
    def _load_main_config(cls) -> dict:
        """Načíta centrálny konfiguračný JSON súbor."""
        config_path = Paths.get_config_file_path()
        if not os.path.exists(config_path):
            return {}
        try:
            with open(config_path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return {}

    @classmethod
    def _save_main_config(cls, data: dict) -> bool:
        """Bezpečne uloží zmeny do centrálneho konfiguračného JSON súboru."""
        config_path = Paths.get_config_file_path()
        try:
            os.makedirs(os.path.dirname(config_path), exist_ok=True)
            with open(config_path, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=4, ensure_ascii=False)
            return True
        except Exception:
            return False

    # =========================================================================
    # VEREJNÉ ROZHRANIE TREZORA (S AUTOMATICKOU PORTABLE KONTROLOU)
    # =========================================================================

    @classmethod
    def get_active_provider(cls) -> str:
        """Vráti ID aktuálne aktívneho poskytovateľa (predvolene 'osv')."""
        cfg = cls._load_main_config()
        return cfg.get("security", {}).get("active_provider", "osv")

    @classmethod
    def set_active_provider(cls, provider_id: str) -> bool:
        """Nastaví vybraného poskytovateľa ako primárneho."""
        cfg = cls._load_main_config()
        if "security" not in cfg:
            cfg["security"] = {}
        cfg["security"]["active_provider"] = provider_id
        return cls._save_main_config(cfg)

    @classmethod
    def get_provider_config(cls, provider_id: str) -> dict[str, Any]:
        """
        Načíta konfiguráciu poskytovateľa, dešifruje heslá a PRELOŽÍ
        všetky cesty na aktuálne skutočné písmeno disku v tomto počítači!
        """
        cfg = cls._load_main_config()
        prov_dict = cfg.get("security", {}).get("providers", {}).get(provider_id, {})
        
        clean_dict = {}
        for k, v in prov_dict.items():
            val = v
            # 1. Dešifrovanie tokenov a hesiel
            if isinstance(v, str) and v.startswith("ENC:"):
                val = cls._decrypt_val(v)
            
            # 2. Portable preklad cesty: zistí aktuálne písmeno disku v tomto PC
            if isinstance(val, str) and k.endswith("_path") and val:
                resolved_path, _ = PortablePathLogic.resolve_path(val)
                if resolved_path:
                    val = resolved_path

            clean_dict[k] = val

        return clean_dict

    @classmethod
    def save_provider_config(cls, provider_id: str, config_data: dict[str, Any]) -> bool:
        """
        Zašifruje citlivé polia, ZAKÓDUJE písmená diskov do UUID pre USB prenos
        a bezpečne uloží konfiguráciu modulu do súboru.
        """
        cfg = cls._load_main_config()
        if "security" not in cfg:
            cfg["security"] = {}
        if "providers" not in cfg["security"]:
            cfg["security"]["providers"] = {}

        to_store = {}
        sensitive_keys = {"api_key", "password", "token", "secret"}
        for k, v in config_data.items():
            # 1. Šifrujeme tokeny, heslá a api kľúče
            if k in sensitive_keys and isinstance(v, str) and v:
                to_store[k] = cls._encrypt_val(v)
            
            # 2. Portable kódovanie ciest: písmeno disku zakódujeme do trvalého UUID
            elif isinstance(v, str) and k.endswith("_path") and v:
                to_store[k] = PortablePathLogic.encode_path(v)
                
            else:
                to_store[k] = v

        cfg["security"]["providers"][provider_id] = to_store
        return cls._save_main_config(cfg)