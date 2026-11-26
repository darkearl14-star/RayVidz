# RAYVIDZ 2.1 — Mystery Doors Sample

This 10-second sample was produced through the RAYVIDZ idea-to-video workflow. It uses a structured, approved script, a compiled storyboard, Blender for scene rendering, and PyAV for caption and audio composition.

## Delivered files

- The rendered `Mystery-Doors-10s.mp4` is intentionally omitted from the public source repository; recreate it locally using the steps below.
- [audio-timeline.wav](audio-timeline.wav) — 48 kHz stereo mix, exactly 10 seconds, with six timed sound effects.
- [Mystery-Doors-Source.blend](Mystery-Doors-Source.blend) — reusable Blender scene and character rig.
- [script-approved.json](script-approved.json), [storyboard.json](storyboard.json), and [production-manifest.json](production-manifest.json) — approved story and rendered scene timeline.
- [caption-timeline.json](caption-timeline.json) and [captions.srt](captions.srt) — timed on-screen captions.
- [sound-effects.json](sound-effects.json) — generated sound-effect cue plan.
- [technical-validation.json](technical-validation.json) — final render and audio QA report.

## Audio

The locally rendered MP4 has an AAC audio track. The six mixed sound effects are a door creak, pop, cluck, two stingers, and a footstep. This sample has no narration or music; its audio is the sound effects.

## Verification

The render completed and passed the 2.1 acceptance checks: 1920×1080, 30 FPS, 300 frames, 10 seconds, H.264/AAC, five caption cues, and six SFX cues marked `mixed`. The WAV mix is 48 kHz stereo, 480,000 samples per channel, with nonzero audio level. The final report is in `technical-validation.json`.

## Recreate the sample

From the repository root, run:

```powershell
.\.venv\Scripts\python.exe samples\mystery-doors\create_sample_project.py
```

The script uses the project and saved job records, requests local Qwen through Ollama when available, and falls back to the built-in template generator when needed. It compiles the storyboard and caption/SFX timelines, renders with Blender, composes the video and audio, validates the output, then saves the MP4 and source artifacts. A completed matching render can be validated and finalized without rendering it again.

Blender is detected at `tools\blender\blender.exe` when present and is not included with the source repository. Optional Piper/Kokoro narration engines were unavailable during this sample run, and narration was not requested. No proprietary game assets or logos are used.
