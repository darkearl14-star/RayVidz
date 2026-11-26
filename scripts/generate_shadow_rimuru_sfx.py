"""Create a local, copyright-free procedural sound-design track for the duel."""

from __future__ import annotations

import argparse
import wave
from pathlib import Path

import numpy as np
from scipy.signal import butter, sosfilt

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT = ROOT / "data/creative/shadow-rimuru/assets/absolute-defense-sfx.wav"
SAMPLE_RATE = 48_000
DURATION = 45


def filter_noise(noise: np.ndarray, low: float, high: float | None = None) -> np.ndarray:
    if high is None:
        sos = butter(3, low, btype="lowpass", fs=SAMPLE_RATE, output="sos")
    else:
        sos = butter(3, [low, high], btype="bandpass", fs=SAMPLE_RATE, output="sos")
    filtered = sosfilt(sos, noise).astype(np.float32, copy=False)
    peak = float(np.max(np.abs(filtered))) if filtered.size else 0.0
    return filtered / peak if peak > 1e-8 else filtered


def add_pan(mix: np.ndarray, start_seconds: float, mono: np.ndarray, gain: float, pan: float = 0.0) -> None:
    start = max(0, int(round(start_seconds * SAMPLE_RATE)))
    end = min(len(mix), start + len(mono))
    if end <= start:
        return
    segment = mono[: end - start] * gain
    pan = float(np.clip(pan, -1.0, 1.0))
    left = np.cos((pan + 1.0) * np.pi / 4.0)
    right = np.sin((pan + 1.0) * np.pi / 4.0)
    mix[start:end, 0] += segment * left
    mix[start:end, 1] += segment * right


def bell(duration: float, frequencies: tuple[float, ...], decay: float = 4.5) -> np.ndarray:
    count = int(duration * SAMPLE_RATE)
    t = np.arange(count, dtype=np.float32) / SAMPLE_RATE
    envelope = np.exp(-decay * t / duration) * (1.0 - np.exp(-t * 90.0))
    signal = np.zeros(count, dtype=np.float32)
    for index, frequency in enumerate(frequencies):
        signal += (1.0 / (index + 1)) * np.sin(2.0 * np.pi * frequency * t + index * 0.17)
    return (signal * envelope).astype(np.float32)


def boom(duration: float, f0: float, f1: float, rng: np.random.Generator) -> np.ndarray:
    count = int(duration * SAMPLE_RATE)
    t = np.arange(count, dtype=np.float32) / SAMPLE_RATE
    sweep_rate = (f1 - f0) / duration
    phase = 2.0 * np.pi * (f0 * t + 0.5 * sweep_rate * t * t)
    envelope = (1.0 - np.exp(-t * 120.0)) * np.exp(-4.2 * t / duration)
    low_noise = filter_noise(rng.normal(0.0, 1.0, count).astype(np.float32), 160.0)
    return ((0.64 * np.sin(phase) + 0.36 * low_noise) * envelope).astype(np.float32)


def rising_charge(duration: float, rng: np.random.Generator) -> np.ndarray:
    count = int(duration * SAMPLE_RATE)
    t = np.arange(count, dtype=np.float32) / SAMPLE_RATE
    u = t / duration
    frequency = 85.0 + 410.0 * u * u
    phase = 2.0 * np.pi * np.cumsum(frequency) / SAMPLE_RATE
    envelope = (0.18 + 0.72 * u) * (0.72 + 0.28 * np.sin(2.0 * np.pi * (1.4 + 4.2 * u) * t))
    bright_noise = filter_noise(rng.normal(0.0, 1.0, count).astype(np.float32), 1200.0, 6500.0)
    return (envelope * (0.62 * np.sin(phase) + 0.16 * np.sin(phase * 2.01) + 0.22 * bright_noise)).astype(np.float32)


def make_track(destination: Path) -> None:
    rng = np.random.default_rng(20261115)
    sample_count = SAMPLE_RATE * DURATION
    mix = np.zeros((sample_count, 2), dtype=np.float32)
    t = np.arange(sample_count, dtype=np.float32) / SAMPLE_RATE

    # Quiet wind and low strings bed under the action, returning after the blast.
    wind = filter_noise(rng.normal(0.0, 1.0, sample_count).astype(np.float32), 360.0)
    wind_gain = 0.022 + 0.009 * np.sin(2.0 * np.pi * 0.045 * t + 0.7)
    return_mask = np.clip((t - 37.5) / 1.0, 0.0, 1.0)
    mix[:, 0] += wind * wind_gain * 0.66
    mix[:, 1] += wind * wind_gain * 0.58
    strings = 0.016 * np.sin(2.0 * np.pi * 54.0 * t) + 0.009 * np.sin(2.0 * np.pi * 81.0 * t + 0.4)
    strings *= 0.45 + 0.55 * np.sin(np.pi * t / DURATION) ** 2
    mix[:, 0] += strings
    mix[:, 1] += strings * 0.92
    mix[:, 0] *= 1.0 - 0.23 * return_mask
    mix[:, 1] *= 1.0 - 0.23 * return_mask

    # Scene 1: distant thunder; Scene 2: sword ring and rising violet charge.
    add_pan(mix, 4.35, boom(1.7, 76.0, 31.0, rng), 0.72, -0.35)
    add_pan(mix, 6.72, bell(1.0, (1150.0, 1730.0, 2630.0), 6.0), 0.35, -0.2)
    add_pan(mix, 7.05, rising_charge(4.75, rng), 0.42, -0.25)

    # Scene 3: layered Uriel chimes, high and clear against the violet hum.
    add_pan(mix, 12.28, bell(2.8, (392.0, 588.0, 784.0, 1176.0), 3.2), 0.32, 0.35)
    add_pan(mix, 14.8, bell(2.0, (523.0, 784.0, 1047.0), 4.0), 0.22, -0.35)

    # Scene 4: a soft breath, then a sub drop and a long, filtered detonation.
    breath = filter_noise(rng.normal(0.0, 1.0, int(1.1 * SAMPLE_RATE)).astype(np.float32), 1600.0, 6800.0)
    breath_t = np.arange(len(breath), dtype=np.float32) / SAMPLE_RATE
    breath *= (np.sin(np.pi * breath_t / 1.1) ** 2).astype(np.float32)
    add_pan(mix, 19.25, breath, 0.1, -0.08)
    add_pan(mix, 23.85, boom(4.0, 92.0, 24.0, rng), 1.05, 0.0)
    roar = filter_noise(rng.normal(0.0, 1.0, int(4.3 * SAMPLE_RATE)).astype(np.float32), 55.0, 1200.0)
    roar_t = np.arange(len(roar), dtype=np.float32) / SAMPLE_RATE
    roar_env = np.clip(roar_t / 0.3, 0.0, 1.0) * np.exp(-1.5 * roar_t / 4.3)
    add_pan(mix, 24.1, roar * roar_env.astype(np.float32), 0.43, 0.0)

    # Scene 5: impact plus three distinct rolling shockwaves and a stabilizing chime.
    add_pan(mix, 28.0, boom(2.3, 88.0, 28.0, rng), 1.1, 0.0)
    add_pan(mix, 28.12, bell(0.42, (920.0, 1460.0, 2250.0), 8.0), 0.28, 0.0)
    for index, (when, pan) in enumerate(((30.2, -0.55), (33.25, 0.5), (36.05, -0.12))):
        add_pan(mix, when, boom(1.45, 60.0 - 4.0 * index, 27.0, rng), 0.75, pan)
    add_pan(mix, 35.6, bell(2.4, (440.0, 660.0, 990.0), 4.0), 0.18, 0.2)

    # Scene 6: fading crater rumble, small falling rubble, and the title accent.
    residual = boom(4.0, 46.0, 22.0, rng)
    add_pan(mix, 38.0, residual, 0.36, 0.0)
    for when, pan in ((39.0, -0.65), (40.2, 0.45), (41.05, -0.2)):
        add_pan(mix, when, boom(0.65, 120.0, 48.0, rng), 0.24, pan)
    add_pan(mix, 41.5, boom(1.15, 66.0, 29.0, rng), 0.62, 0.0)
    add_pan(mix, 41.52, bell(1.8, (392.0, 587.0, 784.0), 4.8), 0.2, 0.0)

    peak = float(np.max(np.abs(mix)))
    if peak > 0.0:
        mix *= 0.88 / peak
    pcm = np.clip(mix, -1.0, 1.0)
    pcm = (pcm * 32767.0).astype("<i2")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(destination), "wb") as output:
        output.setnchannels(2)
        output.setsampwidth(2)
        output.setframerate(SAMPLE_RATE)
        output.writeframes(pcm.tobytes())
    print(f"Wrote {destination.relative_to(ROOT)} ({DURATION}s, {SAMPLE_RATE} Hz, stereo)")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    output = args.output if args.output.is_absolute() else ROOT / args.output
    make_track(output)


if __name__ == "__main__":
    main()
