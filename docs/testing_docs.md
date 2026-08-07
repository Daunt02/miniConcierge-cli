# Testing Documentation

This file records how to exercise the project's documentation alongside any code-level doc-tests.

## Examples as executable fixtures

The `tests/` directory already contains end-to-end tests:
- `tests/test_end_to_end.py`
- `tests/test_dag_replay_integration.py`

These should be treated as the source of truth for validating documented command examples.

## Doc-Driven Checks

1. Command syntax must match `cli/main.py` and `cli/commands/*.py`.
2. `python scripts/doc_lint.py` will verify namespace headers in:
   - `docs/cli/reference.md`
3. Validation capability is defined but not executed by `pack verify`, `vault validate`, and `civ verify`.

## Verification

```bash
python -m pytest tests/ -v
python scripts/doc_lint.py
```

If these pass, documented examples reflect live behavior.
