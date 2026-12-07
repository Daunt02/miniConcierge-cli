"""MINIHDC-HARDEN-008: temporal evidence replay + envelope (design §7/§8).

D-008-3: replay is a pure-read, clock-free function in this module —
it takes a registry and a ledger object (duck-typed: the registry's
``as_of_state``/``list_tenants`` and the ledger's ``_read_ledger`` /
``verify_chain`` / ``verify_evidence_signatures`` /
``temporal_anomalies``) and returns a verdict dict. It imports
nothing from ``mini_concierge.cli.core.hdc`` (no import cycle: the
registry imports the ledger lazily, the ledger never imports this
module). Every time in the verdict comes from a stored field or from
the caller's ``at`` — the wall clock is never read, so two replays of
the same inputs produce byte-identical verdicts (C-T5-2).

D-008-4: the temporal-evidence envelope (design §8.1) is emitted by
``emit_temporal_envelope`` in this same module. A bare v2 TUBZ file
carries no timestamp (design §7.7, D-007-7); the envelope anchors the
evidence set to the ledger's fact — the latest block's
observation-time — never to a time read from a bundle.
"""

import hashlib
import json
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional


def parse_ts(value: Any) -> Optional[datetime]:
    """Parse an ISO-8601 timestamp (``Z`` accepted) to an aware
    datetime, or None when the value is absent/unparseable. Used for
    comparisons only — malformed stored values are reported as
    anomalies by the ledger, never silently coerced here."""
    if not isinstance(value, str):
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def _state_hash(state: Dict[str, Any]) -> str:
    canonical = json.dumps(state, sort_keys=True, default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def replay(registry: Any, ledger: Any, at: Optional[str] = None) -> Dict[str, Any]:
    """Replay ledger + registry evidence as of time T (design §7.3).

    ``at`` is an ISO-8601 timestamp with an explicit timezone offset;
    when omitted, T is the latest ledger block's observation-time
    (the anchor). The verdict: {blocks_checked, records_reconstructed,
    chain_valid, lineage_verified, state_hash, state, anomalies,
    replayed_at, observation_time_field, chain_fault}. Read-only:
    nothing is written to the ledger, the registry, or the wall
    clock. A broken chain cannot replay (chain_valid False,
    chain_fault set, state_hash None, records_reconstructed 0) —
    C-T5-5. Anomalies (inversions, skews, unknown event-times,
    unreconstructable versions) are listed, never faulted.
    """
    try:
        chain = ledger._read_ledger()
    except Exception as exc:
        return {
            "blocks_checked": 0,
            "records_reconstructed": 0,
            "chain_valid": False,
            "lineage_verified": False,
            "state_hash": None,
            "state": {},
            "anomalies": [f"ledger unreadable: {exc}"],
            "replayed_at": at,
            "observation_time_field": "timestamp",
            "chain_fault": f"ledger unreadable: {exc}",
        }
    chain_fault: Optional[str] = None
    try:
        ledger.verify_chain()
        chain_valid = True
    except Exception as exc:
        chain_valid = False
        chain_fault = str(exc)
    anomalies: List[str] = []
    try:
        anomalies = list(ledger.temporal_anomalies(chain))
    except Exception:
        anomalies = []
    anchor_ts = chain[-1].get("timestamp") if chain else None
    replayed_at = at if at is not None else anchor_ts
    if not chain_valid:
        return {
            "blocks_checked": len(chain),
            "records_reconstructed": 0,
            "chain_valid": False,
            "lineage_verified": False,
            "state_hash": None,
            "state": {},
            "anomalies": anomalies,
            "replayed_at": replayed_at,
            "observation_time_field": "timestamp",
            "chain_fault": chain_fault,
        }
    # T is the caller's as-of time, else the anchor (latest block's
    # observation-time). A malformed T raises ValueError — fail loud,
    # never silently replay "now".
    at_value = at if at is not None else anchor_ts
    if at_value is None:
        raise ValueError("cannot replay an empty chain: no anchor time")
    as_of = registry.as_of_state(tenant=None, at=at_value)
    state = as_of["state"]
    for tenant, record_id, version in as_of["unreconstructable"]:
        anomalies.append(
            f"record {tenant}/{record_id} version {version}: "
            f"unreconstructable at {at_value} (no stored payload for "
            f"that version; excluded, never fabricated)"
        )
    try:
        lineage_verified = bool(
            ledger.verify_evidence_signatures()["verified"]
        )
    except Exception as exc:
        lineage_verified = False
        anomalies.append(f"lineage verification unavailable: {exc}")
    return {
        "blocks_checked": len(chain),
        "records_reconstructed": sum(len(v) for v in state.values()),
        "chain_valid": True,
        "lineage_verified": lineage_verified,
        "state_hash": _state_hash(state),
        "state": state,
        "anomalies": anomalies,
        "replayed_at": (
            parse_ts(replayed_at).isoformat()
            if parse_ts(replayed_at) is not None
            else replayed_at
        ),
        "observation_time_field": "timestamp",
        "chain_fault": None,
    }


def emit_temporal_envelope(
    registry: Any, ledger: Any, at: Optional[str] = None
) -> Dict[str, Any]:
    """Emit the TimeScope-compatibility temporal-evidence envelope
    (design §8.1, D-008-4) for the evidence set as of ``at``.

    versioned JSON envelope (``temporal_evidence_version: 1``) mapping
    1:1 onto whitepaper Appendix C where a miniHDC counterpart
    exists; ``user_phrase``/``semantic_mode`` are TimeScope-side and
    are NOT emitted; no TimeScope implementation is built (C-T6-3).
    The anchor is the ledger's fact: ``anchor_now_utc`` is the
    observation-time of the latest ledger block covering the evidence
    set; ``key_version``/``signature`` come from that block (None on
    a GENESIS-only chain) and live under ``evidence`` with
    ``ledger_blocks`` (all block hashes, in chain order),
    ``state_hash`` and ``lineage_verified`` — exactly the §8.1 shape.
    ``scope.resolved.start_utc`` is the earliest event_time in the
    set (null when every event-time is unknown); ``end_utc`` is the
    latest observation-time. ``state_hash`` is carried only when
    ``at`` is given (a frozen as-of state); an envelope without an
    explicit T anchors the ledger fact but asserts no frozen state.
    """
    verdict = replay(registry, ledger, at=at)
    chain = ledger._read_ledger()
    anchor = chain[-1] if chain else None
    anchor_ts = anchor.get("timestamp") if anchor else None
    temporal: Dict[str, Dict[str, Any]] = {}
    event_times: List[datetime] = []
    observation_times: List[datetime] = []
    for tenant, records in verdict["state"].items():
        temporal[tenant] = {}
        for record_id, entry in records.items():
            temporal[tenant][record_id] = {
                "event_time": entry.get("event_time"),
                "observation_time": entry.get("inserted_at"),
                "valid_from": entry.get("valid_from"),
                "valid_to": entry.get("valid_to"),
            }
            parsed_event = parse_ts(entry.get("event_time"))
            if parsed_event is not None:
                event_times.append(parsed_event)
            parsed_obs = parse_ts(entry.get("inserted_at"))
            if parsed_obs is not None:
                observation_times.append(parsed_obs)
    start_utc = (
        min(event_times).astimezone(timezone.utc).isoformat()
        if event_times
        else None
    )
    if observation_times:
        end_utc = max(observation_times).astimezone(timezone.utc).isoformat()
    elif anchor_ts is not None:
        end_utc = anchor_ts
    else:
        end_utc = None
    return {
        "temporal_evidence_version": 1,
        "anchor": {
            "anchor_now_utc": anchor_ts,
            "anchor_timezone": "UTC",
            "dst_policy": "FIXED_OFFSET",
        },
        "scope": {
            "resolved": {
                "start_utc": start_utc,
                "end_utc": end_utc,
            }
        },
        "evidence": {
            "ledger_blocks": [b.get("block_hash") for b in chain],
            "state_hash": verdict["state_hash"] if at is not None else None,
            "lineage_verified": verdict["lineage_verified"],
            "key_version": anchor.get("key_version") if anchor else None,
            "signature": anchor.get("signature") if anchor else None,
        },
        "temporal": temporal,
    }
