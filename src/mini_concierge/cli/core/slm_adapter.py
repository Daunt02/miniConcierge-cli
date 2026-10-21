"""
CLI Core Bridge for miniSLM Adapter
Exposes instance singleton and convenient CLI helpers for miniSLM operations.
"""

from typing import TYPE_CHECKING, Any, Optional

from mini_concierge.cli.core.gemma3_profile import Gemma3Profile, detect_gemma3_profile
from mini_concierge.cli.core.l1_cache import L1Cache


class _FallbackAdapter:
    def __init__(self) -> None:
        pass
    def generate_core(self, prompt: Optional[str] = None) -> dict[str, Any]:
        return {"fallback": f"core for {prompt}"}
    def generate_dossier(self, prompt: Optional[str] = None) -> dict[str, Any]:
        return {"fallback": f"dossier for {prompt}"}
    def run(self, prompt: str) -> str:
        return f"[fallback] response for {prompt}"
    def get_health(self) -> dict[str, Any]:
        return {"status": "healthy", "stats": {"corpusSize": 0}}


# The TYPE_CHECKING import gives type checkers the real SLMAdapter interface;
# at runtime the try/except below selects the real adapter or the local
# fallback, which exposes the same generate_core/generate_dossier/run/get_health
# surface used by this module.
if TYPE_CHECKING:
    from miniSLM.adapter import SLMAdapter
else:
    try:
        from miniSLM.adapter import SLMAdapter
    except ImportError:  # pragma: no cover
        SLMAdapter = _FallbackAdapter

_GLOBAL_ADAPTER: Optional[SLMAdapter] = None
_GLOBAL_PROFILE: Optional[Gemma3Profile] = None
_GLOBAL_L1_CACHE: Optional[L1Cache] = None


def get_slm_adapter(model_id: str = "gemma3-1b") -> SLMAdapter:
    global _GLOBAL_ADAPTER, _GLOBAL_PROFILE
    if _GLOBAL_ADAPTER is None:
        _GLOBAL_ADAPTER = SLMAdapter()
    if _GLOBAL_PROFILE is None:
        _GLOBAL_PROFILE = detect_gemma3_profile(model_id=model_id)
    return _GLOBAL_ADAPTER


def get_gemma3_profile(model_id: str = "gemma3-1b") -> Gemma3Profile:
    global _GLOBAL_PROFILE
    if _GLOBAL_PROFILE is None:
        get_slm_adapter(model_id=model_id)
    return _GLOBAL_PROFILE  # type: ignore[return-value]  # justified: get_slm_adapter() sets _GLOBAL_PROFILE via global side effect when None; mypy cannot see cross-function global mutation, but the post-condition holds at runtime


def get_l1_cache() -> L1Cache:
    global _GLOBAL_L1_CACHE
    if _GLOBAL_L1_CACHE is None:
        _GLOBAL_L1_CACHE = L1Cache()
    return _GLOBAL_L1_CACHE


def get_slm_health(model_id: str = "gemma3-1b") -> dict[str, Any]:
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


def generate_core(prompt: Optional[str] = None) -> dict[str, Any]:
    return get_slm_adapter().generate_core(prompt=prompt)

def generate_dossier(prompt: Optional[str] = None) -> dict[str, Any]:
    return get_slm_adapter().generate_dossier(prompt=prompt)

