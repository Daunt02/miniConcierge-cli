# VERIFY.md — outsider verification of the slice receipts

How to check the execution evidence in `receipts/` without privileged
access, without taking our word for it. No account, no key, no contact
with us is needed. All commands run on a plain checkout of this
repository.

## The receipts

| File | What it is | Seal (algorithm `sha256-canonical-json-v1`) | File SHA-256 |
|---|---|---|---|
| `receipts/minimuse-slicew1-intake-parse-001.json` | Slice wiring 1: intake → parse (2026-10-18). Pre-seal D0 receipt — see the caveat below. | — (no seal block) | `142fc2ba0d1ac9d6748251f8fb17c9b498cfd68609316a097c8850540c5ed166` |
| `receipts/minimuse-slicew2-governed-parse-001.json` | Slice wiring 2: governed parse + ledger audit (2026-10-18). | `a53513f5a52bb0d0f14b4f8b302d56dad0b04f36f0d65f94fc7a8826227d48e7` | `298ba3ac8350b4a7a59909735e03750a94284a892d63675457ef5e8db4fd374a` |
| `receipts/minimuse-fullslice-001.json` | Full vertical slice: one intake → verifiable receipt (2026-10-18). | `ba814f8e552cca5fb3919bf308d81844081742b02e62ac5bc29cd0acf3877779` | `b5b613e3fc1119224b70c98bcc22d05f7d222e8ab16a67eb3bea7361d31d0590` |
| `receipts/minimuse-audit-001.json` | First self-deliverable: read-only audit of miniConcierge-cli (2026-10-19). | `e37182215a3de73870af5e58341aacbed9779f00c68c016433e8b9f283284514` | `29629104ad74ecca093b5fdef76c73d6b972ef88eea5011522500e0b67e7cfdc` |

Lineage (each sealed receipt names its parent in
`lineage.parent_exchange_id`):

```
minimuse-slicew1-intake-parse-001  (root; parent: none)
  └─ minimuse-slicew2-governed-parse-001
       └─ minimuse-fullslice-001
            └─ minimuse-audit-001
```

## Step 1 — validate the three sealed receipts

```bash
python3 tools/receipt-seal/seal.py validate --receipt receipts/minimuse-slicew2-governed-parse-001.json
python3 tools/receipt-seal/seal.py validate --receipt receipts/minimuse-fullslice-001.json
python3 tools/receipt-seal/seal.py validate --receipt receipts/minimuse-audit-001.json
```

The validator recomputes the SHA-256 seal hash over the canonical JSON
and schema-checks the receipt. Expected output for each: `VALID
<path> (<receipt_id>)`, exit code 0. Any other result means the file
does not match its seal — do not trust it.

## Step 2 — verify the first receipt by file hash (caveat)

```bash
sha256sum receipts/minimuse-slicew1-intake-parse-001.json
```

Expected: `142fc2ba0d1ac9d6748251f8fb17c9b498cfd68609316a097c8850540c5ed166`.

`minimuse-slicew1-intake-parse-001.json` is a **pre-seal D0 receipt**:
it was written before the sealing format existed, so it has no seal
block and no `receipt_id`. `seal.py validate` reports it INVALID
(schema: `receipt_id` required; seal: unknown algorithm). **That is
its real format, not tampering.** It is the first slice-wiring receipt
(2026-10-18), 7/7 D0 checks PASS, status VERIFIED. It verifies by file
SHA-256 only — never by `seal.py`. Do not "fix" it by re-sealing; its
value is as the unaltered root of the chain.

## Step 3 — check the lineage fields

```bash
python3 -c "
import json, glob
for p in sorted(glob.glob('receipts/*.json')):
    d = json.load(open(p))
    print(d.get('exchange_id'), '-> parent:', (d.get('lineage') or {}).get('parent_exchange_id'))
"
```

Expected:

```
minimuse-audit-001 -> parent: minimuse-fullslice-001
minimuse-fullslice-001 -> parent: minimuse-slicew2-governed-parse-001
minimuse-slicew1-intake-parse-001 -> parent: None
minimuse-slicew2-governed-parse-001 -> parent: minimuse-slicew1-intake-parse-001
```

## A note on `verify-chain`

`seal.py verify-chain --dir receipts/` exits 1 on this directory.
That is the expected result, not a failure of the receipts: the chain
root (`slicew1`) predates sealing and cannot validate as a parent, so
the checker fail-closes on it. The chain is verified by Steps 1–3
above — three passing validates, one matching file hash, and the
lineage fields as printed. Do not present a `verify-chain` exit code
as the verdict on this chain.

## What verification does and does not prove

- **It proves:** each sealed receipt file is byte-identical to the
  file whose seal hash was recorded at seal time, and its schema is
  intact; the lineage fields form the chain above; the first receipt
  matches its recorded file hash.
- **It does not prove:** that the execution the receipts describe
  actually happened as described (verification checks the record, not
  the event); that the sealed code was the code that ran; that any
  external side effect occurred; or that the system is safe, complete,
  or commercially ready. The independent evidence review of the full
  slice (Oct 18, 2026) re-derived 12 checks from stored evidence and
  passed with stated limitations — including that independent execution
  reproduction was NOT performed and independent signature
  re-verification was NOT possible with the retained evidence. Those
  limitations stand.
- **Receipts are tamper-evident, not tamper-proof.** The seals are
  SHA-256 over canonical JSON under software keys, unanchored. A
  full-chain rewrite is undetectable without off-device anchoring.
