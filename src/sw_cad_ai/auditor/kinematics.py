"""Screw-Theory Constraint Jacobian SVD diagnostics for CAD assemblies."""

from enum import StrEnum
import math
from typing import Literal

import numpy as np
from pydantic import BaseModel, Field
import scipy.linalg

from sw_cad_ai.auditor.models import AuditFinding, AuditReport, Severity


class MateType(StrEnum):
    """Supported kinematic mate types mapped to Plucker constraint wrench subspaces."""

    PLANAR_COINCIDENT = "planar_coincident"
    COINCIDENT = "coincident"
    DISTANCE = "distance"
    CONCENTRIC = "concentric"
    CYLINDRICAL = "cylindrical"
    REVOLUTE = "revolute"
    HINGE = "hinge"
    SPHERICAL = "spherical"
    BALL = "ball"
    PRISMATIC = "prismatic"
    SLIDER = "slider"
    RIGID = "rigid"
    LOCK = "lock"
    PARALLEL = "parallel"
    PERPENDICULAR = "perpendicular"
    ANGLE = "angle"


class AssemblyBody(BaseModel):
    """Rigid body node in the assembly datum/liaison graph."""

    body_id: str
    grounded: bool = False
    centroid_mm: tuple[float, float, float] = (0.0, 0.0, 0.0)


class AssemblyMate(BaseModel):
    """Geometric mate constraint between two assembly bodies in world coordinates."""

    mate_id: str
    mate_type: MateType
    body_a: str
    body_b: str
    point_a_mm: tuple[float, float, float] = (0.0, 0.0, 0.0)
    axis_a: tuple[float, float, float] = (0.0, 0.0, 1.0)
    point_b_mm: tuple[float, float, float] | None = None
    axis_b: tuple[float, float, float] | None = None
    alignment: Literal["aligned", "anti_aligned", "any"] = "any"
    distance_mm: float = 0.0
    angle_deg: float = 0.0


class UnrestrainedDof(BaseModel):
    """Single unrestrained twist basis vector extracted from ker(Jc)."""

    mode_index: int
    body_twists: dict[str, list[float]]
    description: str


class MateResidualInfo(BaseModel):
    """Per-mate geometric residual breakdown at the evaluated assembly configuration."""

    mate_id: str
    mate_type: MateType
    row_count: int
    residual_norm: float
    positional_residual_mm: float
    angular_residual_rad: float


class KinematicsReport(BaseModel):
    """Structured Screw-Theory Constraint Jacobian SVD diagnostics result."""

    body_count: int
    non_grounded_bodies: list[str]
    mate_count: int
    constraint_rows: int
    jacobian_rank: int
    mobility: int
    redundant_constraints: int
    residual_norm: float
    incompatible_residual_norm: float
    smallest_nonzero_singular_value: float | None = None
    singular_values: list[float] = Field(default_factory=list)
    redundant_mate_ids: list[str] = Field(default_factory=list)
    unrestrained_dofs: list[UnrestrainedDof] = Field(default_factory=list)
    mate_residuals: list[MateResidualInfo] = Field(default_factory=list)
    classification: Literal[
        "STATIC_MINIMAL",
        "MECHANISM_VALID",
        "BENIGN_REDUNDANCY",
        "CONTRADICTORY_MATES",
        "UNSATISFIED_MATES",
        "MOBILITY_MISMATCH",
    ]
    audit_report: AuditReport


def _unit_vec(vec: tuple[float, float, float]) -> np.ndarray:
    arr = np.asarray(vec, dtype=float)
    mag = float(np.linalg.norm(arr))
    if mag < 1e-12:
        raise ValueError(f"Zero-length direction vector cannot be normalized: {vec}")
    return arr / mag


def _orthonormal_basis(axis: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Return (t1, t2, n) right-handed orthonormal frame with n = unit(axis)."""
    n = axis / float(np.linalg.norm(axis))
    ref = np.array([1.0, 0.0, 0.0]) if abs(n[0]) < 0.85 else np.array([0.0, 1.0, 0.0])
    t1 = np.cross(n, ref)
    t1 = t1 / float(np.linalg.norm(t1))
    t2 = np.cross(n, t1)
    t2 = t2 / float(np.linalg.norm(t2))
    return t1, t2, n


def _angular_residual_vec(
    axis_a: np.ndarray,
    axis_b: np.ndarray,
    alignment: Literal["aligned", "anti_aligned", "any"],
) -> np.ndarray:
    if alignment == "aligned":
        return axis_a - axis_b
    if alignment == "anti_aligned":
        return axis_a + axis_b
    diff = axis_a - axis_b
    summ = axis_a + axis_b
    return diff if float(np.linalg.norm(diff)) <= float(np.linalg.norm(summ)) else summ


def _build_mate_rows_and_residual(
    mate: AssemblyMate,
    body_index: dict[str, int],
    n_non_grounded: int,
    length_scale_mm: float,
) -> tuple[np.ndarray, np.ndarray, float, float]:
    """Build scaled Plucker constraint rows and geometric residuals for a single mate.

    Generalized coordinates per non-grounded body b: [wx, wy, wz, vx_scaled, vy_scaled, vz_scaled]
    where v_scaled = v_origin_mm / length_scale_mm.
    """
    p_a = np.asarray(mate.point_a_mm, dtype=float)
    p_b = np.asarray(mate.point_b_mm if mate.point_b_mm is not None else mate.point_a_mm, dtype=float)
    a_a = _unit_vec(mate.axis_a)
    if mate.axis_b is not None:
        a_b = _unit_vec(mate.axis_b)
    elif mate.alignment == "anti_aligned":
        a_b = -a_a
    else:
        a_b = a_a

    p_a_scaled = p_a / length_scale_mm
    p_b_scaled = p_b / length_scale_mm

    rows: list[np.ndarray] = []
    pos_residuals_mm: list[float] = []
    ang_residuals_rad: list[float] = []
    total_residuals: list[float] = []

    idx_a = body_index.get(mate.body_a)
    idx_b = body_index.get(mate.body_b)

    def add_translational_row(dir_vec: np.ndarray, target_offset_mm: float = 0.0) -> None:
        row = np.zeros(6 * n_non_grounded, dtype=float)
        if idx_a is not None:
            col = 6 * idx_a
            row[col : col + 3] = np.cross(p_a_scaled, dir_vec)
            row[col + 3 : col + 6] = dir_vec
        if idx_b is not None:
            col = 6 * idx_b
            row[col : col + 3] = -np.cross(p_b_scaled, dir_vec)
            row[col + 3 : col + 6] = -dir_vec
        rows.append(row)
        err_mm = float(np.dot(dir_vec, p_a - p_b) - target_offset_mm)
        pos_residuals_mm.append(err_mm)
        total_residuals.append(err_mm)

    def add_rotational_row(rot_axis: np.ndarray, ang_err_rad: float) -> None:
        row = np.zeros(6 * n_non_grounded, dtype=float)
        if idx_a is not None:
            col = 6 * idx_a
            row[col : col + 3] = rot_axis
        if idx_b is not None:
            col = 6 * idx_b
            row[col : col + 3] = -rot_axis
        rows.append(row)
        ang_residuals_rad.append(ang_err_rad)
        # Scale angular error into comparable mm-equivalent residual at assembly scale
        # while also keeping raw radian error tracked separately.
        total_residuals.append(ang_err_rad * 10.0)

    t1, t2, n_a = _orthonormal_basis(a_a)
    mtype = mate.mate_type

    if mtype in (MateType.PLANAR_COINCIDENT, MateType.COINCIDENT, MateType.DISTANCE):
        target_d = mate.distance_mm if mtype == MateType.DISTANCE else 0.0
        add_translational_row(n_a, target_offset_mm=target_d)
        ang_vec = _angular_residual_vec(a_a, a_b, mate.alignment)
        add_rotational_row(t1, float(np.dot(ang_vec, t1)))
        add_rotational_row(t2, float(np.dot(ang_vec, t2)))

    elif mtype in (MateType.CONCENTRIC, MateType.CYLINDRICAL):
        add_translational_row(t1, target_offset_mm=0.0)
        add_translational_row(t2, target_offset_mm=0.0)
        ang_vec = _angular_residual_vec(a_a, a_b, mate.alignment)
        add_rotational_row(t1, float(np.dot(ang_vec, t1)))
        add_rotational_row(t2, float(np.dot(ang_vec, t2)))

    elif mtype in (MateType.REVOLUTE, MateType.HINGE):
        add_translational_row(t1, target_offset_mm=0.0)
        add_translational_row(t2, target_offset_mm=0.0)
        add_translational_row(n_a, target_offset_mm=0.0)
        ang_vec = _angular_residual_vec(a_a, a_b, mate.alignment)
        add_rotational_row(t1, float(np.dot(ang_vec, t1)))
        add_rotational_row(t2, float(np.dot(ang_vec, t2)))

    elif mtype in (MateType.SPHERICAL, MateType.BALL):
        add_translational_row(np.array([1.0, 0.0, 0.0]), target_offset_mm=0.0)
        add_translational_row(np.array([0.0, 1.0, 0.0]), target_offset_mm=0.0)
        add_translational_row(np.array([0.0, 0.0, 1.0]), target_offset_mm=0.0)

    elif mtype in (MateType.PRISMATIC, MateType.SLIDER):
        add_translational_row(t1, target_offset_mm=0.0)
        add_translational_row(t2, target_offset_mm=0.0)
        ang_vec = _angular_residual_vec(a_a, a_b, mate.alignment)
        add_rotational_row(t1, float(np.dot(ang_vec, t1)))
        add_rotational_row(t2, float(np.dot(ang_vec, t2)))
        # Lock axial twist about n_a using orthogonal secondary direction residual
        add_rotational_row(n_a, 0.0)

    elif mtype in (MateType.RIGID, MateType.LOCK):
        add_translational_row(np.array([1.0, 0.0, 0.0]), target_offset_mm=0.0)
        add_translational_row(np.array([0.0, 1.0, 0.0]), target_offset_mm=0.0)
        add_translational_row(np.array([0.0, 0.0, 1.0]), target_offset_mm=0.0)
        ang_vec = _angular_residual_vec(a_a, a_b, mate.alignment)
        add_rotational_row(t1, float(np.dot(ang_vec, t1)))
        add_rotational_row(t2, float(np.dot(ang_vec, t2)))
        add_rotational_row(n_a, 0.0)

    elif mtype == MateType.PARALLEL:
        ang_vec = _angular_residual_vec(a_a, a_b, mate.alignment)
        add_rotational_row(t1, float(np.dot(ang_vec, t1)))
        add_rotational_row(t2, float(np.dot(ang_vec, t2)))

    elif mtype == MateType.PERPENDICULAR:
        cross = np.cross(a_a, a_b)
        rot_axis = cross / float(np.linalg.norm(cross)) if np.linalg.norm(cross) > 1e-9 else t1
        dot_val = float(np.clip(np.dot(a_a, a_b), -1.0, 1.0))
        ang_err = math.acos(dot_val) - (math.pi / 2.0)
        add_rotational_row(rot_axis, ang_err)

    elif mtype == MateType.ANGLE:
        cross = np.cross(a_a, a_b)
        rot_axis = cross / float(np.linalg.norm(cross)) if np.linalg.norm(cross) > 1e-9 else t1
        dot_val = float(np.clip(np.dot(a_a, a_b), -1.0, 1.0))
        actual_rad = math.acos(dot_val)
        target_rad = math.radians(mate.angle_deg)
        add_rotational_row(rot_axis, actual_rad - target_rad)

    pos_norm = float(np.linalg.norm(pos_residuals_mm)) if pos_residuals_mm else 0.0
    ang_norm = float(np.linalg.norm(ang_residuals_rad)) if ang_residuals_rad else 0.0
    return (
        np.vstack(rows),
        np.asarray(total_residuals, dtype=float),
        pos_norm,
        ang_norm,
    )


def _describe_twist_mode(
    mode_idx: int,
    null_vec: np.ndarray,
    non_grounded_bodies: list[str],
    body_centroids: dict[str, np.ndarray],
    length_scale_mm: float,
) -> UnrestrainedDof:
    """Convert an algebraic right-nullspace vector into physical body twists."""
    body_twists: dict[str, list[float]] = {}
    parts: list[str] = []

    for b_idx, body_id in enumerate(non_grounded_bodies):
        seg = null_vec[6 * b_idx : 6 * (b_idx + 1)]
        omega = seg[:3]
        v_origin = seg[3:6] * length_scale_mm
        centroid = body_centroids[body_id]
        v_centroid = v_origin + np.cross(omega, centroid)
        body_twists[body_id] = [round(float(x), 6) for x in np.concatenate([omega, v_centroid])]

        if float(np.linalg.norm(omega)) > 1e-3 or float(np.linalg.norm(v_centroid)) > 1e-3:
            labels: list[str] = []
            for ax_name, val in zip(("Rx", "Ry", "Rz"), omega, strict=True):
                if abs(val) > 0.1:
                    labels.append(f"{ax_name}({val:+.2f})")
            for ax_name, val in zip(("Tx", "Ty", "Tz"), v_centroid, strict=True):
                if abs(val) > 0.1:
                    labels.append(f"{ax_name}({val:+.2f})")
            if labels:
                parts.append(f"{body_id}:[{', '.join(labels)}]")

    return UnrestrainedDof(
        mode_index=mode_idx,
        body_twists=body_twists,
        description="; ".join(parts) if parts else "coupled mechanism mode",
    )


def analyze_assembly_kinematics(
    bodies: list[AssemblyBody],
    mates: list[AssemblyMate],
    *,
    target_name: str = "assembly",
    residual_eps: float = 1e-3,
    expected_mobility: int | None = None,
) -> KinematicsReport:
    """Analyze assembly kinematics via Screw-Theory Constraint Jacobian SVD.

    Computes:
    - True instantaneous mobility M = 6(N - 1) - rank(Jc)
    - Unrestrained DOFs from the right nullspace ker(Jc)
    - Redundant constraints r = m - rank(Jc) and dependent mate IDs via QR pivoting
    - Distinction between Benign Geometric Redundancy (r > 0, residual <= eps -> YELLOW)
      and Impossible Contradictory Mates (r > 0, residual > eps -> RED).
    """
    if len(bodies) < 2:
        raise ValueError("Assembly kinematics analysis requires at least 2 bodies (1 grounded + >=1 moving).")

    grounded = [b for b in bodies if b.grounded]
    if not grounded:
        raise ValueError("At least one AssemblyBody must have grounded=True.")
    if len(grounded) > 1:
        raise ValueError("Specify exactly one grounded base body (use RIGID mates for additional fixed parts).")

    known_ids = {b.body_id for b in bodies}
    for mate in mates:
        if mate.body_a not in known_ids or mate.body_b not in known_ids:
            raise ValueError(
                f"Mate '{mate.mate_id}' references unknown body ({mate.body_a}, {mate.body_b})."
            )
        if mate.body_a == mate.body_b:
            raise ValueError(f"Mate '{mate.mate_id}' cannot constrain body '{mate.body_a}' to itself.")

    non_grounded = [b.body_id for b in bodies if not b.grounded]
    body_index = {bid: i for i, bid in enumerate(non_grounded)}
    body_centroids = {b.body_id: np.asarray(b.centroid_mm, dtype=float) for b in bodies}
    n_ng = len(non_grounded)
    total_dofs = 6 * n_ng

    # Characteristic length scale keeps rotational and translational Jacobian blocks well-conditioned.
    coords: list[float] = [1.0]
    for b in bodies:
        coords.append(float(np.linalg.norm(b.centroid_mm)))
    for m in mates:
        coords.append(float(np.linalg.norm(m.point_a_mm)))
        if m.point_b_mm is not None:
            coords.append(float(np.linalg.norm(m.point_b_mm)))
    length_scale_mm = max(coords)

    row_blocks: list[np.ndarray] = []
    res_blocks: list[np.ndarray] = []
    row_to_mate: list[str] = []
    mate_residuals: list[MateResidualInfo] = []

    for mate in mates:
        block, res_vec, pos_mm, ang_rad = _build_mate_rows_and_residual(
            mate=mate,
            body_index=body_index,
            n_non_grounded=n_ng,
            length_scale_mm=length_scale_mm,
        )
        row_blocks.append(block)
        res_blocks.append(res_vec)
        row_to_mate.extend([mate.mate_id] * block.shape[0])
        mate_residuals.append(
            MateResidualInfo(
                mate_id=mate.mate_id,
                mate_type=mate.mate_type,
                row_count=int(block.shape[0]),
                residual_norm=round(float(np.linalg.norm(res_vec)), 6),
                positional_residual_mm=round(pos_mm, 6),
                angular_residual_rad=round(ang_rad, 6),
            )
        )

    if row_blocks:
        jc = np.vstack(row_blocks)
        phi = np.concatenate(res_blocks)
        u_mat, singular_vals, vt_mat = np.linalg.svd(jc, full_matrices=True)
        m_rows = jc.shape[0]
        sv_tol = max(1e-9, max(m_rows, total_dofs) * float(np.finfo(float).eps) * float(singular_vals[0]))
        rank = int(np.sum(singular_vals > sv_tol))
        redundant = m_rows - rank
        mobility = total_dofs - rank
        residual_norm = float(np.linalg.norm(phi))

        if redundant > 0:
            left_null = u_mat[:, rank:]
            incompatible_norm = float(np.linalg.norm(left_null.T @ phi))
            # Rank-revealing QR with column pivoting on Jc^T identifies dependent mate rows.
            _q, _r, perm = scipy.linalg.qr(jc.T, mode="economic", pivoting=True)
            dep_indices = [int(idx) for idx in perm[rank:]]
            redundant_mate_ids = sorted({row_to_mate[i] for i in dep_indices})
        else:
            incompatible_norm = 0.0
            redundant_mate_ids = []

        null_basis = vt_mat[rank:, :]
        sv_list = [round(float(s), 6) for s in singular_vals]
        nonzero_svs = [float(s) for s in singular_vals[:rank]]
        smallest_nz = round(nonzero_svs[-1], 6) if nonzero_svs else None
    else:
        m_rows = 0
        rank = 0
        redundant = 0
        mobility = total_dofs
        residual_norm = 0.0
        incompatible_norm = 0.0
        redundant_mate_ids = []
        null_basis = np.eye(total_dofs, dtype=float)
        sv_list = []
        smallest_nz = None

    unrestrained_dofs = [
        _describe_twist_mode(
            mode_idx=i,
            null_vec=null_basis[i],
            non_grounded_bodies=non_grounded,
            body_centroids=body_centroids,
            length_scale_mm=length_scale_mm,
        )
        for i in range(null_basis.shape[0])
    ]

    findings: list[AuditFinding] = []

    # 1. Redundancy & Contradictory Mate Classification
    if redundant > 0 and residual_norm > residual_eps:
        classification: Literal[
            "STATIC_MINIMAL",
            "MECHANISM_VALID",
            "BENIGN_REDUNDANCY",
            "CONTRADICTORY_MATES",
            "UNSATISFIED_MATES",
            "MOBILITY_MISMATCH",
        ] = "CONTRADICTORY_MATES"
        findings.append(
            AuditFinding(
                rule_id="KIN-MATES-001",
                severity=Severity.RED,
                tier="Tier-A",
                message=(
                    f"Impossible / contradictory mates detected: r={redundant} redundant constraint row(s) "
                    f"with residual ||Phi||={residual_norm:.4f} > {residual_eps:.4g} "
                    f"(incompatible left-nullspace norm={incompatible_norm:.4f}; "
                    f"mates: {', '.join(redundant_mate_ids)})."
                ),
                face_ref=", ".join(redundant_mate_ids),
                remediation="Resolve geometric mismatch between conflicting mate datums or relax overconstraining mate.",
            )
        )
    elif redundant > 0:
        classification = "BENIGN_REDUNDANCY"
        findings.append(
            AuditFinding(
                rule_id="KIN-MATES-001",
                severity=Severity.YELLOW,
                tier="Tier-A",
                message=(
                    f"Benign geometric redundancy detected: r={redundant} redundant constraint row(s) "
                    f"with residual ||Phi||={residual_norm:.6f} <= {residual_eps:.4g} "
                    f"(dependent mates: {', '.join(redundant_mate_ids)})."
                ),
                face_ref=", ".join(redundant_mate_ids),
                remediation="Nominal CAD aligns, but manufacturing tolerances may bind; convert one mate to slot/clearance.",
            )
        )
    elif residual_norm > residual_eps:
        classification = "UNSATISFIED_MATES"
        findings.append(
            AuditFinding(
                rule_id="KIN-MATES-001",
                severity=Severity.RED,
                tier="Tier-A",
                message=(
                    f"Unsatisfied geometric mate constraints at current pose: "
                    f"||Phi||={residual_norm:.4f} > {residual_eps:.4g}."
                ),
                remediation="Update component transforms or fix mate offsets so constraints close within tolerance.",
            )
        )
    else:
        classification = "STATIC_MINIMAL" if mobility == 0 else "MECHANISM_VALID"
        findings.append(
            AuditFinding(
                rule_id="KIN-MATES-001",
                severity=Severity.GREEN,
                tier="Tier-A",
                message="All mate constraints are consistent and non-redundant (r=0, ||Phi||~0).",
            )
        )

    # 2. Mobility & Nullspace DOF Diagnostics
    if expected_mobility is not None and mobility != expected_mobility:
        if classification in ("STATIC_MINIMAL", "MECHANISM_VALID"):
            classification = "MOBILITY_MISMATCH"
        findings.append(
            AuditFinding(
                rule_id="KIN-DOF-001",
                severity=Severity.RED,
                tier="Tier-A",
                message=(
                    f"Mobility mismatch: true Screw-Theory mobility M={mobility} != expected {expected_mobility} "
                    f"(N={len(bodies)}, rank(Jc)={rank})."
                ),
                remediation=(
                    "Add missing mates to remove unintended DOFs, or remove lockup mate if mechanism motion is intended."
                ),
            )
        )
    elif mobility > 0:
        dof_summary = "; ".join(d.description for d in unrestrained_dofs[:4])
        sev = Severity.GREEN if expected_mobility == mobility else Severity.YELLOW
        findings.append(
            AuditFinding(
                rule_id="KIN-DOF-001",
                severity=sev,
                tier="Tier-A",
                message=(
                    f"Assembly has M={mobility} unrestrained DOF(s) from ker(Jc) "
                    f"(N={len(bodies)}, rank={rank}): {dof_summary}."
                ),
                remediation=(
                    None
                    if expected_mobility == mobility
                    else "Verify whether unrestrained DOFs represent intended mechanism motion or missing constraints."
                ),
            )
        )
    else:
        findings.append(
            AuditFinding(
                rule_id="KIN-DOF-001",
                severity=Severity.GREEN,
                tier="Tier-A",
                message=f"Assembly is kinematically static (M=0, N={len(bodies)}, rank={rank}).",
            )
        )

    audit_report = AuditReport(
        target=target_name,
        findings=findings,
        metadata={
            "body_count": len(bodies),
            "mate_count": len(mates),
            "constraint_rows": m_rows,
            "jacobian_rank": rank,
            "mobility": mobility,
            "redundant_constraints": redundant,
            "residual_norm": round(residual_norm, 6),
            "incompatible_residual_norm": round(incompatible_norm, 6),
            "classification": classification,
        },
    )

    return KinematicsReport(
        body_count=len(bodies),
        non_grounded_bodies=non_grounded,
        mate_count=len(mates),
        constraint_rows=m_rows,
        jacobian_rank=rank,
        mobility=mobility,
        redundant_constraints=redundant,
        residual_norm=round(residual_norm, 6),
        incompatible_residual_norm=round(incompatible_norm, 6),
        smallest_nonzero_singular_value=smallest_nz,
        singular_values=sv_list,
        redundant_mate_ids=redundant_mate_ids,
        unrestrained_dofs=unrestrained_dofs,
        mate_residuals=mate_residuals,
        classification=classification,
        audit_report=audit_report,
    )
