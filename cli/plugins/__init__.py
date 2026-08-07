"""miniConcierge Plugin SDK – base classes for extending the CLI."""
from __future__ import annotations
from abc import ABC, abstractmethod
from typing import Any

class BaseDiagnostic(ABC):
    """Abstract base for plugin diagnostic checks."""
    name: str = "unnamed"
    description: str = ""
    
    @abstractmethod
    def run(self) -> dict[str, Any]:
        """Execute the diagnostic. Return dict with 'subsystem', 'status', 'detail'."""
        ...

class BaseWorkerDriver(ABC):
    """Abstract base for plugin worker drivers."""
    driver_name: str = "unnamed"
    
    @abstractmethod
    def execute(self, task: dict[str, Any]) -> dict[str, Any]:
        """Execute a worker task. Return result dict."""
        ...
    
    @abstractmethod
    def health_check(self) -> bool:
        """Return True if the worker driver is healthy."""
        ...
