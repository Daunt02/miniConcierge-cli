import json
import hashlib
from pathlib import Path
from datetime import datetime, timezone
from typing import List, Dict, Tuple, Optional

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
import threading

# Registry of per-lock-path reentrancy state. flock(2) locks are bound to the
# open file description, so a second open()+flock() of the same path from the
# SAME thread would self-deadlock (this hung every record_execution call).
# The RLock + holder tracking makes nested acquisition by the owning thread
# reentrant while still serializing across threads and processes.
_lock_registry: dict = {}
_registry_guard = threading.Lock()


class FileLock:
    """A cross-platform, reentrant file lock for concurrency control.

    Reentrant for the owning thread: nested ``with FileLock(same_path)``
    blocks share the outer OS-level lock instead of self-deadlocking.
    """
    def __init__(self, file_path: Path):
        self.lock_path = file_path.with_suffix(file_path.suffix + ".lock")
        key = str(self.lock_path)
        with _registry_guard:
            entry = _lock_registry.get(key)
            if entry is None:
                entry = {"rlock": threading.RLock(), "holder": None, "count": 0, "fd": None}
                _lock_registry[key] = entry
            self._entry = entry
        self.fd = None

    def __enter__(self):
        entry = self._entry
        entry["rlock"].acquire()
        try:
            if entry["holder"] != threading.get_ident():
                # First acquisition by this thread: take the OS-level lock.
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
                entry["holder"] = threading.get_ident()
                entry["fd"] = self.fd
            else:
                # Reentrant acquisition: share the outer lock, do NOT flock
                # again (a second flock on a new fd would self-deadlock).
                self.fd = entry["fd"]
            entry["count"] += 1
        except Exception:
            entry["rlock"].release()
            raise
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        entry = self._entry
        try:
            entry["count"] -= 1
            if entry["count"] <= 0:
                # Outermost release: drop the OS-level lock.
                entry["count"] = 0
                fd = entry["fd"]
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
                    try:
                        fd.close()
                    except Exception:
                        pass
                entry["holder"] = None
                entry["fd"] = None
                try:
                    os.unlink(self.lock_path)
                except Exception:
                    pass
        finally:
            entry["rlock"].release()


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
                genesis = {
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

    # ------------------------------------------------------------------
    # Store authority: the federated block store (+ manifest) is canonical.
    # The legacy single-file JSON is a read-only mirror kept for backward
    # compatibility. It NEVER overwrites federated data: a legacy/federated
    # mismatch is an explicit conflict (legacy quarantined + re-mirrored
    # from federated), never a silent heal of federated blocks from legacy.
    # ------------------------------------------------------------------

    def _validate_block(self, block: Dict) -> None:
        """Raise on a block whose stored hash does not recompute."""
        if block.get("block_hash") != self._compute_block_hash(block):
            raise ValueError(
                f"HDC INTEGRITY FAULT: Block {block.get('block_index')} hash does not recompute."
            )

    def _validate_chain(self, chain: List[Dict]) -> None:
        for i, block in enumerate(chain):
            self._validate_block(block)
            if i > 0 and block.get("prev_hash") != chain[i - 1].get("block_hash"):
                raise ValueError(
                    f"HDC INTEGRITY FAULT: Block {block.get('block_index')} prev_hash mismatch."
                )

    def _migrate_legacy_to_federated(self):
        """One-way bootstrap: legacy -> federated, only when no federated
        blocks exist. The legacy chain is cryptographically validated first;
        corrupt legacy data raises instead of being ingested or silently
        dropped."""
        with open(self.ledger_path, 'r', encoding='utf-8') as f:
            chain = json.load(f)
        if not isinstance(chain, list) or not chain:
            raise ValueError("HDC INTEGRITY FAULT: legacy ledger is empty or not a list; refusing migration.")
        self._validate_chain(chain)
        # Clear old block files
        for bf in self.blocks_dir.glob("block_*.json"):
            try:
                bf.unlink()
            except Exception:
                pass
        for block in chain:
            self._write_block(block)
        last_block = chain[-1]
        # Reconstruct frontier incrementally
        frontier = []
        for b in chain:
            frontier = self._append_to_frontier(frontier, b["block_hash"])
        self._write_manifest(len(chain), last_block["block_hash"], last_block.get("merkle_root", "0" * 64), frontier=frontier)

    def _quarantine_legacy(self, reason: str) -> str:
        """Move the conflicting legacy file aside as tamper evidence and log
        the conflict. Returns the quarantine path."""
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        qpath = self.ledger_path.with_name(f"{self.ledger_path.stem}_CONFLICT_{stamp}.json")
        try:
            digest = hashlib.sha256(self.ledger_path.read_bytes()).hexdigest()
        except Exception:
            digest = "unreadable"
        try:
            os.replace(self.ledger_path, qpath)
        except Exception:
            qpath = self.ledger_path  # could not move; still record the conflict
        conflicts_path = self.ledger_path.with_name(f"{self.ledger_path.stem}_conflicts.jsonl")
        record = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "reason": reason,
            "quarantined": str(qpath),
            "legacySha256": digest,
        }
        try:
            with open(conflicts_path, 'a', encoding='utf-8') as f:
                f.write(json.dumps(record, sort_keys=True) + "\n")
        except Exception:
            pass
        return str(qpath)

    def _resync_legacy_from_federated(self, chain: List[Dict], reason: str) -> None:
        """Explicit conflict handling: federated is authoritative; quarantine
        the divergent legacy mirror and rewrite it from the federated chain."""
        self._quarantine_legacy(reason)
        self._write_legacy_json(chain)

    def _chain_valid(self, chain: List[Dict]) -> bool:
        """Non-raising validity probe: hashes recompute and prev_hash links hold."""
        try:
            self._validate_chain(chain)
            return True
        except Exception:
            return False

    def _read_ledger(self) -> List[Dict]:
        with FileLock(self.manifest_path):
            block_files = sorted(self.blocks_dir.glob("block_*.json"))

            # Federated blocks are canonical. A divergent or unreadable legacy
            # mirror is quarantined and re-mirrored from federated -- it never
            # overwrites federated data. If the canonical federated store
            # itself fails validation, fail closed: never heal it from legacy.
            if self.ledger_path.exists() and block_files:
                fed_chain = []
                for bf in block_files:
                    with open(bf, 'r', encoding='utf-8') as f:
                        fed_chain.append(json.load(f))
                try:
                    with open(self.ledger_path, 'r', encoding='utf-8') as f:
                        legacy_chain = json.load(f)
                    legacy_readable = isinstance(legacy_chain, list)
                except Exception:
                    legacy_chain = []
                    legacy_readable = False

                fed_ok = self._chain_valid(fed_chain)
                leg_ok = legacy_readable and self._chain_valid(legacy_chain)

                if fed_ok and not leg_ok:
                    # Legacy mirror tampered/unreadable/stale: quarantine it and
                    # re-mirror from the canonical federated chain.
                    self._resync_legacy_from_federated(
                        fed_chain,
                        reason="legacy mirror failed validation against canonical federated blocks",
                    )
                elif leg_ok and not fed_ok:
                    # Canonical store compromised: fail closed. Legacy is only
                    # a mirror and must not become the authority by healing.
                    raise PermissionError(
                        "HDC INTEGRITY FAULT: canonical federated block store failed "
                        "validation; refusing to heal from the legacy mirror."
                    )
                elif fed_ok and leg_ok and legacy_chain != fed_chain:
                    if len(legacy_chain) < len(fed_chain) and legacy_chain == fed_chain[:len(legacy_chain)]:
                        # Benign stale mirror (crash between federated write and
                        # mirror sync): re-mirror without quarantine.
                        self._write_legacy_json(fed_chain)
                    else:
                        # Genuine fork: both internally valid, different history.
                        raise PermissionError(
                            "HDC INTEGRITY FAULT: legacy mirror and federated blocks "
                            "both validate but diverge (fork); refusing to reconcile silently."
                        )
                # else: both invalid -- surface via verify_chain's own checks;
                # or identical -- nothing to do.

            if not block_files:
                # Fallback to legacy if present
                if self.ledger_path.exists():
                    self._migrate_legacy_to_federated()
                    block_files = sorted(self.blocks_dir.glob("block_*.json"))

            chain = []
            for bf in block_files:
                with open(bf, 'r', encoding='utf-8') as f:
                    chain.append(json.load(f))
            return chain

    def _write_block(self, block: Dict):
        filename = f"block_{block['block_index']:06d}_{block['block_hash']}.json"
        with open(self.blocks_dir / filename, 'w', encoding='utf-8') as f:
            json.dump(block, f, indent=2)
        try:
            self.vector_store.upsert_block(block, current_step=block['block_index'])
        except Exception:
            pass

    def _write_manifest(self, height: int, last_hash: str, merkle_root: str, frontier: Optional[List[str]] = None):
        if frontier is None:
            # Reconstruct from chain
            block_files = sorted(self.blocks_dir.glob("block_*.json"))
            frontier = []
            for bf in block_files:
                with open(bf, 'r', encoding='utf-8') as f:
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
        # Hash all fields except block_hash and merkle_root
        block_copy = {k: v for k, v in block.items() if k not in ("block_hash", "merkle_root")}
        block_bytes = json.dumps(block_copy, sort_keys=True).encode('utf-8')
        return hashlib.sha256(block_bytes).hexdigest()

    def record_event(self, event_type: str, metadata: Dict) -> Dict:
        """Append a generic event block to the ledger with full hash-chain
        and Merkle-root mechanics. Returns the committed block."""
        with FileLock(self.manifest_path):
            chain = self._read_ledger()
            last_block = chain[-1]

            new_block = {
                "block_index": last_block["block_index"] + 1,
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "event_type": event_type,
                "metadata": metadata,
                "prev_hash": last_block["block_hash"],
            }

            # Compute block hash
            new_block["block_hash"] = self._compute_block_hash(new_block)

            # Read frontier from manifest
            frontier = []
            if self.manifest_path.exists():
                try:
                    with open(self.manifest_path, 'r', encoding='utf-8') as f:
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

            return new_block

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
                    with open(self.manifest_path, 'r', encoding='utf-8') as f:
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
