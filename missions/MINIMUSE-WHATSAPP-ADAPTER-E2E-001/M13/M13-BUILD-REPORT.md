# M13 — Build Report: TUBz build + registry integration, DEFINITION slice (auth event 15)

**Mission:** MINIMUSE-WHATSAPP-ADAPTER-E2E-001 · **Slice:** M13 · **Auth event:** 15 (2026-10-19 ~02:08 CDT)
**Scope:** DEFINITION slice — no .tubz mechanism exists anywhere (M00 FACT), so this slice DEFINES the
packaging format for the WhatsApp adapter. Deterministic build, manifest validation vs M04 schema,
digest, SBOM, signature/provenance scheme definition (M04 deferred signing to M13), compatibility
checks, package inspection, secret-leakage fail-closed. D5 final package-id ratification PROPOSED
(his ruling at seal). NO registry writes (contract only).
**Status:** BUILT + WORKER-TESTED 2026-10-19; INDEPENDENTLY VERIFIED by me 2026-10-19 (below).
**Disposition:** IN_REVIEW — proposed receipt filed, awaiting his review per M06–M12 precedent.
NOT sealed. M07 stays IN_REVIEW; M14–M17 remain PROPOSED / NOT AUTHORIZED.

## Changed files (all under miniAdapters/whatsapp/)

**New:** `tubz.py` (~1,270) — the .tubz definition + implementation: deterministic USTAR tar
(sorted entries, mtime=0, uid/gid=0, empty uname/gname, explicit `src/` dir entry; canonical JSON
for manifest/sbom); `build_tubz()` pipeline = collect → secret-scan → SBOM (+ stdlib-only assert) →
manifest (generated + validated against M04 minisuite.adapter.manifest v1.0.0) → artifact_digest
(M04 §1.3 null-fill, canonical JSON of {manifest, files, sbom} → sha256) → sign → deterministic tar;
`verify_signature`/`verify_package`/`inspect_tubz`/`registry_record_for()` (pure function, zero I/O,
no writes). `test_m13.py` (462) — 41 tests. **Modified (surgical):** `__init__.py` (tubz exports;
`verify_signature` aliased as `verify_tubz_signature` to avoid colliding with webhook_security's),
`README.md` (M13 section incl. D5 ratification case). Staging dir was read-only build input (test
asserts). No `.git`; no store artifacts in the tree; no mission-dir writes; no registry writes.

## Test execution — MINE

- Command: `cd ~/workspace/miniAdapters && python3 -m unittest whatsapp.test_m06 whatsapp.test_m07 whatsapp.test_m07b whatsapp.test_m08 whatsapp.test_m09 whatsapp.test_m10 whatsapp.test_m11 whatsapp.test_m12 whatsapp.test_m13`
- Result: **Ran 292 tests, OK, exit code 0** (~5.4s). 251 prior + 41 new counted independently;
  no prior-slice test weakened.
- M13 coverage confirmed present: determinism (two builds byte-identical; tar metadata pinned);
  manifest validation (valid + missing field + bad package_id + bad schema_version + authorization
  invariants + F-03 checks); digest stability + null-fill; SBOM completeness + non-stdlib import
  fails build; sign/verify round-trip + wrong-key/tampered-signature/tampered-digest fail; key
  required; compatibility pass/major-mismatch/fail-closed; inspection (garbage + missing-manifest
  fail-closed); secret-leakage fail-closed naming the file; registry record shape + purity; real
  staging-dir build + read-only check; D7.

## Independent spot-checks — MINE (not the worker's)

- **Determinism reproduced:** two builds of the real staging dir byte-identical (430,080 bytes).
- **Digest reproduced exactly:** my computed `artifact_digest` =
  `cfff300874273bfc063c8133c0c838262d52aaf5eb88b0aad92bd7d09fe5e8e9` — matches the worker's
  reported value byte-for-byte.
- **verify_package:** all checks PASS (manifest_schema, artifact_digest, sbom, signature) with the
  right key. Tampered tar (one flipped byte) → valid=False. Wrong key → "FAIL: HMAC mismatch".
- **Manifest honesty:** records `algorithm: "hmac-sha256-tubz-v1"` — never misrepresented as ed25519.
- 25 files packaged; package_id `adapter.messaging.whatsapp` (provisional, D5).

## Security / scope scans — MINE

- **D7:** CLEAN on all new/modified files. **Network imports:** CLEAN.
- **Third-party imports in tubz.py:** none (AST-verified against sys.stdlib_module_names).
- **Secret scan of packaged files:** none.
- **Scope:** no `.git`; nothing outside `miniAdapters/whatsapp/`; no registry writes performed.

## Review findings (mine)

- Format choice (deterministic USTAR tar via tarfile.TarInfo metadata pinning) is sound and honest:
  the packager + its tests are excluded from the package by documented rule (tooling ≠ package);
  `__pycache__/`, `store/`, `*.db` excluded.
- **Signature scheme — DOCUMENTED DEVIATION:** M04 §1 line 225 specifies
  `"algorithm": {"enum": ["ed25519"], "description": "Algorithm agility by explicit amendment only."}`.
  stdlib has no ed25519 and the slice may not invent key infrastructure — M13 defines
  TUBZ-SIG-HMAC-SHA256-v1 (base64(HMAC-SHA256(key, raw_artifact_digest_bytes)), constant-time
  verify, explicit key param, TEST-ONLY keys, key material never in the package). The deviation is
  named precisely in the module docstring; adopting it requires **his explicit M04 amendment**
  (carried forward). M04 §5's "sign over the 32 raw bytes, never JSON text" is preserved.
- **D5 ratification case** (module docstring + README; he disposes at seal):
  `adapter.messaging.whatsapp` — ADAPTER_ID since M06, used by every module; matches M04's
  `^adapter\.[a-z0-9-]+\.[a-z0-9-]+$`; no workspace collisions; fits M04 §7 three-segment
  convention; package_id vs adapter_id distinguished per M04 §14.
- **Registry:** `registry_record_for()` returns the M04 §2 shape (lifecycle PROPOSED) as a pure
  function — the submitter's declared offer; the registry recomputes digests at write per M04 §3.

## Carried forward

- **M04 enum amendment (ed25519 → hmac-sha256-tubz-v1) needs his explicit approval.**
- D5 ratification = his seal ruling. Official-doc re-verification (signature scheme + `group_id`)
  before real secrets, M16; BSUID field names (M05 U3); v26.0 pin stays a documented assumption
  (M16 re-verifies); M08/M09 limitations stand.

## Proposed receipt

Filed at `M13/RECEIPT-M13-PROPOSED.md` — marked PROPOSED, not sealed, pending his review.
