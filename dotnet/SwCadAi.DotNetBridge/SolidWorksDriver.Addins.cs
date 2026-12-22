using System.Diagnostics;
using System.Runtime.InteropServices;
using System.Text.Json;
using Microsoft.Win32;
using SolidWorks.Interop.cosworks;
using SolidWorks.Interop.dsgnchk;
using SolidWorks.Interop.sldcostingapi;
using SolidWorks.Interop.sldworks;
using SolidWorks.Interop.sustainability;
using SolidWorks.Interop.sw3dprinter;
using SolidWorks.Interop.swcommands;
using SolidWorks.Interop.swconst;
using SolidWorks.Interop.swdimxpert;
using SolidWorks.Interop.swmotionstudy;
using SolidWorks.Interop.SWRoutingLib;

namespace SwCadAi.DotNetBridge;

public sealed partial class SolidWorksDriver
{
    private static readonly string[] AddinsActionNames =
    {
        // Add-in management
        "addin_list",
        "addin_load",
        "addin_unload",
        "addin_probe_licenses",

        // Simulation / FEA (cosworks)
        "sim_list_studies",
        "sim_create_static_study",
        "sim_set_material",
        "sim_add_fixture",
        "sim_add_force",
        "sim_create_mesh",
        "sim_run_study",
        "sim_get_results_summary",
        "sim_export_results",

        // Motion Study (swmotionstudy)
        "motion_list_studies",
        "motion_create_study",
        "motion_add_rotary_motor",
        "motion_add_linear_motor",
        "motion_add_contact",
        "motion_calculate",
        "motion_get_results",
        "motion_export_avi",

        // DimXpert / GD&T (swdimxpert)
        "dimxpert_list_features",
        "dimxpert_list_annotations",
        "dimxpert_auto_dimension_status",

        // 3D Printing (sw3dprinter)
        "sw3dp_get_capabilities",
        "sw3dp_export_3mf_stl",

        // Routing (SWRoutingLib)
        "routing_probe",
        "routing_list_segments",
        "routing_run_command",

        // Costing, Design Checker, Sustainability
        "costing_probe",
        "dsgnchk_probe",
        "sustainability_probe",

        // Toolbox / COTS hook
        "toolbox_probe",
        "cots_insert_step",
    };

    private static readonly HashSet<string> AddinsActionSet =
        new(AddinsActionNames, StringComparer.Ordinal);

    private sealed record DiscoveredAddin(
        string Clsid,
        string Title,
        string Description,
        string? DllPath,
        bool DllExists,
        int? StartupFlagHklm,
        int? StartupFlagHkcu,
        string RegistrySource);

    public static IReadOnlyList<string> GetAddinsActionNames() => AddinsActionNames;

    internal Dictionary<string, object?>? TryDispatchAddinsAction(
        ISldWorks swApp,
        IModelDoc2 doc,
        string action,
        Dictionary<string, JsonElement> p)
    {
        if (!AddinsActionSet.Contains(action))
            return null;

        try
        {
            return action switch
            {
                // Add-in management
                "addin_list" => HandleAddinList(swApp),
                "addin_load" => HandleAddinLoad(swApp, p),
                "addin_unload" => HandleAddinUnload(swApp, p),
                "addin_probe_licenses" => HandleAddinProbeLicenses(swApp, doc),

                // Simulation / FEA
                "sim_list_studies" => HandleSimListStudies(swApp),
                "sim_create_static_study" => HandleSimCreateStaticStudy(swApp, p),
                "sim_set_material" => HandleSimSetMaterial(swApp, p),
                "sim_add_fixture" => HandleSimAddFixture(swApp, doc, p),
                "sim_add_force" => HandleSimAddForce(swApp, doc, p),
                "sim_create_mesh" => HandleSimCreateMesh(swApp, p),
                "sim_run_study" => HandleSimRunStudy(swApp, p),
                "sim_get_results_summary" => HandleSimGetResultsSummary(swApp, p),
                "sim_export_results" => HandleSimExportResults(swApp, p),

                // Motion Study
                "motion_list_studies" => HandleMotionListStudies(doc),
                "motion_create_study" => HandleMotionCreateStudy(doc, p),
                "motion_add_rotary_motor" => HandleMotionAddMotor(doc, p, isRotary: true),
                "motion_add_linear_motor" => HandleMotionAddMotor(doc, p, isRotary: false),
                "motion_add_contact" => HandleMotionAddContact(doc, p),
                "motion_calculate" => HandleMotionCalculate(doc, p),
                "motion_get_results" => HandleMotionGetResults(doc, p),
                "motion_export_avi" => HandleMotionExportAvi(doc, p),

                // DimXpert / GD&T
                "dimxpert_list_features" => HandleDimXpertListFeatures(doc, p),
                "dimxpert_list_annotations" => HandleDimXpertListAnnotations(doc, p),
                "dimxpert_auto_dimension_status" => HandleDimXpertAutoDimensionStatus(doc, p),

                // 3D Printing
                "sw3dp_get_capabilities" => HandleSw3dpGetCapabilities(swApp, doc),
                "sw3dp_export_3mf_stl" => HandleSw3dpExport3mfStl(doc, p),

                // Routing
                "routing_probe" => HandleRoutingProbe(swApp, doc),
                "routing_list_segments" => HandleRoutingListSegments(swApp, doc),
                "routing_run_command" => HandleRoutingRunCommand(swApp, doc, p),

                // Costing, Design Checker, Sustainability
                "costing_probe" => HandleCostingProbe(swApp, doc, p),
                "dsgnchk_probe" => HandleDsgnChkProbe(swApp, p),
                "sustainability_probe" => HandleSustainabilityProbe(swApp, doc, p),

                // Toolbox / COTS
                "toolbox_probe" => HandleToolboxProbe(swApp, doc),
                "cots_insert_step" => HandleCotsInsertStep(swApp, doc, p),

                _ => null,
            };
        }
        catch (COMException cex)
        {
            return new()
            {
                ["status"] = "error",
                ["action"] = action,
                ["hresult"] = $"0x{cex.HResult:X8}",
                ["message"] = $"COM error during '{action}': {cex.Message} (HRESULT 0x{cex.HResult:X8}).",
            };
        }
        catch (ArgumentException aex)
        {
            return new()
            {
                ["status"] = "blocked",
                ["action"] = action,
                ["message"] = aex.Message,
            };
        }
        catch (Exception ex)
        {
            return new()
            {
                ["status"] = "error",
                ["action"] = action,
                ["message"] = $"Unexpected error during '{action}': {ex.Message}",
            };
        }
    }

    // =========================================================================
    // Add-in Management & Registry Discovery
    // =========================================================================

    private static List<DiscoveredAddin> DiscoverRegisteredAddins()
    {
        var results = new Dictionary<string, DiscoveredAddin>(StringComparer.OrdinalIgnoreCase);

        static void ReadStartupFlags(RegistryKey root, string subPath, Dictionary<string, int> map)
        {
            try
            {
                using var key = root.OpenSubKey(subPath);
                if (key is null) return;
                foreach (string clsid in key.GetSubKeyNames())
                {
                    using var sub = key.OpenSubKey(clsid);
                    object? val = sub?.GetValue(null);
                    if (val is int iv)
                        map[clsid] = iv;
                    else if (val is string sv && int.TryParse(sv, out int parsed))
                        map[clsid] = parsed;
                }
            }
            catch
            {
                // Ignore inaccessible registry hives
            }
        }

        var startupHklm = new Dictionary<string, int>(StringComparer.OrdinalIgnoreCase);
        var startupHkcu = new Dictionary<string, int>(StringComparer.OrdinalIgnoreCase);
        ReadStartupFlags(Registry.LocalMachine, @"SOFTWARE\SolidWorks\AddInsStartup", startupHklm);
        ReadStartupFlags(Registry.CurrentUser, @"SOFTWARE\SolidWorks\AddInsStartup", startupHkcu);

        void ScanRoot(RegistryKey root, string subPath, string sourceLabel)
        {
            try
            {
                using var key = root.OpenSubKey(subPath);
                if (key is null) return;
                foreach (string clsid in key.GetSubKeyNames())
                {
                    if (results.ContainsKey(clsid)) continue;
                    using var sub = key.OpenSubKey(clsid);
                    if (sub is null) continue;
                    string title = (sub.GetValue("Title") as string ?? "").Trim();
                    string desc = (sub.GetValue("Description") as string ?? "").Trim();
                    string? dllPath = ResolveInprocServerPath(clsid);
                    bool dllExists = !string.IsNullOrWhiteSpace(dllPath) && File.Exists(dllPath);
                    results[clsid] = new DiscoveredAddin(
                        clsid,
                        title,
                        desc,
                        dllPath,
                        dllExists,
                        startupHklm.TryGetValue(clsid, out int fh) ? fh : null,
                        startupHkcu.TryGetValue(clsid, out int fu) ? fu : null,
                        sourceLabel);
                }
            }
            catch
            {
                // Ignore inaccessible registry hives
            }
        }

        ScanRoot(Registry.LocalMachine, @"SOFTWARE\SolidWorks\Addins", @"HKLM\SOFTWARE\SolidWorks\Addins");
        ScanRoot(Registry.CurrentUser, @"SOFTWARE\SolidWorks\Addins", @"HKCU\SOFTWARE\SolidWorks\Addins");

        // Also scan version-specific subkeys if present (e.g., SOLIDWORKS 2024/2025/2026)
        try
        {
            using var swRoot = Registry.LocalMachine.OpenSubKey(@"SOFTWARE\SolidWorks");
            if (swRoot is not null)
            {
                foreach (string name in swRoot.GetSubKeyNames().OrderByDescending(n => n, StringComparer.OrdinalIgnoreCase))
                {
                    if (!name.StartsWith("SOLIDWORKS", StringComparison.OrdinalIgnoreCase)) continue;
                    ScanRoot(Registry.LocalMachine, $@"SOFTWARE\SolidWorks\{name}\Addins", $@"HKLM\SOFTWARE\SolidWorks\{name}\Addins");
                }
            }
        }
        catch
        {
            // Ignore registry enumeration failures
        }

        return results.Values
            .OrderBy(a => a.Title, StringComparer.OrdinalIgnoreCase)
            .ThenBy(a => a.Clsid, StringComparer.OrdinalIgnoreCase)
            .ToList();
    }

    private static string? ResolveInprocServerPath(string clsid)
    {
        try
        {
            using var key = Registry.ClassesRoot.OpenSubKey($@"CLSID\{clsid}\InprocServer32");
            string? raw = key?.GetValue(null) as string;
            if (string.IsNullOrWhiteSpace(raw)) return null;
            string cleaned = raw.Trim().Trim('"');
            return string.IsNullOrWhiteSpace(cleaned) ? null : cleaned;
        }
        catch
        {
            return null;
        }
    }

    private static object? TryGetAddinObjectSafe(ISldWorks swApp, string clsidOrProgId, out string? error)
    {
        error = null;
        try
        {
            return swApp.GetAddInObject(clsidOrProgId);
        }
        catch (COMException cex)
        {
            error = $"GetAddInObject('{clsidOrProgId}') failed: {cex.Message} (0x{cex.HResult:X8})";
            return null;
        }
        catch (Exception ex)
        {
            error = $"GetAddInObject('{clsidOrProgId}') failed: {ex.Message}";
            return null;
        }
    }

    private static (object? Obj, string? MatchedId, string? Reason) ResolveAddinObject(
        ISldWorks swApp,
        string[] progIdOrClsids,
        string[] titleKeywords)
    {
        var errors = new List<string>();
        foreach (string id in progIdOrClsids)
        {
            if (string.IsNullOrWhiteSpace(id)) continue;
            object? obj = TryGetAddinObjectSafe(swApp, id, out string? err);
            if (obj is not null)
                return (obj, id, null);
            if (err is not null)
                errors.Add(err);
        }

        var addins = DiscoverRegisteredAddins();
        foreach (var a in addins)
        {
            string hay = $"{a.Title} {a.Description}".ToLowerInvariant();
            if (!titleKeywords.Any(k => hay.Contains(k.ToLowerInvariant(), StringComparison.Ordinal)))
                continue;
            object? obj = TryGetAddinObjectSafe(swApp, a.Clsid, out string? err);
            if (obj is not null)
                return (obj, a.Clsid, null);
            if (err is not null)
                errors.Add(err);
        }

        string reason = errors.Count > 0
            ? string.Join(" | ", errors.Distinct())
            : $"Add-in matching [{string.Join(", ", titleKeywords)}] is not loaded or not registered.";
        return (null, null, reason);
    }

    private static Dictionary<string, object?> HandleAddinList(ISldWorks swApp)
    {
        var discovered = DiscoverRegisteredAddins();
        var items = new List<Dictionary<string, object?>>();
        int loadedCount = 0;

        foreach (var a in discovered)
        {
            object? obj = TryGetAddinObjectSafe(swApp, a.Clsid, out string? probeErr);
            bool loaded = obj is not null;
            if (loaded) loadedCount++;
            items.Add(new()
            {
                ["clsid"] = a.Clsid,
                ["title"] = a.Title,
                ["description"] = a.Description,
                ["dll_path"] = a.DllPath,
                ["dll_exists"] = a.DllExists,
                ["loaded"] = loaded,
                ["startup_hklm"] = a.StartupFlagHklm,
                ["startup_hkcu"] = a.StartupFlagHkcu,
                ["registry_source"] = a.RegistrySource,
                ["probe_error"] = probeErr,
            });
        }

        return new()
        {
            ["status"] = "ok",
            ["count"] = items.Count,
            ["loaded_count"] = loadedCount,
            ["addins"] = items,
            ["message"] = $"Enumerated {items.Count} registered SolidWorks add-in(s) ({loadedCount} currently loaded).",
        };
    }

    private static (string? Path, DiscoveredAddin? Entry, string? Error) ResolveAddinDllPath(Dictionary<string, JsonElement> p)
    {
        string? explicitPath = GetString(p, "addin_path") ?? GetString(p, "dll_path") ?? GetString(p, "file_path");
        if (!string.IsNullOrWhiteSpace(explicitPath))
        {
            string full = Path.GetFullPath(explicitPath);
            if (!File.Exists(full))
                return (null, null, $"Add-in DLL not found at '{full}'.");
            return (full, null, null);
        }

        string? clsid = GetString(p, "clsid");
        string? name = GetString(p, "name") ?? GetString(p, "title");
        if (string.IsNullOrWhiteSpace(clsid) && string.IsNullOrWhiteSpace(name))
            return (null, null, "Provide one of 'addin_path', 'clsid', or 'name'.");

        var addins = DiscoverRegisteredAddins();
        DiscoveredAddin? match = null;
        if (!string.IsNullOrWhiteSpace(clsid))
        {
            string norm = clsid.Trim();
            match = addins.FirstOrDefault(a => string.Equals(a.Clsid, norm, StringComparison.OrdinalIgnoreCase));
            if (match is null)
            {
                string? fallbackDll = ResolveInprocServerPath(norm);
                if (!string.IsNullOrWhiteSpace(fallbackDll) && File.Exists(fallbackDll))
                    return (fallbackDll, null, null);
                return (null, null, $"Add-in CLSID '{norm}' not found in SolidWorks registry or InprocServer32.");
            }
        }
        else if (!string.IsNullOrWhiteSpace(name))
        {
            string q = name.Trim().ToLowerInvariant();
            match = addins.FirstOrDefault(a =>
                string.Equals(a.Title, name.Trim(), StringComparison.OrdinalIgnoreCase))
                ?? addins.FirstOrDefault(a =>
                    a.Title.ToLowerInvariant().Contains(q, StringComparison.Ordinal) ||
                    a.Description.ToLowerInvariant().Contains(q, StringComparison.Ordinal));
            if (match is null)
                return (null, null, $"No registered SolidWorks add-in matches '{name}'.");
        }

        if (string.IsNullOrWhiteSpace(match?.DllPath))
            return (null, match, $"Add-in '{match?.Title}' ({match?.Clsid}) has no InprocServer32 DLL path registered.");
        if (!File.Exists(match.DllPath))
            return (null, match, $"Add-in DLL '{match.DllPath}' for '{match.Title}' does not exist on disk.");

        return (match.DllPath, match, null);
    }

    private static Dictionary<string, object?> HandleAddinLoad(ISldWorks swApp, Dictionary<string, JsonElement> p)
    {
        var (dllPath, entry, err) = ResolveAddinDllPath(p);
        if (dllPath is null)
        {
            return new()
            {
                ["status"] = "unavailable",
                ["loaded"] = false,
                ["message"] = err ?? "Could not resolve add-in DLL path.",
            };
        }

        int code = swApp.LoadAddIn(dllPath);
        string codeName = Enum.IsDefined(typeof(swLoadAddinError_e), code)
            ? ((swLoadAddinError_e)code).ToString()
            : $"swLoadAddinError({code})";

        bool ok = code is (int)swLoadAddinError_e.swSuccess or (int)swLoadAddinError_e.swAddinAlreadyLoaded;
        string status = ok
            ? "ok"
            : code is (int)swLoadAddinError_e.swLicenseError
                or (int)swLoadAddinError_e.swAddinsDisabled
                or (int)swLoadAddinError_e.swFileNotFound
                or (int)swLoadAddinError_e.swRegistrationError
                ? "unavailable"
                : "blocked";

        return new()
        {
            ["status"] = status,
            ["loaded"] = ok,
            ["already_loaded"] = code == (int)swLoadAddinError_e.swAddinAlreadyLoaded,
            ["dll_path"] = dllPath,
            ["clsid"] = entry?.Clsid,
            ["title"] = entry?.Title,
            ["error_code"] = code,
            ["error_name"] = codeName,
            ["message"] = ok
                ? $"LoadAddIn('{dllPath}') succeeded ({codeName})."
                : $"LoadAddIn('{dllPath}') failed with {codeName} ({code}).",
        };
    }

    private static Dictionary<string, object?> HandleAddinUnload(ISldWorks swApp, Dictionary<string, JsonElement> p)
    {
        var (dllPath, entry, err) = ResolveAddinDllPath(p);
        if (dllPath is null)
        {
            return new()
            {
                ["status"] = "unavailable",
                ["unloaded"] = false,
                ["message"] = err ?? "Could not resolve add-in DLL path.",
            };
        }

        int code = swApp.UnloadAddIn(dllPath);
        string codeName = Enum.IsDefined(typeof(swLoadAddinError_e), code)
            ? ((swLoadAddinError_e)code).ToString()
            : $"swUnloadAddinError({code})";

        bool ok = code == (int)swLoadAddinError_e.swSuccess;
        string status = ok
            ? "ok"
            : code == (int)swLoadAddinError_e.swAddinNotLoaded
                ? "ok"
                : "blocked";

        return new()
        {
            ["status"] = status,
            ["unloaded"] = code == (int)swLoadAddinError_e.swSuccess,
            ["was_not_loaded"] = code == (int)swLoadAddinError_e.swAddinNotLoaded,
            ["dll_path"] = dllPath,
            ["clsid"] = entry?.Clsid,
            ["title"] = entry?.Title,
            ["error_code"] = code,
            ["error_name"] = codeName,
            ["message"] = ok
                ? $"UnloadAddIn('{dllPath}') succeeded ({codeName})."
                : $"UnloadAddIn('{dllPath}') returned {codeName} ({code}).",
        };
    }

    private static Dictionary<string, object?> HandleAddinProbeLicenses(ISldWorks swApp, IModelDoc2 doc)
    {
        var addins = DiscoverRegisteredAddins();

        Dictionary<string, object?> ProbeEntry(bool available, string reason, object? extra = null)
        {
            var d = new Dictionary<string, object?>
            {
                ["available"] = available,
                ["status"] = available ? "available" : "unavailable",
                ["reason"] = reason,
            };
            if (extra is not null)
                d["details"] = extra;
            return d;
        }

        var probes = new Dictionary<string, object?>();

        // Simulation
        var (cw, simReason, simVer) = TryGetCosmosWorks(swApp);
        probes["simulation"] = ProbeEntry(
            cw is not null,
            cw is not null ? $"COSMOSWorks loaded (version {simVer})." : simReason!,
            simVer is not null ? new { version = simVer } : null);

        // Motion Study
        IMotionStudyManager? motionMgr = null;
        string motionReason = "";
        try
        {
            motionMgr = doc.Extension.GetMotionStudyManager() as IMotionStudyManager;
            motionReason = motionMgr is not null
                ? $"MotionStudyManager available ({motionMgr.GetMotionStudyCount()} studies)."
                : "GetMotionStudyManager() returned null on active document.";
        }
        catch (Exception ex) { motionReason = ex.Message; }
        probes["motion_study"] = ProbeEntry(motionMgr is not null, motionReason);

        // DimXpert
        IDimXpertManager? dxMgr = null;
        string dxReason = "";
        try
        {
            string cfg = doc.ConfigurationManager?.ActiveConfiguration?.Name ?? "";
            dxMgr = doc.Extension.DimXpertManager[cfg, false];
            dxReason = dxMgr is not null
                ? $"DimXpertManager accessible for config '{cfg}'."
                : $"DimXpertManager returned null for config '{cfg}' (no schema created yet).";
        }
        catch (Exception ex) { dxReason = ex.Message; }
        probes["dimxpert"] = ProbeEntry(dxMgr is not null, dxReason);

        // 3D Printing
        var print3d = ProbePrint3DObject(swApp, doc);
        probes["sw3dprinter"] = ProbeEntry(
            print3d.Available,
            print3d.Reason,
            new { save_as_3mf_stl_supported = true });

        // Routing
        var routing = ProbeRoutingInternal(swApp, doc);
        probes["routing"] = ProbeEntry(routing.Available, routing.Reason);

        // Costing
        ICostManager? costMgr = null;
        string costReason = "";
        try
        {
            costMgr = doc.Extension.GetCostingManager() as ICostManager;
            costReason = costMgr is not null
                ? "CostManager COM object acquired."
                : "GetCostingManager() returned null (Costing add-in not loaded, unlicensed, or unsupported document type).";
        }
        catch (Exception ex) { costReason = ex.Message; }
        probes["costing"] = ProbeEntry(costMgr is not null, costReason);

        // Design Checker
        var (dcObj, dcId, dcErr) = ResolveAddinObject(
            swApp,
            new[] { "SldWorks.DesignCheck" },
            new[] { "design checker", "designcheck" });
        bool dcAvail = dcObj is ISWDesignCheck;
        probes["design_checker"] = ProbeEntry(
            dcAvail,
            dcAvail
                ? $"ISWDesignCheck active via '{dcId}'."
                : dcObj is not null
                    ? $"Add-in '{dcId}' returned {dcObj.GetType().Name}, not ISWDesignCheck."
                    : dcErr ?? "Design Checker add-in not loaded or unlicensed.");

        // Sustainability
        ISustainabilityApp? sust = null;
        string sustReason = "";
        try
        {
            sust = doc.Extension.GetSustainability() as ISustainabilityApp;
            sustReason = sust is not null
                ? "ISustainabilityApp COM object acquired."
                : "GetSustainability() returned null (Sustainability add-in not loaded or unlicensed).";
        }
        catch (Exception ex) { sustReason = ex.Message; }
        probes["sustainability"] = ProbeEntry(sust is not null, sustReason);

        // Toolbox
        var tb = ProbeToolboxInternal(swApp, doc);
        probes["toolbox"] = ProbeEntry(tb.Available, tb.Reason);

        int availCount = probes.Values.OfType<Dictionary<string, object?>>()
            .Count(v => v.TryGetValue("available", out object? a) && a is true);

        return new()
        {
            ["status"] = "ok",
            ["registered_addin_count"] = addins.Count,
            ["available_count"] = availCount,
            ["total_probed"] = probes.Count,
            ["probes"] = probes,
            ["message"] = $"Probed {probes.Count} SolidWorks add-in domains: {availCount} live/available, {probes.Count - availCount} unavailable.",
        };
    }

    // =========================================================================
    // Simulation / FEA (SolidWorks.Interop.cosworks)
    // =========================================================================

    private static (ICosmosWorks? CosmosWorks, string? ErrorReason, string? Version) TryGetCosmosWorks(ISldWorks swApp)
    {
        var (obj, matchedId, resolveErr) = ResolveAddinObject(
            swApp,
            new[] { "SldWorks.Simulation" },
            new[] { "simulation", "cosmosworks" });

        if (obj is null)
        {
            return (null,
                $"SolidWorks Simulation add-in is not loaded or not licensed ({resolveErr}). Load it with 'addin_load' or enable the Simulation license in SolidWorks.",
                null);
        }

        try
        {
            ICosmosWorks? cw = null;
            if (obj is ICwAddincallback callback)
                cw = callback.CosmosWorks;
            else if (obj is ICosmosWorks direct)
                cw = direct;

            if (cw is null)
            {
                return (null,
                    $"Simulation add-in object ('{matchedId}', type {obj.GetType().Name}) did not expose a valid ICosmosWorks instance (likely unlicensed or still initializing).",
                    null);
            }

            string? ver = null;
            try { ver = cw.VersionNumber; } catch { /* optional */ }
            return (cw, null, ver);
        }
        catch (COMException cex)
        {
            return (null,
                $"Failed to acquire ICosmosWorks from '{matchedId}': {cex.Message} (HRESULT 0x{cex.HResult:X8}).",
                null);
        }
        catch (Exception ex)
        {
            return (null,
                $"Failed to cast Simulation add-in '{matchedId}' to ICosmosWorks: {ex.Message}",
                null);
        }
    }

    private static (ICWModelDoc? CwDoc, ICWStudyManager? StudyMgr, Dictionary<string, object?>? FailResponse)
        RequireSimulationManager(ISldWorks swApp)
    {
        var (cw, err, _) = TryGetCosmosWorks(swApp);
        if (cw is null)
        {
            return (null, null, new()
            {
                ["status"] = "unavailable",
                ["available"] = false,
                ["message"] = err ?? "SolidWorks Simulation is unavailable.",
            });
        }

        ICWModelDoc? cwDoc = cw.ActiveDoc;
        if (cwDoc is null)
        {
            return (null, null, new()
            {
                ["status"] = "blocked",
                ["message"] = "CosmosWorks ActiveDoc is null. Ensure a Part or Assembly document is active.",
            });
        }

        ICWStudyManager? mgr = cwDoc.StudyManager;
        if (mgr is null)
        {
            return (null, null, new()
            {
                ["status"] = "unavailable",
                ["message"] = "CosmosWorks StudyManager is null (Simulation license may be unavailable).",
            });
        }

        return (cwDoc, mgr, null);
    }

    private static (ICWStudy? Study, int StudyIndex, Dictionary<string, object?>? FailResponse)
        ResolveSimulationStudy(ICWStudyManager mgr, Dictionary<string, JsonElement> p)
    {
        int count = mgr.StudyCount;
        if (count <= 0)
        {
            return (null, -1, new()
            {
                ["status"] = "blocked",
                ["message"] = "No Simulation studies exist on the active document. Create one with 'sim_create_static_study'.",
            });
        }

        string? studyName = GetString(p, "study_name");
        if (!string.IsNullOrWhiteSpace(studyName))
        {
            for (int i = 0; i < count; i++)
            {
                ICWStudy? s = mgr.GetStudy(i);
                if (s is not null && string.Equals(s.Name, studyName, StringComparison.OrdinalIgnoreCase))
                {
                    mgr.ActiveStudy = i;
                    return (s, i, null);
                }
            }
            return (null, -1, new()
            {
                ["status"] = "blocked",
                ["message"] = $"Simulation study '{studyName}' not found (total studies={count}).",
            });
        }

        if (p.TryGetValue("study_index", out var idxEl) && idxEl.ValueKind == JsonValueKind.Number)
        {
            int idx = idxEl.GetInt32();
            if (idx < 0 || idx >= count)
                return (null, -1, new() { ["status"] = "blocked", ["message"] = $"study_index {idx} out of range [0..{count - 1}]." });
            mgr.ActiveStudy = idx;
            return (mgr.GetStudy(idx), idx, null);
        }

        int activeIdx = mgr.ActiveStudy;
        if (activeIdx < 0 || activeIdx >= count) activeIdx = 0;
        return (mgr.GetStudy(activeIdx), activeIdx, null);
    }

    private static Dictionary<string, object?> HandleSimListStudies(ISldWorks swApp)
    {
        var (_, mgr, fail) = RequireSimulationManager(swApp);
        if (fail is not null) return fail;

        int count = mgr!.StudyCount;
        int active = mgr.ActiveStudy;
        var studies = new List<Dictionary<string, object?>>();

        for (int i = 0; i < count; i++)
        {
            ICWStudy? s = mgr.GetStudy(i);
            if (s is null) continue;
            int analysisType = s.AnalysisType;
            int meshType = s.MeshType;
            string cfg = "";
            int lbcCount = 0;
            int meshState = -1;
            int elemCount = 0;
            int nodeCount = 0;
            try { cfg = s.ConfigurationName; } catch { }
            try { lbcCount = s.LoadsAndRestraintsManager?.Count ?? 0; } catch { }
            try
            {
                var mesh = s.Mesh;
                if (mesh is not null)
                {
                    meshState = mesh.MeshState;
                    elemCount = mesh.ElementCount;
                    nodeCount = mesh.NodeCount;
                }
            }
            catch { }

            studies.Add(new()
            {
                ["index"] = i,
                ["name"] = s.Name,
                ["is_active"] = i == active,
                ["configuration"] = cfg,
                ["analysis_type"] = analysisType,
                ["analysis_type_name"] = Enum.IsDefined(typeof(swsAnalysisStudyType_e), analysisType)
                    ? ((swsAnalysisStudyType_e)analysisType).ToString()
                    : analysisType.ToString(),
                ["mesh_type"] = meshType,
                ["mesh_type_name"] = Enum.IsDefined(typeof(swsMeshType_e), meshType)
                    ? ((swsMeshType_e)meshType).ToString()
                    : meshType.ToString(),
                ["loads_and_restraints_count"] = lbcCount,
                ["mesh_state"] = meshState,
                ["mesh_state_name"] = Enum.IsDefined(typeof(swsMeshState_e), meshState)
                    ? ((swsMeshState_e)meshState).ToString()
                    : meshState.ToString(),
                ["element_count"] = elemCount,
                ["node_count"] = nodeCount,
            });
        }

        return new()
        {
            ["status"] = "ok",
            ["study_count"] = studies.Count,
            ["active_study_index"] = active,
            ["studies"] = studies,
            ["message"] = $"Found {studies.Count} Simulation study/studies.",
        };
    }

    private static Dictionary<string, object?> HandleSimCreateStaticStudy(ISldWorks swApp, Dictionary<string, JsonElement> p)
    {
        var (_, mgr, fail) = RequireSimulationManager(swApp);
        if (fail is not null) return fail;

        string name = GetString(p, "study_name") ?? GetString(p, "name") ?? $"Static_{mgr!.StudyCount + 1}";
        int meshType = GetString(p, "mesh_type")?.ToLowerInvariant() switch
        {
            "midsurface" or "shell_mid" => (int)swsMeshType_e.swsMeshTypeMidSurface,
            "surfaces" or "shell" => (int)swsMeshType_e.swsMeshTypeSurfaces,
            "mixed" => (int)swsMeshType_e.swsMeshTypeMixed,
            "beam" => (int)swsMeshType_e.swsMeshTypeBeam,
            _ => (int)swsMeshType_e.swsMeshTypeSolid,
        };

        ICWStudy? study = mgr!.CreateNewStudy(name, (int)swsAnalysisStudyType_e.swsAnalysisStudyTypeStatic, meshType, out int err);
        string errName = Enum.IsDefined(typeof(swsStudyError_e), err)
            ? ((swsStudyError_e)err).ToString()
            : $"swsStudyError({err})";

        if (study is null || err != (int)swsStudyError_e.swsNewStudyErrorSuccessful)
        {
            return new()
            {
                ["status"] = "blocked",
                ["study_name"] = name,
                ["error_code"] = err,
                ["error_name"] = errName,
                ["message"] = $"CreateNewStudy('{name}') failed: {errName} ({err}).",
            };
        }

        return new()
        {
            ["status"] = "ok",
            ["study_name"] = study.Name,
            ["study_index"] = mgr.ActiveStudy,
            ["analysis_type"] = "swsAnalysisStudyTypeStatic",
            ["mesh_type"] = ((swsMeshType_e)meshType).ToString(),
            ["message"] = $"Created static Simulation study '{study.Name}'.",
        };
    }

    private static string? ResolveDefaultMaterialDatabasePath(ISldWorks swApp)
    {
        try
        {
            string rawDirs = swApp.GetUserPreferenceStringValue((int)swUserPreferenceStringValue_e.swFileLocationsMaterialDatabases) ?? "";
            foreach (string dir in rawDirs.Split(';', StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries))
            {
                if (!Directory.Exists(dir)) continue;
                string preferred = Path.Combine(dir, "solidworks materials.sldmat");
                if (File.Exists(preferred)) return preferred;
                string? any = Directory.GetFiles(dir, "*.sldmat").FirstOrDefault();
                if (any is not null) return any;
            }
        }
        catch { }
        return null;
    }

    private static Dictionary<string, object?> HandleSimSetMaterial(ISldWorks swApp, Dictionary<string, JsonElement> p)
    {
        var (_, mgr, fail) = RequireSimulationManager(swApp);
        if (fail is not null) return fail;
        var (study, _, sFail) = ResolveSimulationStudy(mgr!, p);
        if (sFail is not null) return sFail;

        string materialName = RequireString(p, "material_name");
        string? libPath = GetString(p, "library_path") ?? ResolveDefaultMaterialDatabasePath(swApp);
        if (string.IsNullOrWhiteSpace(libPath) || !File.Exists(libPath))
        {
            return new()
            {
                ["status"] = "blocked",
                ["material_name"] = materialName,
                ["message"] = $"Material database (.sldmat) not found (checked '{libPath ?? "(empty)"}'). Pass explicit 'library_path'.",
            };
        }

        ICWSolidManager? solidMgr = study!.SolidManager;
        if (solidMgr is null)
            return new() { ["status"] = "blocked", ["message"] = "Study SolidManager is null." };

        string? compName = GetString(p, "component_name");
        string? bodyName = GetString(p, "body_name");
        bool useFavorites = GetBool(p, "use_favorites", false);

        if (!string.IsNullOrWhiteSpace(compName) && useFavorites)
        {
            int err = solidMgr.SetFavLibraryMaterialToAllBodiesByCompName(compName, libPath, materialName);
            return new()
            {
                ["status"] = err == 0 ? "ok" : "blocked",
                ["study_name"] = study.Name,
                ["component_name"] = compName,
                ["material_name"] = materialName,
                ["library_path"] = libPath,
                ["use_favorites"] = true,
                ["error_code"] = err,
                ["message"] = err == 0
                    ? $"Applied favorite material '{materialName}' to all bodies of component '{compName}' in study '{study.Name}'."
                    : $"Failed to apply favorite material '{materialName}' to component '{compName}' (error={err}).",
            };
        }

        if (!string.IsNullOrWhiteSpace(bodyName))
        {
            ICWSolidBody? body = solidMgr.GetSolidBodyByName(bodyName, out int getErr);
            if (body is null)
                return new() { ["status"] = "blocked", ["message"] = $"Solid body '{bodyName}' not found (err={getErr})." };
            bool ok = body.SetLibraryMaterial2(libPath, materialName);
            return new()
            {
                ["status"] = ok ? "ok" : "blocked",
                ["study_name"] = study.Name,
                ["body_name"] = bodyName,
                ["material_name"] = materialName,
                ["library_path"] = libPath,
                ["applied"] = ok,
                ["message"] = ok
                    ? $"Applied '{materialName}' to body '{bodyName}' in study '{study.Name}'."
                    : $"SetLibraryMaterial2('{materialName}') returned false for body '{bodyName}'.",
            };
        }

        // Apply via SetLibraryMaterial2 (unambiguous bool return) to matching component or all solid bodies
        int compCount = solidMgr.ComponentCount;
        int applied = 0;
        int failed = 0;
        var errors = new List<string>();
        for (int ci = 0; ci < compCount; ci++)
        {
            ICWSolidComponent? comp = solidMgr.GetComponentAt(ci, out int cErr);
            if (comp is null)
            {
                if (string.IsNullOrWhiteSpace(compName))
                {
                    failed++;
                    errors.Add($"comp[{ci}] err={cErr}");
                }
                continue;
            }
            if (!string.IsNullOrWhiteSpace(compName) &&
                !string.Equals(comp.ComponentName, compName, StringComparison.OrdinalIgnoreCase) &&
                !comp.ComponentName.EndsWith($"/{compName}", StringComparison.OrdinalIgnoreCase))
            {
                continue;
            }
            int bodyCount = comp.SolidBodyCount;
            for (int bi = 0; bi < bodyCount; bi++)
            {
                ICWSolidBody? body = comp.GetSolidBodyAt(bi, out int bErr);
                if (body is null)
                {
                    failed++;
                    errors.Add($"{comp.ComponentName}[{bi}] err={bErr}");
                    continue;
                }
                bool ok = body.SetLibraryMaterial2(libPath, materialName);
                if (ok) applied++;
                else
                {
                    failed++;
                    errors.Add($"{comp.ComponentName}/{body.SolidBodyName} returned false");
                }
            }
        }

        return new()
        {
            ["status"] = applied > 0 && failed == 0 ? "ok" : applied > 0 ? "partial" : "blocked",
            ["study_name"] = study.Name,
            ["material_name"] = materialName,
            ["library_path"] = libPath,
            ["applied_bodies"] = applied,
            ["failed_bodies"] = failed,
            ["errors"] = errors,
            ["message"] = $"Applied '{materialName}' to {applied} body/bodies ({failed} failed) in study '{study.Name}'.",
        };
    }

    private static List<object> CollectSelectedObjects(IModelDoc2 doc, Dictionary<string, JsonElement> p)
    {
        var ext = doc.Extension;
        var selMgr = (ISelectionMgr)doc.SelectionManager;
        bool useCurrent = GetBool(p, "use_current_selection", false);

        if (!useCurrent)
        {
            string? entityName = GetString(p, "entity_name");
            string defaultType = GetString(p, "entity_type") ?? "FACE";

            if (p.TryGetValue("entities", out var arr) && arr.ValueKind == JsonValueKind.Array && arr.GetArrayLength() > 0)
            {
                doc.ClearSelection2(true);
                foreach (var el in arr.EnumerateArray())
                {
                    if (el.ValueKind == JsonValueKind.String)
                    {
                        string ename = el.GetString() ?? "";
                        if (!string.IsNullOrWhiteSpace(ename))
                            ext.SelectByID2(ename, defaultType, 0, 0, 0, true, 0, null, 0);
                    }
                    else if (el.ValueKind == JsonValueKind.Object)
                    {
                        string ename = el.TryGetProperty("name", out var nEl) && nEl.ValueKind == JsonValueKind.String ? nEl.GetString() ?? "" : "";
                        string etype = el.TryGetProperty("type", out var tEl) && tEl.ValueKind == JsonValueKind.String ? tEl.GetString() ?? defaultType : defaultType;
                        if (!string.IsNullOrWhiteSpace(ename))
                            ext.SelectByID2(ename, etype, 0, 0, 0, true, 0, null, 0);
                    }
                }
            }
            else if (!string.IsNullOrWhiteSpace(entityName))
            {
                doc.ClearSelection2(true);
                ext.SelectByID2(entityName, defaultType, 0, 0, 0, false, 0, null, 0);
            }
        }

        var items = new List<object>();
        int count = selMgr.GetSelectedObjectCount2(-1);
        for (int i = 1; i <= count; i++)
        {
            object? obj = selMgr.GetSelectedObject6(i, -1);
            if (obj is not null)
                items.Add(obj);
        }
        return items;
    }

    private static Dictionary<string, object?> HandleSimAddFixture(ISldWorks swApp, IModelDoc2 doc, Dictionary<string, JsonElement> p)
    {
        var (_, mgr, fail) = RequireSimulationManager(swApp);
        if (fail is not null) return fail;
        var (study, _, sFail) = ResolveSimulationStudy(mgr!, p);
        if (sFail is not null) return sFail;

        ICWLoadsAndRestraintsManager? lrm = study!.LoadsAndRestraintsManager;
        if (lrm is null)
            return new() { ["status"] = "blocked", ["message"] = "LoadsAndRestraintsManager is null." };

        var entities = CollectSelectedObjects(doc, p);
        if (entities.Count == 0)
        {
            return new()
            {
                ["status"] = "blocked",
                ["message"] = "No entities selected for fixture. Pass 'entities', 'entity_name', or pre-select geometry and set 'use_current_selection': true.",
            };
        }

        string typeName = (GetString(p, "fixture_type") ?? "fixed").ToLowerInvariant();
        int restraintType = typeName switch
        {
            "fixed" => (int)swsRestraintType_e.swsRestraintTypeFixed,
            "immovable" => (int)swsRestraintType_e.swsRestraintTypeImmovable,
            "symmetric" or "symmetry" => (int)swsRestraintType_e.swsRestraintTypeSymmetric,
            "roller" or "roller_slider" => (int)swsRestraintType_e.swsRestraintTypeRoller,
            "hinge" or "fixed_hinge" => (int)swsRestraintType_e.swsRestraintTypeHinge,
            "reference_geometry" => (int)swsRestraintType_e.swsRestraintTypeReferenceGeometry,
            "flat_face" => (int)swsRestraintType_e.swsRestraintTypeFlatFace,
            "cylindrical_faces" => (int)swsRestraintType_e.swsRestraintTypeCylindricalFaces,
            "spherical_surface" => (int)swsRestraintType_e.swsRestraintTypeSphericalSurface,
            "cyclic_symmetry" => (int)swsRestraintType_e.swsRestraintTypeCyclicSymmetry,
            _ => throw new ArgumentException($"Unsupported fixture_type '{typeName}'."),
        };

        object? refGeom = null;
        string? refName = GetString(p, "reference_entity");
        if (!string.IsNullOrWhiteSpace(refName))
        {
            string refType = GetString(p, "reference_entity_type") ?? "PLANE";
            doc.ClearSelection2(true);
            if (doc.Extension.SelectByID2(refName, refType, 0, 0, 0, false, 0, null, 0))
                refGeom = ((ISelectionMgr)doc.SelectionManager).GetSelectedObject6(1, -1);
        }

        ICWRestraint? restraint = lrm.AddRestraint(restraintType, entities.ToArray(), refGeom, out int err);
        if (restraint is null || err != 0)
        {
            return new()
            {
                ["status"] = "blocked",
                ["study_name"] = study.Name,
                ["fixture_type"] = ((swsRestraintType_e)restraintType).ToString(),
                ["entity_count"] = entities.Count,
                ["error_code"] = err,
                ["message"] = $"AddRestraint({(swsRestraintType_e)restraintType}) failed (error={err}).",
            };
        }

        return new()
        {
            ["status"] = "ok",
            ["study_name"] = study.Name,
            ["fixture_type"] = ((swsRestraintType_e)restraintType).ToString(),
            ["entity_count"] = entities.Count,
            ["loads_and_restraints_count"] = lrm.Count,
            ["message"] = $"Added fixture '{(swsRestraintType_e)restraintType}' on {entities.Count} entity/entities in study '{study.Name}'.",
        };
    }

    private static Dictionary<string, object?> HandleSimAddForce(ISldWorks swApp, IModelDoc2 doc, Dictionary<string, JsonElement> p)
    {
        var (_, mgr, fail) = RequireSimulationManager(swApp);
        if (fail is not null) return fail;
        var (study, _, sFail) = ResolveSimulationStudy(mgr!, p);
        if (sFail is not null) return sFail;

        ICWLoadsAndRestraintsManager? lrm = study!.LoadsAndRestraintsManager;
        if (lrm is null)
            return new() { ["status"] = "blocked", ["message"] = "LoadsAndRestraintsManager is null." };

        var entities = CollectSelectedObjects(doc, p);
        if (entities.Count == 0)
        {
            return new()
            {
                ["status"] = "blocked",
                ["message"] = "No entities selected for force. Pass 'entities', 'entity_name', or pre-select geometry and set 'use_current_selection': true.",
            };
        }

        string mode = (GetString(p, "force_type") ?? "normal").ToLowerInvariant();
        int forceType = mode switch
        {
            "normal" => (int)swsForceType_e.swsForceTypeNormal,
            "torque" => (int)swsForceType_e.swsForceTypeTorque,
            "directional" or "components" or "force_or_moment" => (int)swsForceType_e.swsForceTypeForceOrMoment,
            _ => throw new ArgumentException($"Unsupported force_type '{mode}'. Use 'normal', 'torque', or 'directional'."),
        };

        object? refGeom = null;
        string? refName = GetString(p, "reference_entity");
        if (!string.IsNullOrWhiteSpace(refName))
        {
            string refType = GetString(p, "reference_entity_type") ?? "PLANE";
            doc.ClearSelection2(true);
            if (doc.Extension.SelectByID2(refName, refType, 0, 0, 0, false, 0, null, 0))
                refGeom = ((ISelectionMgr)doc.SelectionManager).GetSelectedObject6(1, -1);
        }

        ICWForce? force = lrm.AddForce2(
            forceType,
            (int)swsSelectionType_e.swsSelectionFaceEdgeVertexPoint,
            entities.ToArray(),
            refGeom,
            out int err);

        if (force is null || err != 0)
        {
            return new()
            {
                ["status"] = "blocked",
                ["study_name"] = study.Name,
                ["force_type"] = ((swsForceType_e)forceType).ToString(),
                ["error_code"] = err,
                ["message"] = $"AddForce2({(swsForceType_e)forceType}) failed (error={err}).",
            };
        }

        double magnitudeN = GetDouble(p, "force_n", GetDouble(p, "magnitude_n", 0.0));
        double fx = GetDouble(p, "fx_n", 0.0);
        double fy = GetDouble(p, "fy_n", 0.0);
        double fz = GetDouble(p, "fz_n", 0.0);

        force.ForceBeginEdit();
        force.Unit = (int)swsForceUnit_e.swsForceUnitNOrNm;
        if (forceType == (int)swsForceType_e.swsForceTypeForceOrMoment)
        {
            force.SetForceComponentValues2(fx != 0.0, fy != 0.0, fz != 0.0, fx, fy, fz);
            if (refGeom is not null) force.SetReferenceGeometry(refGeom);
        }
        else
        {
            force.NormalForceOrTorqueValue = magnitudeN;
        }
        int endErr = force.ForceEndEdit();
        string endErrName = Enum.IsDefined(typeof(swsForceEndEditError_e), endErr)
            ? ((swsForceEndEditError_e)endErr).ToString()
            : $"swsForceEndEditError({endErr})";

        return new()
        {
            ["status"] = endErr == (int)swsForceEndEditError_e.swsForceEndEditErrorSuccessful ? "ok" : "blocked",
            ["study_name"] = study.Name,
            ["force_type"] = ((swsForceType_e)forceType).ToString(),
            ["magnitude_n"] = magnitudeN,
            ["components_n"] = new[] { fx, fy, fz },
            ["entity_count"] = entities.Count,
            ["end_edit_error_code"] = endErr,
            ["end_edit_error_name"] = endErrName,
            ["message"] = endErr == (int)swsForceEndEditError_e.swsForceEndEditErrorSuccessful
                ? $"Added force ({(swsForceType_e)forceType}) on {entities.Count} entity/entities in study '{study.Name}'."
                : $"Force created but ForceEndEdit failed: {endErrName} ({endErr}).",
        };
    }

    private static Dictionary<string, object?> HandleSimCreateMesh(ISldWorks swApp, Dictionary<string, JsonElement> p)
    {
        var (_, mgr, fail) = RequireSimulationManager(swApp);
        if (fail is not null) return fail;
        var (study, _, sFail) = ResolveSimulationStudy(mgr!, p);
        if (sFail is not null) return sFail;

        ICWMesh? mesh = study!.Mesh;
        if (mesh is null)
            return new() { ["status"] = "blocked", ["message"] = "Study Mesh object is null." };

        mesh.GetDefaultElementSizeAndTolerance((int)swsLinearUnit_e.swsLinearUnitMillimeters, out double defElemMm, out double defTolMm);
        double elemSizeMm = GetDouble(p, "element_size_mm", 0.0);
        double tolMm = GetDouble(p, "tolerance_mm", 0.0);
        if (elemSizeMm <= 0.0) elemSizeMm = defElemMm;
        if (tolMm <= 0.0) tolMm = defTolMm > 0.0 ? defTolMm : elemSizeMm * 0.05;

        bool highQuality = GetBool(p, "high_quality", true);
        mesh.Quality = highQuality ? (int)swsMeshQuality_e.swsMeshQualityHigh : (int)swsMeshQuality_e.swsMeshQualityDraft;

        int err = study.CreateMesh((int)swsLinearUnit_e.swsLinearUnitMillimeters, elemSizeMm, tolMm);
        string errName = Enum.IsDefined(typeof(swsStudyMeshError_e), err)
            ? ((swsStudyMeshError_e)err).ToString()
            : $"swsStudyMeshError({err})";
        int state = mesh.MeshState;
        bool ok = err == (int)swsStudyMeshError_e.swsStudyErrorSuccessful && !mesh.IsMeshFailed2;

        return new()
        {
            ["status"] = ok ? "ok" : "blocked",
            ["study_name"] = study.Name,
            ["element_size_mm"] = elemSizeMm,
            ["tolerance_mm"] = tolMm,
            ["high_quality"] = highQuality,
            ["element_count"] = mesh.ElementCount,
            ["node_count"] = mesh.NodeCount,
            ["mesh_state"] = state,
            ["mesh_state_name"] = Enum.IsDefined(typeof(swsMeshState_e), state) ? ((swsMeshState_e)state).ToString() : state.ToString(),
            ["error_code"] = err,
            ["error_name"] = errName,
            ["message"] = ok
                ? $"Meshed '{study.Name}': {mesh.ElementCount} elements, {mesh.NodeCount} nodes."
                : $"CreateMesh failed on '{study.Name}': {errName} ({err}).",
        };
    }

    private static Dictionary<string, object?> HandleSimRunStudy(ISldWorks swApp, Dictionary<string, JsonElement> p)
    {
        var (_, mgr, fail) = RequireSimulationManager(swApp);
        if (fail is not null) return fail;
        var (study, _, sFail) = ResolveSimulationStudy(mgr!, p);
        if (sFail is not null) return sFail;

        bool meshAndRun = GetBool(p, "mesh_and_run", false);
        var sw = Stopwatch.StartNew();
        if (meshAndRun)
        {
            study!.MeshAndRun();
            sw.Stop();
            return new()
            {
                ["status"] = "ok",
                ["study_name"] = study.Name,
                ["mesh_and_run"] = true,
                ["elapsed_ms"] = sw.ElapsedMilliseconds,
                ["message"] = $"Invoked MeshAndRun() on '{study.Name}' in {sw.ElapsedMilliseconds} ms. Call sim_get_results_summary to verify solved output.",
            };
        }

        int err = study!.RunAnalysis();
        sw.Stop();
        string errName = Enum.IsDefined(typeof(swsRunAnalysisError_e), err)
            ? ((swsRunAnalysisError_e)err).ToString()
            : $"swsRunAnalysisError({err})";
        bool ok = err == (int)swsRunAnalysisError_e.swsRunAnalysisErrorSuccessful;
        string status = ok
            ? "ok"
            : err == (int)swsRunAnalysisError_e.swsRunAnalysisErrorAuthorizationFailed
                ? "unavailable"
                : "blocked";

        return new()
        {
            ["status"] = status,
            ["study_name"] = study.Name,
            ["error_code"] = err,
            ["error_name"] = errName,
            ["elapsed_ms"] = sw.ElapsedMilliseconds,
            ["solution_time_s"] = study.GetTotalSolutionTime(),
            ["message"] = ok
                ? $"RunAnalysis() succeeded for '{study.Name}' in {sw.ElapsedMilliseconds} ms."
                : $"RunAnalysis() failed for '{study.Name}': {errName} ({err}).",
        };
    }

    private static Dictionary<string, object?>? ParseMinMaxArray(object? raw)
    {
        if (raw is not Array arr || arr.Length < 4) return null;
        try
        {
            return new()
            {
                ["min_id"] = Convert.ToDouble(arr.GetValue(0)),
                ["min_value"] = Convert.ToDouble(arr.GetValue(1)),
                ["max_id"] = Convert.ToDouble(arr.GetValue(2)),
                ["max_value"] = Convert.ToDouble(arr.GetValue(3)),
            };
        }
        catch
        {
            return null;
        }
    }

    private static Dictionary<string, object?> HandleSimGetResultsSummary(ISldWorks swApp, Dictionary<string, JsonElement> p)
    {
        var (_, mgr, fail) = RequireSimulationManager(swApp);
        if (fail is not null) return fail;
        var (study, _, sFail) = ResolveSimulationStudy(mgr!, p);
        if (sFail is not null) return sFail;

        ICWResults? res = study!.Results;
        if (res is null)
        {
            return new()
            {
                ["status"] = "blocked",
                ["study_name"] = study.Name,
                ["message"] = $"Study '{study.Name}' has no Results object. Run the study first with 'sim_run_study'.",
            };
        }

        int stepNum = GetInt(p, "step_number", 0);
        int stressUnit = (GetString(p, "stress_unit") ?? "mpa").ToLowerInvariant() switch
        {
            "pa" => (int)swsStrengthUnit_e.swsStrengthUnitPascal,
            "psi" => (int)swsStrengthUnit_e.swsStrengthUnitPSI,
            "ksi" => (int)swsStrengthUnit_e.swsStrengthUnitKSI,
            _ => (int)swsStrengthUnit_e.swsStrengthUnitNewtonPerSquareMillimeter,
        };
        int dispUnit = (GetString(p, "displacement_unit") ?? "mm").ToLowerInvariant() switch
        {
            "m" => (int)swsLinearUnit_e.swsLinearUnitMeters,
            "in" => (int)swsLinearUnit_e.swsLinearUnitInches,
            _ => (int)swsLinearUnit_e.swsLinearUnitMillimeters,
        };

        object? rawStress = res.GetMinMaxStress((int)swsStressComponent_e.swsStressComponentVON, 0, stepNum, null, stressUnit, out int stressErr);
        object? rawDisp = res.GetMinMaxDisplacement((int)swsDisplacementComponent_e.swsDisplacementComponentURES, stepNum, null, dispUnit, out int dispErr);
        object? rawFos = res.GetMinMaxFactorOfSafety(true, null, 0, 0, out int fosErr);

        var plotNames = new List<string>();
        try
        {
            if (res.GetPlotNames() is Array pa)
            {
                foreach (object? item in pa)
                    if (item is string pn) plotNames.Add(pn);
            }
        }
        catch { }

        return new()
        {
            ["status"] = stressErr == 0 || dispErr == 0 ? "ok" : "blocked",
            ["study_name"] = study.Name,
            ["step_number"] = stepNum,
            ["stress_unit"] = ((swsStrengthUnit_e)stressUnit).ToString(),
            ["displacement_unit"] = ((swsLinearUnit_e)dispUnit).ToString(),
            ["von_mises_stress"] = ParseMinMaxArray(rawStress),
            ["stress_error_code"] = stressErr,
            ["resultant_displacement"] = ParseMinMaxArray(rawDisp),
            ["displacement_error_code"] = dispErr,
            ["factor_of_safety"] = ParseMinMaxArray(rawFos),
            ["fos_error_code"] = fosErr,
            ["plot_count"] = res.GetPlotCount(),
            ["plot_names"] = plotNames,
            ["message"] = stressErr == 0 || dispErr == 0
                ? $"Retrieved results summary for study '{study.Name}'."
                : $"Could not read results for '{study.Name}' (stressErr={stressErr}, dispErr={dispErr}, fosErr={fosErr}). Ensure study is solved.",
        };
    }

    private static Dictionary<string, object?> HandleSimExportResults(ISldWorks swApp, Dictionary<string, JsonElement> p)
    {
        var (_, mgr, fail) = RequireSimulationManager(swApp);
        if (fail is not null) return fail;
        var (study, _, sFail) = ResolveSimulationStudy(mgr!, p);
        if (sFail is not null) return sFail;

        string outputPath = RequireString(p, "output_path");
        string fullPath = Path.GetFullPath(outputPath);
        string dir = Path.GetDirectoryName(fullPath) ?? ".";
        string fileName = Path.GetFileName(fullPath);
        Directory.CreateDirectory(dir);

        string format = (GetString(p, "format") ?? Path.GetExtension(fullPath).TrimStart('.')).ToLowerInvariant();
        if (format is "report" or "doc" or "docx" or "htm" or "html")
        {
            int err = study!.GenerateReport(dir, fileName, GetBool(p, "show_on_publish", false));
            string errName = Enum.IsDefined(typeof(swsGenerateReportError_e), err)
                ? ((swsGenerateReportError_e)err).ToString()
                : $"swsGenerateReportError({err})";
            return new()
            {
                ["status"] = err == (int)swsGenerateReportError_e.swsGenerateReportErrorNoError ? "ok" : "blocked",
                ["study_name"] = study.Name,
                ["format"] = "report",
                ["output_path"] = fullPath,
                ["error_code"] = err,
                ["error_name"] = errName,
                ["message"] = err == 0 ? $"Generated report at '{fullPath}'." : $"GenerateReport failed: {errName} ({err}).",
            };
        }

        if (format is "plot" or "edrw")
        {
            ICWResults? res = study!.Results;
            if (res is null)
                return new() { ["status"] = "blocked", ["message"] = "Study has no Results object." };
            string plotName = GetString(p, "plot_name") ?? "";
            int err = res.SavePlotsAseDrawings(dir, fileName, plotName);
            return new()
            {
                ["status"] = err == 0 ? "ok" : "blocked",
                ["study_name"] = study.Name,
                ["format"] = "plot_edrawings",
                ["output_path"] = fullPath,
                ["plot_name"] = plotName,
                ["error_code"] = err,
                ["message"] = err == 0 ? $"Exported plot '{plotName}' to '{dir}'." : $"SavePlotsAseDrawings failed (error={err}).",
            };
        }

        int fmtCode = format switch
        {
            "cosmos" or "geo" => (int)swsStudyExportOption_e.swsStudyExportOption_Cosmos,
            "ansys" => (int)swsStudyExportOption_e.swsStudyExportOption_Ansys,
            "nastran" or "bdf" or "nas" => (int)swsStudyExportOption_e.swsStudyExportOption_Nastran,
            "patran" => (int)swsStudyExportOption_e.swsStudyExportOption_PatranNeutral,
            "ideas" or "unv" => (int)swsStudyExportOption_e.swsStudyExportOption_IdeasUniversal,
            "exodus" => (int)swsStudyExportOption_e.swsStudyExportOption_Exodus,
            "abaqus" or "inp" => (int)swsStudyExportOption_e.swsStudyExportOption_Abaqus,
            _ => throw new ArgumentException($"Unsupported Simulation export format '{format}'."),
        };

        int nodeOffset = GetInt(p, "node_offset", 0);
        int elemOffset = GetInt(p, "element_offset", 0);
        int opt = GetInt(p, "option", 0);
        int unit = GetInt(p, "unit", 0);

        int expErr = study!.ExportSimulationStudy(dir, fileName, fmtCode, nodeOffset, elemOffset, opt, unit);
        return new()
        {
            ["status"] = expErr == 0 ? "ok" : "blocked",
            ["study_name"] = study.Name,
            ["format"] = ((swsStudyExportOption_e)fmtCode).ToString(),
            ["output_path"] = fullPath,
            ["error_code"] = expErr,
            ["message"] = expErr == 0
                ? $"Exported Simulation study '{study.Name}' to '{fullPath}'."
                : $"ExportSimulationStudy failed (error={expErr}).",
        };
    }

    // =========================================================================
    // Motion Study (SolidWorks.Interop.swmotionstudy)
    // =========================================================================

    private static (IMotionStudyManager? Mgr, Dictionary<string, object?>? FailResponse) RequireMotionManager(IModelDoc2 doc)
    {
        IMotionStudyManager? mgr = doc.Extension.GetMotionStudyManager() as IMotionStudyManager;
        if (mgr is null)
        {
            return (null, new()
            {
                ["status"] = "unavailable",
                ["available"] = false,
                ["message"] = "ModelDocExtension.GetMotionStudyManager() returned null. Ensure an Assembly document is active.",
            });
        }
        return (mgr, null);
    }

    private static (IMotionStudy? Study, Dictionary<string, object?>? FailResponse) ResolveMotionStudy(
        IMotionStudyManager mgr,
        Dictionary<string, JsonElement> p)
    {
        string? name = GetString(p, "study_name");
        if (!string.IsNullOrWhiteSpace(name))
        {
            IMotionStudy? s = mgr.GetMotionStudy(name);
            if (s is null)
                return (null, new() { ["status"] = "blocked", ["message"] = $"Motion study '{name}' not found." });
            s.Activate();
            return (s, null);
        }

        if (mgr.GetMotionStudyNames() is Array arr)
        {
            IMotionStudy? first = null;
            foreach (object? item in arr)
            {
                if (item is not string sname) continue;
                IMotionStudy? s = mgr.GetMotionStudy(sname);
                if (s is null) continue;
                first ??= s;
                if (s.IsActive) return (s, null);
            }
            if (first is not null)
            {
                first.Activate();
                return (first, null);
            }
        }

        return (null, new() { ["status"] = "blocked", ["message"] = "No Motion Studies exist on the active document." });
    }

    private static Dictionary<string, object?> HandleMotionListStudies(IModelDoc2 doc)
    {
        var (mgr, fail) = RequireMotionManager(doc);
        if (fail is not null) return fail;

        var studies = new List<Dictionary<string, object?>>();
        if (mgr!.GetMotionStudyNames() is Array arr)
        {
            foreach (object? item in arr)
            {
                if (item is not string sname) continue;
                IMotionStudy? s = mgr.GetMotionStudy(sname);
                if (s is null) continue;
                int st = s.StudyType;
                studies.Add(new()
                {
                    ["name"] = s.Name,
                    ["study_type"] = st,
                    ["study_type_name"] = Enum.IsDefined(typeof(swMotionStudyType_e), st) ? ((swMotionStudyType_e)st).ToString() : st.ToString(),
                    ["is_active"] = s.IsActive,
                    ["is_playing"] = s.IsPlaying,
                    ["duration_s"] = s.GetDuration(),
                    ["current_time_s"] = s.GetTime(),
                    ["feature_count"] = s.GetMotionFeaturesCount(),
                    ["external_motor_count"] = s.GetNumOfExternalMotors(),
                    ["external_force_count"] = s.GetNumOfExternalForces(),
                });
            }
        }

        return new()
        {
            ["status"] = "ok",
            ["study_count"] = studies.Count,
            ["studies"] = studies,
            ["message"] = $"Found {studies.Count} Motion Study/Studies.",
        };
    }

    private static Dictionary<string, object?> HandleMotionCreateStudy(IModelDoc2 doc, Dictionary<string, JsonElement> p)
    {
        var (mgr, fail) = RequireMotionManager(doc);
        if (fail is not null) return fail;

        IMotionStudy? study = mgr!.CreateMotionStudy();
        if (study is null)
            return new() { ["status"] = "blocked", ["message"] = "CreateMotionStudy() returned null." };

        string? name = GetString(p, "study_name") ?? GetString(p, "name");
        if (!string.IsNullOrWhiteSpace(name))
            study.Name = name;

        string? typeStr = GetString(p, "study_type");
        if (!string.IsNullOrWhiteSpace(typeStr))
        {
            int st = typeStr.ToLowerInvariant() switch
            {
                "animation" or "assembly" => (int)swMotionStudyType_e.swMotionStudyTypeAssembly,
                "basic" or "physical" or "physical_simulation" => (int)swMotionStudyType_e.swMotionStudyTypePhysicalSimulation,
                "motion" or "motion_analysis" or "cosmos" => (int)swMotionStudyType_e.swMotionStudyTypeCosmosMotion,
                _ => throw new ArgumentException($"Unsupported motion study_type '{typeStr}'. Use 'animation', 'basic', or 'motion_analysis'."),
            };
            study.StudyType = st;
        }

        double duration = GetDouble(p, "duration_s", 0.0);
        if (duration > 0.0)
            study.SetDuration(duration);

        study.Activate();
        int actualType = study.StudyType;
        return new()
        {
            ["status"] = "ok",
            ["name"] = study.Name,
            ["study_type"] = actualType,
            ["study_type_name"] = Enum.IsDefined(typeof(swMotionStudyType_e), actualType)
                ? ((swMotionStudyType_e)actualType).ToString()
                : actualType.ToString(),
            ["duration_s"] = study.GetDuration(),
            ["message"] = $"Created Motion Study '{study.Name}' ({actualType}).",
        };
    }

    private static Dictionary<string, object?> HandleMotionAddMotor(IModelDoc2 doc, Dictionary<string, JsonElement> p, bool isRotary)
    {
        var (mgr, fail) = RequireMotionManager(doc);
        if (fail is not null) return fail;
        var (study, sFail) = ResolveMotionStudy(mgr!, p);
        if (sFail is not null) return sFail;

        int featId = isRotary ? (int)swFeatureNameID_e.swFmAEMRotationalMotor : (int)swFeatureNameID_e.swFmAEMLinearMotor;
        object? rawDef = study!.CreateDefinition(featId);
        if (rawDef is not ISimulationMotorFeatureData motorData)
        {
            return new()
            {
                ["status"] = "unavailable",
                ["study_name"] = study.Name,
                ["message"] = $"MotionStudy.CreateDefinition({(swFeatureNameID_e)featId}) returned null or unsupported object (ensure study type is Basic Motion or Motion Analysis and SOLIDWORKS Motion is licensed if using Motion Analysis).",
            };
        }

        var refs = CollectSelectedObjects(doc, p);
        if (refs.Count == 0)
        {
            return new()
            {
                ["status"] = "blocked",
                ["message"] = "No reference entity selected for motor. Pass 'entity_name'/'entities' or set 'use_current_selection': true.",
            };
        }

        motorData.LoadReferences = refs.ToArray();
        motorData.ReverseDirection = GetBool(p, "reverse", false);

        string? dirEntity = GetString(p, "direction_entity");
        if (!string.IsNullOrWhiteSpace(dirEntity))
        {
            string dirType = GetString(p, "direction_entity_type") ?? "EDGE";
            doc.ClearSelection2(true);
            if (doc.Extension.SelectByID2(dirEntity, dirType, 0, 0, 0, false, 0, null, 0))
                motorData.DirectionReference = ((ISelectionMgr)doc.SelectionManager).GetSelectedObject6(1, -1);
        }

        double siSpeed;
        string speedDesc;
        if (isRotary)
        {
            if (p.ContainsKey("rpm"))
            {
                double rpm = GetDouble(p, "rpm", 60.0);
                siSpeed = rpm * 2.0 * Math.PI / 60.0;
                speedDesc = $"{rpm} rpm ({siSpeed:F4} rad/s)";
            }
            else
            {
                siSpeed = GetDouble(p, "speed_rad_s", Math.PI);
                speedDesc = $"{siSpeed:F4} rad/s";
            }
        }
        else
        {
            if (p.ContainsKey("speed_mm_s"))
            {
                double mmS = GetDouble(p, "speed_mm_s", 10.0);
                siSpeed = mmS * MmToM;
                speedDesc = $"{mmS} mm/s ({siSpeed:F5} m/s)";
            }
            else
            {
                siSpeed = GetDouble(p, "speed_m_s", 0.01);
                speedDesc = $"{siSpeed:F5} m/s";
            }
        }

        motorData.ConstantSpeedMotor(siSpeed);

        object? created = study.CreateFeature(motorData);
        if (created is null)
        {
            return new()
            {
                ["status"] = "blocked",
                ["study_name"] = study.Name,
                ["motor_kind"] = isRotary ? "rotary" : "linear",
                ["message"] = $"MotionStudy.CreateFeature failed for {(isRotary ? "rotary" : "linear")} motor.",
            };
        }

        string featName = created is IFeature cf ? cf.Name : created.GetType().Name;
        return new()
        {
            ["status"] = "ok",
            ["study_name"] = study.Name,
            ["motor_kind"] = isRotary ? "rotary" : "linear",
            ["feature_name"] = featName,
            ["speed_si"] = siSpeed,
            ["speed_description"] = speedDesc,
            ["reverse"] = motorData.ReverseDirection,
            ["message"] = $"Added {(isRotary ? "rotary" : "linear")} motor '{featName}' ({speedDesc}) to '{study.Name}'.",
        };
    }

    private static Dictionary<string, object?> HandleMotionAddContact(IModelDoc2 doc, Dictionary<string, JsonElement> p)
    {
        var (mgr, fail) = RequireMotionManager(doc);
        if (fail is not null) return fail;
        var (study, sFail) = ResolveMotionStudy(mgr!, p);
        if (sFail is not null) return sFail;

        object? rawDef = study!.CreateDefinition((int)swFeatureNameID_e.swFmAEM3DContact);
        if (rawDef is not ISimulation3DContactFeatureData contactData)
        {
            return new()
            {
                ["status"] = "unavailable",
                ["study_name"] = study.Name,
                ["message"] = "MotionStudy.CreateDefinition(swFmAEM3DContact) returned null (ensure study type is Basic Motion or Motion Analysis).",
            };
        }

        var comps = new List<object>();
        if (p.TryGetValue("components", out var arr) && arr.ValueKind == JsonValueKind.Array)
        {
            foreach (var el in arr.EnumerateArray())
            {
                string? cname = el.GetString();
                if (string.IsNullOrWhiteSpace(cname)) continue;
                IComponent2? c = doc is IAssemblyDoc asm ? FindComponentByName(asm, cname) : null;
                if (c is null)
                    return new() { ["status"] = "blocked", ["message"] = $"Component '{cname}' not found in assembly." };
                comps.Add(c);
            }
        }
        else
        {
            comps = CollectSelectedObjects(doc, p);
        }

        if (comps.Count < 2)
        {
            return new()
            {
                ["status"] = "blocked",
                ["message"] = "At least 2 components are required for 3D contact. Pass 'components': [name1, name2, ...].",
            };
        }

        contactData.ContactComponents = comps.ToArray();
        if (p.ContainsKey("static_friction"))
        {
            contactData.FrictionOption = (int)swMotionContactFrictionType_e.swMotionContactFrictionFull;
            contactData.StaticFrictionCoefficient = GetDouble(p, "static_friction", 0.15);
            contactData.DynamicFrictionCoefficient = GetDouble(p, "dynamic_friction", 0.10);
        }
        if (p.ContainsKey("restitution"))
        {
            contactData.UseRestitutionCoefficient = true;
            contactData.RestitutionCoefficient = GetDouble(p, "restitution", 0.5);
        }

        object? created = study.CreateFeature(contactData);
        if (created is null)
            return new() { ["status"] = "blocked", ["study_name"] = study.Name, ["message"] = "MotionStudy.CreateFeature failed for 3D contact." };

        string featName = created is IFeature cf ? cf.Name : created.GetType().Name;
        return new()
        {
            ["status"] = "ok",
            ["study_name"] = study.Name,
            ["feature_name"] = featName,
            ["component_count"] = comps.Count,
            ["message"] = $"Added 3D contact '{featName}' between {comps.Count} component(s) in '{study.Name}'.",
        };
    }

    private static Dictionary<string, object?> HandleMotionCalculate(IModelDoc2 doc, Dictionary<string, JsonElement> p)
    {
        var (mgr, fail) = RequireMotionManager(doc);
        if (fail is not null) return fail;
        var (study, sFail) = ResolveMotionStudy(mgr!, p);
        if (sFail is not null) return sFail;

        var sw = Stopwatch.StartNew();
        bool ok = study!.Calculate();
        sw.Stop();
        bool? outOfDate = null;
        try { outOfDate = study.GetResults(study.StudyType)?.IsOutOfDate(); } catch { }

        return new()
        {
            ["status"] = ok ? "ok" : "blocked",
            ["study_name"] = study.Name,
            ["calculated"] = ok,
            ["results_out_of_date"] = outOfDate,
            ["duration_s"] = study.GetDuration(),
            ["elapsed_ms"] = sw.ElapsedMilliseconds,
            ["message"] = ok
                ? $"Calculated Motion Study '{study.Name}' in {sw.ElapsedMilliseconds} ms."
                : $"MotionStudy.Calculate() returned false for '{study.Name}'.",
        };
    }

    private static double[]? ToDoubleArray(object? raw)
    {
        if (raw is double[] da) return da;
        if (raw is Array arr)
        {
            var outArr = new double[arr.Length];
            for (int i = 0; i < arr.Length; i++)
                outArr[i] = Convert.ToDouble(arr.GetValue(i));
            return outArr;
        }
        return null;
    }

    private static Dictionary<string, object?> HandleMotionGetResults(IModelDoc2 doc, Dictionary<string, JsonElement> p)
    {
        var (mgr, fail) = RequireMotionManager(doc);
        if (fail is not null) return fail;
        var (study, sFail) = ResolveMotionStudy(mgr!, p);
        if (sFail is not null) return sFail;

        IMotionStudyResults? results = study!.GetResults(study.StudyType);
        if (results is null)
        {
            return new()
            {
                ["status"] = "blocked",
                ["study_name"] = study.Name,
                ["message"] = $"No MotionStudyResults available for '{study.Name}'. Call 'motion_calculate' first.",
            };
        }

        string? compName = GetString(p, "component_name");
        IComponent2? comp = !string.IsNullOrWhiteSpace(compName) && doc is IAssemblyDoc asm ? FindComponentByName(asm, compName) : null;
        if (!string.IsNullOrWhiteSpace(compName) && comp is null)
            return new() { ["status"] = "blocked", ["message"] = $"Component '{compName}' not found in assembly." };

        string? mateName = GetString(p, "mate_name");
        IFeature? mateFeat = !string.IsNullOrWhiteSpace(mateName) ? FindFeatureByNameSafe(doc, mateName) : null;

        double duration = study.GetDuration();
        int samples = Math.Clamp(GetInt(p, "samples", 1), 1, 100);
        double singleTime = GetDouble(p, "time_s", duration);

        var rows = new List<Dictionary<string, object?>>();
        for (int i = 0; i < samples; i++)
        {
            double t = samples == 1 ? singleTime : (duration * i / (samples - 1));
            var row = new Dictionary<string, object?> { ["time_s"] = t };
            if (comp is not null)
            {
                try { row["cm_position_m"] = ToDoubleArray(results.GetCMPosition(t, comp)); } catch { }
                try { row["linear_velocity_m_s"] = ToDoubleArray(results.GetLinearVelocity(t, comp)); } catch { }
                try { row["linear_acceleration_m_s2"] = ToDoubleArray(results.GetLinearAcceleration(t, comp)); } catch { }
                try { row["angular_velocity_rad_s"] = ToDoubleArray(results.GetAngularVelocity(t, comp)); } catch { }
                try { row["angular_acceleration_rad_s2"] = ToDoubleArray(results.GetAngularAcceleration(t, comp)); } catch { }
                try { row["euler_angles_rad"] = ToDoubleArray(results.GetEulerAngles(t, comp)); } catch { }
            }
            if (mateFeat is not null)
            {
                try { row["mate_force_n"] = ToDoubleArray(results.GetForceFromMate(t, mateFeat)); } catch { }
                try { row["mate_torque_nm"] = ToDoubleArray(results.GetTorqueFromMate(t, mateFeat)); } catch { }
            }
            rows.Add(row);
        }

        return new()
        {
            ["status"] = "ok",
            ["study_name"] = study.Name,
            ["is_out_of_date"] = results.IsOutOfDate(),
            ["duration_s"] = duration,
            ["component_name"] = comp?.Name2,
            ["mate_name"] = mateFeat?.Name,
            ["sample_count"] = rows.Count,
            ["samples"] = rows,
            ["message"] = $"Read {rows.Count} result sample(s) from Motion Study '{study.Name}'.",
        };
    }

    private static Dictionary<string, object?> HandleMotionExportAvi(IModelDoc2 doc, Dictionary<string, JsonElement> p)
    {
        var (mgr, fail) = RequireMotionManager(doc);
        if (fail is not null) return fail;
        var (study, sFail) = ResolveMotionStudy(mgr!, p);
        if (sFail is not null) return sFail;

        string outputPath = RequireString(p, "output_path");
        string fullPath = Path.GetFullPath(outputPath);
        Directory.CreateDirectory(Path.GetDirectoryName(fullPath) ?? ".");

        AVIParameter? avi = mgr!.CreateAVIParameter();
        if (avi is null)
            return new() { ["status"] = "blocked", ["message"] = "CreateAVIParameter() returned null." };

        double duration = study!.GetDuration();
        avi.StartTime = GetDouble(p, "start_time_s", 0.0);
        avi.EndTime = GetDouble(p, "end_time_s", duration > 0 ? duration : 1.0);
        avi.SaveEntireAnimation = GetBool(p, "save_entire_animation", true);
        avi.FramePerSecond = GetDouble(p, "fps", 15.0);
        avi.ImageSize = (int)swSaveAVIImageSize_e.swImage_Custom;
        avi.ScreenWidth = Math.Clamp(GetInt(p, "width_px", 1280), 160, 3840);
        avi.ScreenHeight = Math.Clamp(GetInt(p, "height_px", 720), 120, 2160);

        bool ok = study.SaveToAVI(fullPath, avi);
        long size = File.Exists(fullPath) ? new FileInfo(fullPath).Length : 0;

        return new()
        {
            ["status"] = ok ? "ok" : "blocked",
            ["study_name"] = study.Name,
            ["output_path"] = fullPath,
            ["file_size_bytes"] = size,
            ["fps"] = avi.FramePerSecond,
            ["width_px"] = avi.ScreenWidth,
            ["height_px"] = avi.ScreenHeight,
            ["message"] = ok
                ? $"Exported Motion Study '{study.Name}' AVI to '{fullPath}' ({size} bytes)."
                : $"SaveToAVI failed for '{fullPath}'.",
        };
    }

    // =========================================================================
    // DimXpert / GD&T (SolidWorks.Interop.swdimxpert)
    // =========================================================================

    private static (IDimXpertManager? Mgr, IDimXpertPart? Part, string ConfigName, Dictionary<string, object?>? FailResponse)
        RequireDimXpertPart(IModelDoc2 doc, Dictionary<string, JsonElement> p, bool allowCreateSchema = false)
    {
        string cfg = GetString(p, "configuration") ?? doc.ConfigurationManager?.ActiveConfiguration?.Name ?? "";
        bool create = allowCreateSchema && GetBool(p, "create_schema", false);
        IDimXpertManager? mgr = doc.Extension.DimXpertManager[cfg, create];
        if (mgr is null)
        {
            return (null, null, cfg, new()
            {
                ["status"] = "unavailable",
                ["configuration"] = cfg,
                ["message"] = $"DimXpertManager returned null for configuration '{cfg}'.",
            });
        }

        if (mgr.DimXpertPart is not IDimXpertPart part)
        {
            return (mgr, null, cfg, new()
            {
                ["status"] = "unavailable",
                ["configuration"] = cfg,
                ["message"] = $"DimXpertPart is null for configuration '{cfg}' (no DimXpert schema active on this document).",
            });
        }

        return (mgr, part, cfg, null);
    }

    private static Dictionary<string, object?> HandleDimXpertListFeatures(IModelDoc2 doc, Dictionary<string, JsonElement> p)
    {
        var (_, part, cfg, fail) = RequireDimXpertPart(doc, p, allowCreateSchema: false);
        if (fail is not null) return fail;

        var items = new List<Dictionary<string, object?>>();
        if (part!.GetFeatures() is Array arr)
        {
            foreach (object? obj in arr)
            {
                if (obj is not IDimXpertFeature f) continue;
                items.Add(new()
                {
                    ["name"] = f.Name,
                    ["type"] = f.Type.ToString(),
                    ["is_suppressed"] = f.IsSuppressed(),
                    ["face_count"] = f.GetFaceCount(),
                    ["annotation_count"] = f.GetAppliedAnnotationCount(),
                    ["is_combined_annotation"] = f.IsCombinedAnnotation(),
                });
            }
        }

        return new()
        {
            ["status"] = "ok",
            ["configuration"] = cfg,
            ["count"] = items.Count,
            ["features"] = items,
            ["message"] = $"Listed {items.Count} DimXpert feature(s) in configuration '{cfg}'.",
        };
    }

    private static Dictionary<string, object?> HandleDimXpertListAnnotations(IModelDoc2 doc, Dictionary<string, JsonElement> p)
    {
        var (_, part, cfg, fail) = RequireDimXpertPart(doc, p, allowCreateSchema: false);
        if (fail is not null) return fail;

        var items = new List<Dictionary<string, object?>>();
        if (part!.GetAnnotations() is Array arr)
        {
            foreach (object? obj in arr)
            {
                if (obj is not IDimXpertAnnotation a) continue;
                string? featName = null;
                try { featName = (a.Feature as IDimXpertFeature)?.Name; } catch { }
                items.Add(new()
                {
                    ["name"] = a.Name,
                    ["type"] = a.Type.ToString(),
                    ["feature_name"] = featName,
                    ["is_suppressed"] = a.IsSuppressed(),
                    ["is_statistical"] = a.IsStatistical(),
                    ["is_free_state"] = a.IsFreeState(),
                    ["is_to_be_inspected"] = a.IsToBeInspected(),
                });
            }
        }

        return new()
        {
            ["status"] = "ok",
            ["configuration"] = cfg,
            ["count"] = items.Count,
            ["annotations"] = items,
            ["message"] = $"Listed {items.Count} DimXpert annotation(s) in configuration '{cfg}'.",
        };
    }

    private static Dictionary<string, object?> HandleDimXpertAutoDimensionStatus(IModelDoc2 doc, Dictionary<string, JsonElement> p)
    {
        bool apply = GetBool(p, "apply_auto_dimension", false);
        var (mgr, part, cfg, fail) = RequireDimXpertPart(doc, p, allowCreateSchema: apply);
        if (fail is not null) return fail;

        bool? autoDimApplied = null;
        if (apply)
        {
            DimXpertAutoDimSchemeOption? opt = part!.GetAutoDimSchemeOption();
            if (opt is not null)
                autoDimApplied = part.AutoDimensionScheme(opt);
        }

        Dictionary<string, object?>? optDict = null;
        try
        {
            if (part!.GetAutoDimSchemeOption() is IDimXpertAutoDimSchemeOption opt)
            {
                optDict = new()
                {
                    ["part_type"] = opt.PartType,
                    ["tolerance_type"] = opt.ToleranceType,
                    ["pattern_type"] = opt.PatternType,
                    ["polar_pattern_hole_count"] = opt.PolarPatternHoleCount,
                    ["scope_all_feature"] = opt.ScopeAllFeature,
                    ["feature_filters"] = opt.FeatureFilters,
                };
            }
        }
        catch { }

        return new()
        {
            ["status"] = apply ? (autoDimApplied == true ? "ok" : "blocked") : "ok",
            ["configuration"] = cfg,
            ["schema_name"] = mgr!.SchemaName,
            ["schema_description"] = mgr.SchemaDescription,
            ["schema_comment"] = mgr.SchemaComment,
            ["tree_display"] = mgr.TreeDisplay,
            ["show_tolerance_status"] = part!.ShowToleranceStatus,
            ["feature_count"] = part.GetFeatureCount(),
            ["annotation_count"] = part.GetAnnotationCount(),
            ["auto_dimension_options"] = optDict,
            ["auto_dimension_applied"] = autoDimApplied,
            ["message"] = apply
                ? $"AutoDimensionScheme returned {autoDimApplied} for config '{cfg}'."
                : $"DimXpert schema '{mgr.SchemaName}' has {part.GetFeatureCount()} feature(s) and {part.GetAnnotationCount()} annotation(s).",
        };
    }

    // =========================================================================
    // 3D Printing (SolidWorks.Interop.sw3dprinter)
    // =========================================================================

    private static (bool Available, string Reason, Dictionary<string, object?> Details) ProbePrint3DObject(ISldWorks swApp, IModelDoc2 doc)
    {
        var details = new Dictionary<string, object?>();
        IPrint3DDialog? dlg = null;
        try { dlg = doc.Extension.GetPrint3DDialog(); } catch { }
        details["print3d_dialog_acquired"] = dlg is not null;

        var (addinObj, matchedId, _) = ResolveAddinObject(swApp, Array.Empty<string>(), new[] { "3dprint", "print3d", "3d print" });
        ISw3DPrinter? printer = addinObj as ISw3DPrinter;
        if (printer is not null)
        {
            details["matched_addin_id"] = matchedId;
            try { details["current_printer"] = printer.GetCurrentPrinterName(); } catch { }
            try { details["printer_names"] = printer.GetPrinterNames(); } catch { }
            try { details["printer_type"] = printer.GetPrinterType(); } catch { }
            try { details["output_options"] = printer.GetOutputOptions(); } catch { }
            try
            {
                printer.GetBuildEnvelope(out double bx, out double by, out double bz);
                details["build_envelope_m"] = new[] { bx, by, bz };
            }
            catch { }
            try
            {
                var st = printer.GetPrinterStatus(out string msg);
                details["printer_status"] = st.ToString();
                details["printer_status_message"] = msg;
            }
            catch { }
            return (true, $"ISw3DPrinter acquired via '{matchedId}'.", details);
        }

        if (dlg is not null)
        {
            return (true, "IPrint3DDialog acquired from active document; direct ISw3DPrinter add-in callback not exposed, SaveAs3 3MF/STL/AMF export is available.", details);
        }

        return (false, "No ISw3DPrinter add-in or IPrint3DDialog returned; native SaveAs3 export for .stl/.3mf/.amf remains available.", details);
    }

    private static Dictionary<string, object?> HandleSw3dpGetCapabilities(ISldWorks swApp, IModelDoc2 doc)
    {
        var (avail, reason, details) = ProbePrint3DObject(swApp, doc);
        details["supported_export_formats"] = new[] { "stl", "3mf", "amf" };
        details["export_method"] = "IModelDocExtension.SaveAs3";
        return new()
        {
            ["status"] = avail ? "ok" : "unavailable",
            ["available"] = avail,
            ["capabilities"] = details,
            ["message"] = reason,
        };
    }

    private static Dictionary<string, object?> HandleSw3dpExport3mfStl(IModelDoc2 doc, Dictionary<string, JsonElement> p)
    {
        string outputPath = RequireString(p, "output_path");
        string fullPath = Path.GetFullPath(outputPath);
        string ext = Path.GetExtension(fullPath).TrimStart('.').ToLowerInvariant();
        string fmt = (GetString(p, "format") ?? ext).ToLowerInvariant();
        if (fmt is not ("stl" or "3mf" or "amf"))
            throw new ArgumentException($"Unsupported 3D print format '{fmt}'. Use 'stl', '3mf', or 'amf'.");
        if (string.IsNullOrEmpty(ext))
            fullPath = $"{fullPath}.{fmt}";

        Directory.CreateDirectory(Path.GetDirectoryName(fullPath) ?? ".");
        int errs = 0, warns = 0;
        int opts = (int)swSaveAsOptions_e.swSaveAsOptions_Silent | (int)swSaveAsOptions_e.swSaveAsOptions_Copy;
        bool ok = doc.Extension.SaveAs3(fullPath, 0, opts, null, null, ref errs, ref warns);
        long size = File.Exists(fullPath) ? new FileInfo(fullPath).Length : 0;

        return new()
        {
            ["status"] = ok && size > 0 ? "ok" : "blocked",
            ["format"] = fmt,
            ["output_path"] = fullPath,
            ["file_size_bytes"] = size,
            ["save_errors"] = errs,
            ["save_warnings"] = warns,
            ["message"] = ok && size > 0
                ? $"Exported {fmt.ToUpperInvariant()} to '{fullPath}' ({size} bytes)."
                : $"SaveAs3({fmt}) failed for '{fullPath}' (ok={ok}, size={size}, errors={errs}, warnings={warns}).",
        };
    }

    // =========================================================================
    // Routing (SolidWorks.Interop.SWRoutingLib)
    // =========================================================================

    private static (bool Available, string Reason, IRouteManager? RouteMgr) ProbeRoutingInternal(ISldWorks swApp, IModelDoc2 doc)
    {
        IRouteManager? routeMgr = null;
        if (doc is IAssemblyDoc asm)
        {
            try { routeMgr = asm.GetRouteManager() as IRouteManager; } catch { }
        }

        var (addinObj, matchedId, _) = ResolveAddinObject(
            swApp,
            new[] { "SldWorks.Routing" },
            new[] { "routing" });

        if (routeMgr is not null)
            return (true, "IRouteManager acquired from active assembly.", routeMgr);
        if (addinObj is not null)
            return (true, $"Routing add-in loaded via '{matchedId}' (activate an assembly to access IRouteManager).", null);
        return (false, "Routing add-in is not loaded or not licensed, and IRouteManager is unavailable.", null);
    }

    private static Dictionary<string, object?> HandleRoutingProbe(ISldWorks swApp, IModelDoc2 doc)
    {
        var (avail, reason, routeMgr) = ProbeRoutingInternal(swApp, doc);
        int segCount = 0;
        if (routeMgr is not null)
        {
            try { segCount = routeMgr.GetAllRouteSegmentCount(); } catch { }
        }

        int routeCmdCount = AllSwCommands.Value.Count(c =>
            c.Name.Contains("Route", StringComparison.OrdinalIgnoreCase));

        return new()
        {
            ["status"] = avail ? "ok" : "unavailable",
            ["available"] = avail,
            ["route_manager_present"] = routeMgr is not null,
            ["segment_count"] = segCount,
            ["routing_sw_commands_count"] = routeCmdCount,
            ["message"] = reason,
        };
    }

    private static Dictionary<string, object?> HandleRoutingListSegments(ISldWorks swApp, IModelDoc2 doc)
    {
        var (_, reason, routeMgr) = ProbeRoutingInternal(swApp, doc);
        if (routeMgr is null)
        {
            return new()
            {
                ["status"] = "unavailable",
                ["available"] = false,
                ["message"] = reason,
            };
        }

        int count = routeMgr.GetAllRouteSegmentCount();
        var ids = new List<object?>();
        if (count > 0 && routeMgr.GetAllRouteSegmentIDs() is Array arr)
        {
            foreach (object? item in arr)
                ids.Add(item);
        }

        return new()
        {
            ["status"] = "ok",
            ["segment_count"] = count,
            ["segment_ids"] = ids,
            ["message"] = $"Found {count} route segment(s).",
        };
    }

    private Dictionary<string, object?> HandleRoutingRunCommand(ISldWorks swApp, IModelDoc2 doc, Dictionary<string, JsonElement> p)
    {
        string cmd = RequireString(p, "command");
        string lower = cmd.Trim().ToLowerInvariant();

        // Direct COM calls for edit/exit route when IRouteManager is available
        if (lower is "edit_route" or "exit_route")
        {
            var (_, _, rm) = ProbeRoutingInternal(swApp, doc);
            if (rm is not null)
            {
                if (lower == "edit_route") rm.EditRoute();
                else rm.ExitRoute();
                return new()
                {
                    ["status"] = "ok",
                    ["via"] = "com",
                    ["command"] = lower,
                    ["message"] = $"Executed IRouteManager.{(lower == "edit_route" ? "EditRoute" : "ExitRoute")}().",
                };
            }
        }

        string mapped = lower switch
        {
            "pipe_route" => "swCommands_Pipe_Route",
            "tube_route" => "swCommands_Flexible_Tube_Route",
            "electrical_route" => "swCommands_Electrical_Route",
            "auto_route" => "swCommands_Auto_Route",
            "edit_route" => "swCommands_Edit_Route",
            "route_properties" => "swCommands_Route_Properties",
            "route_options" => "swCommands_Route_Options",
            _ => cmd,
        };

        return RunSwCommandOnSta(null, mapped, GetString(p, "new_title") ?? "", _boundPid);
    }

    // =========================================================================
    // Costing, Design Checker, Sustainability
    // =========================================================================

    private Dictionary<string, object?> HandleCostingProbe(ISldWorks swApp, IModelDoc2 doc, Dictionary<string, JsonElement> p)
    {
        ICostManager? mgr = null;
        string? err = null;
        try { mgr = doc.Extension.GetCostingManager() as ICostManager; }
        catch (Exception ex) { err = ex.Message; }

        int smTemplates = 0, machTemplates = 0, structTemplates = 0;
        if (mgr is not null)
        {
            try { smTemplates = mgr.GetTemplateCount((int)swcCostingType_e.swcCostingType_SheetMetal); } catch { }
            try { machTemplates = mgr.GetTemplateCount((int)swcCostingType_e.swcCostingType_Machining); } catch { }
            try { structTemplates = mgr.GetTemplateCount((int)swcCostingType_e.swcCostingType_Structural); } catch { }
        }

        bool launch = GetBool(p, "launch", false);
        Dictionary<string, object?>? launchRes = null;
        if (launch)
        {
            string mode = (GetString(p, "mode") ?? "machining").ToLowerInvariant();
            string cmdName = mode.Contains("sheet") ? "swCommands_SheetmetalCosting" : "swCommands_Machined_Parts_Costing";
            launchRes = RunSwCommandOnSta(null, cmdName, "", _boundPid);
        }

        bool avail = mgr is not null;
        return new()
        {
            ["status"] = avail ? "ok" : "unavailable",
            ["available"] = avail,
            ["sheetmetal_template_count"] = smTemplates,
            ["machining_template_count"] = machTemplates,
            ["structural_template_count"] = structTemplates,
            ["launch_result"] = launchRes,
            ["message"] = avail
                ? $"Costing available (templates: sheetmetal={smTemplates}, machining={machTemplates}, structural={structTemplates})."
                : $"Costing unavailable ({err ?? "GetCostingManager() returned null; add-in not loaded, unlicensed, or unsupported doc type"}).",
        };
    }

    private Dictionary<string, object?> HandleDsgnChkProbe(ISldWorks swApp, Dictionary<string, JsonElement> p)
    {
        var (obj, matchedId, resolveErr) = ResolveAddinObject(
            swApp,
            new[] { "SldWorks.DesignCheck" },
            new[] { "design checker", "designcheck" });

        ISWDesignCheck? dc = obj as ISWDesignCheck;
        bool avail = dc is not null;

        string? stdFile = GetString(p, "standard_file");
        string? reportFolder = GetString(p, "report_folder");
        Dictionary<string, object?>? checkResult = null;
        if (avail && !string.IsNullOrWhiteSpace(stdFile) && !string.IsNullOrWhiteSpace(reportFolder))
        {
            string fullStd = Path.GetFullPath(stdFile);
            string fullOut = Path.GetFullPath(reportFolder);
            Directory.CreateDirectory(fullOut);
            int reportFmt = 0;
            int code = dc!.RunDesignCheck5(
                fullStd,
                fullOut,
                GetBool(p, "add_to_binder", false),
                GetBool(p, "overwrite", true),
                GetBool(p, "auto_correct", false),
                ref reportFmt,
                out string summary);
            checkResult = new()
            {
                ["return_code"] = code,
                ["report_format"] = reportFmt,
                ["summary"] = summary,
                ["standard_file"] = fullStd,
                ["report_folder"] = fullOut,
            };
        }

        bool launch = GetBool(p, "launch", false);
        Dictionary<string, object?>? launchRes = null;
        if (launch)
        {
            if (avail && string.Equals(GetString(p, "mode"), "builder", StringComparison.OrdinalIgnoreCase))
            {
                dc!.StartCheckBuilder();
                launchRes = new() { ["status"] = "ok", ["via"] = "com", ["method"] = "StartCheckBuilder" };
            }
            else if (avail && string.Equals(GetString(p, "mode"), "validator", StringComparison.OrdinalIgnoreCase))
            {
                dc!.StartValidator();
                launchRes = new() { ["status"] = "ok", ["via"] = "com", ["method"] = "StartValidator" };
            }
            else
            {
                launchRes = RunSwCommandOnSta(null, "swCommands_DesignChecker", "", _boundPid);
            }
        }

        return new()
        {
            ["status"] = avail ? "ok" : "unavailable",
            ["available"] = avail,
            ["matched_addin_id"] = matchedId,
            ["check_result"] = checkResult,
            ["launch_result"] = launchRes,
            ["message"] = avail
                ? $"Design Checker available via '{matchedId}'."
                : $"Design Checker unavailable ({resolveErr}).",
        };
    }

    private Dictionary<string, object?> HandleSustainabilityProbe(ISldWorks swApp, IModelDoc2 doc, Dictionary<string, JsonElement> p)
    {
        ISustainabilityApp? sust = null;
        string? err = null;
        try { sust = doc.Extension.GetSustainability() as ISustainabilityApp; }
        catch (Exception ex) { err = ex.Message; }

        Dictionary<string, object?>? snapshot = null;
        if (sust is not null)
        {
            snapshot = new();
            try
            {
                ISustainabilityMaterial? mat = sust.GetSustainabilityMaterial();
                if (mat is not null)
                {
                    snapshot["material_class"] = mat.MaterialClass;
                    snapshot["material_name"] = mat.MaterialName;
                    snapshot["weight"] = mat.Weight;
                    snapshot["recycled_content"] = mat.RecycledContent;
                }
            }
            catch { }
            try
            {
                ISustainabilityEnvironmentalImpact? ei = sust.GetSustainabilityEnvironmentalImpact();
                if (ei is not null)
                {
                    snapshot["duration_of_use"] = ei.DurationOfUse;
                    snapshot["carbon_footprint"] = ei.GetCurrentCarbonFootPrint2();
                    snapshot["energy_consumption"] = ei.GetEnergyConsumption2();
                    snapshot["air_acidification"] = ei.GetAirAcidification2();
                    snapshot["water_eutrophication"] = ei.GetWaterEutrophication2();
                }
            }
            catch { }
        }

        bool launch = GetBool(p, "launch", false);
        Dictionary<string, object?>? launchRes = null;
        if (launch)
        {
            var match = AllSwCommands.Value.FirstOrDefault(c => c.Name.Contains("Sustain", StringComparison.OrdinalIgnoreCase));
            launchRes = match is not null
                ? RunSwCommandOnSta(match.CommandId, match.Name, "", _boundPid)
                : new() { ["status"] = "unavailable", ["message"] = "No Sustainability command found in swCommands_e." };
        }

        bool avail = sust is not null;
        return new()
        {
            ["status"] = avail ? "ok" : "unavailable",
            ["available"] = avail,
            ["snapshot"] = snapshot,
            ["launch_result"] = launchRes,
            ["message"] = avail
                ? "Sustainability COM object acquired."
                : $"Sustainability unavailable ({err ?? "GetSustainability() returned null; add-in not loaded or unlicensed"}).",
        };
    }

    // =========================================================================
    // Toolbox / COTS Hook
    // =========================================================================

    private static (bool Available, string Reason, Dictionary<string, object?> Details) ProbeToolboxInternal(ISldWorks swApp, IModelDoc2 doc)
    {
        string? tbFolder = null;
        try { tbFolder = swApp.GetUserPreferenceStringValue((int)swUserPreferenceStringValue_e.swHoleWizardToolBoxFolder); } catch { }
        bool folderExists = !string.IsNullOrWhiteSpace(tbFolder) && Directory.Exists(tbFolder);

        int tbType = (int)swToolBoxPartType_e.swNotAToolboxPart;
        try { tbType = doc.Extension.ToolboxPartType; } catch { }

        var (obj, matchedId, _) = ResolveAddinObject(swApp, Array.Empty<string>(), new[] { "toolbox" });
        bool addinLoaded = obj is not null;

        var details = new Dictionary<string, object?>
        {
            ["toolbox_folder"] = tbFolder,
            ["toolbox_folder_exists"] = folderExists,
            ["addin_loaded"] = addinLoaded,
            ["matched_addin_id"] = matchedId,
            ["active_doc_toolbox_part_type"] = tbType,
            ["active_doc_toolbox_part_type_name"] = Enum.IsDefined(typeof(swToolBoxPartType_e), tbType)
                ? ((swToolBoxPartType_e)tbType).ToString()
                : tbType.ToString(),
        };

        bool avail = addinLoaded || folderExists;
        string reason = addinLoaded
            ? $"Toolbox add-in loaded via '{matchedId}' (folder exists={folderExists})."
            : folderExists
                ? $"Toolbox folder found at '{tbFolder}', though add-in is not currently loaded."
                : "Toolbox add-in not loaded and configured folder does not exist.";
        return (avail, reason, details);
    }

    private static Dictionary<string, object?> HandleToolboxProbe(ISldWorks swApp, IModelDoc2 doc)
    {
        var (avail, reason, details) = ProbeToolboxInternal(swApp, doc);
        return new()
        {
            ["status"] = avail ? "ok" : "unavailable",
            ["available"] = avail,
            ["toolbox"] = details,
            ["message"] = reason,
        };
    }

    private static Dictionary<string, object?> HandleCotsInsertStep(ISldWorks swApp, IModelDoc2 doc, Dictionary<string, JsonElement> p)
    {
        string rawPath = GetString(p, "step_path") ?? GetString(p, "file_path")
            ?? throw new ArgumentException("Missing required string parameter 'step_path' (or 'file_path').");
        string fullStepPath = Path.GetFullPath(rawPath);
        if (!File.Exists(fullStepPath))
        {
            return new()
            {
                ["status"] = "blocked",
                ["step_path"] = fullStepPath,
                ["message"] = $"STEP file not found: '{fullStepPath}'.",
            };
        }

        bool insertIntoAsm = GetBool(p, "insert_into_assembly", doc is IAssemblyDoc);
        if (insertIntoAsm && doc is IAssemblyDoc asm)
        {
            double xM = GetDouble(p, "x_mm", 0.0) * MmToM;
            double yM = GetDouble(p, "y_mm", 0.0) * MmToM;
            double zM = GetDouble(p, "z_mm", 0.0) * MmToM;

            int err = asm.InsertImportedComponent(fullStepPath, xM, yM, zM, out object? compObj);
            IComponent2? comp = compObj as IComponent2;
            doc.ForceRebuild3(false);
            if (comp is null)
            {
                return new()
                {
                    ["status"] = "blocked",
                    ["via"] = "InsertImportedComponent",
                    ["step_path"] = fullStepPath,
                    ["error_code"] = err,
                    ["message"] = $"InsertImportedComponent failed for '{fullStepPath}' (error={err}).",
                };
            }

            return new()
            {
                ["status"] = "ok",
                ["via"] = "InsertImportedComponent",
                ["step_path"] = fullStepPath,
                ["component_name"] = comp.Name2,
                ["position_mm"] = new[] { xM * 1000.0, yM * 1000.0, zM * 1000.0 },
                ["error_code"] = err,
                ["message"] = $"Inserted COTS STEP '{fullStepPath}' into assembly as '{comp.Name2}'.",
            };
        }

        // Fallback / part-mode: real LoadFile4 import (mirrors import_step_component)
        int importErrs = 0;
        object? importData = swApp.GetImportFileData(fullStepPath);
        if (swApp.LoadFile4(fullStepPath, "", importData, ref importErrs) is not IModelDoc2 importedDoc)
        {
            return new()
            {
                ["status"] = "blocked",
                ["via"] = "LoadFile4",
                ["step_path"] = fullStepPath,
                ["import_errors"] = importErrs,
                ["message"] = $"swApp.LoadFile4 failed for '{fullStepPath}' (errors={importErrs}).",
            };
        }

        string importedTitle = importedDoc.GetTitle();
        int actErr = 0;
        swApp.ActivateDoc3(importedTitle, false, (int)swRebuildOnActivation_e.swUserDecision, ref actErr);
        importedDoc.ForceRebuild3(false);

        string? saveSldprtPath = GetString(p, "save_sldprt_path");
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

        return new()
        {
            ["status"] = "ok",
            ["via"] = "LoadFile4",
            ["title"] = importedTitle,
            ["step_path"] = fullStepPath,
            ["import_errors"] = importErrs,
            ["activate_errors"] = actErr,
            ["saved"] = saved,
            ["save_sldprt_path"] = savedFullPath,
            ["save_errors"] = saveErrs,
            ["save_warnings"] = saveWarns,
            ["message"] = $"Imported COTS STEP '{fullStepPath}' as '{importedTitle}'.",
        };
    }
}
