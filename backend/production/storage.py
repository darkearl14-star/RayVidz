from __future__ import annotations

import json
import os
import re
import tempfile
from pathlib import Path
from typing import Any

from .schema import CharacterDefinition, ProductionManifest
from .migrations import migrate_manifest


PROJECT_ID_PATTERN = re.compile(r"^[a-fA-F0-9]{32}$")


def project_production_dir(data_dir: Path, project_id: str) -> Path:
    if not PROJECT_ID_PATTERN.fullmatch(project_id):
        raise ValueError("Invalid project identifier")
    root = (data_dir / "production" / "projects").resolve()
    destination = (root / project_id.lower()).resolve()
    if root not in destination.parents:
        raise ValueError("Production data path escaped its project directory")
    destination.mkdir(parents=True, exist_ok=True)
    return destination


def _atomic_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=f".{path.stem}-", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as stream:
            json.dump(value, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    except Exception:
        Path(temporary).unlink(missing_ok=True)
        raise


def save_script_snapshot(
    data_dir: Path, project_id: str, script_id: str, version: int, *,
    brief: dict[str, Any], script: dict[str, Any], status: str,
) -> Path:
    if not re.fullmatch(r"[a-fA-F0-9]{32}", script_id):
        raise ValueError("Invalid creative script identifier")
    if version < 1 or status not in {"draft", "approved"}:
        raise ValueError("Invalid creative script version or state")
    directory = project_production_dir(data_dir, project_id) / "scripts" / script_id
    snapshot = {
        "script_id": script_id, "project_id": project_id, "version": version, "status": status,
        "schema_version": "2.1.0", "brief": brief, "script": script,
    }
    version_path = directory / "versions" / f"v{version:04d}.json"
    _atomic_json(version_path, snapshot)
    _atomic_json(directory / "current.json", snapshot)
    if status == "approved":
        _atomic_json(directory / "approved.json", snapshot)
    return version_path


def save_manifest(data_dir: Path, manifest: ProductionManifest) -> Path:
    directory = project_production_dir(data_dir, manifest.project_id)
    path = directory / "manifest.json"
    _atomic_json(path, manifest.model_dump(mode="json"))
    return path


def load_manifest(data_dir: Path, project_id: str) -> ProductionManifest | None:
    path = project_production_dir(data_dir, project_id) / "manifest.json"
    if not path.is_file():
        return None
    with path.open("r", encoding="utf-8") as stream:
        payload = json.load(stream)
    migrated = migrate_manifest(payload)
    manifest = ProductionManifest.model_validate(migrated)
    if payload.get("schema_version") != manifest.schema_version:
        _atomic_json(path, manifest.model_dump(mode="json"))
    return manifest


def load_registry(data_dir: Path, project_id: str) -> dict[str, Any]:
    path = project_production_dir(data_dir, project_id) / "registry.json"
    if not path.is_file():
        return {"characters": [], "assets": [], "version": 1}
    with path.open("r", encoding="utf-8") as stream:
        registry = json.load(stream)
    if not isinstance(registry, dict) or registry.get("version") != 1:
        raise ValueError("Unsupported registry version")
    registry.setdefault("characters", [])
    registry.setdefault("assets", [])
    return registry


def save_registry(data_dir: Path, project_id: str, registry: dict[str, Any]) -> Path:
    path = project_production_dir(data_dir, project_id) / "registry.json"
    _atomic_json(path, registry)
    return path


def register_character(data_dir: Path, project_id: str, character: CharacterDefinition) -> dict[str, Any]:
    registry = load_registry(data_dir, project_id)
    characters = {item["id"]: item for item in registry["characters"]}
    incoming = character.model_dump(mode="json")
    previous = characters.get(character.id)
    history = list(previous.get("history", [])) if previous else []
    if previous:
        snapshot = {key: value for key, value in previous.items() if key != "history"}
        history.append({"version": previous.get("version", 1), "snapshot": snapshot})
        incoming["version"] = int(previous.get("version", 1)) + 1
    else:
        incoming["version"] = 1
    incoming["history"] = history[-25:]
    characters[character.id] = incoming
    registry["characters"] = list(characters.values())
    save_registry(data_dir, project_id, registry)
    return incoming


def register_asset(data_dir: Path, project_id: str, asset: dict[str, Any]) -> dict[str, Any]:
    registry = load_registry(data_dir, project_id)
    assets = {item["id"]: item for item in registry["assets"]}
    assets[asset["id"]] = asset
    registry["assets"] = list(assets.values())
    save_registry(data_dir, project_id, registry)
    return asset
