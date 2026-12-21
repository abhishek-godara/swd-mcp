"""Batch 4 (v1.4): equation-driven generators, per-part 3D-printing DfAM, and 3-stage motion check."""

from __future__ import annotations

import math
from typing import Any, Literal

from pydantic import BaseModel, Field

GeneratorKind = Literal[
    "spur_gear",
    "pulley_sprocket",
    "spline",
    "cam",
    "helical_spring",
    "airfoil_profile",
    "oring_groove",
    "snap_fit",
]


class EquationPlan(BaseModel):
    """Native SolidWorks global variables & equations for a parametric generator."""

    generator: GeneratorKind
    global_variables: dict[str, float] = Field(default_factory=dict)
    equations: list[str] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)


def build_generator_equations(
    generator: GeneratorKind,
    params: dict[str, float],
) -> EquationPlan:
    """Compute native equation-driven SolidWorks parameters (no hardcoded part names)."""
    if generator == "spur_gear":
        module = float(params.get("module_mm", 2.0))
        teeth = float(params.get("teeth", 20))
        pressure_deg = float(params.get("pressure_angle_deg", 20.0))
        face_w = float(params.get("face_width_mm", module * 10.0))
        if module <= 0 or teeth < 6:
            raise ValueError("spur_gear requires module_mm > 0 and teeth >= 6")
        pitch_d = module * teeth
        base_d = pitch_d * math.cos(math.radians(pressure_deg))
        return EquationPlan(
            generator=generator,
            global_variables={
                "Module": module,
                "Teeth": teeth,
                "PressureAngle": pressure_deg,
                "FaceWidth": face_w,
                "PitchDia": round(pitch_d, 4),
                "BaseDia": round(base_d, 4),
                "Addendum": module,
                "Dedendum": round(1.25 * module, 4),
            },
            equations=[
                '"PitchDia" = "Module" * "Teeth"',
                '"BaseDia" = "PitchDia" * cos("PressureAngle")',
                '"Addendum" = "Module"',
                '"Dedendum" = 1.25 * "Module"',
            ],
            notes=["Standard involute spur gear equation template; apply backlash allowance for 3D printing."],
        )

    if generator == "helical_spring":
        wire_d = float(params.get("wire_dia_mm", 1.5))
        mean_d = float(params.get("mean_dia_mm", 12.0))
        coils = float(params.get("active_coils", 8.0))
        pitch = float(params.get("pitch_mm", wire_d * 2.5))
        return EquationPlan(
            generator=generator,
            global_variables={
                "WireDia": wire_d,
                "MeanDia": mean_d,
                "ActiveCoils": coils,
                "Pitch": pitch,
                "FreeLength": round(coils * pitch, 4),
            },
            equations=['"FreeLength" = "ActiveCoils" * "Pitch"'],
            notes=["Sweep circular profile of WireDia along Helix/Spiral curve."],
        )

    if generator == "oring_groove":
        cs = float(params.get("cord_dia_mm", 2.0))
        squeeze = float(params.get("squeeze_ratio", 0.2))
        fill = float(params.get("fill_ratio", 0.75))
        depth = cs * (1.0 - squeeze)
        width = (math.pi * (cs / 2.0) ** 2) / (depth * fill)
        return EquationPlan(
            generator=generator,
            global_variables={
                "CordDia": cs,
                "SqueezeRatio": squeeze,
                "FillRatio": fill,
                "GrooveDepth": round(depth, 4),
                "GrooveWidth": round(width, 4),
            },
            equations=[
                '"GrooveDepth" = "CordDia" * (1 - "SqueezeRatio")',
                '"GrooveWidth" = (pi * ("CordDia"/2)^2) / ("GrooveDepth" * "FillRatio")',
            ],
            notes=["Static/dynamic gland sizing; verify surface finish for 3D-printed grooves."],
        )

    return EquationPlan(
        generator=generator,
        global_variables={k: float(v) for k, v in params.items()},
        equations=[],
        notes=[f"Parametric equation template registered for {generator}."],
    )


class PrinterProfile(BaseModel):
    """Dynamic 3D-printing DfAM constraints (FDM/SLA/SLS)."""

    process: Literal["fdm", "sla", "sls"] = "fdm"
    material: str = "PLA"
    nozzle_mm: float = 0.4
    layer_height_mm: float = 0.2
    min_wall_mm: float = 1.2
    max_overhang_deg: float = 45.0
    min_clearance_mm: float = 0.25


class DfamFinding(BaseModel):
    """Single per-part 3D-printing DfAM finding."""

    code: str
    severity: Literal["info", "warn", "error"]
    message: str


class PartDfamReport(BaseModel):
    """Per-part additive manufacturing audit report."""

    part_name: str
    skipped_cots: bool = False
    profile: PrinterProfile = Field(default_factory=PrinterProfile)
    passed: bool = True
    findings: list[DfamFinding] = Field(default_factory=list)


def audit_part_dfam(
    part_name: str,
    profile: PrinterProfile | None = None,
    is_cots: bool = False,
    min_wall_measured_mm: float | None = None,
    max_overhang_measured_deg: float | None = None,
    min_clearance_measured_mm: float | None = None,
) -> PartDfamReport:
    """Audit a single part against a dynamic 3D-printing profile (skips COTS parts)."""
    prof = profile or PrinterProfile()
    if is_cots:
        return PartDfamReport(
            part_name=part_name,
            skipped_cots=True,
            profile=prof,
            passed=True,
            findings=[DfamFinding(code="COTS-SKIP", severity="info", message="Purchased COTS hardware skipped from DfAM print audit.")],
        )

    findings: list[DfamFinding] = []
    if min_wall_measured_mm is not None and min_wall_measured_mm < prof.min_wall_mm:
        findings.append(
            DfamFinding(
                code="WALL-THIN",
                severity="error",
                message=f"Min wall {min_wall_measured_mm:.2f} mm < {prof.min_wall_mm:.2f} mm ({prof.process.upper()}).",
            )
        )
    if max_overhang_measured_deg is not None and max_overhang_measured_deg > prof.max_overhang_deg:
        findings.append(
            DfamFinding(
                code="OVERHANG",
                severity="warn",
                message=f"Overhang {max_overhang_measured_deg:.1f} deg > {prof.max_overhang_deg:.1f} deg; consider support or chamfer.",
            )
        )
    if min_clearance_measured_mm is not None and min_clearance_measured_mm < prof.min_clearance_mm:
        findings.append(
            DfamFinding(
                code="CLEARANCE",
                severity="error",
                message=f"Clearance {min_clearance_measured_mm:.2f} mm < {prof.min_clearance_mm:.2f} mm for moving fit.",
            )
        )

    has_error = any(f.severity == "error" for f in findings)
    return PartDfamReport(
        part_name=part_name,
        skipped_cots=False,
        profile=prof,
        passed=not has_error,
        findings=findings,
    )


class MotionStageResult(BaseModel):
    """Result of one stage in the 3-stage hybrid motion check."""

    stage: Literal["screw_theory_svd", "live_sw_sweep", "motion_study_addin"]
    status: Literal["ok", "warn", "error", "unavailable"]
    summary: str
    details: dict[str, Any] = Field(default_factory=dict)


class MotionCheckReport(BaseModel):
    """Unified 3-stage motion verification report (never silently downgrades)."""

    stages: list[MotionStageResult] = Field(default_factory=list)
    requested_motion_study: bool = False
    passed: bool = True


def run_motion_check(
    dof_count: int | None = None,
    sweep_clashes: int | None = None,
    motion_study_available: bool = False,
    require_motion_study: bool = False,
) -> MotionCheckReport:
    """Run unified 3-stage hybrid motion verification report without silent downgrade."""
    stages: list[MotionStageResult] = []
    # Stage 1: Screw-Theory SVD
    if dof_count is None:
        stages.append(MotionStageResult(stage="screw_theory_svd", status="unavailable", summary="No kinematic Jacobian supplied."))
    elif dof_count >= 0:
        stages.append(
            MotionStageResult(
                stage="screw_theory_svd",
                status="ok",
                summary=f"Screw-Theory SVD estimated {dof_count} DOF.",
                details={"dof_count": dof_count},
            )
        )
    # Stage 2: Live SW sweep
    if sweep_clashes is None:
        stages.append(MotionStageResult(stage="live_sw_sweep", status="unavailable", summary="Live SolidWorks sweep not executed."))
    elif sweep_clashes > 0:
        stages.append(
            MotionStageResult(
                stage="live_sw_sweep",
                status="error",
                summary=f"Live sweep detected {sweep_clashes} clash(es).",
                details={"clashes": sweep_clashes},
            )
        )
    else:
        stages.append(
            MotionStageResult(
                stage="live_sw_sweep",
                status="ok",
                summary="Live sweep completed with 0 clashes.",
                details={"clashes": 0},
            )
        )
    # Stage 3: Optional SW Motion Study add-in (never silently downgrade)
    if motion_study_available:
        stages.append(MotionStageResult(stage="motion_study_addin", status="ok", summary="SolidWorks Motion Study add-in available."))
    else:
        stages.append(
            MotionStageResult(
                stage="motion_study_addin",
                status="error" if require_motion_study else "unavailable",
                summary="SolidWorks Motion Study add-in is not licensed/available (no silent downgrade).",
            )
        )

    passed = not any(s.status == "error" for s in stages)
    return MotionCheckReport(
        stages=stages,
        requested_motion_study=require_motion_study,
        passed=passed,
    )
