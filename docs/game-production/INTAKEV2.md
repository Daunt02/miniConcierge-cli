# IntakeV2 — Canonical Enforcement (P1)

Mission: **MC-GAME-PRODUCTION-001-P1-INTAKEV2-001**
Program: MC-GAME-PRODUCTION-001, Phase P1 (closes gap B1)

## What this is

IntakeV2 promoted from document-only contract to a native, governed,
machine-enforced CLI capability:

```
intake-v2 validate mission.json   → schema + semantic + policy → sealed receipt (exit 0/1)
intake-v2 hash mission.json       → canonical sha256 (fail-closed; exit 0/1)
intake-v2 inspect mission.json    → human-readable summary (exit 0/1)
```

Pipeline: Raw Intake → Parse → Schema Validation → Semantic Validation →
Policy Validation → Canonical Normalization → Canonical Hash →
Validation Receipt. Fail-closed at every stage.

## Source contract

`MiniConcierge_ IntakeV2.docx` (Cab Driver Suite, OpenAPI 3.1 section),
ported via the hand-rolled reference validator. The port is rules-faithful;
intentional deviations are listed in
`src/mini_concierge/intakev2/schema.py::DEVIATIONS`.

## Layout

| Path | Role |
|---|---|
| `src/mini_concierge/intakev2/__init__.py` | Public API |
| `src/mini_concierge/intakev2/schema.py` | Contract rule tables (single source of truth), validator engine, JSON Schema renderer |
| `src/mini_concierge/intakev2/intake_v2.schema.json` | Canonical JSON Schema, v2.0.0 (generated; drift-tested) |
| `src/mini_concierge/intakev2/pipeline.py` | Validation stages, canonical hash, receipt sealing |
| `src/mini_concierge/cli/commands/intake_v2.py` | Typer commands, registered as `intake-v2` |

## Stage semantics

- **parse**: UTF-8 + JSON. Malformed body → `$.parse` error, reject.
- **schema**: docx contract, strict. `additionalProperties: false` at every
  object level; required fields, enums, patterns, length caps, integer
  ranges. Any violation → reject with `$.path`-addressed errors.
- **semantic**: game-intake rules (only when `payload.data` declares game
  production via `game_scope` or `project.type == "game"`). Requires a
  rights declaration (`rights` or `ip_policy`); validates `engine` against
  `unity|unreal|godot|engine_neutral` when declared (absent ⇒
  `engine_neutral`); records determinism / target platform.
- **policy**:
  - `rights.prohibited_reproduction`: an explicit reproduction request in
    `command`/`interpreted_goal` (fixed phrase list) fails closed when
    rights prohibit reproduction. Negations ("Do NOT copy … 1:1") do not
    match.
  - `required_capabilities` (optional): each `production: true` entry is
    resolved through the P0/P2 `CapabilityResolver` **read-only**. Anything
    but `ADMISSIBLE` → reject naming the capability state. No stub fallback.

## Canonical hash

`sha256(json.dumps(doc, sort_keys=True, separators=(",",":"),
ensure_ascii=False).encode("utf-8"))`. The golden fixture
`TOWERDEFENSE.ADRECREATION.V1` pins `87ebf774…535eedf`; tests enforce it.

## P1 → P2 seam

The resolver is reused read-only (`get_default_resolver()`; only
`.resolve()` is called). P1 changes no lifecycle or resolver semantics.

## Naming debt (recorded, not repaired)

`src/mini_concierge/mini_concierge/core/intake.py` defines an older,
unrelated `IntakeV2` (portal/scrape plan graphs, C0/C1). The canonical
IntakeV2 lives in the new `mini_concierge.intakev2` namespace precisely to
avoid colliding with it. The old class is untouched; its behavior is pinned
by `tests/test_intakev2_legacy_regression.py`. Unifying the two names is
deferred to a later mission — not this one.

## Receipts

- `MC-GAME-PRODUCTION-001-P1-INTAKEV2-SCHEMA-RECEIPT`
- `MC-GAME-PRODUCTION-001-P1-INTAKEV2-IMPLEMENTATION-RECEIPT`
- `MC-GAME-PRODUCTION-001-P1-INTAKEV2-TEST-RECEIPT`

All Ed25519-sealed per repo convention, in `docs/game-production/receipts/`.
