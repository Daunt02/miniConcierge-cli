import hashlib
import json
from pathlib import Path
from minibuild.cache import BinaryCache

class IncrementalBuilder:
    """Build engine supporting SHA256-based incremental compilation."""

    def __init__(self, source_dir: str | Path, cache_dir: str | Path | None = None):
        self.source_dir = Path(source_dir)
        self.cache = BinaryCache(cache_dir=cache_dir)

    def _compute_hash(self, file_path: Path) -> str:
        hasher = hashlib.sha256()
        with open(file_path, "rb") as f:
            while chunk := f.read(8192):
                hasher.update(chunk)
        return hasher.hexdigest()

    def build_file(self, file_path: str | Path) -> dict:
        path = Path(file_path)
        file_hash = self._compute_hash(path)
        cached_build = self.cache.get(file_hash)
        if cached_build:
            return {"status": "skipped", "reason": "cache_hit", "hash": file_hash, "output": cached_build}
        
        # Simulate compilation step
        artifact = f"compiled_{path.name}.bin"
        self.cache.put(file_hash, artifact)
        return {"status": "compiled", "hash": file_hash, "output": artifact}
