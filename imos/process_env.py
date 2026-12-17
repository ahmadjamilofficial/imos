from __future__ import annotations

import os
import re
from typing import Any


_SAFE_ENVIRONMENT_KEYS = {
    "PATH", "SYSTEMROOT", "WINDIR", "PATHEXT", "COMSPEC", "TEMP", "TMP",
    "HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "PROGRAMFILES",
    "PROGRAMFILES(X86)", "USER", "LOGNAME", "SHELL", "TMPDIR", "LANG",
    "LC_ALL", "LC_CTYPE", "DISPLAY", "WAYLAND_DISPLAY", "XDG_RUNTIME_DIR",
    "DBUS_SESSION_BUS_ADDRESS", "SSL_CERT_FILE", "SSL_CERT_DIR",
    "VIRTUAL_ENV", "CONDA_PREFIX",
}


def build_child_environment(references: dict[str, Any] | None = None) -> dict[str, str]:
    """Build a minimal child-process environment; secrets are passed only by explicit env references."""
    environment = {
        key: value
        for key, value in os.environ.items()
        if key.upper() in _SAFE_ENVIRONMENT_KEYS
    }
    for child_name, env_name in (references or {}).items():
        child_key = str(child_name).strip()
        reference = str(env_name).strip()
        if not re.fullmatch(r"[A-Z_][A-Z0-9_]{0,127}", reference):
            raise ValueError("Child-process secrets must be referenced by environment-variable name.")
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,127}", child_key):
            raise ValueError("Invalid child environment variable name.")
        value = os.environ.get(reference)
        if value:
            environment[child_key] = value
    return environment
