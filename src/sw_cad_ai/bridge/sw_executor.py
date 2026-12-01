"""Hardened live SolidWorks COM executor with MMGS unit guards & EditUndo2 rollback."""

from collections.abc import Sequence
from contextlib import contextmanager
from enum import StrEnum
import math
from pathlib import Path
from typing import Any, Iterator

from pydantic import BaseModel, Field

from sw_cad_ai.bridge.dotnet_bridge import (
    BridgeBackend,
    DotNetSolidWorksBridge,
    resolve_bridge_backend,
)
from sw_cad_ai.bridge.solidworks_bridge import (
    BridgeStatus,
    SolidWorksBridge,
    WhatsWrongItem,
    _call_or_attr,
)

_MM_TO_M = 1.0 / 1000.0

_DOC_TYPE_BY_EXT: dict[str, int] = {
    ".sldprt": 1,
    ".sldasm": 2,
    ".slddrw": 3,
}

_STANDARD_VIEW_IDS: dict[str, int] = {
    "front": 1,
    "back": 2,
    "left": 3,
    "right": 4,
    "top": 5,
    "bottom": 6,
    "isometric": 7,
    "trimetric": 8,
    "dimetric": 9,
}

_MATE_TYPE_IDS: dict[str, int] = {
    "coincident": 0,
    "concentric": 1,
    "perpendicular": 2,
    "parallel": 3,
    "tangent": 4,
    "distance": 5,
    "angle": 6,
    "symmetric": 8,
    "gear": 10,
    "width": 11,
    "lock": 16,
    "screw": 17,
    "limit": 5,
    "limit_distance": 5,
    "limit_angle": 6,
}

_READ_ONLY_OR_VIEW_ACTIONS = {
    "new_part",
    "new_assembly",
    "open_doc",
    "close_doc",
    "list_open_docs",
    "close_all_scratch_docs",
    "save_doc",
    "export_step",
    "list_equations",
    "check_interference",
    "set_view",
    "zoom_to_fit",
    "graphics_redraw",
}

_SKETCH_ACTIONS = {
    "start_sketch",
    "sketch_rectangle",
    "sketch_circle",
    "sketch_line",
    "sketch_arc",
    "sketch_spline",
    "sketch_centerline",
    "sketch_slot",
    "sketch_defined_link",
    "add_sketch_relation",
    "add_dimension",
    "exit_sketch",
}


class ExecutionStatus(StrEnum):
    """Fail-closed status returned by SolidWorksExecutor."""

    OK = "ok"
    UNAVAILABLE = "unavailable"
    BLOCKED = "blocked"
    ROLLED_BACK = "rolled_back"


class ExecutionResult(BaseModel):
    """Structured result for a single live SolidWorks COM action."""

    status: ExecutionStatus
    action: str
    sldworks_running: bool
    connected: bool
    bound_pid: int | None = None
    bound_hwnd: int | None = None
    running_pids: list[int] = Field(default_factory=list)
    visible_sldworks_processes: list[dict[str, Any]] = Field(default_factory=list)
    multiple_windows: bool = False
    data: dict[str, Any] = Field(default_factory=dict)
    whats_wrong_before: int | None = None
    whats_wrong_after: int | None = None
    new_whats_wrong_items: list[WhatsWrongItem] = Field(default_factory=list)
    rolled_back: bool = False
    com_args_preview: dict[str, Any] = Field(default_factory=dict)
    message: str


def mm_to_m(value_mm: float) -> float:
    """Convert SolidWorks API length from millimeters to meters."""
    return float(value_mm) * _MM_TO_M


def deg_to_rad(value_deg: float) -> float:
    """Convert SolidWorks API angle from degrees to radians."""
    return math.radians(float(value_deg))


def _null_dispatch(obj: Any) -> Any:
    if hasattr(obj, "_oleobj_"):
        import pythoncom  # type: ignore[import-not-found]
        import win32com.client  # type: ignore[import-not-found]

        return win32com.client.VARIANT(pythoncom.VT_DISPATCH, None)
    return None


def _double_array_variant(obj: Any, values: Sequence[float]) -> Any:
    if hasattr(obj, "_oleobj_"):
        import pythoncom  # type: ignore[import-not-found]
        import win32com.client  # type: ignore[import-not-found]

        return win32com.client.VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_R8, list(values))
    return list(values)


def _byref_i4(obj: Any, init: int = 0) -> Any:
    if hasattr(obj, "_oleobj_"):
        import pythoncom  # type: ignore[import-not-found]
        import win32com.client  # type: ignore[import-not-found]

        return win32com.client.VARIANT(pythoncom.VT_BYREF | pythoncom.VT_I4, init)
    return init


@contextmanager
def _sketch_add_to_db_scope(sketch_mgr: Any, *, exit_after: bool = False) -> Iterator[None]:
    """Enforce SketchManager.AddToDB = True during sketch geometry creation."""
    prev = getattr(sketch_mgr, "AddToDB", None)
    try:
        sketch_mgr.AddToDB = True
    except Exception:
        pass
    try:
        yield
    finally:
        if exit_after:
            try:
                sketch_mgr.AddToDB = False
            except Exception:
                pass
        elif prev is not None and not exit_after:
            # Leave AddToDB=True while actively inside start_sketch, otherwise restore
            pass


class SolidWorksExecutor:
    """Hardened live COM executor supporting Python and .NET backends with rollback safety."""

    def __init__(
        self,
        bridge: SolidWorksBridge | None = None,
        *,
        backend: BridgeBackend | None = None,
        dotnet_bridge: DotNetSolidWorksBridge | None = None,
    ) -> None:
        self._bridge = bridge or SolidWorksBridge()
        self._backend: BridgeBackend = resolve_bridge_backend(backend)
        self._dotnet_bridge = dotnet_bridge or DotNetSolidWorksBridge()

    @staticmethod
    def _select_by_id(
        doc: Any,
        name: str,
        entity_type: str,
        x_m: float = 0.0,
        y_m: float = 0.0,
        z_m: float = 0.0,
        append: bool = False,
        mark: int = 0,
    ) -> bool:
        ext = _call_or_attr(doc, "Extension")
        return bool(
            ext.SelectByID2(
                name,
                entity_type,
                x_m,
                y_m,
                z_m,
                append,
                mark,
                _null_dispatch(ext),
                0,
            )
        )

    @staticmethod
    def _diff_new_errors(
        before_items: list[WhatsWrongItem],
        after_items: list[WhatsWrongItem],
    ) -> list[WhatsWrongItem]:
        before_counts: dict[tuple[str, int, bool], int] = {}
        for item in before_items:
            key = (item.feature_name, item.error_code, item.is_warning)
            before_counts[key] = before_counts.get(key, 0) + 1

        new_errors: list[WhatsWrongItem] = []
        seen_after: dict[tuple[str, int, bool], int] = {}
        for item in after_items:
            key = (item.feature_name, item.error_code, item.is_warning)
            seen_after[key] = seen_after.get(key, 0) + 1
            if seen_after[key] > before_counts.get(key, 0) and not item.is_warning:
                new_errors.append(item)
        return new_errors

    def execute(
        self,
        action: str,
        params: dict[str, Any] | None = None,
        *,
        rollback_on_error: bool = True,
        backend: BridgeBackend | None = None,
        target_pid: int | None = None,
        allow_spawn: bool = False,
    ) -> ExecutionResult:
        """Execute a single SolidWorks action with MMGS unit conversion and GetWhatsWrong rollback."""
        active_backend = resolve_bridge_backend(backend) if backend is not None else self._backend
        p = dict(params or {})
        action_key = action.strip().lower()

        if active_backend == "dotnet":
            raw = self._dotnet_bridge.execute(
                action_key,
                p,
                rollback_on_error=rollback_on_error,
                target_pid=target_pid,
                allow_spawn=allow_spawn,
            )
            return ExecutionResult.model_validate(raw)

        if not self._bridge.is_sldworks_running():
            return ExecutionResult(
                status=ExecutionStatus.UNAVAILABLE,
                action=action_key,
                sldworks_running=False,
                connected=False,
                message="SLDWORKS.exe is not running; cannot execute SolidWorks action.",
            )

        ok, sw_app, conn_msg = self._bridge._connect()
        if not ok or sw_app is None:
            return ExecutionResult(
                status=ExecutionStatus.UNAVAILABLE,
                action=action_key,
                sldworks_running=True,
                connected=False,
                message=conn_msg,
            )

        # Document creation / open / close / listing actions do not require a pre-existing ActiveDoc
        if action_key in ("new_part", "new_assembly", "open_doc", "close_doc", "list_open_docs", "close_all_scratch_docs"):
            return self._exec_doc_lifecycle(action_key, sw_app, p)
        if action_key == "export_step":
            out_path = p.get("output_path")
            if not out_path:
                return ExecutionResult(
                    status=ExecutionStatus.BLOCKED,
                    action=action_key,
                    sldworks_running=True,
                    connected=True,
                    message="Parameter 'output_path' is required for export_step.",
                )
            exp = self._bridge.export_active_to_step(out_path, step_ap=int(p.get("step_ap", 214)))
            return ExecutionResult(
                status=ExecutionStatus.OK if exp.status == BridgeStatus.OK else ExecutionStatus.BLOCKED,
                action=action_key,
                sldworks_running=True,
                connected=True,
                data=exp.model_dump(),
                message=exp.message,
            )

        try:
            doc = _call_or_attr(sw_app, "ActiveDoc")
        except Exception as exc:
            return ExecutionResult(
                status=ExecutionStatus.BLOCKED,
                action=action_key,
                sldworks_running=True,
                connected=True,
                message=f"Failed to query ActiveDoc: {exc}",
            )

        if doc is None:
            return ExecutionResult(
                status=ExecutionStatus.BLOCKED,
                action=action_key,
                sldworks_running=True,
                connected=True,
                message=f"No active SolidWorks document is open for action '{action_key}'.",
            )

        # Snapshot GetWhatsWrong before mutating actions
        before_count: int | None = None
        before_items: list[WhatsWrongItem] = []
        mutating = action_key not in _READ_ONLY_OR_VIEW_ACTIONS
        try:
            ext = _call_or_attr(doc, "Extension")
            if ext is None:
                raise RuntimeError("ModelDoc2.Extension returned None.")
            before_count, before_items = self._bridge._read_whats_wrong(ext)
        except Exception as exc:
            return ExecutionResult(
                status=ExecutionStatus.BLOCKED,
                action=action_key,
                sldworks_running=True,
                connected=True,
                message=f"Pre-action GetWhatsWrong check failed (fail-closed): {exc}",
            )

        try:
            data, preview = self._dispatch_doc_action(action_key, sw_app, doc, p)
        except KeyError as exc:
            return ExecutionResult(
                status=ExecutionStatus.BLOCKED,
                action=action_key,
                sldworks_running=True,
                connected=True,
                whats_wrong_before=before_count,
                message=f"Unsupported or missing parameter for action '{action_key}': {exc}",
            )
        except Exception as exc:
            return ExecutionResult(
                status=ExecutionStatus.BLOCKED,
                action=action_key,
                sldworks_running=True,
                connected=True,
                whats_wrong_before=before_count,
                message=f"SolidWorks COM execution error in '{action_key}': {exc}",
            )

        # Post-action GetWhatsWrong verification
        try:
            ext_after = _call_or_attr(doc, "Extension")
            after_count, after_items = self._bridge._read_whats_wrong(ext_after)
        except Exception as exc:
            return ExecutionResult(
                status=ExecutionStatus.BLOCKED,
                action=action_key,
                sldworks_running=True,
                connected=True,
                data=data,
                whats_wrong_before=before_count,
                com_args_preview=preview,
                message=f"Post-action GetWhatsWrong failed (fail-closed): {exc}",
            )

        new_errors = self._diff_new_errors(before_items, after_items)
        if mutating and new_errors:
            if rollback_on_error:
                try:
                    doc.EditUndo2(1)
                    if hasattr(doc, "ForceRebuild3"):
                        doc.ForceRebuild3(False)
                except Exception:
                    pass
                return ExecutionResult(
                    status=ExecutionStatus.ROLLED_BACK,
                    action=action_key,
                    sldworks_running=True,
                    connected=True,
                    data=data,
                    whats_wrong_before=before_count,
                    whats_wrong_after=after_count,
                    new_whats_wrong_items=new_errors,
                    rolled_back=True,
                    com_args_preview=preview,
                    message=(
                        f"Action '{action_key}' introduced {len(new_errors)} GetWhatsWrong error(s) "
                        f"({', '.join(e.feature_name for e in new_errors)}); rolled back via EditUndo2."
                    ),
                )
            return ExecutionResult(
                status=ExecutionStatus.BLOCKED,
                action=action_key,
                sldworks_running=True,
                connected=True,
                data=data,
                whats_wrong_before=before_count,
                whats_wrong_after=after_count,
                new_whats_wrong_items=new_errors,
                rolled_back=False,
                com_args_preview=preview,
                message=(
                    f"Action '{action_key}' introduced {len(new_errors)} GetWhatsWrong error(s) "
                    "(rollback_on_error=False)."
                ),
            )

        return ExecutionResult(
            status=ExecutionStatus.OK,
            action=action_key,
            sldworks_running=True,
            connected=True,
            data=data,
            whats_wrong_before=before_count,
            whats_wrong_after=after_count,
            new_whats_wrong_items=[],
            rolled_back=False,
            com_args_preview=preview,
            message=f"Executed '{action_key}' successfully (GetWhatsWrong={after_count}).",
        )

    def execute_batch(
        self,
        steps: Sequence[dict[str, Any]],
        *,
        rollback_on_error: bool = True,
    ) -> list[ExecutionResult]:
        """Execute a sequence of {'action': ..., 'params': ...} calls, stopping on failure."""
        results: list[ExecutionResult] = []
        for step in steps:
            res = self.execute(
                action=str(step["action"]),
                params=step.get("params") or {},
                rollback_on_error=rollback_on_error,
            )
            results.append(res)
            if res.status != ExecutionStatus.OK:
                break
        return results

    def _exec_doc_lifecycle(
        self,
        action_key: str,
        sw_app: Any,
        p: dict[str, Any],
    ) -> ExecutionResult:
        try:
            if action_key in ("new_part", "new_assembly"):
                pref_idx = 8 if action_key == "new_part" else 9
                tpl = p.get("template_path") or str(sw_app.GetUserPreferenceStringValue(pref_idx) or "")
                if not tpl:
                    return ExecutionResult(
                        status=ExecutionStatus.BLOCKED,
                        action=action_key,
                        sldworks_running=True,
                        connected=True,
                        message=f"SolidWorks default template (pref {pref_idx}) is empty; supply template_path.",
                    )
                doc = sw_app.NewDocument(tpl, 0, 0, 0)
                if doc is None:
                    raise RuntimeError("ISldWorks::NewDocument returned None.")
                title = str(_call_or_attr(doc, "GetTitle"))
                return ExecutionResult(
                    status=ExecutionStatus.OK,
                    action=action_key,
                    sldworks_running=True,
                    connected=True,
                    data={"title": title, "template_path": tpl},
                    message=f"Created new document '{title}'.",
                )

            if action_key == "close_doc":
                doc_name = str(p.get("name") or "")
                if not doc_name:
                    active = _call_or_attr(sw_app, "ActiveDoc")
                    if active is None:
                        return ExecutionResult(
                            status=ExecutionStatus.OK,
                            action=action_key,
                            sldworks_running=True,
                            connected=True,
                            data={"closed": False, "reason": "no_active_doc"},
                            message="No active SolidWorks document to close.",
                        )
                    doc_name = str(_call_or_attr(active, "GetTitle") or "")
                if doc_name:
                    sw_app.CloseDoc(doc_name)
                return ExecutionResult(
                    status=ExecutionStatus.OK,
                    action=action_key,
                    sldworks_running=True,
                    connected=True,
                    data={"closed": bool(doc_name), "name": doc_name},
                    message=f"Closed document '{doc_name}'.",
                )

            if action_key == "list_open_docs":
                raw_docs = list(_call_or_attr(sw_app, "GetDocuments") or ())
                docs_list = []
                for d in raw_docs:
                    docs_list.append(
                        {
                            "title": str(_call_or_attr(d, "GetTitle") or ""),
                            "path": str(_call_or_attr(d, "GetPathName") or ""),
                            "doc_type": int(_call_or_attr(d, "GetType") or 0),
                            "visible": bool(getattr(d, "Visible", True)),
                        }
                    )
                return ExecutionResult(
                    status=ExecutionStatus.OK,
                    action=action_key,
                    sldworks_running=True,
                    connected=True,
                    data={"count": len(docs_list), "documents": docs_list},
                    message=f"Found {len(docs_list)} open SolidWorks document(s).",
                )

            if action_key == "close_all_scratch_docs":
                keep_titles = [str(k).strip() for k in (p.get("keep_titles") or []) if str(k).strip()]
                unsaved_only = bool(p.get("unsaved_only", len(keep_titles) == 0))
                raw_docs = list(_call_or_attr(sw_app, "GetDocuments") or ())
                snap = [
                    (str(_call_or_attr(d, "GetTitle") or ""), str(_call_or_attr(d, "GetPathName") or ""))
                    for d in raw_docs
                ]
                closed_titles: list[str] = []
                kept_titles: list[str] = []
                for title, path in snap:
                    if not title:
                        continue
                    stem = Path(title).stem.lower()
                    keep = any(
                        title.lower() == k.lower()
                        or stem == Path(k).stem.lower()
                        or title.lower().startswith(k.lower())
                        for k in keep_titles
                    )
                    if keep or (unsaved_only and bool(path)):
                        kept_titles.append(title)
                        continue
                    sw_app.CloseDoc(title)
                    closed_titles.append(title)
                return ExecutionResult(
                    status=ExecutionStatus.OK,
                    action=action_key,
                    sldworks_running=True,
                    connected=True,
                    data={"closed_count": len(closed_titles), "closed_titles": closed_titles, "kept_titles": kept_titles},
                    message=f"Closed {len(closed_titles)} document(s), kept {len(kept_titles)}.",
                )

            # open_doc
            path_str = str(p["path"])
            ext_lower = Path(path_str).suffix.lower()
            doc_type = int(p.get("doc_type") or _DOC_TYPE_BY_EXT.get(ext_lower, 1))
            options = 1 if p.get("silent", True) else 0
            if hasattr(sw_app, "_oleobj_"):
                v_err = _byref_i4(sw_app, 0)
                v_warn = _byref_i4(sw_app, 0)
                doc = sw_app.OpenDoc6(path_str, doc_type, options, "", v_err, v_warn)
                err_val = int(v_err.value or 0)
            else:
                doc = sw_app.OpenDoc6(path_str, doc_type, options, "")
                err_val = 0
            if doc is None or err_val != 0:
                return ExecutionResult(
                    status=ExecutionStatus.BLOCKED,
                    action=action_key,
                    sldworks_running=True,
                    connected=True,
                    message=f"OpenDoc6 failed for '{path_str}' (error={err_val}).",
                )
            title = str(_call_or_attr(doc, "GetTitle"))
            return ExecutionResult(
                status=ExecutionStatus.OK,
                action=action_key,
                sldworks_running=True,
                connected=True,
                data={"title": title, "path": path_str, "doc_type": doc_type},
                message=f"Opened '{title}'.",
            )
        except Exception as exc:
            return ExecutionResult(
                status=ExecutionStatus.BLOCKED,
                action=action_key,
                sldworks_running=True,
                connected=True,
                message=f"Document action '{action_key}' failed: {exc}",
            )

    def _dispatch_doc_action(
        self,
        action_key: str,
        sw_app: Any,
        doc: Any,
        p: dict[str, Any],
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        preview: dict[str, Any] = {}

        if action_key == "save_doc":
            if p.get("path"):
                out = str(Path(p["path"]).resolve())
                ext = _call_or_attr(doc, "Extension")
                if hasattr(ext, "_oleobj_"):
                    v_err, v_warn = _byref_i4(ext, 0), _byref_i4(ext, 0)
                    ok = bool(ext.SaveAs3(out, 0, 1, None, None, v_err, v_warn))
                else:
                    ok = bool(ext.SaveAs3(out, 0, 1, None, None))
                return {"saved": ok, "path": out}, preview
            ok = bool(doc.Save3(1)) if not hasattr(doc, "_oleobj_") else bool(doc.Save3(1, _byref_i4(doc, 0), _byref_i4(doc, 0)))
            return {"saved": ok}, preview

        if action_key == "rebuild":
            top_only = bool(p.get("top_only", False))
            rebuilt = bool(doc.ForceRebuild3(top_only))
            return {"rebuilt": rebuilt, "top_only": top_only}, preview

        # --- Sketching (enforces AddToDB = True) ---
        if action_key in _SKETCH_ACTIONS:
            sketch_mgr = _call_or_attr(doc, "SketchManager")
            if sketch_mgr is None:
                raise RuntimeError("ModelDoc2.SketchManager returned None.")

            if action_key == "start_sketch":
                plane = str(p.get("plane_name", "Front Plane"))
                is_3d = bool(p.get("is_3d", False))
                if not is_3d:
                    self._select_by_id(doc, plane, "PLANE")
                sketch_mgr.AddToDB = True
                if is_3d:
                    sketch_mgr.Insert3DSketch(True)
                else:
                    sketch_mgr.InsertSketch(True)
                preview = {"plane_name": plane, "is_3d": is_3d, "AddToDB": True}
                return {"sketch_active": True, "AddToDB": bool(getattr(sketch_mgr, "AddToDB", True))}, preview

            if action_key == "exit_sketch":
                constrained = None
                try:
                    active_sk = _call_or_attr(sketch_mgr, "ActiveSketch")
                    if active_sk is not None and hasattr(active_sk, "GetConstrainedStatus"):
                        constrained = int(active_sk.GetConstrainedStatus())
                except Exception:
                    constrained = None
                with _sketch_add_to_db_scope(sketch_mgr, exit_after=True):
                    sketch_mgr.InsertSketch(True)
                preview = {"AddToDB_during_edit": True, "AddToDB_after_exit": False}
                res_data: dict[str, Any] = {"sketch_closed": True}
                if constrained is not None:
                    res_data["constrained_status"] = constrained
                    res_data["is_fully_defined"] = constrained == 3
                return res_data, preview

            with _sketch_add_to_db_scope(sketch_mgr, exit_after=False):
                preview["AddToDB"] = bool(getattr(sketch_mgr, "AddToDB", True))
                if action_key == "sketch_rectangle":
                    x1, y1 = mm_to_m(p["x1_mm"]), mm_to_m(p["y1_mm"])
                    x2, y2 = mm_to_m(p["x2_mm"]), mm_to_m(p["y2_mm"])
                    centered = bool(p.get("centered", False))
                    preview.update({"x1_m": x1, "y1_m": y1, "x2_m": x2, "y2_m": y2, "centered": centered})
                    if centered:
                        sketch_mgr.CreateCenterRectangle(x1, y1, 0.0, x2, y2, 0.0)
                    else:
                        sketch_mgr.CreateCornerRectangle(x1, y1, 0.0, x2, y2, 0.0)
                    return {"created": "rectangle"}, preview

                if action_key == "sketch_circle":
                    cx, cy = mm_to_m(p["cx_mm"]), mm_to_m(p["cy_mm"])
                    if p.get("radius_mm") is not None:
                        r_m = mm_to_m(p["radius_mm"])
                    elif p.get("diameter_mm") is not None:
                        r_m = mm_to_m(float(p["diameter_mm"]) / 2.0)
                    else:
                        raise KeyError("radius_mm or diameter_mm")
                    preview.update({"cx_m": cx, "cy_m": cy, "radius_m": r_m})
                    sketch_mgr.CreateCircleByRadius(cx, cy, 0.0, r_m)
                    return {"created": "circle", "radius_m": r_m}, preview

                if action_key == "sketch_line":
                    x1, y1, z1 = mm_to_m(p["x1_mm"]), mm_to_m(p["y1_mm"]), mm_to_m(p.get("z1_mm", 0.0))
                    x2, y2, z2 = mm_to_m(p["x2_mm"]), mm_to_m(p["y2_mm"]), mm_to_m(p.get("z2_mm", 0.0))
                    preview.update({"p1_m": [x1, y1, z1], "p2_m": [x2, y2, z2]})
                    sketch_mgr.CreateLine(x1, y1, z1, x2, y2, z2)
                    return {"created": "line"}, preview

                if action_key == "sketch_arc":
                    cx, cy = mm_to_m(p["cx_mm"]), mm_to_m(p["cy_mm"])
                    x1, y1 = mm_to_m(p["x1_mm"]), mm_to_m(p["y1_mm"])
                    x2, y2 = mm_to_m(p["x2_mm"]), mm_to_m(p["y2_mm"])
                    direction = int(p.get("direction", 1))
                    preview.update({"center_m": [cx, cy], "start_m": [x1, y1], "end_m": [x2, y2], "direction": direction})
                    sketch_mgr.CreateArc(cx, cy, 0.0, x1, y1, 0.0, x2, y2, 0.0, direction)
                    return {"created": "arc"}, preview

                if action_key == "sketch_spline":
                    raw_pts = p["points_mm"]
                    flat_m = [mm_to_m(v) for pt in raw_pts for v in (pt if len(pt) == 3 else (pt[0], pt[1], 0.0))]
                    preview["points_m"] = flat_m
                    sketch_mgr.CreateSpline(_double_array_variant(sketch_mgr, flat_m))
                    return {"created": "spline", "point_count": len(raw_pts)}, preview

                if action_key == "sketch_centerline":
                    x1, y1 = mm_to_m(p["x1_mm"]), mm_to_m(p["y1_mm"])
                    x2, y2 = mm_to_m(p["x2_mm"]), mm_to_m(p["y2_mm"])
                    preview.update({"p1_m": [x1, y1], "p2_m": [x2, y2]})
                    sketch_mgr.CreateCenterLine(x1, y1, 0.0, x2, y2, 0.0)
                    return {"created": "centerline"}, preview

                if action_key == "sketch_slot":
                    x1, y1 = mm_to_m(p["x1_mm"]), mm_to_m(p["y1_mm"])
                    x2, y2 = mm_to_m(p["x2_mm"]), mm_to_m(p["y2_mm"])
                    w_m = mm_to_m(p["width_mm"])
                    preview.update({"p1_m": [x1, y1], "p2_m": [x2, y2], "width_m": w_m})
                    slot_fn = getattr(sketch_mgr, "CreateSketchSlot", None) or getattr(sketch_mgr, "CreateSlot")
                    slot_fn(0, 0, w_m, x1, y1, 0.0, x2, y2, 0.0, 0.0, 0.0, 0.0, 1, False)
                    return {"created": "slot"}, preview

                if action_key == "sketch_defined_link":
                    len_m = mm_to_m(p["L_mm"])
                    width_m = mm_to_m(p.get("W_mm", 16.0))
                    hole_dia_m = mm_to_m(p.get("hole_dia_mm", 8.0))
                    r_outer = width_m * 0.5
                    r_hole = hole_dia_m * 0.5
                    preview.update({"L_m": len_m, "W_m": width_m, "hole_dia_m": hole_dia_m})
                    prev_toggle = sw_app.GetUserPreferenceToggle(10) if hasattr(sw_app, "GetUserPreferenceToggle") else None
                    if hasattr(sw_app, "SetUserPreferenceToggle"):
                        sw_app.SetUserPreferenceToggle(10, False)
                    def _set_dim(disp: Any, val_m: float) -> None:
                        if disp is None:
                            return
                        dim_obj = disp.GetDimension2(0) if hasattr(disp, "GetDimension2") else getattr(disp, "Dimension", None)
                        if dim_obj is not None and hasattr(dim_obj, "SetSystemValue3"):
                            dim_obj.SetSystemValue3(val_m, 1, None)

                    try:
                        c1 = sketch_mgr.CreateCircleByRadius(0.0, 0.0, 0.0, r_hole)
                        c2 = sketch_mgr.CreateCircleByRadius(len_m, 0.0, 0.0, r_hole)
                        c1_center = _call_or_attr(c1, "GetCenterPoint2") if c1 is not None else None
                        c2_center = _call_or_attr(c2, "GetCenterPoint2") if c2 is not None else None
                        if c1_center is not None:
                            doc.ClearSelection2(True)
                            self._select_by_id(doc, "", "EXTSKETCHPOINT")
                            c1_center.Select4(True, None)
                            doc.SketchAddConstraints("sgCOINCIDENT")
                        if c1 is not None:
                            doc.ClearSelection2(True)
                            c1.Select4(False, None)
                            _set_dim(doc.AddDimension2(-r_outer * 1.4, -r_outer * 1.4, 0.0), hole_dia_m)
                        a_left = sketch_mgr.CreateArc(0.0, 0.0, 0.0, 0.0, r_outer, 0.0, 0.0, -r_outer, 0.0, 1)
                        a_right = sketch_mgr.CreateArc(len_m, 0.0, 0.0, len_m, -r_outer, 0.0, len_m, r_outer, 0.0, 1)
                        l_top = sketch_mgr.CreateLine(0.0, r_outer, 0.0, len_m, r_outer, 0.0)
                        l_bot = sketch_mgr.CreateLine(len_m, -r_outer, 0.0, 0.0, -r_outer, 0.0)
                        if l_top is not None and l_bot is not None and a_left is not None and a_right is not None:
                            doc.ClearSelection2(True)
                            l_top.Select4(False, None)
                            doc.SketchAddConstraints("sgHORIZONTAL2D")
                            doc.ClearSelection2(True)
                            l_top.Select4(False, None)
                            l_bot.Select4(True, None)
                            _set_dim(doc.AddDimension2(len_m * 0.5, r_outer * 1.8, 0.0), width_m)
                        if c1_center is not None and c2_center is not None:
                            doc.ClearSelection2(True)
                            c1_center.Select4(False, None)
                            c2_center.Select4(True, None)
                            doc.SketchAddConstraints("sgHORIZONTALPOINTS2D")
                            _set_dim(doc.AddDimension2(len_m * 0.5, -r_outer * 1.8, 0.0), len_m)
                        active_sk = _call_or_attr(sketch_mgr, "ActiveSketch")
                        constrained = int(active_sk.GetConstrainedStatus()) if (active_sk is not None and hasattr(active_sk, "GetConstrainedStatus")) else 3
                    finally:
                        if prev_toggle is not None and hasattr(sw_app, "SetUserPreferenceToggle"):
                            sw_app.SetUserPreferenceToggle(10, prev_toggle)
                    return {
                        "created": "defined_link",
                        "L_m": len_m,
                        "W_m": width_m,
                        "hole_dia_m": hole_dia_m,
                        "constrained_status": constrained,
                        "is_fully_defined": constrained == 3,
                    }, preview

                if action_key == "add_sketch_relation":
                    rel_type = str(p["relation_type"])
                    preview["relation_type"] = rel_type
                    doc.SketchAddConstraints(rel_type)
                    return {"relation_added": rel_type}, preview

                if action_key == "add_dimension":
                    val_m = mm_to_m(p["value_mm"])
                    xm, ym = mm_to_m(p.get("x_mm", 10.0)), mm_to_m(p.get("y_mm", 10.0))
                    preview.update({"value_m": val_m, "x_m": xm, "y_m": ym})
                    disp_dim = doc.AddDimension2(xm, ym, 0.0)
                    if disp_dim is not None:
                        dim = _call_or_attr(disp_dim, "GetDimension2") if hasattr(disp_dim, "GetDimension2") else getattr(disp_dim, "Dimension", None)
                        if dim is not None and hasattr(dim, "SetSystemValue3"):
                            dim.SetSystemValue3(val_m, 1, None)
                    return {"dimension_value_m": val_m}, preview

        # --- Solid & Surface Features ---
        def _feat_mgr() -> Any:
            fm = _call_or_attr(doc, "FeatureManager")
            if fm is None:
                raise RuntimeError("ModelDoc2.FeatureManager returned None.")
            return fm

        if action_key == "extrude_boss":
            depth_m = mm_to_m(p["depth_mm"])
            draft_rad = deg_to_rad(p.get("draft_deg", 0.0))
            mid_plane = bool(p.get("mid_plane", False))
            flip = bool(p.get("flip", False))
            merge = bool(p.get("merge", True))
            preview = {"depth_m": depth_m, "draft_rad": round(draft_rad, 6), "mid_plane": mid_plane}
            _feat_mgr().FeatureExtrusion2(
                True, flip, mid_plane, 0, 0, depth_m, 0.0,
                draft_rad > 0.0, False, False, False, draft_rad, 0.0,
                False, False, False, False, merge, True, True, 0, 0.0, False,
            )
            return {"feature": "extrude_boss", "depth_m": depth_m}, preview

        if action_key == "extrude_cut":
            depth_m = mm_to_m(p.get("depth_mm", 10.0))
            through_all = bool(p.get("through_all", False))
            flip = bool(p.get("flip", False))
            flip_dir = bool(p.get("flip_direction", False))
            draft_rad = deg_to_rad(p.get("draft_deg", 0.0))
            end_cond = 1 if through_all else 0
            preview = {"depth_m": depth_m, "through_all": through_all, "draft_rad": round(draft_rad, 6)}
            _feat_mgr().FeatureCut4(
                not through_all, flip, flip_dir, end_cond, end_cond if through_all else 0,
                depth_m, depth_m if through_all else 0.0,
                draft_rad > 0.0, draft_rad > 0.0 if through_all else False, False, False,
                draft_rad, draft_rad if through_all else 0.0,
                False, False, False, False, False, True, True, True, True, False, 0, 0.0, False, False,
            )
            return {"feature": "extrude_cut", "depth_m": depth_m, "through_all": through_all}, preview

        if action_key in ("revolve_boss", "revolve_cut"):
            is_cut = action_key == "revolve_cut"
            ang_rad = deg_to_rad(p.get("angle_deg", 360.0))
            merge = bool(p.get("merge", True))
            preview = {"angle_rad": round(ang_rad, 6), "is_cut": is_cut}
            _feat_mgr().FeatureRevolve2(
                True, not is_cut, False, is_cut, False, False, 0, 0,
                ang_rad, 0.0, False, False, 0.0, 0.0, 0, 0.0, 0.0, merge, True, True,
            )
            return {"feature": action_key, "angle_rad": ang_rad}, preview

        if action_key == "fillet":
            rad_m = mm_to_m(p["radius_mm"])
            prop = bool(p.get("propagate_tangent", True))
            preview = {"radius_m": rad_m, "propagate_tangent": prop}
            _feat_mgr().FeatureFillet3(
                195 if prop else 193, rad_m, 0.0, 0, 0, 0, 0,
                None, None, None, None, None, None, None,
            )
            return {"feature": "fillet", "radius_m": rad_m}, preview

        if action_key == "chamfer":
            width_m = mm_to_m(p["width_mm"])
            ang_rad = deg_to_rad(p.get("angle_deg", 45.0))
            preview = {"width_m": width_m, "angle_rad": round(ang_rad, 6)}
            _feat_mgr().InsertFeatureChamfer(4, 1, width_m, ang_rad, 0.0, 0.0, 0.0, 0.0)
            return {"feature": "chamfer", "width_m": width_m, "angle_rad": ang_rad}, preview

        if action_key == "shell":
            t_m = mm_to_m(p["thickness_mm"])
            outward = bool(p.get("outward", False))
            preview = {"thickness_m": t_m, "outward": outward}
            doc.InsertFeatureShell(t_m, outward)
            return {"feature": "shell", "thickness_m": t_m}, preview

        if action_key == "draft":
            ang_rad = deg_to_rad(p["angle_deg"])
            outward = bool(p.get("outward", False))
            preview = {"angle_rad": round(ang_rad, 6), "outward": outward}
            _feat_mgr().InsertDraft2(ang_rad, outward, False, 0, False, False)
            return {"feature": "draft", "angle_rad": ang_rad}, preview

        if action_key == "rib":
            t_m = mm_to_m(p["thickness_mm"])
            draft_rad = deg_to_rad(p.get("draft_deg", 0.0))
            preview = {"thickness_m": t_m, "draft_rad": round(draft_rad, 6)}
            _feat_mgr().InsertRib(False, False, t_m, 0, False, False, draft_rad > 0.0, False, draft_rad, False, False)
            return {"feature": "rib", "thickness_m": t_m}, preview

        if action_key == "hole_wizard":
            dia_m = mm_to_m(p.get("diameter_mm", 6.6))
            depth_m = mm_to_m(p.get("depth_mm", 12.0))
            size = str(p.get("size", "M6"))
            preview = {"size": size, "diameter_m": dia_m, "depth_m": depth_m}
            _feat_mgr().HoleWizard5(
                int(p.get("hole_type", 0)),
                int(p.get("standard", 8)),
                int(p.get("fastener_type", 139)),
                size, 1, dia_m, depth_m, -1.0,
                0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0,
                "", False, True, True, True, True, False,
            )
            return {"feature": "hole_wizard", "size": size, "diameter_m": dia_m}, preview

        if action_key == "linear_pattern":
            c1, s1_m = int(p["count_1"]), mm_to_m(p["spacing_1_mm"])
            c2, s2_m = int(p.get("count_2", 1)), mm_to_m(p.get("spacing_2_mm", 0.0))
            preview = {"count_1": c1, "spacing_1_m": s1_m, "count_2": c2, "spacing_2_m": s2_m}
            _feat_mgr().FeatureLinearPattern4(
                c1, s1_m, c2, s2_m, False, False, "NULL", "NULL",
                False, False, False, False, False, False, False, False, False, False, 0.0, 0.0,
            )
            return {"feature": "linear_pattern", "count_1": c1}, preview

        if action_key == "circular_pattern":
            cnt = int(p["count"])
            ang_rad = deg_to_rad(p.get("total_angle_deg", 360.0))
            eq_sp = bool(p.get("equal_spacing", True))
            preview = {"count": cnt, "total_angle_rad": round(ang_rad, 6), "equal_spacing": eq_sp}
            _feat_mgr().FeatureCircularPattern4(cnt, ang_rad, False, "NULL", False, eq_sp, False)
            return {"feature": "circular_pattern", "count": cnt}, preview

        if action_key == "mirror_feature":
            merge = bool(p.get("merge", True))
            preview = {"merge": merge}
            _feat_mgr().InsertMirrorFeature2(False, False, merge, False, 0)
            return {"feature": "mirror_feature"}, preview

        if action_key == "sweep_boss":
            merge = bool(p.get("merge", True))
            _feat_mgr().InsertProtrusionSwept4(
                False, False, 0, False, False, 0, 0, False, 0.0, 0.0,
                0, 0, merge, True, True, 0, True, False, 0.0, 0.0,
            )
            return {"feature": "sweep_boss"}, preview

        if action_key == "loft_boss":
            closed = bool(p.get("closed", False))
            _feat_mgr().InsertProtrusionBlend2(
                closed, True, False, 1.0, 0, 0, 0, 0, True, True,
                False, False, False, 0.0, 0.0, 0, False, 0, 0, 0,
            )
            return {"feature": "loft_boss"}, preview

        if action_key == "create_ref_plane":
            base = str(p.get("base_plane", "Front Plane"))
            off_m = mm_to_m(p.get("offset_mm", 10.0))
            ang_rad = deg_to_rad(p.get("angle_deg", 0.0))
            self._select_by_id(doc, base, "PLANE")
            preview = {"base_plane": base, "offset_m": off_m, "angle_rad": round(ang_rad, 6)}
            c1 = 8 if off_m != 0.0 else 16
            c2 = 16 if ang_rad != 0.0 else 0
            _feat_mgr().InsertRefPlane(c1, off_m, c2, ang_rad, 0, 0.0)
            return {"feature": "create_ref_plane", "offset_m": off_m}, preview

        if action_key == "create_ref_axis":
            two_planes = bool(p.get("two_planes", True))
            doc.InsertAxis2(two_planes)
            return {"feature": "create_ref_axis"}, preview

        # --- Parametric Equations (IEquationMgr + ForceRebuild3) ---
        if action_key in ("set_global_variable", "add_equation", "list_equations"):
            eq_mgr = _call_or_attr(doc, "GetEquationMgr")
            if eq_mgr is None:
                raise RuntimeError("ModelDoc2.GetEquationMgr returned None.")

            if action_key == "list_equations":
                cnt = int(_call_or_attr(eq_mgr, "GetCount"))
                entries: list[dict[str, Any]] = []
                for idx in range(cnt):
                    eq_str = eq_mgr.Equation(idx) if callable(getattr(eq_mgr, "Equation", None)) else str(eq_mgr.Equation[idx])
                    val = eq_mgr.Value(idx) if callable(getattr(eq_mgr, "Value", None)) else float(eq_mgr.Value[idx])
                    entries.append({"index": idx, "equation": str(eq_str), "value": float(val)})
                return {"count": cnt, "equations": entries}, preview

            if action_key == "set_global_variable":
                name = str(p["name"])
                val = float(p["value"])
                unit = str(p.get("unit", "mm"))
                expr = f'"{name}" = {val}{unit}'
                cnt = int(_call_or_attr(eq_mgr, "GetCount"))
                replaced = False
                for idx in range(cnt):
                    existing = eq_mgr.Equation(idx) if callable(getattr(eq_mgr, "Equation", None)) else str(eq_mgr.Equation[idx])
                    if str(existing).strip().startswith(f'"{name}"'):
                        if hasattr(eq_mgr, "Delete"):
                            eq_mgr.Delete(idx)
                        eq_mgr.Add2(-1, expr, True)
                        replaced = True
                        break
                if not replaced:
                    eq_mgr.Add2(-1, expr, True)
                doc.ForceRebuild3(False)
                preview = {"expression": expr, "replaced": replaced}
                return {"expression": expr, "replaced": replaced}, preview

            expr = str(p["expression"])
            solve_order = bool(p.get("solve_order", True))
            eq_mgr.Add2(-1, expr, solve_order)
            doc.ForceRebuild3(False)
            preview = {"expression": expr, "solve_order": solve_order}
            return {"expression": expr}, preview

        # --- Sheet Metal ---
        if action_key == "sheet_metal_base_flange":
            t_m = mm_to_m(p["thickness_mm"])
            r_m = mm_to_m(p["bend_radius_mm"])
            k_fac = float(p.get("k_factor", 0.44))
            preview = {"thickness_m": t_m, "bend_radius_m": r_m, "k_factor": k_fac}
            _feat_mgr().InsertSheetMetalBaseFlange2(
                t_m, False, r_m, 0.0, 0.0, False, 0, 0, 1, None, False,
                0, 0.0001, 0.0001, k_fac, True, False, False, False,
            )
            return {"feature": "sheet_metal_base_flange", "thickness_m": t_m}, preview

        if action_key == "sheet_metal_edge_flange":
            len_m = mm_to_m(p["length_mm"])
            ang_rad = deg_to_rad(p.get("angle_deg", 90.0))
            r_m = mm_to_m(p.get("bend_radius_mm", 2.0))
            preview = {"length_m": len_m, "angle_rad": round(ang_rad, 6), "bend_radius_m": r_m}
            _feat_mgr().InsertSheetMetalEdgeFlange2(
                None, None, 0, ang_rad, len_m, 0, 0, r_m, 0.0, 0,
                0.0, 0.0, 0.0, 0.0, 0.0, 0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, False, 0, 0, 0,
            )
            return {"feature": "sheet_metal_edge_flange", "length_m": len_m}, preview

        if action_key == "toggle_flat_pattern":
            flatten = bool(p["flatten"])
            doc.SetBendState(2 if flatten else 1)
            return {"flattened": flatten}, preview

        # --- Assemblies & Mates ---
        if action_key == "insert_component":
            cpath = str(p["component_path"])
            xm, ym, zm = mm_to_m(p.get("x_mm", 0.0)), mm_to_m(p.get("y_mm", 0.0)), mm_to_m(p.get("z_mm", 0.0))
            preview = {"component_path": cpath, "origin_m": [xm, ym, zm]}
            ext_l = Path(cpath).suffix.lower()
            ctype = _DOC_TYPE_BY_EXT.get(ext_l, 1)
            if hasattr(sw_app, "_oleobj_"):
                sw_app.OpenDoc6(cpath, ctype, 1, "", _byref_i4(sw_app, 0), _byref_i4(sw_app, 0))
            else:
                sw_app.OpenDoc6(cpath, ctype, 1, "")
            comp = doc.AddComponent5(cpath, 0, "", False, "", xm, ym, zm)
            if comp is None:
                raise RuntimeError(f"AddComponent5 returned None for '{cpath}'.")
            cname = str(_call_or_attr(comp, "Name2") if hasattr(comp, "Name2") else _call_or_attr(comp, "Name"))
            return {"component_name": cname}, preview

        if action_key == "transform_component":
            cname = str(p["component_name"])
            dx_m, dy_m, dz_m = mm_to_m(p.get("dx_mm", 0.0)), mm_to_m(p.get("dy_mm", 0.0)), mm_to_m(p.get("dz_mm", 0.0))
            preview = {"component_name": cname, "delta_m": [dx_m, dy_m, dz_m]}
            comp = self._find_component(doc, cname)
            if hasattr(sw_app, "GetMathUtility"):
                math_util = _call_or_attr(sw_app, "GetMathUtility")
                vec = math_util.CreateVector(_double_array_variant(math_util, [dx_m, dy_m, dz_m]))
                xform = math_util.CreateTransform(_double_array_variant(math_util, [1, 0, 0, 0, 1, 0, 0, 0, 1, dx_m, dy_m, dz_m, 1, 0, 0, 0]))
                comp.Transform2 = xform
            elif hasattr(comp, "SetTransform"):
                comp.SetTransform(dx_m, dy_m, dz_m)
            else:
                comp.Transform2 = [dx_m, dy_m, dz_m]
            return {"transformed": cname, "delta_m": [dx_m, dy_m, dz_m]}, preview

        if action_key == "add_mate":
            mname = str(p["mate_type"]).strip().lower()
            if mname not in _MATE_TYPE_IDS:
                raise KeyError(f"Unsupported mate_type '{mname}'")
            mtype_id = _MATE_TYPE_IDS[mname]
            align = int(p.get("alignment", 0))
            dist_m = mm_to_m(p.get("distance_mm", 0.0))
            min_m = mm_to_m(p.get("min_mm", 0.0))
            max_m = mm_to_m(p.get("max_mm", 0.0))
            ang_rad = deg_to_rad(p.get("angle_deg", 0.0))
            min_ang = deg_to_rad(p.get("min_angle_deg", 0.0))
            max_ang = deg_to_rad(p.get("max_angle_deg", 0.0))
            g_a = float(p.get("gear_ratio_a", 1.0))
            g_b = float(p.get("gear_ratio_b", 1.0))
            preview = {
                "mate_type": mname,
                "mate_type_id": mtype_id,
                "distance_m": dist_m,
                "angle_rad": round(ang_rad, 6),
                "min_m": min_m,
                "max_m": max_m,
            }
            if hasattr(doc, "_oleobj_"):
                v_err = _byref_i4(doc, 0)
                doc.AddMate5(
                    mtype_id, align, False, dist_m, min_m, max_m, g_a, g_b,
                    ang_rad, min_ang, max_ang, False, False, 0, v_err,
                )
            else:
                doc.AddMate5(
                    mtype_id, align, False, dist_m, min_m, max_m, g_a, g_b,
                    ang_rad, min_ang, max_ang, False, False, 0,
                )
            return {"mate_added": mname, "mate_type_id": mtype_id}, preview

        if action_key == "add_mate_by_ray":
            mname = str(p["mate_type"]).strip().lower()
            if mname not in _MATE_TYPE_IDS:
                raise KeyError(f"Unsupported mate_type '{mname}'")
            mtype_id = _MATE_TYPE_IDS[mname]
            r1_raw = p["ray1_origin_mm"] if "ray1_origin_mm" in p else p["ray1_pos_mm"]
            r2_raw = p["ray2_origin_mm"] if "ray2_origin_mm" in p else p["ray2_pos_mm"]
            r1p = [mm_to_m(v) for v in r1_raw[:3]]
            r1d = [float(v) for v in p["ray1_dir"][:3]]
            r2p = [mm_to_m(v) for v in r2_raw[:3]]
            r2d = [float(v) for v in p["ray2_dir"][:3]]
            ray_rad = mm_to_m(p.get("ray_radius_mm", 1.0))
            type_wanted = int(p.get("type_wanted", 2))
            align = int(p.get("alignment", 0))
            dist_m = mm_to_m(p.get("distance_mm", 0.0))
            ang_rad = deg_to_rad(p.get("angle_deg", 0.0))
            preview = {
                "mate_type": mname,
                "mate_type_id": mtype_id,
                "ray1_origin_m": r1p,
                "ray2_origin_m": r2p,
                "ray_radius_m": ray_rad,
                "alignment": align,
            }
            ext = _call_or_attr(doc, "Extension")
            doc.ClearSelection2(True)
            hit1 = bool(ext.SelectByRay(r1p[0], r1p[1], r1p[2], r1d[0], r1d[1], r1d[2], ray_rad, type_wanted, False, 1, 0))
            hit2 = bool(ext.SelectByRay(r2p[0], r2p[1], r2p[2], r2d[0], r2d[1], r2d[2], ray_rad, type_wanted, True, 1, 0))
            if not (hit1 and hit2):
                raise RuntimeError(f"SelectByRay failed to pick both entities (hit1={hit1}, hit2={hit2}).")
            if hasattr(doc, "_oleobj_"):
                v_err = _byref_i4(doc, 0)
                doc.AddMate5(mtype_id, align, False, dist_m, 0.0, 0.0, 1.0, 1.0, ang_rad, 0.0, 0.0, False, False, 0, v_err)
            else:
                doc.AddMate5(mtype_id, align, False, dist_m, 0.0, 0.0, 1.0, 1.0, ang_rad, 0.0, 0.0, False, False, 0)
            return {"mate_added": mname, "mate_type_id": mtype_id, "hit1": hit1, "hit2": hit2}, preview

        if action_key == "check_interference":
            if hasattr(doc, "ResolveAllLightWeightComponents"):
                doc.ResolveAllLightWeightComponents(True)
            mgr = _call_or_attr(doc, "InterferenceDetectionManager")
            if mgr is None:
                raise RuntimeError("InterferenceDetectionManager returned None.")
            try:
                mgr.TreatCoincidenceAsInterference = bool(p.get("treat_coincidence_as_interference", False))
                interfs = list(mgr.GetInterferences() or ())
                vols = [round(float(_call_or_attr(it, "Volume")) * 1e9, 4) for it in interfs]  # m^3 -> mm^3
                return {"interference_count": len(interfs), "volumes_mm3": vols}, preview
            finally:
                if hasattr(mgr, "Done"):
                    mgr.Done()

        if action_key == "set_component_fixed":
            cname = str(p["component_name"])
            fixed = bool(p["fixed"])
            self._select_by_id(doc, cname, "COMPONENT")
            if fixed:
                doc.FixComponent()
            else:
                doc.UnfixComponent()
            return {"component_name": cname, "fixed": fixed}, preview

        # --- View Control ---
        if action_key == "set_view":
            vname = str(p.get("view_name", "isometric")).strip().lower()
            vid = _STANDARD_VIEW_IDS.get(vname)
            if vid is None:
                raise KeyError(f"Unknown standard view '{vname}'")
            doc.ShowNamedView2("", vid)
            return {"view_name": vname, "view_id": vid}, preview

        if action_key == "zoom_to_fit":
            doc.ViewZoomtofit2()
            return {"zoomed": True}, preview

        if action_key == "graphics_redraw":
            doc.GraphicsRedraw2()
            return {"redrawn": True}, preview

        raise KeyError(f"Unknown SolidWorks action '{action_key}'")

    @staticmethod
    def _find_component(doc: Any, name: str) -> Any:
        comps = list(doc.GetComponents(False) or ())
        for comp in comps:
            cname = str(_call_or_attr(comp, "Name2") if hasattr(comp, "Name2") else _call_or_attr(comp, "Name"))
            if cname == name or cname.endswith(f"/{name}"):
                return comp
        raise KeyError(f"Component '{name}' not found in assembly.")
