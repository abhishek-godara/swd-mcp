"""Pre-Made STEP Assembly Context Map & Ripple-Effect Change-Impact Engine."""

import json
import math
from pathlib import Path
import re
from typing import Any, Literal

import build123d as b3d
from OCP.BRepAdaptor import BRepAdaptor_Surface
from pydantic import BaseModel, Field
import quiddity

from sw_cad_ai.bridge.solidworks_bridge import SolidWorksAssemblyMatesResult


class CylinderFeatureRecord(BaseModel):
    """Recognized cylindrical hole or external boss/shaft on a component solid."""

    solid_id: str
    feature_kind: Literal["hole", "shaft_or_boss"]
    origin_mm: tuple[float, float, float]
    axis: tuple[float, float, float]
    diameter_mm: float


class AssemblyComponentContext(BaseModel):
    """Geometric & topological summary of a single solid in a pre-made assembly."""

    solid_id: str
    label: str
    volume_mm3: float
    centroid_mm: tuple[float, float, float]
    bbox_min_mm: tuple[float, float, float]
    bbox_max_mm: tuple[float, float, float]
    is_fastener_candidate: bool = False
    cylindrical_features: list[CylinderFeatureRecord] = Field(default_factory=list)


class AdjacencyEdge(BaseModel):
    """Pairwise spatial relationship between two solids in the assembly."""

    solid_a: str
    solid_b: str
    relation: Literal["INTERFERING", "TOUCHING", "CLEARANCE"]
    min_distance_mm: float
    interference_volume_mm3: float = 0.0


class CoaxialInterfaceRecord(BaseModel):
    """Coaxial or near-coaxial hole/shaft alignment pair across two solids."""

    interface_id: str
    solid_a: str
    solid_b: str
    kind_a: str
    kind_b: str
    diameter_a_mm: float
    diameter_b_mm: float
    axis_offset_mm: float
    status: Literal["ALIGNED", "MISALIGNED", "DIAMETER_MISMATCH"]
    midpoint_mm: tuple[float, float, float]


class AssemblyContextMap(BaseModel):
    """Complete B-Rep, adjacency, and interface context map of a STEP assembly."""

    target: str
    solid_count: int
    components: list[AssemblyComponentContext] = Field(default_factory=list)
    adjacency_graph: list[AdjacencyEdge] = Field(default_factory=list)
    coaxial_interfaces: list[CoaxialInterfaceRecord] = Field(default_factory=list)
    interfering_pairs_count: int = 0
    misaligned_interfaces_count: int = 0
    quiddity_summary: dict[str, Any] = Field(default_factory=dict)


class ChangeImpactStep(BaseModel):
    """Ordered engineering action required to apply an assembly change cleanly."""

    step_number: int
    target_solid_or_mate: str
    action: str
    reason: str


class ChangeImpactPlan(BaseModel):
    """Ripple-effect change-impact analysis across parts, holes, and mates."""

    change_request: str
    change_type: Literal["dimension_edit", "add_part", "resolve_mate_conflict", "general_edit"]
    blast_radius: Literal["LOW", "MEDIUM", "HIGH"]
    primary_affected_parts: list[str] = Field(default_factory=list)
    secondary_affected_parts: list[str] = Field(default_factory=list)
    affected_coaxial_interfaces: list[CoaxialInterfaceRecord] = Field(default_factory=list)
    existing_conflicts_to_resolve: list[str] = Field(default_factory=list)
    recommended_shared_variables: list[str] = Field(default_factory=list)
    ripple_steps: list[ChangeImpactStep] = Field(default_factory=list)


def _norm3(vec: tuple[float, float, float]) -> tuple[float, float, float]:
    mag = math.sqrt(vec[0] ** 2 + vec[1] ** 2 + vec[2] ** 2)
    if mag < 1e-12:
        return (0.0, 0.0, 1.0)
    return (vec[0] / mag, vec[1] / mag, vec[2] / mag)


def _dot3(a: tuple[float, float, float], b: tuple[float, float, float]) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _perp_distance(
    pt: tuple[float, float, float],
    line_pt: tuple[float, float, float],
    line_dir: tuple[float, float, float],
) -> float:
    dx, dy, dz = pt[0] - line_pt[0], pt[1] - line_pt[1], pt[2] - line_pt[2]
    proj = dx * line_dir[0] + dy * line_dir[1] + dz * line_dir[2]
    rx = dx - proj * line_dir[0]
    ry = dy - proj * line_dir[1]
    rz = dz - proj * line_dir[2]
    return math.sqrt(rx * rx + ry * ry + rz * rz)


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


def _bboxes_within_margin(a: b3d.BoundBox, b: b3d.BoundBox, margin: float) -> bool:
    return (
        a.max.X + margin >= b.min.X
        and b.max.X + margin >= a.min.X
        and a.max.Y + margin >= b.min.Y
        and b.max.Y + margin >= a.min.Y
        and a.max.Z + margin >= b.min.Z
        and b.max.Z + margin >= a.min.Z
    )


def _extract_cylinder_features(solid_id: str, solid: b3d.Solid) -> tuple[list[CylinderFeatureRecord], bool]:
    """Extract internal holes & external shafts from OCCT faces + classify fasteners."""
    records: list[CylinderFeatureRecord] = []
    seen_keys: set[tuple[int, int, int, int]] = set()
    cyl_radii: list[float] = []
    face_types = {f.geom_type for f in solid.faces()}

    for face in solid.faces():
        if face.geom_type != b3d.GeomType.CYLINDER:
            continue
        surf = BRepAdaptor_Surface(face.wrapped).Cylinder()
        radius = float(surf.Radius())
        cyl_radii.append(radius)
        loc = surf.Location().Coord()
        ax = _norm3(tuple(float(v) for v in surf.Axis().Direction().Coord()))
        origin = (float(loc[0]), float(loc[1]), float(loc[2]))

        # Determine hole (inward normal) vs shaft/boss (outward normal)
        pt = face.center()
        n_vec = face.normal_at()
        radial = (
            pt.X - origin[0] - ((pt.X - origin[0]) * ax[0] + (pt.Y - origin[1]) * ax[1] + (pt.Z - origin[2]) * ax[2]) * ax[0],
            pt.Y - origin[1] - ((pt.X - origin[0]) * ax[0] + (pt.Y - origin[1]) * ax[1] + (pt.Z - origin[2]) * ax[2]) * ax[1],
            pt.Z - origin[2] - ((pt.X - origin[0]) * ax[0] + (pt.Y - origin[1]) * ax[1] + (pt.Z - origin[2]) * ax[2]) * ax[2],
        )
        kind: Literal["hole", "shaft_or_boss"] = (
            "hole" if _dot3(radial, (n_vec.X, n_vec.Y, n_vec.Z)) < 0.0 else "shaft_or_boss"
        )

        # Deduplicate split cylindrical half-faces sharing the same axis and radius
        proj = origin[0] * ax[0] + origin[1] * ax[1] + origin[2] * ax[2]
        perp_pt = (origin[0] - proj * ax[0], origin[1] - proj * ax[1], origin[2] - proj * ax[2])
        dedup_key = (
            round(perp_pt[0] * 10),
            round(perp_pt[1] * 10),
            round(perp_pt[2] * 10),
            round(radius * 20),
        )
        if dedup_key in seen_keys:
            continue
        seen_keys.add(dedup_key)

        records.append(
            CylinderFeatureRecord(
                solid_id=solid_id,
                feature_kind=kind,
                origin_mm=(round(pt.X, 3), round(pt.Y, 3), round(pt.Z, 3)),
                axis=(round(ax[0], 5), round(ax[1], 5), round(ax[2], 5)),
                diameter_mm=round(2.0 * radius, 3),
            )
        )

    is_fastener = (
        face_types.issubset({b3d.GeomType.PLANE, b3d.GeomType.CYLINDER, b3d.GeomType.CONE, b3d.GeomType.TORUS})
        and len(cyl_radii) >= 2
        and max(cyl_radii) >= min(cyl_radii) * 1.25
        and min(cyl_radii) <= 15.0
    )
    return records, is_fastener


def inspect_assembly_context(
    step_path: str | Path,
    *,
    contact_tol_mm: float = 0.05,
    clearance_horizon_mm: float = 5.0,
    coaxial_misalignment_horizon_mm: float = 4.0,
) -> AssemblyContextMap:
    """Build a complete Assembly Context Map from a pre-made STEP assembly."""
    path = Path(step_path)
    if not path.exists():
        raise FileNotFoundError(f"STEP file not found: {path}")

    imported = b3d.import_step(str(path))
    solids = _extract_solids(imported)

    manifest = quiddity.manifest(str(path))
    product_names = [p.get("name") for p in manifest.get("products", []) if p.get("name")]
    quiddity_summary: dict[str, Any] = {
        "products_count": len(manifest.get("products", [])),
        "instances_count": len(manifest.get("instances", [])),
        "product_names": product_names,
    }
    try:
        if manifest.get("products"):
            quiddity_summary["features_by_product"] = {
                pid: {
                    "holes": len(res.get("holes", [])),
                    "pockets": len(res.get("pockets", [])),
                    "blends": len(res.get("blends", [])),
                }
                for pid, res in quiddity.recognise_products(str(path), manifest)
            }
        else:
            raw = json.loads(quiddity.recognise(str(path)))
            quiddity_summary["features_by_product"] = {
                "p0": {
                    "holes": len(raw.get("holes", [])),
                    "pockets": len(raw.get("pockets", [])),
                    "blends": len(raw.get("blends", [])),
                }
            }
    except Exception:
        pass

    components: list[AssemblyComponentContext] = []
    bboxes: list[b3d.BoundBox] = []
    all_cyls: list[CylinderFeatureRecord] = []

    for idx, solid in enumerate(solids):
        sid = f"solid_{idx}"
        label = solid.label or (product_names[idx] if idx < len(product_names) else sid)
        bb = solid.bounding_box()
        bboxes.append(bb)
        center = solid.center()
        cyls, is_fastener = _extract_cylinder_features(sid, solid)
        all_cyls.extend(cyls)
        components.append(
            AssemblyComponentContext(
                solid_id=sid,
                label=label,
                volume_mm3=round(float(solid.volume), 3),
                centroid_mm=(round(center.X, 3), round(center.Y, 3), round(center.Z, 3)),
                bbox_min_mm=(round(bb.min.X, 3), round(bb.min.Y, 3), round(bb.min.Z, 3)),
                bbox_max_mm=(round(bb.max.X, 3), round(bb.max.Y, 3), round(bb.max.Z, 3)),
                is_fastener_candidate=is_fastener,
                cylindrical_features=cyls,
            )
        )

    adjacency: list[AdjacencyEdge] = []
    for i in range(len(solids)):
        for j in range(i + 1, len(solids)):
            if not _bboxes_within_margin(bboxes[i], bboxes[j], clearance_horizon_mm):
                continue
            si, sj = solids[i], solids[j]
            overlap_vol = 0.0
            if _bboxes_within_margin(bboxes[i], bboxes[j], -1e-3):
                inter = si.intersect(sj)
                overlap_vol = sum(float(s.volume) for s in _extract_solids(inter) if s.volume > 0.0)

            if overlap_vol > 1e-2:
                adjacency.append(
                    AdjacencyEdge(
                        solid_a=components[i].solid_id,
                        solid_b=components[j].solid_id,
                        relation="INTERFERING",
                        min_distance_mm=0.0,
                        interference_volume_mm3=round(overlap_vol, 3),
                    )
                )
            else:
                dist = float(si.distance_to(sj))
                if dist <= contact_tol_mm:
                    rel: Literal["TOUCHING", "CLEARANCE"] = "TOUCHING"
                elif dist <= clearance_horizon_mm:
                    rel = "CLEARANCE"
                else:
                    continue
                adjacency.append(
                    AdjacencyEdge(
                        solid_a=components[i].solid_id,
                        solid_b=components[j].solid_id,
                        relation=rel,
                        min_distance_mm=round(dist, 4),
                        interference_volume_mm3=0.0,
                    )
                )

    adjacent_pairs = {tuple(sorted((e.solid_a, e.solid_b))) for e in adjacency}

    coaxial_interfaces: list[CoaxialInterfaceRecord] = []
    for i in range(len(all_cyls)):
        for j in range(i + 1, len(all_cyls)):
            ca, cb = all_cyls[i], all_cyls[j]
            if ca.solid_id == cb.solid_id:
                continue
            # Ignore two solid shafts unless at least one is a hole or solids touch/overlap
            pair_key = tuple(sorted((ca.solid_id, cb.solid_id)))
            if ca.feature_kind == "shaft_or_boss" and cb.feature_kind == "shaft_or_boss":
                continue
            if pair_key not in adjacent_pairs:
                continue
            if abs(_dot3(ca.axis, cb.axis)) < 0.995:
                continue

            offset_mm = _perp_distance(cb.origin_mm, ca.origin_mm, ca.axis)
            if offset_mm > coaxial_misalignment_horizon_mm:
                continue

            dia_diff = abs(ca.diameter_mm - cb.diameter_mm)
            if offset_mm > 0.15:
                status: Literal["ALIGNED", "MISALIGNED", "DIAMETER_MISMATCH"] = "MISALIGNED"
            elif ca.feature_kind == cb.feature_kind and dia_diff > 0.5:
                status = "DIAMETER_MISMATCH"
            elif ca.feature_kind != cb.feature_kind and dia_diff > 1.2:
                status = "DIAMETER_MISMATCH"
            else:
                status = "ALIGNED"

            mid = (
                round((ca.origin_mm[0] + cb.origin_mm[0]) / 2.0, 3),
                round((ca.origin_mm[1] + cb.origin_mm[1]) / 2.0, 3),
                round((ca.origin_mm[2] + cb.origin_mm[2]) / 2.0, 3),
            )
            coaxial_interfaces.append(
                CoaxialInterfaceRecord(
                    interface_id=f"IFACE_{len(coaxial_interfaces) + 1}",
                    solid_a=ca.solid_id,
                    solid_b=cb.solid_id,
                    kind_a=ca.feature_kind,
                    kind_b=cb.feature_kind,
                    diameter_a_mm=ca.diameter_mm,
                    diameter_b_mm=cb.diameter_mm,
                    axis_offset_mm=round(offset_mm, 4),
                    status=status,
                    midpoint_mm=mid,
                )
            )

    return AssemblyContextMap(
        target=path.name,
        solid_count=len(components),
        components=components,
        adjacency_graph=adjacency,
        coaxial_interfaces=coaxial_interfaces,
        interfering_pairs_count=sum(1 for e in adjacency if e.relation == "INTERFERING"),
        misaligned_interfaces_count=sum(1 for c in coaxial_interfaces if c.status != "ALIGNED"),
        quiddity_summary=quiddity_summary,
    )


def _match_target_solids(
    context: AssemblyContextMap,
    change_request: str,
    target_solid_id: str | None,
) -> list[str]:
    if target_solid_id:
        matching = [c.solid_id for c in context.components if target_solid_id in (c.solid_id, c.label)]
        if matching:
            return matching

    lower = change_request.lower()
    matched: list[str] = []
    for comp in context.components:
        if comp.solid_id.lower() in lower or comp.label.lower() in lower:
            matched.append(comp.solid_id)

    # Check if change refers to fasteners/bolts/pins/holes with diameter hint
    if not matched and any(k in lower for k in ("bolt", "pin", "hole", "fastener", "shaft", "bearing", "m6", "m8", "m4")):
        for iface in context.coaxial_interfaces:
            for sid in (iface.solid_a, iface.solid_b):
                if sid not in matched:
                    matched.append(sid)

    if not matched and context.components:
        # Default to parts with existing conflicts, or first structural component
        for edge in context.adjacency_graph:
            if edge.relation == "INTERFERING":
                for sid in (edge.solid_a, edge.solid_b):
                    if sid not in matched:
                        matched.append(sid)
        if not matched:
            matched.append(context.components[0].solid_id)

    return matched


def plan_assembly_change(
    assembly_context: AssemblyContextMap,
    change_request: str,
    *,
    target_solid_id: str | None = None,
    sw_mates: SolidWorksAssemblyMatesResult | None = None,
) -> ChangeImpactPlan:
    """Compute ripple effects across parts, holes, alignments, and mates for an assembly change."""
    lower = change_request.lower()
    if any(k in lower for k in ("conflict", "overdefined", "misalign", "interfere", "fix mate", "repair")):
        change_type: Literal["dimension_edit", "add_part", "resolve_mate_conflict", "general_edit"] = "resolve_mate_conflict"
    elif any(k in lower for k in ("add ", "insert ", "mount a ", "new bracket", "new cover", "add cover")):
        change_type = "add_part"
    elif re.search(r"\d+(?:\.\d+)?\s*(?:mm|x)\b", lower) or any(
        k in lower for k in ("resize", "scale", "diameter", "thickness", "offset", "move", "enlarge", "shrink")
    ):
        change_type = "dimension_edit"
    else:
        change_type = "general_edit"

    primary = _match_target_solids(assembly_context, change_request, target_solid_id)
    primary_set = set(primary)

    # 1-hop adjacency traversal for ripple-affected secondary parts
    secondary_set: set[str] = set()
    for edge in assembly_context.adjacency_graph:
        if edge.solid_a in primary_set and edge.solid_b not in primary_set:
            secondary_set.add(edge.solid_b)
        elif edge.solid_b in primary_set and edge.solid_a not in primary_set:
            secondary_set.add(edge.solid_a)

    affected_set = primary_set | secondary_set
    affected_ifaces = [
        iface
        for iface in assembly_context.coaxial_interfaces
        if iface.solid_a in affected_set or iface.solid_b in affected_set
    ]

    existing_conflicts: list[str] = []
    for edge in assembly_context.adjacency_graph:
        if edge.relation == "INTERFERING":
            existing_conflicts.append(
                f"Solid interference {edge.solid_a} <-> {edge.solid_b}: {edge.interference_volume_mm3:.2f} mm^3 overlap."
            )
    for iface in assembly_context.coaxial_interfaces:
        if iface.status == "MISALIGNED":
            existing_conflicts.append(
                f"Misaligned coaxial interface {iface.interface_id} ({iface.solid_a} <-> {iface.solid_b}): "
                f"centerline offset {iface.axis_offset_mm:.3f} mm."
            )
        elif iface.status == "DIAMETER_MISMATCH":
            existing_conflicts.append(
                f"Coaxial diameter mismatch {iface.interface_id} ({iface.solid_a}: Ø{iface.diameter_a_mm:.2f} vs "
                f"{iface.solid_b}: Ø{iface.diameter_b_mm:.2f} mm)."
            )

    if sw_mates is not None and sw_mates.conflict_resolutions:
        existing_conflicts.extend(sw_mates.conflict_resolutions)

    recommended_vars: list[str] = []
    if affected_ifaces:
        recommended_vars.append("D_Interface_Fastener_Or_Pin")
    if change_type == "dimension_edit":
        recommended_vars.append("Scale_Factor_Or_Datum_Offset")
    if any(e.relation == "INTERFERING" for e in assembly_context.adjacency_graph):
        recommended_vars.append("Datum_Face_Clearance_Offset")

    steps: list[ChangeImpactStep] = []
    step_no = 1
    if existing_conflicts:
        steps.append(
            ChangeImpactStep(
                step_number=step_no,
                target_solid_or_mate="Pre-existing Assembly Conflicts",
                action="Resolve interfering solids / misaligned coaxial interfaces before applying new edits.",
                reason="; ".join(existing_conflicts[:3]),
            )
        )
        step_no += 1

    for sid in primary:
        steps.append(
            ChangeImpactStep(
                step_number=step_no,
                target_solid_or_mate=sid,
                action=f"Apply requested '{change_type}' change on primary part '{sid}' via Master Skeleton / Global Variable.",
                reason=f"Directly targeted by request: '{change_request}'.",
            )
        )
        step_no += 1

    for iface in affected_ifaces:
        steps.append(
            ChangeImpactStep(
                step_number=step_no,
                target_solid_or_mate=f"{iface.interface_id} ({iface.solid_a} <-> {iface.solid_b})",
                action=(
                    f"Update coupled bore/shaft diameters (currently Ø{iface.diameter_a_mm:.2f} / Ø{iface.diameter_b_mm:.2f} mm) "
                    f"and preserve coaxial alignment (offset={iface.axis_offset_mm:.3f} mm)."
                ),
                reason="Coaxial interface couples primary and adjacent parts across assembly boundary.",
            )
        )
        step_no += 1

    for sid in sorted(secondary_set):
        if not any(s.target_solid_or_mate == sid for s in steps):
            steps.append(
                ChangeImpactStep(
                    step_number=step_no,
                    target_solid_or_mate=sid,
                    action=f"Verify clearance, mate planes, and fastener access on adjacent part '{sid}'.",
                    reason="Adjacent via touching/interference/clearance edge in Assembly Context Map.",
                )
            )
            step_no += 1

    steps.append(
        ChangeImpactStep(
            step_number=step_no,
            target_solid_or_mate="Assembly Verification Gate",
            action="Re-export STEP and run audit_step_file + audit_kinematics_and_access (plus inspect_solidworks_active if live).",
            reason="Confirm 0.0 mm^3 interference, valid Screw-Theory mobility, and unobstructed wrench access.",
        )
    )

    total = max(1, assembly_context.solid_count)
    ratio = len(affected_set) / total
    if ratio >= 0.65 or len(existing_conflicts) >= 2:
        blast: Literal["LOW", "MEDIUM", "HIGH"] = "HIGH"
    elif ratio >= 0.35 or len(affected_ifaces) >= 1:
        blast = "MEDIUM"
    else:
        blast = "LOW"

    return ChangeImpactPlan(
        change_request=change_request,
        change_type=change_type,
        blast_radius=blast,
        primary_affected_parts=primary,
        secondary_affected_parts=sorted(secondary_set),
        affected_coaxial_interfaces=affected_ifaces,
        existing_conflicts_to_resolve=existing_conflicts,
        recommended_shared_variables=recommended_vars,
        ripple_steps=steps,
    )
