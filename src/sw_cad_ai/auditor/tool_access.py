"""Two-stage socket and hex-key axial/swing clearance auditing via build123d/OCCT."""

from collections.abc import Sequence
from dataclasses import dataclass
import math
from pathlib import Path
from typing import Any, Literal

import build123d as b3d
from OCP.BRepAdaptor import BRepAdaptor_Surface
from pydantic import BaseModel, Field

from sw_cad_ai.auditor.models import AuditFinding, AuditReport, Severity


@dataclass(frozen=True)
class _MetricToolEnvelope:
    shank_nominal_mm: float
    socket_od_mm: float
    socket_length_mm: float
    hex_across_flats_mm: float
    hex_arm_length_mm: float
    hex_engage_mm: float
    driver_od_mm: float
    driver_length_mm: float


_METRIC_TOOL_TABLE: dict[str, _MetricToolEnvelope] = {
    "M3": _MetricToolEnvelope(3.0, 7.0, 60.0, 2.5, 18.0, 12.0, 18.0, 90.0),
    "M4": _MetricToolEnvelope(4.0, 9.0, 70.0, 3.0, 20.0, 14.0, 20.0, 100.0),
    "M5": _MetricToolEnvelope(5.0, 10.5, 75.0, 4.0, 25.0, 16.0, 22.0, 110.0),
    "M6": _MetricToolEnvelope(6.0, 12.5, 85.0, 5.0, 28.0, 18.0, 25.0, 120.0),
    "M8": _MetricToolEnvelope(8.0, 15.5, 95.0, 6.0, 32.0, 22.0, 28.0, 130.0),
    "M10": _MetricToolEnvelope(10.0, 18.5, 105.0, 8.0, 36.0, 26.0, 32.0, 140.0),
    "M12": _MetricToolEnvelope(12.0, 22.0, 115.0, 10.0, 40.0, 30.0, 36.0, 150.0),
}


class FastenerAccessSpec(BaseModel):
    """Fastener drive origin, approach axis, tool envelope, and install-order stage."""

    fastener_id: str
    head_center_mm: tuple[float, float, float]
    approach_axis: tuple[float, float, float] = (0.0, 0.0, 1.0)
    tool_type: Literal["socket", "hex_key", "driver"] = "socket"
    thread_size: Literal["M3", "M4", "M5", "M6", "M8", "M10", "M12"] = "M6"
    tool_diameter_mm: float | None = None
    tool_length_mm: float | None = None
    swing_radius_mm: float | None = None
    swing_engage_mm: float | None = None
    min_swing_angle_deg: float = 60.0
    install_stage: int = 1
    fastener_label: str | None = None
    fastener_solid_index: int | None = None
    cover_labels: list[str] = Field(default_factory=list)


class StageObstructionDetail(BaseModel):
    """Collision results for one assembly stage (install-order vs final/service)."""

    stage_name: Literal["install_order", "final_assembly"]
    axial_clear: bool
    axial_obstructing_parts: list[str] = Field(default_factory=list)
    axial_overlap_mm3: float = 0.0
    swing_checked: bool = False
    max_clear_swing_deg: float | None = None
    swing_clear: bool = True
    swing_obstructing_parts: list[str] = Field(default_factory=list)


class FastenerAccessResult(BaseModel):
    """Two-stage wrench/socket/hex-key clearance summary for a single fastener."""

    fastener_id: str
    tool_type: Literal["socket", "hex_key", "driver"]
    thread_size: str
    tool_diameter_mm: float
    tool_length_mm: float
    swing_radius_mm: float
    severity: Severity
    install_stage: StageObstructionDetail
    final_stage: StageObstructionDetail
    summary: str


class ToolAccessReport(BaseModel):
    """Aggregated two-stage tool accessibility report across all audited fasteners."""

    target: str
    fastener_count: int
    red_count: int
    yellow_count: int
    green_count: int
    fastener_results: list[FastenerAccessResult] = Field(default_factory=list)
    audit_report: AuditReport


def _norm3(vec: tuple[float, float, float]) -> tuple[float, float, float]:
    mag = math.sqrt(vec[0] ** 2 + vec[1] ** 2 + vec[2] ** 2)
    if mag < 1e-12:
        raise ValueError(f"Zero-length approach axis vector: {vec}")
    return (vec[0] / mag, vec[1] / mag, vec[2] / mag)


def _ortho_frame(axis: tuple[float, float, float]) -> tuple[tuple[float, float, float], tuple[float, float, float]]:
    ax, ay, az = _norm3(axis)
    rx, ry, rz = (1.0, 0.0, 0.0) if abs(ax) < 0.85 else (0.0, 1.0, 0.0)
    # t1 = axis x ref
    tx = ay * rz - az * ry
    ty = az * rx - ax * rz
    tz = ax * ry - ay * rx
    t1 = _norm3((tx, ty, tz))
    # t2 = axis x t1
    ux = ay * t1[2] - az * t1[1]
    uy = az * t1[0] - ax * t1[2]
    uz = ax * t1[1] - ay * t1[0]
    t2 = _norm3((ux, uy, uz))
    return t1, t2


def _extract_solids(shape: Any) -> list[b3d.Solid]:
    if shape is None:
        return []
    if isinstance(shape, b3d.Solid):
        return [shape]
    if hasattr(shape, "solids"):
        return list(shape.solids())
    if isinstance(shape, (list, tuple)):
        out: list[b3d.Solid] = []
        for item in shape:
            out.extend(_extract_solids(item))
        return out
    return []


def _bboxes_overlap(a: b3d.BoundBox, b: b3d.BoundBox, tol: float = 1e-3) -> bool:
    return (
        a.max.X > b.min.X + tol
        and b.max.X > a.min.X + tol
        and a.max.Y > b.min.Y + tol
        and b.max.Y > a.min.Y + tol
        and a.max.Z > b.min.Z + tol
        and b.max.Z > a.min.Z + tol
    )


def _snap_metric_thread(shank_diameter_mm: float) -> Literal["M3", "M4", "M5", "M6", "M8", "M10", "M12"]:
    candidates: list[tuple[float, Literal["M3", "M4", "M5", "M6", "M8", "M10", "M12"]]] = [
        (3.0, "M3"),
        (4.0, "M4"),
        (5.0, "M5"),
        (6.0, "M6"),
        (8.0, "M8"),
        (10.0, "M10"),
        (12.0, "M12"),
    ]
    return min(candidates, key=lambda item: abs(item[0] - shank_diameter_mm))[1]


def _auto_detect_fasteners(solids: Sequence[b3d.Solid]) -> list[FastenerAccessSpec]:
    """Detect stepped cylindrical fasteners (shank + head) directly from OCCT B-Rep faces."""
    detected: list[FastenerAccessSpec] = []
    for idx, solid in enumerate(solids):
        faces = list(solid.faces())
        if not faces:
            continue
        allowed = {b3d.GeomType.PLANE, b3d.GeomType.CYLINDER, b3d.GeomType.CONE, b3d.GeomType.TORUS}
        if any(f.geom_type not in allowed for f in faces):
            continue

        cyls: list[tuple[float, tuple[float, float, float], tuple[float, float, float], b3d.Face]] = []
        for face in faces:
            if face.geom_type != b3d.GeomType.CYLINDER:
                continue
            surf = BRepAdaptor_Surface(face.wrapped).Cylinder()
            r = float(surf.Radius())
            loc = surf.Location().Coord()
            axis = surf.Axis().Direction().Coord()
            cyls.append((r, (float(loc[0]), float(loc[1]), float(loc[2])), _norm3((float(axis[0]), float(axis[1]), float(axis[2]))), face))

        if len(cyls) < 2:
            continue

        cyls_sorted = sorted(cyls, key=lambda c: c[0], reverse=True)
        r_head, _loc_head, ax_head, face_head = cyls_sorted[0]
        r_shank, _loc_shank, ax_shank, face_shank = cyls_sorted[-1]

        # Require coaxial head + shank with clear head/shank step and realistic fastener size
        dot_ax = abs(ax_head[0] * ax_shank[0] + ax_head[1] * ax_shank[1] + ax_head[2] * ax_shank[2])
        if dot_ax < 0.999 or r_head < r_shank * 1.25 or r_shank > 15.0:
            continue

        c_head = face_head.center()
        c_shank = face_shank.center()
        # Project head-to-shank vector onto cylinder axis (face.center() lies on the cylindrical surface)
        proj_diff = (
            (c_head.X - c_shank.X) * ax_head[0]
            + (c_head.Y - c_shank.Y) * ax_head[1]
            + (c_head.Z - c_shank.Z) * ax_head[2]
        )
        if abs(proj_diff) < 1e-6:
            continue
        out_dir = ax_head if proj_diff > 0 else (-ax_head[0], -ax_head[1], -ax_head[2])

        # Find planar cap face at the extreme head end along out_dir
        best_cap: b3d.Face | None = None
        best_proj = -1e18
        for face in faces:
            if face.geom_type != b3d.GeomType.PLANE:
                continue
            n_vec = face.normal_at()
            n_dir = _norm3((n_vec.X, n_vec.Y, n_vec.Z))
            if (n_dir[0] * out_dir[0] + n_dir[1] * out_dir[1] + n_dir[2] * out_dir[2]) < 0.99:
                continue
            fc = face.center()
            proj = fc.X * out_dir[0] + fc.Y * out_dir[1] + fc.Z * out_dir[2]
            if proj > best_proj:
                best_proj = proj
                best_cap = face

        if best_cap is None:
            continue

        cap_center = best_cap.center()
        label = solid.label or f"fastener_{idx}"
        thread = _snap_metric_thread(2.0 * r_shank)
        detected.append(
            FastenerAccessSpec(
                fastener_id=label,
                head_center_mm=(round(cap_center.X, 4), round(cap_center.Y, 4), round(cap_center.Z, 4)),
                approach_axis=out_dir,
                tool_type="socket",
                thread_size=thread,
                install_stage=1,
                fastener_label=solid.label or None,
                fastener_solid_index=idx,
            )
        )
    return detected


def _intersect_volume(tool_solid: b3d.Solid, obstacle: b3d.Solid) -> float:
    if not _bboxes_overlap(tool_solid.bounding_box(), obstacle.bounding_box()):
        return 0.0
    inter = tool_solid.intersect(obstacle)
    inter_solids = _extract_solids(inter)
    return sum(float(s.volume) for s in inter_solids if s.volume > 0.0)


def _max_contiguous_clear_arc_deg(clear_flags: list[bool], step_deg: float) -> float:
    """Compute longest contiguous True run on a circular ring of sector flags."""
    if not clear_flags:
        return 0.0
    if all(clear_flags):
        return 360.0
    if not any(clear_flags):
        return 0.0
    doubled = clear_flags + clear_flags
    best_run = 0
    curr = 0
    for flag in doubled:
        if flag:
            curr += 1
            best_run = min(len(clear_flags), max(best_run, curr))
        else:
            curr = 0
    return best_run * step_deg


def _evaluate_stage(
    stage_name: Literal["install_order", "final_assembly"],
    spec: FastenerAccessSpec,
    tool_dia_mm: float,
    tool_len_mm: float,
    swing_rad_mm: float,
    swing_engage_mm: float,
    arm_dia_mm: float,
    obstacles: list[tuple[str, b3d.Solid]],
    interference_tol_mm3: float,
) -> StageObstructionDetail:
    axis = _norm3(spec.approach_axis)
    standoff = 0.25
    origin = (
        spec.head_center_mm[0] + axis[0] * standoff,
        spec.head_center_mm[1] + axis[1] * standoff,
        spec.head_center_mm[2] + axis[2] * standoff,
    )
    axial_plane = b3d.Plane(origin=origin, z_dir=axis)
    axial_solid = b3d.Solid.make_cylinder(
        radius=tool_dia_mm / 2.0,
        height=tool_len_mm,
        plane=axial_plane,
    )

    axial_hits: list[str] = []
    max_axial_overlap = 0.0
    for obs_label, obs_solid in obstacles:
        vol = _intersect_volume(axial_solid, obs_solid)
        if vol > interference_tol_mm3:
            axial_hits.append(obs_label)
            max_axial_overlap = max(max_axial_overlap, vol)

    swing_checked = swing_rad_mm > 0.0
    max_clear_swing_deg: float | None = None
    swing_clear = True
    swing_hits: list[str] = []

    if swing_checked:
        n_sectors = 24
        step_deg = 360.0 / n_sectors
        t1, t2 = _ortho_frame(axis)
        arm_origin = (
            spec.head_center_mm[0] + axis[0] * swing_engage_mm,
            spec.head_center_mm[1] + axis[1] * swing_engage_mm,
            spec.head_center_mm[2] + axis[2] * swing_engage_mm,
        )
        clear_flags: list[bool] = []
        hit_set: set[str] = set()

        for k in range(n_sectors):
            theta = math.radians(k * step_deg)
            cos_t, sin_t = math.cos(theta), math.sin(theta)
            arm_dir = (
                cos_t * t1[0] + sin_t * t2[0],
                cos_t * t1[1] + sin_t * t2[1],
                cos_t * t1[2] + sin_t * t2[2],
            )
            arm_solid = b3d.Solid.make_cylinder(
                radius=arm_dia_mm / 2.0,
                height=swing_rad_mm,
                plane=b3d.Plane(origin=arm_origin, z_dir=arm_dir),
            )
            sector_blocked = False
            for obs_label, obs_solid in obstacles:
                if _intersect_volume(arm_solid, obs_solid) > interference_tol_mm3:
                    sector_blocked = True
                    hit_set.add(obs_label)
            clear_flags.append(not sector_blocked)

        max_clear_swing_deg = round(_max_contiguous_clear_arc_deg(clear_flags, step_deg), 1)
        swing_clear = max_clear_swing_deg >= spec.min_swing_angle_deg
        swing_hits = sorted(hit_set)

    return StageObstructionDetail(
        stage_name=stage_name,
        axial_clear=len(axial_hits) == 0,
        axial_obstructing_parts=axial_hits,
        axial_overlap_mm3=round(max_axial_overlap, 3),
        swing_checked=swing_checked,
        max_clear_swing_deg=max_clear_swing_deg,
        swing_clear=swing_clear,
        swing_obstructing_parts=swing_hits,
    )


def audit_wrench_access(
    *,
    step_path: str | Path | None = None,
    solids: Sequence[b3d.Solid] | None = None,
    fasteners: Sequence[FastenerAccessSpec] | None = None,
    part_stages: dict[str, int] | None = None,
    cover_labels: Sequence[str] | None = None,
    target_name: str | None = None,
    interference_tol_mm3: float = 1e-2,
) -> ToolAccessReport:
    """Run two-stage OCCT socket/hex-key axial and radial swing clearance checks.

    - Obstructed at install order -> RED (cannot assemble/torque fastener)
    - Clear at install order, obstructed only after cover/final assembly -> YELLOW
    - Clear at both install order and final assembly -> GREEN
    """
    if step_path is None and solids is None:
        raise ValueError("Provide either step_path or solids to audit_wrench_access().")

    loaded_solids: list[b3d.Solid] = []
    if step_path is not None:
        path = Path(step_path)
        if not path.exists():
            raise FileNotFoundError(f"STEP file not found: {path}")
        loaded_solids.extend(_extract_solids(b3d.import_step(str(path))))
        resolved_target = target_name or path.name
    else:
        resolved_target = target_name or "in_memory_assembly"

    if solids is not None:
        loaded_solids.extend(_extract_solids(list(solids)))

    if not loaded_solids:
        raise ValueError("No B-Rep solids available for tool access audit.")

    specs = list(fasteners) if fasteners is not None else _auto_detect_fasteners(loaded_solids)
    findings: list[AuditFinding] = []
    results: list[FastenerAccessResult] = []

    if not specs:
        findings.append(
            AuditFinding(
                rule_id="TOOL-ACCESS-001",
                severity=Severity.YELLOW,
                tier="Tier-B",
                message="No fasteners specified or auto-detected for wrench access audit.",
                remediation="Supply explicit FastenerAccessSpec entries if fasteners are external hardware.",
            )
        )
        report = AuditReport(
            target=resolved_target,
            findings=findings,
            metadata={"fastener_count": 0, "solid_count": len(loaded_solids)},
        )
        return ToolAccessReport(
            target=resolved_target,
            fastener_count=0,
            red_count=0,
            yellow_count=1,
            green_count=0,
            fastener_results=[],
            audit_report=report,
        )

    stage_map = dict(part_stages or {})
    global_covers = set(cover_labels or ())

    for spec in specs:
        env = _METRIC_TOOL_TABLE[spec.thread_size]
        if spec.tool_type == "socket":
            tool_dia = spec.tool_diameter_mm or env.socket_od_mm
            tool_len = spec.tool_length_mm or env.socket_length_mm
            swing_rad = spec.swing_radius_mm if spec.swing_radius_mm is not None else 0.0
            swing_engage = spec.swing_engage_mm or env.hex_engage_mm
            arm_dia = env.hex_across_flats_mm
        elif spec.tool_type == "hex_key":
            tool_dia = spec.tool_diameter_mm or (env.hex_across_flats_mm * 1.25)
            tool_len = spec.tool_length_mm or env.hex_engage_mm
            swing_rad = spec.swing_radius_mm if spec.swing_radius_mm is not None else env.hex_arm_length_mm
            swing_engage = spec.swing_engage_mm or env.hex_engage_mm
            arm_dia = env.hex_across_flats_mm
        else:  # driver
            tool_dia = spec.tool_diameter_mm or env.driver_od_mm
            tool_len = spec.tool_length_mm or env.driver_length_mm
            swing_rad = spec.swing_radius_mm if spec.swing_radius_mm is not None else 0.0
            swing_engage = spec.swing_engage_mm or env.hex_engage_mm
            arm_dia = env.hex_across_flats_mm

        fastener_covers = global_covers | set(spec.cover_labels)
        install_obstacles: list[tuple[str, b3d.Solid]] = []
        final_obstacles: list[tuple[str, b3d.Solid]] = []

        for idx, solid in enumerate(loaded_solids):
            label = solid.label or f"solid_{idx}"
            if spec.fastener_solid_index is not None and idx == spec.fastener_solid_index:
                continue
            if spec.fastener_label and label == spec.fastener_label:
                continue

            if label in stage_map:
                part_stage = stage_map[label]
            elif f"solid_{idx}" in stage_map:
                part_stage = stage_map[f"solid_{idx}"]
            elif label in fastener_covers:
                part_stage = spec.install_stage + 1
            else:
                part_stage = spec.install_stage

            final_obstacles.append((label, solid))
            if part_stage <= spec.install_stage:
                install_obstacles.append((label, solid))

        stage1 = _evaluate_stage(
            stage_name="install_order",
            spec=spec,
            tool_dia_mm=tool_dia,
            tool_len_mm=tool_len,
            swing_rad_mm=swing_rad,
            swing_engage_mm=swing_engage,
            arm_dia_mm=arm_dia,
            obstacles=install_obstacles,
            interference_tol_mm3=interference_tol_mm3,
        )
        stage2 = _evaluate_stage(
            stage_name="final_assembly",
            spec=spec,
            tool_dia_mm=tool_dia,
            tool_len_mm=tool_len,
            swing_rad_mm=swing_rad,
            swing_engage_mm=swing_engage,
            arm_dia_mm=arm_dia,
            obstacles=final_obstacles,
            interference_tol_mm3=interference_tol_mm3,
        )

        install_ok = stage1.axial_clear and stage1.swing_clear
        final_ok = stage2.axial_clear and stage2.swing_clear

        if not install_ok:
            sev = Severity.RED
            blockers = sorted(set(stage1.axial_obstructing_parts + stage1.swing_obstructing_parts))
            reasons: list[str] = []
            if not stage1.axial_clear:
                reasons.append(f"axial sweep Ø{tool_dia:.1f}x{tool_len:.1f} mm obstructed ({stage1.axial_overlap_mm3:.1f} mm^3)")
            if not stage1.swing_clear:
                reasons.append(
                    f"swing arc {stage1.max_clear_swing_deg:.1f}° < {spec.min_swing_angle_deg:.1f}°"
                )
            summary = (
                f"Fastener '{spec.fastener_id}' ({spec.tool_type}, {spec.thread_size}) obstructed at "
                f"install order (stage {spec.install_stage}) by {', '.join(blockers)}: {'; '.join(reasons)}."
            )
            findings.append(
                AuditFinding(
                    rule_id="TOOL-ACCESS-001",
                    severity=Severity.RED,
                    tier="Tier-B",
                    message=summary,
                    face_ref=spec.fastener_id,
                    remediation=(
                        "Relocate fastener, enlarge counterbore/flange clearance, or reorder assembly sequence."
                    ),
                )
            )
        elif not final_ok:
            sev = Severity.YELLOW
            blockers = sorted(set(stage2.axial_obstructing_parts + stage2.swing_obstructing_parts))
            summary = (
                f"Fastener '{spec.fastener_id}' ({spec.tool_type}, {spec.thread_size}) is accessible at "
                f"install order (stage {spec.install_stage}) but obstructed in final assembly by {', '.join(blockers)}."
            )
            findings.append(
                AuditFinding(
                    rule_id="TOOL-ACCESS-002",
                    severity=Severity.YELLOW,
                    tier="Tier-B",
                    message=summary,
                    face_ref=spec.fastener_id,
                    remediation="Document service access requirement (remove cover/later-stage part before torquing).",
                )
            )
        else:
            sev = Severity.GREEN
            swing_note = (
                f", clear swing {stage2.max_clear_swing_deg:.1f}°"
                if stage2.swing_checked and stage2.max_clear_swing_deg is not None
                else ""
            )
            summary = (
                f"Fastener '{spec.fastener_id}' ({spec.tool_type}, {spec.thread_size}) has unobstructed "
                f"tool access (Ø{tool_dia:.1f}x{tool_len:.1f} mm{swing_note}) at install and final assembly."
            )
            findings.append(
                AuditFinding(
                    rule_id="TOOL-ACCESS-001",
                    severity=Severity.GREEN,
                    tier="Tier-B",
                    message=summary,
                    face_ref=spec.fastener_id,
                )
            )

        results.append(
            FastenerAccessResult(
                fastener_id=spec.fastener_id,
                tool_type=spec.tool_type,
                thread_size=spec.thread_size,
                tool_diameter_mm=round(tool_dia, 3),
                tool_length_mm=round(tool_len, 3),
                swing_radius_mm=round(swing_rad, 3),
                severity=sev,
                install_stage=stage1,
                final_stage=stage2,
                summary=summary,
            )
        )

    audit_report = AuditReport(
        target=resolved_target,
        findings=findings,
        metadata={
            "fastener_count": len(results),
            "solid_count": len(loaded_solids),
            "red_count": sum(1 for r in results if r.severity == Severity.RED),
            "yellow_count": sum(1 for r in results if r.severity == Severity.YELLOW),
            "green_count": sum(1 for r in results if r.severity == Severity.GREEN),
        },
    )

    return ToolAccessReport(
        target=resolved_target,
        fastener_count=len(results),
        red_count=audit_report.red_count,
        yellow_count=audit_report.yellow_count,
        green_count=audit_report.green_count,
        fastener_results=results,
        audit_report=audit_report,
    )
