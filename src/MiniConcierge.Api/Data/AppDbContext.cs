using Microsoft.EntityFrameworkCore;
using MiniConcierge.Api.Models;

namespace MiniConcierge.Api.Data;

/// <summary>
/// EF Core context. FIX-001-S1: one table (missions). R4 adds the six
/// authority tables (principals, authorization_requests,
/// authorization_grants, policies, outbox_rows, ledger_entries) plus the
/// §3.2 identity columns and spec_version on missions. R6 adds the three
/// evidence tables (capsules, evidence_items, verification_records).
/// </summary>
public sealed class AppDbContext : DbContext
{
    public AppDbContext(DbContextOptions<AppDbContext> options)
        : base(options)
    {
    }

    public DbSet<Mission> Missions => Set<Mission>();

    public DbSet<Principal> Principals => Set<Principal>();

    public DbSet<AuthorizationRequest> AuthorizationRequests => Set<AuthorizationRequest>();

    public DbSet<AuthorizationGrant> AuthorizationGrants => Set<AuthorizationGrant>();

    public DbSet<Policy> Policies => Set<Policy>();

    public DbSet<OutboxRow> OutboxRows => Set<OutboxRow>();

    public DbSet<LedgerEntry> LedgerEntries => Set<LedgerEntry>();

    /// <summary>R5: the run/queue tables (this slice's own migration).</summary>
    public DbSet<Run> Runs => Set<Run>();

    public DbSet<RunStep> RunSteps => Set<RunStep>();

    public DbSet<QueueItem> QueueItems => Set<QueueItem>();

    /// <summary>R6: the evidence tables (this slice's own migration).</summary>
    public DbSet<Capsule> Capsules => Set<Capsule>();

    public DbSet<EvidenceItem> EvidenceItems => Set<EvidenceItem>();

    public DbSet<VerificationRecord> VerificationRecords => Set<VerificationRecord>();

    protected override void OnModelCreating(ModelBuilder modelBuilder)
    {
        modelBuilder.HasSequence<long>("outbox_rows_sequence_seq");
        modelBuilder.HasSequence<long>("ledger_entries_sequence_seq");

        modelBuilder.Entity<Mission>(entity =>
        {
            entity.ToTable("missions");
            entity.HasKey(m => m.Id);
            entity.Property(m => m.Id).HasColumnName("id");
            entity.Property(m => m.Objective)
                .HasColumnName("objective")
                .IsRequired()
                .HasMaxLength(2000);
            entity.Property(m => m.Scope)
                .HasColumnName("scope")
                .HasMaxLength(8000);
            entity.Property(m => m.AcceptanceCriteria)
                .HasColumnName("acceptance_criteria")
                .HasMaxLength(8000);
            entity.Property(m => m.Status)
                .HasColumnName("status")
                .IsRequired()
                .HasMaxLength(64);
            entity.Property(m => m.CreatedAtUtc).HasColumnName("created_at_utc");
            entity.Property(m => m.UpdatedAtUtc).HasColumnName("updated_at_utc");
            entity.Property(m => m.IdempotencyKey)
                .HasColumnName("idempotency_key")
                .HasMaxLength(512);
            // One row per key. NULL keys stay distinct in PostgreSQL.
            entity.HasIndex(m => m.IdempotencyKey).IsUnique();
            // R4 §3.2 identity columns. Nullable for pre-R4 rows; required
            // for rows created under R4 (set from the session principal).
            entity.Property(m => m.TenantId)
                .HasColumnName("tenant_id")
                .HasMaxLength(128);
            entity.Property(m => m.Origin)
                .HasColumnName("origin")
                .HasMaxLength(512);
            entity.Property(m => m.PrincipalId).HasColumnName("principal_id");
            // R4 §3.4 spec binding: version stored; hash computed on the fly.
            entity.Property(m => m.SpecVersion)
                .HasColumnName("spec_version")
                .IsRequired()
                .HasMaxLength(32)
                .HasDefaultValue("v1");
            entity.HasIndex(m => m.TenantId);
        });

        modelBuilder.Entity<Principal>(entity =>
        {
            entity.ToTable("principals");
            entity.HasKey(p => p.Id);
            entity.Property(p => p.Id).HasColumnName("id");
            entity.Property(p => p.DisplayName)
                .HasColumnName("display_name")
                .IsRequired()
                .HasMaxLength(256);
            entity.Property(p => p.TenantId)
                .HasColumnName("tenant_id")
                .IsRequired()
                .HasMaxLength(128);
            entity.Property(p => p.Roles)
                .HasColumnName("roles")
                .IsRequired()
                .HasColumnType("text[]");
            entity.Property(p => p.AuthMethod)
                .HasColumnName("auth_method")
                .IsRequired()
                .HasMaxLength(64);
            entity.Property(p => p.SessionTokenHash)
                .HasColumnName("session_token_hash")
                .IsRequired()
                .HasMaxLength(64);
            entity.Property(p => p.AuthenticatedAtUtc).HasColumnName("authenticated_at_utc");
            entity.Property(p => p.SessionExpiresAtUtc).HasColumnName("session_expires_at_utc");
            entity.Property(p => p.CreatedAtUtc).HasColumnName("created_at_utc");
            entity.Property(p => p.UpdatedAtUtc).HasColumnName("updated_at_utc");
            entity.HasIndex(p => p.SessionTokenHash).IsUnique();
            entity.HasIndex(p => p.TenantId);
        });

        modelBuilder.Entity<AuthorizationRequest>(entity =>
        {
            entity.ToTable("authorization_requests");
            entity.HasKey(r => r.Id);
            entity.Property(r => r.Id).HasColumnName("id");
            entity.Property(r => r.MissionId).HasColumnName("mission_id").IsRequired();
            entity.Property(r => r.PrincipalId).HasColumnName("principal_id").IsRequired();
            entity.Property(r => r.CapabilitiesJson).HasColumnName("capabilities").HasColumnType("jsonb").IsRequired();
            entity.Property(r => r.SideEffectClass).HasColumnName("side_effect_class").IsRequired().HasMaxLength(32);
            entity.Property(r => r.TargetResourcesJson).HasColumnName("target_resources").HasColumnType("jsonb").IsRequired();
            entity.Property(r => r.RiskLevel).HasColumnName("risk_level").IsRequired().HasMaxLength(16);
            entity.Property(r => r.Status).HasColumnName("status").IsRequired().HasMaxLength(16);
            entity.Property(r => r.RequestedAtUtc).HasColumnName("requested_at_utc");
            entity.Property(r => r.DecidedAtUtc).HasColumnName("decided_at_utc");
            entity.Property(r => r.DecidedBy).HasColumnName("decided_by");
            entity.Property(r => r.Rationale).HasColumnName("rationale").HasMaxLength(2000);
            entity.Property(r => r.ValidUntilUtc).HasColumnName("valid_until_utc");
            entity.Property(r => r.ConsentVersion).HasColumnName("consent_version").IsRequired();
            entity.Property(r => r.AuthorizationGrantId).HasColumnName("authorization_grant_id");
            entity.Property(r => r.PolicyId).HasColumnName("policy_id").IsRequired().HasMaxLength(128);
            entity.Property(r => r.PolicyVersion).HasColumnName("policy_version").IsRequired();
            entity.Property(r => r.DualApprovalRequired).HasColumnName("dual_approval_required").IsRequired();
            entity.Property(r => r.ApprovalsJson).HasColumnName("approvals").HasColumnType("jsonb").IsRequired();
            entity.Property(r => r.SpecHash).HasColumnName("spec_hash").IsRequired().HasMaxLength(64);
            entity.Property(r => r.SpecVersion).HasColumnName("spec_version").IsRequired().HasMaxLength(32);
            entity.HasIndex(r => r.MissionId);
            entity.HasIndex(r => r.PrincipalId);
            entity.HasIndex(r => r.Status);
        });

        modelBuilder.Entity<AuthorizationGrant>(entity =>
        {
            entity.ToTable("authorization_grants");
            entity.HasKey(g => g.Id);
            entity.Property(g => g.Id).HasColumnName("id");
            entity.Property(g => g.RequestId).HasColumnName("request_id").IsRequired();
            entity.Property(g => g.MissionId).HasColumnName("mission_id").IsRequired();
            entity.Property(g => g.GrantedTo).HasColumnName("granted_to").IsRequired();
            entity.Property(g => g.IssuedBy).HasColumnName("issued_by").IsRequired();
            entity.Property(g => g.Issuer).HasColumnName("issuer").IsRequired().HasMaxLength(64);
            entity.Property(g => g.KeyId).HasColumnName("key_id").IsRequired().HasMaxLength(64);
            entity.Property(g => g.Signature).HasColumnName("signature").IsRequired();
            entity.Property(g => g.IssuedAtUtc).HasColumnName("issued_at_utc");
            entity.Property(g => g.ExpiresAtUtc).HasColumnName("expires_at_utc");
            entity.Property(g => g.CapabilitiesJson).HasColumnName("capabilities").HasColumnType("jsonb").IsRequired();
            entity.Property(g => g.PermittedSideEffect).HasColumnName("permitted_side_effect").IsRequired().HasMaxLength(32);
            entity.Property(g => g.ConsentVersion).HasColumnName("consent_version").IsRequired();
            entity.Property(g => g.IsRevoked).HasColumnName("is_revoked").IsRequired();
            entity.Property(g => g.RevocationReason).HasColumnName("revocation_reason").HasMaxLength(2000);
            entity.Property(g => g.RevokedAtUtc).HasColumnName("revoked_at_utc");
            entity.Property(g => g.PolicyId).HasColumnName("policy_id").IsRequired().HasMaxLength(128);
            entity.Property(g => g.PolicyVersion).HasColumnName("policy_version").IsRequired();
            entity.Property(g => g.TargetResourcesJson).HasColumnName("target_resources").HasColumnType("jsonb").IsRequired();
            entity.Property(g => g.SpecHash).HasColumnName("spec_hash").IsRequired().HasMaxLength(64);
            entity.Property(g => g.SpecVersion).HasColumnName("spec_version").IsRequired().HasMaxLength(32);
            entity.Property(g => g.AuthorizationEvidenceJson).HasColumnName("authorization_evidence").HasColumnType("jsonb").IsRequired();
            entity.Property(g => g.DualApprovalJson).HasColumnName("dual_approval").HasColumnType("jsonb").IsRequired();
            entity.HasIndex(g => g.RequestId);
            entity.HasIndex(g => g.MissionId);
            entity.HasIndex(g => g.GrantedTo);
            entity.HasIndex(g => g.ExpiresAtUtc);
        });

        modelBuilder.Entity<Policy>(entity =>
        {
            entity.ToTable("policies");
            entity.HasKey(p => p.Id);
            entity.Property(p => p.Id).HasColumnName("id");
            entity.Property(p => p.PolicyId).HasColumnName("policy_id").IsRequired().HasMaxLength(128);
            entity.Property(p => p.Version).HasColumnName("version").IsRequired();
            entity.Property(p => p.PolicyHash).HasColumnName("policy_hash").IsRequired().HasMaxLength(64);
            entity.Property(p => p.EvaluatorVersionsJson).HasColumnName("evaluator_versions").HasColumnType("jsonb").IsRequired();
            entity.Property(p => p.ForbiddenCapabilitiesJson).HasColumnName("forbidden_capabilities").HasColumnType("jsonb").IsRequired();
            entity.Property(p => p.TransactEnabled).HasColumnName("transact_enabled").IsRequired();
            entity.Property(p => p.IsActive).HasColumnName("is_active").IsRequired();
            entity.Property(p => p.CreatedAtUtc).HasColumnName("created_at_utc");
            entity.HasIndex(p => new { p.PolicyId, p.Version }).IsUnique();
        });

        modelBuilder.Entity<OutboxRow>(entity =>
        {
            entity.ToTable("outbox_rows");
            entity.HasKey(o => o.Id);
            entity.Property(o => o.Id).HasColumnName("id");
            entity.Property(o => o.Sequence)
                .HasColumnName("sequence")
                .HasDefaultValueSql("nextval('outbox_rows_sequence_seq')")
                .ValueGeneratedOnAdd();
            entity.Property(o => o.EventType).HasColumnName("event_type").IsRequired().HasMaxLength(64);
            entity.Property(o => o.AggregateId).HasColumnName("aggregate_id").IsRequired().HasMaxLength(64);
            entity.Property(o => o.Payload).HasColumnName("payload").IsRequired();
            // Stored as TEXT, not jsonb: the payload is canonical JSON and
            // must round-trip byte-exactly (jsonb would reorder object keys
            // and break hash verification of the canonical form).
            entity.Property(o => o.CorrelationId).HasColumnName("correlation_id");
            entity.Property(o => o.CausationId).HasColumnName("causation_id");
            entity.Property(o => o.CreatedAtUtc).HasColumnName("created_at_utc");
            entity.Property(o => o.PublishedAtUtc).HasColumnName("published_at_utc");
            entity.HasIndex(o => o.Sequence).IsUnique();
            entity.HasIndex(o => o.AggregateId);
        });

        modelBuilder.Entity<LedgerEntry>(entity =>
        {
            entity.ToTable("ledger_entries");
            entity.HasKey(e => e.Id);
            entity.Property(e => e.Id).HasColumnName("id");
            entity.Property(e => e.Sequence)
                .HasColumnName("sequence")
                .HasDefaultValueSql("nextval('ledger_entries_sequence_seq')")
                .ValueGeneratedOnAdd();
            entity.Property(e => e.EntryType).HasColumnName("entry_type").IsRequired().HasMaxLength(64);
            entity.Property(e => e.AggregateId).HasColumnName("aggregate_id").IsRequired().HasMaxLength(64);
            entity.Property(e => e.CanonicalPayload).HasColumnName("canonical_payload").IsRequired();
            // Stored as TEXT, not jsonb: the hash chain is computed over the
            // canonical string, and jsonb would reorder object keys on
            // read-back, breaking chain verification.
            entity.Property(e => e.PreviousHash).HasColumnName("previous_hash").IsRequired().HasMaxLength(64);
            entity.Property(e => e.Hash).HasColumnName("hash").IsRequired().HasMaxLength(64);
            entity.Property(e => e.CreatedAtUtc).HasColumnName("created_at_utc");
            entity.HasIndex(e => e.Sequence).IsUnique();
            entity.HasIndex(e => e.AggregateId);
        });

        modelBuilder.Entity<Run>(entity =>
        {
            entity.ToTable("runs");
            entity.HasKey(r => r.Id);
            entity.Property(r => r.Id).HasColumnName("id");
            entity.Property(r => r.MissionId).HasColumnName("mission_id").IsRequired();
            entity.Property(r => r.GrantId).HasColumnName("grant_id").IsRequired();
            entity.Property(r => r.ReceiptId).HasColumnName("receipt_id").HasMaxLength(64);
            entity.Property(r => r.Status).HasColumnName("status").IsRequired().HasMaxLength(32);
            entity.Property(r => r.ExecutionKind)
                .HasColumnName("execution_kind").IsRequired().HasMaxLength(16)
                .HasDefaultValue("LIVE");
            entity.Property(r => r.IdempotencyKey)
                .HasColumnName("idempotency_key").IsRequired().HasMaxLength(512);
            entity.Property(r => r.Attempt).HasColumnName("attempt").IsRequired();
            entity.Property(r => r.StepIndex).HasColumnName("step_index").IsRequired();
            entity.Property(r => r.Priority).HasColumnName("priority").IsRequired();
            entity.Property(r => r.WorkerId).HasColumnName("worker_id").HasMaxLength(128);
            entity.Property(r => r.ClaimLeaseExpiresAtUtc).HasColumnName("claim_lease_expires_at_utc");
            entity.Property(r => r.FailureRecord).HasColumnName("failure_record").HasMaxLength(8000);
            entity.Property(r => r.PartialOutputsJson).HasColumnName("partial_outputs").HasColumnType("jsonb");
            entity.Property(r => r.GateDecisionsJson).HasColumnName("gate_decisions").HasColumnType("jsonb");
            entity.Property(r => r.C4SealPending).HasColumnName("c4_seal_pending").IsRequired();
            entity.Property(r => r.CreatedAtUtc).HasColumnName("created_at_utc");
            entity.Property(r => r.StartedAtUtc).HasColumnName("started_at_utc");
            entity.Property(r => r.CompletedAtUtc).HasColumnName("completed_at_utc");
            // One row per idempotency key: a replay resolves to the
            // existing run instead of executing twice (R5-AC3).
            entity.HasIndex(r => r.IdempotencyKey).IsUnique();
            entity.HasIndex(r => r.MissionId);
            entity.HasIndex(r => r.Status);
            entity.HasIndex(r => r.GrantId);
        });

        modelBuilder.Entity<RunStep>(entity =>
        {
            entity.ToTable("run_steps");
            entity.HasKey(s => s.Id);
            entity.Property(s => s.Id).HasColumnName("id");
            entity.Property(s => s.RunId).HasColumnName("run_id").IsRequired();
            entity.Property(s => s.StepIndex).HasColumnName("step_index").IsRequired();
            entity.Property(s => s.Name).HasColumnName("name").IsRequired().HasMaxLength(256);
            entity.Property(s => s.Action).HasColumnName("action").IsRequired().HasMaxLength(32);
            entity.Property(s => s.ActionInput).HasColumnName("action_input").HasMaxLength(8000);
            entity.Property(s => s.Status).HasColumnName("status").IsRequired().HasMaxLength(32);
            entity.Property(s => s.LogDigest).HasColumnName("log_digest").HasMaxLength(64);
            entity.Property(s => s.ArtifactDigestsJson).HasColumnName("artifact_digests").HasColumnType("jsonb");
            entity.Property(s => s.StartedAtUtc).HasColumnName("started_at_utc");
            entity.Property(s => s.CompletedAtUtc).HasColumnName("completed_at_utc");
            entity.Property(s => s.RetryCount).HasColumnName("retry_count").IsRequired();
            entity.Property(s => s.FailureKind).HasColumnName("failure_kind").HasMaxLength(32);
            entity.Property(s => s.FailureReason).HasColumnName("failure_reason").HasMaxLength(2000);
            entity.HasIndex(s => s.RunId);
            entity.HasIndex(s => new { s.RunId, s.StepIndex }).IsUnique();
        });

        modelBuilder.Entity<QueueItem>(entity =>
        {
            entity.ToTable("queue_items");
            entity.HasKey(q => q.Id);
            entity.Property(q => q.Id).HasColumnName("id");
            entity.Property(q => q.RunId).HasColumnName("run_id").IsRequired();
            entity.Property(q => q.MissionId).HasColumnName("mission_id").IsRequired();
            entity.Property(q => q.GrantId).HasColumnName("grant_id").IsRequired();
            entity.Property(q => q.Priority).HasColumnName("priority").IsRequired();
            entity.Property(q => q.Eligibility).HasColumnName("eligibility").IsRequired();
            entity.Property(q => q.EligibilityReason).HasColumnName("eligibility_reason").IsRequired().HasMaxLength(2000);
            entity.Property(q => q.Position).HasColumnName("position").IsRequired();
            entity.Property(q => q.EnqueuedAtUtc).HasColumnName("enqueued_at_utc");
            entity.HasIndex(q => q.RunId);
            entity.HasIndex(q => q.MissionId);
            entity.HasIndex(q => new { q.Priority, q.EnqueuedAtUtc });
        });

        modelBuilder.Entity<Capsule>(entity =>
        {
            entity.ToTable("capsules");
            entity.HasKey(c => c.Id);
            entity.Property(c => c.Id).HasColumnName("id");
            entity.Property(c => c.CapsuleId).HasColumnName("capsule_id").IsRequired().HasMaxLength(128);
            entity.Property(c => c.MissionId).HasColumnName("mission_id").IsRequired();
            entity.Property(c => c.RunId).HasColumnName("run_id").IsRequired();
            entity.Property(c => c.EvidenceMerkleRoot).HasColumnName("evidence_merkle_root").IsRequired().HasMaxLength(64);
            entity.Property(c => c.CapsuleDigest).HasColumnName("capsule_digest").IsRequired().HasMaxLength(64);
            entity.Property(c => c.Signature).HasColumnName("signature").IsRequired();
            entity.Property(c => c.KeyId).HasColumnName("key_id").IsRequired().HasMaxLength(64);
            entity.Property(c => c.EvidencePublicKeyBase64).HasColumnName("evidence_public_key").IsRequired();
            entity.Property(c => c.SealedAtUtc).HasColumnName("sealed_at_utc");
            entity.Property(c => c.SealedBy).HasColumnName("sealed_by").IsRequired().HasMaxLength(64);
            entity.Property(c => c.VerificationStatus).HasColumnName("verification_status").IsRequired().HasMaxLength(16);
            entity.HasIndex(c => c.CapsuleId).IsUnique();
            entity.HasIndex(c => c.MissionId);
            entity.HasIndex(c => c.RunId);
        });

        modelBuilder.Entity<EvidenceItem>(entity =>
        {
            entity.ToTable("evidence_items");
            entity.HasKey(e => e.Id);
            entity.Property(e => e.Id).HasColumnName("id");
            entity.Property(e => e.CapsuleId).HasColumnName("capsule_id");
            entity.Property(e => e.RunId).HasColumnName("run_id").IsRequired();
            entity.Property(e => e.LeafIndex).HasColumnName("leaf_index").IsRequired();
            entity.Property(e => e.Kind).HasColumnName("kind").IsRequired().HasMaxLength(32);
            entity.Property(e => e.Digest).HasColumnName("digest").IsRequired().HasMaxLength(64);
            entity.Property(e => e.ContentAddress).HasColumnName("content_address").IsRequired().HasMaxLength(64);
            entity.Property(e => e.SourceRef).HasColumnName("source_ref").HasMaxLength(512);
            entity.Property(e => e.CreatedAtUtc).HasColumnName("created_at_utc");
            entity.HasIndex(e => e.CapsuleId);
            entity.HasIndex(e => e.RunId);
        });

        modelBuilder.Entity<VerificationRecord>(entity =>
        {
            entity.ToTable("verification_records");
            entity.HasKey(v => v.Id);
            entity.Property(v => v.Id).HasColumnName("id");
            entity.Property(v => v.CapsuleId).HasColumnName("capsule_id").IsRequired();
            entity.Property(v => v.Result).HasColumnName("result").IsRequired().HasMaxLength(16);
            entity.Property(v => v.RecomputedMerkleRoot).HasColumnName("recomputed_merkle_root").IsRequired().HasMaxLength(64);
            entity.Property(v => v.SignatureValid).HasColumnName("signature_valid").IsRequired();
            entity.Property(v => v.ReplayMatches).HasColumnName("replay_matches").IsRequired();
            entity.Property(v => v.DiagnosticsJson).HasColumnName("diagnostics").HasColumnType("jsonb").IsRequired();
            entity.Property(v => v.VerifiedAtUtc).HasColumnName("verified_at_utc");
            entity.Property(v => v.VerifiedBy).HasColumnName("verified_by").IsRequired().HasMaxLength(64);
            entity.HasIndex(v => v.CapsuleId);
        });
    }
}
