from typing import Callable, Any, Dict

class FlakyTestDetector:
    """Flaky test detector running statistical repeat iterations."""

    def __init__(self, iterations: int = 5):
        self.iterations = iterations

    def analyze_test(self, test_func: Callable[[], Any]) -> Dict[str, Any]:
        passes = 0
        failures = 0
        errors = []

        for i in range(self.iterations):
            try:
                test_func()
                passes += 1
            except Exception as e:
                failures += 1
                errors.append(str(e))

        is_flaky = (passes > 0 and failures > 0)
        return {
            "test_name": test_func.__name__,
            "iterations": self.iterations,
            "passes": passes,
            "failures": failures,
            "is_flaky": is_flaky,
            "errors": errors
        }
