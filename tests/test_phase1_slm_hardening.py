"""Phase 1 tests — Epic 1 (Gemma3 hardening) + Epic 4 (Deterministic L1 cache).

Covers:
- config-hash stability & change-on-config
- Gemma3 profile detection
- prompt-template registry determinism
- overflow-decay determinism
- vocabulary-freeze enforcement
- citation/confidence tags
- ModelConfigValidator determinism enforcement
- EvidenceIndex + L1-cache deterministic rebuild from EventLog
"""
from __future__ import annotations

import pytest

from mini_concierge.cli.core.tub_config import TubConfig, canonical_config_hash
from mini_concierge.cli.core.evidence_index import EvidenceIndex, EvidenceEntry
from mini_concierge.cli.core.gemma3_profile import detect_gemma3_profile
from mini_concierge.cli.core.prompt_template_registry import render_prompt, registry_hash
from mini_concierge.cli.core.overflow_decay import decay_vector, decay_reproducible
from mini_concierge.cli.core.vocabulary_freeze import (
    build_freeze,
    validate_token_change,
    VocabularyFreeze,
)
from mini_concierge.cli.core.citation import (
    embed_fact,
    extract_facts,
    verify_confidence,
    extract_confidence_prefix,
)
from mini_concierge.cli.core.model_config_validator import (
    validate_model_config,
    validate_tub_config,
    DeterminismViolation,
)
from mini_concierge.cli.core.l1_cache import L1Cache, compare_states, rebuild_state_from_eventlog
from mini_concierge.cli.core.event_log import EventLog, EventType
from mini_concierge.cli.core.mini_slm_translator import MiniSLMTranslator


# ---------------------------------------------------------------------------
# Epic 4 — TUB config hash (D2)
# ---------------------------------------------------------------------------
def test_config_hash_stable():
    assert TubConfig().config_hash() == TubConfig().config_hash()


def test_config_hash_changes_on_config():
    a = TubConfig().config_hash()
    b = TubConfig(gemma_version="gemma3-4b").config_hash()
    assert a != b


def test_canonical_config_hash_equivalent():
    cfg = {"gemma_version": "gemma3-1b", "temperature": 0.0}
    assert canonical_config_hash(cfg) == canonical_config_hash(dict(cfg))


# ---------------------------------------------------------------------------
# Epic 1 — Gemma3 profile (A1)
# ---------------------------------------------------------------------------
def test_gemma3_profile_detection():
    p = detect_gemma3_profile("gemma-3-1b-it", loaded=True)
    assert p.runtime == "gemma3"
    assert p.context_window == 8192


def test_gemma3_profile_id_alone_grants_nothing():
    # The id string alone never establishes a loaded runtime.
    p = detect_gemma3_profile("gemma-3-1b-it")
    assert p.runtime == "unknown"


def test_gemma3_profile_unknown():
    p = detect_gemma3_profile("llama-3")
    assert p.runtime == "unknown"


# ---------------------------------------------------------------------------
# Epic 1 — Prompt-template registry (A2)
# ---------------------------------------------------------------------------
def test_render_deterministic():
    fields = {"component": "X", "operation": "lock", "potential": "0.5", "threshold": "0.1"}
    a = render_prompt("kairos", fields)
    b = render_prompt("kairos", fields)
    assert a.text == b.text
    assert len(a.template_hash) == 64


def test_registry_hash_stable():
    assert registry_hash() == registry_hash()


# ---------------------------------------------------------------------------
# Epic 1 — Overflow decay (A3)
# ---------------------------------------------------------------------------
def test_decay_no_overflow():
    r = decay_vector([1.0, 2.0], context_window=10, token_count=5, gamma=0.1)
    assert r.overflow_tokens == 0
    assert r.decay_factor == 1.0
    assert r.vector == [1.0, 2.0]


def test_decay_overflow():
    r = decay_vector([1.0, 2.0], context_window=4, token_count=10, gamma=0.1)
    assert r.overflow_tokens == 6
    assert r.decay_factor < 1.0
    assert decay_reproducible([1.0, 2.0], 4, 10)


# ---------------------------------------------------------------------------
# Epic 1 — Vocabulary freeze (A4)
# ---------------------------------------------------------------------------
def test_vocab_freeze_unchanged_ok():
    f = build_freeze(["a", "b"])
    validate_token_change(f, ["a", "b"])  # no change -> ok


def test_vocab_freeze_change_without_bump_raises():
    f = build_freeze(["a", "b"])
    with pytest.raises(ValueError):
        validate_token_change(f, ["a", "b", "c"])


def test_freeze_hash_len():
    f = build_freeze(["a", "b"])
    assert len(f.freeze_hash) == 64


# ---------------------------------------------------------------------------
# Epic 1 — Citation embedding (A6)
# ---------------------------------------------------------------------------
def test_embed_and_extract_fact():
    text = embed_fact("hello", source="s1", confidence=0.84)
    facts = extract_facts(text)
    assert len(facts) == 1
    assert facts[0]["source"] == "s1"
    assert abs(facts[0]["confidence"] - 0.84) < 1e-6


def test_verify_confidence():
    text = embed_fact("hello", source="s1", confidence=0.84)
    assert verify_confidence(text, 0.84)
    assert not verify_confidence(text, 0.90)


def test_confidence_prefix():
    text = embed_fact("hello", source="s1", confidence=0.84)
    assert extract_confidence_prefix(text) == 0.84


# ---------------------------------------------------------------------------
# Epic 4 — ModelConfigValidator (D6)
# ---------------------------------------------------------------------------
def test_valid_model_config():
    mc = validate_model_config("gemma3-1b")
    assert mc.model == "gemma3-1b"


def test_nonzero_temp_raises():
    with pytest.raises(DeterminismViolation):
        validate_model_config("gemma3-1b", temperature=0.5)


def test_tub_config_determinism():
    cfg = TubConfig(vocabulary_hash="a" * 64)
    validate_tub_config(cfg)  # ok


# ---------------------------------------------------------------------------
# Epic 4 — EvidenceIndex + L1 cache rebuild (D1/D3/D4/D5)
# ---------------------------------------------------------------------------
def _make_log_with_tub_write(config_hash: str) -> EventLog:
    log = EventLog(name="test")
    log.append(
        EventType.TUB_WRITE,
        "Forge",
        {"x": 1},
        extra={
            "tenant_id": "t1",
            "tub_id": "b1",
            "hv": [1, 2, 3],
            "config_hash": config_hash,
        },
    )
    return log


def test_evidence_index_query():
    idx = EvidenceIndex()
    idx.add(
        EvidenceEntry(
            tenant_id="t1", tub_id="b1", event_seq=1, event_id="e1",
            config_hash="c1", payload_hash="p1",
        )
    )
    idx.add(
        EvidenceEntry(
            tenant_id="t1", tub_id="b2", event_seq=2, event_id="e2",
            config_hash="c2", payload_hash="p2",
        )
    )
    assert len(idx.query("t1", "b1")) == 1
    assert len(idx.query("t1")) == 2
    assert idx.tenant_count("t1") == 2


def test_l1_cache_rebuild_deterministic():
    log = _make_log_with_tub_write("cfg123")
    cache1 = rebuild_state_from_eventlog(log)
    cache2 = rebuild_state_from_eventlog(log)
    assert cache1.state_hash() == cache2.state_hash()
    assert len(compare_states(cache1, cache2)) == 0
    assert len(cache1) == 1


def test_l1_cache_drift_detected():
    log = _make_log_with_tub_write("cfg123")
    cache1 = rebuild_state_from_eventlog(log)
    # Tamper with one cache -> drift should be flagged.
    cache1._records[("t1", "b1")].vector = [9, 9, 9]
    drifts = compare_states(cache1, rebuild_state_from_eventlog(log))
    assert len(drifts) > 0
    assert any(d.category.value == "MEMORY" for d in drifts)


# ---------------------------------------------------------------------------
# Epic 1 — Redaction guard + translator (A6/A7)
# ---------------------------------------------------------------------------
def test_translator_embeds_citation():
    out = MiniSLMTranslator.translate(
        {"component": "c1", "operation": "lock", "potential": 0.5, "threshold": 0.1},
        "kairos",
    )
    assert "<fact" in out
    assert "【c=" in out
