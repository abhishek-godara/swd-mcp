using System.Diagnostics;
using System.Net;
using System.Security.AccessControl;
using System.Security.Cryptography;
using System.Security.Principal;
using System.Text;
using System.Text.Json;
using System.Text.RegularExpressions;

namespace SwdMcp.DotNetBridge;

public static class Program
{
    private static readonly JsonSerializerOptions JsonOpts = new()
    {
        WriteIndented = false,
    };

    private static string _authToken = string.Empty;

    // Defense-in-depth safety rail preventing accidental duplicate SLDWORKS launches or kills.
    // Note: run_sw_python is local-only and completely disabled in --remote-safe mode.
    private static readonly Regex[] BlockedRegexes =
    {
        new(@"Dispatch\s*\(\s*['""]SldWorks", RegexOptions.IgnoreCase | RegexOptions.Compiled),
        new(@"DispatchEx\s*\(", RegexOptions.IgnoreCase | RegexOptions.Compiled),
        new(@"\btaskkill\b", RegexOptions.IgnoreCase | RegexOptions.Compiled),
        new(@"\bStop-Process\b", RegexOptions.IgnoreCase | RegexOptions.Compiled),
        new(@"\.Kill\s*\(", RegexOptions.IgnoreCase | RegexOptions.Compiled),
    };

    private static readonly HashSet<string> AllowedLoopbackHosts = new(StringComparer.OrdinalIgnoreCase)
    {
        "127.0.0.1",
        "localhost",
        "[::1]",
        "::1",
    };

    private static string LoadOrCreateAuthToken()
    {
        string? envToken = Environment.GetEnvironmentVariable("SW_BRIDGE_AUTH_TOKEN")?.Trim();
        if (!string.IsNullOrEmpty(envToken) && envToken.Length >= 16)
        {
            return envToken;
        }
        byte[] raw = RandomNumberGenerator.GetBytes(32);
        string generated = Convert.ToBase64String(raw).TrimEnd('=').Replace('+', '-').Replace('/', '_');
        try
        {
            string dir = Path.Combine(
                Environment.GetFolderPath(Environment.SpecialFolder.UserProfile),
                ".swd_mcp");
            Directory.CreateDirectory(dir);
            string tokenPath = Path.Combine(dir, "sidecar.token");
            File.WriteAllText(tokenPath, generated, new UTF8Encoding(false));
            if (OperatingSystem.IsWindows())
            {
                var info = new FileInfo(tokenPath);
                var security = new FileSecurity();
                security.SetAccessRuleProtection(isProtected: true, preserveInheritance: false);
                var user = WindowsIdentity.GetCurrent().User;
                if (user != null)
                {
                    security.AddAccessRule(new FileSystemAccessRule(
                        user, FileSystemRights.FullControl, AccessControlType.Allow));
                }
                info.SetAccessControl(security);
            }
        }
        catch
        {
            // Token stays in memory if profile dir is read-only.
        }
        return generated;
    }

    private static bool IsLoopbackHost(string? hostHeader)
    {
        if (string.IsNullOrWhiteSpace(hostHeader)) return false;
        string trimmed = hostHeader.Trim();
        if (trimmed.StartsWith('['))
        {
            int end = trimmed.IndexOf(']');
            return end > 0 && AllowedLoopbackHosts.Contains(trimmed[..(end + 1)]);
        }
        int colon = trimmed.IndexOf(':');
        string hostOnly = colon >= 0 ? trimmed[..colon] : trimmed;
        return AllowedLoopbackHosts.Contains(hostOnly);
    }

    private static bool IsAuthorizedBearer(string? authHeader)
    {
        if (string.IsNullOrWhiteSpace(authHeader) || string.IsNullOrEmpty(_authToken)) return false;
        string trimmed = authHeader.Trim();
        if (!trimmed.StartsWith("Bearer ", StringComparison.OrdinalIgnoreCase)) return false;
        string provided = trimmed[7..].Trim();
        byte[] a = SHA256.HashData(Encoding.UTF8.GetBytes(provided));
        byte[] b = SHA256.HashData(Encoding.UTF8.GetBytes(_authToken));
        return CryptographicOperations.FixedTimeEquals(a, b);
    }

    private static async Task WriteJsonStatusAsync(HttpListenerContext ctx, int statusCode, string status, string message)
    {
        ctx.Response.StatusCode = statusCode;
        byte[] bytes = Encoding.UTF8.GetBytes(JsonSerializer.Serialize(new { status, message }, JsonOpts));
        ctx.Response.ContentType = "application/json; charset=utf-8";
        ctx.Response.Headers["X-Content-Type-Options"] = "nosniff";
        ctx.Response.Headers["Cache-Control"] = "no-store";
        ctx.Response.ContentLength64 = bytes.Length;
        await ctx.Response.OutputStream.WriteAsync(bytes);
    }

    public static async Task<int> Main(string[] args)
    {
        SolidWorksDriver.EnsurePerMonitorDpiAware();

        _authToken = LoadOrCreateAuthToken();

        string prefix = args.Length > 0 && !string.IsNullOrWhiteSpace(args[0])
            ? args[0]
            : "http://127.0.0.1:8788/";

        using var driver = new SolidWorksDriver();
        using var listener = new HttpListener();
        listener.Prefixes.Add(prefix);
        listener.Start();

        Console.WriteLine($"SwdMcp.DotNetBridge listening on {prefix} (Bearer auth + loopback/Origin guards enabled)");
        using var cts = new CancellationTokenSource();
        Console.CancelKeyPress += (_, e) =>
        {
            e.Cancel = true;
            cts.Cancel();
            listener.Stop();
        };

        // Legacy file-queue polling is disabled by default; opt in explicitly via SW_BRIDGE_ENABLE_FILE_QUEUE=1.
        bool enableFileQueue = string.Equals(
            Environment.GetEnvironmentVariable("SW_BRIDGE_ENABLE_FILE_QUEUE")?.Trim(),
            "1",
            StringComparison.Ordinal);
        if (enableFileQueue)
        {
            string queueDir = Environment.GetEnvironmentVariable("SW_BRIDGE_QUEUE_DIR")
                ?? Path.Combine(
                    Environment.GetFolderPath(Environment.SpecialFolder.UserProfile),
                    ".swd_mcp",
                    "bridge_queue");
            Directory.CreateDirectory(queueDir);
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
        }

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

            // Dispatch concurrently so /health, /dialogs, and /dialogs/respond stay responsive
            // even while a SolidWorks COM call waits on a modal dialog; COM work still serializes on _staQueue.
            _ = Task.Run(() => HandleRequestAsync(ctx, driver));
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
            foreach (var rx in BlockedRegexes)
            {
                var m = rx.Match(contentToScan);
                if (m.Success)
                    throw new InvalidOperationException($"Blocked unsafe pattern '{m.Value}' in Python script. Always use GetActiveObject('SldWorks.Application').");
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
            // 1. Block DNS rebinding (loopback Host header only)
            if (!IsLoopbackHost(ctx.Request.UserHostName))
            {
                await WriteJsonStatusAsync(ctx, 403, "blocked", "Forbidden Host header (loopback only).");
                return;
            }
            // 2. Reject browser-originated cross-site requests (CSRF / drive-by localhost RCE)
            if (!string.IsNullOrEmpty(ctx.Request.Headers["Origin"]))
            {
                await WriteJsonStatusAsync(ctx, 403, "blocked", "Browser Origin requests to local sidecar are forbidden.");
                return;
            }
            // 3. Require constant-time per-user Bearer token on every endpoint
            if (!IsAuthorizedBearer(ctx.Request.Headers["Authorization"]))
            {
                await WriteJsonStatusAsync(ctx, 401, "unauthorized", "Missing or invalid SW_BRIDGE_AUTH_TOKEN Bearer header.");
                return;
            }
            // 4. Require JSON Content-Type on POST requests
            if (ctx.Request.HttpMethod == "POST")
            {
                string ct = ctx.Request.ContentType ?? "";
                if (!ct.StartsWith("application/json", StringComparison.OrdinalIgnoreCase))
                {
                    await WriteJsonStatusAsync(ctx, 415, "blocked", "Content-Type must be application/json.");
                    return;
                }
            }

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
            else if (ctx.Request.HttpMethod == "GET" && path == "/commands")
            {
                string? q = ctx.Request.QueryString["query"];
                string? cat = ctx.Request.QueryString["category"];
                int limit = int.TryParse(ctx.Request.QueryString["limit"], out int parsedL) ? parsedL : 40;
                payload = driver.DiscoverSwCommands(q, cat, limit);
            }
            else if (ctx.Request.HttpMethod == "POST" && path == "/run-command")
            {
                using var reader = new StreamReader(ctx.Request.InputStream, Encoding.UTF8);
                string body = await reader.ReadToEndAsync();
                using var doc = JsonDocument.Parse(body);
                var root = doc.RootElement;
                int? cmdId = root.TryGetProperty("command_id", out var ciEl) && ciEl.ValueKind == JsonValueKind.Number ? ciEl.GetInt32() : null;
                string? cmdName = root.TryGetProperty("command_name", out var cnEl) && cnEl.ValueKind == JsonValueKind.String ? cnEl.GetString() : null;
                string newTitle = root.TryGetProperty("new_title", out var ntEl) && ntEl.ValueKind == JsonValueKind.String ? (ntEl.GetString() ?? "") : "";
                int? targetPid = root.TryGetProperty("target_pid", out var pidEl) && pidEl.ValueKind == JsonValueKind.Number ? pidEl.GetInt32() : null;
                payload = driver.RunSwCommand(cmdId, cmdName, newTitle, targetPid);
            }
            else if (ctx.Request.HttpMethod == "GET" && path == "/uia/pmp")
            {
                int? pid = int.TryParse(ctx.Request.QueryString["target_pid"], out int parsed) ? parsed : null;
                int maxEl = int.TryParse(ctx.Request.QueryString["max_elements"], out int parsedM) ? parsedM : 120;
                string? filter = ctx.Request.QueryString["filter"];
                long? hwnd = long.TryParse(ctx.Request.QueryString["hwnd"], out long parsedH) ? parsedH : null;
                payload = driver.GetActivePmpState(pid, maxEl, filter, hwnd);
            }
            else if (ctx.Request.HttpMethod == "POST" && path == "/uia/action")
            {
                using var reader = new StreamReader(ctx.Request.InputStream, Encoding.UTF8);
                string body = await reader.ReadToEndAsync();
                using var doc = JsonDocument.Parse(body);
                var root = doc.RootElement;
                string op = root.GetProperty("operation").GetString() ?? "click";
                string? name = root.TryGetProperty("name", out var nEl) && nEl.ValueKind == JsonValueKind.String ? nEl.GetString() : null;
                string? aid = root.TryGetProperty("automation_id", out var aEl) && aEl.ValueKind == JsonValueKind.String ? aEl.GetString() : null;
                string? ctype = root.TryGetProperty("control_type", out var ctEl) && ctEl.ValueKind == JsonValueKind.String ? ctEl.GetString() : null;
                string? val = root.TryGetProperty("value", out var vEl) && vEl.ValueKind == JsonValueKind.String ? vEl.GetString() : null;
                int? targetPid = root.TryGetProperty("target_pid", out var pidEl) && pidEl.ValueKind == JsonValueKind.Number ? pidEl.GetInt32() : null;
                int? somId = root.TryGetProperty("som_id", out var somEl) && somEl.ValueKind == JsonValueKind.Number ? somEl.GetInt32() : null;
                long? hwnd = root.TryGetProperty("hwnd", out var hEl) && hEl.ValueKind == JsonValueKind.Number ? hEl.GetInt64() : null;
                payload = driver.UiaExecuteAction(op, name, aid, ctype, val, targetPid, somId, hwnd);
            }
            else if (ctx.Request.HttpMethod == "POST" && path == "/gui/click")
            {
                using var reader = new StreamReader(ctx.Request.InputStream, Encoding.UTF8);
                string body = await reader.ReadToEndAsync();
                using var doc = JsonDocument.Parse(body);
                var root = doc.RootElement;
                int x = root.GetProperty("x").GetInt32();
                int y = root.GetProperty("y").GetInt32();
                long? hwnd = root.TryGetProperty("hwnd", out var hEl) && hEl.ValueKind == JsonValueKind.Number ? hEl.GetInt64() : null;
                int? targetPid = root.TryGetProperty("target_pid", out var pidEl) && pidEl.ValueKind == JsonValueKind.Number ? pidEl.GetInt32() : null;
                string btn = root.TryGetProperty("button", out var bEl) && bEl.ValueKind == JsonValueKind.String ? (bEl.GetString() ?? "left") : "left";
                bool dbl = root.TryGetProperty("double_click", out var dEl) && dEl.ValueKind == JsonValueKind.True;
                payload = driver.GuiClickGrounded(x, y, hwnd, targetPid, btn, dbl);
            }
            else if (ctx.Request.HttpMethod == "POST" && path == "/gui/drag")
            {
                using var reader = new StreamReader(ctx.Request.InputStream, Encoding.UTF8);
                string body = await reader.ReadToEndAsync();
                using var doc = JsonDocument.Parse(body);
                var root = doc.RootElement;
                int x1 = root.GetProperty("x1").GetInt32();
                int y1 = root.GetProperty("y1").GetInt32();
                int x2 = root.GetProperty("x2").GetInt32();
                int y2 = root.GetProperty("y2").GetInt32();
                long? hwnd = root.TryGetProperty("hwnd", out var hEl) && hEl.ValueKind == JsonValueKind.Number ? hEl.GetInt64() : null;
                int? targetPid = root.TryGetProperty("target_pid", out var pidEl) && pidEl.ValueKind == JsonValueKind.Number ? pidEl.GetInt32() : null;
                string btn = root.TryGetProperty("button", out var bEl) && bEl.ValueKind == JsonValueKind.String ? (bEl.GetString() ?? "left") : "left";
                int steps = root.TryGetProperty("steps", out var sEl) && sEl.ValueKind == JsonValueKind.Number ? sEl.GetInt32() : 10;
                payload = driver.GuiDragGrounded(x1, y1, x2, y2, hwnd, targetPid, btn, steps);
            }
            else if (ctx.Request.HttpMethod == "POST" && path == "/gui/keys")
            {
                using var reader = new StreamReader(ctx.Request.InputStream, Encoding.UTF8);
                string body = await reader.ReadToEndAsync();
                using var doc = JsonDocument.Parse(body);
                var root = doc.RootElement;
                string keys = root.GetProperty("keys").GetString() ?? "";
                long? hwnd = root.TryGetProperty("hwnd", out var hEl) && hEl.ValueKind == JsonValueKind.Number ? hEl.GetInt64() : null;
                int? targetPid = root.TryGetProperty("target_pid", out var pidEl) && pidEl.ValueKind == JsonValueKind.Number ? pidEl.GetInt32() : null;
                payload = driver.GuiSendKeys(keys, hwnd, targetPid);
            }
            else if (ctx.Request.HttpMethod == "POST" && path == "/gui/capture")
            {
                using var reader = new StreamReader(ctx.Request.InputStream, Encoding.UTF8);
                string body = await reader.ReadToEndAsync();
                using var doc = JsonDocument.Parse(body);
                var root = doc.RootElement;
                string outPath = root.GetProperty("output_path").GetString() ?? throw new InvalidOperationException("output_path required");
                long? hwnd = root.TryGetProperty("hwnd", out var hEl) && hEl.ValueKind == JsonValueKind.Number ? hEl.GetInt64() : null;
                int? targetPid = root.TryGetProperty("target_pid", out var pidEl) && pidEl.ValueKind == JsonValueKind.Number ? pidEl.GetInt32() : null;
                bool includeSom = root.TryGetProperty("include_som", out var incEl) && incEl.ValueKind == JsonValueKind.True;
                int maxElements = root.TryGetProperty("max_elements", out var maxEl) && maxEl.ValueKind == JsonValueKind.Number ? maxEl.GetInt32() : 120;
                string? filter = root.TryGetProperty("filter", out var fEl) && fEl.ValueKind == JsonValueKind.String ? fEl.GetString() : null;
                payload = driver.GuiCaptureWindow(outPath, hwnd, targetPid, includeSom, maxElements, filter);
            }
            else if (ctx.Request.HttpMethod == "GET" && path == "/geometry-catalog")
            {
                string? comp = ctx.Request.QueryString["component_name"];
                int? pid = int.TryParse(ctx.Request.QueryString["target_pid"], out int parsed) ? parsed : null;
                int maxFaces = int.TryParse(ctx.Request.QueryString["max_faces"], out int parsedF) ? parsedF : 200;
                payload = driver.GetGeometryCatalog(string.IsNullOrWhiteSpace(comp) ? null : comp, pid, maxFaces);
            }
            else if (ctx.Request.HttpMethod == "GET" && path == "/pairwise-clearances")
            {
                int? pid = int.TryParse(ctx.Request.QueryString["target_pid"], out int parsed) ? parsed : null;
                double maxDist = double.TryParse(ctx.Request.QueryString["max_distance_mm"], System.Globalization.NumberStyles.Float, System.Globalization.CultureInfo.InvariantCulture, out double parsedD) ? parsedD : 25.0;
                int maxPairs = int.TryParse(ctx.Request.QueryString["max_pairs"], out int parsedP) ? parsedP : 120;
                payload = driver.MeasurePairwiseClearances(pid, maxDist, maxPairs);
            }
            else if (ctx.Request.HttpMethod == "POST" && path == "/dof-wiggle")
            {
                using var reader = new StreamReader(ctx.Request.InputStream, Encoding.UTF8);
                string body = await reader.ReadToEndAsync();
                using var doc = JsonDocument.Parse(body);
                var root = doc.RootElement;
                string compName = root.GetProperty("component_name").GetString() ?? throw new InvalidOperationException("component_name required");
                double stepMm = root.TryGetProperty("step_mm", out var smEl) && smEl.ValueKind == JsonValueKind.Number ? smEl.GetDouble() : 0.5;
                double stepDeg = root.TryGetProperty("step_deg", out var sdEl) && sdEl.ValueKind == JsonValueKind.Number ? sdEl.GetDouble() : 2.0;
                int? targetPid = root.TryGetProperty("target_pid", out var pidEl) && pidEl.ValueKind == JsonValueKind.Number ? pidEl.GetInt32() : null;
                payload = driver.TestComponentDofWiggle(compName, stepMm, stepDeg, targetPid);
            }
            else if (ctx.Request.HttpMethod == "POST" && path == "/swap-mate-entity")
            {
                using var reader = new StreamReader(ctx.Request.InputStream, Encoding.UTF8);
                string body = await reader.ReadToEndAsync();
                using var doc = JsonDocument.Parse(body);
                var root = doc.RootElement;
                string mateName = root.GetProperty("mate_name").GetString() ?? throw new InvalidOperationException("mate_name required");
                int entityIndex = root.TryGetProperty("entity_index", out var eiEl) && eiEl.ValueKind == JsonValueKind.Number ? eiEl.GetInt32() : 0;
                string compName = root.TryGetProperty("component_name", out var cnEl) && cnEl.ValueKind == JsonValueKind.String
                    ? (cnEl.GetString() ?? "")
                    : (root.GetProperty("comp_name").GetString() ?? "");
                if (string.IsNullOrWhiteSpace(compName))
                    throw new InvalidOperationException("component_name required");
                string entityName = root.GetProperty("entity_name").GetString() ?? throw new InvalidOperationException("entity_name required");
                string entityType = root.TryGetProperty("entity_type", out var etEl) && etEl.ValueKind == JsonValueKind.String ? (etEl.GetString() ?? "FACE") : "FACE";
                int? targetPid = root.TryGetProperty("target_pid", out var pidEl) && pidEl.ValueKind == JsonValueKind.Number ? pidEl.GetInt32() : null;
                payload = driver.SwapMateEntityLive(mateName, entityIndex, compName, entityName, entityType, targetPid);
            }
            else if (ctx.Request.HttpMethod == "POST" && path == "/motion-sweep")
            {
                using var reader = new StreamReader(ctx.Request.InputStream, Encoding.UTF8);
                string body = await reader.ReadToEndAsync();
                using var doc = JsonDocument.Parse(body);
                var root = doc.RootElement;
                string driverName = root.GetProperty("driver_name").GetString() ?? throw new InvalidOperationException("driver_name required");
                double startVal = root.GetProperty("start_val").GetDouble();
                double endVal = root.GetProperty("end_val").GetDouble();
                int steps = root.TryGetProperty("steps", out var stEl) && stEl.ValueKind == JsonValueKind.Number ? stEl.GetInt32() : 5;
                string outputDir = root.TryGetProperty("output_dir", out var odEl) && odEl.ValueKind == JsonValueKind.String ? (odEl.GetString() ?? "") : "";
                bool isAngle = !root.TryGetProperty("is_angle", out var iaEl) || iaEl.ValueKind != JsonValueKind.False;
                int w = root.TryGetProperty("width_px", out var wEl) && wEl.ValueKind == JsonValueKind.Number ? wEl.GetInt32() : 1024;
                int h = root.TryGetProperty("height_px", out var hEl) && hEl.ValueKind == JsonValueKind.Number ? hEl.GetInt32() : 640;
                int? targetPid = root.TryGetProperty("target_pid", out var pidEl) && pidEl.ValueKind == JsonValueKind.Number ? pidEl.GetInt32() : null;
                payload = driver.CaptureMotionSweep(driverName, startVal, endVal, steps, outputDir, isAngle, w, h, targetPid);
            }
            else if (ctx.Request.HttpMethod == "GET" && path == "/action-names")
            {
                payload = driver.GetRegisteredActionNames();
            }
            else if (ctx.Request.HttpMethod == "POST" && path == "/snapshot")
            {
                using var reader = new StreamReader(ctx.Request.InputStream, Encoding.UTF8);
                string body = await reader.ReadToEndAsync();
                int? targetPid = null;
                if (!string.IsNullOrWhiteSpace(body))
                {
                    using var doc = JsonDocument.Parse(body);
                    if (doc.RootElement.TryGetProperty("target_pid", out var pidEl) && pidEl.ValueKind == JsonValueKind.Number)
                        targetPid = pidEl.GetInt32();
                }
                payload = driver.SnapshotAssembly(targetPid);
            }
            else if (ctx.Request.HttpMethod == "POST" && path == "/assembly-diff")
            {
                using var reader = new StreamReader(ctx.Request.InputStream, Encoding.UTF8);
                string body = await reader.ReadToEndAsync();
                double tol = 0.01;
                int? targetPid = null;
                if (!string.IsNullOrWhiteSpace(body))
                {
                    using var doc = JsonDocument.Parse(body);
                    if (doc.RootElement.TryGetProperty("pos_tol_mm", out var tEl) && tEl.ValueKind == JsonValueKind.Number)
                        tol = tEl.GetDouble();
                    if (doc.RootElement.TryGetProperty("target_pid", out var pidEl) && pidEl.ValueKind == JsonValueKind.Number)
                        targetPid = pidEl.GetInt32();
                }
                payload = driver.ComputeAssemblyDiffLive(tol, targetPid);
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
