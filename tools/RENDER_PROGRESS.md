# Render progress and token tracking

From the RayVidz folder, check the current rainbow-egg render once:

```powershell
.\.venv\Scripts\python.exe tools\render_progress.py --once
```

Leave off `--once` for a live display. Ctrl+C closes the monitor without stopping a render that it started. If a render was interrupted and its numbered frames remain, resume it with `--start --resume`.

For future productions, copy and adapt an episode's `render_worker.ps1` and `render_final.ps1` to the new episode folder, including the Blender file, frame count, and finish script. Update `--total` and `--seconds` in the launcher to match the video. Starting the launcher starts the worker and shows progress; the monitor refuses to start if that episode already has rendered frames. To attach without starting a render, pass `--episode 'Episode Sources\your-video'` and the matching `--total` and `--seconds`.

Frame percentage comes from the highest saved numbered frame (or a worker's cumulative `Frames rendered` count). During encoding the percentage comes from the encoder's `Encoded seconds` log messages. ETA is a projection and may change with render speed. A completed frame render is not the same as a finished video.

The local Blender render, encoding and monitor do not use AI tokens. Token use for planning and production is not exposed to this script. If an actual usage report or a separately calculated rough estimate is available, record its input and output counts for that episode:

```powershell
.\.venv\Scripts\python.exe tools\render_progress.py --episode 'Episode Sources\your-video' --record-tokens 12000 3000 --estimate
```

The numbers above are only an example. Omit `--estimate` for reported counts. The saved `token-usage.json` says the numbers were entered manually; it does not claim to measure the session automatically. Later AI-assisted conversation or review can add tokens after the render starts.
