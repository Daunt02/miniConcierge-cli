# TODO — UM-2.36-ΔDeterminism Implementation

## Foundations

- [x] 1. Create `schemas/` JSON + base pydantic models (`event_log`, `adapter_manifest`, `environment_fingerprint`, `model_config`, `drift_point`, `effective_policy`, `message`)

## EventLog

- [x] 2. Create `event_log.py` (EventType, Event, EventLog)
- [ ] 3. Wire EventLog into `ledger_integrity`/`hdc`/`hvm_engine`/`dag_replay`

## Adapter Pinning (MC-040/041/042)

- [x] 4. Create `adapter_manifest.py`, `environment_fingerprint.py`, `model_config.py`
- [ ] 5. Wire into `dag_sealer`, `web_adapter`, LLM path

## DriftPoint (MC-050)

- [x] 6. Create `drift_point.py` (DriftCategory, DriftPoint, ReplayReport, classify_drift)
- [ ] 7. Rework `hvm.py`/`hdc.py` drift handling

## PolicyCompiler (MC-070)

- [x] 8. Create `policy_compiler.py` (EffectivePolicy, compile_policy)
- [ ] 9. Rewire `gate_engine.py` C0–C4 to consult EffectivePolicy

## Behavior Changes

- [x] 11. Create `message.py` (ActorMessage + GovernanceEnforcer) + `message.schema.json`
- [x] 13. Create `acceptance_dsl.py` (AcceptanceCheck DSL)
- [x] 14. Create `retry_policy.py` (deterministic retry strategy)
- [ ] 10. ScrapeAllowed snapshots (`web_adapter.py` snapshot modes)
- [ ] 12. miniSLM boundaries (`slm_adapter.py`, TUB writes → EventLog)

## CLI Commands

- [ ] 15. Create `eventlog.py`, `policy.py`, `replay.py`, `snapshot.py` commands
- [ ] 16. Register commands + update `CHANGELOG.md`

## Tests

- [ ] 17. Add tests covering all new modules + backward compat
