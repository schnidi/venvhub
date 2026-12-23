import os
import shlex
from typing import Any, Callable

from .enums import OSVCommand, OSVFormat, OSVVerbosity, TargetOS
from .exceptions import OSVBinaryNotFoundError, OSVCommandError
from .messages import OSVMessageKey
from .platform_utils import is_executable_binary, is_windows, resolve_os


class OSVCommandDispatcher:
    """Builds CLI argument lists for the osv-scanner binary across platforms."""

    def __init__(self, binary_path: str, target_os: TargetOS | str | None = None):
        self.target_os = resolve_os(target_os)

        if not is_executable_binary(binary_path, self.target_os):
            raise OSVBinaryNotFoundError(binary_path)

        self.binary_path = os.path.abspath(binary_path)

        self._commands: dict[str, Callable[..., list[str]]] = {
            OSVCommand.SCAN_REQUIREMENTS.value: self._build_scan_requirements,
            OSVCommand.SCAN_LOCKFILE.value: self._build_scan_lockfile,
            OSVCommand.SCAN_DIR.value: self._build_scan_dir,
            OSVCommand.VERSION.value: self._build_version,
        }

    def _build_base_flags(
        self,
        offline: bool = True,
        output_format: OSVFormat | str = OSVFormat.JSON,
        verbosity: OSVVerbosity | str | None = None,
        config_path: str = "",
        all_packages: bool = False,
    ) -> list[str]:
        flags = [self.binary_path]

        if offline:
            flags.append("--offline")

        fmt_val = output_format.value if isinstance(output_format, OSVFormat) else str(output_format)
        flags.append(f"--format={fmt_val}")

        if verbosity:
            verb_val = verbosity.value if isinstance(verbosity, OSVVerbosity) else str(verbosity)
            flags.append(f"--verbosity={verb_val}")

        if config_path and os.path.isfile(config_path):
            flags.extend(["--config", os.path.abspath(config_path)])

        if all_packages:
            flags.append("--all-packages")

        return flags

    def _require_param(self, kwargs: dict[str, Any], param: str, cmd: OSVCommand) -> str:
        value = str(kwargs.get(param, "")).strip()
        if not value:
            raise OSVCommandError(
                OSVMessageKey.ERR_MISSING_PARAM,
                param=param,
                command=cmd.value,
            )
        return os.path.abspath(value)

    def _build_scan_requirements(self, **kwargs: Any) -> list[str]:
        file_path = self._require_param(kwargs, "file_path", OSVCommand.SCAN_REQUIREMENTS)
        base = self._build_base_flags(
            offline=kwargs.get("offline", True),
            output_format=kwargs.get("format", OSVFormat.JSON),
            verbosity=kwargs.get("verbosity"),
            config_path=kwargs.get("config_path", ""),
            all_packages=kwargs.get("all_packages", False),
        )
        base.extend(["-r", file_path])
        return base

    def _build_scan_lockfile(self, **kwargs: Any) -> list[str]:
        lock_path = self._require_param(kwargs, "lock_path", OSVCommand.SCAN_LOCKFILE)
        base = self._build_base_flags(
            offline=kwargs.get("offline", True),
            output_format=kwargs.get("format", OSVFormat.JSON),
            verbosity=kwargs.get("verbosity"),
            config_path=kwargs.get("config_path", ""),
            all_packages=kwargs.get("all_packages", False),
        )
        base.extend(["-L", lock_path])
        return base

    def _build_scan_dir(self, **kwargs: Any) -> list[str]:
        dir_path = self._require_param(kwargs, "dir_path", OSVCommand.SCAN_DIR)
        base = self._build_base_flags(
            offline=kwargs.get("offline", True),
            output_format=kwargs.get("format", OSVFormat.JSON),
            verbosity=kwargs.get("verbosity"),
            config_path=kwargs.get("config_path", ""),
            all_packages=kwargs.get("all_packages", False),
        )
        base.extend(["-D", dir_path])
        return base

    def _build_version(self, **kwargs: Any) -> list[str]:
        return [self.binary_path, "--version"]

    def get(self, command: OSVCommand | str, **kwargs: Any) -> list[str]:
        """Build and return the argument list for the given command."""
        cmd_key = command.value if isinstance(command, OSVCommand) else str(command)

        if cmd_key not in self._commands:
            raise OSVCommandError(OSVMessageKey.ERR_INVALID_COMMAND, command=cmd_key)

        extra_args = str(kwargs.pop("extra_args", "")).strip()
        cmd = self._commands[cmd_key](**kwargs)

        if extra_args:
            win_mode = is_windows(self.target_os)
            tokens = shlex.split(extra_args, posix=not win_mode)
            if win_mode:
                cmd.extend(t.strip('"') for t in tokens)
            else:
                cmd.extend(tokens)

        return cmd