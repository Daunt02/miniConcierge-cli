"""Canonical kernel API for miniConcierge (MVP).

Re-export surface over the proven Mission 02 contracts (C1–C8), the X01
authority wiring, the X02 provenance helper, and the X03 queue hardening.
This module is the kernel's public face: governed consumers (the operator
CLI, future subsystems) import from ``mini_concierge.kernel``, never from
``mini_concierge.mvp`` directly.

Mechanism: pure re-export/alias — no behavior is defined here. Every name
is the proven underlying object (identity is asserted in
``tests/unit/test_mvp_x04_kernel.py``). Nothing aspirational is exported:
if a contract is not proven, it does not appear here.

Naming notes:
- ``TRANSITIONS`` exists in both lifecycles, so the kernel disambiguates:
  ``MISSION_TRANSITIONS`` (mission lifecycle, keyed by ``MissionState``)
  and ``QUEUE_TRANSITIONS`` (queue lifecycle, keyed by ``str``). Likewise
  ``QUEUE_STATES`` / ``QUEUE_HOLD_STATES`` / ``QUEUE_EXECUTION_STATES``.
- ``env_keys`` is the public alias of the grant key-delivery contextmanager
  (``mvp.grants._env_keys``); the underscore name stays private in ``mvp``.
- ``EffectivePolicy`` (X01) is the optional deny-by-default policy input to
  ``admit()``; it is dev-lineage code, proven only through the X01 tests.

Ruled 2026-10-14 (X04): re-export chosen over moving modules (least
disruptive; stacked consumers keep working; verified modules untouched).
Recorded alternative: physically moving ``mvp/*`` into the kernel package —
not taken (would orphan the stacked branches' import paths and the
``mvp.*`` test imports).
"""

from __future__ import annotations

from mini_concierge.adapter_registry import get_adapter

# --- X06: governed build operations (miniBuild) ---
from mini_concierge.adapters.build_adapter import BuildAdapter

# --- X05: governed data-access contracts (miniData) ---
from mini_concierge.adapters.data_adapter import DataAdapter

# --- X07: governed forge operations (miniForge) ---
from mini_concierge.adapters.forge_adapter import MiniForgeAdapter

# --- X08: governed git operations (miniGit) ---
# NOTE: `mini_concierge.mvp.minigit` (governed contracts, this slice) is
# distinct from `mini_concierge.cli.core.minigit` (the rebased authority).
from mini_concierge.adapters.git_adapter import MiniGitAdapter

# --- X10: governed organize operations (miniOrganize, green-field) ---
from mini_concierge.adapters.organize_adapter import (
    OrganizeAdapter,
    classify_artifacts,
    policy_hash,
)

# --- C5c: deterministic test adapter + registry extension point ---
from mini_concierge.adapters.test_adapter import TestAdapter

# --- X09: governed transfer operations (miniTransfer, green-field) ---
from mini_concierge.adapters.transfer_adapter import TransferAdapter
from mini_concierge.cli.core.policy_compiler import EffectivePolicy

# --- C4: admission ---
from mini_concierge.mvp.admission import (
    AdmissionDecision,
    AdmissionRecord,
    admit,
    canonical_admission_bytes,
    verify_admission_signature,
)

# --- C3: grants (v0) + issuance + ledger + revocation ---
from mini_concierge.mvp.grants import (
    Grant,
    GrantLedger,
    RevocationRecord,
    canonical_grant_bytes,
    canonical_revocation_bytes,
    issue_grant,
    verify_grant_signature,
)
from mini_concierge.mvp.grants import _env_keys as env_keys

# --- C6: idempotency + recovery ---
from mini_concierge.mvp.idempotency import (
    IdempotencyStore,
    duplicate_rejection_receipt,
)

# --- C5b: invoke seam ---
from mini_concierge.mvp.invoke import (
    DualControlHalt,
    UnadmittedInvocation,
    invoke_admitted,
)
from mini_concierge.mvp.minibuild import (
    BUILD_SCOPE_PREFIX,
    BuildAccessDenied,
    BuildCapabilityMismatch,
    BuildReceipt,
    BuildScopeMismatch,
    bind_build_operation,
    build_receipts_from_log,
    build_scope,
    execute_build_operation,
    record_build_effect,
    verify_build_integrity,
    verify_build_receipt_signature,
)
from mini_concierge.mvp.minibuild import (
    content_hash as build_content_hash,
)
from mini_concierge.mvp.minibuild import (
    derive_idempotency_key as build_derive_idempotency_key,
)
from mini_concierge.mvp.minidata import (
    DATA_SCOPE_PREFIX,
    DataAccessDenied,
    DataCapabilityMismatch,
    DataReceipt,
    DataScopeMismatch,
    bind_data_operation,
    content_hash,
    data_receipts_from_log,
    data_scope,
    derive_idempotency_key,
    execute_data_operation,
    record_data_effect,
    verify_data_integrity,
    verify_data_receipt_signature,
)
from mini_concierge.mvp.miniforge import (
    FORGE_SCOPE_PREFIX,
    ForgeAccessDenied,
    ForgeCapabilityMismatch,
    ForgeLinkageMissing,
    ForgeReceipt,
    ForgeScopeMismatch,
    bind_forge_operation,
    execute_forge_operation,
    forge_receipts_from_log,
    forge_scope,
    record_forge_effect,
    verify_forge_integrity,
    verify_forge_receipt_signature,
)
from mini_concierge.mvp.miniforge import (
    content_hash as forge_content_hash,
)
from mini_concierge.mvp.miniforge import (
    derive_idempotency_key as forge_derive_idempotency_key,
)
from mini_concierge.mvp.minigit import (
    GIT_SCOPE_PREFIX,
    GitAccessDenied,
    GitCapabilityMismatch,
    GitOperationFailed,
    GitScopeMismatch,
    ProvenanceReceipt,
    bind_git_operation,
    execute_git_operation,
    git_receipts_from_log,
    git_scope,
    observe_git_state,
    record_git_effect,
    verify_git_receipt_signature,
    verify_provenance_integrity,
)
from mini_concierge.mvp.minigit import (
    MUTATING_CAPABILITIES as GIT_MUTATING_CAPABILITIES,
)
from mini_concierge.mvp.minigit import (
    READ_ONLY_CAPABILITIES as GIT_READ_ONLY_CAPABILITIES,
)
from mini_concierge.mvp.minigit import (
    derive_idempotency_key as git_derive_idempotency_key,
)
from mini_concierge.mvp.minigit import (
    resolve_repo as git_resolve_repo,
)
from mini_concierge.mvp.miniorganize import (
    ORGANIZE_SCOPE_PREFIX,
    OrganizeAccessDenied,
    OrganizeCapabilityMismatch,
    OrganizeOperationFailed,
    OrganizeReceipt,
    OrganizeScopeMismatch,
    bind_organize_operation,
    execute_organize_operation,
    organize_receipts_from_log,
    organize_scope,
    record_organize_effect,
    resolve_organize_namespace,
    verify_organize_integrity,
    verify_organize_receipt_signature,
)
from mini_concierge.mvp.miniorganize import (
    derive_idempotency_key as organize_derive_idempotency_key,
)
from mini_concierge.mvp.miniqueue import EXECUTION_STATES as QUEUE_EXECUTION_STATES
from mini_concierge.mvp.miniqueue import HOLD_STATES as QUEUE_HOLD_STATES

# --- C5a: durable miniQueue (vendored slice-1 + X03 hardening) ---
from mini_concierge.mvp.miniqueue import (
    INTAKE_ONLY_ACTOR,
    PRED_DUPLICATE_HANDOFF,
    PRED_INTAKE_AUTHORITY_ESCALATION,
    PRED_INVALID_AUTHORIZATION,
    PRED_INVALID_HANDOFF,
    PRED_RECEIPT_CHAIN_BROKEN,
    PRED_REVOKED_AUTHORIZATION,
    PRED_SCOPE_DRIFT,
    AuthorizationRecord,
    ClaimRecord,
    GateViolation,
    InvalidTransition,
    Ledger,
    MiniQueue,
    QueueEntry,
    SentinelViolation,
    claim_entry,
    clear_hold,
    expire_leases,
    heartbeat,
    heartbeat_handoff,
    intake_packet,
    issue_handoff,
    lease_expired,
    propose,
    revalidate_grant_for_claim,
    select_eligible,
    set_hold,
    transition,
    validate_authorization,
    validate_handoff,
    verify_receipt_chain,
)
from mini_concierge.mvp.miniqueue import STATES as QUEUE_STATES
from mini_concierge.mvp.miniqueue import TRANSITIONS as QUEUE_TRANSITIONS
from mini_concierge.mvp.minitransfer import (
    TRANSFER_SCOPE_PREFIX,
    TRANSFER_SCOPE_SEP,
    TransferAccessDenied,
    TransferCapabilityMismatch,
    TransferOperationFailed,
    TransferReceipt,
    TransferScopeMismatch,
    bind_transfer_operation,
    execute_transfer_operation,
    record_transfer_effect,
    resolve_transfer_path,
    transfer_receipts_from_log,
    transfer_scope,
    verify_transfer_integrity,
    verify_transfer_receipt_signature,
)
from mini_concierge.mvp.minitransfer import (
    derive_idempotency_key as transfer_derive_idempotency_key,
)
from mini_concierge.mvp.mission import TRANSITIONS as MISSION_TRANSITIONS

# --- C1: mission record / guarded lifecycle / durable store ---
from mini_concierge.mvp.mission import (
    InvalidMissionTransition,
    MissionRecord,
    MissionState,
    MissionStore,
    create_mission,
    mission_json_schema,
    mission_provenance,
    new_mission_id,
    transition_mission,
)

# --- C2: plan artifact ---
from mini_concierge.mvp.plan import (
    PlanSpec,
    ProposedSlice,
    canonical_plan_bytes,
    emit_plan,
    plan_from_intent,
)
from mini_concierge.mvp.recovery import recovery_scan

# --- §6 executable proof ---
from mini_concierge.mvp.reference import run_reference_mission

# --- C8: review / close ---
from mini_concierge.mvp.review import close_mission, get_review

# --- C4w: SENTINEL-canonical pre-execution hook ---
from mini_concierge.mvp.sentinel_gates import (
    SENTINEL_SEQUENCE,
    GateDenied,
    describe_sequence,
    pre_execution_hook,
)

# --- C7: verification ---
from mini_concierge.mvp.verify import (
    VerificationReport,
    canonical_verification_bytes,
    verify_evidence,
    verify_report_signature,
)

__all__ = [
    # C1
    "MissionRecord", "MissionState", "InvalidMissionTransition",
    "MissionStore", "MISSION_TRANSITIONS",
    "create_mission", "new_mission_id", "transition_mission",
    "mission_json_schema", "mission_provenance",
    # C2
    "PlanSpec", "ProposedSlice", "emit_plan", "plan_from_intent",
    "canonical_plan_bytes",
    # C3
    "Grant", "RevocationRecord", "GrantLedger",
    "issue_grant", "verify_grant_signature",
    "canonical_grant_bytes", "canonical_revocation_bytes", "env_keys",
    # C4
    "AdmissionDecision", "AdmissionRecord", "admit",
    "verify_admission_signature", "canonical_admission_bytes",
    "EffectivePolicy",
    # C4w
    "SENTINEL_SEQUENCE", "pre_execution_hook", "GateDenied",
    "describe_sequence",
    # C5a
    "MiniQueue", "select_eligible", "QueueEntry", "AuthorizationRecord",
    "InvalidTransition", "GateViolation", "SentinelViolation",
    "QUEUE_TRANSITIONS", "QUEUE_STATES", "QUEUE_HOLD_STATES",
    "QUEUE_EXECUTION_STATES",
    "validate_authorization", "ClaimRecord", "claim_entry", "heartbeat",
    "expire_leases", "lease_expired", "Ledger", "intake_packet", "propose",
    "transition", "set_hold", "clear_hold",
    "PRED_REVOKED_AUTHORIZATION", "PRED_INVALID_AUTHORIZATION",
    "revalidate_grant_for_claim",
    "PRED_DUPLICATE_HANDOFF", "PRED_SCOPE_DRIFT",
    "PRED_RECEIPT_CHAIN_BROKEN", "PRED_INTAKE_AUTHORITY_ESCALATION",
    "PRED_INVALID_HANDOFF", "INTAKE_ONLY_ACTOR",
    "issue_handoff", "validate_handoff", "heartbeat_handoff",
    "verify_receipt_chain",
    # C5b
    "invoke_admitted", "UnadmittedInvocation", "DualControlHalt",
    # C5c
    "TestAdapter", "get_adapter",
    # X05: governed data-access contracts (miniData) — proven this slice only
    "DataAdapter",
    "DATA_SCOPE_PREFIX", "data_scope",
    "DataAccessDenied", "DataScopeMismatch", "DataCapabilityMismatch",
    "bind_data_operation", "execute_data_operation",
    "DataReceipt", "verify_data_receipt_signature", "verify_data_integrity",
    "content_hash", "derive_idempotency_key", "record_data_effect",
    "data_receipts_from_log",
    # X06: governed build operations (miniBuild) — proven this slice only
    "BuildAdapter",
    "BUILD_SCOPE_PREFIX", "build_scope",
    "BuildAccessDenied", "BuildScopeMismatch", "BuildCapabilityMismatch",
    "bind_build_operation", "execute_build_operation",
    "BuildReceipt", "verify_build_receipt_signature", "verify_build_integrity",
    "build_content_hash", "build_derive_idempotency_key",
    "record_build_effect", "build_receipts_from_log",
    # X07: governed forge operations (miniForge) — proven this slice only
    "MiniForgeAdapter",
    "FORGE_SCOPE_PREFIX", "forge_scope",
    "ForgeAccessDenied", "ForgeScopeMismatch", "ForgeCapabilityMismatch",
    "ForgeLinkageMissing",
    "bind_forge_operation", "execute_forge_operation",
    "ForgeReceipt", "verify_forge_receipt_signature", "verify_forge_integrity",
    "forge_content_hash", "forge_derive_idempotency_key",
    "record_forge_effect", "forge_receipts_from_log",
    # X08: governed git operations (miniGit) — proven this slice only
    "MiniGitAdapter",
    "GIT_SCOPE_PREFIX", "git_scope", "git_resolve_repo",
    "GIT_MUTATING_CAPABILITIES", "GIT_READ_ONLY_CAPABILITIES",
    "GitAccessDenied", "GitScopeMismatch", "GitCapabilityMismatch",
    "GitOperationFailed",
    "bind_git_operation", "execute_git_operation", "observe_git_state",
    "ProvenanceReceipt", "verify_git_receipt_signature",
    "verify_provenance_integrity",
    "git_derive_idempotency_key",
    "record_git_effect", "git_receipts_from_log",
    # X09: governed transfer operations (miniTransfer) — proven this slice only
    "TransferAdapter",
    "TRANSFER_SCOPE_PREFIX", "TRANSFER_SCOPE_SEP", "transfer_scope",
    "resolve_transfer_path",
    "TransferAccessDenied", "TransferScopeMismatch", "TransferCapabilityMismatch",
    "TransferOperationFailed",
    "bind_transfer_operation", "execute_transfer_operation",
    "TransferReceipt", "verify_transfer_receipt_signature",
    "verify_transfer_integrity",
    "transfer_derive_idempotency_key",
    "record_transfer_effect", "transfer_receipts_from_log",
    # X10: governed organize operations (miniOrganize) — proven this slice only
    "OrganizeAdapter",
    "ORGANIZE_SCOPE_PREFIX", "organize_scope",
    "resolve_organize_namespace",
    "OrganizeAccessDenied", "OrganizeScopeMismatch", "OrganizeCapabilityMismatch",
    "OrganizeOperationFailed",
    "bind_organize_operation", "execute_organize_operation",
    "OrganizeReceipt", "verify_organize_receipt_signature",
    "verify_organize_integrity",
    "organize_derive_idempotency_key",
    "record_organize_effect", "organize_receipts_from_log",
    "classify_artifacts", "policy_hash",
    # C6
    "IdempotencyStore", "duplicate_rejection_receipt", "recovery_scan",
    # C7
    "VerificationReport", "verify_evidence", "verify_report_signature",
    "canonical_verification_bytes",
    # C8
    "get_review", "close_mission",
    # §6 proof
    "run_reference_mission",
]
