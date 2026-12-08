#!/usr/bin/env python3
"""receipt.seal v0.1.1 — emit, validate, and chain-verify machine-readable
sealed execution receipts.

Canonical field set: Alpha-1 06_RECEIPT_SPEC minimum receipt
(~/workspace/miniAdapters/alpha1/06_RECEIPT_SPEC.md) plus megaprompt
section IX fields. Where the two overlap, Alpha-1 names are canonical;
section IX aliases (execution_id, parent_execution) are normalized on input.

Sealing: SHA-256 over canonical JSON bytes (sorted keys, compact separators,
UTF-8) of the receipt body EXCLUDING the seal block itself. Sealed receipts
are write-once: corrections are new receipts whose lineage.parent_exchange_id
points at the superseded receipt.

v0.1.1: cross-chain parent resolution (MUSE-SEALER-HARDENING-001).
verify-chain resolves lineage.parent_exchange_id against the primary chain
plus explicitly supplied parent chains (--include DIR, --parent-manifest),
classifying each reference as SAME_CHAIN / CROSS_CHAIN / MISSING /
MALFORMED / AMBIGUOUS. No raw KeyError escapes; invalid ancestry fails
closed.

Usage:
  seal.py seal --input execution.json --out receipt.json
  seal.py validate --receipt receipt.json
  seal.py verify-chain --dir receipts/
  seal.py verify-chain --dir remediations/receipts/ \
      --parent-manifest audits/MUSE-AUDIT-PLAID-001/AUDIT-MANIFEST.json
  seal.py evidence-check --receipt receipt.json --evidence-dir DIR

Exit codes: 0 = ok, 1 = validation/verification failure, 2 = usage error.
"""

import argparse
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

SCHEMA_VERSION = "1.0.0"
SEAL_ALGORITHM = "sha256-canonical-json-v1"

try:
    import jsonschema
    _HAS_JSONSCHEMA = True
except ImportError:  # pragma: no cover
    _HAS_JSONSCHEMA = False

REQUIRED_EXECUTION_FIELDS = [
    "exchange_id", "skill_id", "skill_version", "operation", "adapter",
    "determinism_class", "input_hash", "authorization", "governance_status",
    "started_at", "completed_at", "result", "verification", "evidence_refs",
    "artifacts", "lineage", "errors", "unknowns",
]

OPTIONAL_EXECUTION_FIELDS = [
    "target", "intent_hash", "output_hash", "governance_ref",
    "limitations", "confidence",
    # MUSE-LIVE-PLAID-001 §5: VerificationReceipt (fabric) rides its
    # domain_verification block inside the receipt-v1 envelope
    # (additionalProperties:true). It must survive sealing; dropping it
    # silently is a receipt-integrity defect. Additive only: records
    # without the field are unaffected.
    "domain_verification",
]


# ---------------------------------------------------------------- canonical

def canonical_bytes(obj) -> bytes:
    """Canonical JSON bytes: sorted keys, compact separators, UTF-8."""
    return json.dumps(obj, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=True).encode("utf-8")


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def load_schema() -> dict:
    path = Path(__file__).resolve().parent / "receipt-v1.schema.json"
    return json.loads(path.read_text(encoding="utf-8"))


# ---------------------------------------------------------------- normalize

def normalize_execution_record(rec: dict) -> dict:
    """Map section IX aliases to Alpha-1 canonical names. Pure function."""
    rec = dict(rec)
    if "execution_id" in rec and "exchange_id" not in rec:
        rec["exchange_id"] = rec["execution_id"]
    rec.pop("execution_id", None)
    lineage = dict(rec.get("lineage") or {})
    if "parent_execution" in rec and not lineage.get("parent_exchange_id"):
        lineage["parent_exchange_id"] = rec["parent_execution"]
    rec.pop("parent_execution", None)
    rec["lineage"] = lineage
    return rec


# ---------------------------------------------------------------- seal

def build_receipt(execution: dict) -> dict:
    """Build and seal a receipt from an execution record. Raises ValueError
    on missing required fields. Never mutates the input."""
    rec = normalize_execution_record(execution)
    missing = [f for f in REQUIRED_EXECUTION_FIELDS if f not in rec]
    if missing:
        raise ValueError(f"missing required execution fields: {missing}")
    receipt = {f: rec[f] for f in REQUIRED_EXECUTION_FIELDS}
    for f in OPTIONAL_EXECUTION_FIELDS:
        if f in rec:
            receipt[f] = rec[f]
    # Pass through explicitly-marked derivation provenance.
    for f in ("_derived", "derived_from", "external_identifier"):
        if f in rec:
            receipt[f] = rec[f]
    receipt["receipt_id"] = rec.get("receipt_id",
                                    f"receipt-{rec['exchange_id']}")
    receipt["receipt_schema_version"] = SCHEMA_VERSION
    receipt["timestamp"] = rec.get("timestamp", rec["completed_at"])
    receipt["sealed_at"] = utcnow()
    body = {k: v for k, v in receipt.items()}
    receipt["seal"] = {
        "algorithm": SEAL_ALGORITHM,
        "receipt_hash": sha256_hex(canonical_bytes(body)),
    }
    return receipt


# ---------------------------------------------------------------- validate

def validate_receipt(receipt: dict) -> list:
    """Return a list of validation errors (empty = valid). Checks JSON
    schema conformance AND seal integrity (recomputed hash)."""
    errors = []
    if _HAS_JSONSCHEMA:
        try:
            jsonschema.validate(receipt, load_schema())
        except jsonschema.ValidationError as e:
            errors.append(f"schema: {e.message}")
    else:
        errors.append("jsonschema unavailable: schema check skipped "
                      "(seal check still enforced)")
    seal = receipt.get("seal") or {}
    if seal.get("algorithm") != SEAL_ALGORITHM:
        errors.append(f"seal: unknown algorithm {seal.get('algorithm')!r}")
    else:
        body = {k: v for k, v in receipt.items() if k != "seal"}
        want = seal.get("receipt_hash")
        got = sha256_hex(canonical_bytes(body))
        if want != got:
            errors.append("seal: receipt_hash mismatch — receipt was modified "
                          "after sealing or was not sealed by this tool")
    return errors


# ---------------------------------------------------------------- chain
#
# v0.1.1 cross-chain hardening (MUSE-SEALER-HARDENING-001):
# lineage.parent_exchange_id may reference a receipt that lives in a
# *different* chain (e.g. remediation receipts -> audit receipt). The old
# ancestor walk did by_id[cur] with no guard and raised a raw KeyError.
# Parent resolution is now explicit and total: every reference classifies
# as SAME_CHAIN / CROSS_CHAIN / MISSING / MALFORMED / AMBIGUOUS, and no
# raw KeyError can escape. Cross-chain parents are discovered ONLY through
# explicitly supplied chains (--include DIR / --parent-manifest), never by
# silent filesystem search.

PARENT_SAME_CHAIN = "SAME_CHAIN"
PARENT_CROSS_CHAIN = "CROSS_CHAIN"
PARENT_MISSING = "MISSING"
PARENT_MALFORMED = "MALFORMED"
PARENT_AMBIGUOUS = "AMBIGUOUS"


def parent_reference_of(receipt):
    """Classify a receipt's parent reference.

    Returns (kind, pid) where kind is 'none' (root/terminal), 'ok', or
    'malformed'. Never raises on hostile input."""
    lineage = receipt.get("lineage")
    if lineage is None:
        return ("none", None)
    if not isinstance(lineage, dict):
        return ("malformed", lineage)
    pid = lineage.get("parent_exchange_id")
    if pid is None or pid == "":
        return ("none", None)
    if not isinstance(pid, str) or not pid.strip():
        return ("malformed", pid)
    return ("ok", pid)


def _chain_index(receipts):
    """Index receipts by exchange_id. Returns (by_id, duplicates)."""
    by_id, duplicates = {}, set()
    for r in receipts:
        if not isinstance(r, dict):
            continue
        rid = r.get("exchange_id")
        if rid is None:
            continue
        if rid in by_id:
            duplicates.add(rid)
        else:
            by_id[rid] = r
    return by_id, duplicates


def resolve_parent(pid, chains):
    """Resolve a parent id against an ordered chain list.

    chains: [(chain_id, by_id, duplicates), ...]; chains[0] is primary.
    Returns (status, chain_id, parent_receipt) with status in
    SAME_CHAIN / CROSS_CHAIN / MISSING / MALFORMED / AMBIGUOUS."""
    if not isinstance(pid, str) or not pid.strip():
        return (PARENT_MALFORMED, None, None)
    hits = []
    for chain_id, by_id, duplicates in chains:
        if pid in duplicates:
            return (PARENT_AMBIGUOUS, None, None)
        if pid in by_id:
            hits.append((chain_id, by_id[pid]))
    if not hits:
        return (PARENT_MISSING, None, None)
    if len(hits) > 1:
        return (PARENT_AMBIGUOUS, None, None)
    chain_id, parent = hits[0]
    status = (PARENT_SAME_CHAIN if chain_id == chains[0][0]
              else PARENT_CROSS_CHAIN)
    return (status, chain_id, parent)


def _seal_integrity(receipt):
    """Recompute the seal hash over canonical bytes. Returns
    (ok, expected_hash, computed_hash). Pure seal check, no schema."""
    seal = receipt.get("seal") or {}
    if seal.get("algorithm") != SEAL_ALGORITHM:
        return (False, seal.get("receipt_hash"), None)
    body = {k: v for k, v in receipt.items() if k != "seal"}
    computed = sha256_hex(canonical_bytes(body))
    return (seal.get("receipt_hash") == computed,
            seal.get("receipt_hash"), computed)


def verify_chain_full(receipts, chain_id="primary", extra_chains=None):
    """Verify a receipt chain with explicit cross-chain parent resolution.

    receipts: primary chain receipts.
    extra_chains: iterable of (chain_id, receipts) treated as read-only
        parent chains (discovered via --include / --parent-manifest, never
        by implicit search).

    Returns a dict with findings (list of strings), transitions (list of
    cross-chain transition records), and status PASS/FAIL. Never raises
    KeyError on unresolvable ancestry; invalid ancestry fails closed.
    """
    extra_chains = list(extra_chains or [])
    primary_by_id, primary_dups = _chain_index(receipts)
    chains = [(chain_id, primary_by_id, primary_dups)]
    for cid, crecs in extra_chains:
        cby, cdups = _chain_index(crecs)
        chains.append((cid, cby, cdups))

    findings, transitions = [], []
    for cid, _, dups in chains:
        for dup in sorted(dups):
            findings.append(f"{cid}: duplicate exchange_id {dup!r} "
                            f"[AMBIGUOUS — FAIL_CLOSED]")
    for r in receipts:
        if not isinstance(r, dict) or r.get("exchange_id") is None:
            findings.append(f"{chain_id}: receipt without exchange_id "
                            f"[MALFORMED — FAIL_CLOSED]")
            continue
        rid = r.get("exchange_id")
        kind, pid = parent_reference_of(r)
        if kind == "none":
            continue  # terminal root
        if kind == "malformed":
            findings.append(f"{chain_id}:{rid}: MALFORMED parent reference "
                            f"{pid!r} [FAIL_CLOSED]")
            continue
        if pid == rid:
            findings.append(f"{chain_id}:{rid}: parent is self")
            continue
        status, pchain, parent = resolve_parent(pid, chains)
        if status == PARENT_MISSING:
            findings.append(f"{chain_id}:{rid}: parent {pid} not in "
                            f"receipt set [MISSING — FAIL_CLOSED]")
            continue
        if status == PARENT_AMBIGUOUS:
            findings.append(f"{chain_id}:{rid}: parent {pid} resolves "
                            f"ambiguously across chains "
                            f"[AMBIGUOUS — FAIL_CLOSED]")
            continue
        if status == PARENT_CROSS_CHAIN:
            ok, want, got = _seal_integrity(parent)
            transition = {
                "child_chain": chain_id,
                "child_receipt": rid,
                "child_receipt_id": r.get("receipt_id"),
                "parent_reference": pid,
                "parent_chain": pchain,
                "parent_receipt": parent.get("exchange_id"),
                "parent_receipt_id": parent.get("receipt_id"),
                "parent_hash_expected": want,
                "parent_hash_computed": got,
                "parent_seal_valid": ok,
                "ancestry": [f"{chain_id}:{rid}",
                             f"{pchain}:{parent.get('exchange_id')}"],
                "cycle_detected": False,
                "status": "PASS" if ok else "FAIL_CLOSED",
                "failure_class": None if ok else "PARENT_SEAL_INVALID",
            }
            if not ok:
                findings.append(
                    f"{chain_id}:{rid}: cross-chain parent {pid} "
                    f"({pchain}) failed seal integrity "
                    f"[TAMPERED — FAIL_CLOSED]")
            transitions.append(transition)
            # Ancestry continuation: walk the parent's lineage across all
            # chains with cross-chain cycle detection.
            seen = {rid}
            cur = parent.get("exchange_id")
            while cur and cur not in seen:
                seen.add(cur)
                cur_rec = next((c[1][cur] for c in chains if cur in c[1]),
                               None)
                if cur_rec is None:
                    break  # defensive; resolve_parent already classified
                ckind, cpid = parent_reference_of(cur_rec)
                if ckind != "ok" or cpid == cur or (
                        ckind == "ok" and cpid in seen):
                    if ckind == "ok" and (cpid == cur or cpid in seen):
                        transition["cycle_detected"] = True
                        transition["status"] = "FAIL_CLOSED"
                        transition["failure_class"] = "CYCLIC_ANCESTRY"
                        findings.append(
                            f"{chain_id}:{rid}: cyclic ancestry at "
                            f"{cpid if ckind == 'ok' else cur} "
                            f"[FAIL_CLOSED]")
                    break
                cstatus, ccid, _ = resolve_parent(cpid, chains)
                transition["ancestry"].append(
                    f"{ccid}:{cpid}" if cstatus in
                    (PARENT_SAME_CHAIN, PARENT_CROSS_CHAIN) else
                    f"?{cstatus}:{cpid}")
                if cstatus not in (PARENT_SAME_CHAIN, PARENT_CROSS_CHAIN):
                    break  # ancestor's own record carries the finding
                cur = cpid
            continue
        # SAME_CHAIN: walk ancestors across the multi-chain index; every hop
        # is re-resolved so a broken mid-chain link stops the walk instead
        # of raising KeyError. A cross-chain hop encountered mid-walk stops
        # the walk: the ancestor's own record carries the transition.
        seen = {rid}
        cur = pid
        while cur:
            if cur in seen:
                findings.append(f"{chain_id}:{rid}: lineage cycle at {cur}")
                break
            seen.add(cur)
            cur_rec = next((c[1][cur] for c in chains if cur in c[1]), None)
            if cur_rec is None:
                break  # defensive; resolve_parent already classified
            ckind, cpid = parent_reference_of(cur_rec)
            if ckind != "ok":
                break  # ancestor's own record carries the finding
            cstatus, _, _ = resolve_parent(cpid, chains)
            if cstatus not in (PARENT_SAME_CHAIN, PARENT_CROSS_CHAIN):
                break  # ancestor's own record carries the finding
            if cstatus == PARENT_CROSS_CHAIN:
                break  # ancestor's own record carries the transition
            cur = cpid
    return {
        "status": "PASS" if not findings else "FAIL",
        "chain_id": chain_id,
        "receipt_count": len(receipts),
        "extra_chain_ids": [cid for cid, _ in extra_chains],
        "findings": findings,
        "transitions": transitions,
    }


def verify_chain(receipts):
    """Backward-compatible wrapper: returns findings only.

    Same-chain behavior is unchanged: every lineage.parent_exchange_id
    must resolve within the set; no self-parents, no cycles."""
    return verify_chain_full(receipts)["findings"]


def load_manifest_chain(manifest_path, chain_id=None):
    """Load a cross-chain parent chain from the repository's canonical
    manifest formats:
      * {"artifacts": {relpath: sha256}, ...}  (remediation-era manifest;
        paths are relative to the manifest directory), or
      * {"inputs": [{"path": ..., "sha256": ...}, ...]}  (audit-era
        manifest; paths may be absolute).

    Read-only and fail-closed: rejects relative paths that escape the
    manifest base ('..' / absolute-where-relative-expected), verifies
    every file's sha256 against the manifest before indexing it, and only
    indexes files that parse as receipts (dicts with an exchange_id).
    Returns (chain_id, receipts, findings)."""
    findings, receipts = [], []
    mpath = Path(manifest_path)
    try:
        data = json.loads(mpath.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        return (chain_id or mpath.stem, [],
                [f"manifest {manifest_path}: unreadable ({e}) "
                 f"[MALFORMED — FAIL_CLOSED]"])
    entries = []  # (display_path, want_hash, target_path)
    base = mpath.parent.resolve()
    artifacts = data.get("artifacts")
    inputs = data.get("inputs")
    if isinstance(artifacts, dict):
        for relpath, want in sorted(artifacts.items()):
            p = Path(relpath)
            if p.is_absolute() or ".." in p.parts:
                findings.append(f"manifest {manifest_path}: rejected unsafe "
                                f"path {relpath!r} [FAIL_CLOSED]")
                continue
            if p.suffix != ".json":
                continue
            entries.append((relpath, want, base / p))
    elif isinstance(inputs, list):
        for item in inputs:
            if not isinstance(item, dict):
                continue
            ipath, want = item.get("path"), item.get("sha256")
            if not ipath or not want:
                continue
            p = Path(ipath)
            if p.suffix != ".json":
                continue
            if not p.is_absolute() and ".." in p.parts:
                findings.append(f"manifest {manifest_path}: rejected unsafe "
                                f"path {ipath!r} [FAIL_CLOSED]")
                continue
            entries.append((ipath, want, p if p.is_absolute() else base / p))
    else:
        return (chain_id or mpath.stem, [],
                [f"manifest {manifest_path}: neither 'artifacts' mapping "
                 f"nor 'inputs' list present [MALFORMED — FAIL_CLOSED]"])
    cid = chain_id or data.get("mission_id") or data.get("audit_id") or \
        mpath.stem
    for display, want, target in entries:
        try:
            resolved = target.resolve()
        except OSError as e:
            findings.append(f"manifest {manifest_path}: cannot resolve "
                            f"{display!r} ({e}) [FAIL_CLOSED]")
            continue
        if not target.is_absolute():
            try:
                resolved.relative_to(base)
            except ValueError:
                findings.append(f"manifest {manifest_path}: {display!r} "
                                f"escapes manifest base [FAIL_CLOSED]")
                continue
        if not resolved.is_file():
            findings.append(f"manifest {manifest_path}: {display} MISSING "
                            f"[FAIL_CLOSED]")
            continue
        raw = resolved.read_bytes()
        if sha256_hex(raw) != want:
            findings.append(f"manifest {manifest_path}: {display} HASH "
                            f"MISMATCH — parent bytes do not match manifest "
                            f"[TAMPERED — FAIL_CLOSED]")
            continue
        try:
            obj = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            continue
        if isinstance(obj, dict) and obj.get("exchange_id"):
            receipts.append(obj)
    return (cid, receipts, findings)


# ---------------------------------------------------------------- evidence

def evidence_check(receipt: dict, evidence_dir) -> list:
    """Recompute sha256 of referenced evidence files (policy full/excerpt).
    hash-only refs are reported, not verified. Returns findings."""
    findings = []
    base = Path(evidence_dir)
    for e in receipt.get("evidence_refs", []):
        ref, want, policy = e["ref"], e["sha256"], e.get("policy")
        if policy == "hash-only":
            findings.append(f"{ref}: hash-only policy — bytes not verifiable")
            continue
        p = base / ref
        if not p.is_file():
            findings.append(f"{ref}: MISSING under {evidence_dir}")
            continue
        got = sha256_hex(p.read_bytes())
        if got != want:
            findings.append(
                f"{ref}: HASH MISMATCH want={want[:12]}… got={got[:12]}…")
    return findings


# ---------------------------------------------------------------- cli

def _read_json(path) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def cmd_seal(args) -> int:
    execution = _read_json(args.input)
    try:
        receipt = build_receipt(execution)
    except ValueError as e:
        print(f"seal: {e}", file=sys.stderr)
        return 2
    errors = validate_receipt(receipt)
    if errors:  # should never happen on a fresh build; fail loudly if so
        print("seal: freshly built receipt failed validation:", file=sys.stderr)
        for e in errors:
            print(f"  - {e}", file=sys.stderr)
        return 1
    out = Path(args.out)
    out.write_text(json.dumps(receipt, indent=2, sort_keys=True) + "\n",
                   encoding="utf-8")
    print(f"sealed {receipt['receipt_id']} "
          f"hash={receipt['seal']['receipt_hash'][:16]}… -> {out}")
    return 0


def cmd_validate(args) -> int:
    receipt = _read_json(args.receipt)
    errors = validate_receipt(receipt)
    if errors:
        print(f"INVALID {args.receipt}:", file=sys.stderr)
        for e in errors:
            print(f"  - {e}", file=sys.stderr)
        return 1
    print(f"VALID {args.receipt} "
          f"({receipt.get('exchange_id')})")
    return 0


def cmd_verify_chain(args) -> int:
    receipts = [_read_json(p) for p in sorted(Path(args.dir).glob("*.json"))]
    if not receipts:
        print(f"verify-chain: no receipts in {args.dir}", file=sys.stderr)
        return 2
    extra = []
    manifest_findings = []
    for inc in args.include or []:
        ip = Path(inc)
        recs = [_read_json(p) for p in sorted(ip.glob("*.json"))
                if p.is_file()]
        extra.append((ip.name, recs))
    for mf in args.parent_manifest or []:
        cid, recs, mfind = load_manifest_chain(mf)
        manifest_findings.extend(mfind)
        extra.append((cid, recs))
    result = verify_chain_full(receipts, chain_id=args.chain_id,
                               extra_chains=extra)
    findings = list(manifest_findings) + result["findings"]
    schema_bad = []
    for p in sorted(Path(args.dir).glob("*.json")):
        errs = validate_receipt(_read_json(p))
        if errs:
            schema_bad.append((str(p), errs))
    if findings or schema_bad:
        for f in findings:
            print(f"chain: {f}", file=sys.stderr)
        for t in result["transitions"]:
            print(f"transition: {t['child_chain']}:{t['child_receipt']} "
                  f"-> [{t['status']}] {t['parent_chain']}:"
                  f"{t['parent_receipt']} "
                  f"(seal_valid={t['parent_seal_valid']})")
        for p, errs in schema_bad:
            print(f"schema {p}:", file=sys.stderr)
            for e in errs:
                print(f"  - {e}", file=sys.stderr)
        return 1
    n_trans = len(result["transitions"])
    print(f"chain OK: {len(receipts)} receipts, all parents resolve, "
          f"all seals valid"
          + (f", {n_trans} cross-chain transition(s) verified"
             if n_trans else ""))
    return 0


def cmd_evidence_check(args) -> int:
    receipt = _read_json(args.receipt)
    findings = evidence_check(receipt, args.evidence_dir)
    if findings:
        print(f"evidence findings for {args.receipt}:")
        for f in findings:
            print(f"  - {f}")
        return 1
    print(f"evidence OK: all {len(receipt.get('evidence_refs', []))} refs "
          f"verified")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="seal.py",
                                 description="sealed execution receipts")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("seal", help="build+seal a receipt from an execution record")
    s.add_argument("--input", required=True)
    s.add_argument("--out", required=True)
    s.set_defaults(fn=cmd_seal)
    v = sub.add_parser("validate", help="validate schema + seal of a receipt")
    v.add_argument("--receipt", required=True)
    v.set_defaults(fn=cmd_validate)
    c = sub.add_parser("verify-chain",
                       help="verify lineage links + seals across a receipt dir")
    c.add_argument("--dir", required=True,
                   help="primary receipt chain directory")
    c.add_argument("--chain-id", default="primary",
                   help="identity label for the primary chain")
    c.add_argument("--include", action="append", default=[],
                   help="additional receipt directory treated as a "
                        "read-only cross-chain parent chain "
                        "(repeatable)")
    c.add_argument("--parent-manifest", action="append", default=[],
                   dest="parent_manifest",
                   help="canonical manifest JSON indexing cross-chain "
                        "parent receipts (repeatable)")
    c.set_defaults(fn=cmd_verify_chain)
    e = sub.add_parser("evidence-check",
                       help="recompute evidence file hashes against a receipt")
    e.add_argument("--receipt", required=True)
    e.add_argument("--evidence-dir", required=True)
    e.set_defaults(fn=cmd_evidence_check)
    args = ap.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
