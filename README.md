# miniConcierge CLI

> **miniConcierge is a governed mission execution and verification system: bounded work under explicit authority, with inspectable evidence of what ran, under whose authority, and with what result.**

## Status — read this first

**This is not a production-ready product, and this README does not claim it is one.**

- **NOT READY for a credible commercial release.** Readiness assessment (Nov 11, 2026): 5 of 7 areas RED.
- **No end-to-end product capability is VERIFIED.** The evidence matrix covering this system classifies 51 assertions as 8 VERIFIED, 27 PARTIAL, 3 SPECIFIED, 1 PROPOSED, 3 UNVERIFIED, 9 DISPUTED. The 8 VERIFIED rows are 5 external market facts and 2 honest gaps (no commercial deployment; no third-party audit) — zero are complete product claims.
- **No commercial deployment. No customers. No pricing. No third-party audit.**
- **Receipts are evidence about recorded execution, not proof of truth.** The record is tamper-*evident*, not tamper-proof; software-keyed and unanchored (no timestamp authority decided); a full-chain rewrite is undetectable without off-device anchoring. A receipt attests to what the substrate observed and enforced — not to external side effects, which the system refuses rather than verifies.
- **The governed execution path inside the accepted MVP scope does not exist yet as a live path.** The live execution substrate (MiniCube) is excluded from the accepted MVP scope, with a narrow carve-out for the governance/ledger/workload modules under `miniCube/cubed/` (that boundary stands PROVISIONAL — see `ARCHITECTURE.md`). The kernel lattice is verified as software models, not wired into the live path. miniGovern is a synthetic prototype that mints no authority anywhere.

The canonical positioning brief is `MINICONCIERGE-POSITIONING-002` (accepted as canonical Dec 7, 2026). This README is red-penned to it. Anything in older repository documents that contradicts it — in particular any claim of formal verification, cryptographic proof, or production readiness — is superseded and wrong. The previous README's tagline ("Cryptographically sealed, temporally reversible, formally verified autonomous agent orchestration") is retracted.

## What this repository is

The public evidence surface for miniConcierge: a curated, allow-listed subset of the `Daunt02/miniConcierge-cli` tree, published so an outsider can inspect the code, run the verified demo, and check the execution receipts without taking our word for it.

Contents:

| Path | What it is |
|---|---|
| `README.md` | This file. |
| `ARCHITECTURE.md` | The architecture as it actually stands, curated from the canonical positioning brief. |
| `ROADMAP.md` | Where the work stands and what comes next, including the Dec 31, 2026 fabric v1 review. |
| `DEMO.md` | The runnable demo, verified end-to-end from a clean checkout, with a transcript. |
| `receipts/` | The four verified slice receipts, with lineage. |
| `VERIFY.md` | How an outsider verifies those receipts, and what verification does and does not prove. |
| `tools/receipt-seal/` | The receipt validator used by `VERIFY.md`. |
| `SECURITY.md`, `Key_Lifecycle.md`, `CRYPTOGRAPHIC_PROTOCOL.md` | Governance documentation, as found in the tree. |
| `src/mini_concierge/`, `telemetry/`, `miniHDC/` | The Python CLI source, as found in the tree (secret-scanned before publish; see `PUBLISH-MANIFEST.md`). |
| `examples/quickstart.alpomega.json`, `examples/quickstart_data.json` | Offline demo inputs. |
| `pyproject.toml`, `requirements.txt`, `miniconcierge.toml` | Install and configuration, as found in the tree. |
| `.github/workflows/` | CI workflows, as found in the tree. |
| `PUBLISH-MANIFEST.md` | Exactly what was published, what was excluded, and why. |

What is deliberately **not** here: secret material (vault keys, private keys, ledgers, sealed capsules), local state and logs, test/scratch bulk, document dumps, and the old unpublishable README/architecture/docs. See `PUBLISH-MANIFEST.md` for the full deny-list. The 30-person prospect list is internal and is not in this repository in any form.

## Install

Requires Python `>=3.9, <4.0`.

```bash
git clone https://github.com/Daunt02/miniConcierge-cli.git
cd miniConcierge-cli
python -m venv .venv
source .venv/bin/activate
pip install -e .
miniConcierge --help
```

The installed entry point is the `miniConcierge` console script (`mini_concierge.cli_main:app`). Older paths in repository history — `python -m cli.main`, `python -m my_impl.main` — are stale and do not work from this tree. `DEMO.md` records the exact install and run transcript verified from a clean checkout.

## What the CLI contains

The CLI is a Typer application with many namespaces (`pack`, `run`, `ledger`, `civ`, `keygen`, `dag`, `vault`, `audit`, `docs`, `system`, `execution`, `worker`, `minibuild`, `matrix`, `hdc`, `slm`, `minitest`, `sentinel`, `portal`, `dossier`, `cab`, `tubz`, `forge`, `intake-v2`, `mission`, `revenue`, `tokens`). Their presence in the tree means the code exists; it does not mean each command is verified, working, or in scope. Only the commands in `DEMO.md` have been run and verified from a clean checkout. Everything else is inspectable source, not a verified capability.

Two corrections to old repository text, recorded here so they are not repeated:

- The old README's "formally verified" claim is false. Formal (TLA+) verification is deferred; the kernel sections are verified as software models with software-HMAC receipts, not as a production kernel.
- The old architecture note ("Architecture Freeze") described a Chat-UI / PlannerAgent / ExecutorAgent / VerifierAgent product that is not what this tree is. It is superseded by `ARCHITECTURE.md` and is not published.

## Evidence

The four receipts in `receipts/` are the verified execution evidence for the governed slice: intake → parse → governed execution → sealed receipt → ledger audit. Their lineage is `slicew1 → slicew2 → fullslice → audit-001`. See `VERIFY.md` for the verification procedure — including the honest caveat that the first receipt is a pre-seal D0 receipt that verifies by file SHA-256 only, not via the validator.

## Known gaps

- No `LICENSE` file exists in this tree, although `pyproject.toml` declares MIT. That is a gap in the published tree, recorded here rather than fixed silently.
- The `vault build` command generates deterministic mock credentials (see `PUBLISH-MANIFEST.md`). They are placeholders, not live secrets — and the mock vault builder is not for production use.
- The demo in `DEMO.md` is the only end-to-end run verified from a clean checkout. Nothing else in this repository should be taken as verified by this publication.

## Links

- Architecture: `ARCHITECTURE.md`
- Roadmap: `ROADMAP.md`
- Demo: `DEMO.md`
- Verification: `VERIFY.md`
- Publish manifest: `PUBLISH-MANIFEST.md`
