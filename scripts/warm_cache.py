import sys
from pathlib import Path
from minibuild.cache import BinaryCache

def warm_cache(targets: list[str]) -> None:
    """Pre-populates binary cache entries for requested target modules."""
    cache = BinaryCache()
    for target in targets:
        dummy_hash = f"warm_{target}_hash"
        cache.put(dummy_hash, f"prebuilt_{target}.bin")
        print(f"Pre-warmed cache entry for {target}")

if __name__ == "__main__":
    targets = sys.argv[1:] if len(sys.argv) > 1 else ["core", "telemetry", "hdc"]
    warm_cache(targets)
