"""Layer 3: Dual-engine CAD execution bridge (headless Code-CAD & SolidWorks)."""

from sw_cad_ai.bridge.base import ExecutionBackend, HeadlessBridge
from sw_cad_ai.bridge.dotnet_bridge import (
    DEFAULT_DOTNET_BRIDGE_URL,
    BridgeBackend,
    DotNetSolidWorksBridge,
    default_dotnet_exe_path,
    resolve_bridge_backend,
)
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
    BatchExecutionResult,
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
    "BatchExecutionResult",
    "BridgeBackend",
    "BridgeStatus",
    "CapturedView",
    "DEFAULT_DOTNET_BRIDGE_URL",
    "DiscoveryResult",
    "DotNetSolidWorksBridge",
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
    "default_dotnet_exe_path",
    "deg_to_rad",
    "discover_solidworks_actions",
    "mm_to_m",
    "resolve_bridge_backend",
]
