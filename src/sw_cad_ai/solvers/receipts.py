"""JSON Calculation Receipt generator with mandatory PE verification banner."""

import hashlib
import json
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from pydantic import BaseModel

PE_DISCLAIMER_BANNER = "Decision Support Only — Requires Licensed PE Verification"


class CalculationReceipt(BaseModel):
    """Auditable provenance receipt for deterministic engineering calculations."""

    banner: str = PE_DISCLAIMER_BANNER
    receipt_id: str
    timestamp_utc: str
    solver_name: str
    units_system: str
    inputs: dict[str, Any]
    outputs: dict[str, Any]
    passed: bool
    sha256: str


def generate_calculation_receipt(
    solver_name: str,
    inputs: dict[str, Any],
    outputs: dict[str, Any],
    passed: bool,
    units_system: str = "SI_mm",
) -> CalculationReceipt:
    """Emit a deterministic SHA-256 stamped JSON calculation receipt."""
    receipt_id = str(uuid4())
    timestamp_utc = datetime.now(UTC).isoformat()
    canonical_body = json.dumps(
        {
            "banner": PE_DISCLAIMER_BANNER,
            "solver_name": solver_name,
            "units_system": units_system,
            "inputs": inputs,
            "outputs": outputs,
            "passed": passed,
        },
        sort_keys=True,
        default=str,
    )
    digest = hashlib.sha256(canonical_body.encode("utf-8")).hexdigest()

    return CalculationReceipt(
        banner=PE_DISCLAIMER_BANNER,
        receipt_id=receipt_id,
        timestamp_utc=timestamp_utc,
        solver_name=solver_name,
        units_system=units_system,
        inputs=inputs,
        outputs=outputs,
        passed=passed,
        sha256=digest,
    )
