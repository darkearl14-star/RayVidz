"""Install the downloaded portable ComfyUI + LTX assets into RayVidz data."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path, PurePosixPath, PureWindowsPath

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data/local-video/comfyui"
DOWNLOADS = ROOT / "data/local-video/downloads"
PORTABLE = ROOT / "ComfyUI_portable"
EXTRACTOR = ROOT / "data/local-video/tools/7zr.exe"
ARCHIVE = DOWNLOADS / "ComfyUI_windows_portable_nvidia.7z"
CHECKPOINT = DOWNLOADS / "ltxv-2b-0.9.6-distilled-04-25.safetensors"
ENCODER = DOWNLOADS / "t5xxl_fp8_e4m3fn.safetensors"
EXPECTED_SIZES = {
    ARCHIVE.name: 2_071_479_423,
    CHECKPOINT.name: 6_340_744_028,
    ENCODER.name: 4_893_934_904,
}


def require_complete(path: Path) -> None:
    if not path.is_file():
        raise SystemExit(f"Required file is missing: {path}")
    expected = EXPECTED_SIZES[path.name]
    actual = path.stat().st_size
    if actual != expected:
        raise SystemExit(f"Download is incomplete: {path.name} ({actual:,}/{expected:,} bytes)")


def require_installed_or_downloaded(source: Path, destination: Path) -> None:
    if destination.is_file() and destination.stat().st_size == EXPECTED_SIZES[source.name]:
        return
    require_complete(source)


def safe_archive_members(listing: str) -> None:
    for line in listing.splitlines():
        if not line.startswith("Path = "):
            continue
        member = line[7:].strip()
        if Path(member).resolve() == ARCHIVE.resolve():
            # 7-Zip includes the input archive itself as the first Path entry.
            continue
        posix = PurePosixPath(member.replace("\\", "/"))
        windows = PureWindowsPath(member)
        if posix.is_absolute() or windows.is_absolute() or ".." in posix.parts:
            raise SystemExit(f"Unsafe path in ComfyUI archive: {member}")


def locate_comfy() -> tuple[Path, Path, Path]:
    main_files = [path for path in PORTABLE.rglob("main.py") if (path.parent / "comfy").is_dir()]
    if not main_files:
        raise SystemExit("Could not locate the ComfyUI main.py after extraction")
    main = main_files[0]
    comfy_root = main.parent
    portable_root = comfy_root.parent
    candidates = [portable_root / "python_embeded" / "python.exe", portable_root / "python_embedded" / "python.exe"]
    python_exe = next((path for path in candidates if path.is_file()), None)
    if python_exe is None:
        raise SystemExit("Could not locate ComfyUI's bundled Python runtime")
    return portable_root, comfy_root, python_exe


def stage_assets() -> None:
    models = DATA / "models"
    checkpoints = models / "checkpoints"
    encoders = models / "text_encoders"
    checkpoints.mkdir(parents=True, exist_ok=True)
    encoders.mkdir(parents=True, exist_ok=True)
    for source, destination in (
        (CHECKPOINT, checkpoints / CHECKPOINT.name),
        (ENCODER, encoders / ENCODER.name),
    ):
        if destination.is_file() and destination.stat().st_size == EXPECTED_SIZES[source.name]:
            continue
        destination.parent.mkdir(parents=True, exist_ok=True)
        source.replace(destination)

    input_dir = DATA / "input"
    input_dir.mkdir(parents=True, exist_ok=True)
    for asset in (ROOT / "data/creative/shadow-rimuru/assets").glob("scene-*.png"):
        shutil.copy2(asset, input_dir / asset.name)

    workflow_dir = DATA / "user/default/workflows/RayVidz"
    workflow_dir.mkdir(parents=True, exist_ok=True)
    for workflow in (ROOT / "data/local-video/workflows").glob("*.json"):
        shutil.copy2(workflow, workflow_dir / workflow.name)
    (DATA / "output").mkdir(parents=True, exist_ok=True)
    (DATA / "custom_nodes").mkdir(parents=True, exist_ok=True)


def main() -> None:
    installed = list(PORTABLE.rglob("main.py")) if PORTABLE.exists() else []
    comfy_mains = [path for path in installed if (path.parent / "comfy").is_dir()]
    if not comfy_mains:
        require_complete(ARCHIVE)
    for source, destination in (
        (CHECKPOINT, DATA / "models/checkpoints" / CHECKPOINT.name),
        (ENCODER, DATA / "models/text_encoders" / ENCODER.name),
    ):
        require_installed_or_downloaded(source, destination)
    if not EXTRACTOR.is_file():
        raise SystemExit(f"Official 7-Zip extractor is missing: {EXTRACTOR}")

    PORTABLE.mkdir(parents=True, exist_ok=True)
    if not comfy_mains:
        subprocess.run([str(EXTRACTOR), "t", str(ARCHIVE)], check=True, capture_output=True)
        listing = subprocess.run(
            [str(EXTRACTOR), "l", "-slt", str(ARCHIVE)],
            check=True,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        ).stdout
        safe_archive_members(listing)
        subprocess.run([str(EXTRACTOR), "x", str(ARCHIVE), f"-o{PORTABLE}", "-y"], check=True)

    portable_root, comfy_root, python_exe = locate_comfy()
    stage_assets()
    for model in (DATA / "models/checkpoints" / CHECKPOINT.name, DATA / "models/text_encoders" / ENCODER.name):
        if model.stat().st_size != EXPECTED_SIZES[model.name]:
            raise SystemExit(f"Installed model verification failed: {model}")
    runtime = {
        "portable_root": str(portable_root),
        "comfy_root": str(comfy_root),
        "main_py": str(comfy_root / "main.py"),
        "python_exe": str(python_exe),
        "base_directory": str(DATA),
        "local_url": "http://127.0.0.1:8188",
    }
    runtime_path = DATA / "runtime.json"
    runtime_path.parent.mkdir(parents=True, exist_ok=True)
    runtime_path.write_text(json.dumps(runtime, indent=2), encoding="utf-8")
    print(f"ComfyUI installed at: {portable_root}")
    print(f"LTX checkpoint: {(DATA / 'models/checkpoints' / CHECKPOINT.name).stat().st_size:,} bytes")
    print(f"T5 FP8 encoder: {(DATA / 'models/text_encoders' / ENCODER.name).stat().st_size:,} bytes")
    print("Six image-to-video workflows and six reference images are staged.")
    print("Run start-comfyui.cmd to open the local UI.")


if __name__ == "__main__":
    main()
