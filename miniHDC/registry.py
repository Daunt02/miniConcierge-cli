"""DurableRegistry — the single-node, tenant-scoped, SQLite-backed
evidence registry (design G5/G6, MINIHDC-HARDEN-006).

Owns the durable index: ``records`` + ``history`` (append-only) +
``bundles`` tables, WAL + synchronous=FULL, one BEGIN IMMEDIATE
transaction per mutation, optimistic concurrency (expected_version ->
409), tombstone deletes, orphan sweep + quarantine, legacy-JSON
migration, and pending-lineage reconciliation.

The registry never imports the adapter (the adapter imports the
registry); AdapterError lives here so both layers share one error type.
The ledger (ChronologicalLedger) is passed in by callers that need
lineage linkage — the registry must not import hdc.py (import-cycle
avoidance: hdc.py may import the key-state helpers from tubz.py, but
the registry stays below both).
"""
import hashlib
import json
import logging
import os
import shutil
import sqlite3
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

log = logging.getLogger(__name__)

SCHEMA = """
CREATE TABLE IF NOT EXISTS records(
    tenant TEXT NOT NULL,
    record_id TEXT NOT NULL,
    version INTEGER NOT NULL,
    namespace TEXT NOT NULL DEFAULT 'default',
    tombstone INTEGER NOT NULL DEFAULT 0,
    updated_at TEXT NOT NULL,
    record_json TEXT NOT NULL,
    lineage_block INTEGER,
    lineage_status TEXT NOT NULL DEFAULT 'pending',
    PRIMARY KEY (tenant, record_id)
);
CREATE TABLE IF NOT EXISTS history(
    tenant TEXT NOT NULL,
    record_id TEXT NOT NULL,
    version INTEGER NOT NULL,
    inserted_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL,
    vector_sha256 TEXT NOT NULL,
    PRIMARY KEY (tenant, record_id, version)
);
CREATE TABLE IF NOT EXISTS bundles(
    bundle_uuid TEXT PRIMARY KEY,
    file_path TEXT NOT NULL,
    payload_hash TEXT NOT NULL,
    key_version TEXT,
    signer TEXT,
    tenant TEXT,
    lineage_block INTEGER,
    lineage_status TEXT NOT NULL DEFAULT 'pending',
    registered_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS meta(
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TRIGGER IF NOT EXISTS history_no_update
BEFORE UPDATE ON history
BEGIN
    SELECT RAISE(ABORT, 'history is append-only');
END;
CREATE TRIGGER IF NOT EXISTS history_no_delete
BEFORE DELETE ON history
BEGIN
    SELECT RAISE(ABORT, 'history is append-only');
END;
"""


class AdapterError(ValueError):
    """Coded adapter failure (contract error model).

    ``code`` is the contract status (401/403/409/503); ``current_version``
    carries the stored version on a 409, else None. A ValueError subclass
    so callers catching ValueError keep working.
    """

    def __init__(self, code: int, message: str, current_version: Optional[int] = None):
        self.code = code
        self.current_version = current_version
        super().__init__(f"{code}: {message}")


def _vector_sha256(data: List[float]) -> str:
    return hashlib.sha256(
        json.dumps(data, separators=(",", ":")).encode("utf-8")
    ).hexdigest()


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class DurableRegistry:
    """SQLite index + bundle registry + orphan sweep + lineage linkage."""

    def __init__(self, db_path, ledger_path=None):
        self.db_path = Path(db_path)
        self.ledger_path = Path(ledger_path) if ledger_path else None
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        # RLock: register_bundle() nests get_bundle() under the lock, and
        # several public methods compose locked helpers. A plain Lock
        # would deadlock on that nesting.
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(
            str(self.db_path),
            timeout=5.0,
            isolation_level=None,  # autocommit; transactions are explicit
            check_same_thread=False,
        )
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.execute("PRAGMA synchronous=FULL")
            self._conn.execute("PRAGMA busy_timeout=5000")
            self._conn.executescript(SCHEMA)

    @classmethod
    def for_store(cls, db_path, ledger_path=None) -> "DurableRegistry":
        """Construct a registry for a store DB file.

        The DB lives beside the persistence path (D-006-4):
        ``<persistence>.db`` (e.g. mem.json -> mem.db). The ledger
        defaults to ``hdc_ledger.json`` beside the DB when not given.
        """
        db_path = Path(db_path)
        if ledger_path is None:
            ledger_path = db_path.parent / "hdc_ledger.json"
        return cls(db_path, ledger_path=ledger_path)

    def close(self) -> None:
        with self._lock:
            try:
                self._conn.close()
            except Exception:
                pass

    # -- low-level helpers -------------------------------------------------

    def _fetchone(self, sql, params=()):
        row = self._conn.execute(sql, params).fetchone()
        return dict(row) if row is not None else None

    def _fetchall(self, sql, params=()):
        return [dict(r) for r in self._conn.execute(sql, params).fetchall()]

    # -- records ------------------------------------------------------------

    def insert_record(
        self,
        tenant: str,
        record_id: str,
        record_json: str,
        namespace: str,
        expected_version: Optional[int] = None,
        lineage_status: str = "pending",
    ) -> Dict[str, Any]:
        """Upsert one record version as a single BEGIN IMMEDIATE txn.

        expected_version (I-006-1) is OPTIONAL: when absent, upsert
        proceeds as the contract's idempotent Insert; when present it is
        enforced strictly (stale -> 409 carrying the current version).
        A version-qualified write to an id owned by another tenant only
        -> 409 with no version (the caller learns nothing beyond the
        conflict). Appends one history row for the NEW version (the
        history table receives one row per version, C-G5-1); the
        record_json payload keeps its v2 shape (history embedded).
        """
        try:
            doc = json.loads(record_json)
        except (ValueError, TypeError) as exc:
            raise ValueError(f"record_json is not valid JSON: {exc}")
        vector = doc.get("vector") or []
        metadata = doc.get("metadata") or {}
        with self._lock:
            try:
                self._conn.execute("BEGIN IMMEDIATE")
                try:
                    current = self._fetchone(
                        "SELECT * FROM records WHERE tenant=? AND record_id=?",
                        (tenant, record_id),
                    )
                    if current is None and expected_version is not None:
                        other = self._fetchone(
                            "SELECT tenant FROM records WHERE record_id=? LIMIT 1",
                            (record_id,),
                        )
                        if other is not None:
                            raise AdapterError(
                                409,
                                f"record id {record_id!r} is owned by another tenant",
                                current_version=None,
                            )
                    if current is not None and expected_version is not None:
                        if current["version"] != expected_version:
                            raise AdapterError(
                                409,
                                f"version conflict for {record_id!r}: expected "
                                f"{expected_version}, current is {current['version']}",
                                current_version=current["version"],
                            )
                    previous_version = current["version"] if current else 0
                    new_version = previous_version + 1
                    now = _now_iso()
                    self._conn.execute(
                        "INSERT INTO records (tenant, record_id, version, "
                        "namespace, tombstone, updated_at, record_json, "
                        "lineage_block, lineage_status) VALUES "
                        "(?, ?, ?, ?, 0, ?, ?, NULL, ?) "
                        "ON CONFLICT(tenant, record_id) DO UPDATE SET "
                        "version=excluded.version, namespace=excluded.namespace, "
                        "tombstone=0, updated_at=excluded.updated_at, "
                        "record_json=excluded.record_json, lineage_block=NULL, "
                        "lineage_status=excluded.lineage_status",
                        (tenant, record_id, new_version, namespace, now,
                         record_json, lineage_status),
                    )
                    self._conn.execute(
                        "INSERT INTO history (tenant, record_id, version, "
                        "inserted_at, metadata_json, vector_sha256) VALUES "
                        "(?, ?, ?, ?, ?, ?)",
                        (tenant, record_id, new_version,
                         metadata.get("insertedAt", now),
                         json.dumps(metadata, sort_keys=True),
                         _vector_sha256(vector)),
                    )
                    self._conn.execute("COMMIT")
                except BaseException:
                    try:
                        self._conn.execute("ROLLBACK")
                    except sqlite3.Error:
                        pass
                    raise
            except AdapterError:
                raise
            except sqlite3.OperationalError as exc:
                raise AdapterError(503, f"store temporarily unavailable: {exc}")
        return {
            "status": "updated" if previous_version else "created",
            "version": new_version,
            "previous_version": previous_version if previous_version else None,
            "lineage_status": lineage_status,
        }

    def delete_record(
        self,
        tenant: str,
        record_id: str,
        expected_version: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Tombstone-delete one record as a single BEGIN IMMEDIATE txn.

        The row is retained (tombstone=1, deletedAt, version+1) and its
        history is preserved; standard queries must not return it. A
        delete of an id that does not exist (or is already tombstoned)
        under this tenant is not_found — never a cross-tenant signal.
        """
        with self._lock:
            try:
                self._conn.execute("BEGIN IMMEDIATE")
                try:
                    current = self._fetchone(
                        "SELECT * FROM records WHERE tenant=? AND record_id=?",
                        (tenant, record_id),
                    )
                    if current is None or current["tombstone"]:
                        self._conn.execute("ROLLBACK")
                        return {"status": "not_found", "id": record_id}
                    if expected_version is not None and current["version"] != expected_version:
                        self._conn.execute("ROLLBACK")
                        raise AdapterError(
                            409,
                            f"version conflict for {record_id!r}: expected "
                            f"{expected_version}, current is {current['version']}",
                            current_version=current["version"],
                        )
                    doc = json.loads(current["record_json"])
                    metadata = dict(doc.get("metadata") or {})
                    deleted_at = _now_iso()
                    metadata["deletedAt"] = deleted_at
                    new_version = current["version"] + 1
                    history = list(doc.get("history") or [])
                    doc["metadata"] = metadata
                    doc["version"] = new_version
                    doc["history"] = history
                    record_json = json.dumps(doc, sort_keys=True)
                    self._conn.execute(
                        "UPDATE records SET version=?, tombstone=1, "
                        "updated_at=?, record_json=?, lineage_block=NULL, "
                        "lineage_status='pending' WHERE tenant=? AND record_id=?",
                        (new_version, deleted_at, record_json, tenant, record_id),
                    )
                    self._conn.execute(
                        "INSERT INTO history (tenant, record_id, version, "
                        "inserted_at, metadata_json, vector_sha256) VALUES "
                        "(?, ?, ?, ?, ?, ?)",
                        (tenant, record_id, new_version, deleted_at,
                         json.dumps(metadata, sort_keys=True),
                         _vector_sha256(doc.get("vector") or [])),
                    )
                    self._conn.execute("COMMIT")
                except BaseException:
                    try:
                        self._conn.execute("ROLLBACK")
                    except sqlite3.Error:
                        pass
                    raise
            except AdapterError:
                raise
            except sqlite3.OperationalError as exc:
                raise AdapterError(503, f"store temporarily unavailable: {exc}")
        return {
            "status": "deleted",
            "id": record_id,
            "version": new_version,
            "deletedAt": deleted_at,
        }

    def get_record_row(self, tenant: str, record_id: str) -> Optional[Dict[str, Any]]:
        with self._lock:
            return self._fetchone(
                "SELECT * FROM records WHERE tenant=? AND record_id=?",
                (tenant, record_id),
            )

    def record_exists_any_tenant(self, record_id: str) -> bool:
        with self._lock:
            row = self._fetchone(
                "SELECT 1 FROM records WHERE record_id=? LIMIT 1", (record_id,)
            )
            return row is not None

    def list_records(self, tenant: str) -> List[Dict[str, Any]]:
        with self._lock:
            return self._fetchall(
                "SELECT * FROM records WHERE tenant=? ORDER BY record_id",
                (tenant,),
            )

    def history_rows(
        self, tenant: str, record_id: str
    ) -> List[Dict[str, Any]]:
        with self._lock:
            return self._fetchall(
                "SELECT * FROM history WHERE tenant=? AND record_id=? "
                "ORDER BY version",
                (tenant, record_id),
            )

    def update_lineage(
        self,
        tenant: str,
        record_id: str,
        lineage_block: Optional[int],
        lineage_status: str,
    ) -> None:
        with self._lock:
            self._conn.execute(
                "UPDATE records SET lineage_block=?, lineage_status=? "
                "WHERE tenant=? AND record_id=?",
                (lineage_block, lineage_status, tenant, record_id),
            )

    # -- bundles ------------------------------------------------------------

    def register_bundle(
        self,
        bundle_uuid: str,
        file_path: str,
        payload_hash: str,
        key_version: Optional[str],
        signer: Optional[str],
        tenant: Optional[str],
        lineage_block: Optional[int] = None,
        lineage_status: str = "pending",
    ) -> Dict[str, Any]:
        """Insert the bundles row — the seal commit point (design G6)."""
        with self._lock:
            try:
                self._conn.execute("BEGIN IMMEDIATE")
                try:
                    self._conn.execute(
                        "INSERT OR IGNORE INTO bundles (bundle_uuid, file_path, "
                        "payload_hash, key_version, signer, tenant, "
                        "lineage_block, lineage_status, registered_at) VALUES "
                        "(?, ?, ?, ?, ?, ?, ?, ?, ?)",
                        (bundle_uuid, file_path, payload_hash, key_version,
                         signer, tenant, lineage_block, lineage_status,
                         _now_iso()),
                    )
                    self._conn.execute("COMMIT")
                except BaseException:
                    try:
                        self._conn.execute("ROLLBACK")
                    except sqlite3.Error:
                        pass
                    raise
            except sqlite3.OperationalError as exc:
                raise AdapterError(503, f"store temporarily unavailable: {exc}")
            return self.get_bundle(bundle_uuid)

    def get_bundle(self, bundle_uuid: str) -> Optional[Dict[str, Any]]:
        with self._lock:
            return self._fetchone(
                "SELECT * FROM bundles WHERE bundle_uuid=?", (bundle_uuid,)
            )

    def get_bundle_by_path(self, file_path: str) -> Optional[Dict[str, Any]]:
        with self._lock:
            return self._fetchone(
                "SELECT * FROM bundles WHERE file_path=?", (file_path,)
            )

    def list_bundles(self) -> List[Dict[str, Any]]:
        with self._lock:
            return self._fetchall(
                "SELECT * FROM bundles ORDER BY registered_at, bundle_uuid"
            )

    def update_bundle_lineage(
        self, bundle_uuid: str, lineage_block: Optional[int], lineage_status: str
    ) -> None:
        with self._lock:
            self._conn.execute(
                "UPDATE bundles SET lineage_block=?, lineage_status=? "
                "WHERE bundle_uuid=?",
                (lineage_block, lineage_status, bundle_uuid),
            )

    def bundle_status(self, bundle_uuid: str) -> Dict[str, Any]:
        """Row status: ok, or missing when the file is gone out-of-band.

        The row is retained until an operator resolves it (design G6) —
        a dangling file_path is a coded error, never a silent absence.
        """
        row = self.get_bundle(bundle_uuid)
        if row is None:
            return {"status": "not_found", "bundle_uuid": bundle_uuid}
        exists = os.path.exists(row["file_path"])
        return {
            "status": "ok" if exists else "missing",
            "bundle_uuid": bundle_uuid,
            "file_path": row["file_path"],
            "lineage_status": row["lineage_status"],
        }

    # -- seal + sweep ---------------------------------------------------------

    def seal_bundle(
        self,
        file_path: str,
        tenant: str,
        key_version: Optional[str] = None,
        ledger_path=None,
        source_name: str = "tubz-sealer",
        trusted_keys=None,
    ) -> Dict[str, Any]:
        """Register a sealed bundle: file first (caller's write_tubz),
        bundles row as commit point, then the TUBZ_SEALED lineage block.

        The file is read (v2 verified against the supplied trust set, or
        a trust set built from the local registry for its key_version).
        If the lineage append fails, the bundle is still registered and
        durable — lineage_status stays pending and the reconciler
        completes it; the response says so (design G6).
        """
        from miniHDC.tubz import (
            key_version_public_pem,
            read_tubz,
        )

        ledger_path = Path(ledger_path) if ledger_path else self.ledger_path
        keys = trusted_keys
        if key_version is None:
            # Peek at the header to learn whether this is a v2 file.
            from miniHDC.tubz import TubzHeader, HEADER_SIZE

            with open(file_path, "rb") as f:
                header = TubzHeader.unpack(f.read(HEADER_SIZE))
            key_version = header.key_version
        if key_version is not None and keys is None:
            pem = key_version_public_pem(key_version)
            if pem is not None:
                keys = {
                    key_version: {"public_key_pem": pem, "tenant": tenant}
                }
        handle = read_tubz(file_path, trusted_keys=keys)
        bundle_uuid = str(handle.header.bundle_uuid)
        payload_hash = handle.header.payload_hash.hex()
        signer = handle.signer or key_version
        signature_hex = (
            handle.header.signature_bytes.hex()
            if handle.header.signature_bytes else None
        )
        handle.close()
        self.register_bundle(
            bundle_uuid, file_path, payload_hash,
            handle.key_version, signer, tenant,
        )

        lineage_block = None
        lineage_status = "pending"
        if key_version is not None and ledger_path is not None:
            try:
                from mini_concierge.cli.core.hdc import ChronologicalLedger

                ledger = ChronologicalLedger(ledger_path=str(ledger_path))
                block = ledger.record_evidence(
                    "TUBZ_SEALED",
                    {
                        "bundle_uuid": bundle_uuid,
                        "payload_hash": payload_hash,
                        "key_version": key_version,
                        "signer_key_id": signer,
                        "tenant": tenant,
                        "tubz_path": file_path,
                        "signature_hex": signature_hex,
                    },
                    key_version=key_version,
                    source=f"tenant:{tenant}:source:{source_name}",
                )
                lineage_block = block["block_index"]
                lineage_status = "verified"
            except Exception as exc:
                log.warning(
                    "LINEAGE seal linkage pending for bundle %s: %s",
                    bundle_uuid, exc,
                )
        self.update_bundle_lineage(bundle_uuid, lineage_block, lineage_status)
        row = self.get_bundle(bundle_uuid)
        row["lineage_block"] = lineage_block
        row["lineage_status"] = lineage_status
        return row

    def sweep_orphans(
        self,
        store_dir,
        ledger_path=None,
        trusted_keys=None,
        tenant: Optional[str] = None,
        key_version: Optional[str] = None,
        source_name: str = "sweep",
    ) -> Dict[str, Any]:
        """Orphan reconciliation (design G6): .tubz files in the store
        directory with no bundles row. Verify -> register (v1 as
        unauthenticated, v2 as authenticated with its signer), or
        quarantine + QUARANTINED block. Never a silent delete.
        Runs at startup and on demand (tubz_cmd sweep).
        """
        from miniHDC.tubz import (
            TubzHeader,
            HEADER_SIZE,
            key_version_public_pem,
            read_tubz,
        )

        ledger_path = Path(ledger_path) if ledger_path else self.ledger_path
        store_dir = Path(store_dir)
        quarantine_dir = store_dir / "quarantine"
        report: Dict[str, Any] = {
            "registered": 0, "quarantined": 0, "skipped": [],
            "details": [],
        }
        for path in sorted(store_dir.glob("*.tubz")):
            if self.get_bundle_by_path(str(path)) is not None:
                continue
            try:
                with open(path, "rb") as f:
                    header = TubzHeader.unpack(f.read(HEADER_SIZE))
            except Exception as exc:
                self._quarantine(
                    path, quarantine_dir, ledger_path, tenant, key_version,
                    source_name, f"unreadable header: {exc}",
                )
                report["quarantined"] += 1
                report["details"].append({"file": str(path), "action": "quarantined"})
                continue
            file_key_version = header.key_version
            # Attribute the file before verifying it: a v2 file names its
            # tenant through its signing key, so a quarantine block can
            # be signed even when verification itself fails.
            file_tenant = tenant
            if file_key_version is not None:
                from miniHDC.tubz import key_version_key_id

                file_tenant = key_version_key_id(file_key_version) or tenant
            keys = trusted_keys
            if file_key_version is not None and keys is None:
                pem = key_version_public_pem(file_key_version)
                if pem is not None:
                    keys = {
                        file_key_version: {
                            "public_key_pem": pem, "tenant": file_tenant,
                        }
                    }
            try:
                handle = read_tubz(str(path), trusted_keys=keys)
            except Exception as exc:
                self._quarantine(
                    path, quarantine_dir, ledger_path, file_tenant, key_version,
                    source_name, f"verification failed: {exc}",
                )
                report["quarantined"] += 1
                report["details"].append({"file": str(path), "action": "quarantined"})
                continue
            try:
                signer = handle.signer or file_key_version
                if file_tenant is None:
                    file_tenant = signer or "legacy"
                self.seal_bundle(
                    str(path), tenant=file_tenant,
                    key_version=file_key_version,
                    ledger_path=ledger_path, source_name=source_name,
                    trusted_keys=keys,
                )
                report["registered"] += 1
                report["details"].append({"file": str(path), "action": "registered"})
            except Exception as exc:
                self._quarantine(
                    path, quarantine_dir, ledger_path, file_tenant, key_version,
                    source_name, f"registration failed: {exc}",
                )
                report["quarantined"] += 1
                report["details"].append({"file": str(path), "action": "quarantined"})
            finally:
                handle.close()
        return report

    def _quarantine(
        self, path: Path, quarantine_dir: Path, ledger_path, tenant,
        key_version, source_name, reason: str,
    ) -> None:
        """Move an unverifiable orphan to quarantine + QUARANTINED block.

        The file is moved, never deleted. The ledger block is attempted
        with the sweeping key (passed key_version, else the ACTIVE key
        for the tenant); if no signing key exists, the move still happens
        and the missing block is reported — the file is preserved, which
        is the fail-closed property that matters.
        """
        quarantine_dir.mkdir(parents=True, exist_ok=True)
        dest = quarantine_dir / path.name
        if dest.exists():
            dest = quarantine_dir / f"{path.stem}-{uuid.uuid4().hex[:8]}.tubz"
        shutil.move(str(path), str(dest))
        signing_key = key_version
        if signing_key is None and tenant:
            from miniHDC.tubz import active_key_version_for_tenant

            signing_key = active_key_version_for_tenant(tenant)
        if signing_key is None and ledger_path is not None:
            # Last resort: any ACTIVE key the sweeper can resolve for the
            # signer's tenant is unavailable here; record the quarantine
            # in the report only (the file is preserved).
            log.warning(
                "LINEAGE quarantine of %s recorded without a ledger block "
                "(no signing key): %s", path, reason,
            )
            return
        if ledger_path is None:
            return
        try:
            from mini_concierge.cli.core.hdc import ChronologicalLedger

            ledger = ChronologicalLedger(ledger_path=str(ledger_path))
            ledger.record_evidence(
                "QUARANTINED",
                {
                    "file_path": str(path),
                    "quarantine_path": str(dest),
                    "reason": reason,
                    "tenant": tenant or "unknown",
                },
                key_version=signing_key,
                source=f"tenant:{tenant or 'unknown'}:source:{source_name}",
            )
        except Exception as exc:
            log.warning(
                "LINEAGE QUARANTINED block failed for %s: %s", path, exc
            )

    # -- migration (D-005-7) ---------------------------------------------------

    def is_legacy_migrated(self, json_path: str) -> bool:
        key = f"migrated:{os.path.abspath(json_path)}"
        with self._lock:
            row = self._fetchone("SELECT value FROM meta WHERE key=?", (key,))
            return row is not None

    def _mark_legacy_migrated(self, json_path: str) -> None:
        key = f"migrated:{os.path.abspath(json_path)}"
        with self._lock:
            self._conn.execute(
                "INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)",
                (key, "1"),
            )

    def migrate_legacy_json(
        self,
        json_path: str,
        ledger_path=None,
        key_version: Optional[str] = None,
        tenant: str = "legacy",
    ) -> Dict[str, Any]:
        """Migrate a legacy v2 (or v1 flat) JSON store once into tenant
        ``legacy`` with a MIGRATION ledger block (D-005-7).

        Records keep their versions and histories. The JSON file is
        read-only afterwards: chmod 0o444 (advisory for root) plus the
        meta-table marker — a second migrate raises. The adapter never
        writes JSON again; the marker + raise is the enforcement.
        """
        json_path = os.path.abspath(json_path)
        if self.is_legacy_migrated(json_path):
            raise ValueError(f"legacy JSON already migrated: {json_path}")
        with open(json_path, encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict) and isinstance(data.get("formatVersion"), int):
            if data["formatVersion"] != 2 or not isinstance(data.get("records"), dict):
                raise ValueError(
                    f"unsupported persistence format version: {data.get('formatVersion')!r}"
                )
            records = data["records"]
        elif isinstance(data, dict):
            records = data  # legacy v1 flat format
        else:
            raise ValueError("legacy JSON top-level value must be an object")

        migrated = 0
        for record_id, item in records.items():
            if not isinstance(item, dict) or "vector" not in item or "metadata" not in item:
                raise ValueError(f"corrupt legacy record {record_id!r}")
            version = int(item.get("version", 1))
            history = list(item.get("history") or [])
            metadata = dict(item["metadata"])
            metadata.setdefault(
                "source", f"tenant:{tenant}:source:migration"
            )
            doc = {
                "vector": list(item["vector"]),
                "metadata": metadata,
                "version": version,
                "history": history,
            }
            record_json = json.dumps(doc, sort_keys=True)
            with self._lock:
                try:
                    self._conn.execute("BEGIN IMMEDIATE")
                    try:
                        self._conn.execute(
                            "INSERT INTO records (tenant, record_id, version, "
                            "namespace, tombstone, updated_at, record_json, "
                            "lineage_block, lineage_status) VALUES "
                            "(?, ?, ?, ?, 0, ?, ?, NULL, 'pending')",
                            (tenant, record_id, version,
                             metadata.get("namespace", "default"), _now_iso(),
                             record_json),
                        )
                        for entry in history:
                            self._conn.execute(
                                "INSERT OR IGNORE INTO history (tenant, record_id, "
                                "version, inserted_at, metadata_json, vector_sha256) "
                                "VALUES (?, ?, ?, ?, ?, ?)",
                                (tenant, record_id, int(entry.get("version", 0)),
                                 entry.get("insertedAt", _now_iso()),
                                 json.dumps(entry.get("metadata") or {}, sort_keys=True),
                                 entry.get("vectorSha256", "")),
                            )
                        self._conn.execute(
                            "INSERT OR IGNORE INTO history (tenant, record_id, "
                            "version, inserted_at, metadata_json, vector_sha256) "
                            "VALUES (?, ?, ?, ?, ?, ?)",
                            (tenant, record_id, version,
                             metadata.get("insertedAt", _now_iso()),
                             json.dumps(metadata, sort_keys=True),
                             _vector_sha256(doc["vector"])),
                        )
                        self._conn.execute("COMMIT")
                    except BaseException:
                        try:
                            self._conn.execute("ROLLBACK")
                        except sqlite3.Error:
                            pass
                        raise
                except sqlite3.OperationalError as exc:
                    raise AdapterError(503, f"store temporarily unavailable: {exc}")
            migrated += 1

        migration_block = None
        ledger_path = Path(ledger_path) if ledger_path else self.ledger_path
        if key_version is not None and ledger_path is not None:
            try:
                from mini_concierge.cli.core.hdc import ChronologicalLedger

                ledger = ChronologicalLedger(ledger_path=str(ledger_path))
                block = ledger.record_evidence(
                    "MIGRATION",
                    {
                        "migrated_from": json_path,
                        "record_count": migrated,
                        "tenant": tenant,
                    },
                    key_version=key_version,
                    source=f"tenant:{tenant}:source:migration",
                )
                migration_block = block["block_index"]
                with self._lock:
                    self._conn.execute(
                        "UPDATE records SET lineage_block=?, lineage_status='verified' "
                        "WHERE tenant=?",
                        (migration_block, tenant),
                    )
            except Exception as exc:
                log.warning("LINEAGE MIGRATION block failed: %s", exc)

        self._mark_legacy_migrated(json_path)
        try:
            os.chmod(json_path, 0o444)
        except OSError:
            pass
        return {
            "record_count": migrated,
            "tenant": tenant,
            "migrated_from": json_path,
            "migration_block": migration_block,
        }

    # -- pending-lineage reconciliation ----------------------------------------

    def reconcile_pending_lineage(
        self, ledger, key_version: Optional[str] = None
    ) -> Dict[str, Any]:
        """Complete pending lineage linkage (design G2/G6 reconciler).

        For each record/bundle row with lineage_status pending, write the
        lineage block it is missing — unless a block for that record +
        version (or bundle uuid) already exists, in which case the row is
        linked to it instead of duplicating it. A row whose tenant has no
        ACTIVE key stays pending. Failures leave the row pending; the
        report names them. Called at adapter startup and on demand.
        """
        from miniHDC.tubz import active_key_version_for_tenant

        report: Dict[str, Any] = {
            "records": 0, "bundles": 0, "still_pending": 0, "failures": [],
        }
        try:
            chain = ledger._read_ledger()
        except Exception as exc:
            report["failures"].append(f"ledger unreadable: {exc}")
            return report
        have_record_blocks = {
            (b.get("metadata", {}).get("record_id"),
             b.get("metadata", {}).get("version"))
            for b in chain
            if b.get("event_type") in ("RECORD_INSERTED", "RECORD_UPDATED", "RECORD_DELETED")
        }
        have_record_block_index = {
            (b.get("metadata", {}).get("record_id"),
             b.get("metadata", {}).get("version")): b.get("block_index")
            for b in chain
            if b.get("event_type") in ("RECORD_INSERTED", "RECORD_UPDATED", "RECORD_DELETED")
        }
        have_bundle_blocks = {
            b.get("metadata", {}).get("bundle_uuid"): b.get("block_index")
            for b in chain
            if b.get("event_type") == "TUBZ_SEALED"
        }

        with self._lock:
            pending_records = self._fetchall(
                "SELECT * FROM records WHERE lineage_status='pending'"
            )
            pending_bundles = self._fetchall(
                "SELECT * FROM bundles WHERE lineage_status='pending'"
            )
        for row in pending_records:
            tenant = row["tenant"]
            record_id = row["record_id"]
            version = row["version"]
            key = (record_id, version)
            if key in have_record_blocks:
                self.update_lineage(
                    tenant, record_id, have_record_block_index[key], "verified"
                )
                report["records"] += 1
                continue
            signing_key = key_version or active_key_version_for_tenant(tenant)
            if signing_key is None:
                report["still_pending"] += 1
                continue
            try:
                doc = json.loads(row["record_json"])
                metadata = dict(doc.get("metadata") or {})
                event = "RECORD_DELETED" if row["tombstone"] else (
                    "RECORD_INSERTED" if version == 1 else "RECORD_UPDATED"
                )
                previous = 0
                history = self.history_rows(tenant, record_id)
                priors = [h["version"] for h in history if h["version"] < version]
                if priors:
                    previous = max(priors)
                block = ledger.record_evidence(
                    event,
                    {
                        "record_id": record_id,
                        "tenant": tenant,
                        "source": metadata.get(
                            "source", f"tenant:{tenant}:source:slm-adapter"
                        ),
                        "source_hash": metadata.get("sourceHash"),
                        "vector_sha256": _vector_sha256(doc.get("vector") or []),
                        "version": version,
                        "previous_version": previous,
                    },
                    key_version=signing_key,
                    source=metadata.get(
                        "source", f"tenant:{tenant}:source:slm-adapter"
                    ),
                )
                self.update_lineage(tenant, record_id, block["block_index"], "verified")
                report["records"] += 1
            except Exception as exc:
                report["still_pending"] += 1
                report["failures"].append(f"{tenant}/{record_id}: {exc}")
        for row in pending_bundles:
            bundle_uuid = row["bundle_uuid"]
            if bundle_uuid in have_bundle_blocks:
                self.update_bundle_lineage(
                    bundle_uuid, have_bundle_blocks[bundle_uuid], "verified"
                )
                report["bundles"] += 1
                continue
            tenant = row["tenant"] or "unknown"
            signing_key = key_version or active_key_version_for_tenant(tenant)
            if signing_key is None:
                report["still_pending"] += 1
                continue
            try:
                block = ledger.record_evidence(
                    "TUBZ_SEALED",
                    {
                        "bundle_uuid": bundle_uuid,
                        "payload_hash": row["payload_hash"],
                        "key_version": row["key_version"],
                        "signer_key_id": row["signer"],
                        "tenant": tenant,
                        "tubz_path": row["file_path"],
                        "signature_hex": None,
                    },
                    key_version=signing_key,
                    source=f"tenant:{tenant}:source:reconciler",
                )
                self.update_bundle_lineage(bundle_uuid, block["block_index"], "verified")
                report["bundles"] += 1
            except Exception as exc:
                report["still_pending"] += 1
                report["failures"].append(f"bundle {bundle_uuid}: {exc}")
        return report
