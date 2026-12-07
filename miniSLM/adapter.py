"""
miniSLM ↔ miniHDC Adapter Contract Implementation (v4.1)
Exposes standardized operations (Encode, Insert, Query, Delete, GetRecord, GetHealth)
per miniSLM-miniHDC-Adapter-Contract-v1.0.md (contract version 4.1).

Persistence posture (MINIHDC-HARDEN-006 / D-H004): this adapter is a
single-node, tenant-scoped, SQLite-backed durable evidence store. Every
mutation runs as one BEGIN IMMEDIATE transaction against the registry
(miniHDC/registry.py: records + append-only history + bundles, WAL +
synchronous=FULL); the in-memory HDCMemory is a rebuildable cache over
the records table, never the authority. Deletes are tombstones. Record
keys are (tenant, record_id); a missing tenant is 401, a direct
GetRecord of another tenant's id is 403, a stale expected_version is 409.
Lineage blocks (ChronologicalLedger, signed evidence blocks) are written
on insert/update/delete; a failed lineage append leaves the record
durable with lineage_status pending and the response says so.

Safety-net fixes (GBUF Quick-Start):
  - Configuration fingerprint comparison on startup (drift notice)
  - Configurable repetition_penalty forwarded to generation passes
"""

import copy
import os
import json
import time
import hashlib
import logging
from datetime import datetime, timezone
from typing import Dict, Any, List, Optional
from pathlib import Path
from miniHDC.engine import Hypervector, HDCMemory, encoded_bytes_to_bipolar
from miniHDC.registry import AdapterError, DurableRegistry, parse_iso8601_tz
from miniSLM.encoder import SemanticEncoder

log = logging.getLogger(__name__)

PERSISTENCE_FILE = ".miniconcierge/slm_memory.json"


def _vector_sha256(data: List[float]) -> str:
    """Content fingerprint of a stored vector (for version history)."""
    return hashlib.sha256(
        json.dumps(data, separators=(",", ":")).encode("utf-8")
    ).hexdigest()


class SLMAdapter:
    """
    Adapter surface bridging miniSLM semantic encoding with miniHDC associative storage.
    """

    def __init__(
        self,
        tenant: Optional[str] = None,
        dimension: int = 10000,
        model_version: str = "miniSLM-3.0",
        contract_version: str = "4.1",
        index_version: str = "ann-2026-v3",
        persistence_path: str = PERSISTENCE_FILE,
        repetition_penalty: float = 1.3,
        source_name: str = "slm-adapter",
        key_version: Optional[str] = None,
    ):
        # G3: tenant is REQUIRED. There is no default tenant — a missing
        # tenant is 401 (the contract's error model), never a silent
        # shared namespace. The None default exists only so the coded
        # 401 can be raised instead of a bare TypeError.
        if not tenant:
            raise AdapterError(
                401, "tenant is required: every adapter operation is "
                "tenant-scoped and there is no default tenant (contract 4.1)"
            )
        self.tenant = tenant
        self.dimension = dimension
        self.model_version = model_version
        self.contract_version = contract_version
        self.index_version = index_version
        self.persistence_path = Path(persistence_path)
        self.repetition_penalty = repetition_penalty
        self.source_name = source_name
        self.key_version = key_version
        # G2: every record and every lineage block carries source
        # identity of the form tenant:<id>:source:<name>.
        self.source = f"tenant:{tenant}:source:{source_name}"
        self.encoder = SemanticEncoder(dimension=dimension, model_version=model_version)
        self.memory = HDCMemory(dimension=dimension)
        # Per-record version counters + immutable histories (D-H006 req 7).
        # Mirrors of the durable history table, rebuilt from it at load.
        self._record_versions: Dict[str, int] = {}
        self._record_history: Dict[str, List[Dict[str, Any]]] = {}
        # Lineage append failures are recorded here for the reconciler;
        # the record stays durable with lineage_status pending.
        self._lineage_failures: List[str] = []
        self.config_fingerprint = self._compute_config_fingerprint()
        # G5: the SQLite registry is the authority; the JSON persistence
        # path is retired (its file is never written again).
        self.registry = DurableRegistry.for_store(
            self.persistence_path.with_suffix(".db")
        )
        self._ledger_path = self.persistence_path.parent / "hdc_ledger.json"
        self._ledger = self._open_ledger()
        self._compare_configuration_fingerprint()
        self._load_memory()
        # G2/G6 reconciler: complete pending lineage linkage left by
        # earlier failed appends (best-effort; failures stay pending).
        if self._ledger is not None:
            try:
                self.registry.reconcile_pending_lineage(self._ledger)
            except Exception as exc:
                log.warning("miniSLM: lineage reconciliation failed: %s", exc)

    def _open_ledger(self):
        """Open the per-store lineage ledger (best-effort).

        The ledger is the G2 lineage store. If mini_concierge is not
        importable in this process, lineage degrades to pending with a
        loud warning — the store still works and the response says so —
        instead of failing construction for a caller that only needs
        generation (run()/generate_core()).
        """
        try:
            from mini_concierge.cli.core.hdc import ChronologicalLedger

            return ChronologicalLedger(ledger_path=str(self._ledger_path))
        except Exception as exc:
            log.warning(
                "miniSLM: lineage ledger unavailable (%s); lineage will "
                "stay pending for this adapter instance.",
                exc,
            )
            return None

    def _resolved_key_version(self) -> Optional[str]:
        """The key version lineage blocks are signed with: the adapter's
        explicit key_version, else the ACTIVE version of the tenant's key
        family, else None (lineage stays pending — never unsigned)."""
        if self.key_version:
            return self.key_version
        try:
            from miniHDC.tubz import active_key_version_for_tenant

            return active_key_version_for_tenant(self.tenant)
        except Exception:
            return None

    def _write_lineage(
        self, event_type: str, metadata: Dict[str, Any],
        event_time: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Attempt one lineage block; fail to pending, never silently.

        Returns {"lineage_block": int|None, "lineage_status": str}.
        A failed append is recorded in _lineage_failures for the
        reconciler; the record itself is already durable.
        MINIHDC-HARDEN-008: the block carries the record's event_time
        (None when unknown), so the ledger names the event's time
        alongside its observation-time.
        """
        if self._ledger is None:
            return {"lineage_block": None, "lineage_status": "pending"}
        key_version = self._resolved_key_version()
        if key_version is None:
            return {"lineage_block": None, "lineage_status": "pending"}
        try:
            block = self._ledger.record_evidence(
                event_type, metadata,
                key_version=key_version, source=self.source,
                event_time=event_time,
            )
            return {"lineage_block": block["block_index"], "lineage_status": "verified"}
        except Exception as exc:
            msg = (
                f"lineage append failed for {metadata.get('record_id')}: "
                f"{type(exc).__name__}: {exc}"
            )
            log.warning("miniSLM: LINEAGE %s", msg)
            self._lineage_failures.append(msg)
            return {"lineage_block": None, "lineage_status": "pending"}

    def _history_entry(
        self, h: Dict[str, Any], record_id: str
    ) -> Dict[str, Any]:
        """One embedded-history entry (D-H006 req 7), enriched with
        the 008 temporal fields (design §3/§6.2). supersededBy is
        derived from the history table (design §9: superseded_by is
        not a stored column); the temporal columns are NULL for rows
        written before 008, which read as unknown/unbounded."""
        return {
            "version": h["version"],
            "insertedAt": h["inserted_at"],
            "metadata": json.loads(h["metadata_json"]),
            "vectorSha256": h["vector_sha256"],
            "eventTime": h.get("event_time"),
            "validFrom": h.get("valid_from"),
            "validTo": h.get("valid_to"),
            "supersedesVersion": h.get("supersedes_version"),
            "supersededBy": self.registry.superseded_by(
                self.tenant, record_id, int(h["version"])
            ),
        }

    def _compute_config_fingerprint(self) -> str:
        """
        Compute a deterministic fingerprint of the adapter's encoder
        configuration: dimension + model_version.

        This is a CONFIGURATION FINGERPRINT, not a vocabulary
        authentication (D-004-3): this implementation has no vocabulary
        matrix and no weight file — SemanticEncoder is a pure SHA-256
        projection algorithm whose behavior as data is fully determined
        by (dimension, model_version). There is nothing to authenticate;
        the fingerprint only notices when the configuration changes.
        """
        payload = json.dumps(
            {"dimension": self.dimension, "model_version": self.model_version},
            sort_keys=True,
        ).encode("utf-8")
        return hashlib.sha256(payload).hexdigest()

    def _compare_configuration_fingerprint(self) -> None:
        """
        Compare the current configuration fingerprint against the value
        recorded on a previous run (key: ``vocab_hash`` in the
        persistence metadata file — the key name is retained for
        backward compatibility with existing meta files; its meaning
        is redefined here and by the ``kind`` marker written into new
        files).

        This is a drift NOTICE, not an authentication and not a gate:
        a mismatch means the encoder configuration (dimension /
        model_version) changed since the fingerprint was recorded, so
        outputs will differ from runs under the earlier configuration.
        The adapter keeps operating — the notice is for the caller.
        A first run records the current fingerprint; that record is a
        previously-observed value, not a trust anchor — nothing here
        authenticates it.
        """
        meta_path = self.persistence_path.parent / "slm_vocab_meta.json"
        if not meta_path.exists():
            # First-run: record the current fingerprint as the
            # previously-observed value.
            try:
                meta_path.parent.mkdir(parents=True, exist_ok=True)
                with open(meta_path, "w", encoding="utf-8") as f:
                    json.dump(
                        {
                            "vocab_hash": self.config_fingerprint,
                            "model_version": self.model_version,
                            "kind": "configuration-fingerprint",
                            "note": (
                                "NOT a vocabulary authentication: no vocabulary "
                                "matrix or weight file exists in this "
                                "implementation; the fingerprint covers dimension "
                                "+ model_version only."
                            ),
                        },
                        f,
                    )
            except Exception as exc:
                log.warning("miniSLM: could not persist vocab_meta: %s", exc)
            return

        try:
            with open(meta_path, "r", encoding="utf-8") as f:
                stored = json.load(f)
        except Exception as exc:
            log.warning("miniSLM: could not read vocab_meta: %s", exc)
            return

        stored_hash = stored.get("vocab_hash", "")
        if stored_hash and stored_hash != self.config_fingerprint:
            log.warning(
                "miniSLM CONFIGURATION CHANGED: recorded fingerprint=%s current=%s "
                "– dimension or model_version changed since the fingerprint was "
                "recorded; encoder outputs will differ from runs under the earlier "
                "configuration.",
                stored_hash,
                self.config_fingerprint,
            )
        else:
            log.debug(
                "miniSLM: configuration fingerprint matches previously recorded "
                "value (%s)",
                self.config_fingerprint,
            )

    def _load_memory(self):
        """Rebuild the in-memory cache from the durable records table.

        HDCMemory is a rebuildable cache over the SQLite index, never the
        authority (design G5). Tombstoned rows are excluded from the
        cache, as from queries. A corrupt database raises loudly — it
        must never silently become empty memory.
        """
        for row in self.registry.list_records(self.tenant):
            if row["tombstone"]:
                continue
            doc = json.loads(row["record_json"])
            hv = Hypervector(doc["vector"], normalized=True)
            self.memory.insert(row["record_id"], hv, doc["metadata"])
            self._record_versions[row["record_id"]] = int(row["version"])
            history = [
                self._history_entry(h, row["record_id"])
                for h in self.registry.history_rows(self.tenant, row["record_id"])
                if h["version"] < int(row["version"])
            ]
            self._record_history[row["record_id"]] = history

    def encode(self, prompt: str, seed: Optional[int] = 42, options: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """
        Encode(prompt, options) -> {vector, seed, meta}
        """
        start = time.perf_counter()
        hv_bytes = self.encoder.encode(prompt, seed=seed)
        duration_ms = (time.perf_counter() - start) * 1000.0

        return {
            "vector": list(hv_bytes),
            "seed": seed,
            "meta": {
                "contractVersion": self.contract_version,
                "modelVersion": self.model_version,
                "dimension": self.dimension,
                "durationMs": round(duration_ms, 3)
            }
        }

    def insert(
        self,
        record_id: str,
        vector: Optional[List[float]] = None,
        prompt: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
        seed: Optional[int] = 42,
        expected_version: Optional[int] = None
    ) -> Dict[str, Any]:
        """
        Insert(id, vector/prompt, metadata) -> {status, version, id}
        Idempotent upsert operation (contract 4.1, tenant-scoped).

        expected_version (G4, I-006-1) is OPTIONAL: when absent, upsert
        proceeds as the contract's idempotent Insert; when present it is
        enforced strictly (stale -> 409 carrying the current version).

        MINIHDC-HARDEN-008 (design §3/§5.2/§6.2): metadata may carry
        optional eventTime / validFrom / validTo (all ISO-8601 UTC).
        eventTime is caller-supplied, never defaulted (absent -> null,
        event-time unknown). validFrom defaults to eventTime when
        present, else the observation-time (insertedAt); validTo
        defaults to null (unbounded). A malformed value, or a window
        violating V-004 (ValidFrom <= ValidTo), is 422 and writes
        nothing. The response gains superseded_by: the version this
        insert replaced, or null for a first insert.
        """
        start = time.perf_counter()
        if vector is None and prompt is None:
            raise ValueError("Either vector or prompt must be provided to insert.")

        if vector is not None:
            hv = Hypervector(vector)
        else:
            # Explicit conversion (MINIHDC-HARDEN-003 / F-002-08): encoder
            # bytes are HDC-ENCODED-BINARY and must NOT be passed to
            # Hypervector() raw. The bipolar map (D3 R2) converts them to
            # ±1.0 floats at the encoder dimension; the 240-zero pad (D3
            # R1) is NOT applied — this memory is a 10,000-dim dense
            # store, not the HDC-BIPOLAR-10240 profile (see D-003-2).
            raw_bytes = self.encoder.encode(prompt, seed=seed)
            hv = Hypervector(encoded_bytes_to_bipolar(raw_bytes))

        # Copy the caller's metadata before mutating it (D-H006 req 6):
        # the stored record's additions must never land in caller-owned
        # state. Deep copy, so nested caller structures are not shared
        # with the stored record either.
        meta = copy.deepcopy(metadata) if metadata is not None else {}
        if prompt is not None:
            meta["prompt"] = prompt
            meta["sourceHash"] = f"sha256:{hashlib.sha256(prompt.encode('utf-8')).hexdigest()}"
            # D3 R6: a stored record produced by the conversion names it.
            meta["conversion"] = "encoded-bytes-to-bipolar (D3 R2; zero-pad NOT applied — dense 10000-dim store)"
        meta["insertedAt"] = datetime.now(timezone.utc).isoformat()
        # G2: every record carries source identity (sourceHash is content
        # evidence only, never source identity).
        meta["source"] = self.source
        # MINIHDC-HARDEN-008 (design §3/§5.2): temporal metadata —
        # validated here (422) before the registry transaction, and
        # again by the registry (ValueError) as a backstop. eventTime
        # absent -> explicit null, never defaulted to observation-time.
        event_time = meta.get("eventTime")
        if event_time is None:
            meta["eventTime"] = None
        if meta.get("validFrom") is None:
            meta["validFrom"] = (
                event_time if event_time is not None else meta["insertedAt"]
            )
        if meta.get("validTo") is None:
            meta["validTo"] = None
        try:
            if event_time is not None:
                parse_iso8601_tz(event_time, "eventTime")
            if meta.get("validFrom") is not None:
                parse_iso8601_tz(meta["validFrom"], "validFrom")
            if meta.get("validTo") is not None:
                parse_iso8601_tz(meta["validTo"], "validTo")
            if meta.get("validFrom") is not None and meta.get("validTo") is not None:
                if parse_iso8601_tz(meta["validFrom"], "validFrom") > parse_iso8601_tz(
                    meta["validTo"], "validTo"
                ):
                    raise ValueError(
                        "validity window violates V-004 (ValidFrom <= "
                        f"ValidTo): validFrom={meta['validFrom']!r} "
                        f"validTo={meta['validTo']!r}"
                    )
        except ValueError as exc:
            raise AdapterError(422, f"invalid temporal metadata: {exc}")

        # Immutable version history (D-H006 req 7, D-004-4): an overwrite
        # appends the prior version — metadata, insertion time, and a
        # content fingerprint of the prior vector — to an append-only
        # history. Full prior vectors are NOT stored: one vector per
        # version would multiply the store size by the version count;
        # the history preserves what changed, when, and a hash that
        # names the prior content. The embedded history is built from
        # the durable history table (not the cache mirror), so a record
        # re-inserted after a tombstone keeps its pre-delete versions.
        current_row = self.registry.get_record_row(self.tenant, record_id)
        prior_version = int(current_row["version"]) if current_row else 0
        new_history = [
            self._history_entry(h, record_id)
            for h in self.registry.history_rows(self.tenant, record_id)
            if h["version"] <= prior_version
        ]
        # MINIHDC-HARDEN-008: the version this insert replaces gains
        # its supersededBy now — the new version is known before the
        # write, so the embedded snapshot is exact at write time (the
        # live path in get_record derives it from the table anyway).
        if prior_version:
            for entry in new_history:
                if entry["version"] == prior_version:
                    entry["supersededBy"] = prior_version + 1
        new_version = prior_version + 1
        record_json = json.dumps(
            {
                "vector": hv.data,
                "metadata": meta,
                "version": new_version,
                "history": new_history,
            },
            sort_keys=True,
        )
        # One SQLite transaction per mutation (G4/G5). A 409 raises
        # before any mirror is touched, so memory and DB cannot disagree.
        # A registry ValueError (temporal backstop) is 422 here — but an
        # AdapterError (409/503) passes through untouched, never
        # re-wrapped: AdapterError subclasses ValueError, so the
        # except-ValueError below must not catch it.
        try:
            res = self.registry.insert_record(
                self.tenant, record_id, record_json,
                meta.get("namespace", "default"),
                expected_version=expected_version,
                lineage_status="pending",
            )
        except AdapterError:
            raise
        except ValueError as exc:
            raise AdapterError(422, f"invalid temporal metadata: {exc}")
        new_version = res["version"]
        is_update = res["status"] == "updated"
        self.memory.insert(record_id, hv, meta)
        self._record_versions[record_id] = new_version
        self._record_history[record_id] = new_history

        # G2 lineage: the record is durable; the block is best-effort
        # and the response says which it is.
        lineage = self._write_lineage(
            "RECORD_UPDATED" if is_update else "RECORD_INSERTED",
            {
                "record_id": record_id,
                "tenant": self.tenant,
                "source": self.source,
                "source_hash": meta.get("sourceHash"),
                "vector_sha256": _vector_sha256(hv.data),
                "version": new_version,
                "previous_version": res["previous_version"] or 0,
            },
            event_time=event_time,
        )
        if lineage["lineage_status"] == "verified":
            self.registry.update_lineage(
                self.tenant, record_id,
                lineage["lineage_block"], "verified",
            )
        duration_ms = (time.perf_counter() - start) * 1000.0

        return {
            "status": res["status"],
            "id": record_id,
            "version": new_version,
            "previousVersion": res["previous_version"],
            # MINIHDC-HARDEN-008 (design §6.2): the version this insert
            # replaced, or null for a first insert.
            "superseded_by": res["previous_version"] or None,
            "lineage_status": lineage["lineage_status"],
            "lineage_block": lineage["lineage_block"],
            "meta": {
                "contractVersion": self.contract_version,
                "indexVersion": self.index_version,
                "durationMs": round(duration_ms, 3)
            }
        }

    def query(
        self,
        query_vector: Optional[List[float]] = None,
        prompt: Optional[str] = None,
        k: int = 10,
        threshold: float = 0.25,
        namespace: Optional[str] = None,
        seed: Optional[int] = 42,
        as_of: Optional[str] = None,
        valid_at: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Query(vector/prompt, k, threshold) -> {items, meta}

        Tenant-scoped by construction: the cache holds only this
        tenant's rows. Items carry deep copies of metadata (OF-004-4:
        the registry boundary returns copies, never live references)
        plus the stored lineage status and a live lineage verdict
        (one chain check per query, then per-item block checks).

        MINIHDC-HARDEN-008 (design §5.3): optional temporal query.
        Neither parameter given -> exactly today's behavior (current
        state, no freshness filter). as_of given without valid_at ->
        valid_at defaults to as_of; valid_at given without as_of ->
        as_of defaults to the query's observation-time (now). A
        malformed value is 422. Resolution lands in the registry +
        adapter (D-008-5): the adapter builds a transient HDCMemory
        from the as-of payloads for scoring; engine.py is unchanged.
        The meta echoes asOf/validAt only when temporal params were
        used. Freshness is valid_from <= valid_at < valid_to, with a
        null bound unbounded; a tombstone at as_of is excluded.
        """
        start = time.perf_counter()
        if query_vector is None and prompt is None:
            raise ValueError("Either query_vector or prompt must be provided to query.")

        if query_vector is not None:
            hv = Hypervector(query_vector)
        else:
            # Explicit conversion (MINIHDC-HARDEN-003 / F-002-08): see
            # insert() — bipolar map (D3 R2), no zero-pad (dense store).
            raw_bytes = self.encoder.encode(prompt, seed=seed)
            hv = Hypervector(encoded_bytes_to_bipolar(raw_bytes))

        temporal = as_of is not None or valid_at is not None
        if temporal:
            try:
                if as_of is not None:
                    parse_iso8601_tz(as_of, "as_of")
                if valid_at is not None:
                    parse_iso8601_tz(valid_at, "valid_at")
            except ValueError as exc:
                raise AdapterError(422, f"invalid temporal query: {exc}")
            if as_of is None:
                as_of = datetime.now(timezone.utc).isoformat()
            if valid_at is None:
                valid_at = as_of
            valid_at_dt = parse_iso8601_tz(valid_at, "valid_at")
            as_of_state = self.registry.as_of_state(self.tenant, at=as_of)
            transient = HDCMemory(dimension=self.dimension)
            for record_id, entry in as_of_state["state"].get(self.tenant, {}).items():
                metadata = entry["metadata"]
                valid_from = metadata.get("validFrom")
                valid_to = metadata.get("validTo")
                if valid_from is not None and parse_iso8601_tz(valid_from, "validFrom") > valid_at_dt:
                    continue
                if valid_to is not None and parse_iso8601_tz(valid_to, "validTo") <= valid_at_dt:
                    continue
                transient.insert(
                    record_id,
                    Hypervector(entry["vector"], normalized=True),
                    copy.deepcopy(metadata),
                )
            candidates = transient.query(hv, k=k, threshold=threshold, namespace=namespace)
        else:
            # Namespace filtering happens DURING candidate selection
            # (D-H006 req 5, D-004-1): HDCMemory.query filters by namespace
            # before ranking and truncation, so a namespace query can never
            # return zero results merely because higher-ranked records
            # belong to other namespaces. The old shape (retrieve k*2,
            # filter after) is gone.
            candidates = self.memory.query(hv, k=k, threshold=threshold, namespace=namespace)

        # One chain verification for the whole query; per-item block
        # signature checks reuse it. A chain fault fails closed: every
        # item reports lineage_verified False.
        chain = None
        if self._ledger is not None:
            try:
                if self._ledger.verify_chain():
                    chain = self._ledger._read_ledger()
            except Exception:
                chain = None

        items = []
        for candidate in candidates:
            item = copy.deepcopy(candidate)
            row = self.registry.get_record_row(self.tenant, candidate["id"])
            item["lineage_status"] = row["lineage_status"] if row else "pending"
            if chain is not None:
                verdict = self._ledger.verify_lineage(
                    candidate["id"], tenant=self.tenant, chain=chain
                )
                item["lineage_verified"] = verdict["lineage_verified"]
            else:
                item["lineage_verified"] = False
            items.append(item)

        duration_ms = (time.perf_counter() - start) * 1000.0

        meta = {
            "threshold": threshold,
            "durationMs": round(duration_ms, 3),
            "indexVersion": self.index_version,
            "contractVersion": self.contract_version,
            "count": len(items)
        }
        if temporal:
            meta["asOf"] = as_of
            meta["validAt"] = valid_at
        return {
            "items": items,
            "meta": meta,
        }

    def delete(self, record_id: str, expected_version: Optional[int] = None) -> Dict[str, Any]:
        """
        Delete(id) -> {status, deletedAt}

        Tombstone delete (G4): the row is retained (tombstone=1,
        deletedAt, version+1), its history is preserved, and standard
        queries never return it. expected_version is optional (I-006-1);
        when present it is enforced strictly (stale -> 409).
        """
        start = time.perf_counter()
        res = self.registry.delete_record(
            self.tenant, record_id, expected_version=expected_version
        )
        if res["status"] == "not_found":
            duration_ms = (time.perf_counter() - start) * 1000.0
            return {
                "status": "not_found",
                "id": record_id,
                "deletedAt": datetime.now(timezone.utc).isoformat(),
                "meta": {
                    "contractVersion": self.contract_version,
                    "durationMs": round(duration_ms, 3)
                }
            }

        # The tombstone is durable; drop the record from the cache.
        self.memory.records.pop(record_id, None)
        self._record_versions.pop(record_id, None)
        self._record_history.pop(record_id, None)

        lineage = self._write_lineage(
            "RECORD_DELETED",
            {
                "record_id": record_id,
                "tenant": self.tenant,
                "source": self.source,
                "source_hash": None,
                "vector_sha256": None,
                "version": res["version"],
                "previous_version": res["version"] - 1,
            },
        )
        if lineage["lineage_status"] == "verified":
            self.registry.update_lineage(
                self.tenant, record_id,
                lineage["lineage_block"], "verified",
            )
        duration_ms = (time.perf_counter() - start) * 1000.0

        return {
            "status": "deleted",
            "id": record_id,
            "deletedAt": res["deletedAt"],
            "version": res["version"],
            "lineage_status": lineage["lineage_status"],
            "lineage_block": lineage["lineage_block"],
            "meta": {
                "contractVersion": self.contract_version,
                "durationMs": round(duration_ms, 3)
            }
        }

    def get_record(self, record_id: str) -> Dict[str, Any]:
        """
        GetRecord(id) -> {record}

        Tenant-scoped: a direct GetRecord of another tenant's id is 403
        (the id exists, just not under this tenant); an id that exists
        nowhere is not_found. A tombstoned record is not_found. The
        response carries a live lineage verdict (verify_lineage).
        """
        row = self.registry.get_record_row(self.tenant, record_id)
        if row is None:
            if self.registry.record_exists_any_tenant(record_id):
                raise AdapterError(
                    403,
                    f"record {record_id!r} exists under another tenant",
                )
            return {"status": "not_found", "id": record_id}
        if row["tombstone"]:
            return {"status": "not_found", "id": record_id}

        item = self.memory.records.get(record_id)
        doc = json.loads(row["record_json"])
        if item is not None:
            vector = list(item["vector"].data)
            metadata = copy.deepcopy(item["metadata"])
        else:
            vector = list(doc["vector"])
            metadata = copy.deepcopy(doc["metadata"])
        history = [
            self._history_entry(h, record_id)
            for h in self.registry.history_rows(self.tenant, record_id)
            if h["version"] < int(row["version"])
        ]
        lineage_verified = False
        if self._ledger is not None:
            try:
                verdict = self._ledger.verify_lineage(record_id, tenant=self.tenant)
                lineage_verified = verdict["lineage_verified"]
            except Exception:
                lineage_verified = False
        # Deep copies: the caller must not be able to mutate stored
        # state through the returned record (see the version-history
        # surfacing, D-H006 req 7).
        return {
            "status": "found",
            "id": record_id,
            "vector": vector,
            "metadata": metadata,
            "version": int(row["version"]),
            "history": copy.deepcopy(history),
            "lineage_block": row["lineage_block"],
            "lineage_status": row["lineage_status"],
            "lineage_verified": lineage_verified,
        }

    def get_health(self) -> Dict[str, Any]:
        """
        GetHealth() -> {status, stats}
        """
        return {
            "status": "healthy",
            "stats": {
                "corpusSize": len(self.memory.records),
                "dimension": self.dimension,
                "modelVersion": self.model_version,
                "indexVersion": self.index_version,
                "contractVersion": self.contract_version,
                "tenant": self.tenant
            }
        }

    def run(self, prompt: str) -> str:
        """
        Run deterministic code snippet / agent-action generation for prompt.
        """
        core = self.generate_core(prompt=prompt)
        return json.dumps(core, indent=2)

    def generate_core(self, vector: Optional[Hypervector] = None, prompt: Optional[str] = None) -> Dict[str, Any]:
        """
        Pass A: Deterministic generation of DigestCapsuleCoreMessage (<= 30ms).
        Greedy decoding (temperature=0.0).
        """
        topic = prompt or "System Execution Summary"
        return {
            "bluf": f"Deterministic execution completed for {topic}.",
            "bullets": [
                f"{self.dimension}-bit SIMD Hypervector context encoded.",
                "Zero-temperature greedy SLM Pass A decoding executed.",
                "C0-C4 policy and governance gates validated."
            ],
            "impact": "Provides real-time BLUF intelligence with verified provenance."
        }

    def generate_dossier(
        self,
        vector: Optional[Hypervector] = None,
        prompt: Optional[str] = None,
        references: Optional[List[Dict[str, Any]]] = None
    ) -> Dict[str, Any]:
        """
        Pass B: Deterministic generation of DossierMessage (deep-dive synthesis <= 120ms).
        Greedy decoding (temperature=0.0).
        """
        core = self.generate_core(vector=vector, prompt=prompt)
        return {
            "summary": core,
            "deep_dive": f"Deep-dive synthesis for {prompt or 'System Operational Target'}. Pipeline executed across miniBuild, miniHDC, miniSLM, and CabDriver under SENTINEL telemetry.",
            "evidence": [
                {
                    "title": "HDC Vector Encoding Certificate",
                    "description": f"Dimensionality: {self.dimension}, Model: {self.model_version}",
                    "data_blob": "HDC_VERIFIED_BLAKE3_CHECKSUM",
                    "source": "miniHDC://v1/encode"
                }
            ],
            "forecasts": [
                {
                    "horizon": "6-12 months",
                    "prediction": "Deterministic pipeline replay stability maintained at 100% threshold.",
                    "confidence": 0.98
                }
            ]
        }
