"""Parametric build123d STEP assembly fixtures (clean vs intentionally flawed)."""

from pathlib import Path

import build123d as b3d


def _make_m6_shcs(x: float, y: float, z_bottom: float, z_top_plate: float) -> b3d.Solid:
    """Create a simplified clearance-fit M6 socket head cap screw solid (Ø5.8 shank)."""
    shank_len = z_top_plate - z_bottom
    with b3d.BuildPart() as bolt_builder:
        with b3d.Locations((x, y, z_bottom + shank_len / 2.0)):
            b3d.Cylinder(radius=2.9, height=shank_len)
        with b3d.Locations((x, y, z_top_plate + 3.0)):
            b3d.Cylinder(radius=5.0, height=6.0)
    solid = bolt_builder.part
    solid.label = f"m6_shcs_{x:+.0f}_{y:+.0f}"
    return solid


def build_clean_assembly_step(output_path: str | Path) -> Path:
    """Generate a clean parametric bolted bracket STEP assembly with zero defects."""
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)

    with b3d.BuildPart() as base_builder:
        with b3d.Locations((0, 0, 6.0)):
            b3d.Box(80.0, 50.0, 12.0)
        with b3d.BuildSketch(b3d.Plane.XY.offset(12.0)):
            b3d.RectangleRounded(20.0, 20.0, 4.0)
        b3d.extrude(amount=-5.0, mode=b3d.Mode.SUBTRACT)
        with b3d.Locations((-28.0, 0.0, 12.0), (28.0, 0.0, 12.0)):
            b3d.Hole(radius=3.3, depth=12.0)
    base_plate = base_builder.part
    base_plate.label = "base_plate_clean"

    with b3d.BuildPart() as top_builder:
        with b3d.Locations((0, 0, 16.0)):
            b3d.Box(80.0, 50.0, 8.0)
        with b3d.Locations((-28.0, 0.0, 20.0), (28.0, 0.0, 20.0)):
            b3d.Hole(radius=3.3, depth=8.0)
    top_plate = top_builder.part
    top_plate.label = "top_plate_clean"

    bolt_left = _make_m6_shcs(-28.0, 0.0, z_bottom=-2.0, z_top_plate=20.0)
    bolt_right = _make_m6_shcs(28.0, 0.0, z_bottom=-2.0, z_top_plate=20.0)

    assembly = b3d.Compound(children=[base_plate, top_plate, bolt_left, bolt_right])
    assembly.label = "clean_bolted_bracket_asm"
    b3d.export_step(assembly, str(out))
    return out


def build_flawed_assembly_step(output_path: str | Path) -> Path:
    """Generate an intentionally flawed STEP assembly exercising all audit detectors."""
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)

    with b3d.BuildPart() as base_builder:
        with b3d.Locations((0, 0, 6.0)):
            b3d.Box(80.0, 50.0, 12.0)
        with b3d.Locations((0.0, 16.4, 9.0)):
            b3d.Box(20.0, 16.0, 6.0, mode=b3d.Mode.SUBTRACT)
        with b3d.Locations((-28.0, 0.0, 12.0), (28.0, 0.0, 12.0)):
            b3d.Hole(radius=3.3, depth=12.0)
    base_plate = base_builder.part
    base_plate.label = "base_plate_flawed"

    with b3d.BuildPart() as top_builder:
        with b3d.Locations((0, 0, 14.0)):
            b3d.Box(80.0, 50.0, 8.0)
        with b3d.Locations((-28.0, 0.0, 18.0), (28.0, 0.0, 18.0)):
            b3d.Hole(radius=3.3, depth=8.0)
    top_plate = top_builder.part
    top_plate.label = "top_plate_flawed"

    assembly = b3d.Compound(children=[base_plate, top_plate])
    assembly.label = "flawed_bolted_bracket_asm"
    b3d.export_step(assembly, str(out))
    return out
