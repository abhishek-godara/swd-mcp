using System.Diagnostics;
using System.Runtime.InteropServices;
using System.Runtime.InteropServices.ComTypes;
using System.Text.Json;
using System.Text.Json.Serialization;
using Microsoft.Win32;
using SolidWorks.Interop.sldworks;
using SolidWorks.Interop.swconst;

namespace SwCadAi.DotNetBridge;

public sealed record WhatsWrongItemDto(
    [property: JsonPropertyName("feature_name")] string FeatureName,
    [property: JsonPropertyName("error_code")] int ErrorCode,
    [property: JsonPropertyName("is_warning")] bool IsWarning);

public sealed record BridgeExecutionRequest(
    [property: JsonPropertyName("action")] string Action,
    [property: JsonPropertyName("params")] Dictionary<string, JsonElement>? Params = null,
    [property: JsonPropertyName("rollback_on_error")] bool RollbackOnError = true,
    [property: JsonPropertyName("target_pid")] int? TargetPid = null,
    [property: JsonPropertyName("allow_spawn")] bool AllowSpawn = false);

public sealed record BridgeExecutionResponse(
    [property: JsonPropertyName("status")] string Status,
    [property: JsonPropertyName("action")] string Action,
    [property: JsonPropertyName("sldworks_running")] bool SldWorksRunning,
    [property: JsonPropertyName("connected")] bool Connected,
    [property: JsonPropertyName("bound_pid")] int? BoundPid,
    [property: JsonPropertyName("bound_hwnd")] long? BoundHwnd,
    [property: JsonPropertyName("running_pids")] IReadOnlyList<int> RunningPids,
    [property: JsonPropertyName("visible_sldworks_processes")] IReadOnlyList<VisibleSolidWorksWindow> VisibleSldWorksProcesses,
    [property: JsonPropertyName("multiple_windows")] bool MultipleWindows,
    [property: JsonPropertyName("data")] Dictionary<string, object?> Data,
    [property: JsonPropertyName("whats_wrong_before")] int? WhatsWrongBefore,
    [property: JsonPropertyName("whats_wrong_after")] int? WhatsWrongAfter,
    [property: JsonPropertyName("new_whats_wrong_items")] List<WhatsWrongItemDto> NewWhatsWrongItems,
    [property: JsonPropertyName("rolled_back")] bool RolledBack,
    [property: JsonPropertyName("dialogs_detected")] IReadOnlyList<DialogEvent> DialogsDetected,
    [property: JsonPropertyName("message")] string Message);

/// <summary>
/// Early-bound SolidWorks COM driver on a persistent STA thread with ROT attachment,
/// explicit PID/HWND binding, and zero silent zombie process spawning.
/// </summary>
public sealed class SolidWorksDriver : IDisposable
{
    private const double MmToM = 1.0 / 1000.0;
    private readonly DialogWatchdog _watchdog = new();
    private readonly BlockingWorkQueue _staQueue = new();

    private ISldWorks? _boundApp;
    private int? _boundPid;
    private long? _boundHwnd;

    private static readonly string[] ProgIdCandidates =
    {
        "SldWorks.Application",
        "SldWorks.Application.34",
        "SldWorks.Application.33",
        "SldWorks.Application.32",
    };

    private static readonly Dictionary<string, int> ViewIds = new(StringComparer.OrdinalIgnoreCase)
    {
        ["front"] = (int)swStandardViews_e.swFrontView,
        ["back"] = (int)swStandardViews_e.swBackView,
        ["left"] = (int)swStandardViews_e.swLeftView,
        ["right"] = (int)swStandardViews_e.swRightView,
        ["top"] = (int)swStandardViews_e.swTopView,
        ["bottom"] = (int)swStandardViews_e.swBottomView,
        ["isometric"] = (int)swStandardViews_e.swIsometricView,
        ["trimetric"] = (int)swStandardViews_e.swTrimetricView,
        ["dimetric"] = (int)swStandardViews_e.swDimetricView,
    };

    private static readonly Dictionary<string, int> MateTypeIds = new(StringComparer.OrdinalIgnoreCase)
    {
        ["coincident"] = (int)swMateType_e.swMateCOINCIDENT,
        ["concentric"] = (int)swMateType_e.swMateCONCENTRIC,
        ["perpendicular"] = (int)swMateType_e.swMatePERPENDICULAR,
        ["parallel"] = (int)swMateType_e.swMatePARALLEL,
        ["tangent"] = (int)swMateType_e.swMateTANGENT,
        ["distance"] = (int)swMateType_e.swMateDISTANCE,
        ["angle"] = (int)swMateType_e.swMateANGLE,
        ["gear"] = (int)swMateType_e.swMateGEAR,
        ["width"] = (int)swMateType_e.swMateWIDTH,
        ["lock"] = (int)swMateType_e.swMateLOCK,
        ["limit"] = (int)swMateType_e.swMateDISTANCE,
    };

    public static bool IsSldWorksRunning() => Process.GetProcessesByName("SLDWORKS").Length > 0;

    public Dictionary<string, object?> GetHealth()
        => _staQueue.Invoke(GetHealthOnSta);

    public BridgeExecutionResponse Execute(BridgeExecutionRequest req)
        => _staQueue.Invoke(() => ExecuteOnSta(req));

    public Dictionary<string, object?> InspectActive(int? targetPid = null)
        => _staQueue.Invoke(() => InspectActiveOnSta(targetPid));

    public Dictionary<string, object?> InspectAssemblyMates(int? targetPid = null)
        => _staQueue.Invoke(() => InspectAssemblyMatesOnSta(targetPid));

    public Dictionary<string, object?> CaptureVisual(
        string outputDir,
        IReadOnlyList<string> views,
        int widthPx,
        int heightPx,
        double densityKgM3,
        int? targetPid = null)
        => _staQueue.Invoke(() => CaptureVisualOnSta(outputDir, views, widthPx, heightPx, densityKgM3, targetPid));

    private static long ReadHwnd(ISldWorks swApp)
    {
        try
        {
            if (swApp.IFrameObject() is IFrame frame)
            {
                return frame.GetHWnd();
            }
        }
        catch
        {
            // Ignore frame read errors
        }
        return 0;
    }

    private static void EnsureVisibleAndMaximized(ISldWorks swApp)
    {
        try
        {
            if (!swApp.Visible) swApp.Visible = true;
            if (!swApp.UserControl) swApp.UserControl = true;
            swApp.FrameState = (int)swWindowState_e.swWindowMaximized;
        }
        catch
        {
            // Ignore FrameState errors while modal is active
        }
    }

    private static string? FindSolidWorksExecutable(string? explicitPath = null)
    {
        if (!string.IsNullOrWhiteSpace(explicitPath) && File.Exists(explicitPath))
        {
            return Path.GetFullPath(explicitPath);
        }

        // 1. Registry: CLSID LocalServer32 for SldWorks.Application
        foreach (string progId in ProgIdCandidates)
        {
            try
            {
                if (CLSIDFromProgID(progId, out Guid clsid) == 0)
                {
                    using var key = Registry.ClassesRoot.OpenSubKey($@"CLSID\{clsid:B}\LocalServer32");
                    string? raw = key?.GetValue(null) as string;
                    if (!string.IsNullOrWhiteSpace(raw))
                    {
                        string cleaned = raw.Trim().Trim('"');
                        int exeIdx = cleaned.IndexOf(".exe", StringComparison.OrdinalIgnoreCase);
                        if (exeIdx > 0)
                        {
                            string exePath = cleaned[..(exeIdx + 4)].Trim('"');
                            if (File.Exists(exePath)) return exePath;
                        }
                    }
                }
            }
            catch
            {
                // Continue to fallback lookups
            }
        }

        // 2. Registry: App Paths\SLDWORKS.exe
        try
        {
            using var appPathKey = Registry.LocalMachine.OpenSubKey(@"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\SLDWORKS.exe");
            if (appPathKey is not null)
            {
                string? direct = (appPathKey.GetValue(null) as string)?.Trim('"');
                if (!string.IsNullOrWhiteSpace(direct) && File.Exists(direct)) return direct;
                string? folder = (appPathKey.GetValue("Path") as string)?.Trim('"');
                if (!string.IsNullOrWhiteSpace(folder))
                {
                    string candidate = Path.Combine(folder, "SLDWORKS.exe");
                    if (File.Exists(candidate)) return candidate;
                }
            }
        }
        catch
        {
            // Ignore registry permission issues
        }

        // 3. Registry: HKLM\SOFTWARE\SolidWorks\SOLIDWORKS *\Setup\SolidWorks Folder
        try
        {
            using var swRoot = Registry.LocalMachine.OpenSubKey(@"SOFTWARE\SolidWorks");
            if (swRoot is not null)
            {
                foreach (string sub in swRoot.GetSubKeyNames().OrderByDescending(n => n, StringComparer.OrdinalIgnoreCase))
                {
                    if (!sub.StartsWith("SOLIDWORKS", StringComparison.OrdinalIgnoreCase)) continue;
                    using var setupKey = swRoot.OpenSubKey($@"{sub}\Setup");
                    string? folder = (setupKey?.GetValue("SolidWorks Folder") as string)?.Trim('"');
                    if (!string.IsNullOrWhiteSpace(folder))
                    {
                        string candidate = Path.Combine(folder, "SLDWORKS.exe");
                        if (File.Exists(candidate)) return candidate;
                    }
                }
            }
        }
        catch
        {
            // Ignore registry permission issues
        }

        // 4. Standard Program Files fallback
        string[] standardCandidates =
        {
            Path.Combine(System.Environment.GetFolderPath(System.Environment.SpecialFolder.ProgramFiles), "SOLIDWORKS Corp", "SOLIDWORKS", "SLDWORKS.exe"),
            @"C:\Program Files\SOLIDWORKS Corp\SOLIDWORKS\SLDWORKS.exe",
        };
        foreach (string candidate in standardCandidates)
        {
            if (File.Exists(candidate)) return candidate;
        }
        return null;
    }

    private (ISldWorks? App, string Status, bool MultipleWindows, string ErrorMessage) ResolveBoundSolidWorksOnSta(
        int? targetPid,
        bool allowSpawn)
        => EnsureConnected(targetPid, autoLaunch: allowSpawn);

    private (ISldWorks? App, string Status, bool MultipleWindows, string ErrorMessage) EnsureConnected(
        int? targetPid,
        bool autoLaunch = true,
        int timeoutSec = 60,
        string? executablePath = null)
    {
        var runningPids = DialogWatchdog.GetRunningSldWorksPids();
        var visibleWindows = _watchdog.GetVisibleSolidWorksWindows();

        if (visibleWindows.Count > 1 && !targetPid.HasValue)
        {
            string summary = string.Join(", ", visibleWindows.Select(w => $"PID {w.Pid} ('{w.Title}')"));
            return (
                null,
                "blocked",
                true,
                $"Multiple visible SolidWorks windows are open ({summary}). Specify target_pid before attaching."
            );
        }

        if (_boundApp is not null)
        {
            try
            {
                int alivePid = _boundApp.GetProcessID();
                if (runningPids.Contains(alivePid) && (!targetPid.HasValue || alivePid == targetPid.Value))
                {
                    _boundPid = alivePid;
                    long hwnd = ReadHwnd(_boundApp);
                    if (hwnd != 0) _boundHwnd = hwnd;
                    EnsureVisibleAndMaximized(_boundApp);
                    return (_boundApp, "ok", false, "");
                }
            }
            catch
            {
                // Stale COM RCW — rebind cleanly
            }
            _boundApp = null;
            _boundPid = null;
            _boundHwnd = null;
        }

        if (runningPids.Count > 0)
        {
            _watchdog.DismissWelcomeModals(targetPid);

            ISldWorks? attached = TryAttachViaGetActiveObject(targetPid) ?? TryAttachViaRotEnumeration(targetPid);
            if (attached is not null)
            {
                _boundApp = attached;
                _boundPid = attached.GetProcessID();
                _boundHwnd = ReadHwnd(attached);
                EnsureVisibleAndMaximized(attached);
                return (_boundApp, "ok", false, "");
            }

            string pidList = string.Join(", ", runningPids);
            string deskName = GetCurrentDesktopName();
            return (
                null,
                "unavailable",
                false,
                $"SLDWORKS.exe is already running (PID(s): {pidList}), but COM ROT GetActiveObject/IRunningObjectTable " +
                $"returned MK_E_UNAVAILABLE (-2147221021; current desktop='{deskName}'). " +
                $"Refusing to spawn a duplicate hidden SolidWorks process. Run SwCadAi.DotNetBridge.exe in the same " +
                $"desktop/UAC elevation as SolidWorks and dismiss any blocking Welcome modal."
            );
        }

        if (!autoLaunch)
        {
            return (null, "unavailable", false, "SLDWORKS.exe is not running.");
        }

        string? swExe = FindSolidWorksExecutable(executablePath);
        if (string.IsNullOrWhiteSpace(swExe))
        {
            return (null, "unavailable", false, "Could not locate SLDWORKS.exe via Registry or SOLIDWORKS Corp\\SOLIDWORKS\\SLDWORKS.exe.");
        }

        Process? proc;
        try
        {
            proc = Process.Start(new ProcessStartInfo
            {
                FileName = swExe,
                UseShellExecute = true,
                WindowStyle = ProcessWindowStyle.Maximized,
            });
        }
        catch (Exception ex)
        {
            return (null, "unavailable", false, $"Failed to start '{swExe}': {ex.Message}");
        }

        if (proc is null)
        {
            return (null, "unavailable", false, $"Process.Start returned null for '{swExe}'.");
        }

        int launchedPid = proc.Id;
        int clampedTimeout = Math.Clamp(timeoutSec, 5, 180);
        var deadline = DateTime.UtcNow.AddSeconds(clampedTimeout);
        while (DateTime.UtcNow < deadline)
        {
            proc.Refresh();
            if (proc.HasExited)
            {
                return (null, "unavailable", false, $"Launched SLDWORKS.exe (PID {launchedPid}) exited early (ExitCode={proc.ExitCode}).");
            }

            _watchdog.DismissWelcomeModals(launchedPid);
            _watchdog.ScanSolidWorksDialogs(autoDismiss: false, targetPid: launchedPid);

            bool hasMainWindow = proc.MainWindowHandle != IntPtr.Zero
                || _watchdog.GetVisibleSolidWorksWindows().Any(w => w.Pid == launchedPid);
            if (hasMainWindow)
            {
                ISldWorks? sw = TryAttachViaGetActiveObject(launchedPid) ?? TryAttachViaRotEnumeration(launchedPid);
                if (sw is not null)
                {
                    try
                    {
                        sw.Visible = true;
                        sw.UserControl = true;
                    }
                    catch
                    {
                        // Ignore transient COM busy flags while maximizing
                    }
                    EnsureVisibleAndMaximized(sw);
                    _boundApp = sw;
                    _boundPid = sw.GetProcessID();
                    long hwnd = ReadHwnd(sw);
                    _boundHwnd = hwnd != 0 ? hwnd : proc.MainWindowHandle.ToInt64();
                    return (_boundApp, "ok", false, "");
                }
            }

            Thread.Sleep(500);
        }

        return (
            null,
            "unavailable",
            false,
            $"Launched visible SLDWORKS.exe (PID {launchedPid}), but main window / COM ROT did not become ready within {clampedTimeout}s."
        );
    }

    private static ISldWorks? TryAttachViaGetActiveObject(int? targetPid)
    {
        foreach (string progId in ProgIdCandidates)
        {
            try
            {
                if (CLSIDFromProgID(progId, out Guid clsid) != 0) continue;
                if (GetActiveObject(ref clsid, IntPtr.Zero, out object obj) == 0 && obj is ISldWorks sw)
                {
                    if (!targetPid.HasValue || sw.GetProcessID() == targetPid.Value)
                    {
                        return sw;
                    }
                }
            }
            catch
            {
                // Try next ProgID
            }
        }
        return null;
    }

    private static ISldWorks? TryAttachViaRotEnumeration(int? targetPid)
    {
        if (GetRunningObjectTable(0, out IRunningObjectTable rot) != 0 ||
            CreateBindCtx(0, out IBindCtx ctx) != 0)
        {
            return null;
        }

        try
        {
            rot.EnumRunning(out IEnumMoniker enumMoniker);
            IMoniker[] monikers = new IMoniker[1];
            while (enumMoniker.Next(1, monikers, IntPtr.Zero) == 0)
            {
                IMoniker moniker = monikers[0];
                try
                {
                    moniker.GetDisplayName(ctx, null, out string displayName);
                    if (string.IsNullOrEmpty(displayName) ||
                        (!displayName.Contains("SldWorks", StringComparison.OrdinalIgnoreCase) &&
                         !displayName.Contains("SolidWorks", StringComparison.OrdinalIgnoreCase) &&
                         !displayName.Contains("F16137", StringComparison.OrdinalIgnoreCase)))
                    {
                        continue;
                    }
                    if (rot.GetObject(moniker, out object obj) == 0 && obj is ISldWorks sw)
                    {
                        if (!targetPid.HasValue || sw.GetProcessID() == targetPid.Value)
                        {
                            return sw;
                        }
                    }
                }
                catch
                {
                    // Skip unreadable moniker
                }
            }
        }
        finally
        {
            Marshal.ReleaseComObject(ctx);
            Marshal.ReleaseComObject(rot);
        }
        return null;
    }

    private Dictionary<string, object?> GetHealthOnSta()
    {
        var runningPids = DialogWatchdog.GetRunningSldWorksPids();
        var visibleWindows = _watchdog.GetVisibleSolidWorksWindows();

        if (_boundApp is not null)
        {
            try
            {
                _boundPid = _boundApp.GetProcessID();
                long hwnd = ReadHwnd(_boundApp);
                if (hwnd != 0) _boundHwnd = hwnd;
            }
            catch
            {
                _boundApp = null;
                _boundPid = null;
                _boundHwnd = null;
            }
        }

        return new()
        {
            ["status"] = "ok",
            ["backend"] = "dotnet",
            ["sldworks_running"] = runningPids.Count > 0,
            ["running_pids"] = runningPids,
            ["bound_pid"] = _boundPid,
            ["bound_hwnd"] = _boundHwnd,
            ["visible_sldworks_processes"] = visibleWindows,
            ["multiple_windows"] = visibleWindows.Count > 1 && !_boundPid.HasValue,
            ["desktop"] = GetCurrentDesktopName(),
        };
    }

    private static List<WhatsWrongItemDto> ReadWhatsWrong(IModelDocExtension ext)
    {
        bool ok = ext.GetWhatsWrong(out object featsObj, out object codesObj, out object warnsObj);
        if (!ok)
        {
            throw new InvalidOperationException("IModelDocExtension::GetWhatsWrong returned false.");
        }

        var items = new List<WhatsWrongItemDto>();
        if (featsObj is Array feats && codesObj is Array codes && warnsObj is Array warns)
        {
            int len = Math.Min(feats.Length, Math.Min(codes.Length, warns.Length));
            for (int i = 0; i < len; i++)
            {
                object? f = feats.GetValue(i);
                string fname = f is IFeature feat ? feat.Name : (f?.ToString() ?? $"Feature_{i}");
                int code = Convert.ToInt32(codes.GetValue(i) ?? 0);
                bool warn = Convert.ToBoolean(warns.GetValue(i) ?? false);
                items.Add(new WhatsWrongItemDto(fname, code, warn));
            }
        }
        return items;
    }

    private Dictionary<string, object?> InspectActiveOnSta(int? targetPid)
    {
        var runningPids = DialogWatchdog.GetRunningSldWorksPids();
        var visibleWindows = _watchdog.GetVisibleSolidWorksWindows();
        var dialogs = _watchdog.ScanSolidWorksDialogs(autoDismiss: false, targetPid: targetPid ?? _boundPid);

        var (swApp, connStatus, multipleWin, errMsg) = ResolveBoundSolidWorksOnSta(targetPid, allowSpawn: false);
        if (swApp is null)
        {
            return new()
            {
                ["status"] = connStatus,
                ["sldworks_running"] = runningPids.Count > 0,
                ["connected"] = false,
                ["bound_pid"] = _boundPid,
                ["bound_hwnd"] = _boundHwnd,
                ["running_pids"] = runningPids,
                ["visible_sldworks_processes"] = visibleWindows,
                ["multiple_windows"] = multipleWin,
                ["whats_wrong_count"] = null,
                ["dialogs_detected"] = dialogs,
                ["message"] = errMsg,
            };
        }

        if (swApp.ActiveDoc is not IModelDoc2 doc)
        {
            return new()
            {
                ["status"] = "blocked",
                ["sldworks_running"] = true,
                ["connected"] = true,
                ["bound_pid"] = _boundPid,
                ["bound_hwnd"] = _boundHwnd,
                ["running_pids"] = runningPids,
                ["visible_sldworks_processes"] = visibleWindows,
                ["multiple_windows"] = false,
                ["whats_wrong_count"] = null,
                ["dialogs_detected"] = dialogs,
                ["message"] = "SolidWorks is running, but no active document is open.",
            };
        }

        try
        {
            var items = ReadWhatsWrong(doc.Extension);
            string title = doc.GetTitle();
            string pathName = doc.GetPathName();
            int rawType = doc.GetType();
            string docType = rawType switch
            {
                (int)swDocumentTypes_e.swDocPART => "PART",
                (int)swDocumentTypes_e.swDocASSEMBLY => "ASSEMBLY",
                (int)swDocumentTypes_e.swDocDRAWING => "DRAWING",
                _ => "UNKNOWN",
            };
            string? cfgName = doc.ConfigurationManager?.ActiveConfiguration?.Name;
            return new()
            {
                ["status"] = "ok",
                ["sldworks_running"] = true,
                ["connected"] = true,
                ["bound_pid"] = _boundPid,
                ["bound_hwnd"] = _boundHwnd,
                ["running_pids"] = runningPids,
                ["visible_sldworks_processes"] = visibleWindows,
                ["multiple_windows"] = false,
                ["title"] = title,
                ["path_name"] = string.IsNullOrWhiteSpace(pathName) ? null : pathName,
                ["doc_type"] = docType,
                ["configuration"] = cfgName,
                ["units"] = doc.LengthUnit == 0 ? "mm" : $"swLengthUnit_{doc.LengthUnit}",
                ["whats_wrong_count"] = items.Count,
                ["whats_wrong_items"] = items,
                ["dialogs_detected"] = dialogs,
                ["message"] = $"Inspected active {docType} '{title}' ({items.Count} GetWhatsWrong item(s)).",
            };
        }
        catch (Exception ex)
        {
            return new()
            {
                ["status"] = "blocked",
                ["sldworks_running"] = true,
                ["connected"] = true,
                ["bound_pid"] = _boundPid,
                ["bound_hwnd"] = _boundHwnd,
                ["running_pids"] = runningPids,
                ["visible_sldworks_processes"] = visibleWindows,
                ["multiple_windows"] = false,
                ["whats_wrong_count"] = null,
                ["dialogs_detected"] = dialogs,
                ["message"] = $"SolidWorks document inspection blocked: {ex.Message}",
            };
        }
    }

    private Dictionary<string, object?> InspectAssemblyMatesOnSta(int? targetPid)
    {
        var runningPids = DialogWatchdog.GetRunningSldWorksPids();
        var visibleWindows = _watchdog.GetVisibleSolidWorksWindows();
        var dialogs = _watchdog.ScanSolidWorksDialogs(autoDismiss: false, targetPid: targetPid ?? _boundPid);

        var (swApp, connStatus, multipleWin, errMsg) = ResolveBoundSolidWorksOnSta(targetPid, allowSpawn: false);
        if (swApp is null)
        {
            return new()
            {
                ["status"] = connStatus,
                ["sldworks_running"] = runningPids.Count > 0,
                ["connected"] = false,
                ["bound_pid"] = _boundPid,
                ["bound_hwnd"] = _boundHwnd,
                ["running_pids"] = runningPids,
                ["visible_sldworks_processes"] = visibleWindows,
                ["multiple_windows"] = multipleWin,
                ["dialogs_detected"] = dialogs,
                ["message"] = errMsg,
            };
        }
        if (swApp.ActiveDoc is not IModelDoc2 doc)
        {
            return new()
            {
                ["status"] = "blocked",
                ["sldworks_running"] = true,
                ["connected"] = true,
                ["bound_pid"] = _boundPid,
                ["bound_hwnd"] = _boundHwnd,
                ["running_pids"] = runningPids,
                ["visible_sldworks_processes"] = visibleWindows,
                ["multiple_windows"] = false,
                ["dialogs_detected"] = dialogs,
                ["message"] = "No active SolidWorks document open.",
            };
        }
        if (doc.GetType() != (int)swDocumentTypes_e.swDocASSEMBLY || doc is not IAssemblyDoc asm)
        {
            return new()
            {
                ["status"] = "blocked",
                ["sldworks_running"] = true,
                ["connected"] = true,
                ["bound_pid"] = _boundPid,
                ["bound_hwnd"] = _boundHwnd,
                ["running_pids"] = runningPids,
                ["visible_sldworks_processes"] = visibleWindows,
                ["multiple_windows"] = false,
                ["title"] = doc.GetTitle(),
                ["dialogs_detected"] = dialogs,
                ["message"] = $"Active document '{doc.GetTitle()}' is not an ASSEMBLY.",
            };
        }

        try
        {
            var ww = ReadWhatsWrong(doc.Extension).ToDictionary(w => w.FeatureName, w => w);
            var comps = new List<Dictionary<string, object?>>();
            if (asm.GetComponents(false) is Array compArr)
            {
                foreach (object? item in compArr)
                {
                    if (item is IComponent2 c)
                    {
                        comps.Add(new()
                        {
                            ["name"] = c.Name2,
                            ["suppressed"] = c.IsSuppressed(),
                            ["fixed"] = c.IsFixed(),
                        });
                    }
                }
            }

            var mates = new List<Dictionary<string, object?>>();
            var conflicts = new List<string>();
            IFeature? feat = doc.FirstFeature() as IFeature;
            while (feat is not null)
            {
                if (string.Equals(feat.GetTypeName2(), "MateGroup", StringComparison.Ordinal))
                {
                    IFeature? sub = feat.GetFirstSubFeature() as IFeature;
                    while (sub is not null)
                    {
                        int err = sub.GetErrorCode2(out bool isWarn);
                        if (ww.TryGetValue(sub.Name, out var wwItem))
                        {
                            if (err == 0) err = wwItem.ErrorCode;
                            isWarn = isWarn || wwItem.IsWarning;
                        }
                        string mStatus = err == 0 ? "ok" : (isWarn ? "warning" : "error");
                        string? guidance = err == 0
                            ? null
                            : $"Mate '{sub.Name}' ({sub.GetTypeName2()}, code={err}) needs Master Skeleton alignment or slot relaxation.";
                        if (guidance is not null) conflicts.Add(guidance);

                        mates.Add(new()
                        {
                            ["name"] = sub.Name,
                            ["mate_type"] = sub.GetTypeName2(),
                            ["error_code"] = err,
                            ["status"] = mStatus,
                            ["resolution_guidance"] = guidance,
                        });
                        sub = sub.GetNextSubFeature() as IFeature;
                    }
                }
                feat = feat.GetNextFeature() as IFeature;
            }

            return new()
            {
                ["status"] = "ok",
                ["sldworks_running"] = true,
                ["connected"] = true,
                ["bound_pid"] = _boundPid,
                ["bound_hwnd"] = _boundHwnd,
                ["running_pids"] = runningPids,
                ["visible_sldworks_processes"] = visibleWindows,
                ["multiple_windows"] = false,
                ["title"] = doc.GetTitle(),
                ["component_count"] = comps.Count,
                ["components"] = comps,
                ["mate_count"] = mates.Count,
                ["error_mate_count"] = conflicts.Count,
                ["mates"] = mates,
                ["conflict_resolutions"] = conflicts,
                ["dialogs_detected"] = dialogs,
                ["message"] = $"Inspected assembly '{doc.GetTitle()}': {comps.Count} component(s), {mates.Count} mate(s).",
            };
        }
        catch (Exception ex)
        {
            return new()
            {
                ["status"] = "blocked",
                ["sldworks_running"] = true,
                ["connected"] = true,
                ["bound_pid"] = _boundPid,
                ["bound_hwnd"] = _boundHwnd,
                ["running_pids"] = runningPids,
                ["visible_sldworks_processes"] = visibleWindows,
                ["multiple_windows"] = false,
                ["dialogs_detected"] = dialogs,
                ["message"] = $"Assembly mate inspection blocked: {ex.Message}",
            };
        }
    }

    private BridgeExecutionResponse ExecuteOnSta(BridgeExecutionRequest req)
    {
        var runningPids = DialogWatchdog.GetRunningSldWorksPids();
        var visibleWindows = _watchdog.GetVisibleSolidWorksWindows();
        var dialogs = _watchdog.ScanSolidWorksDialogs(autoDismiss: false, targetPid: req.TargetPid ?? _boundPid);
        string action = req.Action.Trim().ToLowerInvariant();
        var p = req.Params ?? new Dictionary<string, JsonElement>();

        if (action == "launch_solidworks")
        {
            bool alreadyRunning = runningPids.Count > 0;
            int timeoutSec = GetInt(p, "timeout_sec", 60);
            string? explicitExe = GetString(p, "executable_path");
            var (launchedApp, lStatus, lMulti, lErr) = EnsureConnected(req.TargetPid, autoLaunch: true, timeoutSec: timeoutSec, executablePath: explicitExe);
            runningPids = DialogWatchdog.GetRunningSldWorksPids();
            visibleWindows = _watchdog.GetVisibleSolidWorksWindows();
            dialogs = _watchdog.ScanSolidWorksDialogs(autoDismiss: false, targetPid: req.TargetPid ?? _boundPid);
            if (launchedApp is null)
            {
                return new BridgeExecutionResponse(
                    lStatus, action, runningPids.Count > 0, false,
                    _boundPid, _boundHwnd, runningPids, visibleWindows, lMulti,
                    new(), null, null, new(), false, dialogs, lErr);
            }
            return new BridgeExecutionResponse(
                "ok", action, true, true,
                _boundPid, _boundHwnd, runningPids, visibleWindows, false,
                new()
                {
                    ["already_running"] = alreadyRunning,
                    ["launched"] = !alreadyRunning,
                    ["bound_pid"] = _boundPid,
                    ["bound_hwnd"] = _boundHwnd,
                    ["executable_path"] = FindSolidWorksExecutable(explicitExe),
                },
                null, null, new(), false, dialogs,
                alreadyRunning
                    ? $"Reused existing SolidWorks window (PID {_boundPid})."
                    : $"Launched and bound visible SolidWorks window (PID {_boundPid}).");
        }

        bool autoLaunchAllowed = req.AllowSpawn || action is "launch_solidworks" or "new_part" or "new_assembly";
        var (swApp, connStatus, multipleWin, errMsg) = EnsureConnected(req.TargetPid, autoLaunch: autoLaunchAllowed);
        if (swApp is null)
        {
            return new BridgeExecutionResponse(
                connStatus, action, runningPids.Count > 0, false,
                _boundPid, _boundHwnd, runningPids, visibleWindows, multipleWin,
                new(), null, null, new(), false, dialogs, errMsg);
        }

        runningPids = DialogWatchdog.GetRunningSldWorksPids();
        visibleWindows = _watchdog.GetVisibleSolidWorksWindows();

        if (action is "new_part" or "new_assembly")
        {
            int prefIdx = action == "new_part"
                ? (int)swUserPreferenceStringValue_e.swDefaultTemplatePart
                : (int)swUserPreferenceStringValue_e.swDefaultTemplateAssembly;
            string tpl = GetString(p, "template_path") ?? swApp.GetUserPreferenceStringValue(prefIdx);
            if (string.IsNullOrWhiteSpace(tpl))
            {
                return new BridgeExecutionResponse(
                    "blocked", action, true, true, _boundPid, _boundHwnd, runningPids, visibleWindows, false,
                    new(), null, null, new(), false, dialogs,
                    $"SolidWorks default template (pref {prefIdx}) is empty.");
            }
            if (swApp.NewDocument(tpl, 0, 0, 0) is not IModelDoc2 created)
            {
                return new BridgeExecutionResponse(
                    "blocked", action, true, true, _boundPid, _boundHwnd, runningPids, visibleWindows, false,
                    new(), null, null, new(), false, dialogs,
                    "NewDocument returned null.");
            }

            _watchdog.DismissWelcomeModals(_boundPid);
            EnsureVisibleAndMaximized(swApp);
            int actErr = 0;
            try
            {
                swApp.ActivateDoc3(created.GetTitle(), false, (int)swRebuildOnActivation_e.swUserDecision, ref actErr);
            }
            catch
            {
                // Ignore ActivateDoc3 error if already active
            }

            return new BridgeExecutionResponse(
                "ok", action, true, true, _boundPid, _boundHwnd, runningPids, visibleWindows, false,
                new() { ["title"] = created.GetTitle(), ["template_path"] = tpl, ["activate_errors"] = actErr },
                0, 0, new(), false, dialogs, $"Created '{created.GetTitle()}' in PID {_boundPid}.");
        }

        if (action == "list_open_docs")
        {
            var docsList = new List<Dictionary<string, object?>>();
            if (swApp.GetDocuments() is object[] rawDocs)
            {
                foreach (object? item in rawDocs)
                {
                    if (item is IModelDoc2 d)
                    {
                        docsList.Add(new()
                        {
                            ["title"] = d.GetTitle(),
                            ["path"] = d.GetPathName(),
                            ["doc_type"] = d.GetType(),
                            ["visible"] = d.Visible,
                        });
                    }
                }
            }
            return new BridgeExecutionResponse(
                "ok", action, true, true, _boundPid, _boundHwnd, runningPids, visibleWindows, false,
                new() { ["count"] = docsList.Count, ["documents"] = docsList },
                null, null, new(), false, dialogs, $"Found {docsList.Count} open SolidWorks document(s).");
        }

        if (action == "close_all_scratch_docs")
        {
            var keepTitles = new List<string>();
            if (p.TryGetValue("keep_titles", out var ktEl) && ktEl.ValueKind == JsonValueKind.Array)
            {
                foreach (var item in ktEl.EnumerateArray())
                {
                    if (item.ValueKind == JsonValueKind.String && !string.IsNullOrWhiteSpace(item.GetString()))
                        keepTitles.Add(item.GetString()!.Trim());
                }
            }
            bool unsavedOnly = GetBool(p, "unsaved_only", keepTitles.Count == 0);
            var closedTitles = new List<string>();
            var keptTitles = new List<string>();

            if (swApp.GetDocuments() is object[] rawDocs)
            {
                // Snapshot titles first since CloseDoc mutates open documents collection
                var snapshot = new List<(string Title, string Path)>();
                foreach (object? item in rawDocs)
                {
                    if (item is IModelDoc2 d)
                    {
                        snapshot.Add((d.GetTitle() ?? string.Empty, d.GetPathName() ?? string.Empty));
                    }
                }
                foreach (var (docTitle, docPath) in snapshot)
                {
                    if (string.IsNullOrWhiteSpace(docTitle)) continue;
                    string stem = Path.GetFileNameWithoutExtension(docTitle);
                    bool shouldKeep = keepTitles.Any(k =>
                        docTitle.Equals(k, StringComparison.OrdinalIgnoreCase)
                        || stem.Equals(Path.GetFileNameWithoutExtension(k), StringComparison.OrdinalIgnoreCase)
                        || docTitle.StartsWith(k, StringComparison.OrdinalIgnoreCase));
                    if (shouldKeep || (unsavedOnly && !string.IsNullOrWhiteSpace(docPath)))
                    {
                        keptTitles.Add(docTitle);
                        continue;
                    }
                    swApp.CloseDoc(docTitle);
                    closedTitles.Add(docTitle);
                }
            }
            return new BridgeExecutionResponse(
                "ok", action, true, true, _boundPid, _boundHwnd, runningPids, visibleWindows, false,
                new() { ["closed_count"] = closedTitles.Count, ["closed_titles"] = closedTitles, ["kept_titles"] = keptTitles },
                null, null, new(), false, dialogs,
                $"Closed {closedTitles.Count} document(s), kept {keptTitles.Count}.");
        }

        if (action == "close_doc")
        {
            string? closeName = GetString(p, "name");
            if (string.IsNullOrWhiteSpace(closeName))
            {
                if (swApp.ActiveDoc is IModelDoc2 activeToClose)
                {
                    closeName = activeToClose.GetTitle();
                }
            }
            if (string.IsNullOrWhiteSpace(closeName))
            {
                return new BridgeExecutionResponse(
                    "ok", action, true, true, _boundPid, _boundHwnd, runningPids, visibleWindows, false,
                    new() { ["closed"] = false }, null, null, new(), false, dialogs, "No open document to close.");
            }
            swApp.CloseDoc(closeName);
            return new BridgeExecutionResponse(
                "ok", action, true, true, _boundPid, _boundHwnd, runningPids, visibleWindows, false,
                new() { ["closed"] = true, ["title"] = closeName },
                null, null, new(), false, dialogs, $"Closed '{closeName}'.");
        }

        if (swApp.ActiveDoc is not IModelDoc2 doc)
        {
            return new BridgeExecutionResponse(
                "blocked", action, true, true, _boundPid, _boundHwnd, runningPids, visibleWindows, false,
                new(), null, null, new(), false, dialogs,
                $"No active SolidWorks document open for action '{action}'.");
        }

        List<WhatsWrongItemDto> beforeItems;
        try
        {
            beforeItems = ReadWhatsWrong(doc.Extension);
        }
        catch (Exception ex)
        {
            return new BridgeExecutionResponse(
                "blocked", action, true, true, _boundPid, _boundHwnd, runningPids, visibleWindows, false,
                new(), null, null, new(), false, dialogs,
                $"Pre-action GetWhatsWrong failed: {ex.Message}");
        }

        Dictionary<string, object?> data;
        try
        {
            data = DispatchDocAction(action, swApp, doc, p);
        }
        catch (Exception ex)
        {
            return new BridgeExecutionResponse(
                "blocked", action, true, true, _boundPid, _boundHwnd, runningPids, visibleWindows, false,
                new(), beforeItems.Count, null, new(), false, dialogs,
                $"COM execution failed for '{action}': {ex.Message}");
        }

        List<WhatsWrongItemDto> afterItems = ReadWhatsWrong(doc.Extension);
        var newErrors = DiffNewErrors(beforeItems, afterItems);
        bool isReadOnly = action is "set_view" or "zoom_to_fit" or "graphics_redraw" or "list_equations" or "check_interference";

        if (!isReadOnly && newErrors.Count > 0)
        {
            if (req.RollbackOnError)
            {
                doc.EditUndo2(1);
                doc.ForceRebuild3(false);
                return new BridgeExecutionResponse(
                    "rolled_back", action, true, true, _boundPid, _boundHwnd, runningPids, visibleWindows, false,
                    data, beforeItems.Count, afterItems.Count, newErrors, true, dialogs,
                    $"Rolled back '{action}' via EditUndo2 due to {newErrors.Count} new GetWhatsWrong error(s).");
            }
            return new BridgeExecutionResponse(
                "blocked", action, true, true, _boundPid, _boundHwnd, runningPids, visibleWindows, false,
                data, beforeItems.Count, afterItems.Count, newErrors, false, dialogs,
                $"Action '{action}' introduced {newErrors.Count} GetWhatsWrong error(s).");
        }

        return new BridgeExecutionResponse(
            "ok", action, true, true, _boundPid, _boundHwnd, runningPids, visibleWindows, false,
            data, beforeItems.Count, afterItems.Count, new(), false, dialogs,
            $"Executed '{action}' successfully via .NET COM (PID {_boundPid}).");
    }

    private static Dictionary<string, object?> DispatchDocAction(
        string action,
        ISldWorks swApp,
        IModelDoc2 doc,
        Dictionary<string, JsonElement> p)
    {
        var ext = doc.Extension;
        var sk = doc.SketchManager;
        var fm = doc.FeatureManager;

        switch (action)
        {
            case "rebuild":
                return new() { ["rebuilt"] = doc.ForceRebuild3(GetBool(p, "top_only", false)) };

            case "save_doc":
            {
                string? savePath = GetString(p, "path");
                int errs = 0, warns = 0;
                bool saved;
                if (!string.IsNullOrWhiteSpace(savePath))
                {
                    string full = Path.GetFullPath(savePath);
                    Directory.CreateDirectory(Path.GetDirectoryName(full)!);
                    saved = ext.SaveAs3(full, 0, (int)swSaveAsOptions_e.swSaveAsOptions_Silent, null, null, ref errs, ref warns);
                    return new() { ["saved"] = saved, ["path"] = full, ["errors"] = errs, ["warnings"] = warns };
                }
                saved = doc.Save3((int)swSaveAsOptions_e.swSaveAsOptions_Silent, ref errs, ref warns);
                return new() { ["saved"] = saved, ["path"] = doc.GetPathName(), ["errors"] = errs, ["warnings"] = warns };
            }

            case "export_step":
            {
                string outPath = Path.GetFullPath(RequireString(p, "output_path"));
                Directory.CreateDirectory(Path.GetDirectoryName(outPath)!);
                int stepAp = GetInt(p, "step_ap", 214);
                int prevAp = swApp.GetUserPreferenceIntegerValue((int)swUserPreferenceIntegerValue_e.swStepAP);
                swApp.SetUserPreferenceIntegerValue((int)swUserPreferenceIntegerValue_e.swStepAP, stepAp);
                try
                {
                    int errs = 0, warns = 0;
                    bool saved = ext.SaveAs3(outPath, 0, (int)swSaveAsOptions_e.swSaveAsOptions_Silent, null, null, ref errs, ref warns);
                    return new() { ["saved"] = saved, ["output_path"] = outPath, ["errors"] = errs, ["warnings"] = warns };
                }
                finally
                {
                    swApp.SetUserPreferenceIntegerValue((int)swUserPreferenceIntegerValue_e.swStepAP, prevAp);
                }
            }

            case "start_sketch":
            {
                string plane = GetString(p, "plane_name") ?? "Front Plane";
                bool is3d = GetBool(p, "is_3d", false);
                if (!is3d) ext.SelectByID2(plane, "PLANE", 0, 0, 0, false, 0, null, 0);
                sk.AddToDB = true;
                if (is3d) sk.Insert3DSketch(true); else sk.InsertSketch(true);
                return new() { ["sketch_active"] = true, ["AddToDB"] = true };
            }

            case "exit_sketch":
            {
                sk.AddToDB = false;
                ISketch? closedSketch = sk.ActiveSketch;
                int statusBeforeExit = closedSketch?.GetConstrainedStatus() ?? 0;
                try
                {
                    sk.InsertSketch(true);
                }
                finally
                {
                    sk.AddToDB = false;
                }
                int constrainedStatus = closedSketch?.GetConstrainedStatus() ?? statusBeforeExit;
                return new()
                {
                    ["sketch_closed"] = true,
                    ["status_before_exit"] = statusBeforeExit,
                    ["constrained_status"] = constrainedStatus,
                    ["is_fully_defined"] = constrainedStatus == (int)swConstrainedStatus_e.swFullyConstrained,
                };
            }

            case "sketch_defined_circle":
            {
                double diaM = GetDouble(p, "diameter_mm") * MmToM, rO = diaM * 0.5;
                double inM = p.ContainsKey("inner_diameter_mm") ? GetDouble(p, "inner_diameter_mm", 0) * MmToM : 0.0;
                string plane = GetString(p, "plane_name") ?? "Top Plane";
                if (GetBool(p, "auto_sketch", true) && sk.ActiveSketch is null) { ext.SelectByID2(plane, "PLANE", 0, 0, 0, false, 0, null, 0); sk.AddToDB = true; sk.InsertSketch(true); }
                int dims = 0; bool origOk = false;
                bool prevT = swApp.GetUserPreferenceToggle((int)swUserPreferenceToggle_e.swInputDimValOnCreate);
                swApp.SetUserPreferenceToggle((int)swUserPreferenceToggle_e.swInputDimValOnCreate, false);
                try {
                    sk.AddToDB = true;
                    var c1 = (ISketchArc)sk.CreateCircleByRadius(0, 0, 0, rO); var p1 = (ISketchPoint)c1.GetCenterPoint2();
                    ISketchArc? c2 = inM > 0 ? (ISketchArc)sk.CreateCircleByRadius(0, 0, 0, inM * 0.5) : null;
                    sk.AddToDB = false;
                    doc.ClearSelection2(true); p1.Select4(false, null);
                    origOk = ext.SelectByID2("Point1@Origin", "EXTSKETCHPOINT", 0, 0, 0, true, 0, null, 0) || ext.SelectByID2("", "EXTSKETCHPOINT", 0, 0, 0, true, 0, null, 0);
                    if (origOk) doc.SketchAddConstraints("sgCOINCIDENT"); else { doc.ClearSelection2(true); p1.Select4(false, null); doc.SketchAddConstraints("sgFIXED"); }
                    doc.ClearSelection2(true); ((ISketchSegment)c1).Select4(false, null);
                    if (AddDrivingDimension(swApp, doc, rO * 1.4, rO * 1.4, diaM)) dims++;
                    if (c2 is not null) {
                        CoincidentPoints(doc, (ISketchPoint)c2.GetCenterPoint2(), p1);
                        doc.ClearSelection2(true); ((ISketchSegment)c2).Select4(false, null);
                        if (AddDrivingDimension(swApp, doc, -rO * 1.4, rO * 1.4, inM)) dims++;
                    }
                    doc.ClearSelection2(true);
                } finally { sk.AddToDB = false; swApp.SetUserPreferenceToggle((int)swUserPreferenceToggle_e.swInputDimValOnCreate, prevT); }
                int st = sk.ActiveSketch?.GetConstrainedStatus() ?? 0;
                return new() { ["created"] = "defined_circle", ["dims_added"] = dims, ["origin_coincident"] = origOk, ["constrained_status"] = st, ["is_fully_defined"] = st == (int)swConstrainedStatus_e.swFullyConstrained };
            }
            case "select_by_id":
            {
                bool ok = ext.SelectByID2(GetString(p, "name") ?? "", RequireString(p, "type"), GetDouble(p, "x_mm", 0) * MmToM, GetDouble(p, "y_mm", 0) * MmToM, GetDouble(p, "z_mm", 0) * MmToM, GetBool(p, "append", false), GetInt(p, "mark", 0), null, 0);
                return new() { ["selected"] = ok };
            }
            case "select_by_ray":
            {
                double[] ro = GetDoubleArray3(p, "origin_mm"), rd = GetDoubleArray3(p, "dir");
                bool ok = ext.SelectByRay(ro[0] * MmToM, ro[1] * MmToM, ro[2] * MmToM, rd[0], rd[1], rd[2], GetDouble(p, "ray_radius_mm", 2.0) * MmToM, GetInt(p, "type_wanted", (int)swSelectType_e.swSelFACES), GetBool(p, "append", false), GetInt(p, "mark", 0), 0);
                return new() { ["selected"] = ok };
            }
            case "fillet":
            {
                double rM = GetDouble(p, "radius_mm") * MmToM;
                if (p.ContainsKey("ray_origin_mm") && p.ContainsKey("ray_dir")) {
                    double[] ro = GetDoubleArray3(p, "ray_origin_mm"), rd = GetDoubleArray3(p, "ray_dir");
                    doc.ClearSelection2(true);
                    if (!ext.SelectByRay(ro[0] * MmToM, ro[1] * MmToM, ro[2] * MmToM, rd[0], rd[1], rd[2], 2.5 * MmToM, GetInt(p, "type_wanted", (int)swSelectType_e.swSelFACES), false, 1, 0))
                        throw new InvalidOperationException("Fillet SelectByRay missed target.");
                }
                doc.FeatureFillet2(rM, false, false, false, 0, 0, 0); doc.ClearSelection2(true);
                return new() { ["fillet_radius_m"] = rM };
            }
            case "shell":
            {
                double tM = GetDouble(p, "thickness_mm") * MmToM; bool outw = GetBool(p, "outward", false);
                if (p.TryGetValue("open_face_rays", out var arr) && arr.ValueKind == JsonValueKind.Array) {
                    doc.ClearSelection2(true); bool app = false;
                    foreach (var it in arr.EnumerateArray()) {
                        var o = it.GetProperty("origin_mm"); var d = it.GetProperty("dir");
                        if (!ext.SelectByRay(o[0].GetDouble() * MmToM, o[1].GetDouble() * MmToM, o[2].GetDouble() * MmToM, d[0].GetDouble(), d[1].GetDouble(), d[2].GetDouble(), 2.5 * MmToM, (int)swSelectType_e.swSelFACES, app, 1, 0))
                            throw new InvalidOperationException("Shell SelectByRay missed face.");
                        app = true;
                    }
                }
                doc.InsertFeatureShell(tM, outw); doc.ClearSelection2(true);
                return new() { ["shell_thickness_m"] = tM, ["outward"] = outw };
            }
            case "revolve_boss":
            {
                double aR = GetDouble(p, "angle_deg", 360.0) * Math.PI / 180.0;
                IFeature? f = fm.FeatureRevolve2(true, true, false, false, false, false, (int)swEndConditions_e.swEndCondBlind, 0, aR, 0, false, false, 0, 0, 0, 0, 0, GetBool(p, "merge", true), true, true);
                if (f is null) throw new InvalidOperationException("FeatureRevolve2 returned null.");
                return new() { ["feature"] = f.Name };
            }
            case "sketch_slot":
            {
                sk.AddToDB = true;
                double x1 = GetDouble(p, "x1_mm") * MmToM, y1 = GetDouble(p, "y1_mm") * MmToM;
                double x2 = GetDouble(p, "x2_mm") * MmToM, y2 = GetDouble(p, "y2_mm") * MmToM;
                double w = GetDouble(p, "width_mm") * MmToM;
                bool addDim = GetBool(p, "add_dimension", true);
                bool prevToggle = swApp.GetUserPreferenceToggle((int)swUserPreferenceToggle_e.swInputDimValOnCreate);
                swApp.SetUserPreferenceToggle((int)swUserPreferenceToggle_e.swInputDimValOnCreate, false);
                try
                {
                    sk.CreateSketchSlot(0, 0, w, x1, y1, 0, x2, y2, 0, 0, 0, 0, 1, addDim);
                }
                finally
                {
                    swApp.SetUserPreferenceToggle((int)swUserPreferenceToggle_e.swInputDimValOnCreate, prevToggle);
                }
                return new() { ["created"] = "slot", ["width_m"] = w };
            }

            case "add_sketch_relation":
            {
                sk.AddToDB = false;
                string rel = RequireString(p, "relation_type");
                doc.SketchAddConstraints(rel);
                return new() { ["relation_added"] = rel };
            }

            case "add_dimension":
            {
                sk.AddToDB = false;
                double valM = GetDouble(p, "value_mm") * MmToM;
                double xm = GetDouble(p, "x_mm", 10.0) * MmToM;
                double ym = GetDouble(p, "y_mm", 10.0) * MmToM;
                bool dimAdded = AddDrivingDimension(swApp, doc, xm, ym, valM);
                return new() { ["dimension_value_m"] = valM, ["dim_added"] = dimAdded };
            }

            case "sketch_defined_link":
            {
                double lenM = GetDouble(p, "L_mm") * MmToM;
                double widthM = GetDouble(p, "W_mm") * MmToM;
                double holeDiaM = GetDouble(p, "hole_dia_mm") * MmToM;
                double rOuter = widthM * 0.5;
                double rHole = holeDiaM * 0.5;
                string plane = GetString(p, "plane_name") ?? "Front Plane";
                bool autoSketch = GetBool(p, "auto_sketch", true);

                if (autoSketch && sk.ActiveSketch is null)
                {
                    ext.SelectByID2(plane, "PLANE", 0, 0, 0, false, 0, null, 0);
                    sk.AddToDB = true;
                    sk.InsertSketch(true);
                }

                int dimsAdded = 0;
                bool originCoincident = false;
                bool prevToggle = swApp.GetUserPreferenceToggle((int)swUserPreferenceToggle_e.swInputDimValOnCreate);
                swApp.SetUserPreferenceToggle((int)swUserPreferenceToggle_e.swInputDimValOnCreate, false);
                try
                {
                    // Create all geometry directly in sketch DB first (fast, zero snapping side-effects)
                    sk.AddToDB = true;
                    var c1 = (ISketchArc)sk.CreateCircleByRadius(0, 0, 0, rHole);
                    var c1Center = (ISketchPoint)c1.GetCenterPoint2();
                    var c2 = (ISketchArc)sk.CreateCircleByRadius(lenM, 0, 0, rHole);
                    var c2Center = (ISketchPoint)c2.GetCenterPoint2();
                    var aLeft = (ISketchArc)sk.CreateArc(0, 0, 0, 0, rOuter, 0, 0, -rOuter, 0, 1);
                    var aRight = (ISketchArc)sk.CreateArc(lenM, 0, 0, lenM, -rOuter, 0, lenM, rOuter, 0, 1);
                    var lTop = (ISketchLine)sk.CreateLine(0, rOuter, 0, lenM, rOuter, 0);
                    var lBot = (ISketchLine)sk.CreateLine(lenM, -rOuter, 0, 0, -rOuter, 0);

                    // Disable AddToDB immediately so SolidWorks solves all constraints and driving dimensions
                    sk.AddToDB = false;

                    // Anchor c1Center to Origin
                    doc.ClearSelection2(true);
                    c1Center.Select4(false, null);
                    bool origSel = ext.SelectByID2("Point1@Origin", "EXTSKETCHPOINT", 0, 0, 0, true, 0, null, 0);
                    if (!origSel)
                    {
                        origSel = ext.SelectByID2("", "EXTSKETCHPOINT", 0, 0, 0, true, 0, null, 0);
                    }
                    originCoincident = origSel;
                    if (origSel)
                    {
                        doc.SketchAddConstraints("sgCOINCIDENT");
                    }
                    else
                    {
                        doc.ClearSelection2(true);
                        c1Center.Select4(false, null);
                        doc.SketchAddConstraints("sgFIXED");
                    }

                    // Pin 1 diameter dimension
                    doc.ClearSelection2(true);
                    ((ISketchSegment)c1).Select4(false, null);
                    if (AddDrivingDimension(swApp, doc, -rOuter * 1.4, -rOuter * 1.4, holeDiaM))
                    {
                        dimsAdded++;
                    }

                    // Pin 2 horizontal with Pin 1, equal diameter, center-to-center length L_mm
                    doc.ClearSelection2(true);
                    c1Center.Select4(false, null);
                    c2Center.Select4(true, null);
                    doc.SketchAddConstraints("sgHORIZONTALPOINTS2D");

                    doc.ClearSelection2(true);
                    ((ISketchSegment)c1).Select4(false, null);
                    ((ISketchSegment)c2).Select4(true, null);
                    doc.SketchAddConstraints("sgSAMELENGTH");

                    doc.ClearSelection2(true);
                    c1Center.Select4(false, null);
                    c2Center.Select4(true, null);
                    if (AddDrivingDimension(swApp, doc, lenM * 0.5, -rOuter * 1.8, lenM))
                    {
                        dimsAdded++;
                    }

                    // Coincident arc centers to pin centers
                    CoincidentPoints(doc, (ISketchPoint)aLeft.GetCenterPoint2(), c1Center);
                    CoincidentPoints(doc, (ISketchPoint)aRight.GetCenterPoint2(), c2Center);

                    // Coincident all 4 arc-line junction vertices
                    CoincidentPoints(doc, lTop.GetStartPoint2(), aLeft.GetStartPoint2());
                    CoincidentPoints(doc, lTop.GetEndPoint2(), aRight.GetEndPoint2());
                    CoincidentPoints(doc, lBot.GetStartPoint2(), aRight.GetStartPoint2());
                    CoincidentPoints(doc, lBot.GetEndPoint2(), aLeft.GetEndPoint2());

                    // Horizontal top edge + tangent joints
                    doc.ClearSelection2(true);
                    ((ISketchSegment)lTop).Select4(false, null);
                    doc.SketchAddConstraints("sgHORIZONTAL2D");

                    TangentSegs(doc, (ISketchSegment)lTop, (ISketchSegment)aLeft);
                    TangentSegs(doc, (ISketchSegment)lTop, (ISketchSegment)aRight);
                    TangentSegs(doc, (ISketchSegment)lBot, (ISketchSegment)aRight);
                    TangentSegs(doc, (ISketchSegment)lBot, (ISketchSegment)aLeft);

                    // Width dimension W_mm across lTop and lBot (fallback to aLeft radius = rOuter)
                    doc.ClearSelection2(true);
                    ((ISketchSegment)lTop).Select4(false, null);
                    ((ISketchSegment)lBot).Select4(true, null);
                    if (AddDrivingDimension(swApp, doc, lenM * 0.5, rOuter * 1.8, widthM))
                    {
                        dimsAdded++;
                    }
                    else
                    {
                        doc.ClearSelection2(true);
                        ((ISketchSegment)aLeft).Select4(false, null);
                        if (AddDrivingDimension(swApp, doc, -rOuter * 1.6, rOuter * 1.4, rOuter))
                        {
                            dimsAdded++;
                        }
                    }
                    doc.ClearSelection2(true);
                }
                finally
                {
                    sk.AddToDB = false;
                    swApp.SetUserPreferenceToggle((int)swUserPreferenceToggle_e.swInputDimValOnCreate, prevToggle);
                }

                ISketch? activeSk = sk.ActiveSketch;
                int constrained = activeSk?.GetConstrainedStatus() ?? 0;
                int underdefinedCount = 0;
                if (constrained != (int)swConstrainedStatus_e.swFullyConstrained && activeSk is not null)
                {
                    if (activeSk.GetSketchPoints2() is object[] pts)
                    {
                        foreach (var obj in pts)
                        {
                            if (obj is ISketchPoint sp && sp.Status == (int)swConstrainedStatus_e.swUnderConstrained)
                            {
                                underdefinedCount++;
                            }
                        }
                    }
                    if (activeSk.GetSketchSegments() is object[] segs)
                    {
                        foreach (var obj in segs)
                        {
                            if (obj is ISketchSegment ss && ss.Status == (int)swConstrainedStatus_e.swUnderConstrained)
                            {
                                underdefinedCount++;
                            }
                        }
                    }
                }
                return new()
                {
                    ["created"] = "defined_link",
                    ["L_m"] = lenM,
                    ["W_m"] = widthM,
                    ["hole_dia_m"] = holeDiaM,
                    ["dims_added"] = dimsAdded,
                    ["origin_coincident"] = originCoincident,
                    ["underdefined_count"] = underdefinedCount,
                    ["constrained_status"] = constrained,
                    ["is_fully_defined"] = constrained == (int)swConstrainedStatus_e.swFullyConstrained,
                };
            }

            case "sketch_rectangle":
            {
                sk.AddToDB = true;
                double x1 = GetDouble(p, "x1_mm") * MmToM, y1 = GetDouble(p, "y1_mm") * MmToM;
                double x2 = GetDouble(p, "x2_mm") * MmToM, y2 = GetDouble(p, "y2_mm") * MmToM;
                if (GetBool(p, "centered", false)) sk.CreateCenterRectangle(x1, y1, 0, x2, y2, 0);
                else sk.CreateCornerRectangle(x1, y1, 0, x2, y2, 0);
                return new() { ["created"] = "rectangle" };
            }

            case "sketch_circle":
            {
                sk.AddToDB = true;
                double cx = GetDouble(p, "cx_mm") * MmToM, cy = GetDouble(p, "cy_mm") * MmToM;
                double r = p.ContainsKey("radius_mm")
                    ? GetDouble(p, "radius_mm") * MmToM
                    : (GetDouble(p, "diameter_mm") * 0.5) * MmToM;
                sk.CreateCircleByRadius(cx, cy, 0, r);
                return new() { ["created"] = "circle", ["radius_m"] = r };
            }

            case "sketch_line":
            {
                sk.AddToDB = true;
                sk.CreateLine(
                    GetDouble(p, "x1_mm") * MmToM, GetDouble(p, "y1_mm") * MmToM, GetDouble(p, "z1_mm", 0) * MmToM,
                    GetDouble(p, "x2_mm") * MmToM, GetDouble(p, "y2_mm") * MmToM, GetDouble(p, "z2_mm", 0) * MmToM);
                return new() { ["created"] = "line" };
            }

            case "sketch_centerline":
            {
                sk.AddToDB = true;
                sk.CreateCenterLine(
                    GetDouble(p, "x1_mm") * MmToM, GetDouble(p, "y1_mm") * MmToM, 0,
                    GetDouble(p, "x2_mm") * MmToM, GetDouble(p, "y2_mm") * MmToM, 0);
                return new() { ["created"] = "centerline" };
            }

            case "extrude_boss":
            {
                double depthM = GetDouble(p, "depth_mm") * MmToM;
                double draftRad = GetDouble(p, "draft_deg", 0) * Math.PI / 180.0;
                bool draftOutward = GetBool(p, "draft_outward", false);
                bool mid = GetBool(p, "mid_plane", false);
                bool flip = GetBool(p, "flip", false);
                bool merge = GetBool(p, "merge", true);
                IFeature? feat = fm.FeatureExtrusion2(
                    !mid, flip, false,
                    (int)swEndConditions_e.swEndCondBlind,
                    mid ? (int)swEndConditions_e.swEndCondBlind : 0,
                    mid ? depthM * 0.5 : depthM,
                    mid ? depthM * 0.5 : 0,
                    draftRad > 0, false, draftOutward, false, draftRad, 0,
                    false, false, false, false, merge, true, true, 0, 0, false);
                if (feat is null)
                {
                    throw new InvalidOperationException("FeatureExtrusion2 returned null (verify active/selected closed sketch).");
                }
                return new() { ["feature"] = feat.Name, ["depth_m"] = depthM };
            }

            case "extrude_cut":
            {
                double depthM = GetDouble(p, "depth_mm", 10) * MmToM;
                bool thru = GetBool(p, "through_all", false);
                bool flipSide = GetBool(p, "flip", false);
                bool flipDir = GetBool(p, "flip_direction", false);
                double draftRad = GetDouble(p, "draft_deg", 0) * Math.PI / 180.0;
                int endCond = thru ? (int)swEndConditions_e.swEndCondThroughAll : (int)swEndConditions_e.swEndCondBlind;
                IFeature? feat = fm.FeatureCut4(
                    !thru, flipSide, flipDir,
                    endCond, thru ? endCond : 0,
                    depthM, thru ? depthM : 0,
                    draftRad > 0, draftRad > 0, false, false, draftRad, draftRad,
                    false, false, false, false, false, true, true, true, true, false, 0, 0, false, false);
                if (feat is null && !thru && !p.ContainsKey("flip_direction"))
                {
                    feat = fm.FeatureCut4(
                        true, flipSide, !flipDir,
                        endCond, 0, depthM, 0,
                        draftRad > 0, false, false, false, draftRad, 0,
                        false, false, false, false, false, true, true, true, true, false, 0, 0, false, false);
                }
                if (feat is null)
                {
                    throw new InvalidOperationException("FeatureCut4 returned null (cut contour did not intersect solid or sketch was unselected).");
                }
                return new() { ["feature"] = feat.Name, ["depth_m"] = depthM, ["through_all"] = thru };
            }

            case "chamfer":
            {
                double wM = GetDouble(p, "width_mm") * MmToM;
                double aRad = GetDouble(p, "angle_deg", 45) * Math.PI / 180.0;
                fm.InsertFeatureChamfer(4, 1, wM, aRad, 0, 0, 0, 0);
                return new() { ["feature"] = "chamfer", ["width_m"] = wM };
            }

            case "set_global_variable":
            {
                string name = RequireString(p, "name");
                double val = GetDouble(p, "value");
                string unit = GetString(p, "unit") ?? "mm";
                string expr = $"\"{name}\" = {val}{unit}";
                IEquationMgr eqMgr = doc.GetEquationMgr();
                int cnt = eqMgr.GetCount();
                bool replaced = false;
                for (int i = 0; i < cnt; i++)
                {
                    if (eqMgr.get_Equation(i).TrimStart().StartsWith($"\"{name}\"", StringComparison.Ordinal))
                    {
                        eqMgr.Delete(i);
                        eqMgr.Add2(-1, expr, true);
                        replaced = true;
                        break;
                    }
                }
                if (!replaced) eqMgr.Add2(-1, expr, true);
                doc.ForceRebuild3(false);
                return new() { ["expression"] = expr, ["replaced"] = replaced };
            }

            case "add_equation":
            {
                string expr = RequireString(p, "expression");
                IEquationMgr eqMgr = doc.GetEquationMgr();
                eqMgr.Add2(-1, expr, GetBool(p, "solve_order", true));
                doc.ForceRebuild3(false);
                return new() { ["expression"] = expr };
            }

            case "list_equations":
            {
                IEquationMgr eqMgr = doc.GetEquationMgr();
                int cnt = eqMgr.GetCount();
                var list = new List<Dictionary<string, object?>>();
                for (int i = 0; i < cnt; i++)
                {
                    list.Add(new()
                    {
                        ["index"] = i,
                        ["equation"] = eqMgr.get_Equation(i),
                        ["value"] = eqMgr.get_Value(i),
                    });
                }
                return new() { ["count"] = cnt, ["equations"] = list };
            }

            case "insert_component":
            {
                if (doc is not IAssemblyDoc asm) throw new InvalidOperationException("insert_component requires active ASSEMBLY.");
                string cpath = Path.GetFullPath(RequireString(p, "component_path"));
                double xm = GetDouble(p, "x_mm", 0) * MmToM;
                double ym = GetDouble(p, "y_mm", 0) * MmToM;
                double zm = GetDouble(p, "z_mm", 0) * MmToM;
                int ctype = cpath.EndsWith(".sldasm", StringComparison.OrdinalIgnoreCase)
                    ? (int)swDocumentTypes_e.swDocASSEMBLY
                    : (int)swDocumentTypes_e.swDocPART;
                int openErr = 0, openWarn = 0;
                swApp.OpenDoc6(cpath, ctype, (int)swOpenDocOptions_e.swOpenDocOptions_Silent, "", ref openErr, ref openWarn);
                // Re-activate target assembly before AddComponent5 in case OpenDoc6 shifted focus
                int actErr = 0;
                swApp.ActivateDoc3(doc.GetTitle(), false, (int)swRebuildOnActivation_e.swDontRebuildActiveDoc, ref actErr);
                IComponent2? comp = asm.AddComponent5(cpath, (int)swAddComponentConfigOptions_e.swAddComponentConfigOptions_CurrentSelectedConfig, "", false, "", xm, ym, zm);
                if (comp is null) throw new InvalidOperationException($"AddComponent5 returned null for '{cpath}'.");
                if (swApp.GetMathUtility() is IMathUtility mathUtil)
                {
                    double[] xformData = new double[]
                    {
                        1.0, 0.0, 0.0,
                        0.0, 1.0, 0.0,
                        0.0, 0.0, 1.0,
                        xm, ym, zm,
                        1.0,
                        0.0, 0.0, 0.0
                    };
                    if (mathUtil.CreateTransform(xformData) is MathTransform xform)
                    {
                        comp.Transform2 = xform;
                        doc.ForceRebuild3(false);
                    }
                }
                return new() { ["component_name"] = comp.Name2, ["origin_m"] = new[] { xm, ym, zm } };
            }

            case "set_component_fixed":
            {
                if (doc is not IAssemblyDoc asm) throw new InvalidOperationException("set_component_fixed requires active ASSEMBLY.");
                string cname = RequireString(p, "component_name");
                bool isFixed = GetBool(p, "fixed", true);
                doc.ClearSelection2(true);
                bool sel = ext.SelectByID2(cname, "COMPONENT", 0, 0, 0, false, 0, null, 0);
                if (!sel)
                {
                    // Try full qualified component path match via GetComponents
                    if (asm.GetComponents(false) is Array compArr)
                    {
                        foreach (object? item in compArr)
                        {
                            if (item is IComponent2 c && (c.Name2 == cname || c.Name2.EndsWith($"/{cname}", StringComparison.OrdinalIgnoreCase)))
                            {
                                sel = c.Select4(false, null, false);
                                break;
                            }
                        }
                    }
                }
                if (!sel) throw new InvalidOperationException($"Component '{cname}' could not be selected.");
                if (isFixed) asm.FixComponent(); else asm.UnfixComponent();
                doc.ClearSelection2(true);
                return new() { ["component_name"] = cname, ["fixed"] = isFixed };
            }

            case "add_mate":
            {
                if (doc is not IAssemblyDoc asm) throw new InvalidOperationException("add_mate requires active ASSEMBLY.");
                string mName = RequireString(p, "mate_type");
                if (!MateTypeIds.TryGetValue(mName, out int mId)) throw new ArgumentException($"Unsupported mate_type '{mName}'.");
                int align = GetInt(p, "alignment", 0);
                double distM = GetDouble(p, "distance_mm", 0) * MmToM;
                double minM = GetDouble(p, "min_mm", 0) * MmToM;
                double maxM = GetDouble(p, "max_mm", 0) * MmToM;
                double angRad = GetDouble(p, "angle_deg", 0) * Math.PI / 180.0;
                double minAng = GetDouble(p, "min_angle_deg", 0) * Math.PI / 180.0;
                double maxAng = GetDouble(p, "max_angle_deg", 0) * Math.PI / 180.0;
                double gA = GetDouble(p, "gear_ratio_a", 1.0);
                double gB = GetDouble(p, "gear_ratio_b", 1.0);
                IMate2? mate = asm.AddMate5(mId, align, false, distM, minM, maxM, gA, gB, angRad, minAng, maxAng, false, false, 0, out int err);
                doc.ForceRebuild3(false);
                if (mate is null || err != (int)swAddMateError_e.swAddMateError_NoError)
                {
                    throw new InvalidOperationException($"AddMate5 ({mName}) failed (mate={(mate is null ? "null" : "ok")}, error_status={err}).");
                }
                return new() { ["mate_added"] = mName, ["error_status"] = err };
            }

            case "add_mate_by_ray":
            {
                if (doc is not IAssemblyDoc asm) throw new InvalidOperationException("add_mate_by_ray requires active ASSEMBLY.");
                string mName = RequireString(p, "mate_type");
                if (!MateTypeIds.TryGetValue(mName, out int mId)) throw new ArgumentException($"Unsupported mate_type '{mName}'.");
                double[] r1o = GetDoubleArray3(p, "ray1_origin_mm");
                double[] r1d = GetDoubleArray3(p, "ray1_dir");
                double[] r2o = GetDoubleArray3(p, "ray2_origin_mm");
                double[] r2d = GetDoubleArray3(p, "ray2_dir");
                double rayRadM = GetDouble(p, "ray_radius_mm", 1.0) * MmToM;
                int typeWanted = GetInt(p, "type_wanted", (int)swSelectType_e.swSelFACES);
                int align = GetInt(p, "alignment", 0);
                double distM = GetDouble(p, "distance_mm", 0) * MmToM;
                double angRad = GetDouble(p, "angle_deg", 0) * Math.PI / 180.0;

                doc.ClearSelection2(true);
                bool hit1 = ext.SelectByRay(r1o[0] * MmToM, r1o[1] * MmToM, r1o[2] * MmToM, r1d[0], r1d[1], r1d[2], rayRadM, typeWanted, false, 1, 0);
                if (!hit1) throw new InvalidOperationException($"SelectByRay #1 missed target face at ({r1o[0]}, {r1o[1]}, {r1o[2]}) mm dir ({r1d[0]}, {r1d[1]}, {r1d[2]}).");
                bool hit2 = ext.SelectByRay(r2o[0] * MmToM, r2o[1] * MmToM, r2o[2] * MmToM, r2d[0], r2d[1], r2d[2], rayRadM, typeWanted, true, 1, 0);
                if (!hit2) throw new InvalidOperationException($"SelectByRay #2 missed target face at ({r2o[0]}, {r2o[1]}, {r2o[2]}) mm dir ({r2d[0]}, {r2d[1]}, {r2d[2]}).");

                IMate2? mate = asm.AddMate5(mId, align, false, distM, 0, 0, 1, 1, angRad, 0, 0, false, false, 0, out int err);
                doc.ClearSelection2(true);
                doc.ForceRebuild3(false);
                if (mate is null || err != (int)swAddMateError_e.swAddMateError_NoError)
                {
                    throw new InvalidOperationException($"AddMate5 ({mName}) failed (mate={(mate is null ? "null" : "ok")}, error_status={err}).");
                }
                return new() { ["mate_added"] = mName, ["error_status"] = err, ["hit1"] = hit1, ["hit2"] = hit2 };
            }

            case "set_view":
            {
                string vName = GetString(p, "view_name") ?? "isometric";
                if (!ViewIds.TryGetValue(vName, out int vid)) throw new ArgumentException($"Unknown view '{vName}'.");
                doc.ShowNamedView2("", vid);
                return new() { ["view_name"] = vName, ["view_id"] = vid };
            }

            case "zoom_to_fit":
                doc.ViewZoomtofit2();
                return new() { ["zoomed"] = true };

            case "graphics_redraw":
                doc.GraphicsRedraw2();
                return new() { ["redrawn"] = true };

            default:
                throw new NotSupportedException($"Action '{action}' is not supported in .NET driver.");
        }
    }

    private Dictionary<string, object?> CaptureVisualOnSta(
        string outputDir,
        IReadOnlyList<string> views,
        int widthPx,
        int heightPx,
        double densityKgM3,
        int? targetPid)
    {
        var runningPids = DialogWatchdog.GetRunningSldWorksPids();
        var visibleWindows = _watchdog.GetVisibleSolidWorksWindows();
        var dialogs = _watchdog.ScanSolidWorksDialogs(autoDismiss: false, targetPid: targetPid ?? _boundPid);

        var (swApp, connStatus, multipleWin, errMsg) = ResolveBoundSolidWorksOnSta(targetPid, allowSpawn: false);
        if (swApp is null)
        {
            return new()
            {
                ["status"] = connStatus,
                ["sldworks_running"] = runningPids.Count > 0,
                ["connected"] = false,
                ["bound_pid"] = _boundPid,
                ["bound_hwnd"] = _boundHwnd,
                ["running_pids"] = runningPids,
                ["visible_sldworks_processes"] = visibleWindows,
                ["multiple_windows"] = multipleWin,
                ["message"] = errMsg,
            };
        }
        if (swApp.ActiveDoc is not IModelDoc2 doc)
        {
            return new()
            {
                ["status"] = "blocked",
                ["sldworks_running"] = true,
                ["connected"] = true,
                ["bound_pid"] = _boundPid,
                ["bound_hwnd"] = _boundHwnd,
                ["running_pids"] = runningPids,
                ["visible_sldworks_processes"] = visibleWindows,
                ["multiple_windows"] = false,
                ["message"] = "No active document open.",
            };
        }

        string fullDir = Path.GetFullPath(outputDir);
        Directory.CreateDirectory(fullDir);
        string title = doc.GetTitle();
        string stem = Path.GetFileNameWithoutExtension(title);
        var ww = ReadWhatsWrong(doc.Extension);

        var captured = new List<Dictionary<string, object?>>();
        foreach (string view in views)
        {
            if (!ViewIds.TryGetValue(view, out int vid)) throw new ArgumentException($"Unknown view '{view}'.");
            doc.ShowNamedView2("", vid);
            doc.ViewZoomtofit2();
            doc.GraphicsRedraw2();
            string bmp = Path.Combine(fullDir, $"{stem}_{view.ToLowerInvariant()}.bmp");
            if (!doc.SaveBMP(bmp, widthPx, heightPx)) throw new InvalidOperationException($"SaveBMP failed for '{view}'.");
            captured.Add(new()
            {
                ["view_name"] = view.ToLowerInvariant(),
                ["image_path"] = bmp,
                ["format"] = "bmp",
                ["width_px"] = widthPx,
                ["height_px"] = heightPx,
            });
        }

        Dictionary<string, object?>? massAndBounds = null;
        if (doc is IPartDoc partDoc)
        {
            double volM3 = 0, areaM2 = 0, massKg = 0;
            double wx = 0, wy = 0, wz = 0;
            int bodyCount = 0;
            if (partDoc.GetBodies2((int)swBodyType_e.swSolidBody, false) is Array bodies)
            {
                bodyCount = bodies.Length;
                foreach (object? bObj in bodies)
                {
                    if (bObj is IBody2 body && body.GetMassProperties(densityKgM3) is Array mp && mp.Length >= 6)
                    {
                        double bVol = Convert.ToDouble(mp.GetValue(3));
                        double bArea = Convert.ToDouble(mp.GetValue(4));
                        double bMass = Convert.ToDouble(mp.GetValue(5));
                        volM3 += bVol;
                        areaM2 += bArea;
                        massKg += bMass;
                        wx += Convert.ToDouble(mp.GetValue(0)) * bVol;
                        wy += Convert.ToDouble(mp.GetValue(1)) * bVol;
                        wz += Convert.ToDouble(mp.GetValue(2)) * bVol;
                    }
                }
            }

            double[]? centroidMm = volM3 > 1e-18
                ? new[] { Math.Round(wx / volM3 * 1000.0, 3), Math.Round(wy / volM3 * 1000.0, 3), Math.Round(wz / volM3 * 1000.0, 3) }
                : null;

            double[]? bmin = null, bmax = null, dims = null;
            if (partDoc.GetPartBox(true) is Array box && box.Length >= 6)
            {
                bmin = new[] { Math.Round(Convert.ToDouble(box.GetValue(0)) * 1000.0, 3), Math.Round(Convert.ToDouble(box.GetValue(1)) * 1000.0, 3), Math.Round(Convert.ToDouble(box.GetValue(2)) * 1000.0, 3) };
                bmax = new[] { Math.Round(Convert.ToDouble(box.GetValue(3)) * 1000.0, 3), Math.Round(Convert.ToDouble(box.GetValue(4)) * 1000.0, 3), Math.Round(Convert.ToDouble(box.GetValue(5)) * 1000.0, 3) };
                dims = new[] { Math.Round(bmax[0] - bmin[0], 3), Math.Round(bmax[1] - bmin[1], 3), Math.Round(bmax[2] - bmin[2], 3) };
            }

            massAndBounds = new()
            {
                ["solid_body_count"] = bodyCount,
                ["volume_mm3"] = Math.Round(volM3 * 1e9, 3),
                ["surface_area_mm2"] = Math.Round(areaM2 * 1e6, 3),
                ["mass_g"] = Math.Round(massKg * 1000.0, 3),
                ["centroid_mm"] = centroidMm,
                ["bbox_min_mm"] = bmin,
                ["bbox_max_mm"] = bmax,
                ["dimensions_mm"] = dims,
            };
        }

        return new()
        {
            ["status"] = "ok",
            ["sldworks_running"] = true,
            ["connected"] = true,
            ["bound_pid"] = _boundPid,
            ["bound_hwnd"] = _boundHwnd,
            ["running_pids"] = runningPids,
            ["visible_sldworks_processes"] = visibleWindows,
            ["multiple_windows"] = false,
            ["title"] = title,
            ["captured_views"] = captured,
            ["mass_and_bounds"] = massAndBounds,
            ["whats_wrong_count"] = ww.Count,
            ["whats_wrong_items"] = ww,
            ["dialogs_detected"] = dialogs,
            ["message"] = $"Captured {captured.Count} view(s) via .NET COM for '{title}' (PID {_boundPid}).",
        };
    }

    private static string GetCurrentDesktopName()
    {
        try
        {
            IntPtr hDesk = GetThreadDesktop(GetCurrentThreadId());
            var buf = new System.Text.StringBuilder(256);
            if (GetUserObjectInformationW(hDesk, 2, buf, buf.Capacity * 2, out _))
            {
                return buf.ToString();
            }
        }
        catch
        {
            // Ignore desktop query error
        }
        return "unknown";
    }

    private static List<WhatsWrongItemDto> DiffNewErrors(List<WhatsWrongItemDto> before, List<WhatsWrongItemDto> after)
    {
        var counts = new Dictionary<(string, int, bool), int>();
        foreach (var item in before)
        {
            var key = (item.FeatureName, item.ErrorCode, item.IsWarning);
            counts[key] = counts.GetValueOrDefault(key) + 1;
        }
        var result = new List<WhatsWrongItemDto>();
        var seen = new Dictionary<(string, int, bool), int>();
        foreach (var item in after)
        {
            var key = (item.FeatureName, item.ErrorCode, item.IsWarning);
            seen[key] = seen.GetValueOrDefault(key) + 1;
            if (seen[key] > counts.GetValueOrDefault(key) && !item.IsWarning)
            {
                result.Add(item);
            }
        }
        return result;
    }

    private static bool AddDrivingDimension(ISldWorks swApp, IModelDoc2 doc, double xM, double yM, double valueM)
    {
        if (doc.AddDimension2(xM, yM, 0.0) is IDisplayDimension disp)
        {
            if (disp.GetDimension2(0) is IDimension dim)
            {
                dim.SetSystemValue3(valueM, (int)swSetValueInConfiguration_e.swSetValue_InThisConfiguration, null);
            }
            return true;
        }
        return false;
    }

    private static void CoincidentPoints(IModelDoc2 doc, object p1Obj, object p2Obj)
    {
        if (p1Obj is not ISketchPoint p1 || p2Obj is not ISketchPoint p2)
            throw new InvalidOperationException("Expected ISketchPoint instances for sgCOINCIDENT constraint.");
        doc.ClearSelection2(true);
        p1.Select4(false, null);
        p2.Select4(true, null);
        doc.SketchAddConstraints("sgCOINCIDENT");
    }

    private static void TangentSegs(IModelDoc2 doc, ISketchSegment s1, ISketchSegment s2)
    {
        doc.ClearSelection2(true);
        s1.Select4(false, null);
        s2.Select4(true, null);
        doc.SketchAddConstraints("sgTANGENT");
    }

    private static double[] GetDoubleArray3(Dictionary<string, JsonElement> p, string key)
    {
        if (!p.TryGetValue(key, out var el) || el.ValueKind != JsonValueKind.Array || el.GetArrayLength() < 3)
        {
            throw new ArgumentException($"Parameter '{key}' must be a 3-element numeric array [x, y, z].");
        }
        return new[] { el[0].GetDouble(), el[1].GetDouble(), el[2].GetDouble() };
    }

    private static string RequireString(Dictionary<string, JsonElement> p, string key)
        => GetString(p, key) ?? throw new ArgumentException($"Missing required string parameter '{key}'.");

    private static string? GetString(Dictionary<string, JsonElement> p, string key)
        => p.TryGetValue(key, out var el) && el.ValueKind == JsonValueKind.String ? el.GetString() : null;

    private static double GetDouble(Dictionary<string, JsonElement> p, string key, double? fallback = null)
    {
        if (p.TryGetValue(key, out var el) && el.ValueKind == JsonValueKind.Number) return el.GetDouble();
        return fallback ?? throw new ArgumentException($"Missing required numeric parameter '{key}'.");
    }

    private static int GetInt(Dictionary<string, JsonElement> p, string key, int fallback = 0)
        => p.TryGetValue(key, out var el) && el.ValueKind == JsonValueKind.Number ? el.GetInt32() : fallback;

    private static bool GetBool(Dictionary<string, JsonElement> p, string key, bool fallback = false)
        => p.TryGetValue(key, out var el) && el.ValueKind is JsonValueKind.True or JsonValueKind.False ? el.GetBoolean() : fallback;

    public void Dispose() => _staQueue.Dispose();

    [DllImport("ole32.dll", CharSet = CharSet.Unicode)]
    private static extern int CLSIDFromProgID(string lpszProgID, out Guid pclsid);

    [DllImport("oleaut32.dll")]
    private static extern int GetActiveObject(ref Guid rclsid, IntPtr pvReserved, [MarshalAs(UnmanagedType.IUnknown)] out object ppunk);

    [DllImport("ole32.dll")]
    private static extern int GetRunningObjectTable(int reserved, out IRunningObjectTable pprot);

    [DllImport("ole32.dll")]
    private static extern int CreateBindCtx(int reserved, out IBindCtx ppbc);

    [DllImport("kernel32.dll")]
    private static extern uint GetCurrentThreadId();

    [DllImport("user32.dll")]
    private static extern IntPtr GetThreadDesktop(uint dwThreadId);

    [DllImport("user32.dll", CharSet = CharSet.Unicode)]
    private static extern bool GetUserObjectInformationW(IntPtr hObj, int nIndex, System.Text.StringBuilder pvInfo, int nLength, out int lpnLengthNeeded);

    private sealed class BlockingWorkQueue : IDisposable
    {
        private readonly System.Collections.Concurrent.BlockingCollection<Action> _queue = new();
        private readonly Thread _staThread;

        public BlockingWorkQueue()
        {
            _staThread = new Thread(RunLoop) { IsBackground = true, Name = "SwCadAi-STA" };
            _staThread.SetApartmentState(ApartmentState.STA);
            _staThread.Start();
        }

        private void RunLoop()
        {
            using var filter = new StaMessageFilter();
            filter.Register();
            foreach (Action work in _queue.GetConsumingEnumerable())
            {
                work();
            }
        }

        public T Invoke<T>(Func<T> func)
        {
            var tcs = new TaskCompletionSource<T>(TaskCreationOptions.RunContinuationsAsynchronously);
            _queue.Add(() =>
            {
                try { tcs.SetResult(func()); }
                catch (Exception ex) { tcs.SetException(ex); }
            });
            return tcs.Task.GetAwaiter().GetResult();
        }

        public void Dispose()
        {
            _queue.CompleteAdding();
            _staThread.Join(TimeSpan.FromSeconds(2));
            _queue.Dispose();
        }
    }
}
