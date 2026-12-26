"""Pure Pillow + NumPy visual annotation utilities for multimodal CAD perception."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageFont

# High-contrast dark-slate CAD presentation palette
_BG_CANVAS = (18, 22, 29)
_BG_CARD = (28, 34, 45)
_BG_HEADER = (36, 44, 58)
_BG_IMAGE_PAD = (22, 26, 34)
_BORDER_COLOR = (58, 70, 88)
_TEXT_PRIMARY = (240, 244, 250)
_TEXT_SECONDARY = (165, 180, 200)
_ACCENT_BLUE = (59, 130, 246)

_AXIS_COLORS = (
    (248, 113, 113),  # X: coral-red (>= 6:1 on dark triad disc)
    (74, 222, 128),   # Y: green
    (96, 165, 250),   # Z: blue
)

_SOM_PALETTE = (
    (245, 158, 11),  # amber
    (6, 182, 212),   # cyan
    (244, 114, 182), # pink/magenta
    (132, 204, 22),  # lime
    (251, 146, 60),  # orange
    (129, 140, 248), # indigo-400 (>= 5.9:1 with dark text)
    (45, 212, 191),  # teal
    (248, 113, 113), # red
)

# Unit axis directions projected onto 2D view plane for the triad icon
_VIEW_TRIAD_BASIS: dict[str, tuple[tuple[float, float, float], tuple[float, float, float]]] = {
    "iso": ((0.7071, -0.7071, 0.0), (0.4082, 0.4082, 0.8165)),
    "isometric": ((0.7071, -0.7071, 0.0), (0.4082, 0.4082, 0.8165)),
    "front": ((1.0, 0.0, 0.0), (0.0, 0.0, 1.0)),
    "back": ((-1.0, 0.0, 0.0), (0.0, 0.0, 1.0)),
    "right": ((0.0, 1.0, 0.0), (0.0, 0.0, 1.0)),
    "left": ((0.0, -1.0, 0.0), (0.0, 0.0, 1.0)),
    "top": ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0)),
    "bottom": ((1.0, 0.0, 0.0), (0.0, -1.0, 0.0)),
}


@lru_cache(maxsize=32)
def _load_font(size: int = 14, *, bold: bool = False, monospace: bool = False) -> ImageFont.ImageFont:
    """Load a crisp local system font with safe fallback to Pillow's built-in font."""
    if monospace:
        candidates = (
            "consolab.ttf" if bold else "consola.ttf",
            "DejaVuSansMono-Bold.ttf" if bold else "DejaVuSansMono.ttf",
            "courbd.ttf" if bold else "cour.ttf",
            "lucon.ttf",
        )
    else:
        candidates = (
            "segoeuib.ttf" if bold else "segoeui.ttf",
            "arialbd.ttf" if bold else "arial.ttf",
            "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf",
            "LiberationSans-Bold.ttf" if bold else "LiberationSans-Regular.ttf",
        )

    for name in candidates:
        try:
            return ImageFont.truetype(name, size=size)
        except OSError:
            continue
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


def _text_size(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.ImageFont) -> tuple[int, int]:
    bbox = draw.textbbox((0, 0), text, font=font)
    return int(bbox[2] - bbox[0]), int(bbox[3] - bbox[1])


def _draw_centered_text(
    draw: ImageDraw.ImageDraw,
    box: tuple[int, int, int, int],
    text: str,
    fill: tuple[int, ...],
    font: ImageFont.ImageFont,
) -> None:
    """Draw text visually centered inside box (x0, y0, x1, y1) using true glyph ink bounds."""
    bbox = draw.textbbox((0, 0), text, font=font)
    tw = bbox[2] - bbox[0]
    th = bbox[3] - bbox[1]
    tx = box[0] + ((box[2] - box[0]) - tw) / 2.0 - bbox[0]
    ty = box[1] + ((box[3] - box[1]) - th) / 2.0 - bbox[1]
    draw.text((tx, ty), text, fill=fill, font=font)


def _parse_color(color: Any, default: tuple[int, int, int] = _ACCENT_BLUE) -> tuple[int, int, int]:
    if isinstance(color, (tuple, list)) and len(color) >= 3:
        return (int(color[0]), int(color[1]), int(color[2]))
    if isinstance(color, str):
        s = color.strip().lstrip("#")
        if len(s) == 6:
            try:
                return (int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16))
            except ValueError:
                pass
    return default


def _ensure_parent(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def _fit_contain(img: Image.Image, target_w: int, target_h: int, bg_color: tuple[int, int, int] = _BG_IMAGE_PAD) -> Image.Image:
    """Resize an image to fit inside (target_w, target_h) preserving aspect ratio."""
    rgb = img.convert("RGB")
    src_w, src_h = rgb.size
    if src_w <= 0 or src_h <= 0:
        return Image.new("RGB", (target_w, target_h), bg_color)

    scale = min(target_w / src_w, target_h / src_h)
    new_w = max(1, int(round(src_w * scale)))
    new_h = max(1, int(round(src_h * scale)))
    if (new_w, new_h) != (src_w, src_h):
        rgb = rgb.resize((new_w, new_h), Image.Resampling.LANCZOS)

    canvas = Image.new("RGB", (target_w, target_h), bg_color)
    offset_x = (target_w - new_w) // 2
    offset_y = (target_h - new_h) // 2
    canvas.paste(rgb, (offset_x, offset_y))
    return canvas


def _draw_triad(
    draw: ImageDraw.ImageDraw,
    cx: int,
    cy: int,
    radius: int,
    labels: tuple[str, str, str],
    view_hint: str = "iso",
) -> None:
    """Draw a compact colored X/Y/Z axis triad icon."""
    right, up = _VIEW_TRIAD_BASIS.get(view_hint.strip().lower(), _VIEW_TRIAD_BASIS["iso"])
    basis_axes = ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))
    font = _load_font(11, bold=True)

    # Slight dark disc backing for crisp contrast
    pad = radius + 16
    draw.ellipse((cx - pad, cy - pad, cx + pad, cy + pad), fill=(24, 30, 40), outline=_BORDER_COLOR, width=1)

    for axis, color, label in zip(basis_axes, _AXIS_COLORS, labels, strict=True):
        dx = axis[0] * right[0] + axis[1] * right[1] + axis[2] * right[2]
        dy = axis[0] * up[0] + axis[1] * up[1] + axis[2] * up[2]
        mag = float(np.hypot(dx, dy))
        if mag < 1e-4:
            # Out-of-plane axis indicator
            draw.ellipse((cx - 4, cy - 4, cx + 4, cy + 4), outline=color, width=2)
            draw.text((cx + 6, cy - 6), label, fill=color, font=font)
            continue
        ex = int(round(cx + dx * radius))
        ey = int(round(cy - dy * radius))
        draw.line((cx, cy, ex, ey), fill=color, width=2)
        draw.ellipse((ex - 2, ey - 2, ex + 2, ey + 2), fill=color)
        lx = int(round(cx + dx * (radius + 9))) - 4
        ly = int(round(cy - dy * (radius + 9))) - 6
        draw.text((lx, ly), label, fill=color, font=font)

    draw.ellipse((cx - 2, cy - 2, cx + 2, cy + 2), fill=_TEXT_PRIMARY)


def _draw_scale_bar(
    draw: ImageDraw.ImageDraw,
    x: int,
    y: int,
    width_px: int,
    label: str,
) -> None:
    """Draw a crisp horizontal CAD scale bar with end ticks and centered label."""
    font = _load_font(12, monospace=True)
    tw, th = _text_size(draw, label, font)
    bar_w = max(width_px, tw + 16)
    bar_y = y + th + 6

    draw.text((x + (bar_w - tw) // 2, y), label, fill=_TEXT_PRIMARY, font=font)
    draw.line((x, bar_y, x + bar_w, bar_y), fill=_TEXT_PRIMARY, width=2)
    draw.line((x, bar_y - 5, x, bar_y + 5), fill=_TEXT_PRIMARY, width=2)
    draw.line((x + bar_w, bar_y - 5, x + bar_w, bar_y + 5), fill=_TEXT_PRIMARY, width=2)
    mid_x = x + bar_w // 2
    draw.line((mid_x, bar_y - 3, mid_x, bar_y + 3), fill=_TEXT_SECONDARY, width=1)


def _load_panel_image(panel: dict[str, Any]) -> tuple[Image.Image, tuple[int, int]]:
    if "image" in panel and isinstance(panel["image"], Image.Image):
        img = panel["image"].copy()
        return img, img.size
    raw_path = panel.get("path") or panel.get("image_path")
    if raw_path is None:
        raise ValueError("Each panel dict must include 'path', 'image_path', or 'image'.")
    p = Path(raw_path)
    if not p.exists():
        raise FileNotFoundError(f"Panel image not found: {p}")
    with Image.open(p) as opened:
        img = opened.copy()
        return img, img.size


def convert_bmp_to_png(
    src_path: str | Path,
    dst_path: str | Path | None = None,
    max_dim: int = 1600,
) -> Path:
    """Convert a BMP (or any Pillow-readable image) to PNG, optionally downscaling to max_dim."""
    if max_dim < 16:
        raise ValueError(f"max_dim must be >= 16, got {max_dim}.")
    src = Path(src_path)
    if not src.exists():
        raise FileNotFoundError(f"Source image not found: {src}")

    dst = Path(dst_path) if dst_path is not None else src.with_suffix(".png")
    _ensure_parent(dst)

    with Image.open(src) as img:
        if img.mode == "RGBA":
            alpha_min, _ = img.getchannel("A").getextrema()
            converted = img.copy() if alpha_min < 255 else img.convert("RGB")
        else:
            converted = img.convert("RGB")

        w, h = converted.size
        longest = max(w, h)
        if longest > max_dim:
            scale = max_dim / float(longest)
            new_size = (max(1, int(round(w * scale))), max(1, int(round(h * scale))))
            converted = converted.resize(new_size, Image.Resampling.LANCZOS)

        converted.save(dst, format="PNG", optimize=False, compress_level=6)

    return dst.resolve()


def build_labeled_contact_sheet(
    panels: list[dict[str, Any]],
    output_path: str | Path,
    *,
    cols: int = 2,
    title: str = "",
    legend: list[dict[str, Any]] | None = None,
    scale_label: str | None = None,
    triad_labels: tuple[str, str, str] = ("X", "Y", "Z"),
) -> Path:
    """Stitch multi-view CAD images into a single labeled PNG contact sheet."""
    if not panels:
        raise ValueError("panels must be non-empty.")
    if cols < 1:
        raise ValueError(f"cols must be >= 1, got {cols}.")

    loaded: list[tuple[Image.Image, dict[str, Any], tuple[int, int]]] = []
    max_w = 0
    max_h = 0
    for idx, panel in enumerate(panels):
        img, orig_size = _load_panel_image(panel)
        max_w = max(max_w, orig_size[0])
        max_h = max(max_h, orig_size[1])
        meta = dict(panel)
        meta.setdefault("label", meta.get("title") or f"View {idx + 1}")
        loaded.append((img, meta, orig_size))

    cell_img_w = min(max(max_w, 360), 720)
    cell_img_h = min(max(max_h, 240), 540)

    n = len(loaded)
    actual_cols = min(cols, n)
    rows = (n + actual_cols - 1) // actual_cols

    outer_pad = 18
    gutter = 14
    card_header_h = 30
    card_border = 1
    card_w = cell_img_w + 2 * card_border
    card_h = card_header_h + cell_img_h + 2 * card_border

    title_h = 46 if title else 0
    has_legend = bool(legend)
    has_triad = bool(triad_labels) and len(triad_labels) == 3
    footer_h = 74 if (has_legend or scale_label or has_triad) else 0

    sheet_w = outer_pad * 2 + actual_cols * card_w + (actual_cols - 1) * gutter
    sheet_h = outer_pad * 2 + title_h + rows * card_h + (rows - 1) * gutter + (footer_h + 12 if footer_h else 0)

    canvas = Image.new("RGB", (sheet_w, sheet_h), _BG_CANVAS)
    draw = ImageDraw.Draw(canvas)

    y_cursor = outer_pad
    if title:
        title_font = _load_font(20, bold=True)
        draw.text((outer_pad, y_cursor + 6), title, fill=_TEXT_PRIMARY, font=title_font)
        draw.line(
            (outer_pad, y_cursor + title_h - 8, sheet_w - outer_pad, y_cursor + title_h - 8),
            fill=_BORDER_COLOR,
            width=1,
        )
        y_cursor += title_h

    label_font = _load_font(14, bold=True)
    sub_font = _load_font(12, monospace=True)

    for idx, (img, meta, _orig_size) in enumerate(loaded):
        r = idx // actual_cols
        c = idx % actual_cols
        x0 = outer_pad + c * (card_w + gutter)
        y0 = y_cursor + r * (card_h + gutter)

        # Card background & header
        draw.rectangle((x0, y0, x0 + card_w - 1, y0 + card_h - 1), fill=_BG_CARD, outline=_BORDER_COLOR, width=1)
        draw.rectangle(
            (x0 + 1, y0 + 1, x0 + card_w - 2, y0 + card_header_h),
            fill=_BG_HEADER,
        )

        label_text = str(meta["label"])
        draw.text((x0 + 10, y0 + 6), label_text, fill=_TEXT_PRIMARY, font=label_font)

        subtitle = meta.get("subtitle")
        if subtitle:
            st = str(subtitle)
            sw, _ = _text_size(draw, st, sub_font)
            draw.text((x0 + card_w - 10 - sw, y0 + 8), st, fill=_TEXT_SECONDARY, font=sub_font)

        fitted = _fit_contain(img, cell_img_w, cell_img_h, bg_color=_BG_IMAGE_PAD)
        canvas.paste(fitted, (x0 + card_border, y0 + card_header_h + card_border))

    if footer_h:
        fy = y_cursor + rows * card_h + (rows - 1) * gutter + 12
        draw.rectangle(
            (outer_pad, fy, sheet_w - outer_pad, fy + footer_h),
            fill=_BG_CARD,
            outline=_BORDER_COLOR,
            width=1,
        )

        # Position right-side triad and scale bar first so legend never collides with them
        right_cursor = sheet_w - outer_pad - 16
        if has_triad:
            triad_cx = right_cursor - 34
            triad_cy = fy + footer_h // 2
            _draw_triad(draw, triad_cx, triad_cy, radius=18, labels=triad_labels, view_hint="iso")
            right_cursor = triad_cx - 46

        if scale_label:
            sb_font = _load_font(12, monospace=True)
            sb_tw, _ = _text_size(draw, scale_label, sb_font)
            bar_w = max(110, sb_tw + 16)
            sb_x = max(outer_pad + 14, right_cursor - bar_w - 8)
            _draw_scale_bar(draw, sb_x, fy + 22, width_px=bar_w, label=scale_label)
            right_cursor = sb_x - 16

        lx = outer_pad + 16
        legend_font = _load_font(12, bold=False)
        max_legend_x = max(lx + 80, right_cursor)

        if has_legend and legend is not None:
            # Estimate row count to vertically center legend cleanly
            row_count = 1
            sim_x = lx
            for entry in legend:
                ename = str(entry.get("label") or entry.get("name") or "")
                ew, _ = _text_size(draw, ename, legend_font)
                item_w = 20 + ew + 18
                if sim_x + item_w > max_legend_x and sim_x > lx:
                    row_count += 1
                    sim_x = lx
                sim_x += item_w
            total_lh = row_count * 22
            cur_x = lx
            cur_y = fy + (footer_h - total_lh) // 2 + 2
            for entry in legend:
                ename = str(entry.get("label") or entry.get("name") or "")
                ecol = _parse_color(entry.get("color") or entry.get("rgb"))
                ew, _ = _text_size(draw, ename, legend_font)
                item_w = 20 + ew + 18
                if cur_x + item_w > max_legend_x and cur_x > lx:
                    cur_x = lx
                    cur_y += 22
                draw.rounded_rectangle((cur_x, cur_y + 1, cur_x + 14, cur_y + 15), radius=3, fill=ecol, outline=_TEXT_PRIMARY, width=1)
                draw.text((cur_x + 20, cur_y), ename, fill=_TEXT_PRIMARY, font=legend_font)
                cur_x += item_w

    out = Path(output_path)
    _ensure_parent(out)
    canvas.save(out, format="PNG", optimize=False, compress_level=6)
    return out.resolve()


def _extract_rect_xywh(elem: dict[str, Any]) -> tuple[int, int, int, int] | None:
    raw = elem.get("client_rect")
    if raw is None:
        raw = elem.get("rect")
    if raw is None:
        raw = elem.get("bbox")
    if raw is None:
        return None

    if isinstance(raw, (list, tuple)) and len(raw) >= 4:
        x, y, w, h = (float(raw[0]), float(raw[1]), float(raw[2]), float(raw[3]))
    elif isinstance(raw, dict):
        if all(k in raw for k in ("x", "y", "w", "h")):
            x, y, w, h = (float(raw["x"]), float(raw["y"]), float(raw["w"]), float(raw["h"]))
        elif all(k in raw for k in ("x", "y", "width", "height")):
            x, y, w, h = (float(raw["x"]), float(raw["y"]), float(raw["width"]), float(raw["height"]))
        elif all(k in raw for k in ("left", "top", "right", "bottom")):
            x = float(raw["left"])
            y = float(raw["top"])
            w = float(raw["right"]) - x
            h = float(raw["bottom"]) - y
        else:
            return None
    else:
        return None

    if not (np.isfinite(x) and np.isfinite(y) and np.isfinite(w) and np.isfinite(h)):
        return None
    if w <= 0 or h <= 0:
        return None
    return int(round(x)), int(round(y)), int(round(w)), int(round(h))


def render_som_and_grid_overlay(
    image_path: str | Path,
    elements: list[dict[str, Any]],
    output_path: str | Path,
    *,
    grid_step_px: int = 100,
    show_grid: bool = True,
    show_som: bool = True,
) -> dict[str, Any]:
    """Stamp a pixel coordinate ruler/grid and Set-of-Mark numbered boxes onto a screenshot."""
    src = Path(image_path)
    if not src.exists():
        raise FileNotFoundError(f"Screenshot not found: {src}")

    with Image.open(src) as opened:
        base = opened.convert("RGBA")

    w, h = base.size
    overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)

    effective_step = int(grid_step_px)
    if show_grid and effective_step >= 20:
        grid_font = _load_font(11, monospace=True)
        grid_line = (56, 189, 248, 85)
        ruler_bg = (15, 23, 42, 185)
        ruler_fg = (186, 230, 253, 255)

        for gx in range(0, w, effective_step):
            draw.line((gx, 0, gx, h), fill=grid_line, width=1)
            if gx > 0:
                tag = str(gx)
                tw, th = _text_size(draw, tag, grid_font)
                box = (gx + 1, 0, gx + tw + 9, th + 6)
                draw.rectangle(box, fill=ruler_bg)
                _draw_centered_text(draw, box, tag, ruler_fg, grid_font)

        for gy in range(0, h, effective_step):
            draw.line((0, gy, w, gy), fill=grid_line, width=1)
            if gy > 0:
                tag = str(gy)
                tw, th = _text_size(draw, tag, grid_font)
                box = (0, gy + 1, tw + 8, gy + th + 7)
                draw.rectangle(box, fill=ruler_bg)
                _draw_centered_text(draw, box, tag, ruler_fg, grid_font)

        # Origin tag
        origin_box = (0, 0, 18, 16)
        draw.rectangle(origin_box, fill=ruler_bg)
        _draw_centered_text(draw, origin_box, "0", ruler_fg, grid_font)

    annotated: list[dict[str, Any]] = []
    skipped = 0

    if show_som:
        badge_font = _load_font(12, bold=True)
        for idx, elem in enumerate(elements, start=1):
            rect = _extract_rect_xywh(elem)
            if rect is None:
                skipped += 1
                continue
            rx, ry, rw, rh = rect
            x0 = max(0, min(w - 1, rx))
            y0 = max(0, min(h - 1, ry))
            x1 = max(0, min(w - 1, rx + rw))
            y1 = max(0, min(h - 1, ry + rh))
            if x1 <= x0 or y1 <= y0:
                skipped += 1
                continue

            som_id = elem.get("som_id", idx)
            color = _SOM_PALETTE[(idx - 1) % len(_SOM_PALETTE)]

            # Tinted bounding box fill + solid border
            draw.rectangle((x0, y0, x1, y1), fill=(*color, 34), outline=(*color, 235), width=2)

            # Dead-center click crosshair
            cx = (x0 + x1) // 2
            cy = (y0 + y1) // 2
            draw.line((cx - 5, cy, cx + 5, cy), fill=(*color, 240), width=1)
            draw.line((cx, cy - 5, cx, cy + 5), fill=(*color, 240), width=1)
            draw.ellipse((cx - 2, cy - 2, cx + 2, cy + 2), fill=(255, 255, 255, 245))

            # Numbered Set-of-Mark pill badge
            id_text = str(som_id)
            tw, th = _text_size(draw, id_text, badge_font)
            pw = max(20, tw + 12)
            ph = max(18, th + 8)
            bx0 = x0
            by0 = max(0, y0 - ph - 2)
            if bx0 + pw > w:
                bx0 = max(0, w - pw)
            pill_box = (bx0, by0, bx0 + pw, by0 + ph)
            draw.rounded_rectangle(pill_box, radius=4, fill=(*color, 240), outline=(15, 23, 42, 230), width=1)
            _draw_centered_text(draw, pill_box, id_text, (10, 12, 16, 255), badge_font)

            annotated.append(
                {
                    "som_id": som_id,
                    "name": elem.get("name", ""),
                    "control_type": elem.get("control_type", ""),
                    "rect_px": [x0, y0, x1 - x0, y1 - y0],
                    "center_px": [cx, cy],
                }
            )

    composed = Image.alpha_composite(base, overlay).convert("RGB")
    out = Path(output_path)
    _ensure_parent(out)
    composed.save(out, format="PNG", optimize=False, compress_level=6)

    return {
        "output_path": str(out.resolve()),
        "image_size_px": [w, h],
        "grid_step_px": effective_step if (show_grid and effective_step >= 20) else 0,
        "show_grid": bool(show_grid),
        "show_som": bool(show_som),
        "annotated_count": len(annotated),
        "skipped_count": skipped,
        "elements": annotated,
    }


def render_visual_diff_overlay(
    before_path: str | Path,
    after_path: str | Path,
    output_path: str | Path,
    *,
    threshold: int = 12,
) -> dict[str, Any]:
    """Compute pixel-level visual diff between before/after renders and save a red-green overlay."""
    b_path = Path(before_path)
    a_path = Path(after_path)
    if not b_path.exists():
        raise FileNotFoundError(f"Before image not found: {b_path}")
    if not a_path.exists():
        raise FileNotFoundError(f"After image not found: {a_path}")

    with Image.open(b_path) as img_b:
        before_rgb = img_b.convert("RGB")
    with Image.open(a_path) as img_a:
        after_rgb = img_a.convert("RGB")

    resized = False
    if after_rgb.size != before_rgb.size:
        after_rgb = after_rgb.resize(before_rgb.size, Image.Resampling.LANCZOS)
        resized = True

    before_arr = np.asarray(before_rgb, dtype=np.int16)
    after_arr = np.asarray(after_rgb, dtype=np.int16)

    delta = after_arr - before_arr
    max_diff = np.abs(delta).max(axis=2)
    changed_mask = max_diff > int(threshold)

    # Desaturated dimmed background preserves structural context for LLM grounding
    lum_before = (0.299 * before_arr[:, :, 0] + 0.587 * before_arr[:, :, 1] + 0.114 * before_arr[:, :, 2])
    lum_after = (0.299 * after_arr[:, :, 0] + 0.587 * after_arr[:, :, 1] + 0.114 * after_arr[:, :, 2])
    base_gray = np.clip(lum_after * 0.48 + 18.0, 0, 255).astype(np.float32)
    out_arr = np.stack([base_gray, base_gray, base_gray], axis=2)

    changed_count = int(np.count_nonzero(changed_mask))
    h, w = changed_mask.shape
    total_count = h * w
    bbox: list[int] | None = None

    if changed_count > 0:
        ys, xs = np.nonzero(changed_mask)
        x0, x1 = int(xs.min()), int(xs.max())
        y0, y1 = int(ys.min()), int(ys.max())
        bbox = [x0, y0, x1 - x0 + 1, y1 - y0 + 1]

        lum_delta = lum_after - lum_before

        pos_mask = changed_mask & (lum_delta >= 0.0)
        neg_mask = changed_mask & (lum_delta < 0.0)

        green = np.array([34.0, 197.0, 94.0], dtype=np.float32)
        red = np.array([239.0, 68.0, 68.0], dtype=np.float32)

        if np.any(pos_mask):
            s_pos = np.clip(0.55 + (max_diff[pos_mask].astype(np.float32) / 255.0) * 0.40, 0.55, 0.95)[:, None]
            out_arr[pos_mask] = out_arr[pos_mask] * (1.0 - s_pos) + green * s_pos
        if np.any(neg_mask):
            s_neg = np.clip(0.55 + (max_diff[neg_mask].astype(np.float32) / 255.0) * 0.40, 0.55, 0.95)[:, None]
            out_arr[neg_mask] = out_arr[neg_mask] * (1.0 - s_neg) + red * s_neg

    img_out = Image.fromarray(np.clip(out_arr, 0, 255).astype(np.uint8), mode="RGB")
    draw = ImageDraw.Draw(img_out)

    if bbox is not None:
        bx, by, bw, bh = bbox
        draw.rectangle((bx, by, bx + bw - 1, by + bh - 1), outline=(250, 204, 21), width=2)

    frac = (changed_count / total_count) if total_count else 0.0
    badge_font = _load_font(12, monospace=True)
    summary_text = f"DIFF {changed_count} px ({frac * 100:.2f}%) | thr={int(threshold)} | Green:+ Red:-"
    tw, th = _text_size(draw, summary_text, badge_font)
    draw.rectangle((8, 8, 8 + tw + 14, 8 + th + 8), fill=(15, 23, 42), outline=_BORDER_COLOR, width=1)
    draw.text((15, 12), summary_text, fill=_TEXT_PRIMARY, font=badge_font)

    out = Path(output_path)
    _ensure_parent(out)
    img_out.save(out, format="PNG", optimize=False, compress_level=6)

    return {
        "output_path": str(out.resolve()),
        "image_size_px": [w, h],
        "threshold": int(threshold),
        "changed_pixel_count": changed_count,
        "total_pixel_count": total_count,
        "changed_fraction": round(frac, 6),
        "changed_bbox_px": bbox,
        "max_channel_diff": int(max_diff.max()) if max_diff.size else 0,
        "mean_changed_diff": round(float(max_diff[changed_mask].mean()), 3) if changed_count else 0.0,
        "resized_to_match": resized,
    }


def build_side_by_side_comparison(
    left_path: str | Path,
    right_path: str | Path,
    output_path: str | Path,
    *,
    left_label: str = "Reference",
    right_label: str = "CAD Render",
) -> Path:
    """Create a side-by-side comparison sheet with aligned baseline guides and resolution tags."""
    lp = Path(left_path)
    rp = Path(right_path)
    if not lp.exists():
        raise FileNotFoundError(f"Left image not found: {lp}")
    if not rp.exists():
        raise FileNotFoundError(f"Right image not found: {rp}")

    with Image.open(lp) as l_img:
        left_rgb = l_img.convert("RGB")
        lw, lh = left_rgb.size
    with Image.open(rp) as r_img:
        right_rgb = r_img.convert("RGB")
        rw, rh = right_rgb.size

    panel_w = min(max(lw, rw, 360), 900)
    panel_h = min(max(lh, rh, 260), 720)

    outer_pad = 18
    gap = 20
    header_h = 34
    footer_h = 26

    canvas_w = outer_pad * 2 + panel_w * 2 + gap
    canvas_h = outer_pad * 2 + header_h + panel_h + footer_h
    canvas = Image.new("RGB", (canvas_w, canvas_h), _BG_CANVAS)
    draw = ImageDraw.Draw(canvas)

    header_font = _load_font(15, bold=True)
    meta_font = _load_font(11, monospace=True)

    panels_spec = (
        (outer_pad, left_rgb, left_label, f"{lw} x {lh} px"),
        (outer_pad + panel_w + gap, right_rgb, right_label, f"{rw} x {rh} px"),
    )

    for px, img, label, dim_tag in panels_spec:
        py = outer_pad
        draw.rectangle(
            (px, py, px + panel_w + 1, py + header_h + panel_h + footer_h + 1),
            fill=_BG_CARD,
            outline=_BORDER_COLOR,
            width=1,
        )
        draw.rectangle((px + 1, py + 1, px + panel_w, py + header_h), fill=_BG_HEADER)
        draw.text((px + 12, py + 8), label, fill=_TEXT_PRIMARY, font=header_font)

        fitted = _fit_contain(img, panel_w, panel_h, bg_color=_BG_IMAGE_PAD)
        canvas.paste(fitted, (px + 1, py + header_h + 1))

        tw, _ = _text_size(draw, dim_tag, meta_font)
        draw.text((px + panel_w - tw - 10, py + header_h + panel_h + 7), dim_tag, fill=_TEXT_SECONDARY, font=meta_font)

    # Subtle horizontal proportion datum ticks across the gap
    mid_x = outer_pad + panel_w + gap // 2
    img_top = outer_pad + header_h + 1
    draw.line((mid_x, img_top, mid_x, img_top + panel_h), fill=_BORDER_COLOR, width=1)
    for frac in (0.25, 0.5, 0.75):
        gy = int(round(img_top + panel_h * frac))
        draw.line((mid_x - 6, gy, mid_x + 6, gy), fill=_ACCENT_BLUE, width=1)

    out = Path(output_path)
    _ensure_parent(out)
    canvas.save(out, format="PNG", optimize=False, compress_level=6)
    return out.resolve()


__all__ = [
    "convert_bmp_to_png",
    "build_labeled_contact_sheet",
    "render_som_and_grid_overlay",
    "render_visual_diff_overlay",
    "build_side_by_side_comparison",
]
