"""
CLI Core Bridge for miniSLM Adapter
Exposes instance singleton and convenient CLI helpers for miniSLM operations.
"""

from typing import Optional, Dict, Any, List
from miniSLM.adapter import SLMAdapter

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

