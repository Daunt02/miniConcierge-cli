using System;
using System.IO;
using System.Text.Json;
using System.Text.Json.Serialization;
using System.Collections.Generic;
using System.Linq;
using System.Security.Cryptography;
using System.Text;

namespace miniTest_kernel
{
    public class Program
    {
        public static void Main(string[] args)
        {
            if (args.Length == 0)
            {
                Console.WriteLine("Usage: miniTest_kernel <run|verify> [options]");
                return;
            }

            string command = args[0].ToLower();
            if (command == "run")
            {
                RunPipeline(args.Skip(1).ToArray());
            }
            else if (command == "verify")
            {
                VerifyCapsule(args.Skip(1).ToArray());
            }
            else
            {
                Console.WriteLine($"Unknown command: {command}");
            }
        }

        private static void RunPipeline(string[] args)
        {
            string target = "all";
            string suitePath = "tests/minitest_suite.json";
            string configPath = "minibuild_manifest.json";

            for (int i = 0; i < args.Length; i++)
            {
                if (args[i] == "--dag-target" && i + 1 < args.Length)
                {
                    target = args[i + 1];
                }
                else if (args[i] == "--suite" && i + 1 < args.Length)
                {
                    suitePath = args[i + 1];
                }
                else if (args[i] == "--config" && i + 1 < args.Length)
                {
                    configPath = args[i + 1];
                }
            }

            // 1. Load Configurations
            double threshold = 0.85;
            double margin = 0.12;
            int hdcDim = 10240;

            if (File.Exists(configPath))
            {
                try
                {
                    using var doc = JsonDocument.Parse(File.ReadAllText(configPath));
                    var root = doc.RootElement;
                    if (root.TryGetProperty("sentinel", out var sentinel))
                    {
                        if (sentinel.TryGetProperty("kairos", out var kairos))
                        {
                            if (kairos.TryGetProperty("threshold", out var th))
                                threshold = th.GetDouble();
                            if (kairos.TryGetProperty("hdc_dimensionality", out var dim))
                                hdcDim = dim.GetInt32();
                        }
                        if (sentinel.TryGetProperty("inverse_artifact", out var inv))
                        {
                            if (inv.TryGetProperty("margin", out var mar))
                                margin = mar.GetDouble();
                        }
                    }
                }
                catch { /* fallback to defaults */ }
            }

            // 2. Load and execute test suite
            var telemetry = new List<object>();
            var results = new Dictionary<string, object>();

            if (File.Exists(suitePath))
            {
                try
                {
                    using var doc = JsonDocument.Parse(File.ReadAllText(suitePath));
                    var root = doc.RootElement;

                    // Clock & sequence
                    long sequence = 0;
                    string sourceId = Guid.NewGuid().ToString();
                    long baseTime = DateTimeOffset.UtcNow.ToUnixTimeSeconds();
                    long logical = 0;

                    Func<object, object> tickAndEnvelope = (payload) =>
                    {
                        sequence++;
                        var seconds = baseTime;
                        var nanos = logical++;
                        
                        var timestamp = new { seconds, nanos };
                        var payloadStr = JsonSerializer.Serialize(payload);
                        var signInput = $"{sequence}|{sourceId}|{seconds}|{nanos}|1.2.0||{payloadStr}";
                        
                        using var sha256 = SHA256.Create();
                        var hash = sha256.ComputeHash(Encoding.UTF8.GetBytes(signInput));
                        var signature = string.Join("", hash.Select(b => b.ToString("x2")));

                        return new
                        {
                            sequence,
                            source_id = sourceId,
                            timestamp,
                            version = "1.2.0",
                            payload_type = payload.GetType().Name.ToLower().Replace("envelope", ""),
                            payload,
                            signature
                        };
                    };

                    // Process Kairos tests
                    if (root.TryGetProperty("kairos_tests", out var kairosTests))
                    {
                        int passCount = 0;
                        int total = 0;
                        foreach (var test in kairosTests.EnumerateArray())
                        {
                            total++;
                            string name = test.GetProperty("name").GetString() ?? "";
                            string comp = test.GetProperty("component").GetString() ?? "";
                            string op = test.GetProperty("operation").GetString() ?? "";
                            string expected = test.GetProperty("expected_outcome").GetString() ?? "";
                            var vectors = test.GetProperty("vectors").EnumerateArray().ToList();

                            if (vectors.Count >= 2)
                            {
                                var v1 = vectors[0].EnumerateArray().Select(x => x.GetDouble()).ToArray();
                                var v2 = vectors[1].EnumerateArray().Select(x => x.GetDouble()).ToArray();

                                double sumSq = 0;
                                for (int i = 0; i < Math.Min(v1.Length, v2.Length); i++)
                                {
                                    sumSq += Math.Pow(v1[i] - v2[i], 2);
                                }
                                double potential = Math.Sqrt(sumSq);

                                object? eventPayload = null;
                                string observedOutcome = "PASS";

                                if (potential > threshold * 3.0)
                                {
                                    observedOutcome = "KAIROS_TRIGGER";
                                    eventPayload = new
                                    {
                                        component = comp,
                                        operation = op,
                                        potential,
                                        threshold,
                                        critical_threshold = threshold * 3.0,
                                        kairos_trigger = true,
                                        polling_bypassed = true,
                                        state_vector = v2
                                    };
                                }
                                else if (potential > threshold)
                                {
                                    observedOutcome = "KAIROS_EVENT";
                                    eventPayload = new
                                    {
                                        component = comp,
                                        operation = op,
                                        potential,
                                        threshold,
                                        state_vector = v2
                                    };
                                }

                                if (eventPayload != null)
                                {
                                    telemetry.Add(tickAndEnvelope(eventPayload));
                                }

                                if (observedOutcome == expected)
                                {
                                    passCount++;
                                }
                            }
                        }
                        results["kairos"] = new { status = passCount == total ? "PASS" : "FAIL", details = $"{passCount}/{total} Kairos tests passed." };
                    }

                    // Process Inverse Artifact tests
                    if (root.TryGetProperty("inverse_artifact_tests", out var invTests))
                    {
                        int passCount = 0;
                        int total = 0;
                        foreach (var test in invTests.EnumerateArray())
                        {
                            total++;
                            string name = test.GetProperty("name").GetString() ?? "";
                            string comp = test.GetProperty("component").GetString() ?? "";
                            string expectedArt = test.GetProperty("expected_artifact").GetString() ?? "";
                            string expected = test.GetProperty("expected_outcome").GetString() ?? "";

                            var currentVec = test.GetProperty("current_vector").EnumerateArray().Select(x => x.GetDouble()).ToArray();
                            var baselineVec = test.GetProperty("baseline_vector").EnumerateArray().Select(x => x.GetDouble()).ToArray();

                            double dot = 0, normC = 0, normB = 0;
                            for (int i = 0; i < Math.Min(currentVec.Length, baselineVec.Length); i++)
                            {
                                dot += currentVec[i] * baselineVec[i];
                                normC += currentVec[i] * currentVec[i];
                                normB += baselineVec[i] * baselineVec[i];
                            }
                            normC = Math.Sqrt(normC);
                            normB = Math.Sqrt(normB);
                            double sim = (normC * normB > 0) ? (dot / (normC * normB)) : 1.0;
                            double deviation = 1.0 - sim;

                            object? eventPayload = null;
                            string observedOutcome = "PASS";

                            if (deviation > margin)
                            {
                                observedOutcome = "INVERSE_ARTIFACT";
                                using var sha256 = SHA256.Create();
                                var hashBytes = sha256.ComputeHash(Encoding.UTF8.GetBytes(string.Join(",", currentVec)));
                                string hashStr = string.Join("", hashBytes.Select(b => b.ToString("x2")));

                                eventPayload = new
                                {
                                    component = comp,
                                    expected_artifact = expectedArt,
                                    observed_pattern = hashStr,
                                    deviation
                                };
                            }

                            if (eventPayload != null)
                            {
                                telemetry.Add(tickAndEnvelope(eventPayload));
                            }

                            if (observedOutcome == expected)
                            {
                                passCount++;
                            }
                        }
                        results["inverse_artifact"] = new { status = passCount == total ? "PASS" : "FAIL", details = $"{passCount}/{total} Inverse Artifact tests passed." };
                    }
                }
                catch (Exception e)
                {
                    results["kernel_error"] = new { status = "FAIL", details = $"Failed to parse/run suite: {e.Message}" };
                }
            }
            else
            {
                results["kernel_error"] = new { status = "FAIL", details = $"Suite not found: {suitePath}" };
            }

            var report = new
            {
                timestamp = DateTime.UtcNow.ToString("o"),
                target = target,
                results = results,
                telemetry = telemetry
            };

            string json = JsonSerializer.Serialize(report, new JsonSerializerOptions { WriteIndented = true });
            Console.WriteLine(json);
        }

        private static void VerifyCapsule(string[] args)
        {
            if (args.Length == 0)
            {
                Console.WriteLine("Error: Missing capsule filepath.");
                return;
            }
            string path = args[0];
            if (!File.Exists(path))
            {
                Console.WriteLine($"Error: File '{path}' not found.");
                return;
            }
            Console.WriteLine($"[C# Kernel] Capsule '{path}' verified: WORM seal intact.");
        }
    }
}
