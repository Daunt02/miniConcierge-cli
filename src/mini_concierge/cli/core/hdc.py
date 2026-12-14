import hashlib
import json
import logging
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

log = logging.getLogger(__name__)

# Evidence event types (design G2 + G6): lineage blocks that MUST be
# signed. GENESIS and HVM_EXECUTION are historical/unsigned and are NOT
# evidence types — verify_chain does not require signatures for them.
EVIDENCE_EVENT_TYPES = frozenset({
    "TUBZ_SEALED",
    "RECORD_INSERTED",
    "RECORD_UPDATED",
    "RECORD_DELETED",
    "MIGRATION",
    "QUARANTINED",
})


def build_merkle_tree(leaves: List[str]) -> Tuple[str, List[List[str]]]:
    """Builds a binary Merkle tree from leaf hashes. Returns (root_hash, levels)."""
    if not leaves:
        return "0" * 64, []

    current_level = list(leaves)
    levels = [current_level]
    while len(current_level) > 1:
        next_level = []
        for i in range(0, len(current_level), 2):
            left = current_level[i]
            right = current_level[i+1] if i+1 < len(current_level) else left
            combined = (left + right).encode("utf-8")
            next_level.append(hashlib.sha256(combined).hexdigest())
        current_level = next_level
        levels.append(current_level)
    return current_level[0], levels


def get_merkle_proof(leaves: List[str], leaf_index: int) -> List[Dict[str, str]]:
    """Generates Merkle inclusion proof for a leaf index."""
    _, levels = build_merkle_tree(leaves)
    if not levels or leaf_index >= len(leaves):
        return []

    proof = []
    idx = leaf_index
    for level in levels[:-1]:
        if idx % 2 == 0:
            sibling_idx = idx + 1 if idx + 1 < len(level) else idx
            proof.append({"hash": level[sibling_idx], "dir": "right"})
        else:
            proof.append({"hash": level[idx - 1], "dir": "left"})
        idx = idx // 2
    return proof


import os
import sys


class FileLock:
    """A cross-platform file lock for concurrency control.

    Reentrant per (process, thread, lock path): a nested acquire from the
    same thread increments a refcount and returns immediately, so code
    that holds the lock may call helpers that acquire it again. The OS
    lock is taken only on the outermost acquire and released only when
    the refcount reaches zero. Cross-process and cross-thread exclusion
    are unchanged: a different process or thread still contends on the
    OS lock.

    Lock files are never unlinked. The lock is the OS lock on the open
    file, not the file's existence: unlinking on release would let a
    waiter blocked on the unlinked inode and a newcomer that creates a
    fresh inode at the same path both hold the lock. The empty
    ``.lock`` file persisting beside its target after release is
    intentional — do not "clean it up". Removing a stale lock file is
    the operator's cleanup concern, never the holder's.
    """

    import threading as _threading

    # (pid, thread_id, resolved lock path) -> {"count": int, "fd": file}
    _registry: dict[tuple[int, int, str], dict[str, Any]] = {}
    _registry_guard = _threading.Lock()

    def _clear_registry_after_fork():
        # A forked child must never believe it holds the parent's locks.
        # The pid in the key already makes inherited entries inert; this
        # drops them (and any inherited guard state) outright.
        FileLock._registry = {}
        FileLock._registry_guard = FileLock._threading.Lock()

    if hasattr(os, "register_at_fork"):
        os.register_at_fork(after_in_child=_clear_registry_after_fork)

    def __init__(self, file_path: Path):
        self.lock_path = file_path.with_suffix(file_path.suffix + ".lock")
        self.fd = None
        self._key = None

    def __enter__(self):
        key = (
            os.getpid(),
            FileLock._threading.get_ident(),
            os.path.realpath(str(self.lock_path)),
        )
        with FileLock._registry_guard:
            entry = FileLock._registry.get(key)
            if entry is not None:
                entry["count"] += 1
                self._key = key
                self.fd = entry["fd"]
                return self
        # Outermost acquire for this (pid, thread, path). The OS lock is
        # taken without holding the registry guard: flock/msvcrt may
        # block, and the guard must stay free so the current holder can
        # release.
        fd = open(self.lock_path, "w")
        if sys.platform == "win32":
            import msvcrt
            try:
                msvcrt.locking(fd.fileno(), msvcrt.LK_LOCK, 1)
            except Exception:
                pass
        else:
            import fcntl
            try:
                fcntl.flock(fd, fcntl.LOCK_EX)
            except Exception:
                pass
        with FileLock._registry_guard:
            FileLock._registry[key] = {"count": 1, "fd": fd}
        self._key = key
        self.fd = fd
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        if self._key is None:
            return
        fd = None
        with FileLock._registry_guard:
            entry = FileLock._registry.get(self._key)
            if entry is None:
                self._key = None
                return
            entry["count"] -= 1
            if entry["count"] > 0:
                self._key = None
                return
            fd = entry["fd"]
            del FileLock._registry[self._key]
        self._key = None
        if fd:
            if sys.platform == "win32":
                import msvcrt
                try:
                    fd.seek(0)
                    msvcrt.locking(fd.fileno(), msvcrt.LK_UNLCK, 1)
                except Exception:
                    pass
            else:
                import fcntl
                try:
                    fcntl.flock(fd, fcntl.LOCK_UN)
                except Exception:
                    pass
            fd.close()


class ChronologicalLedger:
    """
    miniHDC (Hyper-Dimensional Chronology) Core Ledger.
    Maintains an immutable, append-only federated block structure of HVM execution states,
    backed by a binary Merkle Tree integrity root.

    Temporal semantics (MINIHDC-HARDEN-007/008, design §4):
    ``timestamp`` is DEFINED as observation-time — the wall-clock UTC
    time the ledger wrote the block — retroactively, for every block
    including pre-007 ones. No field was renamed. ``event_time`` is
    the time the underlying event happened, caller-supplied, never
    defaulted: a block that carries none has ``event_time`` null,
    meaning event-time unknown (never the observation-time). Skew
    (event_time − observation_time) is evidence, never a fault.
    """
    # Evidence event types (design G2 + G6). New evidence blocks MUST be
    # signed; verify_chain rejects an unsigned evidence block.
    EVIDENCE_EVENT_TYPES = EVIDENCE_EVENT_TYPES

    def __init__(self, ledger_path: str = ".miniconcierge/hdc_ledger.json"):
        self.ledger_path = Path(ledger_path)
        self.blocks_dir = self.ledger_path.parent / (self.ledger_path.stem + "_blocks")
        self.manifest_path = self.ledger_path.parent / (self.ledger_path.stem + "_manifest.json")
        # Fail-loud record (design G2): vector-store failures during a
        # block write are warned loudly AND recorded here, never silently
        # swallowed. The block itself is durable; the vector index is
        # rebuildable, so the write proceeds (bounded fallback).
        self.vector_store_failures: List[str] = []

        self.blocks_dir.mkdir(parents=True, exist_ok=True)

        from mini_concierge.cli.core.vector_store import HdcVectorStore
        self.vector_store = HdcVectorStore(
            db_path=str(self.ledger_path.parent / (self.ledger_path.stem + "_vector_store.db"))
        )

        with FileLock(self.manifest_path):
            # Initialize if neither legacy nor federated exists
            if not any(self.blocks_dir.glob("block_*.json")) and not self.ledger_path.exists():
                genesis = {
                    "block_index": 0,
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                    # MINIHDC-HARDEN-008 (design §4.2): timestamp is
                    # observation-time; a pre-007 block's event-time is
                    # unknown, stated as null, never defaulted.
                    "event_time": None,
                    "event_type": "GENESIS",
                    "metadata": {},
                    "prev_hash": "0" * 64,
                    "merkle_root": "0" * 64
                }
                genesis["block_hash"] = self._compute_block_hash(genesis)
                # MINIHDC-HARDEN-006 (G2 finding): the single-leaf Merkle
                # root of a genesis-only chain is the genesis block hash
                # itself — build_merkle_tree([h]) == h. The pin wrote
                # "0"*64 here, so verify_chain() raised "Merkle Root
                # mismatch!" on every fresh (genesis-only) ledger, which
                # is the state every new store starts in. merkle_root is
                # excluded from _compute_block_hash, so the block hash is
                # unchanged by this correction.
                genesis["merkle_root"] = genesis["block_hash"]
                self._write_block(genesis)
                self._write_manifest(1, genesis["block_hash"], genesis["merkle_root"], frontier=[genesis["block_hash"]])
                # Update legacy JSON for backward compatibility
                self._write_legacy_json([genesis])
            elif self.ledger_path.exists() and not any(self.blocks_dir.glob("block_*.json")):
                # Auto-migrate legacy to federated
                self._migrate_legacy_to_federated()

    def _append_to_frontier(self, frontier: List[str], leaf_hash: str) -> List[str]:
        new_frontier = list(frontier)
        carry = leaf_hash
        level = 0
        while level < len(new_frontier):
            if new_frontier[level] is not None:
                left = new_frontier[level]
                combined = (left + carry).encode("utf-8")
                carry = hashlib.sha256(combined).hexdigest()
                new_frontier[level] = None
                level += 1
            else:
                new_frontier[level] = carry
                return new_frontier
        new_frontier.append(carry)
        return new_frontier

    def _compute_frontier_root(self, frontier: List[str]) -> str:
        active_nodes = [node for node in frontier if node is not None]
        if not active_nodes:
            return "0" * 64
        current = None
        for node in active_nodes:
            if current is None:
                current = node
            else:
                combined = (node + current).encode("utf-8")
                current = hashlib.sha256(combined).hexdigest()
        return current

    def _migrate_legacy_to_federated(self):
        """Rebuild federated block files from the legacy JSON mirror.

        FAIL-LOUD (design G2): the old blanket swallow is gone. A corrupt
        legacy mirror or a failed rewrite raises instead of silently
        leaving the ledger half-migrated — the caller decides what a
        failed migration means (the adapter marks lineage pending).
        """
        with open(self.ledger_path, encoding='utf-8') as f:
            chain = json.load(f)
        # Clear old block files
        for bf in self.blocks_dir.glob("block_*.json"):
            try:
                bf.unlink()
            except Exception:
                pass
        for block in chain:
            self._write_block(block)
        if chain:
            last_block = chain[-1]
            # Reconstruct frontier incrementally
            frontier = []
            for b in chain:
                frontier = self._append_to_frontier(frontier, b["block_hash"])
            self._write_manifest(len(chain), last_block["block_hash"], last_block.get("merkle_root", "0" * 64), frontier=frontier)

    def _read_ledger(self) -> List[Dict]:
        with FileLock(self.manifest_path):
            block_files = sorted(self.blocks_dir.glob("block_*.json"))

            # If legacy ledger exists, verify if it differs from the federated blocks.
            # FAIL-LOUD (design G2, bounded fallback): an UNREADABLE mirror
            # no longer swallows the comparison — it logs loudly and the
            # federated blocks (authoritative) are used. A mirror that
            # READS but differs still triggers migration, and a migration
            # failure now propagates instead of being swallowed.
            if self.ledger_path.exists():
                legacy_chain = None
                try:
                    with open(self.ledger_path, encoding='utf-8') as f:
                        legacy_chain = json.load(f)
                except Exception as exc:
                    log.warning(
                        "LINEAGE ledger mirror unreadable (%s): proceeding "
                        "with federated blocks; the mirror will be rebuilt "
                        "on the next write: %s",
                        self.ledger_path, exc,
                    )
                if legacy_chain is not None:
                    mismatch = False
                    if len(legacy_chain) != len(block_files):
                        mismatch = True
                    else:
                        for i, block in enumerate(legacy_chain):
                            # Load federated block for exact dictionary comparison
                            with open(block_files[i], encoding='utf-8') as f_fb:
                                fb_block = json.load(f_fb)
                            if block != fb_block:
                                mismatch = True
                                break

                    if mismatch:
                        self._migrate_legacy_to_federated()
                        block_files = sorted(self.blocks_dir.glob("block_*.json"))

            if not block_files:
                # Fallback to legacy if present
                if self.ledger_path.exists():
                    self._migrate_legacy_to_federated()
                    block_files = sorted(self.blocks_dir.glob("block_*.json"))

            chain = []
            for bf in block_files:
                with open(bf, encoding='utf-8') as f:
                    chain.append(json.load(f))
            return chain

    def _write_block(self, block: Dict):
        filename = f"block_{block['block_index']:06d}_{block['block_hash']}.json"
        with open(self.blocks_dir / filename, 'w', encoding='utf-8') as f:
            json.dump(block, f, indent=2)
        try:
            self.vector_store.upsert_block(block, current_step=block['block_index'])
        except Exception as exc:
            # FAIL-LOUD (design G2, bounded fallback): the vector store is
            # a secondary index, not the ledger — the block itself is
            # already durable. The failure is warned loudly and recorded
            # on the instance instead of being swallowed.
            msg = (
                f"LINEAGE vector-store index degraded: upsert_block failed "
                f"for block {block.get('block_index')} ({exc}); the ledger "
                f"block is durable, the vector index is rebuildable."
            )
            log.warning(msg)
            self.vector_store_failures.append(msg)

    def _write_manifest(self, height: int, last_hash: str, merkle_root: str, frontier: Optional[List[str]] = None):
        if frontier is None:
            # Reconstruct from chain
            block_files = sorted(self.blocks_dir.glob("block_*.json"))
            frontier = []
            for bf in block_files:
                with open(bf, encoding='utf-8') as f:
                    b = json.load(f)
                frontier = self._append_to_frontier(frontier, b["block_hash"])

        manifest = {
            "height": height,
            "last_hash": last_hash,
            "merkle_root": merkle_root,
            "frontier": frontier,
            "updated_at": datetime.now(timezone.utc).isoformat()
        }
        with open(self.manifest_path, 'w', encoding='utf-8') as f:
            json.dump(manifest, f, indent=2)

    def _write_legacy_json(self, chain: List[Dict]):
        with open(self.ledger_path, 'w', encoding='utf-8') as f:
            json.dump(chain, f, indent=2)

    def _compute_block_hash(self, block: Dict) -> str:
        # Hash all fields except block_hash and merkle_root — and except
        # signature and key_version (design G2): the signature covers the
        # block hash, so it cannot be part of it. Backward-compatible:
        # existing unsigned blocks have neither field.
        block_copy = {k: v for k, v in block.items() if k not in ("block_hash", "merkle_root", "signature", "key_version")}
        block_bytes = json.dumps(block_copy, sort_keys=True).encode('utf-8')
        return hashlib.sha256(block_bytes).hexdigest()

    def record_execution(self, tubz_path: str, drifts: Dict[str, str], event_log_hash: str | None = None, drift_points: list | None = None):
        """
        Records the intercepted state drifts of an HVM execution into the ledger.

        v2.36 (UM-2.36-ΔDeterminism):
            - ``event_log_hash``: authoritative EventLog run hash referenced by the
              RunReceipt.
            - ``drift_points``: optional typed DriftPoint[] list (MC-050) for forensic
              classification instead of opaque drift records.
        """
        with FileLock(self.manifest_path):
            chain = self._read_ledger()
            last_block = chain[-1]

            # Only store metadata (sizes and hash), not raw strings, to prevent bloat
            drift_metadata = {}
            for filepath, content in drifts.items():
                drift_metadata[filepath] = {
                    "size_bytes": len(content),
                    "content_hash": hashlib.sha256(content.encode('utf-8')).hexdigest()
                }

            # Typed drift classification (MC-050) when provided.
            typed_drifts = []
            if drift_points:
                for dp in drift_points:
                    typed_drifts.append(dp.model_dump(mode="json") if hasattr(dp, "model_dump") else dict(dp))

            new_block = {
                "block_index": last_block["block_index"] + 1,
                "timestamp": datetime.now(timezone.utc).isoformat(),
                # MINIHDC-HARDEN-008 (design §4.2): HVM_EXECUTION is a
                # historical block type; its event-time is unknown.
                "event_time": None,
                "event_type": "HVM_EXECUTION",
                "metadata": {
                    "tubz_source": tubz_path,
                    "state_drifts_count": len(drifts),
                    "drifts": drift_metadata,
                    "event_log_hash": event_log_hash,
                    "drift_points": typed_drifts
                },
                "prev_hash": last_block["block_hash"],
                "payload": {
                    "manifest": {
                        "prompt": f"Executed {tubz_path}"
                    }
                }
            }

            # Compute block hash
            new_block["block_hash"] = self._compute_block_hash(new_block)

            # Read frontier from manifest
            frontier = []
            if self.manifest_path.exists():
                try:
                    with open(self.manifest_path, encoding='utf-8') as f:
                        m = json.load(f)
                    frontier = m.get("frontier", [])
                except Exception:
                    pass

            # O(log N) Incremental update of the frontier
            new_frontier = self._append_to_frontier(frontier, new_block["block_hash"])

            # Compute Merkle Root incrementally from frontier
            root = self._compute_frontier_root(new_frontier)

            # Fallback check to ensure 100% cryptographic parity with build_merkle_tree
            block_hashes = [b["block_hash"] for b in chain] + [new_block["block_hash"]]
            full_tree_root, _ = build_merkle_tree(block_hashes)
            if root != full_tree_root:
                root = full_tree_root  # Ensure absolute parity

            new_block["merkle_root"] = root

            # Write to federated blocks and update manifest
            self._write_block(new_block)
            self._write_manifest(len(block_hashes), new_block["block_hash"], root, frontier=new_frontier)

            # Sync to legacy JSON
            chain.append(new_block)
            self._write_legacy_json(chain)

    def verify_chain(self) -> bool:
        """
        Cryptographically verifies the entire HDC ledger chain including Merkle root.
        """
        chain = self._read_ledger()

        block_hashes = []
        for i in range(len(chain)):
            current = chain[i]
            block_hashes.append(current["block_hash"])

            # Verify self hash
            if current["block_hash"] != self._compute_block_hash(current):
                raise PermissionError(f"HDC INTEGRITY FAULT: Block {current['block_index']} hash is invalid!")

            # Evidence blocks MUST be signed (design G2): an unsigned
            # evidence block is a malformed block and the chain is
            # rejected. GENESIS and HVM_EXECUTION are historical and
            # unsigned by design; they are not evidence types.
            if current.get("event_type") in EVIDENCE_EVENT_TYPES:
                if not current.get("signature") or not current.get("key_version"):
                    raise PermissionError(
                        f"HDC INTEGRITY FAULT: Block {current['block_index']} "
                        f"is an unsigned evidence block "
                        f"({current.get('event_type')}); evidence blocks "
                        f"must carry signature + key_version."
                    )

            if i > 0:
                prev = chain[i-1]
                if current["prev_hash"] != prev["block_hash"]:
                    raise PermissionError(f"HDC INTEGRITY FAULT: Block {current['block_index']} prev_hash mismatch!")

        # Verify Merkle Root
        root, _ = build_merkle_tree(block_hashes)
        if chain[-1].get("merkle_root") and chain[-1]["merkle_root"] != root:
             raise PermissionError("HDC INTEGRITY FAULT: Merkle Root mismatch!")

        return True

    def temporal_anomalies(
        self, chain: Optional[list[dict[str, Any]]] = None
    ) -> list[str]:
        """Temporal anomalies in a chain (design §4.3, C-T2-3/C-T2-4).

        Reports, never faults: (a) observation-time inversions — a
        block whose ``timestamp`` precedes its predecessor's, naming
        both block hashes; (b) skew — event_time − observation_time
        for every block carrying both, in either direction (an event
        in the "future" relative to observation, or a late-arriving
        event), naming the block hash; (c) unknown event-times —
        every block whose ``event_time`` is null (including pre-007
        blocks, which carry no event-time by design). Purely a
        function of stored fields: no wall clock is read, so the
        result is deterministic for a given chain (replay is
        clock-free). An inversion or a skew is evidence, never a
        chain fault — verify_chain does not call this.
        """
        if chain is None:
            chain = self._read_ledger()
        anomalies: list[str] = []

        def _parse(value: Any) -> Optional[datetime]:
            if not isinstance(value, str):
                return None
            try:
                parsed = datetime.fromisoformat(value)
            except ValueError:
                return None
            return parsed

        previous: Optional[dict[str, Any]] = None
        for block in chain:
            index = block.get("block_index")
            block_hash = block.get("block_hash")
            timestamp = _parse(block.get("timestamp"))
            event_time = _parse(block.get("event_time"))
            if timestamp is None:
                anomalies.append(
                    f"block {index} ({block_hash}): unparseable "
                    f"observation-time timestamp {block.get('timestamp')!r}"
                )
            elif previous is not None:
                prev_ts = _parse(previous.get("timestamp"))
                if prev_ts is not None and timestamp < prev_ts:
                    anomalies.append(
                        f"observation-time inversion: block {index} "
                        f"timestamp {block.get('timestamp')} < block "
                        f"{previous.get('block_index')} timestamp "
                        f"{previous.get('timestamp')} "
                        f"(block hashes {block_hash} < "
                        f"{previous.get('block_hash')})"
                    )
            if event_time is None:
                anomalies.append(
                    f"block {index} ({block_hash}): event-time unknown"
                )
            elif timestamp is not None and event_time != timestamp:
                if event_time > timestamp:
                    anomalies.append(
                        f"block {index} ({block_hash}): event_time > "
                        f"observation_time skew: event_time "
                        f"{block.get('event_time')} after observation-time "
                        f"{block.get('timestamp')}"
                    )
                else:
                    anomalies.append(
                        f"block {index} ({block_hash}): event_time < "
                        f"observation_time skew (late-arriving event): "
                        f"event_time {block.get('event_time')} before "
                        f"observation-time {block.get('timestamp')}"
                    )
            previous = block
        return anomalies

    def _atomic_write_json(self, path: Path, data: Any) -> None:
        """Write JSON atomically (temp in the same dir + fsync + replace)."""
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = path.with_name(f".{path.name}.tmp-{os.getpid()}")
        with open(tmp_path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_path, path)

    def record_evidence(
        self,
        event_type: str,
        metadata: Dict[str, Any],
        key_version: Optional[str] = None,
        source: Optional[str] = None,
        event_time: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Append a signed evidence block — the lineage write path (G2).

        No FileLock is used anywhere in this path (the fail-open FileLock
        is forbidden for evidence coordination, design G2/G4). The block
        file is written with O_EXCL (bounded retry on index collision,
        dedup by block hash); the legacy mirror is updated first (it is
        the repair authority — a crash after the mirror leaves a phantom
        the next read materializes), then the block file, then the
        manifest (frontier reconstructed from the chain, so a stale
        manifest self-corrects). Any failure raises — fail loud; the
        caller (adapter/registry) marks lineage pending and the
        reconciler completes it. There is no anonymous lineage: metadata
        must carry tenant, and a source must be supplied. Evidence blocks
        MUST be signed: key_version is required, the key must be ACTIVE,
        and the signature covers the block hash.

        MINIHDC-HARDEN-008 (design §3/§4): ``event_time`` is the
        caller-supplied time the underlying event happened (ISO-8601
        with an explicit timezone offset); None means event-time
        unknown, never defaulted to the observation-time. A malformed
        value raises ValueError and writes nothing. The field is part
        of the block hash for new blocks (old blocks lack the key, so
        their hashes are unchanged).
        """
        if event_type not in EVIDENCE_EVENT_TYPES:
            raise ValueError(f"{event_type!r} is not an evidence event type")
        if not isinstance(metadata, dict):
            raise ValueError("evidence metadata must be a mapping")
        if not metadata.get("tenant"):
            raise ValueError("evidence blocks require a tenant in metadata")
        if not source:
            raise ValueError("evidence blocks require a source (no anonymous lineage)")
        if not key_version:
            raise ValueError(
                "evidence blocks must be signed: key_version is required"
            )
        if event_time is not None:
            from miniHDC.registry import parse_iso8601_tz

            parse_iso8601_tz(event_time, "eventTime")
        from miniHDC.tubz import key_version_state

        state = key_version_state(key_version)
        if state is not None and state != "ACTIVE":
            raise ValueError(
                f"cannot sign evidence with key version {key_version!r}: "
                f"state is {state} (only ACTIVE keys sign)"
            )
        from mini_concierge.cli.core.crypto import sign_payload_with_version

        meta = dict(metadata)
        meta["source"] = source

        chain = self._read_ledger()
        if not chain:
            raise RuntimeError("ledger chain is empty; cannot append evidence")

        last_block = chain[-1]
        new_block = {
            "block_index": last_block["block_index"] + 1,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "event_time": event_time,
            "event_type": event_type,
            "metadata": meta,
            "prev_hash": last_block["block_hash"],
        }
        # Frontier reconstructed from the chain (not the manifest): a
        # stale manifest after a crash self-corrects on the next append.
        frontier: List[str] = []
        for b in chain:
            frontier = self._append_to_frontier(frontier, b["block_hash"])
        new_block["block_hash"] = self._compute_block_hash(new_block)
        new_frontier = self._append_to_frontier(frontier, new_block["block_hash"])
        root = self._compute_frontier_root(new_frontier)
        block_hashes = [b["block_hash"] for b in chain] + [new_block["block_hash"]]
        full_tree_root, _ = build_merkle_tree(block_hashes)
        if root != full_tree_root:
            root = full_tree_root  # Ensure absolute parity
        new_block["merkle_root"] = root

        # Sign the block hash (D-006-6: the secret parameter is never
        # passed and never used).
        record = sign_payload_with_version(
            new_block["block_hash"].encode("utf-8"), version_id=key_version
        )
        new_block["signature"] = record["signature"]
        new_block["key_version"] = record["key_version"]

        # Mirror first (repair authority), then block file (O_EXCL),
        # then manifest. Any failure raises — fail loud.
        new_chain = chain + [new_block]
        self._atomic_write_json(self.ledger_path, new_chain)
        filename = f"block_{new_block['block_index']:06d}_{new_block['block_hash']}.json"
        target = self.blocks_dir / filename
        for _attempt in range(10):
            try:
                fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
                try:
                    with os.fdopen(fd, "w", encoding="utf-8") as f:
                        json.dump(new_block, f, indent=2)
                        f.flush()
                        os.fsync(f.fileno())
                except BaseException:
                    try:
                        os.unlink(target)
                    except OSError:
                        pass
                    raise
                break
            except FileExistsError:
                # A concurrent writer (or the mirror-repair path) already
                # materialized this block: dedup by block hash.
                existing = self._read_ledger()
                if any(b.get("block_hash") == new_block["block_hash"] for b in existing):
                    return new_block
                # Otherwise our index collided with a different block:
                # re-read and retry with the next index.
                chain = existing
                if not chain:
                    raise RuntimeError("ledger chain is empty; cannot append evidence")
                last_block = chain[-1]
                new_block["block_index"] = last_block["block_index"] + 1
                new_block["prev_hash"] = last_block["block_hash"]
                new_block["block_hash"] = self._compute_block_hash(new_block)
                record = sign_payload_with_version(
                    new_block["block_hash"].encode("utf-8"), version_id=key_version
                )
                new_block["signature"] = record["signature"]
                new_block["key_version"] = record["key_version"]
                filename = f"block_{new_block['block_index']:06d}_{new_block['block_hash']}.json"
                target = self.blocks_dir / filename
                self._atomic_write_json(self.ledger_path, chain + [new_block])
        else:
            raise RuntimeError("could not append evidence block after 10 attempts")

        # The vector-store index is best-effort here (bounded fallback:
        # loud warning + recorded failure, the block is durable).
        try:
            self.vector_store.upsert_block(new_block, current_step=new_block["block_index"])
        except Exception as exc:
            msg = (
                f"LINEAGE vector-store index degraded: upsert_block failed "
                f"for block {new_block['block_index']} ({exc}); the ledger "
                f"block is durable, the vector index is rebuildable."
            )
            log.warning(msg)
            self.vector_store_failures.append(msg)

        manifest = {
            "height": len(new_chain),
            "last_hash": new_block["block_hash"],
            "merkle_root": root,
            "frontier": new_frontier,
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }
        self._atomic_write_json(self.manifest_path, manifest)
        return new_block

    def verify_lineage(
        self,
        record_id: str,
        tenant: Optional[str] = None,
        chain: Optional[List[Dict[str, Any]]] = None,
    ) -> Dict[str, Any]:
        """Re-check a record's lineage (design G2).

        (1) verify the chain (hash, linkage, Merkle root, unsigned
        evidence rejection) unless the caller already verified it and
        passes ``chain``; (2) verify each of the record's blocks'
        signatures against its recorded key_version (REVOKED fails
        closed); (3) verify a referenced bundle's v2 signature where a
        block names one (tubz_path). The result is a verdict, never
        silent trust: {lineage_verified, blocks_checked, failures}.
        A record with no lineage blocks is lineage_verified False with
        reason no-lineage-blocks. Verification failures never raise —
        they fail closed in the verdict — except that a caller-supplied
        chain is trusted as verified (the adapter batches one chain
        check per query).
        """
        failures: List[str] = []
        if chain is None:
            try:
                self.verify_chain()
            except Exception as exc:
                return {
                    "lineage_verified": False,
                    "blocks_checked": 0,
                    "failures": [f"LINEAGE_UNVERIFIED: chain fault: {exc}"],
                    # MINIHDC-HARDEN-008 (C-T2-1): the verdict carries
                    # the chain's temporal anomalies on every path. No
                    # chain could be read here, so none can be listed.
                    "anomalies": [],
                }
            try:
                chain = self._read_ledger()
            except Exception as exc:
                return {
                    "lineage_verified": False,
                    "blocks_checked": 0,
                    "failures": [f"LINEAGE_UNVERIFIED: ledger unreadable: {exc}"],
                    "anomalies": [],
                }

        record_blocks = [
            b for b in chain
            if b.get("event_type") in ("RECORD_INSERTED", "RECORD_UPDATED", "RECORD_DELETED")
            and b.get("metadata", {}).get("record_id") == record_id
            and (tenant is None or b.get("metadata", {}).get("tenant") == tenant)
        ]
        if not record_blocks:
            return {
                "lineage_verified": False,
                "blocks_checked": 0,
                "failures": ["no-lineage-blocks"],
                "anomalies": self.temporal_anomalies(chain),
            }

        try:
            from miniHDC.tubz import (
                _verify_ed25519,
                key_version_public_pem,
                key_version_state,
            )
        except ImportError:
            return {
                "lineage_verified": False,
                "blocks_checked": 0,
                "failures": ["LINEAGE_UNVERIFIED: key resolution unavailable"],
                "anomalies": self.temporal_anomalies(chain),
            }

        for block in record_blocks:
            index = block.get("block_index")
            key_version = block.get("key_version")
            signature = block.get("signature")
            if not signature or not key_version:
                failures.append(f"block {index}: missing signature")
                continue
            state = key_version_state(key_version)
            if state == "REVOKED":
                failures.append(f"block {index}: key {key_version} REVOKED")
                continue
            public_pem = key_version_public_pem(key_version)
            if public_pem is None:
                failures.append(f"block {index}: unknown key {key_version}")
                continue
            try:
                signature_bytes = bytes.fromhex(signature)
            except ValueError:
                failures.append(f"block {index}: malformed signature")
                continue
            if not _verify_ed25519(
                public_pem, signature_bytes, block["block_hash"].encode("utf-8")
            ):
                failures.append(f"block {index}: bad signature")
                continue
            # (3) A block naming a bundle: re-verify the bundle's v2
            # signature against the local registry for its key version.
            tubz_path = block.get("metadata", {}).get("tubz_path")
            if tubz_path:
                bundle_failure = self._verify_referenced_bundle(tubz_path, block)
                if bundle_failure is not None:
                    failures.append(f"block {index}: {bundle_failure}")

        return {
            "lineage_verified": not failures,
            # Blocks examined (not merely blocks that passed): the
            # verdict names how many of the record's blocks were checked.
            "blocks_checked": len(record_blocks),
            "failures": failures,
            # MINIHDC-HARDEN-008 (C-T2-1): temporal anomalies are
            # evidence on the verdict, never a failure mode.
            "anomalies": self.temporal_anomalies(chain),
        }

    def verify_evidence_signatures(self) -> Dict[str, Any]:
        """Verify every evidence block's signature in the chain.

        Runs verify_chain() first (hash, linkage, Merkle root, unsigned
        evidence rejection), then checks each evidence block's signature
        against its recorded key_version (REVOKED fails closed). Returns
        {"verified": bool, "blocks_checked": int, "failures": [...]}.
        Used by the ledger CLI's --lineage audit mode.
        """
        try:
            self.verify_chain()
        except Exception as exc:
            return {
                "verified": False,
                "blocks_checked": 0,
                "failures": [f"LINEAGE_UNVERIFIED: chain fault: {exc}"],
            }
        try:
            from miniHDC.tubz import (
                _verify_ed25519,
                key_version_public_pem,
                key_version_state,
            )
        except ImportError:
            return {
                "verified": False,
                "blocks_checked": 0,
                "failures": ["LINEAGE_UNVERIFIED: key resolution unavailable"],
            }
        chain = self._read_ledger()
        evidence = [b for b in chain if b.get("event_type") in EVIDENCE_EVENT_TYPES]
        failures: List[str] = []
        for block in evidence:
            index = block.get("block_index")
            key_version = block.get("key_version")
            signature = block.get("signature")
            if not signature or not key_version:
                failures.append(f"block {index}: missing signature")
                continue
            if key_version_state(key_version) == "REVOKED":
                failures.append(f"block {index}: key {key_version} REVOKED")
                continue
            public_pem = key_version_public_pem(key_version)
            if public_pem is None:
                failures.append(f"block {index}: unknown key {key_version}")
                continue
            try:
                signature_bytes = bytes.fromhex(signature)
            except ValueError:
                failures.append(f"block {index}: malformed signature")
                continue
            if not _verify_ed25519(
                public_pem, signature_bytes, block["block_hash"].encode("utf-8")
            ):
                failures.append(f"block {index}: bad signature")
        return {
            "verified": not failures,
            "blocks_checked": len(evidence),
            "failures": failures,
        }

    def _verify_referenced_bundle(
        self, tubz_path: str, block: Dict[str, Any]
    ) -> Optional[str]:
        """Verify a lineage block's referenced bundle (G1), or None if OK.

        Returns a failure string, or None when the bundle verifies.
        """
        try:
            from miniHDC.tubz import key_version_public_pem, read_tubz
        except ImportError:
            return "LINEAGE_UNVERIFIED: bundle verification unavailable"
        key_version = block.get("metadata", {}).get("key_version") or block.get("key_version")
        if not key_version:
            return "bundle has no key_version to verify against"
        public_pem = key_version_public_pem(key_version)
        if public_pem is None:
            return f"bundle key {key_version} unknown to the local registry"
        tenant = block.get("metadata", {}).get("tenant")
        try:
            handle = read_tubz(
                tubz_path,
                trusted_keys={
                    key_version: {"public_key_pem": public_pem, "tenant": tenant}
                },
            )
        except FileNotFoundError:
            return f"bundle file missing: {tubz_path}"
        except Exception as exc:
            return f"bundle verification failed: {exc}"
        try:
            if not handle.authenticated:
                return "bundle did not authenticate"
            return None
        finally:
            handle.close()

    def get_proof(self, target_id: str) -> Optional[Tuple[str, List[Dict[str, str]]]]:
        """Generates Merkle proof for target block index or source name."""
        chain = self._read_ledger()
        block_hashes = [b["block_hash"] for b in chain]

        target_idx = None
        # Try to find by block index
        if target_id.isdigit():
            idx = int(target_id)
            if idx < len(chain):
                target_idx = idx

        if target_idx is None:
            # Try to find by tubz_source name or block hash
            for i, b in enumerate(chain):
                if b["block_hash"] == target_id or b.get("metadata", {}).get("tubz_source") == target_id:
                    target_idx = i
                    break

        if target_idx is None:
            return None

        root, _ = build_merkle_tree(block_hashes)
        proof = get_merkle_proof(block_hashes, target_idx)
        return root, proof
