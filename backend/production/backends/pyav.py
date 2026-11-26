from __future__ import annotations

import os
from collections.abc import Callable
from fractions import Fraction
from pathlib import Path
from typing import Any

import av
import numpy as np

from ..schema import ProductionManifest


AUDIO_SAMPLE_RATE = 48_000


# A compact, block-style 5x7 font keeps caption rendering dependency-free.
_FONT = {
    "A":"01110/10001/10001/11111/10001/10001/10001", "B":"11110/10001/10001/11110/10001/10001/11110",
    "C":"01111/10000/10000/10000/10000/10000/01111", "D":"11110/10001/10001/10001/10001/10001/11110",
    "E":"11111/10000/10000/11110/10000/10000/11111", "F":"11111/10000/10000/11110/10000/10000/10000",
    "G":"01111/10000/10000/10111/10001/10001/01111", "H":"10001/10001/10001/11111/10001/10001/10001",
    "I":"11111/00100/00100/00100/00100/00100/11111", "J":"00111/00010/00010/00010/10010/10010/01100",
    "K":"10001/10010/10100/11000/10100/10010/10001", "L":"10000/10000/10000/10000/10000/10000/11111",
    "M":"10001/11011/10101/10101/10001/10001/10001", "N":"10001/11001/10101/10011/10001/10001/10001",
    "O":"01110/10001/10001/10001/10001/10001/01110", "P":"11110/10001/10001/11110/10000/10000/10000",
    "Q":"01110/10001/10001/10001/10101/10010/01101", "R":"11110/10001/10001/11110/10100/10010/10001",
    "S":"01111/10000/10000/01110/00001/00001/11110", "T":"11111/00100/00100/00100/00100/00100/00100",
    "U":"10001/10001/10001/10001/10001/10001/01110", "V":"10001/10001/10001/10001/10001/01010/00100",
    "W":"10001/10001/10001/10101/10101/10101/01010", "X":"10001/10001/01010/00100/01010/10001/10001",
    "Y":"10001/10001/01010/00100/00100/00100/00100", "Z":"11111/00001/00010/00100/01000/10000/11111",
    "0":"01110/10001/10011/10101/11001/10001/01110", "1":"00100/01100/00100/00100/00100/00100/01110",
    "2":"01110/10001/00001/00010/00100/01000/11111", "3":"11110/00001/00001/01110/00001/00001/11110",
    "4":"00010/00110/01010/10010/11111/00010/00010", "5":"11111/10000/10000/11110/00001/00001/11110",
    "6":"01110/10000/10000/11110/10001/10001/01110", "7":"11111/00001/00010/00100/01000/01000/01000",
    "8":"01110/10001/10001/01110/10001/10001/01110", "9":"01110/10001/10001/01111/00001/00001/01110",
    " ":"00000/00000/00000/00000/00000/00000/00000", "!":"00100/00100/00100/00100/00100/00000/00100",
    "?":"01110/10001/00001/00010/00100/00000/00100", ".":"00000/00000/00000/00000/00000/00110/00110",
    ",":"00000/00000/00000/00000/00110/00110/00100", "-":"00000/00000/00000/11111/00000/00000/00000",
    "'":"00100/00100/00010/00000/00000/00000/00000", ":":"00000/00110/00110/00000/00110/00110/00000",
    "a":"00000/00000/01110/00001/01111/10001/01111", "b":"10000/10000/10110/11001/10001/10001/11110",
    "c":"00000/00000/01110/10001/10000/10001/01110", "d":"00001/00001/01101/10011/10001/10001/01111",
    "e":"00000/00000/01110/10001/11111/10000/01111", "f":"00110/01001/01000/11100/01000/01000/01000",
    "g":"00000/00000/01111/10001/01111/00001/01110", "h":"10000/10000/10110/11001/10001/10001/10001",
    "i":"00100/00000/01100/00100/00100/00100/01110", "j":"00010/00000/00110/00010/00010/10010/01100",
    "k":"10000/10000/10010/10100/11000/10100/10010", "l":"01100/00100/00100/00100/00100/00100/01110",
    "m":"00000/00000/11010/10101/10101/10101/10101", "n":"00000/00000/10110/11001/10001/10001/10001",
    "o":"00000/00000/01110/10001/10001/10001/01110", "p":"00000/00000/11110/10001/11110/10000/10000",
    "q":"00000/00000/01111/10001/01111/00001/00001", "r":"00000/00000/10110/11001/10000/10000/10000",
    "s":"00000/00000/01111/10000/01110/00001/11110", "t":"01000/01000/11100/01000/01000/01001/00110",
    "u":"00000/00000/10001/10001/10001/10011/01101", "v":"00000/00000/10001/10001/10001/01010/00100",
    "w":"00000/00000/10001/10001/10101/10101/01010", "x":"00000/00000/10001/01010/00100/01010/10001",
    "y":"00000/00000/10001/10001/01111/00001/01110", "z":"00000/00000/11111/00010/00100/01000/11111",
}


def _rgb(value: str, fallback: tuple[int, int, int]) -> tuple[int, int, int]:
    try:
        return tuple(int(value[index:index+2], 16) for index in (1, 3, 5))
    except (TypeError, ValueError, IndexError):
        return fallback


def _draw_caption(image: np.ndarray, cue: dict[str, Any], progress: float = 0.0, now_seconds: float | None = None) -> None:
    height, width, _ = image.shape
    kid_caption = cue.get("font") == "kid"
    full_text = str(cue.get("text", ""))
    if not kid_caption:
        full_text = full_text.upper()
    animation = cue.get("animation", "none")
    progress = max(0.0, min(1.0, float(progress)))
    if animation == "typewriter" and full_text:
        full_text = full_text[:max(1, round(len(full_text) * progress))]
    lines = full_text.splitlines() or [full_text]
    margin_fraction = float(cue.get("safe_margin", .06))
    margin_fraction = max(.02, min(.25, margin_fraction))
    safe_x, safe_y = round(width * margin_fraction), round(height * margin_fraction)
    max_chars = 17 if kid_caption else max(8, int((width - safe_x * 2) / 16))
    if len(lines) == 1 and len(lines[0]) > max_chars:
        lines, current = [], ""
        for word in full_text.split():
            if current and len(current) + len(word) + 1 > max_chars:
                lines.append(current)
                current = word
            else:
                current = f"{current} {word}".strip()
        if current:
            lines.append(current)
    longest = max((len(line) for line in lines), default=1)
    requested = max(2, round(int(cue.get("font_size", 84)) / 7))
    scale = max(2, min(requested, (width - safe_x * 2) // max(1, longest * 6), (height - safe_y * 2) // max(1, len(lines) * 10), 24))
    if animation == "pop":
        scale = max(2, round(scale * (.78 + .22 * min(1.0, progress * 5))))
    cell = 6 * scale
    block_width = max((len(line) * cell - scale for line in lines), default=0)
    block_height = len(lines) * 9 * scale
    position = cue.get("position", "auto")
    style = cue.get("style", "meme")
    if position == "auto":
        position = "top" if style == "title" else "center" if style == "reaction" else "lower_third"
    if position == "top":
        y0 = safe_y + 6 * scale
    elif position == "center":
        y0 = (height - block_height) // 2
    elif position == "lower_third":
        y0 = min(height - safe_y - block_height, int(height * .66) - block_height // 2)
    else:
        y0 = height - safe_y - block_height - 4 * scale
    x0 = (width - block_width) // 2
    outline = _rgb(str(cue.get("outline_color", "#080C14")), (8, 12, 20))
    fill = _rgb(str(cue.get("color", "#FFFFFA")), (255, 255, 250))
    outline_width = max(0, min(16, int(cue.get("outline_width", 2))))
    shadow = bool(cue.get("shadow", True))
    alpha = max(0.0, min(1.0, progress * 4 if animation == "fade" else 1.0))
    left, top = max(safe_x, x0 - 9 * scale), max(safe_y, y0 - 6 * scale)
    right, bottom = min(width - safe_x, x0 + block_width + 9 * scale), min(height - safe_y, y0 + block_height + 6 * scale)
    if right > left and bottom > top:
        crop = image[top:bottom, left:right]
        if kid_caption:
            accent = np.asarray((61, 215, 186), dtype=np.float32)
            panel = np.asarray((10, 22, 39), dtype=np.float32)
            border = max(2, scale // 2)
            crop[:] = (crop.astype(np.float32) * .10 + accent * .90).astype(np.uint8)
            inner = crop[border:-border, border:-border]
            if inner.size:
                inner[:] = (inner.astype(np.float32) * .12 + panel * .88).astype(np.uint8)
        else:
            image[top:bottom, left:right] = (crop.astype(np.float32) * .34).astype(np.uint8)
    words = full_text.split()
    total_words = max(1, len(words))
    active_word = min(total_words - 1, int(progress * total_words))
    timed_words = cue.get("word_timings") or []
    if animation == "karaoke" and now_seconds is not None and timed_words:
        active_word = -1
        absolute_start = float(cue.get("start", 0.0) or 0.0)
        elapsed = now_seconds - absolute_start
        for word_index, timing in enumerate(timed_words):
            try:
                if float(timing["start"]) <= elapsed < float(timing["end"]):
                    active_word = word_index
                    break
            except (KeyError, TypeError, ValueError):
                continue
    word_cursor = 0
    for line_index, line in enumerate(lines):
        cursor = (width - (len(line) * cell - scale)) // 2
        line_word_indices: list[int] = []
        line_word = word_cursor
        for character in line:
            line_word_indices.append(line_word)
            if character.isspace():
                line_word += 1
        word_cursor += len(line.split())
        for char_index, character in enumerate(line):
            rows = _FONT.get(character, _FONT["?"]).split("/")
            highlighted = animation == "karaoke" and char_index < len(line_word_indices) and line_word_indices[char_index] == active_word
            character_color = (255, 204, 74) if highlighted else fill
            for row, bits in enumerate(rows):
                for column, bit in enumerate(bits):
                    if bit == "1":
                        px, py = cursor + column * scale, y0 + line_index * 9 * scale + row * scale
                        if shadow:
                            sx, sy = px + max(2, scale // 3), py + max(2, scale // 3)
                            image[sy:min(height-safe_y, sy+scale), sx:min(width-safe_x, sx+scale)] = (0, 0, 0)
                        if outline_width:
                            width_px = max(1, round(outline_width * scale / 4))
                            y1, y2 = max(safe_y, py-width_px), min(height-safe_y, py+scale+width_px)
                            x1, x2 = max(safe_x, px-width_px), min(width-safe_x, px+scale+width_px)
                            destination = image[y1:y2, x1:x2].astype(np.float32)
                            image[y1:y2, x1:x2] = (destination * (1-alpha) + np.asarray(outline, dtype=np.float32) * alpha).astype(np.uint8)
                        y1, y2 = max(safe_y, py), min(height-safe_y, py+scale)
                        x1, x2 = max(safe_x, px), min(width-safe_x, px+scale)
                        destination = image[y1:y2, x1:x2].astype(np.float32)
                        image[y1:y2, x1:x2] = (destination * (1-alpha) + np.asarray(character_color, dtype=np.float32) * alpha).astype(np.uint8)
            cursor += cell


def _captions(manifest: ProductionManifest) -> list[dict[str, Any]]:
    return [cue.model_dump(mode="json") for scene in manifest.scenes for shot in scene.shots for cue in shot.captions]


def _effects(manifest: ProductionManifest) -> list[dict[str, Any]]:
    return [{"start": cue.start, "end": cue.start + cue.duration, "kind": cue.kind, "parameters": cue.parameters}
            for scene in manifest.scenes for shot in scene.shots for cue in shot.visual_effects]


def _apply_effects(image: np.ndarray, effects: list[dict[str, Any]], time_seconds: float, frame_number: int) -> np.ndarray:
    height, width, _ = image.shape
    for effect in effects:
        if not effect["start"] <= time_seconds < effect["end"]:
            continue
        params, kind = effect.get("parameters", {}), effect["kind"]
        if kind == "shake":
            amplitude = max(0, min(80, int(float(params.get("amplitude", 14)))))
            dx, dy = round(np.sin(frame_number * 2.17) * amplitude), round(np.cos(frame_number * 1.73) * amplitude * .58)
            shifted = np.zeros_like(image)
            sx, sy, dx0, dy0 = max(0, -dx), max(0, -dy), max(0, dx), max(0, dy)
            cw, ch = min(width-sx, width-dx0), min(height-sy, height-dy0)
            if cw > 0 and ch > 0:
                shifted[dy0:dy0+ch, dx0:dx0+cw] = image[sy:sy+ch, sx:sx+cw]
            image = shifted
        elif kind == "zoom":
            factor = max(1.0, min(1.5, float(params.get("factor", 1.06))))
            cw, ch = max(1, round(width/factor)), max(1, round(height/factor))
            left, top = (width-cw)//2, (height-ch)//2
            crop = image[top:top+ch, left:left+cw]
            yy = np.minimum(ch-1, np.linspace(0, ch-1, height).astype(np.int32))
            xx = np.minimum(cw-1, np.linspace(0, cw-1, width).astype(np.int32))
            image = crop[yy[:, None], xx[None, :]]
        elif kind == "flash":
            intensity = max(0.0, min(1.0, float(params.get("intensity", .45))))
            image = np.clip(image.astype(np.float32) + 255*intensity, 0, 255).astype(np.uint8)
        elif kind == "fade":
            length = max(.001, effect["end"]-effect["start"])
            elapsed = time_seconds-effect["start"]
            strength = min(1.0, elapsed/length, (effect["end"]-time_seconds)/length)
            image = np.clip(image.astype(np.float32)*max(0.0, strength), 0, 255).astype(np.uint8)
    return image


def _audio_frames(path: Path, limit_samples: int, gain_db: float = 0.0, start_seconds: float = 0.0):
    source = av.open(str(path), mode="r")
    if not source.streams.audio:
        source.close()
        return None, None
    stream = source.streams.audio[0]
    resampler = av.AudioResampler(format="fltp", layout="stereo", rate=48000)
    gain = 10 ** (max(-60.0, min(12.0, float(gain_db))) / 20.0)
    def generate():
        samples = 0
        delayed = min(limit_samples, max(0, round(float(start_seconds) * 48000)))
        while samples < delayed:
            count = min(1024, delayed - samples)
            silence = av.AudioFrame.from_ndarray(np.zeros((2, count), dtype=np.float32), format="fltp", layout="stereo")
            silence.sample_rate, silence.pts, silence.time_base = 48000, samples, Fraction(1, 48000)
            samples += silence.samples
            yield silence
        for decoded in source.decode(stream):
            for frame in resampler.resample(decoded):
                if samples >= limit_samples:
                    return
                frame.pts, frame.time_base = samples, Fraction(1, 48000)
                if gain != 1.0:
                    audio = np.clip(frame.to_ndarray() * gain, -1.0, 1.0)
                    frame = av.AudioFrame.from_ndarray(audio.astype(np.float32), format="fltp", layout="stereo")
                    frame.sample_rate, frame.pts, frame.time_base = 48000, samples, Fraction(1, 48000)
                if samples + frame.samples > limit_samples:
                    count = limit_samples - samples
                    frame = av.AudioFrame.from_ndarray(frame.to_ndarray()[:, :count], format="fltp", layout="stereo")
                    frame.sample_rate, frame.pts, frame.time_base = 48000, samples, Fraction(1, 48000)
                samples += frame.samples
                yield frame
        for frame in resampler.resample(None):
            if samples >= limit_samples:
                return
            if gain != 1.0:
                audio = np.clip(frame.to_ndarray() * gain, -1.0, 1.0)
                frame = av.AudioFrame.from_ndarray(audio.astype(np.float32), format="fltp", layout="stereo")
                frame.sample_rate = 48000
            frame.pts, frame.time_base = samples, Fraction(1, 48000)
            samples += frame.samples
            yield frame
    return source, generate()


def compose_frames(
    frame_dir: Path, output_path: Path, manifest: ProductionManifest, *,
    audio_path: Path | None = None, audio_gain_db: float = 0.0, audio_start_seconds: float = 0.0,
    expected_frames: int | None = None,
    caption_renderer: Callable = _draw_caption,
    ordered_frames: list[Path] | None = None,
) -> dict[str, Any]:
    fps, width, height = manifest.output.fps, manifest.output.width, manifest.output.height
    manifest_frames = round(max(scene.start + scene.duration for scene in manifest.scenes) * fps)
    expected = manifest_frames if expected_frames is None else expected_frames
    if not 1 <= expected <= manifest_frames:
        raise ValueError("Composition frame limit must fit within the manifest timeline")
    paths = ordered_frames if ordered_frames is not None else sorted(frame_dir.glob("frame_*.png"))
    if len(paths) != expected:
        raise ValueError(f"Expected {expected} rendered frames; found {len(paths)}")
    captions, effects = _captions(manifest), _effects(manifest)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    temporary = output_path.with_name(output_path.stem + ".partial" + output_path.suffix)
    source_audio = audio_iter = audio_stream = None
    container = av.open(str(temporary), mode="w", format="mp4")
    try:
        video = container.add_stream("libx264", rate=fps)
        video.width, video.height, video.pix_fmt = width, height, "yuv420p"
        video.options = {"crf": "18", "preset": "medium"}
        if audio_path:
            source_audio, audio_iter = _audio_frames(
                audio_path, expected * 48000 // fps, audio_gain_db, audio_start_seconds,
            )
            if audio_iter is not None:
                audio_stream = container.add_stream("aac", rate=48000)
                audio_stream.layout, audio_stream.bit_rate = "stereo", 192000
        pending = next(audio_iter, None) if audio_iter is not None else None
        for index, path in enumerate(paths):
            with av.open(str(path), mode="r") as images:
                decoded = next(images.decode(video=0), None)
            if decoded is None:
                raise RuntimeError(f"Rendered frame could not be decoded: {path.name}")
            rgb = decoded.to_ndarray(format="rgb24")
            if rgb.shape[:2] != (height, width):
                rgb = decoded.reformat(width=width, height=height, format="rgb24").to_ndarray()
            now = index / fps
            rgb = _apply_effects(rgb, effects, now, index)
            for cue in captions:
                start_frame = cue.get("start_frame")
                end_frame = cue.get("end_frame")
                active = start_frame <= index < end_frame if start_frame is not None and end_frame is not None else cue["start"] <= now < cue["end"]
                if active:
                    duration_frames = max(1, (end_frame - start_frame) if start_frame is not None and end_frame is not None else round((cue["end"] - cue["start"]) * fps))
                    elapsed_frames = index - start_frame if start_frame is not None else max(0, round((now - cue["start"]) * fps))
                    caption_renderer(rgb, cue, elapsed_frames / duration_frames, now)
            frame = av.VideoFrame.from_ndarray(np.ascontiguousarray(rgb), format="rgb24")
            frame.pts, frame.time_base = index, Fraction(1, fps)
            for packet in video.encode(frame):
                container.mux(packet)
            if audio_stream and audio_iter is not None:
                while pending is not None and int(pending.pts or 0) < round((index+1)*48000/fps):
                    for packet in audio_stream.encode(pending):
                        container.mux(packet)
                    pending = next(audio_iter, None)
        for packet in video.encode():
            container.mux(packet)
        if audio_stream and audio_iter is not None:
            while pending is not None:
                for packet in audio_stream.encode(pending):
                    container.mux(packet)
                pending = next(audio_iter, None)
            for packet in audio_stream.encode():
                container.mux(packet)
    except Exception:
        container.close()
        temporary.unlink(missing_ok=True)
        if source_audio:
            source_audio.close()
        raise
    else:
        container.close()
        if source_audio:
            source_audio.close()
    os.replace(temporary, output_path)
    return {"output": str(output_path), "frame_count": expected, "captions": len(captions), "audio": bool(audio_stream)}


def compose_existing_video(
    input_path: Path, output_path: Path, *, captions: list[dict[str, Any]], audio_path: Path,
    expected_frames: int, fps: int | None = None,
) -> dict[str, Any]:
    """Re-encode an existing picture track with timed captions and a replacement mix.

    The source frames are decoded directly from the finished MP4; Blender is not invoked.
    The input audio is intentionally ignored so callers can choose explicit stems without
    accidentally doubling the soundtrack already muxed in the source file.
    """
    source = av.open(str(input_path), mode="r")
    video_source = next((stream for stream in source.streams if stream.type == "video"), None)
    if video_source is None:
        source.close()
        raise RuntimeError("Input video has no video stream")
    rate = int(fps or round(float(video_source.average_rate or 30)))
    width, height = int(video_source.width), int(video_source.height)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    temporary = output_path.with_name(output_path.stem + ".partial" + output_path.suffix)
    container = av.open(str(temporary), mode="w", format="mp4")
    audio_source = audio_iter = pending = None
    submitted = 0
    try:
        video = container.add_stream("libx264", rate=rate)
        video.width, video.height, video.pix_fmt = width, height, "yuv420p"
        video.options = {"crf": "18", "preset": "medium"}
        audio_source, audio_iter = _audio_frames(audio_path, expected_frames * AUDIO_SAMPLE_RATE // rate)
        if audio_iter is None:
            raise RuntimeError("Narration mix has no audio stream")
        audio_stream = container.add_stream("aac", rate=AUDIO_SAMPLE_RATE)
        audio_stream.layout, audio_stream.bit_rate = "stereo", 192000
        pending = next(audio_iter, None)
        captions = sorted(captions, key=lambda cue: (int(cue.get("start_frame", 0)), float(cue.get("start", 0))))
        for index, decoded in enumerate(source.decode(video=0)):
            if index >= expected_frames:
                raise RuntimeError(f"Input video has more than {expected_frames} frames")
            rgb = decoded.to_ndarray(format="rgb24")
            if rgb.shape[:2] != (height, width):
                rgb = decoded.reformat(width=width, height=height, format="rgb24").to_ndarray()
            now = index / rate
            for cue in captions:
                start_frame, end_frame = cue.get("start_frame"), cue.get("end_frame")
                active = (
                    int(start_frame) <= index < int(end_frame)
                    if start_frame is not None and end_frame is not None
                    else float(cue.get("start", 0)) <= now < float(cue.get("end", 0))
                )
                if active:
                    duration_frames = max(1, int(end_frame) - int(start_frame)) if start_frame is not None and end_frame is not None else max(1, round((float(cue["end"]) - float(cue["start"])) * rate))
                    elapsed_frames = index - int(start_frame) if start_frame is not None else max(0, round((now - float(cue["start"])) * rate))
                    _draw_caption(rgb, cue, elapsed_frames / duration_frames, now)
            frame = av.VideoFrame.from_ndarray(np.ascontiguousarray(rgb), format="rgb24")
            frame.pts, frame.time_base = index, Fraction(1, rate)
            for packet in video.encode(frame):
                container.mux(packet)
            submitted += 1
            while pending is not None and int(pending.pts or 0) < round((index + 1) * AUDIO_SAMPLE_RATE / rate):
                for packet in audio_stream.encode(pending):
                    container.mux(packet)
                pending = next(audio_iter, None)
        if submitted != expected_frames:
            raise RuntimeError(f"Input video decoded {submitted} frames; expected {expected_frames}")
        for packet in video.encode():
            container.mux(packet)
        while pending is not None:
            for packet in audio_stream.encode(pending):
                container.mux(packet)
            pending = next(audio_iter, None)
        for packet in audio_stream.encode():
            container.mux(packet)
    except Exception:
        container.close()
        source.close()
        if audio_source:
            audio_source.close()
        temporary.unlink(missing_ok=True)
        raise
    else:
        container.close()
        source.close()
        if audio_source:
            audio_source.close()
    os.replace(temporary, output_path)
    return {
        "output": str(output_path), "frame_count": submitted, "width": width, "height": height,
        "fps": rate, "captions": len(captions), "audio": True,
        "source_audio_ignored": True,
    }

