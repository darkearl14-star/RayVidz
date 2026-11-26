from __future__ import annotations

import json
import math
import subprocess
from pathlib import Path
from typing import Any

import av

from .schema import ProductionManifest


def audit_manifest(manifest: ProductionManifest) -> dict[str, Any]:
    """Check script-driven timelines before rendering and return reviewable QC findings."""
    fps = manifest.output.fps
    duration = max(scene.start + scene.duration for scene in manifest.scenes)
    total_frames = round(duration * fps)
    creative = bool(manifest.generation_settings.get("creative_script_id"))
    issues: list[str] = []
    warnings: list[str] = []
    captions = [cue for scene in manifest.scenes for shot in scene.shots for cue in shot.captions]
    dialogues = [cue for scene in manifest.scenes for shot in scene.shots for cue in shot.dialogue]
    shot_audio = [cue for scene in manifest.scenes for shot in scene.shots for cue in shot.audio]
    audio = [*manifest.audio, *shot_audio]
    sfx = [cue for cue in audio if cue.kind == "sfx"]

    if not captions:
        (issues if creative else warnings).append("No timed captions are present")
    if creative and manifest.generation_settings.get("include_sound_effects") and not sfx:
        issues.append("Sound effects are enabled but no sound-effect cues are present")
    if dialogues and not any(cue.kind in {"dialogue", "narration", "asset"} and (cue.text or cue.asset_id) for cue in audio):
        warnings.append("Dialogue is captioned, but no dialogue or narration audio is attached")

    for cue in captions:
        start = cue.start_frame if cue.start_frame is not None else round(cue.start * fps)
        end = cue.end_frame if cue.end_frame is not None else round(cue.end * fps)
        if start < 0 or end > total_frames or end <= start:
            issues.append(f"Caption {cue.id!r} falls outside the {total_frames}-frame video")
        if abs(cue.start * fps - start) > .51 or abs(cue.end * fps - end) > .51:
            issues.append(f"Caption {cue.id!r} seconds and frame boundaries disagree")
        if not .02 <= cue.safe_margin <= .25:
            issues.append(f"Caption {cue.id!r} has an unsafe visible-frame margin")

    for cue in audio:
        start = cue.start_frame if cue.start_frame is not None else round(cue.start * fps)
        end = start + (cue.duration_frames if cue.duration_frames is not None else round(cue.duration * fps))
        if start < 0 or start >= total_frames or end <= start or end > total_frames:
            issues.append(f"Audio cue {cue.cue or cue.kind!r} falls outside the video timeline")
        if cue.start_frame is not None and abs(cue.start * fps - cue.start_frame) > .51:
            issues.append(f"Audio cue {cue.cue or cue.kind!r} seconds and frame start disagree")
        if cue.required and cue.kind == "sfx" and not cue.cue.strip():
            issues.append("A required sound-effect cue has no effect description")

    if creative:
        expected_scene_start = 0
        for scene in manifest.scenes:
            scene_start = round(scene.start * fps)
            scene_end = round((scene.start + scene.duration) * fps)
            if scene_start != expected_scene_start:
                issues.append(f"Scene {scene.id!r} does not begin at the previous scene's end frame")
            expected_shot_start = scene_start
            for shot in sorted(scene.shots, key=lambda item: item.start):
                shot_start = round(shot.start * fps)
                shot_frames = round(shot.duration * fps)
                if shot_start != expected_shot_start:
                    issues.append(f"Shot {shot.id!r} has a gap or overlap in the scene timeline")
                expected_shot_start = shot_start + shot_frames
            if expected_shot_start != scene_end:
                issues.append(f"Shots in scene {scene.id!r} do not add up to its duration")
            expected_scene_start = scene_end
        if expected_scene_start != total_frames:
            issues.append(f"Creative storyboard occupies {expected_scene_start} frames; expected {total_frames}")

    if manifest.generation_settings.get("compiler_version"):
        character_names = {item.id: f"{item.name} {item.canonical_appearance}".lower() for item in manifest.characters}
        boss_ids = {
            item.id for item in manifest.characters
            if any(word in character_names[item.id] for word in ("boss", "monster", "villain", "ogre", "giant"))
        }
        hero_ids = {item.id for item in manifest.characters if item.id not in boss_ids}
        all_audio = [*manifest.audio, *(cue for item in manifest.scenes for shot in item.shots for cue in shot.audio)]
        audio_cues = {cue.cue.strip().lower().replace(" ", "_") for cue in all_audio if cue.kind == "sfx"}
        def reaches_plate(action: Any, plate: Any) -> bool:
            destination = action.parameters.get("destination")
            if not isinstance(destination, (list, tuple)) or len(destination) != 3:
                return False
            try:
                return math.dist(tuple(float(value) for value in destination), plate.location) < 1.2
            except (TypeError, ValueError):
                return False
        for scene in manifest.scenes:
            for shot in scene.shots:
                staged = {item.character_id for item in shot.character_staging if item.visible}
                if set(shot.character_ids) - staged:
                    issues.append(f"Shot {shot.id!r} has visible characters without explicit staging")
                actions = {item.action for item in shot.animation}
                actions_by_target: dict[str, list[Any]] = {}
                for action in shot.animation:
                    actions_by_target.setdefault(action.target_id, []).append(action)
                for event in shot.required_visual_events:
                    base_event = event.split(":", 1)[0]
                    hero_runs = [action for character_id in hero_ids for action in actions_by_target.get(character_id, []) if action.action == "run"]
                    boss_runs = [action for character_id in boss_ids for action in actions_by_target.get(character_id, []) if action.action == "run"]
                    hero_run_is_actionable = bool(hero_runs) and all(action.parameters.get("destination") for action in hero_runs)
                    boss_run_is_actionable = bool(boss_runs) and all(action.parameters.get("destination") for action in boss_runs)
                    visible_boss_ids = boss_ids.intersection(staged)
                    panic_chase_is_covered = (
                        hero_run_is_actionable
                        and "frightened_reaction" in actions
                        and (not visible_boss_ids or boss_run_is_actionable)
                    )
                    movement_actions = [action for action in shot.animation if action.action in {"walk", "run"}]
                    door_ids = {asset.id for asset in scene.environment if asset.kind == "door"}
                    plate_ids = {asset.id for asset in scene.environment if asset.metadata.get("interactive_kind") == "pressure_plate" or asset.id == "pressure_plate"}
                    plate_surfaces = [asset for asset in scene.environment if asset.id in plate_ids]
                    glowing_plate = any(asset.scale[2] <= .15 and asset.emissive >= .8 for asset in plate_surfaces)
                    plate_movements = [
                        action for character_id in hero_ids for action in actions_by_target.get(character_id, [])
                        if action.action in {"walk", "run"} and isinstance(action.parameters.get("destination"), (list, tuple))
                        and any(reaches_plate(action, asset) for asset in scene.environment if asset.id in plate_ids)
                    ]
                    plate_interacts = [
                        action for character_id in hero_ids for action in actions_by_target.get(character_id, [])
                        if action.action == "interact" and action.parameters.get("target_id") in plate_ids
                    ]
                    trap_actions = [action for plate_id in plate_ids for action in actions_by_target.get(plate_id, []) if action.action == "activate_trap"]
                    boss_recoils = [action for character_id in boss_ids for action in actions_by_target.get(character_id, []) if action.action == "recoil"]
                    boss_falls = [action for character_id in boss_ids for action in actions_by_target.get(character_id, []) if action.action in {"fall", "defeat"}]
                    boss_reveal_staging = [item for item in shot.character_staging if item.character_id in boss_ids and item.visible and min(item.scale) >= 3.0]
                    covered = {
                        "approach": any(action.parameters.get("destination") for action in movement_actions),
                        "door_open": any(action.action == "open_door" and action.target_id in door_ids for action in shot.animation),
                        "boss_reveal": bool(boss_reveal_staging) and any(action.target_id in boss_ids and action.action in {"walk", "run"} and action.parameters.get("destination") for action in shot.animation),
                        "panic_chase": panic_chase_is_covered,
                        "stumble": "stumble" in actions,
                        "fall": any(action.target_id in boss_ids and action.action in {"fall", "defeat"} for action in shot.animation) if boss_ids else bool(actions & {"fall", "defeat"}),
                        "trap_trigger": bool(plate_ids and glowing_plate and plate_movements and plate_interacts and trap_actions and boss_recoils and boss_falls and any(
                            recoil.target_id == fall.target_id and recoil.start + recoil.duration <= fall.start + .001
                            for recoil in boss_recoils for fall in boss_falls
                        )),
                        "victory": any(action.target_id in hero_ids and action.action == "celebration" for action in shot.animation) and any(
                            asset.metadata.get("visual_role") == "victory_particle" for asset in scene.environment
                        ),
                    }.get(base_event)
                    if covered is None:
                        issues.append(f"Shot {shot.id!r} requires unknown visual event {event!r}")
                    elif not covered:
                        issues.append(f"Shot {shot.id!r} does not compile required event {event!r} into a supported action or visible subject")
                    if base_event in {"door_open", "boss_reveal", "panic_chase", "trap_trigger", "fall", "victory"}:
                        expected_sound = {
                            "door_open": "door_creak", "boss_reveal": "boss_roar", "panic_chase": "footstep",
                            "trap_trigger": "trap_activation", "fall": "impact", "victory": "victory",
                        }[base_event]
                        if manifest.generation_settings.get("include_sound_effects") and expected_sound not in audio_cues:
                            issues.append(f"Shot {shot.id!r} requires the {expected_sound!r} sound cue for {base_event}")
        if manifest.generation_settings.get("include_music") and not any(cue.kind == "music" for cue in all_audio):
            issues.append("Music is enabled but no music-bed cue is present")

    return {
        "ok": not issues,
        "fps": fps,
        "total_frames": total_frames,
        "caption_count": len(captions),
        "dialogue_cue_count": len(dialogues),
        "audio_cue_count": len(audio),
        "sound_effect_count": len(sfx),
        "issues": issues,
        "warnings": warnings,
    }


def create_contact_sheet(
    frame_directory: Path, destination: Path, *, fps: int, total_frames: int, ffmpeg_path: str | None,
    columns: int = 5, cell_width: int = 384, cell_height: int = 216,
) -> dict[str, Any]:
    """Create five representative native-render frames with the installed FFmpeg binary."""
    if not ffmpeg_path:
        return {"ok": False, "path": str(destination), "error": "FFmpeg was not found"}
    destination.parent.mkdir(parents=True, exist_ok=True)
    fractions = [0.10, 0.30, 0.50, 0.70, 0.90]
    frame_numbers = sorted({max(0, min(total_frames - 1, round((total_frames - 1) * fraction))) for fraction in fractions})
    selection = "+".join(f"eq(n,{number})" for number in frame_numbers)
    filter_graph = f"select='{selection}',scale={cell_width}:{cell_height},tile={columns}x1"
    command = [
        ffmpeg_path, "-hide_banner", "-loglevel", "error", "-framerate", str(fps),
        "-i", str(frame_directory / "frame_%06d.png"), "-vf", filter_graph,
        "-frames:v", "1", "-y", str(destination),
    ]
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=180, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"ok": False, "path": str(destination), "error": str(exc), "command": command}
    if result.returncode != 0 or not destination.is_file() or destination.stat().st_size == 0:
        return {"ok": False, "path": str(destination), "error": (result.stderr or result.stdout)[-1000:], "command": command}
    return {"ok": True, "path": str(destination), "frame_numbers": frame_numbers, "width": cell_width * columns, "height": cell_height}


def validate_mp4(
    video_path: Path, *, expected_width: int | None = None, expected_height: int | None = None,
    expected_fps: int | None = None, expected_frames: int | None = None,
    expected_duration: float | None = None, expected_video_codec: str = "h264",
    expected_audio: bool | None = None,
) -> dict[str, Any]:
    issues: list[str] = []
    if not video_path.is_file() or video_path.stat().st_size == 0:
        return {"ok": False, "issues": ["Output MP4 is missing or empty"], "path": str(video_path)}
    try:
        container = av.open(str(video_path), mode="r")
    except Exception as exc:
        return {"ok": False, "issues": [f"MP4 could not be opened: {exc}"], "path": str(video_path)}
    try:
        video = next((stream for stream in container.streams if stream.type == "video"), None)
        audio = next((stream for stream in container.streams if stream.type == "audio"), None)
        if video is None:
            return {"ok": False, "issues": ["No video stream was found"], "path": str(video_path)}
        width, height = int(video.codec_context.width), int(video.codec_context.height)
        rate = video.average_rate or video.base_rate
        fps = float(rate) if rate else None
        codec = str(video.codec_context.name or "")
        frame_count, samples = 0, {}
        sample_points = ({0, expected_frames // 4, expected_frames // 2, (expected_frames * 3) // 4, expected_frames - 1}
                         if expected_frames else set())
        for frame in container.decode(video=0):
            if frame_count in sample_points:
                samples[frame_count] = float(frame.to_ndarray(format="gray").mean())
            frame_count += 1
        duration = frame_count / fps if fps else None
        audio_duration = audio_codec = None
        if audio is not None:
            audio_codec = str(audio.codec_context.name or "")
            if audio.duration is not None and audio.time_base is not None:
                audio_duration = float(audio.duration * audio.time_base)
            elif audio.codec_context.duration is not None and audio.codec_context.time_base is not None:
                audio_duration = float(audio.codec_context.duration * audio.codec_context.time_base)
        if expected_width is not None and width != expected_width:
            issues.append(f"Expected width {expected_width}, got {width}")
        if expected_height is not None and height != expected_height:
            issues.append(f"Expected height {expected_height}, got {height}")
        if expected_fps is not None and (fps is None or abs(fps - expected_fps) > .01):
            issues.append(f"Expected {expected_fps} fps, got {fps}")
        if expected_frames is not None and frame_count != expected_frames:
            issues.append(f"Expected {expected_frames} decoded frames, got {frame_count}")
        tolerance = max(.001, .5 / (expected_fps or fps or 30))
        if expected_duration is not None and (duration is None or abs(duration - expected_duration) > tolerance):
            issues.append(f"Expected duration {expected_duration:.3f}s, got {duration}")
        if codec != expected_video_codec:
            issues.append(f"Expected {expected_video_codec} video codec, got {codec or 'unknown'}")
        if expected_audio is True and audio is None:
            issues.append("Expected an audio stream but none was found")
        if expected_audio is False and audio is not None:
            issues.append("Unexpected audio stream found")
        black = [number for number, mean in samples.items() if mean < .5]
        if black:
            issues.append(f"Completely black sampled frames: {black}")
        if audio_duration is not None and duration is not None and abs(audio_duration - duration) > .12:
            issues.append(f"Audio/video duration mismatch: {audio_duration:.3f}s audio, {duration:.3f}s video")
        return {
            "ok": not issues, "path": str(video_path), "size_bytes": video_path.stat().st_size,
            "width": width, "height": height, "fps": fps, "frame_count": frame_count,
            "duration_seconds": duration, "video_codec": codec, "audio_codec": audio_codec,
            "audio_duration_seconds": audio_duration, "sampled_frame_luma": samples, "issues": issues,
        }
    except Exception as exc:
        return {"ok": False, "path": str(video_path), "issues": [f"Video decoding or validation failed: {exc}"]}
    finally:
        container.close()


def write_report(destination: Path, report: dict[str, Any]) -> Path:
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return destination
