# RAYVIDZ architecture audit

Audit date: 2026-11-17 (Asia/Singapore)

## Existing application

- The app is a FastAPI + SQLAlchemy + SQLite backend and a React/TypeScript frontend served from `frontend/dist`.
- Projects, scenes, assets, and export jobs are stored in SQLite; uploaded media and finished exports live under `data/`.
- Project asset routes enforce project ownership and resolved-path checks. LAN binding requires `RAYVIDZ_AUTH_TOKEN`; API access is checked by middleware.
- Export and lyrics-video jobs use a single worker. Job records persist in SQLite; queued jobs are restored at startup, while a job interrupted in `running` state is marked failed with a retry message.
- Existing video composition uses FFmpeg, with an NVENC smoke check and software-encoding fallback. It verifies that FFprobe can read the resulting video.
- Local Ollama support generates storyboards and lyric assistance. Speech and lyric transcription use `faster-whisper` on CPU (the code does not import WhisperX).
- An existing ComfyUI/LTX workflow and prior project media are present under `data/creative/rayvids/`, but the ComfyUI server did not respond at `127.0.0.1:8188` during this audit. Ollama did respond locally.

## Gaps observed before production work

- No versioned common scene/timeline manifest, workflow registry, capability-based workflow selection, or agent production API exists.
- No persistent character/asset registry, Blender scene adapter, HyperFrames adapter, or autonomous visual QA exists.
- Hardware reporting is limited to FFmpeg/NVENC health. It does not report GPU/VRAM, RAM/storage, CUDA/PyTorch compatibility, or optional-engine availability.
- The SQLite-backed job record and restart recovery are useful foundations, but rendering is currently limited to the existing FFmpeg video/lyrics exporters.
- Existing authentication protects remote API requests when LAN mode is enabled. Loopback mode is unauthenticated by design; remote agent access must continue to require the configured token.

## Current execution environment

- Windows reports a GeForce GTX 1650 Ti with 4096 MiB VRAM, driver 457.49, and NVML compute capability 7.5. The available memory changes with workload; the runtime probe reported about 3.8 GiB free. This differs from the RTX 3060 described in the existing project status file, so runtime detection must be authoritative.
- The project virtual environment is Python 3.13 and includes PyAV 18.1 with H.264/AAC encoders. PyTorch is not installed. Ollama responds locally with `qwen3:1.7b`, `qwen3:4b`, and `qwen2.5-coder:7b`.
- Blender 5.2.4 LTS was obtained as the official portable Windows build and its SHA-256 matched Blender's published checksum. The pipeline detected the GTX 1650 Ti, selected its `low_vram` profile, rendered 300 frames, and passed MP4 decode QA. The final clip has no audio stream because this sample declares no audio asset.
- ComfyUI did not respond at `127.0.0.1:8188`, and the HyperFrames CLI is not installed. The Mystery Doors workflow used Blender and PyAV, with no renderer substitution.

## Integration choices

- Keep the current FastAPI/SQLite project model and job worker. Add production services as modules and route through the existing project-scoped API and job records.
- Treat Blender as an optional executable backend using a versioned, validated scene manifest and controlled scripts. Gate workflows on detected capabilities.
- Treat ComfyUI as an optional local HTTP backend. Its documented `/prompt`, `/history/{prompt_id}`, and `/view` flow is suitable for submission, status, and output retrieval.
- HyperFrames is an optional composition CLI/backend, not a 3D renderer. Its current CLI requires Node.js 22+ and FFmpeg; it is unavailable in this shell. Keep the existing FFmpeg/PyAV path available and never label it as HyperFrames.

## References checked

- [Blender command-line manual](https://docs.blender.org/manual/en/latest/advanced/command_line/)
- [ComfyUI server API routes](https://github.com/Comfy-Org/docs/blob/main/development/comfyui-server/comms_routes.mdx)
- [ComfyUI API example](https://github.com/Comfy-Org/ComfyUI/blob/master/script_examples/websockets_api_example.py)
- [HyperFrames CLI guide](https://github.com/heygen-com/hyperframes/blob/main/docs/developers/cli.mdx)
- [HyperFrames CLI requirements](https://github.com/heygen-com/hyperframes/blob/main/packages/cli/README.md)
