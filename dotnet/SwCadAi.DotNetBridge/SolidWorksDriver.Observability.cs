using System.Diagnostics;
using System.Text.Json;
using Microsoft.Win32;
using SolidWorks.Interop.sldworks;
using SolidWorks.Interop.swconst;

namespace SwCadAi.DotNetBridge;

public sealed partial class SolidWorksDriver
{
    private const int MaxVisibleTabs = 2;
    private readonly HashSet<string> _agentOpenedDocs = new(StringComparer.OrdinalIgnoreCase);

    private static readonly (double R, double G, double B, string Hex)[] LabelPalette =
    {
        (0.18, 0.50, 0.93, "#2E7FED"),
        (0.92, 0.34, 0.24, "#EB573D"),
        (0.16, 0.72, 0.45, "#29B873"),
        (0.95, 0.65, 0.14, "#F2A624"),
        (0.58, 0.33, 0.88, "#9454E0"),
        (0.10, 0.73, 0.80, "#1ABACC"),
        (0.91, 0.30, 0.58, "#E84D94"),
        (0.55, 0.71, 0.20, "#8CB533"),
        (0.95, 0.49, 0.20, "#F27D33"),
        (0.32, 0.44, 0.70, "#5270B3"),
    };

    public Dictionary<string, object?> ListDialogs(int? targetPid = null, string? captureDir = null)
    {
        var runningPids = DialogWatchdog.GetRunningSldWorksPids();
        var dialogs = _watchdog.ScanSolidWorksDialogs(
            autoDismiss: false,
            targetPid: targetPid ?? _boundPid,
            includeDetails: true,
            captureDir: captureDir);
        return new()
        {
            ["status"] = "ok",
            ["sldworks_running"] = runningPids.Count > 0,
            ["running_pids"] = runningPids,
            ["dialog_count"] = dialogs.Count,
            ["dialogs"] = dialogs,
            ["message"] = dialogs.Count == 0
                ? "No active SolidWorks modal/warning dialogs detected."
                : $"Detected {dialogs.Count} active SolidWorks dialog(s).",
        };
    }

    public DialogActionResult RespondDialog(
        long handle,
        int? controlId = null,
        string? buttonLabel = null,
        bool closeWindow = false,
        int? targetPid = null)
        => _watchdog.RespondToDialog(
            handle: handle,
            controlId: controlId,
            buttonLabel: buttonLabel,
            closeWindow: closeWindow,
            targetPid: targetPid ?? _boundPid);

    public Dictionary<string, object?> InspectAssemblyTree(int? targetPid = null)
        => _staQueue.Invoke(() => InspectAssemblyTreeOnSta(targetPid));

    public Dictionary<string, object?> InspectComponentFeatures(string? componentName = null, int? targetPid = null)
        => _staQueue.Invoke(() => InspectComponentFeaturesOnSta(componentName, targetPid));

    public Dictionary<string, object?> InspectSketchStatus(
        string? sketchName = null,
        string? componentName = null,
        int? targetPid = null)
        => _staQueue.Invoke(() => InspectSketchStatusOnSta(sketchName, componentName, targetPid));

    public Dictionary<string, object?> CaptureMateFocus(
        string mateName,
        string outputDir,
        int widthPx = 1280,
        int heightPx = 800,
        int? targetPid = null)
        => _staQueue.Invoke(() => CaptureMateFocusOnSta(mateName, outputDir, widthPx, heightPx, targetPid));

    public Dictionary<string, object?> CaptureLabeledOverview(
        string outputDir,
        IReadOnlyList<string> views,
        int widthPx = 1280,
        int heightPx = 800,
        bool applyDistinctColors = true,
        int? targetPid = null)
        => _staQueue.Invoke(() => CaptureLabeledOverviewOnSta(outputDir, views, widthPx, heightPx, applyDistinctColors, targetPid));

    public Dictionary<string, object?> ListInstalledAddins()
        => _staQueue.Invoke(ListInstalledAddinsOnSta);

    private static (int VisibleTabs, int LoadedRefs, List<Dictionary<string, object?>> Docs) CountOpenDocuments(ISldWorks swApp)
    {
        int visibleTabs = 0;
        int loadedRefs = 0;
        var list = new List<Dictionary<string, object?>>();
        if (swApp.GetDocuments() is object[] rawDocs)
        {
            foreach (object? item in rawDocs)
            {
                if (item is not IModelDoc2 d) continue;
                bool vis = false;
                try { vis = d.Visible; } catch { vis = false; }
                if (vis) visibleTabs++; else loadedRefs++;
                string title = "";
                string path = "";
                int dtype = 0;
                try { title = d.GetTitle() ?? ""; } catch { }
                try { path = d.GetPathName() ?? ""; } catch { }
                try { dtype = d.GetType(); } catch { }
                list.Add(new()
                {
                    ["title"] = title,
                    ["path"] = path,
                    ["doc_type"] = dtype,
                    ["visible"] = vis,
                });
            }
        }
        return (visibleTabs, loadedRefs, list);
    }

    private string? CheckVisibleTabCap(ISldWorks swApp, string? requestedPathOrTitle)
    {
        var (visibleTabs, _, docs) = CountOpenDocuments(swApp);
        if (visibleTabs < MaxVisibleTabs) return null;

        if (!string.IsNullOrWhiteSpace(requestedPathOrTitle))
        {
            string fullReq = requestedPathOrTitle.Trim();
            string stemReq = Path.GetFileNameWithoutExtension(fullReq);
            bool alreadyOpen = docs.Any(d =>
                string.Equals(d["path"]?.ToString(), fullReq, StringComparison.OrdinalIgnoreCase)
                || string.Equals(d["title"]?.ToString(), Path.GetFileName(fullReq), StringComparison.OrdinalIgnoreCase)
                || string.Equals(Path.GetFileNameWithoutExtension(d["title"]?.ToString() ?? ""), stemReq, StringComparison.OrdinalIgnoreCase));
            if (alreadyOpen) return null;
        }

        string openTitles = string.Join(", ", docs.Where(d => d["visible"] is true).Select(d => $"'{d["title"]}'"));
        return $"Visible open-tab cap reached ({visibleTabs}/{MaxVisibleTabs}: {openTitles}). Close a helper tab before opening another document.";
    }

    private static List<Dictionary<string, object?>> ExtractMateEntities(IFeature mateFeature)
    {
        var entities = new List<Dictionary<string, object?>>();
        if (mateFeature.GetSpecificFeature2() is not IMate2 mate)
        {
            return entities;
        }

        int count = 0;
        try { count = mate.GetMateEntityCount(); } catch { return entities; }

        for (int i = 0; i < count; i++)
        {
            try
            {
                if (mate.MateEntity(i) is not IMateEntity2 ent) continue;
                string compName = "";
                try { compName = ent.ReferenceComponent?.Name2 ?? ""; } catch { }

                int refTypeCode = 0;
                string refTypeName = "UNKNOWN";
                try
                {
                    refTypeCode = ent.ReferenceType;
                    refTypeName = Enum.GetName(typeof(swMateEntity2ReferenceType_e), refTypeCode) ?? $"type_{refTypeCode}";
                }
                catch { }

                double[]? pointMm = null;
                double[]? vector = null;
                double? radius1Mm = null;
                double? radius2Mm = null;
                try
                {
                    if (ent.EntityParams is double[] ep && ep.Length >= 6)
                    {
                        pointMm = new[] { Math.Round(ep[0] * 1000.0, 4), Math.Round(ep[1] * 1000.0, 4), Math.Round(ep[2] * 1000.0, 4) };
                        vector = new[] { Math.Round(ep[3], 6), Math.Round(ep[4], 6), Math.Round(ep[5], 6) };
                        if (ep.Length >= 7 && Math.Abs(ep[6]) > 1e-12) radius1Mm = Math.Round(ep[6] * 1000.0, 4);
                        if (ep.Length >= 8 && Math.Abs(ep[7]) > 1e-12) radius2Mm = Math.Round(ep[7] * 1000.0, 4);
                    }
                }
                catch { }

                entities.Add(new()
                {
                    ["index"] = i,
                    ["component_name"] = compName,
                    ["reference_type_code"] = refTypeCode,
                    ["reference_type"] = refTypeName,
                    ["point_mm"] = pointMm,
                    ["vector"] = vector,
                    ["radius1_mm"] = radius1Mm,
                    ["radius2_mm"] = radius2Mm,
                });
            }
            catch
            {
                // Keep partial entity extraction resilient
            }
        }
        return entities;
    }

    private static List<Dictionary<string, object?>> ExtractFeatureDisplayDimensions(IFeature feat)
    {
        var dims = new List<Dictionary<string, object?>>();
        try
        {
            IDisplayDimension? dd = feat.GetFirstDisplayDimension() as IDisplayDimension;
            int guard = 0;
            while (dd is not null && guard++ < 64)
            {
                try
                {
                    if (dd.GetDimension2(0) is IDimension dim)
                    {
                        double? val = null;
                        try
                        {
                            if (dim.GetSystemValue3((int)swInConfigurationOpts_e.swThisConfiguration, null) is double[] vals && vals.Length > 0)
                            {
                                val = vals[0];
                            }
                        }
                        catch { }

                        int dimType = 0;
                        try { dimType = dd.Type2; } catch { }
                        bool isAngular = dimType == (int)swDimensionType_e.swAngularDimension;
                        double? displayVal = val.HasValue
                            ? Math.Round(isAngular ? val.Value * (180.0 / Math.PI) : val.Value * 1000.0, 4)
                            : null;

                        dims.Add(new()
                        {
                            ["name"] = dim.FullName ?? dim.Name ?? "",
                            ["unit"] = isAngular ? "deg" : "mm",
                            ["value"] = displayVal,
                        });
                    }
                }
                catch { }
                dd = feat.GetNextDisplayDimension(dd) as IDisplayDimension;
            }
        }
        catch { }
        return dims;
    }

    private static bool IsFeatureSuppressedSafe(IFeature feat)
    {
        try
        {
            if (feat.IsSuppressed2((int)swInConfigurationOpts_e.swThisConfiguration, null) is bool[] flags && flags.Length > 0)
            {
                return flags[0];
            }
        }
        catch { }
        try { return feat.IsSuppressed(); } catch { return false; }
    }

    private Dictionary<string, object?> InspectAssemblyTreeOnSta(int? targetPid)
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

        if (swApp.ActiveDoc is not IModelDoc2 doc || doc.GetType() != (int)swDocumentTypes_e.swDocASSEMBLY || doc is not IAssemblyDoc asm)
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
                ["message"] = "Active document is not an ASSEMBLY.",
            };
        }

        try
        {
            var (visibleTabs, loadedRefs, _) = CountOpenDocuments(swApp);
            var nodes = new List<Dictionary<string, object?>>();
            if (asm.GetComponents(true) is Array topComps)
            {
                foreach (object? item in topComps)
                {
                    if (item is IComponent2 c)
                    {
                        nodes.Add(BuildComponentTreeNode(c, depth: 0));
                    }
                }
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
                ["path_name"] = doc.GetPathName(),
                ["visible_tab_count"] = visibleTabs,
                ["loaded_ref_doc_count"] = loadedRefs,
                ["root_component_count"] = nodes.Count,
                ["tree"] = nodes,
                ["dialogs_detected"] = dialogs,
                ["message"] = $"Inspected assembly tree for '{doc.GetTitle()}': {nodes.Count} top-level component(s).",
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
                ["message"] = $"Assembly tree inspection blocked: {ex.Message}",
            };
        }
    }

    private static Dictionary<string, object?> BuildComponentTreeNode(IComponent2 c, int depth)
    {
        var (mat16, posMm, rot3x3) = ExtractTransformInfo(c);
        int suppCode = 0;
        try { suppCode = c.GetSuppression2(); } catch { }
        bool isSuppressed = false;
        try { isSuppressed = c.IsSuppressed(); } catch { }
        bool isFixed = false;
        try { isFixed = c.IsFixed(); } catch { }
        bool isHidden = false;
        try { isHidden = c.Visible == (int)swComponentVisibilityState_e.swComponentHidden; } catch { }
        string solving = "rigid";
        try
        {
            solving = c.Solving == (int)swComponentSolvingOption_e.swComponentFlexibleSolving ? "flexible" : "rigid";
        }
        catch { }

        string docPath = "";
        string docType = "UNKNOWN";
        string? material = null;
        string? configName = null;
        try { docPath = c.GetPathName() ?? ""; } catch { }
        try { configName = c.ReferencedConfiguration; } catch { }

        IModelDoc2? cDoc = null;
        try { cDoc = c.GetModelDoc2() as IModelDoc2; } catch { }
        if (cDoc is not null)
        {
            docType = cDoc.GetType() switch
            {
                (int)swDocumentTypes_e.swDocPART => "PART",
                (int)swDocumentTypes_e.swDocASSEMBLY => "ASSEMBLY",
                (int)swDocumentTypes_e.swDocDRAWING => "DRAWING",
                _ => "UNKNOWN",
            };
            if (cDoc is IPartDoc pDoc)
            {
                try
                {
                    string mat = pDoc.GetMaterialPropertyName2(configName ?? "", out string _);
                    if (!string.IsNullOrWhiteSpace(mat)) material = mat;
                }
                catch { }
            }
        }
        else if (!string.IsNullOrWhiteSpace(docPath))
        {
            string ext = Path.GetExtension(docPath).ToLowerInvariant();
            docType = ext switch
            {
                ".sldprt" => "PART",
                ".sldasm" => "ASSEMBLY",
                _ => "UNKNOWN",
            };
        }

        double[]? bboxMinMm = null;
        double[]? bboxMaxMm = null;
        try
        {
            if (c.GetBox(false, false) is double[] box && box.Length >= 6)
            {
                bboxMinMm = new[] { Math.Round(box[0] * 1000.0, 3), Math.Round(box[1] * 1000.0, 3), Math.Round(box[2] * 1000.0, 3) };
                bboxMaxMm = new[] { Math.Round(box[3] * 1000.0, 3), Math.Round(box[4] * 1000.0, 3), Math.Round(box[5] * 1000.0, 3) };
            }
        }
        catch { }

        var children = new List<Dictionary<string, object?>>();
        if (depth < 8)
        {
            try
            {
                if (c.GetChildren() is object[] childArr)
                {
                    foreach (object? ch in childArr)
                    {
                        if (ch is IComponent2 childComp)
                        {
                            children.Add(BuildComponentTreeNode(childComp, depth + 1));
                        }
                    }
                }
            }
            catch { }
        }

        return new()
        {
            ["name"] = c.Name2,
            ["doc_type"] = docType,
            ["path"] = string.IsNullOrWhiteSpace(docPath) ? null : docPath,
            ["configuration"] = configName,
            ["material"] = material,
            ["suppressed"] = isSuppressed,
            ["suppression_state"] = Enum.GetName(typeof(swComponentSuppressionState_e), suppCode) ?? suppCode.ToString(),
            ["fixed"] = isFixed,
            ["hidden"] = isHidden,
            ["solving"] = solving,
            ["position_mm"] = posMm,
            ["rotation_matrix"] = rot3x3,
            ["transform_matrix"] = mat16,
            ["bbox_min_mm"] = bboxMinMm,
            ["bbox_max_mm"] = bboxMaxMm,
            ["children"] = children,
        };
    }

    private Dictionary<string, object?> InspectComponentFeaturesOnSta(string? componentName, int? targetPid)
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
                ["dialogs_detected"] = dialogs,
                ["multiple_windows"] = multipleWin,
                ["message"] = errMsg,
            };
        }

        if (swApp.ActiveDoc is not IModelDoc2 activeDoc)
        {
            return new()
            {
                ["status"] = "blocked",
                ["sldworks_running"] = true,
                ["connected"] = true,
                ["dialogs_detected"] = dialogs,
                ["message"] = "No active SolidWorks document open.",
            };
        }

        IModelDoc2 targetDoc = activeDoc;
        string? resolvedComp = null;
        if (!string.IsNullOrWhiteSpace(componentName))
        {
            if (activeDoc is not IAssemblyDoc asm)
            {
                return new()
                {
                    ["status"] = "blocked",
                    ["sldworks_running"] = true,
                    ["connected"] = true,
                    ["dialogs_detected"] = dialogs,
                    ["message"] = "component_name requires the active document to be an ASSEMBLY.",
                };
            }
            IComponent2? comp = FindComponentByName(asm, componentName);
            if (comp is null)
            {
                return new()
                {
                    ["status"] = "blocked",
                    ["sldworks_running"] = true,
                    ["connected"] = true,
                    ["dialogs_detected"] = dialogs,
                    ["message"] = $"Component '{componentName}' not found in '{activeDoc.GetTitle()}'.",
                };
            }
            if (comp.GetModelDoc2() is not IModelDoc2 compDoc)
            {
                return new()
                {
                    ["status"] = "blocked",
                    ["sldworks_running"] = true,
                    ["connected"] = true,
                    ["dialogs_detected"] = dialogs,
                    ["message"] = $"Component '{componentName}' is suppressed or lightweight (GetModelDoc2 returned null).",
                };
            }
            targetDoc = compDoc;
            resolvedComp = comp.Name2;
        }

        try
        {
            var features = new List<Dictionary<string, object?>>();
            IFeature? feat = targetDoc.FirstFeature() as IFeature;
            int guard = 0;
            while (feat is not null && guard++ < 1000)
            {
                string ftype = "";
                try { ftype = feat.GetTypeName2() ?? ""; } catch { }
                int err = 0;
                bool isWarn = false;
                try { err = feat.GetErrorCode2(out isWarn); } catch { }

                var parents = new List<string>();
                try
                {
                    if (feat.GetParents() is object[] pArr)
                    {
                        foreach (object? po in pArr)
                        {
                            if (po is IFeature pf && !string.IsNullOrWhiteSpace(pf.Name)) parents.Add(pf.Name);
                        }
                    }
                }
                catch { }

                var children = new List<string>();
                try
                {
                    if (feat.GetChildren() is object[] cArr)
                    {
                        foreach (object? co in cArr)
                        {
                            if (co is IFeature cf && !string.IsNullOrWhiteSpace(cf.Name)) children.Add(cf.Name);
                        }
                    }
                }
                catch { }

                features.Add(new()
                {
                    ["name"] = feat.Name,
                    ["type_name"] = ftype,
                    ["suppressed"] = IsFeatureSuppressedSafe(feat),
                    ["error_code"] = err,
                    ["is_warning"] = isWarn,
                    ["parents"] = parents,
                    ["children"] = children,
                    ["dimensions"] = ExtractFeatureDisplayDimensions(feat),
                });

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
                ["title"] = targetDoc.GetTitle(),
                ["component_name"] = resolvedComp,
                ["feature_count"] = features.Count,
                ["features"] = features,
                ["dialogs_detected"] = dialogs,
                ["message"] = $"Inspected {features.Count} feature(s) in '{targetDoc.GetTitle()}'.",
            };
        }
        catch (Exception ex)
        {
            return new()
            {
                ["status"] = "blocked",
                ["sldworks_running"] = true,
                ["connected"] = true,
                ["dialogs_detected"] = dialogs,
                ["message"] = $"Feature tree inspection blocked: {ex.Message}",
            };
        }
    }

    private Dictionary<string, object?> InspectSketchStatusOnSta(string? sketchName, string? componentName, int? targetPid)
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
                ["multiple_windows"] = multipleWin,
                ["dialogs_detected"] = dialogs,
                ["message"] = errMsg,
            };
        }

        if (swApp.ActiveDoc is not IModelDoc2 activeDoc)
        {
            return new()
            {
                ["status"] = "blocked",
                ["sldworks_running"] = true,
                ["connected"] = true,
                ["dialogs_detected"] = dialogs,
                ["message"] = "No active SolidWorks document open.",
            };
        }

        IModelDoc2 targetDoc = activeDoc;
        if (!string.IsNullOrWhiteSpace(componentName))
        {
            if (activeDoc is not IAssemblyDoc asm)
            {
                return new() { ["status"] = "blocked", ["dialogs_detected"] = dialogs, ["message"] = "component_name requires an ASSEMBLY." };
            }
            var comp = FindComponentByName(asm, componentName);
            if (comp?.GetModelDoc2() is not IModelDoc2 compDoc)
            {
                return new() { ["status"] = "blocked", ["dialogs_detected"] = dialogs, ["message"] = $"Component '{componentName}' unavailable or suppressed." };
            }
            targetDoc = compDoc;
        }

        try
        {
            ISketch? sketch = null;
            IFeature? sketchFeat = null;
            string resolvedName = "";

            if (string.IsNullOrWhiteSpace(sketchName))
            {
                sketch = targetDoc.SketchManager?.ActiveSketch;
                if (sketch is IFeature activeFeat)
                {
                    sketchFeat = activeFeat;
                    resolvedName = activeFeat.Name;
                }
                if (sketch is null)
                {
                    // Fallback: return summary status of all sketches in the document
                    var sketches = new List<Dictionary<string, object?>>();
                    IFeature? f = targetDoc.FirstFeature() as IFeature;
                    while (f is not null)
                    {
                        string t = f.GetTypeName2() ?? "";
                        if (t is "ProfileFeature" or "3DProfileFeature" && f.GetSpecificFeature2() is ISketch s)
                        {
                            int st = s.GetConstrainedStatus();
                            sketches.Add(new()
                            {
                                ["name"] = f.Name,
                                ["type"] = t,
                                ["constrained_status_code"] = st,
                                ["constrained_status"] = Enum.GetName(typeof(swConstrainedStatus_e), st) ?? st.ToString(),
                                ["segment_count"] = s.GetSketchSegmentCount(),
                            });
                        }
                        f = f.GetNextFeature() as IFeature;
                    }
                    return new()
                    {
                        ["status"] = "ok",
                        ["sldworks_running"] = true,
                        ["connected"] = true,
                        ["bound_pid"] = _boundPid,
                        ["title"] = targetDoc.GetTitle(),
                        ["active_sketch"] = false,
                        ["sketches"] = sketches,
                        ["dialogs_detected"] = dialogs,
                        ["message"] = $"No active sketch; summarized {sketches.Count} sketch(es) in '{targetDoc.GetTitle()}'.",
                    };
                }
            }
            else
            {
                IFeature? f = targetDoc.FirstFeature() as IFeature;
                while (f is not null)
                {
                    if (f.Name.Equals(sketchName, StringComparison.OrdinalIgnoreCase) && f.GetSpecificFeature2() is ISketch s)
                    {
                        sketch = s;
                        sketchFeat = f;
                        resolvedName = f.Name;
                        break;
                    }
                    f = f.GetNextFeature() as IFeature;
                }
                if (sketch is null)
                {
                    return new()
                    {
                        ["status"] = "blocked",
                        ["sldworks_running"] = true,
                        ["connected"] = true,
                        ["dialogs_detected"] = dialogs,
                        ["message"] = $"Sketch '{sketchName}' not found in '{targetDoc.GetTitle()}'.",
                    };
                }
            }

            int statusCode = sketch.GetConstrainedStatus();
            string statusLabel = Enum.GetName(typeof(swConstrainedStatus_e), statusCode) ?? statusCode.ToString();

            var underdefinedPoints = new List<Dictionary<string, object?>>();
            int totalPoints = 0;
            try
            {
                if (sketch.GetSketchPoints2() is object[] pts)
                {
                    totalPoints = pts.Length;
                    foreach (object? po in pts)
                    {
                        if (po is not ISketchPoint pt) continue;
                        int ptStatus = 0;
                        try { ptStatus = pt.Status; } catch { }
                        if (ptStatus != (int)swConstrainedStatus_e.swFullyConstrained)
                        {
                            underdefinedPoints.Add(new()
                            {
                                ["x_mm"] = Math.Round(pt.X * 1000.0, 4),
                                ["y_mm"] = Math.Round(pt.Y * 1000.0, 4),
                                ["z_mm"] = Math.Round(pt.Z * 1000.0, 4),
                                ["status_code"] = ptStatus,
                                ["status"] = Enum.GetName(typeof(swConstrainedStatus_e), ptStatus) ?? ptStatus.ToString(),
                            });
                        }
                    }
                }
            }
            catch { }

            var segments = new List<Dictionary<string, object?>>();
            try
            {
                if (sketch.GetSketchSegments() is object[] segs)
                {
                    foreach (object? so in segs)
                    {
                        if (so is not ISketchSegment seg) continue;
                        int segType = 0;
                        try { segType = seg.GetType(); } catch { }
                        segments.Add(new()
                        {
                            ["name"] = seg.GetName(),
                            ["type"] = Enum.GetName(typeof(swSketchSegments_e), segType) ?? segType.ToString(),
                            ["construction"] = seg.ConstructionGeometry,
                        });
                    }
                }
            }
            catch { }

            var relations = new List<string>();
            try
            {
                if (sketch.RelationManager?.GetRelations((int)swSketchRelationFilterTypes_e.swAll) is object[] rels)
                {
                    foreach (object? ro in rels)
                    {
                        if (ro is ISketchRelation rel)
                        {
                            int rt = rel.GetRelationType();
                            relations.Add(Enum.GetName(typeof(swSketchRelationType_e), rt) ?? rt.ToString());
                        }
                    }
                }
            }
            catch { }

            var dims = sketchFeat is not null ? ExtractFeatureDisplayDimensions(sketchFeat) : new();

            return new()
            {
                ["status"] = "ok",
                ["sldworks_running"] = true,
                ["connected"] = true,
                ["bound_pid"] = _boundPid,
                ["title"] = targetDoc.GetTitle(),
                ["sketch_name"] = resolvedName,
                ["constrained_status_code"] = statusCode,
                ["constrained_status"] = statusLabel,
                ["is_fully_defined"] = statusCode == (int)swConstrainedStatus_e.swFullyConstrained,
                ["segment_count"] = segments.Count,
                ["point_count"] = totalPoints,
                ["unconstrained_point_count"] = underdefinedPoints.Count,
                ["unconstrained_points"] = underdefinedPoints,
                ["relation_count"] = relations.Count,
                ["relations"] = relations,
                ["dimensions"] = dims,
                ["segments"] = segments,
                ["dialogs_detected"] = dialogs,
                ["message"] = $"Sketch '{resolvedName}': {statusLabel} ({segments.Count} segs, {underdefinedPoints.Count} unconstrained pt(s), {relations.Count} rels, {dims.Count} dims).",
            };
        }
        catch (Exception ex)
        {
            return new()
            {
                ["status"] = "blocked",
                ["sldworks_running"] = true,
                ["connected"] = true,
                ["dialogs_detected"] = dialogs,
                ["message"] = $"Sketch inspection blocked: {ex.Message}",
            };
        }
    }

    private Dictionary<string, object?> CaptureMateFocusOnSta(
        string mateName,
        string outputDir,
        int widthPx,
        int heightPx,
        int? targetPid)
    {
        var runningPids = DialogWatchdog.GetRunningSldWorksPids();
        var dialogs = _watchdog.ScanSolidWorksDialogs(autoDismiss: false, targetPid: targetPid ?? _boundPid);

        var (swApp, connStatus, multipleWin, errMsg) = ResolveBoundSolidWorksOnSta(targetPid, allowSpawn: false);
        if (swApp is null)
        {
            return new()
            {
                ["status"] = connStatus,
                ["sldworks_running"] = runningPids.Count > 0,
                ["connected"] = false,
                ["multiple_windows"] = multipleWin,
                ["dialogs_detected"] = dialogs,
                ["message"] = errMsg,
            };
        }

        if (swApp.ActiveDoc is not IModelDoc2 doc || doc.GetType() != (int)swDocumentTypes_e.swDocASSEMBLY || doc is not IAssemblyDoc asm)
        {
            return new()
            {
                ["status"] = "blocked",
                ["sldworks_running"] = true,
                ["connected"] = true,
                ["dialogs_detected"] = dialogs,
                ["message"] = "capture_mate_focus requires an active ASSEMBLY.",
            };
        }

        IFeature? targetMateFeat = FindMateFeatureByName(doc, mateName);
        if (targetMateFeat is null)
        {
            return new()
            {
                ["status"] = "blocked",
                ["sldworks_running"] = true,
                ["connected"] = true,
                ["dialogs_detected"] = dialogs,
                ["message"] = $"Mate '{mateName}' not found in '{doc.GetTitle()}'.",
            };
        }

        string fullOut = Path.GetFullPath(outputDir);
        Directory.CreateDirectory(fullOut);

        var entities = ExtractMateEntities(targetMateFeat);
        var involvedComps = entities
            .Select(e => e["component_name"]?.ToString() ?? "")
            .Where(s => !string.IsNullOrWhiteSpace(s))
            .Distinct(StringComparer.OrdinalIgnoreCase)
            .ToHashSet(StringComparer.OrdinalIgnoreCase);

        var savedVisibility = new List<(IComponent2 Comp, int PrevVis)>();
        var viewsCaptured = new List<Dictionary<string, object?>>();
        string safeMate = string.Join("_", mateName.Split(Path.GetInvalidFileNameChars()));

        try
        {
            // 1. Save visibility of all components & isolate only the mated pair
            if (asm.GetComponents(false) is Array allComps)
            {
                foreach (object? item in allComps)
                {
                    if (item is not IComponent2 c) continue;
                    int prev = (int)swComponentVisibilityState_e.swComponentVisible;
                    try { prev = c.Visible; } catch { }
                    savedVisibility.Add((c, prev));
                    if (involvedComps.Count > 0 && !involvedComps.Contains(c.Name2))
                    {
                        try { c.Visible = (int)swComponentVisibilityState_e.swComponentHidden; } catch { }
                    }
                }
            }

            // 2. Highlight mate entities via SelectionManager
            doc.ClearSelection2(true);
            if (targetMateFeat.GetSpecificFeature2() is IMate2 mate && doc.SelectionManager is ISelectionMgr selMgr)
            {
                int entCount = mate.GetMateEntityCount();
                for (int i = 0; i < entCount; i++)
                {
                    try
                    {
                        if (mate.MateEntity(i) is IMateEntity2 me && me.Reference is IEntity ent)
                        {
                            SelectData sd = selMgr.CreateSelectData();
                            sd.Mark = 0;
                            ent.Select4(i > 0, sd);
                        }
                    }
                    catch { }
                }
            }

            // 3. Capture isolated isometric + front + top shots
            string[] focusViews = { "isometric", "front", "top" };
            foreach (string v in focusViews)
            {
                string file = Path.Combine(fullOut, $"mate_{safeMate}_{v}.bmp");
                if (SaveStandardViewBmp(doc, v, file, widthPx, heightPx))
                {
                    viewsCaptured.Add(new()
                    {
                        ["view_name"] = v,
                        ["image_path"] = file,
                        ["format"] = "bmp",
                        ["width_px"] = widthPx,
                        ["height_px"] = heightPx,
                    });
                }
            }

            return new()
            {
                ["status"] = "ok",
                ["sldworks_running"] = true,
                ["connected"] = true,
                ["bound_pid"] = _boundPid,
                ["mate_name"] = targetMateFeat.Name,
                ["mate_type"] = targetMateFeat.GetTypeName2(),
                ["involved_components"] = involvedComps.ToList(),
                ["entities"] = entities,
                ["captured_views"] = viewsCaptured,
                ["dialogs_detected"] = dialogs,
                ["message"] = $"Captured {viewsCaptured.Count} isolated focus view(s) for mate '{targetMateFeat.Name}'.",
            };
        }
        catch (Exception ex)
        {
            return new()
            {
                ["status"] = "blocked",
                ["sldworks_running"] = true,
                ["connected"] = true,
                ["dialogs_detected"] = dialogs,
                ["message"] = $"capture_mate_focus failed: {ex.Message}",
            };
        }
        finally
        {
            doc.ClearSelection2(true);
            foreach (var (comp, prevVis) in savedVisibility)
            {
                try { comp.Visible = prevVis; } catch { }
            }
            try { doc.GraphicsRedraw2(); } catch { }
        }
    }

    private Dictionary<string, object?> CaptureLabeledOverviewOnSta(
        string outputDir,
        IReadOnlyList<string> views,
        int widthPx,
        int heightPx,
        bool applyDistinctColors,
        int? targetPid)
    {
        var runningPids = DialogWatchdog.GetRunningSldWorksPids();
        var dialogs = _watchdog.ScanSolidWorksDialogs(autoDismiss: false, targetPid: targetPid ?? _boundPid);

        var (swApp, connStatus, multipleWin, errMsg) = ResolveBoundSolidWorksOnSta(targetPid, allowSpawn: false);
        if (swApp is null)
        {
            return new()
            {
                ["status"] = connStatus,
                ["sldworks_running"] = runningPids.Count > 0,
                ["connected"] = false,
                ["multiple_windows"] = multipleWin,
                ["dialogs_detected"] = dialogs,
                ["message"] = errMsg,
            };
        }

        if (swApp.ActiveDoc is not IModelDoc2 doc || doc.GetType() != (int)swDocumentTypes_e.swDocASSEMBLY || doc is not IAssemblyDoc asm)
        {
            return new()
            {
                ["status"] = "blocked",
                ["sldworks_running"] = true,
                ["connected"] = true,
                ["dialogs_detected"] = dialogs,
                ["message"] = "capture_labeled_overview requires an active ASSEMBLY.",
            };
        }

        string fullOut = Path.GetFullPath(outputDir);
        Directory.CreateDirectory(fullOut);

        var savedColors = new List<(IComponent2 Comp, object PrevMat)>();
        var legend = new List<Dictionary<string, object?>>();
        var captured = new List<Dictionary<string, object?>>();

        try
        {
            if (asm.GetComponents(true) is Array comps)
            {
                int idx = 0;
                foreach (object? item in comps)
                {
                    if (item is not IComponent2 c) continue;
                    bool supp = false;
                    try { supp = c.IsSuppressed(); } catch { }
                    if (supp) continue;

                    var pal = LabelPalette[idx % LabelPalette.Length];
                    idx++;

                    if (applyDistinctColors)
                    {
                        try
                        {
                            object? prev = c.MaterialPropertyValues;
                            if (prev is double[])
                            {
                                savedColors.Add((c, prev));
                                c.MaterialPropertyValues = new[] { pal.R, pal.G, pal.B, 1.0, 1.0, 0.3, 0.3, 0.0, 0.0 };
                            }
                        }
                        catch { }
                    }

                    var (_, posMm, _) = ExtractTransformInfo(c);
                    legend.Add(new()
                    {
                        ["index"] = idx,
                        ["component_name"] = c.Name2,
                        ["color_hex"] = pal.Hex,
                        ["position_mm"] = posMm,
                    });
                }
            }

            string stem = Path.GetFileNameWithoutExtension(doc.GetTitle());
            foreach (string v in views)
            {
                string file = Path.Combine(fullOut, $"{stem}_labeled_{v.Trim().ToLowerInvariant()}.bmp");
                if (SaveStandardViewBmp(doc, v, file, widthPx, heightPx))
                {
                    captured.Add(new()
                    {
                        ["view_name"] = v.Trim().ToLowerInvariant(),
                        ["image_path"] = file,
                        ["format"] = "bmp",
                        ["width_px"] = widthPx,
                        ["height_px"] = heightPx,
                    });
                }
            }

            return new()
            {
                ["status"] = "ok",
                ["sldworks_running"] = true,
                ["connected"] = true,
                ["bound_pid"] = _boundPid,
                ["title"] = doc.GetTitle(),
                ["captured_views"] = captured,
                ["color_legend"] = legend,
                ["colors_applied"] = savedColors.Count > 0,
                ["dialogs_detected"] = dialogs,
                ["message"] = $"Captured {captured.Count} labeled view(s) with {legend.Count} component legend entry(ies).",
            };
        }
        catch (Exception ex)
        {
            return new()
            {
                ["status"] = "blocked",
                ["sldworks_running"] = true,
                ["connected"] = true,
                ["dialogs_detected"] = dialogs,
                ["message"] = $"capture_labeled_overview failed: {ex.Message}",
            };
        }
        finally
        {
            foreach (var (comp, prev) in savedColors)
            {
                try { comp.MaterialPropertyValues = prev; } catch { }
            }
            try { doc.GraphicsRedraw2(); } catch { }
        }
    }

    private Dictionary<string, object?> ListInstalledAddinsOnSta()
    {
        var addins = new List<Dictionary<string, object?>>();
        var startupGuids = new HashSet<string>(StringComparer.OrdinalIgnoreCase);

        try
        {
            using var hkcuStartup = Registry.CurrentUser.OpenSubKey(@"SOFTWARE\SolidWorks\AddInsStartup");
            if (hkcuStartup is not null)
            {
                foreach (string sub in hkcuStartup.GetSubKeyNames())
                {
                    using var k = hkcuStartup.OpenSubKey(sub);
                    object? val = k?.GetValue(null);
                    if (val is int iv && iv == 1) startupGuids.Add(sub);
                }
            }
        }
        catch { }

        try
        {
            using var hklmAddins = Registry.LocalMachine.OpenSubKey(@"SOFTWARE\SolidWorks\AddIns");
            if (hklmAddins is not null)
            {
                foreach (string guid in hklmAddins.GetSubKeyNames().OrderBy(g => g, StringComparer.OrdinalIgnoreCase))
                {
                    using var k = hklmAddins.OpenSubKey(guid);
                    string title = k?.GetValue("Title")?.ToString() ?? "";
                    string desc = k?.GetValue("Description")?.ToString() ?? "";
                    if (string.IsNullOrWhiteSpace(title) && string.IsNullOrWhiteSpace(desc)) continue;
                    addins.Add(new()
                    {
                        ["guid"] = guid,
                        ["title"] = title,
                        ["description"] = desc,
                        ["startup_enabled"] = startupGuids.Contains(guid),
                    });
                }
            }
        }
        catch { }

        string? swRevision = null;
        if (_boundApp is not null)
        {
            try { swRevision = _boundApp.RevisionNumber(); } catch { }
        }

        return new()
        {
            ["status"] = "ok",
            ["sw_revision"] = swRevision,
            ["addin_count"] = addins.Count,
            ["addins"] = addins,
            ["message"] = $"Discovered {addins.Count} installed SolidWorks add-in(s).",
        };
    }

    private static IComponent2? FindComponentByName(IAssemblyDoc asm, string name)
    {
        if (asm.GetComponents(false) is not Array comps) return null;
        foreach (object? item in comps)
        {
            if (item is IComponent2 c && (c.Name2.Equals(name, StringComparison.OrdinalIgnoreCase)
                || c.Name2.EndsWith($"/{name}", StringComparison.OrdinalIgnoreCase)))
            {
                return c;
            }
        }
        return null;
    }

    private static IFeature? FindMateFeatureByName(IModelDoc2 doc, string mateName)
    {
        IFeature? feat = doc.FirstFeature() as IFeature;
        while (feat is not null)
        {
            if (string.Equals(feat.GetTypeName2(), "MateGroup", StringComparison.Ordinal))
            {
                IFeature? sub = feat.GetFirstSubFeature() as IFeature;
                while (sub is not null)
                {
                    if (sub.Name.Equals(mateName, StringComparison.OrdinalIgnoreCase))
                    {
                        return sub;
                    }
                    sub = sub.GetNextSubFeature() as IFeature;
                }
            }
            feat = feat.GetNextFeature() as IFeature;
        }
        return null;
    }

    private static bool SaveStandardViewBmp(IModelDoc2 doc, string viewName, string bmpPath, int widthPx, int heightPx)
    {
        string key = viewName.Trim().ToLowerInvariant();
        if (!ViewIds.TryGetValue(key, out int vid))
        {
            throw new ArgumentException($"Unsupported view '{viewName}'.");
        }
        doc.ShowNamedView2("", vid);
        doc.ViewZoomtofit2();
        doc.GraphicsRedraw2();
        bool saved = doc.SaveBMP(bmpPath, widthPx, heightPx);
        return saved && File.Exists(bmpPath);
    }
}
