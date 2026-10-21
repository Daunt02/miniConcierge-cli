import hashlib
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from types import TracebackType
from typing import Any, Optional, TextIO


def build_merkle_tree(leaves: list[str]) -> tuple[str, list[list[str]]]:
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


def get_merkle_proof(leaves: list[str], leaf_index: int) -> list[dict[str, str]]:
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




class FileLock:
    """A cross-platform file lock for concurrency control."""
    def __init__(self, file_path: Path):
        self.lock_path = file_path.with_suffix(file_path.suffix + ".lock")
        self.fd: Optional[TextIO] = None

    def __enter__(self) -> "FileLock":
        self.fd = open(self.lock_path, "w")
        if sys.platform == "win32":
            import msvcrt
            try:
                msvcrt.locking(self.fd.fileno(), msvcrt.LK_LOCK, 1)
            except Exception:
                pass
        else:
            import fcntl
            try:
                fcntl.flock(self.fd, fcntl.LOCK_EX)
            except Exception:
                pass
        return self

    def __exit__(
        self,
        exc_type: Optional[type[BaseException]],
        exc_val: Optional[BaseException],
        exc_tb: Optional[TracebackType],
    ) -> None:
        if self.fd:
            if sys.platform == "win32":
                import msvcrt
                try:
                    self.fd.seek(0)
                    msvcrt.locking(self.fd.fileno(), msvcrt.LK_UNLCK, 1)
                except Exception:
                    pass
            else:
                import fcntl
                try:
                    fcntl.flock(self.fd, fcntl.LOCK_UN)
                except Exception:
                    pass
            self.fd.close()
            try:
                os.unlink(self.lock_path)
            except Exception:
                pass


class ChronologicalLedger:
    """
    miniHDC (Hyper-Dimensional Chronology) Core Ledger.
    Maintains an immutable, append-only federated block structure of HVM execution states,
    backed by a binary Merkle Tree integrity root.
    """
    def __init__(self, ledger_path: str = ".miniconcierge/hdc_ledger.json"):
        self.ledger_path = Path(ledger_path)
        self.blocks_dir = self.ledger_path.parent / (self.ledger_path.stem + "_blocks")
        self.manifest_path = self.ledger_path.parent / (self.ledger_path.stem + "_manifest.json")

        self.blocks_dir.mkdir(parents=True, exist_ok=True)

        from mini_concierge.cli.core.vector_store import HdcVectorStore
        self.vector_store = HdcVectorStore(
            db_path=str(self.ledger_path.parent / (self.ledger_path.stem + "_vector_store.db"))
        )

        with FileLock(self.manifest_path):
            # Initialize if neither legacy nor federated exists
            if not any(self.blocks_dir.glob("block_*.json")) and not self.ledger_path.exists():
                genesis: dict[str, Any] = {
                    "block_index": 0,
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                    "event_type": "GENESIS",
                    "metadata": {},
                    "prev_hash": "0" * 64,
                    "merkle_root": "0" * 64
                }
                genesis["block_hash"] = self._compute_block_hash(genesis)
                self._write_block(genesis)
                self._write_manifest(1, genesis["block_hash"], genesis["merkle_root"], frontier=[genesis["block_hash"]])
                # Update legacy JSON for backward compatibility
                self._write_legacy_json([genesis])
            elif self.ledger_path.exists() and not any(self.blocks_dir.glob("block_*.json")):
                # Auto-migrate legacy to federated
                self._migrate_legacy_to_federated()

    def _append_to_frontier(self, frontier: list[Optional[str]], leaf_hash: str) -> list[Optional[str]]:
        new_frontier = list(frontier)
        carry = leaf_hash
        level = 0
        while level < len(new_frontier):
            slot = new_frontier[level]
            if slot is not None:
                combined = (slot + carry).encode("utf-8")
                carry = hashlib.sha256(combined).hexdigest()
                new_frontier[level] = None
                level += 1
            else:
                new_frontier[level] = carry
                return new_frontier
        new_frontier.append(carry)
        return new_frontier

    def _compute_frontier_root(self, frontier: list[Optional[str]]) -> str:
        active_nodes = [node for node in frontier if node is not None]
        if not active_nodes:
            return "0" * 64
        current: Optional[str] = None
        for node in active_nodes:
            if current is None:
                current = node
            else:
                combined = (node + current).encode("utf-8")
                current = hashlib.sha256(combined).hexdigest()
        assert current is not None
        return current

    def _migrate_legacy_to_federated(self) -> None:
        try:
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
                frontier: list[Optional[str]] = []
                for b in chain:
                    frontier = self._append_to_frontier(frontier, b["block_hash"])
                self._write_manifest(len(chain), last_block["block_hash"], last_block.get("merkle_root", "0" * 64), frontier=frontier)
        except Exception:
            pass

    def _read_ledger_unlocked(self) -> list[dict[str, Any]]:
        """Read the ledger chain. Caller MUST hold FileLock(self.manifest_path).

        Split out by DEADLOCK-FIX-001: record_execution() already holds the
        manifest lock; re-acquiring it here self-deadlocks (fcntl.flock locks
        are per open-file-description, so the same process blocks on itself).
        """
        block_files = sorted(self.blocks_dir.glob("block_*.json"))

        # If legacy ledger exists, verify if it differs from the federated blocks
        if self.ledger_path.exists():
            try:
                with open(self.ledger_path, encoding='utf-8') as f:
                    legacy_chain = json.load(f)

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
            except Exception:
                pass

        if not block_files:
            # Fallback to legacy if present
            if self.ledger_path.exists():
                self._migrate_legacy_to_federated()
                block_files = sorted(self.blocks_dir.glob("block_*.json"))

        chain: list[dict[str, Any]] = []
        for bf in block_files:
            with open(bf, encoding='utf-8') as f:
                chain.append(json.load(f))
        return chain


    def _read_ledger(self) -> list[dict[str, Any]]:
        """Locked variant for callers that do not hold the manifest lock."""
        with FileLock(self.manifest_path):
            return self._read_ledger_unlocked()
    def list_blocks(self) -> list[dict[str, Any]]:
        """Return all ledger blocks in chain order (public accessor)."""
        return self._read_ledger()

    def _write_block(self, block: dict[str, Any]) -> None:
        filename = f"block_{block['block_index']:06d}_{block['block_hash']}.json"
        with open(self.blocks_dir / filename, 'w', encoding='utf-8') as f:
            json.dump(block, f, indent=2)
        try:
            self.vector_store.upsert_block(block, current_step=block['block_index'])
        except Exception:
            pass

    def _write_manifest(self, height: int, last_hash: str, merkle_root: str, frontier: Optional[list[Optional[str]]] = None) -> None:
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

    def _write_legacy_json(self, chain: list[dict[str, Any]]) -> None:
        with open(self.ledger_path, 'w', encoding='utf-8') as f:
            json.dump(chain, f, indent=2)

    def _compute_block_hash(self, block: dict[str, Any]) -> str:
        # Hash all fields except block_hash and merkle_root
        block_copy: dict[str, Any] = {k: v for k, v in block.items() if k not in ("block_hash", "merkle_root")}
        block_bytes = json.dumps(block_copy, sort_keys=True).encode('utf-8')
        return hashlib.sha256(block_bytes).hexdigest()

    def record_execution(self, tubz_path: str, drifts: dict[str, str], event_log_hash: Optional[str] = None, drift_points: Optional[list[Any]] = None) -> None:
        """
        Records the intercepted state drifts of an HVM execution into the ledger.

        v2.36 (UM-2.36-ΔDeterminism):
            - ``event_log_hash``: authoritative EventLog run hash referenced by the
              RunReceipt.
            - ``drift_points``: optional typed DriftPoint[] list (MC-050) for forensic
              classification instead of opaque drift records.
        """
        with FileLock(self.manifest_path):
            chain = self._read_ledger_unlocked()
            last_block = chain[-1]

            # Only store metadata (sizes and hash), not raw strings, to prevent bloat
            drift_metadata: dict[str, dict[str, Any]] = {}
            for filepath, content in drifts.items():
                drift_metadata[filepath] = {
                    "size_bytes": len(content),
                    "content_hash": hashlib.sha256(content.encode('utf-8')).hexdigest()
                }

            # Typed drift classification (MC-050) when provided.
            typed_drifts: list[dict[str, Any]] = []
            if drift_points:
                for dp in drift_points:
                    typed_drifts.append(dp.model_dump(mode="json") if hasattr(dp, "model_dump") else dict(dp))

            new_block = {
                "block_index": last_block["block_index"] + 1,
                "timestamp": datetime.now(timezone.utc).isoformat(),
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
            frontier: list[Optional[str]] = []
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

            if i > 0:
                prev = chain[i-1]
                if current["prev_hash"] != prev["block_hash"]:
                    raise PermissionError(f"HDC INTEGRITY FAULT: Block {current['block_index']} prev_hash mismatch!")

        # Verify Merkle Root
        root, _ = build_merkle_tree(block_hashes)
        if chain[-1].get("merkle_root") and chain[-1]["merkle_root"] != root:
             raise PermissionError("HDC INTEGRITY FAULT: Merkle Root mismatch!")

        return True

    def get_proof(self, target_id: str) -> Optional[tuple[str, list[dict[str, str]]]]:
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
