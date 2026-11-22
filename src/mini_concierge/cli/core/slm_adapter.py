"""
CLI Core Bridge for miniSLM Adapter
Exposes instance singleton and convenient CLI helpers for miniSLM operations.
"""

from typing import Any, Dict, Optional

from mini_concierge.cli.core.gemma3_profile import Gemma3Profile, detect_gemma3_profile
from mini_concierge.cli.core.l1_cache import L1Cache

try:
    from miniSLM.adapter import SLMAdapter
except ImportError:  # pragma: no cover
    SLMAdapter = None  # type: ignore[assignment]
    class _FallbackAdapter:
        def __init__(self, tenant: Optional[str] = None, **kwargs: Any):
            # D-006-1: the bridge passes tenant="cli"; the fallback
            # accepts (and ignores) it so the fallback path keeps working.
            pass
        def generate_core(self, prompt: str | None = None):
            return {"fallback": f"core for {prompt}"}
        def generate_dossier(self, prompt: str | None = None):
            return {"fallback": f"dossier for {prompt}"}
        def run(self, prompt: str) -> str:
            return f"[fallback] response for {prompt}"
        def get_health(self) -> Dict[str, Any]:
            return {"status": "healthy", "stats": {"corpusSize": 0}}
    SLMAdapter = _FallbackAdapter

_GLOBAL_ADAPTER: Optional[SLMAdapter] = None
_GLOBAL_PROFILE: Optional[Gemma3Profile] = None
_GLOBAL_L1_CACHE: Optional[L1Cache] = None


def get_slm_adapter(model_id: str = "gemma3-1b") -> SLMAdapter:
    global _GLOBAL_ADAPTER, _GLOBAL_PROFILE
    if _GLOBAL_ADAPTER is None:
        # D-006-1 (MINIHDC-HARDEN-006, contract 4.0): the CLI bridge is
        # tenant "cli". The bridge serves civ.py, run.py, slm.py,
        # orchestrator.py, matrix_engine.py, and minibuild.py.
        _GLOBAL_ADAPTER = SLMAdapter(tenant="cli")
    if _GLOBAL_PROFILE is None:
        _GLOBAL_PROFILE = detect_gemma3_profile(model_id=model_id)
    return _GLOBAL_ADAPTER


def get_gemma3_profile(model_id: str = "gemma3-1b") -> Gemma3Profile:
    global _GLOBAL_PROFILE
    if _GLOBAL_PROFILE is None:
        get_slm_adapter(model_id=model_id)
    return _GLOBAL_PROFILE  # type: ignore[return-value]


def get_l1_cache() -> L1Cache:
    global _GLOBAL_L1_CACHE
    if _GLOBAL_L1_CACHE is None:
        _GLOBAL_L1_CACHE = L1Cache()
    return _GLOBAL_L1_CACHE


def get_slm_health(model_id: str = "gemma3-1b") -> Dict[str, Any]:
    """Return a hardened health report including the Gemma3 runtime profile.

    v2.36.2 (A1): ``slm health`` must report ``runtime=gemma3`` and the exact
    ``context_window`` matching the model file.
    """
    adapter = get_slm_adapter(model_id=model_id)
    profile = get_gemma3_profile(model_id=model_id)
    base = adapter.get_health()
    base["runtime"] = profile.runtime
    base["context_window"] = profile.context_window
    base["model_id"] = profile.model_id
    base["model_file_hash"] = profile.model_file_hash
    return base


def generate_core(prompt: Optional[str] = None) -> Dict[str, Any]:
    return get_slm_adapter().generate_core(prompt=prompt)

def generate_dossier(prompt: Optional[str] = None) -> Dict[str, Any]:
    return get_slm_adapter().generate_dossier(prompt=prompt)

