from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any


@dataclass(frozen=True)
class Workflow:
    id: str
    name: str
    genres: tuple[str, ...]
    description: str
    required_capabilities: tuple[str, ...]
    renderer: str
    compositor: str


WORKFLOWS: dict[str, Workflow] = {
    "BLOCKY_3D_COMEDY": Workflow(
        id="BLOCKY_3D_COMEDY", name="Blocky 3D Comedy", genres=("comedy", "blocky_3d", "meme"),
        description="Reusable 3D characters, rigged actions, Blender rendering, and video composition.",
        required_capabilities=("blender", "pyav"), renderer="blender", compositor="pyav",
    ),
    "PIXEL_TRIVIA": Workflow(
        id="PIXEL_TRIVIA", name="Pixel Trivia", genres=("pixel_art", "trivia", "education"),
        description="Deterministic pixel scenes with timed captions and transitions.",
        required_capabilities=("pixel_renderer", "pyav"), renderer="pixel", compositor="pyav",
    ),
    "ANIME_ACTION": Workflow(
        id="ANIME_ACTION", name="Anime Action", genres=("anime", "fantasy", "action"),
        description="Reference-guided keyframes with optional ComfyUI generation and Blender staging.",
        required_capabilities=("comfyui", "keyframe_animation", "blender", "pyav"), renderer="comfyui+blender", compositor="pyav",
    ),
    "AI_DRAMA": Workflow(
        id="AI_DRAMA", name="AI Drama", genres=("drama", "storytelling", "cinematic"),
        description="Character registry, visual generation, dialogue cues, and timeline composition.",
        required_capabilities=("comfyui", "image_sequence_renderer", "pyav"), renderer="comfyui", compositor="pyav",
    ),
    "MUSIC_LYRICS": Workflow(
        id="MUSIC_LYRICS", name="Music and Lyrics", genres=("music", "lyrics", "music_video"),
        description="Timed lyrics, imported artwork or video, and synchronized audio composition.",
        required_capabilities=("ffmpeg", "ffprobe"), renderer="rayvidz", compositor="ffmpeg",
    ),
}


def _available_capabilities(capabilities: dict[str, Any]) -> set[str]:
    engines = capabilities.get("engines", {})
    available = set(capabilities.get("capabilities", []))
    for name, state in engines.items():
        if isinstance(state, dict) and state.get("available"):
            available.add(name)
    return available


def list_workflows(capabilities: dict[str, Any]) -> list[dict[str, Any]]:
    available = _available_capabilities(capabilities)
    result = []
    for workflow in WORKFLOWS.values():
        missing = [name for name in workflow.required_capabilities if name not in available]
        result.append({**asdict(workflow), "available": not missing, "missing_capabilities": missing})
    return result


def select_workflow(capabilities: dict[str, Any], *, workflow_id: str | None = None, genre: str | None = None) -> dict[str, Any]:
    requested = workflow_id.upper() if workflow_id else None
    if requested:
        workflow = WORKFLOWS.get(requested)
        if workflow is None:
            raise ValueError(f"Unknown workflow: {workflow_id}")
    else:
        normalized_genre = (genre or "").strip().lower().replace("-", "_").replace(" ", "_")
        workflow = next((item for item in WORKFLOWS.values() if normalized_genre in item.genres or normalized_genre == item.id.lower()), None)
        if workflow is None:
            raise ValueError(f"No workflow is registered for genre: {genre or '(empty)'}")
    available = _available_capabilities(capabilities)
    missing = [name for name in workflow.required_capabilities if name not in available]
    return {
        "workflow": {**asdict(workflow), "available": not missing, "missing_capabilities": missing},
        "selected": not missing,
        "reason": "All required backends are available." if not missing else "Required capabilities are unavailable; no renderer was substituted.",
    }
