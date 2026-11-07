using Microsoft.EntityFrameworkCore;
using MiniConcierge.Api.Data;
using MiniConcierge.Api.Endpoints;

// FIX-001-S1: first .NET vertical slice (intake -> persist -> read-back).
// SECURITY (slice-only, by explicit design): this API has NO authentication
// and binds to localhost only. That is acceptable for a local development
// slice and MUST NOT be treated as a production posture. Authorization
// (miniGovern) is a follow-on slice; do not expose this API beyond
// 127.0.0.1 without it.
var builder = WebApplication.CreateBuilder(args);

builder.WebHost.UseUrls("http://127.0.0.1:5199");

builder.Services.AddDbContext<AppDbContext>(options =>
    options.UseNpgsql(ConnectionStringResolver.Resolve(builder.Configuration)));

var app = builder.Build();

// Apply the S1 migration (creates the single `missions` table) at startup.
using (var scope = app.Services.CreateScope())
{
    var db = scope.ServiceProvider.GetRequiredService<AppDbContext>();
    db.Database.Migrate();
}

app.MapMissionEndpoints();

app.Run();

/// <summary>
/// Connection string resolution. Precedence:
/// 1. <c>MINICONCIERGE_API_CONNECTION</c> (full Npgsql connection string).
/// 2. Built from PGHOST / PGPORT / PGDATABASE / PGUSER / PGPASSWORD
///    (defaults: localhost:5432 / miniconcierge_fix001 / miniconcierge_api).
/// PGPASSWORD is REQUIRED — there is no default password, and no credential
/// is ever read from a committed file.
/// </summary>
internal static class ConnectionStringResolver
{
    public static string Resolve(IConfiguration configuration)
    {
        var full = Environment.GetEnvironmentVariable("MINICONCIERGE_API_CONNECTION")
            ?? configuration.GetConnectionString("DefaultConnection");
        if (!string.IsNullOrWhiteSpace(full))
        {
            return full;
        }

        var host = Environment.GetEnvironmentVariable("PGHOST") ?? "127.0.0.1";
        var port = Environment.GetEnvironmentVariable("PGPORT") ?? "5432";
        var database = Environment.GetEnvironmentVariable("PGDATABASE") ?? "miniconcierge_fix001";
        var user = Environment.GetEnvironmentVariable("PGUSER") ?? "miniconcierge_api";
        var password = Environment.GetEnvironmentVariable("PGPASSWORD");
        if (string.IsNullOrWhiteSpace(password))
        {
            throw new InvalidOperationException(
                "No connection string configured. Set MINICONCIERGE_API_CONNECTION " +
                "or PGPASSWORD (see src/MiniConcierge.Api/README.md).");
        }

        // Host is 127.0.0.1 (not "localhost"): on this VM "localhost" can
        // resolve to ::1 first and the connection attempt hangs until the
        // Npgsql timeout. Timeout=60 tolerates a heavily loaded VM.
        return $"Host={host};Port={port};Database={database};Username={user};Password={password};Timeout=60;Command Timeout=60";
    }
}

// Visible to WebApplicationFactory in the test project.
public partial class Program
{
}
