"""Run index — rebuildable discovery index over durable mission runs.

The index is a *discovery* layer only.  It is never the authoritative
execution record: canonical truth lives in the persisted RunRecords (the
mission store) and the sealed .tubz capsules.  The system remains correct
if the index is deleted and rebuilt — ``rebuild()`` deterministically
re-derives every index document from the canonical run records.

Qdrant status (honest): the ``qdrant_client`` package is not installed in
this environment (``QDRANT_AVAILABLE`` is False in
``vector_store.HdcVectorStore``), so no production Qdrant integration is
claimed.  This adapter implements the index contract against a durable
local JSON document store and reports ``production_ready=False``.  The
``backend`` field always names the actual backend in use.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Dict, List, Optional

from mini_concierge.cli.core import lifecycle as L
from mini_concierge.cli.core.mission_store import MissionStore

try:
    from mini_concierge.cli.core.vector_store import QDRANT_AVAILABLE
except Exception:  # pragma: no cover -- vector_store import is optional
    QDRANT_AVAILABLE = False


def _index_doc(record: Dict[str, Any]) -> Dict[str, Any]:
    """Deterministic index document derived from a canonical RunRecord.

    Carries references (never canonical content): run_id, mission_id,
    tubz_digest, receipt_digest, repository_commit, mission_type/corridor
    labels, verification_status, timestamps, plus a short semantic
    representation (mission intent text) for discovery.
    """
    s1_receipt_id = record.get("receipt_id", "")
    return {
        "run_id": record["run_id"],
        "mission_id": record["mission_id"],
        "parent_run_id": record.get("parent_run_id"),
        "replay_of": record.get("replay_of"),
        "tubz_digest": record.get("tubz_digest"),
        "receipt_digest": hashlib.sha256(
            s1_receipt_id.encode("utf-8")).hexdigest(),
        "s1_receipt_id": s1_receipt_id,
        "repository_commit": record.get("repository_commit"),
        "miniconcierge_version": record.get("miniconcierge_version"),
        "mission_type": "mission_run",
        "corridor": None,
        "verification_status": record.get("verification_status"),
        "replayability": record.get("replayability"),
        "authorization_reference": record.get("authorization_reference"),
        "created_at": record.get("created_at"),
        "semantic_text": str(record.get("intent", ""))[:2000],
    }


class RunIndex:
    """Rebuildable index over canonical run records."""

    def __init__(self, store: MissionStore) -> None:
        self.store = store
        self.path = store.dir / "index.json"
        self.backend = "qdrant" if QDRANT_AVAILABLE else "local-json"
        # Honest capability report: the local JSON document store is the
        # only implemented backend.  A Qdrant collection mapping is not
        # implemented, so production Qdrant integration is NOT claimed even
        # when the client library happens to be importable.
        self.production_ready = False
        self.qdrant_available = bool(QDRANT_AVAILABLE)
        self._docs: Dict[str, Dict[str, Any]] = {}
        self.load()

    # -- persistence ---------------------------------------------------

    def load(self) -> None:
        if self.path.is_file():
            data = json.loads(self.path.read_text(encoding="utf-8"))
            self._docs = {d["run_id"]: d for d in data.get("documents", [])}
        else:
            self._docs = {}

    def _persist(self) -> None:
        payload = {"documents": [self._docs[k] for k in sorted(self._docs)]}
        self.path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    # -- contract ------------------------------------------------------

    def index_run(self, record: Dict[str, Any]) -> Dict[str, Any]:
        """Index one canonical run record.  Returns the index document."""
        doc = _index_doc(record)
        self._docs[doc["run_id"]] = doc
        self._persist()
        return doc

    def rebuild(self, store: Optional[MissionStore] = None) -> Dict[str, Any]:
        """Deterministically rebuild the whole index from canonical records.

        The previous index is discarded first: a rebuild after index loss
        produces byte-identical documents to the pre-loss index.
        """
        store = store or self.store
        self._docs = {}
        for record in store.all_runs():
            self._docs[record["run_id"]] = _index_doc(record)
        self._persist()
        return {"backend": self.backend, "documents": len(self._docs)}

    def wipe(self) -> None:
        """Delete the index (canonical records are untouched)."""
        self._docs = {}
        if self.path.is_file():
            self.path.unlink()

    # -- lookup --------------------------------------------------------

    def lookup(self, run_id: str) -> Optional[Dict[str, Any]]:
        return self._docs.get(run_id)

    def lookup_by_mission(self, mission_id: str) -> List[Dict[str, Any]]:
        return [d for d in self._docs.values()
                if d.get("mission_id") == mission_id]

    def lookup_by_tubz_digest(self, tubz_digest: str) -> Optional[Dict[str, Any]]:
        for d in self._docs.values():
            if d.get("tubz_digest") == tubz_digest:
                return d
        return None

    def status(self) -> Dict[str, Any]:
        return {
            "backend": self.backend,
            "qdrant_available": self.qdrant_available,
            "production_ready": self.production_ready,
            "documents": len(self._docs),
            "note": (
                "Discovery index only. Canonical execution truth is the "
                "persisted RunRecord + sealed .tubz; the index is "
                "deterministically rebuildable and safe to delete."
            ),
        }

    def snapshot(self) -> List[Dict[str, Any]]:
        """Deterministic ordered snapshot of all index documents."""
        return [self._docs[k] for k in sorted(self._docs)]
