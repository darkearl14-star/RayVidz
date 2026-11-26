# RAYVIDZ Windows setup package

`RAYVIDZ-Setup.exe` is a small Windows Forms setup app. It is built with the .NET Framework compiler included on Windows and launches the PowerShell provisioner beside it.

## Build and run

From the RAYVIDZ package folder:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\installer\Build-SetupApp.ps1
```

Then double-click `setup.cmd` or `installer\RAYVIDZ-Setup.cmd`. The setup app installs into `%LOCALAPPDATA%\Programs\RAYVIDZ` by default. It preserves the user's existing project data folder, creates a desktop shortcut, and stores media/projects under `%LOCALAPPDATA%\RayVidz\data`.

To make a distributable ZIP containing the RAYVIDZ source and the local Blender runtime when available:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\installer\Build-Windows-Package.ps1
```

The ZIP omits the development virtual environment, Node modules, project database, generated renders, and exports. Setup installs or verifies Python 3.12/3.13, Node.js 20.19+ or 22.12+, FFmpeg, Blender, Python packages, and frontend packages. The checked-by-default narration option installs Kokoro ONNX and downloads the English model/voice assets with SHA-256 verification. First-time Whisper transcription downloads Faster-Whisper's `small` model on demand.

An internet connection and WinGet are required for missing software and Python/Node packages. The bundled Blender folder is about 1 GB uncompressed; the output ZIP is correspondingly large. If the package omits Blender, Setup attempts the Windows Package Manager package and reports a clear error if Blender cannot be located.

Ollama/Qwen, ComfyUI, and image-generation models are optional and are not part of the baseline Blender-to-PyAV setup. The setup app detects the NVIDIA driver/GPU but does not replace device drivers. It does not claim that the selected GPU was used; RAYVIDZ's hardware/capability panel is the source of truth.

## Remote access

The network option protects the browser API and agent API with separately generated tokens encrypted for the Windows user who installed RAYVIDZ. Use **Show access tokens** to copy them. The installer does not publish a public endpoint or change router/firewall rules. To reach the studio over the internet, use a named Cloudflare Tunnel with a Cloudflare Access policy. See [REMOTE_ACCESS.md](REMOTE_ACCESS.md).

## Lyrics timing

The lyric-sync and subtitle-transcription path uses Faster-Whisper (`small`, CPU/int8 by default). It does not use WhisperX. Qwen through Ollama is optional for lyric cleanup/formatting suggestions and is not needed for timing or MP4 export.
