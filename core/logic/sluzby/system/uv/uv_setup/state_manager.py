import os
import threading
from typing import Any, Callable, Mapping

from .enums import NetworkMode, PackageManager, RunMode, UVBinaryStatus, UVMessageKey, UVSetupStatus
from .messages import format_message
from .models import (
    UVEnvDirective,
    UVHealthResult,
    UVRuntimeContext,
    UVSetupConfig,
    UVStateReport,
)
from .platform_utils import (
    find_uv_executable,
    get_default_uv_cache_dir,
    is_executable_binary,
    probe_uv_version,
    validate_writable_directory,
)


ENV_UV_CACHE_DIR = "UV_CACHE_DIR"
ENV_UV_OFFLINE = "UV_OFFLINE"
MANAGED_ENV_VARS = (ENV_UV_CACHE_DIR, ENV_UV_OFFLINE)


def _emit(
    callback: Callable[[str], None] | None,
    key: UVMessageKey,
    translator: Callable[[str, str], str] | None = None,
    **kwargs: Any,
) -> None:
    if callback:
        callback(format_message(key, translator=translator, **kwargs))


class UVStateManager:
    """
    Stateful engine for UV environment configuration.
    Follows the 'dictate, not parameter' principle via UV_CACHE_DIR and UV_OFFLINE.
    """

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._context = UVRuntimeContext()
        self._config = UVSetupConfig()
        self._last_report: UVStateReport | None = None

    @property
    def current_report(self) -> UVStateReport | None:
        with self._lock:
            return self._last_report

    @property
    def current_context(self) -> UVRuntimeContext:
        with self._lock:
            return self._context

    @property
    def current_config(self) -> UVSetupConfig:
        with self._lock:
            return self._config

    def health_check(
        self,
        context: Mapping[str, Any] | UVRuntimeContext | None = None,
        config: Mapping[str, Any] | UVSetupConfig | None = None,
        *,
        create_cache_dir: bool = False,
        translator: Callable[[str, str], str] | None = None,
    ) -> UVHealthResult:
        """Verify uv executable availability and optional custom cache directory writability."""
        ctx = UVRuntimeContext.from_dict(context if context is not None else self._context)
        cfg = UVSetupConfig.from_dict(config if config is not None else self._config)

        if cfg.uv_binary_path:
            uv_exe = find_uv_executable(cfg.uv_binary_path, target_os=ctx.target_os)
        elif ctx.uv_status == UVBinaryStatus.READY:
            if ctx.uv_executable and is_executable_binary(ctx.uv_executable, ctx.target_os):
                uv_exe = ctx.uv_executable
            else:
                uv_exe = find_uv_executable("", target_os=ctx.target_os)
        elif ctx.uv_status in (UVBinaryStatus.NOT_FOUND, UVBinaryStatus.ERROR):
            uv_exe = ""
        else:
            uv_exe = find_uv_executable("", target_os=ctx.target_os)

        if not uv_exe:
            if not cfg.uv_binary_path and ctx.uv_status == UVBinaryStatus.ERROR:
                err = format_message(
                    UVMessageKey.ERR_BINARY_EXEC_FAILED,
                    translator=translator,
                    returncode=-1,
                    error="UV binary failed host verification.",
                )
            else:
                err = format_message(
                    UVMessageKey.ERR_BINARY_NOT_FOUND,
                    translator=translator,
                    path=cfg.uv_binary_path or "PATH",
                )
            return UVHealthResult(uv_available=False, error_message=err)

        ok, ver, exec_err = probe_uv_version(uv_exe)
        if not ok:
            err = format_message(
                UVMessageKey.ERR_BINARY_EXEC_FAILED,
                translator=translator,
                returncode=-1,
                error=exec_err,
            )
            return UVHealthResult(
                uv_available=False,
                uv_executable=uv_exe,
                error_message=err,
            )

        cache_ok = True
        resolved_cache = ""
        cache_err = ""

        if cfg.custom_cache_enabled and ctx.run_mode == RunMode.STATIC:
            if not cfg.cache_dir_path:
                cache_ok = False
                cache_err = format_message(
                    UVMessageKey.ERR_CACHE_PATH_EMPTY,
                    translator=translator,
                )
            else:
                valid, abs_dir, val_err = validate_writable_directory(
                    cfg.cache_dir_path,
                    create_if_missing=create_cache_dir,
                    target_os=ctx.target_os,
                )
                cache_ok = valid
                resolved_cache = abs_dir
                if not valid:
                    cache_err = format_message(
                        UVMessageKey.ERR_CACHE_NOT_WRITABLE,
                        translator=translator,
                        path=cfg.cache_dir_path,
                        error=val_err,
                    )

        return UVHealthResult(
            uv_available=True,
            uv_executable=uv_exe,
            uv_version=ver,
            cache_path_valid=cache_ok,
            cache_path_resolved=resolved_cache,
            error_message=cache_err,
        )

    def evaluate(
        self,
        context: Mapping[str, Any] | UVRuntimeContext | None = None,
        config: Mapping[str, Any] | UVSetupConfig | None = None,
        *,
        verify_binary: bool = True,
        create_cache_dir: bool = True,
        translator: Callable[[str, str], str] | None = None,
        progress_callback: Callable[[str], None] | None = None,
    ) -> UVStateReport:
        """
        Evaluate state based on core context (os, portable/static, uv/pip, offline/online)
        and user configuration, returning the complete UVEnvDirective.
        """
        with self._lock:
            ctx = UVRuntimeContext.from_dict(context if context is not None else self._context)
            cfg = UVSetupConfig.from_dict(config if config is not None else self._config)
            self._context = ctx
            self._config = cfg

            _emit(progress_callback, UVMessageKey.LOG_EVALUATING, translator=translator)

            # 1. If package manager is PIP -> plugin is completely inactive
            if ctx.package_manager == PackageManager.PIP:
                report = UVStateReport(
                    status=UVSetupStatus.INACTIVE,
                    should_show_ui=False,
                    is_uv_active=False,
                    is_fallback_active=False,
                    custom_cache_active=False,
                    offline_active=False,
                    active_cache_dir="",
                    reason_key=UVMessageKey.STATUS_INACTIVE_PIP.value,
                    message=format_message(
                        UVMessageKey.STATUS_INACTIVE_PIP,
                        translator=translator,
                    ),
                    context=ctx,
                    config=cfg,
                    directive=UVEnvDirective(
                        set_env={},
                        unset_env=list(MANAGED_ENV_VARS),
                    ),
                )
                self._last_report = report
                return report

            # 2. Verify UV binary health; if broken -> automatic fallback to standard mode
            uv_exe = ""
            uv_ver = ""
            if verify_binary:
                if cfg.uv_binary_path:
                    uv_exe = find_uv_executable(cfg.uv_binary_path, target_os=ctx.target_os)
                elif ctx.uv_status == UVBinaryStatus.READY:
                    if ctx.uv_executable and is_executable_binary(ctx.uv_executable, ctx.target_os):
                        uv_exe = ctx.uv_executable
                    else:
                        uv_exe = find_uv_executable("", target_os=ctx.target_os)
                elif ctx.uv_status in (UVBinaryStatus.NOT_FOUND, UVBinaryStatus.ERROR):
                    uv_exe = ""
                else:
                    uv_exe = find_uv_executable("", target_os=ctx.target_os)

                if not uv_exe:
                    if not cfg.uv_binary_path and ctx.uv_status == UVBinaryStatus.ERROR:
                        err_text = format_message(
                            UVMessageKey.ERR_BINARY_EXEC_FAILED,
                            translator=translator,
                            returncode=-1,
                            error="UV binary failed host verification.",
                        )
                    else:
                        err_text = format_message(
                            UVMessageKey.ERR_BINARY_NOT_FOUND,
                            translator=translator,
                            path=cfg.uv_binary_path or "PATH",
                        )
                    report = self._build_binary_fallback_report(
                        ctx, cfg, "", "", err_text, translator
                    )
                    self._last_report = report
                    return report

                if (
                    not cfg.uv_binary_path
                    and ctx.uv_status == UVBinaryStatus.READY
                    and ctx.uv_executable == uv_exe
                    and ctx.uv_version
                ):
                    ok = True
                    uv_ver = ctx.uv_version
                    exec_err = ""
                else:
                    ok, uv_ver, exec_err = probe_uv_version(uv_exe)

                if not ok:
                    report = self._build_binary_fallback_report(
                        ctx, cfg, uv_exe, "", exec_err, translator
                    )
                    self._last_report = report
                    return report

                _emit(
                    progress_callback,
                    UVMessageKey.LOG_HEALTH_OK,
                    translator=translator,
                    version=uv_ver,
                )

            # 3. Determine offline / inline mode
            wants_offline = cfg.offline or (ctx.network_mode == NetworkMode.OFFLINE)
            set_env: dict[str, str] = {}
            unset_env: list[str] = []

            if wants_offline:
                set_env[ENV_UV_OFFLINE] = "1"
                _emit(progress_callback, UVMessageKey.LOG_OFFLINE_ENABLED, translator=translator)
            else:
                unset_env.append(ENV_UV_OFFLINE)
                _emit(progress_callback, UVMessageKey.LOG_ONLINE_ENABLED, translator=translator)

            # 4. Evaluate portable vs static guard for custom UV_CACHE_DIR
            default_cache = get_default_uv_cache_dir(ctx.target_os)

            if ctx.run_mode == RunMode.PORTABLE and not cfg.allow_portable_cache:
                unset_env.append(ENV_UV_CACHE_DIR)
                report = UVStateReport(
                    status=UVSetupStatus.PORTABLE_GUARD,
                    should_show_ui=True,
                    is_uv_active=True,
                    is_fallback_active=False,
                    custom_cache_active=False,
                    offline_active=wants_offline,
                    active_cache_dir=default_cache,
                    uv_executable=uv_exe,
                    uv_version=uv_ver,
                    reason_key=UVMessageKey.STATUS_PORTABLE_GUARD.value,
                    message=format_message(
                        UVMessageKey.STATUS_PORTABLE_GUARD,
                        translator=translator,
                    ),
                    context=ctx,
                    config=cfg,
                    directive=UVEnvDirective(set_env=set_env, unset_env=unset_env),
                )
                self._last_report = report
                return report

            # 5. Static mode (or explicitly allowed portable): validate custom cache path
            if cfg.custom_cache_enabled:
                if not cfg.cache_dir_path:
                    unset_env.append(ENV_UV_CACHE_DIR)
                    err_reason = format_message(
                        UVMessageKey.ERR_CACHE_PATH_EMPTY,
                        translator=translator,
                    )
                    report = UVStateReport(
                        status=UVSetupStatus.STANDARD_FALLBACK,
                        should_show_ui=True,
                        is_uv_active=True,
                        is_fallback_active=True,
                        custom_cache_active=False,
                        offline_active=wants_offline,
                        active_cache_dir=default_cache,
                        uv_executable=uv_exe,
                        uv_version=uv_ver,
                        reason_key=UVMessageKey.STATUS_FALLBACK_INVALID_CACHE.value,
                        message=format_message(
                            UVMessageKey.STATUS_FALLBACK_INVALID_CACHE,
                            translator=translator,
                            path="",
                            error=err_reason,
                        ),
                        context=ctx,
                        config=cfg,
                        directive=UVEnvDirective(set_env=set_env, unset_env=unset_env),
                    )
                    self._last_report = report
                    return report

                valid, resolved_cache, val_err = validate_writable_directory(
                    cfg.cache_dir_path,
                    create_if_missing=create_cache_dir,
                    target_os=ctx.target_os,
                )
                if not valid:
                    unset_env.append(ENV_UV_CACHE_DIR)
                    report = UVStateReport(
                        status=UVSetupStatus.STANDARD_FALLBACK,
                        should_show_ui=True,
                        is_uv_active=True,
                        is_fallback_active=True,
                        custom_cache_active=False,
                        offline_active=wants_offline,
                        active_cache_dir=default_cache,
                        uv_executable=uv_exe,
                        uv_version=uv_ver,
                        reason_key=UVMessageKey.STATUS_FALLBACK_INVALID_CACHE.value,
                        message=format_message(
                            UVMessageKey.STATUS_FALLBACK_INVALID_CACHE,
                            translator=translator,
                            path=cfg.cache_dir_path,
                            error=val_err,
                        ),
                        context=ctx,
                        config=cfg,
                        directive=UVEnvDirective(set_env=set_env, unset_env=unset_env),
                    )
                    self._last_report = report
                    return report

                set_env[ENV_UV_CACHE_DIR] = resolved_cache
                report = UVStateReport(
                    status=UVSetupStatus.ACTIVE,
                    should_show_ui=True,
                    is_uv_active=True,
                    is_fallback_active=False,
                    custom_cache_active=True,
                    offline_active=wants_offline,
                    active_cache_dir=resolved_cache,
                    uv_executable=uv_exe,
                    uv_version=uv_ver,
                    reason_key=UVMessageKey.STATUS_ACTIVE_CUSTOM_CACHE.value,
                    message=format_message(
                        UVMessageKey.STATUS_ACTIVE_CUSTOM_CACHE,
                        translator=translator,
                        path=resolved_cache,
                    ),
                    context=ctx,
                    config=cfg,
                    directive=UVEnvDirective(set_env=set_env, unset_env=unset_env),
                )
                self._last_report = report
                return report

            # 6. Custom cache disabled -> standard uv cache
            unset_env.append(ENV_UV_CACHE_DIR)
            report = UVStateReport(
                status=UVSetupStatus.ACTIVE,
                should_show_ui=True,
                is_uv_active=True,
                is_fallback_active=False,
                custom_cache_active=False,
                offline_active=wants_offline,
                active_cache_dir=default_cache,
                uv_executable=uv_exe,
                uv_version=uv_ver,
                reason_key=UVMessageKey.STATUS_ACTIVE_STANDARD_CACHE.value,
                message=format_message(
                    UVMessageKey.STATUS_ACTIVE_STANDARD_CACHE,
                    translator=translator,
                ),
                context=ctx,
                config=cfg,
                directive=UVEnvDirective(set_env=set_env, unset_env=unset_env),
            )
            self._last_report = report
            return report

    def reset_to_standard(
        self,
        *,
        apply_os_environ: bool = False,
        translator: Callable[[str, str], str] | None = None,
    ) -> UVStateReport:
        """Reset configuration and environment directive back to standard mode."""
        with self._lock:
            self._config = UVSetupConfig()
            directive = UVEnvDirective(set_env={}, unset_env=list(MANAGED_ENV_VARS))
            if apply_os_environ:
                directive.apply_to_mapping(os.environ)

            default_cache = get_default_uv_cache_dir(self._context.target_os)
            show_ui = self._context.package_manager == PackageManager.UV
            report = UVStateReport(
                status=UVSetupStatus.ACTIVE if show_ui else UVSetupStatus.INACTIVE,
                should_show_ui=show_ui,
                is_uv_active=show_ui,
                is_fallback_active=False,
                custom_cache_active=False,
                offline_active=False,
                active_cache_dir=default_cache if show_ui else "",
                reason_key=UVMessageKey.STATUS_RESET_STANDARD.value,
                message=format_message(
                    UVMessageKey.STATUS_RESET_STANDARD,
                    translator=translator,
                ),
                context=self._context,
                config=self._config,
                directive=directive,
            )
            self._last_report = report
            return report

    def build_subprocess_env(
        self,
        base_env: Mapping[str, str] | None = None,
        context: Mapping[str, Any] | UVRuntimeContext | None = None,
        config: Mapping[str, Any] | UVSetupConfig | None = None,
        *,
        verify_binary: bool = True,
        translator: Callable[[str, str], str] | None = None,
    ) -> dict[str, str]:
        """
        Evaluate state (or reuse passed context/config) and return a full environment
        dictionary ready for subprocess.run(..., env=...).
        """
        report = self.evaluate(
            context=context,
            config=config,
            verify_binary=verify_binary,
            translator=translator,
        )
        source_env = os.environ if base_env is None else base_env
        return report.directive.build_env(source_env)

    def apply_to_os_environ(
        self,
        context: Mapping[str, Any] | UVRuntimeContext | None = None,
        config: Mapping[str, Any] | UVSetupConfig | None = None,
        *,
        verify_binary: bool = True,
        translator: Callable[[str, str], str] | None = None,
    ) -> UVStateReport:
        """Evaluate state and apply UV_CACHE_DIR / UV_OFFLINE directly to os.environ."""
        report = self.evaluate(
            context=context,
            config=config,
            verify_binary=verify_binary,
            translator=translator,
        )
        report.directive.apply_to_mapping(os.environ)
        return report

    def _build_binary_fallback_report(
        self,
        ctx: UVRuntimeContext,
        cfg: UVSetupConfig,
        uv_exe: str,
        uv_ver: str,
        error_text: str,
        translator: Callable[[str, str], str] | None,
    ) -> UVStateReport:
        return UVStateReport(
            status=UVSetupStatus.STANDARD_FALLBACK,
            should_show_ui=True,
            is_uv_active=False,
            is_fallback_active=True,
            custom_cache_active=False,
            offline_active=False,
            active_cache_dir=get_default_uv_cache_dir(ctx.target_os),
            uv_executable=uv_exe,
            uv_version=uv_ver,
            reason_key=UVMessageKey.STATUS_FALLBACK_NO_UV.value,
            message=format_message(
                UVMessageKey.STATUS_FALLBACK_NO_UV,
                translator=translator,
                error=error_text,
            ),
            context=ctx,
            config=cfg,
            directive=UVEnvDirective(
                set_env={},
                unset_env=list(MANAGED_ENV_VARS),
            ),
        )