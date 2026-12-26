"""Live SolidWorks visual lookback capture (multi-view PNG/BMP + mass/bbox/GetWhatsWrong)."""

from collections.abc import Sequence
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from swd_mcp.bridge.dotnet_bridge import (
    BridgeBackend,
    DotNetSolidWorksBridge,
    resolve_bridge_backend,
)
from swd_mcp.bridge.solidworks_bridge import (
    BridgeStatus,
    DialogEvent,
    SolidWorksBridge,
    WhatsWrongItem,
    _call_or_attr,
)
from swd_mcp.bridge.sw_executor import _STANDARD_VIEW_IDS


class CapturedView(BaseModel):
    """Single viewport image captured from live SolidWorks."""

    view_name: str
    image_path: str
    format: str
    width_px: int
    height_px: int


class MassAndBoundsSummary(BaseModel):
    """Metric mass properties and axis-aligned bounding box in mm / mm^3 / g."""

    solid_body_count: int = 0
    volume_mm3: float | None = None
    surface_area_mm2: float | None = None
    mass_g: float | None = None
    centroid_mm: tuple[float, float, float] | None = None
    bbox_min_mm: tuple[float, float, float] | None = None
    bbox_max_mm: tuple[float, float, float] | None = None
    dimensions_mm: tuple[float, float, float] | None = None


class SolidWorksVisualReport(BaseModel):
    """Complete live visual lookback & physical sanity report."""

    status: BridgeStatus
    sldworks_running: bool
    connected: bool
    bound_pid: int | None = None
    bound_hwnd: int | None = None
    running_pids: list[int] = Field(default_factory=list)
    visible_sldworks_processes: list[dict[str, Any]] = Field(default_factory=list)
    multiple_windows: bool = False
    title: str | None = None
    captured_views: list[CapturedView] = Field(default_factory=list)
    mass_and_bounds: MassAndBoundsSummary | None = None
    whats_wrong_count: int | None = None
    whats_wrong_items: list[WhatsWrongItem] = Field(default_factory=list)
    dialogs_detected: list[DialogEvent] = Field(default_factory=list)
    message: str


def _read_mass_and_bounds(doc: Any, density_kg_m3: float) -> MassAndBoundsSummary:
    """Read solid mass properties and bounding box safely across part/assembly/mock APIs."""
    vol_m3 = 0.0
    area_m2 = 0.0
    mass_kg = 0.0
    weighted_c = [0.0, 0.0, 0.0]
    body_count = 0

    if hasattr(doc, "GetBodies2"):
        bodies = list(doc.GetBodies2(0, False) or ())
        body_count = len(bodies)
        for body in bodies:
            mp = body.GetMassProperties(density_kg_m3)
            if mp and len(mp) >= 6:
                b_vol = float(mp[3])
                b_area = float(mp[4])
                b_mass = float(mp[5])
                vol_m3 += b_vol
                area_m2 += b_area
                mass_kg += b_mass
                weighted_c[0] += float(mp[0]) * b_vol
                weighted_c[1] += float(mp[1]) * b_vol
                weighted_c[2] += float(mp[2]) * b_vol

    if body_count == 0 and hasattr(doc, "Extension"):
        try:
            ext = _call_or_attr(doc, "Extension")
            if hasattr(ext, "CreateMassProperty2"):
                mp_obj = ext.CreateMassProperty2()
            elif hasattr(ext, "CreateMassProperty"):
                mp_obj = ext.CreateMassProperty()
                if mp_obj is not None:
                    vol_m3 = float(_call_or_attr(mp_obj, "Volume") or 0.0)
                    area_m2 = float(_call_or_attr(mp_obj, "SurfaceArea") or 0.0)
                    mass_kg = float(_call_or_attr(mp_obj, "Mass") or 0.0)
                    com = _call_or_attr(mp_obj, "CenterOfMass")
                    if com and len(com) >= 3 and vol_m3 > 0.0:
                        weighted_c = [float(com[0]) * vol_m3, float(com[1]) * vol_m3, float(com[2]) * vol_m3]
        except Exception:
            pass

    centroid_mm: tuple[float, float, float] | None = None
    if vol_m3 > 1e-18:
        centroid_mm = (
            round(weighted_c[0] / vol_m3 * 1000.0, 3),
            round(weighted_c[1] / vol_m3 * 1000.0, 3),
            round(weighted_c[2] / vol_m3 * 1000.0, 3),
        )

    raw_box: Sequence[float] | None = None
    try:
        if hasattr(doc, "GetPartBox"):
            raw_box = doc.GetPartBox(True)
        elif hasattr(doc, "GetBox"):
            raw_box = doc.GetBox(False)
    except Exception:
        raw_box = None

    bbox_min: tuple[float, float, float] | None = None
    bbox_max: tuple[float, float, float] | None = None
    dims: tuple[float, float, float] | None = None
    if raw_box and len(raw_box) >= 6:
        bmin = (round(float(raw_box[0]) * 1000.0, 3), round(float(raw_box[1]) * 1000.0, 3), round(float(raw_box[2]) * 1000.0, 3))
        bmax = (round(float(raw_box[3]) * 1000.0, 3), round(float(raw_box[4]) * 1000.0, 3), round(float(raw_box[5]) * 1000.0, 3))
        bbox_min = bmin
        bbox_max = bmax
        dims = (
            round(bmax[0] - bmin[0], 3),
            round(bmax[1] - bmin[1], 3),
            round(bmax[2] - bmin[2], 3),
        )

    return MassAndBoundsSummary(
        solid_body_count=body_count,
        volume_mm3=round(vol_m3 * 1e9, 3) if vol_m3 > 0 else 0.0,
        surface_area_mm2=round(area_m2 * 1e6, 3) if area_m2 > 0 else 0.0,
        mass_g=round(mass_kg * 1000.0, 3) if mass_kg > 0 else 0.0,
        centroid_mm=centroid_mm,
        bbox_min_mm=bbox_min,
        bbox_max_mm=bbox_max,
        dimensions_mm=dims,
    )


def _convert_bmp_to_png(bmp_path: Path, png_path: Path) -> bool:
    try:
        from PIL import Image
    except ImportError:
        return False

    with Image.open(bmp_path) as img:
        img.save(png_path, format="PNG")
    try:
        bmp_path.unlink(missing_ok=True)
    except OSError:
        pass
    return png_path.exists()


def capture_solidworks_visual(
    output_dir: str | Path,
    *,
    views: Sequence[str] = ("isometric", "front", "top", "right"),
    width_px: int = 1280,
    height_px: int = 800,
    density_kg_m3: float = 2700.0,
    convert_to_png: bool = True,
    bridge: SolidWorksBridge | None = None,
    backend: BridgeBackend | None = None,
    dotnet_bridge: DotNetSolidWorksBridge | None = None,
    target_pid: int | None = None,
) -> SolidWorksVisualReport:
    """Capture multi-view SolidWorks viewport images + mass/bounds + GetWhatsWrong."""
    active_backend = resolve_bridge_backend(backend) if backend is not None else resolve_bridge_backend()
    if active_backend == "dotnet":
        dn = dotnet_bridge or DotNetSolidWorksBridge()
        raw = dn.capture_visual(
            output_dir=output_dir,
            views=views,
            width_px=width_px,
            height_px=height_px,
            density_kg_m3=density_kg_m3,
            target_pid=target_pid,
        )
        return SolidWorksVisualReport.model_validate(raw)

    sw_bridge = bridge or SolidWorksBridge()
    if not sw_bridge.is_sldworks_running():
        return SolidWorksVisualReport(
            status=BridgeStatus.UNAVAILABLE,
            sldworks_running=False,
            connected=False,
            message="SLDWORKS.exe is not running; cannot capture visual lookback.",
        )

    ok, sw_app, msg = sw_bridge._connect()
    if not ok or sw_app is None:
        return SolidWorksVisualReport(
            status=BridgeStatus.UNAVAILABLE,
            sldworks_running=True,
            connected=False,
            message=msg,
        )

    try:
        doc = _call_or_attr(sw_app, "ActiveDoc")
    except Exception as exc:
        return SolidWorksVisualReport(
            status=BridgeStatus.BLOCKED,
            sldworks_running=True,
            connected=True,
            message=f"Failed to query ActiveDoc: {exc}",
        )

    if doc is None:
        return SolidWorksVisualReport(
            status=BridgeStatus.BLOCKED,
            sldworks_running=True,
            connected=True,
            message="No active SolidWorks document is open for visual capture.",
        )

    out_path = Path(output_dir).resolve()
    out_path.mkdir(parents=True, exist_ok=True)

    try:
        title = str(_call_or_attr(doc, "GetTitle"))
        ext = _call_or_attr(doc, "Extension")
        if ext is None:
            raise RuntimeError("ModelDoc2.Extension returned None.")
        ww_count, ww_items = sw_bridge._read_whats_wrong(ext)

        stem = Path(title).stem or "solidworks_model"
        captured: list[CapturedView] = []

        for raw_view in views:
            vkey = raw_view.strip().lower()
            if vkey not in _STANDARD_VIEW_IDS:
                raise KeyError(f"Unsupported SolidWorks standard view '{raw_view}'.")
            vid = _STANDARD_VIEW_IDS[vkey]
            doc.ShowNamedView2("", vid)
            doc.ViewZoomtofit2()
            doc.GraphicsRedraw2()

            bmp_file = out_path / f"{stem}_{vkey}.bmp"
            saved = bool(doc.SaveBMP(str(bmp_file), int(width_px), int(height_px)))
            if not saved or not bmp_file.exists():
                raise RuntimeError(f"SaveBMP failed for view '{vkey}' at {bmp_file}.")

            png_file = out_path / f"{stem}_{vkey}.png"
            if convert_to_png and _convert_bmp_to_png(bmp_file, png_file):
                captured.append(
                    CapturedView(
                        view_name=vkey,
                        image_path=str(png_file),
                        format="png",
                        width_px=int(width_px),
                        height_px=int(height_px),
                    )
                )
            else:
                captured.append(
                    CapturedView(
                        view_name=vkey,
                        image_path=str(bmp_file),
                        format="bmp",
                        width_px=int(width_px),
                        height_px=int(height_px),
                    )
                )

        mass_bounds = _read_mass_and_bounds(doc, density_kg_m3=density_kg_m3)
    except Exception as exc:
        return SolidWorksVisualReport(
            status=BridgeStatus.BLOCKED,
            sldworks_running=True,
            connected=True,
            message=f"Visual capture blocked: {exc}",
        )

    return SolidWorksVisualReport(
        status=BridgeStatus.OK,
        sldworks_running=True,
        connected=True,
        title=title,
        captured_views=captured,
        mass_and_bounds=mass_bounds,
        whats_wrong_count=ww_count,
        whats_wrong_items=ww_items,
        message=f"Captured {len(captured)} view(s) for '{title}' (GetWhatsWrong={ww_count}).",
    )
