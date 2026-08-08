import os
import concurrent.futures
from typing import Callable, List, Dict, Any

class ParallelExecutor:
    """Resource-aware parallel test executor pool."""

    def __init__(self, max_workers: int | None = None):
        self.max_workers = max_workers or max(1, (os.cpu_count() or 2) - 1)

    def run_tests(self, test_funcs: List[Callable[[], Any]]) -> List[Dict[str, Any]]:
        results = []
        with concurrent.futures.ThreadPoolExecutor(max_workers=self.max_workers) as executor:
            future_to_test = {executor.submit(tf): tf.__name__ for tf in test_funcs}
            for future in concurrent.futures.as_completed(future_to_test):
                name = future_to_test[future]
                try:
                    res = future.result()
                    results.append({"name": name, "status": "passed", "output": res})
                except Exception as exc:
                    results.append({"name": name, "status": "failed", "error": str(exc)})
        return results
