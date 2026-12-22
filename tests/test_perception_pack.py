"""Offline unit tests for sw_cad_ai.perception (annotator + DfAM heatmaps)."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
import trimesh
from PIL import Image, ImageDraw

from sw_cad_ai.perception import (
    analyze_mesh_overhangs,
    analyze_mesh_wall_thickness,
    analyze_pair_clearances,
    build_labeled_contact_sheet,
    build_side_by_side_comparison,
    cleanup_temp_exports,
    convert_bmp_to_png,
    render_mesh_heatmap_sheet,
    render_som_and_grid_overlay,
    render_visual_diff_overlay,
)


def _make_image(path: Path, size: tuple[int, int] = (400, 300), color: tuple[int, int, int] = (40, 60, 90)) -> Path:
    img = Image.new("RGB", size, color)
    draw = ImageDraw.Draw(img)
    draw.rectangle((40, 40, size[0] - 40, size[1] - 40), outline=(220, 230, 245), width=3)
    img.save(path)
    return path


def test_convert_bmp_to_png_and_downscale(tmp_path: Path) -> None:
    src = tmp_path / "render.bmp"
    img = Image.new("RGB", (2400, 1200), (80, 110, 140))
    img.save(src, format="BMP")

    out_default = convert_bmp_to_png(src)
    assert out_default.exists()
    assert out_default.suffix.lower() == ".png"
    assert src.exists()  # non-destructive
    with Image.open(out_default) as converted:
        assert converted.size == (1600, 800)

    out_custom = tmp_path / "small" / "thumb.png"
    res = convert_bmp_to_png(src, dst_path=out_custom, max_dim=400)
    assert res == out_custom.resolve()
    with Image.open(res) as converted:
        assert converted.size == (400, 200)


def test_build_labeled_contact_sheet(tmp_path: Path) -> None:
    paths = [
        _make_image(tmp_path / "iso.png", color=(45, 75, 110)),
        _make_image(tmp_path / "front.png", color=(75, 55, 110)),
        _make_image(tmp_path / "top.png", color=(45, 100, 75)),
        _make_image(tmp_path / "right.png", color=(110, 75, 45)),
    ]
    panels = [{"path": p, "label": p.stem.upper(), "subtitle": "ok"} for p in paths]
    out = tmp_path / "sheet.png"
    res = build_labeled_contact_sheet(
        panels,
        out,
        cols=2,
        title="Multi-View Lookback",
        legend=[{"label": "Safe", "color": (46, 204, 113)}, {"label": "Warn", "color": (241, 196, 15)}],
        scale_label="100 mm",
        triad_labels=("X", "Y", "Z"),
    )
    assert res.exists()
    with Image.open(res) as sheet:
        w, h = sheet.size
        assert w > 700 and h > 550
        arr = np.asarray(sheet)
        assert arr.std() > 15.0


def test_render_som_and_grid_overlay(tmp_path: Path) -> None:
    src = _make_image(tmp_path / "gui.png", size=(640, 480), color=(240, 240, 240))
    out = tmp_path / "gui_som.png"
    elements = [
        {"som_id": 1, "name": "OK", "control_type": "Button", "client_rect": [60, 80, 120, 40]},
        {"som_id": 2, "name": "Depth", "control_type": "Edit", "client_rect": [250, 140, 180, 32]},
        {"som_id": 3, "name": "BadZero", "control_type": "Pane", "client_rect": [10, 10, 0, 20]},
    ]
    meta = render_som_and_grid_overlay(src, elements, out, grid_step_px=100, show_grid=True, show_som=True)
    assert Path(meta["output_path"]).exists()
    assert meta["annotated_count"] == 2
    assert meta["skipped_count"] == 1
    assert meta["elements"][0]["center_px"] == [120, 100]
    assert meta["elements"][1]["center_px"] == [340, 156]

    before_arr = np.asarray(Image.open(src).convert("RGB"))
    after_arr = np.asarray(Image.open(out).convert("RGB"))
    assert before_arr.shape == after_arr.shape
    assert np.count_nonzero(np.any(before_arr != after_arr, axis=2)) > 2000


def test_render_visual_diff_overlay(tmp_path: Path) -> None:
    before = tmp_path / "before.png"
    after = tmp_path / "after.png"
    diff_same = tmp_path / "diff_same.png"
    diff_changed = tmp_path / "diff_changed.png"

    base = Image.new("RGB", (320, 240), (60, 60, 60))
    base.save(before)
    base.save(after)

    res_same = render_visual_diff_overlay(before, after, diff_same, threshold=12)
    assert res_same["changed_pixel_count"] == 0
    assert res_same["changed_fraction"] == 0.0
    assert res_same["changed_bbox_px"] is None

    # Paint a bright rectangle (added) and a dark rectangle (removed)
    modified = base.copy()
    draw = ImageDraw.Draw(modified)
    draw.rectangle((100, 80, 149, 119), fill=(220, 220, 220))  # 50x40 = 2000 px
    draw.rectangle((200, 150, 219, 169), fill=(5, 5, 5))     # 20x20 = 400 px
    modified.save(after)

    res_diff = render_visual_diff_overlay(before, after, diff_changed, threshold=12)
    assert res_diff["changed_pixel_count"] == 2400
    assert res_diff["changed_fraction"] == pytest.approx(2400 / (320 * 240), abs=1e-6)
    assert res_diff["changed_bbox_px"] == [100, 80, 120, 90]
    assert Path(res_diff["output_path"]).exists()

    # Check red and green highlight pixels actually exist in output
    arr = np.asarray(Image.open(diff_changed).convert("RGB"))
    assert np.any((arr[:, :, 1] > arr[:, :, 0] + 40) & (arr[:, :, 1] > 120))
    assert np.any((arr[:, :, 0] > arr[:, :, 1] + 40) & (arr[:, :, 0] > 120))

    # Different dimensions resize safely
    after_small = tmp_path / "after_small.png"
    modified.resize((160, 120)).save(after_small)
    res_resized = render_visual_diff_overlay(before, after_small, tmp_path / "diff_resized.png", threshold=12)
    assert res_resized["resized_to_match"] is True
    assert res_resized["changed_pixel_count"] > 1000


def test_build_side_by_side_comparison(tmp_path: Path) -> None:
    left = _make_image(tmp_path / "ref.png", size=(300, 240), color=(30, 80, 120))
    right = _make_image(tmp_path / "cad.png", size=(480, 320), color=(120, 60, 40))
    out = tmp_path / "compare.png"

    res = build_side_by_side_comparison(left, right, out, left_label="Reference Photo", right_label="CAD Iso")
    assert res.exists()
    with Image.open(res) as cmp_img:
        assert cmp_img.size[0] >= 900
        assert cmp_img.size[1] >= 350


def test_analyze_mesh_overhangs_box_and_tilted_box() -> None:
    # Axis-aligned box sitting on z=0: bottom face is on build plate, sides vertical, top upward
    upright = trimesh.creation.box(extents=(20.0, 20.0, 10.0))
    upright.apply_translation((0.0, 0.0, 5.0))
    oh_up = analyze_mesh_overhangs(upright, build_dir=(0, 0, 1), max_overhang_deg=45.0)
    assert oh_up["max_detected_overhang_deg"] == pytest.approx(90.0, abs=1e-2)
    assert oh_up["steep_area_mm2"] == pytest.approx(400.0, abs=1e-2)  # bottom 20x20
    assert oh_up["unsupported_steep_face_count"] == 0
    assert len(oh_up["face_colors"]) == len(upright.faces)

    # Tilt box by 60 deg around X: its former side walls become 60 deg unsupported overhangs (> 45 deg)
    tilted = trimesh.creation.box(extents=(20.0, 20.0, 20.0))
    rot = trimesh.transformations.rotation_matrix(np.radians(60.0), [1.0, 0.0, 0.0])
    tilted.apply_transform(rot)
    oh_tilt = analyze_mesh_overhangs(tilted, build_dir=(0, 0, 1), max_overhang_deg=45.0)
    assert oh_tilt["unsupported_steep_face_count"] >= 2
    assert oh_tilt["unsupported_steep_area_mm2"] > 350.0
    assert any(c == [231, 76, 60] for c in oh_tilt["face_colors"])

    # Inverted build direction (0, 0, -1) on raised box checks generic build_dir
    cyl = trimesh.creation.cylinder(radius=6.0, height=20.0, sections=24)
    cyl.apply_transform(trimesh.transformations.rotation_matrix(np.radians(90.0), [0.0, 1.0, 0.0]))
    oh_cyl = analyze_mesh_overhangs(cyl, build_dir=(0, 0, 1), max_overhang_deg=45.0)
    assert oh_cyl["steep_face_count"] > 0
    assert oh_cyl["caution_face_count"] > 0
    assert oh_cyl["safe_face_count"] > 0


def test_analyze_mesh_wall_thickness_plate_2mm_vs_08mm() -> None:
    plate_thick = trimesh.creation.box(extents=(40.0, 40.0, 2.0))
    res_thick = analyze_mesh_wall_thickness(plate_thick, min_wall_mm=1.2, max_samples=300)
    assert res_thick["valid_hit_count"] > 200
    assert res_thick["measured_min_mm"] == pytest.approx(2.0, abs=1e-2)
    assert res_thick["measured_median_mm"] == pytest.approx(2.0, abs=1e-2)
    assert res_thick["thin_sample_count"] == 0
    assert res_thick["thin_sample_fraction"] == 0.0

    plate_thin = trimesh.creation.box(extents=(40.0, 40.0, 0.8))
    res_thin = analyze_mesh_wall_thickness(plate_thin, min_wall_mm=1.2, max_samples=300)
    assert res_thin["valid_hit_count"] > 200
    assert res_thin["measured_min_mm"] == pytest.approx(0.8, abs=1e-2)
    assert res_thin["measured_median_mm"] == pytest.approx(0.8, abs=1e-2)
    assert res_thin["thin_sample_fraction"] > 0.85


def test_analyze_pair_clearances_separated_tight_overlapping_nested() -> None:
    box_a = trimesh.creation.box(extents=(10.0, 10.0, 10.0))  # x in [-5, 5]

    # Separated by 0.5 mm (x in [5.5, 15.5])
    box_gap = trimesh.creation.box(extents=(10.0, 10.0, 10.0))
    box_gap.apply_translation((10.5, 0.0, 0.0))
    res_gap = analyze_pair_clearances(box_a, box_gap, target_clearance_mm=0.25, max_samples=200)
    assert res_gap["status"] == "ok"
    assert res_gap["has_collision"] is False
    assert res_gap["min_distance_mm"] == pytest.approx(0.5, abs=1e-3)
    assert res_gap["colliding_count"] == 0
    assert res_gap["tight_count"] == 0

    # Tight clearance 0.1 mm (< target 0.25 mm)
    box_tight = trimesh.creation.box(extents=(10.0, 10.0, 10.0))
    box_tight.apply_translation((10.1, 0.0, 0.0))
    res_tight = analyze_pair_clearances(box_a, box_tight, target_clearance_mm=0.25, max_samples=200)
    assert res_tight["status"] == "tight"
    assert res_tight["has_collision"] is False
    assert res_tight["min_distance_mm"] == pytest.approx(0.1, abs=1e-3)
    assert res_tight["tight_count"] > 0

    # Overlapping by 2.0 mm (x in [3, 13])
    box_overlap = trimesh.creation.box(extents=(10.0, 10.0, 10.0))
    box_overlap.apply_translation((8.0, 0.0, 0.0))
    res_ov = analyze_pair_clearances(box_a, box_overlap, target_clearance_mm=0.25, max_samples=200)
    assert res_ov["status"] == "collision"
    assert res_ov["has_collision"] is True
    assert res_ov["min_distance_mm"] == 0.0
    assert res_ov["min_signed_distance_mm"] < 0.0
    assert res_ov["colliding_count"] > 0

    # Nested smaller box strictly inside larger box
    small = trimesh.creation.box(extents=(2.0, 2.0, 2.0))
    res_nested = analyze_pair_clearances(small, box_a, target_clearance_mm=0.25, max_samples=150)
    assert res_nested["has_collision"] is True
    assert res_nested["status"] == "collision"
    assert res_nested["inside_point_count"] > 0


def test_render_mesh_heatmap_sheet_all_modes_and_cleanup(tmp_path: Path) -> None:
    cyl = trimesh.creation.cylinder(radius=10.0, height=25.0, sections=24)
    cyl.apply_transform(trimesh.transformations.rotation_matrix(np.radians(90.0), [0.0, 1.0, 0.0]))
    mesh_a = tmp_path / "part_a.stl"
    cyl.export(str(mesh_a))

    oh_out = tmp_path / "hm_overhang.png"
    res_oh = render_mesh_heatmap_sheet(mesh_a, oh_out, mode="overhang", resolution=(320, 260))
    assert Path(res_oh["output_path"]).exists()
    assert res_oh["mode"] == "overhang"
    assert len(res_oh["views"]) == 4
    with Image.open(oh_out) as img:
        assert np.asarray(img).std() > 15.0

    plate_thin = trimesh.creation.box(extents=(30.0, 30.0, 0.8))
    mesh_thin = tmp_path / "thin_plate.stl"
    plate_thin.export(str(mesh_thin))
    wt_out = tmp_path / "hm_wall.png"
    res_wt = render_mesh_heatmap_sheet(mesh_thin, wt_out, mode="wall_thickness", min_wall_mm=1.2, resolution=(320, 260))
    assert Path(res_wt["output_path"]).exists()
    assert res_wt["analysis"]["thin_sample_fraction"] > 0.8

    # Combined mode
    comb_out = tmp_path / "hm_combined.png"
    res_comb = render_mesh_heatmap_sheet(mesh_thin, comb_out, mode="combined", min_wall_mm=1.2, resolution=(320, 260))
    assert Path(res_comb["output_path"]).exists()

    # Clearance mode
    box_b = trimesh.creation.box(extents=(20.0, 20.0, 4.0))
    box_b.apply_translation((0.0, 0.0, 2.55))
    mesh_b = tmp_path / "part_b.stl"
    box_b.export(str(mesh_b))
    cl_out = tmp_path / "hm_clearance.png"
    res_cl = render_mesh_heatmap_sheet(
        mesh_thin,
        cl_out,
        mode="clearance",
        secondary_mesh_path=mesh_b,
        target_clearance_mm=0.25,
        resolution=(320, 260),
    )
    assert Path(res_cl["output_path"]).exists()
    assert res_cl["analysis"]["status"] == "tight"

    with pytest.raises(ValueError):
        render_mesh_heatmap_sheet(mesh_a, tmp_path / "bad.png", mode="unknown")

    # Safe cleanup helper
    missing_file = tmp_path / "does_not_exist.stl"
    report = cleanup_temp_exports([mesh_a, mesh_thin, mesh_b, missing_file, tmp_path])
    assert str(mesh_a) in report["deleted"]
    assert str(mesh_thin) in report["deleted"]
    assert str(mesh_b) in report["deleted"]
    assert str(missing_file) in report["missing"]
    assert len(report["errors"]) == 1  # refused to delete directory
    assert not mesh_a.exists()
