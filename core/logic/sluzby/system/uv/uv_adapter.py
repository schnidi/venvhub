#----------------------------------------------------
# Súbor: core/logic/sluzby/system/uv/uv_adapter.py
# Univerzálny adaptér pre nízkoúrovňový uv_setup plugin.
# Automaticky funguje s lokálnym modulom aj budúcim PyPI balíčkom.
#----------------------------------------------------

import importlib
from typing import Any, Callable, Mapping


class UVPluginAdapter:
    """Načítava metadáta, schému a stavové operácie priamo z uv_setup pluginu."""

    _MODULE_CANDIDATES = (
        "core.logic.sluzby.system.uv.uv_setup",
        "uv_setup",
    )

    def __init__(self, target: Any | None = None) -> None:
        self._target = target or self._discover_plugin()

        self.plugin_id: str = getattr(self._target, "PLUGIN_ID", "uv_setup")
        self.display_name: str = getattr(self._target, "DISPLAY_NAME", "UV Setup")
        self.description: str = getattr(self._target, "DESCRIPTION", "")
        self.website_url: str = getattr(self._target, "WEBSITE_URL", "")

    @classmethod
    def _discover_plugin(cls) -> Any:
        last_err: Exception | None = None
        for mod_name in cls._MODULE_CANDIDATES:
            try:
                return importlib.import_module(mod_name)
            except ImportError as exc:
                last_err = exc
        raise ImportError(
            f"Nepodarilo sa načítať plugin uv_setup ({cls._MODULE_CANDIDATES}): {last_err}"
        )

    def get_schema(self, context: Mapping[str, Any] | None = None) -> list[dict[str, Any]]:
        fn = getattr(self._target, "get_config_schema", None)
        if callable(fn):
            return list(fn(context=context))
        raw = getattr(self._target, "CONFIG_SCHEMA", [])
        return [dict(item) for item in raw]

    def evaluate(
        self,
        context: Mapping[str, Any] | None = None,
        config: Mapping[str, Any] | None = None,
        *,
        verify_binary: bool = True,
        create_cache_dir: bool = True,
        translator: Callable[[str, str], str] | None = None,
        progress_callback: Callable[[str], None] | None = None,
    ) -> dict[str, Any]:
        report = self._target.evaluate(
            context=context,
            config=config,
            verify_binary=verify_binary,
            create_cache_dir=create_cache_dir,
            translator=translator,
            progress_callback=progress_callback,
        )
        return report.to_dict() if hasattr(report, "to_dict") else dict(report)

    def build_subprocess_env(
        self,
        base_env: Mapping[str, str] | None = None,
        context: Mapping[str, Any] | None = None,
        config: Mapping[str, Any] | None = None,
        *,
        verify_binary: bool = True,
        translator: Callable[[str, str], str] | None = None,
    ) -> dict[str, str]:
        return self._target.build_subprocess_env(
            base_env=base_env,
            context=context,
            config=config,
            verify_binary=verify_binary,
            translator=translator,
        )

    def apply_to_os_environ(
        self,
        context: Mapping[str, Any] | None = None,
        config: Mapping[str, Any] | None = None,
        *,
        verify_binary: bool = True,
        translator: Callable[[str, str], str] | None = None,
    ) -> dict[str, Any]:
        report = self._target.apply_to_os_environ(
            context=context,
            config=config,
            verify_binary=verify_binary,
            translator=translator,
        )
        return report.to_dict() if hasattr(report, "to_dict") else dict(report)

    def health_check(
        self,
        context: Mapping[str, Any] | None = None,
        config: Mapping[str, Any] | None = None,
        *,
        create_cache_dir: bool = False,
        translator: Callable[[str, str], str] | None = None,
    ) -> dict[str, Any]:
        res = self._target.health_check(
            context=context,
            config=config,
            create_cache_dir=create_cache_dir,
            translator=translator,
        )
        return res.to_dict() if hasattr(res, "to_dict") else dict(res)

    def reset_to_standard(
        self,
        *,
        apply_os_environ: bool = False,
        translator: Callable[[str, str], str] | None = None,
    ) -> dict[str, Any]:
        report = self._target.reset_to_standard(
            apply_os_environ=apply_os_environ,
            translator=translator,
        )
        return report.to_dict() if hasattr(report, "to_dict") else dict(report)