"""Adapter base class and utilities.

All concrete adapters must inherit from :class:`AdapterBase` and declare the
metadata attributes listed in the design document. The class provides a helper
``metadata`` property that returns a dictionary suitable for registration in the
``AdapterRegistry``.
"""

from __future__ import annotations

from dataclasses import dataclass, asdict
from typing import Any, Dict, Protocol


class AdapterExecuteProtocol(Protocol):
    """Protocol for the ``execute`` method of an adapter.

    ``execute`` receives a ``capability_id`` (e.g. ``"payment.create"``) and the
    input payload defined by the capability's ``input_schema``. It must return a
    JSON‑serialisable ``dict`` containing the output according to the
    ``output_schema``.
    """

    def __call__(self, capability_id: str, payload: Dict[str, Any]) -> Dict[str, Any]: ...


@dataclass(frozen=True)
class AdapterMetadata:
    """Immutable metadata describing an adapter.

    The fields correspond exactly to the specification requirements. They are
    used by :class:`AdapterRegistry` and the resolution engine for capability
    matching, permission checks, and environment validation.
    """

    adapter_id: str
    version: str
    provider: str
    capabilities: list[str]
    input_schemas: Dict[str, Any]
    output_schemas: Dict[str, Any]
    effect_types: list[str]
    risk_classes: list[str]
    required_permissions: list[str]
    supported_environments: list[str]
    simulation_support: bool
    verification_method: str

    def as_dict(self) -> Dict[str, Any]:
        return asdict(self)


class AdapterBase:
    """Base class for all miniConcierge adapters.

    Sub‑classes must define a class attribute ``_metadata`` of type
    :class:`AdapterMetadata`. The base provides a convenient ``metadata`` accessor
    and a default ``execute`` implementation that raises ``NotImplementedError``.
    """

    _metadata: AdapterMetadata | None = None

    def __init_subclass__(cls, **kwargs: Any) -> None:
        """Install the session-tracking emitter on subclass ``execute``.

        NATIVE-SESSION-TRACKING-001 §3.2: the single instrumentation site.
        Every subclass-defined ``execute`` is wrapped exactly once, here —
        no per-adapter code. The import is lazy (established codebase
        pattern) so this base module's import cost is unchanged.
        """
        super().__init_subclass__(**kwargs)
        from mini_concierge.session_tracking import install_execute_wrapper

        install_execute_wrapper(cls)

    @property
    def metadata(self) -> AdapterMetadata:
        if self._metadata is None:
            raise AttributeError("Adapter subclass must define _metadata")
        return self._metadata

    def execute(self, capability_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        """Execute a capability.

        Concrete adapters must override this method.
        """
        raise NotImplementedError("Adapter must implement `execute` method")
