from __future__ import annotations

import json
import os
import queue
import subprocess
import threading
import time
import re
import uuid
from pathlib import Path
from typing import Callable

from ..schema import ProductionManifest
from ..storage import project_production_dir


class BlenderUnavailable(RuntimeError):
    pass


def render_manifest(
    manifest: ProductionManifest, data_dir: Path, blender_path: str | None, *,
    run_id: str | None = None, profile: str = "standard", timeout: int = 14400,
    frame_limit: int | None = None,
    image_assets: dict[str, Path] | None = None,
    progress: Callable[[int, str], None] | None = None,
) -> dict[str, object]:
    if not blender_path or not Path(blender_path).is_file():
        raise BlenderUnavailable("Blender is not installed or BLENDER_PATH does not point to blender.exe")
    project_dir = project_production_dir(data_dir, manifest.project_id)
    run_id = run_id or uuid.uuid4().hex
    if not re.fullmatch(r"[a-fA-F0-9]{1,64}", run_id):
        raise ValueError("Invalid production run identifier")
    frame_dir = project_dir / "renders" / "blender" / run_id
    frame_dir.mkdir(parents=True, exist_ok=True)
    # A render consumes the validated manifest snapshot associated with this run.
    # Do not rely on an older project manifest file at render time: callers may
    # render a validated in-memory revision, and queued jobs must be reproducible.
    manifest_path = frame_dir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest.model_dump(mode="json"), ensure_ascii=False, indent=2), encoding="utf-8")
    image_asset_paths: dict[str, str] = {}
    data_root = data_dir.resolve()
    for asset_id, raw_path in (image_assets or {}).items():
        path = Path(raw_path).resolve()
        if data_root not in path.parents or not path.is_file():
            raise ValueError(f"Image asset {asset_id!r} must be a file within the RAYVIDZ data directory")
        image_asset_paths[str(asset_id)] = str(path)
    asset_paths_path = frame_dir / "asset-paths.json"
    asset_paths_path.write_text(json.dumps(image_asset_paths, ensure_ascii=False, indent=2), encoding="utf-8")
    manifest_frames = round(max(scene.start + scene.duration for scene in manifest.scenes) * manifest.output.fps)
    if frame_limit is not None and not 1 <= frame_limit <= manifest_frames:
        raise ValueError("Render frame limit must fit within the manifest timeline")
    blend_file = project_dir / "source" / "scene.blend"
    blend_file.parent.mkdir(parents=True, exist_ok=True)
    worker_script = Path(__file__).resolve().parents[1] / "blender_worker.py"
    command = [
        blender_path, "--background", "--factory-startup", "--python-exit-code", "1",
        "--python", str(worker_script), "--", "--manifest", str(manifest_path), "--frames", str(frame_dir),
        "--blend-file", str(blend_file), "--profile", profile,
        "--asset-paths", str(asset_paths_path),
    ]
    if frame_limit is not None:
        command.extend(["--frame-limit", str(frame_limit)])
    process = subprocess.Popen(command, cwd=str(project_dir), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace", bufsize=1)
    lines: queue.Queue[str | None] = queue.Queue()

    def read_output() -> None:
        assert process.stdout is not None
        try:
            for line in process.stdout:
                lines.put(line.rstrip())
        finally:
            lines.put(None)

    reader = threading.Thread(target=read_output, name="rayvidz-blender-output", daemon=True)
    reader.start()
    deadline = time.monotonic() + timeout
    log_tail: list[str] = []
    closed = False
    try:
        while not closed or process.poll() is None:
            if time.monotonic() > deadline:
                raise TimeoutError("Blender render exceeded its configured time limit")
            try:
                line = lines.get(timeout=0.2)
            except queue.Empty:
                continue
            if line is None:
                closed = True
                continue
            log_tail.append(line)
            del log_tail[:-80]
            if line.startswith("RAYVIDZ_PROGRESS ") and progress:
                parts = line.split(" ", 2)
                if len(parts) == 3:
                    try:
                        progress(max(0, min(100, int(parts[1]))), parts[2])
                    except ValueError:
                        pass
    except BaseException:
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=10)
        reader.join(timeout=2)
        raise
    return_code = process.wait()
    reader.join(timeout=2)
    if return_code:
        details = "\n".join(log_tail)[-4000:]
        raise RuntimeError(f"Blender exited with status {return_code}:\n{details}")
    frames = sorted(frame_dir.glob("frame_*.png"))
    expected = min(manifest_frames, frame_limit) if frame_limit is not None else manifest_frames
    if len(frames) != expected:
        raise RuntimeError(f"Blender rendered {len(frames)} frames; the manifest requires {expected}")
    return {"frame_dir": str(frame_dir), "frame_count": len(frames), "log_tail": log_tail}
