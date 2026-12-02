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
            else if (ctx.Request.HttpMethod == "POST" && path == "/execute")
            {
                using var reader = new StreamReader(ctx.Request.InputStream, Encoding.UTF8);
                string body = await reader.ReadToEndAsync();
                var req = JsonSerializer.Deserialize<BridgeExecutionRequest>(body, JsonOpts)
                    ?? throw new InvalidOperationException("Invalid JSON execution request.");
                payload = driver.Execute(req);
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
