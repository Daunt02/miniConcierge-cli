# Mission archive and miniHDC inventory

## Purpose

This folder is the repository-local intake surface for the read-only mission-history reconciliation requested for `MINIASSIST-KAIROS-001`.

## Current snapshot

- Target repository: `Daunt02/miniConcierge-cli`, branch `main`, inspected tree `75ec00cc9609511d29c6166269194f0e65774b34`.
- Existing `docs/missions/` is preserved. This root `missions/` folder is a separate archive surface.
- Historical source: `Daunt02/missions-corpus`, branch `main`, tree `4656ce9c83395fa737cbfbcc539f3cc99274ed9e`.
- Machine-readable registry: `ALL-MISSIONS-REGISTRY.jsonl`, 499 records, blob SHA `472273777e930e9399d10bd00e4118bb64d93ad8`.
- Mission directories: 348; registry/directory overlap: 129; directory-only identities: 219; union: 718.
- Registry state-prefix candidates for proposed/draft/staged/idea/proposal: 71.
- Candidates with non-empty `miniMission.details`: 24.
- Candidates without such details: 47.

## Files

- `MINIASSIST-KAIROS-001.md` — read-only architectural mission definition.
- `MINIMISSION-ORIGIN-STATEMENTS.jsonl` — proposal-status candidates with registry `miniMission` fields preserved exactly when present, and explicit recovery markers otherwise.
- `MINIHDC-MISSIONS-MANIFEST.json` — snapshot inventory of registry and mission-directory identities.

## Completeness and provenance warning

This is a bounded snapshot, **not a completed all-time history archive**. The registry's `miniMission.details` field is often a summary, not the original user-issued prompt. Missing details are not reconstructed. Mission folders and registry states can disagree; state is copied as source data, not independently adjudicated.

miniHermes is designed as a replaceable execution provider and is not an authority. Its governance contracts require a separate verified authorization receipt before execution. No live miniHermes runtime was available in the current session, so no miniHermes scan or execution receipt is claimed. The remaining transcript/history recovery is explicitly assigned to the mission for a properly provisioned, governed miniHermes run.

## Invariants

- Read-only source inspection; preserve source corpus and source registry unchanged.
- Do not infer missing `miniMission` statements from titles or summaries.
- Do not equate proposed, registered, accepted, authorized, executed, verified, or sealed.
- miniGovern remains the sole authorization authority.
- miniHDC records and represents evidence; it does not authorize, adjudicate, or execute.
- Missing provenance, inaccessible transcripts, ambiguous identity, or incomplete coverage remain explicit gaps.
