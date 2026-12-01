"""Layer 3: Dual-engine CAD execution bridge (headless Code-CAD & SolidWorks)."""

from sw_cad_ai.bridge.base import ExecutionBackend, HeadlessBridge
from sw_cad_ai.bridge.solidworks_bridge import (
    AssemblyComponentInfo,
    AssemblyMateInfo,
    BridgeStatus,
    SolidWorksAssemblyMatesResult,
    SolidWorksBridge,
    SolidWorksExportResult,
    SolidWorksInspectionResult,
    WhatsWrongItem,
)
from sw_cad_ai.bridge.sw_catalog import (
    ALL_WORKBENCHES,
    SOLIDWORKS_ACTION_CATALOG,
    DiscoveryResult,
    SolidWorksActionSpec,
    WorkbenchName,
    discover_solidworks_actions,
)
from sw_cad_ai.bridge.sw_executor import (
    ExecutionResult,
    ExecutionStatus,
    SolidWorksExecutor,
    deg_to_rad,
    mm_to_m,
)
from sw_cad_ai.bridge.sw_visual import (
    CapturedView,
    MassAndBoundsSummary,
    SolidWorksVisualReport,
    capture_solidworks_visual,
)

__all__ = [
    "ALL_WORKBENCHES",
    "AssemblyComponentInfo",
    "AssemblyMateInfo",
    "BridgeStatus",
    "CapturedView",
    "DiscoveryResult",
    "ExecutionBackend",
    "ExecutionResult",
    "ExecutionStatus",
    "HeadlessBridge",
    "MassAndBoundsSummary",
    "SOLIDWORKS_ACTION_CATALOG",
    "SolidWorksActionSpec",
    "SolidWorksAssemblyMatesResult",
    "SolidWorksBridge",
    "SolidWorksExecutor",
    "SolidWorksExportResult",
    "SolidWorksInspectionResult",
    "SolidWorksVisualReport",
    "WhatsWrongItem",
    "WorkbenchName",
    "capture_solidworks_visual",
    "deg_to_rad",
    "discover_solidworks_actions",
    "mm_to_m",
]
