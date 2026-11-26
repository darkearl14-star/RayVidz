from __future__ import annotations

from copy import deepcopy
from typing import Any

from .schema import SCHEMA_VERSION


def _migrate_0_0_to_1_0(payload: dict[str, Any]) -> dict[str, Any]:
    """Upgrade the first unversioned development draft to the production schema."""
    result = deepcopy(payload)
    aliases = {
        "projectId": "project_id", "visualStyle": "visual_style", "workflow": "workflow_id",
    }
    for old_name, current_name in aliases.items():
        if old_name in result and current_name not in result:
            result[current_name] = result.pop(old_name)
    result["schema_version"] = SCHEMA_VERSION
    return result


MIGRATIONS: dict[str, tuple[str, Any]] = {
    "0.0.0": (SCHEMA_VERSION, _migrate_0_0_to_1_0),
}


def migrate_manifest(payload: dict[str, Any], *, target_version: str = SCHEMA_VERSION) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise ValueError("Production manifest must be a JSON object")
    result = deepcopy(payload)
    version = str(result.get("schema_version", "0.0.0"))
    visited: set[str] = set()
    while version != target_version:
        if version in visited:
            raise ValueError(f"Production manifest migration loop at version {version}")
        visited.add(version)
        migration = MIGRATIONS.get(version)
        if migration is None:
            raise ValueError(f"No production manifest migration exists from schema version {version}")
        next_version, upgrade = migration
        result = upgrade(result)
        version = next_version
    result["schema_version"] = target_version
    return result
