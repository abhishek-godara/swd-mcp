using System.Text.Json;
using SolidWorks.Interop.sldworks;
using SolidWorks.Interop.swconst;

namespace SwdMcp.DotNetBridge;

public sealed partial class SolidWorksDriver
{
    private sealed class AssemblySnapshotState
    {
        public string Title { get; init; } = "";
        public int WhatsWrongCount { get; init; }
        public Dictionary<string, double[]> Transforms { get; init; } = new(StringComparer.OrdinalIgnoreCase);
        public Dictionary<string, string> MateStates { get; init; } = new(StringComparer.OrdinalIgnoreCase);
    }

    private AssemblySnapshotState? _lastAssemblySnapshot;

    private static readonly string[] GeometryTruthActionNames =
    {
        "get_geometry_catalog",
        "measure_pairwise_clearances",
        "test_dof_wiggle",
        "swap_mate_entity_live",
        "capture_motion_sweep",
    };

    public static IReadOnlyList<string> GetGeometryTruthActionNames() => GeometryTruthActionNames;

    public Dictionary<string, object?> GetRegisteredActionNames()
    {
        var gt = GetGeometryTruthActionNames();
        var dc = GetDomainsCadActionNames();
        var ad = GetAddinsActionNames();
        var combined = gt.Concat(dc).Concat(ad).Distinct(StringComparer.Ordinal).OrderBy(x => x, StringComparer.Ordinal).ToList();
        return new()
        {
            ["status"] = "ok",
            ["count"] = combined.Count,
            ["geometry_truth_count"] = gt.Count,
            ["domains_cad_count"] = dc.Count,
            ["addins_count"] = ad.Count,
            ["action_names"] = combined,
        };
    }

    public Dictionary<string, object?> SnapshotAssembly(int? targetPid = null)
        => _staQueue.Invoke<Dictionary<string, object?>>(() =>
        {
            var (swApp, status, _, err) = EnsureConnected(targetPid, autoLaunch: false);
            if (swApp is null) return new() { ["status"] = status, ["message"] = err };
            if (swApp.ActiveDoc is not IModelDoc2 doc)
                return new() { ["status"] = "blocked", ["message"] = "No active document." };
            var snap = CaptureAssemblySnapshot(doc);
            _lastAssemblySnapshot = snap;
            return new()
            {
                ["status"] = "ok",
                ["title"] = snap.Title,
                ["component_count"] = snap.Transforms.Count,
                ["mate_count"] = snap.MateStates.Count,
                ["whats_wrong_count"] = snap.WhatsWrongCount,
            };
        });

    public Dictionary<string, object?> ComputeAssemblyDiffLive(double posTolMm = 0.01, int? targetPid = null)
        => _staQueue.Invoke<Dictionary<string, object?>>(() =>
        {
            var (swApp, status, _, err) = EnsureConnected(targetPid, autoLaunch: false);
            if (swApp is null) return new() { ["status"] = status, ["message"] = err };
            if (swApp.ActiveDoc is not IModelDoc2 doc)
                return new() { ["status"] = "blocked", ["message"] = "No active document." };
            if (_lastAssemblySnapshot is null)
                return new() { ["status"] = "blocked", ["message"] = "No baseline snapshot exists. Call POST /snapshot first." };
            var after = CaptureAssemblySnapshot(doc);
            return BuildAssemblyDiffPayload(_lastAssemblySnapshot, after, posTolMm);
        });

    private static AssemblySnapshotState CaptureAssemblySnapshot(IModelDoc2 doc)
    {
        var transforms = new Dictionary<string, double[]>(StringComparer.OrdinalIgnoreCase);
        var mates = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
        if (doc is IAssemblyDoc asm)
        {
            if (asm.GetComponents(false) is object[] comps)
            {
                foreach (object? co in comps)
                {
                    if (co is not IComponent2 c) continue;
                    string cname = c.Name2 ?? "";
                    if (string.IsNullOrEmpty(cname)) continue;
                    if (c.Transform2?.ArrayData is double[] arr && arr.Length >= 16)
                        transforms[cname] = (double[])arr.Clone();
                }
            }
        }
        try
        {
            IFeature? f = doc.FirstFeature() as IFeature;
            while (f is not null)
            {
                if (f.GetTypeName2() == "MateGroup")
                {
                    IFeature? sub = f.GetFirstSubFeature() as IFeature;
                    while (sub is not null)
                    {
                        bool supp = IsFeatureSuppressedSafe(sub);
                        int errCode = 0;
                        try { errCode = sub.GetErrorCode2(out bool _); } catch { }
                        mates[sub.Name] = $"{sub.GetTypeName2()}|supp={supp}|err={errCode}";
                        sub = sub.GetNextSubFeature() as IFeature;
                    }
                }
                f = f.GetNextFeature() as IFeature;
            }
        }
        catch { }
        int ww = ReadWhatsWrong(doc.Extension).Count;
        return new AssemblySnapshotState
        {
            Title = doc.GetTitle() ?? "",
            WhatsWrongCount = ww,
            Transforms = transforms,
            MateStates = mates,
        };
    }

    private static Dictionary<string, object?> BuildAssemblyDiffPayload(
        AssemblySnapshotState before,
        AssemblySnapshotState after,
        double posTolMm)
    {
        var added = after.Transforms.Keys.Except(before.Transforms.Keys, StringComparer.OrdinalIgnoreCase).OrderBy(x => x).ToList();
        var removed = before.Transforms.Keys.Except(after.Transforms.Keys, StringComparer.OrdinalIgnoreCase).OrderBy(x => x).ToList();
        var moved = new List<Dictionary<string, object?>>();
        foreach (var k in before.Transforms.Keys.Intersect(after.Transforms.Keys, StringComparer.OrdinalIgnoreCase))
        {
            var b = before.Transforms[k];
            var a = after.Transforms[k];
            double dx = (a[9] - b[9]) * 1000.0;
            double dy = (a[10] - b[10]) * 1000.0;
            double dz = (a[11] - b[11]) * 1000.0;
            double dist = Math.Sqrt(dx * dx + dy * dy + dz * dz);
            if (dist > posTolMm)
            {
                moved.Add(new()
                {
                    ["name"] = k,
                    ["drift_mm"] = Math.Round(dist, 4),
                    ["before_mm"] = new[] { Math.Round(b[9] * 1000, 4), Math.Round(b[10] * 1000, 4), Math.Round(b[11] * 1000, 4) },
                    ["after_mm"] = new[] { Math.Round(a[9] * 1000, 4), Math.Round(a[10] * 1000, 4), Math.Round(a[11] * 1000, 4) },
                });
            }
        }
        var matesAdded = after.MateStates.Keys.Except(before.MateStates.Keys, StringComparer.OrdinalIgnoreCase).OrderBy(x => x).ToList();
        var matesRemoved = before.MateStates.Keys.Except(after.MateStates.Keys, StringComparer.OrdinalIgnoreCase).OrderBy(x => x).ToList();
        var matesChanged = new List<Dictionary<string, object?>>();
        foreach (var k in before.MateStates.Keys.Intersect(after.MateStates.Keys, StringComparer.OrdinalIgnoreCase))
        {
            if (before.MateStates[k] != after.MateStates[k])
                matesChanged.Add(new() { ["name"] = k, ["before"] = before.MateStates[k], ["after"] = after.MateStates[k] });
        }
        int delta = after.WhatsWrongCount - before.WhatsWrongCount;
        bool clean = moved.Count == 0 && matesChanged.Count == 0 && delta <= 0;
        return new()
        {
            ["status"] = "ok",
            ["components_added"] = added,
            ["components_removed"] = removed,
            ["components_moved"] = moved,
            ["mates_added"] = matesAdded,
            ["mates_removed"] = matesRemoved,
            ["mates_changed"] = matesChanged,
            ["whats_wrong_before"] = before.WhatsWrongCount,
            ["whats_wrong_after"] = after.WhatsWrongCount,
            ["whats_wrong_delta"] = delta,
            ["is_clean"] = clean,
        };
    }

    private Dictionary<string, object?> ExecuteExtendedActionOnSta(
        ISldWorks swApp,
        IModelDoc2 doc,
        string action,
        Dictionary<string, JsonElement> p)
    {
        switch (action)
        {
            // --- Safety & Diff ---
            case "create_working_copy":
            {
                string src = GetString(p, "source_path") ?? doc.GetPathName() ?? "";
                if (string.IsNullOrWhiteSpace(src) || !File.Exists(src))
                    throw new InvalidOperationException($"Source file not found: '{src}'.");
                string destDir = Path.GetFullPath(GetString(p, "dest_dir") ?? Path.GetDirectoryName(src) ?? Directory.GetCurrentDirectory());
                string suffix = GetString(p, "suffix") ?? "_working";
                if (suffix.Contains("..", StringComparison.Ordinal) ||
                    suffix.IndexOfAny(new[] { '/', '\\', ':', '\0' }) >= 0)
                    throw new InvalidOperationException($"Invalid working-copy suffix '{suffix}': path separators and '..' are forbidden.");
                bool overwrite = GetBool(p, "overwrite", false);
                Directory.CreateDirectory(destDir);
                string dst = Path.GetFullPath(Path.Combine(destDir, Path.GetFileNameWithoutExtension(src) + suffix + Path.GetExtension(src)));
                string dstParent = Path.GetDirectoryName(dst) ?? "";
                if (!string.Equals(dstParent.TrimEnd(Path.DirectorySeparatorChar, Path.AltDirectorySeparatorChar), destDir.TrimEnd(Path.DirectorySeparatorChar, Path.AltDirectorySeparatorChar), StringComparison.OrdinalIgnoreCase))
                    throw new InvalidOperationException($"Working copy path '{dst}' escapes destination directory '{destDir}'.");
                if (File.Exists(dst) && !overwrite)
                    throw new InvalidOperationException($"Working copy already exists: '{dst}'. Pass overwrite=true to replace.");
                File.Copy(src, dst, overwrite);
                return new() { ["source_path"] = src, ["working_copy_path"] = dst };
            }

            case "snapshot_assembly":
            {
                var snap = CaptureAssemblySnapshot(doc);
                _lastAssemblySnapshot = snap;
                return new() { ["title"] = snap.Title, ["component_count"] = snap.Transforms.Count, ["mate_count"] = snap.MateStates.Count, ["whats_wrong_count"] = snap.WhatsWrongCount };
            }

            case "assembly_diff":
            {
                double tol = GetDouble(p, "pos_tol_mm", 0.01);
                if (_lastAssemblySnapshot is null)
                    throw new InvalidOperationException("No baseline snapshot; call snapshot_assembly first.");
                return BuildAssemblyDiffPayload(_lastAssemblySnapshot, CaptureAssemblySnapshot(doc), tol);
            }

            // --- Mate & Feature Tree Editing ---
            case "suppress_mate":
            case "suppress_feature":
            {
                string name = GetString(p, "name") ?? throw new InvalidOperationException("name required.");
                bool suppress = GetBool(p, "suppress", true);
                IFeature feat = FindFeatureByNameSafe(doc, name) ?? throw new InvalidOperationException($"Feature/mate '{name}' not found.");
                int state = suppress ? (int)swFeatureSuppressionAction_e.swSuppressFeature : (int)swFeatureSuppressionAction_e.swUnSuppressFeature;
                bool ok = feat.SetSuppression2(state, (int)swInConfigurationOpts_e.swThisConfiguration, null);
                doc.EditRebuild3();
                return new() { ["name"] = name, ["suppressed"] = suppress, ["ok"] = ok };
            }

            case "delete_mate":
            case "delete_feature":
            {
                string name = GetString(p, "name") ?? throw new InvalidOperationException("name required.");
                IFeature feat = FindFeatureByNameSafe(doc, name) ?? throw new InvalidOperationException($"Feature/mate '{name}' not found.");
                doc.ClearSelection2(true);
                bool sel = feat.Select2(false, 0);
                bool del = doc.Extension.DeleteSelection2((int)swDeleteSelectionOptions_e.swDelete_Absorbed);
                doc.EditRebuild3();
                return new() { ["name"] = name, ["selected"] = sel, ["deleted"] = del };
            }

            case "rename_feature":
            {
                string name = GetString(p, "name") ?? throw new InvalidOperationException("name required.");
                string newName = GetString(p, "new_name") ?? throw new InvalidOperationException("new_name required.");
                IFeature feat = FindFeatureByNameSafe(doc, name) ?? throw new InvalidOperationException($"Feature '{name}' not found.");
                feat.Name = newName;
                return new() { ["old_name"] = name, ["new_name"] = feat.Name };
            }

            case "flip_mate_alignment":
            {
                string name = GetString(p, "name") ?? throw new InvalidOperationException("name required.");
                IFeature feat = FindFeatureByNameSafe(doc, name) ?? throw new InvalidOperationException($"Mate '{name}' not found.");
                if (feat.GetDefinition() is ICoincidentMateFeatureData cm)
                {
                    int cur = cm.MateAlignment;
                    int next = cur == (int)swMateAlign_e.swMateAlignALIGNED ? (int)swMateAlign_e.swMateAlignANTI_ALIGNED : (int)swMateAlign_e.swMateAlignALIGNED;
                    cm.MateAlignment = next;
                    bool ok = feat.ModifyDefinition(cm, doc, null);
                    doc.EditRebuild3();
                    return new() { ["name"] = name, ["alignment_before"] = cur, ["alignment_after"] = next, ["ok"] = ok };
                }
                if (feat.GetDefinition() is IDistanceMateFeatureData dm)
                {
                    int cur = dm.MateAlignment;
                    int next = cur == (int)swMateAlign_e.swMateAlignALIGNED ? (int)swMateAlign_e.swMateAlignANTI_ALIGNED : (int)swMateAlign_e.swMateAlignALIGNED;
                    dm.MateAlignment = next;
                    bool ok = feat.ModifyDefinition(dm, doc, null);
                    doc.EditRebuild3();
                    return new() { ["name"] = name, ["alignment_before"] = cur, ["alignment_after"] = next, ["ok"] = ok };
                }
                if (feat.GetDefinition() is IAngleMateFeatureData am)
                {
                    int cur = am.MateAlignment;
                    int next = cur == (int)swMateAlign_e.swMateAlignALIGNED ? (int)swMateAlign_e.swMateAlignANTI_ALIGNED : (int)swMateAlign_e.swMateAlignALIGNED;
                    am.MateAlignment = next;
                    bool ok = feat.ModifyDefinition(am, doc, null);
                    doc.EditRebuild3();
                    return new() { ["name"] = name, ["alignment_before"] = cur, ["alignment_after"] = next, ["ok"] = ok };
                }
                if (feat.GetDefinition() is IConcentricMateFeatureData con)
                {
                    int cur = con.MateAlignment;
                    int next = cur == (int)swMateAlign_e.swMateAlignALIGNED ? (int)swMateAlign_e.swMateAlignANTI_ALIGNED : (int)swMateAlign_e.swMateAlignALIGNED;
                    con.MateAlignment = next;
                    bool ok = feat.ModifyDefinition(con, doc, null);
                    doc.EditRebuild3();
                    return new() { ["name"] = name, ["alignment_before"] = cur, ["alignment_after"] = next, ["ok"] = ok };
                }
                if (feat.GetDefinition() is IParallelMateFeatureData par)
                {
                    int cur = par.MateAlignment;
                    int next = cur == (int)swMateAlign_e.swMateAlignALIGNED ? (int)swMateAlign_e.swMateAlignANTI_ALIGNED : (int)swMateAlign_e.swMateAlignALIGNED;
                    par.MateAlignment = next;
                    bool ok = feat.ModifyDefinition(par, doc, null);
                    doc.EditRebuild3();
                    return new() { ["name"] = name, ["alignment_before"] = cur, ["alignment_after"] = next, ["ok"] = ok };
                }
                throw new InvalidOperationException($"Mate '{name}' does not expose a supported alignment feature data interface.");
            }

            case "edit_mate":
            case "set_mate_limits":
            {
                string name = GetString(p, "name") ?? throw new InvalidOperationException("name required.");
                IFeature feat = FindFeatureByNameSafe(doc, name) ?? throw new InvalidOperationException($"Mate '{name}' not found.");
                object? mdata = feat.GetDefinition();
                if (mdata is null)
                    throw new InvalidOperationException($"Mate '{name}' does not expose editable mate feature data.");
                if (p.ContainsKey("distance_mm") && mdata is IDistanceMateFeatureData dm)
                    dm.Distance = GetDouble(p, "distance_mm", 0.0) * MmToM;
                if (p.ContainsKey("angle_deg") && mdata is IAngleMateFeatureData am)
                    am.Angle = GetDouble(p, "angle_deg", 0.0) * Math.PI / 180.0;
                if (p.ContainsKey("alignment"))
                {
                    int a = GetInt(p, "alignment", 0);
                    if (mdata is ICoincidentMateFeatureData cmA) cmA.MateAlignment = a;
                    else if (mdata is IDistanceMateFeatureData dmA) dmA.MateAlignment = a;
                    else if (mdata is IAngleMateFeatureData amA) amA.MateAlignment = a;
                    else if (mdata is IConcentricMateFeatureData conA) conA.MateAlignment = a;
                }
                if (p.ContainsKey("min_value") && p.ContainsKey("max_value"))
                {
                    bool isAng = GetBool(p, "is_angle", false);
                    double minV = GetDouble(p, "min_value", 0.0);
                    double maxV = GetDouble(p, "max_value", 0.0);
                    if (isAng && mdata is IAngleMateFeatureData amLim)
                    {
                        amLim.MinimumAngle = minV * Math.PI / 180.0;
                        amLim.MaximumAngle = maxV * Math.PI / 180.0;
                    }
                    else if (mdata is IDistanceMateFeatureData dmLim)
                    {
                        dmLim.MinimumDistance = minV * MmToM;
                        dmLim.MaximumDistance = maxV * MmToM;
                    }
                }
                bool ok = feat.ModifyDefinition(mdata, doc, null);
                doc.EditRebuild3();
                return new() { ["name"] = name, ["ok"] = ok };
            }

            case "reorder_feature":
            {
                string name = GetString(p, "name") ?? throw new InvalidOperationException("name required.");
                string targetName = GetString(p, "target_name") ?? throw new InvalidOperationException("target_name required.");
                string pos = (GetString(p, "position") ?? "after").Trim().ToLowerInvariant();
                int loc = pos == "before"
                    ? (int)swMoveLocation_e.swMoveBefore
                    : (int)swMoveLocation_e.swMoveAfter;
                bool ok = doc.Extension.ReorderFeature(name, targetName, loc);
                doc.EditRebuild3();
                return new() { ["name"] = name, ["target_name"] = targetName, ["position"] = pos, ["ok"] = ok };
            }

            case "set_rollback_bar":
            {
                bool restoreEnd = GetBool(p, "restore_end", false);
                if (restoreEnd)
                {
                    bool ok = doc.FeatureManager.EditRollback((int)swMoveRollbackBarTo_e.swMoveRollbackBarToEnd, "");
                    return new() { ["restore_end"] = true, ["ok"] = ok };
                }
                string targetName = GetString(p, "target_name") ?? throw new InvalidOperationException("target_name required unless restore_end=true.");
                bool moved = doc.FeatureManager.EditRollback((int)swMoveRollbackBarTo_e.swMoveRollbackBarToAfterFeature, targetName);
                return new() { ["target_name"] = targetName, ["ok"] = moved };
            }

            case "swap_mate_entity":
            {
                string name = GetString(p, "name") ?? throw new InvalidOperationException("name required.");
                int idx = GetInt(p, "entity_index", 0);
                string targetEnt = GetString(p, "target_entity") ?? throw new InvalidOperationException("target_entity required.");
                return new()
                {
                    ["status"] = "blocked",
                    ["name"] = name,
                    ["entity_index"] = idx,
                    ["target_entity"] = targetEnt,
                    ["message"] = "Use EditMate/SelectByID2 or delete+re-add mate via add_mate_by_entity_name to swap a specific entity deterministically.",
                };
            }

            case "edit_feature":
            {
                string name = GetString(p, "name") ?? throw new InvalidOperationException("name required.");
                IFeature feat = FindFeatureByNameSafe(doc, name) ?? throw new InvalidOperationException($"Feature '{name}' not found.");
                var updated = new List<string>();
                if (p.TryGetValue("params", out var subEl) && subEl.ValueKind == JsonValueKind.Object)
                {
                    foreach (var prop in subEl.EnumerateObject())
                    {
                        if (prop.Value.ValueKind == JsonValueKind.Number)
                        {
                            string dimKey = prop.Name.Contains('@') ? prop.Name : $"{prop.Name}@{name}";
                            if (doc.Parameter(dimKey) is IDimension dim)
                            {
                                double val = prop.Value.GetDouble();
                                double si = dim.GetType() == (int)swDimensionType_e.swAngularDimension
                                    ? val * Math.PI / 180.0
                                    : val * MmToM;
                                dim.SetSystemValue3(si, (int)swSetValueInConfiguration_e.swSetValue_InThisConfiguration, null);
                                updated.Add($"{dimKey}={val}");
                            }
                        }
                    }
                }
                doc.EditRebuild3();
                return new() { ["name"] = name, ["updated_dimensions"] = updated };
            }

            // --- Sketching ---
            case "fully_define_sketch":
            {
                int st = doc.SketchManager.FullyDefineSketch(true, true, 1023, true, 1, null, -1, null, 1, 1);
                return new() { ["status_code"] = st, ["fully_defined"] = st == 0 };
            }

            case "repair_sketch":
            {
                ISketch? activeSketch = doc.SketchManager.ActiveSketch;
                if (activeSketch is null)
                    return new() { ["checked"] = false, ["ok"] = false, ["message"] = "No active sketch." };
                int openCount = 0;
                int unused = 0;
                int rc = activeSketch.CheckFeatureUse(0, ref openCount, ref unused);
                return new() { ["checked"] = true, ["status_code"] = rc, ["open_count"] = openCount, ["ok"] = rc == 0 };
            }

            case "start_3d_sketch":
            {
                doc.SketchManager.Insert3DSketch(true);
                return new() { ["active_3d_sketch"] = true };
            }

            case "sketch_arc":
            {
                double cx = GetDouble(p, "cx_mm", 0) * MmToM;
                double cy = GetDouble(p, "cy_mm", 0) * MmToM;
                double sx = GetDouble(p, "sx_mm", 10) * MmToM;
                double sy = GetDouble(p, "sy_mm", 0) * MmToM;
                double ex = GetDouble(p, "ex_mm", 0) * MmToM;
                double ey = GetDouble(p, "ey_mm", 10) * MmToM;
                short dir = (short)GetInt(p, "direction", 1);
                var seg = doc.SketchManager.CreateArc(cx, cy, 0, sx, sy, 0, ex, ey, 0, dir);
                return new() { ["created"] = seg is not null };
            }

            case "sketch_spline":
            {
                if (!p.TryGetValue("points_mm", out var ptsEl) || ptsEl.ValueKind != JsonValueKind.Array)
                    throw new InvalidOperationException("points_mm array required.");
                var flat = new List<double>();
                foreach (var pt in ptsEl.EnumerateArray())
                {
                    if (pt.ValueKind == JsonValueKind.Array && pt.GetArrayLength() >= 2)
                    {
                        flat.Add(pt[0].GetDouble() * MmToM);
                        flat.Add(pt[1].GetDouble() * MmToM);
                        flat.Add(pt.GetArrayLength() >= 3 ? pt[2].GetDouble() * MmToM : 0.0);
                    }
                }
                var seg = doc.SketchManager.CreateSpline2(flat.ToArray(), false);
                return new() { ["created"] = seg is not null, ["point_count"] = flat.Count / 3 };
            }

            // --- Equations & Generators ---
            case "delete_equation":
            {
                int idx = GetInt(p, "index", -1);
                if (idx < 0) throw new InvalidOperationException("Non-negative equation index required.");
                int res = doc.GetEquationMgr().Delete(idx);
                doc.EditRebuild3();
                return new() { ["index"] = idx, ["result"] = res };
            }

            case "generate_spur_gear":
            {
                double m = GetDouble(p, "module_mm", 2.0);
                double z = GetDouble(p, "teeth", 20.0);
                double pa = GetDouble(p, "pressure_angle_deg", 20.0);
                double fw = GetDouble(p, "face_width_mm", m * 10.0);
                var eqMgr = doc.GetEquationMgr();
                eqMgr.Add2(-1, $"\"Module\" = {m}", false);
                eqMgr.Add2(-1, $"\"Teeth\" = {z}", false);
                eqMgr.Add2(-1, $"\"PressureAngle\" = {pa}", false);
                eqMgr.Add2(-1, $"\"FaceWidth\" = {fw}", false);
                eqMgr.Add2(-1, "\"PitchDia\" = \"Module\" * \"Teeth\"", false);
                eqMgr.Add2(-1, "\"BaseDia\" = \"PitchDia\" * cos(\"PressureAngle\")", false);
                eqMgr.Add2(-1, "\"Addendum\" = \"Module\"", false);
                eqMgr.Add2(-1, "\"Dedendum\" = 1.25 * \"Module\"", false);
                eqMgr.EvaluateAll();
                doc.EditRebuild3();
                return new() { ["generator"] = "spur_gear", ["pitch_dia_mm"] = m * z, ["equations_added"] = 8 };
            }

            case "generate_helical_spring":
            {
                double wd = GetDouble(p, "wire_dia_mm", 1.5);
                double md = GetDouble(p, "mean_dia_mm", 12.0);
                double nc = GetDouble(p, "active_coils", 8.0);
                double pitch = GetDouble(p, "pitch_mm", wd * 2.5);
                var eqMgr = doc.GetEquationMgr();
                eqMgr.Add2(-1, $"\"WireDia\" = {wd}", false);
                eqMgr.Add2(-1, $"\"MeanDia\" = {md}", false);
                eqMgr.Add2(-1, $"\"ActiveCoils\" = {nc}", false);
                eqMgr.Add2(-1, $"\"Pitch\" = {pitch}", false);
                eqMgr.Add2(-1, "\"FreeLength\" = \"ActiveCoils\" * \"Pitch\"", false);
                eqMgr.EvaluateAll();
                doc.EditRebuild3();
                return new() { ["generator"] = "helical_spring", ["free_length_mm"] = nc * pitch, ["equations_added"] = 5 };
            }

            case "generate_oring_groove":
            {
                double cs = GetDouble(p, "cord_dia_mm", 2.0);
                double sq = GetDouble(p, "squeeze_ratio", 0.2);
                double fill = GetDouble(p, "fill_ratio", 0.75);
                var eqMgr = doc.GetEquationMgr();
                eqMgr.Add2(-1, $"\"CordDia\" = {cs}", false);
                eqMgr.Add2(-1, $"\"SqueezeRatio\" = {sq}", false);
                eqMgr.Add2(-1, $"\"FillRatio\" = {fill}", false);
                eqMgr.Add2(-1, "\"GrooveDepth\" = \"CordDia\" * (1 - \"SqueezeRatio\")", false);
                eqMgr.Add2(-1, "\"GrooveWidth\" = (pi * (\"CordDia\" / 2)^2) / (\"GrooveDepth\" * \"FillRatio\")", false);
                eqMgr.EvaluateAll();
                doc.EditRebuild3();
                return new() { ["generator"] = "oring_groove", ["groove_depth_mm"] = cs * (1.0 - sq), ["equations_added"] = 5 };
            }

            // --- Assembly & Analysis ---
            case "suppress_component":
            {
                string compName = GetString(p, "component_name") ?? throw new InvalidOperationException("component_name required.");
                bool suppress = GetBool(p, "suppress", true);
                if (doc is not IAssemblyDoc asm) throw new InvalidOperationException("Active doc is not an assembly.");
                IComponent2 comp = asm.GetComponentByName(compName) as IComponent2 ?? throw new InvalidOperationException($"Component '{compName}' not found.");
                int st = suppress ? (int)swComponentSuppressionState_e.swComponentSuppressed : (int)swComponentSuppressionState_e.swComponentFullyResolved;
                int res = comp.SetSuppression2(st);
                return new() { ["component_name"] = compName, ["suppressed"] = suppress, ["result"] = res };
            }

            case "transform_component":
            {
                string compName = GetString(p, "component_name") ?? throw new InvalidOperationException("component_name required.");
                double dx = GetDouble(p, "dx_mm", 0) * MmToM;
                double dy = GetDouble(p, "dy_mm", 0) * MmToM;
                double dz = GetDouble(p, "dz_mm", 0) * MmToM;
                if (doc is not IAssemblyDoc asm) throw new InvalidOperationException("Active doc is not an assembly.");
                IComponent2 comp = asm.GetComponentByName(compName) as IComponent2 ?? throw new InvalidOperationException($"Component '{compName}' not found.");
                if (comp.Transform2?.ArrayData is double[] arr && arr.Length >= 16)
                {
                    var next = (double[])arr.Clone();
                    next[9] += dx;
                    next[10] += dy;
                    next[11] += dz;
                    var mu = swApp.GetMathUtility() as IMathUtility;
                    if (mu?.CreateTransform(next) is MathTransform xf)
                    {
                        comp.Transform2 = xf;
                        doc.EditRebuild3();
                        return new() { ["component_name"] = compName, ["applied_delta_mm"] = new[] { dx * 1000, dy * 1000, dz * 1000 } };
                    }
                }
                throw new InvalidOperationException($"Could not update Transform2 on '{compName}'.");
            }

            case "check_interference":
            {
                if (doc is not IAssemblyDoc asm) throw new InvalidOperationException("Active doc is not an assembly.");
                var idm = asm.InterferenceDetectionManager;
                idm.TreatCoincidenceAsInterference = GetBool(p, "treat_coincidence", false);
                idm.TreatSubAssembliesAsComponents = GetBool(p, "treat_subassemblies_as_components", false);
                idm.IncludeMultibodyPartInterferences = true;
                var items = idm.GetInterferences() as object[];
                int count = items?.Length ?? 0;
                idm.Done();
                return new() { ["interference_count"] = count };
            }

            case "get_mass_properties":
            {
                double density = GetDouble(p, "density_kg_m3", 2700.0);
                double volM3 = 0.0;
                if (doc is IPartDoc partDoc && partDoc.GetBodies2((int)swBodyType_e.swSolidBody, true) is object[] bodies)
                {
                    foreach (object? bo in bodies)
                    {
                        if (bo is IBody2 b && b.GetMassProperties(density) is double[] mp && mp.Length > 3)
                            volM3 += mp[3];
                    }
                }
                return new()
                {
                    ["volume_mm3"] = Math.Round(volM3 * 1e9, 4),
                    ["density_kg_m3"] = density,
                    ["mass_g"] = Math.Round(volM3 * density * 1000.0, 4),
                };
            }

            case "run_motion_check":
            {
                bool hasMotion = false;
                try
                {
                    var addins = ListInstalledAddinsOnSta();
                    if (addins.TryGetValue("addins", out var aObj) && aObj is IEnumerable<Dictionary<string, object?>> list)
                    {
                        hasMotion = list.Any(a => (a.GetValueOrDefault("name")?.ToString() ?? "").Contains("Motion", StringComparison.OrdinalIgnoreCase));
                    }
                }
                catch { }
                int clashes = 0;
                if (doc is IAssemblyDoc asm)
                {
                    var idm = asm.InterferenceDetectionManager;
                    var items = idm.GetInterferences() as object[];
                    clashes = items?.Length ?? 0;
                    idm.Done();
                }
                bool reqMotion = GetBool(p, "require_motion_study", false);
                return new()
                {
                    ["motion_study_available"] = hasMotion,
                    ["require_motion_study"] = reqMotion,
                    ["live_clashes"] = clashes,
                    ["passed"] = clashes == 0 && (!reqMotion || hasMotion),
                    ["message"] = hasMotion
                        ? "Motion Study add-in detected."
                        : "Motion Study add-in not detected (no silent downgrade).",
                };
            }

            // --- Sheet Metal / Surface / Solid ---
            case "knit_surface":
            case "draft":
            case "revolve_cut":
            case "rib":
            case "sheet_metal_base_flange":
            case "sheet_metal_edge_flange":
            case "sheet_metal_hem":
            case "toggle_flat_pattern":
            {
                string cmdQuery = action switch
                {
                    "knit_surface" => "swCommands_KnitSurface",
                    "draft" => "swCommands_Draft",
                    "revolve_cut" => "swCommands_RevolveCut",
                    "rib" => "swCommands_Rib",
                    "sheet_metal_base_flange" => "swCommands_BaseFlange",
                    "sheet_metal_edge_flange" => "swCommands_EdgeFlange",
                    "sheet_metal_hem" => "swCommands_Hem",
                    "toggle_flat_pattern" => "swCommands_FlatPattern",
                    _ => "",
                };
                return RunSwCommandOnSta(null, cmdQuery, "", _boundPid);
            }

            // --- Configurations & Custom Properties ---
            case "list_configurations":
            {
                var names = (doc.GetConfigurationNames() as string[]) ?? Array.Empty<string>();
                string active = doc.ConfigurationManager?.ActiveConfiguration?.Name ?? "";
                return new() { ["active"] = active, ["configurations"] = names };
            }

            case "add_configuration":
            {
                string name = GetString(p, "name") ?? throw new InvalidOperationException("name required.");
                var cfg = doc.ConfigurationManager.AddConfiguration2(name, "", "", 0, "", "", true);
                return new() { ["created"] = cfg is not null, ["name"] = name };
            }

            case "activate_configuration":
            {
                string name = GetString(p, "name") ?? throw new InvalidOperationException("name required.");
                bool ok = doc.ShowConfiguration2(name);
                return new() { ["activated"] = ok, ["name"] = name };
            }

            case "get_custom_properties":
            {
                string cfg = GetString(p, "config_name") ?? "";
                var cpm = doc.Extension.CustomPropertyManager[cfg];
                var props = new Dictionary<string, string>();
                if (cpm?.GetNames() is string[] names)
                {
                    foreach (var n in names)
                    {
                        cpm.Get4(n, false, out string val, out string resolved);
                        props[n] = resolved ?? val ?? "";
                    }
                }
                return new() { ["config_name"] = cfg, ["properties"] = props };
            }

            case "set_custom_property":
            {
                string cfg = GetString(p, "config_name") ?? "";
                string key = GetString(p, "name") ?? throw new InvalidOperationException("name required.");
                string val = GetString(p, "value") ?? "";
                var cpm = doc.Extension.CustomPropertyManager[cfg];
                int res = cpm.Add3(key, (int)swCustomInfoType_e.swCustomInfoText, val, (int)swCustomPropertyAddOption_e.swCustomPropertyReplaceValue);
                return new() { ["config_name"] = cfg, ["name"] = key, ["value"] = val, ["result"] = res };
            }

            // --- Drawings (.SLDDRW) ---
            case "new_drawing":
            {
                string tpl = GetString(p, "template_path") ?? swApp.GetUserPreferenceStringValue((int)swUserPreferenceStringValue_e.swDefaultTemplateDrawing);
                if (string.IsNullOrWhiteSpace(tpl)) throw new InvalidOperationException("No drawing template found.");
                var drw = swApp.NewDocument(tpl, (int)swDwgPaperSizes_e.swDwgPaperA3size, 0, 0) as IModelDoc2;
                return new() { ["created"] = drw is not null, ["title"] = drw?.GetTitle() ?? "" };
            }

            case "export_pdf":
            {
                string outPath = GetString(p, "output_path") ?? throw new InvalidOperationException("output_path required.");
                int errs = 0, warns = 0;
                bool ok = doc.Extension.SaveAs3(outPath, 0, (int)swSaveAsOptions_e.swSaveAsOptions_Silent, null, null, ref errs, ref warns);
                return new() { ["exported"] = ok, ["output_path"] = outPath, ["errors"] = errs, ["warnings"] = warns };
            }

            // --- Universal Commands & GUI ---
            case "discover_sw_commands":
                return DiscoverSwCommands(GetString(p, "query"), GetString(p, "category"), GetInt(p, "limit", 40));

            case "run_sw_command":
                return RunSwCommandOnSta(
                    p.ContainsKey("command_id") ? GetInt(p, "command_id", 0) : null,
                    GetString(p, "command_name"),
                    GetString(p, "new_title") ?? "",
                    _boundPid);

            case "get_active_pmp_state":
                return GetActivePmpState(
                    _boundPid,
                    GetInt(p, "max_elements", 120),
                    GetString(p, "filter_text") ?? GetString(p, "filter"),
                    p.ContainsKey("hwnd") ? (long)GetDouble(p, "hwnd", 0) : null);

            case "uia_action":
                return UiaExecuteAction(
                    GetString(p, "operation") ?? "click",
                    GetString(p, "name"),
                    GetString(p, "automation_id"),
                    GetString(p, "control_type"),
                    GetString(p, "value"),
                    _boundPid,
                    p.ContainsKey("som_id") ? GetInt(p, "som_id", 0) : null,
                    p.ContainsKey("hwnd") ? (long)GetDouble(p, "hwnd", 0) : null);

            case "gui_click_grounded":
                return GuiClickGrounded(
                    GetInt(p, "x", 0), GetInt(p, "y", 0),
                    p.ContainsKey("hwnd") ? (long)GetDouble(p, "hwnd", 0) : null,
                    _boundPid,
                    GetString(p, "button") ?? "left",
                    GetBool(p, "double_click", false));

            case "gui_drag_grounded":
                return GuiDragGrounded(
                    GetInt(p, "x1", 0), GetInt(p, "y1", 0),
                    GetInt(p, "x2", 0), GetInt(p, "y2", 0),
                    p.ContainsKey("hwnd") ? (long)GetDouble(p, "hwnd", 0) : null,
                    _boundPid,
                    GetString(p, "button") ?? "left",
                    GetInt(p, "steps", 10));

            case "gui_send_keys":
                return GuiSendKeys(
                    GetString(p, "keys") ?? "",
                    p.ContainsKey("hwnd") ? (long)GetDouble(p, "hwnd", 0) : null,
                    _boundPid);

            case "gui_capture_window":
                return GuiCaptureWindow(
                    GetString(p, "output_path") ?? throw new InvalidOperationException("output_path required."),
                    p.ContainsKey("hwnd") ? (long)GetDouble(p, "hwnd", 0) : null,
                    _boundPid,
                    GetBool(p, "include_som", false),
                    GetInt(p, "max_elements", 120),
                    GetString(p, "filter_text") ?? GetString(p, "filter"));

            case "capture_visual":
            {
                string outDir = GetString(p, "output_dir") ?? Path.Combine(Path.GetTempPath(), "swd_visual");
                return CaptureVisualOnSta(outDir, new[] { "isometric", "front", "top", "right" }, 1280, 800, 2700.0, _boundPid);
            }

            default:
            {
                var gtRes = TryDispatchGeometryTruthAction(swApp, doc, action, p);
                if (gtRes is not null) return gtRes;
                var dcRes = TryDispatchDomainsCadAction(swApp, doc, action, p);
                if (dcRes is not null) return dcRes;
                var adRes = TryDispatchAddinsAction(swApp, doc, action, p);
                if (adRes is not null) return adRes;
                throw new NotSupportedException($"Action '{action}' is not supported in .NET driver. Use run_sw_command (swCommands_e) or POST /run-python.");
            }
        }
    }

    private static IFeature? FindFeatureByNameSafe(IModelDoc2 doc, string name)
    {
        if (doc is IPartDoc pd && pd.FeatureByName(name) is IFeature pf) return pf;
        if (doc is IAssemblyDoc ad && ad.FeatureByName(name) is IFeature af) return af;
        IFeature? f = doc.FirstFeature() as IFeature;
        while (f is not null)
        {
            if (string.Equals(f.Name, name, StringComparison.OrdinalIgnoreCase)) return f;
            IFeature? sub = f.GetFirstSubFeature() as IFeature;
            while (sub is not null)
            {
                if (string.Equals(sub.Name, name, StringComparison.OrdinalIgnoreCase)) return sub;
                sub = sub.GetNextSubFeature() as IFeature;
            }
            f = f.GetNextFeature() as IFeature;
        }
        return null;
    }
}
