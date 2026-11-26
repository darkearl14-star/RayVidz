"""Local Kokoro narration for the RayVidz installation of the animation kit.

Set EP to an episode directory containing tts_script.txt and script.txt.
By default Whisper aligns captions; --no-align produces a voice-only preview.
"""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import wave

import numpy as np
from kokoro_onnx import Kokoro

parser = argparse.ArgumentParser()
parser.add_argument('--no-align', action='store_true')
parser.add_argument('--voice', default=os.environ.get('KOKORO_VOICE', 'am_fenrir'))
parser.add_argument('--speed', type=float, default=1.09)
args = parser.parse_args()
episode = Path(os.environ['EP']).resolve()
audio_dir = episode / 'audio'
audio_dir.mkdir(parents=True, exist_ok=True)
model_dir = Path(os.environ.get('KOKORO_DIR', Path(__file__).resolve().parents[4] / 'data' / 'models' / 'kokoro'))
model = Path(os.environ.get('KOKORO_MODEL', model_dir / 'kokoro-v1.0.onnx'))
voices = Path(os.environ.get('KOKORO_VOICES', model_dir / 'voices-v1.0.bin'))
if not model.is_file() or not voices.is_file():
    raise SystemExit('Kokoro model or voices file missing. Set KOKORO_MODEL and KOKORO_VOICES.')
lines = []
for line in (episode / 'tts_script.txt').read_text(encoding='utf-8-sig').splitlines():
    if not line.strip() or line.lstrip().startswith('#'):
        continue
    # Speaker labels select a local voice; production direction is not spoken.
    match = re.match(r'^\{(nooby|mom)\}\s*', line, re.I)
    speaker = match.group(1).lower() if match else 'narrator'
    line = re.sub(r'\[[^]]*\]|\{[^}]*\}', '', line).strip()
    if line:
        lines.append((speaker, line))
if not lines:
    raise SystemExit('No narration found in tts_script.txt.')
tts = Kokoro(str(model), str(voices))
parts = []
cues = []
offset = 0.0
for speaker, line in lines:
    selected_voice = {'nooby': 'am_puck', 'mom': 'af_heart'}.get(speaker, args.voice)
    samples, rate = tts.create(line, voice=selected_voice, speed=args.speed, lang='en-us')
    cues.append({'text': line, 'speaker': speaker, 'start': offset, 'end': offset + len(samples) / rate})
    offset += len(samples) / rate + .12
    parts.extend([np.asarray(samples, dtype=np.float32), np.zeros(int(rate * .12), dtype=np.float32)])
samples = np.concatenate(parts)
samples = np.clip(samples, -1, 1)
wav = audio_dir / 'voice.wav'
with wave.open(str(wav), 'wb') as out:
    out.setnchannels(1)
    out.setsampwidth(2)
    out.setframerate(rate)
    out.writeframes((samples * 32767).astype('<i2').tobytes())
settings_path = Path(os.environ.get('LOCALAPPDATA', '')) / 'Programs' / 'RAYVIDZ' / 'rayvidz-settings.json'
settings = json.loads(settings_path.read_text(encoding='utf-8-sig')) if settings_path.is_file() else {}
ffmpeg = os.environ.get('FFMPEG_PATH') or settings.get('FfmpegPath') or 'ffmpeg'
subprocess.run([ffmpeg, '-v', 'error', '-y', '-i', str(wav), '-b:a', '192k', str(audio_dir / 'voice.mp3')], check=True)
report = {'engine': 'kokoro-onnx', 'voice': args.voice, 'speed': args.speed, 'duration_seconds': len(samples) / rate, 'alignment': 'not generated'}
(audio_dir / 'line-cues.json').write_text(json.dumps(cues, indent=2), encoding='utf-8')
if not args.no_align:
    from faster_whisper import WhisperModel
    segments, _ = WhisperModel('small', device='cpu', compute_type='int8').transcribe(str(wav), language='en', word_timestamps=True, beam_size=5)
    words = [{'word': w.word.strip(), 'start': round(w.start, 3), 'end': round(w.end, 3)} for segment in segments for w in segment.words if w.word.strip()]
    if not words:
        raise RuntimeError('Whisper returned no word timestamps; audio was saved but captions need review.')
    for filename in ('words.json', 'words_raw.json'):
        (audio_dir / filename).write_text(json.dumps(words, indent=2), encoding='utf-8')
    report['alignment'] = 'Whisper transcription; review against script.txt before rendering'
(audio_dir / 'narrate_report.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
print(json.dumps(report))
