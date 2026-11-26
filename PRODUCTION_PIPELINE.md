# RAYVIDZ production pipeline

> **Legacy compatibility reference.** The custom manifest compiler and its geometry workflow remain available to preserve existing projects. New advanced productions should be created with native Blender by a trusted external agent/operator and imported as documented in [RAYVIDZ_V2_HUB.md](RAYVIDZ_V2_HUB.md). Uploaded scripts are never automatically executed.

RAYVIDZ stores production manifests, creative scripts, generated media, render jobs, and QA reports alongside its existing projects and SQLite job queue.

## Agent and creative API

Set `RAYVIDZ_AGENT_TOKEN` before starting RAYVIDZ to enable agent-scoped routes. Agent requests send `X-RayVidz-Agent-Token`; LAN requests also need the existing `RAYVIDZ_AUTH_TOKEN` for host access. `GET /api/agent/tools` lists the current operations.

The 2.1 creative operations include:

- `list_scripts`, `generate_script`, `revise_script`, and `approve_script`
- `generate_storyboard` and `generate_caption_timeline`
- `generate_dialogue_audio` and `attach_sound_effects`
- `render_project` and `validate_video`

The existing production API continues to provide project-scoped character and asset registration, ComfyUI image generation, scene/object/animation edits, manifest inspection, render submission, status, and protected output retrieval. There is no arbitrary shell or ComfyUI node execution. Schemas reject unknown fields, asset paths are checked against their project, and generated image candidates remain unapproved until reviewed.

The creative REST endpoints have browser routes under `/api/projects/{project_id}/idea/` and agent aliases under `/api/agent/projects/{project_id}/`. A script can be submitted directly as structured JSON by Codex. Local Ollama/Qwen generation and natural-language revision are optional. Without Ollama, the app can still build a structured offline draft; editors and agents can directly revise its JSON.

## Script, storyboard, and storage

Creative scripts use typed schema `2.1.0`. The API normalizes scene and shot lengths to integer frames and ensures they sum to the requested duration. Drafts and revisions are stored in the project database and atomically snapshotted at:

```text
data/production/projects/<project_id>/scripts/<script_id>/versions/v0001.json
data/production/projects/<project_id>/scripts/<script_id>/current.json
data/production/projects/<project_id>/scripts/<script_id>/approved.json
data/production/projects/<project_id>/storyboards/<script_id>-v0001.json
data/production/projects/<project_id>/captions/<script_id>-v0001.srt
```

The renderer keeps the existing manifest schema (`1.0.0`) and project-scoped character/asset registry. Each storyboard shot has integer frame boundaries for captions and audio cues; second-based times are derived for compatibility with Blender and the current renderer.

## Backends and audio

- **Blender** builds reusable blocky characters, doors, chests, potatoes, chickens, and eyes; it renders a numbered frame sequence and retains the `.blend` source. Production manifests can also place an uploaded image asset as an `image_plane` in a scene and animate it with existing object keyframes. This supports full-frame image plates and transparent PNG sprites on the local worker.
- **PyAV** composes frames, bitmap captions, visual effects, and a synchronized stereo mix into H.264/AAC MP4. Caption rendering supports positioning, safe margins, outlines, shadows, pop/fade/typewriter/karaoke animation, and configurable colors and size.
- **Audio timeline** creates procedural local sound effects and optional music beds, mixes imported project audio, and supports dialogue/narration when an optional local TTS engine is configured. Piper and Kokoro are detected when installed. If neither is configured, SFX and music still work; optional speech cues are reported as skipped.
- **ComfyUI** supports bounded core-node txt2img and reference-image img2img workflows. Outputs are size-limited and stored as unapproved project candidates.
- **Ollama** can use an existing Qwen model for script generation and revision. RAYVIDZ does not download model weights automatically.
- **HyperFrames** has a separate HTML composition adapter; the verified production path remains Blender plus PyAV.

The worker performs a manifest timeline audit before rendering. It checks caption timing and bounds, required SFX, shot/scene coverage, and audio cue bounds. Final validation decodes the MP4 and checks dimensions, FPS, frame count, duration, codec, sampled black frames, and audio/video duration.

## Standard Shorts outro

Every finished Short ends with a brief, cheerful spoken “like and subscribe” reminder, a visible end card, and a notification-bell cue. Let the story's final gag or emotional beat land first, then hold the outro long enough to read and hear it clearly. Include the CTA in the narration script, caption/audio cue timeline, sound mix, and final render; use an original or bundled bell sound. This is the RayVidz project preference for every Short format.

## Approved remote GPU workers

The **GPU sharing** page can enroll another full RAYVIDZ installation as a render worker. The Hub administrator creates a one-use invitation; the worker sends an access request; and an authenticated Hub user approves or rejects it. Each worker receives a separate random credential. The Hub stores its hash, while the worker protects the credential with Windows DPAPI for the current Windows account. The current app uses its existing shared Hub access token for administration; it does not yet provide named user accounts or per-user admin roles.

Only queued `production_render` jobs are eligible for remote dispatch. Enrollment currently requires an NVIDIA GPU detected by `nvidia-smi`; approved workers must also mark it available. They poll the Hub, receive the validated production manifest and referenced audio inputs, render frames with Blender EEVEE, compose audio and the MP4 with PyAV, then upload the result. The Hub validates the returned MP4 and retains the output and report. Other exports, including lyrics-video jobs and ordinary image/video exports, remain on the Hub. This version records the worker hardware profile but does not collect per-render GPU utilization telemetry or independently prove that Blender selected a particular physical GPU.

The worker's RAYVIDZ app must remain running and its computer awake. With no available worker, the Hub uses its existing local queue. If a worker is marked available but temporarily offline, production jobs stay queued until a worker reconnects. Remote Hub URLs require HTTPS. A Cloudflare Access service token can be supplied by a worker when the tunnel is protected by a machine-auth policy. Image-plane assets currently render on the local worker; the remote transfer format does not yet copy image-plane files to a worker.

## Recreate the Mystery Doors sample

`samples/mystery-doors/idea.txt` is the complete user-facing input. The runner generates and saves a structured script, approves it, compiles the storyboard/captions/audio timeline, submits a persistent Blender job, and replaces the sample MP4 only after the video and required audio pass validation.

```powershell
.\.venv\Scripts\python.exe samples\mystery-doors\create_sample_project.py
```

The output target is 10 seconds, 1920x1080, 30 FPS, exactly 300 frames, H.264, with sound effects. Scripts, storyboard, caption timeline/SRT, the rendered WAV mix, source blend, and technical report are retained beside the MP4.

## Verification

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

The suite covers creative script persistence and approval, exact frame allocation, audio cue mixing, PyAV composition, and the existing export/production APIs. If FFmpeg is installed outside the workspace, set `FFMPEG_PATH` and `FFPROBE_PATH` before running the legacy export test.
