# RAYVIDZ

RAYVIDZ is a local-first video production studio for Windows. It stores project data, uploaded media, and MP4 exports in this project's `data` directory. The web app runs on FastAPI and SQLite and serves the React interface from the same local origin.

The current production direction is **UI-first**: external agents create advanced scenes with native Blender; RAYVIDZ organizes source files and renders, tracks deliverable versions, and provides project review, feedback, monitoring, and read-only storage analysis. Uploaded Blender scripts are not executed automatically. See [RAYVIDZ V2 production hub](RAYVIDZ_V2_HUB.md) for the deliverable schema and handoff.

## Start the studio

Run `setup.cmd` once, then launch the **RAYVIDZ** desktop shortcut or `start.cmd`. Setup checks the local render PC, installs missing runtimes and app dependencies, and builds the interface. It supports Python 3.12/3.13, Node.js 22 or newer, FFmpeg, Blender, and optional local Kokoro narration. Project data is kept under `%LOCALAPPDATA%\RayVidz\data` for installer-based installs.

## What works

- Create and reopen projects, edit topics and scripts, and save locally to SQLite.
- Generate a typed script from a short idea, review and edit its JSON, revise it with local Qwen, approve a version, and compile an exact-frame storyboard.
- Render timed animated captions into the final video, generate local sound effects, mix audio assets, and optionally add dialogue/narration through a configured local TTS engine.
- Build or reorder a basic storyboard, set scene length and narration, and choose imported images or video clips.
- Upload images, video, and audio to local project storage.
- Create lyrics videos from MP3 audio or MP4 files, pair lyrics into two-line cues, adjust timing while listening, choose a still background or generate one automatically, and export H.264 MP4 with an SRT sidecar.
- Open **Subtitles** to transcribe speech from project audio/video with local Whisper, review and edit text/timing, save a project draft, or download an SRT file. Low-confidence cues are flagged for correction.
- Sync lyric cues against local Whisper word timestamps. Review high-confidence timing proposals before applying; uncertain cues keep their current times. The first sync downloads the model once, then analyzes audio on this computer.
- Ask the selected local Ollama model for lyric caption formatting suggestions. RayVidz checks that every cue keeps its original words and timing before offering changes to review.
- Export H.264 MP4 with fade or cut transitions, optional audio, and SRT subtitles. The exporter uses NVIDIA NVENC when a one-frame hardware check succeeds and otherwise uses software encoding.
- Track export progress in the app, cancel a job, download the MP4, and preview the latest completed export.
- Enroll GPU workers using one-time invitations, approve requests from the Hub, advertise worker availability, and dispatch queued 3D production renders to approved workers.
- Import agent-created `.blend` projects, Blender scripts, previews, finished MP4s, and audio as versioned deliverables; review in-browser, attach project/scene/file-specific feedback, compare video versions, and download retained source files.
- Search the asset library by file name, project, file type, and deliverable tags; link reusable files to other projects without copying bytes; inspect data-folder usage by category, project, and job with a read-only cleanup dry run.

Piper and Kokoro are optional local speech engines. Procedural SFX and optional music work without them. ComfyUI is a separate optional local image-generation service; it is not needed for the Blender-to-PyAV video path.

## Development

Use `build.cmd` after editing the React interface. Run the backend with `\.venv\Scripts\python.exe -m uvicorn backend.main:app --reload --host 127.0.0.1 --port 8000` while developing. Run API and export checks with `\.venv\Scripts\python.exe -m pytest`.

Installer-based installs configure `FFMPEG_PATH`, `FFPROBE_PATH`, and `BLENDER_PATH` from the detected executable paths. If you start from source, `setup.ps1` and `build.ps1` remain available. Lyrics sync and subtitle transcription use Faster-Whisper (`small`, CPU/int8 by default); there is no WhisperX integration. Qwen through Ollama is optional for lyric cleanup/formatting suggestions and is not needed for timing or MP4 export. PyAV is constrained below 19 until the pinned faster-whisper release supports its changed audio API.

## LAN access

The default binding is loopback only. The setup app can prepare authenticated LAN/tunnel mode and protects the API with generated browser and agent tokens encrypted for the installing Windows account. For a trusted LAN, manual source installs can set `RAYVIDZ_HOST` to the computer's private LAN address (or `0.0.0.0`) and set `RAYVIDZ_AUTH_TOKEN` before running `start.cmd`. For internet access, put a Cloudflare Access policy in front of a named tunnel; setup does not publish a public URL, alter router rules, or store Cloudflare credentials. See [installer/REMOTE_ACCESS.md](installer/REMOTE_ACCESS.md) for GPU worker enrollment. Do not forward the RAYVIDZ port on a public router.

Generate a token with `\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(32))"`.

## Legacy production and agent API

RAYVIDZ retains the versioned production manifest, project-scoped character and asset registry, workflow and capability selection, authenticated creative-agent routes, Blender scene compiler, ComfyUI image adapters, PyAV caption/audio composition, and MP4 technical validation for existing projects. The custom manifest compiler is compatibility functionality; it is not the primary path for new advanced productions. See [RAYVIDZ_V2_HUB.md](RAYVIDZ_V2_HUB.md) for the native Blender handoff and [PRODUCTION_PIPELINE.md](PRODUCTION_PIPELINE.md) for legacy pipeline routes.

To enable the agent API in a local PowerShell session, set a generated token before starting the app:

```powershell
$env:RAYVIDZ_AGENT_TOKEN = (& .\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(32))").Trim()
```

Agent requests send `X-RayVidz-Agent-Token`. LAN requests also need `RAYVIDZ_AUTH_TOKEN` as the normal host access credential. `GET /api/agent/tools` lists the available operations.

The [Mystery Doors sample](samples/mystery-doors/README.md) starts from `samples/mystery-doors/idea.txt` and exercises the script, storyboard, caption, SFX, Blender, and PyAV pipeline. Its project files, audio mix, and technical validation report are included; rendered video files are omitted from this source repository and can be recreated locally. See [installer/README.md](installer/README.md) for building and distributing the Windows setup package.
