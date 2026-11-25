using Microsoft.EntityFrameworkCore;
using MiniConcierge.Api.Data;
using MiniConcierge.Api.Endpoints;
using MiniConcierge.Api.Services;

// FIX-001-S1: first .NET vertical slice (intake -> persist -> read-back).
// R4 adds the authorization authority (miniGovern) in the API: real
// identity, durable authority records, signed grants, and the enforcement
// point at the API boundary. The API still binds to localhost only — that
// is a slice-only property, never a production design. Do not expose this
// API beyond 127.0.0.1 without a hosting decision (O5/O6, separate).
var builder = WebApplication.CreateBuilder(args);

builder.WebHost.UseUrls("http://127.0.0.1:5199");

builder.Services.AddDbContext<AppDbContext>(options =>
    options.UseNpgsql(ConnectionStringResolver.Resolve(builder.Configuration)));

// R4 authority services. GrantSigningService is a singleton: it holds the
// Ed25519 key (env/user-secrets only — see GrantSigningService). It is
// resolved eagerly at startup so a missing key fails fast with a clear
// error instead of on the first request.
builder.Services.AddSingleton<GrantSigningService>();
builder.Services.AddScoped<IAuthorizationEvaluator, AuthorizationEvaluator>();
builder.Services.AddScoped<MiniGovernService>();
builder.Services.AddScoped<AuthorizationReceiptService>();
builder.Services.AddScoped<MiniConcierge.Kernel.Contracts.IAuthorizationReceiptVerifier,
    AuthorizationReceiptService.AuthorizationReceiptVerifier>();

// R5 execution runtime (miniQueue / workers). The claim service
// revalidates grants through the frozen seam (r4-seam-1); it implements
// no evaluator logic.
builder.Services.AddScoped<MiniQueueService>();
builder.Services.AddScoped<RunClaimService>();
builder.Services.AddScoped<RunReceiptService>();

// R6 evidence verification (miniEvidence). The evidence signing service
// is a singleton: it holds the Ed25519 evidence key (env/user-secrets
// only — see EvidenceSigningService), distinct from miniGovern's
// grant-signing key. It is resolved eagerly at startup so a missing key
// fails fast with a clear error instead of on the first request.
builder.Services.AddSingleton<EvidenceSigningService>();
builder.Services.AddScoped<CapsuleService>();
builder.Services.AddScoped<EvidenceVerificationService>();
builder.Services.AddScoped<IEvidenceVerifier, EvidenceVerificationService>();
builder.Services.AddScoped<C4EvaluationService>();

var app = builder.Build();

// Fail fast when no signing key is configured (see GrantSigningService).
app.Services.GetRequiredService<GrantSigningService>();
app.Services.GetRequiredService<EvidenceSigningService>();

// Apply migrations (S1 InitialCreate + R4 authority tables + R5 run/queue tables + R6 evidence tables) at startup.
using (var scope = app.Services.CreateScope())
{
    var db = scope.ServiceProvider.GetRequiredService<AppDbContext>();
    db.Database.Migrate();

    // Ensure the baseline authority policy exists (system configuration,
    // not seed data — no principals, requests, or grants are ever seeded).
    var govern = scope.ServiceProvider.GetRequiredService<MiniGovernService>();
    await govern.GetActivePolicyAsync(CancellationToken.None);
}

// R4 session middleware: session validation on every endpoint. A request
// without a valid session gets 401 and the state is unchanged. The only
// exemption is the dev-bootstrap session creation itself.
app.Use(async (context, next) =>
{
    var isBootstrap = context.Request.Method == HttpMethods.Post
        && context.Request.Path.Equals("/api/v2/auth/sessions", StringComparison.OrdinalIgnoreCase);

    if (!isBootstrap)
    {
        var principal = await ResolveSessionPrincipalAsync(context);
        if (principal is null)
        {
            context.Response.StatusCode = StatusCodes.Status401Unauthorized;
            context.Response.ContentType = "application/json";
            await context.Response.WriteAsync("""{"error":"unauthenticated"}""");
            return;
        }

        context.Items["Principal"] = principal;
    }

    await next(context);
});

app.MapMissionEndpoints();
app.MapAuthorizationEndpoints();
app.MapQueueEndpoints();
app.MapRunEndpoints();
app.MapEvidenceEndpoints();

app.Run();

static async Task<MiniConcierge.Api.Models.Principal?> ResolveSessionPrincipalAsync(HttpContext context)
{
    var authorization = context.Request.Headers.Authorization.ToString();
    const string bearerPrefix = "Bearer ";
    if (!authorization.StartsWith(bearerPrefix, StringComparison.OrdinalIgnoreCase))
    {
        return null;
    }

    var token = authorization[bearerPrefix.Length..].Trim();
    if (string.IsNullOrWhiteSpace(token))
    {
        return null;
    }

    var govern = context.RequestServices.GetRequiredService<MiniGovernService>();
    return await govern.ResolveSessionAsync(token, context.RequestAborted);
}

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
