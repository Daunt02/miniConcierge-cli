# PUBLISH-MANIFEST.md — what was published, what was excluded, and why

Publish branch: `g4-publish`, based on `github/main`
`af1b84ec9130640fbbdd652b3fc9bd1bc6b7046c` (GitHub `main` at build time, 2026-12-08).
Base ancestry: `c0bf7cb` is an ancestor of `af1b84ec` (ahead_by 50, behind_by 0,
merge base `c0bf7cb`; verified via the GitHub compare API). No force-push.

Curation method: in the scratch working copy, every tracked file NOT on the
allow-list below was removed with `git rm` (2,294 files removed from the
`af1b84ec` tree). The new files were then authored or copied in. The commit
contains exactly the 218 files listed here. Default deny: anything not
listed is excluded.

## Allow-list (as published)

| Path | Source | Notes |
|---|---|---|
| `README.md` | NEW (rewrite) | Red-penned to POSITIONING-002; honest limits mandatory |
| `ARCHITECTURE.md` | NEW (curated) | From POSITIONING-002 §5 and §11, not copied from the old `architecture.md` |
| `ROADMAP.md` | NEW (curated) | From CHANGELOG.md + the ratified miniSuite release roadmap; names the Dec 31, 2026 fabric review |
| `SECURITY.md` | `af1b84ec` as-is | Governance documentation |
| `Key_Lifecycle.md` | `af1b84ec` as-is | Governance documentation |
| `CRYPTOGRAPHIC_PROTOCOL.md` | `af1b84ec` as-is | Governance documentation |
| `DEMO.md` | NEW | Replaces DemoScript.md; transcript from a verified clean-checkout run |
| `examples/quickstart.alpomega.json` | `af1b84ec` as-is | Offline demo inputs |
| `examples/quickstart_data.json` | `af1b84ec` as-is | Offline demo inputs |
| `receipts/minimuse-slicew1-intake-parse-001.json` | NEW (copy) | Pre-seal D0 receipt — see VERIFY.md |
| `receipts/minimuse-slicew2-governed-parse-001.json` | NEW (copy) | Seal `a53513f5…` |
| `receipts/minimuse-fullslice-001.json` | NEW (copy) | Seal `ba814f8e…` |
| `receipts/minimuse-audit-001.json` | NEW (copy) | Seal `e3718221…` |
| `VERIFY.md` | NEW | Outsider verification procedure |
| `tools/receipt-seal/seal.py` | NEW (copy) | Outsider validator, from `~/workspace/miniMuse/skills/receipt-seal/` |
| `tools/receipt-seal/receipt-v1.schema.json` | NEW (copy) | Schema required by the validator |
| `PUBLISH-MANIFEST.md` | NEW | This manifest |
| `.github/workflows/` (5 files) | `af1b84ec` as-is | ci, docs-lint, pack-verification, release, security-audit |
| `.gitignore` | `af1b84ec` as-is | |
| `src/mini_concierge/` | `af1b84ec` as-is | Secret-scanned before publish (see below) |
| `pyproject.toml`, `requirements.txt`, `miniconcierge.toml` | `af1b84ec` as-is | Secret-scanned; needed for the demo install |
| `telemetry/` (package only) | `af1b84ec` as-is | `__init__.py`, `daemon.py`, `export_csv.py` only; `events.log` and `aggregated_events.json` excluded |
| `miniHDC/` | `af1b84ec` as-is | Secret-scanned; hard-imported at CLI startup |

## Deny-list (explicit — default deny for everything else)

- Secrets: `.vault_key`, `*.pem`, `*.key`, `.vault_store/`, `miniconcierge.vault`,
  `signing.pub`, `*.sealed_key`, `tpm_dek.sealed`
- Local state: `SealedCapsule.json`, `SealedCapsule_LinguisticPocket.json`,
  `ledger.json`, `ledger_export.json`, `ledger_vector_store.db`, `.miniconcierge/`,
  `.system_generated/`, `telemetry/events.log`, `telemetry/aggregated_events.json`
- Capsules/packs: `*.tubz`, `TUBs/`, `tubz/`
- Duplicates/dumps: `miniConcierge copy/`, `converted_txt/`, all `*.docx`, all
  `*.pdf`, all `*.zip`
- Test/scratch bulk and sprawl: `tests/`, `test_*`, `backups/`, `reports/`,
  `results/`, `generated/`, `whitepapers/`, `whitepaper_drafts/`, `docs/` (stale
  seed + sprawl; the site is the Vercel page), `.gold/`, `node_implementation/`,
  `cabdriver/`, `frontend/`, `antigravity/`, `bundles/`, `design/`, `economic/`,
  `hdc/`, `miniHDC_vault/`, `miniSLM/`, `miniTest_kernel/`, `minitest/`,
  `onboarding/`, `prompt_packs/`, `prompt_vault/`, `scrapeallowed/`, `scripts/`,
  `templates/`, `validation/`, `assets/`, `config/`, `schema/`, `minibuild/`,
  `extracted_pack/`, `test_extracted_pack/`, `test_hvm/`, `dummy_pack/`,
  `mini_concierge_app/`, `mini_concierge_cli.py` (root shim — superseded by the
  src-layout install), `DemoScript.md` (superseded by `DEMO.md`), `CLI_*.md`,
  `MINICONCIERGE_*.md`, `NEXT_10_ACTION_ITEMS.md`, `TODO.md`, `Vision.md`,
  `Backlog.md`, `CODE_MAP.md`, `CODE_OF_CONDUCT.md`, `CONTRIBUTING.md`,
  `DEPLOYMENT.md`, `FIXUP_PROMPT.md`, `IMPLEMENTATION_PLAN_UM-2.36.md`,
  `REPRODUCE.md`, `CHANGELOG.cabdriver.md`, `CHANGELOG.md` (superseded by
  `ROADMAP.md`; `RELEASE_NOTES_v2.36.md` likewise excluded), `SECURITY_CHECKLIST.md`,
  `STRIDE.md`, `ThreatModel.md`, `SYSTEM_CONTRACT.md`, `Dockerfile`, `package.json`,
  `uv.lock`, `aliases.yaml`, `deny.toml`, `policy.toml`, `task.md`, `plan.json`,
  `my_plan.json`, `my_sealed.json`, `test_*.json`, `debug_capsule.json`,
  `golden_hashes.txt`, `extracted_names.txt`, `hdc_output.txt`,
  `telemetry_schema.json`, `ui_state_sync.json`, `miniconcierge_edu_plan.json`,
  `minitest_dossier.json`, `ALPOmega_Build_DigestCapsule.json`,
  `alpomega_dag_plan.json`, `alpomega_profile.json`, `alpomega_build_pack`,
  `debug_resign_test.py`, `read_hdc_pdf.py`, `_sanity.py`, `_sanity2.py`, `_scan.py`,
  `_sizes.py`, `*.txt` scratch outputs, `.coverage`, `.bandit`,
  `miniconcierge_rundag_demo.zip`, `drive-download-*.zip`, `founder_playbook.txt`,
  `prompt_bundle_pack_v1.md`, `sentinel_generation_plan.md`,
  `v2.35_dag_implementation_task.md`, `P0-3_CI_CD_HARDENING_DELIVERABLE.md`,
  `P04_*.md`, `P05_DELIVERABLES.md`,
  `KairosBus-KairosEngine-Prompt-Bundle-Pack-v1.0.md`,
  `Kairos_Synthesis_Whitepaper_*.md/.txt`, `SENTINEL_*.md`, `MiniConcierge_*.pdf/.docx`.
  Also excluded by default deny: the old lowercase `architecture.md` ("Architecture
  Freeze" — superseded by `ARCHITECTURE.md`) and every other file not listed above.

## Secret scan (run on the publish branch before publish)

Scanned: `src/mini_concierge/`, `telemetry/`, `miniHDC/`, `pyproject.toml`,
`requirements.txt`, `miniconcierge.toml` at `af1b84ec`.

- No private-key material in any scanned path (no `BEGIN ... PRIVATE KEY` matches).
- No live tokens or credentials (no `ghp_`/`gho_`/`sk-`/`AKIA`/`xox` patterns; no
  `api_key`/`password`/`secret`/`token` assignments with values).
- PEM references found are detection/redaction logic (`startswith("-----BEGIN")`
  checks, sanitizer regexes), not key material.
- Vault/ledger filename references are runtime path defaults and option defaults,
  not file contents.
- No `.env`, `.pem`, `.key`, `*secret*`, or `*credential*` files inside the scanned dirs.
- No base64 blobs of 100+ characters.
- Two findings, both dummies/placeholders, not live secrets:
  1. `src/mini_concierge/mini_concierge/commands/vault.py:26` — `vault_build()`
     generates mock credentials (`"api_key": "mc-secret-token-12345-xyz"`,
     `encryption_key` = SHA-256 of the literal `"mc-vault-key"`). Deterministic
     mock values, not live secrets. The mock vault builder is not for production
     use; the `.vault_store/` it writes is deny-listed and not published.
  2. `src/mini_concierge/cli/core/fractal_manager.py:76` — the literal placeholder
     `c4_approval_token=<redacted>` inside a code block. Not a credential.
  3. `src/mini_concierge/cli/commands/ledger.py:271` — a 64-hex sample hash constant;
     `src/mini_concierge/sentinel/vault_replay.py:72` — a 64-zero sentinel hash.
     Neither is secret material.
- Governance docs (`SECURITY.md`, `Key_Lifecycle.md`, `CRYPTOGRAPHIC_PROTOCOL.md`)
  scanned separately: no private-key material, no tokens, no "formally verified" claims.

Verdict: PASS — no live secret material in the publish set. The two noted items are
published as-is with this record, because they are the code's own behavior, visible
in the published source — not leaked credentials.

## Negative check

`.vault_key`, `private.pem`, `ledger.json`, `SealedCapsule.json` must NOT appear in
the commit tree. Verified by `git ls-files` on the publish branch before pushing:
no matches (see the build receipt). Re-run against the pushed commit after the push.

## Known gaps in the published tree

- No `LICENSE` file exists in the source tree, although `pyproject.toml` declares MIT.
  Recorded, not fixed silently.
- The CLI's own `--help` text overclaims relative to the positioning brief (see
  `DEMO.md`). That is the code's own wording; it is published as-is and noted, not
  rewritten.

## SHA-256 of every published file (218 files)

```
7107f71bfddb6237235a1a8e0b45bcb05123ae6bf14d4718cb6282e36de5086f  .github/workflows/ci.yml
4f69c702c2aee9a0ccaabde816dc04397dd93d762a03e0d4961d4f8203a5cfcf  .github/workflows/docs-lint.yml
8f3c849e28cbd5bcd2be00e8f7cd94feff3015b3fc6ee019901e5546899deeba  .github/workflows/pack-verification.yml
50e1eaf6dcfefa4af597eb30b0406eeaf6a7d0d79e76e3355e4525c2a455452c  .github/workflows/release.yml
79d4dc665312d5865a7f78b0e0f77b7e1049d770f35345a62787297067fa681a  .github/workflows/security-audit.yml
d8418a703d2d26f91937f637fa20c0056877e3155cfe7f224079b89625618055  .gitignore
7491a946a07c5e970a5c66d0a55298a9ad8159fe34a57fcefd0e67c8a6273bcf  ARCHITECTURE.md
e22b7ae31a7ecb72782124d9654ef08d58ca37082059df63937cafac095eaa85  CRYPTOGRAPHIC_PROTOCOL.md
a4e0b218d00839b1cab08a1948a90eb5bfefcbc8b8d5057feda70a31429dd2e8  DEMO.md
add02f2c7ca0ba7fd04d1f2af67f21dbd69a31edef69e6c693cf7e5ce2b3d873  Key_Lifecycle.md
efb7c66658505882202b7395bc770e9b2f644dab3dd84daa13b3bf78a8e5ee0f  README.md
9ccf251d3f372a042a2bf731bd9510509437f7ce09c2252b7bb952717adfc386  ROADMAP.md
6061aa03ce6eee146d93cac8cfea2389f71e8f8362fb3eb137c5dd81643152fe  SECURITY.md
6376cb268ca4240e95a5c8a396c824391805427ec709079d5b098244a3502d35  VERIFY.md
2dc39cff5d5d291fa25fa9fd87f255d9a88d4b9630fc6570ddc150637c4f6776  examples/quickstart.alpomega.json
548a230096dc53f60a59071147495ca986427c07131263406c58d39f08be3d14  examples/quickstart_data.json
d7ffaab3006a8d18c6b7db113972462b064ec35591712ad4dc0fc195e18be12c  miniHDC/__init__.py
245ad28dce92bc3de177bd8625a3c00f57cb7ce1629d938937e49f2e5d9faf30  miniHDC/engine.py
da0d629a58cc0e706f550c87b374f34943ba2f9b098649be7d108283cd7fb6b9  miniHDC/interop.py
71c51ab6a8b35d390c4e59cb2abbec754ef2351317ce2a48b81d4d744743f942  miniHDC/registry.py
4964f6c96f1ad6fb37f7f95a18ae81a17a9b70ee22b364efda811cb3e3623882  miniHDC/replay.py
bfd656e024124d666da24c575fec01f3e9dc2b893ee9027d74fa00a01253deee  miniHDC/tubz.py
024138e0dd0d9445da1cae7c6fa69846f608169eeaba32f9660f3069705557cc  miniconcierge.toml
400b93b572079236ade06b0fc8b5989d45d86b086802562ce54c151622ef550c  pyproject.toml
29629104ad74ecca093b5fdef76c73d6b972ef88eea5011522500e0b67e7cfdc  receipts/minimuse-audit-001.json
b5b613e3fc1119224b70c98bcc22d05f7d222e8ab16a67eb3bea7361d31d0590  receipts/minimuse-fullslice-001.json
142fc2ba0d1ac9d6748251f8fb17c9b498cfd68609316a097c8850540c5ed166  receipts/minimuse-slicew1-intake-parse-001.json
298ba3ac8350b4a7a59909735e03750a94284a892d63675457ef5e8db4fd374a  receipts/minimuse-slicew2-governed-parse-001.json
1160d1e66ffaa9b353bc900debe90192d2c7721e1102f28380f1969a9dea2f5f  requirements.txt
0f56a6f27f238b78f591d0de27683d2868daab6276aa7bd52cdfad6670d91461  src/mini_concierge/__init__.py
3b015f7c6fcb6a91117bbb0133007d2325a2af1a04ca39aba9ec0cbbb2aa89c1  src/mini_concierge/adapter_base.py
e82fda2a8d0b9bef57f8044fb0875f10c24607ed1fd9087c2342f5f7d32be94f  src/mini_concierge/adapter_registry.py
0494c0d4b0e544d9cecb448108a92d7a4e8030724bf53419eb29cf37febb050f  src/mini_concierge/adapters/sql_adapter.py
f760ebb7aa3dd46ff6e47a4ed72e0e81a1caa77654760835abf5e26f610aebc4  src/mini_concierge/cli/__init__.py
f760ebb7aa3dd46ff6e47a4ed72e0e81a1caa77654760835abf5e26f610aebc4  src/mini_concierge/cli/commands/__init__.py
05107358d0dd208d276f902619b7df7101cbb9854460d955ef2e52598addcd20  src/mini_concierge/cli/commands/audit.py
8837699bb4bc801ee10123ddb3cebd0569803e39ec10190eb01c922ce33c0088  src/mini_concierge/cli/commands/cab.py
c1ba61bdd4cbd01b551fd2633b7acb73c39c727a52c8dcb927daee07c4135301  src/mini_concierge/cli/commands/civ.py
ce98ecfe358f337b11bd1e118276957f3b2f745076ffe3741acec8eb26a6b593  src/mini_concierge/cli/commands/dag.py
e5614733a5c59021385697c75f7ed6af5f993bdebb8a75c79da11e0f644e85f1  src/mini_concierge/cli/commands/docs_cmd.py
854de05aec05acbbdca903c86be2a17f42f3c1fc8a04085224bee0597c1ffd23  src/mini_concierge/cli/commands/dossier.py
27d8ac59235163983ecbb68f2d0258d945cc7480c9cf12598ada14a4c80c1eb5  src/mini_concierge/cli/commands/execution.py
18e0dd357e986e985bb2f40c8f12148ce0994ec4093f2ba843ffd443a1b0f44d  src/mini_concierge/cli/commands/forge.py
781636f38b251f82bad00fc277c6b90a5cb21a6c55f407936fe03c5d0005a2b8  src/mini_concierge/cli/commands/hdc.py
296f3c0e7ca640d530195fa97416c9f458bc87ae6dafda1794dd325abe52c507  src/mini_concierge/cli/commands/intake_v2.py
e55250a37a0830b7fd5697e1c68e584d9ca3c725bfc57d9935add48916844bc4  src/mini_concierge/cli/commands/keygen.py
f236eeb945d8018adf7e67fe3f6c9dcd5d19bae353a221c8c4d8480d86ebee38  src/mini_concierge/cli/commands/ledger.py
e23816d9481b13e4911ffcdfa0ea1002c168f82f7fb66bb55a14056c7e6d174e  src/mini_concierge/cli/commands/matrix.py
c21a599042b6b6bf3f537b3c89b89d580b7023d0711b4b0599111370621a2b85  src/mini_concierge/cli/commands/minibuild.py
13a02e46e35e2fc688eae147f930e24437d2fb7eb3908c9c11e00389078493f1  src/mini_concierge/cli/commands/minigit.py
c18ff72cf747d67854e728d9644253eb6b06bff9efb2abced8f3c62d7ebc89a4  src/mini_concierge/cli/commands/minitest.py
57537062bbca7cd37ce60c649ed5724cba034b7a036e9344f245f24dfaa68b9c  src/mini_concierge/cli/commands/mission.py
e04ac0ed1775279b59038c77ec733f05443a9f627454382ab21b7eaa3378d492  src/mini_concierge/cli/commands/pack.py
469762996e8149c9a0c7e2c20b2e302b822544cd63c97382e68dd05436f6f6e8  src/mini_concierge/cli/commands/portal.py
2e03ea006689b0ad6fc2e05dd20af815926ba547cf319a44ad1ae190ad1d8916  src/mini_concierge/cli/commands/revenue.py
81c31b87740984001f437b0ac0994e1d0c43965da533c705569f984f87dd0b16  src/mini_concierge/cli/commands/run.py
437f6c0c2b6aefec9e3879d8098c70f2c23a78a73cbca03f775af9ae81eb0280  src/mini_concierge/cli/commands/sentinel.py
716f55ec19a8dcd5f227966d6ce9b38e65a5a2d486e7e99a6f0a3010e9e007dc  src/mini_concierge/cli/commands/slm.py
d4b950577733fa1c022f1ef6915b363a4978408ae68fd42b730e0b5e92d6ed00  src/mini_concierge/cli/commands/system_cmd.py
1a1c99ca2259b9a2b868f8e789709f4cb942c95abd4ad1b7d0999073b7a32a31  src/mini_concierge/cli/commands/tokens.py
b18586835af0433fc19d001f2246415e97d3df833f960ea57a4cd10722ffbd4e  src/mini_concierge/cli/commands/tubz_cmd.py
6a11797dde252bf3a929807ec1765a1a556c05bc76041fac82a76303edaf4d9f  src/mini_concierge/cli/commands/vault.py
6d32c8ba0ec5e1c140553d97a2ca4bffb965c20cc7d656ff1acd2a9ae35b3adf  src/mini_concierge/cli/commands/worker.py
f760ebb7aa3dd46ff6e47a4ed72e0e81a1caa77654760835abf5e26f610aebc4  src/mini_concierge/cli/core/__init__.py
b9c605079b2b3cc0d53da68c187f4e36fba5d29c1c7af26aa3fdedcdd61c7b8e  src/mini_concierge/cli/core/acceptance_dsl.py
6a8acc635577bfd3d289c18c2e2037e7764fd350f4c641c268bbbe217e24dbe1  src/mini_concierge/cli/core/adapter_manifest.py
0d0c6dc6112d7506c6460c94fd25b546947a89455acb411c1c9c06c0477c79c8  src/mini_concierge/cli/core/alpomega.py
3ead677d1c59d492f46bc027c84fabaff7706040d6682ba9d3d32ee835f97d3c  src/mini_concierge/cli/core/build_engine.py
5472999054cf5ef564d02ceef0a1260eaa42d27869399d2ab6f0b8a428142042  src/mini_concierge/cli/core/bus_driver.py
b20550d85b751bfd13a279722726da7b1a3790e1904c2a23db5deb391dc4e5a9  src/mini_concierge/cli/core/cab_driver.py
debf8af9421ebdb987ecf527ff31e6262da4e31772f2ce3c9926487fd0ac5131  src/mini_concierge/cli/core/citation.py
7c6a46d8cf87f0980632fc95be60b4631c69d7926ea40874a15b18a6c9055783  src/mini_concierge/cli/core/civ_engine.py
62fb81d45f06bf96ea79eb138cfe7a878c8cf07fa730746ccf6d194ffca68418  src/mini_concierge/cli/core/config_loader.py
a5baf3dbd74d4dda35e0b457de8d23d930d3a7dd30a1d0f37048c90b6e6ba95f  src/mini_concierge/cli/core/crypto.py
e5d093d41719d2c336d14ac6e11f3e40c057ada941884dc888d5bd13d4e27a46  src/mini_concierge/cli/core/dag_compiler.py
be2997c5d8e93717efe7774c9f046443d2c6ecec21f8cd6037f17038732631f0  src/mini_concierge/cli/core/dag_ir.py
9ecc1ae7b18161268c8b73c467bcdb5c66ab74d49f4706bcf10a85d842e24bbc  src/mini_concierge/cli/core/dag_replay.py
0611f05bf62c116f770826b45865e590a0787502309b6e84e004bc37ed9182d3  src/mini_concierge/cli/core/dag_sealer.py
18c14817b06d05795e439c10bcebf688d4fafc10f785317a89dfec45f7d4406f  src/mini_concierge/cli/core/dashboard_engine.py
e3c029e12a625cf715d3435c8b0f72baab73f377d2fc5214745abc56e8d7b480  src/mini_concierge/cli/core/digestcapsule.py
f2da2ad87ca1b5db93f6c4ca4002f0c402fc653b94126df169aede6ab5cf5698  src/mini_concierge/cli/core/dossier.py
324355df910a086b72ee21848b6fb5fb7f1e6462213e3c7c70e9e5f178434dd5  src/mini_concierge/cli/core/drift_point.py
24ed9fe0d40745a516abc9a56a47521539b5f946283a5dcd6e054b97cd203969  src/mini_concierge/cli/core/environment_fingerprint.py
d9e72cf71fa12c15ef3fa86df2cfcba3c0edc248c238d4b8201213abe0b8b524  src/mini_concierge/cli/core/error.py
b3679ede8be1d1dfe210cbb3cf992e2386d85cbfc007014973bce067640a1807  src/mini_concierge/cli/core/event_log.py
0b5307b9132b5b3c185b882aadf4f1acedad71ea1ebef7fe78f2162f72aaa42f  src/mini_concierge/cli/core/event_log_migration.py
894e9d9bcd2741182d2ca584c5c6e405a0c6092ae5758a31a77a8f37dd5ad8ea  src/mini_concierge/cli/core/event_log_v2.py
1fce97442ff148699acc0881ed99b3e87bd0b498c6ff5096bb526e9f3606c81d  src/mini_concierge/cli/core/evidence_index.py
9f6f59d84db73cafd83cde24f2a489011225cb66625c9168eb120d0fd7fe310b  src/mini_concierge/cli/core/exceptions.py
2840ab4f2ecfbf660ca03fd617ab5b6ed2b32834eb15fe4717f3349c10cf81fc  src/mini_concierge/cli/core/execution_surfaces.py
dc07708a36f207314dd6b6f2abba80868f65a65b8e26715e9b1ecbe5aa26398e  src/mini_concierge/cli/core/fractal_manager.py
b4535b6cc6b2361f5490efbf42705e7298c7456471ac94d675f6c4da038a3ec6  src/mini_concierge/cli/core/gate_engine.py
88e9cc9f6072584901a5b67c67055fe84aea0df52cf35b18aaf99ec43bc7253f  src/mini_concierge/cli/core/gemma3_profile.py
c87c1a24988a7c05a585c2ecf75e1f249236431ae42d0c7e8f6ab5c931c75930  src/mini_concierge/cli/core/governance_telemetry.py
f5f36a3ffd296f302294edb874b2dcb41c26b238677a4614d8875b5762012a1b  src/mini_concierge/cli/core/governance_verify.py
612e54f00030337b2d0c4c705bdcfe65bd6fcfc33d82d5fee7c05a3bee74f2cf  src/mini_concierge/cli/core/hdc.py
4b16ed6fa2319c22310fff8d0e8317ca02e81fe885860f4e8de45c470405131c  src/mini_concierge/cli/core/hvm.py
577872a5be592c334329bbb71d5da13a5486d12c2a86e53d2590c21389d16e32  src/mini_concierge/cli/core/hvm_engine.py
cefe002a29ae0bb08cb3288a531980218b8c2be82e199f86094d42b83bdc7ad3  src/mini_concierge/cli/core/immune_mesh.py
9c10ebb50f434e0dd677936080014435de5c8fd4c9e0f3877d32b25b22a6ed59  src/mini_concierge/cli/core/key_lifecycle.py
c0f843cb1b3aee29c0562d561186fede18ef99296cc99fd113d7d35b27dd40cb  src/mini_concierge/cli/core/key_model.py
6b4d3e9c033e7deff13659ff87e315cb4062b1fe64acc264d43b481ba8039bf5  src/mini_concierge/cli/core/l1_cache.py
1710ff2eaacd6fd18a14051e910921198757775e836b015c19123acce908f436  src/mini_concierge/cli/core/ledger_integrity.py
4e70978f3f7b6f91b91165b82586112621dafa7ef29efd2eeab7f88497981c9a  src/mini_concierge/cli/core/lifecycle.py
ef1e30056f24667733a640429905a80aabac8a94cdf7f58544bdced678606537  src/mini_concierge/cli/core/matrix_engine.py
4c189b8fbae6f673cd5c857a7672462b360fc7b8469be0d21e136cbc40784783  src/mini_concierge/cli/core/memory_guard.py
000ffc38ce44c8ddee3405832980ba172237358380d19ef4e761176b3e44be1f  src/mini_concierge/cli/core/message.py
492b483fb429715c2bc59da81c79f400e05ecf1fa18b3f3711a57d10ddffc720  src/mini_concierge/cli/core/mini_slm_translator.py
b0cd8a1947f6156ee9277f046a8b3aaed50dd52646ae3c762feb6ea35dc1490e  src/mini_concierge/cli/core/minigit.py
239c3a20b1c7621e36068672cb026bd1af7a5087157f08a702a9f63a2e02c0aa  src/mini_concierge/cli/core/minigit_ledger.py
3d3a9b794d6b88ba5a2d960afcdcd9ac47a711aab22a2f781911e883a8b2be5f  src/mini_concierge/cli/core/minitest_engine.py
1200619d98eeb7639f12c577950d2aa489e31f7eae87ed4483953bcac3fba0f9  src/mini_concierge/cli/core/mission.py
41d101545194bdf82075883f84e4c12e39b1490e78a9381dfb51c158c57c6580  src/mini_concierge/cli/core/mission_store.py
5488f654a2c1ee1cfbd3d87890bd718732d2908ef064bf87cbdb062da54d05ef  src/mini_concierge/cli/core/model_config.py
6d33aa8613b1622ca94a9f3ba6eda4257d6b90ed88696ebfb3ffb3a4a9f250c7  src/mini_concierge/cli/core/model_config_validator.py
ad21d833f8743899c4beef8b1ab2e2cd2896762f415df93a3af269e026a5df3d  src/mini_concierge/cli/core/orchestrator.py
d6fcebecfa5caf03a4504bbfa37762d6a9a9e2e1b9e20652288afc8a0ad15319  src/mini_concierge/cli/core/overflow_decay.py
673e58dedc85931d7fb779ab288492434be43fe871fecc63c03847a83940f398  src/mini_concierge/cli/core/policy_compiler.py
f78c5f8a8c6e5c388b6022122fd88b1b8769a02feca2198142e4c451492c39df  src/mini_concierge/cli/core/prng.py
0814b588391b1f2b58dde1dd361cdde34945406cff2bd42fcf3546ee7c07720c  src/mini_concierge/cli/core/prompt_template_registry.py
4e32eabf031fca76e137119fa4d9904984e0e7ced18e03eeccb1e2f8f2ecec08  src/mini_concierge/cli/core/retry_policy.py
9d23c607fcba64d8fc1c8fd4192edfcc7ab30a63865c6bfcfb459fd107a3d3e7  src/mini_concierge/cli/core/revenue.py
cfc1241f91969dba7cf558d77bfaa3c6efad841e9ec3cbca5d863252843c9f14  src/mini_concierge/cli/core/rewind_engine.py
1e9783347eef9a16c9ae83ead840dab210ed2fd24132daaf9ad822b55cd4a3c1  src/mini_concierge/cli/core/run_index.py
35923d33bdc72c0522ad7c3f3d8b7613c6fe1c8f343535887f9be5450e8398a7  src/mini_concierge/cli/core/sanitizer.py
1a3818d176d0bb67e05a058a900ab32804e7f377f2b181ee4348273aeebd2768  src/mini_concierge/cli/core/schemas/adapter_manifest.schema.json
08ae74c58cccd949c7a2309ff8d356933610b4448bf6063f36c90087396f2d5a  src/mini_concierge/cli/core/schemas/drift_point.schema.json
e5dcdb844f068db61225c25a5220f9248efb802b4aba0ae1cb63233746dd5fa7  src/mini_concierge/cli/core/schemas/effective_policy.schema.json
c1c6e3cf982bc0b30e9557c3acc0401e8aa3c4236f7ddace981b60dc9cc02433  src/mini_concierge/cli/core/schemas/environment_fingerprint.schema.json
8818e3fea537b7cb01a5c58fc1a1647f020647b64cc50cd184891bb4ef2dc78e  src/mini_concierge/cli/core/schemas/event_log.schema.json
35cbb2a499901d8d6b456dd741d85f83e20947d4b974d1972e69f53561ff9272  src/mini_concierge/cli/core/schemas/message.schema.json
428279b84d4ccd42bd75440c17eec72a625d5934baa841b857cb1c48136917d4  src/mini_concierge/cli/core/schemas/model_config.schema.json
b4295553db7bf3a59d97726932ad6be62df34ac59424463f8a22b509470b421e  src/mini_concierge/cli/core/sentinel_advanced.py
1084b199dff86be75342f1e033ec58c1d63a24ef320acbfb406f65ab85cb5f6f  src/mini_concierge/cli/core/sentinel_core.py
7d2c33cd5e9bbce0c41b2847bf000e6c9814c58883682bde7f43e4d784b853e5  src/mini_concierge/cli/core/slm_adapter.py
3d717321fe988c0243ef2044e78ac3ca817307c43aeac9dd9328b619fbde5685  src/mini_concierge/cli/core/tachometer.py
1cac31612122d4a4da95f7faf0e4a8700438322e21e850e9b7b1b7cf1c2e4e72  src/mini_concierge/cli/core/token_ledger.py
cc251091bc63d3f430d6d191bcafc80106817d273ac52e4dd7807f9e60312397  src/mini_concierge/cli/core/tpm_wrapper.py
8c22b935afe881d3b05db0b14c72bc6e943715e5711519d56a6356684df036df  src/mini_concierge/cli/core/tub_config.py
74d29b4c22ba463d309d691d5b50d4774ffe0629af20d6f0de3d07f2df4816a3  src/mini_concierge/cli/core/tubz_encoder.py
db757246c38cad8b7024f2c7cc031bef1212e411aebea3e5bab80c35ceacabfa  src/mini_concierge/cli/core/vault_encryption.py
aedce8cc15d5b1b3c2dec465b3b558d606c6f226388e760a6ccdb40ddefc2a46  src/mini_concierge/cli/core/vector_store.py
297b9c083b640322e4c98a093477f380bcf7ef606f7e067937c5bdb95b98506c  src/mini_concierge/cli/core/vocabulary_freeze.py
1a4fea11a8c8d8fb9ab3f37fddf12eed9084ee3fd1059ab3cdcde2ee976a9fc9  src/mini_concierge/cli/core/web_adapter.py
d68c8a441926a4213e5268a20697a4f5901dd2c6898641f7a864a986c8be9ff0  src/mini_concierge/cli/core/worker_engine.py
771ea93cadca13a3ae5484f7ba612d5d05385a8d002520ea6899f1bdd2db2c62  src/mini_concierge/cli/exceptions.py
b82764b23a5e2f01b506de6008d53381daa95ea680bd25493f20e0f1d3d07bac  src/mini_concierge/cli/logging_cfg.py
157275cbb4500a00e7992bd3f73c067fb70f07724e7cf5d890fc305dd89b1d0f  src/mini_concierge/cli/main.py
37271bebd286b4ecdcc8888f0b16e30c72e91823e94287ee368043680afec848  src/mini_concierge/cli/plugins/__init__.py
d68c0e153fccbc09b976ed2e31900785ecde22b39be9cb16b9057ec762feea23  src/mini_concierge/cli_main.py
2b1f79843ddd36c2124b3788cb9651ded7e75ca88e37c56cd30481cb31f158ba  src/mini_concierge/core/history_simulator.py
99ac691534854c731f597ab6c78a61afaa7749d93b6efc809378e3f4483fec35  src/mini_concierge/forge/__init__.py
6029319b00b7c3316fe2ccab032d6f57ee839dcc233b47cc3c95b558d1aa5663  src/mini_concierge/forge/adapter_contract.py
5a54e6c62c59aa46f57e95bd7a4d9439ecdae38b1064e8e36df0ded66882d1a6  src/mini_concierge/forge/capability.py
e61c2570e48168418ad72dcb59a4bea1071421b7c6a24097e456cdee1d31156e  src/mini_concierge/forge/codegen.py
215d903c32f88095dda37261febb4334aca8c1d39f9c47b6efc5cc857480469a  src/mini_concierge/forge/deliverable.py
b52f6f724c59a498a4d2af733215a89c7c40edc01550a5d69fc99509df573f94  src/mini_concierge/forge/hash_utils.py
3336fb6403e3169833220ea2e77c1247d119dba6d3ec8ea5dc1b778ebb504dd7  src/mini_concierge/forge/materializers.py
b7bc8c41bb3150f5328440d039f562ecddfb49022600bb4f75f41f9b5d70b473  src/mini_concierge/forge/planner.py
098a5b1e8855baee736bf0a1c2973239b4ca36f5229fde2924ae1084bb476272  src/mini_concierge/forge/raster.py
354987af51213901a8c067447a0445e9bd39f3c6579eaf90150d2347d4213486  src/mini_concierge/forge/registry.py
b2543ac452c0dca744d747509c4c3f26956db3c4b72f6141c32d16c20def037e  src/mini_concierge/forge/schemas/forge.schema.json
2608712d279d5218e93b063df8d1b34773dbfdbc24df7589fb3e6a68d2859e1e  src/mini_concierge/forge/types.py
39364886ccc6e0b7ca0bd018f29b33be2efd6353b5da812099af9ec7454cb475  src/mini_concierge/intakev2/__init__.py
3a28ff1b1a0d4bd25f1c35d237f86d55fe6f58534596da99dd336d08dce0e1b9  src/mini_concierge/intakev2/intake_v2.schema.json
0543d0fd33dcf35f2183c33670607b71e3ffbf2eb7a8fa213d6703d5149cc6a6  src/mini_concierge/intakev2/pipeline.py
8571191d46537edc0803783ec1f2568f14f1c328d0f125fec36cd61c5c1302c0  src/mini_concierge/intakev2/schema.py
ec5f02d29d5e5753189fa6d6a58000fd59701fa2b632439a865342c0802a45a8  src/mini_concierge/mini_concierge/__init__.py
61a61625ef4736ee73f1b99edbf71cc45cfb9dc95a785a338a0b3ca69a016503  src/mini_concierge/mini_concierge/adapter_registry.py
67335120354c44ca3d3024b690996e8f0553e8f841d954488a9d6bbd3a9591d7  src/mini_concierge/mini_concierge/adapters/scrape.py
8aa637da3107f578101b879af5bca5ffe2bb058d92cc6f68a0ec58450df4a723  src/mini_concierge/mini_concierge/commands/__init__.py
a2025373036144d1c5b682365c1fda7a7a6f9e70a8cadeb0274cc160167798b2  src/mini_concierge/mini_concierge/commands/alpomega.py
3f9e62159b697bb85355e5d37206dcf1ce60d335c31d716959707001d576f25a  src/mini_concierge/mini_concierge/commands/audit.py
fd370fe9f5f57b1f65f44cedfb021be87657a9cd8552fc9c9bd517d48df053f9  src/mini_concierge/mini_concierge/commands/civ.py
ff7ef80c08309a2e697ac4b392def47e50322fa1d1ce4fc55cad79019fdd3aa9  src/mini_concierge/mini_concierge/commands/docs.py
298829188e9c2a26633d82d2f9fa20ba3753ee327d543b43750a872ba2f5f427  src/mini_concierge/mini_concierge/commands/execution.py
979b6dab7979808e9d27a14397bb994b06eb48b7adf8c6187f4559af41cbf700  src/mini_concierge/mini_concierge/commands/ledger.py
7f25dfec5a8b384c109823bee69fe433e9c5e58c5b4185f69e236c310c4caad2  src/mini_concierge/mini_concierge/commands/minibuild.py
3ea53acad93f4bd7262c061233b137fcc7d3dd1ca67b07e1bdb7151865b4c5fd  src/mini_concierge/mini_concierge/commands/pack.py
b3374f276c69025bcc8e609805e01f53944481da38aea98c1360b0e027aac1c7  src/mini_concierge/mini_concierge/commands/reports.py
d268988d1e2d5d15ac52dd7a96eee270a1af9286cb750c503a8157e0cc358653  src/mini_concierge/mini_concierge/commands/scrape.py
eed1fc361c3012ba3e4ff39a2d84165da4b7a41072951709df037d0f231633a4  src/mini_concierge/mini_concierge/commands/system.py
c4efa99aafc01a7d4769b9a77d04bc40fa7109f11350b95869e890d4b3c54a48  src/mini_concierge/mini_concierge/commands/ui.py
79b2b89decb519febb54f551496c0b519e70de68e80430a58f0b3b7dc1ec1412  src/mini_concierge/mini_concierge/commands/vault.py
8785b49a3998a9869a603896c25095e1d11930127d58ede89b787f387b1d3956  src/mini_concierge/mini_concierge/commands/worker.py
43a78d9bfa9d68382ae4219b311fda71791c7a59bb95e8d074c215377a146d51  src/mini_concierge/mini_concierge/config.py
b0090b9895487fec8849ef2f9be58f40a245ec260ff837b2a5f49b78871d2e5e  src/mini_concierge/mini_concierge/core/alpomega_engine.py
6c87e2938c53351ccf7df7c8e700668a7b7c98aa78441ddd3122946961bba4c3  src/mini_concierge/mini_concierge/core/intake.py
0e83a1e99e63fe36f6d146f1310ff8a5a7413f3ed01b9c1e2f0033c9adbcffdc  src/mini_concierge/mini_concierge/core/orchestrator.py
4ac89712b29b8e196652c63f6e3cc2777416c0e81432d8942959fa51a41e1f89  src/mini_concierge/mini_concierge/core/sandbox.py
48f05a507867b73c554370332531d9e1ffba436655274b2c912519a5fcae5bd3  src/mini_concierge/mini_concierge/core/sealer.py
ac703066ed2e59b792d9b03c96338e48381be04e67eddd377ba52ddaffbce0da  src/mini_concierge/mini_concierge/core/sentinel.py
8bf0f9c79c9bf2c2d802175ff8768a2f03c7d35bf641520c4845e6e56ad8c7fb  src/mini_concierge/mini_concierge/core/state_guard.py
6e57a2ba457c57291e035c4973fcd4ebdb7a86e80a708977ef0a9d60817c1fc1  src/mini_concierge/mini_concierge/core/vault_sdk.py
24ec49ec9a90b7598d6a84133ca7d004ea04315547bf1950ac149ca698ffb1bc  src/mini_concierge/mini_concierge/models/governance.py
a486405c9d81a16821b838cf83862ed3008e8475e4eaaec042bb15a13a33627f  src/mini_concierge/mini_concierge/services/crypto.py
099824354d7688a0eaec274ec53c83ccd48019fbef392a13cbafac54344aa1da  src/mini_concierge/mini_concierge/services/ledger.py
065e07d9c2d1889a52d14dfb9c4b47fbe662625719592d223b5948fddd9291d9  src/mini_concierge/mini_concierge/services/performance_guard.py
67dfdd0bc1008b2e4c3bb3df89b493728c463a2ee1c2fd7006425ab1a2df7e96  src/mini_concierge/mini_concierge/services/sse_server.py
14a3176f56c4ead49a9eab1d79336810a499ee484a45eb88950f305af48fd073  src/mini_concierge/mini_concierge/utils.py
c8b31609d366df1ca1218b2a1c646a9fd40263b46903a15a21e065014ecf2809  src/mini_concierge/muse_adapter.py
18c906cd87474a4a790b74caf4ad9d91307a4b1076330bcdb14a4aa2317f6c47  src/mini_concierge/muse_bridge_receiver.py
1e634b4fdf7c05571ed9ce2c0590382619db0f80d4112c9197a0b4f5d4aa34b8  src/mini_concierge/muse_lazy_bridge.py
d7ee76fb7dd30b8695298da18a65b41d8750d7a7a436c9762430a4b8668f6507  src/mini_concierge/muse_receipt_consumer.py
6cab7ae34188757f46c55ef1edc247fbf85706cd3aa8586065cbfef41ee7a76e  src/mini_concierge/sentinel/__init__.py
58c79ada8e066d2be8ce0f3069ce50a5f75848ee46c57f1edb9befce99c911d4  src/mini_concierge/sentinel/chat_stream.py
db062358b243778ee0a965a7513fe1cdec7082fea4b0be5d5355942148651413  src/mini_concierge/sentinel/engine.py
ee740b85eeb4b12ac95b9db3882ea9ebc5f664647847c8567bacb145848ce419  src/mini_concierge/sentinel/epistemic_causal.py
c43562b9ae8412e52919c72763c2b63d3d8973ecd9cc89330eb18fd3e5b75c75  src/mini_concierge/sentinel/micro_temporal.py
c9196e62e95aa0f875e9d664b6ef84ce9faf14319f97e8d46a8d8f7eb8f5134c  src/mini_concierge/sentinel/validation.py
0ac3d92ee2cbedaeac8214a468655b8ee865ea6a0c4d5b4db90438ecae6ea065  src/mini_concierge/sentinel/vault_replay.py
7d43d6a80f9c0bedc43cf1187f41d70aa7cf73c8d344ac89b09ad875786153d4  src/mini_concierge/session_tracking.py
f5700369d1770b43af7c1145fc913098079b29ffc59c7971a042161a6e6beab7  src/mini_concierge/utils.py
cca885c85f68f9c11513785bd3ae0733b605355957585fa04638a2119b691686  telemetry/__init__.py
6647a73a8048101abc1919ecc46d8ced5e8e0d72d50958ef49e984732efb91b8  telemetry/daemon.py
39080b27f4de644cb7d26c04e7db02736558769a83f40f0cc7b7c92158b80e87  telemetry/export_csv.py
1b579bbf27397654cff4bc0e7ce73a6c8eacee3bc8adc2d419b147bc6e4ab1c8  tools/receipt-seal/receipt-v1.schema.json
8b284e405692b1c5ce42c5d5164813853f36d64745eab472639e9d178145a469  tools/receipt-seal/seal.py
```

Note: this manifest lists its own hash in the build receipt
(`G4-BUILD-RECEIPT-4-2026-12-08.md`), since a file cannot contain its own hash.


## Post-G4 addendum — 2026-12-12 (MINIHDC-HARDEN-001 slices 010/011)

Two governed commits after the G4 publish added 31 files to the tree (219 → 250). Both were delivery-accepted and committed under their own authorizations; this addendum moves them from deny-by-default to explicitly published. `tests/kairos/` and `tools/kairos-calibration/` are published as the Kairos reflex implementation's test suite and the threshold-calibration harness respectively; the harness remains measurement scaffolding (production code must not import it).

| Commit | Files | Authorizing records |
|---|---|---|
| `8e3f2a6` (011 implementation) | 7 under `src/mini_concierge/kairos/`, 5 under `tests/kairos/` | 011 delivery acceptance `048abbde…`; commit receipt `326806a8…` |
| `865dc77` (010 harness) | 19 under `tools/kairos-calibration/` | 010 delivery acceptance `29c21873…`; commit receipt `9d29d950…` |

SHA-256 of the 31 files (regenerated at application: the 012 CI repair has landed, so the 12 kairos/test files carry post-repair hashes; the 19 harness files are unchanged from `865dc77`):

```
716a09447cd49663b035babb7611fd720a33f9b68826df40665ad2d8a729934a  src/mini_concierge/kairos/__init__.py
761e0d09d8ef3049d1e757766d5cc8a54b564e0261e2c581a61f753bf8190a0b  src/mini_concierge/kairos/evidence.py
afcf75412005695f278c4cd2695609006694b82142ed0de2e9753d3db8c3df3b  src/mini_concierge/kairos/invoker.py
adfae780322079be4643bc3496813dde080c6373d4c2fa0252b77eb87836b713  src/mini_concierge/kairos/kappa.py
0b55065bb36c6ca509da8139c44cbd622f4625761774b971c8d477bb058eca93  src/mini_concierge/kairos/loop.py
88bcbad2f4e7be5d6e859bcd9dafede4da3a83d3b3c95d9bbad5564b0363adc4  src/mini_concierge/kairos/reflex.py
75f33784d5a8af917e1ce29c5165bb58c21415a69beb7925194b419423b02362  src/mini_concierge/kairos/telemetry.py
cee853c654d83d61eee72591275a975aedca2e1ef3cb422effb06ef03023889c  tests/kairos/conftest.py
6c2f8524588459da33876c05d78b9637ce4f05092cdf554764846946bceb1f6e  tests/kairos/test_evidence_replay.py
de5b7a6f9f67ae40d0778fd2a2b40cae20986036a539c84a8cd91c2c154f4a39  tests/kairos/test_falsifiers.py
ac1008b12cfafb0e538c06ec4705294d88c68412e5ebbdbc15883cbe6849ad13  tests/kairos/test_regression_corpus.py
1033d47cc600baac16f4f095b0110359eefe9a0c92c27c9144eed1c3ca8c2e17  tests/kairos/test_trigger_table.py
dbe061bdc098cc25e708af1445fa42471d67ad048890f67d0f8c8df6d4f7b035  tools/kairos-calibration/CALIBRATION.md
b8d3ad0dc312bb8dc12f67050195e5d2d20b15961475d6f69772fe5a8d9582af  tools/kairos-calibration/README.md
8c1a9eed8134f25deb175be47c400f7c20384bdb28d82b33996eb6cd1b63225f  tools/kairos-calibration/corpus.py
046b40d5cf9808b01811621134edf68868b1a294f2432b234ab7725310f2bdc6  tools/kairos-calibration/corpus/frames_heldout.jsonl
bcf255c5235ee37f007d5b4574c8eed52fd2e6afa83052e71a9f60596478fba3  tools/kairos-calibration/corpus/frames_train.jsonl
b00f4b95a33e37c7808a18e060a35dda5909bd10a7df4f2693e4b8f2e0e3eb2f  tools/kairos-calibration/corpus/labeling_protocol.md
78fe3815003e8fb730c47935bd8cf9e50a986047452afff04031f1cafd6dcd04  tools/kairos-calibration/corpus/scenarios.json
44cc4925eaac1d19bee4ab354626d63139eb7d1a15917f8b4dae6fbef728ff8d  tools/kairos-calibration/kappa.py
71780cd9b1e51a8f2da7bd92293d576b134f2fd4b725474337adf50cecb82b51  tools/kairos-calibration/results/bar_assessment.json
53378d8c823336a4fcab334ae2decd796efd6be94dc07c92e5ee45bd5b2bba0b  tools/kairos-calibration/results/frames_kappa_heldout.jsonl
ca2f5e4ad77f03a71ea392189ee8230cb5c7cc8aa00cddc26d577a1a7675c97f  tools/kairos-calibration/results/kappa_scale.json
a944c9b0ba91a0758c9310c32494badda8b6f063292ff23a0fa0a919998c43f7  tools/kairos-calibration/results/sweep_compound.csv
ee31bc0bcab0ecbdc700db86b9365e3f18cd15955503bf1aa6dcf05b9ead3796  tools/kairos-calibration/results/sweep_kappa_only.csv
66796eb0cf93e8312d6abe759492fe54873039a2f01dbe8445aed33c6512545d  tools/kairos-calibration/results/timing.json
07de36d13b6687c59fdbb7a4bbd5b40e204d603707256c51fac07125b9789e2b  tools/kairos-calibration/run_calibration.py
c2a33124f48d2e9115b13566b54832993d9f5cc47fb8acab92f69f30dd747a01  tools/kairos-calibration/scenarios.py
c16828fb660cffb03a7077fa7abdbd5896c91d7ab874cfc4abf90942a9ba1fa6  tools/kairos-calibration/sweep.py
38d36bfa8c4b3aadb051511c32c4bf92a6e2f7ef29b1bae6cf6b625cca065d9b  tools/kairos-calibration/test_harness.py
5716b8bd9a6ce11f9489be27769a5affd93484d08f34e5b1f03d37b5efbd7413  tools/kairos-calibration/tokens.py
```
