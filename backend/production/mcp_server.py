"""Local, stdio-only MCP bridge to RayVidz project and asset services.

The server intentionally opens no listening socket. It reads and writes the same
SQLite database and media store as the local RayVidz application.
"""

from __future__ import annotations

import json
import mimetypes
import re
import shutil
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import select

from backend import main
from backend.production.storage import _atomic_json, project_production_dir


SERVER_NAME = "rayvidz-local"
SERVER_VERSION = "1.0.0"
PROTOCOL_VERSION = "2025-03-26"
ROOT = Path(__file__).resolve().parents[2]
MEMORY_FILES = {
    "agent_memory": ROOT / "AGENT_MEMORY.md",
    "production_log": ROOT / "PRODUCTION_LOG.md",
    "series_bible": ROOT / "SERIES_BIBLE.md",
    "agents": ROOT / "AGENTS.md",
}
EXTENSIONS = {
    "image": {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff", ".exr", ".hdr"},
    "video": {".mp4", ".mov", ".mkv", ".webm", ".avi"},
    "audio": {".mp3", ".wav", ".m4a", ".aac", ".flac", ".ogg"},
    "source": {
        ".blend", ".blend1", ".py", ".json", ".md", ".txt", ".zip", ".srt",
        ".obj", ".fbx", ".glb", ".gltf", ".usd", ".usda", ".usdc", ".stl",
        ".ply", ".abc", ".dae", ".mtl",
    },
}


def _schema(properties: dict[str, Any] | None = None, required: list[str] | None = None) -> dict[str, Any]:
    return {
        "type": "object", "properties": properties or {},
        "required": required or [], "additionalProperties": False,
    }


TOOLS = [
    {"name": "list_projects", "description": "List real RayVidz projects from the local SQLite database.", "inputSchema": _schema()},
    {"name": "create_project", "description": "Create a real project in the local RayVidz database. The project immediately appears in the studio UI.", "inputSchema": _schema({
        "name": {"type": "string", "minLength": 1, "maxLength": 120},
        "topic": {"type": "string", "maxLength": 4000},
        "aspect_ratio": {"type": "string", "enum": ["9:16", "16:9", "1:1"]},
    }, ["name"])},
    {"name": "get_project", "description": "Retrieve a project and its scenes, media, and job records.", "inputSchema": _schema({"project_id": {"type": "string", "minLength": 32, "maxLength": 32}}, ["project_id"])},
    {"name": "search_assets", "description": "Search RayVidz assets by filename, project, type, or deliverable tags.", "inputSchema": _schema({
        "query": {"type": "string", "maxLength": 200},
        "media_type": {"type": "string", "enum": ["image", "video", "audio", "source"]},
        "project_id": {"type": "string", "minLength": 32, "maxLength": 32},
    })},
    {"name": "submit_asset", "description": "Copy an image, video, audio file, or Blender/source file into a RayVidz project. Source files are stored but never executed. The input path must be inside this workspace or RayVidz data folder.", "inputSchema": _schema({
        "project_id": {"type": "string", "minLength": 32, "maxLength": 32},
        "path": {"type": "string", "minLength": 1, "maxLength": 1000},
    }, ["project_id", "path"])},
    {"name": "inspect_jobs", "description": "Inspect real RayVidz job status for a project.", "inputSchema": _schema({
        "project_id": {"type": "string", "minLength": 32, "maxLength": 32},
        "limit": {"type": "integer", "minimum": 1, "maximum": 100},
    })},
    {"name": "get_preview", "description": "Retrieve the latest completed render job or reviewable video deliverable and its RayVidz download URL.", "inputSchema": _schema({
        "project_id": {"type": "string", "minLength": 32, "maxLength": 32},
        "job_id": {"type": "string", "minLength": 32, "maxLength": 32},
    }, ["project_id"])},
    {"name": "list_deliverables", "description": "List the versioned deliverables registered to a RayVidz project.", "inputSchema": _schema({
        "project_id": {"type": "string", "minLength": 32, "maxLength": 32},
    }, ["project_id"])},
    {"name": "create_deliverable", "description": "Register an uploaded versioned production package in a project for review. Reuses RayVidz validation for asset ownership and media types; creating a ready_for_review package does not mark it approved.", "inputSchema": _schema({
        "project_id": {"type": "string", "minLength": 32, "maxLength": 32},
        "scene_id": {"type": "string", "maxLength": 32},
        "agent": {"type": "string", "minLength": 1, "maxLength": 120},
        "tool": {"type": "string", "minLength": 1, "maxLength": 120},
        "status": {"type": "string", "enum": ["draft", "ready_for_review", "revision_requested", "approved"]},
        "description": {"type": "string", "maxLength": 3000},
        "source_asset_ids": {"type": "array", "items": {"type": "string", "minLength": 32, "maxLength": 32}, "maxItems": 100},
        "output_asset_ids": {"type": "array", "items": {"type": "string", "minLength": 32, "maxLength": 32}, "maxItems": 100},
        "audio_asset_ids": {"type": "array", "items": {"type": "string", "minLength": 32, "maxLength": 32}, "maxItems": 100},
        "metadata": {"type": "object"},
    }, ["project_id", "agent", "tool"])},
    {"name": "enable_development_approvals", "description": "Enable temporary development-only creative approvals for the official Level 1 Noob Episode 1 project. This tool cannot enable approvals on any other project.", "inputSchema": _schema({
        "project_id": {"type": "string", "minLength": 32, "maxLength": 32},
        "reason": {"type": "string", "minLength": 8, "maxLength": 500},
    }, ["project_id", "reason"])},
    {"name": "record_development_approval", "description": "Record a development-agent selection against an exact uploaded asset version and evidence file. This is distinct from user approval.", "inputSchema": _schema({
        "project_id": {"type": "string", "minLength": 32, "maxLength": 32},
        "asset_id": {"type": "string", "minLength": 32, "maxLength": 32},
        "asset_version": {"type": "integer", "minimum": 1},
        "reason": {"type": "string", "minLength": 8, "maxLength": 500},
        "evidence_path": {"type": "string", "minLength": 1, "maxLength": 1000},
    }, ["project_id", "asset_id", "asset_version", "reason", "evidence_path"])},
    {"name": "register_shared_asset", "description": "Register an uploaded file as a versioned reusable RayVidz library asset with stable identity and explicit asset dependencies.", "inputSchema": _schema({
        "project_id": {"type": "string", "minLength": 32, "maxLength": 32},
        "asset_id": {"type": "string", "minLength": 32, "maxLength": 32},
        "stable_id": {"type": "string", "pattern": "^[a-z0-9][a-z0-9._-]{1,79}$"},
        "name": {"type": "string", "minLength": 1, "maxLength": 160},
        "kind": {"type": "string", "enum": ["character", "environment", "prop", "scene", "animation", "effect", "camera", "material", "texture", "audio", "clip", "recipe"]},
        "version": {"type": "integer", "minimum": 1},
        "dependencies": {"type": "array", "items": {"type": "string", "minLength": 32, "maxLength": 32}, "maxItems": 100},
        "preview_asset_id": {"type": "string", "minLength": 32, "maxLength": 32},
        "approval_state": {"type": "string", "enum": ["concept", "3d_model", "rigged_model", "animation_ready", "DEVELOPMENT_AUTO_APPROVED", "USER_APPROVED"]},
    }, ["project_id", "asset_id", "stable_id", "name", "kind", "version"])},
    {"name": "list_shared_assets", "description": "List versioned reusable assets from the central RayVidz library.", "inputSchema": _schema({
        "stable_id": {"type": "string", "maxLength": 80},
    })},
    {"name": "read_agent_memory", "description": "Read a verified RayVidz continuity or production memory document.", "inputSchema": _schema({
        "document": {"type": "string", "enum": list(MEMORY_FILES)},
    })},
]


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _library_path() -> Path:
    return main.DATA_DIR / "production" / "asset-library.json"


def _load_library() -> dict[str, Any]:
    path = _library_path()
    if not path.is_file():
        return {"schema_version": 1, "assets": []}
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or data.get("schema_version") != 1 or not isinstance(data.get("assets"), list):
        raise ValueError("RayVidz shared asset library has an unsupported format")
    return data


def _load_approval_state(project_id: str) -> dict[str, Any]:
    directory = project_production_dir(main.DATA_DIR, project_id)
    policy_path, approvals_path = directory / "approval-policy.json", directory / "approvals.json"
    policy = json.loads(policy_path.read_text(encoding="utf-8")) if policy_path.is_file() else {
        "project_id": project_id, "mode": "USER_APPROVAL_REQUIRED", "development_auto_approval_enabled": False,
    }
    approvals = json.loads(approvals_path.read_text(encoding="utf-8")) if approvals_path.is_file() else []
    return {"policy": policy, "approvals": approvals}


def _project_summary(project: Any) -> dict[str, Any]:
    with main.SessionLocal() as db:
        current = main.project_or_404(db, project.id)
        return main.project_json(current, include_children=True)


def _contained_path(value: str) -> Path:
    path = Path(value).expanduser().resolve(strict=True)
    roots = (ROOT.resolve(), main.DATA_DIR.resolve())
    if not any(path == root or root in path.parents for root in roots):
        raise ValueError("Asset path must stay inside the RayVidz workspace or configured data directory")
    if not path.is_file():
        raise ValueError("Asset path must point to a file")
    if path.stat().st_size <= 0 or path.stat().st_size > 300 * 1024 * 1024:
        raise ValueError("Asset size must be between 1 byte and 300 MiB")
    return path


def _asset_json(asset: Any) -> dict[str, Any]:
    with main.SessionLocal() as db:
        return main.asset_json(db.get(main.Asset, asset.id))


def _call_tool(name: str, args: dict[str, Any]) -> Any:
    if name == "list_projects":
        with main.SessionLocal() as db:
            projects = db.scalars(select(main.Project).order_by(main.Project.updated_at.desc()).limit(500)).all()
            return [main.project_json(project, include_children=False) for project in projects]

    if name == "create_project":
        project = main.Project(
            name=args["name"].strip(), topic=args.get("topic", ""),
            aspect_ratio=args.get("aspect_ratio", "9:16"), transition="cut",
        )
        with main.SessionLocal() as db:
            db.add(project)
            db.commit()
            db.refresh(project)
            result = main.project_json(project, include_children=True)
        return result

    if name == "get_project":
        with main.SessionLocal() as db:
            result = main.project_json(main.project_or_404(db, args["project_id"]), include_children=True)
        result["approval_state"] = _load_approval_state(args["project_id"])
        return result

    if name == "search_assets":
        return main.hub_asset_library(
            q=args.get("query", ""), media_type=args.get("media_type"),
            project_id=args.get("project_id"),
        )

    if name == "submit_asset":
        project_id = args["project_id"]
        source = _contained_path(args["path"])
        suffix = source.suffix.lower()
        media_type = next((kind for kind, extensions in EXTENSIONS.items() if suffix in extensions), None)
        if media_type is None:
            raise ValueError("Unsupported file extension; use a supported media or production-source format")
        with main.SessionLocal() as db:
            project = main.project_or_404(db, project_id)
            stored_name = f"media/{uuid.uuid4().hex}{suffix}"
            destination = (main.DATA_DIR / stored_name).resolve()
            if main.DATA_DIR.resolve() not in destination.parents:
                raise ValueError("Resolved asset destination escaped the RayVidz data directory")
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, destination)
            asset = main.Asset(
                project_id=project_id, original_name=source.name[:255], stored_name=stored_name,
                media_type=media_type, mime_type=mimetypes.guess_type(source.name)[0] or "application/octet-stream",
                size_bytes=destination.stat().st_size,
            )
            project.updated_at = main.utcnow()
            db.add(asset)
            db.commit()
            db.refresh(asset)
            result = main.asset_json(asset)
        return result

    if name == "inspect_jobs":
        limit = min(100, max(1, int(args.get("limit", 30))))
        with main.SessionLocal() as db:
            query = select(main.Job).order_by(main.Job.created_at.desc()).limit(limit)
            if args.get("project_id"):
                main.project_or_404(db, args["project_id"])
                query = select(main.Job).where(main.Job.project_id == args["project_id"]).order_by(main.Job.created_at.desc()).limit(limit)
            return [main.job_json(job) for job in db.scalars(query).all()]

    if name == "get_preview":
        project_id = args["project_id"]
        with main.SessionLocal() as db:
            main.project_or_404(db, project_id)
            query = select(main.Job).where(
                main.Job.project_id == project_id, main.Job.status == "completed",
                main.Job.output_name.is_not(None), main.Job.kind.in_(("production_render", "video_export", "lyrics_video")),
            ).order_by(main.Job.created_at.desc())
            if args.get("job_id"):
                query = select(main.Job).where(
                    main.Job.project_id == project_id, main.Job.id == args["job_id"],
                    main.Job.status == "completed", main.Job.output_name.is_not(None),
                )
            job = db.scalars(query.limit(1)).first()
            if job:
                output = (main.EXPORT_DIR / job.output_name).resolve()
                if not output.is_file() or main.EXPORT_DIR.resolve() not in output.parents:
                    return {"found": False, "message": "The job output file is missing."}
                return {
                    "found": True, "job_id": job.id, "status": job.status,
                    "path": str(output), "download_url": f"/api/jobs/{job.id}/download",
                    "bytes": output.stat().st_size,
                }
            if not args.get("job_id"):
                deliverables = db.scalars(select(main.Deliverable).where(
                    main.Deliverable.project_id == project_id,
                    main.Deliverable.status.in_(("ready_for_review", "approved", "revision_requested")),
                ).order_by(main.Deliverable.created_at.desc(), main.Deliverable.version.desc()).limit(20)).all()
                for deliverable in deliverables:
                    for asset_id in json.loads(deliverable.output_asset_ids_json):
                        asset = main.project_asset_access(db, project_id, asset_id)
                        if not asset or asset.media_type != "video":
                            continue
                        output = (main.DATA_DIR / asset.stored_name).resolve()
                        if main.DATA_DIR.resolve() not in output.parents or not output.is_file():
                            continue
                        return {
                            "found": True, "deliverable_id": deliverable.id,
                            "version": deliverable.version, "status": deliverable.status,
                            "asset_id": asset.id, "path": str(output),
                            "download_url": f"/api/assets/{asset.id}/file",
                            "bytes": output.stat().st_size,
                        }
            return {"found": False, "message": "No completed video output or reviewable video deliverable was found for this project."}

    if name == "list_deliverables":
        return main.list_project_deliverables(args["project_id"])

    if name == "create_deliverable":
        project_id = args["project_id"]
        payload = {key: value for key, value in args.items() if key != "project_id"}
        return main.create_project_deliverable(project_id, main.DeliverableCreate(**payload))

    if name == "enable_development_approvals":
        project_id = args["project_id"]
        with main.SessionLocal() as db:
            project = main.project_or_404(db, project_id)
            expected = "THE LEVEL 1 NOOB — EPISODE 1: THE IMPOSSIBLE DUNGEON"
            if project.name.strip().casefold() != expected.casefold():
                raise ValueError("Development auto-approval is restricted to the official Episode 1 project")
        directory = project_production_dir(main.DATA_DIR, project_id)
        state = _load_approval_state(project_id)
        policy = {
            "project_id": project_id, "mode": "DEVELOPMENT_AUTO_APPROVAL",
            "development_auto_approval_enabled": True, "scope": "single_project",
            "actor": "DEVELOPMENT_AGENT", "enabled_at": _now_iso(), "reason": args["reason"],
            "forbidden_uses": ["delete_project_data", "credential_changes", "public_deployment", "paid_api_usage", "execute_uploaded_code", "irreversible_migrations"],
        }
        _atomic_json(directory / "approval-policy.json", policy)
        return {"policy": policy, "prior_approval_count": len(state["approvals"])}

    if name == "record_development_approval":
        project_id, asset_id = args["project_id"], args["asset_id"]
        state = _load_approval_state(project_id)
        if not state["policy"].get("development_auto_approval_enabled"):
            raise ValueError("Project-scoped development auto-approval has not been enabled")
        evidence = _contained_path(args["evidence_path"])
        with main.SessionLocal() as db:
            main.project_or_404(db, project_id)
            asset = main.project_asset_access(db, project_id, asset_id)
            if asset is None:
                raise ValueError("Approved asset must be uploaded to or referenced by this project")
        version = int(args["asset_version"])
        approval = {
            "asset_id": asset_id, "asset_version": version,
            "state": "DEVELOPMENT_AUTO_APPROVED", "actor": "DEVELOPMENT_AGENT",
            "approved_at": _now_iso(), "reason": args["reason"],
            "evidence_reference": str(evidence.relative_to(ROOT.resolve())) if ROOT.resolve() in evidence.parents else str(evidence),
            "user_approved": False,
        }
        approvals_path = project_production_dir(main.DATA_DIR, project_id) / "approvals.json"
        approvals = state["approvals"]
        if any(item.get("asset_id") == asset_id and item.get("asset_version") == version for item in approvals):
            raise ValueError("This exact asset version already has an approval record")
        approvals.append(approval)
        _atomic_json(approvals_path, approvals)
        return approval

    if name == "register_shared_asset":
        project_id, asset_id = args["project_id"], args["asset_id"]
        stable_id = args["stable_id"]
        if not re.fullmatch(r"[a-z0-9][a-z0-9._-]{1,79}", stable_id):
            raise ValueError("Shared asset ID must use lowercase letters, digits, periods, underscores, or hyphens")
        with main.SessionLocal() as db:
            main.project_or_404(db, project_id)
            primary = db.get(main.Asset, asset_id)
            if not primary or primary.project_id != project_id:
                raise ValueError("The library asset must be owned by the specified project")
            related_ids = list(dict.fromkeys(args.get("dependencies", [])))
            preview_asset_id = args.get("preview_asset_id")
            related_ids_to_validate = [*related_ids, *([preview_asset_id] if preview_asset_id else [])]
            for related_id in related_ids_to_validate:
                if main.project_asset_access(db, project_id, related_id) is None:
                    raise ValueError(f"Dependency or preview asset {related_id!r} is not linked to the project")
        library = _load_library()
        current_versions = [item for item in library["assets"] if item.get("stable_id") == stable_id]
        version = int(args["version"])
        expected_version = max((int(item.get("version", 0)) for item in current_versions), default=0) + 1
        if version != expected_version:
            raise ValueError(f"Next version for {stable_id!r} must be {expected_version}")
        approval_state = args.get("approval_state", "3d_model")
        if approval_state == "DEVELOPMENT_AUTO_APPROVED":
            approvals = _load_approval_state(project_id)["approvals"]
            if not any(item.get("asset_id") == asset_id and item.get("asset_version") == version and item.get("state") == approval_state for item in approvals):
                raise ValueError("Development-approved library entries require a matching exact-version approval record")
        if approval_state == "USER_APPROVED":
            raise ValueError("MCP cannot record user approval; a user must change review status in RayVidz")
        entry = {
            "stable_id": stable_id, "asset_id": asset_id, "project_id": project_id,
            "name": args["name"], "kind": args["kind"], "version": version,
            "approval_state": approval_state, "dependencies": related_ids,
            "preview_asset_id": preview_asset_id,
            "created_at": _now_iso(),
        }
        library["assets"].append(entry)
        library["updated_at"] = _now_iso()
        _atomic_json(_library_path(), library)
        return entry

    if name == "list_shared_assets":
        library = _load_library()
        stable_id = args.get("stable_id")
        items = library["assets"] if not stable_id else [item for item in library["assets"] if item.get("stable_id") == stable_id]
        return {"schema_version": library["schema_version"], "assets": items}

    if name == "read_agent_memory":
        key = args.get("document")
        if key:
            path = MEMORY_FILES[key]
            if not path.is_file():
                return {"document": key, "available": False, "content": ""}
            return {"document": key, "available": True, "content": path.read_text(encoding="utf-8")}
        return {
            key: path.read_text(encoding="utf-8") if path.is_file() else ""
            for key, path in MEMORY_FILES.items()
        }

    raise ValueError(f"Unknown RayVidz tool: {name}")


def _response(request_id: Any, result: Any) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": request_id, "result": result}


def _error(request_id: Any, code: int, message: str) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}}


def _dispatch(message: dict[str, Any]) -> dict[str, Any] | None:
    method = message.get("method")
    params = message.get("params") or {}
    request_id = message.get("id")
    if method == "notifications/initialized" or (isinstance(method, str) and method.startswith("notifications/")):
        return None
    if method == "initialize":
        return _response(request_id, {
            "protocolVersion": PROTOCOL_VERSION,
            "capabilities": {"tools": {"listChanged": False}, "resources": {"subscribe": False, "listChanged": False}},
            "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
            "instructions": "RayVidz local tools use the existing project database and file store. Uploads are stored as opaque assets; source code is never executed by the server.",
        })
    if method == "ping":
        return _response(request_id, {})
    if method == "tools/list":
        return _response(request_id, {"tools": TOOLS})
    if method == "tools/call":
        try:
            result = _call_tool(params.get("name", ""), params.get("arguments") or {})
            return _response(request_id, {
                "content": [{"type": "text", "text": json.dumps(result, ensure_ascii=False, default=str)}],
                "structuredContent": result,
                "isError": False,
            })
        except Exception as exc:
            return _response(request_id, {
                "content": [{"type": "text", "text": f"{type(exc).__name__}: {exc}"}],
                "isError": True,
            })
    if method == "resources/list":
        resources = [
            {"uri": f"rayvidz://memory/{name}", "name": name.replace("_", " ").title(), "mimeType": "text/markdown"}
            for name in MEMORY_FILES
        ]
        return _response(request_id, {"resources": resources})
    if method == "resources/read":
        uri = str(params.get("uri", ""))
        prefix = "rayvidz://memory/"
        key = uri[len(prefix):] if uri.startswith(prefix) else ""
        if key not in MEMORY_FILES:
            return _error(request_id, -32602, "Unknown RayVidz memory resource")
        path = MEMORY_FILES[key]
        contents = path.read_text(encoding="utf-8") if path.is_file() else ""
        return _response(request_id, {"contents": [{"uri": uri, "mimeType": "text/markdown", "text": contents}]})
    if method == "prompts/list":
        return _response(request_id, {"prompts": []})
    if method == "notifications/cancelled":
        return None
    if request_id is None:
        return None
    return _error(request_id, -32601, f"Method not found: {method}")


def main_loop() -> None:
    for line in sys.stdin.buffer:
        try:
            request = json.loads(line.decode("utf-8"))
            response = _dispatch(request)
        except Exception as exc:
            print(f"RayVidz MCP request failed: {type(exc).__name__}: {exc}", file=sys.stderr, flush=True)
            response = _error(None, -32700, "Parse or dispatch error")
        if response is not None:
            sys.stdout.write(json.dumps(response, ensure_ascii=False, separators=(",", ":")) + "\n")
            sys.stdout.flush()


if __name__ == "__main__":
    main_loop()
