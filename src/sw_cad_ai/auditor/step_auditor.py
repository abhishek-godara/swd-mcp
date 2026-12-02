"""Multi-engine STEP auditor using build123d/OCCT, quiddity Rust AFR, and trimesh."""

import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import build123d as b3d
import quiddity
import trimesh

from sw_cad_ai.auditor.models import AuditFinding, AuditReport, Severity


@dataclass
class _HoleRecord:
    product_id: str
    origin: tuple[float, float, float]
    axis: tuple[float, float, float]
    diameter_mm: float
    depth_mm: float


def _normalize(vec: tuple[float, float, float]) -> tuple[float, float, float]:
    mag = math.sqrt(vec[0] ** 2 + vec[1] ** 2 + vec[2] ** 2)
    if mag < 1e-12:
        return (0.0, 0.0, 1.0)
    return (vec[0] / mag, vec[1] / mag, vec[2] / mag)


def _dot(a: tuple[float, float, float], b: tuple[float, float, float]) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _sub(a: tuple[float, float, float], b: tuple[float, float, float]) -> tuple[float, float, float]:
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _apply_placement(
    placement: list[list[float]] | None,
    point: tuple[float, float, float],
    is_direction: bool = False,
) -> tuple[float, float, float]:
    if not placement or len(placement) < 3:
        return point
    x, y, z = point
    tx = 0.0 if is_direction else placement[0][3]
    ty = 0.0 if is_direction else placement[1][3]
    tz = 0.0 if is_direction else placement[2][3]
    rx = placement[0][0] * x + placement[0][1] * y + placement[0][2] * z + tx
    ry = placement[1][0] * x + placement[1][1] * y + placement[1][2] * z + ty
    rz = placement[2][0] * x + placement[2][1] * y + placement[2][2] * z + tz
    return (rx, ry, rz)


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


def _find_thin_walls_occt(
    solid: b3d.Solid,
    solid_label: str,
    min_wall_mm: float,
) -> list[float]:
    """Detect opposing parallel planar walls separated by < min_wall_mm of solid material."""
    planar_faces = [f for f in solid.faces() if f.geom_type == b3d.GeomType.PLANE]
    thin_gaps: list[float] = []

    for i, fa in enumerate(planar_faces):
        na_vec = fa.normal_at()
        na = _normalize((na_vec.X, na_vec.Y, na_vec.Z))
        ca_vec = fa.center()
        ca = (ca_vec.X, ca_vec.Y, ca_vec.Z)
        ba = fa.bounding_box()

        for fb in planar_faces[i + 1 :]:
            nb_vec = fb.normal_at()
            nb = _normalize((nb_vec.X, nb_vec.Y, nb_vec.Z))
            # Anti-parallel opposing faces
            if _dot(na, nb) > -0.999:
                continue

            cb_vec = fb.center()
            cb = (cb_vec.X, cb_vec.Y, cb_vec.Z)
            signed_sep = _dot(_sub(cb, ca), na)
            # Material wall between outward normals has signed_sep < 0
            if not (-min_wall_mm < signed_sep < -0.02):
                continue

            # Ensure projected face bounding boxes overlap perpendicular to normal
            bb = fb.bounding_box()
            overlap_x = min(ba.max.X, bb.max.X) - max(ba.min.X, bb.min.X)
            overlap_y = min(ba.max.Y, bb.max.Y) - max(ba.min.Y, bb.min.Y)
            overlap_z = min(ba.max.Z, bb.max.Z) - max(ba.min.Z, bb.min.Z)
            if abs(na[0]) > 0.9 and (overlap_y <= 0.1 or overlap_z <= 0.1):
                continue
            if abs(na[1]) > 0.9 and (overlap_x <= 0.1 or overlap_z <= 0.1):
                continue
            if abs(na[2]) > 0.9 and (overlap_x <= 0.1 or overlap_y <= 0.1):
                continue

            # Confirm solid material lies between the two faces at their overlapped midpoint
            mid = b3d.Vector(
                (max(ba.min.X, bb.min.X) + min(ba.max.X, bb.max.X)) / 2.0
                if abs(na[0]) < 0.9
                else (ca[0] + cb[0]) / 2.0,
                (max(ba.min.Y, bb.min.Y) + min(ba.max.Y, bb.max.Y)) / 2.0
                if abs(na[1]) < 0.9
                else (ca[1] + cb[1]) / 2.0,
                (max(ba.min.Z, bb.min.Z) + min(ba.max.Z, bb.max.Z)) / 2.0
                if abs(na[2]) < 0.9
                else (ca[2] + cb[2]) / 2.0,
            )
            if solid.is_inside(mid, tolerance=1e-4):
                thin_gaps.append(round(abs(signed_sep), 4))

    return sorted(set(thin_gaps))


def _perp_distance_point_to_line(
    point: tuple[float, float, float],
    line_origin: tuple[float, float, float],
    line_dir: tuple[float, float, float],
) -> float:
    diff = _sub(point, line_origin)
    proj = _dot(diff, line_dir)
    perp = (
        diff[0] - proj * line_dir[0],
        diff[1] - proj * line_dir[1],
        diff[2] - proj * line_dir[2],
    )
    return math.sqrt(perp[0] ** 2 + perp[1] ** 2 + perp[2] ** 2)


def _fastener_occupies_hole(
    hole: _HoleRecord,
    solids: list[b3d.Solid],
) -> bool:
    """Return True if a cylindrical/fastener solid runs along the hole centerline."""
    axis = _normalize(hole.axis)
    # Sample midpoint along the hole bore
    mid = (
        hole.origin[0] + axis[0] * (hole.depth_mm * 0.5),
        hole.origin[1] + axis[1] * (hole.depth_mm * 0.5),
        hole.origin[2] + axis[2] * (hole.depth_mm * 0.5),
    )
    mid_vec = b3d.Vector(*mid)
    for solid in solids:
        bbox = solid.bounding_box()
        if (
            bbox.min.X - 0.1 <= mid[0] <= bbox.max.X + 0.1
            and bbox.min.Y - 0.1 <= mid[1] <= bbox.max.Y + 0.1
            and bbox.min.Z - 0.1 <= mid[2] <= bbox.max.Z + 0.1
            and solid.is_inside(mid_vec, tolerance=1e-4)
        ):
            return True
    return False


_NON_MILLING_PROCESSES = {
    "fdm_3d_printing",
    "fdm",
    "fff",
    "3d_printing",
    "3d_print",
    "sla_resin",
    "sla",
    "msla",
    "resin",
    "sheet_metal",
}


def _normalize_process(manufacturing_process: str | None) -> str | None:
    if manufacturing_process is None:
        return None
    norm = manufacturing_process.strip().lower().replace("-", "_").replace(" ", "_")
    if not norm:
        return None
    if norm in ("fdm", "fff", "3d_printing", "3d_print"):
        return "fdm_3d_printing"
    if norm in ("sla", "msla", "resin"):
        return "sla_resin"
    if norm in ("cnc", "cnc_mill", "cnc_milling", "3axis_cnc"):
        return "cnc_3axis"
    return norm


def audit_step_file(
    step_path: str | Path,
    tool_diameter_mm: float = 6.0,
    min_wall_mm: float = 1.0,
    manufacturing_process: str | None = None,
) -> AuditReport:
    """Audit a STEP file using build123d/OCCT, quiddity Rust AFR, and trimesh with process-aware DFM filtering."""
    path = Path(step_path)
    if not path.exists():
        raise FileNotFoundError(f"STEP file not found: {path}")

    norm_process = _normalize_process(manufacturing_process)
    skip_cnc_corner_dfm = norm_process in _NON_MILLING_PROCESSES

    findings: list[AuditFinding] = []
    imported = b3d.import_step(str(path))
    solids = _extract_solids(imported)

    # 1. B-Rep & Trimesh Validity
    mesh_summary: list[dict[str, Any]] = []
    for idx, solid in enumerate(solids):
        label = solid.label or f"solid_{idx}"
        brep_ok = bool(solid.is_valid() if callable(solid.is_valid) else solid.is_valid)
        vol = float(solid.volume)
        verts, tris = solid.tessellate(0.05)
        tm = trimesh.Trimesh(vertices=[(v.X, v.Y, v.Z) for v in verts], faces=tris)
        mesh_ok = bool(tm.is_watertight)
        mesh_summary.append(
            {
                "label": label,
                "brep_valid": brep_ok,
                "volume_mm3": round(vol, 3),
                "mesh_watertight": mesh_ok,
                "mesh_volume_mm3": round(float(tm.volume), 3),
            }
        )
        if not brep_ok or vol <= 0 or not mesh_ok:
            findings.append(
                AuditFinding(
                    rule_id="BREP-001",
                    severity=Severity.RED,
                    tier="Tier-B",
                    message=(
                        f"Solid '{label}' failed validity/watertight check "
                        f"(is_valid={brep_ok}, volume={vol:.3f} mm^3, watertight={mesh_ok})."
                    ),
                    face_ref=label,
                    remediation="Repair B-Rep shell topology and heal open faces before export.",
                )
            )

    if not any(f.rule_id == "BREP-001" for f in findings) and solids:
        findings.append(
            AuditFinding(
                rule_id="BREP-001",
                severity=Severity.GREEN,
                tier="Tier-B",
                message=f"All {len(solids)} solids passed OCCT B-Rep validity and trimesh watertightness checks.",
            )
        )

    # 2. Multi-Solid Interference Detection (mm^3)
    total_interference_mm3 = 0.0
    interfering_pairs: list[tuple[str, str, float]] = []
    for i in range(len(solids)):
        for j in range(i + 1, len(solids)):
            si, sj = solids[i], solids[j]
            if not _bboxes_overlap(si.bounding_box(), sj.bounding_box()):
                continue
            inter = si.intersect(sj)
            inter_solids = _extract_solids(inter)
            pair_vol = sum(float(s.volume) for s in inter_solids if s.volume > 0)
            if pair_vol > 1e-2:
                li = si.label or f"solid_{i}"
                lj = sj.label or f"solid_{j}"
                total_interference_mm3 += pair_vol
                interfering_pairs.append((li, lj, round(pair_vol, 3)))
                findings.append(
                    AuditFinding(
                        rule_id="ASM-INTERF-001",
                        severity=Severity.RED,
                        tier="Tier-B",
                        message=(
                            f"Solid interference between '{li}' and '{lj}': "
                            f"{pair_vol:.2f} mm^3 overlap volume."
                        ),
                        face_ref=f"{li}<->{lj}",
                        remediation="Adjust mate offsets or cut clearance relief to eliminate solid overlap.",
                    )
                )

    if not interfering_pairs and len(solids) > 1:
        findings.append(
            AuditFinding(
                rule_id="ASM-INTERF-001",
                severity=Severity.GREEN,
                tier="Tier-B",
                message="Zero multi-solid interference detected across assembly.",
            )
        )

    # 3. Quiddity Rust STEP AFR Feature Extraction
    manifest = quiddity.manifest(str(path))
    instances = manifest.get("instances", [])
    placements_by_product: dict[str, list[list[list[float]]]] = {}
    for inst in instances:
        placements_by_product.setdefault(inst["product"], []).append(inst.get("placement"))

    product_features: dict[str, dict[str, Any]] = {}
    if manifest.get("products"):
        for pid, res in quiddity.recognise_products(str(path), manifest):
            product_features[pid] = res
    else:
        product_features["p0"] = json.loads(quiddity.recognise(str(path)))

    all_holes: list[_HoleRecord] = []
    sharp_pockets: list[tuple[str, dict[str, Any]]] = []
    small_blends: list[tuple[str, float]] = []

    r_tool = tool_diameter_mm / 2.0
    r_130 = 1.3 * r_tool

    for pid, res in product_features.items():
        placements = placements_by_product.get(pid, [None])
        for placement in placements:
            for hole in res.get("holes", []):
                loc = _apply_placement(placement, tuple(hole["location"]), is_direction=False)
                ax = _normalize(
                    _apply_placement(placement, tuple(hole["axis"]), is_direction=True)
                )
                all_holes.append(
                    _HoleRecord(
                        product_id=pid,
                        origin=loc,
                        axis=ax,
                        diameter_mm=float(hole["diameter"]),
                        depth_mm=float(hole["depth"]),
                    )
                )

        for pocket in res.get("pockets", []):
            c_rad = pocket.get("corner_radius")
            if c_rad is None or pocket.get("rectangular_boundary"):
                sharp_pockets.append((pid, pocket))
            elif float(c_rad) < r_130:
                small_blends.append((pid, float(c_rad)))

        for blend in res.get("blends", []):
            if blend.get("side") == "concave":
                rad = float(blend["radius"])
                if rad < r_130:
                    small_blends.append((pid, rad))

    # 4. Coaxial Empty Fastener Hole Detection
    coaxial_empty_pairs: list[tuple[_HoleRecord, _HoleRecord]] = []
    for i in range(len(all_holes)):
        for j in range(i + 1, len(all_holes)):
            ha, hb = all_holes[i], all_holes[j]
            if ha.product_id == hb.product_id:
                continue
            if abs(_dot(ha.axis, hb.axis)) < 0.999:
                continue
            if abs(ha.diameter_mm - hb.diameter_mm) > 0.35:
                continue
            if _perp_distance_point_to_line(hb.origin, ha.origin, ha.axis) > 0.25:
                continue

            has_fastener = _fastener_occupies_hole(ha, solids) or _fastener_occupies_hole(
                hb, solids
            )
            if not has_fastener:
                coaxial_empty_pairs.append((ha, hb))
                findings.append(
                    AuditFinding(
                        rule_id="ASM-FASTENER-001",
                        severity=Severity.RED,
                        tier="Tier-B",
                        message=(
                            f"Coaxial empty fastener hole pair between {ha.product_id} and "
                            f"{hb.product_id} (Ø{ha.diameter_mm:.1f} mm at "
                            f"({ha.origin[0]:.1f}, {ha.origin[1]:.1f}, {ha.origin[2]:.1f})) "
                            "has no seated bolt/pin solid."
                        ),
                        face_ref=f"{ha.product_id}/{hb.product_id}@({ha.origin[0]:.1f},{ha.origin[1]:.1f})",
                        remediation="Insert matching ISO metric fastener / dowel pin into coaxial hole pair.",
                    )
                )

    if not coaxial_empty_pairs and len(all_holes) >= 2:
        findings.append(
            AuditFinding(
                rule_id="ASM-FASTENER-001",
                severity=Severity.GREEN,
                tier="Tier-B",
                message="All coaxial fastener hole pairs are populated with hardware solids.",
            )
        )

    # 5. Process-Aware DFM Flags: CNC Corner Checks (when applicable) & Wall Thickness Checks
    if skip_cnc_corner_dfm:
        findings.append(
            AuditFinding(
                rule_id="DFM-PROCESS-001",
                severity=Severity.GREEN,
                tier="Tier-A",
                message=(
                    f"Skipped CNC rotating-endmill internal pocket corner checks (DFM-CORNER-001/130) "
                    f"because manufacturing_process='{norm_process}' does not require rotating endmill clearance; "
                    f"enforcing BREP-001 watertightness and min_wall_mm >= {min_wall_mm:.2f} mm."
                ),
            )
        )
    else:
        for pid, pocket in sharp_pockets:
            findings.append(
                AuditFinding(
                    rule_id="DFM-CORNER-001",
                    severity=Severity.RED,
                    tier="Tier-A",
                    message=(
                        f"Product '{pid}' contains an unfilleted sharp internal pocket corner "
                        f"({pocket.get('length', 0):.1f} x {pocket.get('width', 0):.1f} mm, R=0); "
                        "cannot be milled with a rotating endmill."
                    ),
                    face_ref=pid,
                    remediation=f"Add internal vertical corner fillets >= {r_130:.2f} mm (130% of R_tool={r_tool:.2f} mm).",
                )
            )

        for pid, rad in small_blends:
            sev = Severity.RED if rad < r_tool else Severity.YELLOW
            findings.append(
                AuditFinding(
                    rule_id="DFM-CORNER-130",
                    severity=sev,
                    tier="Tier-A",
                    message=(
                        f"Product '{pid}' concave corner radius R={rad:.2f} mm is below 130% "
                        f"rule limit ({r_130:.2f} mm for Ø{tool_diameter_mm:.1f} mm cutter)."
                    ),
                    face_ref=pid,
                    remediation=f"Increase fillet radius to >= {r_130:.2f} mm or select a smaller cutter.",
                )
            )

        if not sharp_pockets and not small_blends:
            findings.append(
                AuditFinding(
                    rule_id="DFM-CORNER-130",
                    severity=Severity.GREEN,
                    tier="Tier-A",
                    message=f"All internal pocket corners satisfy the 130% tool-radius rule (R >= {r_130:.2f} mm).",
                )
            )

    thin_wall_hits: list[tuple[str, float]] = []
    for idx, solid in enumerate(solids):
        label = solid.label or f"solid_{idx}"
        gaps = _find_thin_walls_occt(solid, label, min_wall_mm=min_wall_mm)
        for gap in gaps:
            thin_wall_hits.append((label, gap))
            wall_reason = (
                f"insufficient perimeters/wall rigidity for '{norm_process}'."
                if skip_cnc_corner_dfm
                else "risks clamp deflection and milling chatter."
            )
            findings.append(
                AuditFinding(
                    rule_id="DFM-WALL-001",
                    severity=Severity.RED,
                    tier="Tier-B",
                    message=(
                        f"Solid '{label}' has a thin wall of {gap:.3f} mm (< {min_wall_mm:.2f} mm limit); "
                        f"{wall_reason}"
                    ),
                    face_ref=label,
                    remediation=f"Increase wall thickness to >= {min_wall_mm:.2f} mm or add stiffening ribs.",
                )
            )

    if not thin_wall_hits and solids:
        findings.append(
            AuditFinding(
                rule_id="DFM-WALL-001",
                severity=Severity.GREEN,
                tier="Tier-B",
                message=f"No thin walls (< {min_wall_mm:.2f} mm) detected.",
            )
        )

    feature_counts = {
        pid: {
            "holes": len(res.get("holes", [])),
            "pockets": len(res.get("pockets", [])),
            "blends": len(res.get("blends", [])),
            "fillets": len(res.get("fillets", [])),
            "chamfers": len(res.get("chamfers", [])),
            "thin_wall_bodies": len(res.get("thin_wall_bodies", [])),
        }
        for pid, res in product_features.items()
    }

    return AuditReport(
        target=path.name,
        findings=findings,
        metadata={
            "manufacturing_process": norm_process,
            "skip_cnc_corner_dfm": skip_cnc_corner_dfm,
            "min_wall_mm": min_wall_mm,
            "solid_count": len(solids),
            "total_interference_mm3": round(total_interference_mm3, 3),
            "coaxial_empty_hole_pairs": len(coaxial_empty_pairs),
            "thin_wall_count": len(thin_wall_hits),
            "sharp_pocket_count": len(sharp_pockets),
            "quiddity_features": feature_counts,
            "mesh_checks": mesh_summary,
        },
    )
