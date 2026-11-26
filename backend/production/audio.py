from __future__ import annotations

import importlib.util
import hashlib
import json
import math
import os
import shutil
import subprocess
import sys
import wave
from pathlib import Path
from typing import Any

import av
import numpy as np


SAMPLE_RATE = 48_000

KOKORO_VOICES = (
    "af_heart", "af_bella", "af_nicole", "af_nova", "af_sarah", "af_sky",
    "am_adam", "am_michael", "bf_emma", "bf_isabella", "bm_george", "bm_lewis",
)


def _default_piper_directory() -> Path:
    return Path(__file__).resolve().parents[2] / "data" / "models" / "piper"


def _kokoro_model_paths() -> tuple[Path, Path]:
    model = Path(os.environ.get("KOKORO_MODEL", "").strip()) if os.environ.get("KOKORO_MODEL", "").strip() else Path(__file__).resolve().parents[2] / "data" / "models" / "kokoro" / "kokoro-v1.0.onnx"
    voices = Path(os.environ.get("KOKORO_VOICES", "").strip()) if os.environ.get("KOKORO_VOICES", "").strip() else Path(__file__).resolve().parents[2] / "data" / "models" / "kokoro" / "voices-v1.0.bin"
    return model, voices


def speech_capabilities() -> dict[str, Any]:
    piper_model = os.environ.get("PIPER_MODEL", "").strip()
    piper_binary = os.environ.get("PIPER_PATH") or shutil.which("piper")
    piper_python = importlib.util.find_spec("piper") is not None
    kokoro_torch_installed = importlib.util.find_spec("kokoro") is not None and importlib.util.find_spec("torch") is not None
    kokoro_onnx_installed = importlib.util.find_spec("kokoro_onnx") is not None
    kokoro_model, kokoro_voices = _kokoro_model_paths()
    # Downloads are written directly to these paths. Do not advertise a partial
    # download as ready just because the destination file exists.
    kokoro_models_configured = (
        kokoro_model.is_file()
        and kokoro_voices.is_file()
        and kokoro_model.stat().st_size > 100_000_000
        and kokoro_voices.stat().st_size > 5_000_000
    )
    kokoro_installed = kokoro_torch_installed or kokoro_onnx_installed
    piper_dir_value = os.environ.get("PIPER_VOICES_DIR", "").strip()
    piper_dir = Path(piper_dir_value) if piper_dir_value else (Path(piper_model).parent if piper_model else _default_piper_directory())
    piper_models = sorted(piper_dir.glob("*.onnx")) if piper_dir and piper_dir.is_dir() else []
    if piper_model and Path(piper_model).is_file() and Path(piper_model) not in piper_models:
        piper_models.insert(0, Path(piper_model))
    piper = bool(piper_models and (piper_binary or piper_python))
    kokoro = bool((kokoro_torch_installed and kokoro_models_configured) or (kokoro_onnx_installed and kokoro_models_configured))
    return {
        "available": piper or kokoro,
        "preferred": "kokoro" if kokoro else "piper" if piper else None,
        "kokoro": {
            "installed": kokoro_installed, "available": kokoro,
            "runtime": "onnx" if kokoro_onnx_installed else "pytorch" if kokoro_torch_installed else None,
            "model_configured": kokoro_models_configured, "model_path": str(kokoro_model) if kokoro_model.is_file() else None,
            "voice": os.environ.get("KOKORO_VOICE", "af_heart"), "voices": list(KOKORO_VOICES),
        },
        "piper": {
            "installed": bool(piper_binary or piper_python), "available": piper,
            "path": piper_binary, "model_configured": bool(piper_models),
            "voice_directory": str(piper_dir) if piper_dir else None,
            "voices": [path.stem for path in piper_models],
        },
        "note": None if piper or kokoro else "Optional local TTS is not configured; sound effects still work without voice models.",
    }


def speech_voices(engine: str = "auto") -> dict[str, Any]:
    capabilities = speech_capabilities()
    selected = capabilities["preferred"] if engine == "auto" else engine
    voices: list[dict[str, str]] = []
    if selected in {"auto", "kokoro"}:
        voices.extend({"id": voice, "engine": "kokoro"} for voice in KOKORO_VOICES)
    if selected == "piper":
        voices.extend({"id": voice, "engine": "piper"} for voice in capabilities["piper"]["voices"])
    return {"engine": selected, "available": bool(voices), "voices": voices, "capabilities": capabilities}


def wav_duration(path: Path) -> float:
    with wave.open(str(path), "rb") as audio_file:
        return audio_file.getnframes() / max(1, audio_file.getframerate())


def _write_wav(path: Path, samples: np.ndarray, sample_rate: int = SAMPLE_RATE) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    pcm = np.clip(samples, -1.0, 1.0)
    if pcm.ndim == 1:
        channels = 1
    else:
        channels = pcm.shape[1]
    packed = (pcm * 32767).astype("<i2").tobytes()
    with wave.open(str(path), "wb") as audio_file:
        audio_file.setnchannels(channels)
        audio_file.setsampwidth(2)
        audio_file.setframerate(sample_rate)
        audio_file.writeframes(packed)


def synthesize_speech(
    text: str, output_path: Path, *, engine: str = "auto", voice: str | None = None,
    speed: float = 1.0, cache_dir: Path | None = None,
) -> dict[str, Any]:
    text = text.strip()
    if not text or len(text) > 3000:
        raise ValueError("Speech text must contain 1 to 3000 characters")
    if not math.isfinite(speed) or not .75 <= speed <= 1.25:
        raise ValueError("Speech speed must be between 0.75 and 1.25")
    capability = speech_capabilities()
    selected = capability["preferred"] if engine == "auto" else engine
    if selected not in {"piper", "kokoro"}:
        raise RuntimeError(capability["note"] or "Choose an installed local speech engine")
    piper_model = os.environ.get("PIPER_MODEL", "").strip()
    if selected == "piper":
        piper_dir_value = os.environ.get("PIPER_VOICES_DIR", "").strip()
        piper_dir = Path(piper_dir_value) if piper_dir_value else (Path(piper_model).parent if piper_model else _default_piper_directory())
        if voice:
            requested = Path(voice)
            if requested.is_file():
                piper_model = str(requested)
            elif piper_dir and (piper_dir / f"{voice}.onnx").is_file():
                piper_model = str(piper_dir / f"{voice}.onnx")
            else:
                raise RuntimeError(f"Piper voice {voice!r} is not installed in the configured voice directory")
        if not piper_model or not Path(piper_model).is_file():
            raise RuntimeError("Set PIPER_MODEL or PIPER_VOICES_DIR to a downloaded local Piper voice")
        selected_voice = Path(piper_model).stem
    else:
        selected_voice = voice or os.environ.get("KOKORO_VOICE", "af_heart")
        if selected_voice not in KOKORO_VOICES:
            raise RuntimeError(f"Kokoro voice {selected_voice!r} is not supported by this configuration")
    cache_dir = cache_dir or output_path.parent / "tts-cache"
    cache_dir.mkdir(parents=True, exist_ok=True)
    cache_key = hashlib.sha256(json.dumps({
        "text": text, "engine": selected, "voice": selected_voice,
        "speed": round(speed, 3),
        "model": str((_kokoro_model_paths()[0] if selected == "kokoro" else Path(piper_model)).resolve()),
    }, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()
    cached_path = cache_dir / f"{cache_key}.wav"
    output_path.parent.mkdir(parents=True, exist_ok=True)
    if cached_path.is_file():
        if output_path.resolve() != cached_path.resolve():
            shutil.copyfile(cached_path, output_path)
        return {
            "engine": selected, "voice": selected_voice, "speed": speed,
            "path": str(output_path), "duration_seconds": wav_duration(output_path),
            "cached": True, "cache_key": cache_key,
        }
    temporary_output = cached_path.with_suffix(".partial.wav")
    if selected == "piper":
        model = piper_model
        binary = os.environ.get("PIPER_PATH") or shutil.which("piper")
        if not model or not Path(model).is_file():
            raise RuntimeError("Set PIPER_MODEL to a downloaded local Piper voice model")
        command = [binary] if binary else [sys.executable, "-m", "piper"]
        command.extend(["--model", model, "--output_file", str(temporary_output), "--length-scale", f"{1.0 / speed:.4f}", "--", text])
        try:
            result = subprocess.run(command, capture_output=True, text=True, timeout=180, check=False)
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise RuntimeError(f"Piper synthesis failed: {exc}") from exc
        if result.returncode or not temporary_output.is_file():
            temporary_output.unlink(missing_ok=True)
            raise RuntimeError(f"Piper synthesis failed: {(result.stderr or result.stdout).strip()[-500:]}")
    if selected == "kokoro":
        kokoro_model, kokoro_voices = _kokoro_model_paths()
        try:
            if importlib.util.find_spec("kokoro_onnx") is not None:
                if (
                    not kokoro_model.is_file() or kokoro_model.stat().st_size <= 100_000_000
                    or not kokoro_voices.is_file() or kokoro_voices.stat().st_size <= 5_000_000
                ):
                    raise RuntimeError(f"Kokoro ONNX model files are missing: {kokoro_model} and {kokoro_voices}")
                from kokoro_onnx import Kokoro
                pipeline = Kokoro(str(kokoro_model), str(kokoro_voices))
                samples, sample_rate = pipeline.create(text, voice=selected_voice, speed=speed, lang=os.environ.get("KOKORO_LANGUAGE", "en-us"))
                _write_wav(temporary_output, np.asarray(samples, dtype=np.float32).reshape(-1), int(sample_rate))
            else:
                os.environ.setdefault("HF_HUB_OFFLINE", "1")
                os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")
                from kokoro import KPipeline
                pipeline = KPipeline(lang_code=os.environ.get("KOKORO_LANGUAGE", "a"))
                chunks = [np.asarray(audio, dtype=np.float32).reshape(-1) for _graphemes, _phonemes, audio in pipeline(text, voice=selected_voice, speed=speed)]
                if not chunks:
                    raise RuntimeError("Kokoro returned no speech samples")
                _write_wav(temporary_output, np.concatenate(chunks), 24_000)
        except Exception as exc:
            raise RuntimeError(f"Kokoro could not load local voice weights: {exc}") from exc
    if not temporary_output.is_file():
        raise RuntimeError("TTS engine did not produce an audio file")
    temporary_output.replace(cached_path)
    if output_path.resolve() != cached_path.resolve():
        shutil.copyfile(cached_path, output_path)
    return {
        "engine": selected, "voice": selected_voice, "speed": speed,
        "path": str(output_path), "duration_seconds": wav_duration(output_path),
        "cached": False, "cache_key": cache_key,
    }


def _pan_stereo(mono: np.ndarray, pan: float) -> np.ndarray:
    angle = (max(-1.0, min(1.0, pan)) + 1.0) * math.pi / 4.0
    left, right = math.cos(angle), math.sin(angle)
    return np.column_stack((mono * left, mono * right)).astype(np.float32, copy=False)


def _envelope(length: int, attack: float = .02, release: float = .22) -> np.ndarray:
    if length <= 0:
        return np.zeros(0, dtype=np.float32)
    index = np.arange(length, dtype=np.float32) / SAMPLE_RATE
    seconds = length / SAMPLE_RATE
    a = np.clip(index / max(.001, attack), 0, 1)
    r = np.clip((seconds - index) / max(.001, release), 0, 1)
    return (np.minimum(a, r) * np.exp(-index * .25)).astype(np.float32)


def _tone_sweep(length: int, start_hz: float, end_hz: float, *, wave_type: str = "sine", phase: float = 0) -> np.ndarray:
    if length <= 0:
        return np.zeros(0, dtype=np.float32)
    time = np.arange(length, dtype=np.float32) / SAMPLE_RATE
    seconds = length / SAMPLE_RATE
    rate = start_hz + (end_hz - start_hz) * (time / max(seconds, .001))
    angle = 2 * np.pi * np.cumsum(rate) / SAMPLE_RATE + phase
    if wave_type == "triangle":
        return (2 / np.pi * np.arcsin(np.sin(angle))).astype(np.float32)
    if wave_type == "square":
        return np.sign(np.sin(angle)).astype(np.float32)
    return np.sin(angle).astype(np.float32)


def _noise(length: int, seed: int) -> np.ndarray:
    return np.random.default_rng(seed).uniform(-1, 1, max(0, length)).astype(np.float32)


def _effect(kind: str, length: int, seed: int) -> np.ndarray:
    length = max(1, length)
    t = np.arange(length, dtype=np.float32) / SAMPLE_RATE
    envelope = _envelope(length, attack=.004, release=min(.3, length / SAMPLE_RATE * .55))
    noise = _noise(length, seed)
    kind = kind.lower().replace(" ", "_")
    if kind in {"door", "door_creak", "creak"}:
        base = _tone_sweep(length, 210, 420, wave_type="triangle") * .45
        grit = np.sin(2 * np.pi * (31 * t + 3 * np.sin(2 * np.pi * 3 * t))) * .25
        signal = base + grit + noise * .18
    elif kind in {"pop", "plop"}:
        signal = _tone_sweep(length, 220, 62) * .75 + noise * .18
    elif kind in {"cluck", "chicken"}:
        rate = 290 + 105 * np.sin(2 * np.pi * 12 * t)
        signal = np.sin(2 * np.pi * np.cumsum(rate) / SAMPLE_RATE) * .62 + noise * .12
    elif kind in {"sparkle", "chime"}:
        signal = sum(np.sin(2 * np.pi * frequency * t + phase) * weight for frequency, phase, weight in ((880, 0, .35), (1320, .8, .27), (1760, 1.5, .18), (2200, .3, .1)))
        signal = signal + noise * .03
    elif kind in {"stinger", "scare", "impact", "thump"}:
        signal = _tone_sweep(length, 110, 35) * .8 + noise * np.exp(-t * 18) * .25
    elif kind in {"boss_roar", "roar", "growl"}:
        signal = _tone_sweep(length, 92, 38, wave_type="triangle") * .66 + noise * np.exp(-t * 2.5) * .28
        signal *= .72 + .28 * np.sin(2 * np.pi * (4.2 * t + .35 * np.sin(2 * np.pi * .8 * t)))
    elif kind in {"trap_activation", "trap", "mechanism"}:
        metallic = _tone_sweep(length, 520, 170, wave_type="triangle") * .34
        bass = _tone_sweep(length, 120, 45) * .48
        signal = metallic + bass + noise * np.exp(-t * 12) * .19
    elif kind in {"victory", "win"}:
        signal = sum(np.sin(2 * np.pi * frequency * t + phase) * weight for frequency, phase, weight in ((660, 0, .32), (880, .5, .30), (1320, 1.1, .22), (1760, .2, .12)))
        signal += noise * .025
    elif kind in {"blink", "squelch"}:
        signal = _tone_sweep(length, 560, 95) * .45 + noise * .08
        signal *= (1 - .42 * np.sin(2 * np.pi * 7 * t))
    elif kind in {"footstep", "steps", "run"}:
        pulse = np.zeros(length, dtype=np.float32)
        stride = max(1, round(SAMPLE_RATE * .17))
        for start in range(0, length, stride):
            span = min(round(SAMPLE_RATE * .07), length - start)
            pulse[start:start+span] += _tone_sweep(span, 85, 40) * _envelope(span, .002, .05)
        signal = pulse * .9 + noise * np.exp(-t * 40) * .04
    elif kind in {"whoosh", "wind"}:
        modulation = .25 + .75 * np.sin(np.pi * np.clip(t / max(t[-1] if len(t) else .001, .001), 0, 1))
        signal = noise * modulation
    elif kind in {"rumble", "low_rumble"}:
        signal = _tone_sweep(length, 48, 36) * .52 + noise * .15
    elif kind in {"music_bed", "music"}:
        beat = max(1, round(SAMPLE_RATE * .42))
        signal = np.zeros(length, dtype=np.float32)
        notes = (220, 262, 330, 392, 330, 294, 262, 196)
        for index, start in enumerate(range(0, length, beat)):
            span = min(beat, length - start)
            part = _tone_sweep(span, notes[index % len(notes)], notes[index % len(notes)] * .995, wave_type="triangle")
            signal[start:start+span] += part * _envelope(span, .02, .18) * .22
    else:
        signal = _tone_sweep(length, 180, 60) * .65 + noise * .1
    signal = signal.astype(np.float32) * envelope
    peak = float(np.max(np.abs(signal))) if len(signal) else 0
    if peak > .95:
        signal *= .95 / peak
    return signal


def _decode_asset(path: Path, limit_samples: int) -> np.ndarray:
    mix = np.zeros((limit_samples, 2), dtype=np.float32)
    with av.open(str(path), mode="r") as container:
        stream = next((item for item in container.streams if item.type == "audio"), None)
        if stream is None:
            raise RuntimeError(f"Audio asset has no audio stream: {path.name}")
        resampler = av.AudioResampler(format="fltp", layout="stereo", rate=SAMPLE_RATE)
        cursor = 0
        for source in container.decode(stream):
            for frame in resampler.resample(source):
                data = frame.to_ndarray().T.astype(np.float32, copy=False)
                take = min(len(data), limit_samples - cursor)
                if take <= 0:
                    return mix
                mix[cursor:cursor+take] += data[:take]
                cursor += take
        for frame in resampler.resample(None):
            data = frame.to_ndarray().T.astype(np.float32, copy=False)
            take = min(len(data), limit_samples - cursor)
            if take <= 0:
                break
            mix[cursor:cursor+take] += data[:take]
            cursor += take
    return mix


def generate_timeline_audio(
    cues: list[Any], *, total_frames: int, fps: int, output_path: Path,
    asset_resolver: dict[str, Path] | None = None, include_kinds: set[str] | None = None,
) -> dict[str, Any]:
    if total_frames <= 0 or fps <= 0 or total_frames > fps * 3600:
        raise ValueError("Audio timeline dimensions are outside supported limits")
    sample_count = round(total_frames * SAMPLE_RATE / fps)
    mix = np.zeros((sample_count, 2), dtype=np.float32)
    music_mix = np.zeros((sample_count, 2), dtype=np.float32)
    asset_resolver = asset_resolver or {}
    generated: list[dict[str, Any]] = []
    tts_cache: dict[tuple[str, str], Path] = {}
    tts_length_cache: dict[tuple[str, str], int] = {}
    tts_metadata_cache: dict[tuple[str, str], dict[str, Any]] = {}
    speech_intervals: list[tuple[int, int]] = []
    for index, cue in enumerate(cues):
        kind = str(getattr(cue, "kind", cue.get("kind", "sfx") if isinstance(cue, dict) else "sfx"))
        if include_kinds is not None and kind not in include_kinds:
            continue
        start_frame = getattr(cue, "start_frame", None)
        start_seconds = float(getattr(cue, "start", 0) or 0)
        start_sample = round((int(start_frame) / fps if start_frame is not None else start_seconds) * SAMPLE_RATE)
        duration_frames = getattr(cue, "duration_frames", None)
        duration_seconds = float(getattr(cue, "duration", .6) or .6)
        duration_samples = round((int(duration_frames) / fps if duration_frames else duration_seconds) * SAMPLE_RATE)
        start_sample = max(0, min(sample_count, start_sample))
        duration_samples = max(1, min(sample_count - start_sample, duration_samples))
        if duration_samples <= 0:
            continue
        asset_id = getattr(cue, "asset_id", None)
        voice_path: Path | None = None
        if kind in {"narration", "dialogue"}:
            text = str(getattr(cue, "text", "")).strip()
            voice = str(getattr(cue, "voice", "") or "auto")
            speed = float(getattr(cue, "speed", 1.0) or 1.0)
            key = (text, f"{voice}:{speed:.3f}:{duration_samples}")
            if key not in tts_cache:
                generated_dir = output_path.parent / "speech"
                generated_dir.mkdir(parents=True, exist_ok=True)
                speech_file = generated_dir / f"speech_{index:03d}.wav"
                try:
                    synthesis = synthesize_speech(text, speech_file, engine=str(getattr(cue, "engine", "auto")), voice=voice if voice != "auto" else None, speed=speed)
                    actual_samples = round(wav_duration(speech_file) * SAMPLE_RATE)
                    if actual_samples > duration_samples:
                        fitted_speed = min(1.25, speed * actual_samples / duration_samples * 1.03)
                        if fitted_speed > speed + .005:
                            speech_file.unlink(missing_ok=True)
                            synthesis = synthesize_speech(
                                text, speech_file, engine=str(getattr(cue, "engine", "auto")),
                                voice=voice if voice != "auto" else None, speed=fitted_speed,
                            )
                            actual_samples = round(wav_duration(speech_file) * SAMPLE_RATE)
                        if actual_samples > duration_samples:
                            speech_file.unlink(missing_ok=True)
                            reason = f"Speech needs {actual_samples / SAMPLE_RATE:.2f}s at the fastest supported fit speed but the cue allows {duration_samples / SAMPLE_RATE:.2f}s; words were not truncated."
                            if bool(getattr(cue, "required", False)):
                                raise RuntimeError(reason)
                            generated.append({"kind": kind, "status": "editorial_review", "reason": reason})
                            continue
                    tts_cache[key] = speech_file
                    tts_length_cache[key] = actual_samples
                    tts_metadata_cache[key] = {
                        "engine": synthesis.get("engine"), "voice": synthesis.get("voice"),
                        "speed": synthesis.get("speed", speed), "cached": synthesis.get("cached", False),
                    }
                except Exception as exc:
                    if bool(getattr(cue, "required", False)):
                        raise RuntimeError(f"Required speech cue could not be generated: {exc}") from exc
                    generated.append({"kind": kind, "status": "skipped", "reason": str(exc)[:300]})
                    continue
            voice_path = tts_cache[key]
        elif asset_id:
            voice_path = asset_resolver.get(str(asset_id))
            if not voice_path or not voice_path.is_file():
                raise RuntimeError(f"Audio asset {asset_id!r} is missing from this project")
        if voice_path:
            source = _decode_asset(voice_path, duration_samples)
            data = source[:duration_samples]
        else:
            preset = str(getattr(cue, "cue", kind) or kind)
            known = ("door_creak", "boss_roar", "trap_activation", "impact", "victory", "thump", "pop", "cluck", "sparkle", "stinger", "blink", "footstep", "whoosh", "rumble", "music_bed")
            preset = next((candidate for candidate in known if candidate in preset.lower().replace(" ", "_")), preset)
            mono = _effect(preset, duration_samples, 12031 + index * 97)
            data = _pan_stereo(mono, float(getattr(cue, "pan", 0.0) or 0.0))
        gain_db = max(-60.0, min(12.0, float(getattr(cue, "gain_db", 0.0) or 0.0)))
        gain = 10 ** (gain_db / 20.0)
        pan = float(getattr(cue, "pan", 0.0) or 0.0)
        if voice_path:
            angle = (max(-1.0, min(1.0, pan)) + 1) * math.pi / 4
            data = data.copy()
            data[:, 0] *= math.cos(angle) * math.sqrt(2)
            data[:, 1] *= math.sin(angle) * math.sqrt(2)
        end_sample = min(sample_count, start_sample + len(data))
        destination_mix = music_mix if kind == "music" else mix
        destination_mix[start_sample:end_sample] += data[:end_sample-start_sample] * gain
        cue_result = {"kind": kind, "cue": str(getattr(cue, "cue", "")), "start_frame": int(start_frame) if start_frame is not None else round(start_seconds * fps), "duration_frames": int(duration_frames) if duration_frames else round(duration_seconds * fps), "status": "mixed"}
        if kind in {"narration", "dialogue"} and voice_path:
            spoken_length = min(end_sample - start_sample, tts_length_cache.get(key, end_sample - start_sample))
            speech_intervals.append((start_sample, start_sample + spoken_length))
            cue_result.update(tts_metadata_cache.get(key, {}))
        generated.append(cue_result)

    ducking_db = 9.0
    attack_samples = round(SAMPLE_RATE * .08)
    release_samples = round(SAMPLE_RATE * .24)
    speech_duck_gain = np.ones(sample_count, dtype=np.float32)
    target_gain = 10 ** (-ducking_db / 20.0)
    for speech_start, speech_end in speech_intervals:
        ramp_start = max(0, speech_start - attack_samples)
        ramp_end = min(sample_count, speech_end + release_samples)
        if ramp_end <= ramp_start:
            continue
        points = np.arange(ramp_start, ramp_end, dtype=np.int64)
        curve = np.full(points.shape, target_gain, dtype=np.float32)
        attack_end = min(speech_start, ramp_end)
        if attack_end > ramp_start:
            mask = points < attack_end
            progress = (points[mask] - ramp_start) / max(1, attack_end - ramp_start)
            curve[mask] = 1.0 - (1.0 - target_gain) * progress
        release_start = max(speech_start, speech_end)
        if ramp_end > release_start:
            mask = points >= release_start
            progress = np.clip((points[mask] - release_start) / max(1, ramp_end - release_start), 0.0, 1.0)
            curve[mask] = target_gain + (1.0 - target_gain) * progress
        speech_duck_gain[points] = np.minimum(speech_duck_gain[points], curve)
    music_mix *= speech_duck_gain[:, None]
    mix += music_mix
    peak = float(np.max(np.abs(mix))) if mix.size else 0.0
    if peak > .95:
        mix *= .95 / peak
    _write_wav(output_path, mix, SAMPLE_RATE)
    return {
        "path": str(output_path), "sample_rate": SAMPLE_RATE, "channels": 2,
        "duration_seconds": total_frames / fps, "sample_count": sample_count,
        "peak": round(float(np.max(np.abs(mix))) if mix.size else 0.0, 5),
        "audio_cues": generated,
        "music_ducking": {
            "enabled": bool(speech_intervals and np.any(music_mix)), "attenuation_db": ducking_db,
            "attack_ms": round(attack_samples * 1000 / SAMPLE_RATE), "release_ms": round(release_samples * 1000 / SAMPLE_RATE),
            "speech_windows": len(speech_intervals),
        },
    }
