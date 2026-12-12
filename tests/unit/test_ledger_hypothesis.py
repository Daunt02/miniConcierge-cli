import pytest

try:
    import hypothesis
    from hypothesis import given, settings
    from hypothesis import strategies as st
except ImportError:
    pytest.skip("hypothesis is not installed", allow_module_level=True)

from mini_concierge.cli.core.ledger_integrity import seal_ledger_record, verify_ledger_record

_simple_value = st.one_of(st.text(max_size=100), st.integers(0, 9999), st.booleans())

@given(st.dictionaries(st.text(min_size=1, max_size=50).filter(
    lambda k: k not in {"trace_hash", "trace_signature", "integrity_algorithm"}
), _simple_value, max_size=10))
@settings(max_examples=50, deadline=None)
def test_seal_verify_roundtrip(record: dict):
    """Any dict must survive seal → verify with True result."""
    # Requires a registered keypair; skip if none present
    from mini_concierge.cli.core.crypto import get_current_key_id
    if not get_current_key_id():
        return
    sealed = seal_ledger_record(record)
    assert verify_ledger_record(sealed) is True
