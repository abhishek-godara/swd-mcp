"""Batch 5 (v1.5): catalog hygiene, uniqueness, and discovery parity tests."""

from __future__ import annotations

from sw_cad_ai.bridge.sw_catalog import (
    ALL_WORKBENCHES,
    SOLIDWORKS_ACTION_CATALOG,
    discover_solidworks_actions,
)


def test_catalog_names_are_unique_and_valid() -> None:
    names = [act.name for act in SOLIDWORKS_ACTION_CATALOG]
    assert len(names) == len(set(names)), "Duplicate action names in SOLIDWORKS_ACTION_CATALOG"
    assert len(names) >= 105
    for act in SOLIDWORKS_ACTION_CATALOG:
        assert act.workbench in ALL_WORKBENCHES
        assert act.summary.strip()
        assert act.units.strip()
        assert isinstance(act.params_schema, dict)


def test_every_catalog_action_is_discoverable_by_exact_name() -> None:
    for act in SOLIDWORKS_ACTION_CATALOG:
        res = discover_solidworks_actions(query=act.name, limit=5)
        assert res.matches, f"Action '{act.name}' returned no discovery matches"
        assert res.matches[0].name == act.name, f"Expected '{act.name}' first, got '{res.matches[0].name}'"
