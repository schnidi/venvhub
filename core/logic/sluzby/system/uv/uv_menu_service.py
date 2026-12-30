#----------------------------------------------------
# Súbor: core/logic/sluzby/system/uv/uv_menu_service.py
# Služba pre správu dát a dynamické vyskladanie menu pre uv_setup.
# 0 závislostí na GUI (PyQt6) a vyšších vrstvách aplikácie.
#----------------------------------------------------

from typing import Any, Callable, Mapping

from core._path import Paths
from core.logic.sluzby.language_bridge import LanguageBridge
from core.logic.sluzby.system.uv.uv_adapter import UVPluginAdapter
from core.logic.sluzby.system.uv.uv_vault import UVVault
from core.logic.sluzby.venv.uv_detector import UVDetector


class UVMenuService:
    """
    Spája kontext jadra, uložené dáta (UVVault), preklady (LanguageBridge)
    a nízkoúrovňový plugin (uv_setup) do jedného dynamického menu modelu.
    """

    _adapter: UVPluginAdapter | None = None

    @classmethod
    def _get_adapter(cls) -> UVPluginAdapter:
        if cls._adapter is None:
            cls._adapter = UVPluginAdapter()
        return cls._adapter

    @classmethod
    def resolve_runtime_context(
        cls,
        core: Any = None,
        context: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        """
        Poskladá kontextový slovník pre plugin:
        - os
        - run_mode (portable / static)
        - package_manager (uv / pip)
        - network_mode (online / offline)
        - uv_status / uv_executable / uv_version (z UVDetector)
        """
        ctx: dict[str, Any] = dict(context) if context else {}

        # 1. Package manager (uv / pip)
        if "package_manager" not in ctx and "manager" not in ctx:
            pkg_mgr = getattr(core, "package_manager", None) if core is not None else None
            if not pkg_mgr:
                pkg_mgr = UVVault._load_main_config().get("package_manager", "pip")
            ctx["package_manager"] = str(pkg_mgr).strip().lower()

        # 2. Portable vs Static režim
        if "run_mode" not in ctx and "portable" not in ctx and "is_portable" not in ctx:
            run_mode = getattr(core, "run_mode", None) if core is not None else None
            if run_mode:
                ctx["run_mode"] = str(run_mode).strip().lower()
            elif core is not None and hasattr(core, "is_portable"):
                is_port = core.is_portable() if callable(core.is_portable) else core.is_portable
                ctx["run_mode"] = "portable" if is_port else "static"
            elif hasattr(Paths, "is_portable"):
                is_port = Paths.is_portable() if callable(Paths.is_portable) else Paths.is_portable
                ctx["run_mode"] = "portable" if is_port else "static"
            else:
                ctx["run_mode"] = "static"

        # 3. OS hint z RAM (ak ho jadro poskytuje; inak si plugin zistí sám)
        if "os" not in ctx and "target_os" not in ctx and core is not None:
            for attr in ("target_os", "os_name", "platform", "os"):
                val = getattr(core, attr, None)
                if val:
                    ctx["os"] = val
                    break

        # 4. Stav UV binárky z UVDetector (čistý stavový kontrakt)
        if not any(k in ctx for k in ("uv_status", "uv_state", "uv_binary_status")):
            active_py = None
            if core is not None:
                for attr in ("active_python_path", "python_path"):
                    val = getattr(core, attr, None)
                    if isinstance(val, str) and val.strip():
                        active_py = val.strip()
                        break

            uv_state = UVDetector.get_uv_state(active_python_path=active_py)
            raw_status = uv_state.get("status")
            status_name = getattr(raw_status, "name", None) or str(raw_status or "")
            ctx["uv_status"] = status_name.strip().lower()

            if uv_state.get("executable") and "uv_executable" not in ctx:
                ctx["uv_executable"] = str(uv_state["executable"])
            if uv_state.get("version") and "uv_version" not in ctx:
                ctx["uv_version"] = str(uv_state["version"])

        return ctx

    @classmethod
    def _translate(cls, key: str, default_text: str) -> str:
        if not key:
            return default_text
        return LanguageBridge.translate(key, default_text)

    @classmethod
    def _build_dynamic_fields(
        cls,
        adapter: UVPluginAdapter,
        context: Mapping[str, Any],
        saved_config: Mapping[str, Any],
        report: Mapping[str, Any],
    ) -> list[dict[str, Any]]:
        schema = adapter.get_schema(context=context)
        if not schema:
            return []

        status = str(report.get("status", "")).upper()
        is_portable_guard = status == "PORTABLE_GUARD"
        allow_portable = bool(saved_config.get("allow_portable_cache", False))
        custom_cache_enabled = bool(saved_config.get("custom_cache_enabled", False))

        fields: list[dict[str, Any]] = []
        for raw_field in schema:
            field = dict(raw_field)
            key = str(field.get("key", ""))
            field_type = str(field.get("field_type", "TEXT"))

            label_key = str(field.get("label_key", ""))
            label_default = str(field.get("label_default", key))
            tooltip_key = str(field.get("tooltip_key", ""))
            tooltip_default = str(field.get("tooltip_default", ""))

            field["label"] = cls._translate(label_key, label_default)
            field["tooltip"] = cls._translate(tooltip_key, tooltip_default)

            if field_type == "BUTTON":
                field["current_value"] = ""
            else:
                field["current_value"] = saved_config.get(key, field.get("default_value", ""))

            # Dynamické povolenie/zakázanie polí bez tvrdej logiky v GUI
            enabled = True
            if is_portable_guard and not allow_portable and key in ("custom_cache_enabled", "cache_dir_path"):
                enabled = False
            elif key == "cache_dir_path" and not custom_cache_enabled:
                enabled = False

            field["enabled"] = enabled
            fields.append(field)

        return fields

    # =========================================================================
    # VEREJNÉ ROZHRANIE PRE GUI A UV RUNNER
    # =========================================================================

    @classmethod
    def has_menu_data(
        cls,
        core: Any = None,
        context: Mapping[str, Any] | None = None,
    ) -> bool:
        """Jednoduchá kontrola pre GUI: Mám dáta na zobrazenie? (True pre uv, False pre pip)."""
        payload = cls.get_menu_data(core=core, context=context, verify_binary=False)
        return bool(payload.get("has_data", False))

    @classmethod
    def get_menu_data(
        cls,
        core: Any = None,
        context: Mapping[str, Any] | None = None,
        *,
        verify_binary: bool = True,
        create_cache_dir: bool = False,
    ) -> dict[str, Any]:
        """
        Zoberie kontext, uložené nastavenia a texty z pluginu a vyskladá
        kompletný slovník pre dynamické menu. Ak has_data == False, GUI nezobrazí nič.
        """
        adapter = cls._get_adapter()
        ctx = cls.resolve_runtime_context(core=core, context=context)
        saved_config = UVVault.load_config()

        report = adapter.evaluate(
            context=ctx,
            config=saved_config,
            verify_binary=verify_binary,
            create_cache_dir=create_cache_dir,
            translator=cls._translate,
        )

        should_show = bool(report.get("should_show_ui", False))
        if not should_show:
            return {
                "has_data": False,
                "plugin_id": adapter.plugin_id,
                "title": "",
                "description": "",
                "website_url": "",
                "status": report.get("status", "INACTIVE"),
                "status_message": report.get("message", ""),
                "is_fallback_active": False,
                "fields": [],
                "report": report,
            }

        fields = cls._build_dynamic_fields(adapter, ctx, saved_config, report)

        return {
            "has_data": len(fields) > 0,
            "plugin_id": adapter.plugin_id,
            "title": cls._translate("uv_setup_menu_title", adapter.display_name),
            "description": cls._translate("uv_setup_menu_desc", adapter.description),
            "website_url": adapter.website_url,
            "status": report.get("status", "ACTIVE"),
            "status_message": report.get("message", ""),
            "is_fallback_active": bool(report.get("is_fallback_active", False)),
            "active_cache_dir": report.get("active_cache_dir", ""),
            "uv_version": report.get("uv_version", ""),
            "fields": fields,
            "report": report,
        }

    @classmethod
    def save_menu_data(
        cls,
        form_values: Mapping[str, Any],
        core: Any = None,
        context: Mapping[str, Any] | None = None,
        *,
        apply_env: bool = True,
    ) -> dict[str, Any]:
        """
        Uloží hodnoty z dynamicky vyskladaného menu, prepočíta stav pluginu
        (vrátane vytvorenia/overenia cache priečinka) a vráti čerstvý model menu.
        """
        adapter = cls._get_adapter()
        ctx = cls.resolve_runtime_context(core=core, context=context)

        allowed_keys = {
            str(f["key"])
            for f in adapter.get_schema(context=ctx)
            if str(f.get("field_type", "")) != "BUTTON" and f.get("key")
        }
        allowed_keys.add("allow_portable_cache")

        clean_config = {
            k: v for k, v in form_values.items() if k in allowed_keys
        }
        UVVault.save_config(clean_config)

        if apply_env:
            adapter.apply_to_os_environ(
                context=ctx,
                config=clean_config,
                verify_binary=True,
                translator=cls._translate,
            )

        return cls.get_menu_data(
            core=core,
            context=ctx,
            verify_binary=True,
            create_cache_dir=True,
        )

    @classmethod
    def trigger_action(
        cls,
        action_id: str,
        core: Any = None,
        context: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Spracuje akciu tlačidla z dynamického menu bez toho, aby GUI poznalo jej logiku."""
        adapter = cls._get_adapter()
        ctx = cls.resolve_runtime_context(core=core, context=context)

        if action_id == "reset_to_standard":
            UVVault.clear_config()
            adapter.reset_to_standard(
                apply_os_environ=True,
                translator=cls._translate,
            )

        return cls.get_menu_data(
            core=core,
            context=ctx,
            verify_binary=True,
            create_cache_dir=False,
        )

    @classmethod
    def get_uv_process_env(
        cls,
        base_env: Mapping[str, str] | None = None,
        core: Any = None,
        context: Mapping[str, Any] | None = None,
        progress_callback: Callable[[str], None] | None = None,
    ) -> dict[str, str]:
        """
        Pre spúšťač príkazov uv: vráti hotový env slovník s UV_CACHE_DIR a UV_OFFLINE
        (prípadne vyčistený pri prepnutí na pip / fallback / portable).
        """
        adapter = cls._get_adapter()
        ctx = cls.resolve_runtime_context(core=core, context=context)
        saved_config = UVVault.load_config()

        report = adapter.evaluate(
            context=ctx,
            config=saved_config,
            verify_binary=True,
            create_cache_dir=True,
            translator=cls._translate,
            progress_callback=progress_callback,
        )

        # Pri zlyhaní/fallbacku sa vráti čisté env bez poškodených UV_* premenných
        _ = report
        return adapter.build_subprocess_env(
            base_env=base_env,
            context=ctx,
            config=saved_config,
            verify_binary=True,
            translator=cls._translate,
        )

    @classmethod
    def sync_os_environ(
        cls,
        core: Any = None,
        context: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Okamžite synchronizuje UV_CACHE_DIR a UV_OFFLINE priamo v os.environ."""
        adapter = cls._get_adapter()
        ctx = cls.resolve_runtime_context(core=core, context=context)
        saved_config = UVVault.load_config()
        return adapter.apply_to_os_environ(
            context=ctx,
            config=saved_config,
            verify_binary=True,
            translator=cls._translate,
        )