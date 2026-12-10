"""Fail-closed SolidWorks COM inspection and STEP export bridge."""

from collections.abc import Callable
from contextlib import contextmanager
from enum import StrEnum
from pathlib import Path
import subprocess
from typing import Any, Iterator

from pydantic import BaseModel, Field

_DOC_TYPE_MAP: dict[int, str] = {
    1: "PART",
    2: "ASSEMBLY",
    3: "DRAWING",
}

_LENGTH_UNIT_MAP: dict[int, str] = {
    0: "mm",
    1: "cm",
    2: "m",
    3: "in",
    4: "ft",
    5: "ft_in",
    6: "angstrom",
    7: "nm",
    8: "um",
    9: "mil",
    10: "uin",
}

_SW_STEP_AP_PREF = 203  # swUserPreferenceIntegerValue_e.swStepAP
_MK_E_UNAVAILABLE = -2147221021  # 0x800401E3: COM ROT Operation unavailable


class BridgeStatus(StrEnum):
    """Explicit fail-closed status returned by the SolidWorks bridge."""

    OK = "ok"
    UNAVAILABLE = "unavailable"
    BLOCKED = "blocked"


class WhatsWrongItem(BaseModel):
    """Single rebuild error or warning entry from IModelDocExtension::GetWhatsWrong."""

    feature_name: str
    error_code: int
    is_warning: bool


class SolidWorksInspectionResult(BaseModel):
    """Fail-closed inspection payload for the active SolidWorks document."""

    status: BridgeStatus
    sldworks_running: bool
    connected: bool
    bound_pid: int | None = None
    bound_hwnd: int | None = None
    running_pids: list[int] = Field(default_factory=list)
    visible_sldworks_processes: list[dict[str, Any]] = Field(default_factory=list)
    multiple_windows: bool = False
    title: str | None = None
    path_name: str | None = None
    doc_type: str | None = None
    configuration: str | None = None
    units: str | None = None
    whats_wrong_count: int | None = None
    whats_wrong_items: list[WhatsWrongItem] = Field(default_factory=list)
    message: str


class SolidWorksExportResult(BaseModel):
    """Fail-closed result for exporting the active SolidWorks document to STEP."""

    status: BridgeStatus
    output_path: str | None = None
    step_ap: int | None = None
    warnings: int | None = None
    errors: int | None = None
    message: str


class AssemblyComponentInfo(BaseModel):
    """Component summary extracted from an active SolidWorks assembly."""

    name: str
    suppressed: bool = False
    fixed: bool = False
    solving: str | None = None
    doc_title: str | None = None
    transform_matrix: list[float] | None = None
    position_mm: list[float] | None = None
    rotation_matrix: list[list[float]] | None = None


class AssemblyMateInfo(BaseModel):
    """Mate feature and error/conflict status from SolidWorks MateGroup traversal."""

    name: str
    mate_type: str
    components: list[str] = Field(default_factory=list)
    error_code: int = 0
    status: str = "ok"
    resolution_guidance: str | None = None


class SolidWorksAssemblyMatesResult(BaseModel):
    """Fail-closed assembly components, mates, and conflict guidance payload."""

    status: BridgeStatus
    sldworks_running: bool
    connected: bool
    bound_pid: int | None = None
    bound_hwnd: int | None = None
    running_pids: list[int] = Field(default_factory=list)
    visible_sldworks_processes: list[dict[str, Any]] = Field(default_factory=list)
    multiple_windows: bool = False
    title: str | None = None
    component_count: int | None = None
    components: list[AssemblyComponentInfo] = Field(default_factory=list)
    mate_count: int | None = None
    error_mate_count: int | None = None
    mates: list[AssemblyMateInfo] = Field(default_factory=list)
    conflict_resolutions: list[str] = Field(default_factory=list)
    message: str


def _default_is_sldworks_running() -> bool:
    """Check Windows process table for SLDWORKS.exe without touching COM."""
    try:
        proc = subprocess.run(
            ["tasklist", "/FI", "IMAGENAME eq SLDWORKS.exe", "/FO", "CSV", "/NH"],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        return "sldworks.exe" in proc.stdout.lower()
    except OSError:
        return False


def _is_rot_unavailable_error(exc: BaseException) -> bool:
    """Return True when exc is COM MK_E_UNAVAILABLE (-2147221021 / 0x800401E3)."""
    if getattr(exc, "hresult", None) == _MK_E_UNAVAILABLE:
        return True
    if exc.args and exc.args[0] == _MK_E_UNAVAILABLE:
        return True
    return False


def _default_connect_com(
    process_checker: Callable[[], bool] | None = None,
) -> Any:
    """Attach to an already-running SolidWorks COM instance (never spawns one)."""
    is_running = (process_checker or _default_is_sldworks_running)()
    if not is_running:
        raise RuntimeError(
            "SLDWORKS.exe is not running; refusing COM GetActiveObject/Dispatch."
        )

    import pythoncom  # type: ignore[import-not-found]
    import win32com.client  # type: ignore[import-not-found]

    pythoncom.CoInitialize()
    try:
        return win32com.client.GetActiveObject("SldWorks.Application")
    except Exception as exc:
        if _is_rot_unavailable_error(exc):
            raise RuntimeError("COM ROT unavailable; refusing Dispatch to prevent duplicate SLDWORKS.exe. Use DotNetBridge at http://127.0.0.1:8788/run-python.") from exc
        raise


def _call_or_attr(obj: Any, attr_name: str) -> Any:
    """Handle pywin32 dynamic dispatch zero-arg property-vs-method ambiguity."""
    val = getattr(obj, attr_name)
    # pywin32 CDispatch / DispatchBaseClass instances define __call__ for COM
    # DISPID_VALUE (default property), so callable(val) is True for every COM
    # object returned by a property (ActiveDoc, Extension, SketchManager, etc.).
    if "_oleobj_" in getattr(val, "__dict__", {}):
        return val
    return val() if callable(val) else val


@contextmanager
def _step_ap_preference_scope(sw_app: Any, step_ap: int) -> Iterator[None]:
    """Save and restore global swStepAP preference around STEP exports."""
    prev_ap: int | None = None
    try:
        prev_ap = int(sw_app.GetUserPreferenceIntegerValue(_SW_STEP_AP_PREF))
        sw_app.SetUserPreferenceIntegerValue(_SW_STEP_AP_PREF, step_ap)
    except Exception:
        prev_ap = None
    try:
        yield
    finally:
        if prev_ap is not None:
            try:
                sw_app.SetUserPreferenceIntegerValue(_SW_STEP_AP_PREF, prev_ap)
            except Exception:
                pass


class SolidWorksBridge:
    """Fail-closed bridge to a live Windows SolidWorks session via COM."""

    def __init__(
        self,
        process_checker: Callable[[], bool] | None = None,
        com_connector: Callable[[], Any] | None = None,
    ) -> None:
        self._process_checker = process_checker or _default_is_sldworks_running
        self._com_connector = com_connector or (
            lambda: _default_connect_com(process_checker=self._process_checker)
        )

    def is_sldworks_running(self) -> bool:
        """Return True iff SLDWORKS.exe is detected as running."""
        return bool(self._process_checker())

    def _connect(self) -> tuple[bool, Any, str]:
        if not self.is_sldworks_running():
            return False, None, "SLDWORKS.exe is not running; SolidWorks bridge unavailable."
        try:
            sw_app = self._com_connector()
        except Exception as exc:
            return False, None, f"Failed to connect to SldWorks.Application COM object: {exc}"
        if sw_app is None:
            return False, None, "SolidWorks COM connector returned None."
        return True, sw_app, "Connected to SolidWorks."

    @staticmethod
    def _read_whats_wrong(ext: Any) -> tuple[int, list[WhatsWrongItem]]:
        """Read IModelDocExtension::GetWhatsWrong safely across pywin32/mock APIs."""
        if hasattr(ext, "_oleobj_"):
            import pythoncom  # type: ignore[import-not-found]
            import win32com.client  # type: ignore[import-not-found]

            v_feats = win32com.client.VARIANT(
                pythoncom.VT_BYREF | pythoncom.VT_VARIANT, None
            )
            v_codes = win32com.client.VARIANT(
                pythoncom.VT_BYREF | pythoncom.VT_VARIANT, None
            )
            v_warns = win32com.client.VARIANT(
                pythoncom.VT_BYREF | pythoncom.VT_VARIANT, None
            )
            ok = ext.GetWhatsWrong(v_feats, v_codes, v_warns)
            if ok is False:
                raise RuntimeError("IModelDocExtension::GetWhatsWrong returned False.")
            feats = list(v_feats.value or ())
            codes = list(v_codes.value or ())
            warns = list(v_warns.value or ())
        else:
            res = ext.GetWhatsWrong()
            if not isinstance(res, tuple) or len(res) != 3:
                raise RuntimeError("Unexpected GetWhatsWrong return signature.")
            feats, codes, warns = res

        items: list[WhatsWrongItem] = []
        for feat, code, warn in zip(feats, codes, warns, strict=True):
            fname = _call_or_attr(feat, "Name") if hasattr(feat, "Name") else str(feat)
            items.append(
                WhatsWrongItem(
                    feature_name=str(fname),
                    error_code=int(code),
                    is_warning=bool(warn),
                )
            )
        return len(items), items

    def inspect_active_document(self) -> SolidWorksInspectionResult:
        """Inspect active SolidWorks document metadata, units, and GetWhatsWrong errors.

        Fail-closed: never reports status='ok' or whats_wrong_count=0 when SolidWorks
        is absent, disconnected, lacks an active doc, or fails GetWhatsWrong.
        """
        running = self.is_sldworks_running()
        if not running:
            return SolidWorksInspectionResult(
                status=BridgeStatus.UNAVAILABLE,
                sldworks_running=False,
                connected=False,
                whats_wrong_count=None,
                message="SLDWORKS.exe is not running.",
            )

        ok, sw_app, msg = self._connect()
        if not ok or sw_app is None:
            return SolidWorksInspectionResult(
                status=BridgeStatus.UNAVAILABLE,
                sldworks_running=True,
                connected=False,
                whats_wrong_count=None,
                message=msg,
            )

        try:
            doc = _call_or_attr(sw_app, "ActiveDoc")
        except Exception as exc:
            return SolidWorksInspectionResult(
                status=BridgeStatus.BLOCKED,
                sldworks_running=True,
                connected=True,
                whats_wrong_count=None,
                message=f"Failed to query ActiveDoc from SolidWorks: {exc}",
            )

        if doc is None:
            return SolidWorksInspectionResult(
                status=BridgeStatus.BLOCKED,
                sldworks_running=True,
                connected=True,
                whats_wrong_count=None,
                message="SolidWorks is running, but no active document is open.",
            )

        try:
            title = str(_call_or_attr(doc, "GetTitle"))
            path_name = str(_call_or_attr(doc, "GetPathName") or "")
            raw_type = int(_call_or_attr(doc, "GetType"))
            doc_type = _DOC_TYPE_MAP.get(raw_type, "UNKNOWN")
            raw_unit = int(_call_or_attr(doc, "LengthUnit"))
            units = _LENGTH_UNIT_MAP.get(raw_unit, f"swLengthUnit_{raw_unit}")

            config_name: str | None = None
            try:
                cfg_mgr = _call_or_attr(doc, "ConfigurationManager")
                active_cfg = _call_or_attr(cfg_mgr, "ActiveConfiguration")
                if active_cfg is not None:
                    config_name = str(_call_or_attr(active_cfg, "Name"))
            except Exception:
                config_name = None

            ext = _call_or_attr(doc, "Extension")
            if ext is None:
                raise RuntimeError("ModelDoc2.Extension returned None.")
            ww_count, ww_items = self._read_whats_wrong(ext)
        except Exception as exc:
            return SolidWorksInspectionResult(
                status=BridgeStatus.BLOCKED,
                sldworks_running=True,
                connected=True,
                whats_wrong_count=None,
                message=f"SolidWorks document inspection blocked: {exc}",
            )

        return SolidWorksInspectionResult(
            status=BridgeStatus.OK,
            sldworks_running=True,
            connected=True,
            title=title,
            path_name=path_name or None,
            doc_type=doc_type,
            configuration=config_name,
            units=units,
            whats_wrong_count=ww_count,
            whats_wrong_items=ww_items,
            message=f"Inspected active {doc_type} '{title}' ({ww_count} GetWhatsWrong item(s)).",
        )

    def export_active_to_step(
        self,
        output_path: str | Path,
        step_ap: int = 214,
    ) -> SolidWorksExportResult:
        """Export the active SolidWorks document to STEP while preserving preferences."""
        running = self.is_sldworks_running()
        if not running:
            return SolidWorksExportResult(
                status=BridgeStatus.UNAVAILABLE,
                message="SLDWORKS.exe is not running; cannot export STEP.",
            )

        ok, sw_app, msg = self._connect()
        if not ok or sw_app is None:
            return SolidWorksExportResult(
                status=BridgeStatus.UNAVAILABLE,
                message=msg,
            )

        try:
            doc = _call_or_attr(sw_app, "ActiveDoc")
        except Exception as exc:
            return SolidWorksExportResult(
                status=BridgeStatus.BLOCKED,
                message=f"Failed to query ActiveDoc: {exc}",
            )

        if doc is None:
            return SolidWorksExportResult(
                status=BridgeStatus.BLOCKED,
                message="No active SolidWorks document is open to export.",
            )

        out = Path(output_path).resolve()
        out.parent.mkdir(parents=True, exist_ok=True)

        try:
            ext = _call_or_attr(doc, "Extension")
            with _step_ap_preference_scope(sw_app, step_ap=step_ap):
                if hasattr(ext, "_oleobj_"):
                    import pythoncom  # type: ignore[import-not-found]
                    import win32com.client  # type: ignore[import-not-found]

                    v_err = win32com.client.VARIANT(
                        pythoncom.VT_BYREF | pythoncom.VT_I4, 0
                    )
                    v_warn = win32com.client.VARIANT(
                        pythoncom.VT_BYREF | pythoncom.VT_I4, 0
                    )
                    saved = bool(ext.SaveAs3(str(out), 0, 1, None, None, v_err, v_warn))
                    errors = int(v_err.value or 0)
                    warnings = int(v_warn.value or 0)
                else:
                    res = ext.SaveAs3(str(out), 0, 1, None, None)
                    if isinstance(res, tuple) and len(res) == 3:
                        saved, errors, warnings = bool(res[0]), int(res[1]), int(res[2])
                    else:
                        saved, errors, warnings = bool(res), 0, 0
        except Exception as exc:
            return SolidWorksExportResult(
                status=BridgeStatus.BLOCKED,
                output_path=str(out),
                step_ap=step_ap,
                message=f"STEP export failed via COM: {exc}",
            )

        if not saved or errors != 0 or not out.exists():
            return SolidWorksExportResult(
                status=BridgeStatus.BLOCKED,
                output_path=str(out),
                step_ap=step_ap,
                errors=errors,
                warnings=warnings,
                message=f"STEP export incomplete or rejected (saved={saved}, errors={errors}).",
            )

        return SolidWorksExportResult(
            status=BridgeStatus.OK,
            output_path=str(out),
            step_ap=step_ap,
            errors=errors,
            warnings=warnings,
            message=f"Exported active SolidWorks document to {out} (STEP AP{step_ap}).",
        )

    @staticmethod
    def _mate_conflict_guidance(mate_name: str, mate_type: str, error_code: int, is_warning: bool) -> tuple[str, str]:
        """Map SolidWorks mate error/warning flags into actionable conflict resolution advice."""
        lower_type = mate_type.lower()
        if error_code == 0 and not is_warning:
            return "ok", ""
        if is_warning:
            return (
                "warning",
                f"Mate '{mate_name}' ({mate_type}) has a rebuild warning (code={error_code}); "
                "verify entity orientation or tolerance clearance.",
            )
        if "concentric" in lower_type:
            return (
                "overdefined",
                f"Mate '{mate_name}' ({mate_type}, code={error_code}) is overdefined or misaligned: "
                "check center-to-center hole pitch on Master Skeleton or convert secondary bore to a tangential slot.",
            )
        if "coincident" in lower_type or "distance" in lower_type or "angle" in lower_type:
            return (
                "error",
                f"Mate '{mate_name}' ({mate_type}, code={error_code}) cannot be satisfied: "
                "inspect conflicting planar/datum offsets, dangling chamfer/fillet faces, or locked closed-loop mates.",
            )
        return (
            "dangling",
            f"Mate '{mate_name}' ({mate_type}, code={error_code}) failed to solve: "
            "re-attach IMateEntity2 references to persistent datum planes/axes.",
        )

    def inspect_assembly_mates(self) -> SolidWorksAssemblyMatesResult:
        """Traverse active SolidWorks assembly components, mates, and error flags (fail-closed)."""
        running = self.is_sldworks_running()
        if not running:
            return SolidWorksAssemblyMatesResult(
                status=BridgeStatus.UNAVAILABLE,
                sldworks_running=False,
                connected=False,
                message="SLDWORKS.exe is not running.",
            )

        ok, sw_app, msg = self._connect()
        if not ok or sw_app is None:
            return SolidWorksAssemblyMatesResult(
                status=BridgeStatus.UNAVAILABLE,
                sldworks_running=True,
                connected=False,
                message=msg,
            )

        try:
            doc = _call_or_attr(sw_app, "ActiveDoc")
        except Exception as exc:
            return SolidWorksAssemblyMatesResult(
                status=BridgeStatus.BLOCKED,
                sldworks_running=True,
                connected=True,
                message=f"Failed to query ActiveDoc from SolidWorks: {exc}",
            )

        if doc is None:
            return SolidWorksAssemblyMatesResult(
                status=BridgeStatus.BLOCKED,
                sldworks_running=True,
                connected=True,
                message="SolidWorks is running, but no active document is open.",
            )

        try:
            title = str(_call_or_attr(doc, "GetTitle"))
            raw_type = int(_call_or_attr(doc, "GetType"))
            if raw_type != 2:
                doc_type = _DOC_TYPE_MAP.get(raw_type, "UNKNOWN")
                return SolidWorksAssemblyMatesResult(
                    status=BridgeStatus.BLOCKED,
                    sldworks_running=True,
                    connected=True,
                    title=title,
                    message=f"Active document '{title}' is {doc_type}; inspect_assembly_mates requires an ASSEMBLY.",
                )

            ext = _call_or_attr(doc, "Extension")
            if ext is None:
                raise RuntimeError("ModelDoc2.Extension returned None.")
            _ww_count, ww_items = self._read_whats_wrong(ext)
            ww_by_name = {item.feature_name: item for item in ww_items}

            raw_comps = doc.GetComponents(False)
            components: list[AssemblyComponentInfo] = []
            for comp in list(raw_comps or ()):
                cname = str(_call_or_attr(comp, "Name2") if hasattr(comp, "Name2") else _call_or_attr(comp, "Name"))
                suppressed = bool(_call_or_attr(comp, "IsSuppressed")) if hasattr(comp, "IsSuppressed") else False
                fixed = bool(_call_or_attr(comp, "IsFixed")) if hasattr(comp, "IsFixed") else False
                solving: str | None = None
                if hasattr(comp, "Solving"):
                    try:
                        sol_val = int(_call_or_attr(comp, "Solving"))
                        solving = "flexible" if sol_val == 1 else "rigid"
                    except Exception:
                        solving = None

                transform_matrix: list[float] | None = None
                position_mm: list[float] | None = None
                rotation_matrix: list[list[float]] | None = None
                try:
                    xf = _call_or_attr(comp, "Transform2") if hasattr(comp, "Transform2") else None
                    arr_raw = _call_or_attr(xf, "ArrayData") if xf is not None and hasattr(xf, "ArrayData") else None
                    if arr_raw is not None:
                        arr = [float(v) for v in list(arr_raw)]
                        if len(arr) >= 16:
                            transform_matrix = [round(v, 9) for v in arr[:16]]
                            position_mm = [
                                round(arr[9] * 1000.0, 4),
                                round(arr[10] * 1000.0, 4),
                                round(arr[11] * 1000.0, 4),
                            ]
                            rotation_matrix = [
                                [round(arr[0], 9), round(arr[3], 9), round(arr[6], 9)],
                                [round(arr[1], 9), round(arr[4], 9), round(arr[7], 9)],
                                [round(arr[2], 9), round(arr[5], 9), round(arr[8], 9)],
                            ]
                except Exception:
                    pass

                doc_title: str | None = None
                try:
                    c_doc = _call_or_attr(comp, "GetModelDoc2") if hasattr(comp, "GetModelDoc2") else None
                    if c_doc is not None:
                        doc_title = str(_call_or_attr(c_doc, "GetTitle"))
                except Exception:
                    doc_title = None
                components.append(
                    AssemblyComponentInfo(
                        name=cname,
                        suppressed=suppressed,
                        fixed=fixed,
                        solving=solving,
                        doc_title=doc_title,
                        transform_matrix=transform_matrix,
                        position_mm=position_mm,
                        rotation_matrix=rotation_matrix,
                    )
                )

            mates: list[AssemblyMateInfo] = []
            conflict_resolutions: list[str] = []

            feat = _call_or_attr(doc, "FirstFeature") if hasattr(doc, "FirstFeature") else None
            while feat is not None:
                ftype = str(_call_or_attr(feat, "GetTypeName2")) if hasattr(feat, "GetTypeName2") else ""
                if ftype == "MateGroup":
                    sub = _call_or_attr(feat, "GetFirstSubFeature") if hasattr(feat, "GetFirstSubFeature") else None
                    while sub is not None:
                        m_name = str(_call_or_attr(sub, "Name"))
                        m_type = str(_call_or_attr(sub, "GetTypeName2")) if hasattr(sub, "GetTypeName2") else "Mate"
                        err_code = 0
                        if hasattr(sub, "GetErrorCode2"):
                            try:
                                raw_err = sub.GetErrorCode2()
                                err_code = int(raw_err[0] if isinstance(raw_err, tuple) else raw_err)
                            except Exception:
                                err_code = 0
                        ww_hit = ww_by_name.get(m_name)
                        is_warn = False
                        if ww_hit is not None:
                            err_code = err_code or ww_hit.error_code
                            is_warn = ww_hit.is_warning

                        comp_refs: list[str] = []
                        try:
                            spec = _call_or_attr(sub, "GetSpecificFeature2") if hasattr(sub, "GetSpecificFeature2") else None
                            if spec is not None and hasattr(spec, "GetMateEntityCount") and hasattr(spec, "MateEntity"):
                                ent_count = int(_call_or_attr(spec, "GetMateEntityCount"))
                                for idx in range(ent_count):
                                    ent = spec.MateEntity(idx)
                                    ref_comp = _call_or_attr(ent, "ReferenceComponent") if hasattr(ent, "ReferenceComponent") else None
                                    if ref_comp is not None:
                                        rc_name = str(
                                            _call_or_attr(ref_comp, "Name2")
                                            if hasattr(ref_comp, "Name2")
                                            else _call_or_attr(ref_comp, "Name")
                                        )
                                        if rc_name not in comp_refs:
                                            comp_refs.append(rc_name)
                        except Exception:
                            pass

                        m_status, guidance = self._mate_conflict_guidance(m_name, m_type, err_code, is_warn)
                        if guidance:
                            conflict_resolutions.append(guidance)

                        mates.append(
                            AssemblyMateInfo(
                                name=m_name,
                                mate_type=m_type,
                                components=comp_refs,
                                error_code=err_code,
                                status=m_status,
                                resolution_guidance=guidance or None,
                            )
                        )
                        sub = _call_or_attr(sub, "GetNextSubFeature") if hasattr(sub, "GetNextSubFeature") else None
                feat = _call_or_attr(feat, "GetNextFeature") if hasattr(feat, "GetNextFeature") else None

            error_mate_count = sum(1 for m in mates if m.status != "ok")
        except Exception as exc:
            return SolidWorksAssemblyMatesResult(
                status=BridgeStatus.BLOCKED,
                sldworks_running=True,
                connected=True,
                message=f"SolidWorks assembly mate inspection blocked: {exc}",
            )

        return SolidWorksAssemblyMatesResult(
            status=BridgeStatus.OK,
            sldworks_running=True,
            connected=True,
            title=title,
            component_count=len(components),
            components=components,
            mate_count=len(mates),
            error_mate_count=error_mate_count,
            mates=mates,
            conflict_resolutions=conflict_resolutions,
            message=(
                f"Inspected assembly '{title}': {len(components)} component(s), "
                f"{len(mates)} mate(s), {error_mate_count} mate issue(s)."
            ),
        )
