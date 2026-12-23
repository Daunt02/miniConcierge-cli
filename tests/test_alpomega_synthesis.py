import pytest

from mini_concierge.alpomega import ALPOmegaSynthesizer, SourceRef, Symbol

def source() -> SourceRef:
    return SourceRef(
        repository="Daunt02/miniConcierge-cli",
        path="test",
        ref="test",
        evidence_hash="e" * 64,
    )

def test_synthesizer_rejects_incomplete_registry() -> None:
    synth = ALPOmegaSynthesizer()
    synth.ingest_symbols([Symbol(1, "⊙", "S", source_refs=(source(),))])
    report = synth.report()
    assert not report.complete
    assert report.missing_count == 391
    with pytest.raises(RuntimeError):
        synth.finalize()

def test_duplicate_sources_merge_without_fabrication() -> None:
    synth = ALPOmegaSynthesizer(target_count=2)
    s = source()
    synth.ingest_symbols([
        Symbol(1, "auction", "F", source_refs=(s,)),
        Symbol(2, "auction", "F", source_refs=(s,)),
    ])
    assert synth.report().unique_count == 1

def test_family_conflict_is_hard_failure() -> None:
    synth = ALPOmegaSynthesizer(target_count=2)
    s = source()
    synth.ingest_symbols([Symbol(1, "x", "F", source_refs=(s,))])
    with pytest.raises(ValueError):
        synth.ingest_symbols([Symbol(2, "x", "M", source_refs=(s,))])
