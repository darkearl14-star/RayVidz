from __future__ import annotations

import json
import mimetypes
import re
import time
from pathlib import Path
from typing import Any

from .backends.blender import render_manifest
from .backends.comfyui import ComfyUIError, download_output, submit, wait_for_result
from .backends.pyav import compose_frames
from .audio import generate_timeline_audio
from .hardware import detect_capabilities
from .preview import PREVIEW_MAX_SECONDS
from .quality import audit_manifest, create_contact_sheet, validate_mp4, write_report
from .schema import ProductionManifest
from .storage import load_manifest, project_production_dir, register_asset
from .workflows import select_workflow


def _app():
    from backend import main
    return main


def _render_manifest_for_job(main: Any, project_id: str, job_id: str) -> tuple[ProductionManifest | None, int | None]:
    if not re.fullmatch(r"[a-fA-F0-9]{1,64}", job_id):
        raise RuntimeError("Production render job identifier is invalid")
    request_path = project_production_dir(main.DATA_DIR, project_id) / "jobs" / f"{job_id}.json"
    if not request_path.is_file():
        return load_manifest(main.DATA_DIR, project_id), None
    try:
        request = json.loads(request_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"Production render request could not be read: {exc}") from exc
    if not isinstance(request, dict) or request.get("mode") != "preview":
        raise RuntimeError("Production render request has an unsupported mode")
    preview_seconds = request.get("preview_seconds")
    if type(preview_seconds) is not int or not 1 <= preview_seconds <= PREVIEW_MAX_SECONDS:
        raise RuntimeError("Production preview duration is outside the supported 1–3 second range")
    try:
        manifest = ProductionManifest.model_validate(request.get("manifest"))
    except Exception as exc:
        raise RuntimeError(f"Production preview manifest is invalid: {exc}") from exc
    return manifest, preview_seconds


def render_production_job(job_id: str) -> str:
    job_started = time.perf_counter()
    main = _app()
    with main.SessionLocal() as db:
        job = db.get(main.Job, job_id)
        if not job or job.kind != "production_render":
            raise RuntimeError("Production render job was not found")
        project_id = job.project_id
    manifest, preview_seconds = _render_manifest_for_job(main, project_id, job_id)
    if manifest is None or manifest.project_id.lower() != project_id.lower():
        raise RuntimeError("Project production manifest is missing or has the wrong project ID")
    if manifest.output.video_codec != "h264":
        raise RuntimeError("The Blender/PyAV render adapter currently supports H.264 output only")
    timeline_qc = audit_manifest(manifest)
    timeline_duration = max(scene.start + scene.duration for scene in manifest.scenes)
    duration = min(timeline_duration, float(preview_seconds)) if preview_seconds is not None else timeline_duration
    total_frames = max(1, round(duration * manifest.output.fps))
    duration = total_frames / manifest.output.fps
    if not timeline_qc["ok"]:
        raise RuntimeError("Production timeline QC failed: " + "; ".join(timeline_qc["issues"]))
    capabilities = detect_capabilities(main.DATA_DIR, ffmpeg_path=main.ffmpeg_binary(), ffprobe_path=main.ffprobe_binary())
    selection = select_workflow(capabilities, workflow_id=manifest.workflow_id)
    if not selection["selected"]:
        missing = ", ".join(selection["workflow"]["missing_capabilities"])
        raise RuntimeError(f"Workflow requirements are unavailable: {missing}")
    if selection["workflow"]["renderer"] != "blender":
        raise RuntimeError("This job runner only executes workflows assigned to the Blender backend")
    blender_path = capabilities["engines"]["blender"].get("path")
    profile = capabilities["hardware"]["profile"]

    def render_progress(percent: int, message: str) -> None:
        with main.SessionLocal() as db:
            main.ensure_not_cancelled(db, job_id)
        main.update_job(job_id, progress=5 + round(percent * 0.68), message=message)

    main.update_job(job_id, progress=3, message="Preparing validated Blender scene")
    blender_started = time.perf_counter()
    image_asset_ids = {
        obj.image_asset_id
        for scene in manifest.scenes
        for obj in scene.environment
        if obj.kind == "image_plane" and obj.image_asset_id
    }
    image_asset_resolver: dict[str, Path] = {}
    if image_asset_ids:
        with main.SessionLocal() as db:
            for asset_id in image_asset_ids:
                asset = db.get(main.Asset, asset_id)
                if not asset or asset.project_id != project_id or asset.media_type != "image":
                    raise RuntimeError(f"Production image asset {asset_id!r} is missing or is not an image in this project")
                path = (main.DATA_DIR / asset.stored_name).resolve()
                if main.DATA_DIR.resolve() not in path.parents or not path.is_file():
                    raise RuntimeError(f"Production image asset {asset_id!r} is missing")
                image_asset_resolver[asset_id] = path
    render_result = render_manifest(
        manifest, main.DATA_DIR, blender_path, run_id=job_id, profile=profile,
        frame_limit=total_frames if preview_seconds is not None else None, progress=render_progress,
        image_assets=image_asset_resolver,
    )
    blender_render_seconds = time.perf_counter() - blender_started
    with main.SessionLocal() as db:
        main.ensure_not_cancelled(db, job_id)

    audio_path, gain_db, audio_start = None, 0.0, 0.0
    audio_mix = None
    audio_instructions = [*manifest.audio, *(cue for scene in manifest.scenes for shot in scene.shots for cue in shot.audio)]
    if preview_seconds is not None:
        audio_instructions = [
            cue for cue in audio_instructions
            if (cue.start_frame / manifest.output.fps if cue.start_frame is not None else cue.start) < duration
        ]
    if audio_instructions:
        asset_resolver: dict[str, Path] = {}
        audio_ids = {cue.asset_id for cue in audio_instructions if cue.asset_id}
        with main.SessionLocal() as db:
            for audio_id in audio_ids:
                asset = db.get(main.Asset, audio_id)
                if not asset or asset.project_id != project_id or asset.media_type != "audio":
                    raise RuntimeError("Production audio must reference audio assets stored in this project")
                path = (main.DATA_DIR / asset.stored_name).resolve()
                if main.DATA_DIR.resolve() not in path.parents or not path.is_file():
                    raise RuntimeError(f"Production audio asset {audio_id!r} is missing")
                asset_resolver[audio_id] = path
        mix_path = project_production_dir(main.DATA_DIR, project_id) / "generated" / "audio" / "mixes" / f"{job_id}.wav"
        audio_mix = generate_timeline_audio(
            audio_instructions, total_frames=total_frames, fps=manifest.output.fps,
            output_path=mix_path, asset_resolver=asset_resolver,
        )
        if any(item.get("status") == "mixed" for item in audio_mix["audio_cues"]):
            audio_path = mix_path

    safe_name = re.sub(r"[^A-Za-z0-9-]+", "-", manifest.name).strip("-")[:70] or "production"
    preview_label = f"-Preview-{preview_seconds}s" if preview_seconds is not None else ""
    output_name = f"{safe_name}{preview_label}-{job_id[:8]}.mp4"
    output_path = main.EXPORT_DIR / output_name
    main.update_job(job_id, progress=78, message="Compositing captions, effects, and audio")
    composition_started = time.perf_counter()
    compose_result = compose_frames(
        Path(str(render_result["frame_dir"])), output_path, manifest,
        audio_path=audio_path, audio_gain_db=gain_db, audio_start_seconds=audio_start,
        expected_frames=total_frames if preview_seconds is not None else None,
    )
    composition_seconds = time.perf_counter() - composition_started
    with main.SessionLocal() as db:
        main.ensure_not_cancelled(db, job_id)
    main.update_job(job_id, progress=94, message="Decoding and validating the final MP4")
    report = validate_mp4(
        output_path,
        expected_width=manifest.output.width,
        expected_height=manifest.output.height,
        expected_fps=manifest.output.fps,
        expected_frames=round(duration * manifest.output.fps),
        expected_duration=duration,
        expected_video_codec=manifest.output.video_codec,
        expected_audio=bool(audio_path),
    )
    report.update({
        "job_id": job_id,
        "project_id": project_id,
        "workflow_id": manifest.workflow_id,
        "renderer": "Blender",
        "compositor": "PyAV",
        "hardware_profile": profile,
        "rendered_frame_dir": render_result["frame_dir"],
        "composition": compose_result,
        "audio_mix": audio_mix,
        "quality_control": timeline_qc,
        "render_mode": "preview" if preview_seconds is not None else "final",
        "preview_settings": ({
            "requested_seconds": preview_seconds,
            "rendered_seconds": duration,
            "width": manifest.output.width,
            "height": manifest.output.height,
            "fps": manifest.output.fps,
        } if preview_seconds is not None else None),
        "source_blend": str(project_production_dir(main.DATA_DIR, project_id) / "source" / "scene.blend"),
        "performance": {
            "blender_render_seconds": round(blender_render_seconds, 3),
            "composition_seconds": round(composition_seconds, 3),
            "total_pipeline_seconds": round(time.perf_counter() - job_started, 3),
            "frames_per_second_rendered": round(render_result["frame_count"] / max(.001, blender_render_seconds), 3),
        },
    })
    production_dir = project_production_dir(main.DATA_DIR, project_id)
    visual_qc_path = Path(str(render_result["frame_dir"])) / "visual-qc.json"
    try:
        visual_qc = json.loads(visual_qc_path.read_text(encoding="utf-8")) if visual_qc_path.is_file() else None
    except (OSError, json.JSONDecodeError):
        visual_qc = {"status": "unavailable", "issues": []}
    contact_sheet = create_contact_sheet(
        Path(str(render_result["frame_dir"])), production_dir / "reports" / f"{job_id}-contact-sheet.png",
        fps=manifest.output.fps, total_frames=total_frames, ffmpeg_path=main.ffmpeg_binary(),
    )
    report["visual_production_qc"] = visual_qc
    report["contact_sheet"] = contact_sheet
    write_report(production_dir / "reports" / f"{job_id}.json", report)
    if not report["ok"]:
        raise RuntimeError("Technical video validation failed: " + "; ".join(report["issues"]))
    return output_name


def process_comfy_image_job(job_id: str) -> str:
    main = _app()
    with main.SessionLocal() as db:
        job = db.get(main.Job, job_id)
        if not job or job.kind != "comfy_image":
            raise RuntimeError("ComfyUI image job was not found")
        project_id = job.project_id
    project_dir = project_production_dir(main.DATA_DIR, project_id)
    request_path = project_dir / "jobs" / f"{job_id}.json"
    if not request_path.is_file():
        raise RuntimeError("Saved ComfyUI workflow request is missing")
    request = json.loads(request_path.read_text(encoding="utf-8"))
    graph = request.get("workflow")
    if request.get("mode") == "img2img":
        reference_id = request.get("reference_asset_id")
        with main.SessionLocal() as db:
            asset = db.get(main.Asset, reference_id)
            if not asset or asset.project_id != project_id or asset.media_type != "image":
                raise RuntimeError("Saved img2img reference is not a project image")
            reference_path = (main.DATA_DIR / asset.stored_name).resolve()
            if main.DATA_DIR.resolve() not in reference_path.parents or not reference_path.is_file():
                raise RuntimeError("Saved img2img reference file is missing")
        uploaded = comfyui.upload_input_image(
            reference_path, filename=f"{project_id}_{asset.id}{reference_path.suffix.lower()}",
            subfolder="rayvidz",
        )
        graph = comfyui.make_img2img_workflow(
            model=request["model"], image_name=uploaded["name"], image_subfolder=uploaded.get("subfolder", ""),
            prompt=request["prompt"], negative_prompt=request.get("negative_prompt", ""),
            seed=int(request.get("seed", 0)), steps=int(request.get("steps", 20)),
            cfg=float(request.get("cfg", 6.5)), denoise=float(request.get("denoise", 0.62)),
        )
    if not isinstance(graph, dict):
        raise RuntimeError("Saved ComfyUI workflow is invalid")
    main.update_job(job_id, progress=2, message="Submitting workflow to ComfyUI")
    prompt_id = submit(graph)

    def progress(percent: int, message: str) -> None:
        with main.SessionLocal() as db:
            main.ensure_not_cancelled(db, job_id)
        main.update_job(job_id, progress=10 + round(percent * 0.72), message=message)

    result = wait_for_result(prompt_id, timeout=3600, progress=progress)
    images = [
        image for output in result.get("outputs", {}).values() if isinstance(output, dict)
        for image in output.get("images", []) if isinstance(image, dict)
    ]
    if not images:
        raise ComfyUIError("ComfyUI completed without returning an image")
    generated_dir = project_dir / "generated"
    generated_dir.mkdir(parents=True, exist_ok=True)
    image_path = generated_dir / f"{job_id}.png"
    download_output(images[0], image_path)
    if not image_path.read_bytes().startswith(b"\x89PNG\r\n\x1a\n"):
        image_path.unlink(missing_ok=True)
        raise ComfyUIError("ComfyUI output was not a PNG image")
    stored_name = image_path.relative_to(main.DATA_DIR).as_posix()
    with main.SessionLocal() as db:
        main.ensure_not_cancelled(db, job_id)
        project = main.project_or_404(db, project_id)
        asset = main.Asset(
            project_id=project_id, original_name=f"generated-{job_id[:8]}.png",
            stored_name=stored_name, media_type="image", mime_type="image/png",
            size_bytes=image_path.stat().st_size,
        )
        project.updated_at = main.utcnow()
        db.add(asset)
        db.commit()
        db.refresh(asset)
        asset_record = {
            "id": asset.id, "role": "generated_candidate", "approved": False,
            "media_type": asset.media_type, "mime_type": asset.mime_type,
            "original_name": asset.original_name, "size_bytes": asset.size_bytes,
            "supersedes_asset_id": request.get("supersedes_asset_id"),
        }
    register_asset(main.DATA_DIR, project_id, asset_record)
    main.update_job(job_id, progress=95, message="Registering generated project asset", output_name=stored_name)
    return stored_name
