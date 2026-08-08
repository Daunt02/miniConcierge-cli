"""
CLI Core Bridge for miniSLM Adapter
Exposes instance singleton and convenient CLI helpers for miniSLM operations.
"""

from typing import Optional, Dict, Any, List
try:
    from miniSLM.adapter import SLMAdapter
except ImportError:  # pragma: no cover
    SLMAdapter = None  # type: ignore[assignment]
    class _FallbackAdapter:
        def __init__(self):
            pass
        def generate_core(self, prompt: str | None = None):
            return {"fallback": f"core for {prompt}"}
        def generate_dossier(self, prompt: str | None = None):
            return {"fallback": f"dossier for {prompt}"}
        def run(self, prompt: str) -> str:
            return f"[fallback] response for {prompt}"
    SLMAdapter = _FallbackAdapter

_GLOBAL_ADAPTER: Optional[SLMAdapter] = None

def get_slm_adapter() -> SLMAdapter:
    global _GLOBAL_ADAPTER
    if _GLOBAL_ADAPTER is None:
        _GLOBAL_ADAPTER = SLMAdapter()
    return _GLOBAL_ADAPTER

def generate_core(prompt: Optional[str] = None) -> Dict[str, Any]:
    return get_slm_adapter().generate_core(prompt=prompt)

def generate_dossier(prompt: Optional[str] = None) -> Dict[str, Any]:
    return get_slm_adapter().generate_dossier(prompt=prompt)

