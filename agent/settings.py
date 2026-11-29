"""Load agent/config.yaml with ${VAR:-default} environment interpolation."""
from __future__ import annotations

import os
import re
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[1]
CONFIG_PATH = Path(os.getenv("GIGBID_CONFIG", ROOT / "agent" / "config.yaml"))
_VAR = re.compile(r"\$\{([A-Z0-9_]+)(?::-([^}]*))?\}")


def _interp(text: str) -> str:
    return _VAR.sub(lambda m: os.getenv(m.group(1), m.group(2) or ""), text)


@lru_cache(maxsize=1)
def config() -> dict[str, Any]:
    return yaml.safe_load(_interp(CONFIG_PATH.read_text()))


def reload() -> dict[str, Any]:
    config.cache_clear()
    return config()


def get(path: str, default: Any = None) -> Any:
    cur: Any = config()
    for part in path.split("."):
        if not isinstance(cur, dict) or part not in cur:
            return default
        cur = cur[part]
    return cur


def node_model(node: str) -> dict[str, Any]:
    """Model settings for a node in the active profile: default merged with node override."""
    prof = config()["profiles"][config()["profile"]]
    return {**prof["default"], **(prof.get("nodes") or {}).get(node, {})}


def fallback_model() -> dict[str, Any]:
    return config()["profiles"][config()["profile"]]["fallback"]
