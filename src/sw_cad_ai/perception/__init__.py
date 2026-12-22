"""Visual perception pack: annotation sheets, SoM overlays, diffs, and DfAM heatmaps."""

from sw_cad_ai.perception.annotator import (
    build_labeled_contact_sheet,
    build_side_by_side_comparison,
    convert_bmp_to_png,
    render_som_and_grid_overlay,
    render_visual_diff_overlay,
)
from sw_cad_ai.perception.heatmaps import (
    analyze_mesh_overhangs,
    analyze_mesh_wall_thickness,
    analyze_pair_clearances,
    cleanup_temp_exports,
    render_mesh_heatmap_sheet,
)

__all__ = [
    "convert_bmp_to_png",
    "build_labeled_contact_sheet",
    "render_som_and_grid_overlay",
    "render_visual_diff_overlay",
    "build_side_by_side_comparison",
    "analyze_mesh_overhangs",
    "analyze_mesh_wall_thickness",
    "analyze_pair_clearances",
    "render_mesh_heatmap_sheet",
    "cleanup_temp_exports",
]
