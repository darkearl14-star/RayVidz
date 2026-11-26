"""Import the rendered duel shots into RayVidz and export the finished MP4."""

from __future__ import annotations

import argparse
import json
import mimetypes
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
API = "http://127.0.0.1:8000/api"
NAME = "I AM ATOMIC vs URIEL — Absolute Defense"
PROJECT_DIR = ROOT / "data/creative/shadow-rimuru"
STORYBOARD = PROJECT_DIR / "storyboard.md"
ASSET_DIR = ROOT / "data/creative/shadow-rimuru/assets"
VIDEO_DIR = ROOT / "data/local-video/comfyui/output/RayVidz"
MANIFEST = PROJECT_DIR / "production.json"
SCENES = [
    ("The Confrontation", 6.0, "scene-01-confrontation_00004_.webm"),
    ("Atomic Preparation", 6.0, "scene-02-atomic-preparation_00002_.webm"),
    ("Uriel Activation", 7.0, "scene-03-uriel-activation_00002_.webm"),
    ("I AM ATOMIC", 9.0, "scene-04-i-am-atomic_00002_.webm"),
    ("Absolute Defense", 10.0, "scene-05-absolute-defense_00002_.webm"),
    ("Aftermath", 7.0, "scene-06-aftermath-title.webm"),
]
SFX = ASSET_DIR / "absolute-defense-sfx.wav"


def request_json(path: str, *, method: str = "GET", payload: dict[str, Any] | None = None) -> Any:
    data = None if payload is None else json.dumps(payload, ensure_ascii=False).encode("utf-8")
    headers = {"Accept": "application/json"}
    if data is not None:
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(f"{API}{path}", data=data, headers=headers, method=method)
    with urllib.request.urlopen(request, timeout=120) as response:
        raw = response.read()
        return json.loads(raw.decode("utf-8")) if raw else None


def upload_asset(project_id: str, path: Path) -> dict[str, Any]:
    boundary = f"----RayVidz{uuid.uuid4().hex}"
    mime = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    prefix = (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="file"; filename="{path.name}"\r\n'
        f"Content-Type: {mime}\r\n\r\n"
    ).encode("utf-8")
    body = prefix + path.read_bytes() + f"\r\n--{boundary}--\r\n".encode("ascii")
    request = urllib.request.Request(
        f"{API}/projects/{project_id}/assets",
        data=body,
        headers={"Accept": "application/json", "Content-Type": f"multipart/form-data; boundary={boundary}"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=180) as response:
        return json.loads(response.read().decode("utf-8"))


def get_or_create_project() -> dict[str, Any]:
    projects = request_json("/projects")
    existing = next((project for project in projects if project.get("name") == NAME), None)
    if existing:
        return request_json(f"/projects/{existing['id']}")
    return request_json(
        "/projects",
        method="POST",
        payload={
            "name": NAME,
            "topic": "A 45-second local anime crossover duel: Shadow's violet I AM ATOMIC meets Rimuru Tempest's golden-blue Uriel defense.",
            "aspect_ratio": "16:9",
        },
    )


def ensure_project_assets(project: dict[str, Any]) -> tuple[dict[str, Any], str]:
    project_id = project["id"]
    project = request_json(
        f"/projects/{project_id}",
        method="PATCH",
        payload={
            "script": STORYBOARD.read_text(encoding="utf-8")[:30_000],
            "transition": "cut",
            "burn_subtitles": False,
        },
    )
    assets = {asset["original_name"]: asset for asset in project.get("assets", [])}

    if SFX.name in assets:
        audio = assets[SFX.name]
    else:
        audio = upload_asset(project_id, SFX)
        assets[audio["original_name"]] = audio

    existing_scenes = {scene["title"]: scene for scene in project.get("scenes", [])}
    scenes_by_title: dict[str, dict[str, Any]] = {}
    for index, (title, duration, filename) in enumerate(SCENES):
        video_path = VIDEO_DIR / filename
        if not video_path.is_file():
            raise FileNotFoundError(f"Rendered scene is missing: {video_path}")
        asset = assets.get(filename)
        if asset is None:
            asset = upload_asset(project_id, video_path)
            assets[asset["original_name"]] = asset

        scene = existing_scenes.get(title)
        if scene is None:
            scene = request_json(
                f"/projects/{project_id}/scenes",
                method="POST",
                payload={"title": title, "duration": duration, "sort_order": index},
            )
        scene = request_json(
            f"/scenes/{scene['id']}",
            method="PATCH",
            payload={"title": title, "duration": duration, "asset_id": asset["id"], "narration": ""},
        )
        scenes_by_title[title] = scene

    ordered_scene_ids = [scenes_by_title[title]["id"] for title, _, _ in SCENES]
    request_json(f"/projects/{project_id}/scenes/reorder", method="POST", payload={"scene_ids": ordered_scene_ids})
    refreshed = request_json(f"/projects/{project_id}")
    print(f"RayVidz project: {NAME} ({project_id})", flush=True)
    print(f"Linked {len(SCENES)} video shots and the 45-second procedural SFX track.", flush=True)
    return refreshed, audio["id"]


def create_and_wait_for_export(project: dict[str, Any], audio_asset_id: str, timeout_seconds: int) -> dict[str, Any]:
    job = request_json(
        f"/projects/{project['id']}/exports",
        method="POST",
        payload={"audio_asset_id": audio_asset_id},
    )
    print(f"Queued RayVidz MP4 export as {job['id']}", flush=True)
    started = time.monotonic()
    next_report = started + 30
    while time.monotonic() - started < timeout_seconds:
        status = request_json(f"/jobs/{job['id']}")
        if status["status"] == "completed":
            print(f"Export complete: {status['output_name']}", flush=True)
            return status
        if status["status"] == "failed":
            raise RuntimeError(status.get("error") or status.get("message") or "RayVidz export failed")
        now = time.monotonic()
        if now >= next_report:
            print(f"Export {status['status']}: {status.get('progress', 0)}% — {status.get('message', '')}", flush=True)
            next_report = now + 30
        time.sleep(2)
    raise TimeoutError(f"RayVidz export job {job['id']} is still running; inspect it in the studio")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--timeout-seconds", type=int, default=3600)
    args = parser.parse_args()
    if not STORYBOARD.is_file() or not SFX.is_file():
        raise SystemExit("The storyboard and generated sound-design track must exist first")
    project = get_or_create_project()
    project, audio_asset_id = ensure_project_assets(project)
    job = create_and_wait_for_export(project, audio_asset_id, args.timeout_seconds)
    MANIFEST.write_text(
        json.dumps(
            {
                "project_id": project["id"],
                "title": NAME,
                "duration_seconds": 45,
                "transition": "cut",
                "audio_asset_id": audio_asset_id,
                "scene_count": len(SCENES),
                "export_job_id": job["id"],
                "export_name": job["output_name"],
                "export_path": str(ROOT / "data/exports" / job["output_name"]),
                "comfyui_output_dir": str(VIDEO_DIR),
            },
            indent=2,
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    print(f"Production manifest: {MANIFEST.relative_to(ROOT)}", flush=True)


if __name__ == "__main__":
    main()
