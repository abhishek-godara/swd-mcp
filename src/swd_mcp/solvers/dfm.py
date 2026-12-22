"""CNC/DFM rule checks (130% corner radius, thin walls, and L/D hole ratio)."""

from typing import Literal

from pydantic import BaseModel, Field


class CncDfmInput(BaseModel):
    """Input geometric parameters for deterministic CNC/DFM checks."""

    material_category: Literal["metal", "plastic"] = "metal"
    internal_corner_radius_mm: float | None = Field(default=None, gt=0.0)
    tool_diameter_mm: float | None = Field(default=None, gt=0.0)
    min_wall_thickness_mm: float | None = Field(default=None, gt=0.0)
    hole_diameter_mm: float | None = Field(default=None, gt=0.0)
    hole_depth_mm: float | None = Field(default=None, gt=0.0)


class DfmFinding(BaseModel):
    """Single deterministic CNC/DFM violation or warning."""

    rule_id: str
    severity: Literal["RED", "YELLOW"]
    message: str
    measured_value: float
    limit_value: float
    remediation: str


class CncDfmResult(BaseModel):
    """Aggregated CNC/DFM rule evaluation output."""

    passed: bool
    violations: list[DfmFinding] = Field(default_factory=list)
    warnings: list[DfmFinding] = Field(default_factory=list)


def check_cnc_dfm(spec: CncDfmInput) -> CncDfmResult:
    """Evaluate CNC manufacturability rules (130% corner radius, thin-wall, L/D ratio)."""
    violations: list[DfmFinding] = []
    warnings: list[DfmFinding] = []

    # 1. 130% Internal Corner Radius Rule (R_corner >= 1.3 * R_tool)
    if (
        spec.internal_corner_radius_mm is not None
        and spec.tool_diameter_mm is not None
    ):
        r_tool = spec.tool_diameter_mm / 2.0
        r_130 = round(1.3 * r_tool, 4)
        if spec.internal_corner_radius_mm < r_tool:
            violations.append(
                DfmFinding(
                    rule_id="DFM-CORNER-001",
                    severity="RED",
                    message=(
                        f"Internal corner radius {spec.internal_corner_radius_mm:.3f} mm is smaller "
                        f"than cutter radius {r_tool:.3f} mm (Ø{spec.tool_diameter_mm:.2f} mm endmill)."
                    ),
                    measured_value=spec.internal_corner_radius_mm,
                    limit_value=r_tool,
                    remediation=f"Increase internal corner radius to >= {r_130:.2f} mm or downsize cutter.",
                )
            )
        elif spec.internal_corner_radius_mm < r_130:
            warnings.append(
                DfmFinding(
                    rule_id="DFM-CORNER-130",
                    severity="YELLOW",
                    message=(
                        f"Internal corner radius {spec.internal_corner_radius_mm:.3f} mm violates the "
                        f"130% rule (recommended >= {r_130:.3f} mm for Ø{spec.tool_diameter_mm:.2f} mm cutter) "
                        "and risks 180-deg radial wrap chatter."
                    ),
                    measured_value=spec.internal_corner_radius_mm,
                    limit_value=r_130,
                    remediation=f"Increase corner fillet to >= {r_130:.2f} mm (1.3x tool radius).",
                )
            )

    # 2. Thin-Wall Clamp Deflection & Spring-Back Check
    if spec.min_wall_thickness_mm is not None:
        red_limit = 0.79 if spec.material_category == "metal" else 1.2
        yellow_limit = 1.0 if spec.material_category == "metal" else 1.5
        if spec.min_wall_thickness_mm < red_limit:
            violations.append(
                DfmFinding(
                    rule_id="DFM-WALL-001",
                    severity="RED",
                    message=(
                        f"Thin {spec.material_category} wall {spec.min_wall_thickness_mm:.3f} mm is below "
                        f"minimum {red_limit:.2f} mm threshold (severe vise clamp deflection & chatter risk)."
                    ),
                    measured_value=spec.min_wall_thickness_mm,
                    limit_value=red_limit,
                    remediation=f"Thicken wall to >= {yellow_limit:.2f} mm or add sacrificial stiffening ribs.",
                )
            )
        elif spec.min_wall_thickness_mm < yellow_limit:
            warnings.append(
                DfmFinding(
                    rule_id="DFM-WALL-002",
                    severity="YELLOW",
                    message=(
                        f"Marginal {spec.material_category} wall {spec.min_wall_thickness_mm:.3f} mm "
                        f"(< {yellow_limit:.2f} mm); susceptible to spring-back under clamp loads."
                    ),
                    measured_value=spec.min_wall_thickness_mm,
                    limit_value=yellow_limit,
                    remediation=f"Consider thickening wall to >= {yellow_limit:.2f} mm or using soft jaws.",
                )
            )

    # 3. Hole L/D Aspect Ratio Check
    if spec.hole_diameter_mm is not None and spec.hole_depth_mm is not None:
        ld_ratio = round(spec.hole_depth_mm / spec.hole_diameter_mm, 3)
        if ld_ratio > 5.0:
            violations.append(
                DfmFinding(
                    rule_id="DFM-HOLE-LD-001",
                    severity="RED",
                    message=(
                        f"Hole aspect ratio L/D = {ld_ratio:.2f} exceeds 5.0 "
                        f"(depth {spec.hole_depth_mm:.2f} mm / Ø{spec.hole_diameter_mm:.2f} mm)."
                    ),
                    measured_value=ld_ratio,
                    limit_value=5.0,
                    remediation="Reduce hole depth, increase diameter, or specify gun-drilling / parabolic flutes.",
                )
            )
        elif ld_ratio > 3.0:
            warnings.append(
                DfmFinding(
                    rule_id="DFM-HOLE-LD-002",
                    severity="YELLOW",
                    message=(
                        f"Hole aspect ratio L/D = {ld_ratio:.2f} > 3.0; requires peck-drilling cycle "
                        "for chip evacuation."
                    ),
                    measured_value=ld_ratio,
                    limit_value=3.0,
                    remediation="Specify peck drilling (G83) or shorten hole depth <= 3xD.",
                )
            )

    return CncDfmResult(
        passed=len(violations) == 0,
        violations=violations,
        warnings=warnings,
    )
