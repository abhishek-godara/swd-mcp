using System.Diagnostics;
using System.Runtime.InteropServices;
using System.Text;
using System.Text.Json;
using System.Text.Json.Serialization;
using System.Windows.Automation;
using SolidWorks.Interop.sldworks;
using SolidWorks.Interop.swcommands;

namespace SwCadAi.DotNetBridge;

public sealed record SwCommandEntry(
    string Name,
    int CommandId,
    string Category);

public sealed record UiaNodeDto(
    [property: JsonPropertyName("name")] string Name,
    [property: JsonPropertyName("control_type")] string ControlType,
    [property: JsonPropertyName("automation_id")] string AutomationId,
    [property: JsonPropertyName("class_name")] string ClassName,
    [property: JsonPropertyName("is_enabled")] bool IsEnabled,
    [property: JsonPropertyName("value")] string? Value,
    [property: JsonPropertyName("bounding_rect")] double[] BoundingRect,
    [property: JsonPropertyName("som_id")] int SomId = 0,
    [property: JsonPropertyName("client_rect")] int[]? ClientRect = null);

public sealed partial class SolidWorksDriver
{
    private const int GuiCoordClampMarginPx = 64;
    private static readonly IntPtr DpiAwarenessContextPerMonitorAwareV2 = new(-4);
    private static readonly object DpiInitLock = new();
    private static bool _dpiInitAttempted;
    private static string _dpiAwarenessMode = "uninitialized";
    private static readonly JsonSerializerOptions MetaJsonOpts = new() { WriteIndented = true };

    private sealed record CachedUiaNode(
        UiaNodeDto Dto,
        int[] RuntimeId,
        int CenterScreenX,
        int CenterScreenY,
        bool HasScreenCenter);

    private readonly object _uiaCacheLock = new();
    private readonly Dictionary<long, Dictionary<int, CachedUiaNode>> _uiaSomCacheByHwnd = new();

    private static readonly Lazy<List<SwCommandEntry>> AllSwCommands = new(LoadAllSwCommands);

    /// <summary>
    /// Enables Per-Monitor v2 DPI awareness once per process with safe fallback to SetProcessDPIAware.
    /// Must run before Win32 rect queries, UIA walks, captures, or grounded mouse input.
    /// </summary>
    internal static void EnsurePerMonitorDpiAware()
    {
        lock (DpiInitLock)
        {
            if (_dpiInitAttempted) return;
            _dpiInitAttempted = true;

            try
            {
                if (SetProcessDpiAwarenessContext(DpiAwarenessContextPerMonitorAwareV2))
                {
                    _dpiAwarenessMode = "per_monitor_v2";
                    return;
                }
                int lastErr = Marshal.GetLastWin32Error();
                if (lastErr == 5 /* ERROR_ACCESS_DENIED: already locked by manifest/host */)
                {
                    _dpiAwarenessMode = "already_set";
                    return;
                }
            }
            catch (EntryPointNotFoundException) { }
            catch (DllNotFoundException) { }

            try
            {
                _dpiAwarenessMode = SetProcessDPIAware() ? "system_dpi_aware_fallback" : "already_set_or_denied";
            }
            catch (EntryPointNotFoundException)
            {
                _dpiAwarenessMode = "unsupported";
            }
            catch (DllNotFoundException)
            {
                _dpiAwarenessMode = "unsupported";
            }
        }
    }

    internal static double GetWindowDpiScale(IntPtr hwnd, out int dpi)
    {
        EnsurePerMonitorDpiAware();
        dpi = DialogWatchdog.QueryWindowDpi(hwnd);
        return Math.Round(dpi / 96.0, 4);
    }

    private static List<SwCommandEntry> LoadAllSwCommands()
    {
        var list = new List<SwCommandEntry>();
        try
        {
            var enumType = typeof(swCommands_e);
            foreach (string name in Enum.GetNames(enumType))
            {
                if (Enum.TryParse(enumType, name, out object? val) && val is not null)
                {
                    int id = Convert.ToInt32(val);
                    string cat = InferCommandCategory(name);
                    list.Add(new SwCommandEntry(name, id, cat));
                }
            }
            list.Sort((a, b) => string.Compare(a.Name, b.Name, StringComparison.OrdinalIgnoreCase));
        }
        catch { /* leave empty if interop assembly unavailable */ }
        return list;
    }

    private static string InferCommandCategory(string name)
    {
        string lower = name.ToLowerInvariant();
        if (lower.Contains("sketch") || lower.Contains("spline") || lower.Contains("contour")) return "sketch";
        if (lower.Contains("mate") || lower.Contains("assembly") || lower.Contains("component") || lower.Contains("explode")) return "assembly";
        if (lower.Contains("drawing") || lower.Contains("sheet") || lower.Contains("balloon") || lower.Contains("bom") || lower.Contains("sectionview")) return "drawing";
        if (lower.Contains("weld") || lower.Contains("structural")) return "weldments";
        if (lower.Contains("sheetmetal") || lower.Contains("flange") || lower.Contains("hem") || lower.Contains("bend")) return "sheet_metal";
        if (lower.Contains("surface") || lower.Contains("knit") || lower.Contains("loft") || lower.Contains("sweep")) return "surfaces";
        if (lower.Contains("view") || lower.Contains("zoom") || lower.Contains("rotate") || lower.Contains("hide") || lower.Contains("show")) return "view";
        if (lower.Contains("save") || lower.Contains("open") || lower.Contains("export") || lower.Contains("import") || lower.Contains("print")) return "file";
        if (lower.Contains("sim") || lower.Contains("motion") || lower.Contains("mass") || lower.Contains("measure") || lower.Contains("interference")) return "analysis";
        if (lower.Contains("extrude") || lower.Contains("revolve") || lower.Contains("fillet") || lower.Contains("chamfer") || lower.Contains("hole") || lower.Contains("pattern") || lower.Contains("mirror") || lower.Contains("shell") || lower.Contains("draft") || lower.Contains("rib")) return "features";
        return "general";
    }

    public Dictionary<string, object?> DiscoverSwCommands(string? query = null, string? category = null, int limit = 40)
    {
        var all = AllSwCommands.Value;
        string q = (query ?? "").Trim().ToLowerInvariant();
        string cat = (category ?? "").Trim().ToLowerInvariant();
        int cap = Math.Clamp(limit, 1, 250);

        IEnumerable<SwCommandEntry> filtered = all;
        if (!string.IsNullOrEmpty(cat))
            filtered = filtered.Where(c => string.Equals(c.Category, cat, StringComparison.OrdinalIgnoreCase));

        if (!string.IsNullOrEmpty(q))
        {
            var tokens = q.Split(new[] { ' ', '_', '-', '.' }, StringSplitOptions.RemoveEmptyEntries);
            filtered = filtered
                .Select(c =>
                {
                    string nl = c.Name.ToLowerInvariant();
                    int score = 0;
                    if (nl == q) score += 100;
                    else if (nl.Contains(q, StringComparison.Ordinal)) score += 40;
                    foreach (var t in tokens)
                    {
                        if (nl.Contains(t, StringComparison.Ordinal)) score += 10;
                        if (c.Category.Contains(t, StringComparison.OrdinalIgnoreCase)) score += 4;
                    }
                    return (c, score);
                })
                .Where(x => x.score > 0)
                .OrderByDescending(x => x.score)
                .ThenBy(x => x.c.Name, StringComparer.OrdinalIgnoreCase)
                .Select(x => x.c);
        }

        var matches = filtered.Take(cap).Select(c => new Dictionary<string, object?>
        {
            ["name"] = c.Name,
            ["command_id"] = c.CommandId,
            ["category"] = c.Category,
        }).ToList();

        return new()
        {
            ["status"] = "ok",
            ["total_reflected_commands"] = all.Count,
            ["query"] = query ?? "",
            ["category"] = category ?? "",
            ["match_count"] = matches.Count,
            ["matches"] = matches,
        };
    }

    public Dictionary<string, object?> RunSwCommand(int? commandId, string? commandName = null, string newTitle = "", int? targetPid = null)
        => _staQueue.Invoke(() => RunSwCommandOnSta(commandId, commandName, newTitle, targetPid));

    private Dictionary<string, object?> RunSwCommandOnSta(int? commandId, string? commandName, string newTitle, int? targetPid)
    {
        var (swApp, status, _, err) = EnsureConnected(targetPid, autoLaunch: false);
        if (swApp is null)
            return new() { ["status"] = status, ["message"] = err };

        int resolvedId = commandId ?? 0;
        string resolvedName = commandName ?? "";
        if (resolvedId <= 0 && !string.IsNullOrWhiteSpace(commandName))
        {
            var exact = AllSwCommands.Value.FirstOrDefault(c =>
                string.Equals(c.Name, commandName, StringComparison.OrdinalIgnoreCase) ||
                string.Equals(c.Name, $"swCommands_{commandName}", StringComparison.OrdinalIgnoreCase));
            if (exact is null)
                return new()
                {
                    ["status"] = "blocked",
                    ["message"] = $"Unknown swCommands_e name '{commandName}'. Call GET /commands?query=... first.",
                };
            resolvedId = exact.CommandId;
            resolvedName = exact.Name;
        }
        else if (resolvedId > 0 && string.IsNullOrEmpty(resolvedName))
        {
            resolvedName = AllSwCommands.Value.FirstOrDefault(c => c.CommandId == resolvedId)?.Name ?? resolvedId.ToString();
        }

        if (resolvedId <= 0)
            return new() { ["status"] = "blocked", ["message"] = "Either positive command_id or valid command_name is required." };

        bool ok = swApp.RunCommand(resolvedId, newTitle ?? "");
        var dialogs = _watchdog.ScanSolidWorksDialogs(autoDismiss: false, targetPid: _boundPid, includeDetails: true);
        return new()
        {
            ["status"] = ok ? "ok" : "blocked",
            ["command_id"] = resolvedId,
            ["command_name"] = resolvedName,
            ["new_title"] = newTitle ?? "",
            ["ok"] = ok,
            ["dialogs_detected"] = dialogs,
            ["message"] = ok
                ? $"Executed swApp.RunCommand({resolvedName} = {resolvedId})."
                : $"swApp.RunCommand({resolvedName} = {resolvedId}) returned false.",
        };
    }

    // --- Real Windows UI Automation (PID-locked to SolidWorks) ---

    public Dictionary<string, object?> GetActivePmpState(
        int? targetPid = null,
        int maxElements = 120,
        string? filterText = null,
        long? hwnd = null)
    {
        EnsurePerMonitorDpiAware();
        var (h, pid, err) = ResolveOwnedHwnd(hwnd, targetPid);
        if (h == IntPtr.Zero)
            return new() { ["status"] = "unavailable", ["available"] = false, ["message"] = err };

        DialogWatchdog.TryGetWindowBounds(
            h,
            out int[] windowRect,
            out int[] clientRect,
            out int[] clientOffsetXy,
            out int[] clientScreenOrigin,
            out int dpi,
            out double dpiScale);

        if (!TryCollectUiaSnapshot(
                h,
                maxElements,
                filterText,
                clientScreenOrigin[0],
                clientScreenOrigin[1],
                out var nodes,
                out string title,
                out string uiaErr))
        {
            return new()
            {
                ["status"] = uiaErr.StartsWith("AutomationElement.FromHandle", StringComparison.Ordinal) ? "unavailable" : "blocked",
                ["available"] = false,
                ["hwnd"] = h.ToInt64(),
                ["pid"] = pid,
                ["dpi"] = dpi,
                ["dpi_scale"] = dpiScale,
                ["dpi_awareness"] = _dpiAwarenessMode,
                ["window_rect"] = windowRect,
                ["client_rect"] = clientRect,
                ["client_origin_screen"] = clientScreenOrigin,
                ["client_offset_xy"] = clientOffsetXy,
                ["message"] = uiaErr,
            };
        }

        return new()
        {
            ["status"] = "ok",
            ["available"] = true,
            ["hwnd"] = h.ToInt64(),
            ["pid"] = pid,
            ["title"] = title,
            ["dpi"] = dpi,
            ["dpi_scale"] = dpiScale,
            ["dpi_awareness"] = _dpiAwarenessMode,
            ["window_rect"] = windowRect,
            ["client_rect"] = clientRect,
            ["client_origin_screen"] = clientScreenOrigin,
            ["client_offset_xy"] = clientOffsetXy,
            ["element_count"] = nodes.Count,
            ["elements"] = nodes,
            ["message"] = $"Collected {nodes.Count} visible UIA element(s) from SolidWorks HWND {h.ToInt64()} (dpi={dpi}, scale={dpiScale:0.##}).",
        };
    }

    private bool TryCollectUiaSnapshot(
        IntPtr hwnd,
        int maxElements,
        string? filterText,
        int clientOriginX,
        int clientOriginY,
        out List<UiaNodeDto> nodes,
        out string title,
        out string error)
    {
        nodes = new List<UiaNodeDto>();
        title = "";
        error = "";

        try
        {
            var root = AutomationElement.FromHandle(hwnd);
            if (root is null)
            {
                error = "AutomationElement.FromHandle returned null.";
                return false;
            }

            title = root.Current.Name ?? "";
            string filter = (filterText ?? "").Trim().ToLowerInvariant();
            int cap = Math.Clamp(maxElements, 1, 500);
            var cache = new Dictionary<int, CachedUiaNode>();
            var stack = new Stack<(AutomationElement El, int Depth)>();
            stack.Push((root, 0));

            while (stack.Count > 0 && nodes.Count < cap)
            {
                var (el, depth) = stack.Pop();
                if (depth > 8) continue;

                try
                {
                    var cur = el.Current;
                    if (!cur.IsOffscreen)
                    {
                        string name = cur.Name ?? "";
                        string ctype = cur.ControlType?.ProgrammaticName?.Replace("ControlType.", "") ?? "";
                        string aid = cur.AutomationId ?? "";
                        string cls = cur.ClassName ?? "";
                        bool isInteractive = ctype is "Button" or "Edit" or "CheckBox" or "RadioButton" or "ComboBox" or "ListItem" or "TreeItem" or "TabItem" or "Slider" or "Spinner" or "MenuItem" or "Text" or "Hyperlink" or "SplitButton";

                        if (isInteractive && (name.Length > 0 || aid.Length > 0 || ctype is "Edit" or "ComboBox"))
                        {
                            if (string.IsNullOrEmpty(filter) ||
                                name.ToLowerInvariant().Contains(filter, StringComparison.Ordinal) ||
                                aid.ToLowerInvariant().Contains(filter, StringComparison.Ordinal) ||
                                ctype.ToLowerInvariant().Contains(filter, StringComparison.Ordinal))
                            {
                                string? val = TryReadUiaValue(el);
                                var r = cur.BoundingRectangle;
                                bool hasRect = IsValidUiaRect(r);
                                double[] screenRect = hasRect
                                    ? new[] { Math.Round(r.Left, 1), Math.Round(r.Top, 1), Math.Round(r.Width, 1), Math.Round(r.Height, 1) }
                                    : Array.Empty<double>();
                                int[] elClientRect = hasRect
                                    ? new[]
                                    {
                                        (int)Math.Round(r.Left - clientOriginX),
                                        (int)Math.Round(r.Top - clientOriginY),
                                        (int)Math.Round(r.Width),
                                        (int)Math.Round(r.Height),
                                    }
                                    : Array.Empty<int>();

                                int somId = nodes.Count + 1;
                                var dto = new UiaNodeDto(name, ctype, aid, cls, cur.IsEnabled, val, screenRect, somId, elClientRect);
                                nodes.Add(dto);

                                int[] runtimeId;
                                try { runtimeId = el.GetRuntimeId() ?? Array.Empty<int>(); }
                                catch { runtimeId = Array.Empty<int>(); }

                                int cx = hasRect ? (int)Math.Round(r.Left + r.Width / 2.0) : 0;
                                int cy = hasRect ? (int)Math.Round(r.Top + r.Height / 2.0) : 0;
                                cache[somId] = new CachedUiaNode(dto, runtimeId, cx, cy, hasRect);
                            }
                        }
                    }

                    var children = el.FindAll(TreeScope.Children, Condition.TrueCondition);
                    for (int i = children.Count - 1; i >= 0; i--)
                    {
                        stack.Push((children[i], depth + 1));
                    }
                }
                catch { /* transient UIA element disappeared */ }
            }

            lock (_uiaCacheLock)
            {
                _uiaSomCacheByHwnd[hwnd.ToInt64()] = cache;
            }
            return true;
        }
        catch (Exception ex)
        {
            error = $"UIA walk failed: {ex.Message}";
            return false;
        }
    }

    public Dictionary<string, object?> UiaExecuteAction(
        string operation,
        string? name = null,
        string? automationId = null,
        string? controlType = null,
        string? value = null,
        int? targetPid = null,
        int? somId = null,
        long? hwnd = null)
    {
        EnsurePerMonitorDpiAware();
        var (h, pid, err) = ResolveOwnedHwnd(hwnd, targetPid);
        if (h == IntPtr.Zero)
            return new() { ["status"] = "blocked", ["message"] = err };

        DialogWatchdog.TryGetWindowBounds(
            h,
            out int[] windowRect,
            out _,
            out _,
            out int[] clientScreenOrigin,
            out int dpi,
            out double dpiScale);

        string op = (operation ?? "").Trim().ToLowerInvariant();
        if (string.IsNullOrEmpty(op))
            return new() { ["status"] = "blocked", ["hwnd"] = h.ToInt64(), ["message"] = "operation is required." };

        try
        {
            var root = AutomationElement.FromHandle(h);
            if (root is null)
                return new() { ["status"] = "blocked", ["hwnd"] = h.ToInt64(), ["message"] = "Could not attach UIA root to SolidWorks window." };

            AutomationElement? target;
            CachedUiaNode? cachedNode = null;
            if (somId.HasValue)
            {
                if (somId.Value <= 0)
                    return new() { ["status"] = "blocked", ["hwnd"] = h.ToInt64(), ["message"] = $"Invalid som_id {somId.Value}; som_id is 1-based." };

                int cachedCount = 0;
                lock (_uiaCacheLock)
                {
                    if (_uiaSomCacheByHwnd.TryGetValue(h.ToInt64(), out var map))
                    {
                        cachedCount = map.Count;
                        map.TryGetValue(somId.Value, out cachedNode);
                    }
                }

                if (cachedNode is null)
                {
                    return new()
                    {
                        ["status"] = "blocked",
                        ["hwnd"] = h.ToInt64(),
                        ["som_id"] = somId.Value,
                        ["message"] = $"No cached SoM element {somId.Value} for HWND {h.ToInt64()} (cached_count={cachedCount}). Call get_active_pmp_state or gui_capture_window(include_som=true) first.",
                    };
                }

                target = FindUiaElementByCache(root, cachedNode);
                if (target is null && op is "click" or "invoke" or "double_click" or "right_click"
                    && TryGetSafeCachedScreenCenter(cachedNode, windowRect, clientScreenOrigin, out int fallbackX, out int fallbackY))
                {
                    SetForegroundWindow(h);
                    Thread.Sleep(40);
                    bool rightBtn = op == "right_click";
                    bool dblClick = op == "double_click";
                    SendMouseClickScreen(fallbackX, fallbackY, rightButton: rightBtn, doubleClick: dblClick);
                    return new()
                    {
                        ["status"] = "ok",
                        ["operation"] = op,
                        ["hwnd"] = h.ToInt64(),
                        ["pid"] = pid,
                        ["som_id"] = somId.Value,
                        ["name"] = cachedNode.Dto.Name,
                        ["via"] = "CachedSomBoundsClick",
                        ["x"] = fallbackX,
                        ["y"] = fallbackY,
                        ["dpi"] = dpi,
                        ["dpi_scale"] = dpiScale,
                    };
                }

                if (target is null)
                {
                    return new()
                    {
                        ["status"] = "blocked",
                        ["hwnd"] = h.ToInt64(),
                        ["som_id"] = somId.Value,
                        ["message"] = $"Cached SoM element {somId.Value} ('{cachedNode.Dto.Name}') is no longer available in HWND {h.ToInt64()}. Refresh the snapshot.",
                    };
                }
            }
            else
            {
                target = FindUiaElement(root, name, automationId, controlType);
                if (target is null)
                    return new()
                    {
                        ["status"] = "blocked",
                        ["hwnd"] = h.ToInt64(),
                        ["message"] = $"No UIA element matched name='{name}', automation_id='{automationId}', control_type='{controlType}'.",
                    };
            }

            string targetName = "";
            try { targetName = target.Current.Name ?? ""; } catch { targetName = cachedNode?.Dto.Name ?? ""; }

            Dictionary<string, object?> MakeOk(string via)
            {
                var res = new Dictionary<string, object?>
                {
                    ["status"] = "ok",
                    ["operation"] = op,
                    ["hwnd"] = h.ToInt64(),
                    ["pid"] = pid,
                    ["name"] = targetName,
                    ["via"] = via,
                    ["dpi"] = dpi,
                    ["dpi_scale"] = dpiScale,
                };
                if (somId.HasValue) res["som_id"] = somId.Value;
                return res;
            }

            switch (op)
            {
                case "click":
                case "invoke":
                {
                    if (target.TryGetCurrentPattern(InvokePattern.Pattern, out object invObj) && invObj is InvokePattern inv)
                    {
                        inv.Invoke();
                        return MakeOk("InvokePattern");
                    }
                    if (target.TryGetCurrentPattern(SelectionItemPattern.Pattern, out object selObj) && selObj is SelectionItemPattern sel)
                    {
                        sel.Select();
                        return MakeOk("SelectionItemPattern");
                    }
                    if (target.TryGetCurrentPattern(TogglePattern.Pattern, out object togObj) && togObj is TogglePattern tog)
                    {
                        tog.Toggle();
                        return MakeOk("TogglePattern");
                    }
                    if (TryGetElementScreenCenter(target, out int sx, out int sy))
                    {
                        SetForegroundWindow(h);
                        Thread.Sleep(40);
                        SendMouseClickScreen(sx, sy, rightButton: false, doubleClick: false);
                        var res = MakeOk("BoundingRectClick");
                        res["x"] = sx;
                        res["y"] = sy;
                        return res;
                    }
                    return new() { ["status"] = "blocked", ["hwnd"] = h.ToInt64(), ["message"] = $"Element '{targetName}' supports neither Invoke/Select/Toggle nor clickable bounds." };
                }

                case "double_click":
                case "right_click":
                {
                    if (!TryGetElementScreenCenter(target, out int sx, out int sy))
                    {
                        if (cachedNode is null || !TryGetSafeCachedScreenCenter(cachedNode, windowRect, clientScreenOrigin, out sx, out sy))
                            return new() { ["status"] = "blocked", ["hwnd"] = h.ToInt64(), ["message"] = $"Element '{targetName}' has no clickable bounding rectangle." };
                    }
                    SetForegroundWindow(h);
                    Thread.Sleep(40);
                    SendMouseClickScreen(sx, sy, rightButton: op == "right_click", doubleClick: op == "double_click");
                    var res = MakeOk(op == "right_click" ? "BoundingRectRightClick" : "BoundingRectDoubleClick");
                    res["x"] = sx;
                    res["y"] = sy;
                    return res;
                }

                case "focus":
                {
                    SetForegroundWindow(h);
                    Thread.Sleep(20);
                    target.SetFocus();
                    return MakeOk("SetFocus");
                }

                case "set_value":
                {
                    if (target.TryGetCurrentPattern(ValuePattern.Pattern, out object vpObj) && vpObj is ValuePattern vp)
                    {
                        vp.SetValue(value ?? "");
                        var res = MakeOk("ValuePattern");
                        res["value"] = value ?? "";
                        return res;
                    }
                    SetForegroundWindow(h);
                    Thread.Sleep(20);
                    target.SetFocus();
                    SendUnicodeText(value ?? "");
                    var resFallback = MakeOk("SetFocus+SendInput");
                    resFallback["value"] = value ?? "";
                    return resFallback;
                }

                case "toggle":
                {
                    if (target.TryGetCurrentPattern(TogglePattern.Pattern, out object togObj) && togObj is TogglePattern tog)
                    {
                        tog.Toggle();
                        var res = MakeOk("TogglePattern");
                        res["toggle_state"] = tog.Current.ToggleState.ToString();
                        return res;
                    }
                    return new() { ["status"] = "blocked", ["hwnd"] = h.ToInt64(), ["message"] = $"Element '{targetName}' does not support TogglePattern." };
                }

                case "select":
                {
                    if (target.TryGetCurrentPattern(SelectionItemPattern.Pattern, out object selObj) && selObj is SelectionItemPattern sel)
                    {
                        sel.Select();
                        return MakeOk("SelectionItemPattern");
                    }
                    return new() { ["status"] = "blocked", ["hwnd"] = h.ToInt64(), ["message"] = $"Element '{targetName}' does not support SelectionItemPattern." };
                }

                case "expand":
                {
                    if (target.TryGetCurrentPattern(ExpandCollapsePattern.Pattern, out object ecObj) && ecObj is ExpandCollapsePattern ec)
                    {
                        ec.Expand();
                        return MakeOk("ExpandCollapsePattern");
                    }
                    return new() { ["status"] = "blocked", ["hwnd"] = h.ToInt64(), ["message"] = $"Element '{targetName}' does not support ExpandCollapsePattern." };
                }

                default:
                    return new() { ["status"] = "blocked", ["hwnd"] = h.ToInt64(), ["message"] = $"Unsupported UIA operation '{operation}'. Use click, invoke, double_click, right_click, focus, set_value, toggle, select, or expand." };
            }
        }
        catch (Exception ex)
        {
            return new() { ["status"] = "blocked", ["hwnd"] = h.ToInt64(), ["message"] = $"UIA action '{operation}' failed: {ex.Message}" };
        }
    }

    private static bool IsValidUiaRect(System.Windows.Rect r)
        => !double.IsInfinity(r.Left) && !double.IsInfinity(r.Top)
           && !double.IsInfinity(r.Width) && !double.IsInfinity(r.Height)
           && !double.IsNaN(r.Left) && !double.IsNaN(r.Top)
           && !double.IsNaN(r.Width) && !double.IsNaN(r.Height)
           && r.Width > 0 && r.Height > 0;

    private static bool TryGetElementScreenCenter(AutomationElement el, out int sx, out int sy)
    {
        sx = 0;
        sy = 0;
        try
        {
            var r = el.Current.BoundingRectangle;
            if (!IsValidUiaRect(r)) return false;
            sx = (int)Math.Round(r.Left + r.Width / 2.0);
            sy = (int)Math.Round(r.Top + r.Height / 2.0);
            return true;
        }
        catch
        {
            return false;
        }
    }

    private static bool TryGetSafeCachedScreenCenter(
        CachedUiaNode cached,
        int[] windowRect,
        int[] clientScreenOrigin,
        out int sx,
        out int sy)
    {
        sx = 0;
        sy = 0;
        if (!cached.HasScreenCenter) return false;

        if (cached.Dto.ClientRect is { Length: 4 } cr && cr[2] > 0 && cr[3] > 0)
        {
            sx = clientScreenOrigin[0] + cr[0] + cr[2] / 2;
            sy = clientScreenOrigin[1] + cr[1] + cr[3] / 2;
        }
        else
        {
            sx = cached.CenterScreenX;
            sy = cached.CenterScreenY;
        }

        if (windowRect.Length == 4 && windowRect[2] > 0 && windowRect[3] > 0)
        {
            return sx >= windowRect[0] && sx < windowRect[0] + windowRect[2]
                && sy >= windowRect[1] && sy < windowRect[1] + windowRect[3];
        }
        return true;
    }

    private static AutomationElement? FindUiaElementByCache(AutomationElement root, CachedUiaNode cached)
    {
        if (cached.RuntimeId.Length > 0)
        {
            try
            {
                var byRid = root.FindFirst(
                    TreeScope.Descendants,
                    new PropertyCondition(AutomationElement.RuntimeIdProperty, cached.RuntimeId));
                if (byRid is not null)
                    return byRid;
            }
            catch { /* provider may reject RuntimeIdProperty in FindFirst */ }
        }

        var cond = BuildUiaCondition(cached.Dto.Name, cached.Dto.AutomationId, cached.Dto.ControlType);
        if (cond is null) return null;
        try
        {
            var matches = root.FindAll(TreeScope.Descendants, cond);
            if (matches.Count == 0) return null;
            if (matches.Count == 1 || !cached.HasScreenCenter) return matches[0];

            AutomationElement? best = null;
            double bestDistSq = double.MaxValue;
            foreach (AutomationElement candidate in matches)
            {
                if (!TryGetElementScreenCenter(candidate, out int cx, out int cy)) continue;
                double dx = cx - cached.CenterScreenX;
                double dy = cy - cached.CenterScreenY;
                double dSq = dx * dx + dy * dy;
                if (dSq < bestDistSq)
                {
                    bestDistSq = dSq;
                    best = candidate;
                }
            }
            return best ?? matches[0];
        }
        catch
        {
            return null;
        }
    }

    private static string? TryReadUiaValue(AutomationElement el)
    {
        try
        {
            if (el.TryGetCurrentPattern(ValuePattern.Pattern, out object vpObj) && vpObj is ValuePattern vp)
                return vp.Current.Value;
            if (el.TryGetCurrentPattern(TogglePattern.Pattern, out object tpObj) && tpObj is TogglePattern tp)
                return tp.Current.ToggleState.ToString();
            if (el.TryGetCurrentPattern(RangeValuePattern.Pattern, out object rvObj) && rvObj is RangeValuePattern rv)
                return rv.Current.Value.ToString();
        }
        catch { }
        return null;
    }

    private static Condition? BuildUiaCondition(string? name, string? automationId, string? controlType)
    {
        var conditions = new List<Condition>();
        if (!string.IsNullOrWhiteSpace(name))
            conditions.Add(new PropertyCondition(AutomationElement.NameProperty, name, PropertyConditionFlags.IgnoreCase));
        if (!string.IsNullOrWhiteSpace(automationId))
            conditions.Add(new PropertyCondition(AutomationElement.AutomationIdProperty, automationId));
        if (!string.IsNullOrWhiteSpace(controlType))
        {
            var ct = controlType.Trim().ToLowerInvariant() switch
            {
                "button" => ControlType.Button,
                "edit" or "textbox" => ControlType.Edit,
                "checkbox" => ControlType.CheckBox,
                "radiobutton" => ControlType.RadioButton,
                "combobox" => ControlType.ComboBox,
                "listitem" => ControlType.ListItem,
                "treeitem" => ControlType.TreeItem,
                "tabitem" => ControlType.TabItem,
                "slider" => ControlType.Slider,
                "spinner" => ControlType.Spinner,
                "menuitem" => ControlType.MenuItem,
                "text" => ControlType.Text,
                "hyperlink" => ControlType.Hyperlink,
                "splitbutton" => ControlType.SplitButton,
                _ => null,
            };
            if (ct is not null) conditions.Add(new PropertyCondition(AutomationElement.ControlTypeProperty, ct));
        }
        if (conditions.Count == 0) return null;
        return conditions.Count == 1 ? conditions[0] : new AndCondition(conditions.ToArray());
    }

    private static AutomationElement? FindUiaElement(AutomationElement root, string? name, string? automationId, string? controlType)
    {
        var cond = BuildUiaCondition(name, automationId, controlType);
        return cond is null ? null : root.FindFirst(TreeScope.Descendants, cond);
    }

    // --- Real HWND-Locked Win32 Last-Resort GUI Layer ---

    private (IntPtr Hwnd, int Pid, string Error) ResolveOwnedHwnd(long? explicitHwnd, int? targetPid)
    {
        var runningPids = DialogWatchdog.GetRunningSldWorksPids();
        if (runningPids.Count == 0)
            return (IntPtr.Zero, 0, "SLDWORKS.exe is not running.");

        int expectedPid = targetPid ?? _boundPid ?? (runningPids.Count == 1 ? runningPids[0] : 0);
        if (expectedPid <= 0)
            return (IntPtr.Zero, 0, "Multiple SolidWorks processes are running; specify target_pid.");
        if (!runningPids.Contains(expectedPid))
            return (IntPtr.Zero, 0, $"Target PID {expectedPid} is not a running SLDWORKS.exe process.");

        if (explicitHwnd.HasValue && explicitHwnd.Value > 0)
        {
            var h = new IntPtr(explicitHwnd.Value);
            GetWindowThreadProcessId(h, out uint actualPid);
            if (actualPid == 0)
                return (IntPtr.Zero, 0, $"HWND {explicitHwnd.Value} is invalid or destroyed.");
            if ((int)actualPid != expectedPid)
                return (IntPtr.Zero, 0, $"PID mismatch: HWND {explicitHwnd.Value} belongs to PID {actualPid}, not SolidWorks PID {expectedPid}.");
            return (h, expectedPid, "");
        }

        if (_boundHwnd.HasValue && _boundHwnd.Value > 0 && _boundPid == expectedPid)
            return (new IntPtr(_boundHwnd.Value), expectedPid, "");

        var win = _watchdog.GetVisibleSolidWorksWindows().FirstOrDefault(w => w.Pid == expectedPid);
        if (win is not null && win.Hwnd > 0)
            return (new IntPtr(win.Hwnd), expectedPid, "");

        try
        {
            using var proc = Process.GetProcessById(expectedPid);
            if (proc.MainWindowHandle != IntPtr.Zero)
                return (proc.MainWindowHandle, expectedPid, "");
        }
        catch { }

        return (IntPtr.Zero, 0, $"Could not locate a visible window handle for SolidWorks PID {expectedPid}.");
    }

    private static bool TryValidateAndClampClientCoord(
        int requestedX,
        int requestedY,
        int[] clientRect,
        out int clampedX,
        out int clampedY,
        out bool wasClamped,
        out string error)
    {
        clampedX = requestedX;
        clampedY = requestedY;
        wasClamped = false;
        error = "";

        if (clientRect.Length != 4 || clientRect[2] <= 0 || clientRect[3] <= 0)
        {
            error = "Target window client area is empty or minimized.";
            return false;
        }

        int cw = clientRect[2];
        int ch = clientRect[3];
        if (requestedX < -GuiCoordClampMarginPx || requestedY < -GuiCoordClampMarginPx
            || requestedX > cw + GuiCoordClampMarginPx || requestedY > ch + GuiCoordClampMarginPx)
        {
            error = $"Client coordinate ({requestedX}, {requestedY}) is outside valid bounds [0..{cw - 1}, 0..{ch - 1}] (clamp margin={GuiCoordClampMarginPx}px).";
            return false;
        }

        clampedX = Math.Clamp(requestedX, 0, cw - 1);
        clampedY = Math.Clamp(requestedY, 0, ch - 1);
        wasClamped = clampedX != requestedX || clampedY != requestedY;
        return true;
    }

    private static string? NormalizeMouseButton(string? button)
    {
        string norm = (button ?? "left").Trim().ToLowerInvariant();
        return norm switch
        {
            "" or "left" => "left",
            "right" => "right",
            "middle" => "middle",
            _ => null,
        };
    }

    public Dictionary<string, object?> GuiClickGrounded(
        int x,
        int y,
        long? hwnd = null,
        int? targetPid = null,
        string button = "left",
        bool doubleClick = false)
    {
        EnsurePerMonitorDpiAware();
        var (h, pid, err) = ResolveOwnedHwnd(hwnd, targetPid);
        if (h == IntPtr.Zero)
            return new() { ["status"] = "blocked", ["message"] = err };

        DialogWatchdog.TryGetWindowBounds(
            h,
            out int[] windowRect,
            out int[] clientRect,
            out int[] clientOffsetXy,
            out _,
            out int dpi,
            out double dpiScale);

        string? normButton = NormalizeMouseButton(button);
        if (normButton is null)
            return new() { ["status"] = "blocked", ["hwnd"] = h.ToInt64(), ["pid"] = pid, ["dpi"] = dpi, ["dpi_scale"] = dpiScale, ["client_rect"] = clientRect, ["message"] = $"Unsupported mouse button '{button}'. Use left, right, or middle." };

        if (!TryValidateAndClampClientCoord(x, y, clientRect, out int cx, out int cy, out bool clamped, out string coordErr))
        {
            return new()
            {
                ["status"] = "blocked",
                ["hwnd"] = h.ToInt64(),
                ["pid"] = pid,
                ["dpi"] = dpi,
                ["dpi_scale"] = dpiScale,
                ["window_rect"] = windowRect,
                ["client_rect"] = clientRect,
                ["requested_client_xy"] = new[] { x, y },
                ["message"] = coordErr,
            };
        }

        var pt = new Win32Point { X = cx, Y = cy };
        if (!ClientToScreen(h, ref pt))
            return new() { ["status"] = "blocked", ["hwnd"] = h.ToInt64(), ["pid"] = pid, ["dpi"] = dpi, ["dpi_scale"] = dpiScale, ["client_rect"] = clientRect, ["message"] = "ClientToScreen failed." };

        SetForegroundWindow(h);
        Thread.Sleep(40);
        SendMouseClickScreen(pt.X, pt.Y, normButton, doubleClick: doubleClick);
        return new()
        {
            ["status"] = "ok",
            ["hwnd"] = h.ToInt64(),
            ["pid"] = pid,
            ["dpi"] = dpi,
            ["dpi_scale"] = dpiScale,
            ["window_rect"] = windowRect,
            ["client_rect"] = clientRect,
            ["client_offset_xy"] = clientOffsetXy,
            ["requested_client_xy"] = new[] { x, y },
            ["client_xy"] = new[] { cx, cy },
            ["clamped"] = clamped,
            ["screen_xy"] = new[] { pt.X, pt.Y },
            ["button"] = normButton,
            ["double_click"] = doubleClick,
        };
    }

    public Dictionary<string, object?> GuiDragGrounded(
        int x1,
        int y1,
        int x2,
        int y2,
        long? hwnd = null,
        int? targetPid = null,
        string button = "left",
        int steps = 10)
    {
        EnsurePerMonitorDpiAware();
        var (h, pid, err) = ResolveOwnedHwnd(hwnd, targetPid);
        if (h == IntPtr.Zero)
            return new() { ["status"] = "blocked", ["message"] = err };

        DialogWatchdog.TryGetWindowBounds(
            h,
            out int[] windowRect,
            out int[] clientRect,
            out int[] clientOffsetXy,
            out _,
            out int dpi,
            out double dpiScale);

        string? normButton = NormalizeMouseButton(button);
        if (normButton is null)
            return new() { ["status"] = "blocked", ["hwnd"] = h.ToInt64(), ["pid"] = pid, ["dpi"] = dpi, ["dpi_scale"] = dpiScale, ["client_rect"] = clientRect, ["message"] = $"Unsupported mouse button '{button}'. Use left, right, or middle." };

        if (!TryValidateAndClampClientCoord(x1, y1, clientRect, out int cx1, out int cy1, out bool clamped1, out string err1))
        {
            return new()
            {
                ["status"] = "blocked",
                ["hwnd"] = h.ToInt64(),
                ["pid"] = pid,
                ["dpi"] = dpi,
                ["dpi_scale"] = dpiScale,
                ["window_rect"] = windowRect,
                ["client_rect"] = clientRect,
                ["requested_start_client_xy"] = new[] { x1, y1 },
                ["message"] = $"Start {err1}",
            };
        }
        if (!TryValidateAndClampClientCoord(x2, y2, clientRect, out int cx2, out int cy2, out bool clamped2, out string err2))
        {
            return new()
            {
                ["status"] = "blocked",
                ["hwnd"] = h.ToInt64(),
                ["pid"] = pid,
                ["dpi"] = dpi,
                ["dpi_scale"] = dpiScale,
                ["window_rect"] = windowRect,
                ["client_rect"] = clientRect,
                ["requested_end_client_xy"] = new[] { x2, y2 },
                ["message"] = $"End {err2}",
            };
        }

        var p1 = new Win32Point { X = cx1, Y = cy1 };
        var p2 = new Win32Point { X = cx2, Y = cy2 };
        if (!ClientToScreen(h, ref p1) || !ClientToScreen(h, ref p2))
            return new() { ["status"] = "blocked", ["hwnd"] = h.ToInt64(), ["pid"] = pid, ["dpi"] = dpi, ["dpi_scale"] = dpiScale, ["client_rect"] = clientRect, ["message"] = "ClientToScreen failed." };

        SetForegroundWindow(h);
        Thread.Sleep(40);
        uint downFlag = normButton switch
        {
            "right" => MOUSEEVENTF_RIGHTDOWN,
            "middle" => MOUSEEVENTF_MIDDLEDOWN,
            _ => MOUSEEVENTF_LEFTDOWN,
        };
        uint upFlag = normButton switch
        {
            "right" => MOUSEEVENTF_RIGHTUP,
            "middle" => MOUSEEVENTF_MIDDLEUP,
            _ => MOUSEEVENTF_LEFTUP,
        };

        SetCursorPos(p1.X, p1.Y);
        mouse_event(downFlag, 0, 0, 0, UIntPtr.Zero);
        int n = Math.Clamp(steps, 1, 50);
        for (int i = 1; i <= n; i++)
        {
            int ix = p1.X + (int)Math.Round((p2.X - p1.X) * (i / (double)n));
            int iy = p1.Y + (int)Math.Round((p2.Y - p1.Y) * (i / (double)n));
            SetCursorPos(ix, iy);
            Thread.Sleep(10);
        }
        mouse_event(upFlag, 0, 0, 0, UIntPtr.Zero);

        return new()
        {
            ["status"] = "ok",
            ["hwnd"] = h.ToInt64(),
            ["pid"] = pid,
            ["dpi"] = dpi,
            ["dpi_scale"] = dpiScale,
            ["window_rect"] = windowRect,
            ["client_rect"] = clientRect,
            ["client_offset_xy"] = clientOffsetXy,
            ["requested_start_client_xy"] = new[] { x1, y1 },
            ["requested_end_client_xy"] = new[] { x2, y2 },
            ["start_client_xy"] = new[] { cx1, cy1 },
            ["end_client_xy"] = new[] { cx2, cy2 },
            ["clamped"] = clamped1 || clamped2,
            ["start_screen_xy"] = new[] { p1.X, p1.Y },
            ["end_screen_xy"] = new[] { p2.X, p2.Y },
            ["button"] = normButton,
            ["steps"] = n,
        };
    }

    public Dictionary<string, object?> GuiSendKeys(
        string keys,
        long? hwnd = null,
        int? targetPid = null)
    {
        var (h, pid, err) = ResolveOwnedHwnd(hwnd, targetPid);
        if (h == IntPtr.Zero)
            return new() { ["status"] = "blocked", ["message"] = err };

        SetForegroundWindow(h);
        Thread.Sleep(40);
        SendKeysTokenized(keys ?? "");
        return new()
        {
            ["status"] = "ok",
            ["hwnd"] = h.ToInt64(),
            ["pid"] = pid,
            ["keys"] = keys ?? "",
        };
    }

    public Dictionary<string, object?> GuiCaptureWindow(
        string outputPath,
        long? hwnd = null,
        int? targetPid = null,
        bool includeSom = false,
        int maxElements = 120,
        string? filterText = null)
    {
        EnsurePerMonitorDpiAware();
        var (h, pid, err) = ResolveOwnedHwnd(hwnd, targetPid);
        if (h == IntPtr.Zero)
            return new() { ["status"] = "blocked", ["message"] = err };

        if (string.IsNullOrWhiteSpace(outputPath))
            return new() { ["status"] = "blocked", ["message"] = "output_path is required." };

        string dir = Path.GetDirectoryName(outputPath) ?? "";
        if (!string.IsNullOrWhiteSpace(dir)) Directory.CreateDirectory(dir);

        DialogWatchdog.TryGetWindowBounds(
            h,
            out int[] windowRect,
            out int[] clientRect,
            out int[] clientOffsetXy,
            out int[] clientScreenOrigin,
            out int dpi,
            out double dpiScale);

        bool ok = DialogWatchdog.TryCaptureWindowBmp(h, outputPath);
        string metaPath = outputPath + ".meta.json";
        bool metaWritten = false;
        string metaError = "";
        string capturedTitle = "";
        string somError = "";
        var somElements = new List<UiaNodeDto>();

        if (ok)
        {
            if (includeSom)
            {
                if (!TryCollectUiaSnapshot(
                        h,
                        maxElements,
                        filterText,
                        clientScreenOrigin[0],
                        clientScreenOrigin[1],
                        out somElements,
                        out capturedTitle,
                        out somError))
                {
                    somElements = new List<UiaNodeDto>();
                }
            }

            var meta = new Dictionary<string, object?>
            {
                ["hwnd"] = h.ToInt64(),
                ["pid"] = pid,
                ["title"] = capturedTitle,
                ["output_path"] = outputPath,
                ["meta_path"] = metaPath,
                ["dpi"] = dpi,
                ["dpi_scale"] = dpiScale,
                ["dpi_awareness"] = _dpiAwarenessMode,
                ["window_rect"] = windowRect,
                ["client_rect"] = clientRect,
                ["client_origin_screen"] = clientScreenOrigin,
                ["client_offset_xy"] = clientOffsetXy,
                ["include_som"] = includeSom,
                ["element_count"] = somElements.Count,
                ["elements"] = somElements,
            };
            if (!string.IsNullOrEmpty(somError))
                meta["som_error"] = somError;

            try
            {
                File.WriteAllText(metaPath, JsonSerializer.Serialize(meta, MetaJsonOpts), new UTF8Encoding(false));
                metaWritten = true;
            }
            catch (Exception ex)
            {
                metaError = ex.Message;
            }
        }

        var result = new Dictionary<string, object?>
        {
            ["status"] = ok ? "ok" : "blocked",
            ["captured"] = ok,
            ["hwnd"] = h.ToInt64(),
            ["pid"] = pid,
            ["output_path"] = outputPath,
            ["meta_path"] = metaWritten ? metaPath : null,
            ["dpi"] = dpi,
            ["dpi_scale"] = dpiScale,
            ["dpi_awareness"] = _dpiAwarenessMode,
            ["window_rect"] = windowRect,
            ["client_rect"] = clientRect,
            ["client_origin_screen"] = clientScreenOrigin,
            ["client_offset_xy"] = clientOffsetXy,
            ["include_som"] = includeSom,
            ["element_count"] = somElements.Count,
            ["message"] = ok
                ? $"Captured HWND {h.ToInt64()} to '{outputPath}' (dpi={dpi}, scale={dpiScale:0.##}, som_elements={somElements.Count})."
                : "PrintWindow/BitBlt capture failed.",
        };
        if (includeSom) result["elements"] = somElements;
        if (!string.IsNullOrEmpty(somError)) result["som_error"] = somError;
        if (!string.IsNullOrEmpty(metaError)) result["meta_error"] = metaError;
        return result;
    }

    private static void SendMouseClickScreen(int screenX, int screenY, bool rightButton, bool doubleClick)
        => SendMouseClickScreen(screenX, screenY, rightButton ? "right" : "left", doubleClick);

    private static void SendMouseClickScreen(int screenX, int screenY, string normalizedButton, bool doubleClick)
    {
        SetCursorPos(screenX, screenY);
        Thread.Sleep(20);
        uint down = normalizedButton switch
        {
            "right" => MOUSEEVENTF_RIGHTDOWN,
            "middle" => MOUSEEVENTF_MIDDLEDOWN,
            _ => MOUSEEVENTF_LEFTDOWN,
        };
        uint up = normalizedButton switch
        {
            "right" => MOUSEEVENTF_RIGHTUP,
            "middle" => MOUSEEVENTF_MIDDLEUP,
            _ => MOUSEEVENTF_LEFTUP,
        };
        int clicks = doubleClick ? 2 : 1;
        for (int i = 0; i < clicks; i++)
        {
            mouse_event(down, 0, 0, 0, UIntPtr.Zero);
            Thread.Sleep(15);
            mouse_event(up, 0, 0, 0, UIntPtr.Zero);
            if (i == 0 && doubleClick) Thread.Sleep(40);
        }
    }

    private static void SendKeysTokenized(string input)
    {
        for (int i = 0; i < input.Length; i++)
        {
            if (input[i] == '{')
            {
                int end = input.IndexOf('}', i + 1);
                if (end > i)
                {
                    string token = input[(i + 1)..end].Trim().ToUpperInvariant();
                    ushort vk = token switch
                    {
                        "ENTER" or "RETURN" => 0x0D,
                        "ESC" or "ESCAPE" => 0x1B,
                        "TAB" => 0x09,
                        "BACKSPACE" or "BS" => 0x08,
                        "DELETE" or "DEL" => 0x2E,
                        "UP" => 0x26,
                        "DOWN" => 0x28,
                        "LEFT" => 0x25,
                        "RIGHT" => 0x27,
                        "SPACE" => 0x20,
                        "HOME" => 0x24,
                        "END" => 0x23,
                        "F1" => 0x70, "F2" => 0x71, "F3" => 0x72, "F4" => 0x73,
                        "F5" => 0x74, "F6" => 0x75, "F7" => 0x76, "F8" => 0x77,
                        "F9" => 0x78, "F10" => 0x79, "F11" => 0x7A, "F12" => 0x7B,
                        _ => 0,
                    };
                    if (vk != 0)
                    {
                        keybd_event((byte)vk, 0, 0, UIntPtr.Zero);
                        Thread.Sleep(10);
                        keybd_event((byte)vk, 0, KEYEVENTF_KEYUP, UIntPtr.Zero);
                        i = end;
                        continue;
                    }
                }
            }
            SendUnicodeText(input[i].ToString());
        }
    }

    private static void SendUnicodeText(string text)
    {
        foreach (char ch in text)
        {
            var inputs = new INPUT[2];
            inputs[0].type = INPUT_KEYBOARD;
            inputs[0].U.ki.wScan = ch;
            inputs[0].U.ki.dwFlags = KEYEVENTF_UNICODE;
            inputs[1].type = INPUT_KEYBOARD;
            inputs[1].U.ki.wScan = ch;
            inputs[1].U.ki.dwFlags = KEYEVENTF_UNICODE | KEYEVENTF_KEYUP;
            SendInput((uint)inputs.Length, inputs, Marshal.SizeOf<INPUT>());
        }
    }

    // --- Win32 P/Invoke ---
    private const uint MOUSEEVENTF_LEFTDOWN = 0x0002;
    private const uint MOUSEEVENTF_LEFTUP = 0x0004;
    private const uint MOUSEEVENTF_RIGHTDOWN = 0x0008;
    private const uint MOUSEEVENTF_RIGHTUP = 0x0010;
    private const uint MOUSEEVENTF_MIDDLEDOWN = 0x0020;
    private const uint MOUSEEVENTF_MIDDLEUP = 0x0040;
    private const uint INPUT_KEYBOARD = 1;
    private const uint KEYEVENTF_KEYUP = 0x0002;
    private const uint KEYEVENTF_UNICODE = 0x0004;

    [StructLayout(LayoutKind.Sequential)]
    private struct Win32Point { public int X; public int Y; }

    [StructLayout(LayoutKind.Sequential)]
    private struct INPUT { public uint type; public InputUnion U; }

    [StructLayout(LayoutKind.Explicit)]
    private struct InputUnion { [FieldOffset(0)] public KEYBDINPUT ki; }

    [StructLayout(LayoutKind.Sequential)]
    private struct KEYBDINPUT
    {
        public ushort wVk;
        public ushort wScan;
        public uint dwFlags;
        public uint time;
        public UIntPtr dwExtraInfo;
    }

    [DllImport("user32.dll", SetLastError = true)] private static extern bool SetProcessDpiAwarenessContext(IntPtr value);
    [DllImport("user32.dll")] private static extern bool SetProcessDPIAware();
    [DllImport("user32.dll")] private static extern uint GetWindowThreadProcessId(IntPtr hWnd, out uint lpdwProcessId);
    [DllImport("user32.dll")] private static extern bool ClientToScreen(IntPtr hWnd, ref Win32Point lpPoint);
    [DllImport("user32.dll")] private static extern bool SetForegroundWindow(IntPtr hWnd);
    [DllImport("user32.dll")] private static extern bool SetCursorPos(int X, int Y);
    [DllImport("user32.dll")] private static extern void mouse_event(uint dwFlags, uint dx, uint dy, uint dwData, UIntPtr dwExtraInfo);
    [DllImport("user32.dll")] private static extern void keybd_event(byte bVk, byte bScan, uint dwFlags, UIntPtr dwExtraInfo);
    [DllImport("user32.dll", SetLastError = true)] private static extern uint SendInput(uint nInputs, INPUT[] pInputs, int cbSize);
}
