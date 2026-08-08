import os
import sys
import platform
import json
from pathlib import Path

DIAGNOSTICS_DIR = Path.home() / ".miniHDC"

def collect_diagnostics() -> dict:
    """Collects system hardware diagnostic metrics."""
    data = {
        "os": platform.system(),
        "os_release": platform.release(),
        "architecture": platform.machine(),
        "python_version": sys.version.split()[0],
        "cpu_count": os.cpu_count() or 1,
        "cuda_available": False,
        "gpu_name": None,
        "device_count": 0
    }
    try:
        import torch
        data["cuda_available"] = torch.cuda.is_available()
        if data["cuda_available"]:
            data["device_count"] = torch.cuda.device_count()
            data["gpu_name"] = torch.cuda.get_device_name(0)
    except ImportError:
        pass
        
    return data

def save_diagnostics() -> Path:
    """Saves diagnostics to ~/.miniHDC/diagnostics.json."""
    DIAGNOSTICS_DIR.mkdir(parents=True, exist_ok=True)
    out_path = DIAGNOSTICS_DIR / "diagnostics.json"
    diag = collect_diagnostics()
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(diag, f, indent=2)
    return out_path

if __name__ == "__main__":
    path = save_diagnostics()
    print(f"Hardware diagnostics saved to {path}")
