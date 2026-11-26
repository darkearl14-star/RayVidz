# RayVidz setup

The kit is in this directory; use `kit` as `RBX_HOME`. This is an adaptation of a
macOS/Linux workflow, not a completed port of every Blender and shell script.
The bundled documentation and legacy audio scripts refer to ElevenLabs: do not
use those scripts or make paid API calls. Use `kit/tools/ep_audio/narrate_kokoro.py`
for narration and the bundled SFX pack for effects. Kokoro produces a different
voice from the original ElevenLabs examples. The default is Dr Pixel's local
`am_fenrir` voice at 1.09 speed.

In PowerShell from the RayVidz folder:

```powershell
$env:EP = 'C:\path\to\episode'
$env:RBX_HOME = (Resolve-Path '.\rblx-animates-kit\kit').Path
& "$env:LOCALAPPDATA\Programs\RAYVIDZ\.venv\Scripts\python.exe" .\rblx-animates-kit\kit\tools\ep_audio\narrate_kokoro.py
```

The adapter reads the FFmpeg path from the RayVidz installation settings, or
from `FFMPEG_PATH` when explicitly set. An episode needs `tts_script.txt`; the script writes `audio/voice.wav`,
`audio/voice.mp3`, a report and Whisper-derived word timestamps. The first
full alignment may need to download Faster-Whisper's small model. Review those
timestamps against `script.txt` before making captions. Use `--no-align` for a
voice-only preview; it intentionally does not create timestamps. Set
`KOKORO_MODEL` and `KOKORO_VOICES` if using models outside RayVidz's `data`.

Some kit scripts still assume Unix paths, shell tools, or Blender 5.3+. The
installed RayVidz Blender reported version 5.2.4. Validate and adapt each
rendering workflow before relying on it; the kit has not yet passed an
end-to-end Windows render.
