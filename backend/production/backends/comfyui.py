from __future__ import annotations

import json
import mimetypes
import os
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path
from typing import Any, Callable


class ComfyUIError(RuntimeError):
    pass


def base_url() -> str:
    return os.environ.get("COMFYUI_URL", "http://127.0.0.1:8188").strip().rstrip("/")


def request_json(method: str, route: str, payload: dict[str, Any] | None = None, *, timeout: float = 10.0) -> Any:
    url = f"{base_url()}/{route.lstrip('/')}"
    body = json.dumps(payload).encode("utf-8") if payload is not None else None
    request = urllib.request.Request(url, data=body, method=method, headers={"Content-Type": "application/json", "Accept": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read(8 * 1024 * 1024)
    except (OSError, urllib.error.URLError, TimeoutError) as exc:
        raise ComfyUIError(f"ComfyUI request failed: {exc}") from exc
    try:
        return json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ComfyUIError("ComfyUI returned invalid JSON") from exc


def list_models(family: str = "checkpoints") -> list[str]:
    if family not in {"checkpoints", "loras", "controlnet", "vae", "diffusion_models"}:
        raise ValueError("Unsupported ComfyUI model family")
    value = request_json("GET", f"models/{family}")
    if not isinstance(value, list):
        return []
    return [str(item) for item in value]


def make_txt2img_workflow(
    *, model: str, prompt: str, negative_prompt: str = "", seed: int = 0,
    width: int = 768, height: int = 768, steps: int = 20, cfg: float = 6.5,
) -> dict[str, Any]:
    available = list_models("checkpoints")
    if model not in available:
        raise ComfyUIError("The selected checkpoint is not installed in ComfyUI")
    validate_prompts(prompt, negative_prompt)
    width = max(256, min(2048, int(width) // 64 * 64))
    height = max(256, min(2048, int(height) // 64 * 64))
    steps = max(1, min(60, int(steps)))
    cfg = max(0.0, min(20.0, float(cfg)))
    seed = int(seed) % (2**64)
    return {
        "1": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": model}},
        "2": {"class_type": "CLIPTextEncode", "inputs": {"text": prompt, "clip": ["1", 1]}},
        "3": {"class_type": "CLIPTextEncode", "inputs": {"text": negative_prompt, "clip": ["1", 1]}},
        "4": {"class_type": "EmptyLatentImage", "inputs": {"width": width, "height": height, "batch_size": 1}},
        "5": {"class_type": "KSampler", "inputs": {
            "seed": seed, "steps": steps, "cfg": cfg, "sampler_name": "euler", "scheduler": "normal",
            "denoise": 1.0, "model": ["1", 0], "positive": ["2", 0], "negative": ["3", 0], "latent_image": ["4", 0],
        }},
        "6": {"class_type": "VAEDecode", "inputs": {"samples": ["5", 0], "vae": ["1", 2]}},
        "7": {"class_type": "SaveImage", "inputs": {"filename_prefix": "rayvidz/generated", "images": ["6", 0]}},
    }


def validate_prompts(prompt: str, negative_prompt: str = "") -> None:
    if not prompt.strip() or len(prompt) > 4000 or len(negative_prompt) > 4000:
        raise ValueError("Prompts must be non-empty and no longer than 4000 characters")


def upload_input_image(source: Path, *, filename: str, subfolder: str = "rayvidz") -> dict[str, str]:
    source = source.resolve(strict=True)
    suffix = source.suffix.lower()
    if suffix not in {".png", ".jpg", ".jpeg", ".webp"} or not filename.endswith(suffix):
        raise ValueError("Reference images must be PNG, JPEG, or WebP files with a matching filename")
    if source.stat().st_size > 50 * 1024 * 1024:
        raise ValueError("Reference image exceeds ComfyUI's 50 MB upload limit")
    if not subfolder or any(part in {"..", "."} for part in Path(subfolder).parts) or Path(subfolder).is_absolute():
        raise ValueError("ComfyUI input subfolder is invalid")
    content_type = mimetypes.guess_type(filename)[0] or "application/octet-stream"
    boundary = "----RayVidz" + uuid.uuid4().hex
    fields = [
        ("image", filename, content_type, source.read_bytes()),
        ("type", None, "text/plain", b"input"),
        ("subfolder", None, "text/plain", subfolder.encode("utf-8")),
        ("overwrite", None, "text/plain", b"false"),
    ]
    parts = []
    for name, field_filename, field_type, value in fields:
        parts.extend([f"--{boundary}\r\n".encode()])
        disposition = f'Content-Disposition: form-data; name="{name}"'
        if field_filename:
            disposition += f'; filename="{field_filename}"'
        parts.append((disposition + "\r\n").encode())
        parts.append((f"Content-Type: {field_type}\r\n\r\n").encode())
        parts.extend([value, b"\r\n"])
    parts.append(f"--{boundary}--\r\n".encode())
    body = b"".join(parts)
    request = urllib.request.Request(
        f"{base_url()}/upload/image", data=body, method="POST",
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}", "Accept": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            result = json.loads(response.read(1024 * 1024))
    except (OSError, urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
        raise ComfyUIError(f"Unable to upload reference image to ComfyUI: {exc}") from exc
    if not isinstance(result, dict) or not isinstance(result.get("name"), str):
        raise ComfyUIError("ComfyUI did not return a valid uploaded image reference")
    returned_subfolder = str(result.get("subfolder", ""))
    returned_name = result["name"]
    if (Path(returned_name).name != returned_name or Path(returned_name).is_absolute()
            or any(part in {"..", "."} for part in Path(returned_subfolder).parts)
            or Path(returned_subfolder).is_absolute()):
        raise ComfyUIError("ComfyUI returned an unsafe uploaded image reference")
    return {"name": returned_name, "subfolder": returned_subfolder, "type": str(result.get("type", "input"))}


def make_img2img_workflow(
    *, model: str, image_name: str, image_subfolder: str = "", prompt: str,
    negative_prompt: str = "", seed: int = 0, steps: int = 20, cfg: float = 6.5,
    denoise: float = 0.62,
) -> dict[str, Any]:
    available = list_models("checkpoints")
    if model not in available:
        raise ComfyUIError("The selected checkpoint is not installed in ComfyUI")
    validate_prompts(prompt, negative_prompt)
    if Path(image_name).name != image_name or Path(image_name).is_absolute() or any(part in {"..", "."} for part in Path(image_subfolder).parts):
        raise ValueError("Uploaded reference image path is invalid")
    steps = max(1, min(60, int(steps)))
    cfg = max(0.0, min(20.0, float(cfg)))
    denoise = max(0.05, min(1.0, float(denoise)))
    return {
        "1": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": model}},
        "2": {"class_type": "CLIPTextEncode", "inputs": {"text": prompt, "clip": ["1", 1]}},
        "3": {"class_type": "CLIPTextEncode", "inputs": {"text": negative_prompt, "clip": ["1", 1]}},
        "4": {"class_type": "LoadImage", "inputs": {"image": f"{image_subfolder}/{image_name}".strip("/")}},
        "5": {"class_type": "VAEEncode", "inputs": {"pixels": ["4", 0], "vae": ["1", 2]}},
        "6": {"class_type": "KSampler", "inputs": {
            "seed": int(seed) % (2**64), "steps": steps, "cfg": cfg, "sampler_name": "euler", "scheduler": "normal",
            "denoise": denoise, "model": ["1", 0], "positive": ["2", 0], "negative": ["3", 0], "latent_image": ["5", 0],
        }},
        "7": {"class_type": "VAEDecode", "inputs": {"samples": ["6", 0], "vae": ["1", 2]}},
        "8": {"class_type": "SaveImage", "inputs": {"filename_prefix": "rayvidz/generated", "images": ["7", 0]}},
    }


ALLOWED_NODE_TYPES = {
    "CheckpointLoaderSimple", "CLIPTextEncode", "EmptyLatentImage", "LoadImage", "VAEEncode",
    "KSampler", "VAEDecode", "SaveImage",
}


def validate_safe_workflow(workflow: dict[str, Any]) -> None:
    if not isinstance(workflow, dict) or not workflow or len(workflow) > 100:
        raise ValueError("Workflow must contain between 1 and 100 nodes")
    for node_id, node in workflow.items():
        if not isinstance(node_id, str) or len(node_id) > 32 or not isinstance(node, dict):
            raise ValueError("Malformed ComfyUI node")
        if node.get("class_type") not in ALLOWED_NODE_TYPES:
            raise ValueError(f"ComfyUI node type is not permitted: {node.get('class_type')!r}")
        if not isinstance(node.get("inputs"), dict):
            raise ValueError(f"Node {node_id} has no inputs object")


def submit(workflow: dict[str, Any], *, client_id: str | None = None) -> str:
    validate_safe_workflow(workflow)
    result = request_json("POST", "prompt", {"prompt": workflow, "client_id": client_id or uuid.uuid4().hex}, timeout=30)
    if not isinstance(result, dict) or result.get("error"):
        detail = result.get("error") if isinstance(result, dict) else "unexpected response"
        raise ComfyUIError(f"ComfyUI rejected the workflow: {str(detail)[:500]}")
    prompt_id = result.get("prompt_id")
    if not prompt_id:
        raise ComfyUIError("ComfyUI did not return a prompt ID")
    return str(prompt_id)


def wait_for_result(
    prompt_id: str, *, timeout: float = 3600.0, poll_interval: float = 1.0,
    progress: Callable[[int, str], None] | None = None,
) -> dict[str, Any]:
    if len(prompt_id) > 128 or any(character not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_" for character in prompt_id):
        raise ValueError("Invalid ComfyUI prompt ID")
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        history = request_json("GET", f"history/{urllib.parse.quote(prompt_id, safe='')}", timeout=15)
        item = history.get(prompt_id) if isinstance(history, dict) else None
        if isinstance(item, dict):
            status = item.get("status", {})
            status_value = status.get("status_str") if isinstance(status, dict) else None
            if status_value in {"error", "failed"} or (isinstance(status, dict) and status.get("completed") is False and status_value not in {"running", "pending"}):
                raise ComfyUIError(f"ComfyUI generation failed: {json.dumps(status, ensure_ascii=False)[:800]}")
            outputs = item.get("outputs", {})
            if status_value in {"success", "completed"} or (isinstance(status, dict) and status.get("completed") is True):
                if progress:
                    progress(100, "ComfyUI generation complete")
                return item
        if progress:
            progress(25, "Waiting for ComfyUI generation")
        time.sleep(max(0.2, min(10.0, poll_interval)))
    raise TimeoutError(f"ComfyUI generation {prompt_id} did not finish before the timeout")


def download_output(image: dict[str, Any], destination: Path) -> Path:
    filename = str(image.get("filename", ""))
    subfolder = str(image.get("subfolder", ""))
    kind = str(image.get("type", "output"))
    parts = Path(subfolder).parts
    if (not filename or Path(filename).name != filename or kind not in {"output", "temp", "input"}
            or Path(subfolder).is_absolute() or any(part in {"..", ""} for part in parts)):
        raise ValueError("ComfyUI returned an invalid image reference")
    query = urllib.parse.urlencode({"filename": filename, "subfolder": subfolder, "type": kind})
    url = f"{base_url()}/view?{query}"
    try:
        with urllib.request.urlopen(url, timeout=60) as response:
            data = response.read(100 * 1024 * 1024 + 1)
    except (OSError, urllib.error.URLError, TimeoutError) as exc:
        raise ComfyUIError(f"Unable to download ComfyUI output: {exc}") from exc
    if len(data) > 100 * 1024 * 1024:
        raise ComfyUIError("ComfyUI image exceeds the 100 MB output limit")
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_bytes(data)
    return destination
