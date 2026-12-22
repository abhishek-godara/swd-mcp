using System.Globalization;
using System.Text.Json;
using System.Text.RegularExpressions;
using SolidWorks.Interop.sldworks;
using SolidWorks.Interop.swconst;

namespace SwCadAi.DotNetBridge;

public sealed partial class SolidWorksDriver
{
    private const double TightClearanceThresholdMm = 1.0;
    private const double TouchToleranceMm = 1e-4;

    /// <summary>
    /// Enumerates exact B-Rep geometry (planar/cylindrical faces, circular edges/holes,
    /// bounding box, and center of mass) for the active part or a named assembly component.
    /// </summary>
    public Dictionary<string, object?> GetGeometryCatalog(
        string? componentName = null,
        int? targetPid = null,
        int maxFaces = 200)
        => _staQueue.Invoke<Dictionary<string, object?>>(() =>
        {
            var (swApp, status, _, err) = EnsureConnected(targetPid, autoLaunch: false);
            if (swApp is null) return new() { ["status"] = status, ["message"] = err };
            if (swApp.ActiveDoc is not IModelDoc2 doc)
                return new() { ["status"] = "blocked", ["message"] = "No active document." };
            return GetGeometryCatalogOnSta(swApp, doc, componentName, maxFaces);
        });

    /// <summary>
    /// Computes exact closest distances between solid body pairs across resolved top-level
    /// assembly components whose bounding boxes are within <paramref name="maxDistanceMm"/>.
    /// </summary>
    public Dictionary<string, object?> MeasurePairwiseClearances(
        int? targetPid = null,
        double maxDistanceMm = 25.0,
        int maxPairs = 120)
        => _staQueue.Invoke<Dictionary<string, object?>>(() =>
        {
            var (swApp, status, _, err) = EnsureConnected(targetPid, autoLaunch: false);
            if (swApp is null) return new() { ["status"] = status, ["message"] = err };
            if (swApp.ActiveDoc is not IModelDoc2 doc)
                return new() { ["status"] = "blocked", ["message"] = "No active document." };
            return MeasurePairwiseClearancesOnSta(swApp, doc, maxDistanceMm, maxPairs);
        });

    /// <summary>
    /// Empirically tests translational (±X/±Y/±Z) and rotational (±Rx/±Ry/±Rz) degrees of freedom
    /// on an assembly component via temporary Transform2 nudges and mate rebuilds, always restoring
    /// the original transform in <c>finally</c>.
    /// </summary>
    public Dictionary<string, object?> TestComponentDofWiggle(
        string componentName,
        double stepMm = 0.5,
        double stepDeg = 2.0,
        int? targetPid = null)
        => _staQueue.Invoke<Dictionary<string, object?>>(() =>
        {
            var (swApp, status, _, err) = EnsureConnected(targetPid, autoLaunch: false);
            if (swApp is null) return new() { ["status"] = status, ["message"] = err };
            if (swApp.ActiveDoc is not IModelDoc2 doc)
                return new() { ["status"] = "blocked", ["message"] = "No active document." };
            return TestComponentDofWiggleOnSta(swApp, doc, componentName, stepMm, stepDeg);
        });

    /// <summary>
    /// Replaces one entity reference of an existing assembly mate by named entity, preferring
    /// feature-definition swap and falling back to an atomic delete + AddMate5 with undo rollback
    /// if the What's Wrong count regresses.
    /// </summary>
    public Dictionary<string, object?> SwapMateEntityLive(
        string mateName,
        int entityIndex,
        string compName,
        string entityName,
        string entityType = "FACE",
        int? targetPid = null)
        => _staQueue.Invoke<Dictionary<string, object?>>(() =>
        {
            var (swApp, status, _, err) = EnsureConnected(targetPid, autoLaunch: false);
            if (swApp is null) return new() { ["status"] = status, ["message"] = err };
            if (swApp.ActiveDoc is not IModelDoc2 doc)
                return new() { ["status"] = "blocked", ["message"] = "No active document." };
            return SwapMateEntityLiveOnSta(swApp, doc, mateName, entityIndex, compName, entityName, entityType);
        });

    /// <summary>
    /// Sweeps a driving angle/distance mate, dimension, or global variable from
    /// <paramref name="startVal"/> to <paramref name="endVal"/> across <paramref name="steps"/>
    /// frames, checking interferences and saving BMP frames plus <c>metadata.json</c>. Always
    /// restores the original value and rebuilds in <c>finally</c>.
    /// </summary>
    public Dictionary<string, object?> CaptureMotionSweep(
        string driverName,
        double startVal,
        double endVal,
        int steps = 5,
        string outputDir = "",
        bool isAngle = true,
        int widthPx = 1024,
        int heightPx = 640,
        int? targetPid = null)
        => _staQueue.Invoke<Dictionary<string, object?>>(() =>
        {
            var (swApp, status, _, err) = EnsureConnected(targetPid, autoLaunch: false);
            if (swApp is null) return new() { ["status"] = status, ["message"] = err };
            if (swApp.ActiveDoc is not IModelDoc2 doc)
                return new() { ["status"] = "blocked", ["message"] = "No active document." };
            return CaptureMotionSweepOnSta(swApp, doc, driverName, startVal, endVal, steps, outputDir, isAngle, widthPx, heightPx);
        });

    /// <summary>
    /// Dispatches Geometry Truth actions directly on the caller's STA thread without re-entering
    /// <see cref="_staQueue"/>. Returns <c>null</c> if <paramref name="action"/> is not handled.
    /// </summary>
    internal Dictionary<string, object?>? TryDispatchGeometryTruthAction(
        ISldWorks swApp,
        IModelDoc2 doc,
        string action,
        Dictionary<string, JsonElement> p)
    {
        switch (action)
        {
            case "get_geometry_catalog":
            {
                string? compName = GetString(p, "component_name");
                int maxFaces = GetInt(p, "max_faces", 200);
                return GetGeometryCatalogOnSta(swApp, doc, compName, maxFaces);
            }
            case "measure_pairwise_clearances":
            {
                double maxDistMm = GetDouble(p, "max_distance_mm", 25.0);
                int maxPairs = GetInt(p, "max_pairs", 120);
                return MeasurePairwiseClearancesOnSta(swApp, doc, maxDistMm, maxPairs);
            }
            case "test_dof_wiggle":
            {
                string compName = GetString(p, "component_name")
                    ?? throw new ArgumentException("Missing required string parameter 'component_name'.");
                double stepMm = GetDouble(p, "step_mm", 0.5);
                double stepDeg = GetDouble(p, "step_deg", 2.0);
                return TestComponentDofWiggleOnSta(swApp, doc, compName, stepMm, stepDeg);
            }
            case "swap_mate_entity_live":
            {
                string mateName = GetString(p, "mate_name")
                    ?? throw new ArgumentException("Missing required string parameter 'mate_name'.");
                int entityIndex = GetInt(p, "entity_index", 0);
                string compName = GetString(p, "component_name") ?? GetString(p, "comp_name")
                    ?? throw new ArgumentException("Missing required string parameter 'component_name'.");
                string entityName = GetString(p, "entity_name")
                    ?? throw new ArgumentException("Missing required string parameter 'entity_name'.");
                string entityType = GetString(p, "entity_type") ?? "FACE";
                return SwapMateEntityLiveOnSta(swApp, doc, mateName, entityIndex, compName, entityName, entityType);
            }
            case "capture_motion_sweep":
            {
                string driverName = GetString(p, "driver_name")
                    ?? throw new ArgumentException("Missing required string parameter 'driver_name'.");
                double startVal = GetDouble(p, "start_val");
                double endVal = GetDouble(p, "end_val");
                int steps = GetInt(p, "steps", 5);
                string outputDir = GetString(p, "output_dir") ?? "";
                bool isAngle = GetBool(p, "is_angle", true);
                int widthPx = GetInt(p, "width_px", 1024);
                int heightPx = GetInt(p, "height_px", 640);
                return CaptureMotionSweepOnSta(swApp, doc, driverName, startVal, endVal, steps, outputDir, isAngle, widthPx, heightPx);
            }
            default:
                return null;
        }
    }

    // -------------------------------------------------------------------------
    // 1. Geometry Catalog
    // -------------------------------------------------------------------------

    private static Dictionary<string, object?> GetGeometryCatalogOnSta(
        ISldWorks swApp,
        IModelDoc2 doc,
        string? componentName,
        int maxFaces)
    {
        maxFaces = Math.Clamp(maxFaces, 1, 2000);
        int maxEdges = Math.Clamp(maxFaces * 2, 100, 4000);

        IMathUtility? mathUtil = null;
        try { mathUtil = swApp.GetMathUtility() as IMathUtility; } catch { }

        IBody2[] solidBodies;
        IMathTransform? bodyToWorld = null;
        IModelDoc2? ownerDoc = doc;
        IComponent2? targetComp = null;
        string coordFrame = "part_local";
        string sourceName = "";

        if (!string.IsNullOrWhiteSpace(componentName))
        {
            if (doc is not IAssemblyDoc asm)
                return new() { ["status"] = "blocked", ["message"] = "component_name was provided, but active document is not an assembly." };

            targetComp = FindComponentByName(asm, componentName.Trim());
            if (targetComp is null)
                return new() { ["status"] = "not_found", ["message"] = $"Component '{componentName}' not found in assembly." };

            if (targetComp.IsSuppressed())
                return new() { ["status"] = "blocked", ["message"] = $"Component '{targetComp.Name2}' is suppressed." };

            sourceName = targetComp.Name2 ?? componentName.Trim();
            try { bodyToWorld = targetComp.Transform2; } catch { }
            try { ownerDoc = targetComp.GetModelDoc2() as IModelDoc2 ?? doc; } catch { ownerDoc = doc; }
            coordFrame = bodyToWorld is not null ? "assembly_world" : "component_local";

            solidBodies = GetComponentSolidBodies(targetComp);
        }
        else if (doc is IPartDoc partDoc)
        {
            sourceName = doc.GetTitle() ?? "";
            solidBodies = ExtractSolidBodies(partDoc.GetBodies2((int)swBodyType_e.swSolidBody, true));
        }
        else if (doc is IAssemblyDoc asm)
        {
            var available = new List<string>();
            if (asm.GetComponents(true) is object[] topComps)
            {
                foreach (object? co in topComps)
                {
                    if (co is IComponent2 c && !string.IsNullOrWhiteSpace(c.Name2))
                        available.Add(c.Name2);
                }
            }
            return new()
            {
                ["status"] = "blocked",
                ["message"] = "Active document is an assembly. Specify component_name to inspect a component's geometry catalog.",
                ["available_components"] = available,
            };
        }
        else
        {
            return new() { ["status"] = "blocked", ["message"] = "Active document is neither a part nor an assembly." };
        }

        if (solidBodies.Length == 0)
        {
            return new()
            {
                ["status"] = "ok",
                ["source"] = sourceName,
                ["coordinate_frame"] = coordFrame,
                ["solid_body_count"] = 0,
                ["planar_faces"] = new List<Dictionary<string, object?>>(),
                ["cylindrical_faces"] = new List<Dictionary<string, object?>>(),
                ["edges_and_holes"] = new List<Dictionary<string, object?>>(),
                ["message"] = "No solid bodies found.",
            };
        }

        var planarFaces = new List<Dictionary<string, object?>>();
        var cylindricalFaces = new List<Dictionary<string, object?>>();
        var edgesAndHoles = new List<Dictionary<string, object?>>();
        var bodySummaries = new List<Dictionary<string, object?>>();

        int totalFaces = 0;
        int inspectedFaces = 0;
        int coneCount = 0, sphereCount = 0, torusCount = 0, otherSurfCount = 0;
        int totalEdges = 0, linearEdgeCount = 0, circularEdgeCount = 0, otherEdgeCount = 0;
        bool facesTruncated = false;
        bool edgesTruncated = false;

        double[] aggMin = { double.PositiveInfinity, double.PositiveInfinity, double.PositiveInfinity };
        double[] aggMax = { double.NegativeInfinity, double.NegativeInfinity, double.NegativeInfinity };

        double weightedComX = 0, weightedComY = 0, weightedComZ = 0;
        double totalVolM3 = 0;
        double totalAreaM2 = 0;

        for (int bIdx = 0; bIdx < solidBodies.Length; bIdx++)
        {
            IBody2 body = solidBodies[bIdx];
            string bName = "";
            try { bName = body.Name ?? ""; } catch { }

            double[]? bBoxMm = ComputeTransformedBodyBoxMm(body, bodyToWorld, mathUtil);
            if (bBoxMm is not null)
                ExpandAabb(aggMin, aggMax, bBoxMm);

            double bVolM3 = 0;
            double bAreaM2 = 0;
            double[]? bComMm = null;
            try
            {
                if (body.GetMassProperties(1000.0) is double[] mp && mp.Length >= 5)
                {
                    bVolM3 = mp[3];
                    bAreaM2 = mp[4];
                    double[] localComM = { mp[0], mp[1], mp[2] };
                    double[] worldComM = TransformPointM(localComM, bodyToWorld, mathUtil);
                    bComMm = RoundVec3(worldComM[0] * 1000.0, worldComM[1] * 1000.0, worldComM[2] * 1000.0);
                    if (bVolM3 > 0)
                    {
                        weightedComX += worldComM[0] * bVolM3;
                        weightedComY += worldComM[1] * bVolM3;
                        weightedComZ += worldComM[2] * bVolM3;
                        totalVolM3 += bVolM3;
                    }
                    totalAreaM2 += bAreaM2;
                }
            }
            catch { }

            int bFaceCount = 0;
            if (body.GetFaces() is object[] rawFaces)
            {
                bFaceCount = rawFaces.Length;
                totalFaces += rawFaces.Length;
                for (int fIdx = 0; fIdx < rawFaces.Length; fIdx++)
                {
                    if (inspectedFaces >= maxFaces)
                    {
                        facesTruncated = true;
                        break;
                    }
                    if (rawFaces[fIdx] is not IFace2 face) continue;
                    inspectedFaces++;

                    ISurface? surf = null;
                    try { surf = face.IGetSurface() ?? face.GetSurface() as ISurface; } catch { }
                    if (surf is null)
                    {
                        otherSurfCount++;
                        continue;
                    }

                    double areaMm2 = 0;
                    try { areaMm2 = Math.Round(face.GetArea() * 1e6, 4); } catch { }

                    double[]? faceBoxMm = null;
                    try
                    {
                        if (face.GetBox() is double[] fb && fb.Length >= 6)
                            faceBoxMm = TransformBoxMm(fb, bodyToWorld, mathUtil);
                    }
                    catch { }

                    bool faceInSurfSense = false;
                    try { faceInSurfSense = face.FaceInSurfaceSense(); } catch { }

                    var (entName, safeOk) = TryGetEntityName(doc, ownerDoc, face);

                    bool isPlane = false, isCyl = false;
                    try { isPlane = surf.IsPlane(); } catch { }
                    if (!isPlane) { try { isCyl = surf.IsCylinder(); } catch { } }

                    if (isPlane)
                    {
                        try
                        {
                            if (surf.PlaneParams is double[] pp && pp.Length >= 6)
                            {
                                double[] rawNormal = { pp[0], pp[1], pp[2] };
                                // SolidWorks IFace2.FaceInSurfaceSense() == true means the face normal is
                                // opposite the underlying surface normal (verified live on SW 2026).
                                if (faceInSurfSense)
                                {
                                    rawNormal[0] = -rawNormal[0];
                                    rawNormal[1] = -rawNormal[1];
                                    rawNormal[2] = -rawNormal[2];
                                }
                                double[] unitNormal = NormalizeVec3(TransformVector(rawNormal, bodyToWorld, mathUtil));
                                double[] rootM = TransformPointM(new[] { pp[3], pp[4], pp[5] }, bodyToWorld, mathUtil);
                                double[] sampleM = GetFaceSamplePointM(face, new[] { pp[3], pp[4], pp[5] }, bodyToWorld, mathUtil);

                                planarFaces.Add(new()
                                {
                                    ["body_index"] = bIdx,
                                    ["face_index"] = fIdx,
                                    ["surface_type"] = "plane",
                                    ["area_mm2"] = areaMm2,
                                    ["normal"] = RoundVec3(unitNormal[0], unitNormal[1], unitNormal[2], 6),
                                    ["point_on_plane_mm"] = RoundVec3(sampleM[0] * 1000.0, sampleM[1] * 1000.0, sampleM[2] * 1000.0),
                                    ["plane_root_mm"] = RoundVec3(rootM[0] * 1000.0, rootM[1] * 1000.0, rootM[2] * 1000.0),
                                    ["entity_name"] = entName,
                                    ["safe_entity_available"] = safeOk,
                                    ["face_box_mm"] = faceBoxMm,
                                });
                            }
                        }
                        catch { otherSurfCount++; }
                    }
                    else if (isCyl)
                    {
                        try
                        {
                            if (surf.CylinderParams is double[] cp && cp.Length >= 7)
                            {
                                double[] axisLocal = { cp[3], cp[4], cp[5] };
                                double[] originLocal = { cp[0], cp[1], cp[2] };
                                double radiusM = Math.Abs(cp[6]);
                                double[] axisWorld = NormalizeVec3(TransformVector(axisLocal, bodyToWorld, mathUtil));
                                double[] originWorldM = TransformPointM(originLocal, bodyToWorld, mathUtil);
                                double diameterMm = radiusM * 2000.0;
                                double heightMm = EstimateCylinderHeightMm(face, originLocal, axisLocal, bodyToWorld, mathUtil);
                                if (heightMm <= 1e-4 && areaMm2 > 0 && diameterMm > 0)
                                    heightMm = areaMm2 / (Math.PI * diameterMm);

                                cylindricalFaces.Add(new()
                                {
                                    ["body_index"] = bIdx,
                                    ["face_index"] = fIdx,
                                    ["surface_type"] = "cylinder",
                                    ["area_mm2"] = areaMm2,
                                    ["radius_mm"] = Math.Round(radiusM * 1000.0, 4),
                                    ["diameter_mm"] = Math.Round(diameterMm, 4),
                                    ["axis_dir"] = RoundVec3(axisWorld[0], axisWorld[1], axisWorld[2], 6),
                                    ["axis_origin_mm"] = RoundVec3(originWorldM[0] * 1000.0, originWorldM[1] * 1000.0, originWorldM[2] * 1000.0),
                                    ["height_mm"] = Math.Round(heightMm, 4),
                                    ["face_in_surface_sense"] = faceInSurfSense,
                                    // Internal hole face normal points inward (opposite Parasolid outward cylinder normal).
                                    ["is_likely_hole"] = faceInSurfSense,
                                    ["entity_name"] = entName,
                                    ["safe_entity_available"] = safeOk,
                                    ["face_box_mm"] = faceBoxMm,
                                });
                            }
                        }
                        catch { otherSurfCount++; }
                    }
                    else
                    {
                        bool isCone = false, isSphere = false, isTorus = false;
                        try { isCone = surf.IsCone(); } catch { }
                        if (!isCone) { try { isSphere = surf.IsSphere(); } catch { } }
                        if (!isCone && !isSphere) { try { isTorus = surf.IsTorus(); } catch { } }
                        if (isCone) coneCount++;
                        else if (isSphere) sphereCount++;
                        else if (isTorus) torusCount++;
                        else otherSurfCount++;
                    }
                }
            }

            int bEdgeCount = 0;
            if (body.GetEdges() is object[] rawEdges)
            {
                bEdgeCount = rawEdges.Length;
                totalEdges += rawEdges.Length;
                for (int eIdx = 0; eIdx < rawEdges.Length; eIdx++)
                {
                    if (rawEdges[eIdx] is not IEdge edge) continue;
                    ICurve? curve = null;
                    try { curve = edge.GetCurve() as ICurve; } catch { }
                    if (curve is null)
                    {
                        otherEdgeCount++;
                        continue;
                    }

                    bool isCircle = false, isLine = false;
                    try { isCircle = curve.IsCircle(); } catch { }
                    if (!isCircle) { try { isLine = curve.IsLine(); } catch { } }

                    if (isLine)
                    {
                        linearEdgeCount++;
                    }
                    else if (isCircle)
                    {
                        circularEdgeCount++;
                        if (edgesAndHoles.Count >= maxEdges)
                        {
                            edgesTruncated = true;
                            continue;
                        }
                        try
                        {
                            if (curve.CircleParams is double[] circ && circ.Length >= 7)
                            {
                                double[] centerWorldM = TransformPointM(new[] { circ[0], circ[1], circ[2] }, bodyToWorld, mathUtil);
                                double[] axisWorld = NormalizeVec3(TransformVector(new[] { circ[3], circ[4], circ[5] }, bodyToWorld, mathUtil));
                                double radiusM = Math.Abs(circ[6]);
                                bool isClosed = false;
                                double? lengthMm = null;
                                try
                                {
                                    CurveParamData? cpd = edge.GetCurveParams3();
                                    if (cpd is not null)
                                    {
                                        double lenM = Math.Abs(curve.GetLength3(cpd.UMinValue, cpd.UMaxValue));
                                        lengthMm = Math.Round(lenM * 1000.0, 4);
                                        isClosed = Math.Abs(lenM - (2.0 * Math.PI * radiusM)) <= Math.Max(1e-5, 0.01 * radiusM);
                                    }
                                }
                                catch { }
                                var (eName, eSafeOk) = TryGetEntityName(doc, ownerDoc, edge);
                                edgesAndHoles.Add(new()
                                {
                                    ["body_index"] = bIdx,
                                    ["edge_index"] = eIdx,
                                    ["curve_type"] = "circle",
                                    ["kind"] = isClosed ? "hole_or_boss_edge" : "arc_edge",
                                    ["is_closed"] = isClosed,
                                    ["radius_mm"] = Math.Round(radiusM * 1000.0, 4),
                                    ["diameter_mm"] = Math.Round(radiusM * 2000.0, 4),
                                    ["center_mm"] = RoundVec3(centerWorldM[0] * 1000.0, centerWorldM[1] * 1000.0, centerWorldM[2] * 1000.0),
                                    ["axis_dir"] = RoundVec3(axisWorld[0], axisWorld[1], axisWorld[2], 6),
                                    ["length_mm"] = lengthMm,
                                    ["entity_name"] = eName,
                                    ["safe_entity_available"] = eSafeOk,
                                });
                            }
                        }
                        catch { otherEdgeCount++; }
                    }
                    else
                    {
                        otherEdgeCount++;
                    }
                }
            }

            bodySummaries.Add(new()
            {
                ["body_index"] = bIdx,
                ["name"] = bName,
                ["face_count"] = bFaceCount,
                ["edge_count"] = bEdgeCount,
                ["volume_mm3"] = Math.Round(bVolM3 * 1e9, 4),
                ["surface_area_mm2"] = Math.Round(bAreaM2 * 1e6, 4),
                ["center_of_mass_mm"] = bComMm,
                ["bbox_mm"] = bBoxMm is null ? null : FormatBboxDict(bBoxMm),
            });
        }

        // Prefer component.GetBox(false, false) for assembly-space outer AABB when available.
        double[]? finalBoxMm = null;
        if (targetComp is not null)
        {
            try
            {
                if (targetComp.GetBox(false, false) is double[] cb && cb.Length >= 6)
                    finalBoxMm = new[] { cb[0] * 1000.0, cb[1] * 1000.0, cb[2] * 1000.0, cb[3] * 1000.0, cb[4] * 1000.0, cb[5] * 1000.0 };
            }
            catch { }
        }
        if (finalBoxMm is null && double.IsFinite(aggMin[0]))
            finalBoxMm = new[] { aggMin[0], aggMin[1], aggMin[2], aggMax[0], aggMax[1], aggMax[2] };

        double[]? partComMm = null;
        if (totalVolM3 > 0)
        {
            partComMm = RoundVec3(
                (weightedComX / totalVolM3) * 1000.0,
                (weightedComY / totalVolM3) * 1000.0,
                (weightedComZ / totalVolM3) * 1000.0);
        }
        else if (targetComp is null)
        {
            try
            {
                if (doc.Extension.CreateMassProperty2() is IMassProperty2 mp2)
                {
                    mp2.UseSystemUnits = true;
                    if (mp2.CenterOfMass is double[] com && com.Length >= 3)
                        partComMm = RoundVec3(com[0] * 1000.0, com[1] * 1000.0, com[2] * 1000.0);
                }
            }
            catch { }
        }

        return new()
        {
            ["status"] = "ok",
            ["source"] = sourceName,
            ["coordinate_frame"] = coordFrame,
            ["has_component_transform"] = bodyToWorld is not null,
            ["solid_body_count"] = solidBodies.Length,
            ["bodies"] = bodySummaries,
            ["bbox_mm"] = finalBoxMm is null ? null : FormatBboxDict(finalBoxMm),
            ["center_of_mass_mm"] = partComMm,
            ["volume_mm3"] = Math.Round(totalVolM3 * 1e9, 4),
            ["surface_area_mm2"] = Math.Round(totalAreaM2 * 1e6, 4),
            ["total_face_count"] = totalFaces,
            ["inspected_face_count"] = inspectedFaces,
            ["faces_truncated"] = facesTruncated,
            ["planar_faces"] = planarFaces,
            ["cylindrical_faces"] = cylindricalFaces,
            ["other_face_counts"] = new Dictionary<string, int>
            {
                ["cone"] = coneCount,
                ["sphere"] = sphereCount,
                ["torus"] = torusCount,
                ["other"] = otherSurfCount,
            },
            ["edge_summary"] = new Dictionary<string, object?>
            {
                ["total_edge_count"] = totalEdges,
                ["linear_edge_count"] = linearEdgeCount,
                ["circular_edge_count"] = circularEdgeCount,
                ["other_edge_count"] = otherEdgeCount,
                ["truncated"] = edgesTruncated,
            },
            ["edges_and_holes"] = edgesAndHoles,
            ["message"] = $"Cataloged {planarFaces.Count} planar face(s), {cylindricalFaces.Count} cylindrical face(s), and {edgesAndHoles.Count} circular edge/hole entry(s) across {solidBodies.Length} solid body(s).",
        };
    }

    // -------------------------------------------------------------------------
    // 2. Pairwise Clearances
    // -------------------------------------------------------------------------

    private sealed record ComponentBodyEntry(
        string TopLevelComponent,
        string BodyComponent,
        IComponent2 Component,
        int BodyIndex,
        IBody2 Body,
        IBody2? WorldBody,
        double[]? WorldBoxMm);

    private static Dictionary<string, object?> MeasurePairwiseClearancesOnSta(
        ISldWorks swApp,
        IModelDoc2 doc,
        double maxDistanceMm,
        int maxPairs)
    {
        if (doc is not IAssemblyDoc asm)
            return new() { ["status"] = "blocked", ["message"] = "Active document is not an assembly." };

        maxDistanceMm = Math.Max(0.0, maxDistanceMm);
        maxPairs = Math.Clamp(maxPairs, 1, 2000);

        IMathUtility? mathUtil = null;
        try { mathUtil = swApp.GetMathUtility() as IMathUtility; } catch { }

        if (asm.GetComponents(true) is not object[] topRaw)
        {
            return new()
            {
                ["status"] = "ok",
                ["pair_count"] = 0,
                ["pairs"] = new List<Dictionary<string, object?>>(),
                ["message"] = "Assembly has no top-level components.",
            };
        }

        var entries = new List<ComponentBodyEntry>();
        var skippedComponents = new List<string>();

        foreach (object? co in topRaw)
        {
            if (co is not IComponent2 c) continue;
            string topName = c.Name2 ?? "";
            int supp = (int)swComponentSuppressionState_e.swComponentSuppressed;
            try { supp = c.GetSuppression2(); } catch { }
            if (supp == (int)swComponentSuppressionState_e.swComponentSuppressed
                || supp == (int)swComponentSuppressionState_e.swComponentLightweight
                || supp == (int)swComponentSuppressionState_e.swComponentFullyLightweight)
            {
                skippedComponents.Add($"{topName} (suppression={supp})");
                continue;
            }
            try
            {
                if (c.IsHidden(false))
                {
                    skippedComponents.Add($"{topName} (hidden)");
                    continue;
                }
            }
            catch { }

            CollectResolvedBodies(c, topName, mathUtil, entries);
        }

        var pairs = new List<Dictionary<string, object?>>();
        var unavailableErrors = new List<Dictionary<string, object?>>();
        int evaluated = 0;
        int skippedAabb = 0;
        int collisionCount = 0;
        int tightCount = 0;
        bool truncated = false;

        for (int i = 0; i < entries.Count && !truncated; i++)
        {
            var a = entries[i];
            for (int j = i + 1; j < entries.Count; j++)
            {
                var b = entries[j];
                // Skip pairs belonging to the same top-level component.
                if (string.Equals(a.TopLevelComponent, b.TopLevelComponent, StringComparison.OrdinalIgnoreCase))
                    continue;

                if (a.WorldBoxMm is not null && b.WorldBoxMm is not null)
                {
                    double aabbGap = ComputeAabbDistanceMm(a.WorldBoxMm, b.WorldBoxMm);
                    if (aabbGap > maxDistanceMm)
                    {
                        skippedAabb++;
                        continue;
                    }
                }

                if (evaluated >= maxPairs)
                {
                    truncated = true;
                    break;
                }
                evaluated++;

                var (ok, distMm, ptAMm, ptBMm, method, errMsg) = ComputeClosestDistance(doc, a, b);
                if (!ok)
                {
                    unavailableErrors.Add(new()
                    {
                        ["component_a"] = a.BodyComponent,
                        ["body_a_index"] = a.BodyIndex,
                        ["component_b"] = b.BodyComponent,
                        ["body_b_index"] = b.BodyIndex,
                        ["status"] = "unavailable",
                        ["method"] = method,
                        ["error"] = errMsg,
                    });
                    continue;
                }

                if (distMm > maxDistanceMm)
                    continue;

                string pairStatus;
                if (distMm <= TouchToleranceMm)
                {
                    pairStatus = "collision_or_touch";
                    collisionCount++;
                }
                else if (distMm <= TightClearanceThresholdMm)
                {
                    pairStatus = "tight";
                    tightCount++;
                }
                else
                {
                    pairStatus = "clearance";
                }

                pairs.Add(new()
                {
                    ["component_a"] = a.BodyComponent,
                    ["body_a_index"] = a.BodyIndex,
                    ["component_b"] = b.BodyComponent,
                    ["body_b_index"] = b.BodyIndex,
                    ["distance_mm"] = Math.Round(distMm, 4),
                    ["point_a_mm"] = ptAMm,
                    ["point_b_mm"] = ptBMm,
                    ["status"] = pairStatus,
                    ["method"] = method,
                });
            }
        }

        pairs.Sort((x, y) =>
        {
            double dx = Convert.ToDouble(x["distance_mm"], CultureInfo.InvariantCulture);
            double dy = Convert.ToDouble(y["distance_mm"], CultureInfo.InvariantCulture);
            return dx.CompareTo(dy);
        });

        return new()
        {
            ["status"] = "ok",
            ["max_distance_mm"] = maxDistanceMm,
            ["tight_threshold_mm"] = TightClearanceThresholdMm,
            ["body_count"] = entries.Count,
            ["pairs_evaluated"] = evaluated,
            ["pairs_skipped_aabb"] = skippedAabb,
            ["pairs_within_range"] = pairs.Count,
            ["pairs_unavailable"] = unavailableErrors.Count,
            ["collision_or_touch_count"] = collisionCount,
            ["tight_count"] = tightCount,
            ["truncated_by_max_pairs"] = truncated,
            ["skipped_components"] = skippedComponents,
            ["pairs"] = pairs,
            ["unavailable_pairs"] = unavailableErrors,
            ["message"] = $"Evaluated {evaluated} body pair(s) (skipped {skippedAabb} by AABB): {collisionCount} collision/touch, {tightCount} tight, {pairs.Count} within {maxDistanceMm} mm, {unavailableErrors.Count} unavailable.",
        };
    }

    private static (bool Ok, double DistanceMm, double[]? PointAMm, double[]? PointBMm, string Method, string? Error)
        ComputeClosestDistance(IModelDoc2 doc, ComponentBodyEntry entryA, ComponentBodyEntry entryB)
    {
        string? primaryError = null;
        IBody2 objA = entryA.WorldBody ?? entryA.Body;
        IBody2 objB = entryB.WorldBody ?? entryB.Body;

        // Primary: IModelDoc2.ClosestDistance on assembly-space transformed body copies
        // (IModeler does not expose ClosestDistance, and IComponent2.GetBodies3 bodies are local-space).
        if (entryA.WorldBody is not null && entryB.WorldBody is not null)
        {
            try
            {
                double distM = doc.ClosestDistance(objA, objB, out object pt1Obj, out object pt2Obj);
                if (distM >= 0.0 && double.IsFinite(distM))
                {
                    double[]? ptA = null;
                    double[]? ptB = null;
                    if (pt1Obj is double[] p1 && p1.Length >= 3)
                        ptA = RoundVec3(p1[0] * 1000.0, p1[1] * 1000.0, p1[2] * 1000.0);
                    if (pt2Obj is double[] p2 && p2.Length >= 3)
                        ptB = RoundVec3(p2[0] * 1000.0, p2[1] * 1000.0, p2[2] * 1000.0);
                    return (true, distM * 1000.0, ptA, ptB, "IModelDoc2.ClosestDistance(world_body)", null);
                }
                primaryError = $"ClosestDistance(world_body) returned {distM}";
            }
            catch (Exception ex)
            {
                primaryError = ex.Message;
            }
        }
        else
        {
            primaryError = "World-transformed body copy unavailable";
        }

        // Secondary: IModelDoc2.ClosestDistance directly on IComponent2 (handles transforms internally).
        if (!ReferenceEquals(entryA.Component, entryB.Component))
        {
            try
            {
                double distM = doc.ClosestDistance(entryA.Component, entryB.Component, out object pt1Obj, out object pt2Obj);
                if (distM >= 0.0 && double.IsFinite(distM))
                {
                    double[]? ptA = null;
                    double[]? ptB = null;
                    if (pt1Obj is double[] p1 && p1.Length >= 3)
                        ptA = RoundVec3(p1[0] * 1000.0, p1[1] * 1000.0, p1[2] * 1000.0);
                    if (pt2Obj is double[] p2 && p2.Length >= 3)
                        ptB = RoundVec3(p2[0] * 1000.0, p2[1] * 1000.0, p2[2] * 1000.0);
                    return (true, distM * 1000.0, ptA, ptB, "IModelDoc2.ClosestDistance(component)", null);
                }
                primaryError = $"{primaryError}; ClosestDistance(component) returned {distM}";
            }
            catch (Exception ex)
            {
                primaryError = $"{primaryError}; ClosestDistance(component) failed ({ex.Message})";
            }
        }

        // Fallback: IModelDocExtension.CreateMeasure on world-space body copies.
        if (entryA.WorldBody is not null && entryB.WorldBody is not null)
        {
            try
            {
                Measure? meas = doc.Extension.CreateMeasure();
                if (meas is not null)
                {
                    object[] entities = { objA, objB };
                    if (meas.Calculate(entities))
                    {
                        double distM = meas.Distance;
                        if (double.IsFinite(distM) && distM >= 0.0)
                            return (true, distM * 1000.0, null, null, "IModelDocExtension.CreateMeasure", null);
                    }
                    return (false, double.NaN, null, null, "IModelDocExtension.CreateMeasure", $"{primaryError}; CreateMeasure could not calculate distance.");
                }
                return (false, double.NaN, null, null, "IModelDocExtension.CreateMeasure", $"{primaryError}; CreateMeasure returned null.");
            }
            catch (Exception ex)
            {
                return (false, double.NaN, null, null, "unavailable", $"{primaryError}; CreateMeasure failed ({ex.Message}).");
            }
        }

        return (false, double.NaN, null, null, "unavailable", $"{primaryError}; world-space body copies unavailable for CreateMeasure.");
    }

    private static void CollectResolvedBodies(
        IComponent2 comp,
        string topLevelName,
        IMathUtility? mathUtil,
        List<ComponentBodyEntry> entries)
    {
        string compName = comp.Name2 ?? topLevelName;
        IBody2[] bodies = GetComponentSolidBodies(comp);
        if (bodies.Length > 0)
        {
            IMathTransform? tf = null;
            try { tf = comp.Transform2; } catch { }
            double[]? compBoxMm = null;
            try
            {
                if (comp.GetBox(false, false) is double[] cb && cb.Length >= 6)
                    compBoxMm = new[] { cb[0] * 1000.0, cb[1] * 1000.0, cb[2] * 1000.0, cb[3] * 1000.0, cb[4] * 1000.0, cb[5] * 1000.0 };
            }
            catch { }

            for (int i = 0; i < bodies.Length; i++)
            {
                double[]? bodyBoxMm = ComputeTransformedBodyBoxMm(bodies[i], tf, mathUtil) ?? compBoxMm;
                IBody2? worldBody = CreateWorldBodyCopy(bodies[i], tf);
                entries.Add(new ComponentBodyEntry(topLevelName, compName, comp, i, bodies[i], worldBody, bodyBoxMm));
            }
            return;
        }

        // Recurse into resolved subassemblies so subassembly bodies are not silently ignored.
        try
        {
            if (comp.GetChildren() is object[] children)
            {
                foreach (object? chObj in children)
                {
                    if (chObj is not IComponent2 ch) continue;
                    if (ch.IsSuppressed()) continue;
                    try { if (ch.IsHidden(false)) continue; } catch { }
                    CollectResolvedBodies(ch, topLevelName, mathUtil, entries);
                }
            }
        }
        catch { }
    }

    // -------------------------------------------------------------------------
    // 3. Empirical DOF Wiggle Test
    // -------------------------------------------------------------------------

    private static Dictionary<string, object?> TestComponentDofWiggleOnSta(
        ISldWorks swApp,
        IModelDoc2 doc,
        string componentName,
        double stepMm,
        double stepDeg)
    {
        if (doc is not IAssemblyDoc asm)
            return new() { ["status"] = "blocked", ["message"] = "Active document is not an assembly." };

        IComponent2? comp = FindComponentByName(asm, componentName.Trim());
        if (comp is null)
            return new() { ["status"] = "not_found", ["message"] = $"Component '{componentName}' not found." };

        if (comp.IsSuppressed())
            return new() { ["status"] = "blocked", ["message"] = $"Component '{comp.Name2}' is suppressed." };

        if (comp.IsFixed())
        {
            var lockedAll = new[] { "X", "Y", "Z", "Rx", "Ry", "Rz" };
            return new()
            {
                ["status"] = "ok",
                ["component_name"] = comp.Name2,
                ["is_fixed"] = true,
                ["dof_count"] = 0,
                ["free_dofs"] = Array.Empty<string>(),
                ["locked_dofs"] = lockedAll,
                ["axes"] = new List<Dictionary<string, object?>>(),
                ["restored"] = true,
                ["message"] = $"Component '{comp.Name2}' is Fixed (0 DOFs).",
            };
        }

        stepMm = Math.Clamp(stepMm, 0.01, 50.0);
        stepDeg = Math.Clamp(stepDeg, 0.05, 30.0);
        double stepM = stepMm * MmToM;
        double stepRad = stepDeg * Math.PI / 180.0;
        double transMoveThreshMm = Math.Max(0.05, stepMm * 0.2);
        double rotMoveThreshDeg = Math.Max(0.1, stepDeg * 0.2);

        IMathUtility mathUtil = (IMathUtility)swApp.GetMathUtility();
        IMathTransform? origTfObj = comp.Transform2;
        if (origTfObj?.ArrayData is not double[] origRaw || origRaw.Length < 16)
            return new() { ["status"] = "error", ["message"] = $"Could not read Transform2 for '{comp.Name2}'." };

        double[] origData = (double[])origRaw.Clone();
        double[] centerM = { origData[9], origData[10], origData[11] };
        try
        {
            if (comp.GetBox(false, false) is double[] cb && cb.Length >= 6)
            {
                centerM[0] = 0.5 * (cb[0] + cb[3]);
                centerM[1] = 0.5 * (cb[1] + cb[4]);
                centerM[2] = 0.5 * (cb[2] + cb[5]);
            }
        }
        catch { }

        int wwBefore = ReadWhatsWrong(doc.Extension).Count;
        var axisSpecs = new (string Name, bool IsRot, double[] Dir)[]
        {
            ("X", false, new[] { 1.0, 0.0, 0.0 }),
            ("Y", false, new[] { 0.0, 1.0, 0.0 }),
            ("Z", false, new[] { 0.0, 0.0, 1.0 }),
            ("Rx", true, new[] { 1.0, 0.0, 0.0 }),
            ("Ry", true, new[] { 0.0, 1.0, 0.0 }),
            ("Rz", true, new[] { 0.0, 0.0, 1.0 }),
        };

        var axisResults = new List<Dictionary<string, object?>>();
        var freeDofs = new List<string>();
        var lockedDofs = new List<string>();
        bool restored = false;
        string? restoreError = null;
        double restoreDriftMm = 0.0;
        double restoreRotDeg = 0.0;
        int wwAfter = wwBefore;

        try
        {
            foreach (var spec in axisSpecs)
            {
                var plusRes = ProbeSingleNudge(doc, comp, mathUtil, origData, centerM, spec.Dir, spec.IsRot, +1.0, stepM, stepRad, transMoveThreshMm, rotMoveThreshDeg);
                RestoreTransformAndSolve(doc, comp, mathUtil, origData);

                var minusRes = ProbeSingleNudge(doc, comp, mathUtil, origData, centerM, spec.Dir, spec.IsRot, -1.0, stepM, stepRad, transMoveThreshMm, rotMoveThreshDeg);
                RestoreTransformAndSolve(doc, comp, mathUtil, origData);

                bool isFree = plusRes.Moved || minusRes.Moved;
                string axisState = plusRes.Moved && minusRes.Moved
                    ? "free"
                    : isFree ? "one_way_free" : "locked";

                if (isFree) freeDofs.Add(spec.Name);
                else lockedDofs.Add(spec.Name);

                axisResults.Add(new()
                {
                    ["axis"] = spec.Name,
                    ["kind"] = spec.IsRot ? "rotation" : "translation",
                    ["state"] = axisState,
                    ["moved"] = isFree,
                    ["plus"] = plusRes.ToDict(),
                    ["minus"] = minusRes.ToDict(),
                });
            }
        }
        finally
        {
            try
            {
                RestoreTransformAndSolve(doc, comp, mathUtil, origData);
                if (comp.Transform2?.ArrayData is double[] finalData && finalData.Length >= 16)
                {
                    restoreDriftMm = ComputeTranslationDistMm(origData, finalData);
                    restoreRotDeg = ComputeRotationAngleDeg(origData, finalData);
                }
                restored = restoreDriftMm <= 0.05 && restoreRotDeg <= 0.1;
                wwAfter = ReadWhatsWrong(doc.Extension).Count;
            }
            catch (Exception ex)
            {
                restored = false;
                restoreError = ex.Message;
            }
        }

        return new()
        {
            ["status"] = restored ? "ok" : "warning",
            ["component_name"] = comp.Name2,
            ["is_fixed"] = false,
            ["step_mm"] = stepMm,
            ["step_deg"] = stepDeg,
            ["dof_count"] = freeDofs.Count,
            ["free_dofs"] = freeDofs,
            ["locked_dofs"] = lockedDofs,
            ["axes"] = axisResults,
            ["restored"] = restored,
            ["restore_drift_mm"] = Math.Round(restoreDriftMm, 5),
            ["restore_rot_deg"] = Math.Round(restoreRotDeg, 5),
            ["restore_error"] = restoreError,
            ["whats_wrong_before"] = wwBefore,
            ["whats_wrong_after"] = wwAfter,
            ["message"] = freeDofs.Count == 0
                ? $"Component '{comp.Name2}' is fully constrained (0 free DOFs)."
                : $"Component '{comp.Name2}' has {freeDofs.Count} free DOF(s): {string.Join(", ", freeDofs)}.",
        };
    }

    private sealed record NudgeProbeResult(
        bool Moved,
        double AxisDisplacement,
        double TotalTranslationMm,
        double TotalRotationDeg,
        string Unit)
    {
        public Dictionary<string, object?> ToDict() => new()
        {
            ["moved"] = Moved,
            ["axis_delta"] = Math.Round(AxisDisplacement, 4),
            ["unit"] = Unit,
            ["total_translation_mm"] = Math.Round(TotalTranslationMm, 4),
            ["total_rotation_deg"] = Math.Round(TotalRotationDeg, 4),
        };
    }

    private static NudgeProbeResult ProbeSingleNudge(
        IModelDoc2 doc,
        IComponent2 comp,
        IMathUtility mathUtil,
        double[] origData,
        double[] centerM,
        double[] dir,
        bool isRot,
        double sign,
        double stepM,
        double stepRad,
        double transMoveThreshMm,
        double rotMoveThreshDeg)
    {
        IMathTransform nudgedTf;
        if (!isRot)
        {
            double[] arr = (double[])origData.Clone();
            arr[9] += dir[0] * sign * stepM;
            arr[10] += dir[1] * sign * stepM;
            arr[11] += dir[2] * sign * stepM;
            nudgedTf = (IMathTransform)mathUtil.CreateTransform(arr);
        }
        else
        {
            IMathTransform origTf = (IMathTransform)mathUtil.CreateTransform((double[])origData.Clone());
            object ptObj = mathUtil.CreatePoint(centerM);
            object vecObj = mathUtil.CreateVector(dir);
            IMathTransform rotTf = (IMathTransform)mathUtil.CreateTransformRotateAxis(ptObj, vecObj, sign * stepRad);
            // Row-vector convention in SolidWorks: origTf * rotTf applies origTf first, then world rotation around centerM.
            nudgedTf = (IMathTransform)origTf.Multiply(rotTf);
        }

        comp.Transform2 = (MathTransform)nudgedTf;
        doc.EditRebuild3();

        double[] afterData = comp.Transform2?.ArrayData as double[] ?? origData;
        double dxMm = (afterData[9] - origData[9]) * 1000.0;
        double dyMm = (afterData[10] - origData[10]) * 1000.0;
        double dzMm = (afterData[11] - origData[11]) * 1000.0;
        double totalTransMm = Math.Sqrt(dxMm * dxMm + dyMm * dyMm + dzMm * dzMm);
        double totalRotDeg = ComputeRotationAngleDeg(origData, afterData);

        if (!isRot)
        {
            double axisMm = (dxMm * dir[0]) + (dyMm * dir[1]) + (dzMm * dir[2]);
            bool moved = Math.Abs(axisMm) >= transMoveThreshMm || totalTransMm >= transMoveThreshMm;
            return new NudgeProbeResult(moved, axisMm, totalTransMm, totalRotDeg, "mm");
        }
        else
        {
            double axisDeg = ComputeAxisRotationAngleDeg(origData, afterData, dir);
            bool moved = Math.Abs(axisDeg) >= rotMoveThreshDeg || totalRotDeg >= rotMoveThreshDeg;
            return new NudgeProbeResult(moved, axisDeg, totalTransMm, totalRotDeg, "deg");
        }
    }

    private static void RestoreTransformAndSolve(IModelDoc2 doc, IComponent2 comp, IMathUtility mathUtil, double[] origData)
    {
        IMathTransform restoreTf = (IMathTransform)mathUtil.CreateTransform((double[])origData.Clone());
        comp.Transform2 = (MathTransform)restoreTf;
        doc.EditRebuild3();
    }

    // -------------------------------------------------------------------------
    // 4. Live Mate Entity Swap
    // -------------------------------------------------------------------------

    private sealed class SavedMateSpec
    {
        public string MateName { get; init; } = "";
        public int MateType { get; init; }
        public int Alignment { get; init; }
        public bool Flipped { get; init; }
        public bool LockRotation { get; init; }
        public double DistM { get; init; }
        public double MinDistM { get; init; }
        public double MaxDistM { get; init; }
        public double AngleRad { get; init; }
        public double MinAngleRad { get; init; }
        public double MaxAngleRad { get; init; }
        public double GearNum { get; init; } = 1.0;
        public double GearDen { get; init; } = 1.0;
        public int WidthOption { get; init; }
        public List<object> Entities { get; init; } = new();
    }

    private static Dictionary<string, object?> SwapMateEntityLiveOnSta(
        ISldWorks swApp,
        IModelDoc2 doc,
        string mateName,
        int entityIndex,
        string compName,
        string entityName,
        string entityType)
    {
        _ = swApp;
        if (doc is not IAssemblyDoc asm)
            return new() { ["status"] = "blocked", ["message"] = "Active document is not an assembly." };

        IFeature? mateFeat = FindMateFeatureByName(doc, mateName.Trim());
        if (mateFeat is null)
            return new() { ["status"] = "not_found", ["message"] = $"Mate '{mateName}' not found." };

        if (mateFeat.GetSpecificFeature2() is not IMate2 mate)
            return new() { ["status"] = "error", ["message"] = $"Feature '{mateName}' does not expose IMate2." };

        int entCount = 0;
        try { entCount = mate.GetMateEntityCount(); } catch { }
        if (entityIndex < 0 || entityIndex >= entCount)
            return new() { ["status"] = "blocked", ["message"] = $"entity_index {entityIndex} is out of range for mate '{mateName}' (entity_count={entCount})." };

        string normEntityType = string.IsNullOrWhiteSpace(entityType) ? "FACE" : entityType.Trim().ToUpperInvariant();
        SavedMateSpec spec = CaptureMateSpec(mateFeat, mate, entCount);
        int wwBefore = ReadWhatsWrong(doc.Extension).Count;

        // Pre-validate that the replacement named entity can actually be resolved before mutating anything.
        object? newEntityObj = null;
        string resolvedTargetLabel;
        try
        {
            doc.ClearSelection2(true);
            resolvedTargetLabel = SelectNamedEntityForMate(asm, doc, doc.Extension, compName, entityName, normEntityType, append: false);
            var selMgr = (ISelectionMgr)doc.SelectionManager;
            newEntityObj = selMgr.GetSelectedObject6(1, -1);
            doc.ClearSelection2(true);
            if (newEntityObj is null)
                return new() { ["status"] = "error", ["message"] = $"Resolved '{resolvedTargetLabel}' but SelectionManager returned null object." };
        }
        catch (Exception ex)
        {
            doc.ClearSelection2(true);
            return new() { ["status"] = "error", ["message"] = $"Target entity validation failed (mate untouched): {ex.Message}" };
        }

        // Strategy 1: Swap entity in-place via IFeature.GetDefinition() -> EntitiesToMate -> ModifyDefinition.
        string? defError = null;
        try
        {
            object? def = mateFeat.GetDefinition();
            if (def is not null && TrySwapEntitiesToMate(def, entityIndex, newEntityObj, out object[]? oldArr))
            {
                bool modOk = mateFeat.ModifyDefinition(def, doc, null);
                doc.EditRebuild3();
                int wwAfterMod = ReadWhatsWrong(doc.Extension).Count;
                if (modOk && wwAfterMod <= wwBefore)
                {
                    return new()
                    {
                        ["status"] = "ok",
                        ["method"] = "feature_definition_swap",
                        ["mate_name"] = mateFeat.Name,
                        ["entity_index"] = entityIndex,
                        ["replaced_with"] = resolvedTargetLabel,
                        ["entity_type"] = normEntityType,
                        ["whats_wrong_before"] = wwBefore,
                        ["whats_wrong_after"] = wwAfterMod,
                        ["whats_wrong_delta"] = wwAfterMod - wwBefore,
                        ["rolled_back"] = false,
                        ["message"] = $"Swapped entity[{entityIndex}] of mate '{mateFeat.Name}' to '{resolvedTargetLabel}' in place.",
                    };
                }

                // Revert in-place mutation before trying atomic fallback.
                if (modOk && oldArr is not null)
                {
                    TrySetEntitiesToMate(def, oldArr);
                    mateFeat.ModifyDefinition(def, doc, null);
                    doc.EditRebuild3();
                }
                defError = modOk
                    ? $"ModifyDefinition increased What's Wrong count ({wwBefore} -> {wwAfterMod})."
                    : "ModifyDefinition returned false.";
            }
            else
            {
                defError = "Mate feature definition does not expose writable EntitiesToMate.";
            }
        }
        catch (Exception ex)
        {
            defError = ex.Message;
        }

        // Strategy 2: Atomic delete + AddMate5 + rebuild + verify, rolling back via EditUndo2 on failure.
        if (spec.Entities.Count != entCount || spec.Entities.Any(e => e is null))
        {
            return new()
            {
                ["status"] = "error",
                ["method"] = "aborted_before_delete",
                ["mate_name"] = mateFeat.Name,
                ["definition_swap_error"] = defError,
                ["rolled_back"] = false,
                ["message"] = $"Cannot safely run atomic delete+recreate fallback because not all existing mate entity references were accessible ({spec.Entities.Count}/{entCount}).",
            };
        }

        var existingMateNames = CollectMateFeatureNames(doc);
        bool deleted = false;
        bool added = false;
        try
        {
            doc.ClearSelection2(true);
            if (!mateFeat.Select2(false, 0))
                throw new InvalidOperationException($"Could not select mate '{spec.MateName}' for deletion.");

            deleted = doc.Extension.DeleteSelection2((int)swDeleteSelectionOptions_e.swDelete_Absorbed);
            if (!deleted)
                throw new InvalidOperationException($"DeleteSelection2 failed for mate '{spec.MateName}'.");

            // Select preserved entities + new named entity (Mark = 1).
            doc.ClearSelection2(true);
            var selMgr = (ISelectionMgr)doc.SelectionManager;
            SelectData selData = selMgr.CreateSelectData();
            selData.Mark = 1;

            bool first = true;
            for (int i = 0; i < entCount; i++)
            {
                if (i == entityIndex)
                {
                    SelectNamedEntityForMate(asm, doc, doc.Extension, compName, entityName, normEntityType, append: !first);
                    first = false;
                    continue;
                }

                if (spec.Entities[i] is not IEntity ent)
                    throw new InvalidOperationException($"Preserved mate entity[{i}] does not implement IEntity.");
                if (!ent.Select4(!first, selData))
                    throw new InvalidOperationException($"Failed to re-select preserved mate entity[{i}].");
                first = false;
            }

            IMate2? newMate = asm.AddMate5(
                spec.MateType,
                spec.Alignment,
                spec.Flipped,
                spec.DistM,
                spec.MaxDistM,
                spec.MinDistM,
                spec.GearNum,
                spec.GearDen,
                spec.AngleRad,
                spec.MaxAngleRad,
                spec.MinAngleRad,
                false,
                spec.LockRotation,
                spec.WidthOption,
                out int addErr);

            doc.ClearSelection2(true);
            if (newMate is null || addErr != (int)swAddMateError_e.swAddMateError_NoError)
                throw new InvalidOperationException($"AddMate5 failed (mate={(newMate is null ? "null" : "ok")}, error_status={addErr}).");

            added = true;
            doc.EditRebuild3();

            IFeature? newMateFeat = FindNewlyAddedMateFeature(doc, existingMateNames);
            if (newMateFeat is not null && !string.Equals(newMateFeat.Name, spec.MateName, StringComparison.OrdinalIgnoreCase))
            {
                try { newMateFeat.Name = spec.MateName; } catch { }
            }

            int wwAfter = ReadWhatsWrong(doc.Extension).Count;
            if (wwAfter > wwBefore)
            {
                // Roll back AddMate5 + DeleteSelection2.
                doc.EditUndo2(2);
                doc.EditRebuild3();
                bool restoredOk = FindMateFeatureByName(doc, spec.MateName) is not null;
                return new()
                {
                    ["status"] = "error",
                    ["method"] = "atomic_recreate_rolled_back",
                    ["mate_name"] = spec.MateName,
                    ["definition_swap_error"] = defError,
                    ["whats_wrong_before"] = wwBefore,
                    ["whats_wrong_after"] = wwAfter,
                    ["whats_wrong_delta"] = wwAfter - wwBefore,
                    ["rolled_back"] = restoredOk,
                    ["message"] = $"Recreated mate increased What's Wrong count ({wwBefore} -> {wwAfter}); rolled back via EditUndo2(2) (restored={restoredOk}).",
                };
            }

            return new()
            {
                ["status"] = "ok",
                ["method"] = "atomic_delete_recreate",
                ["mate_name"] = newMateFeat?.Name ?? spec.MateName,
                ["entity_index"] = entityIndex,
                ["replaced_with"] = resolvedTargetLabel,
                ["entity_type"] = normEntityType,
                ["definition_swap_error"] = defError,
                ["whats_wrong_before"] = wwBefore,
                ["whats_wrong_after"] = wwAfter,
                ["whats_wrong_delta"] = wwAfter - wwBefore,
                ["rolled_back"] = false,
                ["message"] = $"Swapped entity[{entityIndex}] of mate '{spec.MateName}' to '{resolvedTargetLabel}' via atomic delete+AddMate5.",
            };
        }
        catch (Exception ex)
        {
            bool rolledBack = false;
            try
            {
                doc.ClearSelection2(true);
                if (deleted)
                {
                    int undoSteps = added ? 2 : 1;
                    doc.EditUndo2(undoSteps);
                    doc.EditRebuild3();
                    rolledBack = FindMateFeatureByName(doc, spec.MateName) is not null;
                }
            }
            catch { }

            return new()
            {
                ["status"] = "error",
                ["method"] = "atomic_delete_recreate_failed",
                ["mate_name"] = spec.MateName,
                ["definition_swap_error"] = defError,
                ["rolled_back"] = rolledBack,
                ["message"] = $"Atomic mate entity swap failed: {ex.Message} (rolled_back={rolledBack}).",
            };
        }
    }

    private static SavedMateSpec CaptureMateSpec(IFeature mateFeat, IMate2 mate, int entCount)
    {
        int mateType = 0, alignment = 0, widthOpt = 0;
        bool flipped = false, lockRot = false;
        double distM = 0, minDistM = 0, maxDistM = 0;
        double angRad = 0, minAngRad = 0, maxAngRad = 0;
        double gearNum = 1.0, gearDen = 1.0;

        try { mateType = mate.Type; } catch { }
        try { alignment = mate.Alignment; } catch { }
        try { flipped = mate.Flipped; } catch { }

        try
        {
            object? def = mateFeat.GetDefinition();
            if (def is IDistanceMateFeatureData dm)
            {
                distM = dm.Distance;
                minDistM = dm.MinimumDistance;
                maxDistM = dm.MaximumDistance;
                alignment = dm.MateAlignment;
                flipped = dm.FlipDimension;
            }
            else if (def is IAngleMateFeatureData am)
            {
                angRad = am.Angle;
                minAngRad = am.MinimumAngle;
                maxAngRad = am.MaximumAngle;
                alignment = am.MateAlignment;
                flipped = am.FlipDimension;
            }
            else if (def is IConcentricMateFeatureData cm)
            {
                alignment = cm.MateAlignment;
                lockRot = cm.LockRotation;
            }
            else if (def is IGearMateFeatureData gm)
            {
                gearNum = gm.GearRatioNumerator;
                gearDen = gm.GearRatioDenominator;
                flipped = gm.Reverse;
            }
            else if (def is IWidthMateFeatureData wm)
            {
                widthOpt = wm.ConstraintType;
                flipped = wm.FlipDimension;
            }
        }
        catch { }

        // Fallback to DisplayDimension for distance/angle when feature data didn't populate values.
        if (mateType == (int)swMateType_e.swMateDISTANCE && distM == 0)
        {
            try
            {
                if (mate.DisplayDimension?.GetDimension2(0) is IDimension dim
                    && dim.GetSystemValue3((int)swInConfigurationOpts_e.swThisConfiguration, null) is double[] vals
                    && vals.Length > 0)
                {
                    distM = vals[0];
                }
            }
            catch { }
        }
        else if (mateType == (int)swMateType_e.swMateANGLE && angRad == 0)
        {
            try
            {
                if (mate.DisplayDimension?.GetDimension2(0) is IDimension dim
                    && dim.GetSystemValue3((int)swInConfigurationOpts_e.swThisConfiguration, null) is double[] vals
                    && vals.Length > 0)
                {
                    angRad = vals[0];
                }
            }
            catch { }
        }

        var entities = new List<object>();
        for (int i = 0; i < entCount; i++)
        {
            try
            {
                if (mate.MateEntity(i) is IMateEntity2 me && me.Reference is object r)
                {
                    object safe = r;
                    if (r is IEntity ent)
                    {
                        try { safe = ent.GetSafeEntity() ?? r; } catch { safe = r; }
                    }
                    entities.Add(safe);
                }
            }
            catch { }
        }

        return new SavedMateSpec
        {
            MateName = mateFeat.Name ?? "",
            MateType = mateType,
            Alignment = alignment,
            Flipped = flipped,
            LockRotation = lockRot,
            DistM = distM,
            MinDistM = minDistM,
            MaxDistM = maxDistM,
            AngleRad = angRad,
            MinAngleRad = minAngRad,
            MaxAngleRad = maxAngRad,
            GearNum = gearNum,
            GearDen = gearDen,
            WidthOption = widthOpt,
            Entities = entities,
        };
    }

    private static bool TrySwapEntitiesToMate(object def, int entityIndex, object newEntityObj, out object[]? oldArr)
    {
        oldArr = null;
        object? raw = def switch
        {
            ICoincidentMateFeatureData d => d.EntitiesToMate,
            IConcentricMateFeatureData d => d.EntitiesToMate,
            IDistanceMateFeatureData d => d.EntitiesToMate,
            IAngleMateFeatureData d => d.EntitiesToMate,
            IParallelMateFeatureData d => d.EntitiesToMate,
            IPerpendicularMateFeatureData d => d.EntitiesToMate,
            ITangentMateFeatureData d => d.EntitiesToMate,
            ILockMateFeatureData d => d.EntitiesToMate,
            ISymmetricMateFeatureData d => d.EntitiesToMate,
            IGearMateFeatureData d => d.EntitiesToMate,
            IScrewMateFeatureData d => d.EntitiesToMate,
            _ => null,
        };

        if (raw is not object[] arr || entityIndex < 0 || entityIndex >= arr.Length)
            return false;

        oldArr = (object[])arr.Clone();
        var updated = (object[])arr.Clone();
        updated[entityIndex] = newEntityObj;
        return TrySetEntitiesToMate(def, updated);
    }

    private static bool TrySetEntitiesToMate(object def, object[] entities)
    {
        switch (def)
        {
            case ICoincidentMateFeatureData d: d.EntitiesToMate = entities; return true;
            case IConcentricMateFeatureData d: d.EntitiesToMate = entities; return true;
            case IDistanceMateFeatureData d: d.EntitiesToMate = entities; return true;
            case IAngleMateFeatureData d: d.EntitiesToMate = entities; return true;
            case IParallelMateFeatureData d: d.EntitiesToMate = entities; return true;
            case IPerpendicularMateFeatureData d: d.EntitiesToMate = entities; return true;
            case ITangentMateFeatureData d: d.EntitiesToMate = entities; return true;
            case ILockMateFeatureData d: d.EntitiesToMate = entities; return true;
            case ISymmetricMateFeatureData d: d.EntitiesToMate = entities; return true;
            case IGearMateFeatureData d: d.EntitiesToMate = entities; return true;
            case IScrewMateFeatureData d: d.EntitiesToMate = entities; return true;
            default: return false;
        }
    }

    private static HashSet<string> CollectMateFeatureNames(IModelDoc2 doc)
    {
        var names = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        IFeature? f = doc.FirstFeature() as IFeature;
        while (f is not null)
        {
            if (string.Equals(f.GetTypeName2(), "MateGroup", StringComparison.Ordinal))
            {
                IFeature? sub = f.GetFirstSubFeature() as IFeature;
                while (sub is not null)
                {
                    if (!string.IsNullOrEmpty(sub.Name)) names.Add(sub.Name);
                    sub = sub.GetNextSubFeature() as IFeature;
                }
            }
            f = f.GetNextFeature() as IFeature;
        }
        return names;
    }

    private static IFeature? FindNewlyAddedMateFeature(IModelDoc2 doc, HashSet<string> beforeNames)
    {
        IFeature? f = doc.FirstFeature() as IFeature;
        while (f is not null)
        {
            if (string.Equals(f.GetTypeName2(), "MateGroup", StringComparison.Ordinal))
            {
                IFeature? sub = f.GetFirstSubFeature() as IFeature;
                while (sub is not null)
                {
                    if (!string.IsNullOrEmpty(sub.Name) && !beforeNames.Contains(sub.Name))
                        return sub;
                    sub = sub.GetNextSubFeature() as IFeature;
                }
            }
            f = f.GetNextFeature() as IFeature;
        }
        return null;
    }

    // -------------------------------------------------------------------------
    // 5. Motion Sweep Capture
    // -------------------------------------------------------------------------

    private static Dictionary<string, object?> CaptureMotionSweepOnSta(
        ISldWorks swApp,
        IModelDoc2 doc,
        string driverName,
        double startVal,
        double endVal,
        int steps,
        string outputDir,
        bool isAngle,
        int widthPx,
        int heightPx)
    {
        _ = swApp;
        steps = Math.Clamp(steps, 2, 12);
        widthPx = Math.Clamp(widthPx, 320, 3840);
        heightPx = Math.Clamp(heightPx, 240, 2160);

        if (string.IsNullOrWhiteSpace(driverName))
            return new() { ["status"] = "blocked", ["message"] = "driver_name is required." };

        string outDir = string.IsNullOrWhiteSpace(outputDir)
            ? Path.Combine(Path.GetTempPath(), "swd_motion_sweep", DateTime.UtcNow.ToString("yyyyMMdd_HHmmss", CultureInfo.InvariantCulture))
            : Path.GetFullPath(outputDir);
        Directory.CreateDirectory(outDir);

        // Locate driver: 1) Global variable in EquationMgr, 2) Dimension via Parameter(), 3) Mate/Feature display dimension.
        IEquationMgr? eqMgr = null;
        int eqIndex = -1;
        string? origEquation = null;
        string eqUnitSuffix = "";
        IDimension? driverDim = null;
        double origDimSystemVal = 0.0;
        string driverKind;
        string resolvedDriverName = driverName.Trim();

        try
        {
            eqMgr = doc.GetEquationMgr();
            if (eqMgr is not null)
            {
                int eqCount = eqMgr.GetCount();
                string needle = driverName.Trim().Trim('"');
                for (int i = 0; i < eqCount; i++)
                {
                    if (!eqMgr.GlobalVariable[i]) continue;
                    string eq = eqMgr.Equation[i] ?? "";
                    int eqPos = eq.IndexOf('=');
                    if (eqPos <= 0) continue;
                    string lhs = eq[..eqPos].Trim().Trim('"');
                    if (string.Equals(lhs, needle, StringComparison.OrdinalIgnoreCase))
                    {
                        eqIndex = i;
                        origEquation = eq;
                        resolvedDriverName = lhs;
                        string rhs = eq[(eqPos + 1)..].Trim();
                        var unitMatch = Regex.Match(rhs, @"^[+-]?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?\s*(.*)$");
                        if (unitMatch.Success)
                            eqUnitSuffix = unitMatch.Groups[1].Value.Trim();
                        break;
                    }
                }
            }
        }
        catch { eqMgr = null; eqIndex = -1; }

        if (eqIndex >= 0)
        {
            driverKind = "global_variable";
        }
        else
        {
            try { driverDim = doc.Parameter(driverName.Trim()) as IDimension; } catch { }
            if (driverDim is null)
            {
                IFeature? feat = FindMateFeatureByName(doc, driverName.Trim()) ?? FindFeatureByNameSafe(doc, driverName.Trim());
                if (feat is not null)
                {
                    try
                    {
                        if (feat.GetFirstDisplayDimension() is IDisplayDimension dd)
                            driverDim = dd.GetDimension2(0);
                    }
                    catch { }
                    if (driverDim is null && feat.GetSpecificFeature2() is IMate2 m)
                    {
                        try { driverDim = m.DisplayDimension?.GetDimension2(0); } catch { }
                    }
                }
            }

            if (driverDim is null)
            {
                return new()
                {
                    ["status"] = "not_found",
                    ["driver_name"] = driverName,
                    ["message"] = $"Driving mate, dimension, or global variable '{driverName}' was not found.",
                };
            }

            driverKind = "dimension";
            try { resolvedDriverName = driverDim.FullName ?? driverDim.Name ?? driverName; } catch { }
            try
            {
                if (driverDim.GetSystemValue3((int)swInConfigurationOpts_e.swThisConfiguration, null) is double[] vals && vals.Length > 0)
                    origDimSystemVal = vals[0];
                else
                    return new() { ["status"] = "error", ["message"] = $"Could not read current value of dimension '{resolvedDriverName}'." };
            }
            catch (Exception ex)
            {
                return new() { ["status"] = "error", ["message"] = $"Failed to read current value of '{resolvedDriverName}': {ex.Message}" };
            }
        }

        var frames = new List<Dictionary<string, object?>>();
        int totalClashes = 0;
        int framesWithClashes = 0;
        bool restored = false;
        string? restoreError = null;
        string unit = isAngle ? "deg" : "mm";

        try
        {
            for (int i = 0; i < steps; i++)
            {
                double t = (double)i / (steps - 1);
                double val = startVal + (endVal - startVal) * t;

                if (driverKind == "global_variable" && eqMgr is not null)
                {
                    string numStr = val.ToString("G10", CultureInfo.InvariantCulture);
                    eqMgr.Equation[eqIndex] = $"\"{resolvedDriverName}\" = {numStr}{eqUnitSuffix}";
                    eqMgr.EvaluateAll();
                }
                else if (driverDim is not null)
                {
                    double sysVal = isAngle ? val * Math.PI / 180.0 : val * MmToM;
                    int setStatus = driverDim.SetSystemValue3(
                        sysVal,
                        (int)swSetValueInConfiguration_e.swSetValue_InThisConfiguration,
                        null);
                    if (setStatus != 0)
                    {
                        frames.Add(new()
                        {
                            ["frame_index"] = i,
                            ["value"] = Math.Round(val, 4),
                            ["unit"] = unit,
                            ["set_value_status"] = setStatus,
                            ["error"] = $"SetSystemValue3 returned status {setStatus}.",
                        });
                        continue;
                    }
                }

                bool rebuildOk = false;
                try { rebuildOk = doc.EditRebuild3(); } catch { }
                try { doc.GraphicsRedraw2(); } catch { }

                int clashCount = 0;
                var clashPairs = new List<Dictionary<string, object?>>();
                if (doc is IAssemblyDoc asm)
                {
                    (clashCount, clashPairs) = RunInterferenceCheckSafe(asm);
                    totalClashes += clashCount;
                    if (clashCount > 0) framesWithClashes++;
                }

                int wwCount = ReadWhatsWrong(doc.Extension).Count;
                string bmpPath = Path.Combine(outDir, $"sweep_{i:D2}.bmp");
                bool saved = false;
                try { saved = doc.SaveBMP(bmpPath, widthPx, heightPx) && File.Exists(bmpPath); } catch { }

                frames.Add(new()
                {
                    ["frame_index"] = i,
                    ["value"] = Math.Round(val, 4),
                    ["unit"] = unit,
                    ["rebuild_ok"] = rebuildOk,
                    ["interference_count"] = clashCount,
                    ["interferences"] = clashPairs,
                    ["whats_wrong_count"] = wwCount,
                    ["image_path"] = saved ? bmpPath : null,
                    ["saved"] = saved,
                });
            }
        }
        finally
        {
            try
            {
                if (driverKind == "global_variable" && eqMgr is not null && origEquation is not null)
                {
                    eqMgr.Equation[eqIndex] = origEquation;
                    eqMgr.EvaluateAll();
                }
                else if (driverDim is not null)
                {
                    driverDim.SetSystemValue3(
                        origDimSystemVal,
                        (int)swSetValueInConfiguration_e.swSetValue_InThisConfiguration,
                        null);
                }
                doc.EditRebuild3();
                doc.GraphicsRedraw2();
                restored = true;
            }
            catch (Exception ex)
            {
                restored = false;
                restoreError = ex.Message;
            }
        }

        double origDisplayVal = driverKind == "dimension"
            ? Math.Round(isAngle ? origDimSystemVal * (180.0 / Math.PI) : origDimSystemVal * 1000.0, 4)
            : double.NaN;

        var metadata = new Dictionary<string, object?>
        {
            ["status"] = restored ? "ok" : "warning",
            ["driver_name"] = resolvedDriverName,
            ["driver_kind"] = driverKind,
            ["eq_unit_suffix"] = driverKind == "global_variable" ? eqUnitSuffix : null,
            ["is_angle"] = isAngle,
            ["unit"] = unit,
            ["start_val"] = startVal,
            ["end_val"] = endVal,
            ["steps"] = steps,
            ["width_px"] = widthPx,
            ["height_px"] = heightPx,
            ["original_value"] = driverKind == "global_variable" ? origEquation : origDisplayVal,
            ["output_dir"] = outDir,
            ["frames_with_clashes"] = framesWithClashes,
            ["total_clash_events"] = totalClashes,
            ["passed"] = framesWithClashes == 0 && frames.All(f => f.GetValueOrDefault("saved") is true),
            ["restored"] = restored,
            ["restore_error"] = restoreError,
            ["frames"] = frames,
            ["message"] = $"Captured {frames.Count(f => f.GetValueOrDefault("saved") is true)}/{steps} sweep frame(s) for '{resolvedDriverName}' [{startVal}..{endVal} {unit}]; {framesWithClashes} frame(s) had clashes; restored={restored}.",
        };

        string metaPath = Path.Combine(outDir, "metadata.json");
        try
        {
            File.WriteAllText(metaPath, JsonSerializer.Serialize(metadata, new JsonSerializerOptions { WriteIndented = true }));
            metadata["metadata_path"] = metaPath;
        }
        catch (Exception ex)
        {
            metadata["metadata_write_error"] = ex.Message;
        }

        return metadata;
    }

    private static (int Count, List<Dictionary<string, object?>> Details) RunInterferenceCheckSafe(IAssemblyDoc asm)
    {
        var details = new List<Dictionary<string, object?>>();
        IInterferenceDetectionMgr? idm = null;
        try
        {
            idm = asm.InterferenceDetectionManager;
            idm.TreatCoincidenceAsInterference = false;
            idm.IncludeMultibodyPartInterferences = true;
            if (idm.GetInterferences() is object[] items)
            {
                foreach (object? obj in items)
                {
                    if (obj is not IInterference inf) continue;
                    var compNames = new List<string>();
                    double volMm3 = 0.0;
                    try { volMm3 = Math.Round(inf.Volume * 1e9, 4); } catch { }
                    try
                    {
                        if (inf.Components is object[] comps)
                        {
                            foreach (object? co in comps)
                            {
                                if (co is IComponent2 c && !string.IsNullOrEmpty(c.Name2))
                                    compNames.Add(c.Name2);
                            }
                        }
                    }
                    catch { }
                    details.Add(new()
                    {
                        ["components"] = compNames,
                        ["volume_mm3"] = volMm3,
                    });
                }
                return (items.Length, details);
            }
            return (0, details);
        }
        catch
        {
            return (0, details);
        }
        finally
        {
            try { idm?.Done(); } catch { }
        }
    }

    // -------------------------------------------------------------------------
    // Geometry & Math Helpers
    // -------------------------------------------------------------------------

    private static IBody2? CreateWorldBodyCopy(IBody2 localBody, IMathTransform? tf)
    {
        try
        {
            if (localBody.Copy() is not IBody2 copy)
                return null;
            if (tf is not null)
            {
                if (!copy.ApplyTransform((MathTransform)tf))
                    return null;
            }
            return copy;
        }
        catch
        {
            return null;
        }
    }

    private static IBody2[] GetComponentSolidBodies(IComponent2 comp)
    {
        try
        {
            object? raw = comp.GetBodies3((int)swBodyType_e.swSolidBody, out _);
            return ExtractSolidBodies(raw);
        }
        catch
        {
            return Array.Empty<IBody2>();
        }
    }

    private static IBody2[] ExtractSolidBodies(object? raw)
    {
        if (raw is not object[] arr) return Array.Empty<IBody2>();
        var list = new List<IBody2>(arr.Length);
        foreach (object? item in arr)
        {
            if (item is IBody2 b) list.Add(b);
        }
        return list.ToArray();
    }

    private static (string? EntityName, bool SafeEntityAvailable) TryGetEntityName(
        IModelDoc2 activeDoc,
        IModelDoc2? ownerDoc,
        object entityObj)
    {
        bool safeOk = false;
        object target = entityObj;
        try
        {
            if (entityObj is IEntity ent)
            {
                Entity? safe = ent.GetSafeEntity();
                if (safe is not null)
                {
                    safeOk = true;
                    target = safe;
                }
            }
        }
        catch { }

        string? name = null;
        try { name = activeDoc.GetEntityName(target); } catch { }
        if (string.IsNullOrWhiteSpace(name))
        {
            try { name = activeDoc.GetEntityName(entityObj); } catch { }
        }
        if (string.IsNullOrWhiteSpace(name) && ownerDoc is not null && !ReferenceEquals(ownerDoc, activeDoc))
        {
            try { name = ownerDoc.GetEntityName(target); } catch { }
            if (string.IsNullOrWhiteSpace(name))
            {
                try { name = ownerDoc.GetEntityName(entityObj); } catch { }
            }
            if (string.IsNullOrWhiteSpace(name) && ownerDoc is IPartDoc pd)
            {
                try { name = pd.GetEntityName(target); } catch { }
                if (string.IsNullOrWhiteSpace(name))
                {
                    try { name = pd.GetEntityName(entityObj); } catch { }
                }
            }
        }
        return (string.IsNullOrWhiteSpace(name) ? null : name, safeOk);
    }

    private static double[] GetFaceSamplePointM(
        IFace2 face,
        double[] fallbackLocalM,
        IMathTransform? bodyToWorld,
        IMathUtility? mathUtil)
    {
        double[] localPt = fallbackLocalM;
        try
        {
            if (face.GetClosestPointOn(fallbackLocalM[0], fallbackLocalM[1], fallbackLocalM[2]) is double[] cp && cp.Length >= 3)
                localPt = new[] { cp[0], cp[1], cp[2] };
        }
        catch { }

        if (ReferenceEquals(localPt, fallbackLocalM))
        {
            try
            {
                if (face.GetUVBounds() is double[] uv && uv.Length >= 4
                    && face.IGetSurface() is ISurface s
                    && s.Evaluate(0.5 * (uv[0] + uv[1]), 0.5 * (uv[2] + uv[3]), 0, 0) is double[] ev
                    && ev.Length >= 3)
                {
                    localPt = new[] { ev[0], ev[1], ev[2] };
                }
            }
            catch { }
        }

        return TransformPointM(localPt, bodyToWorld, mathUtil);
    }

    private static double EstimateCylinderHeightMm(
        IFace2 face,
        double[] originLocalM,
        double[] axisLocal,
        IMathTransform? bodyToWorld,
        IMathUtility? mathUtil)
    {
        double[] ax = NormalizeVec3(axisLocal);
        double minProj = double.PositiveInfinity;
        double maxProj = double.NegativeInfinity;

        try
        {
            if (face.GetEdges() is object[] edges)
            {
                foreach (object? eo in edges)
                {
                    if (eo is not IEdge edge) continue;
                    TryProjectVertex(edge.GetStartVertex(), originLocalM, ax, ref minProj, ref maxProj);
                    TryProjectVertex(edge.GetEndVertex(), originLocalM, ax, ref minProj, ref maxProj);

                    // Closed circular edges on cylinders have no distinct start/end span; sample circle center.
                    if (edge.GetCurve() is ICurve c && c.IsCircle() && c.CircleParams is double[] cp && cp.Length >= 3)
                    {
                        double proj = DotRel(cp[0], cp[1], cp[2], originLocalM, ax);
                        if (proj < minProj) minProj = proj;
                        if (proj > maxProj) maxProj = proj;
                    }
                }
            }
        }
        catch { }

        if (double.IsFinite(minProj) && double.IsFinite(maxProj) && (maxProj - minProj) > 1e-6)
            return (maxProj - minProj) * 1000.0;

        // Fallback: project the 8 corners of the face bounding box onto the axis.
        try
        {
            if (face.GetBox() is double[] fb && fb.Length >= 6)
            {
                minProj = double.PositiveInfinity;
                maxProj = double.NegativeInfinity;
                double[] axWorld = NormalizeVec3(TransformVector(axisLocal, bodyToWorld, mathUtil));
                double[] origWorld = TransformPointM(originLocalM, bodyToWorld, mathUtil);
                double[] wbMm = TransformBoxMm(fb, bodyToWorld, mathUtil);
                for (int ix = 0; ix < 2; ix++)
                    for (int iy = 0; iy < 2; iy++)
                        for (int iz = 0; iz < 2; iz++)
                        {
                            double px = wbMm[ix == 0 ? 0 : 3] * MmToM;
                            double py = wbMm[iy == 0 ? 1 : 4] * MmToM;
                            double pz = wbMm[iz == 0 ? 2 : 5] * MmToM;
                            double proj = DotRel(px, py, pz, origWorld, axWorld);
                            if (proj < minProj) minProj = proj;
                            if (proj > maxProj) maxProj = proj;
                        }
                if (double.IsFinite(minProj) && double.IsFinite(maxProj) && (maxProj - minProj) > 1e-6)
                    return (maxProj - minProj) * 1000.0;
            }
        }
        catch { }

        return 0.0;
    }

    private static void TryProjectVertex(object? vtxObj, double[] origin, double[] axis, ref double minP, ref double maxP)
    {
        if (vtxObj is not IVertex vtx) return;
        try
        {
            if (vtx.GetPoint() is double[] p && p.Length >= 3)
            {
                double proj = DotRel(p[0], p[1], p[2], origin, axis);
                if (proj < minP) minP = proj;
                if (proj > maxP) maxP = proj;
            }
        }
        catch { }
    }

    private static double DotRel(double px, double py, double pz, double[] origin, double[] axis)
        => ((px - origin[0]) * axis[0]) + ((py - origin[1]) * axis[1]) + ((pz - origin[2]) * axis[2]);

    private static double[] TransformPointM(double[] ptM, IMathTransform? tf, IMathUtility? mathUtil)
    {
        if (tf is null || mathUtil is null) return ptM;
        try
        {
            if (mathUtil.CreatePoint(ptM) is IMathPoint mp
                && mp.MultiplyTransform(tf) is IMathPoint res
                && res.ArrayData is double[] arr && arr.Length >= 3)
            {
                return new[] { arr[0], arr[1], arr[2] };
            }
        }
        catch { }
        return ptM;
    }

    private static double[] TransformVector(double[] vec, IMathTransform? tf, IMathUtility? mathUtil)
    {
        if (tf is null || mathUtil is null) return vec;
        try
        {
            if (mathUtil.CreateVector(vec) is IMathVector mv
                && mv.MultiplyTransform(tf) is IMathVector res
                && res.ArrayData is double[] arr && arr.Length >= 3)
            {
                return new[] { arr[0], arr[1], arr[2] };
            }
        }
        catch { }
        return vec;
    }

    private static double[]? ComputeTransformedBodyBoxMm(IBody2 body, IMathTransform? tf, IMathUtility? mathUtil)
    {
        try
        {
            if (body.GetBodyBox() is double[] bb && bb.Length >= 6)
                return TransformBoxMm(bb, tf, mathUtil);
        }
        catch { }
        return null;
    }

    private static double[] TransformBoxMm(double[] boxM, IMathTransform? tf, IMathUtility? mathUtil)
    {
        if (tf is null || mathUtil is null)
            return new[] { boxM[0] * 1000.0, boxM[1] * 1000.0, boxM[2] * 1000.0, boxM[3] * 1000.0, boxM[4] * 1000.0, boxM[5] * 1000.0 };

        double minX = double.PositiveInfinity, minY = double.PositiveInfinity, minZ = double.PositiveInfinity;
        double maxX = double.NegativeInfinity, maxY = double.NegativeInfinity, maxZ = double.NegativeInfinity;
        for (int ix = 0; ix < 2; ix++)
        {
            double x = boxM[ix == 0 ? 0 : 3];
            for (int iy = 0; iy < 2; iy++)
            {
                double y = boxM[iy == 0 ? 1 : 4];
                for (int iz = 0; iz < 2; iz++)
                {
                    double z = boxM[iz == 0 ? 2 : 5];
                    double[] p = TransformPointM(new[] { x, y, z }, tf, mathUtil);
                    if (p[0] < minX) minX = p[0];
                    if (p[1] < minY) minY = p[1];
                    if (p[2] < minZ) minZ = p[2];
                    if (p[0] > maxX) maxX = p[0];
                    if (p[1] > maxY) maxY = p[1];
                    if (p[2] > maxZ) maxZ = p[2];
                }
            }
        }
        return new[] { minX * 1000.0, minY * 1000.0, minZ * 1000.0, maxX * 1000.0, maxY * 1000.0, maxZ * 1000.0 };
    }

    private static void ExpandAabb(double[] aggMin, double[] aggMax, double[] box6)
    {
        if (box6[0] < aggMin[0]) aggMin[0] = box6[0];
        if (box6[1] < aggMin[1]) aggMin[1] = box6[1];
        if (box6[2] < aggMin[2]) aggMin[2] = box6[2];
        if (box6[3] > aggMax[0]) aggMax[0] = box6[3];
        if (box6[4] > aggMax[1]) aggMax[1] = box6[4];
        if (box6[5] > aggMax[2]) aggMax[2] = box6[5];
    }

    private static double ComputeAabbDistanceMm(double[] a, double[] b)
    {
        double dx = Math.Max(0.0, Math.Max(a[0] - b[3], b[0] - a[3]));
        double dy = Math.Max(0.0, Math.Max(a[1] - b[4], b[1] - a[4]));
        double dz = Math.Max(0.0, Math.Max(a[2] - b[5], b[2] - a[5]));
        return Math.Sqrt(dx * dx + dy * dy + dz * dz);
    }

    private static Dictionary<string, object?> FormatBboxDict(double[] boxMm) => new()
    {
        ["min_mm"] = RoundVec3(boxMm[0], boxMm[1], boxMm[2]),
        ["max_mm"] = RoundVec3(boxMm[3], boxMm[4], boxMm[5]),
        ["size_mm"] = RoundVec3(boxMm[3] - boxMm[0], boxMm[4] - boxMm[1], boxMm[5] - boxMm[2]),
    };

    private static double[] NormalizeVec3(double[] v)
    {
        double len = Math.Sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2]);
        if (len < 1e-12) return new[] { 0.0, 0.0, 0.0 };
        return new[] { v[0] / len, v[1] / len, v[2] / len };
    }

    private static double[] RoundVec3(double x, double y, double z, int digits = 4)
        => new[] { Math.Round(x, digits), Math.Round(y, digits), Math.Round(z, digits) };

    private static double ComputeTranslationDistMm(double[] a, double[] b)
    {
        double dx = (b[9] - a[9]) * 1000.0;
        double dy = (b[10] - a[10]) * 1000.0;
        double dz = (b[11] - a[11]) * 1000.0;
        return Math.Sqrt(dx * dx + dy * dy + dz * dz);
    }

    private static double[,] ComputeRelativeRotationMatrix(double[] origData, double[] afterData)
    {
        // SolidWorks stores 3x3 rotation row-major in indices 0..8; R_rel = R0^T * R1.
        var rel = new double[3, 3];
        for (int r = 0; r < 3; r++)
        {
            for (int c = 0; c < 3; c++)
            {
                rel[r, c] =
                    (origData[0 * 3 + r] * afterData[0 * 3 + c]) +
                    (origData[1 * 3 + r] * afterData[1 * 3 + c]) +
                    (origData[2 * 3 + r] * afterData[2 * 3 + c]);
            }
        }
        return rel;
    }

    private static double ComputeRotationAngleDeg(double[] origData, double[] afterData)
    {
        double[,] rel = ComputeRelativeRotationMatrix(origData, afterData);
        double trace = rel[0, 0] + rel[1, 1] + rel[2, 2];
        double cosTheta = Math.Clamp((trace - 1.0) * 0.5, -1.0, 1.0);
        return Math.Acos(cosTheta) * (180.0 / Math.PI);
    }

    private static double ComputeAxisRotationAngleDeg(double[] origData, double[] afterData, double[] axis)
    {
        double[,] rel = ComputeRelativeRotationMatrix(origData, afterData);
        double trace = rel[0, 0] + rel[1, 1] + rel[2, 2];
        double cosTheta = Math.Clamp((trace - 1.0) * 0.5, -1.0, 1.0);
        double rx = 0.5 * (rel[1, 2] - rel[2, 1]);
        double ry = 0.5 * (rel[2, 0] - rel[0, 2]);
        double rz = 0.5 * (rel[0, 1] - rel[1, 0]);
        double sinComp = (rx * axis[0]) + (ry * axis[1]) + (rz * axis[2]);
        return Math.Atan2(sinComp, cosTheta) * (180.0 / Math.PI);
    }
}
