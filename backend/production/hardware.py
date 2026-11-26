from __future__ import annotations

import ctypes
import importlib.util
import json
import os
import platform
import re
import shutil
import subprocess
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

from .storage import _atomic_json
from .backends import hyperframes as hyperframes_backend


PROFILE_NAMES = {"low_vram", "standard", "performance", "extended_vram", "cpu_only"}
DEFAULT_COMFYUI_URL = "http://127.0.0.1:8188"
DEFAULT_OLLAMA_URL = "http://127.0.0.1:11434"


def _configured_binary(variable: str, command: str, candidates: list[Path] | None = None) -> str | None:
    values = [os.environ.get(variable), shutil.which(command)]
    values.extend(str(path) for path in (candidates or []))
    for value in values:
        if value:
            try:
                path = Path(value).expanduser()
                if path.is_file():
                    return str(path.resolve())
            except OSError:
                continue
    return None


def _ram_bytes() -> tuple[int | None, int | None]:
    if os.name == "nt":
        class MemoryStatus(ctypes.Structure):
            _fields_ = [
                ("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
            ]
        status = MemoryStatus()
        status.dwLength = ctypes.sizeof(status)
        try:
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
                return int(status.ullTotalPhys), int(status.ullAvailPhys)
        except (AttributeError, OSError):
            pass
    try:
        pages = os.sysconf("SC_PHYS_PAGES")
        page_size = os.sysconf("SC_PAGE_SIZE")
        available = os.sysconf("SC_AVPHYS_PAGES")
        return int(pages * page_size), int(available * page_size)
    except (AttributeError, OSError, ValueError):
        return None, None


def _gpu_devices() -> tuple[list[dict[str, Any]], str | None]:
    binary = shutil.which("nvidia-smi")
    if not binary:
        candidates = [Path(r"C:\Windows\System32\nvidia-smi.exe")]
        binary = next((str(path) for path in candidates if path.is_file()), None)
    if not binary:
        return [], None
    command = [
        binary, "--query-gpu=name,memory.total,memory.free,driver_version",
        "--format=csv,noheader,nounits",
    ]
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=4, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return [], binary
    if result.returncode:
        return [], binary
    devices = []
    for line in result.stdout.splitlines():
        fields = [field.strip() for field in line.split(",")]
        if len(fields) < 4:
            continue
        total = _parse_mib(fields[1])
        free = _parse_mib(fields[2])
        devices.append({
            "name": fields[0],
            "memory_total_bytes": total,
            "memory_free_bytes": free,
            "driver_version": fields[3],
            "compute_capability": None,
        })
    compute_capabilities = _nvml_compute_capabilities(len(devices))
    for device, capability in zip(devices, compute_capabilities):
        device["compute_capability"] = capability
    return devices, binary


def _nvml_compute_capabilities(device_count: int) -> list[str | None]:
    """Read CUDA capability from NVML when older nvidia-smi builds lack the query field."""
    if device_count <= 0:
        return []
    library = None
    initialized = False
    try:
        library = ctypes.WinDLL("nvml.dll") if os.name == "nt" else ctypes.CDLL("libnvidia-ml.so.1")
        init = library.nvmlInit_v2
        init.restype = ctypes.c_int
        if init() != 0:
            return [None] * device_count
        initialized = True
        get_handle = library.nvmlDeviceGetHandleByIndex_v2
        get_handle.argtypes = [ctypes.c_uint, ctypes.POINTER(ctypes.c_void_p)]
        get_handle.restype = ctypes.c_int
        get_capability = library.nvmlDeviceGetCudaComputeCapability
        get_capability.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_int), ctypes.POINTER(ctypes.c_int)]
        get_capability.restype = ctypes.c_int
        output: list[str | None] = []
        for index in range(device_count):
            handle = ctypes.c_void_p()
            major, minor = ctypes.c_int(), ctypes.c_int()
            if get_handle(index, ctypes.byref(handle)) == 0 and get_capability(handle, ctypes.byref(major), ctypes.byref(minor)) == 0:
                output.append(f"{major.value}.{minor.value}")
            else:
                output.append(None)
        return output
    except (AttributeError, OSError, TypeError):
        return [None] * device_count
    finally:
        if initialized and library is not None:
            try:
                shutdown = library.nvmlShutdown
                shutdown.restype = ctypes.c_int
                shutdown()
            except AttributeError:
                pass


def _parse_mib(value: str) -> int | None:
    try:
        if value.strip().upper() in {"N/A", "[N/A]", "NOT SUPPORTED"}:
            return None
        return int(float(value.strip()) * 1024 * 1024)
    except (TypeError, ValueError):
        return None


def _local_json(url: str, timeout: float = 0.8) -> Any | None:
    try:
        request = urllib.request.Request(url, headers={"Accept": "application/json"})
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read(4 * 1024 * 1024))
    except (OSError, urllib.error.URLError, json.JSONDecodeError, TimeoutError):
        return None


def _service_base(variable: str, default: str) -> str:
    value = os.environ.get(variable, default).strip().rstrip("/")
    parts = urllib.parse.urlsplit(value)
    if parts.scheme not in {"http", "https"} or not parts.hostname:
        return default
    if variable not in os.environ and parts.hostname not in {"127.0.0.1", "localhost", "::1"}:
        return default
    return value


def _engine(binary: str | None, *, version_args: list[str] | None = None, timeout: float = 3.0, launcher: str | None = None) -> dict[str, Any]:
    state: dict[str, Any] = {"available": bool(binary), "path": binary, "version": None}
    if binary and version_args:
        try:
            result = subprocess.run([*([launcher] if launcher else []), binary, *version_args], capture_output=True, text=True, timeout=timeout, check=False)
            if result.returncode == 0 and (result.stdout or result.stderr).strip():
                state["version"] = (result.stdout or result.stderr).splitlines()[0][:240]
            else:
                state["available"] = False
                state["error"] = f"Version probe exited with status {result.returncode}"
        except (OSError, subprocess.TimeoutExpired) as exc:
            state["available"] = False
            state["error"] = str(exc)[:240]
    return state


def _profile_for(gpus: list[dict[str, Any]], torch_installed: bool) -> str:
    if not gpus:
        return "cpu_only"
    total = max((gpu.get("memory_total_bytes") or 0) for gpu in gpus)
    gib = total / (1024**3)
    if gib >= 24:
        return "extended_vram"
    if gib < 8:
        return "low_vram"
    model = " ".join(str(gpu.get("name", "")) for gpu in gpus)
    if gib >= 10 and re.search(r"RTX\s*(40|50)\d{2}", model, re.IGNORECASE):
        return "performance"
    return "standard"


def set_profile_override(data_dir: Path, profile: str | None) -> None:
    if profile is not None and profile not in PROFILE_NAMES:
        raise ValueError(f"Hardware profile must be one of: {', '.join(sorted(PROFILE_NAMES))}")
    path = data_dir / "production" / "settings.json"
    _atomic_json(path, {"hardware_profile_override": profile})


def _stored_profile_override(data_dir: Path) -> str | None:
    path = data_dir / "production" / "settings.json"
    try:
        value = json.loads(path.read_text(encoding="utf-8")).get("hardware_profile_override")
        return value if value in PROFILE_NAMES else None
    except (OSError, json.JSONDecodeError, AttributeError):
        return None


def detect_capabilities(
    data_dir: Path, *, ffmpeg_path: str | None = None, ffprobe_path: str | None = None,
    profile_override: str | None = None,
) -> dict[str, Any]:
    gpu_devices, nvidia_smi = _gpu_devices()
    total_ram, free_ram = _ram_bytes()
    disk = shutil.disk_usage(data_dir)
    try:
        import multiprocessing
        cpu_count = multiprocessing.cpu_count()
    except NotImplementedError:
        cpu_count = 1
    torch_spec = importlib.util.find_spec("torch")
    comfy_base = _service_base("COMFYUI_URL", DEFAULT_COMFYUI_URL)
    comfy_system = _local_json(f"{comfy_base}/system_stats")
    comfy_models: dict[str, list[str]] = {}
    if isinstance(comfy_system, dict):
        for family in ("checkpoints", "loras", "controlnet", "vae", "diffusion_models"):
            value = _local_json(f"{comfy_base}/models/{family}")
            if isinstance(value, list):
                comfy_models[family] = [str(item) for item in value]
    ollama_base = _service_base("OLLAMA_HOST", DEFAULT_OLLAMA_URL)
    ollama_data = _local_json(f"{ollama_base}/api/tags")
    ollama_models = []
    if isinstance(ollama_data, dict):
        ollama_models = [str(item.get("name", "")) for item in ollama_data.get("models", []) if isinstance(item, dict) and item.get("name")]

    root = Path(__file__).resolve().parents[2]
    ffmpeg = ffmpeg_path or hyperframes_backend.ffmpeg_path()
    ffprobe = ffprobe_path or _configured_binary("FFPROBE_PATH", "ffprobe")
    local_app_data = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))
    blender_candidates = [
        root / "tools" / "blender" / "blender.exe",
        Path(r"C:\Program Files\Blender Foundation\Blender\blender.exe"),
    ]
    blender = _configured_binary("BLENDER_PATH", "blender", blender_candidates)
    node_candidates = [root / "frontend" / "node.exe"]
    try:
        for package in (local_app_data / "Microsoft" / "WinGet" / "Packages").glob("OpenJS.NodeJS*"):
            node_candidates.extend(build / "node.exe" for build in package.glob("node-v*"))
    except OSError:
        pass
    node = _configured_binary("NODE_PATH", "node", node_candidates)
    hyperframes = hyperframes_backend.cli_path() or _configured_binary("HYPERFRAMES_PATH", "hyperframes.cmd", [root / "frontend" / "node_modules" / ".bin" / "hyperframes.cmd"])
    blender_state = _engine(blender, version_args=["--version"])
    comfy_state = {"available": isinstance(comfy_system, dict), "url": comfy_base, "models": comfy_models}
    hyperframes_state = _engine(hyperframes, version_args=["--version"], timeout=12, launcher=node if hyperframes and hyperframes.endswith(".mjs") else None)
    node_state = _engine(node, version_args=["--version"])
    node_match = re.search(r"(?:v)?(\d+)", str(node_state.get("version") or ""))
    node_major = int(node_match.group(1)) if node_match else None
    node_supported = node_major is not None and node_major >= 22
    hyperframes_state["node_available"] = node_supported
    hyperframes_state["node_version"] = node_state.get("version")
    hyperframes_state["node_minimum_major"] = 22
    hyperframes_state["ffmpeg_available"] = bool(ffmpeg)
    ffmpeg_state = _engine(ffmpeg, version_args=["-version"])
    hyperframes_state["available"] = bool(hyperframes_state["available"] and node_supported and ffmpeg_state["available"])
    ffprobe_state = _engine(ffprobe, version_args=["-version"])
    torch_state: dict[str, Any] = {
        "installed": torch_spec is not None, "cuda_available": False, "version": None,
        "compatibility": "not_installed" if torch_spec is None else "not_checked",
    }
    if torch_spec is not None:
        try:
            from importlib.metadata import PackageNotFoundError, version
            try:
                torch_state["version"] = version("torch")
            except PackageNotFoundError:
                pass
            import torch
            torch_state["cuda_available"] = bool(torch.cuda.is_available())
            torch_state["cuda_version"] = torch.version.cuda
            if torch.cuda.is_available():
                torch_state["cuda_devices"] = []
                for index in range(torch.cuda.device_count()):
                    properties = torch.cuda.get_device_properties(index)
                    capability = f"{properties.major}.{properties.minor}"
                    torch_state["cuda_devices"].append({
                        "name": properties.name,
                        "compute_capability": capability,
                        "memory_total_bytes": int(properties.total_memory),
                    })
                    if index < len(gpu_devices):
                        gpu_devices[index]["compute_capability"] = capability
            torch_state["compatibility"] = "cuda_available" if torch_state["cuda_available"] else (
                "cpu_only" if not gpu_devices else "cuda_unavailable"
            )
        except Exception as exc:
            torch_state["error"] = str(exc)[:240]

    auto_profile = _profile_for(gpu_devices, torch_spec is not None)
    override = (profile_override or _stored_profile_override(data_dir) or os.environ.get("RAYVIDZ_HARDWARE_PROFILE", "")).strip().lower()
    profile = override if override in PROFILE_NAMES else auto_profile
    pyav_available = importlib.util.find_spec("av") is not None
    pyav_h264 = False
    pyav_aac = False
    if pyav_available:
        try:
            import av
            pyav_h264 = av.codec.Codec("libx264", "w").name == "libx264"
            pyav_aac = av.codec.Codec("aac", "w").name == "aac"
        except Exception:
            pass
    try:
        from .audio import speech_capabilities
        tts_state = speech_capabilities()
    except Exception as exc:
        tts_state = {"available": False, "error": str(exc)[:240]}
    return {
        "hardware": {
            "profile": profile,
            "auto_profile": auto_profile,
            "profile_override": override if override in PROFILE_NAMES else None,
            "cpu": {"name": os.environ.get("PROCESSOR_IDENTIFIER") or platform.processor(), "logical_cores": cpu_count},
            "ram": {"total_bytes": total_ram, "available_bytes": free_ram},
            "storage": {"path": str(data_dir.resolve()), "total_bytes": disk.total, "free_bytes": disk.free},
            "gpus": gpu_devices,
            "nvidia_smi": nvidia_smi,
        },
        "engines": {
            "blender": blender_state,
            "comfyui": comfy_state,
            "hyperframes": hyperframes_state,
            "node": node_state,
            "ffmpeg": ffmpeg_state,
            "ffprobe": ffprobe_state,
            "ollama": {"available": bool(ollama_models), "url": ollama_base, "models": ollama_models},
            "pytorch": torch_state,
            "pyav": {"available": pyav_available, "h264_encoder": pyav_h264, "aac_encoder": pyav_aac},
            "tts": tts_state,
            "audio_generation": {"procedural_sfx": pyav_available and importlib.util.find_spec("numpy") is not None},
        },
        "installed_models": {**comfy_models, "ollama": ollama_models},
        "capabilities": [
            name for name, state in {
                "blender": blender_state["available"], "comfyui": comfy_state["available"],
                "hyperframes": hyperframes_state["available"], "ffmpeg": ffmpeg_state["available"],
                "ffprobe": ffprobe_state["available"], "ollama": bool(ollama_models),
                "pytorch_cuda": torch_state["cuda_available"], "pyav": pyav_available and pyav_h264,
                "local_tts": bool(tts_state.get("available")),
                "procedural_sfx": pyav_available and importlib.util.find_spec("numpy") is not None,
            }.items() if state
        ],
    }
