from __future__ import annotations

import json
import html as html_lib
import os
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any


class HyperFramesUnavailable(RuntimeError):
    pass


def cli_path() -> str | None:
    configured = os.environ.get("HYPERFRAMES_PATH")
    if configured and Path(configured).is_file():
        return str(Path(configured).resolve())
    bundled = Path(__file__).resolve().parents[3] / "tools/hyperframes/node_modules/hyperframes/bin/hyperframes.mjs"
    return str(bundled) if bundled.is_file() else shutil.which("hyperframes") or shutil.which("hyperframes.cmd")


def node_path() -> str | None:
    node = os.environ.get("NODE_PATH") or shutil.which("node")
    if node:
        return node
    packages = Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft/WinGet/Packages"
    candidates = [Path(__file__).resolve().parents[3] / "frontend/node.exe", *packages.glob("OpenJS.NodeJS*/node-v*/node.exe")]
    return next((str(candidate) for candidate in candidates if candidate.is_file()), None)


def ffmpeg_path() -> str | None:
    from backend.main import ffmpeg_binary
    return ffmpeg_binary()


def available() -> bool:
    cli = cli_path()
    node = node_path()
    ffmpeg = ffmpeg_path()
    if not cli or not node or not ffmpeg:
        return False
    try:
        result = subprocess.run([node, "--version"], capture_output=True, text=True, timeout=4, check=False)
        match = re.search(r"(?:v)?(\d+)", (result.stdout or result.stderr).strip())
        ffmpeg_result = subprocess.run([ffmpeg, "-version"], capture_output=True, text=True, timeout=4, check=False)
        return result.returncode == 0 and bool(match) and int(match.group(1)) >= 22 and ffmpeg_result.returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def run_render(project_dir: Path, output: Path, *, timeout: int = 7200) -> dict[str, Any]:
    cli = cli_path()
    node = node_path()
    ffmpeg = ffmpeg_path()
    if not cli or not node or not ffmpeg:
        raise HyperFramesUnavailable("HyperFrames rendering requires its CLI, Node.js 22+, and FFmpeg")
    project_dir = project_dir.resolve(strict=True)
    project_id = project_dir.parent.name
    if (project_dir.name != "hyperframes" or not re.fullmatch(r"[a-fA-F0-9]{32}", project_id)
            or project_dir.parent.parent.name != "projects" or project_dir.parent.parent.parent.name != "production"):
        raise ValueError("HyperFrames project must be inside the RAYVIDZ project workspace")
    output.parent.mkdir(parents=True, exist_ok=True)
    command = ([node, cli] if cli.endswith(".mjs") else [cli]) + ["render", "--output", str(output.resolve())]
    environment = os.environ.copy()
    environment["HYPERFRAMES_NO_TELEMETRY"] = "1"
    path_entries = [str(Path(node).resolve().parent), str(Path(ffmpeg).resolve().parent)]
    environment["PATH"] = os.pathsep.join(path_entries + [environment.get("PATH", "")])
    if os.name == "nt" and cli.lower().endswith((".cmd", ".bat")):
        runner = os.environ.get("COMSPEC", "cmd.exe")
        invocation = [runner, "/d", "/s", "/c", subprocess.list2cmdline(command)]
    else:
        invocation = command
    try:
        result = subprocess.run(invocation, cwd=project_dir, env=environment, capture_output=True, text=True, timeout=timeout, check=False)
    except subprocess.TimeoutExpired as exc:
        raise TimeoutError("HyperFrames composition exceeded its render timeout") from exc
    if result.returncode:
        details = (result.stderr or result.stdout or "HyperFrames exited with an error")[-2000:]
        raise RuntimeError(f"HyperFrames render failed: {details}")
    if not output.is_file() or output.stat().st_size == 0:
        raise RuntimeError("HyperFrames completed without writing the requested video")
    return {"output": str(output), "stdout": result.stdout[-2000:], "stderr": result.stderr[-2000:]}


def write_composition(
    project_dir: Path, *, width: int, height: int, fps: int, duration: float,
    clips: list[dict[str, Any]], captions: list[dict[str, Any]] | None = None,
    effects: list[dict[str, Any]] | None = None,
) -> Path:
    """Write a deterministic HyperFrames composition using its timeline contract."""
    project_dir.mkdir(parents=True, exist_ok=True)
    clips_html = []
    for index, clip in enumerate(clips):
        source = str(clip.get("src", "")).replace("\\", "/")
        source_path = Path(source)
        if (not source or "://" in source or source_path.is_absolute() or ".." in source_path.parts
                or source_path.suffix.lower() not in {".mp4", ".webm", ".mov", ".png", ".jpg", ".jpeg"}):
            raise ValueError("Composition clip source must be a project-relative path")
        source_resolved = (project_dir / source_path).resolve()
        if project_dir.resolve() not in source_resolved.parents or not source_resolved.is_file():
            raise ValueError("Composition clip must be a stored file inside the project workspace")
        source = html_lib.escape(source, quote=True)
        start = max(0.0, float(clip.get("start", 0)))
        length = min(float(duration), max(0.01, float(clip.get("duration", duration))))
        muted = "muted" if clip.get("muted", True) else ""
        clips_html.append(
            f'<video id="clip-{index}" class="clip" data-start="{start:.4f}" data-duration="{length:.4f}" '
            f'data-track-index="{index}" src="{source}" {muted} playsinline></video>'
        )
    caption_html, caption_script = [], []
    for index, cue in enumerate(captions or []):
        start = max(0.0, float(cue.get("start", 0)))
        end = max(start + 0.01, float(cue.get("end", start + 0.01)))
        text = html_lib.escape(str(cue.get("text", "")), quote=False)
        style = str(cue.get("style", "meme"))
        if style not in {"meme", "subtitle", "title"}:
            raise ValueError("Caption style must be meme, subtitle, or title")
        top = "12%" if style == "title" else "auto"
        bottom = "auto" if style == "title" else ("8%" if style == "subtitle" else "13%")
        caption_html.append(f'<div id="caption-{index}" class="caption" style="top:{top};bottom:{bottom}">{text}</div>')
        caption_script.append(
            f'captionTL.set("#caption-{index}",{{opacity:0}},0);'
            f'captionTL.to("#caption-{index}",{{opacity:1,duration:0.12}}, {start:.4f});'
            f'captionTL.to("#caption-{index}",{{opacity:0,duration:0.12}}, {max(start, end - 0.12):.4f});'
        )
    effect_html, effect_script = [], []
    for index, effect in enumerate(effects or []):
        start = max(0.0, float(effect.get("start", 0)))
        end = max(start + 0.01, float(effect.get("end", start + 0.01)))
        params = effect.get("parameters", {})
        kind = effect.get("kind")
        if kind == "shake":
            amplitude = max(0, min(80, float(params.get("amplitude", 14))))
            effect_script.append(
                f'fxTL.fromTo("#stage",{{x:0,y:0}},{{x:{amplitude:.2f},y:{amplitude * .58:.2f},'
                f'duration:0.06,repeat:{max(1, min(40, round((end-start)*30/2)))},yoyo:true,ease:"sine.inOut"}},{start:.4f});'
            )
        elif kind == "zoom":
            factor = max(1.0, min(1.5, float(params.get("factor", 1.06))))
            effect_script.append(
                f'fxTL.fromTo("#stage",{{scale:1}},{{scale:{factor:.4f},duration:{end-start:.4f},ease:"none"}},{start:.4f});'
            )
        elif kind == "flash":
            overlay_id = f"flash-{index}"
            intensity = max(0.0, min(1.0, float(params.get("intensity", 0.45))))
            effect_html.append(f'<div id="{overlay_id}" class="flash" style="opacity:0"></div>')
            effect_script.append(
                f'fxTL.fromTo("#{overlay_id}",{{opacity:0}},{{opacity:{intensity:.4f},duration:0.04,'
                f'yoyo:true,repeat:1,ease:"none"}},{start:.4f});'
            )
        elif kind == "fade":
            effect_script.append(
                f'fxTL.fromTo("#stage",{{opacity:0}},{{opacity:1,duration:{min(.5,end-start):.4f},ease:"none"}},{start:.4f});'
                f'fxTL.to("#stage",{{opacity:0,duration:{min(.5,end-start):.4f},ease:"none"}},{max(start,end-.5):.4f});'
            )
    length = max(0.01, float(duration))
    document = f'''<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<style>
*{{box-sizing:border-box}}html,body{{margin:0;width:100%;height:100%;overflow:hidden;background:#080b13;color:white}}
*[data-composition-id="rayvidz-main"]{{position:relative;width:100%;height:100%;overflow:hidden}}
.clip{{position:absolute;inset:0;width:100%;height:100%;object-fit:cover}}
.caption{{position:absolute;left:5%;right:5%;text-align:center;font:900 clamp(26px,5.4vw,82px)/1.08 system-ui,sans-serif;
color:white;letter-spacing:.02em;-webkit-text-stroke:2px #101521;text-shadow:0 5px 0 #131722,0 10px 25px #000;opacity:0}}
.flash{{position:absolute;inset:0;background:white;pointer-events:none;z-index:100}}
</style></head><body>
<main id="rayvidz-main" data-composition-id="rayvidz-main" data-start="0" data-duration="{length:.4f}"
 data-width="{int(width)}" data-height="{int(height)}" data-fps="{int(fps)}">
<div id="stage">{''.join(clips_html)}{''.join(effect_html)}
<div id="rayvidz-captions" data-composition-id="rayvidz-captions" data-start="0" data-track-index="{len(clips)+1}"
 data-width="{int(width)}" data-height="{int(height)}" data-timeline-role="captions" data-caption-root="true">
{''.join(caption_html)}
<script>const captionTL=gsap.timeline({{paused:true}});{''.join(caption_script)}
captionTL.to({{}},{{duration:{length:.4f}}},0);window.__timelines["rayvidz-captions"]=captionTL;</script>
</div>
</div>
<script>const fxTL=gsap.timeline({{paused:true}});{''.join(effect_script)}
fxTL.to({{}},{{duration:{length:.4f}}},0);window.__timelines["rayvidz-main"]=fxTL;</script>
</main></body></html>'''
    path = project_dir / "index.html"
    path.write_text(document, encoding="utf-8")
    return path
