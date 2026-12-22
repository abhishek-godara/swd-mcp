using System.Globalization;
using System.Text.Json;
using SolidWorks.Interop.sldworks;
using SolidWorks.Interop.swcommands;
using SolidWorks.Interop.swconst;

namespace SwCadAi.DotNetBridge;

public sealed partial class SolidWorksDriver
{
    private static readonly string[] DomainsCadActionNames =
    {
        // 1. Drawings & GD&T (.SLDDRW) — 14
        "drawing_insert_model_view",
        "drawing_insert_projected_view",
        "drawing_insert_section_view",
        "drawing_insert_detail_view",
        "drawing_insert_bom_table",
        "drawing_auto_balloon",
        "drawing_insert_dimensions",
        "drawing_list_sheets",
        "drawing_add_sheet",
        "drawing_activate_sheet",
        "drawing_set_sheet_scale",
        "drawing_insert_note",
        "drawing_export_dxf",
        "drawing_export_pdf",

        // 2. Sheet Metal — 10
        "sm_base_flange",
        "sm_edge_flange",
        "sm_hem",
        "sm_miter_flange",
        "sm_sketched_bend",
        "sm_fold_unfold",
        "sm_convert_to_sheet_metal",
        "sm_set_bend_allowance",
        "sm_export_flat_dxf",
        "sm_get_bend_info",

        // 3. Weldments & Structure — 7
        "weldment_enable",
        "weldment_list_cut_list",
        "weldment_update_cut_list",
        "weldment_insert_structural_member",
        "weldment_trim_extend",
        "weldment_end_cap",
        "weldment_gusset",

        // 4. Surfaces & Reference Geometry — 13
        "surface_extrude",
        "surface_revolve",
        "surface_offset",
        "surface_knit",
        "surface_trim",
        "surface_extend",
        "surface_fill",
        "surface_boundary",
        "surface_thicken",
        "surface_loft",
        "surface_sweep",
        "ref_create_point",
        "ref_create_coord_system",

        // 5. Configurations, Display States & Design Tables — 13
        "cfg_list",
        "cfg_add",
        "cfg_delete",
        "cfg_activate",
        "cfg_rename",
        "cfg_set_comment",
        "cfg_set_custom_prop",
        "cfg_get_custom_props",
        "cfg_list_display_states",
        "cfg_add_display_state",
        "cfg_activate_display_state",
        "cfg_insert_design_table",
        "cfg_get_mass_all_configs",

        // 6. 3D Sketching & Expanded Sketch Tools — 17
        "sketch3d_start",
        "sketch3d_line",
        "sketch3d_spline",
        "sketch3d_arc",
        "sketch3d_point",
        "sketch3d_exit",
        "sketch_polygon",
        "sketch_ellipse",
        "sketch_fillet",
        "sketch_chamfer",
        "sketch_offset_entities",
        "sketch_trim",
        "sketch_mirror",
        "sketch_linear_pattern",
        "sketch_circular_pattern",
        "sketch_convert_entities",
        "sketch_text",

        // 7. Part/Assembly Features & Utilities — 22
        "feature_rib",
        "feature_draft",
        "feature_revolve_cut",
        "feature_swept_cut",
        "feature_lofted_cut",
        "feature_wrap",
        "feature_dome",
        "feature_indent",
        "feature_combine",
        "feature_split",
        "feature_move_copy_body",
        "feature_scale",
        "feature_delete_body",
        "feature_hide_show_body",
        "feature_set_color",
        "feature_set_transparency",
        "asm_mirror_component",
        "asm_linear_component_pattern",
        "asm_circular_component_pattern",
        "asm_dissolve_subassembly",
        "asm_form_new_subassembly",
        "asm_pack_and_go",

        // 8. Equations & Extended Generators — 8
        "generate_pulley_sprocket",
        "generate_spline",
        "generate_cam",
        "generate_airfoil_profile",
        "generate_snap_fit",
        "eq_list_all",
        "eq_set_by_name",
        "eq_evaluate_all",
    };

    public static IReadOnlyList<string> GetDomainsCadActionNames() => DomainsCadActionNames;

    internal Dictionary<string, object?>? TryDispatchDomainsCadAction(
        ISldWorks swApp,
        IModelDoc2 doc,
        string action,
        Dictionary<string, JsonElement> p)
    {
        return action switch
        {
            // 1. Drawings & GD&T
            "drawing_insert_model_view" => HandleDrawingInsertModelView(doc, p),
            "drawing_insert_projected_view" => HandleDrawingInsertProjectedView(doc, p),
            "drawing_insert_section_view" => HandleDrawingInsertSectionView(doc, p),
            "drawing_insert_detail_view" => HandleDrawingInsertDetailView(doc, p),
            "drawing_insert_bom_table" => HandleDrawingInsertBomTable(swApp, doc, p),
            "drawing_auto_balloon" => HandleDrawingAutoBalloon(doc, p),
            "drawing_insert_dimensions" => HandleDrawingInsertDimensions(doc, p),
            "drawing_list_sheets" => HandleDrawingListSheets(doc),
            "drawing_add_sheet" => HandleDrawingAddSheet(doc, p),
            "drawing_activate_sheet" => HandleDrawingActivateSheet(doc, p),
            "drawing_set_sheet_scale" => HandleDrawingSetSheetScale(doc, p),
            "drawing_insert_note" => HandleDrawingInsertNote(doc, p),
            "drawing_export_dxf" => HandleDrawingExportDxf(doc, p),
            "drawing_export_pdf" => HandleDrawingExportPdf(doc, p),

            // 2. Sheet Metal
            "sm_base_flange" => HandleSmBaseFlange(doc, p),
            "sm_edge_flange" => HandleSmEdgeFlange(doc, p),
            "sm_hem" => HandleSmHem(doc, p),
            "sm_miter_flange" => HandleSmMiterFlange(doc, p),
            "sm_sketched_bend" => HandleSmSketchedBend(doc, p),
            "sm_fold_unfold" => HandleSmFoldUnfold(doc, p),
            "sm_convert_to_sheet_metal" => HandleSmConvertToSheetMetal(doc, p),
            "sm_set_bend_allowance" => HandleSmSetBendAllowance(doc, p),
            "sm_export_flat_dxf" => HandleSmExportFlatDxf(doc, p),
            "sm_get_bend_info" => HandleSmGetBendInfo(doc),

            // 3. Weldments & Structure
            "weldment_enable" => HandleWeldmentEnable(doc),
            "weldment_list_cut_list" => HandleWeldmentListCutList(doc),
            "weldment_update_cut_list" => HandleWeldmentUpdateCutList(doc),
            "weldment_insert_structural_member" => HandleWeldmentInsertStructuralMember(doc, p),
            "weldment_trim_extend" => HandleWeldmentTrimExtend(doc, p),
            "weldment_end_cap" => HandleWeldmentEndCap(doc, p),
            "weldment_gusset" => HandleWeldmentGusset(doc, p),

            // 4. Surfaces & Reference Geometry
            "surface_extrude" => HandleSurfaceExtrude(doc, p),
            "surface_revolve" => HandleSurfaceRevolve(doc, p),
            "surface_offset" => HandleSurfaceOffset(doc, p),
            "surface_knit" => HandleSurfaceKnit(doc, p),
            "surface_trim" => HandleSurfaceTrim(doc, p),
            "surface_extend" => HandleSurfaceExtend(doc, p),
            "surface_fill" => HandleSurfaceFill(doc, p),
            "surface_boundary" => HandleSurfaceBoundary(doc, p),
            "surface_thicken" => HandleSurfaceThicken(doc, p),
            "surface_loft" => HandleSurfaceLoft(doc, p),
            "surface_sweep" => HandleSurfaceSweep(doc, p),
            "ref_create_point" => HandleRefCreatePoint(doc, p),
            "ref_create_coord_system" => HandleRefCreateCoordSystem(doc, p),

            // 5. Configurations, Display States & Design Tables
            "cfg_list" => HandleCfgList(doc),
            "cfg_add" => HandleCfgAdd(doc, p),
            "cfg_delete" => HandleCfgDelete(doc, p),
            "cfg_activate" => HandleCfgActivate(doc, p),
            "cfg_rename" => HandleCfgRename(doc, p),
            "cfg_set_comment" => HandleCfgSetComment(doc, p),
            "cfg_set_custom_prop" => HandleCfgSetCustomProp(doc, p),
            "cfg_get_custom_props" => HandleCfgGetCustomProps(doc, p),
            "cfg_list_display_states" => HandleCfgListDisplayStates(doc, p),
            "cfg_add_display_state" => HandleCfgAddDisplayState(doc, p),
            "cfg_activate_display_state" => HandleCfgActivateDisplayState(doc, p),
            "cfg_insert_design_table" => HandleCfgInsertDesignTable(doc, p),
            "cfg_get_mass_all_configs" => HandleCfgGetMassAllConfigs(doc),

            // 6. 3D Sketching & Expanded Sketch Tools
            "sketch3d_start" => HandleSketch3dStart(doc),
            "sketch3d_line" => HandleSketch3dLine(doc, p),
            "sketch3d_spline" => HandleSketch3dSpline(doc, p),
            "sketch3d_arc" => HandleSketch3dArc(doc, p),
            "sketch3d_point" => HandleSketch3dPoint(doc, p),
            "sketch3d_exit" => HandleSketch3dExit(doc),
            "sketch_polygon" => HandleSketchPolygon(doc, p),
            "sketch_ellipse" => HandleSketchEllipse(doc, p),
            "sketch_fillet" => HandleSketchFillet(doc, p),
            "sketch_chamfer" => HandleSketchChamfer(doc, p),
            "sketch_offset_entities" => HandleSketchOffsetEntities(doc, p),
            "sketch_trim" => HandleSketchTrim(doc, p),
            "sketch_mirror" => HandleSketchMirror(doc, p),
            "sketch_linear_pattern" => HandleSketchLinearPattern(doc, p),
            "sketch_circular_pattern" => HandleSketchCircularPattern(doc, p),
            "sketch_convert_entities" => HandleSketchConvertEntities(doc, p),
            "sketch_text" => HandleSketchText(doc, p),

            // 7. Part/Assembly Features & Utilities
            "feature_rib" => HandleFeatureRib(doc, p),
            "feature_draft" => HandleFeatureDraft(doc, p),
            "feature_revolve_cut" => HandleFeatureRevolveCut(doc, p),
            "feature_swept_cut" => HandleFeatureSweptCut(doc, p),
            "feature_lofted_cut" => HandleFeatureLoftedCut(doc, p),
            "feature_wrap" => HandleFeatureWrap(doc, p),
            "feature_dome" => HandleFeatureDome(doc, p),
            "feature_indent" => HandleFeatureIndent(doc, p),
            "feature_combine" => HandleFeatureCombine(doc, p),
            "feature_split" => HandleFeatureSplit(doc, p),
            "feature_move_copy_body" => HandleFeatureMoveCopyBody(doc, p),
            "feature_scale" => HandleFeatureScale(doc, p),
            "feature_delete_body" => HandleFeatureDeleteBody(doc, p),
            "feature_hide_show_body" => HandleFeatureHideShowBody(doc, p),
            "feature_set_color" => HandleFeatureSetColor(doc, p),
            "feature_set_transparency" => HandleFeatureSetTransparency(doc, p),
            "asm_mirror_component" => HandleAsmMirrorComponent(doc, p),
            "asm_linear_component_pattern" => HandleAsmLinearComponentPattern(doc, p),
            "asm_circular_component_pattern" => HandleAsmCircularComponentPattern(doc, p),
            "asm_dissolve_subassembly" => HandleAsmDissolveSubassembly(doc, p),
            "asm_form_new_subassembly" => HandleAsmFormNewSubassembly(doc, p),
            "asm_pack_and_go" => HandleAsmPackAndGo(doc, p),

            // 8. Equations & Extended Generators
            "generate_pulley_sprocket" => HandleGeneratePulleySprocket(doc, p),
            "generate_spline" => HandleGenerateSpline(doc, p),
            "generate_cam" => HandleGenerateCam(doc, p),
            "generate_airfoil_profile" => HandleGenerateAirfoilProfile(doc, p),
            "generate_snap_fit" => HandleGenerateSnapFit(doc, p),
            "eq_list_all" => HandleEqListAll(doc),
            "eq_set_by_name" => HandleEqSetByName(doc, p),
            "eq_evaluate_all" => HandleEqEvaluateAll(doc),

            _ => null,
        };
    }

    // -------------------------------------------------------------------------
    // Shared helpers
    // -------------------------------------------------------------------------

    private static string DocTypeName(int docType) => docType switch
    {
        (int)swDocumentTypes_e.swDocPART => "PART",
        (int)swDocumentTypes_e.swDocASSEMBLY => "ASSEMBLY",
        (int)swDocumentTypes_e.swDocDRAWING => "DRAWING",
        _ => $"UNKNOWN({docType})",
    };

    private static IDrawingDoc RequireDrawing(IModelDoc2 doc, string action)
    {
        if (doc.GetType() != (int)swDocumentTypes_e.swDocDRAWING || doc is not IDrawingDoc drw)
            throw new InvalidOperationException($"Action '{action}' requires an active DRAWING (.SLDDRW); active doc is {DocTypeName(doc.GetType())} ('{doc.GetTitle()}').");
        return drw;
    }

    private static IPartDoc RequirePart(IModelDoc2 doc, string action)
    {
        if (doc.GetType() != (int)swDocumentTypes_e.swDocPART || doc is not IPartDoc part)
            throw new InvalidOperationException($"Action '{action}' requires an active PART (.SLDPRT); active doc is {DocTypeName(doc.GetType())} ('{doc.GetTitle()}').");
        return part;
    }

    private static IAssemblyDoc RequireAssembly(IModelDoc2 doc, string action)
    {
        if (doc.GetType() != (int)swDocumentTypes_e.swDocASSEMBLY || doc is not IAssemblyDoc asm)
            throw new InvalidOperationException($"Action '{action}' requires an active ASSEMBLY (.SLDASM); active doc is {DocTypeName(doc.GetType())} ('{doc.GetTitle()}').");
        return asm;
    }

    private static void RequirePartOrAssembly(IModelDoc2 doc, string action)
    {
        int dt = doc.GetType();
        if (dt != (int)swDocumentTypes_e.swDocPART && dt != (int)swDocumentTypes_e.swDocASSEMBLY)
            throw new InvalidOperationException($"Action '{action}' requires an active PART or ASSEMBLY; active doc is {DocTypeName(dt)} ('{doc.GetTitle()}').");
    }

    private static IFeature? GetLastFeature(IModelDoc2 doc)
    {
        IFeature? last = null;
        IFeature? f = doc.FirstFeature() as IFeature;
        while (f is not null)
        {
            last = f;
            f = f.GetNextFeature() as IFeature;
        }
        return last;
    }

    private static int CountTopLevelFeatures(IModelDoc2 doc)
    {
        int count = 0;
        IFeature? f = doc.FirstFeature() as IFeature;
        while (f is not null)
        {
            count++;
            f = f.GetNextFeature() as IFeature;
        }
        return count;
    }

    private static string Fmt(double v) => v.ToString("0.######", CultureInfo.InvariantCulture);

    private static List<string> GetStringArray(Dictionary<string, JsonElement> p, string key)
    {
        var list = new List<string>();
        if (p.TryGetValue(key, out var el) && el.ValueKind == JsonValueKind.Array)
        {
            foreach (var item in el.EnumerateArray())
            {
                if (item.ValueKind == JsonValueKind.String && item.GetString() is string s && !string.IsNullOrWhiteSpace(s))
                    list.Add(s);
            }
        }
        return list;
    }

    private static int SelectNamesWithMark(
        IModelDocExtension ext,
        IEnumerable<string> names,
        string swType,
        int mark,
        bool appendStart)
    {
        int count = 0;
        bool append = appendStart;
        foreach (string n in names)
        {
            if (ext.SelectByID2(n, swType, 0, 0, 0, append, mark, null, 0))
            {
                count++;
                append = true;
            }
        }
        return count;
    }

    private static bool TrySelectRay(
        IModelDocExtension ext,
        Dictionary<string, JsonElement> p,
        string prefix,
        int selType,
        bool append,
        int mark)
    {
        string origKey = string.IsNullOrEmpty(prefix) ? "ray_origin_mm" : $"{prefix}_origin_mm";
        string dirKey = string.IsNullOrEmpty(prefix) ? "ray_dir" : $"{prefix}_dir";
        if (!p.ContainsKey(origKey) || !p.ContainsKey(dirKey)) return false;
        double[] ro = GetDoubleArray3(p, origKey);
        double[] rd = GetDoubleArray3(p, dirKey);
        double rad = GetDouble(p, string.IsNullOrEmpty(prefix) ? "ray_radius_mm" : $"{prefix}_radius_mm", 2.0) * MmToM;
        return ext.SelectByRay(ro[0] * MmToM, ro[1] * MmToM, ro[2] * MmToM, rd[0], rd[1], rd[2], rad, selType, append, mark, 0);
    }

    private static IBody2? FindBodyByName(IPartDoc part, string name, int bodyType = (int)swBodyType_e.swAllBodies)
    {
        if (part.GetBodies2(bodyType, false) is not object[] bodies) return null;
        foreach (object? bo in bodies)
        {
            if (bo is IBody2 b && string.Equals(b.Name, name, StringComparison.OrdinalIgnoreCase))
                return b;
        }
        return null;
    }

    private static List<IBody2> GetBodiesByNames(IPartDoc part, IEnumerable<string> names, int bodyType = (int)swBodyType_e.swAllBodies)
    {
        var result = new List<IBody2>();
        if (part.GetBodies2(bodyType, false) is not object[] bodies) return result;
        var wanted = new HashSet<string>(names, StringComparer.OrdinalIgnoreCase);
        foreach (object? bo in bodies)
        {
            if (bo is IBody2 b && wanted.Contains(b.Name))
                result.Add(b);
        }
        return result;
    }

    private static string ExtractEquationLhs(string eq)
    {
        int idx = eq.IndexOf('=');
        if (idx < 0) return eq.Trim().Trim('"');
        return eq[..idx].Trim().Trim('"');
    }

    private static int UpsertEquation(IEquationMgr eqMgr, string name, string rhsExpression, bool solve = false)
    {
        string lhs = name.Trim().Trim('"');
        string full = $"\"{lhs}\" = {rhsExpression}";
        int count = eqMgr.GetCount();
        for (int i = 0; i < count; i++)
        {
            string existing = eqMgr.get_Equation(i) ?? "";
            if (string.Equals(ExtractEquationLhs(existing), lhs, StringComparison.OrdinalIgnoreCase))
            {
                eqMgr.set_Equation(i, full);
                return i;
            }
        }
        return eqMgr.Add2(-1, full, solve);
    }

    private Dictionary<string, object?> InvokeCommandFallback(swCommands_e cmd, string reason, string newTitle = "")
    {
        var res = RunSwCommandOnSta((int)cmd, cmd.ToString(), newTitle, _boundPid);
        res["via"] = "run_command";
        res["fallback_reason"] = reason;
        return res;
    }

    private static Dictionary<string, object?> ComOk(Dictionary<string, object?> payload)
    {
        payload["via"] = "com";
        return payload;
    }

    private static IView? FindDrawingViewByName(IDrawingDoc drw, string viewName)
    {
        IView? v = drw.GetFirstView() as IView;
        while (v is not null)
        {
            if (string.Equals(v.Name, viewName, StringComparison.OrdinalIgnoreCase) ||
                string.Equals(v.GetName2(), viewName, StringComparison.OrdinalIgnoreCase))
                return v;
            v = v.GetNextView() as IView;
        }
        return null;
    }

    private static double[] ParseRgb(Dictionary<string, JsonElement> p, string key = "rgb")
    {
        if (!p.TryGetValue(key, out var el) || el.ValueKind != JsonValueKind.Array || el.GetArrayLength() < 3)
            throw new ArgumentException($"Parameter '{key}' must be a 3-element numeric array [r, g, b] (0..1 or 0..255).");
        double r = el[0].GetDouble();
        double g = el[1].GetDouble();
        double b = el[2].GetDouble();
        if (r > 1.0 || g > 1.0 || b > 1.0)
        {
            r /= 255.0;
            g /= 255.0;
            b /= 255.0;
        }
        return new[] { Math.Clamp(r, 0.0, 1.0), Math.Clamp(g, 0.0, 1.0), Math.Clamp(b, 0.0, 1.0) };
    }

    private static double[] NormalizeOrDefaultMatProps(object? raw)
    {
        if (raw is double[] arr && arr.Length >= 9)
            return (double[])arr.Clone();
        return new[] { 0.75, 0.75, 0.75, 1.0, 1.0, 0.5, 0.3, 0.0, 0.0 };
    }

    private static string ResolveDefaultBomTemplate(ISldWorks swApp)
    {
        string dirs = swApp.GetUserPreferenceStringValue((int)swUserPreferenceStringValue_e.swFileLocationsBOMTemplates) ?? "";
        foreach (string dir in dirs.Split(new[] { ';' }, StringSplitOptions.RemoveEmptyEntries))
        {
            string trimmed = dir.Trim();
            if (Directory.Exists(trimmed))
            {
                string preferred = Path.Combine(trimmed, "bom-standard.sldbomtbt");
                if (File.Exists(preferred)) return preferred;
                string? first = Directory.EnumerateFiles(trimmed, "*.sldbomtbt").FirstOrDefault();
                if (!string.IsNullOrEmpty(first)) return first;
            }
        }
        return "";
    }

    private static List<double> ParsePointsFlatMmToM(Dictionary<string, JsonElement> p, string key, bool forceZZero = false)
    {
        if (!p.TryGetValue(key, out var ptsEl) || ptsEl.ValueKind != JsonValueKind.Array)
            throw new ArgumentException($"Parameter '{key}' must be an array of [x, y] or [x, y, z] points in mm.");
        var flat = new List<double>();
        foreach (var pt in ptsEl.EnumerateArray())
        {
            if (pt.ValueKind != JsonValueKind.Array || pt.GetArrayLength() < 2) continue;
            flat.Add(pt[0].GetDouble() * MmToM);
            flat.Add(pt[1].GetDouble() * MmToM);
            flat.Add(!forceZZero && pt.GetArrayLength() >= 3 ? pt[2].GetDouble() * MmToM : 0.0);
        }
        if (flat.Count < 6)
            throw new ArgumentException($"Parameter '{key}' requires at least 2 valid points.");
        return flat;
    }

    private static bool TryParseSketchTextAlignment(Dictionary<string, JsonElement> p, out int align)
    {
        string s = (GetString(p, "alignment") ?? "left").Trim().ToLowerInvariant();
        align = s switch
        {
            "center" or "centre" => 1,
            "right" => 2,
            _ => p.ContainsKey("alignment") && p["alignment"].ValueKind == JsonValueKind.Number ? GetInt(p, "alignment", 0) : 0,
        };
        return true;
    }

    private static int MapEndCondition(string? name, int fallback = (int)swEndConditions_e.swEndCondBlind)
    {
        return (name ?? "").Trim().ToLowerInvariant() switch
        {
            "blind" => (int)swEndConditions_e.swEndCondBlind,
            "through_all" => (int)swEndConditions_e.swEndCondThroughAll,
            "through_next" => (int)swEndConditions_e.swEndCondThroughNext,
            "up_to_vertex" => (int)swEndConditions_e.swEndCondUpToVertex,
            "up_to_surface" => (int)swEndConditions_e.swEndCondUpToSurface,
            "offset_from_surface" => (int)swEndConditions_e.swEndCondOffsetFromSurface,
            "mid_plane" or "midplane" => (int)swEndConditions_e.swEndCondMidPlane,
            "up_to_body" => (int)swEndConditions_e.swEndCondUpToBody,
            "through_all_both" => (int)swEndConditions_e.swEndCondThroughAllBoth,
            _ => fallback,
        };
    }

    private static double ComputeCamLift(string law, double u, double maxLift)
    {
        u = Math.Clamp(u, 0.0, 1.0);
        return law switch
        {
            "cycloidal" => maxLift * (u - Math.Sin(2.0 * Math.PI * u) / (2.0 * Math.PI)),
            "linear" or "uniform" => maxLift * u,
            "parabolic" => u <= 0.5 ? 2.0 * maxLift * u * u : maxLift * (1.0 - 2.0 * (1.0 - u) * (1.0 - u)),
            _ => 0.5 * maxLift * (1.0 - Math.Cos(Math.PI * u)), // simple harmonic
        };
    }

    #region 1. Drawings & GD&T (.SLDDRW)

    private Dictionary<string, object?> HandleDrawingInsertModelView(IModelDoc2 doc, Dictionary<string, JsonElement> p)
    {
        IDrawingDoc drw = RequireDrawing(doc, "drawing_insert_model_view");
        string modelPath = GetString(p, "model_path") ?? throw new ArgumentException("model_path is required.");
        if (!File.Exists(modelPath))
            throw new FileNotFoundException($"Model file not found: '{modelPath}'.");
        string viewName = GetString(p, "view_name") ?? "*Front";
        double xM = GetDouble(p, "x_mm", 100.0) * MmToM;
        double yM = GetDouble(p, "y_mm", 150.0) * MmToM;

        IView? view = drw.CreateDrawViewFromModelView3(modelPath, viewName, xM, yM, 0.0);
        if (view is null)
            throw new InvalidOperationException($"CreateDrawViewFromModelView3 returned null for '{modelPath}' view '{viewName}'.");

        if (p.ContainsKey("scale_num") || p.ContainsKey("scale_den"))
        {
            double sNum = GetDouble(p, "scale_num", 1.0);
            double sDen = GetDouble(p, "scale_den", 1.0);
            if (sNum > 0 && sDen > 0) view.ScaleRatio = new[] { sNum, sDen };
        }
        doc.EditRebuild3();
        return ComOk(new()
        {
            ["view_name"] = view.GetName2(),
            ["model_path"] = modelPath,
            ["orientation"] = viewName,
            ["scale_decimal"] = view.ScaleDecimal,
        });
    }

    private Dictionary<string, object?> HandleDrawingInsertProjectedView(IModelDoc2 doc, Dictionary<string, JsonElement> p)
    {
        IDrawingDoc drw = RequireDrawing(doc, "drawing_insert_projected_view");
        string parentView = GetString(p, "parent_view") ?? throw new ArgumentException("parent_view is required.");
        double xM = GetDouble(p, "x_mm", 220.0) * MmToM;
        double yM = GetDouble(p, "y_mm", 150.0) * MmToM;
        bool notAligned = GetBool(p, "not_aligned", false);

        doc.ClearSelection2(true);
        if (!doc.Extension.SelectByID2(parentView, "DRAWINGVIEW", 0, 0, 0, false, 0, null, 0))
            throw new InvalidOperationException($"Parent drawing view '{parentView}' not found.");

        IView? view = drw.CreateUnfoldedViewAt3(xM, yM, 0.0, notAligned);
        doc.ClearSelection2(true);
        if (view is null)
            throw new InvalidOperationException($"CreateUnfoldedViewAt3 returned null from parent view '{parentView}'.");
        doc.EditRebuild3();
        return ComOk(new()
        {
            ["view_name"] = view.GetName2(),
            ["parent_view"] = parentView,
            ["not_aligned"] = notAligned,
            ["scale_decimal"] = view.ScaleDecimal,
        });
    }

    private Dictionary<string, object?> HandleDrawingInsertSectionView(IModelDoc2 doc, Dictionary<string, JsonElement> p)
    {
        IDrawingDoc drw = RequireDrawing(doc, "drawing_insert_section_view");
        string label = GetString(p, "label") ?? "A";
        double xM = GetDouble(p, "x_mm", 260.0) * MmToM;
        double yM = GetDouble(p, "y_mm", 150.0) * MmToM;
        double depthM = GetDouble(p, "section_depth_mm", 0.0) * MmToM;

        int opts = 0;
        if (GetBool(p, "not_aligned", false)) opts |= (int)swCreateSectionViewAtOptions_e.swCreateSectionView_NotAligned;
        if (GetBool(p, "offset_section", false)) opts |= (int)swCreateSectionViewAtOptions_e.swCreateSectionView_OffsetSection;
        if (GetBool(p, "flip_direction", false)) opts |= (int)swCreateSectionViewAtOptions_e.swCreateSectionView_ChangeDirection;
        if (GetBool(p, "scale_with_model", false)) opts |= (int)swCreateSectionViewAtOptions_e.swCreateSectionView_ScaleWithModel;
        if (GetBool(p, "partial", false)) opts |= (int)swCreateSectionViewAtOptions_e.swCreateSectionView_Partial;

        if (GetString(p, "parent_view") is string parentView &&
            p.ContainsKey("line_x1_mm") && p.ContainsKey("line_y1_mm") &&
            p.ContainsKey("line_x2_mm") && p.ContainsKey("line_y2_mm"))
        {
            if (!drw.ActivateView(parentView))
                throw new InvalidOperationException($"Failed to activate parent view '{parentView}'.");
            double lx1 = GetDouble(p, "line_x1_mm", 0.0) * MmToM;
            double ly1 = GetDouble(p, "line_y1_mm", -50.0) * MmToM;
            double lx2 = GetDouble(p, "line_x2_mm", 0.0) * MmToM;
            double ly2 = GetDouble(p, "line_y2_mm", 50.0) * MmToM;
            SketchSegment? line = doc.SketchManager.CreateLine(lx1, ly1, 0, lx2, ly2, 0);
            if (line is null)
                throw new InvalidOperationException("Failed to sketch section cut line inside parent view.");
            line.Select4(false, null);
        }

        IView? secView = drw.CreateSectionViewAt5(xM, yM, 0.0, label, opts, null, depthM);
        if (secView is null)
        {
            if (GetBool(p, "allow_command_fallback", false))
                return InvokeCommandFallback(swCommands_e.swCommands_SectionView, "CreateSectionViewAt5 returned null (ensure section sketch line is selected).");
            throw new InvalidOperationException("CreateSectionViewAt5 returned null. Select a section sketch line or pass parent_view + line_x1_mm/line_y1_mm/line_x2_mm/line_y2_mm.");
        }
        doc.EditRebuild3();
        return ComOk(new()
        {
            ["view_name"] = secView.GetName2(),
            ["label"] = label,
            ["options"] = opts,
        });
    }

    private Dictionary<string, object?> HandleDrawingInsertDetailView(IModelDoc2 doc, Dictionary<string, JsonElement> p)
    {
        IDrawingDoc drw = RequireDrawing(doc, "drawing_insert_detail_view");
        string label = GetString(p, "label") ?? "B";
        double xM = GetDouble(p, "x_mm", 280.0) * MmToM;
        double yM = GetDouble(p, "y_mm", 80.0) * MmToM;
        int style = GetInt(p, "style", 0);
        int showType = GetInt(p, "show_type", 0);
        double scale1 = GetDouble(p, "scale_num", 2.0);
        double scale2 = GetDouble(p, "scale_den", 1.0);
        bool fullOutline = GetBool(p, "full_outline", true);
        bool jaggedOutline = GetBool(p, "jagged_outline", false);
        bool noOutline = GetBool(p, "no_outline", false);
        int shapeIntensity = GetInt(p, "shape_intensity", 1);

        if (GetString(p, "parent_view") is string parentView &&
            p.ContainsKey("circle_cx_mm") && p.ContainsKey("circle_cy_mm") && p.ContainsKey("circle_radius_mm"))
        {
            if (!drw.ActivateView(parentView))
                throw new InvalidOperationException($"Failed to activate parent view '{parentView}'.");
            double cx = GetDouble(p, "circle_cx_mm", 0.0) * MmToM;
            double cy = GetDouble(p, "circle_cy_mm", 0.0) * MmToM;
            double cr = GetDouble(p, "circle_radius_mm", 15.0) * MmToM;
            SketchSegment? circle = doc.SketchManager.CreateCircleByRadius(cx, cy, 0, cr);
            if (circle is null)
                throw new InvalidOperationException("Failed to sketch detail circle inside parent view.");
            circle.Select4(false, null);
        }

        object? raw = drw.CreateDetailViewAt4(xM, yM, 0.0, style, scale1, scale2, label, showType, fullOutline, jaggedOutline, noOutline, shapeIntensity);
        if (raw is not IView dv)
        {
            if (GetBool(p, "allow_command_fallback", false))
                return InvokeCommandFallback(swCommands_e.swCommands_DetailView, "CreateDetailViewAt4 returned null (ensure detail circle is selected).");
            throw new InvalidOperationException("CreateDetailViewAt4 returned null. Select a closed detail profile or pass parent_view + circle_cx_mm/circle_cy_mm/circle_radius_mm.");
        }
        doc.EditRebuild3();
        return ComOk(new()
        {
            ["view_name"] = dv.GetName2(),
            ["label"] = label,
            ["scale_ratio"] = new[] { scale1, scale2 },
        });
    }

    private Dictionary<string, object?> HandleDrawingInsertBomTable(ISldWorks swApp, IModelDoc2 doc, Dictionary<string, JsonElement> p)
    {
        IDrawingDoc drw = RequireDrawing(doc, "drawing_insert_bom_table");
        string? viewName = GetString(p, "view_name");
        IView? view = !string.IsNullOrWhiteSpace(viewName) ? FindDrawingViewByName(drw, viewName) : null;
        if (view is null)
        {
            IView? v = drw.GetFirstView() as IView; // sheet itself
            view = v?.GetNextView() as IView;
        }
        if (view is null)
            throw new InvalidOperationException("No model view found on the drawing sheet to attach a BOM table.");

        bool useAnchor = GetBool(p, "use_anchor_point", true);
        double xM = GetDouble(p, "x_mm", 20.0) * MmToM;
        double yM = GetDouble(p, "y_mm", 280.0) * MmToM;
        int anchorType = (GetString(p, "anchor") ?? "top_left").Trim().ToLowerInvariant() switch
        {
            "top_right" => (int)swBOMConfigurationAnchorType_e.swBOMConfigurationAnchor_TopRight,
            "bottom_left" => (int)swBOMConfigurationAnchorType_e.swBOMConfigurationAnchor_BottomLeft,
            "bottom_right" => (int)swBOMConfigurationAnchorType_e.swBOMConfigurationAnchor_BottomRight,
            _ => (int)swBOMConfigurationAnchorType_e.swBOMConfigurationAnchor_TopLeft,
        };
        int bomType = (GetString(p, "bom_type") ?? "top_level").Trim().ToLowerInvariant() switch
        {
            "parts_only" => (int)swBomType_e.swBomType_PartsOnly,
            "indented" => (int)swBomType_e.swBomType_Indented,
            _ => (int)swBomType_e.swBomType_TopLevelOnly,
        };
        string configName = GetString(p, "config_name") ?? "";
        string tpl = GetString(p, "template_path") ?? ResolveDefaultBomTemplate(swApp);
        bool hidden = GetBool(p, "hidden", false);
        int numbering = GetInt(p, "indented_numbering_type", (int)swNumberingType_e.swNumberingType_Flat);
        bool detailedCutList = GetBool(p, "detailed_cut_list", false);

        object? raw = view.InsertBomTable4(useAnchor, xM, yM, anchorType, bomType, configName, tpl, hidden, numbering, detailedCutList);
        IBomTableAnnotation? bom = raw as IBomTableAnnotation;
        if (bom is null)
        {
            bom = view.InsertBomTable3(useAnchor, xM, yM, anchorType, bomType, configName, tpl, hidden);
        }
        if (bom is null)
            throw new InvalidOperationException($"InsertBomTable4/3 returned null (view='{view.GetName2()}', template='{tpl}').");

        int rows = 0, cols = 0;
        if ((object)bom is ITableAnnotation tbl)
        {
            rows = tbl.RowCount;
            cols = tbl.ColumnCount;
        }
        return ComOk(new()
        {
            ["inserted"] = true,
            ["view_name"] = view.GetName2(),
            ["template_path"] = tpl,
            ["bom_type"] = bomType,
            ["rows"] = rows,
            ["columns"] = cols,
        });
    }

    private Dictionary<string, object?> HandleDrawingAutoBalloon(IModelDoc2 doc, Dictionary<string, JsonElement> p)
    {
        IDrawingDoc drw = RequireDrawing(doc, "drawing_auto_balloon");
        if (GetString(p, "view_name") is string vn)
        {
            doc.ClearSelection2(true);
            if (!doc.Extension.SelectByID2(vn, "DRAWINGVIEW", 0, 0, 0, false, 0, null, 0))
                throw new InvalidOperationException($"Drawing view '{vn}' not found.");
        }

        IAutoBalloonOptions? opts = drw.CreateAutoBalloonOptions();
        if (opts is null)
            throw new InvalidOperationException("CreateAutoBalloonOptions returned null.");

        opts.Layout = (GetString(p, "layout") ?? "square").Trim().ToLowerInvariant() switch
        {
            "circle" => (int)swBalloonLayoutType_e.swDetailingBalloonLayout_Circle,
            "top" => (int)swBalloonLayoutType_e.swDetailingBalloonLayout_Top,
            "bottom" => (int)swBalloonLayoutType_e.swDetailingBalloonLayout_Bottom,
            "left" => (int)swBalloonLayoutType_e.swDetailingBalloonLayout_Left,
            "right" => (int)swBalloonLayoutType_e.swDetailingBalloonLayout_Right,
            _ => (int)swBalloonLayoutType_e.swDetailingBalloonLayout_Square,
        };
        opts.IgnoreMultiple = GetBool(p, "ignore_multiple", true);
        opts.Style = GetInt(p, "style", (int)swBalloonStyle_e.swBS_Circular);
        opts.Size = GetInt(p, "size", (int)swBalloonFit_e.swBF_Tightest);
        opts.LeaderAttachmentToFaces = GetBool(p, "attach_to_faces", false);
        opts.ReverseDirection = GetBool(p, "reverse_direction", false);

        object? res = drw.AutoBalloon5((AutoBalloonOptions)opts);
        int count = res is object[] arr ? arr.Length : (res is not null ? 1 : 0);
        return ComOk(new()
        {
            ["balloon_count"] = count,
            ["ok"] = res is not null,
        });
    }

    private Dictionary<string, object?> HandleDrawingInsertDimensions(IModelDoc2 doc, Dictionary<string, JsonElement> p)
    {
        IDrawingDoc drw = RequireDrawing(doc, "drawing_insert_dimensions");
        bool allViews = GetBool(p, "all_views", true);
        if (!allViews && GetString(p, "view_name") is string vn)
        {
            doc.ClearSelection2(true);
            if (!doc.Extension.SelectByID2(vn, "DRAWINGVIEW", 0, 0, 0, false, 0, null, 0))
                throw new InvalidOperationException($"Drawing view '{vn}' not found.");
        }
        int option = GetInt(p, "option", 0); // 0 = swImportModelItemsFromEntireModel
        int types = p.ContainsKey("types_mask")
            ? GetInt(p, "types_mask", (int)swInsertAnnotation_e.swInsertDimensionsMarkedForDrawing)
            : (int)(swInsertAnnotation_e.swInsertDimensionsMarkedForDrawing | swInsertAnnotation_e.swInsertDimensions);
        bool dupDims = GetBool(p, "eliminate_duplicates", true);
        bool hiddenFeatureDims = GetBool(p, "hidden_feature_dims", false);
        bool usePlacementInSketch = GetBool(p, "use_placement_in_sketch", true);

        object? inserted = drw.InsertModelAnnotations3(option, types, allViews, dupDims, hiddenFeatureDims, usePlacementInSketch);
        int count = inserted is object[] arr ? arr.Length : (inserted is not null ? 1 : 0);
        return ComOk(new()
        {
            ["inserted_count"] = count,
            ["all_views"] = allViews,
            ["types_mask"] = types,
        });
    }

    private Dictionary<string, object?> HandleDrawingListSheets(IModelDoc2 doc)
    {
        IDrawingDoc drw = RequireDrawing(doc, "drawing_list_sheets");
        string[] names = (drw.GetSheetNames() as string[]) ?? Array.Empty<string>();
        ISheet? cur = drw.GetCurrentSheet() as ISheet;
        string activeName = cur?.GetName() ?? "";
        var sheets = new List<Dictionary<string, object?>>();
        foreach (string n in names)
        {
            sheets.Add(new()
            {
                ["name"] = n,
                ["active"] = string.Equals(n, activeName, StringComparison.OrdinalIgnoreCase),
            });
        }
        if (cur?.GetProperties2() is double[] props && props.Length >= 7)
        {
            return ComOk(new()
            {
                ["active_sheet"] = activeName,
                ["sheet_count"] = names.Length,
                ["sheets"] = sheets,
                ["active_scale"] = new[] { props[2], props[3] },
                ["active_size_mm"] = new[] { Math.Round(props[5] * 1000.0, 2), Math.Round(props[6] * 1000.0, 2) },
            });
        }
        return ComOk(new()
        {
            ["active_sheet"] = activeName,
            ["sheet_count"] = names.Length,
            ["sheets"] = sheets,
        });
    }

    private Dictionary<string, object?> HandleDrawingAddSheet(IModelDoc2 doc, Dictionary<string, JsonElement> p)
    {
        IDrawingDoc drw = RequireDrawing(doc, "drawing_add_sheet");
        string name = GetString(p, "name") ?? $"Sheet{((drw.GetSheetNames() as string[])?.Length ?? 0) + 1}";
        int paperSize = GetInt(p, "paper_size", (int)swDwgPaperSizes_e.swDwgPaperA3size);
        int templateIn = GetInt(p, "template_type", (int)swDwgTemplates_e.swDwgTemplateA3size);
        double s1 = GetDouble(p, "scale_num", 1.0);
        double s2 = GetDouble(p, "scale_den", 1.0);
        bool firstAngle = GetBool(p, "first_angle", false);
        string tplName = GetString(p, "sheet_format_path") ?? "";
        double wM = GetDouble(p, "width_mm", 420.0) * MmToM;
        double hM = GetDouble(p, "height_mm", 297.0) * MmToM;

        bool ok = drw.NewSheet3(name, paperSize, templateIn, s1, s2, firstAngle, tplName, wM, hM, "Default");
        if (!ok)
            throw new InvalidOperationException($"NewSheet3 failed for sheet '{name}'.");
        return ComOk(new()
        {
            ["name"] = name,
            ["created"] = true,
            ["scale_ratio"] = new[] { s1, s2 },
        });
    }

    private Dictionary<string, object?> HandleDrawingActivateSheet(IModelDoc2 doc, Dictionary<string, JsonElement> p)
    {
        IDrawingDoc drw = RequireDrawing(doc, "drawing_activate_sheet");
        string name = GetString(p, "name") ?? throw new ArgumentException("name is required.");
        bool ok = drw.ActivateSheet(name);
        if (!ok)
            throw new InvalidOperationException($"ActivateSheet failed for '{name}'.");
        return ComOk(new() { ["name"] = name, ["activated"] = true });
    }

    private Dictionary<string, object?> HandleDrawingSetSheetScale(IModelDoc2 doc, Dictionary<string, JsonElement> p)
    {
        IDrawingDoc drw = RequireDrawing(doc, "drawing_set_sheet_scale");
        double num = GetDouble(p, "numerator", 1.0);
        double den = GetDouble(p, "denominator", 1.0);
        if (num <= 0 || den <= 0)
            throw new ArgumentException("numerator and denominator must both be positive.");
        if (GetString(p, "sheet_name") is string sn && !drw.ActivateSheet(sn))
            throw new InvalidOperationException($"Sheet '{sn}' could not be activated.");
        ISheet sheet = drw.GetCurrentSheet() as ISheet ?? throw new InvalidOperationException("No active drawing sheet.");
        bool ok = sheet.SetScale(num, den, GetBool(p, "scale_anno_position", true), GetBool(p, "scale_anno_text_height", false));
        doc.EditRebuild3();
        return ComOk(new()
        {
            ["sheet_name"] = sheet.GetName(),
            ["numerator"] = num,
            ["denominator"] = den,
            ["ok"] = ok,
        });
    }

    private Dictionary<string, object?> HandleDrawingInsertNote(IModelDoc2 doc, Dictionary<string, JsonElement> p)
    {
        RequireDrawing(doc, "drawing_insert_note");
        string text = GetString(p, "text") ?? throw new ArgumentException("text is required.");
        double xM = GetDouble(p, "x_mm", 50.0) * MmToM;
        double yM = GetDouble(p, "y_mm", 50.0) * MmToM;
        double angleRad = GetDouble(p, "angle_deg", 0.0) * Math.PI / 180.0;

        INote? note = doc.InsertNote(text) as INote;
        if (note is null)
            throw new InvalidOperationException("IModelDoc2.InsertNote returned null.");

        if (p.ContainsKey("height_mm"))
            note.SetHeight(GetDouble(p, "height_mm", 3.5) * MmToM);
        if (Math.Abs(angleRad) > 1e-9)
            note.Angle = angleRad;
        if (note.GetAnnotation() is IAnnotation ann)
            ann.SetPosition(xM, yM, 0.0);

        doc.GraphicsRedraw2();
        return ComOk(new()
        {
            ["note_name"] = note.GetName(),
            ["text"] = text,
            ["position_mm"] = new[] { xM * 1000.0, yM * 1000.0 },
        });
    }

    private Dictionary<string, object?> HandleDrawingExportDxf(IModelDoc2 doc, Dictionary<string, JsonElement> p)
    {
        RequireDrawing(doc, "drawing_export_dxf");
        string outPath = GetString(p, "output_path") ?? throw new ArgumentException("output_path is required.");
        if (!outPath.EndsWith(".dxf", StringComparison.OrdinalIgnoreCase) && !outPath.EndsWith(".dwg", StringComparison.OrdinalIgnoreCase))
            outPath += ".dxf";
        Directory.CreateDirectory(Path.GetDirectoryName(Path.GetFullPath(outPath)) ?? ".");
        int errs = 0, warns = 0;
        bool ok = doc.Extension.SaveAs3(
            outPath,
            (int)swSaveAsVersion_e.swSaveAsCurrentVersion,
            (int)swSaveAsOptions_e.swSaveAsOptions_Silent,
            null,
            null,
            ref errs,
            ref warns);
        return ComOk(new()
        {
            ["exported"] = ok,
            ["output_path"] = outPath,
            ["errors"] = errs,
            ["warnings"] = warns,
        });
    }

    private Dictionary<string, object?> HandleDrawingExportPdf(IModelDoc2 doc, Dictionary<string, JsonElement> p)
    {
        RequireDrawing(doc, "drawing_export_pdf");
        string outPath = GetString(p, "output_path") ?? throw new ArgumentException("output_path is required.");
        if (!outPath.EndsWith(".pdf", StringComparison.OrdinalIgnoreCase))
            outPath += ".pdf";
        Directory.CreateDirectory(Path.GetDirectoryName(Path.GetFullPath(outPath)) ?? ".");
        int errs = 0, warns = 0;
        bool ok = doc.Extension.SaveAs3(
            outPath,
            (int)swSaveAsVersion_e.swSaveAsCurrentVersion,
            (int)swSaveAsOptions_e.swSaveAsOptions_Silent,
            null,
            null,
            ref errs,
            ref warns);
        return ComOk(new()
        {
            ["exported"] = ok,
            ["output_path"] = outPath,
            ["errors"] = errs,
            ["warnings"] = warns,
        });
    }

    #endregion

    #region 2. Sheet Metal

    private Dictionary<string, object?> HandleSmBaseFlange(IModelDoc2 doc, Dictionary<string, JsonElement> p)
    {
        RequirePart(doc, "sm_base_flange");
        double thickM = GetDouble(p, "thickness_mm", 2.0) * MmToM;
        double bendRadM = GetDouble(p, "bend_radius_mm", 2.0) * MmToM;
        double d1M = GetDouble(p, "depth_mm", 50.0) * MmToM;
        double d2M = GetDouble(p, "depth2_mm", 0.0) * MmToM;
        bool thickenDir = GetBool(p, "reverse_thickness", false);
        bool flipExtrude = GetBool(p, "flip_extrude", false);
        double kFactor = GetDouble(p, "k_factor", 0.5);
        int end1 = MapEndCondition(GetString(p, "end_condition"), (int)swEndConditions_e.swEndCondBlind);
        int reliefType = GetInt(p, "relief_type", (int)swSheetMetalReliefTypes_e.swSheetMetalReliefRectangular);
        double reliefRatio = GetDouble(p, "relief_ratio", 0.5);
        bool useDefaultRelief = GetBool(p, "use_default_relief", true);
        double reliefWidthM = GetDouble(p, "relief_width_mm", 0.0) * MmToM;
        double reliefDepthM = GetDouble(p, "relief_depth_mm", 0.0) * MmToM;

        if (GetString(p, "sketch_name") is string skName)
        {
            doc.ClearSelection2(true);
            if (!doc.Extension.SelectByID2(skName, "SKETCH", 0, 0, 0, false, 0, null, 0))
                throw new InvalidOperationException($"Sketch '{skName}' not found.");
        }

        CustomBendAllowance cba = doc.FeatureManager.CreateCustomBendAllowance();
        cba.Type = (int)swBendAllowanceTypes_e.swBendAllowanceKFactor;
        cba.KFactor = kFactor;

        IFeature? feat = doc.FeatureManager.InsertSheetMetalBaseFlange2(
            thickM, thickenDir, bendRadM, d1M, d2M, flipExtrude,
            end1, (int)swEndConditions_e.swEndCondBlind, 0, cba,
            useDefaultRelief, reliefType, reliefWidthM, reliefDepthM, reliefRatio, true,
            GetBool(p, "merge", true), true, true);
        doc.ClearSelection2(true);
        if (feat is null)
        {
            if (GetBool(p, "allow_command_fallback", true))
                return InvokeCommandFallback(swCommands_e.swCommands_BaseFlangeTab, "InsertSheetMetalBaseFlange2 returned null (verify sketch selected).");
            throw new InvalidOperationException("InsertSheetMetalBaseFlange2 returned null.");
        }
        return ComOk(new()
        {
            ["feature"] = feat.Name,
            ["thickness_mm"] = thickM * 1000.0,
            ["bend_radius_mm"] = bendRadM * 1000.0,
            ["k_factor"] = kFactor,
        });
    }

    private Dictionary<string, object?> HandleSmEdgeFlange(IModelDoc2 doc, Dictionary<string, JsonElement> p)
    {
        RequirePart(doc, "sm_edge_flange");
        double angleRad = GetDouble(p, "angle_deg", 90.0) * Math.PI / 180.0;
        double bendRadM = GetDouble(p, "bend_radius_mm", 2.0) * MmToM;
        double offsetM = GetDouble(p, "length_mm", 25.0) * MmToM;
        int bendPos = GetInt(p, "bend_position", (int)swFlangePositionTypes_e.swFlangePositionTypeMaterialInside);
        int reliefType = GetInt(p, "relief_type", (int)swSheetMetalReliefTypes_e.swSheetMetalReliefRectangular);
        double reliefRatio = GetDouble(p, "relief_ratio", 0.5);

        bool selected = TrySelectRay(doc.Extension, p, "edge_ray", (int)swSelectType_e.swSelEDGES, false, 0);
        if (!selected && GetString(p, "edge_name") is string en)
        {
            doc.ClearSelection2(true);
            selected = doc.Extension.SelectByID2(en, "EDGE", 0, 0, 0, false, 0, null, 0);
        }

        var selMgr = (ISelectionMgr)doc.SelectionManager;
        if (selMgr.GetSelectedObject6(1, -1) is not IEdge edge)
            return InvokeCommandFallback(swCommands_e.swCommands_EdgeFlange, "No IEdge selected for InsertSheetMetalEdgeFlange2; launched interactive Edge Flange command.");

        IFeature? flangeSketch = doc.InsertSketchForEdgeFlange(edge, angleRad, GetBool(p, "flip_dir", false)) as IFeature;
        if (flangeSketch is null)
            return InvokeCommandFallback(swCommands_e.swCommands_EdgeFlange, "InsertSketchForEdgeFlange returned null; launched interactive Edge Flange command.");

        CustomBendAllowance cba = doc.FeatureManager.CreateCustomBendAllowance();
        cba.Type = (int)swBendAllowanceTypes_e.swBendAllowanceKFactor;
        cba.KFactor = GetDouble(p, "k_factor", 0.5);

        IFeature? feat = doc.FeatureManager.InsertSheetMetalEdgeFlange2(
            new object[] { edge },
            new object[] { flangeSketch },
            GetInt(p, "boolean_options", 0),
            angleRad,
            bendRadM,
            bendPos,
            offsetM,
            reliefType,
            reliefRatio,
            GetDouble(p, "relief_width_mm", 0.0) * MmToM,
            GetDouble(p, "relief_depth_mm", 0.0) * MmToM,
            0,
            cba);
        doc.ClearSelection2(true);
        if (feat is null)
            return InvokeCommandFallback(swCommands_e.swCommands_EdgeFlange, "InsertSheetMetalEdgeFlange2 returned null; launched interactive Edge Flange command.");

        return ComOk(new()
        {
            ["feature"] = feat.Name,
            ["angle_deg"] = angleRad * 180.0 / Math.PI,
            ["length_mm"] = offsetM * 1000.0,
        });
    }

    private Dictionary<string, object?> HandleSmHem(IModelDoc2 doc, Dictionary<string, JsonElement> p)
    {
        RequirePart(doc, "sm_hem");
        int hemType = (GetString(p, "hem_type") ?? "closed").Trim().ToLowerInvariant() switch
        {
            "open" => (int)swHemTypes_e.swHemTypeOpen,
            "teardrop" => (int)swHemTypes_e.swHemTypeTearDrop,
            "rolled" => (int)swHemTypes_e.swHemTypeRolled,
            "double" => (int)swHemTypes_e.swHemTypeDouble,
            _ => (int)swHemTypes_e.swHemTypeClosed,
        };
        int pos = (GetString(p, "position") ?? "inside").Trim().ToLowerInvariant() == "outside"
            ? (int)swHemPositionTypes_e.swHemPositionTypeOutside
            : (int)swHemPositionTypes_e.swHemPositionTypeInside;
        bool rev = GetBool(p, "reverse", false);
        double lenM = GetDouble(p, "length_mm", 10.0) * MmToM;
        double gapM = GetDouble(p, "gap_mm", 1.0) * MmToM;
        double angleRad = GetDouble(p, "angle_deg", 180.0) * Math.PI / 180.0;
        double radM = GetDouble(p, "radius_mm", 1.0) * MmToM;
        double miterGapM = GetDouble(p, "miter_gap_mm", 0.5) * MmToM;

        if (!TrySelectRay(doc.Extension, p, "edge_ray", (int)swSelectType_e.swSelEDGES, false, 0) &&
            GetString(p, "edge_name") is string en)
        {
            doc.ClearSelection2(true);
            doc.Extension.SelectByID2(en, "EDGE", 0, 0, 0, false, 0, null, 0);
        }

        CustomBendAllowance cba = doc.FeatureManager.CreateCustomBendAllowance();
        cba.Type = (int)swBendAllowanceTypes_e.swBendAllowanceKFactor;
        cba.KFactor = GetDouble(p, "k_factor", 0.5);

        IFeature? feat = doc.FeatureManager.InsertSheetMetalHem2(
            hemType, pos, rev, lenM, gapM, angleRad, radM, miterGapM, cba,
            GetBool(p, "use_default_relief", true),
            GetInt(p, "relief_type", (int)swSheetMetalReliefTypes_e.swSheetMetalReliefRectangular),
            0, true, GetDouble(p, "relief_ratio", 0.5), 0.0, 0.0);
        doc.ClearSelection2(true);
        if (feat is null)
            return InvokeCommandFallback(swCommands_e.swCommands_Hem, "InsertSheetMetalHem2 returned null (verify sheet metal edge selected).");
        return ComOk(new() { ["feature"] = feat.Name, ["hem_type"] = hemType, ["length_mm"] = lenM * 1000.0 });
    }

    private Dictionary<string, object?> HandleSmMiterFlange(IModelDoc2 doc, Dictionary<string, JsonElement> p)
    {
        RequirePart(doc, "sm_miter_flange");
        if (GetString(p, "sketch_name") is string skName)
        {
            doc.ClearSelection2(true);
            doc.Extension.SelectByID2(skName, "SKETCH", 0, 0, 0, false, 0, null, 0);
            var edges = GetStringArray(p, "edge_names");
            SelectNamesWithMark(doc.Extension, edges, "EDGE", 0, appendStart: true);
        }
        CustomBendAllowance cba = doc.FeatureManager.CreateCustomBendAllowance();
        cba.Type = (int)swBendAllowanceTypes_e.swBendAllowanceKFactor;
        cba.KFactor = GetDouble(p, "k_factor", 0.5);

        IFeature? feat = doc.FeatureManager.InsertSheetMetalMiterFlange(
            GetBool(p, "use_default_radius", true),
            GetDouble(p, "bend_radius_mm", 2.0) * MmToM,
            GetDouble(p, "rip_gap_mm", 0.5) * MmToM,
            GetBool(p, "use_default_relief", true),
            true,
            GetDouble(p, "relief_ratio", 0.5),
            GetDouble(p, "relief_width_mm", 0.0) * MmToM,
            GetDouble(p, "relief_depth_mm", 0.0) * MmToM,
            GetInt(p, "relief_type", (int)swSheetMetalReliefTypes_e.swSheetMetalReliefRectangular),
            GetBool(p, "trim_side_bends", false),
            GetInt(p, "flange_position", (int)swFlangePositionTypes_e.swFlangePositionTypeMaterialInside),
            GetDouble(p, "offset_start_mm", 0.0) * MmToM,
            GetDouble(p, "offset_end_mm", 0.0) * MmToM,
            cba);
        doc.ClearSelection2(true);
        if (feat is null)
            return InvokeCommandFallback(swCommands_e.swCommands_MiterFlange, "InsertSheetMetalMiterFlange returned null (requires miter profile sketch + sheet edges).");
        return ComOk(new() { ["feature"] = feat.Name });
    }

    private Dictionary<string, object?> HandleSmSketchedBend(IModelDoc2 doc, Dictionary<string, JsonElement> p)
    {
        RequirePart(doc, "sm_sketched_bend");
        if (GetString(p, "sketch_name") is string skName)
        {
            doc.ClearSelection2(true);
            doc.Extension.SelectByID2(skName, "SKETCH", 0, 0, 0, false, 0, null, 0);
        }
        TrySelectRay(doc.Extension, p, "fixed_face_ray", (int)swSelectType_e.swSelFACES, true, 0);

        CustomBendAllowance cba = doc.FeatureManager.CreateCustomBendAllowance();
        cba.Type = (int)swBendAllowanceTypes_e.swBendAllowanceKFactor;
        cba.KFactor = GetDouble(p, "k_factor", 0.5);

        IFeature? feat = doc.FeatureManager.InsertSheetMetal3dBend(
            GetDouble(p, "angle_deg", 90.0) * Math.PI / 180.0,
            GetBool(p, "use_default_radius", true),
            GetDouble(p, "bend_radius_mm", 2.0) * MmToM,
            GetBool(p, "flip_dir", false),
            (short)GetInt(p, "bend_position", 0),
            cba);
        doc.ClearSelection2(true);
        if (feat is null)
            return InvokeCommandFallback(swCommands_e.swCommands_SketchedBend, "InsertSheetMetal3dBend returned null; launched interactive Sketched Bend command.");
        return ComOk(new() { ["feature"] = feat.Name });
    }

    private Dictionary<string, object?> HandleSmFoldUnfold(IModelDoc2 doc, Dictionary<string, JsonElement> p)
    {
        RequirePart(doc, "sm_fold_unfold");
        string mode = (GetString(p, "mode") ?? "toggle_flat").Trim().ToLowerInvariant();
        if (mode is "flatten" or "unflatten" or "toggle_flat")
        {
            int curState = doc.GetBendState();
            int target = mode switch
            {
                "flatten" => (int)swSMBendState_e.swSMBendStateFlattened,
                "unflatten" => (int)swSMBendState_e.swSMBendStateFolded,
                _ => curState == (int)swSMBendState_e.swSMBendStateFlattened
                    ? (int)swSMBendState_e.swSMBendStateFolded
                    : (int)swSMBendState_e.swSMBendStateFlattened,
            };
            int rc = doc.SetBendState(target);
            doc.EditRebuild3();
            return ComOk(new()
            {
                ["mode"] = mode,
                ["bend_state_before"] = curState,
                ["bend_state_after"] = doc.GetBendState(),
                ["result_code"] = rc,
            });
        }

        if (mode == "unfold")
        {
            int before = CountTopLevelFeatures(doc);
            doc.InsertSheetMetalUnfold();
            if (CountTopLevelFeatures(doc) > before)
                return ComOk(new() { ["mode"] = "unfold", ["feature"] = GetLastFeature(doc)?.Name });
            return InvokeCommandFallback(swCommands_e.swCommands_Unfold, "InsertSheetMetalUnfold requires fixed face + bend selections; launched Unfold command.");
        }

        if (mode == "fold")
        {
            int before = CountTopLevelFeatures(doc);
            doc.InsertSheetMetalFold();
            if (CountTopLevelFeatures(doc) > before)
                return ComOk(new() { ["mode"] = "fold", ["feature"] = GetLastFeature(doc)?.Name });
            return InvokeCommandFallback(swCommands_e.swCommands_Fold, "InsertSheetMetalFold requires fixed face + bend selections; launched Fold command.");
        }

        throw new ArgumentException($"Invalid mode '{mode}'. Use 'flatten', 'unflatten', 'toggle_flat', 'unfold', or 'fold'.");
    }

    private Dictionary<string, object?> HandleSmConvertToSheetMetal(IModelDoc2 doc, Dictionary<string, JsonElement> p)
    {
        RequirePart(doc, "sm_convert_to_sheet_metal");
        double thickM = GetDouble(p, "thickness_mm", 2.0) * MmToM;
        double radM = GetDouble(p, "bend_radius_mm", 2.0) * MmToM;
        double gapM = GetDouble(p, "gap_mm", 0.5) * MmToM;
        bool revThick = GetBool(p, "reverse_thickness", false);
        bool findBends = GetBool(p, "find_bends", true);
        int reliefType = GetInt(p, "relief_type", (int)swSheetMetalReliefTypes_e.swSheetMetalReliefRectangular);
        double reliefRatio = GetDouble(p, "relief_ratio", 0.5);
        bool keepBody = GetBool(p, "keep_body", false);

        TrySelectRay(doc.Extension, p, "fixed_face_ray", (int)swSelectType_e.swSelFACES, false, 0);

        bool ok = doc.FeatureManager.InsertConvertToSheetMetal2(
            thickM, revThick, findBends, radM, gapM, reliefType, reliefRatio, 0, 0.5, keepBody);
        doc.ClearSelection2(true);
        if (!ok)
            return InvokeCommandFallback(swCommands_e.swCommands_Sm_Convert_To_Sheetmetal, "InsertConvertToSheetMetal2 returned false (ensure fixed face & bend edges are selected).");
        doc.EditRebuild3();
        return ComOk(new()
        {
            ["converted"] = true,
            ["thickness_mm"] = thickM * 1000.0,
            ["bend_radius_mm"] = radM * 1000.0,
        });
    }

    private Dictionary<string, object?> HandleSmSetBendAllowance(IModelDoc2 doc, Dictionary<string, JsonElement> p)
    {
        RequirePart(doc, "sm_set_bend_allowance");
        double kFactor = GetDouble(p, "k_factor", 0.5);
        int baType = (GetString(p, "type") ?? "k_factor").Trim().ToLowerInvariant() switch
        {
            "bend_allowance" or "direct" => (int)swBendAllowanceTypes_e.swBendAllowanceDirect,
            "bend_deduction" or "deduction" => (int)swBendAllowanceTypes_e.swBendAllowanceDeduction,
            _ => (int)swBendAllowanceTypes_e.swBendAllowanceKFactor,
        };
        double valMm = GetDouble(p, "value_mm", 0.0);

        IFeature? targetFeat = GetString(p, "feature_name") is string fn ? FindFeatureByNameSafe(doc, fn) : null;
        if (targetFeat is null)
        {
            IFeature? f = doc.FirstFeature() as IFeature;
            while (f is not null)
            {
                if (f.GetTypeName2() == "SheetMetal")
                {
                    targetFeat = f;
                    break;
                }
                f = f.GetNextFeature() as IFeature;
            }
        }
        if (targetFeat is null)
            throw new InvalidOperationException("No SheetMetal feature found in active part.");

        if (targetFeat.GetDefinition() is not ISheetMetalFeatureData smData)
            throw new InvalidOperationException($"Feature '{targetFeat.Name}' does not expose ISheetMetalFeatureData.");

        CustomBendAllowance cba = smData.GetCustomBendAllowance() ?? doc.FeatureManager.CreateCustomBendAllowance();
        cba.Type = baType;
        if (baType == (int)swBendAllowanceTypes_e.swBendAllowanceKFactor)
        {
            cba.KFactor = kFactor;
            smData.KFactor = kFactor;
        }
        else if (baType == (int)swBendAllowanceTypes_e.swBendAllowanceDirect)
        {
            cba.BendAllowance = valMm * MmToM;
            smData.BendAllowance = valMm * MmToM;
        }
        else
        {
            cba.BendDeduction = valMm * MmToM;
        }
        smData.SetCustomBendAllowance(cba);
        bool ok = targetFeat.ModifyDefinition(smData, doc, null);
        doc.EditRebuild3();
        return ComOk(new()
        {
            ["feature"] = targetFeat.Name,
            ["type"] = baType,
            ["k_factor"] = kFactor,
            ["value_mm"] = valMm,
            ["ok"] = ok,
        });
    }

    private Dictionary<string, object?> HandleSmExportFlatDxf(IModelDoc2 doc, Dictionary<string, JsonElement> p)
    {
        IPartDoc part = RequirePart(doc, "sm_export_flat_dxf");
        string outPath = GetString(p, "output_path") ?? throw new ArgumentException("output_path is required.");
        if (!outPath.EndsWith(".dxf", StringComparison.OrdinalIgnoreCase) && !outPath.EndsWith(".dwg", StringComparison.OrdinalIgnoreCase))
            outPath += ".dxf";
        Directory.CreateDirectory(Path.GetDirectoryName(Path.GetFullPath(outPath)) ?? ".");

        string modelPath = doc.GetPathName();
        if (string.IsNullOrWhiteSpace(modelPath))
            throw new InvalidOperationException("Save the sheet metal part before exporting flat-pattern DXF.");

        int smOptions = GetInt(p, "sheet_metal_options", 1 | 4); // 1=geometry, 4=bend lines
        bool ok = part.ExportToDWG2(
            outPath,
            modelPath,
            (int)swExportToDWG_e.swExportToDWG_ExportSheetMetal,
            true,
            new double[12],
            false,
            false,
            smOptions,
            null);
        string method = "ExportToDWG2";
        if (!ok)
        {
            ok = part.ExportFlatPatternView(outPath, 1);
            method = "ExportFlatPatternView";
        }
        return ComOk(new()
        {
            ["exported"] = ok,
            ["output_path"] = outPath,
            ["method"] = method,
            ["sheet_metal_options"] = smOptions,
        });
    }

    private Dictionary<string, object?> HandleSmGetBendInfo(IModelDoc2 doc)
    {
        RequirePart(doc, "sm_get_bend_info");
        var bends = new List<Dictionary<string, object?>>();
        var smParams = new List<Dictionary<string, object?>>();

        IFeature? f = doc.FirstFeature() as IFeature;
        while (f is not null)
        {
            string tname = f.GetTypeName2() ?? "";
            if (tname == "SheetMetal" && f.GetDefinition() is ISheetMetalFeatureData smd)
            {
                smParams.Add(new()
                {
                    ["feature"] = f.Name,
                    ["thickness_mm"] = Math.Round(smd.Thickness * 1000.0, 4),
                    ["bend_radius_mm"] = Math.Round(smd.BendRadius * 1000.0, 4),
                    ["k_factor"] = smd.KFactor,
                    ["bend_allowance_type"] = smd.BendAllowanceType,
                    ["bend_allowance_mm"] = Math.Round(smd.BendAllowance * 1000.0, 4),
                });
            }
            else if (tname == "OneBend" && f.GetDefinition() is IOneBendFeatureData obd)
            {
                bends.Add(new()
                {
                    ["feature"] = f.Name,
                    ["bend_radius_mm"] = Math.Round(obd.BendRadius * 1000.0, 4),
                    ["bend_angle_deg"] = Math.Round(obd.BendAngle * 180.0 / Math.PI, 3),
                    ["k_factor"] = obd.KFactor,
                    ["bend_down"] = obd.BendDown,
                    ["bend_order"] = obd.BendOrder,
                });
            }
            IFeature? sub = f.GetFirstSubFeature() as IFeature;
            while (sub is not null)
            {
                if (sub.GetTypeName2() == "OneBend" && sub.GetDefinition() is IOneBendFeatureData sobd)
                {
                    bends.Add(new()
                    {
                        ["feature"] = sub.Name,
                        ["parent"] = f.Name,
                        ["bend_radius_mm"] = Math.Round(sobd.BendRadius * 1000.0, 4),
                        ["bend_angle_deg"] = Math.Round(sobd.BendAngle * 180.0 / Math.PI, 3),
                        ["k_factor"] = sobd.KFactor,
                        ["bend_down"] = sobd.BendDown,
                        ["bend_order"] = sobd.BendOrder,
                    });
                }
                sub = sub.GetNextSubFeature() as IFeature;
            }
            f = f.GetNextFeature() as IFeature;
        }
        return ComOk(new()
        {
            ["bend_state"] = doc.GetBendState(),
            ["sheet_metal_features"] = smParams,
            ["bend_count"] = bends.Count,
            ["bends"] = bends,
        });
    }

    #endregion

    #region 3. Weldments & Structure

    private Dictionary<string, object?> HandleWeldmentEnable(IModelDoc2 doc)
    {
        RequirePart(doc, "weldment_enable");
        IFeature? feat = doc.FeatureManager.InsertWeldmentFeature();
        if (feat is null)
            throw new InvalidOperationException("InsertWeldmentFeature returned null (part may already be a weldment or contain conflicting state).");
        doc.EditRebuild3();
        return ComOk(new() { ["feature"] = feat.Name, ["weldment_enabled"] = true });
    }

    private Dictionary<string, object?> HandleWeldmentListCutList(IModelDoc2 doc)
    {
        RequirePart(doc, "weldment_list_cut_list");
        var folders = new List<Dictionary<string, object?>>();
        IFeature? f = doc.FirstFeature() as IFeature;
        while (f is not null)
        {
            if (f.GetTypeName2() == "CutListFolder" && f.GetSpecificFeature2() is IBodyFolder bf)
            {
                var bodyNames = new List<string>();
                if (bf.GetBodies() is object[] bodies)
                {
                    foreach (object? bo in bodies)
                        if (bo is IBody2 b) bodyNames.Add(b.Name);
                }
                var props = new Dictionary<string, string>();
                if (f.CustomPropertyManager is ICustomPropertyManager cpm && cpm.GetNames() is string[] names)
                {
                    foreach (string n in names)
                    {
                        cpm.Get4(n, false, out string val, out string resolved);
                        props[n] = resolved ?? val ?? "";
                    }
                }
                folders.Add(new()
                {
                    ["name"] = f.Name,
                    ["body_count"] = bf.GetBodyCount(),
                    ["bodies"] = bodyNames,
                    ["auto_cut_list"] = bf.GetAutomaticCutList(),
                    ["properties"] = props,
                });
            }
            f = f.GetNextFeature() as IFeature;
        }
        return ComOk(new()
        {
            ["cut_list_count"] = folders.Count,
            ["cut_lists"] = folders,
        });
    }

    private Dictionary<string, object?> HandleWeldmentUpdateCutList(IModelDoc2 doc)
    {
        RequirePart(doc, "weldment_update_cut_list");
        int updated = 0;
        IFeature? f = doc.FirstFeature() as IFeature;
        while (f is not null)
        {
            string t = f.GetTypeName2() ?? "";
            if ((t is "SolidBodyFolder" or "CutListFolder") && f.GetSpecificFeature2() is IBodyFolder bf)
            {
                if (bf.UpdateCutList()) updated++;
            }
            f = f.GetNextFeature() as IFeature;
        }
        doc.EditRebuild3();
        return ComOk(new() { ["folders_updated"] = updated });
    }

    private Dictionary<string, object?> HandleWeldmentInsertStructuralMember(IModelDoc2 doc, Dictionary<string, JsonElement> p)
    {
        RequirePart(doc, "weldment_insert_structural_member");
        string? profilePath = GetString(p, "profile_path");
        string sketchName = GetString(p, "sketch_name") ?? "";
        if (string.IsNullOrWhiteSpace(profilePath) || !File.Exists(profilePath))
            return InvokeCommandFallback(swCommands_e.swCommands_StructuralMember, "Valid .sldlfp profile_path not provided; launched Structural Member dialog.");

        if (!string.IsNullOrWhiteSpace(sketchName) && FindFeatureByNameSafe(doc, sketchName) is IFeature skFeat && skFeat.GetSpecificFeature2() is ISketch sk)
        {
            var segs = sk.GetSketchSegments() as object[];
            if (segs is null || segs.Length == 0)
                throw new InvalidOperationException($"Sketch '{sketchName}' contains no segments.");
            StructuralMemberGroup? grp = doc.FeatureManager.CreateStructuralMemberGroup();
            if (grp is null)
                return InvokeCommandFallback(swCommands_e.swCommands_StructuralMember, "CreateStructuralMemberGroup returned null.");
            grp.Segments = segs;
            grp.Angle = GetDouble(p, "angle_deg", 0.0) * Math.PI / 180.0;
            grp.ApplyCornerTreatment = GetBool(p, "apply_corner_treatment", true);
            grp.CornerTreatmentType = GetInt(p, "corner_treatment_type", 0);
            grp.GapWithinGroup = GetDouble(p, "gap_within_group_mm", 0.0) * MmToM;
            grp.GapForOtherGroups = GetDouble(p, "gap_other_groups_mm", 0.0) * MmToM;
            grp.MirrorProfile = GetBool(p, "mirror_profile", false);

            IFeature? feat = doc.FeatureManager.InsertStructuralWeldment5(
                profilePath,
                GetInt(p, "connected_segments_option", 0),
                GetBool(p, "allow_protrusion", false),
                new object[] { grp },
                GetString(p, "config_name") ?? "");
            if (feat is null)
                return InvokeCommandFallback(swCommands_e.swCommands_StructuralMember, "InsertStructuralWeldment5 returned null; verify profile path and sketch segments.");
            doc.EditRebuild3();
            return ComOk(new() { ["feature"] = feat.Name, ["profile_path"] = profilePath, ["sketch_name"] = sketchName });
        }
        return InvokeCommandFallback(swCommands_e.swCommands_StructuralMember, "sketch_name not provided or not found; launched Structural Member dialog.");
    }

    private Dictionary<string, object?> HandleWeldmentTrimExtend(IModelDoc2 doc, Dictionary<string, JsonElement> p)
    {
        IPartDoc part = RequirePart(doc, "weldment_trim_extend");
        var trimNames = GetStringArray(p, "bodies_to_trim");
        var toolNames = GetStringArray(p, "trimming_bodies");
        if (trimNames.Count == 0 || toolNames.Count == 0)
            return InvokeCommandFallback(swCommands_e.swCommands_TrimExtend, "bodies_to_trim and trimming_bodies required for COM call; launched Trim/Extend dialog.");

        var trimBodies = GetBodiesByNames(part, trimNames, (int)swBodyType_e.swSolidBody).Cast<object>().ToArray();
        var toolBodies = GetBodiesByNames(part, toolNames, (int)swBodyType_e.swSolidBody).Cast<object>().ToArray();
        if (trimBodies.Length == 0 || toolBodies.Length == 0)
            throw new InvalidOperationException("One or more specified solid bodies were not found in the active part.");

        IFeature? feat = doc.FeatureManager.InsertWeldmentTrimFeature2(
            GetInt(p, "end_condition", 0),
            GetInt(p, "options", 0),
            GetDouble(p, "gap_mm", 0.0) * MmToM,
            trimBodies,
            toolBodies);
        if (feat is null)
            return InvokeCommandFallback(swCommands_e.swCommands_TrimExtend, "InsertWeldmentTrimFeature2 returned null.");
        doc.EditRebuild3();
        return ComOk(new() { ["feature"] = feat.Name });
    }

    private Dictionary<string, object?> HandleWeldmentEndCap(IModelDoc2 doc, Dictionary<string, JsonElement> p)
    {
        RequirePart(doc, "weldment_end_cap");
        bool selected = TrySelectRay(doc.Extension, p, "face_ray", (int)swSelectType_e.swSelFACES, false, 0);
        if (!selected)
            selected = SelectNamesWithMark(doc.Extension, GetStringArray(p, "face_names"), "FACE", 0, false) > 0;

        IFeature? feat = doc.FeatureManager.InsertEndCapFeature3(
            GetDouble(p, "thickness_mm", 5.0) * MmToM,
            GetBool(p, "use_offset", false),
            GetBool(p, "chamfer", false),
            GetDouble(p, "offset_mm", 0.0) * MmToM,
            GetDouble(p, "thickness_ratio", 0.5),
            GetDouble(p, "chamfer_mm", 1.0) * MmToM,
            GetBool(p, "corner_treatment", false),
            GetDouble(p, "depth_offset_mm", 0.0) * MmToM,
            GetBool(p, "reverse", false),
            GetInt(p, "thickness_direction", (int)swEndCapThicknessDirection_e.swExtendOutward));
        doc.ClearSelection2(true);
        if (feat is null)
            return InvokeCommandFallback(swCommands_e.swCommands_EndCap, "InsertEndCapFeature3 returned null (verify structural member end face selected).");
        return ComOk(new() { ["feature"] = feat.Name });
    }

    private Dictionary<string, object?> HandleWeldmentGusset(IModelDoc2 doc, Dictionary<string, JsonElement> p)
    {
        RequirePart(doc, "weldment_gusset");
        bool hasFace1 = TrySelectRay(doc.Extension, p, "face1_ray", (int)swSelectType_e.swSelFACES, false, 0);
        if (hasFace1)
            TrySelectRay(doc.Extension, p, "face2_ray", (int)swSelectType_e.swSelFACES, true, 0);

        int locType = (GetString(p, "location") ?? "center").Trim().ToLowerInvariant() switch
        {
            "start" => (int)swGussetProfileLocationType_e.swGussetProfileLocationStart,
            "end" => (int)swGussetProfileLocationType_e.swGussetProfileLocationEnd,
            _ => (int)swGussetProfileLocationType_e.swGussetProfileLocationCenter,
        };
        IFeature? feat = doc.FeatureManager.InsertGussetFeature3(
            GetDouble(p, "thickness_mm", 6.0) * MmToM,
            (short)GetInt(p, "thickness_type", (int)swGussetThicknessType_e.swGussetThicknessBothSides),
            (short)locType,
            GetBool(p, "is_polygon", false),
            GetDouble(p, "d1_mm", 40.0) * MmToM,
            GetDouble(p, "d2_mm", 40.0) * MmToM,
            GetDouble(p, "d3_mm", 0.0) * MmToM,
            GetDouble(p, "angle_deg", 45.0) * Math.PI / 180.0,
            GetDouble(p, "d4_mm", 0.0) * MmToM,
            GetBool(p, "offset", false),
            GetDouble(p, "offset_mm", 0.0) * MmToM,
            GetInt(p, "profile_curve_index", 0),
            GetBool(p, "reverse_dir", false),
            GetBool(p, "reverse_face", false),
            GetBool(p, "use_length_dim", true),
            0.0, 0.0, 0.0, true, false);
        doc.ClearSelection2(true);
        if (feat is null)
            return InvokeCommandFallback(swCommands_e.swCommands_Gusset, "InsertGussetFeature3 returned null (select two intersecting planar faces).");
        return ComOk(new() { ["feature"] = feat.Name });
    }

    #endregion

    #region 4. Surfaces & Reference Geometry

    private Dictionary<string, object?> HandleSurfaceExtrude(IModelDoc2 doc, Dictionary<string, JsonElement> p)
    {
        RequirePart(doc, "surface_extrude");
        if (GetString(p, "sketch_name") is string skName)
        {
            doc.ClearSelection2(true);
            if (!doc.Extension.SelectByID2(skName, "SKETCH", 0, 0, 0, false, 0, null, 0))
                throw new InvalidOperationException($"Sketch '{skName}' not found.");
        }
        bool singleDir = !GetBool(p, "both_directions", false);
        bool reverseDir = GetBool(p, "reverse_dir", false);
        int t1 = MapEndCondition(GetString(p, "end_condition"), (int)swEndConditions_e.swEndCondBlind);
        int t2 = MapEndCondition(GetString(p, "end_condition2"), (int)swEndConditions_e.swEndCondBlind);
        double d1M = GetDouble(p, "depth_mm", 25.0) * MmToM;
        double d2M = GetDouble(p, "depth2_mm", 0.0) * MmToM;
        bool cap1 = GetBool(p, "cap_end1", false);
        bool cap2 = GetBool(p, "cap_end2", false);
        bool knit = GetBool(p, "knit_result", false);
        double draftRad = GetDouble(p, "draft_deg", 0.0) * Math.PI / 180.0;
        bool hasDraft = Math.Abs(draftRad) > 1e-6;

        int before = CountTopLevelFeatures(doc);
        doc.FeatureManager.FeatureExtruRefSurface3(
            singleDir, reverseDir, 0, 0.0, t1, t2, d1M, d2M,
            hasDraft, false, false, false, draftRad, 0.0,
            false, false, false, false, cap1, cap2, false, knit);
        doc.ClearSelection2(true);
        if (CountTopLevelFeatures(doc) <= before)
            throw new InvalidOperationException("FeatureExtruRefSurface3 did not create a surface feature (verify valid sketch selected).");
        return ComOk(new() { ["feature"] = GetLastFeature(doc)?.Name, ["depth_mm"] = d1M * 1000.0 });
    }

    private Dictionary<string, object?> HandleSurfaceRevolve(IModelDoc2 doc, Dictionary<string, JsonElement> p)
    {
        RequirePart(doc, "surface_revolve");
        if (GetString(p, "sketch_name") is string skName)
        {
            doc.ClearSelection2(true);
            if (!doc.Extension.SelectByID2(skName, "SKETCH", 0, 0, 0, false, 0, null, 0))
                throw new InvalidOperationException($"Sketch '{skName}' not found.");
        }
        if (GetString(p, "axis_name") is string axName)
            doc.Extension.SelectByID2(axName, "AXIS", 0, 0, 0, true, 4, null, 0);

        double angRad = GetDouble(p, "angle_deg", 360.0) * Math.PI / 180.0;
        double ang2Rad = GetDouble(p, "angle2_deg", 0.0) * Math.PI / 180.0;
        IFeature? feat = doc.FeatureManager.InsertRevolvedRefSurface(angRad, GetBool(p, "reverse_dir", false), ang2Rad, GetInt(p, "rev_type", 0));
        doc.ClearSelection2(true);
        if (feat is null)
            throw new InvalidOperationException("InsertRevolvedRefSurface returned null (verify profile sketch and axis Mark=4).");
        return ComOk(new() { ["feature"] = feat.Name, ["angle_deg"] = angRad * 180.0 / Math.PI });
    }

    private Dictionary<string, object?> HandleSurfaceOffset(IModelDoc2 doc, Dictionary<string, JsonElement> p)
    {
        RequirePart(doc, "surface_offset");
        double distM = GetDouble(p, "distance_mm", 5.0) * MmToM;
        bool reverse = GetBool(p, "reverse", false);

        if (!TrySelectRay(doc.Extension, p, "face_ray", (int)swSelectType_e.swSelFACES, false, 1))
        {
            var faces = GetStringArray(p, "face_names");
            if (faces.Count > 0) SelectNamesWithMark(doc.Extension, faces, "FACE", 1, false);
        }

        int before = CountTopLevelFeatures(doc);
        doc.InsertOffsetSurface(distM, reverse);
        doc.ClearSelection2(true);
        if (CountTopLevelFeatures(doc) <= before)
            throw new InvalidOperationException("InsertOffsetSurface did not create a feature (verify face selection Mark=1).");
        return ComOk(new() { ["feature"] = GetLastFeature(doc)?.Name, ["distance_mm"] = distM * 1000.0 });
    }

    private Dictionary<string, object?> HandleSurfaceKnit(IModelDoc2 doc, Dictionary<string, JsonElement> p)
    {
        RequirePart(doc, "surface_knit");
        var bodies = GetStringArray(p, "surface_names");
        if (bodies.Count > 0)
        {
            doc.ClearSelection2(true);
            int n = SelectNamesWithMark(doc.Extension, bodies, "SURFACEBODY", 1, false);
            if (n == 0) SelectNamesWithMark(doc.Extension, bodies, "BODYFEATURE", 1, false);
        }
        IFeature? feat = doc.FeatureManager.InsertSewRefSurface(
            GetBool(p, "use_gap_filters", false),
            GetBool(p, "try_to_form_solid", false),
            GetBool(p, "merge_entities", true),
            GetDouble(p, "knit_tolerance_mm", 0.025) * MmToM,
            GetDouble(p, "max_gap_mm", 0.1) * MmToM);
        doc.ClearSelection2(true);
        if (feat is null)
            return InvokeCommandFallback(swCommands_e.swCommands_InsertRefsurfaceSew, "InsertSewRefSurface returned null (verify surface bodies selected Mark=1).");
        return ComOk(new() { ["feature"] = feat.Name });
    }

    private Dictionary<string, object?> HandleSurfaceTrim(IModelDoc2 doc, Dictionary<string, JsonElement> p)
    {
        RequirePart(doc, "surface_trim");
        var tools = GetStringArray(p, "trim_tools");
        var keep = GetStringArray(p, "pieces_to_keep");
        if (tools.Count > 0)
        {
            doc.ClearSelection2(true);
            SelectNamesWithMark(doc.Extension, tools, "SURFACEBODY", 1, false);
        }
        if (keep.Count > 0)
            SelectNamesWithMark(doc.Extension, keep, "SURFACEBODY", 2, appendStart: true);

        bool mutual = GetBool(p, "mutual", false);
        bool splitSystem = GetBool(p, "split_system", false);
        bool splitLinear = GetBool(p, "split_linear", false);
        bool removePicked = GetBool(p, "remove_picked", false);
        bool sew = GetBool(p, "sew_surface", false);

        if (!doc.FeatureManager.PreTrimSurface(mutual, splitSystem, splitLinear, removePicked))
            return InvokeCommandFallback(swCommands_e.swCommands_TrimSurface, "PreTrimSurface returned false (verify trim tool Mark=1 and keep/remove Mark=2).");
        IFeature? feat = doc.FeatureManager.PostTrimSurface(sew);
        doc.ClearSelection2(true);
        if (feat is null)
            throw new InvalidOperationException("PostTrimSurface returned null.");
        return ComOk(new() { ["feature"] = feat.Name, ["mutual"] = mutual, ["sew"] = sew });
    }

    private Dictionary<string, object?> HandleSurfaceExtend(IModelDoc2 doc, Dictionary<string, JsonElement> p)
    {
        RequirePart(doc, "surface_extend");
        if (!TrySelectRay(doc.Extension, p, "edge_ray", (int)swSelectType_e.swSelEDGES, false, 0) &&
            GetStringArray(p, "edge_names") is { Count: > 0 } edges)
        {
            doc.ClearSelection2(true);
            SelectNamesWithMark(doc.Extension, edges, "EDGE", 0, false);
        }
        bool linear = GetBool(p, "extend_linear", true);
        int endCond = GetInt(p, "end_condition", (int)swSurfaceExtendEndCond_e.swSurfaceExtendEndCondDistance);
        double distM = GetDouble(p, "distance_mm", 10.0) * MmToM;

        int before = CountTopLevelFeatures(doc);
        doc.InsertExtendSurface(linear, endCond, distM);
        doc.ClearSelection2(true);
        if (CountTopLevelFeatures(doc) <= before)
            throw new InvalidOperationException("InsertExtendSurface did not create a feature (verify surface boundary edge selected).");
        return ComOk(new() { ["feature"] = GetLastFeature(doc)?.Name, ["distance_mm"] = distM * 1000.0 });
    }

    private Dictionary<string, object?> HandleSurfaceFill(IModelDoc2 doc, Dictionary<string, JsonElement> p)
    {
        RequirePart(doc, "surface_fill");
        var curves = GetStringArray(p, "boundary_names");
        if (curves.Count > 0)
        {
            doc.ClearSelection2(true);
            int n = SelectNamesWithMark(doc.Extension, curves, "EDGE", 1, false);
            if (n == 0) SelectNamesWithMark(doc.Extension, curves, "SKETCH", 1, false);
        }
        int resolution = GetInt(p, "resolution", 1);
        int options = GetInt(p, "options", (int)swFeatureFillSurfaceOptions_e.swOptimizeSurface);
        IFeature? feat = doc.FeatureManager.InsertFillSurface(resolution);
        doc.ClearSelection2(true);
        if (feat is null)
            throw new InvalidOperationException($"InsertFillSurface returned null (resolution={resolution}, options={options}; verify closed loop of edges/sketches selected).");
        return ComOk(new() { ["feature"] = feat.Name, ["resolution"] = resolution });
    }

    private Dictionary<string, object?> HandleSurfaceBoundary(IModelDoc2 doc, Dictionary<string, JsonElement> p)
    {
        RequirePart(doc, "surface_boundary");
        var d1 = GetStringArray(p, "dir1_sketches");
        var d2 = GetStringArray(p, "dir2_sketches");
        if (d1.Count > 0)
        {
            doc.ClearSelection2(true);
            SelectNamesWithMark(doc.Extension, d1, "SKETCH", 1, false);
        }
        if (d2.Count > 0)
            SelectNamesWithMark(doc.Extension, d2, "SKETCH", 2, appendStart: d1.Count > 0);

        bool wantsSolid = GetBool(p, "create_solid", false);
        IFeature? feat = doc.FeatureManager.InsertNetBlend2(
            0, (short)Math.Max(d1.Count, 2), (short)d2.Count, false, 1.0,
            wantsSolid, GetBool(p, "merge", true), true, true,
            false, 0.0, 0.0, false, 0, true, false, 0.0, false, 0.0, false, wantsSolid);
        doc.ClearSelection2(true);
        if (feat is null)
            return InvokeCommandFallback(swCommands_e.swCommands_InsertBoundarySurface, "InsertNetBlend2 returned null (verify Direction 1 sketches Mark=1 and optional Direction 2 Mark=2).");
        return ComOk(new() { ["feature"] = feat.Name, ["create_solid"] = wantsSolid });
    }

    private Dictionary<string, object?> HandleSurfaceThicken(IModelDoc2 doc, Dictionary<string, JsonElement> p)
    {
        RequirePart(doc, "surface_thicken");
        if (GetString(p, "surface_name") is string sName)
        {
            doc.ClearSelection2(true);
            if (!doc.Extension.SelectByID2(sName, "SURFACEBODY", 0, 0, 0, false, 1, null, 0))
                doc.Extension.SelectByID2(sName, "BODYFEATURE", 0, 0, 0, false, 1, null, 0);
        }
        double thickM = GetDouble(p, "thickness_mm", 2.0) * MmToM;
        int dir = (GetString(p, "direction") ?? "side1").Trim().ToLowerInvariant() switch
        {
            "side2" => (int)swThickenDirection_e.swThickenDirection_Side2,
            "both" => (int)swThickenDirection_e.swThickenDirection_Both,
            _ => (int)swThickenDirection_e.swThickenDirection_Side1,
        };
        bool isCut = GetBool(p, "cut", false);
        bool fillVol = GetBool(p, "fill_volume", false);
        bool merge = GetBool(p, "merge", true);

        IFeature? feat = isCut
            ? doc.FeatureManager.FeatureCutThicken(thickM, dir, 0, fillVol, true, true)
            : doc.FeatureManager.FeatureBossThicken(thickM, dir, 0, fillVol, merge, true, true);
        doc.ClearSelection2(true);
        if (feat is null)
            throw new InvalidOperationException($"Feature{(isCut ? "Cut" : "Boss")}Thicken returned null (verify surface body selected Mark=1).");
        return ComOk(new() { ["feature"] = feat.Name, ["thickness_mm"] = thickM * 1000.0, ["cut"] = isCut });
    }

    private Dictionary<string, object?> HandleSurfaceLoft(IModelDoc2 doc, Dictionary<string, JsonElement> p)
    {
        RequirePart(doc, "surface_loft");
        var profiles = GetStringArray(p, "profile_names");
        var guides = GetStringArray(p, "guide_names");
        if (profiles.Count > 0)
        {
            doc.ClearSelection2(true);
            SelectNamesWithMark(doc.Extension, profiles, "SKETCH", 1, false);
        }
        if (guides.Count > 0)
            SelectNamesWithMark(doc.Extension, guides, "SKETCH", 2, appendStart: true);

        int before = CountTopLevelFeatures(doc);
        doc.InsertLoftRefSurface2(
            GetBool(p, "closed", false),
            GetBool(p, "keep_tangency", true),
            GetBool(p, "force_non_rational", false),
            1.0,
            (short)GetInt(p, "start_matching_type", 0),
            (short)GetInt(p, "end_matching_type", 0));
        doc.ClearSelection2(true);
        if (CountTopLevelFeatures(doc) <= before)
            throw new InvalidOperationException("InsertLoftRefSurface2 did not create a surface feature (verify ordered profiles Mark=1).");
        return ComOk(new() { ["feature"] = GetLastFeature(doc)?.Name });
    }

    private Dictionary<string, object?> HandleSurfaceSweep(IModelDoc2 doc, Dictionary<string, JsonElement> p)
    {
        RequirePart(doc, "surface_sweep");
        if (GetString(p, "profile_name") is string prof && GetString(p, "path_name") is string path)
        {
            doc.ClearSelection2(true);
            doc.Extension.SelectByID2(prof, "SKETCH", 0, 0, 0, false, 1, null, 0);
            doc.Extension.SelectByID2(path, "SKETCH", 0, 0, 0, true, 4, null, 0);
        }
        int before = CountTopLevelFeatures(doc);
        doc.InsertSweepRefSurface2(
            GetBool(p, "propagate", true),
            (short)GetInt(p, "twist_control", (int)swTwistControlType_e.swTwistControlFollowPath),
            GetBool(p, "keep_tangency", true),
            GetBool(p, "force_non_rational", false),
            (short)GetInt(p, "start_matching_type", 0),
            (short)GetInt(p, "end_matching_type", 0));
        doc.ClearSelection2(true);
        if (CountTopLevelFeatures(doc) <= before)
            throw new InvalidOperationException("InsertSweepRefSurface2 did not create a surface feature (verify profile Mark=1 and path Mark=4).");
        return ComOk(new() { ["feature"] = GetLastFeature(doc)?.Name });
    }

    private Dictionary<string, object?> HandleRefCreatePoint(IModelDoc2 doc, Dictionary<string, JsonElement> p)
    {
        RequirePartOrAssembly(doc, "ref_create_point");
        if (p.ContainsKey("point_mm"))
        {
            double[] xyz = GetDoubleArray3(p, "point_mm");
            doc.SketchManager.Insert3DSketch(true);
            SketchPoint? sp = doc.SketchManager.CreatePoint(xyz[0] * MmToM, xyz[1] * MmToM, xyz[2] * MmToM);
            doc.SketchManager.Insert3DSketch(true);
            if (sp is null)
                throw new InvalidOperationException("CreatePoint inside 3D sketch returned null.");
            sp.Select4(false, null);
            bool okPt = doc.InsertRefPoint();
            doc.ClearSelection2(true);
            return ComOk(new()
            {
                ["created"] = okPt,
                ["point_mm"] = xyz,
                ["feature"] = okPt ? GetLastFeature(doc)?.Name : null,
            });
        }
        if (GetString(p, "entity_name") is string en)
        {
            doc.ClearSelection2(true);
            doc.Extension.SelectByID2(en, GetString(p, "entity_type") ?? "VERTEX", 0, 0, 0, false, 0, null, 0);
        }
        bool ok = doc.InsertRefPoint();
        doc.ClearSelection2(true);
        if (!ok)
            throw new InvalidOperationException("InsertRefPoint returned false (provide point_mm=[x,y,z] or select vertex/edge/face).");
        return ComOk(new() { ["created"] = true, ["feature"] = GetLastFeature(doc)?.Name });
    }

    private Dictionary<string, object?> HandleRefCreateCoordSystem(IModelDoc2 doc, Dictionary<string, JsonElement> p)
    {
        RequirePartOrAssembly(doc, "ref_create_coord_system");
        bool xFlip = GetBool(p, "x_flip", false);
        bool yFlip = GetBool(p, "y_flip", false);
        bool zFlip = GetBool(p, "z_flip", false);

        doc.ClearSelection2(true);
        bool hasOrigin = false;
        if (GetString(p, "origin_entity") is string origName)
        {
            hasOrigin = doc.Extension.SelectByID2(origName, GetString(p, "origin_type") ?? "VERTEX", 0, 0, 0, false, 1, null, 0);
        }
        else if (p.ContainsKey("origin_mm"))
        {
            double[] xyz = GetDoubleArray3(p, "origin_mm");
            doc.SketchManager.Insert3DSketch(true);
            SketchPoint? sp = doc.SketchManager.CreatePoint(xyz[0] * MmToM, xyz[1] * MmToM, xyz[2] * MmToM);
            doc.SketchManager.Insert3DSketch(true);
            if (sp is not null)
            {
                SelectData sd = ((ISelectionMgr)doc.SelectionManager).CreateSelectData();
                sd.Mark = 1;
                hasOrigin = sp.Select4(false, sd);
            }
        }
        if (GetString(p, "x_axis_entity") is string xn)
            doc.Extension.SelectByID2(xn, GetString(p, "x_axis_type") ?? "EDGE", 0, 0, 0, hasOrigin, 2, null, 0);
        if (GetString(p, "y_axis_entity") is string yn)
            doc.Extension.SelectByID2(yn, GetString(p, "y_axis_type") ?? "EDGE", 0, 0, 0, true, 4, null, 0);
        if (GetString(p, "z_axis_entity") is string zn)
            doc.Extension.SelectByID2(zn, GetString(p, "z_axis_type") ?? "EDGE", 0, 0, 0, true, 8, null, 0);

        IFeature? cs = doc.FeatureManager.InsertCoordinateSystem(xFlip, yFlip, zFlip);
        doc.ClearSelection2(true);
        if (cs is null)
            throw new InvalidOperationException("InsertCoordinateSystem returned null (verify origin Mark=1 and axis selections Mark=2/4/8).");
        if (GetString(p, "name") is string cname && !string.IsNullOrWhiteSpace(cname))
            cs.Name = cname;
        return ComOk(new() { ["feature"] = cs.Name });
    }

    #endregion

    #region 5. Configurations, Display States & Design Tables

    private Dictionary<string, object?> HandleCfgList(IModelDoc2 doc)
    {
        string[] names = (doc.GetConfigurationNames() as string[]) ?? Array.Empty<string>();
        string active = doc.ConfigurationManager?.ActiveConfiguration?.Name ?? "";
        var items = new List<Dictionary<string, object?>>();
        foreach (string n in names)
        {
            IConfiguration? c = doc.GetConfigurationByName(n) as IConfiguration;
            items.Add(new()
            {
                ["name"] = n,
                ["active"] = string.Equals(n, active, StringComparison.OrdinalIgnoreCase),
                ["comment"] = c?.Comment ?? "",
                ["description"] = c?.Description ?? "",
                ["display_states"] = (c?.GetDisplayStates() as string[]) ?? Array.Empty<string>(),
            });
        }
        return ComOk(new() { ["active"] = active, ["count"] = names.Length, ["configurations"] = items });
    }

    private Dictionary<string, object?> HandleCfgAdd(IModelDoc2 doc, Dictionary<string, JsonElement> p)
    {
        string name = GetString(p, "name") ?? throw new ArgumentException("name is required.");
        string comment = GetString(p, "comment") ?? "";
        string altName = GetString(p, "alternate_name") ?? "";
        string parent = GetString(p, "parent_name") ?? "";
        string desc = GetString(p, "description") ?? "";
        int options = GetInt(p, "options", 0);
        bool rebuild = GetBool(p, "rebuild", true);
        IConfiguration? cfg = doc.ConfigurationManager.AddConfiguration2(name, comment, altName, options, parent, desc, rebuild);
        if (cfg is null)
            throw new InvalidOperationException($"AddConfiguration2 returned null for '{name}'.");
        return ComOk(new() { ["name"] = cfg.Name, ["created"] = true });
    }

    private Dictionary<string, object?> HandleCfgDelete(IModelDoc2 doc, Dictionary<string, JsonElement> p)
    {
        string name = GetString(p, "name") ?? throw new ArgumentException("name is required.");
        bool ok = doc.DeleteConfiguration2(name);
        if (!ok)
            throw new InvalidOperationException($"DeleteConfiguration2 failed for '{name}' (cannot delete the active configuration).");
        return ComOk(new() { ["name"] = name, ["deleted"] = true });
    }

    private Dictionary<string, object?> HandleCfgActivate(IModelDoc2 doc, Dictionary<string, JsonElement> p)
    {
        string name = GetString(p, "name") ?? throw new ArgumentException("name is required.");
        bool ok = doc.ShowConfiguration2(name);
        if (!ok)
            throw new InvalidOperationException($"ShowConfiguration2 failed for '{name}'.");
        return ComOk(new() { ["name"] = name, ["activated"] = true });
    }

    private Dictionary<string, object?> HandleCfgRename(IModelDoc2 doc, Dictionary<string, JsonElement> p)
    {
        string oldName = GetString(p, "name") ?? throw new ArgumentException("name is required.");
        string newName = GetString(p, "new_name") ?? throw new ArgumentException("new_name is required.");
        IConfiguration cfg = doc.GetConfigurationByName(oldName) as IConfiguration
            ?? throw new InvalidOperationException($"Configuration '{oldName}' not found.");
        cfg.Name = newName;
        bool ok = string.Equals(cfg.Name, newName, StringComparison.Ordinal);
        return ComOk(new() { ["old_name"] = oldName, ["new_name"] = cfg.Name, ["renamed"] = ok });
    }

    private Dictionary<string, object?> HandleCfgSetComment(IModelDoc2 doc, Dictionary<string, JsonElement> p)
    {
        string cfgName = GetString(p, "config_name") ?? doc.ConfigurationManager.ActiveConfiguration?.Name ?? "";
        IConfiguration cfg = doc.GetConfigurationByName(cfgName) as IConfiguration
            ?? throw new InvalidOperationException($"Configuration '{cfgName}' not found.");
        if (p.ContainsKey("comment")) cfg.Comment = GetString(p, "comment") ?? "";
        if (p.ContainsKey("description")) cfg.Description = GetString(p, "description") ?? "";
        return ComOk(new() { ["config_name"] = cfg.Name, ["comment"] = cfg.Comment, ["description"] = cfg.Description });
    }

    private Dictionary<string, object?> HandleCfgSetCustomProp(IModelDoc2 doc, Dictionary<string, JsonElement> p)
    {
        string cfgName = GetString(p, "config_name") ?? "";
        string key = GetString(p, "name") ?? throw new ArgumentException("name is required.");
        string value = GetString(p, "value") ?? "";
        int infoType = GetInt(p, "type", (int)swCustomInfoType_e.swCustomInfoText);
        ICustomPropertyManager cpm = doc.Extension.CustomPropertyManager[cfgName];
        int res = cpm.Add3(key, infoType, value, (int)swCustomPropertyAddOption_e.swCustomPropertyReplaceValue);
        return ComOk(new() { ["config_name"] = cfgName, ["name"] = key, ["value"] = value, ["result"] = res });
    }

    private Dictionary<string, object?> HandleCfgGetCustomProps(IModelDoc2 doc, Dictionary<string, JsonElement> p)
    {
        string cfgName = GetString(p, "config_name") ?? "";
        ICustomPropertyManager cpm = doc.Extension.CustomPropertyManager[cfgName];
        var props = new Dictionary<string, Dictionary<string, string>>();
        if (cpm.GetNames() is string[] names)
        {
            foreach (string n in names)
            {
                cpm.Get4(n, false, out string val, out string resolved);
                props[n] = new() { ["raw"] = val ?? "", ["resolved"] = resolved ?? "" };
            }
        }
        return ComOk(new() { ["config_name"] = cfgName, ["count"] = props.Count, ["properties"] = props });
    }

    private Dictionary<string, object?> HandleCfgListDisplayStates(IModelDoc2 doc, Dictionary<string, JsonElement> p)
    {
        string cfgName = GetString(p, "config_name") ?? doc.ConfigurationManager.ActiveConfiguration?.Name ?? "";
        IConfiguration cfg = doc.GetConfigurationByName(cfgName) as IConfiguration
            ?? throw new InvalidOperationException($"Configuration '{cfgName}' not found.");
        string[] states = (cfg.GetDisplayStates() as string[]) ?? Array.Empty<string>();
        return ComOk(new() { ["config_name"] = cfg.Name, ["count"] = states.Length, ["display_states"] = states });
    }

    private Dictionary<string, object?> HandleCfgAddDisplayState(IModelDoc2 doc, Dictionary<string, JsonElement> p)
    {
        string name = GetString(p, "name") ?? throw new ArgumentException("name is required.");
        string cfgName = GetString(p, "config_name") ?? doc.ConfigurationManager.ActiveConfiguration?.Name ?? "";
        IConfiguration cfg = doc.GetConfigurationByName(cfgName) as IConfiguration
            ?? throw new InvalidOperationException($"Configuration '{cfgName}' not found.");
        bool ok = cfg.CreateDisplayState(name);
        if (!ok)
            throw new InvalidOperationException($"CreateDisplayState('{name}') returned false on config '{cfg.Name}'.");
        return ComOk(new() { ["config_name"] = cfg.Name, ["display_state"] = name, ["created"] = true });
    }

    private Dictionary<string, object?> HandleCfgActivateDisplayState(IModelDoc2 doc, Dictionary<string, JsonElement> p)
    {
        string name = GetString(p, "name") ?? throw new ArgumentException("name is required.");
        string cfgName = GetString(p, "config_name") ?? doc.ConfigurationManager.ActiveConfiguration?.Name ?? "";
        IConfiguration cfg = doc.GetConfigurationByName(cfgName) as IConfiguration
            ?? throw new InvalidOperationException($"Configuration '{cfgName}' not found.");
        bool ok = cfg.ApplyDisplayState(name);
        if (!ok)
            throw new InvalidOperationException($"ApplyDisplayState('{name}') returned false on config '{cfg.Name}'.");
        return ComOk(new() { ["config_name"] = cfg.Name, ["display_state"] = name, ["activated"] = true });
    }

    private Dictionary<string, object?> HandleCfgInsertDesignTable(IModelDoc2 doc, Dictionary<string, JsonElement> p)
    {
        if (GetString(p, "excel_path") is string path && !string.IsNullOrWhiteSpace(path))
        {
            if (!File.Exists(path))
                throw new FileNotFoundException($"Design table Excel file not found: '{path}'.");
            bool ok = doc.InsertFamilyTableOpen(path);
            if (!ok)
                throw new InvalidOperationException($"InsertFamilyTableOpen returned false for '{path}'.");
            doc.EditRebuild3();
            var dt = doc.GetDesignTable() as IDesignTable;
            return ComOk(new()
            {
                ["excel_path"] = path,
                ["inserted"] = true,
                ["rows"] = dt?.GetRowCount() ?? 0,
                ["columns"] = dt?.GetColumnCount() ?? 0,
            });
        }
        return InvokeCommandFallback(swCommands_e.swCommands_DesignTable, "No excel_path supplied; launched interactive Design Table dialog.");
    }

    private Dictionary<string, object?> HandleCfgGetMassAllConfigs(IModelDoc2 doc)
    {
        RequirePartOrAssembly(doc, "cfg_get_mass_all_configs");
        string[] names = (doc.GetConfigurationNames() as string[]) ?? Array.Empty<string>();
        string original = doc.ConfigurationManager.ActiveConfiguration?.Name ?? "";
        var results = new List<Dictionary<string, object?>>();

        try
        {
            foreach (string cfg in names)
            {
                if (!doc.ShowConfiguration2(cfg))
                {
                    results.Add(new() { ["config_name"] = cfg, ["error"] = "Failed to activate configuration." });
                    continue;
                }
                doc.EditRebuild3();
                IMassProperty? mp = doc.Extension.CreateMassProperty();
                if (mp is null)
                {
                    results.Add(new() { ["config_name"] = cfg, ["error"] = "CreateMassProperty returned null." });
                    continue;
                }
                mp.UseSystemUnits = true;
                double[] com = (mp.CenterOfMass as double[]) ?? new double[3];
                results.Add(new()
                {
                    ["config_name"] = cfg,
                    ["mass_kg"] = Math.Round(mp.Mass, 6),
                    ["mass_g"] = Math.Round(mp.Mass * 1000.0, 4),
                    ["volume_mm3"] = Math.Round(mp.Volume * 1e9, 4),
                    ["surface_area_mm2"] = Math.Round(mp.SurfaceArea * 1e6, 4),
                    ["center_of_mass_mm"] = new[] { Math.Round(com[0] * 1000.0, 4), Math.Round(com[1] * 1000.0, 4), Math.Round(com[2] * 1000.0, 4) },
                });
            }
        }
        finally
        {
            if (!string.IsNullOrEmpty(original))
                doc.ShowConfiguration2(original);
        }

        return ComOk(new()
        {
            ["restored_config"] = original,
            ["config_count"] = results.Count,
            ["masses"] = results,
        });
    }

    #endregion

    #region 6. 3D Sketching & Expanded Sketch Tools

    private Dictionary<string, object?> HandleSketch3dStart(IModelDoc2 doc)
    {
        doc.SketchManager.Insert3DSketch(true);
        return ComOk(new() { ["active_3d_sketch"] = doc.SketchManager.ActiveSketch is not null });
    }

    private Dictionary<string, object?> HandleSketch3dLine(IModelDoc2 doc, Dictionary<string, JsonElement> p)
    {
        if (doc.SketchManager.ActiveSketch is null) doc.SketchManager.Insert3DSketch(true);
        double[] a = GetDoubleArray3(p, "start_mm");
        double[] b = GetDoubleArray3(p, "end_mm");
        SketchSegment? seg = doc.SketchManager.CreateLine(a[0] * MmToM, a[1] * MmToM, a[2] * MmToM, b[0] * MmToM, b[1] * MmToM, b[2] * MmToM);
        if (seg is null) throw new InvalidOperationException("CreateLine in 3D sketch returned null.");
        return ComOk(new() { ["created"] = true, ["start_mm"] = a, ["end_mm"] = b });
    }

    private Dictionary<string, object?> HandleSketch3dSpline(IModelDoc2 doc, Dictionary<string, JsonElement> p)
    {
        if (doc.SketchManager.ActiveSketch is null) doc.SketchManager.Insert3DSketch(true);
        List<double> flat = ParsePointsFlatMmToM(p, "points_mm", forceZZero: false);
        SketchSegment? seg = doc.SketchManager.CreateSpline2(flat.ToArray(), GetBool(p, "simulate_natural_ends", false));
        if (seg is null) throw new InvalidOperationException("CreateSpline2 in 3D sketch returned null.");
        return ComOk(new() { ["created"] = true, ["point_count"] = flat.Count / 3 });
    }

    private Dictionary<string, object?> HandleSketch3dArc(IModelDoc2 doc, Dictionary<string, JsonElement> p)
    {
        if (doc.SketchManager.ActiveSketch is null) doc.SketchManager.Insert3DSketch(true);
        double[] p1 = GetDoubleArray3(p, "p1_mm");
        double[] p2 = GetDoubleArray3(p, "p2_mm");
        double[] p3 = GetDoubleArray3(p, "p3_mm");
        SketchSegment? seg = doc.SketchManager.Create3PointArc(
            p1[0] * MmToM, p1[1] * MmToM, p1[2] * MmToM,
            p2[0] * MmToM, p2[1] * MmToM, p2[2] * MmToM,
            p3[0] * MmToM, p3[1] * MmToM, p3[2] * MmToM);
        if (seg is null) throw new InvalidOperationException("Create3PointArc in 3D sketch returned null.");
        return ComOk(new() { ["created"] = true });
    }

    private Dictionary<string, object?> HandleSketch3dPoint(IModelDoc2 doc, Dictionary<string, JsonElement> p)
    {
        if (doc.SketchManager.ActiveSketch is null) doc.SketchManager.Insert3DSketch(true);
        double[] pt = GetDoubleArray3(p, "point_mm");
        SketchPoint? sp = doc.SketchManager.CreatePoint(pt[0] * MmToM, pt[1] * MmToM, pt[2] * MmToM);
        if (sp is null) throw new InvalidOperationException("CreatePoint in 3D sketch returned null.");
        return ComOk(new() { ["created"] = true, ["point_mm"] = pt });
    }

    private Dictionary<string, object?> HandleSketch3dExit(IModelDoc2 doc)
    {
        if (doc.SketchManager.ActiveSketch is not null)
        {
            doc.SketchManager.Insert3DSketch(true);
            doc.EditRebuild3();
        }
        return ComOk(new() { ["exited"] = doc.SketchManager.ActiveSketch is null });
    }

    private Dictionary<string, object?> HandleSketchPolygon(IModelDoc2 doc, Dictionary<string, JsonElement> p)
    {
        double cx = GetDouble(p, "cx_mm", 0.0) * MmToM;
        double cy = GetDouble(p, "cy_mm", 0.0) * MmToM;
        double px = GetDouble(p, "px_mm", 10.0) * MmToM;
        double py = GetDouble(p, "py_mm", 0.0) * MmToM;
        int sides = Math.Max(3, GetInt(p, "sides", 6));
        bool inscribed = GetBool(p, "inscribed", true);
        object? segs = doc.SketchManager.CreatePolygon(cx, cy, 0.0, px, py, 0.0, sides, inscribed);
        if (segs is null) throw new InvalidOperationException("CreatePolygon returned null (ensure an active sketch exists).");
        return ComOk(new() { ["created"] = true, ["sides"] = sides, ["inscribed"] = inscribed });
    }

    private Dictionary<string, object?> HandleSketchEllipse(IModelDoc2 doc, Dictionary<string, JsonElement> p)
    {
        double cx = GetDouble(p, "cx_mm", 0.0) * MmToM;
        double cy = GetDouble(p, "cy_mm", 0.0) * MmToM;
        double rx = GetDouble(p, "major_radius_mm", 20.0) * MmToM;
        double ry = GetDouble(p, "minor_radius_mm", 10.0) * MmToM;
        double angleRad = GetDouble(p, "angle_deg", 0.0) * Math.PI / 180.0;
        double cos = Math.Cos(angleRad), sin = Math.Sin(angleRad);
        SketchSegment? seg = doc.SketchManager.CreateEllipse(
            cx, cy, 0.0,
            cx + rx * cos, cy + rx * sin, 0.0,
            cx - ry * sin, cy + ry * cos, 0.0);
        if (seg is null) throw new InvalidOperationException("CreateEllipse returned null (ensure an active sketch exists).");
        return ComOk(new() { ["created"] = true, ["major_radius_mm"] = rx * 1000.0, ["minor_radius_mm"] = ry * 1000.0 });
    }

    private Dictionary<string, object?> HandleSketchFillet(IModelDoc2 doc, Dictionary<string, JsonElement> p)
    {
        double radM = GetDouble(p, "radius_mm", 2.0) * MmToM;
        int constrained = GetInt(p, "constrained_corners", 1);
        SketchSegment? seg = doc.SketchManager.CreateFillet(radM, constrained);
        if (seg is null) throw new InvalidOperationException("CreateFillet returned null (select a sketch vertex or two connected segments first).");
        return ComOk(new() { ["created"] = true, ["radius_mm"] = radM * 1000.0 });
    }

    private Dictionary<string, object?> HandleSketchChamfer(IModelDoc2 doc, Dictionary<string, JsonElement> p)
    {
        int type = (GetString(p, "type") ?? "distance_equal").Trim().ToLowerInvariant() switch
        {
            "distance_angle" => (int)swSketchChamferType_e.swSketchChamfer_DistanceAngle,
            "distance_distance" => (int)swSketchChamferType_e.swSketchChamfer_DistanceDistance,
            _ => (int)swSketchChamferType_e.swSketchChamfer_DistanceEqual,
        };
        double distM = GetDouble(p, "distance_mm", 2.0) * MmToM;
        double second = type == (int)swSketchChamferType_e.swSketchChamfer_DistanceAngle
            ? GetDouble(p, "angle_deg", 45.0) * Math.PI / 180.0
            : GetDouble(p, "distance2_mm", distM * 1000.0) * MmToM;
        SketchSegment? seg = doc.SketchManager.CreateChamfer(type, distM, second);
        if (seg is null) throw new InvalidOperationException("CreateChamfer returned null (select a sketch corner vertex or two segments first).");
        return ComOk(new() { ["created"] = true, ["type"] = type, ["distance_mm"] = distM * 1000.0 });
    }

    private Dictionary<string, object?> HandleSketchOffsetEntities(IModelDoc2 doc, Dictionary<string, JsonElement> p)
    {
        double offsetM = GetDouble(p, "offset_mm", 5.0) * MmToM;
        bool bothDir = GetBool(p, "both_directions", false);
        bool chain = GetBool(p, "chain", true);
        int capEnds = GetInt(p, "cap_ends", 0);
        int makeConst = GetInt(p, "make_construction", 0);
        bool addDims = GetBool(p, "add_dimensions", true);
        bool ok = doc.SketchManager.SketchOffset2(offsetM, bothDir, chain, capEnds, makeConst, addDims);
        if (!ok) throw new InvalidOperationException("SketchOffset2 returned false (select sketch segments/edges first).");
        return ComOk(new() { ["ok"] = true, ["offset_mm"] = offsetM * 1000.0 });
    }

    private Dictionary<string, object?> HandleSketchTrim(IModelDoc2 doc, Dictionary<string, JsonElement> p)
    {
        int opt = (GetString(p, "option") ?? "closest").Trim().ToLowerInvariant() switch
        {
            "corner" => (int)swSketchTrimChoice_e.swSketchTrimCorner,
            "two_entities" => (int)swSketchTrimChoice_e.swSketchTrimTwoEntities,
            "entity_point" => (int)swSketchTrimChoice_e.swSketchTrimEntityPoint,
            "outside" => (int)swSketchTrimChoice_e.swSketchTrimOutside,
            "inside" => (int)swSketchTrimChoice_e.swSketchTrimInside,
            _ => (int)swSketchTrimChoice_e.swSketchTrimClosest,
        };
        double xM = GetDouble(p, "x_mm", 0.0) * MmToM;
        double yM = GetDouble(p, "y_mm", 0.0) * MmToM;
        double zM = GetDouble(p, "z_mm", 0.0) * MmToM;
        bool ok = doc.SketchManager.SketchTrim(opt, xM, yM, zM);
        if (!ok)
            return InvokeCommandFallback(swCommands_e.swCommands_TrimEntities, "SketchTrim returned false (ensure target segment is selected/pick coordinates match).");
        return ComOk(new() { ["ok"] = true, ["option"] = opt });
    }

    private Dictionary<string, object?> HandleSketchMirror(IModelDoc2 doc, Dictionary<string, JsonElement> p)
    {
        if (GetString(p, "centerline_name") is string cl)
            doc.Extension.SelectByID2(cl, "SKETCHSEGMENT", 0, 0, 0, true, 0, null, 0);
        doc.SketchMirror();
        return ComOk(new() { ["executed"] = true });
    }

    private Dictionary<string, object?> HandleSketchLinearPattern(IModelDoc2 doc, Dictionary<string, JsonElement> p)
    {
        int numX = Math.Max(1, GetInt(p, "num_x", 2));
        int numY = Math.Max(1, GetInt(p, "num_y", 1));
        double spacingXM = GetDouble(p, "spacing_x_mm", 20.0) * MmToM;
        double spacingYM = GetDouble(p, "spacing_y_mm", 20.0) * MmToM;
        double angleXRad = GetDouble(p, "angle_x_deg", 0.0) * Math.PI / 180.0;
        double angleYRad = GetDouble(p, "angle_y_deg", 90.0) * Math.PI / 180.0;
        string deleteInstances = GetString(p, "delete_instances") ?? "";
        bool ok = doc.SketchManager.CreateLinearSketchStepAndRepeat(
            numX, numY, spacingXM, spacingYM, angleXRad, angleYRad, deleteInstances,
            GetBool(p, "dim_spacing_x", true), GetBool(p, "dim_spacing_y", false),
            GetBool(p, "dim_angle", false), GetBool(p, "dim_count_x", true), GetBool(p, "dim_count_y", false));
        if (!ok) throw new InvalidOperationException("CreateLinearSketchStepAndRepeat returned false (select sketch entities to pattern).");
        return ComOk(new() { ["ok"] = true, ["num_x"] = numX, ["num_y"] = numY });
    }

    private Dictionary<string, object?> HandleSketchCircularPattern(IModelDoc2 doc, Dictionary<string, JsonElement> p)
    {
        double arcRadM = GetDouble(p, "arc_radius_mm", 25.0) * MmToM;
        double arcAngRad = GetDouble(p, "arc_angle_deg", 0.0) * Math.PI / 180.0;
        int count = Math.Max(2, GetInt(p, "count", 4));
        double spacingRad = GetDouble(p, "spacing_deg", 360.0 / count) * Math.PI / 180.0;
        bool rotate = GetBool(p, "pattern_rotate", true);
        string deleteInstances = GetString(p, "delete_instances") ?? "";
        bool ok = doc.SketchManager.CreateCircularSketchStepAndRepeat(
            arcRadM, arcAngRad, count, spacingRad, rotate, deleteInstances,
            GetBool(p, "dim_radius", true), GetBool(p, "dim_angle", true), GetBool(p, "dim_count", true));
        if (!ok) throw new InvalidOperationException("CreateCircularSketchStepAndRepeat returned false (select sketch entities to pattern).");
        return ComOk(new() { ["ok"] = true, ["count"] = count });
    }

    private Dictionary<string, object?> HandleSketchConvertEntities(IModelDoc2 doc, Dictionary<string, JsonElement> p)
    {
        bool chain = GetBool(p, "chain", true);
        bool innerLoops = GetBool(p, "inner_loops", false);
        bool ok = doc.SketchManager.SketchUseEdge3(chain, innerLoops);
        if (!ok) throw new InvalidOperationException("SketchUseEdge3 returned false (select model edges/faces with an active sketch).");
        return ComOk(new() { ["ok"] = true, ["chain"] = chain, ["inner_loops"] = innerLoops });
    }

    private Dictionary<string, object?> HandleSketchText(IModelDoc2 doc, Dictionary<string, JsonElement> p)
    {
        string text = GetString(p, "text") ?? throw new ArgumentException("text is required.");
        double xM = GetDouble(p, "x_mm", 0.0) * MmToM;
        double yM = GetDouble(p, "y_mm", 0.0) * MmToM;
        TryParseSketchTextAlignment(p, out int align);
        int flipDir = GetBool(p, "flip_vertical", false) ? 1 : 0;
        int hMirror = GetBool(p, "flip_horizontal", false) ? 1 : 0;
        int widthFactor = GetInt(p, "width_factor_pct", 100);
        int charSpacing = GetInt(p, "char_spacing_pct", 100);

        object? raw = doc.InsertSketchText(xM, yM, 0.0, text, align, flipDir, hMirror, widthFactor, charSpacing);
        if (raw is not ISketchText st)
            throw new InvalidOperationException("InsertSketchText returned null (ensure an active sketch exists).");
        return ComOk(new() { ["created"] = true, ["text"] = st.Text });
    }

    #endregion

    #region 7. Part/Assembly Features & Utilities

    private Dictionary<string, object?> HandleFeatureRib(IModelDoc2 doc, Dictionary<string, JsonElement> p)
    {
        RequirePart(doc, "feature_rib");
        if (GetString(p, "sketch_name") is string skName)
        {
            doc.ClearSelection2(true);
            doc.Extension.SelectByID2(skName, "SKETCH", 0, 0, 0, false, 0, null, 0);
        }
        double thickM = GetDouble(p, "thickness_mm", 3.0) * MmToM;
        bool is2Sided = GetBool(p, "both_sides", true);
        bool revThick = GetBool(p, "reverse_thickness", false);
        bool revMat = GetBool(p, "reverse_material_dir", false);
        double draftRad = GetDouble(p, "draft_deg", 0.0) * Math.PI / 180.0;
        bool isDrafted = Math.Abs(draftRad) > 1e-6;
        bool draftOut = GetBool(p, "draft_outward", false);
        bool normToSketch = GetBool(p, "normal_to_sketch", false);

        int before = CountTopLevelFeatures(doc);
        doc.FeatureManager.InsertRib(is2Sided, revThick, thickM, 0, revMat, isDrafted, draftOut, draftRad, normToSketch, false);
        doc.ClearSelection2(true);
        if (CountTopLevelFeatures(doc) <= before)
            throw new InvalidOperationException("InsertRib did not create a rib feature (verify open/closed sketch profile selected).");
        return ComOk(new() { ["feature"] = GetLastFeature(doc)?.Name, ["thickness_mm"] = thickM * 1000.0 });
    }

    private Dictionary<string, object?> HandleFeatureDraft(IModelDoc2 doc, Dictionary<string, JsonElement> p)
    {
        RequirePart(doc, "feature_draft");
        double angRad = GetDouble(p, "angle_deg", 3.0) * Math.PI / 180.0;
        bool flipDir = GetBool(p, "flip_dir", false);
        bool edgeDraft = GetBool(p, "edge_draft", false);
        int propType = GetInt(p, "propagation_type", 0);
        bool stepDraft = GetBool(p, "step_draft", false);
        bool bodyDraft = GetBool(p, "body_draft", false);

        if (GetString(p, "neutral_plane") is string np)
        {
            doc.ClearSelection2(true);
            doc.Extension.SelectByID2(np, "PLANE", 0, 0, 0, false, 1, null, 0);
        }
        else
        {
            TrySelectRay(doc.Extension, p, "neutral_face_ray", (int)swSelectType_e.swSelFACES, false, 1);
        }
        if (p.TryGetValue("draft_face_rays", out var dfr) && dfr.ValueKind == JsonValueKind.Array)
        {
            foreach (var item in dfr.EnumerateArray())
            {
                if (item.ValueKind == JsonValueKind.Object &&
                    item.TryGetProperty("origin_mm", out var oEl) && item.TryGetProperty("dir", out var dEl) &&
                    oEl.GetArrayLength() >= 3 && dEl.GetArrayLength() >= 3)
                {
                    doc.Extension.SelectByRay(
                        oEl[0].GetDouble() * MmToM, oEl[1].GetDouble() * MmToM, oEl[2].GetDouble() * MmToM,
                        dEl[0].GetDouble(), dEl[1].GetDouble(), dEl[2].GetDouble(),
                        2.0 * MmToM, (int)swSelectType_e.swSelFACES, true, 2, 0);
                }
            }
        }
        IFeature? feat = doc.FeatureManager.InsertMultiFaceDraft(angRad, flipDir, edgeDraft, propType, stepDraft, bodyDraft);
        doc.ClearSelection2(true);
        if (feat is null)
            return InvokeCommandFallback(swCommands_e.swCommands_InsertFaceDraft, "InsertMultiFaceDraft returned null (verify neutral plane Mark=1 and draft faces Mark=2).");
        return ComOk(new() { ["feature"] = feat.Name, ["angle_deg"] = angRad * 180.0 / Math.PI });
    }

    private Dictionary<string, object?> HandleFeatureRevolveCut(IModelDoc2 doc, Dictionary<string, JsonElement> p)
    {
        RequirePart(doc, "feature_revolve_cut");
        if (GetString(p, "sketch_name") is string skName)
        {
            doc.ClearSelection2(true);
            doc.Extension.SelectByID2(skName, "SKETCH", 0, 0, 0, false, 0, null, 0);
        }
        if (GetString(p, "axis_name") is string axName)
            doc.Extension.SelectByID2(axName, "AXIS", 0, 0, 0, true, 4, null, 0);
        double angRad = GetDouble(p, "angle_deg", 360.0) * Math.PI / 180.0;
        double ang2Rad = GetDouble(p, "angle2_deg", 0.0) * Math.PI / 180.0;
        IFeature? feat = doc.FeatureManager.FeatureRevolve2(
            !GetBool(p, "both_directions", false), true, false, true,
            GetBool(p, "reverse_dir", false), false,
            (int)swEndConditions_e.swEndCondBlind, (int)swEndConditions_e.swEndCondBlind,
            angRad, ang2Rad, false, false, 0.0, 0.0, 0, 0.0, 0.0, false, true, true);
        doc.ClearSelection2(true);
        if (feat is null)
            throw new InvalidOperationException("FeatureRevolve2 (cut) returned null (verify closed profile sketch and axis Mark=4).");
        return ComOk(new() { ["feature"] = feat.Name, ["angle_deg"] = angRad * 180.0 / Math.PI });
    }

    private Dictionary<string, object?> HandleFeatureSweptCut(IModelDoc2 doc, Dictionary<string, JsonElement> p)
    {
        RequirePart(doc, "feature_swept_cut");
        bool circ = GetBool(p, "circular_profile", false);
        double circDiaM = GetDouble(p, "circular_profile_dia_mm", 0.0) * MmToM;
        if (GetString(p, "profile_name") is string prof && GetString(p, "path_name") is string path)
        {
            doc.ClearSelection2(true);
            doc.Extension.SelectByID2(prof, "SKETCH", 0, 0, 0, false, 1, null, 0);
            doc.Extension.SelectByID2(path, "SKETCH", 0, 0, 0, true, 4, null, 0);
        }
        IFeature? feat = doc.FeatureManager.InsertCutSwept5(
            GetBool(p, "propagate", true), false, 0, true, true, 0, 0,
            false, 0.0, 0.0, 0, 0, true, true, 0.0, true, false, false, false,
            circ, circDiaM, 0);
        doc.ClearSelection2(true);
        if (feat is null)
            throw new InvalidOperationException("InsertCutSwept5 returned null (verify profile Mark=1 and path Mark=4).");
        return ComOk(new() { ["feature"] = feat.Name, ["circular_profile"] = circ });
    }

    private Dictionary<string, object?> HandleFeatureLoftedCut(IModelDoc2 doc, Dictionary<string, JsonElement> p)
    {
        RequirePart(doc, "feature_lofted_cut");
        var profiles = GetStringArray(p, "profile_names");
        if (profiles.Count > 0)
        {
            doc.ClearSelection2(true);
            SelectNamesWithMark(doc.Extension, profiles, "SKETCH", 1, false);
        }
        IFeature? feat = doc.FeatureManager.InsertCutBlend(
            GetBool(p, "closed", false),
            GetBool(p, "keep_tangency", true),
            false, 1.0,
            (short)GetInt(p, "start_matching_type", 0),
            (short)GetInt(p, "end_matching_type", 0),
            false, 0.0, 0.0, 0, true, true);
        doc.ClearSelection2(true);
        if (feat is null)
            throw new InvalidOperationException("InsertCutBlend returned null (verify ordered profiles Mark=1).");
        return ComOk(new() { ["feature"] = feat.Name });
    }

    private Dictionary<string, object?> HandleFeatureWrap(IModelDoc2 doc, Dictionary<string, JsonElement> p)
    {
        RequirePart(doc, "feature_wrap");
        int wrapType = (GetString(p, "wrap_type") ?? "emboss").Trim().ToLowerInvariant() switch
        {
            "engrave" or "deboss" => (int)swWrapSketchType_e.swWrapSketchType_Engrave,
            "scribe" => (int)swWrapSketchType_e.swWrapSketchType_Scribe,
            _ => (int)swWrapSketchType_e.swWrapSketchType_Emboss,
        };
        int method = (GetString(p, "method") ?? "analytical").Trim().ToLowerInvariant() == "spline"
            ? (int)swWrapMethods_e.swWrapMethods_SplineSurface
            : (int)swWrapMethods_e.swWrapMethods_Analytical;
        if (GetString(p, "sketch_name") is string skName)
        {
            doc.ClearSelection2(true);
            doc.Extension.SelectByID2(skName, "SKETCH", 0, 0, 0, false, 4, null, 0);
        }
        TrySelectRay(doc.Extension, p, "face_ray", (int)swSelectType_e.swSelFACES, true, 1);

        IFeature? feat = doc.FeatureManager.InsertWrapFeature2(
            wrapType,
            GetDouble(p, "thickness_mm", 1.0) * MmToM,
            GetBool(p, "reverse_dir", false),
            method,
            GetInt(p, "mesh_factor", 5));
        doc.ClearSelection2(true);
        if (feat is null)
            throw new InvalidOperationException("InsertWrapFeature2 returned null (verify sketch Mark=4 and target face Mark=1).");
        return ComOk(new() { ["feature"] = feat.Name, ["wrap_type"] = wrapType });
    }

    private Dictionary<string, object?> HandleFeatureDome(IModelDoc2 doc, Dictionary<string, JsonElement> p)
    {
        RequirePart(doc, "feature_dome");
        TrySelectRay(doc.Extension, p, "face_ray", (int)swSelectType_e.swSelFACES, false, 0);
        double heightM = GetDouble(p, "height_mm", 5.0) * MmToM;
        bool rev = GetBool(p, "reverse_dir", false);
        bool elliptical = GetBool(p, "elliptical", false);
        int before = CountTopLevelFeatures(doc);
        doc.InsertDome(heightM, rev, elliptical);
        doc.ClearSelection2(true);
        if (CountTopLevelFeatures(doc) <= before)
            throw new InvalidOperationException("InsertDome did not create a feature (verify face selected).");
        return ComOk(new() { ["feature"] = GetLastFeature(doc)?.Name, ["height_mm"] = heightM * 1000.0 });
    }

    private Dictionary<string, object?> HandleFeatureIndent(IModelDoc2 doc, Dictionary<string, JsonElement> p)
    {
        RequirePart(doc, "feature_indent");
        if (GetString(p, "target_body") is string tb)
        {
            doc.ClearSelection2(true);
            doc.Extension.SelectByID2(tb, "SOLIDBODY", 0, 0, 0, false, 1, null, 0);
        }
        var tools = GetStringArray(p, "tool_bodies");
        if (tools.Count > 0)
            SelectNamesWithMark(doc.Extension, tools, "SOLIDBODY", 2, appendStart: true);

        IFeature? feat = doc.FeatureManager.InsertIndent(
            GetDouble(p, "thickness_mm", 2.0) * MmToM,
            GetDouble(p, "clearance_mm", 0.5) * MmToM,
            GetBool(p, "exclude", false),
            GetBool(p, "reverse_clearance_dir", false),
            GetBool(p, "cut", false),
            GetBool(p, "reverse_cut_dir", false));
        doc.ClearSelection2(true);
        if (feat is null)
            throw new InvalidOperationException("InsertIndent returned null (verify target body Mark=1 and tool bodies Mark=2).");
        return ComOk(new() { ["feature"] = feat.Name });
    }

    private Dictionary<string, object?> HandleFeatureCombine(IModelDoc2 doc, Dictionary<string, JsonElement> p)
    {
        IPartDoc part = RequirePart(doc, "feature_combine");
        string mainName = GetString(p, "main_body") ?? throw new ArgumentException("main_body is required.");
        var toolNames = GetStringArray(p, "tool_bodies");
        if (toolNames.Count == 0)
            throw new ArgumentException("tool_bodies array (non-empty) is required.");

        IBody2 mainBody = FindBodyByName(part, mainName, (int)swBodyType_e.swSolidBody)
            ?? throw new InvalidOperationException($"Main solid body '{mainName}' not found.");
        var toolBodies = GetBodiesByNames(part, toolNames, (int)swBodyType_e.swSolidBody).Cast<object>().ToArray();
        if (toolBodies.Length == 0)
            throw new InvalidOperationException("No matching tool solid bodies found.");

        int op = (GetString(p, "operation") ?? "add").Trim().ToLowerInvariant() switch
        {
            "subtract" or "cut" => (int)swBodyOperationType_e.SWBODYCUT,
            "common" or "intersect" => (int)swBodyOperationType_e.SWBODYINTERSECT,
            _ => (int)swBodyOperationType_e.SWBODYADD,
        };
        IFeature? feat = doc.FeatureManager.InsertCombineFeature(op, (Body2)mainBody, toolBodies);
        if (feat is null)
            throw new InvalidOperationException("InsertCombineFeature returned null.");
        return ComOk(new() { ["feature"] = feat.Name, ["operation"] = op, ["main_body"] = mainName, ["tool_count"] = toolBodies.Length });
    }

    private Dictionary<string, object?> HandleFeatureSplit(IModelDoc2 doc, Dictionary<string, JsonElement> p)
    {
        RequirePart(doc, "feature_split");
        string mode = (GetString(p, "mode") ?? "body").Trim().ToLowerInvariant();
        if (mode == "split_line")
        {
            if (GetString(p, "sketch_name") is string sk)
            {
                doc.ClearSelection2(true);
                doc.Extension.SelectByID2(sk, "SKETCH", 0, 0, 0, false, 0, null, 0);
            }
            TrySelectRay(doc.Extension, p, "face_ray", (int)swSelectType_e.swSelFACES, true, 0);
            int before = CountTopLevelFeatures(doc);
            doc.InsertSplitLineProject(GetBool(p, "directional", false), GetBool(p, "flip_dir", false));
            doc.ClearSelection2(true);
            if (CountTopLevelFeatures(doc) <= before)
                throw new InvalidOperationException("InsertSplitLineProject did not create a feature.");
            return ComOk(new() { ["mode"] = "split_line", ["feature"] = GetLastFeature(doc)?.Name });
        }

        if (GetString(p, "trim_tool") is string tool)
        {
            doc.ClearSelection2(true);
            if (!doc.Extension.SelectByID2(tool, GetString(p, "tool_type") ?? "PLANE", 0, 0, 0, false, 0, null, 0))
                doc.Extension.SelectByID2(tool, "SURFACEBODY", 0, 0, 0, false, 0, null, 0);
        }
        object? preBodies = doc.FeatureManager.PreSplitBody2();
        if (preBodies is not object[] bodyArr || bodyArr.Length == 0)
            return InvokeCommandFallback(swCommands_e.swCommands_InsertSplitFeat, "PreSplitBody2 returned no resulting bodies (verify trim tool intersects body).");

        bool consume = GetBool(p, "consume_cut", false);
        var flags = Enumerable.Repeat((object)true, bodyArr.Length).ToArray();
        var origins = new object[bodyArr.Length];
        var paths = Enumerable.Repeat((object)"", bodyArr.Length).ToArray();
        object? res = doc.FeatureManager.PostSplitBody2(flags, consume, origins, paths, "");
        doc.ClearSelection2(true);
        return ComOk(new()
        {
            ["mode"] = "body",
            ["split_body_count"] = bodyArr.Length,
            ["created"] = res is not null,
        });
    }

    private Dictionary<string, object?> HandleFeatureMoveCopyBody(IModelDoc2 doc, Dictionary<string, JsonElement> p)
    {
        RequirePart(doc, "feature_move_copy_body");
        var bodies = GetStringArray(p, "body_names");
        if (bodies.Count > 0)
        {
            doc.ClearSelection2(true);
            SelectNamesWithMark(doc.Extension, bodies, "SOLIDBODY", 1, false);
        }
        double dx = GetDouble(p, "dx_mm", 0.0) * MmToM;
        double dy = GetDouble(p, "dy_mm", 0.0) * MmToM;
        double dz = GetDouble(p, "dz_mm", 0.0) * MmToM;
        double dist = Math.Sqrt(dx * dx + dy * dy + dz * dz);
        double ux = dist > 1e-12 ? dx / dist : 0.0;
        double uy = dist > 1e-12 ? dy / dist : 0.0;
        double uz = dist > 1e-12 ? dz / dist : 0.0;
        double rx = GetDouble(p, "rx_deg", 0.0) * Math.PI / 180.0;
        double ry = GetDouble(p, "ry_deg", 0.0) * Math.PI / 180.0;
        double rz = GetDouble(p, "rz_deg", 0.0) * Math.PI / 180.0;
        double px = GetDouble(p, "rot_origin_x_mm", 0.0) * MmToM;
        double py = GetDouble(p, "rot_origin_y_mm", 0.0) * MmToM;
        double pz = GetDouble(p, "rot_origin_z_mm", 0.0) * MmToM;
        bool copy = GetBool(p, "copy", false);
        int copies = Math.Max(1, GetInt(p, "num_copies", 1));

        IFeature? feat = doc.FeatureManager.InsertMoveCopyBody2(ux, uy, uz, dist, px, py, pz, rx, ry, rz, copy, copies);
        doc.ClearSelection2(true);
        if (feat is null)
            throw new InvalidOperationException("InsertMoveCopyBody2 returned null (verify solid body selected Mark=1).");
        return ComOk(new() { ["feature"] = feat.Name, ["copy"] = copy, ["num_copies"] = copies });
    }

    private Dictionary<string, object?> HandleFeatureScale(IModelDoc2 doc, Dictionary<string, JsonElement> p)
    {
        RequirePart(doc, "feature_scale");
        var bodies = GetStringArray(p, "body_names");
        if (bodies.Count > 0)
        {
            doc.ClearSelection2(true);
            SelectNamesWithMark(doc.Extension, bodies, "SOLIDBODY", 1, false);
        }
        bool uniform = GetBool(p, "uniform", true);
        double sx = GetDouble(p, "scale_x", GetDouble(p, "scale", 1.0));
        double sy = uniform ? sx : GetDouble(p, "scale_y", 1.0);
        double sz = uniform ? sx : GetDouble(p, "scale_z", 1.0);
        short scaleType = (short)((GetString(p, "scale_about") ?? "centroid").Trim().ToLowerInvariant() switch
        {
            "origin" => (int)swScaleType_e.swScaleAboutOrigin,
            "coord_system" => (int)swScaleType_e.swScaleAboutCoordinateSystem,
            _ => (int)swScaleType_e.swScaleAboutCentroid,
        });
        IFeature? feat = doc.FeatureManager.InsertScale(scaleType, uniform, sx, sy, sz);
        doc.ClearSelection2(true);
        if (feat is null)
            throw new InvalidOperationException("InsertScale returned null.");
        return ComOk(new() { ["feature"] = feat.Name, ["scale"] = new[] { sx, sy, sz }, ["uniform"] = uniform });
    }

    private Dictionary<string, object?> HandleFeatureDeleteBody(IModelDoc2 doc, Dictionary<string, JsonElement> p)
    {
        RequirePart(doc, "feature_delete_body");
        var bodies = GetStringArray(p, "body_names");
        if (bodies.Count > 0)
        {
            doc.ClearSelection2(true);
            int n = SelectNamesWithMark(doc.Extension, bodies, "SOLIDBODY", 1, false);
            if (n == 0) SelectNamesWithMark(doc.Extension, bodies, "SURFACEBODY", 1, false);
        }
        bool keep = GetBool(p, "keep_bodies", false);
        IFeature? feat = doc.FeatureManager.InsertDeleteBody2(keep);
        doc.ClearSelection2(true);
        if (feat is null)
            throw new InvalidOperationException("InsertDeleteBody2 returned null (verify body selected Mark=1).");
        return ComOk(new() { ["feature"] = feat.Name, ["keep_bodies"] = keep });
    }

    private Dictionary<string, object?> HandleFeatureHideShowBody(IModelDoc2 doc, Dictionary<string, JsonElement> p)
    {
        IPartDoc part = RequirePart(doc, "feature_hide_show_body");
        string name = GetString(p, "body_name") ?? throw new ArgumentException("body_name is required.");
        bool hide = GetBool(p, "hide", true);
        IBody2 body = FindBodyByName(part, name, (int)swBodyType_e.swAllBodies)
            ?? throw new InvalidOperationException($"Body '{name}' not found.");
        body.HideBody(hide);
        doc.GraphicsRedraw2();
        return ComOk(new() { ["body_name"] = body.Name, ["hidden"] = hide, ["visible"] = body.Visible });
    }

    private Dictionary<string, object?> HandleFeatureSetColor(IModelDoc2 doc, Dictionary<string, JsonElement> p)
    {
        double[] rgb = ParseRgb(p, "rgb");
        string targetScope = "document";

        if (GetString(p, "body_name") is string bodyName && doc is IPartDoc part)
        {
            IBody2 body = FindBodyByName(part, bodyName, (int)swBodyType_e.swAllBodies)
                ?? throw new InvalidOperationException($"Body '{bodyName}' not found.");
            double[] mp = NormalizeOrDefaultMatProps(body.MaterialPropertyValues2);
            mp[0] = rgb[0]; mp[1] = rgb[1]; mp[2] = rgb[2];
            body.MaterialPropertyValues2 = mp;
            targetScope = $"body:{body.Name}";
        }
        else if (GetString(p, "feature_name") is string featName)
        {
            IFeature feat = FindFeatureByNameSafe(doc, featName)
                ?? throw new InvalidOperationException($"Feature '{featName}' not found.");
            double[] mp = NormalizeOrDefaultMatProps(feat.GetMaterialPropertyValues2((int)swInConfigurationOpts_e.swThisConfiguration, null));
            mp[0] = rgb[0]; mp[1] = rgb[1]; mp[2] = rgb[2];
            feat.SetMaterialPropertyValues2(mp, (int)swInConfigurationOpts_e.swThisConfiguration, null);
            targetScope = $"feature:{feat.Name}";
        }
        else
        {
            double[] mp = NormalizeOrDefaultMatProps(doc.Extension.GetMaterialPropertyValues((int)swInConfigurationOpts_e.swThisConfiguration, null));
            mp[0] = rgb[0]; mp[1] = rgb[1]; mp[2] = rgb[2];
            doc.Extension.SetMaterialPropertyValues(mp, (int)swInConfigurationOpts_e.swThisConfiguration, null);
        }
        doc.GraphicsRedraw2();
        return ComOk(new() { ["target"] = targetScope, ["rgb"] = rgb });
    }

    private Dictionary<string, object?> HandleFeatureSetTransparency(IModelDoc2 doc, Dictionary<string, JsonElement> p)
    {
        double t = Math.Clamp(GetDouble(p, "transparency", 0.5), 0.0, 1.0);
        string targetScope = "document";

        if (GetString(p, "component_name") is string compName && doc is IAssemblyDoc asm)
        {
            IComponent2 comp = asm.GetComponentByName(compName)
                ?? throw new InvalidOperationException($"Component '{compName}' not found.");
            doc.ClearSelection2(true);
            comp.Select4(false, null, false);
            bool ok = asm.SetComponentTransparent(t > 0.01);
            doc.ClearSelection2(true);
            doc.GraphicsRedraw2();
            return ComOk(new() { ["target"] = $"component:{compName}", ["transparent"] = t > 0.01, ["ok"] = ok });
        }
        if (GetString(p, "body_name") is string bodyName && doc is IPartDoc part)
        {
            IBody2 body = FindBodyByName(part, bodyName, (int)swBodyType_e.swAllBodies)
                ?? throw new InvalidOperationException($"Body '{bodyName}' not found.");
            double[] mp = NormalizeOrDefaultMatProps(body.MaterialPropertyValues2);
            mp[7] = t;
            body.MaterialPropertyValues2 = mp;
            targetScope = $"body:{body.Name}";
        }
        else if (GetString(p, "feature_name") is string featName)
        {
            IFeature feat = FindFeatureByNameSafe(doc, featName)
                ?? throw new InvalidOperationException($"Feature '{featName}' not found.");
            double[] mp = NormalizeOrDefaultMatProps(feat.GetMaterialPropertyValues2((int)swInConfigurationOpts_e.swThisConfiguration, null));
            mp[7] = t;
            feat.SetMaterialPropertyValues2(mp, (int)swInConfigurationOpts_e.swThisConfiguration, null);
            targetScope = $"feature:{feat.Name}";
        }
        else
        {
            double[] mp = NormalizeOrDefaultMatProps(doc.Extension.GetMaterialPropertyValues((int)swInConfigurationOpts_e.swThisConfiguration, null));
            mp[7] = t;
            doc.Extension.SetMaterialPropertyValues(mp, (int)swInConfigurationOpts_e.swThisConfiguration, null);
        }
        doc.GraphicsRedraw2();
        return ComOk(new() { ["target"] = targetScope, ["transparency"] = t });
    }

    private Dictionary<string, object?> HandleAsmMirrorComponent(IModelDoc2 doc, Dictionary<string, JsonElement> p)
    {
        IAssemblyDoc asm = RequireAssembly(doc, "asm_mirror_component");
        string planeName = GetString(p, "plane_name") ?? throw new ArgumentException("plane_name is required.");
        var compNames = GetStringArray(p, "component_names");
        if (compNames.Count == 0)
            throw new ArgumentException("component_names array (non-empty) is required.");

        IFeature plane = FindFeatureByNameSafe(doc, planeName)
            ?? throw new InvalidOperationException($"Mirror plane '{planeName}' not found.");
        var comps = new List<object>();
        foreach (string cn in compNames)
        {
            IComponent2? c = asm.GetComponentByName(cn);
            if (c is null) throw new InvalidOperationException($"Component '{cn}' not found.");
            comps.Add(c);
        }
        bool oppHand = GetBool(p, "opposite_hand", false);
        int[] orientations = Enumerable.Repeat(0, comps.Count).ToArray();
        object? res = asm.MirrorComponents3(
            plane,
            oppHand ? null! : comps.ToArray(),
            oppHand ? null! : orientations,
            GetBool(p, "orient_about_com", false),
            oppHand ? comps.ToArray() : null!,
            GetBool(p, "create_derived_configs", false),
            null!,
            (int)swMirrorComponentNameModifier_e.swMirrorComponentName_Prefix,
            GetString(p, "name_prefix") ?? "Mirror",
            GetString(p, "output_dir") ?? "",
            0,
            GetBool(p, "break_links", false),
            GetBool(p, "preserve_z_axis", true),
            GetBool(p, "sync_flexible", false));
        if (res is null)
            throw new InvalidOperationException("MirrorComponents3 returned null.");
        doc.EditRebuild3();
        return ComOk(new() { ["plane"] = planeName, ["components"] = compNames, ["mirrored"] = true });
    }

    private Dictionary<string, object?> HandleAsmLinearComponentPattern(IModelDoc2 doc, Dictionary<string, JsonElement> p)
    {
        IAssemblyDoc asm = RequireAssembly(doc, "asm_linear_component_pattern");
        var compNames = GetStringArray(p, "component_names");
        if (compNames.Count == 0)
            return InvokeCommandFallback(swCommands_e.swCommands_Component_Pattern_Linear, "component_names required; launched Linear Component Pattern dialog.");

        var comps = new List<object>();
        foreach (string cn in compNames)
            comps.Add(asm.GetComponentByName(cn) ?? throw new InvalidOperationException($"Component '{cn}' not found."));

        if (doc.FeatureManager.CreateDefinition((int)swFeatureNameID_e.swFmLocalLPattern) is not ILocalLinearPatternFeatureData data)
            throw new InvalidOperationException("CreateDefinition(swFmLocalLPattern) returned null.");

        data.SeedComponentArray = comps.ToArray();
        data.D1TotalInstances = Math.Max(1, GetInt(p, "d1_count", 2));
        data.D1Spacing = GetDouble(p, "d1_spacing_mm", 25.0) * MmToM;
        data.D1ReverseDirection = GetBool(p, "d1_reverse", false);
        if (GetString(p, "d1_axis_name") is string d1Name)
        {
            doc.ClearSelection2(true);
            if (!doc.Extension.SelectByID2(d1Name, "AXIS", 0, 0, 0, false, 0, null, 0))
                doc.Extension.SelectByID2(d1Name, "EDGE", 0, 0, 0, false, 0, null, 0);
            data.D1Axis = ((ISelectionMgr)doc.SelectionManager).GetSelectedObject6(1, -1);
        }
        int d2Count = GetInt(p, "d2_count", 1);
        if (d2Count > 1)
        {
            data.D2TotalInstances = d2Count;
            data.D2Spacing = GetDouble(p, "d2_spacing_mm", 25.0) * MmToM;
            data.D2ReverseDirection = GetBool(p, "d2_reverse", false);
            if (GetString(p, "d2_axis_name") is string d2Name)
            {
                doc.ClearSelection2(true);
                if (!doc.Extension.SelectByID2(d2Name, "AXIS", 0, 0, 0, false, 0, null, 0))
                    doc.Extension.SelectByID2(d2Name, "EDGE", 0, 0, 0, false, 0, null, 0);
                data.D2Axis = ((ISelectionMgr)doc.SelectionManager).GetSelectedObject6(1, -1);
            }
        }
        IFeature? feat = doc.FeatureManager.CreateFeature(data);
        doc.ClearSelection2(true);
        if (feat is null)
            return InvokeCommandFallback(swCommands_e.swCommands_Component_Pattern_Linear, "CreateFeature(LocalLinearPattern) returned null (verify d1_axis_name/selection).");
        return ComOk(new() { ["feature"] = feat.Name, ["d1_count"] = data.D1TotalInstances, ["d2_count"] = d2Count });
    }

    private Dictionary<string, object?> HandleAsmCircularComponentPattern(IModelDoc2 doc, Dictionary<string, JsonElement> p)
    {
        IAssemblyDoc asm = RequireAssembly(doc, "asm_circular_component_pattern");
        var compNames = GetStringArray(p, "component_names");
        if (compNames.Count == 0)
            return InvokeCommandFallback(swCommands_e.swCommands_Component_Pattern_Circular, "component_names required; launched Circular Component Pattern dialog.");

        var comps = new List<object>();
        foreach (string cn in compNames)
            comps.Add(asm.GetComponentByName(cn) ?? throw new InvalidOperationException($"Component '{cn}' not found."));

        if (doc.FeatureManager.CreateDefinition((int)swFeatureNameID_e.swFmLocalCirPattern) is not ILocalCircularPatternFeatureData data)
            throw new InvalidOperationException("CreateDefinition(swFmLocalCirPattern) returned null.");

        data.SeedComponentArray = comps.ToArray();
        data.TotalInstances = Math.Max(2, GetInt(p, "count", 4));
        data.EqualSpacing = GetBool(p, "equal_spacing", true);
        data.Spacing = GetDouble(p, "angle_deg", 360.0) * Math.PI / 180.0;
        data.ReverseDirection = GetBool(p, "reverse", false);
        if (GetString(p, "axis_name") is string axName)
        {
            doc.ClearSelection2(true);
            if (!doc.Extension.SelectByID2(axName, "AXIS", 0, 0, 0, false, 0, null, 0))
                doc.Extension.SelectByID2(axName, "FACE", 0, 0, 0, false, 0, null, 0);
            data.Axis = ((ISelectionMgr)doc.SelectionManager).GetSelectedObject6(1, -1);
        }
        IFeature? feat = doc.FeatureManager.CreateFeature(data);
        doc.ClearSelection2(true);
        if (feat is null)
            return InvokeCommandFallback(swCommands_e.swCommands_Component_Pattern_Circular, "CreateFeature(LocalCircularPattern) returned null (verify axis_name/selection).");
        return ComOk(new() { ["feature"] = feat.Name, ["count"] = data.TotalInstances });
    }

    private Dictionary<string, object?> HandleAsmDissolveSubassembly(IModelDoc2 doc, Dictionary<string, JsonElement> p)
    {
        IAssemblyDoc asm = RequireAssembly(doc, "asm_dissolve_subassembly");
        string compName = GetString(p, "component_name") ?? throw new ArgumentException("component_name is required.");
        IComponent2 comp = asm.GetComponentByName(compName)
            ?? throw new InvalidOperationException($"Subassembly component '{compName}' not found.");
        doc.ClearSelection2(true);
        comp.Select4(false, null, false);
        bool ok = asm.DissolveSubAssembly();
        doc.ClearSelection2(true);
        doc.EditRebuild3();
        return ComOk(new() { ["component_name"] = compName, ["dissolved"] = ok });
    }

    private Dictionary<string, object?> HandleAsmFormNewSubassembly(IModelDoc2 doc, Dictionary<string, JsonElement> p)
    {
        IAssemblyDoc asm = RequireAssembly(doc, "asm_form_new_subassembly");
        var compNames = GetStringArray(p, "component_names");
        if (compNames.Count > 0)
        {
            doc.ClearSelection2(true);
            bool append = false;
            foreach (string cn in compNames)
            {
                IComponent2 comp = asm.GetComponentByName(cn)
                    ?? throw new InvalidOperationException($"Component '{cn}' not found.");
                comp.Select4(append, null, false);
                append = true;
            }
        }
        if (GetString(p, "output_path") is string outPath && !string.IsNullOrWhiteSpace(outPath))
        {
            if (!outPath.EndsWith(".SLDASM", StringComparison.OrdinalIgnoreCase))
                outPath += ".SLDASM";
            Directory.CreateDirectory(Path.GetDirectoryName(Path.GetFullPath(outPath)) ?? ".");
            bool ok = asm.MakeAssemblyFromSelectedComponents(outPath);
            doc.ClearSelection2(true);
            if (!ok)
                throw new InvalidOperationException($"MakeAssemblyFromSelectedComponents returned false for '{outPath}'.");
            return ComOk(new() { ["output_path"] = outPath, ["created"] = true, ["components"] = compNames });
        }
        return InvokeCommandFallback(swCommands_e.swCommands_Form_Newassembly, "No output_path provided; launched Form New Subassembly command.");
    }

    private Dictionary<string, object?> HandleAsmPackAndGo(IModelDoc2 doc, Dictionary<string, JsonElement> p)
    {
        IPackAndGo? pg = doc.Extension.GetPackAndGo();
        if (pg is null)
            throw new InvalidOperationException("IModelDocExtension.GetPackAndGo returned null.");

        pg.IncludeDrawings = GetBool(p, "include_drawings", false);
        pg.IncludeSimulationResults = GetBool(p, "include_simulation", false);
        pg.IncludeToolboxComponents = GetBool(p, "include_toolbox", false);
        pg.FlattenToSingleFolder = GetBool(p, "flatten", true);
        if (GetString(p, "prefix") is string pfx) pg.AddPrefix = pfx;
        if (GetString(p, "suffix") is string sfx) pg.AddSuffix = sfx;

        pg.GetDocumentNames(out object docNamesObj);
        string[] srcNames = (docNamesObj as string[]) ?? Array.Empty<string>();
        pg.GetDocumentSaveToNames(out object saveNamesObj, out object statusesObj);
        string[] saveNames = (saveNamesObj as string[]) ?? Array.Empty<string>();

        string mode = (GetString(p, "mode") ?? "inspect").Trim().ToLowerInvariant();
        if (mode == "save")
        {
            string destDir = GetString(p, "dest_dir") ?? throw new ArgumentException("dest_dir is required when mode='save'.");
            Directory.CreateDirectory(destDir);
            if (!pg.SetSaveToName(true, destDir))
                throw new InvalidOperationException($"PackAndGo.SetSaveToName failed for '{destDir}'.");
            object? saveRes = doc.Extension.SavePackAndGo((PackAndGo)pg);
            int[] codes = (saveRes as int[]) ?? Array.Empty<int>();
            bool allOk = codes.Length > 0 && codes.All(c => c == (int)swPackAndGoSaveStatus_e.swPackAndGoSaveStatus_Succeed);
            pg.GetDocumentSaveToNames(out object savedNamesObj, out _);
            return ComOk(new()
            {
                ["mode"] = "save",
                ["dest_dir"] = destDir,
                ["document_count"] = srcNames.Length,
                ["source_files"] = srcNames,
                ["saved_files"] = (savedNamesObj as string[]) ?? Array.Empty<string>(),
                ["status_codes"] = codes,
                ["all_succeeded"] = allOk,
            });
        }

        return ComOk(new()
        {
            ["mode"] = "inspect",
            ["document_count"] = srcNames.Length,
            ["source_files"] = srcNames,
            ["planned_save_to"] = saveNames,
            ["status_codes"] = (statusesObj as int[]) ?? Array.Empty<int>(),
        });
    }

    #endregion

    #region 8. Equations & Extended Generators

    private Dictionary<string, object?> HandleGeneratePulleySprocket(IModelDoc2 doc, Dictionary<string, JsonElement> p)
    {
        RequirePart(doc, "generate_pulley_sprocket");
        string kind = (GetString(p, "kind") ?? "sprocket").Trim().ToLowerInvariant();
        double teeth = GetDouble(p, "teeth", 24.0);
        double pitchMm = GetDouble(p, "pitch_mm", kind == "pulley" ? 5.0 : 12.7);
        double boreMm = GetDouble(p, "bore_dia_mm", 12.0);
        double hubMm = GetDouble(p, "hub_dia_mm", Math.Max(boreMm * 1.8, 22.0));
        double faceWidthMm = GetDouble(p, "face_width_mm", kind == "pulley" ? 15.0 : 7.8);
        double rollerMm = GetDouble(p, "roller_dia_mm", pitchMm * 0.625);

        double pitchDiaMm = kind == "sprocket"
            ? pitchMm / Math.Sin(Math.PI / teeth)
            : (teeth * pitchMm) / Math.PI;
        double outsideDiaMm = kind == "sprocket"
            ? pitchDiaMm + 0.6 * pitchMm
            : pitchDiaMm - 0.5;
        double rootDiaMm = kind == "sprocket"
            ? pitchDiaMm - rollerMm
            : outsideDiaMm - 0.45 * pitchMm;

        IEquationMgr eqMgr = doc.GetEquationMgr();
        UpsertEquation(eqMgr, "Teeth", Fmt(teeth));
        UpsertEquation(eqMgr, "Pitch", Fmt(pitchMm));
        UpsertEquation(eqMgr, "BoreDia", Fmt(boreMm));
        UpsertEquation(eqMgr, "HubDia", Fmt(hubMm));
        UpsertEquation(eqMgr, "FaceWidth", Fmt(faceWidthMm));
        if (kind == "sprocket")
        {
            UpsertEquation(eqMgr, "RollerDia", Fmt(rollerMm));
            UpsertEquation(eqMgr, "PitchDia", "\"Pitch\" / sin(pi / \"Teeth\")");
            UpsertEquation(eqMgr, "OutsideDia", "\"PitchDia\" + 0.6 * \"Pitch\"");
            UpsertEquation(eqMgr, "RootDia", "\"PitchDia\" - \"RollerDia\"");
        }
        else
        {
            UpsertEquation(eqMgr, "PitchDia", "(\"Teeth\" * \"Pitch\") / pi");
            UpsertEquation(eqMgr, "OutsideDia", "\"PitchDia\" - 0.5");
            UpsertEquation(eqMgr, "RootDia", "\"OutsideDia\" - 0.45 * \"Pitch\"");
        }
        eqMgr.EvaluateAll();

        bool createdSketch = false;
        if (GetBool(p, "create_sketch", false))
        {
            if (doc.SketchManager.ActiveSketch is null)
            {
                doc.Extension.SelectByID2(GetString(p, "plane_name") ?? "Front Plane", "PLANE", 0, 0, 0, false, 0, null, 0);
                doc.SketchManager.InsertSketch(true);
            }
            doc.SketchManager.CreateCircleByRadius(0, 0, 0, (outsideDiaMm * 0.5) * MmToM);
            doc.SketchManager.CreateCircleByRadius(0, 0, 0, (boreMm * 0.5) * MmToM);
            doc.SketchManager.CreateCircleByRadius(0, 0, 0, (pitchDiaMm * 0.5) * MmToM);
            createdSketch = true;
        }
        doc.EditRebuild3();

        return ComOk(new()
        {
            ["generator"] = kind,
            ["teeth"] = teeth,
            ["pitch_mm"] = pitchMm,
            ["pitch_dia_mm"] = Math.Round(pitchDiaMm, 4),
            ["outside_dia_mm"] = Math.Round(outsideDiaMm, 4),
            ["root_dia_mm"] = Math.Round(rootDiaMm, 4),
            ["sketch_created"] = createdSketch,
        });
    }

    private Dictionary<string, object?> HandleGenerateSpline(IModelDoc2 doc, Dictionary<string, JsonElement> p)
    {
        RequirePart(doc, "generate_spline");
        var ptsM = new List<double>();
        string curveType = (GetString(p, "curve_type") ?? "points").Trim().ToLowerInvariant();
        if (p.ContainsKey("points_mm"))
        {
            ptsM = ParsePointsFlatMmToM(p, "points_mm", forceZZero: GetBool(p, "planar", true));
        }
        else
        {
            int n = Math.Clamp(GetInt(p, "num_points", 32), 4, 200);
            double scaleMm = GetDouble(p, "scale_mm", 50.0);
            double ampMm = GetDouble(p, "amplitude_mm", 10.0);
            double periods = GetDouble(p, "periods", 1.0);
            for (int i = 0; i < n; i++)
            {
                double u = (double)i / (n - 1);
                double x, y;
                switch (curveType)
                {
                    case "cycloid":
                    {
                        double t = u * 2.0 * Math.PI * periods;
                        x = (scaleMm / (2.0 * Math.PI * Math.Max(periods, 1e-6))) * (t - Math.Sin(t));
                        y = ampMm * (1.0 - Math.Cos(t)) * 0.5;
                        break;
                    }
                    case "spiral":
                    case "archimedean_spiral":
                    {
                        double t = u * 2.0 * Math.PI * periods;
                        double r = scaleMm * u;
                        x = r * Math.Cos(t);
                        y = r * Math.Sin(t);
                        break;
                    }
                    case "catenary":
                    {
                        double t = (u - 0.5) * 2.0;
                        x = t * scaleMm * 0.5;
                        y = ampMm * (Math.Cosh(t) - 1.0);
                        break;
                    }
                    default: // sine
                        x = u * scaleMm;
                        y = ampMm * Math.Sin(u * 2.0 * Math.PI * periods);
                        break;
                }
                ptsM.Add(x * MmToM);
                ptsM.Add(y * MmToM);
                ptsM.Add(0.0);
            }
        }

        if (doc.SketchManager.ActiveSketch is null)
        {
            if (GetBool(p, "is_3d", false))
                doc.SketchManager.Insert3DSketch(true);
            else
            {
                doc.Extension.SelectByID2(GetString(p, "plane_name") ?? "Front Plane", "PLANE", 0, 0, 0, false, 0, null, 0);
                doc.SketchManager.InsertSketch(true);
            }
        }
        SketchSegment? seg = doc.SketchManager.CreateSpline2(ptsM.ToArray(), GetBool(p, "simulate_natural_ends", false));
        if (seg is null)
            throw new InvalidOperationException("CreateSpline2 returned null.");

        if (GetBool(p, "store_params", true))
        {
            IEquationMgr eqMgr = doc.GetEquationMgr();
            UpsertEquation(eqMgr, "SplinePointCount", Fmt(ptsM.Count / 3));
            eqMgr.EvaluateAll();
        }
        return ComOk(new()
        {
            ["generator"] = "spline",
            ["curve_type"] = curveType,
            ["point_count"] = ptsM.Count / 3,
            ["created"] = true,
        });
    }

    private Dictionary<string, object?> HandleGenerateCam(IModelDoc2 doc, Dictionary<string, JsonElement> p)
    {
        RequirePart(doc, "generate_cam");
        double baseR = GetDouble(p, "base_radius_mm", 25.0);
        double maxLift = GetDouble(p, "max_lift_mm", 12.0);
        double rollerR = GetDouble(p, "roller_radius_mm", 5.0);
        double riseDeg = GetDouble(p, "rise_angle_deg", 120.0);
        double dwellTopDeg = GetDouble(p, "dwell_top_deg", 40.0);
        double returnDeg = GetDouble(p, "return_angle_deg", 120.0);
        double shaftDia = GetDouble(p, "shaft_dia_mm", 10.0);
        double thickness = GetDouble(p, "thickness_mm", 10.0);
        string law = (GetString(p, "motion_law") ?? "harmonic").Trim().ToLowerInvariant();
        if (riseDeg + dwellTopDeg + returnDeg > 360.0)
            throw new ArgumentException("rise_angle_deg + dwell_top_deg + return_angle_deg must be <= 360.");

        IEquationMgr eqMgr = doc.GetEquationMgr();
        UpsertEquation(eqMgr, "CamBaseRadius", Fmt(baseR));
        UpsertEquation(eqMgr, "CamMaxLift", Fmt(maxLift));
        UpsertEquation(eqMgr, "CamRollerRadius", Fmt(rollerR));
        UpsertEquation(eqMgr, "CamRiseAngleDeg", Fmt(riseDeg));
        UpsertEquation(eqMgr, "CamDwellTopDeg", Fmt(dwellTopDeg));
        UpsertEquation(eqMgr, "CamReturnAngleDeg", Fmt(returnDeg));
        UpsertEquation(eqMgr, "CamShaftDia", Fmt(shaftDia));
        UpsertEquation(eqMgr, "CamThickness", Fmt(thickness));
        UpsertEquation(eqMgr, "CamPeakRadius", "\"CamBaseRadius\" + \"CamMaxLift\"");
        eqMgr.EvaluateAll();

        bool createdSketch = false;
        int n = Math.Clamp(GetInt(p, "num_points", 72), 16, 360);
        if (GetBool(p, "create_sketch", true))
        {
            if (doc.SketchManager.ActiveSketch is null)
            {
                doc.Extension.SelectByID2(GetString(p, "plane_name") ?? "Front Plane", "PLANE", 0, 0, 0, false, 0, null, 0);
                doc.SketchManager.InsertSketch(true);
            }
            var flatM = new List<double>((n + 1) * 3);
            for (int i = 0; i <= n; i++)
            {
                double deg = 360.0 * i / n;
                double lift;
                if (deg <= riseDeg && riseDeg > 0)
                    lift = ComputeCamLift(law, deg / riseDeg, maxLift);
                else if (deg <= riseDeg + dwellTopDeg)
                    lift = maxLift;
                else if (deg <= riseDeg + dwellTopDeg + returnDeg && returnDeg > 0)
                    lift = maxLift - ComputeCamLift(law, (deg - riseDeg - dwellTopDeg) / returnDeg, maxLift);
                else
                    lift = 0.0;

                double r = baseR + lift;
                double rad = deg * Math.PI / 180.0;
                flatM.Add(r * Math.Cos(rad) * MmToM);
                flatM.Add(r * Math.Sin(rad) * MmToM);
                flatM.Add(0.0);
            }
            SketchSegment? seg = doc.SketchManager.CreateSpline2(flatM.ToArray(), false);
            doc.SketchManager.CreateCircleByRadius(0, 0, 0, (shaftDia * 0.5) * MmToM);
            createdSketch = seg is not null;
        }
        doc.EditRebuild3();

        return ComOk(new()
        {
            ["generator"] = "cam",
            ["motion_law"] = law,
            ["base_radius_mm"] = baseR,
            ["peak_radius_mm"] = baseR + maxLift,
            ["max_lift_mm"] = maxLift,
            ["dwell_bottom_deg"] = 360.0 - riseDeg - dwellTopDeg - returnDeg,
            ["sketch_created"] = createdSketch,
            ["sample_points"] = n + 1,
        });
    }

    private Dictionary<string, object?> HandleGenerateAirfoilProfile(IModelDoc2 doc, Dictionary<string, JsonElement> p)
    {
        RequirePart(doc, "generate_airfoil_profile");
        string naca = (GetString(p, "naca") ?? "2412").Trim();
        if (naca.Length != 4 || !naca.All(char.IsDigit))
            throw new ArgumentException($"Invalid NACA 4-digit code '{naca}'. Expected 4 digits e.g. '2412' or '0012'.");

        double m = (naca[0] - '0') / 100.0;
        double pLoc = (naca[1] - '0') / 10.0;
        double t = int.Parse(naca[2..4], CultureInfo.InvariantCulture) / 100.0;
        double chordMm = GetDouble(p, "chord_mm", 100.0);
        int nPts = Math.Clamp(GetInt(p, "num_points", 40), 10, 150);
        bool closedTe = GetBool(p, "closed_te", true);

        IEquationMgr eqMgr = doc.GetEquationMgr();
        UpsertEquation(eqMgr, "AirfoilChord", Fmt(chordMm));
        UpsertEquation(eqMgr, "AirfoilMaxCamberPct", Fmt(m * 100.0));
        UpsertEquation(eqMgr, "AirfoilMaxCamberPosPct", Fmt(pLoc * 100.0));
        UpsertEquation(eqMgr, "AirfoilThicknessPct", Fmt(t * 100.0));
        eqMgr.EvaluateAll();

        double a4 = closedTe ? -0.1036 : -0.1015;
        var upperM = new List<double>();
        var lowerM = new List<double>();
        for (int i = 0; i <= nPts; i++)
        {
            // Cosine spacing clusters points accurately at leading & trailing edges
            double beta = Math.PI * i / nPts;
            double xc = 0.5 * (1.0 - Math.Cos(beta));
            double yt = 5.0 * t * (0.2969 * Math.Sqrt(xc) - 0.1260 * xc - 0.3516 * xc * xc + 0.2843 * xc * xc * xc + a4 * xc * xc * xc * xc);

            double yc = 0.0, dyc = 0.0;
            if (m > 0.0 && pLoc > 0.0)
            {
                if (xc < pLoc)
                {
                    yc = m / (pLoc * pLoc) * (2.0 * pLoc * xc - xc * xc);
                    dyc = 2.0 * m / (pLoc * pLoc) * (pLoc - xc);
                }
                else
                {
                    yc = m / ((1.0 - pLoc) * (1.0 - pLoc)) * ((1.0 - 2.0 * pLoc) + 2.0 * pLoc * xc - xc * xc);
                    dyc = 2.0 * m / ((1.0 - pLoc) * (1.0 - pLoc)) * (pLoc - xc);
                }
            }
            double theta = Math.Atan(dyc);
            upperM.Add((xc - yt * Math.Sin(theta)) * chordMm * MmToM);
            upperM.Add((yc + yt * Math.Cos(theta)) * chordMm * MmToM);
            upperM.Add(0.0);

            lowerM.Add((xc + yt * Math.Sin(theta)) * chordMm * MmToM);
            lowerM.Add((yc - yt * Math.Cos(theta)) * chordMm * MmToM);
            lowerM.Add(0.0);
        }

        bool createdSketch = false;
        if (GetBool(p, "create_sketch", true))
        {
            if (doc.SketchManager.ActiveSketch is null)
            {
                doc.Extension.SelectByID2(GetString(p, "plane_name") ?? "Front Plane", "PLANE", 0, 0, 0, false, 0, null, 0);
                doc.SketchManager.InsertSketch(true);
            }
            SketchSegment? sUp = doc.SketchManager.CreateSpline2(upperM.ToArray(), false);
            SketchSegment? sLo = doc.SketchManager.CreateSpline2(lowerM.ToArray(), false);
            if (!closedTe)
            {
                int last = (upperM.Count / 3 - 1) * 3;
                doc.SketchManager.CreateLine(upperM[last], upperM[last + 1], 0, lowerM[last], lowerM[last + 1], 0);
            }
            createdSketch = sUp is not null && sLo is not null;
        }
        doc.EditRebuild3();

        return ComOk(new()
        {
            ["generator"] = "airfoil_naca4",
            ["naca"] = naca,
            ["chord_mm"] = chordMm,
            ["max_camber_pct"] = m * 100.0,
            ["thickness_pct"] = t * 100.0,
            ["closed_te"] = closedTe,
            ["points_per_surface"] = nPts + 1,
            ["sketch_created"] = createdSketch,
        });
    }

    private Dictionary<string, object?> HandleGenerateSnapFit(IModelDoc2 doc, Dictionary<string, JsonElement> p)
    {
        RequirePart(doc, "generate_snap_fit");
        double lenMm = GetDouble(p, "beam_length_mm", 20.0);
        double hMm = GetDouble(p, "root_thickness_mm", 2.0);
        double tipHMm = GetDouble(p, "tip_thickness_mm", hMm * 0.5);
        double bMm = GetDouble(p, "beam_width_mm", 6.0);
        double undercutMm = GetDouble(p, "undercut_mm", 1.5);
        double leadInDeg = GetDouble(p, "lead_in_angle_deg", 30.0);
        double retentionDeg = GetDouble(p, "retention_angle_deg", 85.0);
        double permStrain = GetDouble(p, "permissible_strain", 0.02);
        double modulusMPa = GetDouble(p, "youngs_modulus_mpa", 2400.0);

        double estStrain = 1.5 * hMm * undercutMm / (lenMm * lenMm);
        double deflectionForceN = (bMm * hMm * hMm * modulusMPa * estStrain) / (6.0 * lenMm);

        IEquationMgr eqMgr = doc.GetEquationMgr();
        UpsertEquation(eqMgr, "SnapLength", Fmt(lenMm));
        UpsertEquation(eqMgr, "SnapRootThick", Fmt(hMm));
        UpsertEquation(eqMgr, "SnapTipThick", Fmt(tipHMm));
        UpsertEquation(eqMgr, "SnapWidth", Fmt(bMm));
        UpsertEquation(eqMgr, "SnapUndercut", Fmt(undercutMm));
        UpsertEquation(eqMgr, "SnapLeadInDeg", Fmt(leadInDeg));
        UpsertEquation(eqMgr, "SnapRetentionDeg", Fmt(retentionDeg));
        UpsertEquation(eqMgr, "SnapPermStrain", Fmt(permStrain));
        UpsertEquation(eqMgr, "SnapModulusMPa", Fmt(modulusMPa));
        UpsertEquation(eqMgr, "SnapEstStrain", "1.5 * \"SnapRootThick\" * \"SnapUndercut\" / (\"SnapLength\" ^ 2)");
        UpsertEquation(eqMgr, "SnapDeflectionForceN", "(\"SnapWidth\" * \"SnapRootThick\" ^ 2 * \"SnapModulusMPa\" * \"SnapEstStrain\") / (6 * \"SnapLength\")");
        eqMgr.EvaluateAll();
        doc.EditRebuild3();

        return ComOk(new()
        {
            ["generator"] = "snap_fit",
            ["beam_length_mm"] = lenMm,
            ["root_thickness_mm"] = hMm,
            ["undercut_mm"] = undercutMm,
            ["estimated_strain"] = Math.Round(estStrain, 6),
            ["permissible_strain"] = permStrain,
            ["strain_ok"] = estStrain <= permStrain,
            ["estimated_deflection_force_n"] = Math.Round(deflectionForceN, 3),
        });
    }

    private Dictionary<string, object?> HandleEqListAll(IModelDoc2 doc)
    {
        IEquationMgr eqMgr = doc.GetEquationMgr();
        int count = eqMgr.GetCount();
        var items = new List<Dictionary<string, object?>>(count);
        for (int i = 0; i < count; i++)
        {
            string eq = eqMgr.get_Equation(i) ?? "";
            items.Add(new()
            {
                ["index"] = i,
                ["name"] = ExtractEquationLhs(eq),
                ["equation"] = eq,
                ["value"] = eqMgr.get_Value(i),
                ["is_global_variable"] = eqMgr.get_GlobalVariable(i),
                ["disabled"] = eqMgr.get_Disabled(i),
            });
        }
        return ComOk(new()
        {
            ["count"] = count,
            ["disabled_count"] = eqMgr.GetDisabledEquationCount(),
            ["equations"] = items,
        });
    }

    private Dictionary<string, object?> HandleEqSetByName(IModelDoc2 doc, Dictionary<string, JsonElement> p)
    {
        string name = GetString(p, "name") ?? throw new ArgumentException("name is required.");
        string rhs;
        if (p.TryGetValue("expression", out var exprEl) && exprEl.ValueKind == JsonValueKind.String && exprEl.GetString() is string exprStr)
            rhs = exprStr;
        else if (p.TryGetValue("value", out var valEl) && valEl.ValueKind == JsonValueKind.Number)
            rhs = Fmt(valEl.GetDouble());
        else if (p.TryGetValue("value", out var valStrEl) && valStrEl.ValueKind == JsonValueKind.String && valStrEl.GetString() is string vs)
            rhs = vs;
        else
            throw new ArgumentException("Either 'expression' (string) or 'value' (number/string) is required.");

        bool solve = GetBool(p, "solve", true);
        IEquationMgr eqMgr = doc.GetEquationMgr();
        int idx = UpsertEquation(eqMgr, name, rhs, solve);
        if (solve)
        {
            eqMgr.EvaluateAll();
            doc.EditRebuild3();
        }
        return ComOk(new()
        {
            ["index"] = idx,
            ["name"] = name,
            ["expression"] = rhs,
            ["evaluated_value"] = idx >= 0 ? eqMgr.get_Value(idx) : double.NaN,
            ["ok"] = idx >= 0,
        });
    }

    private Dictionary<string, object?> HandleEqEvaluateAll(IModelDoc2 doc)
    {
        IEquationMgr eqMgr = doc.GetEquationMgr();
        int rc = eqMgr.EvaluateAll();
        bool rebuilt = doc.EditRebuild3();
        var ww = ReadWhatsWrong(doc.Extension);
        return ComOk(new()
        {
            ["result_code"] = rc,
            ["rebuilt"] = rebuilt,
            ["equation_count"] = eqMgr.GetCount(),
            ["whats_wrong_count"] = ww.Count,
            ["whats_wrong"] = ww,
        });
    }

    #endregion
}
