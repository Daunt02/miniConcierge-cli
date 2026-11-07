using Microsoft.EntityFrameworkCore;
using MiniConcierge.Api.Models;

namespace MiniConcierge.Api.Data;

/// <summary>EF Core context for the FIX-001-S1 slice. One table: missions.</summary>
public sealed class AppDbContext : DbContext
{
    public AppDbContext(DbContextOptions<AppDbContext> options)
        : base(options)
    {
    }

    public DbSet<Mission> Missions => Set<Mission>();

    protected override void OnModelCreating(ModelBuilder modelBuilder)
    {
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
        });
    }
}
