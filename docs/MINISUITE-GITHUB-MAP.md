# miniSuite GitHub System Map

**Root migration:** `MINISUITE-HISTORICAL-CORPUS-REALIGNMENT-001`

## Architecture law

miniSuite is a graph of independently owned artifacts, not one monolith:

```
CONTRACTS → KERNELS → SUBSYSTEMS → PRODUCTS
                         ↓
                  DISTRIBUTION
                         ↓
                    .tubz artifacts
```

Historical repositories are **provenance sources** until their capabilities are classified and assigned a canonical owner.

### Non-negotiable boundaries

- Historical Git history is immutable evidence.
- Every capability has one canonical owner.
- `miniMuse` proposes/interprets; it does not silently execute.
- `miniMission` defines work and mission DAGs.
- `miniQueue` owns active work state and dispatch ordering.
- `miniCube` is the execution authority.
- `miniHDC` owns evidence/receipts.
- `miniGit` owns source/version lineage and historical reconstruction.
- Eligibility is not authorization.
- One authorization = one bounded execution slice.
- Products consume platform capabilities; platform kernels never depend on products.
- Secrets never ship inside Git history, .tubz payloads, or receipts.

---

# 1. GitHub organization map

## PLATFORM / KERNELS

| Repository | Canonical arena | Primary responsibility |
|---|---|---|
| `miniConcierge` | runtime kernel | canonical intent/runtime contract and local orchestration shell |
| `miniCube` | execution kernel | bounded execution authority |
| `miniHDC` | evidence kernel | content-addressed evidence, receipts, state/history |
| `miniSLM` | intelligence kernel | local fast inference/advisory |
| `miniGit` | provenance kernel | Git/source lineage, historical reconstruction |
| `miniGovern` | authority kernel | policy, eligibility, authorization boundaries |

## CORE SUBSYSTEMS

| Repository | Owns |
|---|---|
| `miniMission` | mission objects, DAGs, slices, objectives, acceptance criteria |
| `miniQueue` | active queue, dispatch, blocked/deferred/retry state |
| `miniMuse` | intake, clarification, proposal, judgment, routing |
| `miniForge` | generation/build/construction |
| `miniEval` | tests, benchmarks, verification |
| `miniTransfer` | bounded movement of artifacts/data |
| `miniScrape` | search/fetch/extract adapters |
| `miniOrganize` | classification, indexing, corpus normalization |
| `miniTelemetry` | OTEL traces, metrics, health |
| `miniSecrets` | secret references/providers; never secret material |

## CONTRACT / SDK

```
miniSuite.Contracts
miniSuite.Protocol
miniSuite.Schema
miniSuite.SDK
```

These contain stable interfaces, identifiers, wire formats and lifecycle contracts—not implementation.

## DISTRIBUTION

| Repository | Responsibility |
|---|---|
| `miniConcierge-installer` | bootstrap, install, update, rollback, uninstall, health |
| `miniConcierge-tubz` | .tubz specification, manifest, signing, compatibility |
| `miniConcierge-registry` | artifact/package metadata and discovery |
| `miniConcierge-launcher` | thin cross-platform bootstrap/launcher |
| `miniConcierge-images` | optional OCI/container distributions |
| `miniConcierge-docs` | public technical documentation |

## PRODUCTS

Products stay isolated:

```
WeUP
HBound
miniAgora
FLRT
miniCockpit
future products
```

One product = one product arena. Product internals do not become platform APIs.

---

# 2. Current repository disposition

Known Daunt02 repositories are treated as historical sources until mapped:

- `Daunt02/miniConcierge-cli` — **MIGRATION SOURCE → miniConcierge + distribution/subsystem slices**
- `Daunt02/miniConcierge-` — **EXPERIMENT / historical UI source**
- `Daunt02/MiniConcierge_v2` — **HISTORICAL**
- `Daunt02/miniConciergeV_2_35` — **HISTORICAL**
- `Daunt02/miniConciergev_2_35_MVP` — **HISTORICAL**
- `Daunt02/miniAgora` — **PRODUCT**
- `Daunt02/HBound_2` — **PRODUCT**
- `Daunt02/WeUP_App` — **PRODUCT SOURCE**
- `Daunt02/miniCockpit` — **PRODUCT/UI SOURCE**
- `Daunt02/miniQA` — **VERIFICATION SOURCE**

Do not blindly merge these repositories. Feed their histories into the historical metaDAG.

---

# 3. miniConcierge proper

The existing `miniConcierge-cli` already demonstrates several capabilities:

```
pack / .tubz sealing
execution sandbox
cryptographic ledger
CIV verification
worker management
minibuild
diagnostics
```

These should be **decomposed**, not preserved as one giant core.

Target:

```
miniConcierge/
├── kernel/
│   ├── intent
│   ├── context
│   ├── lifecycle
│   └── runtime-contracts
├── adapters/
│   ├── mission
│   ├── queue
│   ├── muse
│   ├── cube
│   ├── hdc
│   ├── slm
│   └── git
├── cli/
├── api/
├── local-runtime/
└── compatibility/
```

The CLI is a surface over the runtime—not the architecture itself.

---

# 4. Installer architecture

`miniConcierge-installer` is a separate trust boundary:

```
detect platform
   ↓
resolve package graph
   ↓
fetch .tubz
   ↓
verify digest
   ↓
verify publisher signature
   ↓
verify compatibility
   ↓
install
   ↓
run health checks
   ↓
record installation receipt
```

It must not contain miniMission semantics, miniMuse reasoning, or product code.

---

# 5. .tubz = portable software atom

A .tubz is the shipping unit, not merely a compressed archive.

```
package.tubz
├── manifest/
│   ├── package_id
│   ├── version
│   ├── digest
│   ├── package_type
│   ├── runtime
│   ├── platform
│   ├── dependencies
│   ├── capabilities
│   ├── permissions
│   ├── compatibility
│   └── provenance
├── payload/
├── schemas/
├── migrations/
├── tests/
├── receipts/
└── signature/
```

Example:

```
miniMission@1.4.0
sha256:<digest>
```

The artifact should be independently inspectable, verifiable, versioned and composable.

---

# 6. Packaging / shipping model

```
source
  ↓
Git
  ↓
reproducible build
  ↓
miniEval
  ↓
.tubz
  ↓
digest + publisher signature
  ↓
registry
  ↓
installer
  ↓
local miniConcierge
  ↓
runtime receipts
```

Distribution modes:

### Developer
- source checkout
- SDK/package manager
- local .tubz build

### Operator
- `miniConcierge install`
- `miniConcierge update`
- `miniConcierge doctor`

### Portable
- `miniConcierge.tubz`
- `miniMission.tubz`
- `miniQueue.tubz`
- product-specific .tubz

### Enterprise
- private registry
- signed packages
- offline transfer
- policy-controlled installer
- controlled upgrade channels

**Do not ship miniSuite as one giant package.** Ship a dependency-addressable graph of packages and let the installer resolve the graph.

---

# 7. Atomization hierarchy

```
ATOM
 ↓
CAPABILITY
 ↓
SUBSYSTEM
 ↓
PRODUCT
 ↓
SYSTEM
```

Example:

```
ATOM:
  receipt schema

CAPABILITY:
  mission DAG

SUBSYSTEM:
  miniMission

PRODUCT:
  WeUP

SYSTEM:
  miniSuite
```

This enables independent versioning, selective installation, reuse, verification, rollback and licensing.

---

# 8. Dependency direction

Canonical direction:

```
PRODUCT
  ↓
SUBSYSTEM
  ↓
KERNEL
  ↓
CONTRACT
```

Forbidden:

```
kernel → product
miniMission → WeUP
miniQueue → HBound
miniCube → FLRT
product → another product's private internals
```

Cross-boundary access goes through stable contracts/adapters.

---

# 9. Traceability spine

Every shipped artifact should be reconstructable through:

```
company/IP
  ↓
architecture decision
  ↓
mission
  ↓
commit
  ↓
build
  ↓
artifact digest
  ↓
publisher signature
  ↓
registry publication
  ↓
installation
  ↓
runtime
  ↓
receipt
```

The result is a traceable software supply chain rather than an opaque binary distribution.

---

# 10. Security model

Separate the controls:

- **Hash:** integrity/content identity.
- **Signature:** publisher authenticity.
- **Encryption:** confidentiality.
- **Authorization:** permission to execute.
- **Receipt:** evidence that an operation occurred.
- **Revocation:** prevents future acceptance of compromised artifacts.

Do not put private signing keys into .tubz files or repositories.

Optional encrypted payloads can be supported for proprietary packages; public metadata should remain inspectable enough for dependency resolution and compatibility checking.

---

# 11. Self-generative model

miniSuite can generate software without making generation equivalent to authority:

```
miniMuse
  ↓
proposal
  ↓
miniMission
  ↓
miniForge
  ↓
candidate code/package
  ↓
miniEval
  ↓
verified candidate
  ↓
governance / human authorization
  ↓
miniCube
  ↓
receipt
```

Generated artifacts remain untrusted until verified and authorized.

The same machinery can generate missions, adapters, tests, schemas, documentation, package manifests and product extensions.

---

# 12. Tradeable artifact model

A package can carry:

```
artifact_id
publisher
version
digest
license
capabilities
dependencies
compatibility
provenance
signature
revocation_status
commercial_metadata
```

Marketplace lifecycle:

```
DISCOVER
→ EVALUATE
→ LICENSE
→ ACQUIRE
→ VERIFY
→ INSTALL
→ USE
→ UPDATE
→ REVOKE
```

Keep settlement/marketplace logic outside the core runtime. miniSuite exposes verifiable artifacts; a marketplace can commercialize them.

---

# 13. Company-scale structure

```
                    miniSuite
                       │
       ┌───────────────┼────────────────┐
       ▼               ▼                ▼
    PLATFORM         PRODUCTS       MARKETPLACE
       │               │                │
       ▼               ▼                ▼
 miniConcierge        WeUP           Registry
 miniCube             HBound         Discovery
 miniMission          FLRT           Licensing
 miniQueue            miniAgora      Exchange
 miniHDC              ...
 miniSLM
 miniGit
 miniGovern
```

The company therefore does not have to sell one application. It can sell a platform, independently installable capabilities, verified .tubz packages, products, enterprise registries, policy packs and specialized extensions.

---

# 14. Historical migration metaDAG

```
HISTORICAL GIT
      ↓
developer actions
      ↓
capability extraction
      ↓
semantic IR
      ↓
ownership adjudication
      ↓
target arena
      ↓
migration slice
      ↓
build
      ↓
verify
      ↓
package
      ↓
deprecate old owner
      ↓
ratify
```

Every capability receives:

```
historical_source
capability_id
current_owner
target_owner
dependencies
consumers
migration_slice
verification
receipt
status
```

Statuses:

```
DISCOVERED
CLASSIFIED
CONFLICT_REVIEW
TARGETED
MIGRATING
VERIFIED
DEPRECATED
ARCHIVED
CANONICAL
```

---

# 15. Root migration bundle

```
MINISUITE-HISTORICAL-CORPUS-REALIGNMENT-001
│
├── CORPUS-001  reconstruct all Git history
├── ACTION-001  reconstruct developer actions
├── DAG-001     construct historical metaDAG
├── CAP-001     extract atomic capabilities
├── OWN-001     resolve canonical ownership
├── KERNEL-001  separate kernel capabilities
├── SUB-001     separate subsystem capabilities
├── PROD-001    isolate product capabilities
├── SDK-001     establish stable contracts
├── CON-001     establish dependency constraints
├── TUBZ-001    establish artifact format
├── BUILD-001   establish reproducible builds
├── SIGN-001    establish signing
├── INST-001    establish installer
├── REG-001     establish registry model
├── MIG-001     execute bounded migrations
├── VERIFY-001  verify behavioral equivalence
├── SEC-001     verify security boundaries
├── TRACE-001   verify provenance chain
├── DEPRECATE-001
└── RATIFY-001  ratify canonical architecture
```

## Definition of Done

- Every historical capability is classified.
- Every canonical capability has one owner.
- Product/platform boundaries are clean.
- Installer/runtime boundaries are clean.
- .tubz is specified and independently verifiable.
- Dependencies are explicit.
- Provenance survives migration.
- Builds are reproducible.
- Signatures are independently verifiable.
- Execution authority remains bounded.
- Old implementations are deprecated only after consumer migration.
- Source → build → artifact → install → execution → receipt can be reconstructed.

---

## Strategic thesis

miniSuite should become a **cryptographically traceable, composable software substrate** in which capabilities are independently addressable, verifiable, packageable, installable, upgradeable and reusable.

The unit of software becomes smaller than an application but richer than a library:

```
                    miniSuite substrate
                           │
                      miniConcierge
                           │
              ┌────────────┼────────────┐
              ▼            ▼            ▼
          Mission        Queue       Governance
              │            │            │
              └────────────┼────────────┘
                           ▼
                         miniCube
                           │
                    executable atom
                           │
                ┌──────────┼──────────┐
                ▼          ▼          ▼
              .tubz      receipt    provenance
                │
                ▼
             registry
                │
       ┌────────┼────────┐
       ▼        ▼        ▼
     WeUP     HBound   miniAgora
```

This is the intended foundation for a future miniSuite company: platform + products + artifact economy, with provenance and authority boundaries built into the substrate rather than bolted on later.
