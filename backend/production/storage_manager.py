from __future__ import annotations

import hashlib
import json
import os
import re
from collections import defaultdict
from pathlib import Path
from typing import Any

from sqlalchemy import select


TERMINAL_JOB_STATES = {"completed", "failed", "cancelled"}


def _safe_files(root: Path):
    """Walk a data root without following directory or file symlinks."""
    for current, directories, filenames in os.walk(root, topdown=True, followlinks=False):
        base = Path(current)
        directories[:] = [name for name in directories if not (base / name).is_symlink()]
        for filename in filenames:
            path = base / filename
            try:
                if path.is_symlink() or not path.is_file():
                    continue
                resolved = path.resolve(strict=True)
                if root not in resolved.parents:
                    continue
                yield path, resolved.stat().st_size
            except OSError:
                continue


def _category(parts: tuple[str, ...]) -> str:
    if not parts:
        return "Application files"
    top = parts[0].casefold()
    if top == "production":
        if len(parts) > 1 and parts[1] == "projects":
            section = parts[3].casefold() if len(parts) > 3 else "metadata"
            if any(part.casefold() in {"cache", "caches", "preview-cache", "simulation-cache"} for part in parts[4:]):
                return "Simulation and preview caches"
            return {
                "renders": "Render frames",
                "source": "Blender sources",
                "generated": "Generated audio and intermediates",
                "reports": "Production reports",
                "jobs": "Job metadata",
                "assets": "Project assets",
                "scripts": "Agent and production scripts",
                "storyboards": "Legacy storyboards",
                "captions": "Caption files",
            }.get(section, "Production metadata")
        return "Production support data"
    return {
        "media": "Uploaded project assets",
        "exports": "Final exports",
        "temp": "Temporary workspaces",
        "models": "Local model files",
        "creative": "Creative resources",
    }.get(top, "Application files")


def analyze_storage(main: Any) -> dict[str, Any]:
    """Read-only inventory and cleanup dry run. No file mutation is performed."""
    root = main.DATA_DIR.resolve()
    with main.SessionLocal() as db:
        projects = {p.id: p.name for p in db.scalars(select(main.Project))}
        assets = list(db.scalars(select(main.Asset)))
        jobs = list(db.scalars(select(main.Job)))
        deliverables = list(db.scalars(select(main.Deliverable)))

    jobs_by_id = {job.id: job for job in jobs}
    assets_by_path = {Path(asset.stored_name).as_posix(): asset for asset in assets}
    referenced_output_paths = {
        Path(job.output_name).as_posix()
        for job in jobs if job.output_name
    }
    referenced_asset_ids = {
        asset_id
        for item in deliverables
        for encoded in (item.source_asset_ids_json, item.output_asset_ids_json, item.audio_asset_ids_json)
        for asset_id in json.loads(encoded)
    }
    referenced_asset_paths = {
        Path(asset.stored_name).as_posix()
        for asset in assets if asset.id in referenced_asset_ids
    }

    categories: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    project_sizes: dict[str, dict[str, int]] = defaultdict(lambda: {"bytes": 0, "file_count": 0})
    job_sizes: dict[str, dict[str, int]] = defaultdict(lambda: {"bytes": 0, "file_count": 0})
    file_index: dict[str, tuple[Path, int]] = {}
    job_ids = set(jobs_by_id)
    jobs_by_output_name = {job.output_name: job for job in jobs if job.output_name}
    for path, size in _safe_files(root):
        relative = path.relative_to(root).as_posix()
        file_index[relative] = (path, size)
        parts = tuple(Path(relative).parts)
        category = _category(parts)
        categories[category][0] += size
        categories[category][1] += 1
        project_id = None
        if len(parts) >= 3 and parts[0] == "production" and parts[1] == "projects":
            project_id = parts[2]
        elif relative in assets_by_path:
            project_id = assets_by_path[relative].project_id
        elif parts and parts[0] == "temp" and len(parts) > 1:
            temp_job = jobs_by_id.get(parts[1])
            project_id = temp_job.project_id if temp_job else None
        elif len(parts) > 1 and parts[0] == "exports":
            owner = next((j.project_id for j in jobs if j.output_name == parts[-1]), None)
            project_id = owner
        if project_id:
            project_sizes[project_id]["bytes"] += size
            project_sizes[project_id]["file_count"] += 1
        job_id = None
        if parts and parts[0] == "temp" and len(parts) > 1 and parts[1] in job_ids:
            job_id = parts[1]
        elif len(parts) > 5 and parts[:2] == ("production", "projects"):
            job_id = next((part for part in parts[4:] if part in job_ids), None)
        elif len(parts) > 1 and parts[0] == "exports":
            matched_job = jobs_by_output_name.get(parts[-1])
            job_id = matched_job.id if matched_job else None
        if job_id:
            job_sizes[job_id]["bytes"] += size
            job_sizes[job_id]["file_count"] += 1

    candidate_groups: dict[tuple[str, str, str, str], dict[str, Any]] = {}

    def add_candidate(job: Any, path: Path, size: int, reason: str) -> None:
        relative = path.relative_to(root).as_posix()
        if relative in referenced_asset_paths or relative in referenced_output_paths:
            return
        key = (job.id, job.project_id, job.status, reason)
        group = candidate_groups.setdefault(key, {
            "job_id": job.id, "project_id": job.project_id,
            "project_name": projects.get(job.project_id, "Unknown project"),
            "job_status": job.status, "reason": reason, "files": [],
            "bytes": 0, "file_count": 0,
        })
        group["files"].append({"path": relative, "bytes": size})
        group["bytes"] += size
        group["file_count"] += 1

    for relative, (path, size) in file_index.items():
        parts = tuple(Path(relative).parts)
        if len(parts) >= 6 and parts[0] == "production" and parts[1] == "projects" and parts[3:5] == ("renders", "blender"):
            job_id = parts[5]
            job = jobs_by_id.get(job_id)
            if (
                job and job.kind == "production_render"
                and job.status in {"failed", "cancelled"}
                and len(parts) == 7 and re.fullmatch(r"frame_\d+\.png", parts[6], re.IGNORECASE)
                and job.project_id == parts[2]
            ):
                add_candidate(job, path, size, "Frame output from a failed or cancelled render")
        elif len(parts) >= 3 and parts[0] == "temp":
            job_id = parts[1]
            job = jobs_by_id.get(job_id)
            if job and job.status in TERMINAL_JOB_STATES and job.project_id:
                add_candidate(job, path, size, "Temporary files in a completed, failed, or cancelled job workspace")

    duplicate_bins: dict[tuple[int, str], list[tuple[str, tuple[int, int]]]] = defaultdict(list)
    for asset in assets:
        relative = Path(asset.stored_name).as_posix()
        entry = file_index.get(relative)
        if not entry:
            continue
        path, size = entry
        digest = hashlib.sha256()
        try:
            file_stat = path.stat()
            with path.open("rb") as stream:
                for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                    digest.update(chunk)
        except OSError:
            continue
        duplicate_bins[(size, digest.hexdigest())].append((relative, (file_stat.st_dev, file_stat.st_ino)))
    duplicates = [
        {
            "paths": [path for path, _file_id in matches],
            "bytes_each": size,
            "possible_duplicate_bytes": size * max(0, len({file_id for _path, file_id in matches}) - 1),
        }
        for (size, _digest), matches in duplicate_bins.items() if len(matches) > 1
    ]

    candidate_list = []
    for group in candidate_groups.values():
        group["files"].sort(key=lambda item: item["path"].casefold())
        candidate_list.append(group)
    candidate_list.sort(key=lambda item: item["bytes"], reverse=True)
    category_list = [
        {"name": name, "bytes": values[0], "file_count": values[1]}
        for name, values in sorted(categories.items(), key=lambda item: item[1][0], reverse=True)
    ]
    project_list = [
        {"id": project_id, "name": projects.get(project_id, "Unknown project"), **values}
        for project_id, values in sorted(project_sizes.items(), key=lambda item: item[1]["bytes"], reverse=True)
    ]
    job_list = [
        {
            "id": job.id, "project_id": job.project_id,
            "project_name": projects.get(job.project_id, "Unknown project"),
            "kind": job.kind, "status": job.status,
            "name": job.output_name or job.kind, **job_sizes[job.id],
        }
        for job in jobs
    ]
    job_list.sort(key=lambda item: item["bytes"], reverse=True)
    return {
        "read_only": True,
        "total_bytes": sum(values[0] for values in categories.values()),
        "file_count": sum(values[1] for values in categories.values()),
        "categories": category_list,
        "projects": project_list,
        "jobs": job_list,
        "cleanup_candidates": candidate_list,
        "candidate_bytes": sum(group["bytes"] for group in candidate_list),
        "duplicate_assets": duplicates,
        "duplicate_asset_bytes": sum(group["possible_duplicate_bytes"] for group in duplicates),
    }
