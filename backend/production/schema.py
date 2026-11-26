from __future__ import annotations

import json
import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


SCHEMA_VERSION = "1.0.0"


def _validate_mapping_size(value: dict[str, Any], name: str, *, max_keys: int = 128, max_bytes: int = 32000) -> None:
    if len(value) > max_keys or len(json.dumps(value, ensure_ascii=False, default=str).encode("utf-8")) > max_bytes:
        raise ValueError(f"{name} exceeds its size limit")


class ProductionModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, allow_inf_nan=False)


class OutputSettings(ProductionModel):
    width: int = Field(default=1920, ge=16, le=7680)
    height: int = Field(default=1080, ge=16, le=4320)
    fps: int = Field(default=30, ge=1, le=120)
    format: Literal["mp4"] = "mp4"
    video_codec: Literal["h264", "hevc"] = "h264"
    audio_codec: Literal["aac", "none"] = "aac"


class AssetReference(ProductionModel):
    id: str = Field(min_length=1, max_length=64)
    role: str = Field(default="source", max_length=80)
    approved: bool = False


class CharacterDefinition(ProductionModel):
    id: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,64}$")
    name: str = Field(min_length=1, max_length=120)
    model_type: Literal["blocky_humanoid", "imported_mesh", "sprite"] = "blocky_humanoid"
    canonical_appearance: str = Field(default="", max_length=4000)
    body_proportions: dict[str, float] = Field(default_factory=dict)
    materials: dict[str, str] = Field(default_factory=dict)
    spawn_position: tuple[float, float, float] = (0.0, 0.0, 0.0)
    spawn_rotation: tuple[float, float, float] = (0.0, 0.0, 0.0)
    facial_characteristics: dict[str, Any] = Field(default_factory=dict)
    clothing: list[str] = Field(default_factory=list, max_length=64)
    accessories: list[str] = Field(default_factory=list, max_length=64)
    expression_references: list[AssetReference] = Field(default_factory=list, max_length=128)
    pose_references: list[AssetReference] = Field(default_factory=list, max_length=128)
    sprite_sheets: list[AssetReference] = Field(default_factory=list, max_length=64)
    model_references: list[AssetReference] = Field(default_factory=list, max_length=64)
    rig_references: list[AssetReference] = Field(default_factory=list, max_length=64)
    identity_adapter: AssetReference | None = None
    lora: AssetReference | None = None
    generation_settings: dict[str, Any] = Field(default_factory=dict)
    version: int = Field(default=1, ge=1)

    @model_validator(mode="after")
    def validate_character_data(self) -> "CharacterDefinition":
        if any(not re.fullmatch(r"#[0-9A-Fa-f]{6}", color) for color in self.materials.values()):
            raise ValueError("character materials must use six-digit hex colors")
        if any(not 0.05 <= value <= 20 for value in self.body_proportions.values()):
            raise ValueError("character body proportions must be between 0.05 and 20")
        _validate_mapping_size(self.facial_characteristics, "facial characteristics")
        _validate_mapping_size(self.generation_settings, "character generation settings")
        return self


class SceneObject(ProductionModel):
    id: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,80}$")
    kind: Literal["cube", "sphere", "cylinder", "cone", "plane", "torus", "door", "treasure_chest", "potato", "chicken", "eye", "image_plane"] = "cube"
    image_asset_id: str | None = Field(default=None, min_length=1, max_length=64)
    label: str = Field(default="", max_length=120)
    location: tuple[float, float, float] = (0.0, 0.0, 0.0)
    rotation: tuple[float, float, float] = (0.0, 0.0, 0.0)
    scale: tuple[float, float, float] = (1.0, 1.0, 1.0)
    color: str = Field(default="#C8D9EE", pattern=r"^#[0-9A-Fa-f]{6}$")
    emissive: float = Field(default=0.0, ge=0.0, le=20.0)
    metadata: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_transform(self) -> "SceneObject":
        if self.kind == "image_plane" and not self.image_asset_id:
            raise ValueError("image planes require an image_asset_id")
        if self.kind != "image_plane" and self.image_asset_id:
            raise ValueError("image_asset_id is only valid for image planes")
        if any(abs(value) > 10000 for value in (*self.location, *self.rotation)):
            raise ValueError("scene object transform values must remain within 10000 units")
        if any(value <= 0 or value > 10000 for value in self.scale):
            raise ValueError("scene object scale values must be between 0 and 10000")
        _validate_mapping_size(self.metadata, "scene object metadata", max_keys=64, max_bytes=12000)
        return self


class CameraSettings(ProductionModel):
    location: tuple[float, float, float] = (7.0, -11.0, 6.0)
    target: tuple[float, float, float] = (0.0, 0.0, 1.0)
    follow_target_offset: tuple[float, float, float] = (0.0, 0.0, 1.35)
    lens_mm: float = Field(default=50.0, ge=10.0, le=250.0)
    focal_length: float | None = Field(default=None, gt=0, le=1000)
    movement: Literal["static", "follow", "dolly", "zoom", "tilt"] = "static"
    focus_character_id: str | None = Field(default=None, max_length=64)
    movement_amount: float = Field(default=1.0, ge=0.0, le=100.0)


class AnimationKeyframe(ProductionModel):
    time: float = Field(ge=0, le=86400)
    target_id: str = Field(min_length=1, max_length=80)
    property: Literal["location", "rotation", "scale", "visible"]
    value: tuple[float, ...] | bool
    interpolation: Literal["linear", "bezier", "constant"] = "bezier"

    @model_validator(mode="after")
    def validate_value_shape(self) -> "AnimationKeyframe":
        if self.property == "visible":
            if not isinstance(self.value, bool):
                raise ValueError("visible keyframes require a boolean value")
        elif isinstance(self.value, bool) or len(self.value) != 3:
            raise ValueError("transform keyframes require exactly three numeric values")
        return self


class AnimationInstruction(ProductionModel):
    id: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,80}$")
    target_id: str = Field(min_length=1, max_length=80)
    action: Literal[
        "walk", "run", "idle", "turn", "open_door", "jump", "blink", "look_around",
        "surprised_reaction", "frightened_reaction", "disappointed_reaction", "confused_reaction",
        "attack", "recoil", "stumble", "fall", "defeat", "celebration", "interact", "activate_trap", "custom",
    ]
    start: float = Field(ge=0, le=86400)
    duration: float = Field(gt=0, le=86400)
    parameters: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_parameters(self) -> "AnimationInstruction":
        _validate_mapping_size(self.parameters, "animation parameters", max_keys=64, max_bytes=12000)
        return self


class DialogueCue(ProductionModel):
    id: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,80}$")
    start: float = Field(ge=0, le=86400)
    end: float = Field(gt=0, le=86400)
    start_frame: int | None = Field(default=None, ge=0, le=10_000_000)
    end_frame: int | None = Field(default=None, ge=1, le=10_000_000)
    text: str = Field(default="", max_length=2000)
    character_id: str | None = Field(default=None, max_length=64)

    @model_validator(mode="after")
    def end_after_start(self) -> "DialogueCue":
        if self.end <= self.start:
            raise ValueError("dialogue cue end must follow its start")
        if (self.start_frame is None) != (self.end_frame is None):
            raise ValueError("dialogue frame boundaries must be specified together")
        if self.start_frame is not None and self.end_frame <= self.start_frame:
            raise ValueError("dialogue frame end must follow its start")
        return self


class CaptionCue(ProductionModel):
    id: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,80}$")
    start: float = Field(ge=0, le=86400)
    end: float = Field(gt=0, le=86400)
    start_frame: int | None = Field(default=None, ge=0, le=10_000_000)
    end_frame: int | None = Field(default=None, ge=1, le=10_000_000)
    text: str = Field(min_length=1, max_length=500)
    style: Literal["meme", "subtitle", "title", "dialogue", "karaoke", "lower_third", "reaction"] = "meme"
    font: Literal["block", "pixel", "kid"] = "block"
    font_size: int = Field(default=84, ge=16, le=240)
    position: Literal["auto", "top", "center", "lower_third", "bottom"] = "auto"
    color: str = Field(default="#FFFFFA", pattern=r"^#[0-9A-Fa-f]{6}$")
    outline_color: str = Field(default="#080C14", pattern=r"^#[0-9A-Fa-f]{6}$")
    outline_width: int = Field(default=2, ge=0, le=16)
    shadow: bool = True
    animation: Literal["none", "pop", "fade", "typewriter", "karaoke"] = "pop"
    safe_margin: float = Field(default=0.06, ge=0.02, le=0.25)
    word_timings: list[dict[str, Any]] = Field(default_factory=list, max_length=200)

    @model_validator(mode="after")
    def end_after_start(self) -> "CaptionCue":
        if self.end <= self.start:
            raise ValueError("caption end must follow its start")
        if (self.start_frame is None) != (self.end_frame is None):
            raise ValueError("caption frame boundaries must be specified together")
        if self.start_frame is not None and self.end_frame <= self.start_frame:
            raise ValueError("caption frame end must follow its start")
        return self


class AudioInstruction(ProductionModel):
    kind: Literal["sfx", "music", "narration", "dialogue", "asset"] = "sfx"
    asset_id: str | None = Field(default=None, max_length=64)
    cue: str = Field(default="", max_length=240)
    start: float = Field(default=0.0, ge=0, le=86400)
    start_frame: int | None = Field(default=None, ge=0, le=10_000_000)
    duration: float = Field(default=0.6, gt=0, le=120)
    duration_frames: int | None = Field(default=None, ge=1, le=10_000_000)
    text: str = Field(default="", max_length=2000)
    voice: str | None = Field(default=None, max_length=120)
    engine: Literal["auto", "piper", "kokoro"] = "auto"
    speed: float = Field(default=1.0, ge=0.75, le=1.25)
    pause_after: float = Field(default=0.0, ge=0.0, le=3.0)
    gain_db: float = Field(default=0.0, ge=-60, le=12)
    pan: float = Field(default=0.0, ge=-1, le=1)
    required: bool = True

    @model_validator(mode="after")
    def validate_audio_source(self) -> "AudioInstruction":
        if self.kind == "asset" and not self.asset_id:
            raise ValueError("asset audio cues require an asset_id")
        if self.kind in {"narration", "dialogue"} and not self.text.strip() and not self.asset_id:
            raise ValueError("speech audio cues require text or an audio asset")
        if self.kind == "sfx" and not self.cue.strip() and not self.asset_id:
            raise ValueError("sound effect cues require a cue description")
        return self


class VisualEffect(ProductionModel):
    kind: Literal["shake", "zoom", "flash", "fade", "overlay"]
    start: float = Field(ge=0, le=86400)
    duration: float = Field(gt=0, le=86400)
    parameters: dict[str, Any] = Field(default_factory=dict)


class CharacterStaging(ProductionModel):
    character_id: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,64}$")
    visible: bool = True
    location: tuple[float, float, float]
    rotation: tuple[float, float, float] = (0.0, 0.0, 0.0)
    scale: tuple[float, float, float] = (1.0, 1.0, 1.0)

    @model_validator(mode="after")
    def validate_transform(self) -> "CharacterStaging":
        if any(abs(value) > 10000 for value in (*self.location, *self.rotation)):
            raise ValueError("character staging transform values must remain within 10000 units")
        if any(value <= 0 or value > 100 for value in self.scale):
            raise ValueError("character staging scale values must be between 0 and 100")
        return self


class ShotDefinition(ProductionModel):
    id: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,80}$")
    start: float = Field(ge=0, le=86400)
    duration: float = Field(gt=0, le=86400)
    character_ids: list[str] = Field(default_factory=list, max_length=128)
    character_staging: list[CharacterStaging] = Field(default_factory=list, max_length=128)
    required_visual_events: list[str] = Field(default_factory=list, max_length=64)
    environment_id: str | None = Field(default=None, max_length=80)
    asset_ids: list[str] = Field(default_factory=list, max_length=256)
    dialogue: list[DialogueCue] = Field(default_factory=list, max_length=500)
    captions: list[CaptionCue] = Field(default_factory=list, max_length=500)
    audio: list[AudioInstruction] = Field(default_factory=list, max_length=500)
    camera: CameraSettings = Field(default_factory=CameraSettings)
    animation: list[AnimationInstruction] = Field(default_factory=list, max_length=500)
    keyframes: list[AnimationKeyframe] = Field(default_factory=list, max_length=10000)
    visual_effects: list[VisualEffect] = Field(default_factory=list, max_length=500)
    renderer: str = Field(default="blender", min_length=1, max_length=80)
    generation_settings: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def content_within_shot(self) -> "ShotDefinition":
        end = self.start + self.duration
        if any(cue.start < self.start or cue.end > end for cue in self.dialogue):
            raise ValueError("dialogue cues must fit inside their shot")
        if any(cue.start < self.start or cue.end > end for cue in self.captions):
            raise ValueError("captions must fit inside their shot")
        if any(cue.start < self.start or cue.start + cue.duration > end for cue in self.audio):
            raise ValueError("audio cues must fit inside their shot")
        if any(frame.time < self.start or frame.time > end for frame in self.keyframes):
            raise ValueError("keyframes must fit inside their shot")
        if any(item.start < self.start or item.start + item.duration > end for item in self.animation):
            raise ValueError("animation instructions must fit inside their shot")
        if self.camera.focus_character_id and self.camera.focus_character_id not in self.character_ids:
            raise ValueError("camera focus character must be included in the shot")
        staged_ids = [item.character_id for item in self.character_staging]
        if len(set(staged_ids)) != len(staged_ids):
            raise ValueError("character staging IDs must be unique within a shot")
        if set(staged_ids) - set(self.character_ids):
            raise ValueError("character staging may only describe characters included in the shot")
        if len(set(self.required_visual_events)) != len(self.required_visual_events):
            raise ValueError("required visual events must be unique within a shot")
        _validate_mapping_size(self.generation_settings, "shot generation settings")
        return self


class SceneDefinition(ProductionModel):
    id: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,80}$")
    title: str = Field(default="", max_length=180)
    start: float = Field(ge=0, le=86400)
    duration: float = Field(gt=0, le=86400)
    environment: list[SceneObject] = Field(default_factory=list, max_length=2000)
    shots: list[ShotDefinition] = Field(min_length=1, max_length=500)
    metadata: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_scene_timeline(self) -> "SceneDefinition":
        end = self.start + self.duration
        if len({obj.id for obj in self.environment}) != len(self.environment):
            raise ValueError("environment object IDs must be unique within a scene")
        _validate_mapping_size(self.metadata, "scene metadata")
        for shot in self.shots:
            if shot.start < self.start or shot.start + shot.duration > end:
                raise ValueError("shots must fit inside their scene")
            known_targets = {obj.id for obj in self.environment}
            for obj in self.environment:
                if obj.kind == "door":
                    known_targets.add(f"{obj.id}_leaf")
                elif obj.kind == "treasure_chest":
                    known_targets.add(f"{obj.id}_lid")
                elif obj.kind == "chicken":
                    known_targets.add(f"{obj.id}_body")
            for track in shot.animation:
                if track.target_id not in known_targets and track.target_id not in shot.character_ids:
                    raise ValueError(f"animation target {track.target_id!r} is not declared in the scene")
            for keyframe in shot.keyframes:
                if keyframe.target_id not in known_targets and keyframe.target_id not in shot.character_ids:
                    raise ValueError(f"keyframe target {keyframe.target_id!r} is not declared in the scene")
        return self


class ProductionManifest(ProductionModel):
    schema_version: Literal["1.0.0"] = SCHEMA_VERSION
    project_id: str = Field(pattern=r"^[a-fA-F0-9]{32}$")
    name: str = Field(min_length=1, max_length=180)
    genre: str = Field(min_length=1, max_length=80)
    visual_style: str = Field(default="", max_length=500)
    workflow_id: str = Field(min_length=1, max_length=80)
    renderer: str = Field(default="blender", min_length=1, max_length=80)
    output: OutputSettings = Field(default_factory=OutputSettings)
    characters: list[CharacterDefinition] = Field(default_factory=list, max_length=500)
    assets: list[AssetReference] = Field(default_factory=list, max_length=5000)
    scenes: list[SceneDefinition] = Field(min_length=1, max_length=500)
    audio: list[AudioInstruction] = Field(default_factory=list, max_length=1000)
    generation_settings: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_references(self) -> "ProductionManifest":
        _validate_mapping_size(self.generation_settings, "production generation settings")
        character_ids = [character.id for character in self.characters]
        if len(set(character_ids)) != len(character_ids):
            raise ValueError("character IDs must be unique")
        scene_ids = [scene.id for scene in self.scenes]
        if len(set(scene_ids)) != len(scene_ids):
            raise ValueError("scene IDs must be unique")
        shot_ids = [shot.id for scene in self.scenes for shot in scene.shots]
        if len(set(shot_ids)) != len(shot_ids):
            raise ValueError("shot IDs must be unique across the project")
        known_characters = set(character_ids)
        known_assets = {asset.id for asset in self.assets}
        image_assets = {
            obj.image_asset_id
            for scene in self.scenes
            for obj in scene.environment
            if obj.kind == "image_plane" and obj.image_asset_id
        }
        unknown_images = image_assets - known_assets
        if unknown_images:
            raise ValueError(f"image planes reference unknown assets: {sorted(unknown_images)}")
        referenced_audio = [*self.audio, *(cue for scene in self.scenes for shot in scene.shots for cue in shot.audio)]
        unknown_audio = {cue.asset_id for cue in referenced_audio if cue.asset_id and cue.asset_id not in known_assets}
        if unknown_audio:
            raise ValueError(f"production audio references unknown assets: {sorted(unknown_audio)}")
        project_duration = max(scene.start + scene.duration for scene in self.scenes)
        if any(item.start >= project_duration for item in self.audio):
            raise ValueError("production audio must start before the end of the project timeline")
        for scene in self.scenes:
            for shot in scene.shots:
                missing = set(shot.character_ids) - known_characters
                if missing:
                    raise ValueError(f"shot {shot.id!r} references unknown characters: {sorted(missing)}")
                unknown_assets = set(shot.asset_ids) - known_assets
                if unknown_assets:
                    raise ValueError(f"shot {shot.id!r} references unknown assets: {sorted(unknown_assets)}")
                if shot.camera.focus_character_id and shot.camera.focus_character_id not in known_characters:
                    raise ValueError(f"shot {shot.id!r} camera references an unknown character")
                if any(item.start < shot.start or item.start + item.duration > shot.start + shot.duration for item in shot.audio):
                    raise ValueError("shot audio cues must fit inside their shot")
        return self
