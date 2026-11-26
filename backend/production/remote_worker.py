from __future__ import annotations

import time
from pathlib import Path
from typing import Any, Callable

from .audio import generate_timeline_audio
from .backends.blender import render_manifest
from .backends.pyav import compose_frames
from .hardware import detect_capabilities
from .preview import PREVIEW_MAX_SECONDS
from .quality import audit_manifest, validate_mp4
from .schema import ProductionManifest
from .storage import project_production_dir
from .workflows import select_workflow


def execute_remote_render(
    task: dict[str, Any], workspace: Path, audio_assets: dict[str, Path],
    progress: Callable[[int, str], None],
) -> tuple[Path, dict[str, Any]]:
    started = time.perf_counter()
    job_id = str(task.get("job_id", ""))
    project_id = str(task.get("project_id", ""))
    if len(job_id) != 32 or len(project_id) != 32 or any(char not in "0123456789abcdef" for char in (job_id + project_id).lower()):
        raise RuntimeError("Hub sent an invalid render task identifier")
    manifest = ProductionManifest.model_validate(task.get("manifest"))
    if manifest.project_id.lower() != project_id.lower() or manifest.output.video_codec != "h264":
        raise RuntimeError("Hub render task manifest is not compatible with this worker")
    preview_seconds = task.get("preview_seconds")
    if preview_seconds is not None and (type(preview_seconds) is not int or not 1 <= preview_seconds <= PREVIEW_MAX_SECONDS):
        raise RuntimeError("Hub sent an unsupported preview duration")

    timeline_qc = audit_manifest(manifest)
    if not timeline_qc["ok"]:
        raise RuntimeError("Render timeline validation failed: " + "; ".join(timeline_qc["issues"]))
    timeline_duration = max(scene.start + scene.duration for scene in manifest.scenes)
    duration = min(timeline_duration, float(preview_seconds)) if preview_seconds is not None else timeline_duration
    total_frames = max(1, round(duration * manifest.output.fps))
    duration = total_frames / manifest.output.fps

    capability = detect_capabilities(workspace)
    selection = select_workflow(capability, workflow_id=manifest.workflow_id)
    if not selection["selected"] or selection["workflow"]["renderer"] != "blender":
        raise RuntimeError(selection.get("reason") or "This worker cannot run the requested Blender workflow")
    blender_path = capability["engines"]["blender"].get("path")
    if not blender_path:
        raise RuntimeError("Blender is not configured on this GPU worker")
    profile = capability["hardware"]["profile"]
    progress(2, "Preparing the Blender scene on this GPU worker")

    def blender_progress(percent: int, message: str) -> None:
        progress(5 + round(percent * 0.68), message)

    blender_started = time.perf_counter()
    render_result = render_manifest(
        manifest, workspace, blender_path, run_id=job_id, profile=profile,
        frame_limit=total_frames if preview_seconds is not None else None, progress=blender_progress,
    )
    blender_seconds = time.perf_counter() - blender_started

    audio_path: Path | None = None
    audio_mix: dict[str, Any] | None = None
    audio_instructions = [*manifest.audio, *(cue for scene in manifest.scenes for shot in scene.shots for cue in shot.audio)]
    if preview_seconds is not None:
        audio_instructions = [
            cue for cue in audio_instructions
            if (cue.start_frame / manifest.output.fps if cue.start_frame is not None else cue.start) < duration
        ]
    project_dir = project_production_dir(workspace, project_id)
    if audio_instructions:
        mix_path = project_dir / "generated" / "audio" / "mixes" / f"{job_id}.wav"
        audio_mix = generate_timeline_audio(
            audio_instructions, total_frames=total_frames, fps=manifest.output.fps,
            output_path=mix_path, asset_resolver=audio_assets,
        )
        if any(item.get("status") == "mixed" for item in audio_mix["audio_cues"]):
            audio_path = mix_path

    output_dir = workspace / "remote-worker-output"
    output_dir.mkdir(parents=True, exist_ok=True)
    output_path = output_dir / f"{job_id}.mp4"
    progress(78, "Encoding the finished video")
    compose_started = time.perf_counter()
    composition = compose_frames(
        Path(str(render_result["frame_dir"])), output_path, manifest,
        audio_path=audio_path, expected_frames=total_frames if preview_seconds is not None else None,
    )
    composition_seconds = time.perf_counter() - compose_started
    progress(94, "Checking the encoded MP4")
    report = validate_mp4(
        output_path, expected_width=manifest.output.width, expected_height=manifest.output.height,
        expected_fps=manifest.output.fps, expected_frames=total_frames,
        expected_duration=duration, expected_video_codec=manifest.output.video_codec,
        expected_audio=bool(audio_path),
    )
    report.update({
        "job_id": job_id, "project_id": project_id, "workflow_id": manifest.workflow_id,
        "renderer": "Blender", "compositor": "PyAV", "hardware_profile": profile,
        "composition": composition, "audio_mix": audio_mix, "quality_control": timeline_qc,
        "render_mode": "preview" if preview_seconds is not None else "final",
        "performance": {
            "blender_render_seconds": round(blender_seconds, 3),
            "composition_seconds": round(composition_seconds, 3),
            "total_pipeline_seconds": round(time.perf_counter() - started, 3),
            "frames_per_second_rendered": round(int(render_result["frame_count"]) / max(.001, blender_seconds), 3),
        },
    })
    if not report["ok"]:
        raise RuntimeError("Worker MP4 validation failed: " + "; ".join(report["issues"]))
    return output_path, report
