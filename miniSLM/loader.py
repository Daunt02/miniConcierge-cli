from hdc.diagnostics import collect_diagnostics

class MiniSLMLoader:
    """Loader module for miniSLM models with GPU fallback detection."""

    def __init__(self, force_cpu: bool = False):
        self.force_cpu = force_cpu
        self.device = self._determine_device()

    def _determine_device(self) -> str:
        if self.force_cpu:
            return "cpu"
        diag = collect_diagnostics()
        if diag.get("cuda_available"):
            return "cuda"
        return "cpu"

    def load_model(self, model_name: str) -> dict:
        """Simulates loading a model onto the selected device."""
        return {
            "model_name": model_name,
            "device": self.device,
            "status": "loaded"
        }
