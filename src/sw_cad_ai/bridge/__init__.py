"""Layer 3: Dual-engine CAD execution bridge (headless Code-CAD & SolidWorks)."""

from sw_cad_ai.bridge.base import ExecutionBackend, HeadlessBridge

__all__ = [
    "ExecutionBackend",
    "HeadlessBridge",
]
