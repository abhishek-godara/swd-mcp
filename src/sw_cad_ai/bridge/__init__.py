"""Layer 3: Dual-engine CAD execution bridge (headless Code-CAD & SolidWorks)."""

from sw_cad_ai.bridge.base import ExecutionBackend, HeadlessBridge
from sw_cad_ai.bridge.solidworks_bridge import (
    BridgeStatus,
    SolidWorksBridge,
    SolidWorksExportResult,
    SolidWorksInspectionResult,
    WhatsWrongItem,
)

__all__ = [
    "BridgeStatus",
    "ExecutionBackend",
    "HeadlessBridge",
    "SolidWorksBridge",
    "SolidWorksExportResult",
    "SolidWorksInspectionResult",
    "WhatsWrongItem",
]
