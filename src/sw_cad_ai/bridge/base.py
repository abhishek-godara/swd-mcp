"""CAD bridge abstractions and optional kernel capability probing."""

import importlib.util
from enum import StrEnum

OPTIONAL_CAD_PACKAGES = ("build123d", "quiddity", "trimesh", "isofits")


class ExecutionBackend(StrEnum):
    """Supported CAD execution lanes."""

    HEADLESS = "headless"
    SOLIDWORKS_MCP = "solidworks_mcp"
    SOLIDWORKS_COM = "solidworks_com"


class HeadlessBridge:
    """Headless open-kernel adapter with runtime package discovery."""

    backend: ExecutionBackend = ExecutionBackend.HEADLESS

    @staticmethod
    def available_kernels() -> dict[str, bool]:
        """Probe which optional CAD/geometry packages are importable in this venv."""
        return {
            pkg: importlib.util.find_spec(pkg) is not None
            for pkg in OPTIONAL_CAD_PACKAGES
        }
