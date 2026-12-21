using System.Diagnostics;
using System.Net;
using System.Text;
using System.Text.Json;

namespace SwCadAi.DotNetBridge;

public static class Program
{
    private static readonly JsonSerializerOptions JsonOpts = new()
    {
        WriteIndented = false,
    };

    private static readonly string[] BlockedPatterns =
    {
        "Dispatch(\"SldWorks",
        "Dispatch('SldWorks",
        "DispatchEx(",
        "taskkill",
        "Stop-Process",
    };

    public static async Task<int> Main(string[] args)
    {
        string prefix = args.Length > 0 && !string.IsNullOrWhiteSpace(args[0])
            ? args[0]
            : "http://127.0.0.1:8788/";

        using var driver = new SolidWorksDriver();
        using var listener = new HttpListener();
        listener.Prefixes.Add(prefix);
        listener.Start();

        Console.WriteLine($"SwCadAi.DotNetBridge listening on {prefix}");
        using var cts = new CancellationTokenSource();
        Console.CancelKeyPress += (_, e) =>
        {
            e.Cancel = true;
            cts.Cancel();
            listener.Stop();
        };

        string queueDir = Environment.GetEnvironmentVariable("SW_BRIDGE_QUEUE_DIR")
            ?? Path.Combine(Directory.GetCurrentDirectory(), "bridge_queue");
        try
        {
            Directory.CreateDirectory(queueDir);
        }
        catch
        {
            queueDir = Path.Combine(Path.GetTempPath(), "swd_bridge_queue");
            Directory.CreateDirectory(queueDir);
        }
        _ = Task.Run(async () =>
        {
            while (!cts.IsCancellationRequested)
            {
                try
                {
                    foreach (var reqFile in Directory.GetFiles(queueDir, "*.req.json"))
                    {
                        string respFile = reqFile.Replace(".req.json", ".resp.json");
                        string tmpFile = respFile + ".tmp";
                        try
                        {
                            string body = await File.ReadAllTextAsync(reqFile, Encoding.UTF8);
                            File.Delete(reqFile);
                            using var doc = JsonDocument.Parse(body);
                            var res = await RunPythonOnDesktopAsync(doc.RootElement);
                            await File.WriteAllTextAsync(tmpFile, JsonSerializer.Serialize(res, JsonOpts), Encoding.UTF8);
                            File.Move(tmpFile, respFile, true);
                        }
                        catch (Exception ex)
                        {
                            try { File.Delete(reqFile); } catch { }
                            await File.WriteAllTextAsync(respFile, JsonSerializer.Serialize(new { status = "error", message = ex.Message }, JsonOpts), Encoding.UTF8);
                        }
                    }
                }
                catch { }
                await Task.Delay(150);
            }
        });

        while (!cts.IsCancellationRequested)
        {
            HttpListenerContext ctx;
            try
            {
                ctx = await listener.GetContextAsync();
            }
            catch (HttpListenerException)
            {
                break;
            }
            catch (ObjectDisposedException)
            {
                break;
            }

            await HandleRequestAsync(ctx, driver);
        }

        return 0;
    }

    private static async Task<object> RunPythonOnDesktopAsync(JsonElement root)
    {
        string? scriptPath = root.TryGetProperty("script_path", out var spEl) && spEl.ValueKind == JsonValueKind.String
            ? spEl.GetString()
            : null;
        string? code = root.TryGetProperty("code", out var cEl) && cEl.ValueKind == JsonValueKind.String
            ? cEl.GetString()
            : null;
        string workingDir = root.TryGetProperty("working_dir", out var wdEl) && wdEl.ValueKind == JsonValueKind.String && !string.IsNullOrWhiteSpace(wdEl.GetString())
            ? wdEl.GetString()!
            : Directory.GetCurrentDirectory();
        int timeoutSec = root.TryGetProperty("timeout_sec", out var tEl) && tEl.ValueKind == JsonValueKind.Number
            ? Math.Clamp(tEl.GetInt32(), 5, 300)
            : 90;

        if (string.IsNullOrWhiteSpace(scriptPath) && string.IsNullOrWhiteSpace(code))
            throw new InvalidOperationException("Either script_path or code is required.");

        string? tempFile = null;
        string targetScript;
        string contentToScan;

        if (!string.IsNullOrWhiteSpace(scriptPath))
        {
            if (!File.Exists(scriptPath))
                throw new InvalidOperationException($"script_path not found: {scriptPath}");
            targetScript = scriptPath;
            contentToScan = await File.ReadAllTextAsync(scriptPath);
        }
        else
        {
            tempFile = Path.Combine(Path.GetTempPath(), $"sw_bridge_{Guid.NewGuid():N}.py");
            await File.WriteAllTextAsync(tempFile, code!, new UTF8Encoding(false));
            targetScript = tempFile;
            contentToScan = code!;
        }

        try
        {
            foreach (var bad in BlockedPatterns)
            {
                if (contentToScan.Contains(bad, StringComparison.OrdinalIgnoreCase))
                    throw new InvalidOperationException($"Blocked unsafe pattern '{bad}' in Python script. Always use GetActiveObject('SldWorks.Application').");
            }

            int swBefore = Process.GetProcessesByName("SLDWORKS").Length;
            if (swBefore != 1)
                throw new InvalidOperationException($"Expected exactly 1 SLDWORKS process, found {swBefore}.");

            var psi = new ProcessStartInfo
            {
                FileName = "python",
                Arguments = $"\"{targetScript}\"",
                WorkingDirectory = Directory.Exists(workingDir) ? workingDir : Directory.GetCurrentDirectory(),
                UseShellExecute = false,
                RedirectStandardOutput = true,
                RedirectStandardError = true,
                CreateNoWindow = true,
            };

            var swTimer = Stopwatch.StartNew();
            using var proc = Process.Start(psi) ?? throw new InvalidOperationException("Failed to start python process.");
            var stdoutTask = proc.StandardOutput.ReadToEndAsync();
            var stderrTask = proc.StandardError.ReadToEndAsync();

            using var timeoutCts = new CancellationTokenSource(TimeSpan.FromSeconds(timeoutSec));
            bool timedOut = false;
            try
            {
                await proc.WaitForExitAsync(timeoutCts.Token);
            }
            catch (OperationCanceledException)
            {
                timedOut = true;
                try { proc.Kill(entireProcessTree: true); } catch { }
            }

            string stdout = await stdoutTask;
            string stderr = await stderrTask;
            swTimer.Stop();
            int swAfter = Process.GetProcessesByName("SLDWORKS").Length;

            return new
            {
                status = (!timedOut && proc.ExitCode == 0) ? "ok" : "error",
                exit_code = timedOut ? -1 : proc.ExitCode,
                timed_out = timedOut,
                sldworks_count_before = swBefore,
                sldworks_count_after = swAfter,
                duration_ms = swTimer.ElapsedMilliseconds,
                stdout,
                stderr,
            };
        }
        finally
        {
            if (tempFile != null)
            {
                try { File.Delete(tempFile); } catch { }
            }
        }
    }

    private static async Task HandleRequestAsync(HttpListenerContext ctx, SolidWorksDriver driver)
    {
        string path = (ctx.Request.Url?.AbsolutePath ?? "/").TrimEnd('/').ToLowerInvariant();
        if (string.IsNullOrEmpty(path)) path = "/";

        try
        {
            object payload;
            if (ctx.Request.HttpMethod == "GET" && path == "/health")
            {
                payload = driver.GetHealth();
            }
            else if (ctx.Request.HttpMethod == "GET" && path == "/inspect")
            {
                int? pid = int.TryParse(ctx.Request.QueryString["target_pid"], out int parsed) ? parsed : null;
                payload = driver.InspectActive(pid);
            }
            else if (ctx.Request.HttpMethod == "GET" && path == "/inspect-mates")
            {
                int? pid = int.TryParse(ctx.Request.QueryString["target_pid"], out int parsed) ? parsed : null;
                payload = driver.InspectAssemblyMates(pid);
            }
            else if (ctx.Request.HttpMethod == "GET" && path == "/dialogs")
            {
                int? pid = int.TryParse(ctx.Request.QueryString["target_pid"], out int parsed) ? parsed : null;
                string? capDir = ctx.Request.QueryString["capture_dir"];
                payload = driver.ListDialogs(pid, string.IsNullOrWhiteSpace(capDir) ? null : capDir);
            }
            else if (ctx.Request.HttpMethod == "POST" && path == "/dialogs/respond")
            {
                using var reader = new StreamReader(ctx.Request.InputStream, Encoding.UTF8);
                string body = await reader.ReadToEndAsync();
                using var doc = JsonDocument.Parse(body);
                var root = doc.RootElement;
                long handle = root.GetProperty("handle").GetInt64();
                int? ctrlId = root.TryGetProperty("control_id", out var cidEl) && cidEl.ValueKind == JsonValueKind.Number ? cidEl.GetInt32() : null;
                string? btnLabel = root.TryGetProperty("button_label", out var blEl) && blEl.ValueKind == JsonValueKind.String ? blEl.GetString() : null;
                bool closeWin = root.TryGetProperty("close_window", out var cwEl) && cwEl.ValueKind == JsonValueKind.True;
                int? targetPid = root.TryGetProperty("target_pid", out var pidEl) && pidEl.ValueKind == JsonValueKind.Number ? pidEl.GetInt32() : null;
                payload = driver.RespondDialog(handle, ctrlId, btnLabel, closeWin, targetPid);
            }
            else if (ctx.Request.HttpMethod == "GET" && path == "/inspect-tree")
            {
                int? pid = int.TryParse(ctx.Request.QueryString["target_pid"], out int parsed) ? parsed : null;
                payload = driver.InspectAssemblyTree(pid);
            }
            else if (ctx.Request.HttpMethod == "GET" && path == "/inspect-features")
            {
                int? pid = int.TryParse(ctx.Request.QueryString["target_pid"], out int parsed) ? parsed : null;
                string? comp = ctx.Request.QueryString["component_name"];
                payload = driver.InspectComponentFeatures(string.IsNullOrWhiteSpace(comp) ? null : comp, pid);
            }
            else if (ctx.Request.HttpMethod == "GET" && path == "/inspect-sketch")
            {
                int? pid = int.TryParse(ctx.Request.QueryString["target_pid"], out int parsed) ? parsed : null;
                string? sName = ctx.Request.QueryString["sketch_name"];
                string? comp = ctx.Request.QueryString["component_name"];
                payload = driver.InspectSketchStatus(
                    string.IsNullOrWhiteSpace(sName) ? null : sName,
                    string.IsNullOrWhiteSpace(comp) ? null : comp,
                    pid);
            }
            else if (ctx.Request.HttpMethod == "GET" && path == "/addins")
            {
                payload = driver.ListInstalledAddins();
            }
            else if (ctx.Request.HttpMethod == "POST" && path == "/mate-focus")
            {
                using var reader = new StreamReader(ctx.Request.InputStream, Encoding.UTF8);
                string body = await reader.ReadToEndAsync();
                using var doc = JsonDocument.Parse(body);
                var root = doc.RootElement;
                string mateName = root.GetProperty("mate_name").GetString() ?? throw new InvalidOperationException("mate_name required");
                string outDir = root.GetProperty("output_dir").GetString() ?? throw new InvalidOperationException("output_dir required");
                int w = root.TryGetProperty("width_px", out var wEl) && wEl.ValueKind == JsonValueKind.Number ? wEl.GetInt32() : 1280;
                int h = root.TryGetProperty("height_px", out var hEl) && hEl.ValueKind == JsonValueKind.Number ? hEl.GetInt32() : 800;
                int? targetPid = root.TryGetProperty("target_pid", out var pidEl) && pidEl.ValueKind == JsonValueKind.Number ? pidEl.GetInt32() : null;
                payload = driver.CaptureMateFocus(mateName, outDir, w, h, targetPid);
            }
            else if (ctx.Request.HttpMethod == "POST" && path == "/labeled-overview")
            {
                using var reader = new StreamReader(ctx.Request.InputStream, Encoding.UTF8);
                string body = await reader.ReadToEndAsync();
                using var doc = JsonDocument.Parse(body);
                var root = doc.RootElement;
                string outDir = root.GetProperty("output_dir").GetString() ?? throw new InvalidOperationException("output_dir required");
                var views = new List<string> { "isometric", "front", "top", "right" };
                if (root.TryGetProperty("views", out var vEl) && vEl.ValueKind == JsonValueKind.Array)
                {
                    views = vEl.EnumerateArray().Select(e => e.GetString() ?? "isometric").ToList();
                }
                int w = root.TryGetProperty("width_px", out var wEl) && wEl.ValueKind == JsonValueKind.Number ? wEl.GetInt32() : 1280;
                int h = root.TryGetProperty("height_px", out var hEl) && hEl.ValueKind == JsonValueKind.Number ? hEl.GetInt32() : 800;
                bool applyColors = !root.TryGetProperty("apply_distinct_colors", out var acEl) || acEl.ValueKind != JsonValueKind.False;
                int? targetPid = root.TryGetProperty("target_pid", out var pidEl) && pidEl.ValueKind == JsonValueKind.Number ? pidEl.GetInt32() : null;
                payload = driver.CaptureLabeledOverview(outDir, views, w, h, applyColors, targetPid);
            }
            else if (ctx.Request.HttpMethod == "POST" && path == "/execute")
            {
                using var reader = new StreamReader(ctx.Request.InputStream, Encoding.UTF8);
                string body = await reader.ReadToEndAsync();
                var req = JsonSerializer.Deserialize<BridgeExecutionRequest>(body, JsonOpts)
                    ?? throw new InvalidOperationException("Invalid JSON execution request.");
                payload = driver.Execute(req);
            }
            else if (ctx.Request.HttpMethod == "POST" && path is "/execute_batch" or "/execute-batch")
            {
                using var reader = new StreamReader(ctx.Request.InputStream, Encoding.UTF8);
                string body = await reader.ReadToEndAsync();
                var req = JsonSerializer.Deserialize<BridgeBatchExecutionRequest>(body, JsonOpts)
                    ?? throw new InvalidOperationException("Invalid JSON batch execution request.");
                payload = driver.ExecuteBatch(req);
            }
            else if (ctx.Request.HttpMethod == "POST" && path is "/run-python" or "/run_python")
            {
                using var reader = new StreamReader(ctx.Request.InputStream, Encoding.UTF8);
                string body = await reader.ReadToEndAsync();
                using var doc = JsonDocument.Parse(body);
                payload = await RunPythonOnDesktopAsync(doc.RootElement);
            }
            else if (ctx.Request.HttpMethod == "POST" && path == "/visual")
            {
                using var reader = new StreamReader(ctx.Request.InputStream, Encoding.UTF8);
                string body = await reader.ReadToEndAsync();
                using var doc = JsonDocument.Parse(body);
                var root = doc.RootElement;
                string outDir = root.GetProperty("output_dir").GetString() ?? throw new InvalidOperationException("output_dir required");
                var views = new List<string> { "isometric", "front", "top", "right" };
                if (root.TryGetProperty("views", out var vEl) && vEl.ValueKind == JsonValueKind.Array)
                {
                    views = vEl.EnumerateArray().Select(e => e.GetString() ?? "isometric").ToList();
                }
                int w = root.TryGetProperty("width_px", out var wEl) ? wEl.GetInt32() : 1280;
                int h = root.TryGetProperty("height_px", out var hEl) ? hEl.GetInt32() : 800;
                double rho = root.TryGetProperty("density_kg_m3", out var rEl) ? rEl.GetDouble() : 2700.0;
                int? targetPid = root.TryGetProperty("target_pid", out var pidEl) && pidEl.ValueKind == JsonValueKind.Number
                    ? pidEl.GetInt32()
                    : null;
                payload = driver.CaptureVisual(outDir, views, w, h, rho, targetPid);
            }
            else
            {
                ctx.Response.StatusCode = 404;
                payload = new { status = "blocked", message = $"Unknown endpoint {ctx.Request.HttpMethod} {path}" };
            }

            byte[] bytes = Encoding.UTF8.GetBytes(JsonSerializer.Serialize(payload, JsonOpts));
            ctx.Response.ContentType = "application/json; charset=utf-8";
            ctx.Response.ContentLength64 = bytes.Length;
            await ctx.Response.OutputStream.WriteAsync(bytes);
        }
        catch (Exception ex)
        {
            ctx.Response.StatusCode = 400;
            byte[] errBytes = Encoding.UTF8.GetBytes(JsonSerializer.Serialize(new { status = "blocked", message = ex.Message }, JsonOpts));
            ctx.Response.ContentType = "application/json; charset=utf-8";
            ctx.Response.ContentLength64 = errBytes.Length;
            await ctx.Response.OutputStream.WriteAsync(errBytes);
        }
        finally
        {
            ctx.Response.OutputStream.Close();
        }
    }
}
