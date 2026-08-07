# Deterministic Execution and Formal Verification Workflow

Use this workflow to compile, seal, replay, formally verify, and export a compliance receipt.

## 1. Lint the portal configuration

```bash
python -m cli.main dag lint my-portal
```

## 2. Compile the intent into a plan DAG

```bash
python -m cli.main dag compile "Extract metrics and analyze trends" --out plan.json --portal my-portal
```

## 3. Seal the plan into a signed capsule

```bash
python -m cli.main dag seal plan.json --key .miniconcierge/rot1/private.pem --signer admin --out SealedCapsule.json
```

## 4. Verify zero-drift via replay

```bash
python -m cli.main dag replay SealedCapsule.json --key .miniconcierge/rot1/public.pem
```

## 5. Run the cave formal verifier on the trace

```bash
python -m cli.main civ verify <target_run_id>
python -m cli.main civ audit-export <target_run_id>
```

## 6. Optionally seal compliance with `civ chat`

```bash
python -m cli.main civ chat "Extract metrics and analyze trends"
```

This produces a DIGESTCAPSULE after C0-C4 governance gate approval.

## Related

- [pack lifecycle](pack-lifecycle.md)
- [capsule data format](../../data-formats/capsule.md)
