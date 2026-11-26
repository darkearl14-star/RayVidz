"""Queue and monitor one of RayVidz' LTX workflows through the local ComfyUI API."""

from __future__ import annotations

import argparse
import json
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = ROOT / "data/local-video/workflows"
URL = "http://127.0.0.1:8188"

# Maps the widgets in the checked-in ComfyUI canvas workflows to API inputs.
WIDGET_INPUTS: dict[str, tuple[str | None, ...]] = {
    "CLIPLoader": ("clip_name", "type", "device"),
    "CheckpointLoaderSimple": ("ckpt_name",),
    "LTXVScheduler": ("steps", "max_shift", "base_shift", "stretch", "terminal"),
    "KSamplerSelect": ("sampler_name",),
    "LoadImage": ("image", None),
    "SaveWEBM": ("filename_prefix", "codec", "fps", "crf"),
    "SaveAnimatedWEBP": ("filename_prefix", "fps", "lossless", "quality", "method"),
    "LTXVConditioning": ("frame_rate",),
    "CLIPTextEncode": ("text",),
    "LTXVPreprocess": ("img_compression",),
    "LTXVImgToVideo": ("width", "height", "length", "batch_size", "strength"),
    "SamplerCustom": ("add_noise", "noise_seed", None, "cfg"),
    "VAEDecode": (),
}


def request_json(path: str, *, payload: dict[str, Any] | None = None, timeout: int = 30) -> Any:
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    headers = {"Accept": "application/json"}
    if data is not None:
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(f"{URL}{path}", data=data, headers=headers)
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def api_prompt(workflow: dict[str, Any]) -> dict[str, dict[str, Any]]:
    link_sources = {
        row[0]: (str(row[1]), row[2])
        for row in workflow.get("links", [])
    }
    prompt: dict[str, dict[str, Any]] = {}
    for node in workflow.get("nodes", []):
        node_type = node["type"]
        if node_type in {"Note", "MarkdownNote"}:
            continue
        if node_type not in WIDGET_INPUTS:
            raise ValueError(f"No API conversion is defined for ComfyUI node {node_type}")

        inputs: dict[str, Any] = {}
        for slot in node.get("inputs", []):
            link_id = slot.get("link")
            if link_id is not None:
                source = link_sources.get(link_id)
                if source is None:
                    raise ValueError(f"Workflow link {link_id} is missing")
                inputs[slot["name"]] = [source[0], source[1]]

        widget_names = WIDGET_INPUTS[node_type]
        widget_values = node.get("widgets_values", [])
        for index, input_name in enumerate(widget_names):
            if input_name is None or index >= len(widget_values):
                continue
            inputs[input_name] = widget_values[index]

        # The official LTX 0.9.5 starter graph predates this 0.9.6 API input.
        if node_type == "LTXVImgToVideo":
            inputs.setdefault("strength", 1.0)
        prompt[str(node["id"])] = {"class_type": node_type, "inputs": inputs}
    return prompt


def queue_workflow(path: Path, timeout_seconds: int) -> None:
    workflow = json.loads(path.read_text(encoding="utf-8"))
    prompt = api_prompt(workflow)
    response = request_json("/prompt", payload={"prompt": prompt, "client_id": uuid.uuid4().hex})
    prompt_id = response.get("prompt_id")
    node_errors = response.get("node_errors") or {}
    if not prompt_id:
        raise RuntimeError(f"ComfyUI rejected the workflow: {json.dumps(node_errors, ensure_ascii=False)}")

    print(f"Queued {path.name} as {prompt_id}", flush=True)
    started = time.monotonic()
    next_report = started + 30
    while time.monotonic() - started < timeout_seconds:
        history = request_json(f"/history/{prompt_id}", timeout=10)
        item = history.get(prompt_id)
        if item:
            status = item.get("status", {})
            if status.get("completed"):
                status_name = status.get("status_str", "success")
                if status_name != "success":
                    raise RuntimeError(f"ComfyUI render failed: {json.dumps(status, ensure_ascii=False)}")
                outputs = item.get("outputs", {})
                files = [
                    value
                    for node_output in outputs.values()
                    for key in ("videos", "gifs", "images")
                    for value in node_output.get(key, [])
                ]
                print("Render complete:", flush=True)
                for file in files:
                    print(f"  {file.get('type', 'output')}/{file.get('subfolder', '')}/{file.get('filename', '')}", flush=True)
                if not files:
                    print(json.dumps(outputs, ensure_ascii=False), flush=True)
                return
        now = time.monotonic()
        if now >= next_report:
            queue = request_json("/queue", timeout=10)
            running = len(queue.get("queue_running", []))
            waiting = len(queue.get("queue_pending", []))
            elapsed = int(now - started)
            print(f"Still rendering ({elapsed}s elapsed, {running} running, {waiting} waiting)", flush=True)
            next_report = now + 30
        time.sleep(5)
    raise TimeoutError(f"No completion response for {prompt_id} within {timeout_seconds} seconds; check the ComfyUI queue at {URL}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("workflows", nargs="+", type=Path, help="Workflow JSON file names or paths")
    parser.add_argument("--timeout-seconds", type=int, default=3600)
    args = parser.parse_args()
    try:
        request_json("/system_stats", timeout=5)
    except (urllib.error.URLError, TimeoutError, OSError) as error:
        raise SystemExit(f"ComfyUI is not ready at {URL}. Start it with start-comfyui.cmd. {error}") from error
    for workflow_arg in args.workflows:
        path = workflow_arg if workflow_arg.is_absolute() else WORKFLOWS / workflow_arg
        if not path.is_file():
            raise SystemExit(f"Workflow file not found: {path}")
        queue_workflow(path, args.timeout_seconds)


if __name__ == "__main__":
    main()
