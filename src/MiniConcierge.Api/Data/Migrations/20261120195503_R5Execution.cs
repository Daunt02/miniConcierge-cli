using System;
using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace MiniConcierge.Api.Data.Migrations
{
    /// <inheritdoc />
    public partial class R5Execution : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.CreateTable(
                name: "queue_items",
                columns: table => new
                {
                    id = table.Column<Guid>(type: "uuid", nullable: false),
                    run_id = table.Column<Guid>(type: "uuid", nullable: false),
                    mission_id = table.Column<Guid>(type: "uuid", nullable: false),
                    grant_id = table.Column<Guid>(type: "uuid", nullable: false),
                    priority = table.Column<int>(type: "integer", nullable: false),
                    eligibility = table.Column<bool>(type: "boolean", nullable: false),
                    eligibility_reason = table.Column<string>(type: "character varying(2000)", maxLength: 2000, nullable: false),
                    position = table.Column<int>(type: "integer", nullable: false),
                    enqueued_at_utc = table.Column<DateTime>(type: "timestamp with time zone", nullable: false)
                },
                constraints: table =>
                {
                    table.PrimaryKey("PK_queue_items", x => x.id);
                });

            migrationBuilder.CreateTable(
                name: "run_steps",
                columns: table => new
                {
                    id = table.Column<Guid>(type: "uuid", nullable: false),
                    run_id = table.Column<Guid>(type: "uuid", nullable: false),
                    step_index = table.Column<int>(type: "integer", nullable: false),
                    name = table.Column<string>(type: "character varying(256)", maxLength: 256, nullable: false),
                    action = table.Column<string>(type: "character varying(32)", maxLength: 32, nullable: false),
                    action_input = table.Column<string>(type: "character varying(8000)", maxLength: 8000, nullable: true),
                    status = table.Column<string>(type: "character varying(32)", maxLength: 32, nullable: false),
                    log_digest = table.Column<string>(type: "character varying(64)", maxLength: 64, nullable: true),
                    artifact_digests = table.Column<string>(type: "jsonb", nullable: true),
                    started_at_utc = table.Column<DateTime>(type: "timestamp with time zone", nullable: true),
                    completed_at_utc = table.Column<DateTime>(type: "timestamp with time zone", nullable: true),
                    retry_count = table.Column<int>(type: "integer", nullable: false),
                    failure_kind = table.Column<string>(type: "character varying(32)", maxLength: 32, nullable: true),
                    failure_reason = table.Column<string>(type: "character varying(2000)", maxLength: 2000, nullable: true)
                },
                constraints: table =>
                {
                    table.PrimaryKey("PK_run_steps", x => x.id);
                });

            migrationBuilder.CreateTable(
                name: "runs",
                columns: table => new
                {
                    id = table.Column<Guid>(type: "uuid", nullable: false),
                    mission_id = table.Column<Guid>(type: "uuid", nullable: false),
                    grant_id = table.Column<Guid>(type: "uuid", nullable: false),
                    receipt_id = table.Column<string>(type: "character varying(64)", maxLength: 64, nullable: true),
                    status = table.Column<string>(type: "character varying(32)", maxLength: 32, nullable: false),
                    execution_kind = table.Column<string>(type: "character varying(16)", maxLength: 16, nullable: false, defaultValue: "LIVE"),
                    idempotency_key = table.Column<string>(type: "character varying(512)", maxLength: 512, nullable: false),
                    attempt = table.Column<int>(type: "integer", nullable: false),
                    step_index = table.Column<int>(type: "integer", nullable: false),
                    priority = table.Column<int>(type: "integer", nullable: false),
                    worker_id = table.Column<string>(type: "character varying(128)", maxLength: 128, nullable: true),
                    claim_lease_expires_at_utc = table.Column<DateTime>(type: "timestamp with time zone", nullable: true),
                    failure_record = table.Column<string>(type: "character varying(8000)", maxLength: 8000, nullable: true),
                    partial_outputs = table.Column<string>(type: "jsonb", nullable: true),
                    gate_decisions = table.Column<string>(type: "jsonb", nullable: true),
                    c4_seal_pending = table.Column<bool>(type: "boolean", nullable: false),
                    created_at_utc = table.Column<DateTime>(type: "timestamp with time zone", nullable: false),
                    started_at_utc = table.Column<DateTime>(type: "timestamp with time zone", nullable: true),
                    completed_at_utc = table.Column<DateTime>(type: "timestamp with time zone", nullable: true)
                },
                constraints: table =>
                {
                    table.PrimaryKey("PK_runs", x => x.id);
                });

            migrationBuilder.CreateIndex(
                name: "IX_queue_items_mission_id",
                table: "queue_items",
                column: "mission_id");

            migrationBuilder.CreateIndex(
                name: "IX_queue_items_priority_enqueued_at_utc",
                table: "queue_items",
                columns: new[] { "priority", "enqueued_at_utc" });

            migrationBuilder.CreateIndex(
                name: "IX_queue_items_run_id",
                table: "queue_items",
                column: "run_id");

            migrationBuilder.CreateIndex(
                name: "IX_run_steps_run_id",
                table: "run_steps",
                column: "run_id");

            migrationBuilder.CreateIndex(
                name: "IX_run_steps_run_id_step_index",
                table: "run_steps",
                columns: new[] { "run_id", "step_index" },
                unique: true);

            migrationBuilder.CreateIndex(
                name: "IX_runs_grant_id",
                table: "runs",
                column: "grant_id");

            migrationBuilder.CreateIndex(
                name: "IX_runs_idempotency_key",
                table: "runs",
                column: "idempotency_key",
                unique: true);

            migrationBuilder.CreateIndex(
                name: "IX_runs_mission_id",
                table: "runs",
                column: "mission_id");

            migrationBuilder.CreateIndex(
                name: "IX_runs_status",
                table: "runs",
                column: "status");
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.DropTable(
                name: "queue_items");

            migrationBuilder.DropTable(
                name: "run_steps");

            migrationBuilder.DropTable(
                name: "runs");
        }
    }
}
