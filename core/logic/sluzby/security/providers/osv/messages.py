from enum import Enum
from typing import Any, Callable


class OSVMessageKey(str, Enum):
    """Unified translation keys for pyosvscan errors and status logs."""

    # Online API errors
    ERR_API_STATUS = "osv_err_api_status"
    ERR_RESPONSE_MISMATCH = "osv_err_response_mismatch"
    ERR_TIMEOUT = "osv_err_timeout"
    ERR_CONNECTION = "osv_err_connection"
    ERR_UNEXPECTED = "osv_err_unexpected"

    # Offline / CLI errors
    ERR_BINARY_NOT_FOUND = "osv_err_binary_not_found"
    ERR_DB_NOT_FOUND = "osv_err_db_not_found"
    ERR_INVALID_COMMAND = "osv_err_invalid_command"
    ERR_MISSING_PARAM = "osv_err_missing_param"
    ERR_CLI_FAILED = "osv_err_cli_failed"
    ERR_INVALID_JSON = "osv_err_invalid_json"
    ERR_OFFLINE_EXEC = "osv_err_offline_exec"

    # Input / Environment errors
    ERR_VENV_NOT_FOUND = "osv_err_venv_not_found"
    ERR_FILE_NOT_FOUND = "osv_err_file_not_found"
    ERR_NO_PACKAGES = "osv_err_no_packages"

    # Progress / Status logs
    LOG_LOADING_PACKAGES = "osv_log_loading_packages"
    LOG_SENDING = "osv_log_sending"
    LOG_OFFLINE_START = "osv_log_offline_start"
    LOG_DONE = "osv_log_done"


DEFAULT_MESSAGES: dict[OSVMessageKey, str] = {
    # Online API errors
    OSVMessageKey.ERR_API_STATUS: "OSV.dev API returned status code: {status_code}",
    OSVMessageKey.ERR_RESPONSE_MISMATCH: "Response count mismatch from OSV.dev API.",
    OSVMessageKey.ERR_TIMEOUT: "Request to OSV.dev timed out.",
    OSVMessageKey.ERR_CONNECTION: "Failed to connect to OSV.dev. Please check your internet connection.",
    OSVMessageKey.ERR_UNEXPECTED: "Unexpected communication error: {error}",

    # Offline / CLI errors
    OSVMessageKey.ERR_BINARY_NOT_FOUND: "OSV-Scanner executable not found at: '{path}'",
    OSVMessageKey.ERR_DB_NOT_FOUND: "Offline database archive 'all.zip' was not found in: '{path}'",
    OSVMessageKey.ERR_INVALID_COMMAND: "Unknown OSV-Scanner command: '{command}'",
    OSVMessageKey.ERR_MISSING_PARAM: "Missing required parameter '{param}' for command '{command}'.",
    OSVMessageKey.ERR_CLI_FAILED: "OSV-Scanner failed with exit code {returncode}: {error}",
    OSVMessageKey.ERR_INVALID_JSON: "Failed to parse JSON output from OSV-Scanner: {error}",
    OSVMessageKey.ERR_OFFLINE_EXEC: "Error while running offline audit: {error}",

    # Input / Environment errors
    OSVMessageKey.ERR_VENV_NOT_FOUND: "Virtual environment path does not exist: '{path}'",
    OSVMessageKey.ERR_FILE_NOT_FOUND: "Target file does not exist: '{path}'",
    OSVMessageKey.ERR_NO_PACKAGES: "No packages found to audit.",

    # Progress / Status logs
    OSVMessageKey.LOG_LOADING_PACKAGES: "Loading installed packages from environment...",
    OSVMessageKey.LOG_SENDING: "Sending {count} packages to OSV.dev API...",
    OSVMessageKey.LOG_OFFLINE_START: "Starting local offline audit ({count} packages)...",
    OSVMessageKey.LOG_DONE: "Vulnerability scan completed.",
}


def format_message(
    key: OSVMessageKey | str,
    translator: Callable[[str, str], str] | None = None,
    **kwargs: Any,
) -> str:
    """
    Resolve and format a message by key.
    If an external translator(key, default_text) is provided (e.g. LanguageBridge.translate),
    it is used to localize the template before formatting.
    """
    key_str = key.value if isinstance(key, OSVMessageKey) else str(key)
    default_text = DEFAULT_MESSAGES.get(key_str, key_str)  # type: ignore[arg-type]
    template = translator(key_str, default_text) if translator else default_text

    if not kwargs:
        return template

    try:
        return template.format(**kwargs)
    except (KeyError, IndexError, ValueError):
        try:
            return default_text.format(**kwargs)
        except (KeyError, IndexError, ValueError):
            return default_text