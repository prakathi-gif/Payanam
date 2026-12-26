"""Paths and settings. Real environment variables win over .env."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data"


def setting(name: str, default: str = "") -> str:
    if name in os.environ:
        return os.environ[name]
    env_file = ROOT / ".env"
    if env_file.exists():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            key, sep, value = line.partition("=")
            if sep and key.strip() == name:
                return value.strip().strip("\"'")
    return default


def public() -> bool:
    """True on a website that strangers can open. Then everyone sees only their own trips."""
    return setting("PUBLIC", "off").lower() == "on"


def mode() -> str:
    value = setting("MODE", "replay").lower()
    if value not in ("live", "replay"):
        raise ValueError("MODE must be 'live' or 'replay'")
    return value
