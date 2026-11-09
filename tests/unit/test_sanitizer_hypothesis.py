import pytest

try:
    import hypothesis
    from hypothesis import given, settings
    from hypothesis import strategies as st
except ImportError:
    pytest.skip("hypothesis is not installed", allow_module_level=True)

from mini_concierge.cli.core.sanitizer import sanitize_event, sanitize_text


@given(st.text(max_size=2000))
def test_sanitize_text_never_raises(s: str):
    """sanitize_text must not raise on any Unicode input."""
    result = sanitize_text(s)
    assert isinstance(result, str)

@given(st.text(max_size=500))
def test_sanitize_text_no_ansi_in_output(s: str):
    """Output must contain no ANSI escape sequences."""
    import re
    result = sanitize_text(s)
    assert not re.search(r'\x1b\[', result)

@given(st.recursive(
    st.one_of(st.text(max_size=200), st.integers(), st.booleans(), st.none()),
    lambda children: st.dictionaries(st.text(max_size=50), children, max_size=10),
    max_leaves=20,
))
def test_sanitize_event_preserves_shape(data):
    """sanitize_event must not raise and must preserve dict/list shape."""
    result = sanitize_event(data)
    assert type(result) == type(data)
