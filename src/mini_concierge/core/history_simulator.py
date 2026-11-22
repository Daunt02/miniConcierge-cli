# src/mini_concierge/core/history_simulator.py
"""
HistorySimulator – walk the HDC ledger, extract prompts,
invoke miniSLM, and store deterministic simulation artefacts.

C‑levels:
    C0 – only the block being examined.
    C1…C4 – also include up to N predecessor blocks (following the
            cryptographic ``prev_hash`` chain).

The simulator can be run as a one‑off scan (interval==0) or as a
continuous poller (interval>0).  It respects SIGINT / SIGTERM so you
can stop it cleanly with Ctrl‑C.
"""

import json
import signal
import time
from datetime import datetime, timezone
from pathlib import Path

import click

from ..utils import data_root

# Attempt to import miniSLM adapter; provide fallback if unavailable
try:
    from miniSLM.adapter import SLMAdapter
except ImportError:  # pragma: no cover
    SLMAdapter = None  # type: ignore[assignment]
    # Minimal fallback adapter that returns a placeholder string
    class _FallbackAdapter:
        def run(self, prompt: str) -> str:
            return f"[fallback] simulated response for prompt: {prompt}"  # noqa: E501
    SLMAdapter = _FallbackAdapter


class HistorySimulator:
    """Encapsulates the periodic ledger‑scan → miniSLM‑simulation loop."""

    def __init__(self, c_level: int, output_dir: Path) -> None:
        self.c_level = c_level
        self.output_dir = output_dir
        # D-006-1 (MINIHDC-HARDEN-006, contract 4.0): the simulator only
        # ever calls .run() (generation, no store access), but the
        # constructor requires a tenant; it gets "history-simulator".
        self.adapter = SLMAdapter(tenant="history-simulator")
        self.ledger_root = data_root() / "hdc_ledger_blocks"

    def run(self, interval: int) -> None:
        """Main loop. If ``interval`` is 0 the function runs once and returns.
        Otherwise it sleeps ``interval`` seconds between scans.
        """
        stop_requested = False

        def _handle_sig(sig, frame):
            nonlocal stop_requested
            stop_requested = True
            click.echo("\n🛑 Received stop signal – exiting simulation loop…")

        signal.signal(signal.SIGINT, _handle_sig)
        signal.signal(signal.SIGTERM, _handle_sig)

        while not stop_requested:
            click.echo(
                f"🔎 [{datetime.utcnow().replace(tzinfo=timezone.utc).isoformat()}] "
                f"Scanning ledger (C‑level={self.c_level})…"
            )
            self._run_once()

            if interval <= 0:
                break
            click.echo(f"⏳ Sleeping {interval}s before next scan…")
            time.sleep(interval)

    # ------------------------------------------------------------------
    def _run_once(self) -> None:
        """Process *all* blocks currently present in the ledger."""
        for block_path in self._sorted_block_paths():
            chain = self._walk_chain(block_path, depth=self.c_level)
            for anc_path in chain:
                block_idx = self._block_index(anc_path)
                prompt = self._extract_prompt(anc_path)
                if not prompt:
                    continue
                result = self._simulate_one(prompt, block_idx)
                self._store_result(result)

    def _sorted_block_paths(self) -> list[Path]:
        blocks = list(self.ledger_root.glob("block_*.json"))
        return sorted(blocks, key=lambda p: self._block_index(p))

    @staticmethod
    def _block_index(path: Path) -> int:
        try:
            return int(path.stem.split("_")[2])
        except (IndexError, ValueError):
            raise RuntimeError(f"Unable to parse block index from {path.name}")

    def _walk_chain(self, start_path: Path, depth: int) -> list[Path]:
        """Return list of block paths up to ``depth`` ancestors (including start)."""
        chain: list[Path] = []
        current = start_path
        remaining = depth
        while current and current.is_file() and remaining >= 0:
            chain.append(current)
            blk = json.loads(current.read_text())
            prev_hash = blk.get("prev_hash")
            if not prev_hash:
                break
            predecessor = self._find_block_by_hash(prev_hash)
            if predecessor is None:
                click.echo(
                    f"⚠️  Could not locate predecessor for block {self._block_index(current)} "
                    f"(hash={prev_hash})"
                )
                break
            current = predecessor
            remaining -= 1
        return chain

    def _find_block_by_hash(self, target_hash: str) -> Path | None:
        for p in self._sorted_block_paths():
            blk = json.loads(p.read_text())
            if blk.get("hash") == target_hash:
                return p
        return None

    def _extract_prompt(self, block_path: Path) -> str:
        blk = json.loads(block_path.read_text())
        payload = blk.get("payload", {})
        manifest = payload.get("manifest", {})
        if isinstance(manifest, dict) and "prompt" in manifest:
            return str(manifest["prompt"])
        if "prompt" in payload:
            return str(payload["prompt"])
        if isinstance(payload, str):
            return payload
        return ""

    def _simulate_one(self, prompt: str, block_index: int) -> dict:
        try:
            generated = self.adapter.run(prompt)
        except Exception as exc:
            generated = f"❌ miniSLM error: {exc}"  # type: ignore[assignment]
        now_iso = datetime.utcnow().replace(tzinfo=timezone.utc).isoformat()
        return {
            "timestamp": now_iso,
            "block_index": block_index,
            "original_prompt": prompt,
            "generated_code": generated,
        }

    def _store_result(self, result: dict) -> None:
        ts_safe = result["timestamp"].replace(":", "-")
        fname = f"sim_{result['block_index']}_{ts_safe}.json"
        out_path = self.output_dir / fname
        out_path.write_text(json.dumps(result, indent=2, sort_keys=True))
        click.echo(f"✅ Simulated build stored → {out_path}")
