using System.Diagnostics;
using System.Runtime.InteropServices;
using System.Text;
using System.Windows.Automation;
using SolidWorks.Interop.sldworks;
using SolidWorks.Interop.swcommands;

namespace SwCadAi.DotNetBridge;

public sealed record SwCommandEntry(
    string Name,
    int CommandId,
    string Category);

public sealed record UiaNodeDto(
    string Name,
    string ControlType,
    string AutomationId,
    string ClassName,
    bool IsEnabled,
    string? Value,
    double[] BoundingRect);

public sealed partial class SolidWorksDriver
{
    private static readonly Lazy<List<SwCommandEntry>> AllSwCommands = new(LoadAllSwCommands);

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

    public Dictionary<string, object?> GetActivePmpState(int? targetPid = null, int maxElements = 120, string? filterText = null)
    {
        var (hwnd, pid, err) = ResolveOwnedHwnd(null, targetPid);
        if (hwnd == IntPtr.Zero)
            return new() { ["status"] = "unavailable", ["available"] = false, ["message"] = err };

        try
        {
            var root = AutomationElement.FromHandle(hwnd);
            if (root is null)
                return new() { ["status"] = "unavailable", ["available"] = false, ["hwnd"] = hwnd.ToInt64(), ["message"] = "AutomationElement.FromHandle returned null." };

            string filter = (filterText ?? "").Trim().ToLowerInvariant();
            int cap = Math.Clamp(maxElements, 1, 500);
            var nodes = new List<UiaNodeDto>();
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
                        bool isInteractive = ctype is "Button" or "Edit" or "CheckBox" or "RadioButton" or "ComboBox" or "ListItem" or "TreeItem" or "TabItem" or "Slider" or "Spinner" or "MenuItem" or "Text";

                        if (isInteractive && (name.Length > 0 || aid.Length > 0 || ctype is "Edit" or "ComboBox"))
                        {
                            if (string.IsNullOrEmpty(filter) ||
                                name.ToLowerInvariant().Contains(filter, StringComparison.Ordinal) ||
                                aid.ToLowerInvariant().Contains(filter, StringComparison.Ordinal) ||
                                ctype.ToLowerInvariant().Contains(filter, StringComparison.Ordinal))
                            {
                                string? val = TryReadUiaValue(el);
                                var r = cur.BoundingRectangle;
                                double[] rect = double.IsInfinity(r.Left) ? Array.Empty<double>() : new[] { r.Left, r.Top, r.Width, r.Height };
                                nodes.Add(new UiaNodeDto(name, ctype, aid, cls, cur.IsEnabled, val, rect));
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

            return new()
            {
                ["status"] = "ok",
                ["available"] = true,
                ["hwnd"] = hwnd.ToInt64(),
                ["pid"] = pid,
                ["title"] = root.Current.Name ?? "",
                ["element_count"] = nodes.Count,
                ["elements"] = nodes,
                ["message"] = $"Collected {nodes.Count} visible UIA element(s) from SolidWorks HWND {hwnd.ToInt64()}.",
            };
        }
        catch (Exception ex)
        {
            return new() { ["status"] = "blocked", ["available"] = false, ["hwnd"] = hwnd.ToInt64(), ["message"] = $"UIA walk failed: {ex.Message}" };
        }
    }

    public Dictionary<string, object?> UiaExecuteAction(
        string operation,
        string? name = null,
        string? automationId = null,
        string? controlType = null,
        string? value = null,
        int? targetPid = null)
    {
        var (hwnd, pid, err) = ResolveOwnedHwnd(null, targetPid);
        if (hwnd == IntPtr.Zero)
            return new() { ["status"] = "blocked", ["message"] = err };

        try
        {
            var root = AutomationElement.FromHandle(hwnd);
            if (root is null)
                return new() { ["status"] = "blocked", ["message"] = "Could not attach UIA root to SolidWorks window." };

            var target = FindUiaElement(root, name, automationId, controlType);
            if (target is null)
                return new()
                {
                    ["status"] = "blocked",
                    ["hwnd"] = hwnd.ToInt64(),
                    ["message"] = $"No UIA element matched name='{name}', automation_id='{automationId}', control_type='{controlType}'.",
                };

            string op = operation.Trim().ToLowerInvariant();
            switch (op)
            {
                case "click":
                case "invoke":
                {
                    if (target.TryGetCurrentPattern(InvokePattern.Pattern, out object invObj) && invObj is InvokePattern inv)
                    {
                        inv.Invoke();
                        return new() { ["status"] = "ok", ["operation"] = op, ["name"] = target.Current.Name, ["via"] = "InvokePattern" };
                    }
                    if (target.TryGetCurrentPattern(SelectionItemPattern.Pattern, out object selObj) && selObj is SelectionItemPattern sel)
                    {
                        sel.Select();
                        return new() { ["status"] = "ok", ["operation"] = op, ["name"] = target.Current.Name, ["via"] = "SelectionItemPattern" };
                    }
                    if (target.TryGetCurrentPattern(TogglePattern.Pattern, out object togObj) && togObj is TogglePattern tog)
                    {
                        tog.Toggle();
                        return new() { ["status"] = "ok", ["operation"] = op, ["name"] = target.Current.Name, ["via"] = "TogglePattern" };
                    }
                    var r = target.Current.BoundingRectangle;
                    if (!double.IsInfinity(r.Left) && r.Width > 0 && r.Height > 0)
                    {
                        int sx = (int)(r.Left + r.Width / 2.0);
                        int sy = (int)(r.Top + r.Height / 2.0);
                        SendMouseClickScreen(sx, sy, rightButton: false, doubleClick: false);
                        return new() { ["status"] = "ok", ["operation"] = op, ["name"] = target.Current.Name, ["via"] = "BoundingRectClick", ["x"] = sx, ["y"] = sy };
                    }
                    return new() { ["status"] = "blocked", ["message"] = $"Element '{target.Current.Name}' supports neither Invoke/Select/Toggle nor clickable bounds." };
                }

                case "set_value":
                {
                    if (target.TryGetCurrentPattern(ValuePattern.Pattern, out object vpObj) && vpObj is ValuePattern vp)
                    {
                        vp.SetValue(value ?? "");
                        return new() { ["status"] = "ok", ["operation"] = op, ["name"] = target.Current.Name, ["value"] = value ?? "" };
                    }
                    target.SetFocus();
                    SendUnicodeText(value ?? "");
                    return new() { ["status"] = "ok", ["operation"] = op, ["name"] = target.Current.Name, ["via"] = "SetFocus+SendInput", ["value"] = value ?? "" };
                }

                case "toggle":
                {
                    if (target.TryGetCurrentPattern(TogglePattern.Pattern, out object togObj) && togObj is TogglePattern tog)
                    {
                        tog.Toggle();
                        return new() { ["status"] = "ok", ["operation"] = op, ["name"] = target.Current.Name, ["toggle_state"] = tog.Current.ToggleState.ToString() };
                    }
                    return new() { ["status"] = "blocked", ["message"] = $"Element '{target.Current.Name}' does not support TogglePattern." };
                }

                case "select":
                {
                    if (target.TryGetCurrentPattern(SelectionItemPattern.Pattern, out object selObj) && selObj is SelectionItemPattern sel)
                    {
                        sel.Select();
                        return new() { ["status"] = "ok", ["operation"] = op, ["name"] = target.Current.Name };
                    }
                    return new() { ["status"] = "blocked", ["message"] = $"Element '{target.Current.Name}' does not support SelectionItemPattern." };
                }

                case "expand":
                {
                    if (target.TryGetCurrentPattern(ExpandCollapsePattern.Pattern, out object ecObj) && ecObj is ExpandCollapsePattern ec)
                    {
                        ec.Expand();
                        return new() { ["status"] = "ok", ["operation"] = op, ["name"] = target.Current.Name };
                    }
                    return new() { ["status"] = "blocked", ["message"] = $"Element '{target.Current.Name}' does not support ExpandCollapsePattern." };
                }

                default:
                    return new() { ["status"] = "blocked", ["message"] = $"Unsupported UIA operation '{operation}'. Use click, set_value, toggle, select, or expand." };
            }
        }
        catch (Exception ex)
        {
            return new() { ["status"] = "blocked", ["message"] = $"UIA action '{operation}' failed: {ex.Message}" };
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

    private static AutomationElement? FindUiaElement(AutomationElement root, string? name, string? automationId, string? controlType)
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
                "menuitem" => ControlType.MenuItem,
                "text" => ControlType.Text,
                _ => null,
            };
            if (ct is not null) conditions.Add(new PropertyCondition(AutomationElement.ControlTypeProperty, ct));
        }
        if (conditions.Count == 0) return null;
        Condition cond = conditions.Count == 1 ? conditions[0] : new AndCondition(conditions.ToArray());
        return root.FindFirst(TreeScope.Descendants, cond);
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

    public Dictionary<string, object?> GuiClickGrounded(
        int x,
        int y,
        long? hwnd = null,
        int? targetPid = null,
        string button = "left",
        bool doubleClick = false)
    {
        var (h, pid, err) = ResolveOwnedHwnd(hwnd, targetPid);
        if (h == IntPtr.Zero)
            return new() { ["status"] = "blocked", ["message"] = err };

        var pt = new Win32Point { X = x, Y = y };
        if (!ClientToScreen(h, ref pt))
            return new() { ["status"] = "blocked", ["hwnd"] = h.ToInt64(), ["message"] = "ClientToScreen failed." };

        SetForegroundWindow(h);
        Thread.Sleep(40);
        SendMouseClickScreen(pt.X, pt.Y, rightButton: string.Equals(button, "right", StringComparison.OrdinalIgnoreCase), doubleClick: doubleClick);
        return new()
        {
            ["status"] = "ok",
            ["hwnd"] = h.ToInt64(),
            ["pid"] = pid,
            ["client_xy"] = new[] { x, y },
            ["screen_xy"] = new[] { pt.X, pt.Y },
            ["button"] = button,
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
        var (h, pid, err) = ResolveOwnedHwnd(hwnd, targetPid);
        if (h == IntPtr.Zero)
            return new() { ["status"] = "blocked", ["message"] = err };

        var p1 = new Win32Point { X = x1, Y = y1 };
        var p2 = new Win32Point { X = x2, Y = y2 };
        if (!ClientToScreen(h, ref p1) || !ClientToScreen(h, ref p2))
            return new() { ["status"] = "blocked", ["message"] = "ClientToScreen failed." };

        SetForegroundWindow(h);
        Thread.Sleep(40);
        uint downFlag = button.ToLowerInvariant() switch
        {
            "right" => MOUSEEVENTF_RIGHTDOWN,
            "middle" => MOUSEEVENTF_MIDDLEDOWN,
            _ => MOUSEEVENTF_LEFTDOWN,
        };
        uint upFlag = button.ToLowerInvariant() switch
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
            int ix = p1.X + (int)((p2.X - p1.X) * (i / (double)n));
            int iy = p1.Y + (int)((p2.Y - p1.Y) * (i / (double)n));
            SetCursorPos(ix, iy);
            Thread.Sleep(10);
        }
        mouse_event(upFlag, 0, 0, 0, UIntPtr.Zero);

        return new()
        {
            ["status"] = "ok",
            ["hwnd"] = h.ToInt64(),
            ["pid"] = pid,
            ["start_screen_xy"] = new[] { p1.X, p1.Y },
            ["end_screen_xy"] = new[] { p2.X, p2.Y },
            ["button"] = button,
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
        int? targetPid = null)
    {
        var (h, pid, err) = ResolveOwnedHwnd(hwnd, targetPid);
        if (h == IntPtr.Zero)
            return new() { ["status"] = "blocked", ["message"] = err };

        if (string.IsNullOrWhiteSpace(outputPath))
            return new() { ["status"] = "blocked", ["message"] = "output_path is required." };

        string dir = Path.GetDirectoryName(outputPath) ?? "";
        if (!string.IsNullOrWhiteSpace(dir)) Directory.CreateDirectory(dir);

        bool ok = DialogWatchdog.TryCaptureWindowBmp(h, outputPath);
        return new()
        {
            ["status"] = ok ? "ok" : "blocked",
            ["captured"] = ok,
            ["hwnd"] = h.ToInt64(),
            ["pid"] = pid,
            ["output_path"] = outputPath,
            ["message"] = ok ? $"Captured HWND {h.ToInt64()} to '{outputPath}'." : "PrintWindow/BitBlt capture failed.",
        };
    }

    private static void SendMouseClickScreen(int screenX, int screenY, bool rightButton, bool doubleClick)
    {
        SetCursorPos(screenX, screenY);
        Thread.Sleep(20);
        uint down = rightButton ? MOUSEEVENTF_RIGHTDOWN : MOUSEEVENTF_LEFTDOWN;
        uint up = rightButton ? MOUSEEVENTF_RIGHTUP : MOUSEEVENTF_LEFTUP;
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

    [DllImport("user32.dll")] private static extern uint GetWindowThreadProcessId(IntPtr hWnd, out uint lpdwProcessId);
    [DllImport("user32.dll")] private static extern bool ClientToScreen(IntPtr hWnd, ref Win32Point lpPoint);
    [DllImport("user32.dll")] private static extern bool SetForegroundWindow(IntPtr hWnd);
    [DllImport("user32.dll")] private static extern bool SetCursorPos(int X, int Y);
    [DllImport("user32.dll")] private static extern void mouse_event(uint dwFlags, uint dx, uint dy, uint dwData, UIntPtr dwExtraInfo);
    [DllImport("user32.dll")] private static extern void keybd_event(byte bVk, byte bScan, uint dwFlags, UIntPtr dwExtraInfo);
    [DllImport("user32.dll", SetLastError = true)] private static extern uint SendInput(uint nInputs, INPUT[] pInputs, int cbSize);
}
