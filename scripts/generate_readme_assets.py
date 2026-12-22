#!/usr/bin/env python3
"""Generate deterministic GitHub-native SVG visuals and real perception sample PNGs for README.md.

Usage:
    .venv\\Scripts\\python.exe scripts\\generate_readme_assets.py

Outputs:
    assets/swd-mcp-hero.svg
    assets/swd-mcp-architecture.svg
    assets/swd-mcp-safety-rails.svg
    assets/samples/heatmap_overhang.png
    assets/samples/heatmap_wall_thickness.png
    assets/samples/som_grid_sample.png
    assets/samples/visual_diff_sample.png
"""

from __future__ import annotations

import math
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Iterable

import numpy as np
import trimesh
from PIL import Image, ImageDraw, ImageFont

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = REPO_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from sw_cad_ai.perception import (  # noqa: E402
    render_mesh_heatmap_sheet,
    render_som_and_grid_overlay,
    render_visual_diff_overlay,
)
from sw_cad_ai.perception.heatmaps import _rasterize_mesh_view  # noqa: E402

ASSETS_DIR = REPO_ROOT / "assets"
SAMPLES_DIR = ASSETS_DIR / "samples"

FONT_SANS = "system-ui, -apple-system, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif"
FONT_MONO = "ui-monospace, 'Cascadia Mono', 'Segoe UI Mono', Consolas, 'Liberation Mono', Menlo, monospace"


# ---------------------------------------------------------------------------
# SVG helpers
# ---------------------------------------------------------------------------

def _esc(text: str) -> str:
    return (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def _iso_project(x: float, y: float, z: float, ox: float, oy: float, scale: float = 1.0) -> tuple[float, float]:
    """Simple isometric projection (X right-down, Y left-down, Z straight up)."""
    ang = math.radians(30.0)
    ca = math.cos(ang)
    sa = math.sin(ang)
    px = ox + (x - y) * ca * scale
    py = oy + ((x + y) * sa - z) * scale
    return px, py


def _pts_str(pts: Iterable[tuple[float, float]]) -> str:
    return " ".join(f"{x:.1f},{y:.1f}" for x, y in pts)


def _iso_box_faces(
    x0: float,
    y0: float,
    z0: float,
    dx: float,
    dy: float,
    dz: float,
    ox: float,
    oy: float,
    scale: float,
    *,
    top_fill: str,
    left_fill: str,
    right_fill: str,
    stroke: str = "#38bdf8",
    stroke_opacity: float = 0.45,
    stroke_width: float = 1.1,
) -> list[str]:
    """Return SVG polygon strings for visible top/+X/+Y faces of an axis-aligned iso box."""
    p = lambda x, y, z: _iso_project(x, y, z, ox, oy, scale)
    x1, y1, z1 = x0 + dx, y0 + dy, z0 + dz
    top = [p(x0, y0, z1), p(x1, y0, z1), p(x1, y1, z1), p(x0, y1, z1)]
    # In this projection +Y is front-left face and +X is front-right face
    front_left = [p(x0, y1, z0), p(x1, y1, z0), p(x1, y1, z1), p(x0, y1, z1)]
    front_right = [p(x1, y0, z0), p(x1, y1, z0), p(x1, y1, z1), p(x1, y0, z1)]
    s_attr = f'stroke="{stroke}" stroke-opacity="{stroke_opacity}" stroke-width="{stroke_width}" stroke-linejoin="round"'
    return [
        f'<polygon points="{_pts_str(front_left)}" fill="{left_fill}" {s_attr}/>',
        f'<polygon points="{_pts_str(front_right)}" fill="{right_fill}" {s_attr}/>',
        f'<polygon points="{_pts_str(top)}" fill="{top_fill}" {s_attr}/>',
    ]


def _iso_cylinder_svg(
    cx: float,
    cy: float,
    z0: float,
    dz: float,
    r: float,
    ox: float,
    oy: float,
    scale: float,
    *,
    side_fill: str,
    top_fill: str,
    stroke: str = "#38bdf8",
    stroke_opacity: float = 0.65,
    inner_r: float | None = None,
    segments: int = 36,
) -> list[str]:
    """Render a clean shaded vertical isometric cylinder (optional inner bore)."""
    ang = np.linspace(0, 2 * math.pi, segments, endpoint=False)
    top_ring = [_iso_project(cx + r * math.cos(a), cy + r * math.sin(a), z0 + dz, ox, oy, scale) for a in ang]
    bot_ring = [_iso_project(cx + r * math.cos(a), cy + r * math.sin(a), z0, ox, oy, scale) for a in ang]
    # Extreme silhouette points along screen X
    xs = [pt[0] for pt in top_ring]
    i_min = int(np.argmin(xs))
    i_max = int(np.argmax(xs))
    # Front arc goes from min-x through (+x,+y) quadrant to max-x
    front_top = []
    front_bot = []
    if i_min <= i_max:
        indices = list(range(i_min, i_max + 1))
    else:
        indices = list(range(i_min, segments)) + list(range(0, i_max + 1))
    # Pick whichever arc has larger average screen Y (closer to viewer)
    alt_indices = [i for i in range(segments) if i not in indices or i in (i_min, i_max)]
    arc_a_y = np.mean([top_ring[i][1] for i in indices])
    arc_b_y = np.mean([top_ring[i][1] for i in alt_indices])
    chosen = indices if arc_a_y >= arc_b_y else alt_indices
    # Order chosen arc monotonically by screen X so polygon never self-intersects
    chosen.sort(key=lambda idx: top_ring[idx][0])
    for idx in chosen:
        front_top.append(top_ring[idx])
        front_bot.append(bot_ring[idx])
    side_poly = front_top + list(reversed(front_bot))

    parts = [
        f'<polygon points="{_pts_str(side_poly)}" fill="{side_fill}" stroke="{stroke}" stroke-opacity="{stroke_opacity * 0.8:.2f}" stroke-width="1.0" stroke-linejoin="round"/>',
        f'<polygon points="{_pts_str(top_ring)}" fill="{top_fill}" stroke="{stroke}" stroke-opacity="{stroke_opacity:.2f}" stroke-width="1.2" stroke-linejoin="round"/>',
    ]
    if inner_r is not None and inner_r > 0:
        bore_ring = [
            _iso_project(cx + inner_r * math.cos(a), cy + inner_r * math.sin(a), z0 + dz, ox, oy, scale)
            for a in ang
        ]
        parts.append(
            f'<polygon points="{_pts_str(bore_ring)}" fill="#0a111e" stroke="{stroke}" stroke-opacity="0.75" stroke-width="1.1"/>'
        )
    return parts


def build_hero_svg() -> str:
    w, h = 1280, 400
    ox, oy, sc = 962.0, 224.0, 2.15

    # Build isometric CAD L-bracket + gusset + flanged pin assembly illustration
    cad_elems: list[str] = []
    # Subtle projected footprint shadow
    fp = [
        _iso_project(-48, -32, -16, ox, oy, sc),
        _iso_project(48, -32, -16, ox, oy, sc),
        _iso_project(48, 36, -16, ox, oy, sc),
        _iso_project(-48, 36, -16, ox, oy, sc),
    ]
    cad_elems.append(
        f'<polygon points="{_pts_str(fp)}" fill="#0ea5e9" fill-opacity="0.06" stroke="#38bdf8" stroke-opacity="0.22" stroke-dasharray="5,5" stroke-width="1"/>'
    )
    # Base flange
    cad_elems.extend(
        _iso_box_faces(
            -44, -26, 0, 88, 56, 12, ox, oy, sc,
            top_fill="url(#cadTop)", left_fill="url(#cadLeft)", right_fill="url(#cadRight)",
            stroke="#38bdf8", stroke_opacity=0.62, stroke_width=1.2,
        )
    )
    # Vertical back wall (offset toward -Y/+X edge so interior faces viewer nicely)
    cad_elems.extend(
        _iso_box_faces(
            -44, -26, 12, 88, 16, 52, ox, oy, sc,
            top_fill="url(#cadTopBright)", left_fill="url(#cadLeft)", right_fill="url(#cadRight)",
            stroke="#38bdf8", stroke_opacity=0.70, stroke_width=1.25,
        )
    )
    # Cantilever overhang shelf at top
    cad_elems.extend(
        _iso_box_faces(
            -28, -10, 52, 56, 28, 12, ox, oy, sc,
            top_fill="url(#cadTopAccent)", left_fill="#1e3a5f", right_fill="#152c4a",
            stroke="#7dd3fc", stroke_opacity=0.80, stroke_width=1.25,
        )
    )
    # Triangular stiffening rib
    rib_pts_front = [
        _iso_project(-40, -10, 12, ox, oy, sc),
        _iso_project(-40, 22, 12, ox, oy, sc),
        _iso_project(-40, -10, 50, ox, oy, sc),
    ]
    rib_pts_side = [
        _iso_project(-32, -10, 12, ox, oy, sc),
        _iso_project(-32, 22, 12, ox, oy, sc),
        _iso_project(-32, -10, 50, ox, oy, sc),
    ]
    rib_slope = [rib_pts_front[1], rib_pts_side[1], rib_pts_side[2], rib_pts_front[2]]
    cad_elems.append(
        f'<polygon points="{_pts_str(rib_slope)}" fill="#224168" stroke="#38bdf8" stroke-opacity="0.6" stroke-width="1.05" stroke-linejoin="round"/>'
    )
    cad_elems.append(
        f'<polygon points="{_pts_str(rib_pts_side)}" fill="#162d4c" stroke="#38bdf8" stroke-opacity="0.55" stroke-width="1.05" stroke-linejoin="round"/>'
    )

    # Exploded mating dashed axis + floating precision pin above the base boss
    axis_bot = _iso_project(18, 12, 12, ox, oy, sc)
    axis_top = _iso_project(18, 12, 92, ox, oy, sc)
    cad_elems.append(
        f'<line x1="{axis_bot[0]:.1f}" y1="{axis_bot[1]:.1f}" x2="{axis_top[0]:.1f}" y2="{axis_top[1]:.1f}" stroke="#22c55e" stroke-opacity="0.65" stroke-width="1.2" stroke-dasharray="4,4"/>'
    )
    # Raised collar boss on base flange
    cad_elems.extend(
        _iso_cylinder_svg(
            18, 12, 12, 10, 13, ox, oy, sc,
            side_fill="url(#cylSide)", top_fill="#254873", stroke="#7dd3fc", stroke_opacity=0.80, inner_r=6.8,
        )
    )
    # Hovering precision mating pin (exploded slightly along Z!)
    cad_elems.extend(
        _iso_cylinder_svg(
            18, 12, 42, 34, 6.4, ox, oy, sc,
            side_fill="url(#pinSide)", top_fill="#4ade80", stroke="#86efac", stroke_opacity=0.90, inner_r=None,
        )
    )
    # Left mounting hole ellipse marker on base flange
    ang = np.linspace(0, 2 * math.pi, 32, endpoint=False)
    mh = [_iso_project(-16 + 7.5 * math.cos(a), 14 + 7.5 * math.sin(a), 12, ox, oy, sc) for a in ang]
    cad_elems.append(
        f'<polygon points="{_pts_str(mh)}" fill="#09101d" stroke="#7dd3fc" stroke-opacity="0.72" stroke-width="1.15"/>'
    )

    # Subtle CAD dimension callout lines around the right sculpture
    d1a = _iso_project(-44, 30, 0, ox, oy, sc)
    d1b = _iso_project(44, 30, 0, ox, oy, sc)
    d1a_out = (d1a[0] - 18, d1a[1] + 22)
    d1b_out = (d1b[0] - 18, d1b[1] + 22)
    cad_elems.append(
        f'<line x1="{d1a[0]:.1f}" y1="{d1a[1]:.1f}" x2="{d1a_out[0]:.1f}" y2="{d1a_out[1]:.1f}" stroke="#64748b" stroke-opacity="0.55" stroke-width="0.9"/>'
        f'<line x1="{d1b[0]:.1f}" y1="{d1b[1]:.1f}" x2="{d1b_out[0]:.1f}" y2="{d1b_out[1]:.1f}" stroke="#64748b" stroke-opacity="0.55" stroke-width="0.9"/>'
        f'<line x1="{d1a_out[0]+4:.1f}" y1="{d1a_out[1]-4:.1f}" x2="{d1b_out[0]+4:.1f}" y2="{d1b_out[1]-4:.1f}" stroke="#38bdf8" stroke-opacity="0.55" stroke-width="1" marker-start="url(#dimArrowStart)" marker-end="url(#dimArrowEnd)"/>'
        f'<text x="{(d1a_out[0]+d1b_out[0])/2 - 12:.1f}" y="{(d1a_out[1]+d1b_out[1])/2 + 13:.1f}" fill="#7dd3fc" fill-opacity="0.82" font-family="{FONT_MONO}" font-size="11">88.0 mm</text>'
    )
    # Callout for Ø12.8 pin
    pin_edge = _iso_project(24.5, 12, 72, ox, oy, sc)
    cad_elems.append(
        f'<polyline points="{pin_edge[0]:.1f},{pin_edge[1]:.1f} {pin_edge[0]+34:.1f},{pin_edge[1]-18:.1f} {pin_edge[0]+104:.1f},{pin_edge[1]-18:.1f}" fill="none" stroke="#4ade80" stroke-opacity="0.72" stroke-width="1"/>'
        f'<circle cx="{pin_edge[0]:.1f}" cy="{pin_edge[1]:.1f}" r="2.2" fill="#4ade80"/>'
        f'<text x="{pin_edge[0]+38:.1f}" y="{pin_edge[1]-24:.1f}" fill="#86efac" font-family="{FONT_MONO}" font-size="11">Ø12.8 h6</text>'
    )
    # Datum coordinate triad (lower right corner of sculpture)
    tx, ty = 1170, 322
    cad_elems.append(
        f'<g transform="translate({tx},{ty})">'
        f'<circle cx="0" cy="0" r="34" fill="#0b1220" fill-opacity="0.72" stroke="#334155" stroke-width="1"/>'
        f'<line x1="0" y1="0" x2="22" y2="12" stroke="#ef4444" stroke-width="2.1" stroke-linecap="round"/>'
        f'<line x1="0" y1="0" x2="-22" y2="12" stroke="#22c55e" stroke-width="2.1" stroke-linecap="round"/>'
        f'<line x1="0" y1="0" x2="0" y2="-24" stroke="#3b82f6" stroke-width="2.1" stroke-linecap="round"/>'
        f'<circle cx="0" cy="0" r="2.6" fill="#f1f5f9"/>'
        f'<text x="24" y="18" fill="#fca5a5" font-family="{FONT_MONO}" font-size="10" font-weight="700">X</text>'
        f'<text x="-30" y="18" fill="#86efac" font-family="{FONT_MONO}" font-size="10" font-weight="700">Y</text>'
        f'<text x="-3" y="-26" fill="#93c5fd" font-family="{FONT_MONO}" font-size="10" font-weight="700">Z</text>'
        f'</g>'
    )

    # 6 stat pills arranged in a crisp 3x2 grid on the left (generous widths for cross-platform font metrics)
    pills = [
        ("11 Interop DLLs", "#38bdf8", "#0c2238", "#1e4b73", 158),
        ("54 Eager Tools", "#38bdf8", "#0c2238", "#1e4b73", 150),
        ("248 Catalog Actions", "#818cf8", "#171c3a", "#373f82", 182),
        ("3,523 swCommands_e", "#818cf8", "#171c3a", "#373f82", 180),
        ("SW 2026 Verified Live", "#4ade80", "#0c2419", "#1d5c3e", 196),
        ("Local stdio · MIT", "#fbbf24", "#271d0c", "#664917", 168),
    ]
    pill_svg: list[str] = []
    # Row 1
    px = 68
    py = 266
    for text, fg, bg, bd, pw in pills[:3]:
        pill_svg.append(
            f'<g transform="translate({px},{py})">'
            f'<rect width="{pw}" height="32" rx="16" fill="{bg}" stroke="{bd}" stroke-width="1.2"/>'
            f'<circle cx="15" cy="16" r="3.2" fill="{fg}"/>'
            f'<text x="27" y="20.5" fill="#e2e8f0" font-family="{FONT_MONO}" font-size="12" font-weight="600">{_esc(text)}</text>'
            f'</g>'
        )
        px += pw + 12
    # Row 2
    px = 68
    py = 310
    for text, fg, bg, bd, pw in pills[3:]:
        pill_svg.append(
            f'<g transform="translate({px},{py})">'
            f'<rect width="{pw}" height="32" rx="16" fill="{bg}" stroke="{bd}" stroke-width="1.2"/>'
            f'<circle cx="15" cy="16" r="3.2" fill="{fg}"/>'
            f'<text x="27" y="20.5" fill="#e2e8f0" font-family="{FONT_MONO}" font-size="12" font-weight="600">{_esc(text)}</text>'
            f'</g>'
        )
        px += pw + 12

    return f'''<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" role="img" aria-labelledby="hero-title hero-desc">
  <title id="hero-title">swd-mcp — Early-Bound .NET 8 SolidWorks MCP Server</title>
  <desc id="hero-desc">Dark-engineering CAD banner showing swd-mcp stats, isometric bracket assembly, and datum triad.</desc>
  <defs>
    <linearGradient id="bgGrad" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#070b13"/>
      <stop offset="52%" stop-color="#0c1526"/>
      <stop offset="100%" stop-color="#09111f"/>
    </linearGradient>
    <radialGradient id="glowLeft" cx="0.22" cy="0.38" r="0.45">
      <stop offset="0%" stop-color="#38bdf8" stop-opacity="0.16"/>
      <stop offset="100%" stop-color="#38bdf8" stop-opacity="0"/>
    </radialGradient>
    <radialGradient id="glowRight" cx="0.78" cy="0.52" r="0.38">
      <stop offset="0%" stop-color="#3b82f6" stop-opacity="0.22"/>
      <stop offset="60%" stop-color="#6366f1" stop-opacity="0.08"/>
      <stop offset="100%" stop-color="#0ea5e9" stop-opacity="0"/>
    </radialGradient>
    <linearGradient id="wordGrad" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0%" stop-color="#f8fafc"/>
      <stop offset="72%" stop-color="#e2e8f0"/>
      <stop offset="100%" stop-color="#7dd3fc"/>
    </linearGradient>
    <linearGradient id="cadTop" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#2c4f7a"/>
      <stop offset="100%" stop-color="#1e3a5f"/>
    </linearGradient>
    <linearGradient id="cadTopBright" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#336094"/>
      <stop offset="100%" stop-color="#204068"/>
    </linearGradient>
    <linearGradient id="cadTopAccent" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#0284c7" stop-opacity="0.88"/>
      <stop offset="100%" stop-color="#1d4ed8" stop-opacity="0.80"/>
    </linearGradient>
    <linearGradient id="cadLeft" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#1b3556"/>
      <stop offset="100%" stop-color="#0f2138"/>
    </linearGradient>
    <linearGradient id="cadRight" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#142945"/>
      <stop offset="100%" stop-color="#0b1829"/>
    </linearGradient>
    <linearGradient id="cylSide" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0%" stop-color="#122842"/>
      <stop offset="35%" stop-color="#2f6196"/>
      <stop offset="100%" stop-color="#102238"/>
    </linearGradient>
    <linearGradient id="pinSide" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0%" stop-color="#155e3c"/>
      <stop offset="36%" stop-color="#22c55e"/>
      <stop offset="100%" stop-color="#0f3d28"/>
    </linearGradient>
    <pattern id="gridMinor" width="24" height="24" patternUnits="userSpaceOnUse">
      <path d="M 24 0 L 0 0 0 24" fill="none" stroke="#1e293b" stroke-opacity="0.55" stroke-width="0.7"/>
    </pattern>
    <pattern id="gridMajor" width="96" height="96" patternUnits="userSpaceOnUse">
      <rect width="96" height="96" fill="url(#gridMinor)"/>
      <path d="M 96 0 L 0 0 0 96" fill="none" stroke="#334155" stroke-opacity="0.52" stroke-width="1.0"/>
    </pattern>
    <marker id="dimArrowStart" viewBox="0 0 8 8" refX="1" refY="4" markerWidth="6" markerHeight="6" orient="auto">
      <path d="M 8 1 L 1 4 L 8 7 z" fill="#38bdf8" fill-opacity="0.7"/>
    </marker>
    <marker id="dimArrowEnd" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="6" markerHeight="6" orient="auto">
      <path d="M 0 1 L 7 4 L 0 7 z" fill="#38bdf8" fill-opacity="0.7"/>
    </marker>
    <clipPath id="outerClip">
      <rect x="0" y="0" width="{w}" height="{h}" rx="18"/>
    </clipPath>
  </defs>

  <g clip-path="url(#outerClip)">
    <rect width="{w}" height="{h}" fill="url(#bgGrad)"/>
    <rect width="{w}" height="{h}" fill="url(#gridMajor)"/>
    <rect width="{w}" height="{h}" fill="url(#glowLeft)"/>
    <rect width="{w}" height="{h}" fill="url(#glowRight)"/>

    <!-- Subtle top accent bar -->
    <rect x="0" y="0" width="{w}" height="3" fill="#0ea5e9" fill-opacity="0.75"/>
    <rect x="68" y="0" width="220" height="3" fill="#22c55e" fill-opacity="0.95"/>

    <!-- Engineering drawing sheet corner registration marks -->
    <g stroke="#38bdf8" stroke-opacity="0.45" stroke-width="1.4" fill="none">
      <path d="M 22 40 L 22 22 L 40 22"/>
      <path d="M 1240 22 L 1258 22 L 1258 40"/>
      <path d="M 22 360 L 22 378 L 40 378"/>
      <path d="M 1240 378 L 1258 378 L 1258 360"/>
    </g>
    <text x="1116" y="34" fill="#64748b" font-family="{FONT_MONO}" font-size="10.5" letter-spacing="1.2">DWG: SWD-MCP-V3.2</text>

    <!-- Soft vertical hairline divider keeping typography crisp -->
    <line x1="726" y1="54" x2="726" y2="348" stroke="#334155" stroke-opacity="0.45" stroke-dasharray="3,6"/>

    <!-- Right-side isometric CAD assembly -->
    <g>
      {"".join(cad_elems)}
    </g>

    <!-- Eyebrow badge -->
    <g transform="translate(68,66)">
      <rect width="292" height="26" rx="6" fill="#0f2138" stroke="#1e4b73" stroke-width="1.1"/>
      <circle cx="14" cy="13" r="3.5" fill="#22c55e"/>
      <text x="26" y="17.5" fill="#7dd3fc" font-family="{FONT_MONO}" font-size="11.5" font-weight="700" letter-spacing="1.1">v3.2 · WINDOWS x64 · OPEN SOURCE</text>
    </g>

    <!-- Precision geometric cube icon beside wordmark -->
    <g transform="translate(68,118)">
      <polygon points="28,2 52,16 28,30 4,16" fill="#38bdf8" fill-opacity="0.92" stroke="#bae6fd" stroke-width="1"/>
      <polygon points="4,16 28,30 28,58 4,44" fill="#1d4ed8" fill-opacity="0.92" stroke="#93c5fd" stroke-width="1"/>
      <polygon points="52,16 28,30 28,58 52,44" fill="#0f294a" stroke="#7dd3fc" stroke-width="1"/>
      <circle cx="28" cy="30" r="3.2" fill="#f8fafc"/>
    </g>

    <!-- Main wordmark -->
    <text x="136" y="170" fill="url(#wordGrad)" font-family="{FONT_SANS}" font-size="68" font-weight="800" letter-spacing="-2.2">swd-mcp</text>

    <!-- Tagline -->
    <text x="68" y="210" fill="#cbd5e1" font-family="{FONT_SANS}" font-size="21.5" font-weight="500">Early-Bound .NET 8 SolidWorks MCP Server + Engineering Skill</text>
    <text x="68" y="239" fill="#7c93b0" font-family="{FONT_MONO}" font-size="12.5">Closed-loop CAD verification  ·  DPI-aware UIA SoM  ·  Hard runtime safety rails</text>

    <!-- Stat pills -->
    {"".join(pill_svg)}
  </g>
  <rect x="0.75" y="0.75" width="{w - 1.5}" height="{h - 1.5}" rx="17.5" fill="none" stroke="#2c3e58" stroke-width="1.5"/>
</svg>
'''


def build_architecture_svg() -> str:
    w, h = 1280, 640

    # AI client chips inside Top Left card (x=48..664)
    clients = [
        ("Claude Desktop", 68, 128, 122),
        ("Claude Code", 200, 128, 108),
        ("Cursor", 318, 128, 80),
        ("VS Code", 408, 128, 88),
        ("Gemini CLI", 506, 128, 100),
        ("Antigravity", 68, 158, 106),
        ("Codex", 184, 158, 80),
    ]
    client_chips = []
    for label, cx, cy, cw in clients:
        client_chips.append(
            f'<rect x="{cx}" y="{cy}" width="{cw}" height="24" rx="5" fill="#17243a" stroke="#2d4a73" stroke-width="1"/>'
            f'<text x="{cx + cw/2:.1f}" y="{cy + 16}" text-anchor="middle" fill="#e2e8f0" font-family="{FONT_MONO}" font-size="11.2" font-weight="600">{_esc(label)}</text>'
        )
    # Compact local stdio badge next to Codex (generous width for cross-platform monospace rendering)
    client_chips.append(
        f'<rect x="278" y="158" width="278" height="24" rx="5" fill="#0d261c" stroke="#1f6344" stroke-width="1"/>'
        f'<text x="417" y="174" text-anchor="middle" fill="#86efac" font-family="{FONT_MONO}" font-size="10.8" font-weight="600">local stdio · .mcpb (zero open ports)</text>'
    )

    # Control ladder tiers inside Middle Right card (x=568..1052, y=224..468)
    tiers = [
        ("1", ".NET 8 STA Sidecar", "248 Typed Actions · 14 workbenches", "#38bdf8", "#0c2238"),
        ("2", "Command Catalog", "3,523 Reflected swCommands_e", "#60a5fa", "#11203d"),
        ("3", "DPI-Aware UIA", "Per-Monitor v2 · Set-of-Mark som_id", "#818cf8", "#181d3d"),
        ("4", "PID-Locked Win32 GUI", "Explicit dialogs · zero focus theft", "#f59e0b", "#2a1f0d"),
        ("5", "Guarded run_sw_python", "AST/policy-checked fallback", "#fb7185", "#2b121b"),
    ]
    tier_svg = []
    ty = 272
    for num, t_name, t_desc, accent, bg in tiers:
        tier_svg.append(
            f'<g transform="translate(586,{ty})">'
            f'<rect width="448" height="33" rx="6" fill="{bg}" stroke="{accent}" stroke-opacity="0.45" stroke-width="1"/>'
            f'<rect x="0" y="0" width="32" height="33" rx="6" fill="{accent}" fill-opacity="0.22"/>'
            f'<text x="16" y="21.5" text-anchor="middle" fill="{accent}" font-family="{FONT_MONO}" font-size="13" font-weight="800">{num}</text>'
            f'<text x="44" y="21" fill="#f1f5f9" font-family="{FONT_SANS}" font-size="12.8" font-weight="700">{_esc(t_name)}</text>'
            f'<text x="436" y="20.5" text-anchor="end" fill="#cbd5e1" font-family="{FONT_MONO}" font-size="10.8">{_esc(t_desc)}</text>'
            f'</g>'
        )
        ty += 38

    # 11 Interop DLL pills in Bottom Layer (x=48..1052, y=506..608)
    dll_row1 = ["sldworks", "swconst", "swcommands", "cosworks", "swmotionstudy", "swdimxpert"]
    dll_row2 = ["sw3dprinter", "SWRoutingLib", "sldcostingapi", "dsgnchk", "sustainability"]
    dll_svg = []
    def _place_dll_row(names: list[str], y_pos: int) -> None:
        x_cur = 70
        for d in names:
            dw = max(92, len(d) * 8 + 26)
            dll_svg.append(
                f'<rect x="{x_cur}" y="{y_pos}" width="{dw}" height="24" rx="5" fill="#102136" stroke="#28507a" stroke-width="1"/>'
                f'<text x="{x_cur + dw/2:.1f}" y="{y_pos + 16}" text-anchor="middle" fill="#bae6fd" font-family="{FONT_MONO}" font-size="11.2" font-weight="600">{_esc(d)}</text>'
            )
            x_cur += dw + 10
    _place_dll_row(dll_row1, 548)
    _place_dll_row(dll_row2, 578)

    # Side-return Closed-Loop Truth items
    truth_items = [
        ("Contact Sheets", "#4ade80"),
        ("DfAM Heatmaps", "#4ade80"),
        ("Visual Diff", "#38bdf8"),
        ("ClosestDistance", "#38bdf8"),
        ("6-DOF Wiggle", "#a78bfa"),
        ("assembly_diff", "#fbbf24"),
    ]
    truth_svg = []
    ry = 224
    for label, dot_c in truth_items:
        truth_svg.append(
            f'<g transform="translate(1098,{ry})">'
            f'<rect width="128" height="36" rx="7" fill="#0d221c" stroke="#1f5940" stroke-width="1.05"/>'
            f'<circle cx="14" cy="18" r="3.4" fill="{dot_c}"/>'
            f'<text x="24" y="22" fill="#e2e8f0" font-family="{FONT_MONO}" font-size="10.8" font-weight="600">{_esc(label)}</text>'
            f'</g>'
        )
        ry += 46

    return f'''<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" role="img" aria-labelledby="arch-title arch-desc">
  <title id="arch-title">swd-mcp Architecture Diagram</title>
  <desc id="arch-desc">Architecture showing AI clients and swd-engineering skill connecting over local stdio to swd-mcp Python server, 5-tier control ladder, SolidWorks 2026 with 11 interop DLLs, and closed-loop truth feedback rail.</desc>
  <defs>
    <linearGradient id="archBg" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#070c14"/>
      <stop offset="100%" stop-color="#0c1524"/>
    </linearGradient>
    <pattern id="archGrid" width="32" height="32" patternUnits="userSpaceOnUse">
      <path d="M 32 0 L 0 0 0 32" fill="none" stroke="#1e293b" stroke-opacity="0.48" stroke-width="0.7"/>
    </pattern>
    <marker id="arrCyan" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" orient="auto">
      <path d="M 0 1 L 9 5 L 0 9 z" fill="#38bdf8"/>
    </marker>
    <marker id="arrGreen" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" orient="auto">
      <path d="M 0 1 L 9 5 L 0 9 z" fill="#22c55e"/>
    </marker>
    <marker id="arrBlue" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" orient="auto">
      <path d="M 0 1 L 9 5 L 0 9 z" fill="#60a5fa"/>
    </marker>
  </defs>

  <rect width="{w}" height="{h}" rx="16" fill="url(#archBg)"/>
  <rect width="{w}" height="{h}" rx="16" fill="url(#archGrid)"/>
  <rect x="0.75" y="0.75" width="{w - 1.5}" height="{h - 1.5}" rx="15.5" fill="none" stroke="#2c3e58" stroke-width="1.5"/>

  <!-- Header -->
  <text x="48" y="42" fill="#f8fafc" font-family="{FONT_SANS}" font-size="23" font-weight="800" letter-spacing="-0.4">swd-mcp System Architecture</text>
  <text x="48" y="62" fill="#94a3b8" font-family="{FONT_MONO}" font-size="11.8">Closed-loop SolidWorks 2026 automation  ·  Local stdio default  ·  11 Interop DLLs</text>
  <rect x="1032" y="24" width="206" height="28" rx="14" fill="#0d241a" stroke="#1e5f40" stroke-width="1.1"/>
  <circle cx="1048" cy="38" r="3.6" fill="#22c55e"/>
  <text x="1060" y="42.5" fill="#86efac" font-family="{FONT_MONO}" font-size="11" font-weight="700">VERIFIED LIVE · SW 2026</text>

  <!-- TOP LEFT: AI CLIENTS -->
  <rect x="48" y="84" width="600" height="108" rx="12" fill="#101827" stroke="#2d4a73" stroke-width="1.4"/>
  <rect x="48" y="84" width="600" height="4" rx="2" fill="#38bdf8"/>
  <text x="68" y="112" fill="#f8fafc" font-family="{FONT_SANS}" font-size="15.5" font-weight="700">AI Clients</text>
  <text x="150" y="112" fill="#7dd3fc" font-family="{FONT_MONO}" font-size="11">MCP Hosts · Windows Desktop</text>
  {"".join(client_chips)}

  <!-- Link AI Clients <-> Skill -->
  <line x1="648" y1="138" x2="678" y2="138" stroke="#818cf8" stroke-width="2" stroke-dasharray="4,3"/>

  <!-- TOP RIGHT: swd-engineering SKILL -->
  <rect x="678" y="84" width="374" height="108" rx="12" fill="#13162b" stroke="#4c51a3" stroke-width="1.4"/>
  <rect x="678" y="84" width="374" height="4" rx="2" fill="#818cf8"/>
  <text x="698" y="112" fill="#f8fafc" font-family="{FONT_SANS}" font-size="15.5" font-weight="700">swd-engineering Skill</text>
  <text x="698" y="131" fill="#a5b4fc" font-family="{FONT_MONO}" font-size="11">Portable zero-hardcoding engineering brain</text>
  <g transform="translate(698,148)">
    <rect width="90" height="26" rx="5" fill="#1e2247" stroke="#5b62c4" stroke-width="1"/>
    <text x="45" y="17" text-anchor="middle" fill="#e0e7ff" font-family="{FONT_MONO}" font-size="11" font-weight="600">Modes A–E</text>
    <rect x="100" y="0" width="104" height="26" rx="5" fill="#1e2247" stroke="#5b62c4" stroke-width="1"/>
    <text x="152" y="17" text-anchor="middle" fill="#e0e7ff" font-family="{FONT_MONO}" font-size="11" font-weight="600">Grill-First</text>
    <rect x="214" y="0" width="118" height="26" rx="5" fill="#1e2247" stroke="#5b62c4" stroke-width="1"/>
    <text x="273" y="17" text-anchor="middle" fill="#e0e7ff" font-family="{FONT_MONO}" font-size="11" font-weight="600">Deep Research</text>
  </g>

  <!-- Arrow Top -> Middle Left (MCP stdio) -->
  <line x1="286" y1="192" x2="286" y2="224" stroke="#38bdf8" stroke-width="2.2" marker-end="url(#arrCyan)"/>
  <rect x="298" y="198" width="132" height="20" rx="4" fill="#0c1524" stroke="#1e4b73" stroke-width="0.9"/>
  <text x="364" y="212" text-anchor="middle" fill="#7dd3fc" font-family="{FONT_MONO}" font-size="10.4" font-weight="600">JSON-RPC over stdio</text>

  <!-- MIDDLE LEFT: Python MCP Server -->
  <rect x="48" y="226" width="466" height="244" rx="12" fill="#101827" stroke="#0e7490" stroke-width="1.4"/>
  <rect x="48" y="226" width="466" height="4" rx="2" fill="#0ea5e9"/>
  <text x="68" y="254" fill="#f8fafc" font-family="{FONT_SANS}" font-size="15.5" font-weight="700">swd-mcp Python MCP Server</text>
  <text x="312" y="254" fill="#38bdf8" font-family="{FONT_MONO}" font-size="11">sw_cad_ai · Python 3.10+</text>

  <!-- Sub-card 1 -->
  <g transform="translate(68,272)">
    <rect width="426" height="54" rx="8" fill="#132238" stroke="#25547d" stroke-width="1"/>
    <text x="16" y="23" fill="#f1f5f9" font-family="{FONT_SANS}" font-size="13.5" font-weight="700">54 Eager MCP Doors</text>
    <text x="16" y="42" fill="#94a3b8" font-family="{FONT_MONO}" font-size="11">Progressive disclosure  ·  zero context tool bloat</text>
    <rect x="330" y="15" width="82" height="24" rx="12" fill="#0c2f4a" stroke="#38bdf8" stroke-opacity="0.6"/>
    <text x="371" y="31" text-anchor="middle" fill="#7dd3fc" font-family="{FONT_MONO}" font-size="10.5" font-weight="700">TIERED API</text>
  </g>
  <!-- Sub-card 2 -->
  <g transform="translate(68,336)">
    <rect width="426" height="54" rx="8" fill="#132238" stroke="#25547d" stroke-width="1"/>
    <text x="16" y="23" fill="#f1f5f9" font-family="{FONT_SANS}" font-size="13.5" font-weight="700">Option C Perception Pack</text>
    <text x="16" y="42" fill="#94a3b8" font-family="{FONT_MONO}" font-size="11">Contact sheets · SoM grid · Diffs · DfAM heatmaps</text>
    <rect x="330" y="15" width="82" height="24" rx="12" fill="#0c2b22" stroke="#22c55e" stroke-opacity="0.6"/>
    <text x="371" y="31" text-anchor="middle" fill="#86efac" font-family="{FONT_MONO}" font-size="10.5" font-weight="700">NUMPY+PIL</text>
  </g>
  <!-- Sub-card 3 -->
  <g transform="translate(68,400)">
    <rect width="426" height="54" rx="8" fill="#132238" stroke="#25547d" stroke-width="1"/>
    <text x="16" y="23" fill="#f1f5f9" font-family="{FONT_SANS}" font-size="13.5" font-weight="700">v3.1 Local JSONL Logs &amp; Feedback</text>
    <text x="16" y="42" fill="#94a3b8" font-family="{FONT_MONO}" font-size="11">Dated logs · secret redaction · SWD_LOGGING=0</text>
    <rect x="330" y="15" width="82" height="24" rx="12" fill="#291e0d" stroke="#f59e0b" stroke-opacity="0.6"/>
    <text x="371" y="31" text-anchor="middle" fill="#fcd34d" font-family="{FONT_MONO}" font-size="10.5" font-weight="700">LOCAL ONLY</text>
  </g>

  <!-- Arrow Middle Left -> Middle Right -->
  <line x1="514" y1="348" x2="564" y2="348" stroke="#38bdf8" stroke-width="2.2" marker-end="url(#arrCyan)"/>
  <text x="540" y="330" text-anchor="middle" fill="#7dd3fc" font-family="{FONT_MONO}" font-size="9.5" font-weight="600">Loopback</text>
  <text x="540" y="341" text-anchor="middle" fill="#94a3b8" font-family="{FONT_MONO}" font-size="9.2">127.0.0.1</text>

  <!-- MIDDLE RIGHT: 5-Tier Control Ladder -->
  <rect x="568" y="226" width="484" height="244" rx="12" fill="#101827" stroke="#3b5178" stroke-width="1.4"/>
  <rect x="568" y="226" width="484" height="4" rx="2" fill="#60a5fa"/>
  <text x="588" y="254" fill="#f8fafc" font-family="{FONT_SANS}" font-size="15.5" font-weight="700">5-Tier Control Ladder</text>
  <text x="782" y="254" fill="#94a3b8" font-family="{FONT_MONO}" font-size="10.8">fastest typed → safe fallback</text>
  {"".join(tier_svg)}

  <!-- Arrow Middle Right -> Bottom -->
  <line x1="810" y1="470" x2="810" y2="504" stroke="#60a5fa" stroke-width="2.2" marker-end="url(#arrBlue)"/>
  <rect x="556" y="476" width="242" height="20" rx="4" fill="#0c1524" stroke="#284870" stroke-width="0.9"/>
  <text x="677" y="490" text-anchor="middle" fill="#93c5fd" font-family="{FONT_MONO}" font-size="10.2" font-weight="600">Early-Bound COM · STA Thread Only</text>

  <!-- BOTTOM: Live SolidWorks 2026 + 11 Interop DLLs -->
  <rect x="48" y="506" width="1004" height="108" rx="12" fill="#0e1b2d" stroke="#1e5940" stroke-width="1.5"/>
  <rect x="48" y="506" width="1004" height="4" rx="2" fill="#22c55e"/>
  <text x="70" y="534" fill="#f8fafc" font-family="{FONT_SANS}" font-size="16" font-weight="700">Live SolidWorks 2026 (34.0.0)</text>
  <text x="330" y="534" fill="#86efac" font-family="{FONT_MONO}" font-size="11.5" font-weight="600">·  11 Early-Bound Interop DLLs (Dispatch Blocked)</text>
  <rect x="850" y="518" width="182" height="24" rx="12" fill="#0c261c" stroke="#22c55e" stroke-opacity="0.65"/>
  <text x="941" y="534" text-anchor="middle" fill="#86efac" font-family="{FONT_MONO}" font-size="10.5" font-weight="700">SINGLE INSTANCE GUARD</text>
  {"".join(dll_svg)}

  <!-- SIDE-RETURN: Closed-Loop Truth Rail -->
  <rect x="1084" y="84" width="156" height="530" rx="12" fill="#0b1a16" stroke="#1f6344" stroke-width="1.5"/>
  <rect x="1084" y="84" width="156" height="4" rx="2" fill="#22c55e"/>
  <text x="1162" y="116" text-anchor="middle" fill="#4ade80" font-family="{FONT_MONO}" font-size="11.8" font-weight="800" letter-spacing="0.8">CLOSED-LOOP</text>
  <text x="1162" y="135" text-anchor="middle" fill="#f8fafc" font-family="{FONT_SANS}" font-size="16.5" font-weight="800">TRUTH</text>
  <text x="1162" y="156" text-anchor="middle" fill="#86efac" font-family="{FONT_MONO}" font-size="10">Verify every edit</text>
  <line x1="1104" y1="170" x2="1220" y2="170" stroke="#1f6344" stroke-width="1"/>
  <!-- Upward spine pulse -->
  <line x1="1162" y1="216" x2="1162" y2="180" stroke="#22c55e" stroke-width="2" marker-end="url(#arrGreen)"/>
  {"".join(truth_svg)}
  <line x1="1162" y1="560" x2="1162" y2="502" stroke="#22c55e" stroke-width="2" marker-end="url(#arrGreen)"/>
  <text x="1162" y="592" text-anchor="middle" fill="#6ee7b7" font-family="{FONT_MONO}" font-size="9.8">Measured geometry</text>
  <text x="1162" y="604" text-anchor="middle" fill="#6ee7b7" font-family="{FONT_MONO}" font-size="9.8">+ visual feedback</text>

  <!-- Feed Bottom -> Truth Rail -->
  <line x1="1052" y1="560" x2="1081" y2="560" stroke="#22c55e" stroke-width="2.4" marker-end="url(#arrGreen)"/>
  <!-- Feed Truth Rail -> AI Clients / Skill (closed loop!) -->
  <line x1="1084" y1="138" x2="1055" y2="138" stroke="#22c55e" stroke-width="2.4" marker-end="url(#arrGreen)"/>

  <!-- Bottom micro-caption -->
  <text x="48" y="630" fill="#64748b" font-family="{FONT_MONO}" font-size="10.2">All geometry exports, renders, and redacted JSONL logs remain local on disk — no telemetry, no remote cloud CAD uploads.</text>
</svg>
'''


def build_safety_rails_svg() -> str:
    w, h = 1280, 260
    cards = [
        (
            "RAIL 01",
            "1 SLDWORKS.exe",
            "Zero zombie spawns",
            "Blocks late-bound Dispatch",
            "Single-Instance COM",
            "#22c55e",
            "#0b2318",
            # Icon: single clean framed window with check
            '<rect x="0" y="2" width="28" height="22" rx="4" fill="none" stroke="#4ade80" stroke-width="2"/>'
            '<line x1="0" y1="9" x2="28" y2="9" stroke="#4ade80" stroke-width="1.6"/>'
            '<path d="M 8 15.5 L 12.2 19.5 L 20.5 11.5" fill="none" stroke="#86efac" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round"/>',
        ),
        (
            "RAIL 02",
            "≤ 2 Visible Tabs",
            "Auto-closes helper scratch docs",
            "Stops ghost Assem1 buildup",
            "Tab Budget Guard",
            "#38bdf8",
            "#0b2034",
            # Icon: two stacked clean document tabs
            '<rect x="6" y="1" width="22" height="17" rx="3" fill="none" stroke="#38bdf8" stroke-opacity="0.55" stroke-width="1.8"/>'
            '<rect x="0" y="7" width="22" height="17" rx="3" fill="#0d2238" stroke="#7dd3fc" stroke-width="2"/>'
            '<line x1="4" y1="13" x2="18" y2="13" stroke="#7dd3fc" stroke-width="1.6"/>'
            '<line x1="4" y1="18" x2="13" y2="18" stroke="#38bdf8" stroke-width="1.6"/>',
        ),
        (
            "RAIL 03",
            "RAM · Hang · Dialogs",
            "2 GB free RAM floor + hang check",
            "Explicit button pick, PID-locked",
            "Per-Monitor v2 Safe",
            "#f59e0b",
            "#271c0a",
            # Icon: gauge / shield alert
            '<path d="M 14 2 L 26 7 L 26 15 C 26 21 20 24.5 14 26.5 C 8 24.5 2 21 2 15 L 2 7 Z" fill="none" stroke="#fbbf24" stroke-width="2" stroke-linejoin="round"/>'
            '<line x1="14" y1="9" x2="14" y2="15.5" stroke="#fde68a" stroke-width="2.2" stroke-linecap="round"/>'
            '<circle cx="14" cy="20" r="1.4" fill="#fde68a"/>',
        ),
        (
            "RAIL 04",
            "Snapshot · Diff · Logs",
            "Pre/post Transform2 delta diff",
            "Local redacted JSONL logging",
            "SWD_LOGGING=0 Opt-Out",
            "#818cf8",
            "#161936",
            # Icon: delta layers + log lines
            '<rect x="0" y="3" width="17" height="18" rx="3" fill="none" stroke="#818cf8" stroke-width="1.8"/>'
            '<rect x="11" y="7" width="17" height="18" rx="3" fill="#161936" stroke="#a5b4fc" stroke-width="2"/>'
            '<line x1="15" y1="13" x2="24" y2="13" stroke="#a5b4fc" stroke-width="1.6"/>'
            '<line x1="15" y1="18" x2="22" y2="18" stroke="#818cf8" stroke-width="1.6"/>',
        ),
    ]

    card_svg = []
    cw = 287
    gap = 20
    cx = 36
    for tag, title, d1, d2, pill, accent, bg_pill, icon_svg in cards:
        card_svg.append(
            f'<g transform="translate({cx},52)">'
            f'<rect width="{cw}" height="186" rx="12" fill="#101827" stroke="#2c3e58" stroke-width="1.4"/>'
            f'<rect width="{cw}" height="4" rx="2" fill="{accent}"/>'
            f'<g transform="translate(22,22)">{icon_svg}</g>'
            f'<rect x="64" y="24" width="76" height="22" rx="11" fill="{bg_pill}" stroke="{accent}" stroke-opacity="0.55" stroke-width="1"/>'
            f'<text x="102" y="39" text-anchor="middle" fill="{accent}" font-family="{FONT_MONO}" font-size="10.2" font-weight="800" letter-spacing="0.6">{tag}</text>'
            f'<text x="22" y="80" fill="#f8fafc" font-family="{FONT_SANS}" font-size="20.5" font-weight="800" letter-spacing="-0.3">{_esc(title)}</text>'
            f'<line x1="22" y1="94" x2="{cw - 22}" y2="94" stroke="#24344d" stroke-width="1"/>'
            f'<text x="22" y="116" fill="#cbd5e1" font-family="{FONT_SANS}" font-size="13">{_esc(d1)}</text>'
            f'<text x="22" y="136" fill="#94a3b8" font-family="{FONT_SANS}" font-size="12.5">{_esc(d2)}</text>'
            f'<rect x="22" y="150" width="176" height="24" rx="6" fill="{bg_pill}" stroke="{accent}" stroke-opacity="0.35" stroke-width="0.9"/>'
            f'<text x="34" y="166" fill="{accent}" font-family="{FONT_MONO}" font-size="10.5" font-weight="700">{_esc(pill)}</text>'
            f'</g>'
        )
        cx += cw + gap

    return f'''<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" role="img" aria-labelledby="rails-title rails-desc">
  <title id="rails-title">swd-mcp Runtime Safety Rails</title>
  <desc id="rails-desc">Four hard runtime safety rails: single SolidWorks process, max 2 visible tabs, RAM/hang/dialog protection, and snapshot diff with redacted local JSONL logging.</desc>
  <defs>
    <linearGradient id="railsBg" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#070c14"/>
      <stop offset="100%" stop-color="#0c1524"/>
    </linearGradient>
    <pattern id="railsGrid" width="28" height="28" patternUnits="userSpaceOnUse">
      <path d="M 28 0 L 0 0 0 28" fill="none" stroke="#1e293b" stroke-opacity="0.45" stroke-width="0.7"/>
    </pattern>
  </defs>

  <rect width="{w}" height="{h}" rx="16" fill="url(#railsBg)"/>
  <rect width="{w}" height="{h}" rx="16" fill="url(#railsGrid)"/>
  <rect x="0.75" y="0.75" width="{w - 1.5}" height="{h - 1.5}" rx="15.5" fill="none" stroke="#2c3e58" stroke-width="1.5"/>

  <text x="36" y="34" fill="#cbd5e1" font-family="{FONT_MONO}" font-size="12" font-weight="700" letter-spacing="1.4">HARD RUNTIME SAFETY RAILS  ·  ENFORCED IN CODE BEFORE EVERY ACTION</text>
  <text x="1244" y="34" text-anchor="end" fill="#64748b" font-family="{FONT_MONO}" font-size="11">LOCAL STDIO · NO REMOTE PORTS</text>

  {"".join(card_svg)}
</svg>
'''


# ---------------------------------------------------------------------------
# Realistic synthetic CAD meshes (100% pure NumPy + trimesh, zero extra deps)
# ---------------------------------------------------------------------------

def _box(dx: float, dy: float, dz: float, tx: float = 0.0, ty: float = 0.0, tz: float = 0.0) -> trimesh.Trimesh:
    """Create a watertight box whose min corner is at (tx, ty, tz)."""
    m = trimesh.creation.box(extents=(dx, dy, dz))
    m.apply_translation((tx + dx / 2.0, ty + dy / 2.0, tz + dz / 2.0))
    return m


def _extrude_yz_profile_x(profile_yz: list[tuple[float, float]], x0: float, x1: float) -> trimesh.Trimesh:
    """Extrude a simple CCW 2D polygon in the YZ plane along +X from x0 to x1 (fan/ear-clip safe).

    Uses exact 2D ear-clipping so concave L/stepped bracket cross-sections are 100% watertight.
    """
    pts2d = np.asarray(profile_yz, dtype=np.float64)
    n = len(pts2d)
    assert n >= 3

    def _cross2(a: np.ndarray, b: np.ndarray, c: np.ndarray) -> float:
        return float((b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]))

    def _signed_area(p: np.ndarray) -> float:
        return 0.5 * float(np.sum(p[:, 0] * np.roll(p[:, 1], -1) - np.roll(p[:, 0], -1) * p[:, 1]))

    if _signed_area(pts2d) < 0:
        pts2d = pts2d[::-1].copy()

    def _pt_in_tri(p: np.ndarray, a: np.ndarray, b: np.ndarray, c: np.ndarray) -> bool:
        c1 = _cross2(a, b, p)
        c2 = _cross2(b, c, p)
        c3 = _cross2(c, a, p)
        return (c1 >= -1e-9) and (c2 >= -1e-9) and (c3 >= -1e-9)

    rem = list(range(n))
    tris2d: list[tuple[int, int, int]] = []
    guard = 0
    while len(rem) > 3 and guard < n * n + 10:
        guard += 1
        clipped = False
        m = len(rem)
        for i in range(m):
            ia, ib, ic = rem[(i - 1) % m], rem[i], rem[(i + 1) % m]
            a, b, c = pts2d[ia], pts2d[ib], pts2d[ic]
            if _cross2(a, b, c) <= 1e-9:
                continue
            if any(_pt_in_tri(pts2d[idx], a, b, c) for idx in rem if idx not in (ia, ib, ic)):
                continue
            tris2d.append((ia, ib, ic))
            rem.pop(i)
            clipped = True
            break
        if not clipped:
            raise RuntimeError("Ear-clipping failed on YZ profile.")
    if len(rem) == 3:
        tris2d.append((rem[0], rem[1], rem[2]))

    # Build 3D vertices: [0..n-1] at x0, [n..2n-1] at x1
    v0 = np.column_stack([np.full(n, x0), pts2d])
    v1 = np.column_stack([np.full(n, x1), pts2d])
    verts = np.vstack([v0, v1])

    faces: list[list[int]] = []
    # Cap at x0 (outward normal -X) and x1 (outward normal +X)
    for ia, ib, ic in tris2d:
        faces.append([ia, ic, ib])
        faces.append([n + ia, n + ib, n + ic])
    # Side quads connecting loop edge i -> j
    for i in range(n):
        j = (i + 1) % n
        faces.append([i, j, n + j])
        faces.append([i, n + j, n + i])

    mesh = trimesh.Trimesh(vertices=verts, faces=np.asarray(faces, dtype=np.int64), process=True)
    trimesh.repair.fix_normals(mesh)
    return mesh


def _extrude_annulus_z(
    cx: float,
    cy: float,
    r_in: float,
    r_out: float,
    z0: float,
    z1: float,
    segments: int = 28,
) -> trimesh.Trimesh:
    """Create a watertight hollow vertical cylinder (raised collar boss with bore)."""
    ang = np.linspace(0.0, 2.0 * math.pi, segments, endpoint=False)
    co, si = np.cos(ang), np.sin(ang)
    ob = np.column_stack([cx + r_out * co, cy + r_out * si, np.full(segments, z0)])
    ot = np.column_stack([cx + r_out * co, cy + r_out * si, np.full(segments, z1)])
    ib = np.column_stack([cx + r_in * co, cy + r_in * si, np.full(segments, z0)])
    it = np.column_stack([cx + r_in * co, cy + r_in * si, np.full(segments, z1)])
    verts = np.vstack([ob, ot, ib, it])
    s = segments
    faces: list[list[int]] = []
    for i in range(s):
        j = (i + 1) % s
        # Outer wall
        faces.append([i, j, s + j])
        faces.append([i, s + j, s + i])
        # Inner bore wall (normals inward toward axis)
        faces.append([2 * s + i, 3 * s + j, 2 * s + j])
        faces.append([2 * s + i, 3 * s + i, 3 * s + j])
        # Top ring
        faces.append([s + i, s + j, 3 * s + j])
        faces.append([s + i, 3 * s + j, 3 * s + i])
        # Bottom ring
        faces.append([i, 2 * s + j, j])
        faces.append([i, 2 * s + i, 2 * s + j])
    mesh = trimesh.Trimesh(vertices=verts, faces=np.asarray(faces, dtype=np.int64), process=True)
    trimesh.repair.fix_normals(mesh)
    return mesh


def _rect_with_hole_z(
    x0: float,
    x1: float,
    y0: float,
    y1: float,
    cx: float,
    cy: float,
    r: float,
    z0: float,
    z1: float,
    segments: int = 24,
) -> trimesh.Trimesh:
    """Watertight rectangular block with an exact circular through-hole along Z (zero boolean deps).

    Maps each circular angle ray radially onto the rectangle perimeter so cap quads stay clean & watertight.
    """
    assert segments % 4 == 0, "segments must be a multiple of 4 to hit corners cleanly"
    # Build exact evenly sampled angles that hit rectangle corners at exact angles? Simple ray-box cast works cleanly!
    # Compute corner angles so the 4 corners appear as exact ring vertices.
    corner_pts = [(x1, y1), (x0, y1), (x0, y0), (x1, y0)]
    perim_pts: list[tuple[float, float]] = []
    per_side = segments // 4
    for s_idx in range(4):
        p_a = np.array(corner_pts[s_idx], dtype=np.float64)
        p_b = np.array(corner_pts[(s_idx + 1) % 4], dtype=np.float64)
        for k in range(per_side):
            t = k / float(per_side)
            pt = p_a * (1.0 - t) + p_b * t
            perim_pts.append((float(pt[0]), float(pt[1])))
    outer_xy = np.asarray(perim_pts, dtype=np.float64)
    ang = np.arctan2(outer_xy[:, 1] - cy, outer_xy[:, 0] - cx)
    inner_xy = np.column_stack([cx + r * np.cos(ang), cy + r * np.sin(ang)])

    n = len(outer_xy)
    ob = np.column_stack([outer_xy, np.full(n, z0)])
    ot = np.column_stack([outer_xy, np.full(n, z1)])
    ib = np.column_stack([inner_xy, np.full(n, z0)])
    it = np.column_stack([inner_xy, np.full(n, z1)])
    verts = np.vstack([ob, ot, ib, it])

    faces: list[list[int]] = []
    for i in range(n):
        j = (i + 1) % n
        faces.append([i, j, n + j])
        faces.append([i, n + j, n + i])
        faces.append([2 * n + i, 3 * n + j, 2 * n + j])
        faces.append([2 * n + i, 3 * n + i, 3 * n + j])
        faces.append([n + i, n + j, 3 * n + j])
        faces.append([n + i, 3 * n + j, 3 * n + i])
        faces.append([i, 2 * n + j, j])
        faces.append([i, 2 * n + i, 2 * n + j])
    mesh = trimesh.Trimesh(vertices=verts, faces=np.asarray(faces, dtype=np.int64), process=True)
    trimesh.repair.fix_normals(mesh)
    return mesh


def make_overhang_bracket_mesh() -> trimesh.Trimesh:
    """Watertight 3-zone cantilevered bracket oriented toward (-Y, +X) so ISO, FRONT, and BOTTOM views pop!

    - Zone A (x=0..34): 58° steep angled underside overhang + flat 90° lip -> STEEP RED (>45°)
    - Zone B (x=34..60): 38° caution underside corbel -> CAUTION YELLOW (31.5°..45°)
    - Zone C (x=60..84): 22° safe underside chamfer -> SAFE GREEN (<=31.5°)
    Vertical back wall sits at +Y so the camera at (+1,-1,+0.8) / (0,-1,0) looks directly into the overhangs.
    """
    # Base plate is compact (y=18..44) so the upper overhangs jut freely forward past the base in BOTTOM view too!
    # Zone A: vertical spine at y=34..44, top shelf juts out to y=0, with 56° sloped underside (dy=20, dz=13.5 -> 56.0° RED!)
    # plus a short flat 90° shelf tip (y=0..14 -> 90° RED!) visible in BOTTOM & ISO
    prof_steep = [
        (44.0, 0.0), (18.0, 0.0), (18.0, 8.0), (34.0, 8.0),
        (34.0, 30.0), (14.0, 44.0), (0.0, 44.0), (0.0, 56.0), (44.0, 56.0),
    ]
    z_a = _extrude_yz_profile_x(prof_steep, 0.0, 34.0)

    # Zone B: 38° caution underside slope (dy=22, dz=22/tan(38°)=28.16 -> 38.0° YELLOW!)
    prof_caution = [
        (44.0, 0.0), (18.0, 0.0), (18.0, 8.0), (34.0, 8.0),
        (34.0, 15.84), (12.0, 44.0), (12.0, 56.0), (44.0, 56.0),
    ]
    z_b = _extrude_yz_profile_x(prof_caution, 34.0, 60.0)

    # Zone C: 22° safe underside chamfer (dy=13, dz=13/tan(22°)=32.18 -> 22.0° GREEN!)
    prof_safe = [
        (44.0, 0.0), (18.0, 0.0), (18.0, 8.0), (34.0, 8.0),
        (34.0, 11.82), (21.0, 44.0), (21.0, 56.0), (44.0, 56.0),
    ]
    z_c = _extrude_yz_profile_x(prof_safe, 60.0, 84.0)

    # Small recessed horizontal bore block mounted cleanly on the front face of Zone A's lower wall
    bore_blk = _rect_with_hole_z(-8.0, 8.0, -8.0, 8.0, 0.0, 0.0, 4.8, 0.0, 8.0, segments=24)
    bore_blk.apply_transform(trimesh.transformations.rotation_matrix(math.pi / 2.0, [1.0, 0.0, 0.0]))
    bore_blk.apply_translation((17.0, 34.0, 18.0))  # visible from front/iso (-Y side)

    result = trimesh.util.concatenate([z_a, z_b, z_c, bore_blk])
    trimesh.repair.fix_normals(result)
    assert z_a.is_watertight and z_b.is_watertight and z_c.is_watertight and bore_blk.is_watertight
    return result


def make_wall_thickness_bracket_mesh() -> trimesh.Trimesh:
    """Watertight stepped machined block with distinct thick (8mm), borderline (2.4mm), and thin (1.0mm) walls.

    Low face count (< 280 faces) guarantees default max_samples=600 samples every single face (zero unmeasured slate!).
    """
    # Thick structural base plate (6.0 mm -> GREEN >= 3.0 mm when min_wall_mm=2.0) with 2 clean mounting holes
    base_l = _rect_with_hole_z(0.0, 38.0, 0.0, 42.0, 18.0, 22.0, 4.8, 0.0, 6.0, segments=12)
    base_r = _rect_with_hole_z(38.0, 76.0, 0.0, 42.0, 48.0, 22.0, 4.8, 0.0, 6.0, segments=12)

    # Thick left housing wall: 8.0 mm thick (GREEN)
    thick_back = _box(22.0, 8.0, 32.0, 0.0, 0.0, 6.0)
    thick_wing = _box(8.0, 34.0, 24.0, 0.0, 8.0, 6.0)

    # Borderline middle rib & wing: 2.4 mm thick (ORANGE in [2.0, 3.0) mm)
    mid_back = _box(20.0, 2.4, 32.0, 28.0, 0.0, 6.0)
    mid_wing = _box(2.4, 24.0, 22.0, 36.8, 2.4, 6.0)

    # Thin right pocket fin & tab: 1.0 mm thick (RED < 2.0 mm!)
    thin_back = _box(22.0, 1.0, 32.0, 54.0, 0.0, 6.0)
    thin_wing = _box(1.0, 28.0, 22.0, 64.5, 1.0, 6.0)
    thin_end = _box(14.0, 1.0, 18.0, 58.0, 33.0, 6.0)

    result = trimesh.util.concatenate(
        [base_l, base_r, thick_back, thick_wing, mid_back, mid_wing, thin_back, thin_wing, thin_end]
    )
    trimesh.repair.fix_normals(result)
    return result


def make_diff_pair_meshes() -> tuple[trimesh.Trimesh, trimesh.Trimesh]:
    """Build identical-bounds before/after bracket plates where raised collar boss + bore shift +6.0 mm in X."""
    def _build(boss_x: float) -> tuple[trimesh.Trimesh, np.ndarray]:
        # Fixed left/right anchor ears with smooth circular mounting holes
        ear_l = _rect_with_hole_z(-44.0, -24.0, -26.0, 26.0, -34.0, -10.0, 4.0, 0.0, 8.0, segments=40)
        ear_r = _rect_with_hole_z(24.0, 44.0, -26.0, 26.0, 34.0, -10.0, 4.0, 0.0, 8.0, segments=40)
        # Central bay holding the movable through-hole (identical outer rectangle -24..24 x -26..26!)
        center_plate = _rect_with_hole_z(-24.0, 24.0, -26.0, 26.0, boss_x, -2.0, 6.0, 0.0, 8.0, segments=44)
        # Fixed rear vertical stiffener wall
        rear_wall = _box(88.0, 8.0, 18.0, -44.0, 18.0, 8.0)
        # Raised machined collar boss centered around the hole
        boss = _extrude_annulus_z(boss_x, -2.0, 6.0, 12.5, 8.0, 18.0, segments=44)

        parts = [ear_l, ear_r, center_plate, rear_wall, boss]
        mesh = trimesh.util.concatenate(parts)
        trimesh.repair.fix_normals(mesh)

        colors = np.tile(np.array([128, 146, 170], dtype=np.uint8), (len(mesh.faces), 1))
        # Highlight rear wall edge slightly lighter and raised boss bright machined aluminum!
        wall_start = sum(len(p.faces) for p in parts[:3])
        boss_start = sum(len(p.faces) for p in parts[:4])
        colors[wall_start:boss_start] = [156, 174, 198]
        colors[boss_start:] = [235, 242, 250]
        return mesh, colors

    # Returns exact mesh + per-face colors for before (X=-3) and after (X=+3) -> +6.0 mm shift!
    m_before, c_before = _build(-3.0)
    m_after, c_after = _build(3.0)
    return (m_before, c_before), (m_after, c_after)


# ---------------------------------------------------------------------------
# Synthetic SolidWorks-style UI panel for render_som_and_grid_overlay
# ---------------------------------------------------------------------------

def _load_pil_font(size: int, bold: bool = False, mono: bool = False) -> ImageFont.ImageFont:
    if mono:
        names = ("consolab.ttf" if bold else "consola.ttf", "DejaVuSansMono-Bold.ttf" if bold else "DejaVuSansMono.ttf")
    else:
        names = ("segoeuib.ttf" if bold else "segoeui.ttf", "arialbd.ttf" if bold else "arial.ttf", "DejaVuSans.ttf")
    for n in names:
        try:
            return ImageFont.truetype(n, size=size)
        except OSError:
            continue
    return ImageFont.load_default()


def build_synthetic_sw_ui(out_raw_path: Path) -> list[dict]:
    """Render a clean synthetic SolidWorks-style UI wireframe panel and return SoM element rects."""
    w, h = 1080, 680
    img = Image.new("RGB", (w, h), (222, 228, 236))
    draw = ImageDraw.Draw(img)

    f_title = _load_pil_font(13, bold=True)
    f_ui = _load_pil_font(12, bold=False)
    f_ui_b = _load_pil_font(12, bold=True)
    f_sm = _load_pil_font(11, bold=False)
    f_mono = _load_pil_font(11, mono=True)

    # Window title bar (dark slate)
    draw.rectangle((0, 0, w, 34), fill=(30, 41, 59))
    draw.rectangle((14, 9, 30, 25), fill=(220, 38, 38))
    draw.text((20, 9), "S", fill=(255, 255, 255), font=f_sm)
    draw.text((40, 8), "SOLIDWORKS 2026  —  L_Bracket_RevB.SLDPRT [MMGS]", fill=(226, 232, 240), font=f_title)
    # Right window caption icons
    for idx, sym in enumerate(["—", "□", "×"]):
        bx = w - 108 + idx * 34
        draw.text((bx + 12, 8), sym, fill=(203, 213, 225), font=f_ui_b)

    # CommandManager Ribbon background
    draw.rectangle((0, 34, w, 134), fill=(241, 245, 249), outline=(203, 213, 225))
    draw.line((0, 62, w, 62), fill=(203, 213, 225), width=1)

    # Ribbon Tabs (leave generous y gap for SoM pills above command buttons!)
    tabs = [("Features", 16, 84, True), ("Sketch", 108, 72, False), ("Sheet Metal", 188, 98, False), ("Evaluate", 294, 78, False), ("Tools", 380, 66, False)]
    for name, tx, tw, active in tabs:
        if active:
            draw.rectangle((tx, 38, tx + tw, 62), fill=(255, 255, 255), outline=(148, 163, 184))
            draw.line((tx + 1, 62, tx + tw - 1, 62), fill=(255, 255, 255), width=2)
            draw.line((tx, 38, tx + tw, 38), fill=(14, 165, 233), width=2)
            draw.text((tx + 12, 43), name, fill=(15, 23, 42), font=f_ui_b)
        else:
            draw.text((tx + 12, 43), name, fill=(71, 85, 105), font=f_ui)

    elements: list[dict] = []

    # Ribbon Command Buttons (row y=78..126) — widely spaced away from left "100" ruler & neighbors!
    cmds = [
        (1, "Extruded Boss", 42, 78, 102, 46, (59, 130, 246)),
        (2, "Extruded Cut", 162, 78, 98, 46, (239, 68, 68)),
        (3, "Fillet", 278, 78, 72, 46, (14, 165, 233)),
        (4, "Hole Wizard", 368, 78, 92, 46, (245, 158, 11)),
        (5, "Mate", 478, 78, 72, 46, (34, 197, 94)),
        (6, "Rebuild", 568, 78, 82, 46, (99, 102, 241)),
        (7, "Measure", 668, 78, 84, 46, (20, 184, 166)),
        (8, "Interference", 770, 78, 98, 46, (236, 72, 153)),
    ]
    for som_id, label, bx, by, bw, bh, ic_col in cmds:
        draw.rounded_rectangle((bx, by, bx + bw, by + bh), radius=4, fill=(255, 255, 255), outline=(203, 213, 225))
        draw.rounded_rectangle((bx + bw // 2 - 9, by + 6, bx + bw // 2 + 9, by + 24), radius=3, fill=ic_col)
        tw = draw.textbbox((0, 0), label, font=f_sm)[2]
        draw.text((bx + (bw - tw) // 2, by + 28), label, fill=(30, 41, 59), font=f_sm)
        elements.append({"som_id": som_id, "name": label, "control_type": "Button", "client_rect": [bx, by, bw, bh]})

    # Left FeatureManager Design Tree pane
    tree_x, tree_y, tree_w, tree_h = 0, 134, 260, h - 134 - 28
    draw.rectangle((tree_x, tree_y, tree_x + tree_w, tree_y + tree_h), fill=(248, 250, 252), outline=(203, 213, 225))
    draw.rectangle((0, 134, tree_w, 166), fill=(226, 232, 240), outline=(203, 213, 225))
    draw.text((12, 142), "FeatureManager Design Tree", fill=(15, 23, 42), font=f_ui_b)

    tree_items = [
        ("L_Bracket_RevB (Default)", True, 0, None, 184),
        ("Front Plane", False, 14, None, 214),
        ("Top Plane", False, 14, None, 242),
        ("Right Plane", False, 14, None, 270),
        ("Origin", False, 14, None, 298),
        ("Boss-Extrude1 (Base)", False, 14, 9, 344),
        ("Cut-Extrude1 (Bore)", False, 14, 10, 444),
        ("Fillet1 (R3.0 mm)", False, 14, 11, 544),
        ("Hole-Wizard1 (2x Ø10)", False, 14, 12, 600),
    ]
    for label, bold, indent, som_id, iy in tree_items:
        ix = 34 + indent if som_id is not None else 18 + indent
        # Mini feature cube icon
        ic = (245, 158, 11) if "Boss" in label else (239, 68, 68) if "Cut" in label else (59, 130, 246)
        if bold:
            ic = (15, 23, 42)
        draw.rectangle((ix, iy + 4, ix + 12, iy + 16), fill=ic, outline=(51, 65, 85))
        draw.text((ix + 20, iy + 2), label, fill=(15, 23, 42), font=f_ui_b if bold else f_ui)
        if som_id is not None:
            elements.append(
                {"som_id": som_id, "name": label, "control_type": "TreeItem", "client_rect": [36, iy, 210, 22]}
            )

    # Center 3D Viewport (sleek SolidWorks blue-slate vertical gradient)
    vx0, vy0, vx1, vy1 = 260, 134, w, h - 28
    vp_h = vy1 - vy0
    for row in range(vp_h):
        t = row / max(1, vp_h - 1)
        r = int(236 * (1 - t) + 186 * t)
        g = int(242 * (1 - t) + 206 * t)
        b = int(249 * (1 - t) + 228 * t)
        draw.line((vx0, vy0 + row, vx1, vy0 + row), fill=(r, g, b))

    # Heads-up View Toolbar inside top-center of viewport
    hud_x, hud_y, hud_w, hud_h = 528, 166, 304, 34
    draw.rounded_rectangle((hud_x, hud_y, hud_x + hud_w, hud_y + hud_h), radius=6, fill=(255, 255, 255), outline=(148, 163, 184))
    hud_btns = [("Fit", 13), ("Section", 14), ("Normal To", None)]
    hx = hud_x + 12
    for name, sid in hud_btns:
        bw = 82 if name != "Fit" else 56
        draw.rounded_rectangle((hx, hud_y + 5, hx + bw, hud_y + 29), radius=4, fill=(241, 245, 249), outline=(203, 213, 225))
        tw = draw.textbbox((0, 0), name, font=f_sm)[2]
        draw.text((hx + (bw - tw) // 2, hud_y + 9), name, fill=(30, 41, 59), font=f_sm)
        if sid is not None:
            elements.append({"som_id": sid, "name": name, "control_type": "Button", "client_rect": [hx, hud_y + 5, bw, 24]})
        hx += bw + 12
    # Quick Fit icon button + Viewport SoM target centered on the bracket
    elements.append({"som_id": 15, "name": "Viewport", "control_type": "Pane", "client_rect": [474, 240, 392, 304]})

    # Rasterize our real L-bracket mesh cleanly onto the viewport for authentic CAD look!
    mesh = make_overhang_bracket_mesh()
    face_colors = np.tile(np.array([154, 174, 198], dtype=np.uint8), (len(mesh.faces), 1))
    # Subtle highlight tint on top faces so silhouette pops sharply
    top_mask = mesh.face_normals[:, 2] > 0.9
    face_colors[top_mask] = [194, 210, 228]
    cad_render = _rasterize_mesh_view(mesh, face_colors, view_name="iso", width=440, height=340, bg_color=(212, 225, 240))
    mask_arr = np.asarray(cad_render)
    bg_diff = np.abs(mask_arr.astype(np.int16) - np.array([212, 225, 240])).max(axis=2) > 4
    paste_x, paste_y = 450, 224
    vp_crop = np.asarray(img.crop((paste_x, paste_y, paste_x + 440, paste_y + 340))).copy()
    vp_crop[bg_diff] = mask_arr[bg_diff]
    img.paste(Image.fromarray(vp_crop), (paste_x, paste_y))

    # Mini viewport triad in bottom-left of viewport
    ox_t, oy_t = 310, 606
    draw.line((ox_t, oy_t, ox_t + 30, oy_t + 10), fill=(220, 38, 38), width=2)
    draw.line((ox_t, oy_t, ox_t - 18, oy_t + 16), fill=(22, 163, 74), width=2)
    draw.line((ox_t, oy_t, ox_t, oy_t - 32), fill=(37, 99, 235), width=2)
    draw.text((ox_t + 33, oy_t + 4), "X", fill=(185, 28, 28), font=f_sm)
    draw.text((ox_t - 28, oy_t + 12), "Y", fill=(21, 128, 61), font=f_sm)
    draw.text((ox_t - 4, oy_t - 48), "Z", fill=(29, 78, 216), font=f_sm)

    # Bottom status bar
    draw.rectangle((0, h - 28, w, h), fill=(226, 232, 240), outline=(148, 163, 184))
    draw.text((16, h - 21), "SOLIDWORKS 2026   |   Editing Part   |   Fully Defined   |   MMGS   |   1 SLDWORKS.exe   |   DPI 96 (100%)", fill=(51, 65, 85), font=f_mono)

    out_raw_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_raw_path, format="PNG")
    return elements


def render_all_assets() -> None:
    ASSETS_DIR.mkdir(parents=True, exist_ok=True)
    SAMPLES_DIR.mkdir(parents=True, exist_ok=True)

    # 1. Generate 3 crisp GitHub-native SVGs + validate XML immediately
    svgs = {
        ASSETS_DIR / "swd-mcp-hero.svg": build_hero_svg(),
        ASSETS_DIR / "swd-mcp-architecture.svg": build_architecture_svg(),
        ASSETS_DIR / "swd-mcp-safety-rails.svg": build_safety_rails_svg(),
    }
    for path, content in svgs.items():
        path.write_text(content, encoding="utf-8", newline="\n")
        ET.fromstring(content)  # strict XML well-formedness check
        print(f"SVG OK: {path.relative_to(REPO_ROOT)} ({path.stat().st_size:,} B)")

    # 2. Generate 4 real perception PNGs via sw_cad_ai.perception
    with tempfile.TemporaryDirectory(prefix="swd_assets_") as td:
        tmp = Path(td)

        # 2a. Overhang heatmap
        oh_mesh = make_overhang_bracket_mesh()
        oh_stl = tmp / "overhang_bracket.stl"
        oh_mesh.export(str(oh_stl))
        oh_out = SAMPLES_DIR / "heatmap_overhang.png"
        oh_res = render_mesh_heatmap_sheet(
            oh_stl,
            oh_out,
            mode="overhang",
            build_dir=(0, 0, 1),
            max_overhang_deg=45.0,
            views=("iso", "front", "bottom", "left"),
            resolution=(520, 400),
        )
        print(f"PNG OK: {oh_out.relative_to(REPO_ROOT)} ({oh_out.stat().st_size:,} B) | {oh_res['summary']} | faces={oh_res['mesh_stats']['faces']}")

        # 2b. Wall-thickness heatmap
        wt_mesh = make_wall_thickness_bracket_mesh()
        wt_stl = tmp / "wall_bracket.stl"
        wt_mesh.export(str(wt_stl))
        wt_out = SAMPLES_DIR / "heatmap_wall_thickness.png"
        wt_res = render_mesh_heatmap_sheet(
            wt_stl,
            wt_out,
            mode="wall_thickness",
            min_wall_mm=2.0,
            views=("iso", "front", "top", "right"),
            resolution=(520, 400),
        )
        print(f"PNG OK: {wt_out.relative_to(REPO_ROOT)} ({wt_out.stat().st_size:,} B) | {wt_res['summary']} | faces={wt_res['mesh_stats']['faces']}")

        # 2c. SoM + coordinate grid overlay on synthetic SolidWorks-style UI panel
        ui_raw = tmp / "sw_ui_raw.png"
        som_elements = build_synthetic_sw_ui(ui_raw)
        som_out = SAMPLES_DIR / "som_grid_sample.png"
        som_res = render_som_and_grid_overlay(
            ui_raw,
            som_elements,
            som_out,
            grid_step_px=100,
            show_grid=True,
            show_som=True,
        )
        print(f"PNG OK: {som_out.relative_to(REPO_ROOT)} ({som_out.stat().st_size:,} B) | annotated={som_res['annotated_count']}, skipped={som_res['skipped_count']}")

        # 2d. Visual diff overlay (boss + hole shifted +6.0 mm in X)
        (before_mesh, b_colors), (after_mesh, a_colors) = make_diff_pair_meshes()
        before_img = _rasterize_mesh_view(before_mesh, b_colors, view_name="top", width=960, height=580, bg_color=(20, 25, 34))
        after_img = _rasterize_mesh_view(after_mesh, a_colors, view_name="top", width=960, height=580, bg_color=(20, 25, 34))
        b_png = tmp / "diff_before.png"
        a_png = tmp / "diff_after.png"
        before_img.save(b_png, format="PNG")
        after_img.save(a_png, format="PNG")
        diff_out = SAMPLES_DIR / "visual_diff_sample.png"
        diff_res = render_visual_diff_overlay(b_png, a_png, diff_out, threshold=12)
        print(
            f"PNG OK: {diff_out.relative_to(REPO_ROOT)} ({diff_out.stat().st_size:,} B) | "
            f"changed={diff_res['changed_pixel_count']} px ({diff_res['changed_fraction']*100:.2f}%), bbox={diff_res['changed_bbox_px']}"
        )


if __name__ == "__main__":
    render_all_assets()
