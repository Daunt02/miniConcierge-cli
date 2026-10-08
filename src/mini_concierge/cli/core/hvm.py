import builtins
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Optional, Union

# Optional subprocess sandbox runner
from mini_concierge.cli.core import hvm_engine
from mini_concierge.cli.core.drift_point import DriftCategory, DriftPoint, classify_drift


class HolographicVirtualMachine:
    """
    The HVM provides an isolated execution context for WORM-sealed TUBz plugins.
    It intercepts file I/O operations to prevent host state corruption.

    v2.36 (UM-2.36-ΔDeterminism): state drift interception now aligns to typed
    DriftPoint categories (DOM/CONTENT/ORDER/TOOL/MEMORY) rather than an opaque
    integer counter.
    """
    def __init__(self) -> None:
        self.virtual_fs: dict[str, str] = {}
        self._original_open = builtins.open
        self.state_drifts = 0
        self.drift_points: list[DriftPoint] = []

    def _hvm_open(self, file: Any, mode: str = 'r', *args: Any, **kwargs: Any) -> Any:
        """
        Intercepts file open calls.
        If mode is 'w' or 'a', redirects to holographic virtual filesystem.
        """
        file_path = str(file)
        if 'w' in mode or 'a' in mode or '+' in mode:
            self.state_drifts += 1
            # Return a string IO like object mapped to our virtual_fs
            import io
            class HolographicFile(io.StringIO):
                def __init__(self, hvm_ref: "HolographicVirtualMachine", path: str) -> None:
                    super().__init__()
                    self.hvm_ref = hvm_ref
                    self.path = path

                def close(self) -> None:
                    self.hvm_ref._record_drift(self.path, self.getvalue())
                    self.hvm_ref.virtual_fs[self.path] = self.getvalue()
                    super().close()

            return HolographicFile(self, file_path)
        else:
            # For read, first check virtual fs
            if file_path in self.virtual_fs:
                import io
                return io.StringIO(self.virtual_fs[file_path])
            # Fallback to real read
            return self._original_open(file, mode, *args, **kwargs)

    def _record_drift(self, path: str, content: str) -> None:
        """Classify a TUB write into a typed DriftPoint (MEMORY/DOM/TOOL/CONTENT)."""
        dp = classify_drift(
            expected=None,
            actual=content,
            artifact_path=path,
            event_seq=None,
        )
        # Re-derive category by path heuristics for HVM writes.
        path_l = path.lower()
        if any(t in path_l for t in (".html", ".htm", "/dom/")):
            dp.category = DriftCategory.DOM
        elif any(t in path_l for t in ("memory", "mem_", "tub_")):
            dp.category = DriftCategory.MEMORY
        elif any(t in path_l for t in ("tool", "hvm_", "sandbox", ".py")):
            dp.category = DriftCategory.TOOL
        else:
            dp.category = DriftCategory.CONTENT
        self.drift_points.append(dp)

    @contextmanager
    def execution_context(self) -> Iterator["HolographicVirtualMachine"]:
        """
        Context manager that binds the HVM interception hooks.
        """
        try:
            builtins.open = self._hvm_open
            yield self
        finally:
            builtins.open = self._original_open

    def execute_plugin(self, entrypoint_code: str, context_globals: Optional[dict[str, Any]] = None) -> Union[str, dict[str, Any]]:
        """
        Executes raw Python code within the HVM context.
        """
        # New safer execution options:
        # - By default, run code in a subprocess sandbox via `hvm_engine.execute_sandboxed`
        # - If `context_globals` includes `__inproc__=True`, run in-process with restricted builtins
        inproc = False
        timeout = None
        if context_globals and isinstance(context_globals, dict):
            inproc = context_globals.pop("__inproc__", False)
            timeout = context_globals.pop("__timeout__", None)

        if not inproc:
            # Write entrypoint to a temp file and invoke the subprocess sandbox
            import tempfile
            with tempfile.TemporaryDirectory() as td:
                script_path = Path(td) / "hvm_payload.py"
                script_path.write_text(entrypoint_code, encoding="utf-8")
                # Use default timeout if not provided
                t = int(timeout) if timeout else 10
                run_id = hvm_engine.execute_sandboxed(str(script_path), timeout=t)
                return run_id

        # In-process execution (restricted)
        # Build a minimal safe builtins mapping
        safe_builtins = {
            'print': builtins.print,
            'len': builtins.len,
            'range': builtins.range,
            'str': builtins.str,
            'int': builtins.int,
            'float': builtins.float,
            'bool': builtins.bool,
            'dict': builtins.dict,
            'list': builtins.list,
            'enumerate': builtins.enumerate,
            'sum': builtins.sum,
            'min': builtins.min,
            'max': builtins.max,
        }

        if context_globals is None:
            context_globals = {}

        # Provide restricted globals with our safe builtins
        restricted_globals = {
            '__builtins__': safe_builtins
        }

        with self.execution_context():
            # Ensure the HVM's intercepted open is used by injected builtins
            restricted_globals.setdefault('__builtins__', safe_builtins)
            restricted_globals['__builtins__']['open'] = self._hvm_open
            exec(entrypoint_code, restricted_globals)
            return {
                "status": "COMPLETED",
                "state_drifts": self.state_drifts,
            }
