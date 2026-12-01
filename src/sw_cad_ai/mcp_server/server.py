"""MCPServer (mcp 2.x) server exposing intent, solver, auditor, and bridge tools."""

from typing import Literal

from mcp.server.mcpserver import MCPServer

from sw_cad_ai.auditor import run_basic_intent_audit
from sw_cad_ai.bridge import HeadlessBridge
from sw_cad_ai.intent import DesignIntentIR
from sw_cad_ai.solvers import check_linear_stack_feasibility, query_iso273_clearance


def create_server() -> MCPServer:
    """Create and configure the sw-cad-ai MCPServer instance."""
    mcp = MCPServer("sw-cad-ai")

    @mcp.tool()
    def validate_design_intent(intent_payload: dict) -> dict:
        """Validate a DesignIntentIR payload and run baseline confirmation gates."""
        intent = DesignIntentIR.model_validate(intent_payload)
        report = run_basic_intent_audit(intent)
        return {
            "ready_for_generation": intent.is_ready_for_generation(),
            "passed": report.passed,
            "findings": [f.model_dump() for f in report.findings],
        }

    @mcp.tool()
    def check_tolerance_stack(
        nominal_gap_mm: float,
        tolerance_plus_minus_mm: float,
        required_min_clearance_mm: float = 0.0,
    ) -> dict:
        """Run a Z3 worst-case linear tolerance stack feasibility check."""
        result = check_linear_stack_feasibility(
            nominal_gap_mm=nominal_gap_mm,
            tolerance_plus_minus_mm=tolerance_plus_minus_mm,
            required_min_clearance_mm=required_min_clearance_mm,
        )
        return result.model_dump()

    @mcp.tool()
    def lookup_iso273_clearance(
        nominal_diameter_mm: float,
        series: Literal["fine", "medium", "coarse"] = "medium",
    ) -> dict:
        """Look up ISO 273 metric clearance hole diameter (mm) from DuckDB."""
        hole_mm = query_iso273_clearance(nominal_diameter_mm, series=series)
        return {
            "nominal_diameter_mm": nominal_diameter_mm,
            "series": series,
            "clearance_hole_mm": hole_mm,
        }

    @mcp.tool()
    def probe_cad_capabilities() -> dict[str, bool]:
        """Report which optional headless CAD packages are installed in the runtime."""
        return HeadlessBridge.available_kernels()

    return mcp


def main() -> None:
    """Run the sw-cad-ai MCP server over stdio."""
    server = create_server()
    server.run()


if __name__ == "__main__":
    main()
