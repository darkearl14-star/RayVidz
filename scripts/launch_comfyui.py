"""Launch the local ComfyUI backend on loopback and open its UI."""

from __future__ import annotations

import json
import os
import subprocess
import time
import urllib.error
import urllib.request
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data/local-video/comfyui"
RUNTIME = DATA / "runtime.json"
LOG = ROOT / "data/local-video/comfyui.log"
PID = DATA / "comfyui.pid"


def server_is_up(url: str) -> bool:
    try:
        with urllib.request.urlopen(f"{url}/system_stats", timeout=2) as response:
            return response.status == 200
    except (urllib.error.URLError, TimeoutError, OSError):
        return False


def main() -> None:
    if not RUNTIME.is_file():
        raise SystemExit("ComfyUI is not installed yet. Run scripts\\install_local_i2v.py after the downloads finish.")
    runtime = json.loads(RUNTIME.read_text(encoding="utf-8"))
    url = runtime["local_url"]
    if server_is_up(url):
        print(f"ComfyUI is already running at {url}")
        webbrowser.open(url)
        return

    python_exe = Path(runtime["python_exe"])
    main_py = Path(runtime["main_py"])
    base_dir = Path(runtime["base_directory"])
    if not python_exe.is_file() or not main_py.is_file():
        raise SystemExit("The ComfyUI installation is incomplete; rerun scripts\\install_local_i2v.py.")
    base_dir.mkdir(parents=True, exist_ok=True)
    LOG.parent.mkdir(parents=True, exist_ok=True)
    with LOG.open("a", encoding="utf-8") as log:
        process = subprocess.Popen(
            [
                str(python_exe), "-s", str(main_py), "--windows-standalone-build",
                "--base-directory", str(base_dir), "--lowvram", "--listen", "127.0.0.1",
            ],
            cwd=main_py.parent,
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=subprocess.STDOUT,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    PID.write_text(str(process.pid), encoding="ascii")
    for _ in range(90):
        if process.poll() is not None:
            raise SystemExit(f"ComfyUI exited during startup. See {LOG}")
        if server_is_up(url):
            webbrowser.open(url)
            print(f"ComfyUI is ready at {url} (PID {process.pid})")
            return
        time.sleep(1)
    raise SystemExit(f"ComfyUI did not start within 90 seconds. See {LOG}")


if __name__ == "__main__":
    main()
