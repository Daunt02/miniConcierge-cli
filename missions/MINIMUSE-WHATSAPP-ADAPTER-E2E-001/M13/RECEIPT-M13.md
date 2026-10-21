# RECEIPT — M13: TUBz build + registry integration, DEFINITION slice **[PROPOSED — NOT SEALED]**

**Mission:** MINIMUSE-WHATSAPP-ADAPTER-E2E-001
**Slice:** M13 · **Auth event:** 15 (tap "Authorize M13 — TUBz build and registry integration", 2026-10-19 ~02:08 CDT)
**Scope:** DEFINITION slice — no .tubz mechanism exists anywhere (M00 FACT); this slice DEFINES the
packaging format. Deterministic build, manifest validation vs M04 schema, digest, SBOM,
signature/provenance scheme definition, compatibility checks, package inspection, secret-leakage
fail-closed. D5 final package-id ratification PROPOSED (his ruling at seal). NO registry writes.
**Status:** SEALED 2026-10-19 — his ruling: tap "M13 meets the gate — seal it" (~02:32 CDT, side chat). Disposition: VERIFIED.

## Deliverable

`~/workspace/miniAdapters/whatsapp/` — new `tubz.py` (deterministic USTAR tar packaging;
build pipeline: collect → secret-scan → SBOM + stdlib-only assert → manifest generate + validate
vs M04 minisuite.adapter.manifest v1.0.0 → artifact_digest per M04 §1.3 null-fill → sign over the
32 raw digest bytes → deterministic tar; `verify_signature`/`verify_package`/`inspect_tubz`/
`registry_record_for()` pure), `test_m13.py` (41 tests); surgical `__init__.py` (exports,
`verify_signature` aliased `verify_tubz_signature`), `README.md` (M13 section + D5 case). Staging
dir read-only build input. No registry writes. No `.git`.

## Evidence

- **Changed-file list:** as above. Nothing outside `miniAdapters/whatsapp/` touched.
- **Test output (independently executed):** `python3 -m unittest whatsapp.test_m06 whatsapp.test_m07
  whatsapp.test_m07b whatsapp.test_m08 whatsapp.test_m09 whatsapp.test_m10 whatsapp.test_m11
  whatsapp.test_m12 whatsapp.test_m13` → **Ran 292 tests, OK, exit code 0** (251 prior unweakened
  + 41 new).
- **Independent spot-checks (mine):** determinism reproduced (two builds byte-identical);
  `artifact_digest` reproduced exactly (`cfff3008…e8e9`, matches the worker's value byte-for-byte);
  tampered tar and wrong key both fail verification; manifest records `hmac-sha256-tubz-v1`
  honestly, never ed25519.
- **Security scans (mine):** D7 CLEAN; no network imports; third-party imports none (AST-verified);
  secret scan of packaged files clean.
- **Review findings:** format choice sound; tooling excluded from package by documented rule;
  registry record is a pure-function declared offer (no writes). **Documented deviation:** M04 §1
  specifies ed25519; M13 defines TUBZ-SIG-HMAC-SHA256-v1 (stdlib has no ed25519) — adoption requires
  his explicit M04 amendment; M04 §5's raw-bytes rule preserved.
- **D5:** ratification case for `adapter.messaging.whatsapp` filed (module docstring + README);
  ratification itself is his seal ruling.
- **Carried forward:** M04 enum amendment (his approval needed); official-doc re-verification
  (signature + `group_id`) M16; BSUID field names (M05 U3); v26.0 pin stays assumption (M16).

## Disposition

**M13 VERIFIED (SEALED).** Auth event 15 consumed by execution. The seal ruling carries (a) the D5 final package-id ratification: `adapter.messaging.whatsapp` is now RATIFIED as the final package id (provisional status ended 2026-10-19); and (b) the M04 algorithm amendment: the signature algorithm enum gains `hmac-sha256-tubz-v1` (ed25519 remains; algorithm agility by explicit amendment, as M04 §5 requires — this is that amendment, granted by his seal ruling 2026-10-19). M07 stays IN_REVIEW (proposed/unsealed); M14–M17 remain PROPOSED / NOT AUTHORIZED — this seal ruling does not authorize M14; that needs its own explicitly-designated tap.
