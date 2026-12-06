using System;
using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace MiniConcierge.Api.Data.Migrations
{
    /// <inheritdoc />
    public partial class R6Evidence : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.CreateTable(
                name: "capsules",
                columns: table => new
                {
                    id = table.Column<Guid>(type: "uuid", nullable: false),
                    capsule_id = table.Column<string>(type: "character varying(128)", maxLength: 128, nullable: false),
                    mission_id = table.Column<Guid>(type: "uuid", nullable: false),
                    run_id = table.Column<Guid>(type: "uuid", nullable: false),
                    evidence_merkle_root = table.Column<string>(type: "character varying(64)", maxLength: 64, nullable: false),
                    capsule_digest = table.Column<string>(type: "character varying(64)", maxLength: 64, nullable: false),
                    signature = table.Column<string>(type: "text", nullable: false),
                    key_id = table.Column<string>(type: "character varying(64)", maxLength: 64, nullable: false),
                    evidence_public_key = table.Column<string>(type: "text", nullable: false),
                    sealed_at_utc = table.Column<DateTime>(type: "timestamp with time zone", nullable: false),
                    sealed_by = table.Column<string>(type: "character varying(64)", maxLength: 64, nullable: false),
                    verification_status = table.Column<string>(type: "character varying(16)", maxLength: 16, nullable: false)
                },
                constraints: table =>
                {
                    table.PrimaryKey("PK_capsules", x => x.id);
                });

            migrationBuilder.CreateTable(
                name: "evidence_items",
                columns: table => new
                {
                    id = table.Column<Guid>(type: "uuid", nullable: false),
                    capsule_id = table.Column<Guid>(type: "uuid", nullable: true),
                    run_id = table.Column<Guid>(type: "uuid", nullable: false),
                    leaf_index = table.Column<int>(type: "integer", nullable: false),
                    kind = table.Column<string>(type: "character varying(32)", maxLength: 32, nullable: false),
                    digest = table.Column<string>(type: "character varying(64)", maxLength: 64, nullable: false),
                    content_address = table.Column<string>(type: "character varying(64)", maxLength: 64, nullable: false),
                    source_ref = table.Column<string>(type: "character varying(512)", maxLength: 512, nullable: true),
                    created_at_utc = table.Column<DateTime>(type: "timestamp with time zone", nullable: false)
                },
                constraints: table =>
                {
                    table.PrimaryKey("PK_evidence_items", x => x.id);
                });

            migrationBuilder.CreateTable(
                name: "verification_records",
                columns: table => new
                {
                    id = table.Column<Guid>(type: "uuid", nullable: false),
                    capsule_id = table.Column<Guid>(type: "uuid", nullable: false),
                    result = table.Column<string>(type: "character varying(16)", maxLength: 16, nullable: false),
                    recomputed_merkle_root = table.Column<string>(type: "character varying(64)", maxLength: 64, nullable: false),
                    signature_valid = table.Column<bool>(type: "boolean", nullable: false),
                    replay_matches = table.Column<bool>(type: "boolean", nullable: false),
                    diagnostics = table.Column<string>(type: "jsonb", nullable: false),
                    verified_at_utc = table.Column<DateTime>(type: "timestamp with time zone", nullable: false),
                    verified_by = table.Column<string>(type: "character varying(64)", maxLength: 64, nullable: false)
                },
                constraints: table =>
                {
                    table.PrimaryKey("PK_verification_records", x => x.id);
                });

            migrationBuilder.CreateIndex(
                name: "IX_capsules_capsule_id",
                table: "capsules",
                column: "capsule_id",
                unique: true);

            migrationBuilder.CreateIndex(
                name: "IX_capsules_mission_id",
                table: "capsules",
                column: "mission_id");

            migrationBuilder.CreateIndex(
                name: "IX_capsules_run_id",
                table: "capsules",
                column: "run_id");

            migrationBuilder.CreateIndex(
                name: "IX_evidence_items_capsule_id",
                table: "evidence_items",
                column: "capsule_id");

            migrationBuilder.CreateIndex(
                name: "IX_evidence_items_run_id",
                table: "evidence_items",
                column: "run_id");

            migrationBuilder.CreateIndex(
                name: "IX_verification_records_capsule_id",
                table: "verification_records",
                column: "capsule_id");
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.DropTable(
                name: "capsules");

            migrationBuilder.DropTable(
                name: "evidence_items");

            migrationBuilder.DropTable(
                name: "verification_records");
        }
    }
}
