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

public sealed record BridgeBatchActionItem(
    [property: JsonPropertyName("action")] string Action,
    [property: JsonPropertyName("params")] Dictionary<string, JsonElement>? Params = null);

public sealed record BridgeBatchExecutionRequest(
    [property: JsonPropertyName("actions")] List<BridgeBatchActionItem> Actions,
    [property: JsonPropertyName("stop_on_error")] bool StopOnError = true,
    [property: JsonPropertyName("rollback_on_error")] bool RollbackOnError = true,
    [property: JsonPropertyName("target_pid")] int? TargetPid = null);

public sealed record BridgeBatchExecutionResponse(
    [property: JsonPropertyName("status")] string Status,
    [property: JsonPropertyName("total_steps")] int TotalSteps,
    [property: JsonPropertyName("executed_steps")] int ExecutedSteps,
    [property: JsonPropertyName("succeeded_steps")] int SucceededSteps,
    [property: JsonPropertyName("failed_step_index")] int? FailedStepIndex,
    [property: JsonPropertyName("stop_on_error")] bool StopOnError,
    [property: JsonPropertyName("rollback_on_error")] bool RollbackOnError,
    [property: JsonPropertyName("results")] List<BridgeExecutionResponse> Results,
    [property: JsonPropertyName("whats_wrong_count")] int? WhatsWrongCount,
    [property: JsonPropertyName("whats_wrong_items")] List<WhatsWrongItemDto> WhatsWrongItems,
    [property: JsonPropertyName("message")] string Message);

/// <summary>
/// Early-bound SolidWorks COM driver on a persistent STA thread with ROT attachment,
/// explicit PID/HWND binding, and zero silent zombie process spawning.
/// </summary>
public sealed partial class SolidWorksDriver : IDisposable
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
        ["symmetric"] = (int)swMateType_e.swMateSYMMETRIC,
        ["gear"] = (int)swMateType_e.swMateGEAR,
        ["width"] = (int)swMateType_e.swMateWIDTH,
        ["lock"] = (int)swMateType_e.swMateLOCK,
        ["screw"] = (int)swMateType_e.swMateSCREW,
        ["limit"] = (int)swMateType_e.swMateDISTANCE,
        ["limit_distance"] = (int)swMateType_e.swMateDISTANCE,
        ["limit_angle"] = (int)swMateType_e.swMateANGLE,
    };

    public static bool IsSldWorksRunning() => Process.GetProcessesByName("SLDWORKS").Length > 0;

    public Dictionary<string, object?> GetHealth()
        => _staQueue.Invoke(GetHealthOnSta);

    public BridgeExecutionResponse Execute(BridgeExecutionRequest req)
        => _staQueue.Invoke(() => ExecuteOnSta(req));

    public BridgeBatchExecutionResponse ExecuteBatch(BridgeBatchExecutionRequest req)
        => _staQueue.Invoke(() => ExecuteBatchOnSta(req));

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
        string? swRevision = null;
        int visibleTabs = 0;
        int loadedRefs = 0;

        if (_boundApp is not null)
        {
            try
            {
                _boundPid = _boundApp.GetProcessID();
                long hwnd = ReadHwnd(_boundApp);
                if (hwnd != 0) _boundHwnd = hwnd;
                try { swRevision = _boundApp.RevisionNumber(); } catch { }
                (visibleTabs, loadedRefs, _) = CountOpenDocuments(_boundApp);
            }
            catch
            {
                _boundApp = null;
                _boundPid = null;
                _boundHwnd = null;
            }
        }

        long? probeHwnd = _boundHwnd ?? visibleWindows.FirstOrDefault()?.Hwnd;
        var mem = _watchdog.ReadMemoryAndHangState(probeHwnd, _boundPid);
        var dialogs = _watchdog.ScanSolidWorksDialogs(autoDismiss: false, targetPid: _boundPid, includeDetails: true);

        return new()
        {
            ["status"] = "ok",
            ["backend"] = "dotnet",
            ["sldworks_running"] = runningPids.Count > 0,
            ["running_pids"] = runningPids,
            ["bound_pid"] = _boundPid,
            ["bound_hwnd"] = _boundHwnd,
            ["sw_revision"] = swRevision,
            ["visible_sldworks_processes"] = visibleWindows,
            ["multiple_windows"] = visibleWindows.Count > 1 && !_boundPid.HasValue,
            ["visible_tab_count"] = visibleTabs,
            ["loaded_ref_doc_count"] = loadedRefs,
            ["max_visible_tabs"] = MaxVisibleTabs,
            ["sw_ram_mb"] = mem.SwRamMb,
            ["sw_ram_by_pid_mb"] = mem.SwRamByPidMb,
            ["sys_total_ram_mb"] = mem.SysTotalRamMb,
            ["sys_free_ram_mb"] = mem.SysFreeRamMb,
            ["sys_used_pct"] = mem.SysUsedPct,
            ["is_hung"] = mem.IsHung,
            ["ram_warning"] = mem.RamWarning,
            ["active_dialogs_count"] = dialogs.Count,
            ["dialogs_detected"] = dialogs,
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
                        var (mat16, posMm, rot3x3) = ExtractTransformInfo(c);
                        string solvingMode = c.Solving == (int)swComponentSolvingOption_e.swComponentFlexibleSolving
                            ? "flexible"
                            : "rigid";
                        comps.Add(new()
                        {
                            ["name"] = c.Name2,
                            ["suppressed"] = c.IsSuppressed(),
                            ["fixed"] = c.IsFixed(),
                            ["solving"] = solvingMode,
                            ["transform_matrix"] = mat16,
                            ["position_mm"] = posMm,
                            ["rotation_matrix"] = rot3x3,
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

                        var mateEntities = ExtractMateEntities(sub);
                        var mateComps = mateEntities
                            .Select(e => e["component_name"]?.ToString() ?? "")
                            .Where(s => !string.IsNullOrWhiteSpace(s))
                            .Distinct(StringComparer.OrdinalIgnoreCase)
                            .ToList();
                        var mateDims = ExtractFeatureDisplayDimensions(sub);
                        int? alignCode = null;
                        bool? flipped = null;
                        if (sub.GetSpecificFeature2() is IMate2 mateObj)
                        {
                            try { alignCode = mateObj.Alignment; } catch { }
                            try { flipped = mateObj.Flipped; } catch { }
                        }

                        mates.Add(new()
                        {
                            ["name"] = sub.Name,
                            ["mate_type"] = sub.GetTypeName2(),
                            ["components"] = mateComps,
                            ["entities"] = mateEntities,
                            ["alignment"] = alignCode,
                            ["flipped"] = flipped,
                            ["suppressed"] = IsFeatureSuppressedSafe(sub),
                            ["dimensions"] = mateDims,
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

        if (action == "open_doc")
        {
            string rawPath = RequireString(p, "path");
            string fullPath = Path.GetFullPath(rawPath);
            if (!File.Exists(fullPath))
            {
                return new BridgeExecutionResponse(
                    "blocked", action, true, true, _boundPid, _boundHwnd, runningPids, visibleWindows, false,
                    new() { ["path"] = fullPath }, null, null, new(), false, dialogs,
                    $"File not found: '{fullPath}'.");
            }
            string? capMsg = CheckVisibleTabCap(swApp, fullPath);
            if (capMsg is not null)
            {
                return new BridgeExecutionResponse(
                    "blocked", action, true, true, _boundPid, _boundHwnd, runningPids, visibleWindows, false,
                    new() { ["path"] = fullPath }, null, null, new(), false, dialogs, capMsg);
            }
            int docType = GetInt(p, "doc_type", Path.GetExtension(fullPath).ToLowerInvariant() switch
            {
                ".sldasm" => (int)swDocumentTypes_e.swDocASSEMBLY,
                ".slddrw" => (int)swDocumentTypes_e.swDocDRAWING,
                _ => (int)swDocumentTypes_e.swDocPART,
            });
            int opts = GetBool(p, "silent", true) ? (int)swOpenDocOptions_e.swOpenDocOptions_Silent : 0;
            int openErrs = 0, openWarns = 0;
            if (swApp.OpenDoc6(fullPath, docType, opts, "", ref openErrs, ref openWarns) is not IModelDoc2 opened)
            {
                return new BridgeExecutionResponse(
                    "blocked", action, true, true, _boundPid, _boundHwnd, runningPids, visibleWindows, false,
                    new() { ["path"] = fullPath, ["errors"] = openErrs, ["warnings"] = openWarns },
                    null, null, new(), false, dialogs,
                    $"OpenDoc6 failed for '{fullPath}' (errors={openErrs}, warnings={openWarns}).");
            }
            int actErr = 0;
            try { swApp.ActivateDoc3(opened.GetTitle(), false, (int)swRebuildOnActivation_e.swUserDecision, ref actErr); } catch { }
            _agentOpenedDocs.Add(opened.GetTitle());
            return new BridgeExecutionResponse(
                "ok", action, true, true, _boundPid, _boundHwnd, runningPids, visibleWindows, false,
                new() { ["title"] = opened.GetTitle(), ["path"] = fullPath, ["errors"] = openErrs, ["warnings"] = openWarns, ["activate_errors"] = actErr },
                null, null, new(), false, dialogs, $"Opened '{opened.GetTitle()}'.");
        }

        if (action is "new_part" or "new_assembly")
        {
            string? tabCap = CheckVisibleTabCap(swApp, null);
            if (tabCap is not null)
            {
                return new BridgeExecutionResponse(
                    "blocked", action, true, true, _boundPid, _boundHwnd, runningPids, visibleWindows, false,
                    new(), null, null, new(), false, dialogs, tabCap);
            }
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

            _agentOpenedDocs.Add(created.GetTitle());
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
            _agentOpenedDocs.Remove(closeName);
            return new BridgeExecutionResponse(
                "ok", action, true, true, _boundPid, _boundHwnd, runningPids, visibleWindows, false,
                new() { ["closed"] = true, ["title"] = closeName },
                null, null, new(), false, dialogs, $"Closed '{closeName}'.");
        }

        if (action == "import_step_component")
        {
            string rawStepPath = RequireString(p, "step_path");
            string fullStepPath = Path.GetFullPath(rawStepPath);
            if (!File.Exists(fullStepPath))
            {
                return new BridgeExecutionResponse(
                    "blocked", action, true, true, _boundPid, _boundHwnd, runningPids, visibleWindows, false,
                    new() { ["step_path"] = fullStepPath }, null, null, new(), false, dialogs,
                    $"STEP file not found: '{fullStepPath}'.");
            }

            string? saveSldprtPath = GetString(p, "save_sldprt_path");
            int importErrs = 0;
            object? importData = swApp.GetImportFileData(fullStepPath);
            IModelDoc2? importedDoc = swApp.LoadFile4(fullStepPath, "", importData, ref importErrs) as IModelDoc2;
            if (importedDoc is null)
            {
                return new BridgeExecutionResponse(
                    "blocked", action, true, true, _boundPid, _boundHwnd, runningPids, visibleWindows, false,
                    new() { ["step_path"] = fullStepPath, ["import_errors"] = importErrs }, null, null, new(), false, dialogs,
                    $"swApp.LoadFile4 failed for '{fullStepPath}' (errors={importErrs}).");
            }

            string importedTitle = importedDoc.GetTitle();
            int actErr = 0;
            swApp.ActivateDoc3(importedTitle, false, (int)swRebuildOnActivation_e.swUserDecision, ref actErr);
            importedDoc.ForceRebuild3(false);

            bool saved = false;
            string? savedFullPath = null;
            int saveErrs = 0, saveWarns = 0;
            if (!string.IsNullOrWhiteSpace(saveSldprtPath))
            {
                savedFullPath = Path.GetFullPath(saveSldprtPath);
                Directory.CreateDirectory(Path.GetDirectoryName(savedFullPath)!);
                saved = importedDoc.Extension.SaveAs3(
                    savedFullPath,
                    0,
                    (int)swSaveAsOptions_e.swSaveAsOptions_Silent,
                    null,
                    null,
                    ref saveErrs,
                    ref saveWarns);
                importedTitle = importedDoc.GetTitle();
            }

            return new BridgeExecutionResponse(
                "ok", action, true, true, _boundPid, _boundHwnd, runningPids, visibleWindows, false,
                new()
                {
                    ["title"] = importedTitle,
                    ["step_path"] = fullStepPath,
                    ["import_errors"] = importErrs,
                    ["activate_errors"] = actErr,
                    ["saved"] = saved,
                    ["save_sldprt_path"] = savedFullPath,
                    ["save_errors"] = saveErrs,
                    ["save_warnings"] = saveWarns,
                },
                0, 0, new(), false, dialogs,
                $"Imported STEP '{fullStepPath}' as '{importedTitle}' in PID {_boundPid}.");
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
        bool strictWarnings = action == "create_thread" || (req.Params is not null && GetBool(req.Params, "strict_warnings", false));
        var newErrors = DiffNewErrors(beforeItems, afterItems, includeWarnings: strictWarnings);
        bool isReadOnly = action is "set_view" or "zoom_to_fit" or "graphics_redraw" or "list_equations" or "list_dimensions" or "inspect_assembly_transforms" or "check_interference" or "capture_section_view" or "capture_exploded_view";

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
            case "sketch_defined_rectangle":
            {
                double wM = GetDouble(p, "width_mm") * MmToM;
                double hM = GetDouble(p, "height_mm") * MmToM;
                bool centered = GetBool(p, "centered", true);
                string plane = GetString(p, "plane_name") ?? "Front Plane";
                if (GetBool(p, "auto_sketch", true) && sk.ActiveSketch is null)
                {
                    ext.SelectByID2(plane, "PLANE", 0, 0, 0, false, 0, null, 0);
                    sk.AddToDB = true;
                    sk.InsertSketch(true);
                }

                double x0 = centered ? -wM * 0.5 : 0.0;
                double y0 = centered ? -hM * 0.5 : 0.0;
                double x1 = x0 + wM, y1 = y0 + hM;
                int dims = 0;
                bool origOk = false;
                bool prevT = swApp.GetUserPreferenceToggle((int)swUserPreferenceToggle_e.swInputDimValOnCreate);
                swApp.SetUserPreferenceToggle((int)swUserPreferenceToggle_e.swInputDimValOnCreate, false);
                try
                {
                    sk.AddToDB = true;
                    var lBot = (ISketchLine)sk.CreateLine(x0, y0, 0, x1, y0, 0);
                    var lRight = (ISketchLine)sk.CreateLine(x1, y0, 0, x1, y1, 0);
                    var lTop = (ISketchLine)sk.CreateLine(x1, y1, 0, x0, y1, 0);
                    var lLeft = (ISketchLine)sk.CreateLine(x0, y1, 0, x0, y0, 0);
                    sk.AddToDB = false;

                    CoincidentPoints(doc, lBot.GetEndPoint2(), lRight.GetStartPoint2());
                    CoincidentPoints(doc, lRight.GetEndPoint2(), lTop.GetStartPoint2());
                    CoincidentPoints(doc, lTop.GetEndPoint2(), lLeft.GetStartPoint2());
                    CoincidentPoints(doc, lLeft.GetEndPoint2(), lBot.GetStartPoint2());

                    AddSegmentConstraint(doc, (ISketchSegment)lBot, "sgHORIZONTAL2D");
                    AddSegmentConstraint(doc, (ISketchSegment)lTop, "sgHORIZONTAL2D");
                    AddSegmentConstraint(doc, (ISketchSegment)lLeft, "sgVERTICAL2D");
                    AddSegmentConstraint(doc, (ISketchSegment)lRight, "sgVERTICAL2D");

                    if (!centered)
                    {
                        doc.ClearSelection2(true);
                        if (lBot.GetStartPoint2() is ISketchPoint sp) sp.Select4(false, null);
                        origOk = SelectOriginPoint(ext, append: true);
                        if (origOk) doc.SketchAddConstraints("sgCOINCIDENT");
                        else if (lBot.GetStartPoint2() is ISketchPoint spFix)
                        {
                            doc.ClearSelection2(true);
                            spFix.Select4(false, null);
                            doc.SketchAddConstraints("sgFIXED");
                        }
                    }
                    else
                    {
                        doc.ClearSelection2(true);
                        ((ISketchSegment)lBot).Select4(false, null);
                        origOk = SelectOriginPoint(ext, append: true);
                        if (origOk && AddDrivingDimension(swApp, doc, x1 + wM * 0.2, (y0 + 0) * 0.5, hM * 0.5)) dims++;

                        doc.ClearSelection2(true);
                        ((ISketchSegment)lLeft).Select4(false, null);
                        if (SelectOriginPoint(ext, append: true) && AddDrivingDimension(swApp, doc, (x0 + 0) * 0.5, y1 + hM * 0.2, wM * 0.5)) dims++;
                    }

                    doc.ClearSelection2(true);
                    ((ISketchSegment)lBot).Select4(false, null);
                    if (AddDrivingDimension(swApp, doc, (x0 + x1) * 0.5, y0 - Math.Max(hM * 0.4, 0.005), wM)) dims++;

                    doc.ClearSelection2(true);
                    ((ISketchSegment)lLeft).Select4(false, null);
                    if (AddDrivingDimension(swApp, doc, x0 - Math.Max(wM * 0.4, 0.005), (y0 + y1) * 0.5, hM)) dims++;
                    doc.ClearSelection2(true);
                }
                finally
                {
                    sk.AddToDB = false;
                    swApp.SetUserPreferenceToggle((int)swUserPreferenceToggle_e.swInputDimValOnCreate, prevT);
                }

                ISketch? activeSk = sk.ActiveSketch;
                int st = activeSk?.GetConstrainedStatus() ?? 0;
                return new()
                {
                    ["created"] = "defined_rectangle",
                    ["width_m"] = wM,
                    ["height_m"] = hM,
                    ["centered"] = centered,
                    ["dims_added"] = dims,
                    ["origin_anchored"] = origOk,
                    ["underdefined_count"] = CountUnderdefined(activeSk, st),
                    ["constrained_status"] = st,
                    ["is_fully_defined"] = st == (int)swConstrainedStatus_e.swFullyConstrained,
                };
            }
            case "sketch_defined_polygon":
            {
                int sides = Math.Max(3, GetInt(p, "sides", 6));
                double diaM = (p.ContainsKey("inscribed_dia_mm") ? GetDouble(p, "inscribed_dia_mm") : GetDouble(p, "diameter_mm")) * MmToM;
                double rIns = diaM * 0.5;
                string plane = GetString(p, "plane_name") ?? "Front Plane";
                if (GetBool(p, "auto_sketch", true) && sk.ActiveSketch is null)
                {
                    ext.SelectByID2(plane, "PLANE", 0, 0, 0, false, 0, null, 0);
                    sk.AddToDB = true;
                    sk.InsertSketch(true);
                }

                int dims = 0;
                bool origOk = false;
                bool prevT = swApp.GetUserPreferenceToggle((int)swUserPreferenceToggle_e.swInputDimValOnCreate);
                swApp.SetUserPreferenceToggle((int)swUserPreferenceToggle_e.swInputDimValOnCreate, false);
                try
                {
                    sk.AddToDB = true;
                    sk.CreatePolygon(0, 0, 0, rIns, 0, 0, sides, true);
                    sk.AddToDB = false;

                    ISketchArc? inscribedArc = null;
                    ISketchLine? orientLine = null;
                    string orientRel = "sgVERTICAL2D";
                    if (sk.ActiveSketch?.GetSketchSegments() is object[] segs)
                    {
                        foreach (object obj in segs)
                        {
                            if (obj is ISketchArc arc && ((ISketchSegment)arc).ConstructionGeometry)
                            {
                                inscribedArc ??= arc;
                            }
                            else if (obj is ISketchLine ln && !((ISketchSegment)ln).ConstructionGeometry)
                            {
                                if (ln.GetStartPoint2() is ISketchPoint pA && ln.GetEndPoint2() is ISketchPoint pB)
                                {
                                    if (Math.Abs(pA.X - pB.X) < 1e-6)
                                    {
                                        orientLine = ln;
                                        orientRel = "sgVERTICAL2D";
                                    }
                                    else if (orientLine is null && Math.Abs(pA.Y - pB.Y) < 1e-6)
                                    {
                                        orientLine = ln;
                                        orientRel = "sgHORIZONTAL2D";
                                    }
                                }
                            }
                        }
                    }

                    if (inscribedArc is not null)
                    {
                        if (inscribedArc.GetCenterPoint2() is ISketchPoint cpt)
                        {
                            doc.ClearSelection2(true);
                            cpt.Select4(false, null);
                            origOk = SelectOriginPoint(ext, append: true);
                            if (origOk) doc.SketchAddConstraints("sgCOINCIDENT");
                        }
                        doc.ClearSelection2(true);
                        ((ISketchSegment)inscribedArc).Select4(false, null);
                        if (AddDrivingDimension(swApp, doc, rIns * 1.4, rIns * 1.4, diaM)) dims++;
                    }
                    if (orientLine is not null)
                    {
                        AddSegmentConstraint(doc, (ISketchSegment)orientLine, orientRel);
                    }
                    doc.ClearSelection2(true);
                }
                finally
                {
                    sk.AddToDB = false;
                    swApp.SetUserPreferenceToggle((int)swUserPreferenceToggle_e.swInputDimValOnCreate, prevT);
                }

                ISketch? activeSk = sk.ActiveSketch;
                int st = activeSk?.GetConstrainedStatus() ?? 0;
                return new()
                {
                    ["created"] = "defined_polygon",
                    ["sides"] = sides,
                    ["inscribed_dia_m"] = diaM,
                    ["dims_added"] = dims,
                    ["origin_coincident"] = origOk,
                    ["underdefined_count"] = CountUnderdefined(activeSk, st),
                    ["constrained_status"] = st,
                    ["is_fully_defined"] = st == (int)swConstrainedStatus_e.swFullyConstrained,
                };
            }
            case "sketch_defined_profile":
            {
                if (!p.TryGetValue("points_mm", out var ptsEl) || ptsEl.ValueKind != JsonValueKind.Array || ptsEl.GetArrayLength() < 3)
                {
                    throw new ArgumentException("Parameter 'points_mm' must be an array of >= 3 [x_mm, y_mm] points.");
                }
                var ptsM = new List<(double X, double Y)>();
                foreach (var pt in ptsEl.EnumerateArray())
                {
                    if (pt.ValueKind != JsonValueKind.Array || pt.GetArrayLength() < 2)
                        throw new ArgumentException("Each point in 'points_mm' must be [x_mm, y_mm].");
                    ptsM.Add((pt[0].GetDouble() * MmToM, pt[1].GetDouble() * MmToM));
                }
                double? revolveAxM = p.TryGetValue("revolve_axis_x_mm", out var axEl) && axEl.ValueKind == JsonValueKind.Number
                    ? axEl.GetDouble() * MmToM
                    : null;

                string plane = GetString(p, "plane_name") ?? "Front Plane";
                if (GetBool(p, "auto_sketch", true) && sk.ActiveSketch is null)
                {
                    ext.SelectByID2(plane, "PLANE", 0, 0, 0, false, 0, null, 0);
                    sk.AddToDB = true;
                    sk.InsertSketch(true);
                }

                int n = ptsM.Count;
                int dims = 0;
                bool origOk = false;
                bool prevT = swApp.GetUserPreferenceToggle((int)swUserPreferenceToggle_e.swInputDimValOnCreate);
                swApp.SetUserPreferenceToggle((int)swUserPreferenceToggle_e.swInputDimValOnCreate, false);
                try
                {
                    sk.AddToDB = true;
                    var segs = new ISketchLine[n];
                    for (int i = 0; i < n; i++)
                    {
                        var a = ptsM[i];
                        var b = ptsM[(i + 1) % n];
                        segs[i] = (ISketchLine)sk.CreateLine(a.X, a.Y, 0, b.X, b.Y, 0);
                    }

                    // Anchor p0 relative to Origin via exact horizontal/vertical construction legs (0 redundant DOFs)
                    ISketchLine? anchorH = null, anchorV = null;
                    double x0 = ptsM[0].X, y0 = ptsM[0].Y;
                    if (Math.Abs(x0) >= 1e-6) anchorH = (ISketchLine)sk.CreateCenterLine(0, 0, 0, x0, 0, 0);
                    if (Math.Abs(y0) >= 1e-6) anchorV = (ISketchLine)sk.CreateCenterLine(x0, 0, 0, x0, y0, 0);

                    // Pre-create construction legs for any slanted edges 0..n-2
                    var diagLegs = new (int Index, ISketchLine HLeg, ISketchLine VLeg)[n - 1];
                    int diagCount = 0;
                    for (int i = 0; i < n - 1; i++)
                    {
                        var a = ptsM[i];
                        var b = ptsM[i + 1];
                        if (Math.Abs(a.X - b.X) >= 1e-6 && Math.Abs(a.Y - b.Y) >= 1e-6)
                        {
                            var hLeg = (ISketchLine)sk.CreateCenterLine(a.X, a.Y, 0, b.X, a.Y, 0);
                            var vLeg = (ISketchLine)sk.CreateCenterLine(b.X, a.Y, 0, b.X, b.Y, 0);
                            diagLegs[diagCount++] = (i, hLeg, vLeg);
                        }
                    }

                    ISketchLine? revAxis = null;
                    double axisEndY = ptsM.Max(q => q.Y) + 0.008;
                    if (Math.Abs(axisEndY - y0) < 0.005) axisEndY = y0 + 0.015;
                    if (revolveAxM.HasValue)
                    {
                        revAxis = (ISketchLine)sk.CreateCenterLine(revolveAxM.Value, y0, 0, revolveAxM.Value, axisEndY, 0);
                    }

                    // Switch AddToDB=false before solving constraints & driving dimensions
                    sk.AddToDB = false;

                    // Close outer loop corners
                    for (int i = 0; i < n; i++)
                    {
                        CoincidentPoints(doc, segs[i].GetEndPoint2(), segs[(i + 1) % n].GetStartPoint2());
                    }

                    // Constrain p0 to Origin
                    if (anchorH is null && anchorV is null)
                    {
                        doc.ClearSelection2(true);
                        if (segs[0].GetStartPoint2() is ISketchPoint p0) p0.Select4(false, null);
                        origOk = SelectOriginPoint(ext, append: true);
                        if (origOk) doc.SketchAddConstraints("sgCOINCIDENT");
                    }
                    else if (anchorH is not null && anchorV is null)
                    {
                        doc.ClearSelection2(true);
                        if (anchorH.GetStartPoint2() is ISketchPoint hs) hs.Select4(false, null);
                        origOk = SelectOriginPoint(ext, append: true);
                        if (origOk) doc.SketchAddConstraints("sgCOINCIDENT");
                        CoincidentPoints(doc, anchorH.GetEndPoint2(), segs[0].GetStartPoint2());
                        AddSegmentConstraint(doc, (ISketchSegment)anchorH, "sgHORIZONTAL2D");
                        doc.ClearSelection2(true);
                        ((ISketchSegment)anchorH).Select4(false, null);
                        if (AddDrivingDimension(swApp, doc, x0 * 0.5, -0.005, Math.Abs(x0))) dims++;
                    }
                    else if (anchorH is null && anchorV is not null)
                    {
                        doc.ClearSelection2(true);
                        if (anchorV.GetStartPoint2() is ISketchPoint vs) vs.Select4(false, null);
                        origOk = SelectOriginPoint(ext, append: true);
                        if (origOk) doc.SketchAddConstraints("sgCOINCIDENT");
                        CoincidentPoints(doc, anchorV.GetEndPoint2(), segs[0].GetStartPoint2());
                        AddSegmentConstraint(doc, (ISketchSegment)anchorV, "sgVERTICAL2D");
                        doc.ClearSelection2(true);
                        ((ISketchSegment)anchorV).Select4(false, null);
                        if (AddDrivingDimension(swApp, doc, -0.005, y0 * 0.5, Math.Abs(y0))) dims++;
                    }
                    else
                    {
                        doc.ClearSelection2(true);
                        if (anchorH!.GetStartPoint2() is ISketchPoint hs) hs.Select4(false, null);
                        origOk = SelectOriginPoint(ext, append: true);
                        if (origOk) doc.SketchAddConstraints("sgCOINCIDENT");
                        CoincidentPoints(doc, anchorH.GetEndPoint2(), anchorV!.GetStartPoint2());
                        CoincidentPoints(doc, anchorV.GetEndPoint2(), segs[0].GetStartPoint2());
                        AddSegmentConstraint(doc, (ISketchSegment)anchorH, "sgHORIZONTAL2D");
                        AddSegmentConstraint(doc, (ISketchSegment)anchorV, "sgVERTICAL2D");
                        doc.ClearSelection2(true);
                        ((ISketchSegment)anchorH).Select4(false, null);
                        if (AddDrivingDimension(swApp, doc, x0 * 0.5, -0.005, Math.Abs(x0))) dims++;
                        doc.ClearSelection2(true);
                        ((ISketchSegment)anchorV).Select4(false, null);
                        if (AddDrivingDimension(swApp, doc, x0 + 0.005, y0 * 0.5, Math.Abs(y0))) dims++;
                    }

                    // Constrain step edges 0 .. n-2 (closing edge n-1 adds 0 DOFs)
                    var diagMap = new Dictionary<int, (ISketchLine HLeg, ISketchLine VLeg)>();
                    for (int k = 0; k < diagCount; k++) diagMap[diagLegs[k].Index] = (diagLegs[k].HLeg, diagLegs[k].VLeg);

                    for (int i = 0; i < n - 1; i++)
                    {
                        var a = ptsM[i];
                        var b = ptsM[i + 1];
                        double dx = Math.Abs(b.X - a.X), dy = Math.Abs(b.Y - a.Y);
                        if (dy < 1e-6)
                        {
                            AddSegmentConstraint(doc, (ISketchSegment)segs[i], "sgHORIZONTAL2D");
                            doc.ClearSelection2(true);
                            ((ISketchSegment)segs[i]).Select4(false, null);
                            if (AddDrivingDimension(swApp, doc, (a.X + b.X) * 0.5, a.Y - 0.004, dx)) dims++;
                        }
                        else if (dx < 1e-6)
                        {
                            AddSegmentConstraint(doc, (ISketchSegment)segs[i], "sgVERTICAL2D");
                            doc.ClearSelection2(true);
                            ((ISketchSegment)segs[i]).Select4(false, null);
                            if (AddDrivingDimension(swApp, doc, a.X + 0.004, (a.Y + b.Y) * 0.5, dy)) dims++;
                        }
                        else
                        {
                            var (hLeg, vLeg) = diagMap[i];
                            CoincidentPoints(doc, hLeg.GetStartPoint2(), segs[i].GetStartPoint2());
                            CoincidentPoints(doc, hLeg.GetEndPoint2(), vLeg.GetStartPoint2());
                            CoincidentPoints(doc, vLeg.GetEndPoint2(), segs[i].GetEndPoint2());
                            AddSegmentConstraint(doc, (ISketchSegment)hLeg, "sgHORIZONTAL2D");
                            AddSegmentConstraint(doc, (ISketchSegment)vLeg, "sgVERTICAL2D");
                            doc.ClearSelection2(true);
                            ((ISketchSegment)hLeg).Select4(false, null);
                            if (AddDrivingDimension(swApp, doc, (a.X + b.X) * 0.5, a.Y - 0.004, dx)) dims++;
                            doc.ClearSelection2(true);
                            ((ISketchSegment)vLeg).Select4(false, null);
                            if (AddDrivingDimension(swApp, doc, b.X + 0.004, (a.Y + b.Y) * 0.5, dy)) dims++;
                        }
                    }

                    // Constrain optional revolve axis centerline without overdefining
                    if (revAxis is not null)
                    {
                        AddSegmentConstraint(doc, (ISketchSegment)revAxis, "sgVERTICAL2D");
                        doc.ClearSelection2(true);
                        ((ISketchSegment)revAxis).Select4(false, null);
                        if (SelectOriginPoint(ext, append: true))
                        {
                            if (Math.Abs(revolveAxM!.Value) < 1e-6)
                            {
                                doc.SketchAddConstraints("sgCOINCIDENT");
                            }
                            else
                            {
                                if (AddDrivingDimension(swApp, doc, revolveAxM.Value * 0.5, (y0 + axisEndY) * 0.5, Math.Abs(revolveAxM.Value))) dims++;
                            }
                        }
                        if (revAxis.GetStartPoint2() is ISketchPoint axS && segs[0].GetStartPoint2() is ISketchPoint pS)
                        {
                            doc.ClearSelection2(true);
                            axS.Select4(false, null);
                            pS.Select4(true, null);
                            doc.SketchAddConstraints("sgHORIZONTALPOINTS2D");
                        }
                        doc.ClearSelection2(true);
                        ((ISketchSegment)revAxis).Select4(false, null);
                        if (AddDrivingDimension(swApp, doc, revolveAxM!.Value - 0.005, (y0 + axisEndY) * 0.5, Math.Abs(axisEndY - y0))) dims++;
                    }
                    doc.ClearSelection2(true);
                }
                finally
                {
                    sk.AddToDB = false;
                    swApp.SetUserPreferenceToggle((int)swUserPreferenceToggle_e.swInputDimValOnCreate, prevT);
                }

                ISketch? activeSk = sk.ActiveSketch;
                int st = activeSk?.GetConstrainedStatus() ?? 0;
                return new()
                {
                    ["created"] = "defined_profile",
                    ["point_count"] = n,
                    ["has_revolve_axis"] = revolveAxM.HasValue,
                    ["dims_added"] = dims,
                    ["origin_anchored"] = origOk,
                    ["underdefined_count"] = CountUnderdefined(activeSk, st),
                    ["constrained_status"] = st,
                    ["is_fully_defined"] = st == (int)swConstrainedStatus_e.swFullyConstrained,
                };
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
            case "name_face_by_ray":
            {
                if (doc is not IPartDoc partDoc)
                    throw new InvalidOperationException("name_face_by_ray requires an active PART document.");
                string entityName = RequireString(p, "entity_name").Trim();
                if (string.IsNullOrWhiteSpace(entityName))
                    throw new ArgumentException("Parameter 'entity_name' must not be empty.");

                int tw = GetInt(p, "type_wanted", (int)swSelectType_e.swSelFACES);
                doc.ClearSelection2(true);
                if (p.TryGetValue("face_ray", out var frEl) && frEl.ValueKind == JsonValueKind.Object)
                {
                    SelectByRayParam(ext, frEl, tw, append: false, mark: 0);
                }
                else
                {
                    double[] ro = GetDoubleArray3(p, "origin_mm");
                    double[] rd = GetDoubleArray3(p, "dir");
                    double rr = GetDouble(p, "ray_radius_mm", 2.5) * MmToM;
                    if (!ext.SelectByRay(ro[0] * MmToM, ro[1] * MmToM, ro[2] * MmToM, rd[0], rd[1], rd[2], rr, tw, false, 0, 0))
                        throw new InvalidOperationException($"SelectByRay missed target entity at ({ro[0]}, {ro[1]}, {ro[2]}) mm.");
                }

                object? entObj = ((ISelectionMgr)doc.SelectionManager).GetSelectedObject6(1, -1);
                if (entObj is null)
                    throw new InvalidOperationException($"No entity selected by ray for '{entityName}'.");
                bool named = partDoc.SetEntityName(entObj, entityName);
                string verified = partDoc.GetEntityName(entObj) ?? "";
                doc.ClearSelection2(true);
                if (!named)
                    throw new InvalidOperationException($"IPartDoc.SetEntityName returned false for '{entityName}'.");

                return new()
                {
                    ["entity_name"] = entityName,
                    ["named"] = named,
                    ["verified_name"] = verified,
                    ["type_wanted"] = tw,
                };
            }
            case "fillet":
            {
                double rM = GetDouble(p, "radius_mm") * MmToM;
                bool prop = GetBool(p, "propagate_tangent", true);
                if (p.ContainsKey("ray_origin_mm") && p.ContainsKey("ray_dir"))
                {
                    double[] ro = GetDoubleArray3(p, "ray_origin_mm"), rd = GetDoubleArray3(p, "ray_dir");
                    doc.ClearSelection2(true);
                    if (!ext.SelectByRay(ro[0] * MmToM, ro[1] * MmToM, ro[2] * MmToM, rd[0], rd[1], rd[2], GetDouble(p, "ray_radius_mm", 2.5) * MmToM, GetInt(p, "type_wanted", (int)swSelectType_e.swSelFACES), false, 1, 0))
                        throw new InvalidOperationException("Fillet SelectByRay missed target.");
                }
                int opts = prop ? 195 : 194; // swFeatureFilletPropagate(1) + UniformRadius(2) + AttachEdges(64) + KeepFeatures(128)
                object? featObj = fm.FeatureFillet3(
                    opts, rM, 0.0, 0.0,
                    (int)swFeatureFilletType_e.swFeatureFilletType_Simple,
                    (int)swFilletOverFlowType_e.swFilletOverFlowType_Default,
                    0, null, null, null, null, null, null, null);
                doc.ClearSelection2(true);
                string featName = featObj is IFeature ff ? ff.Name : "fillet";
                return new() { ["feature"] = featName, ["fillet_radius_m"] = rM, ["propagate_tangent"] = prop };
            }
            case "shell":
            {
                double tM = GetDouble(p, "thickness_mm") * MmToM; bool outw = GetBool(p, "outward", false);
                if (p.TryGetValue("open_face_rays", out var arr) && arr.ValueKind == JsonValueKind.Array) {
                    doc.ClearSelection2(true); bool app = false;
                    foreach (var it in arr.EnumerateArray()) {
                        SelectByRayParam(ext, it, (int)swSelectType_e.swSelFACES, app, 1);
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
            case "hole_wizard":
            {
                string rawHoleType = (GetString(p, "hole_type") ?? "counterbore").Trim().ToLowerInvariant();
                int genType = rawHoleType switch
                {
                    "tap" or "tapped" => (int)swWzdGeneralHoleTypes_e.swWzdTap,
                    "countersink" or "csink" => (int)swWzdGeneralHoleTypes_e.swWzdCounterSink,
                    "hole" or "drill" or "simple" => (int)swWzdGeneralHoleTypes_e.swWzdHole,
                    _ => p.TryGetValue("hole_type", out var htEl) && htEl.ValueKind == JsonValueKind.Number
                        ? htEl.GetInt32()
                        : (int)swWzdGeneralHoleTypes_e.swWzdCounterBore,
                };
                int stdIdx = GetInt(p, "standard", (int)swWzdHoleStandards_e.swStandardISO);
                int defaultFastener = genType switch
                {
                    (int)swWzdGeneralHoleTypes_e.swWzdTap => (int)swWzdHoleStandardFastenerTypes_e.swStandardISOTappedHole,
                    (int)swWzdGeneralHoleTypes_e.swWzdCounterSink => (int)swWzdHoleStandardFastenerTypes_e.swStandardISOCTSKFlatHead,
                    (int)swWzdGeneralHoleTypes_e.swWzdHole => (int)swWzdHoleStandardFastenerTypes_e.swStandardISODrillSizes,
                    _ => (int)swWzdHoleStandardFastenerTypes_e.swStandardISOSocketHeadCap,
                };
                int fastenerIdx = GetInt(p, "fastener_type", defaultFastener);
                string size = GetString(p, "size") ?? "M4";
                bool thru = GetBool(p, "through_all", false);
                double defaultDiaMm = (size.ToUpperInvariant(), genType) switch
                {
                    ("M3", (int)swWzdGeneralHoleTypes_e.swWzdTap) => 2.5,
                    ("M4", (int)swWzdGeneralHoleTypes_e.swWzdTap) => 3.3,
                    ("M5", (int)swWzdGeneralHoleTypes_e.swWzdTap) => 4.2,
                    ("M6", (int)swWzdGeneralHoleTypes_e.swWzdTap) => 5.0,
                    ("M3", _) => 3.4,
                    ("M4", _) => 4.5,
                    ("M5", _) => 5.5,
                    _ => 6.6,
                };
                double diaM = GetDouble(p, "diameter_mm", defaultDiaMm) * MmToM;
                double depthM = GetDouble(p, "depth_mm", 12.0) * MmToM;
                short endType = (short)(thru ? swEndConditions_e.swEndCondThroughAll : swEndConditions_e.swEndCondBlind);
                if (p.TryGetValue("face_ray", out var frEl) && frEl.ValueKind == JsonValueKind.Object)
                {
                    doc.ClearSelection2(true);
                    SelectByRayParam(ext, frEl, (int)swSelectType_e.swSelFACES, append: false, mark: 0);
                }
                IFeature? hw = fm.HoleWizard5(
                    genType, stdIdx, fastenerIdx, size, endType,
                    diaM, thru ? 0.0 : depthM, thru ? 0.0 : -1.0,
                    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
                    "", false, true, true, true, true, false);
                if (hw is null) throw new InvalidOperationException($"HoleWizard5 failed for size '{size}'.");
                return new() { ["feature"] = hw.Name, ["size"] = size, ["hole_type"] = genType, ["diameter_m"] = diaM, ["through_all"] = thru };
            }
            case "linear_pattern":
            {
                int c1 = GetInt(p, "count_1", 2);
                double s1M = GetDouble(p, "spacing_1_mm") * MmToM;
                int c2 = GetInt(p, "count_2", 1);
                double s2M = GetDouble(p, "spacing_2_mm", 0.0) * MmToM;
                bool flip1 = GetBool(p, "flip_dir_1", false);
                bool flip2 = GetBool(p, "flip_dir_2", false);
                bool geomPat = GetBool(p, "geometry_pattern", false);
                if (p.TryGetValue("dir1_ray", out var d1El) && d1El.ValueKind == JsonValueKind.Object)
                {
                    doc.ClearSelection2(true);
                    SelectByRayParam(ext, d1El, (int)swSelectType_e.swSelEDGES, append: false, mark: 1);
                    if (p.TryGetValue("dir2_ray", out var d2El) && d2El.ValueKind == JsonValueKind.Object)
                        SelectByRayParam(ext, d2El, (int)swSelectType_e.swSelEDGES, append: true, mark: 2);
                    if (GetString(p, "feature_name") is string fn)
                        ext.SelectByID2(fn, "BODYFEATURE", 0, 0, 0, true, 4, null, 0);
                }
                IFeature? pat = fm.FeatureLinearPattern4(
                    c1, s1M, c2, s2M, flip1, flip2, "NULL", "NULL",
                    geomPat, false, false, false, false, false, false, false, false, false, 0.0, 0.0);
                doc.ClearSelection2(true);
                if (pat is null) throw new InvalidOperationException("FeatureLinearPattern4 returned null (verify direction edge Mark=1 and feature Mark=4).");
                return new() { ["feature"] = pat.Name, ["count_1"] = c1, ["spacing_1_m"] = s1M };
            }
            case "circular_pattern":
            {
                int cnt = GetInt(p, "count", 4);
                double angRad = GetDouble(p, "total_angle_deg", 360.0) * Math.PI / 180.0;
                bool eqSp = GetBool(p, "equal_spacing", true);
                bool flipDir = GetBool(p, "flip_dir", false);
                bool geomPat = GetBool(p, "geometry_pattern", false);
                bool needClear = false;
                if (p.TryGetValue("axis_ray", out var axRay) && axRay.ValueKind == JsonValueKind.Object)
                {
                    doc.ClearSelection2(true);
                    SelectByRayParam(ext, axRay, (int)swSelectType_e.swSelFACES, append: false, mark: 1);
                    needClear = true;
                }
                else if (GetString(p, "axis_name") is string axName)
                {
                    doc.ClearSelection2(true);
                    ext.SelectByID2(axName, "AXIS", 0, 0, 0, false, 1, null, 0);
                    needClear = true;
                }
                if (GetString(p, "feature_name") is string fName)
                {
                    ext.SelectByID2(fName, "BODYFEATURE", 0, 0, 0, needClear, 4, null, 0);
                }
                IFeature? pat = fm.FeatureCircularPattern4(cnt, angRad, flipDir, "NULL", geomPat, eqSp, false);
                doc.ClearSelection2(true);
                if (pat is null) throw new InvalidOperationException("FeatureCircularPattern4 returned null (verify axis/cylinder Mark=1 and feature Mark=4).");
                return new() { ["feature"] = pat.Name, ["count"] = cnt, ["total_angle_rad"] = angRad };
            }
            case "mirror_feature":
            {
                bool mirrorBody = GetBool(p, "mirror_body", false);
                bool geomPat = GetBool(p, "geometry_pattern", false);
                bool merge = GetBool(p, "merge", true);
                if (GetString(p, "plane_name") is string plName)
                {
                    doc.ClearSelection2(true);
                    ext.SelectByID2(plName, "PLANE", 0, 0, 0, false, 2, null, 0);
                    if (GetString(p, "feature_name") is string fn)
                    {
                        ext.SelectByID2(fn, mirrorBody ? "SOLIDBODY" : "BODYFEATURE", 0, 0, 0, true, mirrorBody ? 256 : 1, null, 0);
                    }
                }
                IFeature? mf = fm.InsertMirrorFeature2(mirrorBody, geomPat, merge, false, 0);
                doc.ClearSelection2(true);
                if (mf is null) throw new InvalidOperationException("InsertMirrorFeature2 returned null (verify plane Mark=2 and feature Mark=1 / body Mark=256).");
                return new() { ["feature"] = mf.Name, ["merge"] = merge, ["mirror_body"] = mirrorBody };
            }
            case "sweep_boss":
            {
                bool merge = GetBool(p, "merge", true);
                bool circ = GetBool(p, "circular_profile", false);
                double circDiaM = GetDouble(p, "circular_profile_dia_mm", 0.0) * MmToM;
                if (GetString(p, "profile_name") is string prof && GetString(p, "path_name") is string path)
                {
                    doc.ClearSelection2(true);
                    ext.SelectByID2(prof, "SKETCH", 0, 0, 0, false, 1, null, 0);
                    ext.SelectByID2(path, "SKETCH", 0, 0, 0, true, 4, null, 0);
                }
                IFeature? swp = fm.InsertProtrusionSwept4(false, false, 0, false, false, 0, 0, false, 0, 0, 0, 0, merge, true, true, 0, true, circ, circDiaM, 0);
                doc.ClearSelection2(true);
                if (swp is null) throw new InvalidOperationException("InsertProtrusionSwept4 returned null (verify profile Mark=1 and path Mark=4).");
                return new() { ["feature"] = swp.Name, ["circular_profile"] = circ };
            }
            case "create_thread":
            {
                double diaMm = GetDouble(p, "diameter_mm", 6.0);
                double pitchMm = GetDouble(p, "pitch_mm", 1.0);
                double lenMm = GetDouble(p, "length_mm", 12.0);
                double diaM = diaMm * MmToM;
                double pitchM = pitchMm * MmToM;
                double lenM = lenMm * MmToM;
                string mode = (GetString(p, "mode") ?? "cosmetic").Trim().ToLowerInvariant();
                string sizeStr = GetString(p, "size") ?? $"M{diaMm:0.##}x{pitchMm:0.##}";
                string calloutStr = GetString(p, "callout") ?? sizeStr;
                int stdIdx = GetInt(p, "standard", (int)swWzdHoleStandards_e.swStandardISO);

                if (p.TryGetValue("edge_ray", out var erEl) && erEl.ValueKind == JsonValueKind.Object)
                {
                    doc.ClearSelection2(true);
                    SelectByRayParam(ext, erEl, (int)swSelectType_e.swSelEDGES, append: false, mark: 0);
                }
                else if (p.TryGetValue("ray_origin_mm", out _) && p.TryGetValue("ray_dir", out _))
                {
                    double[] ro = GetDoubleArray3(p, "ray_origin_mm");
                    double[] rd = GetDoubleArray3(p, "ray_dir");
                    double rr = GetDouble(p, "ray_radius_mm", 2.5) * MmToM;
                    int tw = GetInt(p, "type_wanted", (int)swSelectType_e.swSelEDGES);
                    doc.ClearSelection2(true);
                    if (!ext.SelectByRay(ro[0] * MmToM, ro[1] * MmToM, ro[2] * MmToM, rd[0], rd[1], rd[2], rr, tw, false, 0, 0))
                        throw new InvalidOperationException($"SelectByRay missed thread target at ({ro[0]}, {ro[1]}, {ro[2]}) mm.");
                }

                if (mode == "physical")
                {
                    object? selObj = ((ISelectionMgr)doc.SelectionManager).GetSelectedObject6(1, -1);
                    if (fm.CreateDefinition((int)swFeatureNameID_e.swFmSweepThread) is not IThreadFeatureData tfd)
                        throw new InvalidOperationException("CreateDefinition(swFmSweepThread) returned null.");
                    if (selObj is IEdge selEdge)
                        tfd.Edge = (Edge)selEdge;
                    tfd.EndCondition = (int)swThreadEndCondition_e.swThreadEndCondition_Blind;
                    tfd.BlindDepth = lenM;
                    tfd.DiameterOverride = true;
                    tfd.Diameter = diaM;
                    tfd.PitchOverride = true;
                    tfd.Pitch = pitchM;
                    tfd.ThreadMethod = (int)swThreadMethod_e.swThreadMethod_Cut;
                    IFeature? phys = fm.CreateFeature(tfd);
                    doc.ClearSelection2(true);
                    if (phys is null) throw new InvalidOperationException("CreateFeature(ThreadFeatureData) returned null.");
                    return new() { ["feature"] = phys.Name, ["mode"] = "physical", ["diameter_mm"] = diaMm, ["pitch_mm"] = pitchMm, ["length_mm"] = lenMm };
                }

                bool? isInternal = p.ContainsKey("is_internal") ? GetBool(p, "is_internal", false) : null;
                object? cSelObj = ((ISelectionMgr)doc.SelectionManager).GetSelectedObject6(1, -1);
                if (cSelObj is IEdge cEdge && cEdge.GetCurve() is ICurve cCurve && cCurve.IsCircle()
                    && cCurve.CircleParams is double[] cp && cp.Length >= 7)
                {
                    double edgeDiaMm = cp[6] * 2000.0;
                    if (isInternal == true && diaMm <= edgeDiaMm + 0.01)
                        throw new ArgumentException($"Internal cosmetic thread major diameter ({diaMm:0.##} mm) must be larger than the tap-drill hole diameter ({edgeDiaMm:0.##} mm).");
                    if (isInternal == false && diaMm >= edgeDiaMm - 0.01)
                        throw new ArgumentException($"External cosmetic thread minor diameter ({diaMm:0.##} mm) must be smaller than the shaft diameter ({edgeDiaMm:0.##} mm).");
                    if (isInternal is null && Math.Abs(diaMm - edgeDiaMm) < 0.05)
                        throw new ArgumentException($"Cosmetic thread diameter ({diaMm:0.##} mm) cannot equal the selected edge diameter ({edgeDiaMm:0.##} mm): use major diameter > hole diameter for internal holes or minor diameter < shaft diameter for external shafts.");
                }

                IFeature? cth = fm.InsertCosmeticThread3(
                    stdIdx,
                    "Machine Threads",
                    sizeStr,
                    diaM,
                    (int)swCosmeticThreadType_e.swApplyCosmeticThread_Blind,
                    lenM,
                    calloutStr);
                if (cth is null)
                {
                    cth = fm.InsertCosmeticThread2(
                        (short)swCosmeticThreadType_e.swApplyCosmeticThread_Blind,
                        diaM,
                        lenM,
                        calloutStr);
                }
                doc.ClearSelection2(true);
                if (cth is null) throw new InvalidOperationException("InsertCosmeticThread3/InsertCosmeticThread2 returned null (select cylindrical circular edge).");
                return new() { ["feature"] = cth.Name, ["mode"] = "cosmetic", ["diameter_mm"] = diaMm, ["pitch_mm"] = pitchMm, ["length_mm"] = lenMm, ["callout"] = calloutStr };
            }
            case "loft_boss":
            {
                bool closed = GetBool(p, "closed", false);
                bool merge = GetBool(p, "merge", true);
                if (p.TryGetValue("profile_names", out var profArr) && profArr.ValueKind == JsonValueKind.Array)
                {
                    doc.ClearSelection2(true);
                    bool app = false;
                    foreach (var it in profArr.EnumerateArray())
                    {
                        if (it.ValueKind == JsonValueKind.String && it.GetString() is string pn)
                        {
                            ext.SelectByID2(pn, "SKETCH", 0, 0, 0, app, 1, null, 0);
                            app = true;
                        }
                    }
                }
                IFeature? loft = fm.InsertProtrusionBlend2(closed, true, false, 1.0, 0, 0, 0, 0, true, true, false, 0, 0, 0, merge, true, true, 0);
                doc.ClearSelection2(true);
                if (loft is null) throw new InvalidOperationException("InsertProtrusionBlend2 returned null (verify ordered profiles Mark=1).");
                return new() { ["feature"] = loft.Name, ["closed"] = closed };
            }
            case "create_ref_plane":
            {
                string basePlane = GetString(p, "base_plane") ?? "Front Plane";
                double offM = GetDouble(p, "offset_mm", 10.0) * MmToM;
                double angRad = GetDouble(p, "angle_deg", 0.0) * Math.PI / 180.0;
                bool flip = GetBool(p, "flip", false);
                doc.ClearSelection2(true);
                if (!ext.SelectByID2(basePlane, "PLANE", 0, 0, 0, false, 0, null, 0))
                    throw new InvalidOperationException($"Base plane '{basePlane}' not found.");
                int c1, c2 = 0;
                double v1, v2 = 0;
                if (Math.Abs(angRad) > 1e-6)
                {
                    if (GetString(p, "axis_name") is string axName)
                        ext.SelectByID2(axName, "AXIS", 0, 0, 0, true, 0, null, 0);
                    c1 = (int)swRefPlaneReferenceConstraints_e.swRefPlaneReferenceConstraint_Angle;
                    v1 = angRad;
                    c2 = (int)swRefPlaneReferenceConstraints_e.swRefPlaneReferenceConstraint_Coincident;
                }
                else
                {
                    c1 = (int)swRefPlaneReferenceConstraints_e.swRefPlaneReferenceConstraint_Distance
                        | (flip || offM < 0 ? (int)swRefPlaneReferenceConstraints_e.swRefPlaneReferenceConstraint_OptionFlip : 0);
                    v1 = Math.Abs(offM);
                }
                object? refObj = fm.InsertRefPlane(c1, v1, c2, v2, 0, 0.0);
                doc.ClearSelection2(true);
                if (refObj is not IFeature refFeat)
                    throw new InvalidOperationException("InsertRefPlane returned null.");
                if (GetString(p, "name") is string customName && !string.IsNullOrWhiteSpace(customName))
                {
                    refFeat.Name = customName;
                }
                return new() { ["feature"] = refFeat.Name, ["base_plane"] = basePlane, ["offset_m"] = offM, ["angle_rad"] = angRad };
            }
            case "create_ref_axis":
            {
                bool twoPlanes = GetBool(p, "two_planes", true);
                if (p.TryGetValue("face_ray", out var frEl) && frEl.ValueKind == JsonValueKind.Object)
                {
                    doc.ClearSelection2(true);
                    SelectByRayParam(ext, frEl, (int)swSelectType_e.swSelFACES, append: false, mark: 0);
                    twoPlanes = false;
                }
                else if (GetString(p, "plane_1") is string p1 && GetString(p, "plane_2") is string p2)
                {
                    doc.ClearSelection2(true);
                    ext.SelectByID2(p1, "PLANE", 0, 0, 0, false, 0, null, 0);
                    ext.SelectByID2(p2, "PLANE", 0, 0, 0, true, 0, null, 0);
                    twoPlanes = true;
                }
                bool ok = doc.InsertAxis2(twoPlanes);
                doc.ClearSelection2(true);
                if (!ok) throw new InvalidOperationException("InsertAxis2 returned false (select cylindrical face or two planes).");
                return new() { ["axis_created"] = true, ["two_planes"] = twoPlanes };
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
                double wM = (p.ContainsKey("distance_mm") ? GetDouble(p, "distance_mm") : GetDouble(p, "width_mm")) * MmToM;
                double aRad = GetDouble(p, "angle_deg", 45) * Math.PI / 180.0;
                if (p.ContainsKey("ray_origin_mm") && p.ContainsKey("ray_dir"))
                {
                    double[] ro = GetDoubleArray3(p, "ray_origin_mm"), rd = GetDoubleArray3(p, "ray_dir");
                    doc.ClearSelection2(true);
                    if (!ext.SelectByRay(ro[0] * MmToM, ro[1] * MmToM, ro[2] * MmToM, rd[0], rd[1], rd[2], GetDouble(p, "ray_radius_mm", 2.5) * MmToM, GetInt(p, "type_wanted", (int)swSelectType_e.swSelFACES), false, 0, 0))
                        throw new InvalidOperationException("Chamfer SelectByRay missed target.");
                }
                IFeature? chFeat = fm.InsertFeatureChamfer(4, 1, wM, aRad, 0, 0, 0, 0);
                doc.ClearSelection2(true);
                if (chFeat is null) throw new InvalidOperationException("InsertFeatureChamfer returned null (verify selected face/edge).");
                return new() { ["feature"] = chFeat.Name, ["distance_m"] = wM, ["angle_rad"] = aRad };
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
            case "add_component":
            {
                if (doc is not IAssemblyDoc asm) throw new InvalidOperationException($"{action} requires active ASSEMBLY.");
                string cpath = Path.GetFullPath(RequireString(p, "component_path"));
                double[]? xformData = null;
                double xm, ym, zm;
                if (p.TryGetValue("transform_matrix", out var tmEl) && tmEl.ValueKind == JsonValueKind.Array)
                {
                    if (tmEl.GetArrayLength() < 16)
                        throw new ArgumentException("Parameter 'transform_matrix' must be a 16-element float array.");
                    xformData = new double[16];
                    for (int i = 0; i < 16; i++) xformData[i] = tmEl[i].GetDouble();
                    xm = p.ContainsKey("x_mm") ? GetDouble(p, "x_mm") * MmToM : xformData[9];
                    ym = p.ContainsKey("y_mm") ? GetDouble(p, "y_mm") * MmToM : xformData[10];
                    zm = p.ContainsKey("z_mm") ? GetDouble(p, "z_mm") * MmToM : xformData[11];
                    xformData[9] = xm;
                    xformData[10] = ym;
                    xformData[11] = zm;
                }
                else
                {
                    xm = GetDouble(p, "x_mm", 0) * MmToM;
                    ym = GetDouble(p, "y_mm", 0) * MmToM;
                    zm = GetDouble(p, "z_mm", 0) * MmToM;
                    if (p.ContainsKey("rotation_deg"))
                    {
                        double[] rotDeg = GetDoubleArray3(p, "rotation_deg");
                        xformData = BuildTransformArrayFromEulerDeg(rotDeg[0], rotDeg[1], rotDeg[2], xm, ym, zm);
                    }
                    else
                    {
                        xformData = new double[]
                        {
                            1.0, 0.0, 0.0,
                            0.0, 1.0, 0.0,
                            0.0, 0.0, 1.0,
                            xm, ym, zm,
                            1.0,
                            0.0, 0.0, 0.0
                        };
                    }
                }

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
                bool transformApplied = false;
                if (swApp.GetMathUtility() is IMathUtility mathUtil)
                {
                    bool wasFixed = comp.IsFixed();
                    bool explicitTransform = p.ContainsKey("transform_matrix") || p.ContainsKey("rotation_deg");
                    if (!wasFixed || explicitTransform || xm != 0.0 || ym != 0.0 || zm != 0.0)
                    {
                        if (wasFixed)
                        {
                            comp.Select4(false, null, false);
                            asm.UnfixComponent();
                        }
                        if (mathUtil.CreateTransform(xformData) is MathTransform xform)
                        {
                            comp.Transform2 = xform;
                            doc.ForceRebuild3(false);
                            transformApplied = true;
                        }
                        if (wasFixed)
                        {
                            comp.Select4(false, null, false);
                            asm.FixComponent();
                            doc.ClearSelection2(true);
                        }
                    }
                }
                return new()
                {
                    ["component_name"] = comp.Name2,
                    ["origin_m"] = new[] { xm, ym, zm },
                    ["transform_applied"] = transformApplied,
                    ["transform_matrix"] = xformData,
                };
            }

            case "inspect_assembly_transforms":
            {
                if (doc is not IAssemblyDoc asm) throw new InvalidOperationException("inspect_assembly_transforms requires active ASSEMBLY.");
                var compsOut = new List<Dictionary<string, object?>>();
                if (asm.GetComponents(false) is Array compArr)
                {
                    foreach (object? item in compArr)
                    {
                        if (item is IComponent2 c)
                        {
                            var (mat16, posMm, rot3x3) = ExtractTransformInfo(c);
                            string solvingMode = c.Solving == (int)swComponentSolvingOption_e.swComponentFlexibleSolving
                                ? "flexible"
                                : "rigid";
                            compsOut.Add(new()
                            {
                                ["name"] = c.Name2,
                                ["suppressed"] = c.IsSuppressed(),
                                ["fixed"] = c.IsFixed(),
                                ["solving"] = solvingMode,
                                ["transform_matrix"] = mat16,
                                ["position_mm"] = posMm,
                                ["rotation_matrix"] = rot3x3,
                            });
                        }
                    }
                }
                return new()
                {
                    ["title"] = doc.GetTitle(),
                    ["component_count"] = compsOut.Count,
                    ["components"] = compsOut,
                };
            }

            case "set_component_solving":
            {
                if (doc is not IAssemblyDoc asm) throw new InvalidOperationException("set_component_solving requires active ASSEMBLY.");
                string cname = RequireString(p, "component_name");
                bool flexible = GetBool(p, "flexible", true);
                int solvingOpt = flexible
                    ? (int)swComponentSolvingOption_e.swComponentFlexibleSolving
                    : (int)swComponentSolvingOption_e.swComponentRigidSolving;
                IComponent2 targetComp = FindAssemblyComponent(asm, cname)
                    ?? throw new InvalidOperationException($"Component '{cname}' not found in assembly.");
                doc.ClearSelection2(true);
                if (!targetComp.Select4(false, null, false) && !ext.SelectByID2(cname, "COMPONENT", 0, 0, 0, false, 0, null, 0))
                    throw new InvalidOperationException($"Component '{cname}' could not be selected.");
                int supp = targetComp.GetSuppression2();
                bool vis = targetComp.Visible == (int)swComponentVisibilityState_e.swComponentVisible;
                string refCfg = targetComp.ReferencedConfiguration ?? "";
                bool exclBom = targetComp.ExcludeFromBOM;
                bool isEnv = targetComp.IsEnvelope();
                bool okProp = asm.CompConfigProperties6(supp, solvingOpt, vis, !string.IsNullOrEmpty(refCfg), refCfg, exclBom, isEnv, 0);
                if (!okProp)
                {
                    okProp = asm.CompConfigProperties5(supp, solvingOpt, vis, !string.IsNullOrEmpty(refCfg), refCfg, exclBom, isEnv);
                }
                doc.ClearSelection2(true);
                doc.ForceRebuild3(false);
                if (!okProp)
                    throw new InvalidOperationException($"CompConfigProperties6 failed setting solving={solvingOpt} on '{targetComp.Name2}'.");
                return new()
                {
                    ["component_name"] = targetComp.Name2,
                    ["flexible"] = flexible,
                    ["solving"] = targetComp.Solving,
                    ["solving_mode"] = flexible ? "flexible" : "rigid",
                };
            }

            case "list_dimensions":
            {
                var dimsOut = new List<Dictionary<string, object?>>();
                var seen = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
                void ScanFeatureDims(IFeature featObj, string ownerName)
                {
                    IDisplayDimension? disp = featObj.GetFirstDisplayDimension() as IDisplayDimension;
                    while (disp is not null)
                    {
                        if (disp.GetDimension2(0) is IDimension dim)
                        {
                            string fullName = string.IsNullOrWhiteSpace(dim.FullName) ? dim.Name : dim.FullName;
                            if (seen.Add(fullName))
                            {
                                int dimType = dim.GetType();
                                double sysVal = dim.SystemValue;
                                bool isAngular = dimType == (int)swDimensionParamType_e.swDimensionParamTypeDoubleAngular;
                                double userVal = isAngular ? Math.Round(sysVal * 180.0 / Math.PI, 6) : Math.Round(sysVal * 1000.0, 6);
                                dimsOut.Add(new()
                                {
                                    ["full_name"] = fullName,
                                    ["name"] = dim.Name,
                                    ["feature"] = ownerName,
                                    ["unit"] = isAngular ? "deg" : "mm",
                                    ["value"] = userVal,
                                    ["system_value"] = sysVal,
                                    ["dimension_type"] = dimType,
                                });
                            }
                        }
                        disp = featObj.GetNextDisplayDimension(disp) as IDisplayDimension;
                    }
                }
                IFeature? feat = doc.FirstFeature() as IFeature;
                while (feat is not null)
                {
                    ScanFeatureDims(feat, feat.Name);
                    IFeature? sub = feat.GetFirstSubFeature() as IFeature;
                    while (sub is not null)
                    {
                        ScanFeatureDims(sub, sub.Name);
                        sub = sub.GetNextSubFeature() as IFeature;
                    }
                    feat = feat.GetNextFeature() as IFeature;
                }
                return new() { ["count"] = dimsOut.Count, ["dimensions"] = dimsOut };
            }

            case "set_dimension":
            {
                string dimName = (GetString(p, "name") ?? GetString(p, "dimension_name") ?? "").Trim();
                if (string.IsNullOrWhiteSpace(dimName)) throw new ArgumentException("Missing required parameter 'name'.");
                IDimension? dim = doc.Parameter(dimName) as IDimension;
                if (dim is null)
                {
                    IFeature? feat = doc.FirstFeature() as IFeature;
                    while (feat is not null && dim is null)
                    {
                        dim = FindDimensionInFeature(feat, dimName);
                        if (dim is not null) break;
                        IFeature? sub = feat.GetFirstSubFeature() as IFeature;
                        while (sub is not null && dim is null)
                        {
                            dim = FindDimensionInFeature(sub, dimName);
                            sub = sub.GetNextSubFeature() as IFeature;
                        }
                        feat = feat.GetNextFeature() as IFeature;
                    }
                }
                if (dim is null) throw new InvalidOperationException($"Dimension '{dimName}' not found on active document.");

                int dimType = dim.GetType();
                bool isAngular = dimType == (int)swDimensionParamType_e.swDimensionParamTypeDoubleAngular
                    || p.ContainsKey("value_deg")
                    || string.Equals(GetString(p, "unit"), "deg", StringComparison.OrdinalIgnoreCase);
                double oldSys = dim.SystemValue;
                double oldUser = isAngular ? oldSys * 180.0 / Math.PI : oldSys * 1000.0;

                double newUser, newSys;
                string unitLbl;
                if (p.ContainsKey("value_deg"))
                {
                    newUser = GetDouble(p, "value_deg");
                    newSys = newUser * Math.PI / 180.0;
                    unitLbl = "deg";
                }
                else if (p.ContainsKey("value_mm"))
                {
                    newUser = GetDouble(p, "value_mm");
                    newSys = newUser * MmToM;
                    unitLbl = "mm";
                }
                else if (p.ContainsKey("value"))
                {
                    newUser = GetDouble(p, "value");
                    newSys = isAngular ? newUser * Math.PI / 180.0 : newUser * MmToM;
                    unitLbl = isAngular ? "deg" : "mm";
                }
                else
                {
                    throw new ArgumentException("Provide 'value_mm', 'value_deg', or 'value' for set_dimension.");
                }

                dim.SetSystemValue3(newSys, (int)swSetValueInConfiguration_e.swSetValue_InThisConfiguration, null);
                bool rebuilt = doc.ForceRebuild3(false);
                string resolvedDimName = string.IsNullOrWhiteSpace(dim.FullName) ? dim.Name : dim.FullName;
                return new()
                {
                    ["dimension_name"] = resolvedDimName,
                    ["unit"] = unitLbl,
                    ["old_value"] = Math.Round(oldUser, 6),
                    ["new_value"] = Math.Round(newUser, 6),
                    ["rebuilt"] = rebuilt,
                };
            }

            case "set_material":
            {
                if (doc is not IPartDoc partDoc) throw new InvalidOperationException("set_material requires active PART.");
                string matName = (GetString(p, "material_name") ?? GetString(p, "material") ?? "").Trim();
                if (string.IsNullOrWhiteSpace(matName)) throw new ArgumentException("Missing required parameter 'material_name'.");
                string dbName = GetString(p, "database") ?? "";
                string cfgName = GetString(p, "config_name") ?? "";
                partDoc.SetMaterialPropertyName2(cfgName, dbName, matName);
                string dbOut = "";
                string appliedName = partDoc.GetMaterialPropertyName2(cfgName, out dbOut) ?? "";
                if (string.IsNullOrWhiteSpace(appliedName) && string.IsNullOrWhiteSpace(dbName))
                {
                    partDoc.SetMaterialPropertyName2(cfgName, "SOLIDWORKS Materials", matName);
                    appliedName = partDoc.GetMaterialPropertyName2(cfgName, out dbOut) ?? "";
                }
                doc.ForceRebuild3(false);
                var massProps = new Dictionary<string, object?>();
                if (ext.CreateMassProperty() is IMassProperty mp)
                {
                    double[]? com = mp.CenterOfMass as double[];
                    massProps["density_kg_m3"] = Math.Round(mp.Density, 3);
                    massProps["mass_g"] = Math.Round(mp.Mass * 1000.0, 4);
                    massProps["volume_mm3"] = Math.Round(mp.Volume * 1e9, 4);
                    massProps["surface_area_mm2"] = Math.Round(mp.SurfaceArea * 1e6, 4);
                    massProps["center_of_mass_mm"] = com is { Length: >= 3 }
                        ? new[] { Math.Round(com[0] * 1000.0, 4), Math.Round(com[1] * 1000.0, 4), Math.Round(com[2] * 1000.0, 4) }
                        : null;
                }
                return new()
                {
                    ["material_name"] = string.IsNullOrWhiteSpace(appliedName) ? matName : appliedName,
                    ["database"] = string.IsNullOrWhiteSpace(dbOut) ? dbName : dbOut,
                    ["config_name"] = cfgName,
                    ["mass_properties"] = massProps,
                };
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
                var (mName, mId, err) = AddMateCore(asm, doc, p);
                return new() { ["mate_added"] = mName, ["error_status"] = err };
            }

            case "add_mate_by_ray":
            {
                if (doc is not IAssemblyDoc asm) throw new InvalidOperationException("add_mate_by_ray requires active ASSEMBLY.");
                double[] r1o = GetDoubleArray3(p, "ray1_origin_mm");
                double[] r1d = GetDoubleArray3(p, "ray1_dir");
                double[] r2o = GetDoubleArray3(p, "ray2_origin_mm");
                double[] r2d = GetDoubleArray3(p, "ray2_dir");
                double rayRadM = GetDouble(p, "ray_radius_mm", 1.0) * MmToM;
                int typeWanted = GetInt(p, "type_wanted", (int)swSelectType_e.swSelFACES);

                doc.ClearSelection2(true);
                bool hit1 = ext.SelectByRay(r1o[0] * MmToM, r1o[1] * MmToM, r1o[2] * MmToM, r1d[0], r1d[1], r1d[2], rayRadM, typeWanted, false, 1, 0);
                if (!hit1) throw new InvalidOperationException($"SelectByRay #1 missed target face at ({r1o[0]}, {r1o[1]}, {r1o[2]}) mm dir ({r1d[0]}, {r1d[1]}, {r1d[2]}).");
                bool hit2 = ext.SelectByRay(r2o[0] * MmToM, r2o[1] * MmToM, r2o[2] * MmToM, r2d[0], r2d[1], r2d[2], rayRadM, typeWanted, true, 1, 0);
                if (!hit2) throw new InvalidOperationException($"SelectByRay #2 missed target face at ({r2o[0]}, {r2o[1]}, {r2o[2]}) mm dir ({r2d[0]}, {r2d[1]}, {r2d[2]}).");
                if (p.TryGetValue("ray3_origin_mm", out _) && p.TryGetValue("ray3_dir", out _))
                {
                    double[] r3o = GetDoubleArray3(p, "ray3_origin_mm"), r3d = GetDoubleArray3(p, "ray3_dir");
                    if (!ext.SelectByRay(r3o[0] * MmToM, r3o[1] * MmToM, r3o[2] * MmToM, r3d[0], r3d[1], r3d[2], rayRadM, typeWanted, true, 1, 0))
                        throw new InvalidOperationException($"SelectByRay #3 missed target face at ({r3o[0]}, {r3o[1]}, {r3o[2]}) mm.");
                }
                if (p.TryGetValue("ray4_origin_mm", out _) && p.TryGetValue("ray4_dir", out _))
                {
                    double[] r4o = GetDoubleArray3(p, "ray4_origin_mm"), r4d = GetDoubleArray3(p, "ray4_dir");
                    if (!ext.SelectByRay(r4o[0] * MmToM, r4o[1] * MmToM, r4o[2] * MmToM, r4d[0], r4d[1], r4d[2], rayRadM, typeWanted, true, 1, 0))
                        throw new InvalidOperationException($"SelectByRay #4 missed target face at ({r4o[0]}, {r4o[1]}, {r4o[2]}) mm.");
                }

                var (mName, mId, err) = AddMateCore(asm, doc, p, clearAfter: true);
                return new() { ["mate_added"] = mName, ["mate_type_id"] = mId, ["error_status"] = err, ["hit1"] = hit1, ["hit2"] = hit2 };
            }

            case "add_mate_by_entity_name":
            {
                if (doc is not IAssemblyDoc asm) throw new InvalidOperationException("add_mate_by_entity_name requires active ASSEMBLY.");
                string ent1 = RequireString(p, "entity1_name").Trim();
                string? comp1 = GetString(p, "comp1_name");
                string type1 = (GetString(p, "entity1_type") ?? "FACE").Trim().ToUpperInvariant();
                string ent2 = RequireString(p, "entity2_name").Trim();
                string? comp2 = GetString(p, "comp2_name");
                string type2 = (GetString(p, "entity2_type") ?? "FACE").Trim().ToUpperInvariant();

                doc.ClearSelection2(true);
                string resolved1 = SelectNamedEntityForMate(asm, doc, ext, comp1, ent1, type1, append: false);
                string resolved2 = SelectNamedEntityForMate(asm, doc, ext, comp2, ent2, type2, append: true);

                var (mName, mId, err) = AddMateCore(asm, doc, p, clearAfter: true);
                return new()
                {
                    ["mate_added"] = mName,
                    ["mate_type_id"] = mId,
                    ["error_status"] = err,
                    ["entity1_resolved"] = resolved1,
                    ["entity2_resolved"] = resolved2,
                };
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

            case "capture_section_view":
            {
                string outPath = Path.GetFullPath(RequireString(p, "output_path"));
                Directory.CreateDirectory(Path.GetDirectoryName(outPath)!);
                string planeName = GetString(p, "plane_name") ?? "Front Plane";
                double offsetM = GetDouble(p, "offset_mm", 0.0) * MmToM;
                bool reverse = GetBool(p, "reverse", false);
                bool showCap = GetBool(p, "show_cap", true);
                string vName = GetString(p, "view_name") ?? "isometric";
                int wPx = GetInt(p, "width_px", 1280);
                int hPx = GetInt(p, "height_px", 800);
                if (!ViewIds.TryGetValue(vName, out int vid)) throw new ArgumentException($"Unknown view '{vName}'.");

                doc.ClearSelection2(true);
                if (!ext.SelectByID2(planeName, "PLANE", 0, 0, 0, false, 0, null, 0))
                    throw new InvalidOperationException($"Section plane '{planeName}' not found.");
                object? planeObj = ((ISelectionMgr)doc.SelectionManager).GetSelectedObject6(1, -1);
                doc.ClearSelection2(true);

                IModelViewManager mvm = doc.ModelViewManager;
                SectionViewData sv = mvm.CreateSectionViewData();
                sv.FirstPlane = planeObj;
                sv.FirstOffset = offsetM;
                sv.FirstReverseDirection = reverse;
                sv.ShowSectionCap = showCap;
                sv.Redraw = true;

                if (!mvm.CreateSectionView(sv))
                    throw new InvalidOperationException($"CreateSectionView failed for plane '{planeName}'.");
                try
                {
                    doc.ShowNamedView2("", vid);
                    doc.ViewZoomtofit2();
                    doc.GraphicsRedraw2();
                    if (!doc.SaveBMP(outPath, wPx, hPx))
                        throw new InvalidOperationException($"SaveBMP failed for section view '{outPath}'.");
                }
                finally
                {
                    mvm.RemoveSectionView();
                    doc.GraphicsRedraw2();
                }

                return new()
                {
                    ["captured"] = true,
                    ["output_path"] = outPath,
                    ["plane_name"] = planeName,
                    ["offset_mm"] = offsetM / MmToM,
                    ["view_name"] = vName,
                    ["width_px"] = wPx,
                    ["height_px"] = hPx,
                };
            }

            case "capture_exploded_view":
            {
                if (doc is not IAssemblyDoc asm)
                    throw new InvalidOperationException("capture_exploded_view requires active ASSEMBLY.");
                string outPath = Path.GetFullPath(RequireString(p, "output_path"));
                Directory.CreateDirectory(Path.GetDirectoryName(outPath)!);
                double stepMm = GetDouble(p, "explode_step_mm", 45.0);
                double stepM = stepMm * MmToM;
                string vName = GetString(p, "view_name") ?? "isometric";
                int wPx = GetInt(p, "width_px", 1280);
                int hPx = GetInt(p, "height_px", 800);
                bool useExisting = GetBool(p, "use_existing_explode", true);
                if (!ViewIds.TryGetValue(vName, out int vid)) throw new ArgumentException($"Unknown view '{vName}'.");

                string? usedExplodeName = null;
                var savedTransforms = new List<(IComponent2 Comp, MathTransform OrigTransform)>();
                bool usedNative = false;

                if (useExisting && asm.GetExplodedViewCount() > 0 && asm.GetExplodedViewNames() is Array names && names.Length > 0)
                {
                    usedExplodeName = names.GetValue(0)?.ToString();
                    if (!string.IsNullOrWhiteSpace(usedExplodeName) && asm.ShowExploded2(true, usedExplodeName))
                    {
                        usedNative = true;
                    }
                }

                try
                {
                    if (!usedNative)
                    {
                        IMathUtility? mathUtil = swApp.GetMathUtility() as IMathUtility;
                        if (mathUtil is null) throw new InvalidOperationException("GetMathUtility returned null.");
                        if (asm.GetComponents(true) is Array compArr)
                        {
                            var comps = new List<(IComponent2 Comp, MathTransform Xform, double[] Data, bool Fixed)>();
                            foreach (object? item in compArr)
                            {
                                if (item is IComponent2 c && !c.IsSuppressed() && c.Transform2 is MathTransform xf && xf.ArrayData is double[] arr && arr.Length >= 16)
                                {
                                    comps.Add((c, xf, (double[])arr.Clone(), c.IsFixed()));
                                    savedTransforms.Add((c, xf));
                                }
                            }

                            if (comps.Count > 1)
                            {
                                var anchor = comps.FirstOrDefault(x => x.Fixed);
                                double ax = anchor.Comp is not null ? anchor.Data[9] : comps.Average(x => x.Data[9]);
                                double ay = anchor.Comp is not null ? anchor.Data[10] : comps.Average(x => x.Data[10]);
                                double az = anchor.Comp is not null ? anchor.Data[11] : comps.Average(x => x.Data[11]);

                                // Order non-fixed parts along +Y so stacked parts separate cleanly without overlapping
                                int stackIdx = 0;
                                foreach (var (comp, _xf, arr, isFixed) in comps.OrderBy(x => x.Data[10]))
                                {
                                    if (isFixed) continue;
                                    stackIdx++;
                                    double dx = arr[9] - ax;
                                    double dy = arr[10] - ay;
                                    double dz = arr[11] - az;
                                    double rXz = Math.Sqrt(dx * dx + dz * dz);
                                    double[] exploded = (double[])arr.Clone();
                                    if (rXz > 0.005)
                                    {
                                        exploded[9] += (dx / rXz) * stepM;
                                        exploded[11] += (dz / rXz) * stepM;
                                    }
                                    exploded[10] += dy * 0.45 + stackIdx * (stepM * 0.45);
                                    if (mathUtil.CreateTransform(exploded) is MathTransform nx)
                                    {
                                        comp.Transform2 = nx;
                                    }
                                }
                            }
                        }
                    }

                    doc.ShowNamedView2("", vid);
                    doc.ViewZoomtofit2();
                    doc.GraphicsRedraw2();
                    if (!doc.SaveBMP(outPath, wPx, hPx))
                        throw new InvalidOperationException($"SaveBMP failed for exploded view '{outPath}'.");
                }
                finally
                {
                    if (usedNative && !string.IsNullOrWhiteSpace(usedExplodeName))
                    {
                        asm.ShowExploded2(false, usedExplodeName);
                    }
                    else
                    {
                        foreach (var (comp, origXf) in savedTransforms)
                        {
                            try { comp.Transform2 = origXf; } catch { /* ignore cleanup error */ }
                        }
                        doc.ForceRebuild3(false);
                    }
                    doc.GraphicsRedraw2();
                }

                return new()
                {
                    ["captured"] = true,
                    ["output_path"] = outPath,
                    ["mode"] = usedNative ? "native_exploded_view" : "temporary_transform_explode",
                    ["components_restored"] = savedTransforms.Count,
                    ["explode_step_mm"] = stepMm,
                    ["view_name"] = vName,
                    ["width_px"] = wPx,
                    ["height_px"] = hPx,
                };
            }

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

    private static List<WhatsWrongItemDto> DiffNewErrors(List<WhatsWrongItemDto> before, List<WhatsWrongItemDto> after, bool includeWarnings = false)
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
            if (seen[key] > counts.GetValueOrDefault(key) && (includeWarnings || !item.IsWarning))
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

    private static void AddSegmentConstraint(IModelDoc2 doc, ISketchSegment seg, string constraint)
    {
        doc.ClearSelection2(true);
        seg.Select4(false, null);
        doc.SketchAddConstraints(constraint);
    }

    private static bool SelectOriginPoint(IModelDocExtension ext, bool append)
        => ext.SelectByID2("Point1@Origin", "EXTSKETCHPOINT", 0, 0, 0, append, 0, null, 0)
        || ext.SelectByID2("", "EXTSKETCHPOINT", 0, 0, 0, append, 0, null, 0);

    private static int CountUnderdefined(ISketch? activeSk, int constrainedStatus)
    {
        if (constrainedStatus == (int)swConstrainedStatus_e.swFullyConstrained || activeSk is null)
            return 0;
        int count = 0;
        if (activeSk.GetSketchPoints2() is object[] pts)
        {
            foreach (var obj in pts)
                if (obj is ISketchPoint sp && sp.Status == (int)swConstrainedStatus_e.swUnderConstrained)
                    count++;
        }
        if (activeSk.GetSketchSegments() is object[] segs)
        {
            foreach (var obj in segs)
                if (obj is ISketchSegment ss && ss.Status == (int)swConstrainedStatus_e.swUnderConstrained)
                    count++;
        }
        return count;
    }

    private BridgeBatchExecutionResponse ExecuteBatchOnSta(BridgeBatchExecutionRequest req)
    {
        var results = new List<BridgeExecutionResponse>(req.Actions.Count);
        int succeeded = 0;
        int? failedIdx = null;
        string status = "ok";

        for (int i = 0; i < req.Actions.Count; i++)
        {
            var step = req.Actions[i];
            var singleReq = new BridgeExecutionRequest(
                step.Action,
                step.Params,
                req.RollbackOnError,
                req.TargetPid,
                false);
            var stepRes = ExecuteOnSta(singleReq);
            results.Add(stepRes);
            if (string.Equals(stepRes.Status, "ok", StringComparison.OrdinalIgnoreCase))
            {
                succeeded++;
            }
            else
            {
                failedIdx ??= i;
                status = stepRes.Status;
                if (req.StopOnError) break;
            }
        }

        int? wwCount = null;
        var wwItems = new List<WhatsWrongItemDto>();
        try
        {
            if (_boundApp?.ActiveDoc is IModelDoc2 activeDoc)
            {
                wwItems = ReadWhatsWrong(activeDoc.Extension);
                wwCount = wwItems.Count;
            }
        }
        catch
        {
            // Ignore final GetWhatsWrong read failure if connection was unavailable
        }

        string msg = failedIdx.HasValue
            ? $"Batch stopped/failed at step {failedIdx.Value} ({results[failedIdx.Value].Action}): {results[failedIdx.Value].Message}"
            : $"Batch executed {results.Count}/{req.Actions.Count} step(s) successfully.";
        return new BridgeBatchExecutionResponse(
            status,
            req.Actions.Count,
            results.Count,
            succeeded,
            failedIdx,
            req.StopOnError,
            req.RollbackOnError,
            results,
            wwCount,
            wwItems,
            msg);
    }

    private static double[] BuildTransformArrayFromEulerDeg(
        double rxDeg,
        double ryDeg,
        double rzDeg,
        double xm,
        double ym,
        double zm)
    {
        double rx = rxDeg * Math.PI / 180.0;
        double ry = ryDeg * Math.PI / 180.0;
        double rz = rzDeg * Math.PI / 180.0;
        double cx = Math.Cos(rx), sx = Math.Sin(rx);
        double cy = Math.Cos(ry), sy = Math.Sin(ry);
        double cz = Math.Cos(rz), sz = Math.Sin(rz);

        double r00 = cy * cz;
        double r01 = cz * sx * sy - cx * sz;
        double r02 = cx * cz * sy + sx * sz;
        double r10 = cy * sz;
        double r11 = cx * cz + sx * sy * sz;
        double r12 = cx * sy * sz - cz * sx;
        double r20 = -sy;
        double r21 = cy * sx;
        double r22 = cx * cy;

        return new[]
        {
            r00, r10, r20,
            r01, r11, r21,
            r02, r12, r22,
            xm, ym, zm,
            1.0, 0.0, 0.0, 0.0
        };
    }

    private static (double[]? Matrix16, double[]? PositionMm, double[][]? RotationMatrix) ExtractTransformInfo(IComponent2 comp)
    {
        try
        {
            if (comp.Transform2 is MathTransform xf && xf.ArrayData is double[] arr && arr.Length >= 16)
            {
                var mat16 = new double[16];
                for (int i = 0; i < 16; i++) mat16[i] = Math.Round(arr[i], 9);
                var posMm = new[]
                {
                    Math.Round(arr[9] * 1000.0, 4),
                    Math.Round(arr[10] * 1000.0, 4),
                    Math.Round(arr[11] * 1000.0, 4),
                };
                var rot3x3 = new[]
                {
                    new[] { Math.Round(arr[0], 9), Math.Round(arr[3], 9), Math.Round(arr[6], 9) },
                    new[] { Math.Round(arr[1], 9), Math.Round(arr[4], 9), Math.Round(arr[7], 9) },
                    new[] { Math.Round(arr[2], 9), Math.Round(arr[5], 9), Math.Round(arr[8], 9) },
                };
                return (mat16, posMm, rot3x3);
            }
        }
        catch
        {
            // Ignore unreadable transform
        }
        return (null, null, null);
    }

    private static IComponent2? FindAssemblyComponent(IAssemblyDoc asm, string cname)
    {
        if (asm.GetComponents(false) is Array compArr)
        {
            foreach (object? item in compArr)
            {
                if (item is IComponent2 c && (c.Name2.Equals(cname, StringComparison.OrdinalIgnoreCase)
                    || c.Name2.EndsWith($"/{cname}", StringComparison.OrdinalIgnoreCase)))
                {
                    return c;
                }
            }
        }
        return null;
    }

    private static IDimension? FindDimensionInFeature(IFeature featObj, string dimName)
    {
        IDisplayDimension? disp = featObj.GetFirstDisplayDimension() as IDisplayDimension;
        while (disp is not null)
        {
            if (disp.GetDimension2(0) is IDimension dim)
            {
                if (string.Equals(dim.FullName, dimName, StringComparison.OrdinalIgnoreCase)
                    || string.Equals(dim.Name, dimName, StringComparison.OrdinalIgnoreCase))
                {
                    return dim;
                }
            }
            disp = featObj.GetNextDisplayDimension(disp) as IDisplayDimension;
        }
        return null;
    }

    private static (string MateName, int MateTypeId, int ErrorStatus) AddMateCore(
        IAssemblyDoc asm,
        IModelDoc2 doc,
        Dictionary<string, JsonElement> p,
        bool clearAfter = false)
    {
        string mName = RequireString(p, "mate_type");
        if (!MateTypeIds.TryGetValue(mName, out int mId)) throw new ArgumentException($"Unsupported mate_type '{mName}'.");
        int align = GetInt(p, "alignment", 0);
        bool flip = p.ContainsKey("reverse") ? GetBool(p, "reverse", false) : GetBool(p, "flip", false);
        double distM = GetDouble(p, "distance_mm", 0) * MmToM;
        double minM = GetDouble(p, "min_mm", 0) * MmToM;
        double maxM = GetDouble(p, "max_mm", 0) * MmToM;
        double gA = p.ContainsKey("ratio_num") ? GetDouble(p, "ratio_num", 1.0) : GetDouble(p, "gear_ratio_a", 1.0);
        double gB = p.ContainsKey("ratio_den") ? GetDouble(p, "ratio_den", 1.0) : GetDouble(p, "gear_ratio_b", 1.0);
        double angRad = GetDouble(p, "angle_deg", 0) * Math.PI / 180.0;
        double minAng = GetDouble(p, "min_angle_deg", 0) * Math.PI / 180.0;
        double maxAng = GetDouble(p, "max_angle_deg", 0) * Math.PI / 180.0;

        IMate2? mate = asm.AddMate5(mId, align, flip, distM, minM, maxM, gA, gB, angRad, minAng, maxAng, false, false, 0, out int err);
        if (clearAfter) doc.ClearSelection2(true);
        doc.ForceRebuild3(false);
        if (mate is null || err != (int)swAddMateError_e.swAddMateError_NoError)
        {
            throw new InvalidOperationException($"AddMate5 ({mName}) failed (mate={(mate is null ? "null" : "ok")}, error_status={err}).");
        }
        return (mName, mId, err);
    }

    private static string SelectNamedEntityForMate(
        IAssemblyDoc asm,
        IModelDoc2 asmDoc,
        IModelDocExtension ext,
        string? compName,
        string entityName,
        string entityType,
        bool append)
    {
        string asmTitle = Path.GetFileNameWithoutExtension(asmDoc.GetTitle());
        // Support "Right Plane@MicBody-1" shorthand when compName is omitted
        if (string.IsNullOrWhiteSpace(compName) && entityName.Contains('@'))
        {
            var parts = entityName.Split('@', StringSplitOptions.RemoveEmptyEntries);
            if (parts.Length >= 2)
            {
                entityName = parts[0].Trim();
                compName = parts[1].Trim();
                if (parts.Length >= 3) asmTitle = parts[2].Trim();
            }
        }
        if (string.IsNullOrWhiteSpace(compName))
            throw new ArgumentException($"Component name is required for entity '{entityName}'.");

        string fullId = $"{entityName}@{compName}@{asmTitle}";
        string shortId = $"{entityName}@{compName}";
        if (ext.SelectByID2(fullId, entityType, 0, 0, 0, append, 1, null, 0)
            || ext.SelectByID2(shortId, entityType, 0, 0, 0, append, 1, null, 0))
        {
            return fullId;
        }

        // Fallback via IPartDoc.GetEntityByName + IComponent2.GetCorrespondingEntity -> IEntity.Select4(Mark=1)
        if (asm.GetComponents(false) is Array compArr)
        {
            IComponent2? targetComp = null;
            foreach (object? item in compArr)
            {
                if (item is IComponent2 c && (c.Name2.Equals(compName, StringComparison.OrdinalIgnoreCase)
                    || c.Name2.EndsWith($"/{compName}", StringComparison.OrdinalIgnoreCase)))
                {
                    targetComp = c;
                    break;
                }
            }
            if (targetComp is not null && targetComp.GetModelDoc2() is IPartDoc part)
            {
                int swType = entityType switch
                {
                    "EDGE" => (int)swSelectType_e.swSelEDGES,
                    "VERTEX" => (int)swSelectType_e.swSelVERTICES,
                    _ => (int)swSelectType_e.swSelFACES,
                };
                object? localEnt = part.GetEntityByName(entityName, swType);
                if (localEnt is not null)
                {
                    object? corrEnt = targetComp.GetCorrespondingEntity(localEnt) ?? localEnt;
                    if (corrEnt is IEntity ent)
                    {
                        var selMgr = (ISelectionMgr)asmDoc.SelectionManager;
                        SelectData selData = selMgr.CreateSelectData();
                        selData.Mark = 1;
                        if (ent.Select4(append, selData))
                            return $"{entityName}@{targetComp.Name2}";
                    }
                }
            }
        }

        throw new InvalidOperationException($"Named entity '{entityName}' ({entityType}) on component '{compName}' could not be selected.");
    }

    private static void SelectByRayParam(IModelDocExtension ext, JsonElement rayObj, int defaultTypeWanted, bool append, int mark)
    {
        var o = rayObj.GetProperty("origin_mm");
        var d = rayObj.GetProperty("dir");
        double radM = rayObj.TryGetProperty("ray_radius_mm", out var rr) && rr.ValueKind == JsonValueKind.Number
            ? rr.GetDouble() * MmToM
            : 2.5 * MmToM;
        int tw = rayObj.TryGetProperty("type_wanted", out var twEl) && twEl.ValueKind == JsonValueKind.Number
            ? twEl.GetInt32()
            : defaultTypeWanted;
        if (!ext.SelectByRay(
            o[0].GetDouble() * MmToM, o[1].GetDouble() * MmToM, o[2].GetDouble() * MmToM,
            d[0].GetDouble(), d[1].GetDouble(), d[2].GetDouble(),
            radM, tw, append, mark, 0))
        {
            throw new InvalidOperationException($"SelectByRay missed target at ({o[0].GetDouble()}, {o[1].GetDouble()}, {o[2].GetDouble()}) mm.");
        }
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
