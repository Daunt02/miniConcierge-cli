"""Tests for NATIVE-SESSION-TRACKING-001 (native session tracking slice).

Hermetic: every test runs against an isolated tmp_path store. No network,
no keys, no provider. Covers spec §6 (unit / integration / failure
injection / volume) and acceptance criteria AC-NT-01…AC-NT-05.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import NamedTuple

import pytest

from mini_concierge import adapter_base
from mini_concierge import session_tracking as st
from mini_concierge.adapter_base import AdapterBase, AdapterMetadata
from mini_concierge.cli.core import governance_telemetry as G
from mini_concierge.cli.core import token_ledger as T


def _ctx(mission_id="M-1", store_dir=None, **kw):
    return st.SessionContext(mission_id=mission_id, store_dir=store_dir or ".", **kw)


def _mk_adapter(name, behavior="ok"):
    meta = AdapterMetadata(
        adapter_id=name,
        version="0.1",
        provider="test",
        capabilities=["test.cap"],
        input_schemas={},
        output_schemas={},
        effect_types=[],
        risk_classes=[],
        required_permissions=[],
        supported_environments=["test"],
        simulation_support=True,
        verification_method="test",
    )

    class _A(AdapterBase):
        _metadata = meta

        def execute(self, capability_id, payload):
            if behavior == "ok":
                return {"echo": capability_id, "n": len(payload)}
            if behavior == "raise":
                raise RuntimeError("boom")
            raise AssertionError("unknown behavior")

    _A.__name__ = f"Adapter_{name}"
    return _A()


# ---------------------------------------------------------------------------
# §3.1 vocabulary — additive only (AC-NT-02, part 1)
# ---------------------------------------------------------------------------


def test_new_types_in_vocabulary():
    for t in ("execution.tool_call", "execution.file_observation", "mission.decision"):
        assert t in G.EVENT_TYPES, t
    assert len(G.EVENT_TYPES) == 22  # 19 pre-existing + 3 new


def test_new_types_have_families():
    assert G.FAMILY_OF["execution.tool_call"] == "EXECUTION"
    assert G.FAMILY_OF["execution.file_observation"] == "EXECUTION"
    assert G.FAMILY_OF["mission.decision"] == "MISSION"


def test_existing_19_types_untouched():
    original_19 = (
        "mission.admitted", "mission.queued", "mission.execution_started",
        "mission.execution_finished", "mission.retry", "mission.dependency_depth",
        "authority.checked", "authority.auth_required", "authority.deny",
        "authority.escalate", "authority.failure",
        "safety.fatal", "safety.breaker_state", "safety.quarantine",
        "integrity.receipt_failure", "integrity.ledger_inconsistency",
        "integrity.replay_divergence", "integrity.duplicate_execution",
        "system.sample",
    )
    for t in original_19:
        assert t in G.EVENT_TYPES, t


def test_unknown_type_still_rejected():
    with pytest.raises(ValueError, match="unknown event_type"):
        G.new_event(
            mission_id="M", execution_id="E", lease_id="L",
            receipt_id="R", trace_id="T", event_type="nope.unknown",
            source=T.RUNTIME_REPORTED, metrics={},
        )


# ---------------------------------------------------------------------------
# Unit — payload hashing, envelope, derived IDs
# ---------------------------------------------------------------------------


def test_payload_hash_stable_and_inline_under_threshold():
    p1 = st.payload_parts({"b": 2, "a": 1})
    p2 = st.payload_parts({"a": 1, "b": 2})
    assert p1["payload_sha256"] == p2["payload_sha256"]  # canonical bytes
    assert p1["payload_inline"] == '{"a":1,"b":2}'
    assert p1["payload_bytes"] == len(b'{"a":1,"b":2}')


def test_over_threshold_payload_hash_only():
    big = {"blob": "x" * (40 * 1024)}
    parts = st.payload_parts(big)
    assert "payload_inline" not in parts  # never embedded over threshold
    assert parts["payload_bytes"] > st.PAYLOAD_INLINE_LIMIT_BYTES
    assert parts["payload_sha256"] == hashlib.sha256(
        json.dumps(big, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def test_tool_call_event_id_is_content_derived(tmp_path):
    ctx = _ctx(store_dir=tmp_path)
    with st.session_context(ctx):
        receipt = st.record_tool_call(
            _mk_adapter("a"), "cap.x", {"k": "v"}, 1.5, "ok",
        )
    assert receipt["status"] == "RECORDED"
    events = G.read_events(tmp_path, event_types=["execution.tool_call"])
    assert len(events) == 1
    ev = events[0]
    assert ev["event_id"] == receipt["event_id"]
    expected = G.derive_event_id(
        mission_id=ev["mission_id"], execution_id=ev["execution_id"],
        lease_id=ev["lease_id"], receipt_id=ev["receipt_id"],
        trace_id=ev["trace_id"], event_type=ev["event_type"],
        timestamp=ev["timestamp"], metrics=ev["metrics"],
    )
    assert ev["event_id"] == expected
    assert ev["source"] == T.RUNTIME_REPORTED


# ---------------------------------------------------------------------------
# Integration — the choke point (AC-NT-01)
# ---------------------------------------------------------------------------


def test_tool_call_emits_exactly_one_event_with_mission_id(tmp_path):
    adapters = [_mk_adapter(f"alpha-{i}") for i in range(3)]
    ctx = _ctx("MISSION-7", store_dir=tmp_path)
    with st.session_context(ctx):
        for i, ad in enumerate(adapters):
            result = ad.execute("test.cap", {"i": i})
            assert result == {"echo": "test.cap", "n": 1}
            assert ad._last_session_receipt["status"] == "RECORDED"
    events = G.read_events(tmp_path, event_types=["execution.tool_call"])
    assert len(events) == 3  # exactly one per call
    for ev in events:
        assert ev["mission_id"] == "MISSION-7"
        assert ev["metrics"]["outcome"] == "ok"
        assert ev["metrics"]["duration_ms"] >= 0
        assert ev["metrics"]["capability_id"] == "test.cap"
    names = sorted(ev["metrics"]["adapter"] for ev in events)
    assert names == ["alpha-0", "alpha-1", "alpha-2"]


def test_no_context_skips_with_receipt_not_silently(tmp_path):
    ad = _mk_adapter("lonely")
    assert st.get_session_context() is None
    result = ad.execute("test.cap", {"x": 1})
    assert result == {"echo": "test.cap", "n": 1}  # call unaffected
    assert ad._last_session_receipt["status"] == "SKIPPED"
    assert ad._last_session_receipt["reason"] == "no_session_context"
    events = G.read_events(tmp_path)
    assert events == []


def test_no_double_wrap_on_inheritance(tmp_path):
    base = _mk_adapter("basewrap")

    class Child(type(base)):
        pass

    ctx = _ctx("M-DW", store_dir=tmp_path)
    with st.session_context(ctx):
        Child().execute("test.cap", {})
    events = G.read_events(tmp_path, event_types=["execution.tool_call"])
    assert len(events) == 1  # inherited wrapper fires exactly once


def test_wrapper_preserves_adapter_behavior():
    ad = _mk_adapter("keepme")
    assert ad.execute.__name__ == "execute"
    assert ad.metadata.adapter_id == "keepme"


# ---------------------------------------------------------------------------
# Failure injection (§6) — fail-open calls, receipted streams
# ---------------------------------------------------------------------------


def test_adapter_error_still_emits_and_reraises(tmp_path):
    ad = _mk_adapter("failer", behavior="raise")
    ctx = _ctx("M-ERR", store_dir=tmp_path)
    with st.session_context(ctx):
        with pytest.raises(RuntimeError, match="boom"):
            ad.execute("test.cap", {"x": 1})
    events = G.read_events(tmp_path, event_types=["execution.tool_call"])
    assert len(events) == 1
    assert events[0]["metrics"]["outcome"] == "error"
    assert events[0]["metrics"]["error_type"] == "RuntimeError"
    assert ad._last_session_receipt["status"] == "RECORDED"


def test_emitter_failure_does_not_break_call(tmp_path):
    ad = _mk_adapter("sturdy")
    bad_store = tmp_path / "not-a-dir"
    bad_store.write_text("x")  # append_event cannot mkdir under a file
    ctx = _ctx("M-EM", store_dir=bad_store)
    with st.session_context(ctx):
        result = ad.execute("test.cap", {"x": 1})
    assert result == {"echo": "test.cap", "n": 1}  # fail-open: call unaffected
    receipt = ad._last_session_receipt
    assert receipt["status"] == "FAILED"  # fail-closed: receipted, not silent
    assert "error" in receipt


def test_jsonl_corruption_detected(tmp_path):
    ctx = _ctx("M-CORR", store_dir=tmp_path)
    with st.session_context(ctx):
        st.record_tool_call(_mk_adapter("c"), "test.cap", {}, 0.5, "ok")
    events_path = tmp_path / ".miniconcierge" / "governance" / "events.jsonl"
    assert events_path.exists()
    raw = events_path.read_text(encoding="utf-8")
    events_path.write_text(raw.replace("execution.tool_call", "execution.tool_CAL", 1),
                           encoding="utf-8")
    verdict = G.verify_chain(tmp_path)
    assert verdict["ok"] is False


# ---------------------------------------------------------------------------
# Volume — bounded per-mission projection (AC-NT-04, spike G4)
# ---------------------------------------------------------------------------


def test_burst_stays_bounded_with_overflow_receipts(tmp_path):
    buf = st.SessionProjectionBuffer(max_events_per_mission=100)
    ctx = _ctx("M-BURST", store_dir=tmp_path)
    with st.session_context(ctx):
        for i in range(250):
            st.record_tool_call(_mk_adapter(f"b{i % 3}"), "test.cap", {"i": i}, 0.1, "ok")
    events = G.read_events(tmp_path, event_types=["execution.tool_call"])
    assert len(events) == 250  # durable stream never drops
    overflows = 0
    for ev in events:
        r = buf.append(ev)
        if r is not None:
            overflows += 1
            assert r["status"] == "OVERFLOW"
            assert r["mission_id"] == "M-BURST"
    assert buf.pending("M-BURST") == 100  # bounded
    assert overflows == 150  # every eviction receipted — none silent
    assert buf.pending("OTHER") == 0  # per-mission isolation


# ---------------------------------------------------------------------------
# §3.3 projection → P1b corpus (AC-NT-03)
# ---------------------------------------------------------------------------


class _CorpusHit(NamedTuple):
    source_id: str
    title: str
    content: str


class _Fts5CorpusStub:
    """Minimal FTS5-backed corpus stub (B1 ruling, 2026-11-08).

    Test-only stand-in for ``minicontext.store.CorpusStore`` in the AC-NT-03
    test below. It is deliberately NOT a re-implementation of the P1b corpus:
    it exercises the contract this test actually asserts — a projected
    session document can be indexed and retrieved by mission scope, and
    missions do not leak into each other's results. ``sqlite3`` FTS5 is
    stdlib, so the test stays hermetic and CI-runnable with no machine-local
    path and no new dependency.
    """

    def __init__(self):
        self._db = sqlite3.connect(":memory:")
        self._db.execute(
            "CREATE VIRTUAL TABLE docs USING fts5("
            "source_id UNINDEXED, title, content, source_category UNINDEXED)"
        )
        self._sources = {}

    def index_document(self, *, label, repository_id, path, content,
                       revision=None, content_type=None,
                       source_category=None, facets=()):
        self._db.execute(
            "INSERT INTO docs (source_id, title, content, source_category)"
            " VALUES (?, ?, ?, ?)",
            (path, label, content, source_category),
        )
        self._sources[path] = {
            "label": label,
            "repository_id": repository_id,
            "path": path,
            "content": content,
            "revision": revision,
            "content_type": content_type,
            "source_category": source_category,
            "facets": facets,
            # Freshness input, recorded honestly: the actual index time.
            "indexed_at": datetime.now(timezone.utc).isoformat(),
        }
        self._db.commit()

    def search(self, query, limit=10):
        rows = self._db.execute(
            "SELECT source_id, title, content FROM docs"
            " WHERE docs MATCH ? LIMIT ?",
            (query, limit),
        ).fetchall()
        return [_CorpusHit(source_id=r[0], title=r[1], content=r[2]) for r in rows]

    def get_source(self, source_id):
        return dict(self._sources[source_id])


def test_projection_shape():
    ev = {
        "event_id": "EVT-abc", "event_type": "execution.tool_call",
        "mission_id": "M-P", "timestamp": "2026-10-17T00:00:00+00:00",
        "metrics": {"capability_id": "c", "adapter": "a"},
    }
    projected = st.project_session_event(ev)
    assert projected["source_category"] == "session"
    assert projected["revision"] is None  # indexed-at honesty: no revision pretended
    assert projected["repository_id"] == "M-P"
    assert "M-P" in projected["content"]  # mission scope retrievable
    assert projected["facets"] == ("session", "execution.tool_call")


def test_session_events_land_in_p1b_retrievable_by_mission(tmp_path):
    store = _Fts5CorpusStub()
    # single-token mission ids: FTS5 tokenizes on punctuation, so the scope
    # token must survive tokenization to prove mission-scoped retrieval.
    ctx_a = _ctx("MALPHA", store_dir=tmp_path / "sA")
    ctx_b = _ctx("MBETA", store_dir=tmp_path / "sB")
    with st.session_context(ctx_a):
        st.record_tool_call(_mk_adapter("a"), "alpha.search", {"q": "ledger"}, 1.0, "ok")
    with st.session_context(ctx_b):
        st.record_tool_call(_mk_adapter("b"), "beta.lookup", {"q": "other"}, 1.0, "ok")
    for sdir in (tmp_path / "sA", tmp_path / "sB"):
        for ev in G.read_events(sdir, event_types=["execution.tool_call"]):
            store.index_document(**st.project_session_event(ev))
    hits_a = store.search("MALPHA", limit=10)
    assert hits_a, "mission A session events retrievable by mission scope"
    assert all("MALPHA" in (h.title + h.content) for h in hits_a)
    assert not any("MBETA" in (h.title + h.content) for h in hits_a)
    hits_b = store.search("MBETA", limit=10)
    assert hits_b, "mission B session events retrievable by mission scope"
    assert all("MBETA" in (h.title + h.content) for h in hits_b)
    assert not any("MALPHA" in (h.title + h.content) for h in hits_b)
    # freshness inputs recorded honestly: indexed_at set, no revision
    src = store.get_source(hits_a[0].source_id)
    assert src["source_category"] == "session"
    assert src["revision"] is None
    assert src["indexed_at"]


# ---------------------------------------------------------------------------
# Helpers — file_observation / mission.decision
# ---------------------------------------------------------------------------


def test_emit_file_observation(tmp_path):
    ctx = _ctx("M-FO", store_dir=tmp_path)
    with st.session_context(ctx):
        receipt = st.emit_file_observation(
            "/x/y.py", content=b"print(1)\n", byte_range=(0, 9),
        )
    assert receipt["status"] == "RECORDED"
    ev = G.read_events(tmp_path, event_types=["execution.file_observation"])[0]
    assert ev["metrics"]["path"] == "/x/y.py"
    assert ev["metrics"]["content_sha256"] == hashlib.sha256(b"print(1)\n").hexdigest()
    assert ev["metrics"]["byte_start"] == 0 and ev["metrics"]["byte_end"] == 9
    assert "print(1)" not in json.dumps(ev["metrics"])  # never the blob


def test_emit_file_observation_rejects_malformed():
    with pytest.raises(ValueError):
        st.emit_file_observation("")
    with pytest.raises(ValueError):
        st.emit_file_observation("/x", content=None, content_sha256=None)


def test_emit_decision(tmp_path):
    ctx = _ctx("M-D", store_dir=tmp_path)
    with st.session_context(ctx):
        receipt = st.emit_decision(
            decision_text="approve the extension",
            authority_event_id="AUTH-3",
        )
    assert receipt["status"] == "RECORDED"
    ev = G.read_events(tmp_path, event_types=["mission.decision"])[0]
    assert ev["metrics"]["authority_event_id"] == "AUTH-3"
    assert ev["metrics"]["decision_sha256"] == hashlib.sha256(
        b"approve the extension").hexdigest()
    assert "approve the extension" not in json.dumps(ev["metrics"])


def test_emit_decision_requires_authority_pointer():
    with pytest.raises(ValueError):
        st.emit_decision(decision_text="x", authority_event_id="")


# ---------------------------------------------------------------------------
# AC-NT-05 — no upstream, no network anywhere in the slice's path
# ---------------------------------------------------------------------------


def test_no_upstream_or_network_in_slice_files():
    repo = Path(adapter_base.__file__).parent
    changed = [
        repo / "session_tracking.py",
        repo / "adapter_base.py",
        repo / "cli" / "core" / "governance_telemetry.py",
    ]
    forbidden_imports = ("socket", "requests", "urllib", "http.client", "httpx")
    for path in changed:
        text = path.read_text(encoding="utf-8")
        for mod in forbidden_imports:
            assert f"import {mod}" not in text, f"{path.name} imports {mod}"
        # no upstream *code* references (prose mentions of the forbidden
        # scope are documentation, not dependencies)
        for pattern in ("from upstream", "import upstream", "upstream."):
            assert pattern not in text, f"{path.name} references {pattern}"
