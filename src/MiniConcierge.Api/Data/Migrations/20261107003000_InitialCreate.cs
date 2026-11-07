using Microsoft.EntityFrameworkCore;
using Microsoft.EntityFrameworkCore.Infrastructure;
using Microsoft.EntityFrameworkCore.Migrations;

namespace MiniConcierge.Api.Data.Migrations;

/// <summary>
/// FIX-001-S1 initial migration: creates the single <c>missions</c> table.
/// Hand-written (the dotnet-ef CLI tool is not available in this environment);
/// applied at startup by <c>DbContext.Database.Migrate()</c>.
/// No ModelSnapshot exists in S1 — a follow-on slice that adds a second
/// migration must generate the snapshot with `dotnet ef` first.
/// </summary>
[DbContext(typeof(AppDbContext))]
[Migration("20261107003000_InitialCreate")]
public sealed partial class InitialCreate : Migration
{
    protected override void Up(MigrationBuilder migrationBuilder)
    {
        migrationBuilder.CreateTable(
            name: "missions",
            columns: table => new
            {
                id = table.Column<Guid>(type: "uuid", nullable: false),
                objective = table.Column<string>(type: "character varying(2000)", maxLength: 2000, nullable: false),
                scope = table.Column<string>(type: "character varying(8000)", maxLength: 8000, nullable: true),
                acceptance_criteria = table.Column<string>(type: "character varying(8000)", maxLength: 8000, nullable: true),
                status = table.Column<string>(type: "character varying(64)", maxLength: 64, nullable: false),
                created_at_utc = table.Column<DateTime>(type: "timestamp with time zone", nullable: false),
                updated_at_utc = table.Column<DateTime>(type: "timestamp with time zone", nullable: false),
                idempotency_key = table.Column<string>(type: "character varying(512)", maxLength: 512, nullable: true),
            },
            constraints: table =>
            {
                table.PrimaryKey("PK_missions", x => x.id);
            });

        migrationBuilder.CreateIndex(
            name: "IX_missions_idempotency_key",
            table: "missions",
            column: "idempotency_key",
            unique: true);
    }

    protected override void Down(MigrationBuilder migrationBuilder)
    {
        migrationBuilder.DropTable(name: "missions");
    }
}
