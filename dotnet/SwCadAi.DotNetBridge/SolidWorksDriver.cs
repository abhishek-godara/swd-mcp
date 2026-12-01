using System.Diagnostics;
using System.Runtime.InteropServices;
using System.Text.Json;
using System.Text.Json.Serialization;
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
    [property: JsonPropertyName("rollback_on_error")] bool RollbackOnError = true);

public sealed record BridgeExecutionResponse(
    [property: JsonPropertyName("status")] string Status,
    [property: JsonPropertyName("action")] string Action,
    [property: JsonPropertyName("sldworks_running")] bool SldWorksRunning,
    [property: JsonPropertyName("connected")] bool Connected,
    [property: JsonPropertyName("data")] Dictionary<string, object?> Data,
    [property: JsonPropertyName("whats_wrong_before")] int? WhatsWrongBefore,
    [property: JsonPropertyName("whats_wrong_after")] int? WhatsWrongAfter,
    [property: JsonPropertyName("new_whats_wrong_items")] List<WhatsWrongItemDto> NewWhatsWrongItems,
    [property: JsonPropertyName("rolled_back")] bool RolledBack,
    [property: JsonPropertyName("dialogs_detected")] IReadOnlyList<DialogEvent> DialogsDetected,
    [property: JsonPropertyName("message")] string Message);

/// <summary>
/// Early-bound SolidWorks COM automation driver running inside an STA apartment with IOleMessageFilter.
/// </summary>
public sealed class SolidWorksDriver : IDisposable
{
    private const double MmToM = 1.0 / 1000.0;
    private readonly DialogWatchdog _watchdog = new();
    private readonly BlockingWorkQueue _staQueue = new();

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

    public BridgeExecutionResponse Execute(BridgeExecutionRequest req)
        => _staQueue.Invoke(() => ExecuteOnSta(req));

    public Dictionary<string, object?> InspectActive()
        => _staQueue.Invoke(InspectActiveOnSta);

    public Dictionary<string, object?> InspectAssemblyMates()
        => _staQueue.Invoke(InspectAssemblyMatesOnSta);

    public Dictionary<string, object?> CaptureVisual(string outputDir, IReadOnlyList<string> views, int widthPx, int heightPx, double densityKgM3)
        => _staQueue.Invoke(() => CaptureVisualOnSta(outputDir, views, widthPx, heightPx, densityKgM3));

    private static ISldWorks? AttachRunningSolidWorks()
    {
        if (!IsSldWorksRunning())
        {
            return null;
        }
        try
        {
            int hrClsid = CLSIDFromProgID("SldWorks.Application", out Guid clsid);
            if (hrClsid == 0)
            {
                int hrActive = GetActiveObject(ref clsid, IntPtr.Zero, out object activeObj);
                if (hrActive == 0 && activeObj is ISldWorks swActive)
                {
                    return swActive;
                }
            }
        }
        catch
        {
            // Fall through to Activator.CreateInstance only because SLDWORKS.exe is confirmed running.
        }

        Type? swType = Type.GetTypeFromProgID("SldWorks.Application");
        if (swType is null)
        {
            return null;
        }
        return Activator.CreateInstance(swType) as ISldWorks;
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

    private Dictionary<string, object?> InspectActiveOnSta()
    {
        var dialogs = _watchdog.ScanSolidWorksDialogs(autoDismiss: false);
        if (!IsSldWorksRunning())
        {
            return new()
            {
                ["status"] = "unavailable",
                ["sldworks_running"] = false,
                ["connected"] = false,
                ["whats_wrong_count"] = null,
                ["dialogs_detected"] = dialogs,
                ["message"] = "SLDWORKS.exe is not running.",
            };
        }

        ISldWorks? swApp = AttachRunningSolidWorks();
        if (swApp is null)
        {
            return new()
            {
                ["status"] = "unavailable",
                ["sldworks_running"] = true,
                ["connected"] = false,
                ["whats_wrong_count"] = null,
                ["dialogs_detected"] = dialogs,
                ["message"] = "Failed to connect to SldWorks.Application COM instance.",
            };
        }

        if (swApp.ActiveDoc is not IModelDoc2 doc)
        {
            return new()
            {
                ["status"] = "blocked",
                ["sldworks_running"] = true,
                ["connected"] = true,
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
                ["whats_wrong_count"] = null,
                ["dialogs_detected"] = dialogs,
                ["message"] = $"SolidWorks document inspection blocked: {ex.Message}",
            };
        }
    }

    private Dictionary<string, object?> InspectAssemblyMatesOnSta()
    {
        var dialogs = _watchdog.ScanSolidWorksDialogs(autoDismiss: false);
        if (!IsSldWorksRunning())
        {
            return new()
            {
                ["status"] = "unavailable",
                ["sldworks_running"] = false,
                ["connected"] = false,
                ["dialogs_detected"] = dialogs,
                ["message"] = "SLDWORKS.exe is not running.",
            };
        }
        ISldWorks? swApp = AttachRunningSolidWorks();
        if (swApp is null)
        {
            return new()
            {
                ["status"] = "unavailable",
                ["sldworks_running"] = true,
                ["connected"] = false,
                ["dialogs_detected"] = dialogs,
                ["message"] = "Failed to connect to SldWorks.Application.",
            };
        }
        if (swApp.ActiveDoc is not IModelDoc2 doc)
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
        if (doc.GetType() != (int)swDocumentTypes_e.swDocASSEMBLY || doc is not IAssemblyDoc asm)
        {
            return new()
            {
                ["status"] = "blocked",
                ["sldworks_running"] = true,
                ["connected"] = true,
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
                ["dialogs_detected"] = dialogs,
                ["message"] = $"Assembly mate inspection blocked: {ex.Message}",
            };
        }
    }

    private BridgeExecutionResponse ExecuteOnSta(BridgeExecutionRequest req)
    {
        var dialogs = _watchdog.ScanSolidWorksDialogs(autoDismiss: false);
        string action = req.Action.Trim().ToLowerInvariant();
        var p = req.Params ?? new Dictionary<string, JsonElement>();

        if (!IsSldWorksRunning())
        {
            return new BridgeExecutionResponse(
                "unavailable", action, false, false, new(), null, null, new(), false, dialogs,
                "SLDWORKS.exe is not running.");
        }

        ISldWorks? swApp = AttachRunningSolidWorks();
        if (swApp is null)
        {
            return new BridgeExecutionResponse(
                "unavailable", action, true, false, new(), null, null, new(), false, dialogs,
                "Failed to connect to SldWorks.Application.");
        }

        if (action is "new_part" or "new_assembly")
        {
            int prefIdx = action == "new_part"
                ? (int)swUserPreferenceStringValue_e.swDefaultTemplatePart
                : (int)swUserPreferenceStringValue_e.swDefaultTemplateAssembly;
            string tpl = GetString(p, "template_path") ?? swApp.GetUserPreferenceStringValue(prefIdx);
            if (string.IsNullOrWhiteSpace(tpl))
            {
                return new BridgeExecutionResponse(
                    "blocked", action, true, true, new(), null, null, new(), false, dialogs,
                    $"SolidWorks default template (pref {prefIdx}) is empty.");
            }
            if (swApp.NewDocument(tpl, 0, 0, 0) is not IModelDoc2 created)
            {
                return new BridgeExecutionResponse(
                    "blocked", action, true, true, new(), null, null, new(), false, dialogs,
                    "NewDocument returned null.");
            }
            return new BridgeExecutionResponse(
                "ok", action, true, true,
                new() { ["title"] = created.GetTitle(), ["template_path"] = tpl },
                0, 0, new(), false, dialogs, $"Created '{created.GetTitle()}'.");
        }

        if (swApp.ActiveDoc is not IModelDoc2 doc)
        {
            return new BridgeExecutionResponse(
                "blocked", action, true, true, new(), null, null, new(), false, dialogs,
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
                "blocked", action, true, true, new(), null, null, new(), false, dialogs,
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
                "blocked", action, true, true, new(), beforeItems.Count, null, new(), false, dialogs,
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
                    "rolled_back", action, true, true, data, beforeItems.Count, afterItems.Count,
                    newErrors, true, dialogs,
                    $"Rolled back '{action}' via EditUndo2 due to {newErrors.Count} new GetWhatsWrong error(s).");
            }
            return new BridgeExecutionResponse(
                "blocked", action, true, true, data, beforeItems.Count, afterItems.Count,
                newErrors, false, dialogs,
                $"Action '{action}' introduced {newErrors.Count} GetWhatsWrong error(s).");
        }

        return new BridgeExecutionResponse(
            "ok", action, true, true, data, beforeItems.Count, afterItems.Count,
            new(), false, dialogs, $"Executed '{action}' successfully via .NET COM.");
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
                sk.AddToDB = true;
                sk.InsertSketch(true);
                sk.AddToDB = false;
                return new() { ["sketch_closed"] = true };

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
                bool mid = GetBool(p, "mid_plane", false);
                bool flip = GetBool(p, "flip", false);
                bool merge = GetBool(p, "merge", true);
                IFeature? feat = fm.FeatureExtrusion2(
                    !mid, flip, false,
                    (int)swEndConditions_e.swEndCondBlind,
                    mid ? (int)swEndConditions_e.swEndCondBlind : 0,
                    mid ? depthM * 0.5 : depthM,
                    mid ? depthM * 0.5 : 0,
                    draftRad > 0, false, false, false, draftRad, 0,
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
                // When through_all=true, cut both directions (Sd=false) so sketches on datum planes never cut into empty air.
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
                asm.AddMate5(mId, align, false, distM, minM, maxM, gA, gB, angRad, minAng, maxAng, false, false, 0, out int err);
                return new() { ["mate_added"] = mName, ["error_status"] = err };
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
        double densityKgM3)
    {
        var dialogs = _watchdog.ScanSolidWorksDialogs(autoDismiss: false);
        if (!IsSldWorksRunning())
        {
            return new() { ["status"] = "unavailable", ["sldworks_running"] = false, ["connected"] = false, ["message"] = "SLDWORKS.exe is not running." };
        }
        ISldWorks? swApp = AttachRunningSolidWorks();
        if (swApp is null)
        {
            return new() { ["status"] = "unavailable", ["sldworks_running"] = true, ["connected"] = false, ["message"] = "Failed to connect to SldWorks.Application." };
        }
        if (swApp.ActiveDoc is not IModelDoc2 doc)
        {
            return new() { ["status"] = "blocked", ["sldworks_running"] = true, ["connected"] = true, ["message"] = "No active document open." };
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
            ["title"] = title,
            ["captured_views"] = captured,
            ["mass_and_bounds"] = massAndBounds,
            ["whats_wrong_count"] = ww.Count,
            ["whats_wrong_items"] = ww,
            ["dialogs_detected"] = dialogs,
            ["message"] = $"Captured {captured.Count} view(s) via .NET COM for '{title}'.",
        };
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
