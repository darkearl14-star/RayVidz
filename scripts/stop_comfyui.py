"""Stop only the ComfyUI process started by RayVidz's local launcher."""

from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PID_FILE = ROOT / "data/local-video/comfyui/comfyui.pid"


def main() -> None:
    if not PID_FILE.exists():
        print("No ComfyUI PID recorded by the RayVidz launcher.")
        return
    try:
        pid = int(PID_FILE.read_text(encoding="ascii").strip())
        os.kill(pid, 15)
    except (ValueError, OSError, ProcessLookupError):
        print("The recorded ComfyUI process is already stopped.")
    else:
        print(f"Stopped ComfyUI process {pid}.")
    PID_FILE.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
