"""Clean-room ISO 286 fit analysis via isofits + Type III hardcoat anodize trap detector."""

from typing import Literal

import isofits
from pydantic import BaseModel, Field


class CoatingSpec(BaseModel):
    """Surface treatment affecting functional bore/shaft diameters."""

    coating_type: Literal["none", "type_iii_hardcoat_anodize"] = "none"
    thickness_um: float = Field(default=25.0, ge=0.0)
    coated_member: Literal["none", "hole", "shaft", "both"] = "none"


class Iso286FitResult(BaseModel):
    """ISO 286 hole/shaft fit limits and post-coating interference diagnostics."""

    nominal_mm: float
    hole_fit: str
    shaft_fit: str
    hole_upper_um: float
    hole_lower_um: float
    shaft_upper_um: float
    shaft_lower_um: float
    nominal_mmc_um: float
    nominal_lmc_um: float
    nominal_fit_class: str
    post_coating_mmc_um: float
    post_coating_lmc_um: float
    post_coating_fit_class: str
    coating_fit_trap_detected: bool
    pre_tank_hole_offset_um: float
    pre_tank_shaft_offset_um: float
    warnings: list[str] = Field(default_factory=list)
    recommendation: str | None = None


def _classify_fit(mmc_um: float, lmc_um: float) -> str:
    if mmc_um >= 0 and lmc_um >= 0:
        return "Clearance Fit"
    if mmc_um < 0 and lmc_um < 0:
        return "Interference Fit"
    return "Transition Fit"


def analyze_iso286_fit(
    nominal_mm: float,
    hole_fit: str = "H7",
    shaft_fit: str = "g6",
    coating: CoatingSpec | None = None,
) -> Iso286FitResult:
    """Compute ISO 286 tolerance bands and detect Type III 50/50 anodize fit traps.

    Per MIL-PRF-8625 / AMS 2469, Type III hardcoat anodize grows ~50% inward and
    ~50% outward. For a thickness t per surface, each surface builds outward by 0.5*t,
    so a coated bore shrinks by t on diameter (-t) and a coated shaft grows by t (+t).
    """
    hole_upper, hole_lower = isofits.isotol("hole", nominal_mm, hole_fit, "both")
    shaft_upper, shaft_lower = isofits.isotol("shaft", nominal_mm, shaft_fit, "both")
    nom_mmc, nom_lmc = isofits.isofit(nominal_mm, hole_fit, shaft_fit)
    nom_class = _classify_fit(nom_mmc, nom_lmc)

    hole_dia_delta_um = 0.0
    shaft_dia_delta_um = 0.0
    warnings: list[str] = []

    if (
        coating is not None
        and coating.coating_type == "type_iii_hardcoat_anodize"
        and coating.coated_member != "none"
        and coating.thickness_um > 0
    ):
        # 50/50 rule: 50% outward buildup per side = 1.0 * thickness on diameter
        outward_per_side_um = 0.5 * coating.thickness_um
        diameter_shift_um = 2.0 * outward_per_side_um  # equals thickness_um
        if coating.coated_member in ("hole", "both"):
            hole_dia_delta_um = -diameter_shift_um
        if coating.coated_member in ("shaft", "both"):
            shaft_dia_delta_um = +diameter_shift_um

    post_hole_upper = hole_upper + hole_dia_delta_um
    post_hole_lower = hole_lower + hole_dia_delta_um
    post_shaft_upper = shaft_upper + shaft_dia_delta_um
    post_shaft_lower = shaft_lower + shaft_dia_delta_um

    post_mmc = post_hole_lower - post_shaft_upper
    post_lmc = post_hole_upper - post_shaft_lower
    post_class = _classify_fit(post_mmc, post_lmc)

    trap_detected = False
    if hole_dia_delta_um != 0.0 or shaft_dia_delta_um != 0.0:
        if nom_class != post_class:
            trap_detected = True
            warnings.append(
                f"Type III Hardcoat Anodize 50/50 fit trap: {nominal_mm} mm {hole_fit}/{shaft_fit} "
                f"shifts from {nom_class} (MMC={nom_mmc:+.1f} um) to {post_class} "
                f"(MMC={post_mmc:+.1f} um, LMC={post_lmc:+.1f} um)."
            )
        elif nom_mmc > 0 and post_mmc <= 0:
            trap_detected = True
            warnings.append(
                f"Type III Hardcoat Anodize eliminates clearance at MMC ({post_mmc:+.1f} um)."
            )
        elif nom_class == "Interference Fit" and abs(post_mmc - nom_mmc) >= 15.0:
            trap_detected = True
            warnings.append(
                f"Type III Hardcoat Anodize increases press interference by {abs(post_mmc - nom_mmc):.1f} um."
            )

    pre_tank_hole_offset = -hole_dia_delta_um
    pre_tank_shaft_offset = -shaft_dia_delta_um
    recommendation = None
    if trap_detected:
        recommendation = (
            f"Mask precision {hole_fit}/{shaft_fit} surfaces prior to anodizing, or machine pre-tank "
            f"offsets of {pre_tank_hole_offset:+.1f} um on bore ID and {pre_tank_shaft_offset:+.1f} um on shaft OD."
        )

    return Iso286FitResult(
        nominal_mm=nominal_mm,
        hole_fit=hole_fit,
        shaft_fit=shaft_fit,
        hole_upper_um=float(hole_upper),
        hole_lower_um=float(hole_lower),
        shaft_upper_um=float(shaft_upper),
        shaft_lower_um=float(shaft_lower),
        nominal_mmc_um=float(nom_mmc),
        nominal_lmc_um=float(nom_lmc),
        nominal_fit_class=nom_class,
        post_coating_mmc_um=float(post_mmc),
        post_coating_lmc_um=float(post_lmc),
        post_coating_fit_class=post_class,
        coating_fit_trap_detected=trap_detected,
        pre_tank_hole_offset_um=float(pre_tank_hole_offset),
        pre_tank_shaft_offset_um=float(pre_tank_shaft_offset),
        warnings=warnings,
        recommendation=recommendation,
    )
