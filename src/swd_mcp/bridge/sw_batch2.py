"""Batch 2 (v1.2): live editing, assembly_diff, working_copy, and smart error hints."""

from __future__ import annotations

import difflib
import math
import shutil
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from swd_mcp.bridge.sw_catalog import SOLIDWORKS_ACTION_CATALOG, SolidWorksActionSpec

_CATALOG_BY_NAME: dict[str, SolidWorksActionSpec] = {
    act.name: act for act in SOLIDWORKS_ACTION_CATALOG
}


class AssemblySnapshot(BaseModel):
    """Lightweight pre/post snapshot for automatic assembly_diff."""

    title: str = ""
    whats_wrong_count: int = 0
    components: dict[str, list[float]] = Field(default_factory=dict)  # name -> 16-el Transform2
    mates: dict[str, dict[str, Any]] = Field(default_factory=dict)  # name -> {type, suppressed, error}


class AssemblyDiffReport(BaseModel):
    """Structured pre/post comparison of an assembly edit."""

    components_added: list[str] = Field(default_factory=list)
    components_removed: list[str] = Field(default_factory=list)
    components_moved: list[dict[str, Any]] = Field(default_factory=list)
    mates_added: list[str] = Field(default_factory=list)
    mates_removed: list[str] = Field(default_factory=list)
    mates_changed: list[dict[str, Any]] = Field(default_factory=list)
    whats_wrong_before: int = 0
    whats_wrong_after: int = 0
    whats_wrong_delta: int = 0
    is_clean: bool = True


def _translation_mm(mat: list[float]) -> tuple[float, float, float]:
    """Extract SolidWorks Transform2 translation (indices 9, 10, 11, meters -> mm)."""
    if len(mat) >= 12:
        return (mat[9] * 1000.0, mat[10] * 1000.0, mat[11] * 1000.0)
    return (0.0, 0.0, 0.0)


def compute_assembly_diff(
    before: AssemblySnapshot,
    after: AssemblySnapshot,
    pos_tol_mm: float = 0.01,
) -> AssemblyDiffReport:
    """Compare two AssemblySnapshot instances and report drift/mate/warning deltas."""
    b_comps = set(before.components)
    a_comps = set(after.components)
    added = sorted(a_comps - b_comps)
    removed = sorted(b_comps - a_comps)

    moved: list[dict[str, Any]] = []
    for name in sorted(b_comps & a_comps):
        bx, by, bz = _translation_mm(before.components[name])
        ax, ay, az = _translation_mm(after.components[name])
        dist = math.sqrt((ax - bx) ** 2 + (ay - by) ** 2 + (az - bz) ** 2)
        if dist > pos_tol_mm:
            moved.append(
                {
                    "name": name,
                    "drift_mm": round(dist, 4),
                    "before_mm": [round(bx, 4), round(by, 4), round(bz, 4)],
                    "after_mm": [round(ax, 4), round(ay, 4), round(az, 4)],
                }
            )

    b_mates = set(before.mates)
    a_mates = set(after.mates)
    mates_added = sorted(a_mates - b_mates)
    mates_removed = sorted(b_mates - a_mates)
    mates_changed: list[dict[str, Any]] = []
    for name in sorted(b_mates & a_mates):
        bm = before.mates[name]
        am = after.mates[name]
        if bm != am:
            mates_changed.append({"name": name, "before": bm, "after": am})

    delta = after.whats_wrong_count - before.whats_wrong_count
    is_clean = not moved and not mates_changed and delta <= 0
    return AssemblyDiffReport(
        components_added=added,
        components_removed=removed,
        components_moved=moved,
        mates_added=mates_added,
        mates_removed=mates_removed,
        mates_changed=mates_changed,
        whats_wrong_before=before.whats_wrong_count,
        whats_wrong_after=after.whats_wrong_count,
        whats_wrong_delta=delta,
        is_clean=is_clean,
    )


def create_working_copy_file(
    source_path: str | Path,
    dest_dir: str | Path | None = None,
    suffix: str = "_working",
    overwrite: bool = False,
) -> Path:
    """Create a non-destructive working copy of a CAD file before risky redesigns."""
    src = Path(source_path).resolve()
    if not src.exists():
        raise FileNotFoundError(f"Source CAD file not found: {src}")
    if any(ch in suffix for ch in ("/", "\\", ":", "\x00")) or ".." in suffix:
        raise ValueError(f"Invalid working-copy suffix '{suffix}': path separators and '..' are forbidden.")
    target_dir = (Path(dest_dir) if dest_dir else src.parent).resolve()
    target_dir.mkdir(parents=True, exist_ok=True)
    dst = (target_dir / f"{src.stem}{suffix}{src.suffix}").resolve()
    if dst.parent != target_dir:
        raise ValueError(f"Working copy path '{dst}' escapes destination directory '{target_dir}'.")
    if dst.exists() and not overwrite:
        raise FileExistsError(f"Working copy already exists: {dst} (pass overwrite=True to replace)")
    shutil.copy2(src, dst)
    return dst


def suggest_action_and_params(
    action_name: str,
    params: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Return smart typo/parameter-hint suggestions for unknown actions or bad params."""
    all_names = sorted(_CATALOG_BY_NAME.keys())
    hints: dict[str, Any] = {"action": action_name}
    if action_name not in _CATALOG_BY_NAME:
        close = difflib.get_close_matches(action_name, all_names, n=5, cutoff=0.45)
        hints["did_you_mean"] = close
        hints["message"] = (
            f"Unknown action '{action_name}'. Did you mean: {', '.join(close)}?"
            if close
            else f"Unknown action '{action_name}'. Call discover_solidworks_actions() to search {len(all_names)} actions."
        )
        return hints

    spec = _CATALOG_BY_NAME[action_name]
    provided = set((params or {}).keys())
    schema = spec.params_schema
    required = {k for k, v in schema.items() if isinstance(v, dict) and v.get("required")}
    missing = sorted(required - provided)
    unknown = sorted(provided - set(schema.keys()))
    param_typos: dict[str, list[str]] = {}
    for bad in unknown:
        matches = difflib.get_close_matches(bad, list(schema.keys()), n=3, cutoff=0.5)
        if matches:
            param_typos[bad] = matches
    hints["missing_required"] = missing
    hints["unknown_params"] = unknown
    if param_typos:
        hints["param_suggestions"] = param_typos
    hints["example"] = spec.example
    return hints


def execute_batch2_action(
    doc: Any,
    action: str,
    params: dict[str, Any],
) -> dict[str, Any] | None:
    """Handle Batch 2 live-editing actions on an active SolidWorks document.

    Returns a dict payload if handled, or None if action is not a Batch 2 action.
    """
    if action == "create_working_copy":
        src = params.get("source_path") or (doc.GetPathName() if doc and hasattr(doc, "GetPathName") else "")
        dst = create_working_copy_file(
            source_path=src,
            dest_dir=params.get("dest_dir"),
            suffix=str(params.get("suffix", "_working")),
            overwrite=bool(params.get("overwrite", False)),
        )
        return {"source_path": str(src), "working_copy_path": str(dst)}

    if action in ("suppress_mate", "suppress_feature"):
        name = str(params["name"])
        suppress = bool(params.get("suppress", True))
        feat = doc.FeatureByName(name) if hasattr(doc, "FeatureByName") else None
        if feat is None:
            raise ValueError(f"Feature/mate '{name}' not found.")
        state = 0 if suppress else 1  # swSuppressFeature=0, swUnSuppressFeature=1
        ok = bool(feat.SetSuppression2(state, 2, None))
        return {"name": name, "suppressed": suppress, "ok": ok}

    if action in ("delete_mate", "delete_feature"):
        name = str(params["name"])
        feat = doc.FeatureByName(name) if hasattr(doc, "FeatureByName") else None
        if feat is None:
            raise ValueError(f"Feature/mate '{name}' not found.")
        sel_ok = bool(feat.Select2(False, 0)) if hasattr(feat, "Select2") else True
        del_ok = bool(doc.Extension.DeleteSelection2(0)) if hasattr(doc, "Extension") else False
        return {"name": name, "selected": sel_ok, "deleted": del_ok}

    if action == "rename_feature":
        old_name = str(params["name"])
        new_name = str(params["new_name"])
        feat = doc.FeatureByName(old_name) if hasattr(doc, "FeatureByName") else None
        if feat is None:
            raise ValueError(f"Feature '{old_name}' not found.")
        feat.Name = new_name
        return {"old_name": old_name, "new_name": feat.Name}

    if action == "flip_mate_alignment":
        name = str(params["name"])
        feat = doc.FeatureByName(name) if hasattr(doc, "FeatureByName") else None
        if feat is None:
            raise ValueError(f"Mate '{name}' not found.")
        mate_def = feat.GetDefinition() if hasattr(feat, "GetDefinition") else None
        if mate_def is None:
            raise ValueError(f"Mate '{name}' has no editable definition.")
        cur_align = int(getattr(mate_def, "MateAlignment", 0))
        new_align = 1 if cur_align == 0 else 0
        mate_def.MateAlignment = new_align
        ok = bool(feat.ModifyDefinition(mate_def, doc, None))
        return {"name": name, "alignment_before": cur_align, "alignment_after": new_align, "ok": ok}

    if action == "fully_define_sketch":
        sm = doc.SketchManager
        status = int(sm.FullyDefineSketch(True, True, 0x3FF, True, 0, None, -1, None, 1, 1))
        return {"status": status, "fully_defined": status == 0}

    if action == "repair_sketch":
        sm = doc.SketchManager
        ok = bool(sm.CheckSketchForFeature()) if hasattr(sm, "CheckSketchForFeature") else False
        return {"checked": True, "ok": ok}

    return None
