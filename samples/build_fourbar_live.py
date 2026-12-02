"""Live Grashof 4-Bar Crank-Rocker builder driving SwCadAi.DotNetBridge (127.0.0.1:8788).

Builds 4 fully defined (GetConstrainedStatus == 3) rounded-end links:
  - Link1_Ground.SLDPRT  (L = 120 mm, fixed base at Z = 0..8 mm)
  - Link2_Crank.SLDPRT   (L =  40 mm, stacked at  Z = 8..16 mm)
  - Link4_Rocker.SLDPRT  (L =  90 mm, stacked at  Z = 8..16 mm)
  - Link3_Coupler.SLDPRT (L = 100 mm, stacked at  Z = 16..24 mm)

Grashof check: S + L = 40 + 120 = 160 < P + Q = 90 + 100 = 190 (Crank-Rocker, M = 1).

Usage (run after starting SwCadAi.DotNetBridge.exe on WinSta0\\Default):
    .\\.venv\\Scripts\\python.exe samples\\build_fourbar_live.py
"""

from __future__ import annotations

import json
from pathlib import Path
import sys
import time
from typing import Any

# Ensure local package import works when invoked directly from repo root
_REPO_ROOT = Path(__file__).resolve().parents[1]
_SRC_ROOT = _REPO_ROOT / "src"
if str(_SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(_SRC_ROOT))

from sw_cad_ai.assembly.takeover import inspect_assembly_context
from sw_cad_ai.auditor.kinematics import (
    AssemblyBody,
    AssemblyMate,
    MateType,
    analyze_assembly_kinematics,
)
from sw_cad_ai.auditor.step_auditor import audit_step_file
from sw_cad_ai.bridge.dotnet_bridge import DotNetSolidWorksBridge
from sw_cad_ai.bridge.sw_executor import ExecutionStatus, SolidWorksExecutor
from sw_cad_ai.bridge.sw_visual import capture_solidworks_visual

OUT_DIR = _REPO_ROOT / "samples" / "fourbar"
VISUAL_DIR = OUT_DIR / "visual"
STEP_PATH = OUT_DIR / "FourBar_CrankRocker.step"
ASM_PATH = OUT_DIR / "FourBar_CrankRocker.SLDASM"
SUMMARY_JSON = OUT_DIR / "fourbar_build_report.json"

LINK_WIDTH_MM = 16.0
HOLE_DIA_MM = 8.0
LINK_THICK_MM = 8.0

LINKS = (
    ("Link1_Ground", 120.0),
    ("Link2_Crank", 40.0),
    ("Link4_Rocker", 90.0),
    ("Link3_Coupler", 100.0),
)


def _step(
    executor: SolidWorksExecutor,
    action: str,
    params: dict[str, Any] | None = None,
    *,
    target_pid: int | None = None,
    pause_sec: float = 0.25,
) -> dict[str, Any]:
    res = executor.execute(
        action,
        params or {},
        rollback_on_error=True,
        target_pid=target_pid,
    )
    if res.status != ExecutionStatus.OK:
        raise RuntimeError(
            f"Action '{action}' failed ({res.status}): {res.message}\n"
            f"data={res.data}"
        )
    if pause_sec > 0:
        time.sleep(pause_sec)
    return dict(res.data)


def build_link_part(
    executor: SolidWorksExecutor,
    *,
    name: str,
    length_mm: float,
    out_dir: Path,
    target_pid: int | None,
) -> dict[str, Any]:
    part_path = out_dir / f"{name}.SLDPRT"
    _step(executor, "new_part", {}, target_pid=target_pid)
    _step(
        executor,
        "start_sketch",
        {"plane_name": "Front Plane", "is_3d": False},
        target_pid=target_pid,
    )
    link_data = _step(
        executor,
        "sketch_defined_link",
        {"L_mm": length_mm, "W_mm": LINK_WIDTH_MM, "hole_dia_mm": HOLE_DIA_MM},
        target_pid=target_pid,
    )
    exit_data = _step(executor, "exit_sketch", {}, target_pid=target_pid)

    constrained = int(
        exit_data.get("constrained_status", link_data.get("constrained_status", 0))
    )
    if constrained != 3:
        raise RuntimeError(
            f"{name}: expected GetConstrainedStatus() == 3 (FullyDefined), got {constrained}."
        )

    _step(
        executor,
        "extrude_boss",
        {"depth_mm": LINK_THICK_MM},
        target_pid=target_pid,
    )
    _step(executor, "set_view", {"view_name": "isometric"}, target_pid=target_pid)
    _step(executor, "zoom_to_fit", {}, target_pid=target_pid)
    _step(executor, "graphics_redraw", {}, target_pid=target_pid)
    _step(executor, "save_doc", {"path": str(part_path)}, target_pid=target_pid)
    _step(executor, "close_doc", {"name": f"{name}.SLDPRT"}, target_pid=target_pid)

    return {
        "name": name,
        "length_mm": length_mm,
        "path": str(part_path),
        "constrained_status": constrained,
        "is_fully_defined": True,
    }


def _ray_mate(
    executor: SolidWorksExecutor,
    *,
    label: str,
    mate_type: str,
    ray1_pos_mm: list[float],
    ray1_dir: list[float],
    ray2_pos_mm: list[float],
    ray2_dir: list[float],
    target_pid: int | None,
    alignment: int = 0,
) -> dict[str, Any]:
    print(f"  [mate] {label} ({mate_type}) ...")
    return _step(
        executor,
        "add_mate_by_ray",
        {
            "mate_type": mate_type,
            "ray1_origin_mm": ray1_pos_mm,
            "ray1_dir": ray1_dir,
            "ray2_origin_mm": ray2_pos_mm,
            "ray2_dir": ray2_dir,
            "ray_radius_mm": 2.5,
            "alignment": alignment,
        },
        target_pid=target_pid,
        pause_sec=0.4,
    )


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    VISUAL_DIR.mkdir(parents=True, exist_ok=True)

    dn = DotNetSolidWorksBridge(timeout_sec=30.0)
    health = dn.health()
    if health.get("status") != "ok":
        print(
            "ERROR: SwCadAi.DotNetBridge is not reachable at http://127.0.0.1:8788.\n"
            f"Details: {json.dumps(health, indent=2)}",
            file=sys.stderr,
        )
        return 2

    target_pid = health.get("bound_pid")
    print(
        f"Connected to DotNetBridge (bound_pid={target_pid}, "
        f"bound_hwnd={health.get('bound_hwnd')}, desktop={health.get('desktop')})."
    )
    executor = SolidWorksExecutor(backend="dotnet", dotnet_bridge=dn)

    # Close any leftover unsaved scratch Part* documents before starting cleanly
    for _ in range(5):
        insp = dn.inspect_active_document(target_pid=target_pid)
        title = (insp.title or "").strip()
        if insp.connected and title.startswith("Part"):
            print(f"[cleanup] Closing leftover scratch document '{title}'...")
            _step(executor, "close_doc", {"name": title}, target_pid=target_pid, pause_sec=0.1)
        else:
            break

    # 1. Build all 4 fully-defined links
    part_summaries: dict[str, dict[str, Any]] = {}
    for name, length_mm in LINKS:
        print(f"[part] Building {name} (L={length_mm}mm, W={LINK_WIDTH_MM}mm, hole={HOLE_DIA_MM}mm)...")
        info = build_link_part(
            executor,
            name=name,
            length_mm=length_mm,
            out_dir=OUT_DIR,
            target_pid=target_pid,
        )
        part_summaries[name] = info
        print(f"  -> Saved {info['path']} (constrained_status={info['constrained_status']})")

    # 2. Create Assembly and insert links in non-clashing Z layers (0..8, 8..16, 16..24)
    print("[asm] Creating FourBar_CrankRocker.SLDASM ...")
    _step(executor, "new_assembly", {}, target_pid=target_pid)

    g_res = _step(
        executor,
        "insert_component",
        {"component_path": part_summaries["Link1_Ground"]["path"], "x_mm": 60.0, "y_mm": 0.0, "z_mm": 4.0},
        target_pid=target_pid,
    )
    _step(
        executor,
        "set_component_fixed",
        {"component_name": g_res["component_name"], "fixed": True},
        target_pid=target_pid,
    )

    # Insert Crank away from Ground along -X at Z=10..18
    c_res = _step(
        executor,
        "insert_component",
        {"component_path": part_summaries["Link2_Crank"]["path"], "x_mm": -40.0, "y_mm": 0.0, "z_mm": 14.0},
        target_pid=target_pid,
    )
    _ray_mate(
        executor,
        label="GroundTop <-> CrankBottom",
        mate_type="coincident", alignment=1,
        ray1_pos_mm=[-40.0, 0.0, 2.0],
        ray1_dir=[0.0, 0.0, 1.0],
        ray2_pos_mm=[60.0, 0.0, 25.0],
        ray2_dir=[0.0, 0.0, -1.0],
        target_pid=target_pid,
    )
    _ray_mate(
        executor,
        label="GroundHole1 <-> CrankHole1",
        mate_type="concentric",
        ray1_pos_mm=[-60.0, 0.0, 12.0],
        ray1_dir=[0.0, 1.0, 0.0],
        ray2_pos_mm=[0.0, 0.0, 4.0],
        ray2_dir=[0.0, 1.0, 0.0],
        target_pid=target_pid,
    )

    # Insert Rocker before Coupler so Ground (X=40..120) top face is completely unoccluded!
    r_res = _step(
        executor,
        "insert_component",
        {"component_path": part_summaries["Link4_Rocker"]["path"], "x_mm": 165.0, "y_mm": -35.0, "z_mm": 14.0},
        target_pid=target_pid,
    )
    _ray_mate(
        executor,
        label="GroundTop <-> RockerBottom",
        mate_type="coincident", alignment=1,
        ray1_pos_mm=[165.0, -35.0, 2.0],
        ray1_dir=[0.0, 0.0, 1.0],
        ray2_pos_mm=[80.0, 0.0, 25.0],
        ray2_dir=[0.0, 0.0, -1.0],
        target_pid=target_pid,
    )
    _ray_mate(
        executor,
        label="GroundHole2 <-> RockerHole1",
        mate_type="concentric",
        ray1_pos_mm=[120.0, -35.0, 12.0],
        ray1_dir=[0.0, 1.0, 0.0],
        ray2_pos_mm=[120.0, 0.0, 4.0],
        ray2_dir=[0.0, 1.0, 0.0],
        target_pid=target_pid,
    )

    # Insert Coupler at Z=20..28, Y=+35 (completely clear of Crank & Rocker)
    p_res = _step(
        executor,
        "insert_component",
        {"component_path": part_summaries["Link3_Coupler"]["path"], "x_mm": 90.0, "y_mm": 35.0, "z_mm": 24.0},
        target_pid=target_pid,
    )
    _ray_mate(
        executor,
        label="CrankTop <-> CouplerBottom",
        mate_type="coincident", alignment=1,
        ray1_pos_mm=[90.0, 35.0, 10.0],
        ray1_dir=[0.0, 0.0, 1.0],
        ray2_pos_mm=[20.0, 0.0, 30.0],
        ray2_dir=[0.0, 0.0, -1.0],
        target_pid=target_pid,
    )
    _ray_mate(
        executor,
        label="CrankHole2 <-> CouplerHole1",
        mate_type="concentric",
        ray1_pos_mm=[40.0, 35.0, 20.0],
        ray1_dir=[0.0, 1.0, 0.0],
        ray2_pos_mm=[40.0, 0.0, 12.0],
        ray2_dir=[0.0, 1.0, 0.0],
        target_pid=target_pid,
    )

    # Close the 4-bar kinematic loop: Coupler Hole 2 (140, 0, 20) <-> Rocker Hole 2 (210, 0, 12)
    _ray_mate(
        executor,
        label="CouplerHole2 <-> RockerHole2 (loop closure)",
        mate_type="concentric",
        ray1_pos_mm=[140.0, 0.0, 20.0],
        ray1_dir=[0.0, 1.0, 0.0],
        ray2_pos_mm=[210.0, 0.0, 12.0],
        ray2_dir=[0.0, 1.0, 0.0],
        target_pid=target_pid,
    )

    _step(executor, "rebuild", {"top_only": False}, target_pid=target_pid)
    _step(executor, "set_view", {"view_name": "isometric"}, target_pid=target_pid)
    _step(executor, "zoom_to_fit", {}, target_pid=target_pid)
    _step(executor, "graphics_redraw", {}, target_pid=target_pid)
    _step(executor, "save_doc", {"path": str(ASM_PATH)}, target_pid=target_pid)

    # 3. Inspect mates, capture visuals, export STEP, and run offline STEP + kinematics audits
    mates_info = dn.inspect_assembly_mates(target_pid=target_pid)
    if mates_info.error_mate_count != 0:
        raise RuntimeError(
            f"Assembly has {mates_info.error_mate_count} mate error(s): {mates_info.message}"
        )

    visual = capture_solidworks_visual(
        VISUAL_DIR,
        views=("isometric", "top", "front"),
        backend="dotnet",
        dotnet_bridge=dn,
        target_pid=target_pid,
    )
    _step(
        executor,
        "export_step",
        {"output_path": str(STEP_PATH), "step_ap": 214},
        target_pid=target_pid,
    )
    # Restore isometric view nicely for user inspection
    _step(executor, "set_view", {"view_name": "isometric"}, target_pid=target_pid)
    _step(executor, "zoom_to_fit", {}, target_pid=target_pid)
    _step(executor, "graphics_redraw", {}, target_pid=target_pid)

    step_audit = audit_step_file(STEP_PATH)
    asm_context = inspect_assembly_context(STEP_PATH)

    kinematics = analyze_assembly_kinematics(
        bodies=[
            AssemblyBody(body_id="Link1_Ground", grounded=True, centroid_mm=(60.0, 0.0, 4.0)),
            AssemblyBody(body_id="Link2_Crank", grounded=False, centroid_mm=(20.0, 0.0, 12.0)),
            AssemblyBody(body_id="Link3_Coupler", grounded=False),
            AssemblyBody(body_id="Link4_Rocker", grounded=False),
        ],
        mates=[
            AssemblyMate(mate_id="J1_Ground_Crank", mate_type=MateType.REVOLUTE, body_a="Link1_Ground", body_b="Link2_Crank", point_a_mm=(0.0, 0.0, 8.0), axis_a=(0.0, 0.0, 1.0)),
            AssemblyMate(mate_id="J2_Crank_Coupler", mate_type=MateType.REVOLUTE, body_a="Link2_Crank", body_b="Link3_Coupler", point_a_mm=(40.0, 0.0, 16.0), axis_a=(0.0, 0.0, 1.0)),
            AssemblyMate(mate_id="J3_Ground_Rocker", mate_type=MateType.REVOLUTE, body_a="Link1_Ground", body_b="Link4_Rocker", point_a_mm=(120.0, 0.0, 8.0), axis_a=(0.0, 0.0, 1.0)),
            AssemblyMate(mate_id="J4_Coupler_Rocker_Close", mate_type=MateType.CONCENTRIC, body_a="Link3_Coupler", body_b="Link4_Rocker", point_a_mm=(140.0, 0.0, 16.0), axis_a=(0.0, 0.0, 1.0)),
        ],
        target_name="FourBar_CrankRocker",
        expected_mobility=1,
    )

    report = {
        "status": "ok",
        "assembly_path": str(ASM_PATH),
        "step_path": str(STEP_PATH),
        "components": {
            "ground": g_res["component_name"],
            "crank": c_res["component_name"],
            "rocker": r_res["component_name"],
            "coupler": p_res["component_name"],
        },
        "parts": part_summaries,
        "mates": mates_info.model_dump(),
        "visual": visual.model_dump(),
        "step_audit_passed": step_audit.passed,
        "step_audit_counts": {
            "red": step_audit.red_count,
            "yellow": step_audit.yellow_count,
            "green": step_audit.green_count,
        },
        "assembly_context_solids": len(asm_context.components),
        "assembly_interfering_pairs": asm_context.interfering_pairs_count,
        "kinematics_mobility": kinematics.mobility,
    }
    SUMMARY_JSON.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
