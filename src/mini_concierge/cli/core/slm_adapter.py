"""
CLI Core Bridge for miniSLM Adapter.

Exposes the miniSLM backend when one is actually loaded. There is no canned
fallback: with no model backend, every operation reports UNAVAILABLE instead
of fabricating generations, health, or latency figures.
"""

from typing import Optional, Dict, Any

from mini_concierge.cli.core.gemma3_profile import Gemma3Profile, detect_gemma3_profile

try:
    from miniSLM.adapter import SLMAdapter
except ImportError:  # pragma: no cover - no miniSLM package in this repo
    SLMAdapter = None  # type: ignore[assignment]


class SLMUnavailableError(RuntimeError):
    """Raised when no miniSLM model backend is loaded."""


def _backend_loaded() -> bool:
    return SLMAdapter is not None


def get_slm_adapter(model_id: str = "gemma3-1b"):
    """Return the live miniSLM adapter.

    ``model_id`` is a request label used for profile reporting; the returned
    adapter is the actually loaded local backend (see ``get_slm_health`` for
    the loaded-vs-requested distinction).

    Raises:
        SLMUnavailableError: No model backend is loaded. Callers must
            surface UNAVAILABLE, never synthesize a response.
    """
    if not _backend_loaded():
        raise SLMUnavailableError(
            f"miniSLM backend unavailable for model '{model_id}': "
            "the miniSLM package is not installed and no model is loaded."
        )
    return SLMAdapter()  # type: ignore[operator]


def get_gemma3_profile(model_id: str = "gemma3-1b") -> Gemma3Profile:
    """Return the Gemma3 profile for ``model_id``.

    ``runtime="gemma3"`` is reported only when a backend is actually loaded;
    otherwise the profile honestly reports ``runtime="unknown"``.
    """
    return detect_gemma3_profile(model_id=model_id, loaded=_backend_loaded())


def get_slm_health(model_id: str = "gemma3-1b") -> Dict[str, Any]:
    """Return a truthful health report for the requested model.

    With no loaded backend the report is ``status: unavailable`` -- never a
    fabricated ``runtime=gemma3`` or ``healthy`` claim. With a backend, the
    report reflects the ACTUALLY LOADED model (``loaded_model`` /
    ``runtime``), which may differ from the requested ``model_id``.
    """
    if not _backend_loaded():
        return {
            "status": "unavailable",
            "backend": "none",
            "runtime": "unknown",
            "model_id": model_id,
            "loaded_model": "",
            "context_window": 0,
            "model_file_hash": "",
            "detail": "miniSLM package not installed; no model loaded.",
        }
    adapter = get_slm_adapter(model_id=model_id)
    base = adapter.get_health()
    stats = base.get("stats", {}) if isinstance(base, dict) else {}
    loaded_model = str(stats.get("modelVersion", "")) if isinstance(stats, dict) else ""
    # The Gemma3 profile applies only when the loaded model actually is Gemma3;
    # the id string alone never establishes the runtime (MC-ADP-010).
    is_gemma3 = "gemma" in loaded_model.lower()
    profile = detect_gemma3_profile(model_id=model_id, loaded=is_gemma3)
    base["status"] = "available"
    base["backend"] = "minislm"
    base["runtime"] = loaded_model or "minislm"
    base["model_id"] = model_id
    base["loaded_model"] = loaded_model
    base["context_window"] = profile.context_window if is_gemma3 else 0
    base["model_file_hash"] = profile.model_file_hash
    return base


def generate_core(prompt: Optional[str] = None) -> Dict[str, Any]:
    return get_slm_adapter().generate_core(prompt=prompt)


def generate_dossier(prompt: Optional[str] = None) -> Dict[str, Any]:
    return get_slm_adapter().generate_dossier(prompt=prompt)
