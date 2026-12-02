"""Structured, searchable catalog of 50+ SolidWorks actions across 8 workbenches."""

import re
from typing import Any, Literal

from pydantic import BaseModel, Field

WorkbenchName = Literal[
    "document",
    "sketch_2d_3d",
    "solid_features",
    "surface_and_ref",
    "equations_parametric",
    "sheet_metal",
    "assembly_mates",
    "visual_and_analysis",
]

ALL_WORKBENCHES: tuple[WorkbenchName, ...] = (
    "document",
    "sketch_2d_3d",
    "solid_features",
    "surface_and_ref",
    "equations_parametric",
    "sheet_metal",
    "assembly_mates",
    "visual_and_analysis",
)

_TOKEN_RE = re.compile(r"[a-z0-9_]+")


class SolidWorksActionSpec(BaseModel):
    """Schema & pitfall metadata for a single live SolidWorks automation action."""

    name: str
    workbench: WorkbenchName
    summary: str
    params_schema: dict[str, Any]
    units: str
    example: dict[str, Any]
    pitfalls: list[str] = Field(default_factory=list)


class DiscoveryResult(BaseModel):
    """Compact dynamic action discovery response for low-token MCP usage."""

    query: str
    workbench: WorkbenchName | None = None
    total_catalog_actions: int
    available_workbenches: list[str]
    matches: list[SolidWorksActionSpec] = Field(default_factory=list)


def _act(
    name: str,
    workbench: WorkbenchName,
    summary: str,
    params_schema: dict[str, Any],
    units: str,
    example: dict[str, Any],
    pitfalls: list[str],
) -> SolidWorksActionSpec:
    return SolidWorksActionSpec(
        name=name,
        workbench=workbench,
        summary=summary,
        params_schema=params_schema,
        units=units,
        example=example,
        pitfalls=pitfalls,
    )


SOLIDWORKS_ACTION_CATALOG: tuple[SolidWorksActionSpec, ...] = (
    # --- 1. document ---
    _act(
        "launch_solidworks",
        "document",
        "Attach to an existing visible SolidWorks window (reusing 1 window, failing closed if >1 open) or launch SLDWORKS.exe visibly and bind via ROT.",
        {
            "timeout_sec": {"type": "integer", "required": False, "default": 60},
            "executable_path": {"type": "string", "required": False},
        },
        "seconds",
        {"action": "launch_solidworks", "params": {"timeout_sec": 60}},
        ["Fails closed with multiple_windows=true if >1 SolidWorks windows are open without target_pid; reuses single open window without reopening."],
    ),
    _act(
        "new_part",
        "document",
        "Create a new SolidWorks Part document using default or explicit .prtdot template.",
        {"template_path": {"type": "string", "required": False}},
        "N/A",
        {"action": "new_part", "params": {}},
        ["Reads template index 8 (swDefaultTemplatePart); fails closed if no template found."],
    ),
    _act(
        "new_assembly",
        "document",
        "Create a new SolidWorks Assembly document using default or explicit .asmdot template.",
        {"template_path": {"type": "string", "required": False}},
        "N/A",
        {"action": "new_assembly", "params": {}},
        ["Reads template index 9 (swDefaultTemplateAssembly)."],
    ),
    _act(
        "open_doc",
        "document",
        "Open an existing .SLDPRT, .SLDASM, or .SLDDRW file via OpenDoc6.",
        {
            "path": {"type": "string", "required": True},
            "doc_type": {"type": "integer", "required": False, "default": 1},
            "silent": {"type": "boolean", "required": False, "default": True},
        },
        "N/A",
        {"action": "open_doc", "params": {"path": "D:\\CAD\\Bracket.SLDPRT"}},
        ["Infer doc_type from .sldprt (1), .sldasm (2), .slddrw (3); never pass missing paths."],
    ),
    _act(
        "save_doc",
        "document",
        "Save active SolidWorks document (or SaveAs3 to new path).",
        {"path": {"type": "string", "required": False}},
        "N/A",
        {"action": "save_doc", "params": {"path": "D:\\CAD\\Bracket_v2.SLDPRT"}},
        ["Requires ActiveDoc; if unsaved and path omitted, SolidWorks Save3 may prompt."],
    ),
    _act(
        "close_doc",
        "document",
        "Close a named document or the active SolidWorks document cleanly via CloseDoc.",
        {"name": {"type": "string", "required": False}},
        "N/A",
        {"action": "close_doc", "params": {"name": "Link1_Ground.SLDPRT"}},
        ["Omit name to close ActiveDoc; save beforehand to avoid losing edits."],
    ),
    _act(
        "list_open_docs",
        "document",
        "List all open SolidWorks document tabs via ISldWorks.GetDocuments (title, path, doc_type, visible).",
        {},
        "N/A",
        {"action": "list_open_docs", "params": {}},
        ["Works even when no single ActiveDoc is focused; useful before bulk scratch cleanup."],
    ),
    _act(
        "close_all_scratch_docs",
        "document",
        "Close open scratch SolidWorks tabs cleanly while preserving optional keep_titles (e.g. ['FourBar_CrankRocker']).",
        {
            "keep_titles": {"type": "array", "required": False, "default": []},
            "unsaved_only": {"type": "boolean", "required": False, "default": True},
        },
        "N/A",
        {"action": "close_all_scratch_docs", "params": {"keep_titles": ["FourBar_CrankRocker"], "unsaved_only": False}},
        ["Defaults unsaved_only=True when keep_titles is omitted; pass keep_titles + unsaved_only=False to close all non-matching tabs."],
    ),
    _act(
        "export_step",
        "document",
        "Export active document to STEP AP214/AP242 while restoring swStepAP preference.",
        {
            "output_path": {"type": "string", "required": True},
            "step_ap": {"type": "integer", "required": False, "default": 214},
        },
        "N/A",
        {"action": "export_step", "params": {"output_path": "D:\\CAD\\out.step", "step_ap": 214}},
        ["Restores global swStepAP integer preference 203 in finally block."],
    ),
    _act(
        "import_step_component",
        "document",
        "Load a 3rd-party STEP file cleanly via swApp.LoadFile4 and optionally save it as .SLDPRT for assembly insertion.",
        {
            "step_path": {"type": "string", "required": True},
            "save_sldprt_path": {"type": "string", "required": False},
        },
        "N/A",
        {
            "action": "import_step_component",
            "params": {
                "step_path": "D:\\CAD\\hardware\\M5_SHCS.step",
                "save_sldprt_path": "D:\\CAD\\hardware\\M5_SHCS.SLDPRT",
            },
        },
        [
            "Works for COTS hardware STEP models (McMaster bolts, bearings, jacks) before insert_component + add_mate_by_entity_name.",
            "Pass save_sldprt_path to persist native .SLDPRT for fast assembly reuse; close_doc afterwards if batch importing.",
        ],
    ),
    _act(
        "rebuild",
        "document",
        "Force-rebuild active model (ForceRebuild3) and inspect GetWhatsWrong items.",
        {"top_only": {"type": "boolean", "required": False, "default": False}},
        "N/A",
        {"action": "rebuild", "params": {"top_only": False}},
        ["ForceRebuild3(True) re-tessellates B-Rep edges but clears live UI selection."],
    ),
    # --- 2. sketch_2d_3d (11) ---
    _act(
        "start_sketch",
        "sketch_2d_3d",
        "Select datum plane/face and enter 2D or 3D sketch mode with AddToDB=True.",
        {
            "plane_name": {"type": "string", "required": False, "default": "Front Plane"},
            "is_3d": {"type": "boolean", "required": False, "default": False},
        },
        "N/A",
        {"action": "start_sketch", "params": {"plane_name": "Top Plane"}},
        ["Always enable SketchManager.AddToDB=True for coordinate fidelity; non-English templates may rename planes."],
    ),
    _act(
        "sketch_rectangle",
        "sketch_2d_3d",
        "Create corner or center rectangle in active sketch with AddToDB=True.",
        {
            "x1_mm": {"type": "number", "required": True},
            "y1_mm": {"type": "number", "required": True},
            "x2_mm": {"type": "number", "required": True},
            "y2_mm": {"type": "number", "required": True},
            "centered": {"type": "boolean", "required": False, "default": False},
        },
        "mm (auto-converted to m for COM)",
        {"action": "sketch_rectangle", "params": {"x1_mm": 0, "y1_mm": 0, "x2_mm": 40, "y2_mm": 25, "centered": True}},
        ["All coordinates are converted mm -> m (/1000.0); AddToDB=True prevents snap drift."],
    ),
    _act(
        "sketch_circle",
        "sketch_2d_3d",
        "Create a circle by center and radius (or diameter) in active sketch.",
        {
            "cx_mm": {"type": "number", "required": True},
            "cy_mm": {"type": "number", "required": True},
            "radius_mm": {"type": "number", "required": False},
            "diameter_mm": {"type": "number", "required": False},
        },
        "mm (auto-converted to m for COM)",
        {"action": "sketch_circle", "params": {"cx_mm": 0, "cy_mm": 0, "diameter_mm": 22.0}},
        ["Supply either radius_mm or diameter_mm; AddToDB=True enforced."],
    ),
    _act(
        "sketch_line",
        "sketch_2d_3d",
        "Create a 2D or 3D line segment between two points.",
        {
            "x1_mm": {"type": "number", "required": True},
            "y1_mm": {"type": "number", "required": True},
            "z1_mm": {"type": "number", "required": False, "default": 0.0},
            "x2_mm": {"type": "number", "required": True},
            "y2_mm": {"type": "number", "required": True},
            "z2_mm": {"type": "number", "required": False, "default": 0.0},
        },
        "mm (auto-converted to m for COM)",
        {"action": "sketch_line", "params": {"x1_mm": 0, "y1_mm": 0, "x2_mm": 50, "y2_mm": 0}},
        ["Zero-length lines fail silently; verify endpoints differ."],
    ),
    _act(
        "sketch_arc",
        "sketch_2d_3d",
        "Create a center-start-end arc in the active sketch.",
        {
            "cx_mm": {"type": "number", "required": True},
            "cy_mm": {"type": "number", "required": True},
            "x1_mm": {"type": "number", "required": True},
            "y1_mm": {"type": "number", "required": True},
            "x2_mm": {"type": "number", "required": True},
            "y2_mm": {"type": "number", "required": True},
            "direction": {"type": "integer", "required": False, "default": 1},
        },
        "mm (auto-converted to m for COM)",
        {"action": "sketch_arc", "params": {"cx_mm": 0, "cy_mm": 0, "x1_mm": 10, "y1_mm": 0, "x2_mm": 0, "y2_mm": 10}},
        ["direction=1 for CCW, -1 for CW."],
    ),
    _act(
        "sketch_spline",
        "sketch_2d_3d",
        "Create a smooth spline through a list of (x, y, z) points in mm.",
        {"points_mm": {"type": "array", "required": True}},
        "mm (auto-converted to m for COM)",
        {"action": "sketch_spline", "params": {"points_mm": [[0, 0, 0], [15, 8, 0], [30, 0, 0]]}},
        ["Requires at least 2 distinct points; wrap flat point list in VT_ARRAY|VT_R8 if needed."],
    ),
    _act(
        "sketch_centerline",
        "sketch_2d_3d",
        "Create a construction centerline between two points for revolve axes or symmetry.",
        {
            "x1_mm": {"type": "number", "required": True},
            "y1_mm": {"type": "number", "required": True},
            "x2_mm": {"type": "number", "required": True},
            "y2_mm": {"type": "number", "required": True},
        },
        "mm (auto-converted to m for COM)",
        {"action": "sketch_centerline", "params": {"x1_mm": 0, "y1_mm": -20, "x2_mm": 0, "y2_mm": 40}},
        ["Required as axis of revolution before calling revolve_boss or revolve_cut."],
    ),
    _act(
        "sketch_slot",
        "sketch_2d_3d",
        "Create a straight slot (CreateSketchSlot) defined by two center points and width.",
        {
            "x1_mm": {"type": "number", "required": True},
            "y1_mm": {"type": "number", "required": True},
            "x2_mm": {"type": "number", "required": True},
            "y2_mm": {"type": "number", "required": True},
            "width_mm": {"type": "number", "required": True},
        },
        "mm (auto-converted to m for COM)",
        {"action": "sketch_slot", "params": {"x1_mm": 0, "y1_mm": 0, "x2_mm": 15, "y2_mm": 0, "width_mm": 6.6}},
        ["Use slots instead of round holes when eliminating redundant mate overconstraints."],
    ),
    _act(
        "sketch_defined_link",
        "sketch_2d_3d",
        "Create a fully constrained (GetConstrainedStatus == 3) rounded-end link with two pin holes, geometric constraints, and driving dimensions.",
        {
            "L_mm": {"type": "number", "required": True},
            "W_mm": {"type": "number", "required": False, "default": 16.0},
            "hole_dia_mm": {"type": "number", "required": False, "default": 8.0},
        },
        "mm (auto-converted to m for COM)",
        {"action": "sketch_defined_link", "params": {"L_mm": 120.0, "W_mm": 16.0, "hole_dia_mm": 8.0}},
        ["Sketch on Front Plane so pin 1 lies at Origin (0,0) and pin 2 at (L_mm,0) along +X; verify constrained_status == 3."],
    ),
    _act(
        "sketch_defined_circle",
        "sketch_2d_3d",
        "Create a fully constrained (GetConstrainedStatus == 3) circle or concentric ring centered at Origin with driving diameter dimension(s).",
        {
            "diameter_mm": {"type": "number", "required": True},
            "inner_diameter_mm": {"type": "number", "required": False},
            "plane_name": {"type": "string", "required": False, "default": "Top Plane"},
            "auto_sketch": {"type": "boolean", "required": False, "default": True},
        },
        "mm (auto-converted to m for COM)",
        {"action": "sketch_defined_circle", "params": {"diameter_mm": 64.0, "inner_diameter_mm": 16.0, "plane_name": "Top Plane"}},
        ["Disables AddToDB before applying sgCOINCIDENT + diameter dims; verify constrained_status == 3."],
    ),
    _act(
        "sketch_defined_rectangle",
        "sketch_2d_3d",
        "Create a fully constrained (GetConstrainedStatus == 3) rectangle with width_mm, height_mm, centered anchoring, and driving dimensions.",
        {
            "width_mm": {"type": "number", "required": True},
            "height_mm": {"type": "number", "required": True},
            "centered": {"type": "boolean", "required": False, "default": True},
            "plane_name": {"type": "string", "required": False, "default": "Front Plane"},
            "auto_sketch": {"type": "boolean", "required": False, "default": True},
        },
        "mm (auto-converted to m for COM)",
        {"action": "sketch_defined_rectangle", "params": {"width_mm": 80.0, "height_mm": 50.0, "centered": True}},
        ["Enforces Horizontal/Vertical + Origin center/corner anchoring before AddDrivingDimension."],
    ),
    _act(
        "sketch_defined_polygon",
        "sketch_2d_3d",
        "Create a fully constrained (GetConstrainedStatus == 3) regular N-sided polygon anchored at Origin by inscribed diameter.",
        {
            "sides": {"type": "integer", "required": False, "default": 6},
            "inscribed_dia_mm": {"type": "number", "required": True},
            "plane_name": {"type": "string", "required": False, "default": "Front Plane"},
            "auto_sketch": {"type": "boolean", "required": False, "default": True},
        },
        "mm (auto-converted to m for COM)",
        {"action": "sketch_defined_polygon", "params": {"sides": 6, "inscribed_dia_mm": 24.0}},
        ["Anchors inscribed construction circle center to Origin and locks edge orientation vertically."],
    ),
    _act(
        "sketch_defined_profile",
        "sketch_2d_3d",
        "Create a fully constrained (GetConstrainedStatus == 3) closed 2D [x_mm, y_mm] polyline with optional revolve_axis_x_mm centerline and auto driving dims.",
        {
            "points_mm": {"type": "array", "required": True},
            "revolve_axis_x_mm": {"type": "number", "required": False},
            "plane_name": {"type": "string", "required": False, "default": "Front Plane"},
            "auto_sketch": {"type": "boolean", "required": False, "default": True},
        },
        "mm (auto-converted to m for COM)",
        {"action": "sketch_defined_profile", "params": {"points_mm": [[10, 0], [32, 0], [32, 12], [20, 12], [20, 60], [10, 60]], "revolve_axis_x_mm": 0.0}},
        ["Auto-adds H/V constraints, DX/DY construction legs for tapered segments, and Origin anchor without overconstraining."],
    ),
    _act(
        "select_by_id",
        "sketch_2d_3d",
        "Select a named SolidWorks entity (PLANE, BODYFEATURE, SKETCH, AXIS, EXTSKETCHPOINT) via SelectByID2.",
        {
            "name": {"type": "string", "required": False, "default": ""},
            "type": {"type": "string", "required": True},
            "x_mm": {"type": "number", "required": False, "default": 0.0},
            "y_mm": {"type": "number", "required": False, "default": 0.0},
            "z_mm": {"type": "number", "required": False, "default": 0.0},
            "append": {"type": "boolean", "required": False, "default": False},
            "mark": {"type": "integer", "required": False, "default": 0},
        },
        "mm (auto-converted to m for COM)",
        {"action": "select_by_id", "params": {"name": "Top Plane", "type": "PLANE", "mark": 2}},
        ["Exact SolidWorks type string required (e.g. PLANE, BODYFEATURE, EXTSKETCHPOINT, SKETCH, AXIS)."],
    ),
    _act(
        "select_by_ray",
        "sketch_2d_3d",
        "Pick a 3D face, edge, or vertex by ray cast (SelectByRay) for fillet, chamfer, shell, patterns, or mates.",
        {
            "origin_mm": {"type": "array", "required": True},
            "dir": {"type": "array", "required": True},
            "ray_radius_mm": {"type": "number", "required": False, "default": 2.0},
            "type_wanted": {"type": "integer", "required": False, "default": 2},
            "append": {"type": "boolean", "required": False, "default": False},
            "mark": {"type": "integer", "required": False, "default": 0},
        },
        "mm (auto-converted to m for COM)",
        {"action": "select_by_ray", "params": {"origin_mm": [0, 30, 0], "dir": [0, -1, 0], "type_wanted": 2, "mark": 1}},
        ["type_wanted: 1=EDGE, 2=FACE, 3=VERTEX."],
    ),
    _act(
        "add_sketch_relation",
        "sketch_2d_3d",
        "Add a geometric relation (e.g., sgHORIZONTAL2D, sgCOINCIDENT, sgCONCENTRIC) to selected entities.",
        {"relation_type": {"type": "string", "required": True}},
        "N/A",
        {"action": "add_sketch_relation", "params": {"relation_type": "sgHORIZONTAL2D"}},
        ["Select target sketch entities before calling SketchAddConstraints."],
    ),
    _act(
        "add_dimension",
        "sketch_2d_3d",
        "Place and optionally set a driving dimension on selected sketch entity.",
        {
            "value_mm": {"type": "number", "required": True},
            "x_mm": {"type": "number", "required": False, "default": 10.0},
            "y_mm": {"type": "number", "required": False, "default": 10.0},
        },
        "mm (auto-converted to m for COM)",
        {"action": "add_dimension", "params": {"value_mm": 25.0, "x_mm": 12.0, "y_mm": 18.0}},
        ["Avoid overdefining an already constrained sketch; check GetConstrainedStatus."],
    ),
    _act(
        "exit_sketch",
        "sketch_2d_3d",
        "Close active sketch cleanly via InsertSketch(True) and restore AddToDB.",
        {},
        "N/A",
        {"action": "exit_sketch", "params": {}},
        ["Must exit sketch before feature operations or ClearSelection2 if switching planes."],
    ),
    # --- 3. solid_features (13) ---
    _act(
        "extrude_boss",
        "solid_features",
        "Extrude active/selected sketch into a solid boss (FeatureExtrusion2) with optional draft_deg and draft_outward.",
        {
            "depth_mm": {"type": "number", "required": True},
            "mid_plane": {"type": "boolean", "required": False, "default": False},
            "flip": {"type": "boolean", "required": False, "default": False},
            "merge": {"type": "boolean", "required": False, "default": True},
            "draft_deg": {"type": "number", "required": False, "default": 0.0},
            "draft_outward": {"type": "boolean", "required": False, "default": False},
        },
        "mm -> m, deg -> rad",
        {"action": "extrude_boss", "params": {"depth_mm": 12.0, "mid_plane": False, "draft_deg": 0.0, "draft_outward": False}},
        ["Empty or open sketch returns generic error code 1; verify closed contour first."],
    ),
    _act(
        "extrude_cut",
        "solid_features",
        "Cut solid material using active/selected sketch (FeatureCut4).",
        {
            "depth_mm": {"type": "number", "required": False, "default": 10.0},
            "through_all": {"type": "boolean", "required": False, "default": False},
            "flip": {"type": "boolean", "required": False, "default": False},
            "draft_deg": {"type": "number", "required": False, "default": 0.0},
        },
        "mm -> m, deg -> rad",
        {"action": "extrude_cut", "params": {"depth_mm": 8.0, "through_all": True}},
        ["Cut failing to intersect existing body triggers GetWhatsWrong error; rollback catches it."],
    ),
    _act(
        "revolve_boss",
        "solid_features",
        "Revolve active/selected profile around centerline (FeatureRevolve2).",
        {
            "angle_deg": {"type": "number", "required": False, "default": 360.0},
            "merge": {"type": "boolean", "required": False, "default": True},
        },
        "deg (auto-converted to rad for COM)",
        {"action": "revolve_boss", "params": {"angle_deg": 360.0}},
        ["Requires a construction centerline in the sketch; avoid self-intersecting profiles across axis."],
    ),
    _act(
        "revolve_cut",
        "solid_features",
        "Revolve-cut material around sketch centerline (FeatureRevolve2 cut=True).",
        {"angle_deg": {"type": "number", "required": False, "default": 360.0}},
        "deg (auto-converted to rad for COM)",
        {"action": "revolve_cut", "params": {"angle_deg": 360.0}},
        ["Ideal for shaft grooves, O-ring seats, and bearing bores."],
    ),
    _act(
        "fillet",
        "solid_features",
        "Apply constant-radius silent fillet to selected edges/faces or ray-picked target (IFeatureManager.FeatureFillet3).",
        {
            "radius_mm": {"type": "number", "required": True},
            "propagate_tangent": {"type": "boolean", "required": False, "default": True},
            "ray_origin_mm": {"type": "array", "required": False},
            "ray_dir": {"type": "array", "required": False},
            "type_wanted": {"type": "integer", "required": False, "default": 2},
        },
        "mm (auto-converted to m for COM)",
        {"action": "fillet", "params": {"radius_mm": 3.0, "ray_origin_mm": [40, 30, 0], "ray_dir": [0, -1, 0], "type_wanted": 2}},
        ["Use IFeatureManager.FeatureFillet3 (never deprecated FeatureFillet2); verify via GetWhatsWrong."],
    ),
    _act(
        "chamfer",
        "solid_features",
        "Apply edge/face chamfer via InsertFeatureChamfer with distance_mm (or width_mm), angle_deg, and optional ray selection.",
        {
            "distance_mm": {"type": "number", "required": False},
            "width_mm": {"type": "number", "required": False},
            "angle_deg": {"type": "number", "required": False, "default": 45.0},
            "ray_origin_mm": {"type": "array", "required": False},
            "ray_dir": {"type": "array", "required": False},
            "type_wanted": {"type": "integer", "required": False, "default": 2},
        },
        "mm -> m, deg -> rad",
        {"action": "chamfer", "params": {"distance_mm": 1.0, "angle_deg": 45.0}},
        ["FeatureChamferType silently builds 0 mm^3 on SW 2026; always use InsertFeatureChamfer."],
    ),
    _act(
        "shell",
        "solid_features",
        "Hollow solid body with uniform wall thickness (InsertFeatureShell) and optional ray-picked open_face_rays.",
        {
            "thickness_mm": {"type": "number", "required": True},
            "outward": {"type": "boolean", "required": False, "default": False},
            "open_face_rays": {"type": "array", "required": False},
        },
        "mm (auto-converted to m for COM)",
        {"action": "shell", "params": {"thickness_mm": 2.5, "outward": False, "open_face_rays": [{"origin_mm": [0, -20, 0], "dir": [0, 1, 0]}]}},
        ["Keep thickness <= minimum external fillet radius to avoid self-intersecting offsets."],
    ),
    _act(
        "draft",
        "solid_features",
        "Apply mold draft angle to selected faces relative to neutral plane (InsertDraft2).",
        {
            "angle_deg": {"type": "number", "required": True},
            "outward": {"type": "boolean", "required": False, "default": False},
        },
        "deg (auto-converted to rad for COM)",
        {"action": "draft", "params": {"angle_deg": 2.0}},
        ["Select neutral plane (Mark=1) and faces to draft (Mark=2) before invoking."],
    ),
    _act(
        "rib",
        "solid_features",
        "Extrude structural stiffening rib from open sketch line (InsertRib).",
        {
            "thickness_mm": {"type": "number", "required": True},
            "draft_deg": {"type": "number", "required": False, "default": 0.0},
        },
        "mm -> m, deg -> rad",
        {"action": "rib", "params": {"thickness_mm": 3.0}},
        ["For injection molding keep rib thickness 50-60% of adjacent nominal wall."],
    ),
    _act(
        "hole_wizard",
        "solid_features",
        "Insert standardized ISO/DIN Hole Wizard feature (HoleWizard5) for M3/M4/M5/M6 counterbore, countersink, drill, or tapped holes.",
        {
            "hole_type": {"type": "string", "required": False, "default": "counterbore"},
            "standard": {"type": "integer", "required": False, "default": 8},
            "fastener_type": {"type": "integer", "required": False},
            "size": {"type": "string", "required": False, "default": "M4"},
            "depth_mm": {"type": "number", "required": False, "default": 12.0},
            "through_all": {"type": "boolean", "required": False, "default": False},
            "diameter_mm": {"type": "number", "required": False},
            "face_ray": {"type": "object", "required": False},
        },
        "mm (auto-converted to m for COM)",
        {"action": "hole_wizard", "params": {"hole_type": "counterbore", "size": "M4", "through_all": True}},
        ["Supports hole_type 'counterbore', 'tap'/'tapped', 'countersink', or 'drill'/'hole'; select placement face or supply face_ray."],
    ),
    _act(
        "create_thread",
        "solid_features",
        "Create a cosmetic or physical helical thread (InsertCosmeticThread3 / FeatureThread) on a ray-selected cylindrical edge/face.",
        {
            "diameter_mm": {"type": "number", "required": True},
            "pitch_mm": {"type": "number", "required": False, "default": 1.0},
            "length_mm": {"type": "number", "required": False, "default": 12.0},
            "mode": {"type": "string", "required": False, "default": "cosmetic"},
            "size": {"type": "string", "required": False},
            "callout": {"type": "string", "required": False},
            "standard": {"type": "integer", "required": False, "default": 8},
            "edge_ray": {"type": "object", "required": False},
            "ray_origin_mm": {"type": "array", "required": False},
            "ray_dir": {"type": "array", "required": False},
            "ray_radius_mm": {"type": "number", "required": False, "default": 2.5},
        },
        "mm (auto-converted to m for COM)",
        {
            "action": "create_thread",
            "params": {
                "diameter_mm": 6.0,
                "pitch_mm": 1.0,
                "length_mm": 12.0,
                "mode": "cosmetic",
                "edge_ray": {"origin_mm": [3.0, 0.0, 5.0], "dir": [0.0, 0.0, -1.0]},
            },
        },
        ["Select circular edge via edge_ray/ray_origin_mm before invoking; mode='cosmetic' uses InsertCosmeticThread3 and mode='physical' uses CreateDefinition(swFmSweepThread)."],
    ),
    _act(
        "linear_pattern",
        "solid_features",
        "Pattern selected feature along 1 or 2 linear directions (FeatureLinearPattern4).",
        {
            "count_1": {"type": "integer", "required": True},
            "spacing_1_mm": {"type": "number", "required": True},
            "count_2": {"type": "integer", "required": False, "default": 1},
            "spacing_2_mm": {"type": "number", "required": False, "default": 0.0},
            "flip_dir_1": {"type": "boolean", "required": False, "default": False},
            "flip_dir_2": {"type": "boolean", "required": False, "default": False},
            "dir1_ray": {"type": "object", "required": False},
            "dir2_ray": {"type": "object", "required": False},
            "feature_name": {"type": "string", "required": False},
        },
        "mm (auto-converted to m for COM)",
        {"action": "linear_pattern", "params": {"count_1": 4, "spacing_1_mm": 20.0, "feature_name": "Cut-Extrude1"}},
        ["Select direction edge (Mark=1) and feature (Mark=4) or supply dir1_ray + feature_name."],
    ),
    _act(
        "circular_pattern",
        "solid_features",
        "Pattern selected feature around axis/cylindrical face (FeatureCircularPattern4).",
        {
            "count": {"type": "integer", "required": True},
            "total_angle_deg": {"type": "number", "required": False, "default": 360.0},
            "equal_spacing": {"type": "boolean", "required": False, "default": True},
            "flip_dir": {"type": "boolean", "required": False, "default": False},
            "axis_name": {"type": "string", "required": False},
            "axis_ray": {"type": "object", "required": False},
            "feature_name": {"type": "string", "required": False},
        },
        "deg (auto-converted to rad for COM)",
        {"action": "circular_pattern", "params": {"count": 6, "total_angle_deg": 360.0, "axis_name": "Axis1", "feature_name": "CBORE1"}},
        ["Select axis/cylinder (Mark=1) and feature (Mark=4), or pass axis_name/axis_ray + feature_name."],
    ),
    _act(
        "mirror_feature",
        "solid_features",
        "Mirror selected features or solid body across a datum plane (InsertMirrorFeature2).",
        {
            "plane_name": {"type": "string", "required": False},
            "feature_name": {"type": "string", "required": False},
            "mirror_body": {"type": "boolean", "required": False, "default": False},
            "merge": {"type": "boolean", "required": False, "default": True},
        },
        "N/A",
        {"action": "mirror_feature", "params": {"plane_name": "Right Plane", "feature_name": "Boss-Extrude1", "merge": True}},
        ["Select mirror plane (Mark=2) and features (Mark=1) or bodies (Mark=256)."],
    ),
    # --- 4. surface_and_ref (5) ---
    _act(
        "sweep_boss",
        "surface_and_ref",
        "Sweep closed profile along path curve or circular profile (InsertProtrusionSwept4).",
        {
            "profile_name": {"type": "string", "required": False},
            "path_name": {"type": "string", "required": False},
            "merge": {"type": "boolean", "required": False, "default": True},
            "circular_profile": {"type": "boolean", "required": False, "default": False},
            "circular_profile_dia_mm": {"type": "number", "required": False, "default": 0.0},
        },
        "mm (auto-converted to m for COM)",
        {"action": "sweep_boss", "params": {"profile_name": "Sketch1", "path_name": "Sketch2", "merge": True}},
        ["Profile (Mark=1) must pierce path (Mark=4); tight bend radii < profile radius self-intersect."],
    ),
    _act(
        "loft_boss",
        "surface_and_ref",
        "Loft solid between ordered sketch profiles (InsertProtrusionBlend2).",
        {
            "profile_names": {"type": "array", "required": False},
            "closed": {"type": "boolean", "required": False, "default": False},
            "merge": {"type": "boolean", "required": False, "default": True},
        },
        "N/A",
        {"action": "loft_boss", "params": {"profile_names": ["Sketch1", "Sketch2"], "closed": False}},
        ["Select profiles (Mark=1) in geometric order with consistent start-point alignment."],
    ),
    _act(
        "create_ref_plane",
        "surface_and_ref",
        "Create an offset or angled reference datum plane (InsertRefPlane).",
        {
            "base_plane": {"type": "string", "required": False, "default": "Front Plane"},
            "offset_mm": {"type": "number", "required": False, "default": 10.0},
            "angle_deg": {"type": "number", "required": False, "default": 0.0},
            "axis_name": {"type": "string", "required": False},
            "flip": {"type": "boolean", "required": False, "default": False},
            "name": {"type": "string", "required": False},
        },
        "mm -> m, deg -> rad",
        {"action": "create_ref_plane", "params": {"base_plane": "Top Plane", "offset_mm": 25.0}},
        ["Sketching on offset RefPlanes prevents TNP breakage when fillets/chamfers change."],
    ),
    _act(
        "create_ref_axis",
        "surface_and_ref",
        "Create a reference axis through cylindrical face or two planes (InsertAxis2).",
        {
            "two_planes": {"type": "boolean", "required": False, "default": True},
            "plane_1": {"type": "string", "required": False},
            "plane_2": {"type": "string", "required": False},
            "face_ray": {"type": "object", "required": False},
        },
        "N/A",
        {"action": "create_ref_axis", "params": {"plane_1": "Front Plane", "plane_2": "Right Plane"}},
        ["Select cylindrical face (or pass face_ray) or two intersecting planes (plane_1, plane_2) before invoking."],
    ),
    _act(
        "knit_surface",
        "surface_and_ref",
        "Knit selected surface bodies into a watertight shell or solid (InsertSewRefSurface).",
        {
            "tolerance_mm": {"type": "number", "required": False, "default": 0.01},
            "try_solid": {"type": "boolean", "required": False, "default": True},
        },
        "mm (auto-converted to m for COM)",
        {"action": "knit_surface", "params": {"tolerance_mm": 0.01, "try_solid": True}},
        ["Verify watertightness via GetBodies2(swSolidBody) after knitting."],
    ),
    # --- 5. equations_parametric (4) ---
    _act(
        "set_global_variable",
        "equations_parametric",
        "Add or update a named Global Variable in IEquationMgr and rebuild.",
        {
            "name": {"type": "string", "required": True},
            "value": {"type": "number", "required": True},
            "unit": {"type": "string", "required": False, "default": "mm"},
        },
        "mm / deg / dimensionless",
        {"action": "set_global_variable", "params": {"name": "Scale_Factor", "value": 1.5, "unit": ""}},
        ["Use Add2(-1, text, True) rather than Add3 with config arrays on SW 2026."],
    ),
    _act(
        "add_equation",
        "equations_parametric",
        "Add a parametric equation (e.g. '\"OD_Stator\" = 45mm * \"Scale_Factor\"') via IEquationMgr.",
        {
            "expression": {"type": "string", "required": True},
            "solve_order": {"type": "boolean", "required": False, "default": True},
        },
        "SolidWorks equation syntax",
        {"action": "add_equation", "params": {"expression": '"OD_Stator" = 45mm * "Scale_Factor"'}},
        ["EvaluateAll() may return -1 on SW 2026 even when solved; follow with ForceRebuild3."],
    ),
    _act(
        "list_equations",
        "equations_parametric",
        "List all Global Variables and Equations from IEquationMgr.",
        {},
        "N/A",
        {"action": "list_equations", "params": {}},
        ["Indexed Equation(i)/Value(i) properties vary between method/property across SW 2024 vs 2026."],
    ),
    _act(
        "delete_equation",
        "equations_parametric",
        "Delete an equation by index from IEquationMgr.",
        {"index": {"type": "integer", "required": True}},
        "N/A",
        {"action": "delete_equation", "params": {"index": 0}},
        ["Rebuild model after deleting driving equations."],
    ),
    # --- 6. sheet_metal (4) ---
    _act(
        "sheet_metal_base_flange",
        "sheet_metal",
        "Create a Sheet Metal Base Flange from active sketch (InsertSheetMetalBaseFlange2).",
        {
            "thickness_mm": {"type": "number", "required": True},
            "bend_radius_mm": {"type": "number", "required": True},
            "k_factor": {"type": "number", "required": False, "default": 0.44},
        },
        "mm (auto-converted to m for COM)",
        {"action": "sheet_metal_base_flange", "params": {"thickness_mm": 2.0, "bend_radius_mm": 2.5}},
        ["Keep bend_radius_mm >= 1.0 * thickness_mm (>= 1.5x for 6061-T6)."],
    ),
    _act(
        "sheet_metal_edge_flange",
        "sheet_metal",
        "Create an Edge Flange along selected sheet-metal edge (InsertSheetMetalEdgeFlange2).",
        {
            "length_mm": {"type": "number", "required": True},
            "angle_deg": {"type": "number", "required": False, "default": 90.0},
            "bend_radius_mm": {"type": "number", "required": False, "default": 2.0},
        },
        "mm -> m, deg -> rad",
        {"action": "sheet_metal_edge_flange", "params": {"length_mm": 25.0, "angle_deg": 90.0}},
        ["Leave >= 2.5*t + R_bend distance from bend tangent to holes."],
    ),
    _act(
        "toggle_flat_pattern",
        "sheet_metal",
        "Flatten or fold active sheet metal part (SetBendState).",
        {"flatten": {"type": "boolean", "required": True}},
        "N/A",
        {"action": "toggle_flat_pattern", "params": {"flatten": True}},
        ["swSMBendStateFlattened = 2, swSMBendStateFolded = 1; always fold back before STEP export."],
    ),
    _act(
        "sheet_metal_hem",
        "sheet_metal",
        "Add a sheet metal hem along selected edge (InsertSheetMetalHem2).",
        {
            "length_mm": {"type": "number", "required": True},
            "gap_mm": {"type": "number", "required": False, "default": 0.5},
        },
        "mm (auto-converted to m for COM)",
        {"action": "sheet_metal_hem", "params": {"length_mm": 8.0, "gap_mm": 0.5}},
        ["Closed/teardrop hems on brittle alloys can crack."],
    ),
    # --- 7. assembly_mates (6) ---
    _act(
        "insert_component",
        "assembly_mates",
        "Open and insert a part/subassembly into active assembly via AddComponent5.",
        {
            "component_path": {"type": "string", "required": True},
            "x_mm": {"type": "number", "required": False, "default": 0.0},
            "y_mm": {"type": "number", "required": False, "default": 0.0},
            "z_mm": {"type": "number", "required": False, "default": 0.0},
        },
        "mm (auto-converted to m for COM)",
        {"action": "insert_component", "params": {"component_path": "D:\\CAD\\Cover.SLDPRT", "z_mm": 20.0}},
        ["Open component first via OpenDoc6; AddComponent5 silently fails on closed/empty parts."],
    ),
    _act(
        "transform_component",
        "assembly_mates",
        "Move/rotate an assembly component via IComponent2::Transform2.",
        {
            "component_name": {"type": "string", "required": True},
            "dx_mm": {"type": "number", "required": False, "default": 0.0},
            "dy_mm": {"type": "number", "required": False, "default": 0.0},
            "dz_mm": {"type": "number", "required": False, "default": 0.0},
        },
        "mm (auto-converted to m for COM)",
        {"action": "transform_component", "params": {"component_name": "Cover-1", "dz_mm": 12.0}},
        ["Fixed components ignore Transform2 unless unfixed first."],
    ),
    _act(
        "add_mate",
        "assembly_mates",
        "Add assembly mate (coincident, concentric, parallel, perpendicular, tangent, distance, angle, width, symmetric, gear, lock, screw, limit_distance, limit_angle).",
        {
            "mate_type": {"type": "string", "required": True},
            "alignment": {"type": "integer", "required": False, "default": 0},
            "distance_mm": {"type": "number", "required": False, "default": 0.0},
            "angle_deg": {"type": "number", "required": False, "default": 0.0},
            "min_mm": {"type": "number", "required": False, "default": 0.0},
            "max_mm": {"type": "number", "required": False, "default": 0.0},
            "min_angle_deg": {"type": "number", "required": False, "default": 0.0},
            "max_angle_deg": {"type": "number", "required": False, "default": 0.0},
            "gear_ratio_a": {"type": "number", "required": False, "default": 1.0},
            "gear_ratio_b": {"type": "number", "required": False, "default": 1.0},
        },
        "mm -> m, deg -> rad",
        {"action": "add_mate", "params": {"mate_type": "concentric", "alignment": 0}},
        ["Pre-select valid entities (Mark=1); verify Transform2 delta & GetWhatsWrong after AddMate5."],
    ),
    _act(
        "add_mate_by_ray",
        "assembly_mates",
        "Select 2-4 assembly faces via 3D ray picks (SelectByRay, Mark=1) and apply mate (AddMate5); alignment=1 for face-to-face coincident.",
        {
            "mate_type": {"type": "string", "required": True},
            "ray1_origin_mm": {"type": "array", "required": True},
            "ray1_dir": {"type": "array", "required": True},
            "ray2_origin_mm": {"type": "array", "required": True},
            "ray2_dir": {"type": "array", "required": True},
            "ray3_origin_mm": {"type": "array", "required": False},
            "ray3_dir": {"type": "array", "required": False},
            "ray4_origin_mm": {"type": "array", "required": False},
            "ray4_dir": {"type": "array", "required": False},
            "ray_radius_mm": {"type": "number", "required": False, "default": 1.0},
            "type_wanted": {"type": "integer", "required": False, "default": 2},
            "alignment": {"type": "integer", "required": False, "default": 0},
            "distance_mm": {"type": "number", "required": False, "default": 0.0},
            "min_mm": {"type": "number", "required": False, "default": 0.0},
            "max_mm": {"type": "number", "required": False, "default": 0.0},
            "angle_deg": {"type": "number", "required": False, "default": 0.0},
            "min_angle_deg": {"type": "number", "required": False, "default": 0.0},
            "max_angle_deg": {"type": "number", "required": False, "default": 0.0},
            "gear_ratio_a": {"type": "number", "required": False, "default": 1.0},
            "gear_ratio_b": {"type": "number", "required": False, "default": 1.0},
        },
        "mm -> m, deg -> rad",
        {
            "action": "add_mate_by_ray",
            "params": {
                "mate_type": "coincident",
                "ray1_origin_mm": [-40, 0, 2],
                "ray1_dir": [0, 0, 1],
                "ray2_origin_mm": [60, 0, 25],
                "ray2_dir": [0, 0, -1],
                "alignment": 1,
            },
        },
        ["Aim rays from unoccluded space into target faces; use alignment=1 (anti-aligned normals) for opposing face-to-face coincident mates, alignment=0 for coaxial concentric."],
    ),
    _act(
        "name_face_by_ray",
        "assembly_mates",
        "Tag a ray-selected face/edge on the active part via IPartDoc.SetEntityName for deterministic zero-loop assembly mating.",
        {
            "entity_name": {"type": "string", "required": True},
            "origin_mm": {"type": "array", "required": False},
            "dir": {"type": "array", "required": False},
            "ray_radius_mm": {"type": "number", "required": False, "default": 2.5},
            "type_wanted": {"type": "integer", "required": False, "default": 2},
            "face_ray": {"type": "object", "required": False},
        },
        "mm",
        {
            "action": "name_face_by_ray",
            "params": {
                "entity_name": "PivotBore",
                "origin_mm": [26.5, 0.0, 0.0],
                "dir": [0.0, 1.0, 0.0],
            },
        },
        ["Name functional mating interfaces (PivotBore, SeatingFace, SpigotFace) while the part is built alone before closing it."],
    ),
    _act(
        "add_mate_by_entity_name",
        "assembly_mates",
        "Add a deterministic assembly mate by pre-named component faces/edges (GetEntityByName/SelectByID2) or standard planes like 'Right Plane@MicBody-1'.",
        {
            "mate_type": {"type": "string", "required": True},
            "comp1_name": {"type": "string", "required": False},
            "entity1_name": {"type": "string", "required": True},
            "entity1_type": {"type": "string", "required": False, "default": "FACE"},
            "comp2_name": {"type": "string", "required": False},
            "entity2_name": {"type": "string", "required": True},
            "entity2_type": {"type": "string", "required": False, "default": "FACE"},
            "alignment": {"type": "integer", "required": False, "default": 0},
            "flip": {"type": "boolean", "required": False, "default": False},
            "distance_mm": {"type": "number", "required": False, "default": 0.0},
            "angle_deg": {"type": "number", "required": False, "default": 0.0},
            "min_mm": {"type": "number", "required": False, "default": 0.0},
            "max_mm": {"type": "number", "required": False, "default": 0.0},
            "min_angle_deg": {"type": "number", "required": False, "default": 0.0},
            "max_angle_deg": {"type": "number", "required": False, "default": 0.0},
        },
        "mm / deg",
        {
            "action": "add_mate_by_entity_name",
            "params": {
                "mate_type": "concentric",
                "comp1_name": "MicBody-1",
                "entity1_name": "PivotBore",
                "entity1_type": "FACE",
                "comp2_name": "Yoke-1",
                "entity2_name": "PivotBore",
                "entity2_type": "FACE",
                "alignment": 0,
            },
        },
        ["Eliminates ray-miss retry loops; supports both named entities ('PivotBore') and shorthand planes ('Right Plane@MicBody-1' with entity_type='PLANE')."],
    ),
    _act(
        "check_interference",
        "assembly_mates",
        "Run assembly interference check via InterferenceDetectionManager (never deprecated ToolsCheckInterference2).",
        {"treat_coincidence_as_interference": {"type": "boolean", "required": False, "default": False}},
        "mm^3",
        {"action": "check_interference", "params": {}},
        ["Call ResolveAllLightWeightComponents() first and always call Done() in finally."],
    ),
    _act(
        "set_component_fixed",
        "assembly_mates",
        "Fix (ground) or float a selected assembly component (FixComponent / UnfixComponent).",
        {
            "component_name": {"type": "string", "required": True},
            "fixed": {"type": "boolean", "required": True},
        },
        "N/A",
        {"action": "set_component_fixed", "params": {"component_name": "Base-1", "fixed": True}},
        ["Ground exactly one primary base frame in each assembly."],
    ),
    _act(
        "suppress_component",
        "assembly_mates",
        "Suppress or resolve a component inside the active assembly.",
        {
            "component_name": {"type": "string", "required": True},
            "suppressed": {"type": "boolean", "required": True},
        },
        "N/A",
        {"action": "suppress_component", "params": {"component_name": "Cover-1", "suppressed": True}},
        ["Useful for staging install-order tool access checks inside live assemblies."],
    ),
    # --- 8. visual_and_analysis (5) ---
    _act(
        "set_view",
        "visual_and_analysis",
        "Orient camera to named standard view (isometric, front, top, right, back, left, bottom).",
        {"view_name": {"type": "string", "required": True}},
        "N/A",
        {"action": "set_view", "params": {"view_name": "isometric"}},
        ["Standard view IDs work across localized SolidWorks templates via swStandardViews_e."],
    ),
    _act(
        "zoom_to_fit",
        "visual_and_analysis",
        "Zoom model to fit active viewport via ViewZoomtofit2 (note lowercase 'tofit').",
        {},
        "N/A",
        {"action": "zoom_to_fit", "params": {}},
        ["Method spelling is ViewZoomtofit2, not ViewZoomToFit2."],
    ),
    _act(
        "graphics_redraw",
        "visual_and_analysis",
        "Force immediate viewport redraw via GraphicsRedraw2 before screenshots.",
        {},
        "N/A",
        {"action": "graphics_redraw", "params": {}},
        ["Call after ShowNamedView2 + ViewZoomtofit2 so SaveBMP captures fresh frame."],
    ),
    _act(
        "capture_visual",
        "visual_and_analysis",
        "Capture one or more SolidWorks viewport images (BMP/PNG) + mass properties + GetWhatsWrong.",
        {
            "output_dir": {"type": "string", "required": True},
            "views": {"type": "array", "required": False, "default": ["isometric", "front", "top", "right"]},
        },
        "mm / mm^3 / g",
        {"action": "capture_visual", "params": {"output_dir": "D:\\CAD\\shots", "views": ["isometric", "front"]}},
        ["Uses SaveBMP and converts to PNG via Pillow when available."],
    ),
    _act(
        "capture_section_view",
        "visual_and_analysis",
        "Create a live cross-section view (Front/Right/Top Plane) via ModelViewManager.CreateSectionView, capture BMP, and exit cleanly.",
        {
            "output_path": {"type": "string", "required": True},
            "plane_name": {"type": "string", "required": False, "default": "Front Plane"},
            "offset_mm": {"type": "number", "required": False, "default": 0.0},
            "reverse": {"type": "boolean", "required": False, "default": False},
            "show_cap": {"type": "boolean", "required": False, "default": True},
            "view_name": {"type": "string", "required": False, "default": "isometric"},
            "width_px": {"type": "integer", "required": False, "default": 1280},
            "height_px": {"type": "integer", "required": False, "default": 800},
        },
        "mm / px",
        {
            "action": "capture_section_view",
            "params": {
                "output_path": "D:\\CAD\\section_front.bmp",
                "plane_name": "Front Plane",
                "offset_mm": 0.0,
                "view_name": "isometric",
            },
        },
        ["Always calls RemoveSectionView() in finally so the active SolidWorks viewport returns cleanly to full solid shading."],
    ),
    _act(
        "capture_exploded_view",
        "visual_and_analysis",
        "Capture an isometric exploded-view BMP of the active assembly (via ShowExploded2 or temporary component translations) and collapse cleanly.",
        {
            "output_path": {"type": "string", "required": True},
            "explode_step_mm": {"type": "number", "required": False, "default": 45.0},
            "view_name": {"type": "string", "required": False, "default": "isometric"},
            "width_px": {"type": "integer", "required": False, "default": 1280},
            "height_px": {"type": "integer", "required": False, "default": 800},
            "use_existing_explode": {"type": "boolean", "required": False, "default": True},
        },
        "mm / px",
        {
            "action": "capture_exploded_view",
            "params": {
                "output_path": "D:\\CAD\\exploded_iso.bmp",
                "explode_step_mm": 45.0,
            },
        },
        ["Requires an active ASSEMBLY; restores original component transforms + ForceRebuild3(false) in finally so no permanent mate displacements linger."],
    ),
    _act(
        "get_mass_properties",
        "visual_and_analysis",
        "Query solid volume, mass, centroid, and bounding box via IBody2::GetMassProperties + GetPartBox.",
        {"density_kg_m3": {"type": "number", "required": False, "default": 2700.0}},
        "mm^3 / g / mm",
        {"action": "get_mass_properties", "params": {"density_kg_m3": 2700.0}},
        ["Avoid CreateMassProperty() when sketch/plane is selected; sum IBody2::GetMassProperties directly."],
    ),
)


def discover_solidworks_actions(
    query: str = "",
    workbench: WorkbenchName | None = None,
    limit: int = 10,
) -> DiscoveryResult:
    """Search the 50+ SolidWorks action catalog with low-token ranked matching."""
    candidates = [
        act for act in SOLIDWORKS_ACTION_CATALOG if workbench is None or act.workbench == workbench
    ]

    q_lower = query.strip().lower()
    q_tokens = set(_TOKEN_RE.findall(q_lower))

    if not q_tokens:
        return DiscoveryResult(
            query=query,
            workbench=workbench,
            total_catalog_actions=len(SOLIDWORKS_ACTION_CATALOG),
            available_workbenches=list(ALL_WORKBENCHES),
            matches=candidates[: max(1, limit)],
        )

    scored: list[tuple[float, SolidWorksActionSpec]] = []
    for act in candidates:
        score = 0.0
        name_l = act.name.lower()
        if q_lower == name_l:
            score += 100.0
        elif q_lower in name_l:
            score += 40.0

        name_toks = set(_TOKEN_RE.findall(name_l))
        wb_toks = set(_TOKEN_RE.findall(act.workbench.lower()))
        summary_toks = set(_TOKEN_RE.findall(act.summary.lower()))
        param_toks = set(_TOKEN_RE.findall(" ".join(act.params_schema.keys()).lower()))
        pitfall_toks = set(_TOKEN_RE.findall(" ".join(act.pitfalls).lower()))

        score += 12.0 * len(q_tokens & name_toks)
        score += 6.0 * len(q_tokens & wb_toks)
        score += 4.0 * len(q_tokens & summary_toks)
        score += 3.0 * len(q_tokens & param_toks)
        score += 1.5 * len(q_tokens & pitfall_toks)

        if score > 0.0:
            scored.append((score, act))

    scored.sort(key=lambda item: (-item[0], item[1].name))
    return DiscoveryResult(
        query=query,
        workbench=workbench,
        total_catalog_actions=len(SOLIDWORKS_ACTION_CATALOG),
        available_workbenches=list(ALL_WORKBENCHES),
        matches=[item[1] for item in scored[: max(1, limit)]],
    )
