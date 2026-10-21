"""Config loader with env-var overlay and multi-profile support."""
from __future__ import annotations
import os
import re
import sys
import warnings
from pathlib import Path
from typing import Any

from mini_concierge.cli.core.exceptions import ConfigError

# Use tomllib or tomli fallback for older Python versions
if sys.version_info >= (3, 11):
    import tomllib
else:
    try:
        import tomli as tomllib
    except ImportError:
        # Fallback when neither stdlib tomllib nor the tomli package is importable.
    # load_config warns (rather than silently ignoring the file) when a
    # config file exists but cannot be parsed.
        tomllib = None  # type: ignore

DEFAULT_CONFIG_PATH = Path("miniconcierge.toml")

_ENV_VAR_MAP: dict[str, str] = {
    "max_workers": "MINICONCIERGE_MAX_WORKERS",
    "log_level": "MINICONCIERGE_LOG_LEVEL",
    "sandbox_timeout": "MINICONCIERGE_SANDBOX_TIMEOUT",
    "telemetry_enabled": "MINICONCIERGE_TELEMETRY",
}

# Deprecated aliases — emit a DeprecationWarning for one release cycle so
# operators who set the old misspelled names are notified.
_LEGACY_ENV_VAR_MAP: dict[str, str] = {
    "max_workers": "MINICONCIERE_MAX_WORKERS",
    "log_level": "MINICONCIERE_LOG_LEVEL",
    "sandbox_timeout": "MINICONCIERE_SANDBOX_TIMEOUT",
    "telemetry_enabled": "MINICONCIERE_TELEMETRY",
}

# SECRET_PATTERN has been moved down with word boundaries to avoid partial matching (e.g. matching 'non_secret')

def load_config(config_path: Path | None = None) -> dict[str, Any]:
    """Load TOML config and apply env-var overlays. Returns a dict."""
    path = config_path or DEFAULT_CONFIG_PATH
    config: dict[str, Any] = {}
    
    if path.exists() and tomllib is not None:
        try:
            with open(path, "rb") as f:
                config = tomllib.load(f)
        except Exception as exc:
            warnings.warn(
                f"Failed to parse {path}: {exc}. Falling back to defaults.",
                RuntimeWarning,
                stacklevel=2,
            )
            # In strict mode, raise instead of silently using defaults
            if os.environ.get("MINICONCIERGE_STRICT_CONFIG", "").lower() in ("1", "true"):
                raise ConfigError(f"TOML parse error in {path}: {exc}") from exc
    elif path.exists():
        # No TOML parser available: do NOT silently ignore a present config file.
        warnings.warn(
            f"Config file {path} exists but no TOML parser is available "
            "(Python < 3.11 and tomli not installed). Falling back to defaults.",
            RuntimeWarning,
            stacklevel=2,
        )

    # Ensure sections exist
    if "worker_pool" not in config:
        config["worker_pool"] = {}
    if "logging" not in config:
        config["logging"] = {}
    if "sandbox" not in config:
        config["sandbox"] = {}
    if "telemetry" not in config:
        config["telemetry"] = {}
    if "vault" not in config:
        config["vault"] = {}

    # Load encrypted vault overlay
    from mini_concierge.cli.core.vault_encryption import load_vault, DEFAULT_VAULT_PATH
    try:
        vault_data = load_vault(DEFAULT_VAULT_PATH)
        if vault_data:
            config["vault"].update(vault_data)
            # Overlay specific configuration keys
            for k, v in vault_data.items():
                if k == "max_workers":
                    config["worker_pool"]["max_workers"] = int(v)
                elif k == "sandbox_timeout":
                    config["sandbox"]["timeout"] = int(v)
                elif k == "log_level":
                    config["logging"]["log_level"] = v
                elif k == "telemetry_enabled":
                    config["telemetry"]["enabled"] = str(v).lower() in ("1", "true", "yes")
    except Exception:
        pass

    # Warn on legacy misspelled env-var names and set overlay fallback
    for key, legacy_var in _LEGACY_ENV_VAR_MAP.items():
        if legacy_var in os.environ:
            correct_var = _ENV_VAR_MAP[key]
            warnings.warn(
                f"Env-var {legacy_var!r} is deprecated and will be removed in the next release. "
                f"Rename it to {correct_var!r}.",
                DeprecationWarning,
                stacklevel=2,
            )

    # Apply env overlays
    for key, env_var in _ENV_VAR_MAP.items():
        val = None
        if env_var in os.environ:
            val = os.environ[env_var]
        else:
            legacy_var = _LEGACY_ENV_VAR_MAP.get(key)
            if legacy_var and legacy_var in os.environ:
                val = os.environ[legacy_var]

        if val is not None:
            if key == "max_workers":
                try:
                    config["worker_pool"]["max_workers"] = int(val)
                except ValueError:
                    pass
            elif key == "log_level":
                config["logging"]["log_level"] = val
            elif key == "sandbox_timeout":
                try:
                    config["sandbox"]["timeout"] = int(val)
                except ValueError:
                    pass
            elif key == "telemetry_enabled":
                config["telemetry"]["enabled"] = val.lower() in ("1", "true", "yes")

    return config

SECRET_PATTERN = re.compile(r'\b(key|token|secret|password|api_key|auth)\b', re.IGNORECASE)

def redact_config(config: dict[str, Any]) -> dict[str, Any]:
    """Return a copy of config with secret values replaced by '[REDACTED]'."""
    redacted: dict[str, Any] = {}
    for k, v in config.items():
        if isinstance(v, dict):
            redacted[k] = redact_config(v)
        elif isinstance(v, str) and SECRET_PATTERN.search(k):
            redacted[k] = "[REDACTED]"
        else:
            redacted[k] = v
    return redacted

def get_config_value(key: str, config: dict[str, Any] | None = None, default: Any = None) -> Any:
    """Get a config value, with env-var override taking priority."""
    env_var = _ENV_VAR_MAP.get(key)
    val = None
    if env_var and env_var in os.environ:
        val = os.environ[env_var]
    else:
        legacy_var = _LEGACY_ENV_VAR_MAP.get(key)
        if legacy_var and legacy_var in os.environ:
            val = os.environ[legacy_var]

    if val is not None:
        if key in ("max_workers", "sandbox_timeout"):
            try:
                return int(val)
            except ValueError:
                pass
        elif key == "telemetry_enabled":
            return val.lower() in ("1", "true", "yes")
        return val

    if config is not None:
        # Traverse expected namespaces
        for section in ("worker_pool", "logging", "sandbox", "telemetry", "vault"):
            if section in config and isinstance(config[section], dict) and key in config[section]:
                return config[section][key]
        if key in config:
            return config[key]

    return default

