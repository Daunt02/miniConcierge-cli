# Contributing

Help maintain miniConcierge and its documentation. If a pull request changes `cli/` or `cli/commands/`, update at least these files:

- `docs/cli/reference.md`
- `docs/cli/namespaces/<changed-namespace>.md`
- `docs/data-formats/*.md` if new on-disk artifacts are introduced
- `docs/workflows/*.md` if the change affects an end-to-end example
- `CHANGELOG.md`

Before submitting, run:

```bash
python -m pytest tests/ -v
python scripts/doc_lint.py
```

## Documentation standards

- Use code examples that run verbatim with `python -m cli.main ...`.
- Place setup steps at the top of a feature doc if prerequisites are required.
- Keep table of contents updates localized to the nearest `README.md` or index file.
- When adding a new namespace or command, add its entry to:
  - `docs/cli/namespaces/README.md`
  - `docs/cli/reference.md`

## Review checklist for docs changes

- [ ] Every command referenced in prose exists in `cli/main.py`.
- [ ] Every option name matches Typer-decorated arguments.
- [ ] Examples reflect Windows users and `python -m cli.main` entrypoint.
- [ ] Security-sensitive behavior still directs readers to `docs/security/*`.
