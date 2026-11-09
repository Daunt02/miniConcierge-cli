using Microsoft.EntityFrameworkCore;
using Microsoft.EntityFrameworkCore.Design;

namespace MiniConcierge.Api.Data;

/// <summary>
/// Design-time factory for <c>dotnet ef</c> (R4 migration tooling). The
/// minimal-API Program.cs has no CreateHostBuilder for EF to discover, so
/// this factory is how <c>dotnet ef migrations add</c> builds the model.
/// It is used ONLY at design time; the connection string here is a dummy —
/// scaffolding a migration does not connect to the database.
/// </summary>
public sealed class DesignTimeDbContextFactory : IDesignTimeDbContextFactory<AppDbContext>
{
    public AppDbContext CreateDbContext(string[] args)
    {
        var options = new DbContextOptionsBuilder<AppDbContext>()
            .UseNpgsql("Host=127.0.0.1;Port=5432;Database=design_time_unused;Username=design_time_unused;Password=design_time_unused")
            .Options;
        return new AppDbContext(options);
    }
}
