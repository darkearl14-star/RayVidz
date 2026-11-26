from __future__ import annotations

import json
import os
import secrets
import shutil
import sys
import time
from contextlib import nullcontext
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from backend import main


def request_json(client: TestClient, method: str, path: str, payload: dict[str, Any] | None = None) -> tuple[int, dict[str, Any]]:
    token = os.environ.get("RAYVIDZ_AGENT_TOKEN", "")
    headers = {"X-RayVidz-Agent-Token": token} if token else None
    response = client.request(method, path, json=payload, headers=headers)
    try:
        body = response.json()
    except ValueError:
        body = {"detail": response.text[:1200]}
    if not isinstance(body, dict):
        body = {"result": body}
    return response.status_code, body


def require(status: int, body: dict[str, Any], expected: int | tuple[int, ...], label: str) -> dict[str, Any]:
    allowed = (expected,) if isinstance(expected, int) else expected
    if status not in allowed:
        raise RuntimeError(f"{label} returned {status}: {body}")
    return body


def save_json(path: Path, value: Any) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def finalize_completed_job(client: TestClient, project_id: str, job_id: str, idea: str) -> bool:
    try:
        script_record = json.loads((HERE / "script-approved.json").read_text(encoding="utf-8"))
        storyboard = json.loads((HERE / "storyboard.json").read_text(encoding="utf-8"))
        captions = json.loads((HERE / "caption-timeline.json").read_text(encoding="utf-8"))
        effects = json.loads((HERE / "sound-effects.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return False
    if script_record.get("project_id") != project_id or script_record.get("brief", {}).get("idea") != idea:
        return False
    status, job = request_json(client, "GET", f"/api/projects/{project_id}/production/jobs/{job_id}")
    if status != 200 or job.get("status") != "completed":
        return False
    status, report = request_json(client, "GET", f"/api/projects/{project_id}/idea/jobs/{job_id}/validate")
    require(status, report, 200, "MP4 technical validation")
    stored_report_path = main.DATA_DIR / "production" / "projects" / project_id / "reports" / f"{job_id}.json"
    try:
        stored_report = json.loads(stored_report_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        stored_report = {}
    mix_info = report.get("audio_mix") or stored_report.get("audio_mix") or {}
    report["audio_mix"] = mix_info
    report["source_blend"] = report.get("source_blend") or stored_report.get("source_blend")
    sfx_mixed = any(
        item.get("kind") == "sfx" and item.get("status") == "mixed"
        for item in mix_info.get("audio_cues", [])
    )
    expected = {"duration_seconds": 10, "width": 1920, "height": 1080, "fps": 30, "frames": 300, "codec": "h264", "audio": True}
    acceptance = (
        report.get("ok") is True and report.get("frame_count") == 300
        and report.get("width") == 1920 and report.get("height") == 1080
        and abs(float(report.get("fps") or 0) - 30) <= .01
        and report.get("audio_codec") is not None and sfx_mixed
        and storyboard.get("frame_count") == 300 and captions.get("captions")
    )
    validation = {
        **report, "status": "passed" if acceptance else "failed", "expected": expected,
        "sound_effects_mixed": sfx_mixed, "sfx_cue_count": effects.get("sound_effect_cues", 0),
        "video_created": False,
    }
    if not acceptance:
        save_json(HERE / "technical-validation.json", validation)
        raise RuntimeError(f"The completed render failed 2.1 acceptance checks: {validation}")
    output = client.get(
        f"/api/projects/{project_id}/production/jobs/{job_id}/output",
        headers={"X-RayVidz-Agent-Token": os.environ["RAYVIDZ_AGENT_TOKEN"]},
    )
    if output.status_code != 200:
        raise RuntimeError(f"Could not retrieve completed MP4: {output.status_code} {output.text[:1000]}")
    destination = HERE / "Mystery-Doors-10s.mp4"
    staging = HERE / "Mystery-Doors-10s.staging.mp4"
    staging.write_bytes(output.content)
    if staging.stat().st_size == 0:
        staging.unlink(missing_ok=True)
        raise RuntimeError("Downloaded MP4 is empty")
    mix_source = Path(mix_info.get("path", ""))
    if mix_source.is_file():
        mix_staging = HERE / "audio-timeline.staging.wav"
        shutil.copyfile(mix_source, mix_staging)
        mix_staging.replace(HERE / "audio-timeline.wav")
    source_blend = Path(report.get("source_blend", ""))
    if source_blend.is_file():
        blend_staging = HERE / "Mystery-Doors-Source.staging.blend"
        shutil.copyfile(source_blend, blend_staging)
        blend_staging.replace(HERE / "Mystery-Doors-Source.blend")
    staging.replace(destination)
    validation.update({"video_created": True, "sample_video": destination.name, "sample_video_bytes": destination.stat().st_size})
    save_json(HERE / "technical-validation.json", validation)
    preflight_path = HERE / "render-preflight.json"
    try:
        preflight = json.loads(preflight_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        preflight = {}
    save_json(preflight_path, {"status_code": 202, "result": preflight.get("render_preflight", {"id": job_id}), "final_job": job})
    _status, project = request_json(client, "GET", f"/api/projects/{project_id}")
    if project:
        save_json(HERE / "project.json", project)
    print(json.dumps({"project_id": project_id, "script_model": script_record.get("model"), "job": job, "validation": validation}, ensure_ascii=False, indent=2))
    return True


def main_entry() -> None:
    idea_path = HERE / "idea.txt"
    idea = idea_path.read_text(encoding="utf-8").strip()
    if len(idea) < 8:
        raise RuntimeError("idea.txt must contain a short video idea")

    os.environ["RAYVIDZ_AGENT_TOKEN"] = secrets.token_urlsafe(32)
    main.Base.metadata.create_all(main.engine)
    with TestClient(main.app) as client:
        previous: dict[str, Any] = {}
        try:
            previous = json.loads((HERE / "project.json").read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            pass
        project: dict[str, Any] | None = None
        if previous.get("id"):
            status, result = request_json(client, "GET", f"/api/projects/{previous['id']}")
            if status == 200:
                project = result
        if project is None:
            status, project = request_json(client, "POST", "/api/projects", {
                "name": "RAYVIDZ 2.1 - MYSTERY DOORS", "topic": idea, "aspect_ratio": "16:9",
            })
            require(status, project, 201, "Project creation")
        project_id = project["id"]
        save_json(HERE / "project.json", project)
        try:
            previous_render = json.loads((HERE / "render-preflight.json").read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            previous_render = {}
        previous_job_id = previous_render.get("job_id")
        if previous_job_id and finalize_completed_job(client, project_id, previous_job_id, idea):
            return

        brief = {
            "idea": idea,
            "genre": "comedy",
            "duration_seconds": 10,
            "fps": 30,
            "visual_style": "Colorful blocky 3D game animation",
            "target_audience": "general audience",
            "tone": "playful, suspenseful, and surprising",
            "characters": ["A curious blocky game character"],
            "dialogue_preference": "optional",
            "caption_style": "meme",
            "include_sound_effects": True,
            "include_music": False,
            "narrator_voice": None,
            "narrator_engine": "auto",
            "model": "qwen3:1.7b",
        }
        script_status, script_result = request_json(client, "POST", f"/api/projects/{project_id}/idea/scripts", {"brief": brief})
        if script_status in (503, 422):
            brief["model"] = None
            script_status, script_result = request_json(client, "POST", f"/api/projects/{project_id}/idea/scripts", {"brief": brief})
        require(script_status, script_result, 200, "Structured script generation")
        script_record = script_result["script_record"]
        save_json(HERE / "script-draft.json", script_record)

        status, approval = request_json(
            client, "POST", f"/api/projects/{project_id}/idea/scripts/{script_record['id']}/approve",
            {"script": script_record["script"]},
        )
        require(status, approval, 200, "Script approval")
        script_record = approval["script_record"]
        save_json(HERE / "script-approved.json", script_record)

        status, storyboard = request_json(
            client, "POST", f"/api/projects/{project_id}/idea/scripts/{script_record['id']}/storyboard",
        )
        require(status, storyboard, 200, "Storyboard compilation")
        save_json(HERE / "storyboard.json", storyboard)
        status, captions = request_json(
            client, "GET", f"/api/projects/{project_id}/idea/scripts/{script_record['id']}/captions",
        )
        require(status, captions, 200, "Caption timeline")
        save_json(HERE / "caption-timeline.json", captions)
        status, effects = request_json(
            client, "POST", f"/api/projects/{project_id}/idea/scripts/{script_record['id']}/sound-effects",
        )
        require(status, effects, (200, 409), "Sound-effects plan")
        save_json(HERE / "sound-effects.json", effects)
        save_json(HERE / "production-manifest.json", storyboard["manifest"])
        manifest_path = main.DATA_DIR / "production" / "projects" / project_id / "manifest.json"
        if manifest_path.is_file():
            captions_path = HERE / "captions.srt"
            stored_caption = main.DATA_DIR / "production" / "projects" / project_id / "captions" / f"{script_record['id']}-v{script_record['version']:04d}.srt"
            if stored_caption.is_file():
                captions_path.write_bytes(stored_caption.read_bytes())

        capability_status, capabilities = request_json(client, "GET", "/api/creative/capabilities")
        require(capability_status, capabilities, 200, "Creative engine capability check")
        save_json(HERE / "runtime-capabilities.json", capabilities)

        with nullcontext(client) as render_client:
            previous_render: dict[str, Any] = {}
            try:
                previous_render = json.loads((HERE / "render-preflight.json").read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                pass
            job_id = previous_render.get("job_id")
            final_job: dict[str, Any] | None = None
            if job_id:
                job_status, job = request_json(
                    render_client, "GET", f"/api/projects/{project_id}/production/jobs/{job_id}",
                )
                if job_status == 200 and job.get("status") == "completed":
                    final_job = job
            if final_job:
                render_status, render = 202, previous_render.get("render_preflight", {"id": job_id, "status": "completed"})
            else:
                render_status, render = request_json(
                    render_client, "POST", f"/api/projects/{project_id}/idea/scripts/{script_record['id']}/storyboard/render",
                )
                require(render_status, render, 202, "Render preflight")
                job_id = render["id"]
                save_json(HERE / "render-preflight.json", {"status": "running", "job_id": job_id, "render_preflight": render})
                deadline = time.monotonic() + 3600
                while time.monotonic() < deadline:
                    job_status, job = request_json(
                        render_client, "GET", f"/api/projects/{project_id}/production/jobs/{job_id}",
                    )
                    require(job_status, job, 200, "Render job poll")
                    if job.get("status") in {"completed", "failed", "cancelled"}:
                        final_job = job
                        break
                    time.sleep(2)
                if not final_job:
                    raise TimeoutError(f"Render job {job_id} did not finish within one hour")
            if final_job.get("status") != "completed":
                save_json(HERE / "technical-validation.json", {"status": final_job.get("status"), "job": final_job})
                raise RuntimeError(f"Render job did not complete: {final_job}")

            status, report = request_json(
                render_client, "GET", f"/api/projects/{project_id}/idea/jobs/{job_id}/validate",
            )
            require(status, report, 200, "MP4 technical validation")
            stored_report_path = main.DATA_DIR / "production" / "projects" / project_id / "reports" / f"{job_id}.json"
            try:
                stored_report = json.loads(stored_report_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                stored_report = {}
            mix_info = report.get("audio_mix") or stored_report.get("audio_mix") or {}
            report["audio_mix"] = mix_info
            report["composition"] = report.get("composition") or stored_report.get("composition")
            report["source_blend"] = report.get("source_blend") or stored_report.get("source_blend")
            sfx_mixed = any(
                item.get("kind") == "sfx" and item.get("status") == "mixed"
                for item in mix_info.get("audio_cues", [])
            )
            expected = {"duration_seconds": 10, "width": 1920, "height": 1080, "fps": 30, "frames": 300, "codec": "h264", "audio": True}
            acceptance = (
                report.get("ok") is True and report.get("frame_count") == 300
                and report.get("width") == 1920 and report.get("height") == 1080
                and abs(float(report.get("fps") or 0) - 30) <= .01
                and report.get("audio_codec") is not None and sfx_mixed
                and storyboard.get("frame_count") == 300 and len(captions.get("captions", [])) > 0
            )
            validation = {**report, "status": "passed" if acceptance else "failed", "expected": expected, "sound_effects_mixed": sfx_mixed, "video_created": False}
            if not acceptance:
                save_json(HERE / "technical-validation.json", validation)
                raise RuntimeError(f"The new video did not pass 2.1 acceptance checks: {validation}")

            output_status = render_client.get(
                f"/api/projects/{project_id}/production/jobs/{job_id}/output",
                headers={"X-RayVidz-Agent-Token": os.environ["RAYVIDZ_AGENT_TOKEN"]},
            )
            if output_status.status_code != 200:
                raise RuntimeError(f"Could not retrieve completed MP4: {output_status.status_code} {output_status.text[:1000]}")
            destination = HERE / "Mystery-Doors-10s.mp4"
            staging = HERE / "Mystery-Doors-10s.staging.mp4"
            staging.write_bytes(output_status.content)
            if staging.stat().st_size == 0:
                staging.unlink(missing_ok=True)
                raise RuntimeError("Downloaded MP4 is empty")
            mix_source = Path(mix_info.get("path", ""))
            if mix_source.is_file():
                mix_copy = HERE / "audio-timeline.wav"
                mix_staging = HERE / "audio-timeline.staging.wav"
                shutil.copyfile(mix_source, mix_staging)
                mix_staging.replace(mix_copy)
            source_blend = Path(report.get("source_blend", ""))
            if source_blend.is_file():
                blend_copy = HERE / "Mystery-Doors-Source.blend"
                blend_staging = HERE / "Mystery-Doors-Source.staging.blend"
                shutil.copyfile(source_blend, blend_staging)
                blend_staging.replace(blend_copy)
            staging.replace(destination)
            validation.update({"video_created": True, "sample_video": destination.name, "sample_video_bytes": destination.stat().st_size})
            save_json(HERE / "technical-validation.json", validation)
            save_json(HERE / "render-preflight.json", {"status_code": render_status, "result": render, "final_job": final_job})

        project_status, final_project = request_json(client, "GET", f"/api/projects/{project_id}")
        if project_status == 200:
            save_json(HERE / "project.json", final_project)
        print(json.dumps({
            "project_id": project_id,
            "script_model": script_record.get("model"),
            "script_id": script_record["id"],
            "scene_count": storyboard.get("scene_count"),
            "caption_count": len(captions.get("captions", [])),
            "sfx_cue_count": effects.get("sound_effect_cues", 0),
            "render_job": final_job,
            "validation": validation,
        }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main_entry()
