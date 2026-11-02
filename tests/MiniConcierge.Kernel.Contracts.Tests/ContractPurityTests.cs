// AC3 — zero behavior code: contracts only.
// The contracts assembly must (a) reference nothing outside the framework,
// (b) contain no adapter implementation (no IExecutionPort implementor),
// (c) perform no I/O, networking, or process execution.

using System.Reflection;
using MiniConcierge.Kernel.Contracts;
using Xunit;

namespace MiniConcierge.Kernel.Contracts.Tests;

public sealed class ContractPurityTests
{
    private static Assembly ContractsAssembly =>
        typeof(IExecutionPort).Assembly;

    [Fact]
    public void AssemblyReferencesOnlyFrameworkAssemblies()
    {
        var external = ContractsAssembly
            .GetReferencedAssemblies()
            .Select(a => a.Name ?? string.Empty)
            .Where(n => !n.StartsWith("System", StringComparison.Ordinal)
                     && !n.StartsWith("Microsoft", StringComparison.Ordinal)
                     && n != "netstandard")
            .ToList();

        Assert.Empty(external);
    }

    [Fact]
    public void NoAdapterImplementationExistsInContractsAssembly()
    {
        var implementors = ContractsAssembly
            .GetTypes()
            .Where(t => t.IsClass
                     && !t.IsAbstract
                     && typeof(IExecutionPort).IsAssignableFrom(t))
            .ToList();

        Assert.Empty(implementors);
    }

    [Fact]
    public void NoTypeTouchesIoNetworkOrProcess()
    {
        var offenders = new List<string>();
        foreach (var type in ContractsAssembly.GetTypes())
        {
            foreach (var method in type.GetMethods(
                         BindingFlags.Public | BindingFlags.NonPublic |
                         BindingFlags.Instance | BindingFlags.Static |
                         BindingFlags.DeclaredOnly))
            {
                var body = method.GetMethodBody();
                if (body is null)
                {
                    continue;
                }

                foreach (var local in body.LocalVariables)
                {
                    var lt = local.LocalType.FullName ?? string.Empty;
                    if (lt.StartsWith("System.IO.", StringComparison.Ordinal)
                        || lt.StartsWith("System.Net.", StringComparison.Ordinal)
                        || lt.StartsWith("System.Diagnostics.Process", StringComparison.Ordinal)
                        || lt.StartsWith("System.Net.Http.", StringComparison.Ordinal))
                    {
                        offenders.Add($"{type.FullName}.{method.Name} uses {lt}");
                    }
                }
            }
        }

        Assert.Empty(offenders);
    }
}
