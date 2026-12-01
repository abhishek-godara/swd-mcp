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

__all__ = [
    "AssemblyComponentInfo",
    "AssemblyMateInfo",
    "BridgeStatus",
    "ExecutionBackend",
    "HeadlessBridge",
    "SolidWorksAssemblyMatesResult",
    "SolidWorksBridge",
    "SolidWorksExportResult",
    "SolidWorksInspectionResult",
    "WhatsWrongItem",
]
