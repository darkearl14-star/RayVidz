from __future__ import annotations

import json
import mimetypes
import re
import uuid
from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field

from .backends import comfyui
from .audio import generate_timeline_audio, speech_capabilities, speech_voices, synthesize_speech
from .creative import (
    ENVIRONMENT_TEMPLATES, SUPPORTED_ACTIONS, IdeaBrief, StructuredScript, captions_from_script, compile_storyboard,
    estimate_script_duration_seconds,
    generate_script, normalize_script, revise_script,
)
from .director import DirectorUnavailable, analyze_script
from .hardware import PROFILE_NAMES, detect_capabilities, set_profile_override
from .schema import AnimationInstruction, AnimationKeyframe, CharacterDefinition, ProductionManifest, SceneDefinition, SceneObject
from .storage import _atomic_json, load_manifest, load_registry, project_production_dir, register_asset, register_character, save_manifest, save_script_snapshot
from .narration import (
    align_word_timings, export_narrated_video, generate_narration_timeline,
    mix_audio_tracks, validate_audio_mix, voice_catalog, write_srt,
)
from .preview import PREVIEW_MAX_SECONDS, make_preview_manifest
from .workflows import list_workflows, select_workflow


router = APIRouter(prefix="/api")


def _main():
    from backend import main
    return main


class APIRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, str_strip_whitespace=True)


class WorkflowSelectionRequest(APIRequest):
    workflow_id: str | None = Field(default=None, max_length=80)
    genre: str | None = Field(default=None, max_length=80)


class AgentProjectCreateRequest(APIRequest):
    name: str = Field(default="Untitled project", max_length=120)
    topic: str = Field(default="", max_length=4000)
    aspect_ratio: str = "16:9"


class AgentStoryboardRequest(APIRequest):
    model: str | None = Field(default=None, max_length=120)
    scene_count: int = Field(default=5, ge=2, le=12)


class AgentSceneRequest(APIRequest):
    scene: SceneDefinition
    workflow_id: str | None = Field(default=None, max_length=80)
    genre: str | None = Field(default=None, max_length=80)
    visual_style: str | None = Field(default=None, max_length=500)


class HardwareProfileRequest(APIRequest):
    profile: str | None = None


class ScriptAnalysisRequest(APIRequest):
    script: str | None = Field(default=None, max_length=30000)
    genre: str | None = Field(default=None, max_length=80)
    duration: float | None = Field(default=None, gt=0, le=3600)
    model: str | None = Field(default=None, max_length=120)
    scene_count: int | None = Field(default=None, ge=1, le=100)


class AssetRegistrationRequest(APIRequest):
    asset_id: str = Field(min_length=1, max_length=64)
    role: str = Field(default="source", max_length=80)
    approved: bool = False


class ObjectCreateRequest(APIRequest):
    scene_id: str = Field(min_length=1, max_length=80)
    object: SceneObject


class AnimationCreateRequest(APIRequest):
    scene_id: str = Field(min_length=1, max_length=80)
    shot_id: str = Field(min_length=1, max_length=80)
    animation: AnimationInstruction


class KeyframesCreateRequest(APIRequest):
    scene_id: str = Field(min_length=1, max_length=80)
    shot_id: str = Field(min_length=1, max_length=80)
    keyframes: list[AnimationKeyframe] = Field(min_length=1, max_length=10000)


class ImageGenerationRequest(APIRequest):
    prompt: str = Field(min_length=1, max_length=4000)
    negative_prompt: str = Field(default="", max_length=4000)
    model: str = Field(min_length=1, max_length=255)
    seed: int = Field(default=0, ge=0, le=2**64 - 1)
    width: int = Field(default=768, ge=256, le=2048)
    height: int = Field(default=768, ge=256, le=2048)
    steps: int = Field(default=20, ge=1, le=60)
    cfg: float = Field(default=6.5, ge=0, le=20)
    reference_asset_id: str | None = Field(default=None, max_length=64)
    denoise: float = Field(default=0.62, ge=0.05, le=1.0)
    supersedes_asset_id: str | None = Field(default=None, max_length=64)


class IdeaScriptGenerateRequest(APIRequest):
    brief: IdeaBrief
    script: dict[str, Any] | None = None


class IdeaScriptReviseRequest(APIRequest):
    instructions: str = Field(min_length=2, max_length=1200)
    script: dict[str, Any] | None = None
    mode: str = Field(default="ai", pattern=r"^(ai|direct)$")


class IdeaScriptApproveRequest(APIRequest):
    script: dict[str, Any] | None = None


class ProductionRenderRequest(APIRequest):
    mode: Literal["final", "preview"] = "final"
    preview_seconds: int = Field(default=3, ge=1, le=PREVIEW_MAX_SECONDS)


class SpeechSynthesisRequest(APIRequest):
    text: str = Field(min_length=1, max_length=3000)
    engine: str = Field(default="auto", pattern=r"^(auto|piper|kokoro)$")
    voice: str | None = Field(default=None, max_length=120)
    speed: float = Field(default=1.0, ge=0.75, le=1.25)


class NarrationSegmentInput(APIRequest):
    id: str | None = Field(default=None, max_length=80)
    scene_id: str = Field(min_length=1, max_length=80)
    text: str = Field(min_length=1, max_length=3000)
    start_time: float = Field(ge=0, le=86400)
    target_duration: float = Field(gt=0, le=120)
    voice_id: str | None = Field(default=None, max_length=120)
    speed: float | None = Field(default=None, ge=0.75, le=1.25)
    pause_after: float = Field(default=0.12, ge=0, le=3)
    volume: float = Field(default=1.0, ge=0, le=2)
    delivery: str | None = Field(default=None, max_length=240)
    caption_position: str = Field(default="bottom", pattern=r"^(top|center|lower_third|bottom)$")


class NarrationGenerateRequest(APIRequest):
    segments: list[NarrationSegmentInput] = Field(min_length=1, max_length=200)
    engine: str = Field(default="auto", pattern=r"^(auto|piper|kokoro)$")
    voice_id: str | None = Field(default=None, max_length=120)
    speed: float = Field(default=1.0, ge=0.75, le=1.25)
    fps: int = Field(default=30, ge=1, le=120)


class VoiceSettingsRequest(APIRequest):
    engine: str = Field(default="auto", pattern=r"^(auto|piper|kokoro)$")
    voice_id: str | None = Field(default=None, max_length=120)
    speed: float = Field(default=1.0, ge=0.75, le=1.25)
    volume: float = Field(default=1.0, ge=0, le=2)


class VoicePreviewRequest(APIRequest):
    text: str = Field(default="This is a local RAYVIDZ voice preview.", min_length=1, max_length=1000)
    engine: str = Field(default="auto", pattern=r"^(auto|piper|kokoro)$")
    voice_id: str | None = Field(default=None, max_length=120)
    speed: float = Field(default=1.0, ge=0.75, le=1.25)


class NarrationTrackInput(APIRequest):
    name: str = Field(min_length=1, max_length=120)
    type: str = Field(default="audio", pattern=r"^(narration|music|sfx|existing_video_audio|audio)$")
    asset_id: str | None = Field(default=None, max_length=64)
    generated_path: str | None = Field(default=None, max_length=500)
    start_seconds: float = Field(default=0, ge=0, le=86400)
    volume: float = Field(default=1.0, ge=0, le=2)
    gain_db: float = Field(default=0.0, ge=-60, le=12)
    fade_in: float = Field(default=0.0, ge=0, le=30)
    fade_out: float = Field(default=0.0, ge=0, le=30)
    duck_during_narration: bool = False


class NarrationMixRequest(APIRequest):
    tracks: list[NarrationTrackInput] = Field(min_length=1, max_length=32)
    duration_seconds: float = Field(gt=0, le=3600)
    duck_windows: list[tuple[float, float]] = Field(default_factory=list, max_length=500)
    duck_db: float = Field(default=-9.0, ge=-30, le=0)


class NarrationValidateRequest(APIRequest):
    generated_path: str = Field(min_length=1, max_length=500)
    expected_duration: float = Field(gt=0, le=3600)
    timeline_path: str | None = Field(default=None, max_length=500)


class NarrationStyleRequest(APIRequest):
    preset: str = Field(default="gaming", pattern=r"^(gaming|documentary|shorts)$")
    font_size: int | None = Field(default=None, ge=16, le=240)
    position: str | None = Field(default=None, pattern=r"^(top|center|lower_third|bottom)$")
    preserve_positions: bool = True


class NarratedExportRequest(APIRequest):
    source_asset_id: str | None = Field(default=None, max_length=64)
    source_path: str | None = Field(default=None, max_length=500)
    timeline_path: str | None = Field(default=None, max_length=500)
    tracks: list[NarrationTrackInput] = Field(default_factory=list, max_length=32)
    duration_seconds: float = Field(gt=0, le=3600)
    frame_count: int = Field(ge=1, le=36000)
    fps: int = Field(default=30, ge=1, le=120)
    output_name: str = Field(default="narrated.mp4", min_length=1, max_length=120)


def _project(main: Any, project_id: str):
    with main.SessionLocal() as db:
        return main.project_or_404(db, project_id)


def _asset_file(main: Any, asset: Any) -> Path:
    path = (main.DATA_DIR / asset.stored_name).resolve()
    if main.DATA_DIR.resolve() not in path.parents or not path.is_file():
        raise HTTPException(404, f"Registered asset {asset.id} has no stored file")
    return path


def _narration_root(main: Any, project_id: str) -> Path:
    _project(main, project_id)
    root = project_production_dir(main.DATA_DIR, project_id) / "generated" / "audio" / "narration"
    root.mkdir(parents=True, exist_ok=True)
    return root


def _project_generated_path(main: Any, project_id: str, relative_path: str) -> Path:
    root = project_production_dir(main.DATA_DIR, project_id).resolve()
    path = (root / relative_path).resolve()
    if root not in path.parents or not path.is_file():
        raise HTTPException(404, "Generated project file was not found")
    return path


def _narration_track_path(main: Any, project_id: str, track: NarrationTrackInput) -> Path:
    if track.asset_id:
        with main.SessionLocal() as db:
            asset = db.get(main.Asset, track.asset_id)
            if not asset or asset.project_id != project_id:
                raise HTTPException(404, f"Audio asset {track.asset_id} was not found in this project")
            return _asset_file(main, asset)
    if track.generated_path:
        return _project_generated_path(main, project_id, track.generated_path)
    raise HTTPException(422, f"Audio track {track.name!r} requires asset_id or generated_path")


def _validate_manifest_assets(main: Any, manifest: ProductionManifest) -> None:
    ids = {asset.id for asset in manifest.assets}
    image_ids = {
        obj.image_asset_id
        for scene in manifest.scenes
        for obj in scene.environment
        if obj.kind == "image_plane" and obj.image_asset_id
    }
    ids.update(image_ids)
    registry = load_registry(main.DATA_DIR, manifest.project_id)
    registered_assets = {item["id"]: item for item in registry["assets"]}
    references = list(manifest.assets)
    for character in manifest.characters:
        references = [
            *character.expression_references, *character.pose_references, *character.sprite_sheets,
            *character.model_references, *character.rig_references,
        ]
        references.extend(reference for reference in (character.identity_adapter, character.lora) if reference)
        for reference in references:
            if not reference.approved:
                raise HTTPException(409, f"Character reference {reference.id!r} must be approved before use")
            registered = registered_assets.get(reference.id)
            if not registered or not registered.get("approved"):
                raise HTTPException(409, f"Character reference {reference.id!r} is not approved in the asset registry")
            ids.add(reference.id)
    for reference in manifest.assets:
        if reference.approved:
            registered = registered_assets.get(reference.id)
            if not registered or not registered.get("approved"):
                raise HTTPException(409, f"Asset {reference.id!r} is not approved in the asset registry")
    with main.SessionLocal() as db:
        for asset_id in ids:
            asset = db.get(main.Asset, asset_id)
            if not asset or asset.project_id != manifest.project_id:
                raise HTTPException(400, f"Asset {asset_id!r} is not registered to this project")
            if asset_id in image_ids and asset.media_type != "image":
                raise HTTPException(415, f"Image plane asset {asset_id!r} must be an image")
            _asset_file(main, asset)


def _manifest_for(main: Any, project_id: str) -> ProductionManifest:
    manifest = load_manifest(main.DATA_DIR, project_id)
    if manifest is None:
        raise HTTPException(404, "This project has no production manifest")
    return manifest


@router.get("/system/capabilities")
def system_capabilities() -> dict[str, Any]:
    main = _main()
    return detect_capabilities(main.DATA_DIR, ffmpeg_path=main.ffmpeg_binary(), ffprobe_path=main.ffprobe_binary())


@router.put("/system/hardware-profile")
def update_hardware_profile(payload: HardwareProfileRequest) -> dict[str, Any]:
    main = _main()
    if payload.profile is not None and payload.profile not in PROFILE_NAMES:
        raise HTTPException(400, f"Choose one of: {', '.join(sorted(PROFILE_NAMES))}")
    set_profile_override(main.DATA_DIR, payload.profile)
    return detect_capabilities(main.DATA_DIR, ffmpeg_path=main.ffmpeg_binary(), ffprobe_path=main.ffprobe_binary())


@router.get("/production/workflows")
def workflows() -> dict[str, Any]:
    main = _main()
    capabilities = detect_capabilities(main.DATA_DIR, ffmpeg_path=main.ffmpeg_binary(), ffprobe_path=main.ffprobe_binary())
    return {"workflows": list_workflows(capabilities)}


@router.post("/production/workflows/select")
def workflow_select(payload: WorkflowSelectionRequest) -> dict[str, Any]:
    main = _main()
    capabilities = detect_capabilities(main.DATA_DIR, ffmpeg_path=main.ffmpeg_binary(), ffprobe_path=main.ffprobe_binary())
    try:
        return select_workflow(capabilities, workflow_id=payload.workflow_id, genre=payload.genre)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.get("/agent/tools")
def agent_tools() -> dict[str, Any]:
    """Discover the bounded production tools available to coding agents."""
    return {"tools": [
        {"name": "create_project", "method": "POST", "path": "/api/agent/projects"},
        {"name": "search_project_assets", "method": "GET", "path": "/api/hub/assets", "query": {"q": "optional filename, project, or deliverable tag", "media_type": "optional image|video|audio|source", "project_id": "optional project filter, including shared references"}},
        {"name": "upload_deliverable", "method": "POST", "path": "/api/agent/projects/{project_id}/assets", "description": "Upload a rendered video, scene media, or Blender/source file. Source files are stored for download and are never executed on upload."},
        {"name": "reference_reusable_asset", "method": "POST", "path": "/api/agent/projects/{project_id}/asset-references/{asset_id}", "description": "Link an existing project file into this project without copying its bytes. The owner file is protected while referenced."},
        {"name": "unlink_reusable_asset", "method": "DELETE", "path": "/api/agent/projects/{project_id}/asset-references/{asset_id}", "description": "Remove a project link only if no scene, deliverable version, or review note depends on the file."},
        {"name": "list_review_notes", "method": "GET", "path": "/api/agent/projects/{project_id}/reviews"},
        {"name": "add_review_note", "method": "POST", "path": "/api/agent/projects/{project_id}/reviews", "body": {"scene_id": "optional project scene ID", "deliverable_id": "optional exact version ID", "asset_id": "optional exact file ID", "text": "review feedback"}},
        {"name": "list_deliverables", "method": "GET", "path": "/api/agent/projects/{project_id}/deliverables"},
        {"name": "import_deliverable_v1", "method": "POST", "path": "/api/agent/projects/{project_id}/deliverables", "body": {"format": "rayvidz-deliverable", "schema_version": "1.0", "scene_id": "optional project scene ID", "agent": "Codex, Claude, or other producer", "tool": "Blender, Python, or other tool", "status": "draft|ready_for_review|revision_requested|approved", "source_asset_ids": [], "output_asset_ids": [], "audio_asset_ids": [], "metadata": {}}},
        {"name": "set_deliverable_status", "method": "PATCH", "path": "/api/agent/projects/{project_id}/deliverables/{deliverable_id}", "body": {"status": "draft|ready_for_review|revision_requested|approved"}},
        {"name": "get_system_capabilities", "method": "GET", "path": "/api/system/capabilities"},
        {"name": "select_workflow", "method": "POST", "path": "/api/production/workflows/select"},
        {"name": "list_scripts", "method": "GET", "path": "/api/agent/projects/{project_id}/scripts"},
        {"name": "generate_script", "method": "POST", "path": "/api/agent/projects/{project_id}/scripts/generate", "description": "Legacy structured-script workflow. For advanced productions, have the agent create native Blender sources and upload a versioned deliverable."},
        {"name": "revise_script", "method": "POST", "path": "/api/agent/projects/{project_id}/scripts/{script_id}/revise"},
        {"name": "approve_script", "method": "POST", "path": "/api/agent/projects/{project_id}/scripts/{script_id}/approve"},
        {"name": "generate_storyboard", "method": "POST", "path": "/api/agent/projects/{project_id}/scripts/{script_id}/storyboard", "description": "Legacy manifest storyboard compiler, retained for existing projects and compatibility."},
        {"name": "render_script", "method": "POST", "path": "/api/agent/projects/{project_id}/scripts/{script_id}/render", "body": {"mode": "preview|final", "preview_seconds": "1-3; preview only; defaults to 3"}, "description": "Legacy manifest renderer, retained for compatibility. It does not execute uploaded Blender files. Native Blender work should be rendered explicitly by the trusted producing agent/tool, then uploaded."},
        {"name": "generate_caption_timeline", "method": "GET", "path": "/api/agent/projects/{project_id}/scripts/{script_id}/captions"},
        {"name": "generate_dialogue_audio", "method": "POST", "path": "/api/agent/projects/{project_id}/audio/synthesize"},
        {"name": "list_voices", "method": "GET", "path": "/api/creative/audio/voices"},
        {"name": "preview_voice", "method": "POST", "path": "/api/agent/projects/{project_id}/audio/preview"},
        {"name": "set_voice", "method": "POST", "path": "/api/agent/projects/{project_id}/audio/voice"},
        {"name": "generate_narration", "method": "POST", "path": "/api/agent/projects/{project_id}/narration/generate"},
        {"name": "extract_audio_stems", "method": "POST", "path": "/api/agent/projects/{project_id}/narration/stems"},
        {"name": "align_narration", "method": "POST", "path": "/api/agent/projects/{project_id}/narration/align"},
        {"name": "generate_subtitles", "method": "POST", "path": "/api/agent/projects/{project_id}/narration/subtitles"},
        {"name": "apply_caption_style", "method": "POST", "path": "/api/agent/projects/{project_id}/narration/caption-style"},
        {"name": "mix_audio", "method": "POST", "path": "/api/agent/projects/{project_id}/narration/mix"},
        {"name": "validate_audio", "method": "POST", "path": "/api/agent/projects/{project_id}/narration/validate"},
        {"name": "export_narrated_video", "method": "POST", "path": "/api/agent/projects/{project_id}/narration/export"},
        {"name": "attach_sound_effects", "method": "POST", "path": "/api/agent/projects/{project_id}/scripts/{script_id}/sound-effects"},
        {"name": "analyze_script", "method": "POST", "path": "/api/projects/{project_id}/production/analyze"},
        {"name": "create_character", "method": "POST", "path": "/api/projects/{project_id}/production/characters"},
        {"name": "register_asset", "method": "POST", "path": "/api/projects/{project_id}/production/assets"},
        {"name": "legacy_generate_storyboard", "method": "POST", "path": "/api/projects/{project_id}/production/storyboard", "description": "Legacy custom manifest compiler. Compatibility only; do not use for new advanced native Blender productions."},
        {"name": "create_scene", "method": "POST", "path": "/api/projects/{project_id}/production/scenes"},
        {"name": "generate_image", "method": "POST", "path": "/api/projects/{project_id}/production/images"},
        {"name": "generate_3d_asset", "method": "POST", "path": "/api/projects/{project_id}/production/objects"},
        {"name": "create_animation", "method": "POST", "path": "/api/projects/{project_id}/production/animations"},
        {"name": "generate_keyframes", "method": "POST", "path": "/api/projects/{project_id}/production/keyframes"},
        {"name": "regenerate_asset", "method": "POST", "path": "/api/projects/{project_id}/production/images"},
        {"name": "inspect_scene", "method": "GET", "path": "/api/projects/{project_id}/production/inspect"},
        {"name": "compose_video", "method": "POST", "path": "/api/projects/{project_id}/production/render", "body": {"mode": "preview|final", "preview_seconds": "1-3; preview only; defaults to 3"}},
        {"name": "render_project", "method": "POST", "path": "/api/projects/{project_id}/production/render", "body": {"mode": "preview|final", "preview_seconds": "1-3; preview only; defaults to 3"}},
        {"name": "get_render_status", "method": "GET", "path": "/api/projects/{project_id}/production/jobs/{job_id}"},
        {"name": "retrieve_output", "method": "GET", "path": "/api/projects/{project_id}/production/jobs/{job_id}/output"},
        {"name": "validate_video", "method": "GET", "path": "/api/agent/projects/{project_id}/jobs/{job_id}/validate"},
    ]}


def _script_record(main: Any, project_id: str, script_id: str):
    project = _project(main, project_id)
    with main.SessionLocal() as db:
        record = db.get(main.CreativeScript, script_id)
        if not record or record.project_id != project.id:
            raise HTTPException(404, "Creative script not found in this project")
        return record


def _script_response(record: Any) -> dict[str, Any]:
    return {
        "id": record.id, "project_id": record.project_id, "parent_script_id": record.parent_script_id,
        "version": record.version, "status": record.status, "title": record.title, "model": record.model,
        "created_at": record.created_at.isoformat() if record.created_at else None,
        "approved_at": record.approved_at.isoformat() if record.approved_at else None,
        "brief": json.loads(record.brief_json), "script": json.loads(record.script_json),
    }


def _plain_script(script: StructuredScript) -> str:
    lines = [script.title, "", script.opening_hook, script.premise]
    for scene in script.scenes:
        lines.extend(["", f"{scene.title} ({scene.duration_frames / script.fps:.2f}s)", scene.description])
        for shot in scene.shots:
            lines.append(f"  Shot: {shot.description}")
            lines.extend(f"  {line.speaker}: {line.text}" for line in shot.dialogue)
            if shot.narration:
                lines.append(f"  Narrator: {shot.narration}")
            lines.extend(f"  Caption: {cue.text}" for cue in shot.captions)
    if script.conclusion:
        lines.extend(["", script.conclusion])
    return "\n".join(lines)[:30000]


def _save_script_record(
    main: Any, project_id: str, brief: IdeaBrief, script: StructuredScript, *,
    model: str, parent: Any = None, status: str = "draft",
):
    encoded = script.model_dump_json()
    brief_json = brief.model_dump_json()
    if len(encoded) > 500_000 or len(brief_json) > 32_000:
        raise HTTPException(413, "Creative script exceeds the storage limit")
    now = main.utcnow()
    with main.SessionLocal() as db:
        project = main.project_or_404(db, project_id)
        record = main.CreativeScript(
            project_id=project_id, parent_script_id=parent.id if parent else None,
            version=(parent.version + 1) if parent else 1, status=status,
            title=script.title, brief_json=brief_json, script_json=encoded, model=model,
            approved_at=now if status == "approved" else None,
        )
        db.add(record)
        project.topic = brief.idea
        project.script = _plain_script(script)
        project.updated_at = now
        db.commit()
        db.refresh(record)
        script_id, version, created_at = record.id, record.version, record.created_at
    save_script_snapshot(
        main.DATA_DIR, project_id, script_id, version, brief=brief.model_dump(mode="json"),
        script=script.model_dump(mode="json"), status=status,
    )
    return _script_record(main, project_id, script_id)


def _script_srt(script: StructuredScript) -> str:
    def stamp(frame: int) -> str:
        millis = round(frame * 1000 / script.fps)
        hours, millis = divmod(millis, 3_600_000)
        minutes, millis = divmod(millis, 60_000)
        seconds, millis = divmod(millis, 1000)
        return f"{hours:02d}:{minutes:02d}:{seconds:02d},{millis:03d}"
    blocks = []
    for index, cue in enumerate(captions_from_script(script), start=1):
        blocks.append(f"{index}\n{stamp(cue['start_frame'])} --> {stamp(cue['end_frame'])}\n{cue['text']}")
    return "\n\n".join(blocks) + ("\n" if blocks else "")


@router.get("/projects/{project_id}/idea/scripts")
@router.get("/agent/projects/{project_id}/scripts")
def idea_list_scripts(project_id: str) -> dict[str, Any]:
    main = _main()
    _project(main, project_id)
    with main.SessionLocal() as db:
        records = (
            db.query(main.CreativeScript)
            .filter(main.CreativeScript.project_id == project_id)
            .order_by(main.CreativeScript.created_at.desc(), main.CreativeScript.version.desc(), main.CreativeScript.id.desc())
            .limit(50)
            .all()
        )
    return {"scripts": [_script_response(record) for record in records]}


@router.post("/projects/{project_id}/idea/scripts")
@router.post("/agent/projects/{project_id}/scripts/generate")
def idea_generate_script(project_id: str, payload: IdeaScriptGenerateRequest) -> dict[str, Any]:
    main = _main()
    _project(main, project_id)
    brief = payload.brief
    try:
        if payload.script is not None:
            if brief.auto_duration:
                brief = brief.model_copy(update={"duration_seconds": estimate_script_duration_seconds(payload.script, brief.fps)})
            script = normalize_script(payload.script, brief)
            model = "codex"
        else:
            script, model, brief = generate_script(brief)
    except ValueError as exc:
        raise HTTPException(422, f"Script validation failed: {exc}") from exc
    except DirectorUnavailable as exc:
        raise HTTPException(503, str(exc)) from exc
    record = _save_script_record(main, project_id, brief, script, model=model)
    return {"script_record": _script_response(record), "preview": _plain_script(script), "frame_count": script.duration_frames, "fps": script.fps}


@router.post("/projects/{project_id}/idea/scripts/{script_id}/revise")
@router.post("/agent/projects/{project_id}/scripts/{script_id}/revise")
def idea_revise_script(project_id: str, script_id: str, payload: IdeaScriptReviseRequest) -> dict[str, Any]:
    main = _main()
    current_record = _script_record(main, project_id, script_id)
    try:
        brief = IdeaBrief.model_validate(json.loads(current_record.brief_json))
        current = StructuredScript.model_validate(json.loads(current_record.script_json))
        if payload.mode == "direct":
            if payload.script is None:
                raise ValueError("Direct revisions must include the revised structured script")
            revised, model = normalize_script(payload.script, brief), "codex-edit"
        else:
            base = normalize_script(payload.script, brief) if payload.script is not None else current
            revised, model = revise_script(brief, base, payload.instructions)
    except ValueError as exc:
        raise HTTPException(422, f"Script revision failed validation: {exc}") from exc
    except DirectorUnavailable as exc:
        raise HTTPException(503, str(exc)) from exc
    record = _save_script_record(main, project_id, brief, revised, model=model, parent=current_record)
    return {"script_record": _script_response(record), "preview": _plain_script(revised)}


@router.post("/projects/{project_id}/idea/scripts/{script_id}/approve")
@router.post("/agent/projects/{project_id}/scripts/{script_id}/approve")
def idea_approve_script(project_id: str, script_id: str, payload: IdeaScriptApproveRequest | None = None) -> dict[str, Any]:
    main = _main()
    current = _script_record(main, project_id, script_id)
    brief = IdeaBrief.model_validate(json.loads(current.brief_json))
    script = StructuredScript.model_validate(json.loads(current.script_json))
    if payload and payload.script is not None:
        try:
            edited = normalize_script(payload.script, brief)
        except ValueError as exc:
            raise HTTPException(422, f"Edited script failed validation: {exc}") from exc
        if edited.model_dump(mode="json") != script.model_dump(mode="json"):
            current = _save_script_record(main, project_id, brief, edited, model="codex-edit", parent=current)
            script = edited
    with main.SessionLocal() as db:
        record = db.get(main.CreativeScript, current.id)
        record.status = "approved"
        record.approved_at = main.utcnow()
        db.commit()
        db.refresh(record)
        approved = record
    save_script_snapshot(main.DATA_DIR, project_id, approved.id, approved.version, brief=brief.model_dump(mode="json"), script=script.model_dump(mode="json"), status="approved")
    return {"script_record": _script_response(approved), "approval": "approved"}


@router.post("/projects/{project_id}/idea/scripts/{script_id}/storyboard")
@router.post("/agent/projects/{project_id}/scripts/{script_id}/storyboard")
def idea_generate_storyboard(project_id: str, script_id: str) -> dict[str, Any]:
    main = _main()
    record = _script_record(main, project_id, script_id)
    if record.status != "approved":
        raise HTTPException(409, "Approve the script before generating a storyboard")
    brief = IdeaBrief.model_validate(json.loads(record.brief_json))
    script = StructuredScript.model_validate(json.loads(record.script_json))
    try:
        manifest = compile_storyboard(project_id, brief, script)
        manifest.generation_settings["creative_script_id"] = record.id
        manifest.generation_settings["creative_script_version"] = record.version
        registry = load_registry(main.DATA_DIR, project_id)
        saved_characters = []
        for character in manifest.characters:
            saved = register_character(main.DATA_DIR, project_id, character)
            saved_characters.append({key: value for key, value in saved.items() if key != "history"})
        manifest.characters = [type(character).model_validate(item) for character, item in zip(manifest.characters, saved_characters)]
        save_manifest(main.DATA_DIR, manifest)
    except ValueError as exc:
        raise HTTPException(422, f"Storyboard could not be compiled: {exc}") from exc
    project_dir = project_production_dir(main.DATA_DIR, project_id)
    storyboard_path = project_dir / "storyboards" / f"{record.id}-v{record.version:04d}.json"
    _atomic_json(storyboard_path, {"script_id": record.id, "version": record.version, "frame_count": script.duration_frames, "fps": script.fps, "manifest": manifest.model_dump(mode="json")})
    caption_dir = project_dir / "captions"
    caption_dir.mkdir(parents=True, exist_ok=True)
    srt_path = caption_dir / f"{record.id}-v{record.version:04d}.srt"
    srt_path.write_text(_script_srt(script), encoding="utf-8-sig")
    with main.SessionLocal() as db:
        project = main.project_or_404(db, project_id)
        project.script = _plain_script(script)
        project.updated_at = main.utcnow()
        db.commit()
    return {
        "script_id": record.id, "script_version": record.version, "manifest": manifest.model_dump(mode="json"),
        "storyboard_path": str(storyboard_path), "caption_path": str(srt_path),
        "caption_count": len(captions_from_script(script)), "scene_count": len(script.scenes),
        "frame_count": script.duration_frames, "fps": script.fps,
    }


@router.get("/projects/{project_id}/idea/scripts/{script_id}/captions")
@router.get("/agent/projects/{project_id}/scripts/{script_id}/captions")
def idea_caption_timeline(project_id: str, script_id: str) -> dict[str, Any]:
    record = _script_record(_main(), project_id, script_id)
    script = StructuredScript.model_validate(json.loads(record.script_json))
    return {"script_id": record.id, "version": record.version, "fps": script.fps, "total_frames": script.duration_frames, "captions": captions_from_script(script)}


@router.post("/projects/{project_id}/idea/scripts/{script_id}/sound-effects")
@router.post("/agent/projects/{project_id}/scripts/{script_id}/sound-effects")
def idea_attach_sound_effects(project_id: str, script_id: str) -> dict[str, Any]:
    main = _main()
    record = _script_record(main, project_id, script_id)
    brief = IdeaBrief.model_validate(json.loads(record.brief_json))
    script = StructuredScript.model_validate(json.loads(record.script_json))
    if not brief.include_sound_effects:
        raise HTTPException(409, "Sound effects are disabled in this script brief")
    count = sum(len(shot.audio_cues) for scene in script.scenes for shot in scene.shots)
    if count == 0:
        brief = brief.model_copy(update={"include_sound_effects": True})
        script = normalize_script(script.model_dump(mode="json"), brief)
        record = _save_script_record(main, project_id, brief, script, model="sound-cue-planner", parent=record)
        count = sum(len(shot.audio_cues) for scene in script.scenes for shot in scene.shots)
    return {"script_id": record.id, "version": record.version, "sound_effect_cues": count, "cues": [cue.model_dump(mode="json") for scene in script.scenes for shot in scene.shots for cue in shot.audio_cues]}


@router.get("/creative/capabilities")
def creative_capabilities() -> dict[str, Any]:
    main = _main()
    capabilities = detect_capabilities(main.DATA_DIR, ffmpeg_path=main.ffmpeg_binary(), ffprobe_path=main.ffprobe_binary())
    return {
        "script_models": capabilities.get("engines", {}).get("ollama", {}).get("models", []),
        "tts": speech_capabilities(),
        "procedural_sound_effects": bool(capabilities.get("engines", {}).get("audio_generation", {}).get("procedural_sfx", True)),
        "supported_actions": list(SUPPORTED_ACTIONS),
        "environment_templates": list(ENVIRONMENT_TEMPLATES),
    }


@router.post("/projects/{project_id}/idea/audio/synthesize", status_code=201)
@router.post("/agent/projects/{project_id}/audio/synthesize", status_code=201)
def idea_synthesize_dialogue(project_id: str, payload: SpeechSynthesisRequest) -> dict[str, Any]:
    main = _main()
    _project(main, project_id)
    project_dir = project_production_dir(main.DATA_DIR, project_id) / "generated" / "audio"
    asset_id = uuid.uuid4().hex
    path = project_dir / f"{asset_id}.wav"
    try:
        synthesis = synthesize_speech(payload.text, path, engine=payload.engine, voice=payload.voice, speed=payload.speed)
    except (RuntimeError, ValueError) as exc:
        raise HTTPException(503, str(exc)) from exc
    stored_name = path.relative_to(main.DATA_DIR.resolve()).as_posix()
    with main.SessionLocal() as db:
        asset = main.Asset(
            id=asset_id, project_id=project_id, original_name=f"dialogue-{asset_id[:8]}.wav",
            stored_name=stored_name, media_type="audio", mime_type="audio/wav", size_bytes=path.stat().st_size,
        )
        db.add(asset)
        db.commit()
    register_asset(main.DATA_DIR, project_id, {
        "id": asset_id, "role": "generated_dialogue", "approved": False,
        "media_type": "audio", "mime_type": "audio/wav", "original_name": path.name,
        "size_bytes": path.stat().st_size,
    })
    return {"asset_id": asset_id, "stored_name": stored_name, "size_bytes": path.stat().st_size, **synthesis}


@router.get("/creative/audio/voices")
@router.get("/agent/audio/voices")
def idea_audio_voices(engine: str = "auto") -> dict[str, Any]:
    if engine not in {"auto", "kokoro", "piper"}:
        raise HTTPException(422, "Engine must be auto, kokoro, or piper")
    return voice_catalog(engine)


@router.post("/projects/{project_id}/idea/audio/preview")
@router.post("/agent/projects/{project_id}/audio/preview")
def idea_audio_preview(project_id: str, payload: VoicePreviewRequest):
    main = _main()
    root = _narration_root(main, project_id)
    path = root / "previews" / f"voice-{uuid.uuid4().hex[:12]}.wav"
    try:
        result = synthesize_speech(
            payload.text, path, engine=payload.engine, voice=payload.voice_id,
            speed=payload.speed, cache_dir=root / "cache",
        )
    except (RuntimeError, ValueError) as exc:
        raise HTTPException(503, str(exc)) from exc
    return FileResponse(path, media_type="audio/wav", filename=path.name, headers={
        "X-RayVidz-Voice": str(result.get("voice", "")),
        "X-RayVidz-Duration": str(result.get("duration_seconds", 0)),
    })


@router.post("/projects/{project_id}/idea/audio/voice")
@router.post("/agent/projects/{project_id}/audio/voice")
def idea_set_voice(project_id: str, payload: VoiceSettingsRequest) -> dict[str, Any]:
    main = _main()
    root = _narration_root(main, project_id)
    settings = {
        "engine": payload.engine, "voice_id": payload.voice_id,
        "speed": payload.speed, "volume": payload.volume,
    }
    _atomic_json(root / "voice-settings.json", settings)
    return {"settings": settings, "path": str(root / "voice-settings.json")}


@router.post("/projects/{project_id}/idea/narration/stems")
@router.post("/agent/projects/{project_id}/narration/stems")
def idea_extract_audio_stems(project_id: str) -> dict[str, Any]:
    main = _main()
    manifest = load_manifest(main.DATA_DIR, project_id)
    if not manifest:
        raise HTTPException(404, "Production manifest was not found")
    duration = max(scene.start + scene.duration for scene in manifest.scenes)
    frame_count = round(duration * manifest.output.fps)
    cues = [*manifest.audio, *(cue for scene in manifest.scenes for shot in scene.shots for cue in shot.audio)]
    root = _narration_root(main, project_id) / "stems"
    root.mkdir(parents=True, exist_ok=True)
    outputs = {}
    try:
        for kind, filename in (("music", "music-stem.wav"), ("sfx", "sfx-stem.wav")):
            path = root / filename
            report = generate_timeline_audio(
                cues, total_frames=frame_count, fps=manifest.output.fps,
                output_path=path, include_kinds={kind},
            )
            outputs[kind] = {
                "path": str(path.relative_to(project_production_dir(main.DATA_DIR, project_id))),
                "duration_seconds": report["duration_seconds"], "peak": report["peak"],
                "cues": len([item for item in report["audio_cues"] if item.get("status") == "mixed"]),
            }
    except (RuntimeError, ValueError, OSError) as exc:
        raise HTTPException(422, str(exc)) from exc
    return {"duration_seconds": duration, "fps": manifest.output.fps, "stems": outputs, "source_mix_preserved": True}


@router.post("/projects/{project_id}/idea/narration/generate")
@router.post("/agent/projects/{project_id}/narration/generate")
def idea_generate_narration(project_id: str, payload: NarrationGenerateRequest) -> dict[str, Any]:
    main = _main()
    root = _narration_root(main, project_id)
    settings_path = root / "voice-settings.json"
    try:
        settings = json.loads(settings_path.read_text(encoding="utf-8")) if settings_path.is_file() else {}
        engine = settings.get("engine", payload.engine) if payload.engine == "auto" else payload.engine
        voice = payload.voice_id or settings.get("voice_id")
        timeline = generate_narration_timeline(
            [item.model_dump(mode="json", exclude_none=True) for item in payload.segments],
            output_dir=root, engine=engine, default_voice=voice,
            default_speed=payload.speed, fps=payload.fps,
        )
        subtitle_path = write_srt(timeline, root / "narration.srt")
    except (RuntimeError, ValueError, OSError) as exc:
        raise HTTPException(503, str(exc)) from exc
    return {
        "timeline": timeline, "timeline_path": str((root / "narration-timeline.json").relative_to(project_production_dir(main.DATA_DIR, project_id))),
        "subtitle_path": str(subtitle_path.relative_to(project_production_dir(main.DATA_DIR, project_id))),
        "needs_editorial_review": timeline["needs_editorial_review"],
    }


@router.post("/projects/{project_id}/idea/narration/align")
@router.post("/agent/projects/{project_id}/narration/align")
def idea_align_narration(project_id: str) -> dict[str, Any]:
    main = _main()
    root = _narration_root(main, project_id)
    timeline_path = root / "narration-timeline.json"
    if not timeline_path.is_file():
        raise HTTPException(404, "Generate a narration timeline before aligning it")
    timeline = json.loads(timeline_path.read_text(encoding="utf-8"))
    root_resolved = root.resolve()
    alignments = {}
    for segment in timeline.get("segments", []):
        audio_path = Path(segment["generated_audio_path"]).resolve()
        if root_resolved not in audio_path.parents or not audio_path.is_file():
            raise HTTPException(404, f"Generated speech file for {segment.get('id')} is missing")
        result = align_word_timings(segment["text"], audio_path, float(segment["actual_audio_duration"]))
        segment["alignment"] = {key: value for key, value in result.items() if key != "words"}
        segment["caption"]["word_timings"] = result["words"]
        alignments[segment["id"]] = segment["alignment"]
    by_id = {segment["id"]: segment for segment in timeline.get("segments", [])}
    for entry in timeline.get("captions", []):
        source = by_id.get(entry.get("sentence", {}).get("id", "").removeprefix("caption_"))
        if source:
            entry["words"] = source["caption"]["word_timings"]
            entry["sentence"] = source["caption"]
            entry["alignment"] = source["alignment"]
    _atomic_json(timeline_path, timeline)
    return {"timeline_path": str(timeline_path.relative_to(project_production_dir(main.DATA_DIR, project_id))), "alignments": alignments}


@router.post("/projects/{project_id}/idea/narration/subtitles")
@router.post("/agent/projects/{project_id}/narration/subtitles")
def idea_generate_subtitles(project_id: str) -> dict[str, Any]:
    main = _main()
    root = _narration_root(main, project_id)
    timeline_path = root / "narration-timeline.json"
    if not timeline_path.is_file():
        raise HTTPException(404, "Generate a narration timeline before creating subtitles")
    timeline = json.loads(timeline_path.read_text(encoding="utf-8"))
    path = write_srt(timeline, root / "narration.srt")
    return {"subtitle_path": str(path.relative_to(project_production_dir(main.DATA_DIR, project_id))), "caption_count": len(timeline.get("captions", []))}


@router.post("/projects/{project_id}/idea/narration/caption-style")
@router.post("/agent/projects/{project_id}/narration/caption-style")
def idea_apply_caption_style(project_id: str, payload: NarrationStyleRequest) -> dict[str, Any]:
    main = _main()
    root = _narration_root(main, project_id)
    timeline_path = root / "narration-timeline.json"
    if not timeline_path.is_file():
        raise HTTPException(404, "Generate a narration timeline before applying a caption style")
    timeline = json.loads(timeline_path.read_text(encoding="utf-8"))
    presets = {
        "gaming": {"font_size": 72, "position": "bottom", "color": "#FFFFFA", "animation": "karaoke"},
        "documentary": {"font_size": 58, "position": "lower_third", "color": "#FFFFFF", "animation": "fade"},
        "shorts": {"font_size": 84, "position": "center", "color": "#FFF26B", "animation": "pop"},
    }
    preset = presets[payload.preset]
    if payload.font_size is not None:
        preset["font_size"] = payload.font_size
    if payload.position is not None:
        preset["position"] = payload.position
    elif payload.preserve_positions:
        preset.pop("position", None)
    for entry in timeline.get("captions", []):
        cue = entry["sentence"]
        cue.update(preset)
        cue["style"] = "karaoke" if cue["animation"] == "karaoke" else "subtitle"
        for segment in timeline.get("segments", []):
            if cue.get("id") == segment.get("caption", {}).get("id"):
                segment["caption"] = cue
    _atomic_json(timeline_path, timeline)
    return {"preset": payload.preset, "timeline_path": str(timeline_path.relative_to(project_production_dir(main.DATA_DIR, project_id))), "caption_count": len(timeline.get("captions", []))}


@router.post("/projects/{project_id}/idea/narration/mix")
@router.post("/agent/projects/{project_id}/narration/mix")
def idea_mix_audio(project_id: str, payload: NarrationMixRequest) -> dict[str, Any]:
    main = _main()
    root = _narration_root(main, project_id)
    tracks = []
    for track in payload.tracks:
        tracks.append({
            "name": track.name, "type": track.type,
            "path": str(_narration_track_path(main, project_id, track)),
            "start_seconds": track.start_seconds, "volume": track.volume,
            "gain_db": track.gain_db, "fade_in": track.fade_in, "fade_out": track.fade_out,
            "duck_during_narration": track.duck_during_narration,
        })
    path = root / "audio-mix.wav"
    try:
        report = mix_audio_tracks(
            tracks, output_path=path, duration_seconds=payload.duration_seconds,
            duck_windows=payload.duck_windows, duck_db=payload.duck_db,
        )
    except (RuntimeError, ValueError, OSError) as exc:
        raise HTTPException(422, str(exc)) from exc
    report["path"] = str(path.relative_to(project_production_dir(main.DATA_DIR, project_id)))
    return report


@router.post("/projects/{project_id}/idea/narration/validate")
@router.post("/agent/projects/{project_id}/narration/validate")
def idea_validate_audio(project_id: str, payload: NarrationValidateRequest) -> dict[str, Any]:
    main = _main()
    path = _project_generated_path(main, project_id, payload.generated_path)
    timeline = None
    if payload.timeline_path:
        timeline_path = _project_generated_path(main, project_id, payload.timeline_path)
        timeline = json.loads(timeline_path.read_text(encoding="utf-8"))
    return validate_audio_mix(path, expected_duration=payload.expected_duration, timeline=timeline)


@router.post("/projects/{project_id}/idea/narration/export")
@router.post("/agent/projects/{project_id}/narration/export")
def idea_export_narrated_video(project_id: str, payload: NarratedExportRequest) -> dict[str, Any]:
    main = _main()
    project_dir = project_production_dir(main.DATA_DIR, project_id)
    if bool(payload.source_asset_id) == bool(payload.source_path):
        raise HTTPException(422, "Provide exactly one of source_asset_id or source_path")
    if payload.source_asset_id:
        with main.SessionLocal() as db:
            asset = db.get(main.Asset, payload.source_asset_id)
            if not asset or asset.project_id != project_id or asset.media_type != "video":
                raise HTTPException(404, "Source video asset was not found in this project")
            source_video = _asset_file(main, asset)
    else:
        source_video = _project_generated_path(main, project_id, payload.source_path or "")
    timeline_relative = payload.timeline_path or "generated/audio/narration/narration-timeline.json"
    timeline_path = _project_generated_path(main, project_id, timeline_relative)
    timeline = json.loads(timeline_path.read_text(encoding="utf-8"))
    narration_root = (project_dir / "generated" / "audio" / "narration").resolve()
    for segment in timeline.get("segments", []):
        audio_path = Path(segment["generated_audio_path"]).resolve()
        if narration_root not in audio_path.parents or not audio_path.is_file():
            raise HTTPException(404, f"Narration file for {segment.get('id')} is missing or outside this project")
    tracks = []
    for track in payload.tracks:
        tracks.append({
            "name": track.name, "type": track.type,
            "path": str(_narration_track_path(main, project_id, track)),
            "start_seconds": track.start_seconds, "volume": track.volume,
            "gain_db": track.gain_db, "fade_in": track.fade_in, "fade_out": track.fade_out,
            "duck_during_narration": track.duck_during_narration,
        })
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,100}\.mp4", payload.output_name, re.IGNORECASE):
        raise HTTPException(422, "Output name must be a simple MP4 filename")
    output_dir = project_dir / "generated" / "videos"
    output_dir.mkdir(parents=True, exist_ok=True)
    output_video = output_dir / payload.output_name
    try:
        result = export_narrated_video(
            source_video, output_video, timeline, background_tracks=tracks,
            duration_seconds=payload.duration_seconds, expected_frames=payload.frame_count, fps=payload.fps,
        )
        from .quality import validate_mp4
        video_validation = validate_mp4(
            output_video, expected_width=result["composition"]["width"],
            expected_height=result["composition"]["height"], expected_fps=payload.fps,
            expected_frames=payload.frame_count, expected_duration=payload.duration_seconds,
            expected_video_codec="h264", expected_audio=True,
        )
    except (RuntimeError, ValueError, OSError) as exc:
        raise HTTPException(422, str(exc)) from exc
    report = {**result, "video_validation": video_validation, "timeline_path": timeline_relative}
    reports = project_dir / "reports" / "narration"
    _atomic_json(reports / f"{Path(payload.output_name).stem}-report.json", report)
    return {
        **report, "output_path": str(output_video.relative_to(project_dir)),
        "download_url": f"/api/agent/projects/{project_id}/narration/download/{payload.output_name}",
    }


@router.get("/projects/{project_id}/idea/narration/download/{filename}")
@router.get("/agent/projects/{project_id}/narration/download/{filename}")
def idea_download_narrated_video(project_id: str, filename: str):
    main = _main()
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,100}\.mp4", filename, re.IGNORECASE):
        raise HTTPException(404, "Output file was not found")
    path = (project_production_dir(main.DATA_DIR, project_id) / "generated" / "videos" / filename).resolve()
    if not path.is_file():
        raise HTTPException(404, "Output file was not found")
    return FileResponse(path, media_type="video/mp4", filename=path.name)


@router.post("/projects/{project_id}/idea/scripts/{script_id}/storyboard/render", status_code=202)
@router.post("/agent/projects/{project_id}/scripts/{script_id}/render", status_code=202)
def idea_render_project(
    project_id: str, script_id: str, payload: ProductionRenderRequest | None = None,
) -> dict[str, Any]:
    record = _script_record(_main(), project_id, script_id)
    if record.status != "approved":
        raise HTTPException(409, "Approve the script before rendering")
    manifest = load_manifest(_main().DATA_DIR, project_id)
    if (
        not manifest
        or manifest.generation_settings.get("creative_script_id") != script_id
        or manifest.generation_settings.get("creative_script_version") != record.version
    ):
        raise HTTPException(409, "Generate the storyboard for this approved script before rendering")
    return production_render(project_id, payload)


@router.get("/projects/{project_id}/idea/jobs/{job_id}/validate")
@router.get("/agent/projects/{project_id}/jobs/{job_id}/validate")
def idea_validate_video(project_id: str, job_id: str) -> dict[str, Any]:
    main = _main()
    _project(main, project_id)
    with main.SessionLocal() as db:
        job = db.get(main.Job, job_id)
        if not job or job.project_id != project_id or job.kind != "production_render" or not job.output_name:
            raise HTTPException(404, "Completed production video not found")
        output_name = job.output_name
    output_path = (main.EXPORT_DIR / output_name).resolve()
    if main.EXPORT_DIR.resolve() not in output_path.parents:
        raise HTTPException(404, "Video output path is invalid")
    manifest = load_manifest(main.DATA_DIR, project_id)
    if not manifest:
        raise HTTPException(404, "Production manifest was not found")
    from .quality import audit_manifest, validate_mp4, write_report
    all_audio = [*manifest.audio, *(cue for scene in manifest.scenes for shot in scene.shots for cue in shot.audio)]
    stored_report = project_production_dir(main.DATA_DIR, project_id) / "reports" / f"{job_id}.json"
    try:
        original_report = json.loads(stored_report.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        original_report = {}
    preview_settings = original_report.get("preview_settings") if original_report.get("render_mode") == "preview" else None
    expected_width = int(preview_settings.get("width", manifest.output.width)) if isinstance(preview_settings, dict) else manifest.output.width
    expected_height = int(preview_settings.get("height", manifest.output.height)) if isinstance(preview_settings, dict) else manifest.output.height
    expected_fps = int(preview_settings.get("fps", manifest.output.fps)) if isinstance(preview_settings, dict) else manifest.output.fps
    duration = (
        float(preview_settings.get("rendered_seconds", 0))
        if isinstance(preview_settings, dict)
        else max(scene.start + scene.duration for scene in manifest.scenes)
    )
    if duration <= 0:
        raise HTTPException(409, "Render validation report has an invalid duration")
    mixed_audio = any(
        cue.get("status") == "mixed"
        for cue in (original_report.get("audio_mix") or {}).get("audio_cues", [])
    )
    if isinstance(preview_settings, dict):
        expected_audio = mixed_audio
    else:
        expected_audio = mixed_audio or any(cue.required for cue in all_audio)
    timeline_qc = original_report.get("quality_control") or audit_manifest(manifest)
    report = validate_mp4(
        output_path, expected_width=expected_width, expected_height=expected_height,
        expected_fps=expected_fps, expected_frames=round(duration * expected_fps),
        expected_duration=duration, expected_video_codec=original_report.get("video_codec", manifest.output.video_codec),
        expected_audio=expected_audio,
    )
    report["project_id"], report["job_id"] = project_id, job_id
    report["audio_mix"] = original_report.get("audio_mix")
    report["composition"] = original_report.get("composition")
    report["renderer"] = original_report.get("renderer")
    report["quality_control"] = timeline_qc
    if not timeline_qc["ok"]:
        report["ok"] = False
        report["issues"].extend(timeline_qc["issues"])
    write_report(project_production_dir(main.DATA_DIR, project_id) / "reports" / f"{job_id}-validation.json", report)
    return report


@router.post("/agent/projects", status_code=201)
def agent_create_project(payload: AgentProjectCreateRequest) -> dict[str, Any]:
    main = _main()
    if payload.aspect_ratio not in {"16:9", "9:16", "1:1", "4:3"}:
        raise HTTPException(400, "Choose a supported project aspect ratio")
    return main.create_project(main.ProjectCreate.model_validate(payload.model_dump()))


@router.post("/projects/{project_id}/production/storyboard")
def agent_generate_storyboard(project_id: str, payload: AgentStoryboardRequest) -> dict[str, Any]:
    main = _main()
    _project(main, project_id)
    try:
        request = main.GenerateRequest.model_validate(payload.model_dump())
    except Exception as exc:
        raise HTTPException(422, "Storyboard request is invalid") from exc
    return main.generate_storyboard(project_id, request)


@router.post("/projects/{project_id}/production/scenes", status_code=201)
def agent_create_scene(project_id: str, payload: AgentSceneRequest) -> dict[str, Any]:
    main = _main()
    project = _project(main, project_id)
    manifest = load_manifest(main.DATA_DIR, project_id)
    if manifest is None:
        if not payload.workflow_id or not payload.genre:
            raise HTTPException(400, "The first production scene requires workflow_id and genre")
        registry = load_registry(main.DATA_DIR, project_id)
        registered_characters = [
            CharacterDefinition.model_validate({key: value for key, value in item.items() if key != "history"})
            for item in registry["characters"]
        ]
        manifest = ProductionManifest(
            project_id=project_id,
            name=project.name,
            genre=payload.genre,
            visual_style=payload.visual_style or "",
            workflow_id=payload.workflow_id,
            characters=registered_characters,
            scenes=[payload.scene],
        )
    else:
        if payload.workflow_id and payload.workflow_id.upper() != manifest.workflow_id.upper():
            raise HTTPException(409, "Scene workflow must match the production manifest")
        if any(scene.id == payload.scene.id for scene in manifest.scenes):
            raise HTTPException(409, "Production scene ID already exists")
        raw = manifest.model_dump(mode="json")
        raw["scenes"].append(payload.scene.model_dump(mode="json"))
        manifest = ProductionManifest.model_validate(raw)
    path = save_manifest(main.DATA_DIR, manifest)
    return {"scene": payload.scene.model_dump(mode="json"), "manifest_saved": True, "path": str(path)}


@router.post("/projects/{project_id}/production/analyze")
def production_analyze(project_id: str, payload: ScriptAnalysisRequest) -> dict[str, Any]:
    main = _main()
    project = _project(main, project_id)
    script = payload.script or project.script or project.topic
    try:
        return analyze_script(
            script, genre=payload.genre, duration=payload.duration, model=payload.model,
            scene_count=payload.scene_count,
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    except DirectorUnavailable as exc:
        raise HTTPException(503, str(exc)) from exc


@router.get("/projects/{project_id}/production/registry")
def production_registry(project_id: str) -> dict[str, Any]:
    main = _main()
    _project(main, project_id)
    try:
        return load_registry(main.DATA_DIR, project_id)
    except ValueError as exc:
        raise HTTPException(500, str(exc)) from exc


@router.post("/projects/{project_id}/production/characters", status_code=201)
def production_create_character(project_id: str, payload: CharacterDefinition) -> dict[str, Any]:
    main = _main()
    _project(main, project_id)
    references = [
        *payload.expression_references, *payload.pose_references, *payload.sprite_sheets,
        *payload.model_references, *payload.rig_references,
    ]
    references.extend(reference for reference in (payload.identity_adapter, payload.lora) if reference)
    for reference in references:
        if not reference.approved:
            raise HTTPException(409, f"Character reference {reference.id!r} must be approved before registration")
    registered_assets = {item["id"]: item for item in load_registry(main.DATA_DIR, project_id)["assets"]}
    with main.SessionLocal() as db:
        for reference in references:
            asset = db.get(main.Asset, reference.id)
            if not asset or asset.project_id != project_id:
                raise HTTPException(400, f"Character reference {reference.id!r} must be a project asset")
            if not registered_assets.get(reference.id, {}).get("approved"):
                raise HTTPException(409, f"Character reference {reference.id!r} is not approved in the asset registry")
            _asset_file(main, asset)
    try:
        registered = register_character(main.DATA_DIR, project_id, payload)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    manifest = load_manifest(main.DATA_DIR, project_id)
    manifest_updated = False
    if manifest and any(character.id == registered["id"] for character in manifest.characters):
        raw = manifest.model_dump(mode="json")
        canonical = {key: value for key, value in registered.items() if key != "history"}
        raw["characters"] = [canonical if item["id"] == registered["id"] else item for item in raw["characters"]]
        save_manifest(main.DATA_DIR, ProductionManifest.model_validate(raw))
        manifest_updated = True
    return {**registered, "manifest_updated": manifest_updated}


@router.post("/projects/{project_id}/production/assets", status_code=201)
def production_register_asset(project_id: str, payload: AssetRegistrationRequest) -> dict[str, Any]:
    main = _main()
    _project(main, project_id)
    with main.SessionLocal() as db:
        asset = db.get(main.Asset, payload.asset_id)
        if not asset or asset.project_id != project_id:
            raise HTTPException(400, "Register an asset already stored in this project")
        path = _asset_file(main, asset)
        registered = {
            "id": asset.id, "role": payload.role, "approved": payload.approved,
            "media_type": asset.media_type, "mime_type": asset.mime_type,
            "original_name": asset.original_name, "size_bytes": asset.size_bytes,
        }
    return register_asset(main.DATA_DIR, project_id, registered)


@router.put("/projects/{project_id}/production/manifest")
def production_save_manifest(project_id: str, payload: ProductionManifest) -> dict[str, Any]:
    main = _main()
    _project(main, project_id)
    if payload.project_id.lower() != project_id.lower():
        raise HTTPException(400, "Manifest project_id must match the project route")
    if payload.workflow_id.upper() not in {"BLOCKY_3D_COMEDY", "PIXEL_TRIVIA", "ANIME_ACTION", "AI_DRAMA", "MUSIC_LYRICS"}:
        raise HTTPException(400, "Manifest references an unknown workflow")
    _validate_manifest_assets(main, payload)
    registry = load_registry(main.DATA_DIR, project_id)
    registered = {item["id"]: item for item in registry["characters"]}
    for character in payload.characters:
        record = registered.get(character.id)
        if record is None:
            raise HTTPException(409, f"Register character {character.id!r} before referencing it in a manifest")
        snapshot = {key: value for key, value in record.items() if key != "history"}
        if snapshot != character.model_dump(mode="json"):
            raise HTTPException(409, f"Manifest character {character.id!r} differs from its registered canonical version")
    path = save_manifest(main.DATA_DIR, payload)
    return {"saved": True, "schema_version": payload.schema_version, "path": str(path), "manifest": payload.model_dump(mode="json")}


@router.get("/projects/{project_id}/production/manifest")
def production_get_manifest(project_id: str) -> dict[str, Any]:
    main = _main()
    _project(main, project_id)
    manifest = _manifest_for(main, project_id)
    return {"manifest": manifest.model_dump(mode="json")}


@router.post("/projects/{project_id}/production/objects", status_code=201)
def production_add_object(project_id: str, payload: ObjectCreateRequest) -> dict[str, Any]:
    main = _main()
    _project(main, project_id)
    manifest = _manifest_for(main, project_id)
    raw = manifest.model_dump(mode="json")
    scene = next((item for item in raw["scenes"] if item["id"] == payload.scene_id), None)
    if scene is None:
        raise HTTPException(404, "Production scene not found")
    if any(item["id"] == payload.object.id for item in scene["environment"]):
        raise HTTPException(409, "Scene object ID already exists")
    scene["environment"].append(payload.object.model_dump(mode="json"))
    updated = ProductionManifest.model_validate(raw)
    save_manifest(main.DATA_DIR, updated)
    return {"object": payload.object.model_dump(mode="json"), "manifest_saved": True}


@router.post("/projects/{project_id}/production/animations", status_code=201)
def production_add_animation(project_id: str, payload: AnimationCreateRequest) -> dict[str, Any]:
    main = _main()
    _project(main, project_id)
    manifest = _manifest_for(main, project_id)
    raw = manifest.model_dump(mode="json")
    scene = next((item for item in raw["scenes"] if item["id"] == payload.scene_id), None)
    shot = next((item for item in scene["shots"] if item["id"] == payload.shot_id), None) if scene else None
    if shot is None:
        raise HTTPException(404, "Production shot not found")
    shot["animation"].append(payload.animation.model_dump(mode="json"))
    updated = ProductionManifest.model_validate(raw)
    save_manifest(main.DATA_DIR, updated)
    return {"animation": payload.animation.model_dump(mode="json"), "manifest_saved": True}


@router.post("/projects/{project_id}/production/keyframes", status_code=201)
def production_add_keyframes(project_id: str, payload: KeyframesCreateRequest) -> dict[str, Any]:
    main = _main()
    _project(main, project_id)
    manifest = _manifest_for(main, project_id)
    raw = manifest.model_dump(mode="json")
    scene = next((item for item in raw["scenes"] if item["id"] == payload.scene_id), None)
    shot = next((item for item in scene["shots"] if item["id"] == payload.shot_id), None) if scene else None
    if shot is None:
        raise HTTPException(404, "Production shot not found")
    shot["keyframes"].extend(frame.model_dump(mode="json") for frame in payload.keyframes)
    updated = ProductionManifest.model_validate(raw)
    save_manifest(main.DATA_DIR, updated)
    return {"keyframes_added": len(payload.keyframes), "manifest_saved": True}


@router.get("/projects/{project_id}/production/inspect")
def production_inspect(project_id: str) -> dict[str, Any]:
    main = _main()
    _project(main, project_id)
    manifest = _manifest_for(main, project_id)
    _validate_manifest_assets(main, manifest)
    return {
        "valid": True, "schema_version": manifest.schema_version, "workflow_id": manifest.workflow_id,
        "duration_seconds": max(scene.start + scene.duration for scene in manifest.scenes),
        "characters": [{"id": item.id, "name": item.name, "version": item.version} for item in manifest.characters],
        "scene_count": len(manifest.scenes), "shot_count": sum(len(scene.shots) for scene in manifest.scenes),
        "asset_count": len(manifest.assets), "output": manifest.output.model_dump(mode="json"),
    }


@router.post("/projects/{project_id}/production/images", status_code=202)
def production_generate_image(project_id: str, payload: ImageGenerationRequest) -> dict[str, Any]:
    main = _main()
    _project(main, project_id)
    if payload.supersedes_asset_id:
        with main.SessionLocal() as db:
            previous = db.get(main.Asset, payload.supersedes_asset_id)
            if not previous or previous.project_id != project_id or previous.media_type != "image":
                raise HTTPException(400, "The replacement target must be an image in this project")
    try:
        comfyui.validate_prompts(payload.prompt, payload.negative_prompt)
        models = comfyui.list_models("checkpoints")
        if payload.model not in models:
            raise comfyui.ComfyUIError("The selected checkpoint is not installed in ComfyUI")
        if payload.reference_asset_id:
            with main.SessionLocal() as db:
                reference = db.get(main.Asset, payload.reference_asset_id)
                if not reference or reference.project_id != project_id or reference.media_type != "image":
                    raise HTTPException(400, "The img2img reference must be an image in this project")
                reference_path = _asset_file(main, reference)
                if reference_path.suffix.lower() not in {".png", ".jpg", ".jpeg", ".webp"}:
                    raise HTTPException(415, "The img2img reference must be PNG, JPEG, or WebP")
        else:
            workflow = comfyui.make_txt2img_workflow(
                model=payload.model, prompt=payload.prompt, negative_prompt=payload.negative_prompt,
                seed=payload.seed, width=payload.width, height=payload.height, steps=payload.steps, cfg=payload.cfg,
            )
    except comfyui.ComfyUIError as exc:
        raise HTTPException(503, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    job = main.Job(project_id=project_id, kind="comfy_image", status="queued", message="Waiting for ComfyUI image generation")
    with main.SessionLocal() as db:
        db.add(job)
        db.commit()
        db.refresh(job)
        job_id = job.id
    project_dir = project_production_dir(main.DATA_DIR, project_id)
    _atomic_json(project_dir / "jobs" / f"{job_id}.json", {
        "workflow": workflow if not payload.reference_asset_id else None,
        "mode": "img2img" if payload.reference_asset_id else "txt2img",
        "model": payload.model, "prompt": payload.prompt, "negative_prompt": payload.negative_prompt,
        "seed": payload.seed, "width": payload.width, "height": payload.height,
        "steps": payload.steps, "cfg": payload.cfg, "denoise": payload.denoise,
        "reference_asset_id": payload.reference_asset_id, "supersedes_asset_id": payload.supersedes_asset_id,
    })
    main.work_queue.put(job_id)
    return {"id": job_id, "status": "queued", "kind": "comfy_image", "project_id": project_id}


@router.post("/projects/{project_id}/production/render", status_code=202)
def production_render(project_id: str, payload: ProductionRenderRequest | None = None) -> dict[str, Any]:
    main = _main()
    request = payload or ProductionRenderRequest()
    _project(main, project_id)
    manifest = _manifest_for(main, project_id)
    if manifest.project_id.lower() != project_id.lower():
        raise HTTPException(400, "Manifest project ID does not match its project")
    render_manifest = make_preview_manifest(manifest) if request.mode == "preview" else manifest
    _validate_manifest_assets(main, render_manifest)
    timeline_duration = max(scene.start + scene.duration for scene in manifest.scenes)
    duration = min(float(request.preview_seconds), timeline_duration) if request.mode == "preview" else timeline_duration
    frame_count = round(duration * render_manifest.output.fps)
    if duration > 600 or frame_count > 36000:
        raise HTTPException(413, "Production render limit is 10 minutes or 36,000 frames per job")
    if render_manifest.output.width > 3840 or render_manifest.output.height > 2160 or render_manifest.output.fps > 60:
        raise HTTPException(413, "Production render limit is 3840x2160 at 60 FPS")
    capabilities = detect_capabilities(main.DATA_DIR, ffmpeg_path=main.ffmpeg_binary(), ffprobe_path=main.ffprobe_binary())
    try:
        selection = select_workflow(capabilities, workflow_id=manifest.workflow_id)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    if not selection["selected"]:
        raise HTTPException(503, selection["reason"] + " Missing: " + ", ".join(selection["workflow"]["missing_capabilities"]))
    if selection["workflow"]["renderer"] != "blender":
        raise HTTPException(501, "This workflow is registered but its render adapter is not implemented in this build")
    preview_frame_limit = None
    if request.mode == "preview":
        preview_frame_limit = max(1, frame_count)
        message = f"Waiting to render a {request.preview_seconds}s low-resolution preview"
    else:
        message = "Waiting to render production manifest"
    job = main.Job(project_id=project_id, kind="production_render", status="queued", message=message)
    with main.SessionLocal() as db:
        db.add(job)
        db.commit()
        db.refresh(job)
        job_id = job.id
    if request.mode == "preview":
        _atomic_json(project_production_dir(main.DATA_DIR, project_id) / "jobs" / f"{job_id}.json", {
            "mode": "preview",
            "preview_seconds": request.preview_seconds,
            "manifest": render_manifest.model_dump(mode="json"),
        })
    main.work_queue.put(job_id)
    return {
        "id": job_id, "status": "queued", "kind": "production_render", "project_id": project_id,
        "mode": request.mode,
        "preview_seconds": request.preview_seconds if request.mode == "preview" else None,
        "rendered_seconds": (preview_frame_limit / render_manifest.output.fps if preview_frame_limit is not None else duration),
        "frame_limit": preview_frame_limit,
        "width": render_manifest.output.width,
        "height": render_manifest.output.height,
    }


@router.get("/projects/{project_id}/production/jobs/{job_id}/output")
def production_get_output(project_id: str, job_id: str):
    main = _main()
    with main.SessionLocal() as db:
        job = db.get(main.Job, job_id)
        if not job or job.project_id != project_id or job.status != "completed" or not job.output_name:
            raise HTTPException(404, "Production output is not ready")
        if job.kind == "production_render":
            path = (main.EXPORT_DIR / job.output_name).resolve()
            if main.EXPORT_DIR.resolve() not in path.parents or not path.is_file():
                raise HTTPException(404, "Rendered video file is missing")
            return FileResponse(path, media_type="video/mp4", filename=path.name)
        if job.kind != "comfy_image":
            raise HTTPException(415, "This job does not contain a production image or video")
        path = (main.DATA_DIR / job.output_name).resolve()
        if main.DATA_DIR.resolve() not in path.parents or not path.is_file():
            raise HTTPException(404, "Generated image file is missing")
        return FileResponse(path, media_type=mimetypes.guess_type(path.name)[0] or "application/octet-stream", filename=path.name)


@router.get("/projects/{project_id}/production/jobs/{job_id}")
def production_get_job(project_id: str, job_id: str) -> dict[str, Any]:
    main = _main()
    with main.SessionLocal() as db:
        job = db.get(main.Job, job_id)
        if not job or job.project_id != project_id or job.kind not in {"production_render", "comfy_image"}:
            raise HTTPException(404, "Production job not found")
        return main.job_json(job)

