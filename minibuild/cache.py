import os
import json
import platform
from pathlib import Path

DEFAULT_CACHE_DIR = Path.home() / ".miniBuild" / "cache"

class BinaryCache:
    """Cross-platform binary artifact caching engine."""

    def __init__(self, cache_dir: str | Path | None = None):
        self.cache_dir = Path(cache_dir) if cache_dir else DEFAULT_CACHE_DIR
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.platform_key = f"{platform.system().lower()}_{platform.machine().lower()}"

    def _get_entry_path(self, key: str) -> Path:
        return self.cache_dir / f"{key}_{self.platform_key}.json"

    def get(self, key: str) -> str | None:
        path = self._get_entry_path(key)
        if not path.exists():
            return None
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
            return data.get("artifact")

    def put(self, key: str, artifact: str) -> None:
        path = self._get_entry_path(key)
        data = {
            "key": key,
            "platform": self.platform_key,
            "artifact": artifact
        }
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
