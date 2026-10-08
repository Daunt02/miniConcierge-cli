
# MINISUITE-META-DAG-ATOMIZATION-001

## Mission

Reconstruct miniSuite as an atomized, provenance-preserving software substrate. Decompose historical code into primitives, value objects, entities, operations, capabilities, contracts, kernels, subsystems, optional substrates, distribution components, and products. Preserve historical Git provenance while moving semantic ownership.

## Critical architectural correction

miniMuse is OPTIONAL.

miniSuite core MUST operate without miniMuse. miniMuse is an individualized substrate that consumes core contracts and may provide personalized intake, clarification, reasoning, memory, mission suggestions, and adaptive UX.

Core dependency direction:

    Contracts
       |
       +-- miniGit       provenance
       +-- miniHDC       evidence
       +-- miniCube      execution
       +-- miniGovern    authority
       +-- miniMission   work semantics
       +-- miniQueue     active work
       +-- miniForge     construction
       +-- miniEval      verification
       +-- miniTransfer  movement
       +-- miniScrape    acquisition
       +-- miniTelemetry observability

Optional:

    miniMuse
    miniSLM

miniMuse MUST NOT appear in the mandatory boot dependency graph.

A no-miniMuse installation must still install packages, inspect artifacts, create missions, queue work, execute authorized slices, verify artifacts, record evidence, update packages, and uninstall packages.

---

# 1. Atomization law

Semantic ownership, not historical file location, determines the destination.

    Primitive
       -> Value Object
       -> Entity
       -> Event
       -> Operation
       -> Capability
       -> Contract
       -> Kernel
       -> Subsystem
       -> Distribution
       -> Product

A single historical file may contain many capabilities. Never use a file as an ownership boundary merely because it is convenient.

---

# 2. Canonical arenas

## Contract plane

Repositories:

    miniSuite.Contracts
    miniSuite.Protocol
    miniSuite.Schema
    miniSuite.SDK

Own stable IDs, schemas, protocol messages, lifecycle contracts, artifact contracts, authorization contracts, receipt contracts, and compatibility rules.

No business implementation.

## Provenance plane

miniGit owns:

- Git history
- commits
- branches
- tags
- source snapshots
- repository lineage
- historical developer-action reconstruction
- migration provenance

miniGit answers: what happened to source?

It does not decide whether something should execute.

## Evidence plane

miniHDC owns:

- EventLog protocol/storage
- evidence indexes
- digest capsules
- receipts
- content identity
- replay evidence
- artifact lineage

miniHDC answers: what evidence proves what happened?

## Execution plane

miniCube owns:

- execution authority
- sandbox lifecycle
- mutation boundary
- execution leases
- execution results
- execution receipts

There must be exactly one execution authority.

## Mission plane

miniMission owns:

- mission definitions
- objectives
- constraints
- MissionDAG
- MissionSlice
- dependencies
- acceptance criteria
- mission lifecycle
- routing intent

miniMission answers: what work exists?

## Queue plane

miniQueue owns:

- active work
- dispatch state
- ordering
- blocked/deferred state
- retry state
- dead-letter state

miniQueue answers: which bounded work is active or next?

## Governance plane

miniGovern / SENTINEL owns:

- policy
- eligibility
- authorization
- scope
- effect classes
- deny-by-default
- revocation

The invariant is:

    ELIGIBLE != AUTHORIZED != EXECUTED != VERIFIED

## Construction plane

miniForge owns:

- source construction
- generation
- builds
- artifact compilation
- package staging
- deliverable construction

Generation does not imply authorization.

## Verification plane

miniEval owns:

- unit tests
- integration tests
- contract tests
- replay tests
- determinism tests
- boundary tests
- artifact verification

## Acquisition plane

miniScrape owns bounded search/fetch/extract adapters.

## Transfer plane

miniTransfer owns bounded artifact/data movement, transfer validation, digest verification, and transfer receipts.

## Optional personalized plane

miniMuse owns:

- individualized context
- clarification
- interaction
- reasoning
- personalized memory
- mission suggestions
- adaptive UX

miniMuse is a contract consumer/producer, not a core kernel.

---

# 3. Primitive, object, entity, event, operation taxonomy

## Primitive

Stable indivisible values:

    Digest
    Hash
    Version
    CapabilityId
    MissionId
    QueueId
    ArtifactId
    ReceiptId
    AuthorizationId
    EventId
    RepositoryId
    CommitId

## Value object

Immutable semantic values:

    ArtifactDigest
    VersionRange
    PermissionSet
    EffectClass
    DeterminismLevel
    EnvironmentFingerprint
    AdapterCapability

## Entity

Identity-bearing lifecycle object:

    Mission
    MissionSlice
    QueueItem
    Artifact
    Package
    Installation
    Execution
    Authorization
    Repository
    Migration

## Event

Immutable fact:

    MissionCreated
    MissionSliceQueued
    AuthorizationGranted
    ExecutionStarted
    ToolCalled
    ToolResultRecorded
    ArtifactBuilt
    ArtifactVerified
    PackageInstalled
    PackageRevoked

## Receipt

Evidence-bearing operation result:

    ExecutionReceipt
    BuildReceipt
    VerificationReceipt
    InstallationReceipt
    MigrationReceipt
    TransferReceipt

## Artifact

Content-addressed deliverable:

    SourceTree
    Package
    TUBz
    DAG
    ExecutionPlan
    EvidenceBundle
    VerificationPackage
    ReplayPackage
    Receipt
    KnowledgeGraph

---

# 4. Operation taxonomy

Read:

    inspect, query, resolve, list, diff, verify, replay

Derive:

    classify, normalize, plan, compile, hash, index, generate

Mutate:

    create, update, delete, install, uninstall, migrate, execute

Govern:

    evaluate, authorize, deny, quarantine, revoke, ratify

Evidence:

    record, seal, sign, attest, receipt, archive

Every operation requires:

    operation_id
    actor
    subject
    input_digest
    effect_class
    preconditions
    authorization
    result
    evidence

---

# 5. Exact current implementation anchors

The following are migration anchors in Daunt02/miniConcierge-cli at ref 1fb455ce32d828ee3532d24b3a7cf48ba8811e8f.

## CLI composition

Path:

    src/mini_concierge/cli/main.py

Current namespaces include:

    pack
    run
    ledger
    civ
    keygen
    dag
    vault
    audit
    execution
    worker
    minibuild
    matrix
    hdc
    slm
    minitest
    sentinel
    portal
    dossier
    cab
    tubz
    forge

This is a surface registry, not a valid ownership boundary.

Target mapping:

    pack       -> miniConcierge-tubz / miniForge
    run        -> miniCube
    execution  -> miniCube
    ledger     -> miniHDC
    civ        -> miniGovern + miniEval
    keygen     -> miniSecrets / distribution
    dag        -> miniMission
    vault      -> miniSecrets / miniHDC
    audit      -> miniEval + miniHDC
    worker     -> miniQueue / miniCube adapter
    minibuild  -> miniForge
    matrix     -> miniTelemetry + miniEval
    hdc        -> miniHDC
    slm        -> optional miniSLM
    minitest   -> miniEval
    sentinel   -> miniGovern + telemetry
    portal     -> product/UI surface
    dossier    -> miniHDC
    cab        -> optional miniMuse
    tubz       -> miniConcierge-tubz
    forge      -> miniForge

The CLI becomes a thin adapter over these systems.

---

# 6. TUBz migration

Current anchors:

    src/mini_concierge/cli/commands/pack.py
    src/mini_concierge/cli/core/fractal_manager.py

Current function:

    seal_worm_capsule(source_dir, output_tubz_path, version)

Current implementation combines:

- source traversal
- content processing
- geometry hashing
- hypervector generation
- manifest creation
- DigestCapsule creation
- Dossier creation
- signing
- ZIP/TUBz materialization

Split into:

    miniForge
        source collection
        build
        materialization

    miniConcierge-tubz
        package manifest
        package format
        digest
        signature
        compatibility

    miniHDC
        DigestCapsule
        evidence
        provenance

    miniGovern
        policy/permission decision

Extraction currently lives in extract_tubz in fractal_manager.py.

Extraction MUST NOT equal installation.

Target:

    fetch
      -> verify
      -> inspect
      -> stage
      -> govern
      -> install
      -> receipt

---

# 7. HVM execution migration

Current anchor:

    src/mini_concierge/cli/core/hvm_engine.py

Current execute_sandboxed flow includes:

    _validate_sandbox_target
    deontic_pre_flight
    EventLog.append(TOOL_CALL)
    sandboxed execution
    EventLog.append(TOOL_RESULT)
    seal_ledger_record

Split:

    miniCube
        target validation
        sandbox
        execution

    miniGovern
        preflight policy

    miniHDC
        EventLog
        ledger
        receipt

    miniEval
        replay
        verification

miniCube consumes policy decisions; it should not become the owner of policy semantics.

---

# 8. EventLog migration

Current anchors:

    src/mini_concierge/cli/core/event_log.py
    src/mini_concierge/cli/core/event_log_v2.py

The implementation explicitly describes EventLog as append-only and topologically ordered.

Target:

    miniHDC
        EventLog contract/storage

    miniMission
        emits mission events

    miniQueue
        emits queue events

    miniGovern
        emits policy events

    miniCube
        emits execution events

The EventLog becomes a cross-system evidence protocol, not a miniConcierge-private singleton.

---

# 9. DAG migration

Current anchor:

    src/mini_concierge/cli/core/dag_ir.py

Current DagNode constrains node types such as:

    ToolExecution
    MemoryWrite
    SystemAction

Current ExecutionDag is an execution-oriented graph.

Do NOT make it the universal graph.

Canonical graph types:

    MissionGraph
    DependencyGraph
    ExecutionGraph
    EvidenceGraph
    ProvenanceGraph
    MigrationGraph
    PackageGraph

Shared graph primitives may be reused through miniSuite.Protocol.

Semantics remain separate.

Target:

    miniSuite.Protocol
        graph schema primitives

    miniMission
        MissionGraph

    miniCube
        ExecutionPlan / ExecutionGraph

    miniHDC
        EvidenceGraph

    miniGit
        ProvenanceGraph

    migration subsystem
        MigrationGraph

---

# 10. Planner / executor / verifier split

Current anchor:

    src/mini_concierge/cli/core/orchestrator.py

The historical implementation contains PlannerAgent, ExecutorAgent, and VerifierAgent concepts.

Target:

    Planner       -> miniMission
    Dispatch      -> miniQueue
    Executor      -> miniCube
    Verifier      -> miniEval
    Evidence      -> miniHDC
    Reasoning     -> optional miniSLM / miniMuse

The orchestrator becomes a composition adapter rather than a god object.

---

# 11. AdapterManifest migration

Current anchor:

    src/mini_concierge/cli/core/adapter_manifest.py

Current model already expresses:

    adapter_id
    adapter_version
    schema_hash
    effect_class
    idempotent
    retry_policy_hash

Move the contract into miniSuite.Contracts / Protocol.

Implementations remain in adapter/runtime repositories.

Every adapter should declare:

    identity
    version
    schema
    effect
    idempotency
    retry policy
    permissions
    runtime constraints
    determinism

---

# 12. EnvironmentFingerprint migration

Current anchor:

    src/mini_concierge/cli/core/environment_fingerprint.py

Move the contract to miniSuite.Protocol.

miniCube captures the runtime.

miniHDC records it as evidence.

It becomes part of replay provenance.

---

# 13. Governance migration

Current anchors:

    src/mini_concierge/cli/core/civ_engine.py
    src/mini_concierge/cli/core/policy_compiler.py
    src/mini_concierge/cli/core/gate_engine.py

Target:

    miniGovern
        policy compiler
        policy evaluator
        eligibility
        authorization
        effect classification
        revocation

    miniEval
        policy verification

    miniCube
        enforcement boundary

Runtime behavior must fail closed.

---

# 14. Build migration

Current anchor:

    minibuild/build.py

IncrementalBuilder currently computes SHA256 file hashes and uses a BinaryCache.

Target:

    miniForge
        BuildGraph
        BuildCache
        ReproducibleBuilder
        PackageStager

The cache is an optimization, never the source of truth.

Source content digest remains authoritative.

---

# 15. Forge artifact ontology

Current anchor:

    src/mini_concierge/forge/types.py

The current model already contains:

    ArtifactCategory
    ArtifactType
    ArtifactFormat
    ArtifactSpec
    ArtifactBuildPlan
    ArtifactManifest
    DeliverableSpec
    DeliverableManifest
    ArtifactVerification
    ArtifactProvenance
    ArtifactReceipt
    AdapterCapability
    ArtifactTypeRegistration

Preserve this conceptual seam.

Canonical flow:

    ArtifactSpec
       -> ArtifactBuildPlan
       -> ArtifactManifest
       -> ArtifactVerification
       -> ArtifactProvenance
       -> ArtifactReceipt
       -> DeliverableManifest
       -> TUBz

This is a strong existing foundation and should be generalized rather than discarded.

---

# 16. Package graph

miniSuite package dependencies form a DAG.

Core example:

    miniConcierge
      -> miniSuite.Contracts
      -> miniSuite.Protocol
      -> miniHDC
      -> miniCube
      -> miniMission
      -> miniQueue

Optional:

    miniSLM
    miniMuse

Personalized installation:

    user-miniSuite
      -> miniConcierge
      -> miniMission
      -> miniQueue
      -> miniMuse
      -> miniSLM

Minimal installation:

    operator-miniSuite
      -> miniConcierge
      -> miniMission
      -> miniQueue
      -> miniCube
      -> miniHDC

Both are valid.

---

# 17. miniMuse integration contract

Optional interfaces:

    IMissionProposalProvider
    IClarificationProvider
    IContextProvider
    IReasoningProvider
    IPersonalizationProvider

Core MUST NOT require:

    IMuseRequired
    MuseRuntime
    MuseDatabase
    MuseContext

If miniMuse is absent, deterministic/core paths remain operational.

miniMuse can subscribe to mission, queue, evidence, and product events through stable contracts.

---

# 18. MetaDAG node types

Historical and target graphs use explicit typed nodes:

    HistoricalAction
    Commit
    FileChange
    Symbol
    Primitive
    ValueObject
    Entity
    Operation
    Capability
    Contract
    Kernel
    Subsystem
    OptionalSubstrate
    Product
    Artifact
    Package
    Dependency
    Mission
    MissionSlice
    QueueItem
    Authorization
    Execution
    Verification
    Receipt
    Migration
    Deprecation

Edges:

    PRECEDES
    DERIVES
    CONTAINS
    IMPLEMENTS
    DEPENDS_ON
    CALLS
    PRODUCES
    CONSUMES
    GOVERNS
    AUTHORIZES
    EXECUTES
    VERIFIES
    EVIDENCES
    PACKAGES
    INSTALLS
    REPLACES
    DEPRECATES

Every migration edge must retain evidence.

---

# 19. Historical DeveloperAction model

Each historical action is normalized to:

    DeveloperAction
    {
        id
        parentIds[]
        repositoryId
        commitId
        actor
        timestamp
        actionType
        files[]
        symbols[]
        inputHashes[]
        outputHashes[]
        derivedCapabilities[]
        evidenceIds[]
    }

Action types include:

    CREATE
    MODIFY
    DELETE
    RENAME
    MERGE
    REVERT
    ADD_TEST
    CHANGE_SCHEMA
    CHANGE_POLICY
    ADD_DEPENDENCY
    BUILD_ARTIFACT
    TAG_RELEASE

Historical nodes are immutable.

---

# 20. Capability extraction rule

Example:

Current source:

    seal_worm_capsule
    generate_geometry_hash
    sign_payload
    TUB_MANIFEST
    DossierCapsule

These do NOT become one giant capability.

Decompose into:

    CAP-SOURCE-COLLECTION
    CAP-CONTENT-DIGEST
    CAP-PACKAGE-MANIFEST
    CAP-PACKAGE-SIGNATURE
    CAP-EVIDENCE-CAPSULE
    CAP-TUBZ-MATERIALIZATION

Then assign:

    source collection     -> miniForge
    digest                -> miniHDC / contract primitive
    manifest              -> miniConcierge-tubz
    signature             -> miniConcierge-tubz / miniSecrets
    evidence capsule      -> miniHDC
    materialization       -> miniConcierge-tubz

---

# 21. Migration state machine

Each capability:

    DISCOVERED
       -> CLASSIFIED
       -> OWNERSHIP_RESOLVED
       -> TARGET_DEFINED
       -> MIGRATION_PLANNED
       -> MIGRATION_AUTHORIZED
       -> MIGRATED
       -> VERIFIED
       -> CONSUMERS_MOVED
       -> OLD_OWNER_DEPRECATED
       -> CANONICAL

Any ambiguity:

    CONFLICT_REVIEW

Never silently resolve ownership conflicts.

---

# 22. Mission phases

## M001 Repository census

Enumerate all accessible repositories and classify:

    CANONICAL
    MIGRATION_SOURCE
    PRODUCT
    EXPERIMENT
    ARCHIVE
    UNKNOWN

No source mutation.

## M002 Commit census

Capture:

    commit
    parent
    author
    timestamp
    message
    changed files

## M003 Developer action extraction

Convert commit/file changes into semantic developer actions.

## M004 Symbol extraction

Extract:

    modules
    classes
    functions
    enums
    constants
    schemas
    CLI commands
    adapters
    tests

## M005 Primitive extraction

Identify stable IDs, hashes, versions, permissions, statuses, effect classes, formats.

## M006 Entity extraction

Identify lifecycle-bearing objects.

## M007 Operation extraction

Identify executable verbs and effect classes.

## M008 Capability synthesis

Group symbols into atomic capabilities.

## M009 Ownership inference

Candidate owners:

    Contract
    Kernel
    Subsystem
    OptionalSubstrate
    Distribution
    Product

## M010 Ownership adjudication

Rules:

1. Lowest stable abstraction wins.
2. Capabilities cannot depend upward.
3. Product-specific behavior remains product-specific.
4. Optional substrates cannot become mandatory infrastructure.
5. miniCube remains sole execution authority.
6. miniHDC remains canonical evidence plane.
7. miniGit remains canonical source-history plane.
8. miniMission owns mission semantics.
9. miniQueue owns active-work state.

---

# 23. Migration examples

## A. pack_publish

Current:

    src/mini_concierge/cli/commands/pack.py

The command delegates sealing to seal_worm_capsule.

Target:

    CLI surface
       -> miniConcierge adapter

    sealing/build
       -> miniForge

    TUBz format
       -> miniConcierge-tubz

    DigestCapsule
       -> miniHDC

    Dossier
       -> miniHDC

    manifest schema
       -> miniSuite.Schema

## B. execute_sandboxed

Current:

    src/mini_concierge/cli/core/hvm_engine.py

Target:

    target validation -> miniCube
    sandbox execution -> miniCube
    preflight          -> miniGovern
    EventLog           -> miniHDC
    receipt            -> miniHDC
    replay             -> miniEval

## C. ExecutionDag

Current:

    src/mini_concierge/cli/core/dag_ir.py

Target:

    graph primitives   -> miniSuite.Protocol
    MissionGraph       -> miniMission
    ExecutionGraph     -> miniCube
    EvidenceGraph      -> miniHDC
    ProvenanceGraph    -> miniGit
    MigrationGraph    -> migration system

## D. IncrementalBuilder

Current:

    minibuild/build.py

Target:

    BuildGraph
    BuildCache
    ReproducibleBuilder

all owned by miniForge.

---

# 24. Tests required for every migration slice

Four mandatory dimensions:

## Contract test

Interface remains stable.

## Behavioral test

Capability produces equivalent intended results.

## Boundary test

Wrong subsystem cannot invoke or mutate the capability.

## Provenance test

Result traces to historical source and migration receipt.

A migration without all four is incomplete.

---

# 25. Negative architecture tests

Must prove:

    miniMuse cannot execute
    miniMission cannot execute
    miniQueue cannot execute
    miniGit cannot execute
    miniHDC cannot authorize
    miniSLM cannot authorize
    product cannot mutate kernel state
    installer cannot silently change runtime policy

---

# 26. Positive architecture tests

Must prove:

    miniMission creates MissionGraph
    miniQueue accepts MissionSlice
    miniGovern evaluates policy
    miniCube executes authorized slice
    miniHDC records evidence
    miniEval verifies execution
    miniGit links source provenance
    installer verifies and installs TUBz

---

# 27. Package/shipping DAG

    source repository
       -> source digest
       -> BuildPlan
       -> Build
       -> ArtifactManifest
       -> Verification
       -> ArtifactReceipt
       -> TUBz
       -> PublisherSignature
       -> Registry
       -> Installer
       -> InstallationReceipt

No unsigned artifact is installable.

No unverifiable artifact is promoted.

Dependency resolution must be possible without executing package payloads.

---

# 28. Installer trust boundary

The installer receives:

    PackageManifest
    DependencyGraph
    Digest
    Signature
    Compatibility
    MigrationPlan

It returns:

    InstallationReceipt

Installation-time execution must be explicitly declared, governed, and sandboxed.

The installer is not a second miniCube.

---

# 29. Self-generation boundary

    miniMuse / miniSLM
          -> proposal
          -> miniMission
          -> miniForge
          -> candidate artifact
          -> miniEval
          -> verification
          -> governance/human authorization
          -> miniCube
          -> receipt

Generation never implies authority.

---

# 30. Acceptance invariants

A1. Every capability has one canonical owner.

A2. miniSuite operates without miniMuse.

A3. miniCube is the sole execution authority.

A4. miniHDC is the canonical evidence plane.

A5. miniGit is the canonical source-history plane.

A6. miniMission owns mission semantics.

A7. miniQueue owns active-work state.

A8. No kernel depends on a product.

A9. Installer is separate from runtime.

A10. Every package is content-addressed.

A11. Historical authorization is evidence, never reusable authority.

A12. Every migration slice has rollback or an explicit irreversible classification.

---

# 31. Final GitHub topology

    miniSuite/
    |
    +-- contracts/
    |   +-- miniSuite.Contracts
    |   +-- miniSuite.Protocol
    |   +-- miniSuite.Schema
    |   +-- miniSuite.SDK
    |
    +-- kernels/
    |   +-- miniConcierge
    |   +-- miniCube
    |   +-- miniHDC
    |   +-- miniGit
    |   +-- miniSLM
    |   +-- miniGovern
    |
    +-- subsystems/
    |   +-- miniMission
    |   +-- miniQueue
    |   +-- miniForge
    |   +-- miniEval
    |   +-- miniScrape
    |   +-- miniTransfer
    |   +-- miniOrganize
    |   +-- miniTelemetry
    |
    +-- optional/
    |   +-- miniMuse
    |
    +-- distribution/
    |   +-- miniConcierge-installer
    |   +-- miniConcierge-tubz
    |   +-- miniConcierge-registry
    |   +-- miniConcierge-launcher
    |
    +-- products/
    |   +-- WeUP
    |   +-- HBound
    |   +-- miniAgora
    |   +-- FLRT
    |
    +-- governance/
        +-- architecture
        +-- security
        +-- migrations
        +-- provenance

GitHub repositories remain independently versioned. This is a logical organization, not a monorepo requirement.

---

# 32. Required completion artifacts

    01-repository-census.json
    02-commit-corpus.jsonl
    03-developer-actions.jsonl
    04-symbol-corpus.jsonl
    05-primitive-registry.json
    06-entity-registry.json
    07-operation-registry.json
    08-capability-registry.json
    09-ownership-matrix.json
    10-meta-dag.json
    11-target-architecture.json
    12-migration-plan.json
    13-package-graph.json
    14-boundary-test-report.json
    15-provenance-report.json
    16-final-architecture-receipt.json

---

# 33. First execution boundary

DO NOT migrate source code in the first slice.

Execute only:

    M001 Repository Census
    M002 Commit Census
    M003 Developer Action Extraction
    M004 Symbol Extraction

Produce the first four artifacts.

Stop at:

    CORPUS_RECONSTRUCTED

The semantic ownership migration requires a subsequent authorization.

---

# 34. Definition of done

Complete only when:

- all historical repositories are represented;
- all meaningful developer actions have lineage;
- symbols are classified;
- primitives, objects, entities, events and operations are distinguished;
- every capability has one owner;
- miniMuse is optional;
- product/platform boundaries are clean;
- installer/runtime boundaries are clean;
- TUBz has a stable package contract;
- dependencies are explicit;
- provenance survives migration;
- builds are reproducible;
- signatures are independently verifiable;
- execution authority remains singular;
- evidence authority remains singular;
- source provenance remains singular;
- migration slices are independently verifiable;
- duplicate implementations are migrated, deprecated, or explicitly retained as experiments;
- source -> build -> artifact -> signature -> installation -> execution -> receipt is reconstructable.

## Canonical architectural statement

miniSuite is an atomized, content-addressable software substrate.

miniMuse is one optional personalized substrate.

miniMission defines work.

miniQueue manages active work.

miniCube executes.

miniHDC proves.

miniGit preserves source lineage.

miniForge constructs.

miniEval verifies.

miniGovern authorizes.

miniConcierge composes the core runtime without requiring miniMuse.

The MetaDAG makes the transformation from historical developer action to canonical future architecture explicit, inspectable, reversible where possible, and cryptographically traceable.
