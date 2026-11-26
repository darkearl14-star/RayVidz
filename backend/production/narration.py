"""Local narration timelines, word alignment, multitrack mixing and MP4 export."""

from __future__ import annotations

import difflib
import json
import math
import os
import re
from pathlib import Path
from typing import Any

import numpy as np

from .audio import SAMPLE_RATE, _decode_asset, _write_wav, speech_voices, synthesize_speech, wav_duration


_ASR_MODEL = None


def _tokens(text: str) -> list[str]:
    return re.findall(r"[A-Za-z0-9]+(?:['’][A-Za-z0-9]+)*", text.lower())


def _normalize_word(word: str) -> str:
    return "".join(_tokens(word))


def align_word_timings(text: str, audio_path: Path, duration_seconds: float) -> dict[str, Any]:
    """Use Faster Whisper's local word timestamps when available; otherwise estimate."""
    expected = text.split()
    expected_norm = [_normalize_word(word) for word in expected]
    if expected:
        try:
            global _ASR_MODEL
            if _ASR_MODEL is None:
                os.environ.setdefault("HF_HUB_OFFLINE", "1")
                os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")
                from faster_whisper import WhisperModel

                _ASR_MODEL = WhisperModel(
                    os.environ.get("RAYVIDZ_WHISPER_MODEL", "small"),
                    device="cpu", compute_type="int8",
                )
            segments, _info = _ASR_MODEL.transcribe(
                str(audio_path), word_timestamps=True, vad_filter=False,
                beam_size=1, condition_on_previous_text=False,
            )
            actual = [word for segment in segments for word in (segment.words or [])]
            actual_norm = [_normalize_word(word.word or "") for word in actual]
            nonempty = [(word, normalized) for word, normalized in zip(actual, actual_norm) if normalized]
            actual = [item[0] for item in nonempty]
            actual_norm = [item[1] for item in nonempty]
            similarity = difflib.SequenceMatcher(a=expected_norm, b=actual_norm, autojunk=False).ratio()
            if actual and similarity >= .50:
                assigned: list[dict[str, Any] | None] = [None] * len(expected)
                interpolated = False
                matcher = difflib.SequenceMatcher(a=expected_norm, b=actual_norm, autojunk=False)
                for opcode, first_start, first_end, actual_start, actual_end in matcher.get_opcodes():
                    if opcode == "equal":
                        for offset in range(first_end - first_start):
                            word = actual[actual_start + offset]
                            start = max(0.0, min(duration_seconds, float(word.start)))
                            end = max(start + .02, min(duration_seconds, float(word.end)))
                            assigned[first_start + offset] = {
                                "start": start, "end": end,
                                "confidence": float(getattr(word, "probability", 0.0) or 0.0),
                                "source": "faster-whisper",
                            }
                    elif opcode == "replace" and first_end > first_start and actual_end > actual_start:
                        interpolated = True
                        actual_group = actual[actual_start:actual_end]
                        start = max(0.0, min(duration_seconds, min(float(word.start) for word in actual_group)))
                        end = max(start + .02, min(duration_seconds, max(float(word.end) for word in actual_group)))
                        weights = [max(1, len(expected_norm[index])) for index in range(first_start, first_end)]
                        total = sum(weights)
                        cursor = start
                        group_probability = sum(float(getattr(word, "probability", 0.0) or 0.0) for word in actual_group) / len(actual_group)
                        for offset, weight in enumerate(weights):
                            part_end = end if offset == len(weights) - 1 else cursor + (end - start) * weight / max(1, total)
                            assigned[first_start + offset] = {
                                "start": cursor, "end": max(cursor + .02, part_end),
                                "confidence": group_probability, "source": "faster-whisper-interpolated",
                            }
                            cursor = part_end
                index = 0
                while index < len(assigned):
                    if assigned[index] is not None:
                        index += 1
                        continue
                    run_start = index
                    while index < len(assigned) and assigned[index] is None:
                        index += 1
                    run_end = index
                    left = float(assigned[run_start - 1]["end"]) if run_start and assigned[run_start - 1] else 0.0
                    right = float(assigned[run_end]["start"]) if run_end < len(assigned) and assigned[run_end] else duration_seconds
                    if right <= left:
                        right = min(duration_seconds, left + .04 * (run_end - run_start))
                    weights = [max(1, len(expected_norm[item])) for item in range(run_start, run_end)]
                    total = max(1, sum(weights))
                    cursor = left
                    for offset, weight in enumerate(weights):
                        part_end = right if offset == len(weights) - 1 else cursor + (right - left) * weight / total
                        assigned[run_start + offset] = {
                            "start": cursor, "end": max(cursor + .02, part_end),
                            "confidence": .35, "source": "faster-whisper-interpolated",
                        }
                        cursor = part_end
                    interpolated = True
                timings = [
                    {
                        "text": expected_word,
                        "start": round(float(item["start"]), 4),
                        "end": round(min(duration_seconds, max(float(item["start"]) + .02, float(item["end"]))), 4),
                        "source": item["source"], "confidence": round(float(item["confidence"]), 3),
                    }
                    for expected_word, item in zip(expected, assigned) if item is not None
                ]
                alignment_source = "faster-whisper+interpolated" if interpolated else "faster-whisper"
                return {"source": alignment_source, "confidence": round(similarity, 3), "words": timings}
        except Exception as exc:
            asr_error = str(exc)[:240]
        else:
            asr_error = "Transcript word count or wording did not align with the approved line"
    else:
        asr_error = "No words were available for alignment"

    # Deterministic fallback for offline installs without a cached ASR model. Punctuation
    # receives a small pause, and the rest of the measured speech duration is apportioned
    # by word length. The report labels this as estimated rather than forced alignment.
    weights = []
    for word in expected:
        punctuation_pause = .09 if word.endswith(",") else .18 if word.endswith((".", "!", "?")) else 0.0
        weights.append((max(1, len(_tokens(word)[0]) if _tokens(word) else 1), punctuation_pause))
    pause_total = min(duration_seconds * .25, sum(pause for _weight, pause in weights))
    speech_span = max(.05, duration_seconds - pause_total)
    total_weight = max(1, sum(weight for weight, _pause in weights))
    cursor = 0.0
    timings = []
    for word, (weight, punctuation_pause) in zip(expected, weights):
        span = speech_span * weight / total_weight
        start = cursor
        end = min(duration_seconds, start + span)
        timings.append({
            "text": word, "start": round(start, 4), "end": round(max(start + .02, end), 4),
            "source": "weighted-duration-estimate", "confidence": .35,
        })
        cursor = min(duration_seconds, end + punctuation_pause)
    return {"source": "weighted-duration-estimate", "confidence": .35, "words": timings, "fallback_reason": asr_error}


def generate_narration_timeline(
    segments: list[dict[str, Any]], *, output_dir: Path, engine: str = "auto",
    default_voice: str | None = None, default_speed: float = 1.0, fps: int = 30,
) -> dict[str, Any]:
    if not 1 <= len(segments) <= 200:
        raise ValueError("A narration timeline must contain between 1 and 200 segments")
    if not .75 <= default_speed <= 1.25 or fps <= 0:
        raise ValueError("Invalid narration speed or frame rate")
    output_dir.mkdir(parents=True, exist_ok=True)
    generated: list[dict[str, Any]] = []
    captions: list[dict[str, Any]] = []
    for index, raw in enumerate(segments):
        segment_id = str(raw.get("id") or f"narration_{index + 1:02d}")
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", segment_id):
            raise ValueError(f"Invalid narration segment id: {segment_id!r}")
        scene_id = str(raw.get("scene_id") or f"scene_{index + 1:02d}")
        text = str(raw.get("text") or "").strip()
        start = float(raw.get("start_time", raw.get("start", 0.0)))
        target = float(raw.get("target_duration", raw.get("duration", 3.0)))
        pause_after = float(raw.get("pause_after", .12))
        requested_speed = float(raw.get("speed", default_speed))
        voice = str(raw.get("voice_id", raw.get("voice", default_voice or ""))).strip() or None
        volume = float(raw.get("volume", 1.0))
        if not text or len(text) > 3000 or start < 0 or target <= 0 or pause_after < 0 or not .75 <= requested_speed <= 1.25 or not 0 <= volume <= 2:
            raise ValueError(f"Invalid narration segment timing, text, speed or volume: {segment_id}")
        destination = output_dir / f"{segment_id}.wav"
        candidates = [requested_speed]
        for candidate in (1.05, 1.10, 1.15, 1.20, 1.25):
            if candidate > requested_speed + .001 and candidate not in candidates:
                candidates.append(candidate)
        selected_speed = requested_speed
        synthesis: dict[str, Any] | None = None
        editorial_review = False
        for candidate in candidates:
            synthesis = synthesize_speech(
                text, destination, engine=engine, voice=voice, speed=candidate,
                cache_dir=output_dir / "cache",
            )
            selected_speed = candidate
            if float(synthesis["duration_seconds"]) + pause_after <= target + .015:
                break
        actual = float((synthesis or {}).get("duration_seconds", wav_duration(destination)))
        if actual + pause_after > target + .015:
            editorial_review = True
        alignment = align_word_timings(text, destination, actual)
        start_frame = round(start * fps)
        end_time = start + actual
        end_frame = max(start_frame + 1, round(end_time * fps))
        word_timings = alignment["words"]
        cue = {
            "id": f"caption_{segment_id}", "scene_id": scene_id,
            "start": round(start, 4), "end": round(end_time, 4),
            "start_frame": start_frame, "end_frame": end_frame,
            "text": text, "style": "karaoke", "font": "block", "font_size": 72,
            "position": str(raw.get("caption_position", "bottom")),
            "color": "#FFFFFA", "outline_color": "#080C14", "outline_width": 3,
            "shadow": True, "animation": "karaoke", "safe_margin": .09,
            "word_timings": word_timings,
        }
        caption_entry = {"sentence": cue, "words": word_timings, "alignment": {key: value for key, value in alignment.items() if key != "words"}}
        captions.append(caption_entry)
        generated.append({
            "id": segment_id, "scene_id": scene_id, "text": text, "voice_id": voice,
            "engine": synthesis["engine"], "start_time": start, "target_duration": target,
            "generated_audio_path": str(destination), "actual_audio_duration": round(actual, 4),
            "pause_after": pause_after, "volume": volume, "requested_speed": requested_speed,
            "delivery_intent": raw.get("delivery"), "emotion_controls_supported": False,
            "applied_speed": selected_speed,
            "timing_adjustments": ([f"Speed raised to {selected_speed:.2f}x to fit the scene slot."] if selected_speed > requested_speed else []),
            "editorial_review": editorial_review,
            "editorial_note": ("Full speech was preserved; the measured duration exceeds the scene slot." if editorial_review else None),
            "alignment": caption_entry["alignment"],
            "caption": cue,
        })

    overlaps = []
    ordered = sorted(generated, key=lambda item: item["start_time"])
    for current, following in zip(ordered, ordered[1:]):
        current_end = current["start_time"] + current["actual_audio_duration"]
        if current_end > following["start_time"] + .01:
            overlaps.append({"first_segment": current["id"], "next_segment": following["id"], "overlap_seconds": round(current_end - following["start_time"], 4)})
            current["editorial_review"] = True
            current["editorial_note"] = "Measured narration overlaps the next scene start; revise timing or copy before export."
    timeline = {
        "schema_version": "1.0.0", "engine": engine, "fps": fps,
        "segments": generated, "captions": captions, "overlaps": overlaps,
        "needs_editorial_review": any(item["editorial_review"] for item in generated),
    }
    (output_dir / "narration-timeline.json").write_text(json.dumps(timeline, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return timeline


def _load_audio(path: Path, sample_count: int) -> np.ndarray:
    return _decode_asset(path, sample_count)


def mix_audio_tracks(
    tracks: list[dict[str, Any]], *, output_path: Path, duration_seconds: float,
    duck_windows: list[tuple[float, float]] | None = None,
    duck_db: float = -9.0, peak_db: float = -1.0,
) -> dict[str, Any]:
    if not math.isfinite(duration_seconds) or not 0 < duration_seconds <= 3600:
        raise ValueError("Mix duration is outside supported limits")
    sample_count = round(duration_seconds * SAMPLE_RATE)
    mix = np.zeros((sample_count, 2), dtype=np.float32)
    duck_windows = duck_windows or []
    duck_gain = 10 ** (max(-30.0, min(0.0, duck_db)) / 20.0)
    report_tracks = []
    for track in tracks:
        path = Path(track["path"])
        if not path.is_file():
            raise FileNotFoundError(f"Audio track file not found: {path}")
        name = str(track.get("name", path.stem))
        start_seconds = max(0.0, float(track.get("start_seconds", 0.0)))
        start_sample = round(start_seconds * SAMPLE_RATE)
        if start_sample >= sample_count:
            raise ValueError(f"Audio track starts after the mix ends: {name}")
        gain = float(track.get("volume", 1.0)) * 10 ** (float(track.get("gain_db", 0.0)) / 20.0)
        if not math.isfinite(gain) or not 0 <= gain <= 8:
            raise ValueError(f"Invalid volume for audio track: {name}")
        source_duration = wav_duration(path) if path.suffix.lower() == ".wav" else None
        if track.get("type") == "narration" and source_duration is not None and start_seconds + source_duration > duration_seconds + .015:
            raise ValueError(f"Narration track {name} ends after the video; refusing to cut spoken words")
        count = sample_count - start_sample
        if source_duration is not None:
            count = min(count, round(source_duration * SAMPLE_RATE))
        samples = _load_audio(path, count)
        actual_samples = min(count, len(samples))
        if actual_samples <= 0:
            report_tracks.append({"name": name, "status": "silent"})
            continue
        segment = samples[:actual_samples].copy()
        segment *= gain
        fade_in = min(actual_samples, round(max(0.0, float(track.get("fade_in", 0.0))) * SAMPLE_RATE))
        fade_out = min(actual_samples, round(max(0.0, float(track.get("fade_out", 0.0))) * SAMPLE_RATE))
        if fade_in:
            segment[:fade_in] *= np.linspace(0.0, 1.0, fade_in, dtype=np.float32)[:, None]
        if fade_out:
            segment[-fade_out:] *= np.linspace(1.0, 0.0, fade_out, dtype=np.float32)[:, None]
        if bool(track.get("duck_during_narration", False)) and duck_windows:
            envelope = np.ones(actual_samples, dtype=np.float32)
            attack, release = round(.08 * SAMPLE_RATE), round(.24 * SAMPLE_RATE)
            for window_start, window_end in duck_windows:
                start = max(0, round((window_start - start_seconds) * SAMPLE_RATE))
                end = min(actual_samples, round((window_end - start_seconds) * SAMPLE_RATE))
                if end <= start:
                    continue
                ramp_start = max(0, start - attack)
                if start > ramp_start:
                    envelope[ramp_start:start] = np.minimum(
                        envelope[ramp_start:start],
                        np.linspace(1.0, duck_gain, start - ramp_start, dtype=np.float32),
                    )
                envelope[start:end] = np.minimum(envelope[start:end], duck_gain)
                ramp_end = min(actual_samples, end + release)
                if ramp_end > end:
                    envelope[end:ramp_end] = np.minimum(
                        envelope[end:ramp_end],
                        np.linspace(duck_gain, 1.0, ramp_end - end, dtype=np.float32),
                    )
            segment *= envelope[:, None]
        mix[start_sample:start_sample + actual_samples] += segment
        report_tracks.append({
            "name": name, "type": str(track.get("type", "audio")),
            "start_seconds": round(start_seconds, 4), "duration_seconds": round(actual_samples / SAMPLE_RATE, 4),
            "gain_db": round(20 * math.log10(max(1e-9, gain)), 2),
            "ducked": bool(track.get("duck_during_narration", False)),
        })
    pre_peak = float(np.max(np.abs(mix))) if mix.size else 0.0
    clipped_samples = int(np.count_nonzero(np.abs(mix) > 1.0))
    target_peak = 10 ** (peak_db / 20.0)
    limiter_gain = min(1.0, target_peak / pre_peak) if pre_peak > 0 else 1.0
    mix *= limiter_gain
    post_peak = float(np.max(np.abs(mix))) if mix.size else 0.0
    rms = float(np.sqrt(np.mean(np.square(mix)))) if mix.size else 0.0
    silence_samples = int(np.count_nonzero(np.max(np.abs(mix), axis=1) < 0.001)) if mix.size else sample_count
    _write_wav(output_path, mix, SAMPLE_RATE)
    return {
        "path": str(output_path), "sample_rate": SAMPLE_RATE, "channels": 2,
        "duration_seconds": round(sample_count / SAMPLE_RATE, 4), "peak_before_limiter": round(pre_peak, 5),
        "peak": round(post_peak, 5), "peak_dbfs": round(20 * math.log10(max(post_peak, 1e-9)), 2),
        "rms": round(rms, 5), "clipped_samples_before_limiter": clipped_samples,
        "limiter_gain_db": round(20 * math.log10(max(limiter_gain, 1e-9)), 2),
        "silence_ratio": round(silence_samples / max(1, sample_count), 4),
        "ducking": {"enabled": bool(duck_windows), "amount_db": duck_db, "windows": len(duck_windows)},
        "tracks": report_tracks,
    }


def validate_audio_mix(path: Path, *, expected_duration: float, timeline: dict[str, Any] | None = None) -> dict[str, Any]:
    duration = wav_duration(path)
    samples = _load_audio(path, round(duration * SAMPLE_RATE))
    peak = float(np.max(np.abs(samples))) if samples.size else 0.0
    clipped = int(np.count_nonzero(np.abs(samples) >= .999))
    issues = []
    if abs(duration - expected_duration) > .03:
        issues.append(f"Mix duration {duration:.3f}s differs from expected {expected_duration:.3f}s")
    if clipped:
        issues.append(f"Audio contains {clipped} full-scale samples")
    if timeline:
        if timeline.get("overlaps"):
            issues.append("Narration segments overlap")
        for segment in timeline.get("segments", []):
            if segment.get("editorial_review"):
                issues.append(f"Segment {segment['id']} needs editorial review")
            audio_path = Path(segment["generated_audio_path"])
            if not audio_path.is_file():
                issues.append(f"Narration audio is missing for {segment['id']}")
    return {
        "ok": not issues, "path": str(path), "duration_seconds": round(duration, 4),
        "expected_duration_seconds": expected_duration, "peak": round(peak, 5),
        "peak_dbfs": round(20 * math.log10(max(peak, 1e-9)), 2),
        "clipped_samples": clipped, "issues": issues,
    }


def write_srt(timeline: dict[str, Any], path: Path) -> Path:
    def stamp(seconds: float) -> str:
        millis = round(seconds * 1000)
        hours, millis = divmod(millis, 3_600_000)
        minutes, millis = divmod(millis, 60_000)
        whole, millis = divmod(millis, 1000)
        return f"{hours:02d}:{minutes:02d}:{whole:02d},{millis:03d}"

    lines = []
    for index, caption in enumerate(timeline.get("captions", []), 1):
        cue = caption["sentence"]
        lines.extend([str(index), f"{stamp(cue['start'])} --> {stamp(cue['end'])}", cue["text"], ""])
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines), encoding="utf-8-sig")
    return path


def voice_catalog(engine: str = "auto") -> dict[str, Any]:
    return speech_voices(engine)


def export_narrated_video(
    input_video: Path, output_video: Path, timeline: dict[str, Any], *,
    background_tracks: list[dict[str, Any]], duration_seconds: float,
    expected_frames: int, fps: int = 30, audio_output: Path | None = None,
) -> dict[str, Any]:
    from .backends.pyav import compose_existing_video

    narration_tracks = [{
        "name": f"narration:{segment['id']}", "type": "narration",
        "path": segment["generated_audio_path"], "start_seconds": segment["start_time"],
        "volume": segment.get("volume", 1.0),
    } for segment in timeline.get("segments", [])]
    duck_windows = [
        (float(segment["start_time"]), float(segment["start_time"]) + float(segment["actual_audio_duration"]))
        for segment in timeline.get("segments", [])
    ]
    tracks = [*background_tracks, *narration_tracks]
    audio_output = audio_output or output_video.with_suffix(".wav")
    mix_report = mix_audio_tracks(
        tracks, output_path=audio_output, duration_seconds=duration_seconds,
        duck_windows=duck_windows, duck_db=-9.0,
    )
    audio_validation = validate_audio_mix(audio_output, expected_duration=duration_seconds, timeline=timeline)
    composition = compose_existing_video(
        input_video, output_video,
        captions=[entry["sentence"] for entry in timeline.get("captions", [])],
        audio_path=audio_output, expected_frames=expected_frames, fps=fps,
    )
    return {
        "output_video": str(output_video), "audio_mix": mix_report,
        "audio_validation": audio_validation, "composition": composition,
        "blender_rerendered": False,
    }
