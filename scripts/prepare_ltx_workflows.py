"""Create low-resolution LTX 2B distilled ComfyUI workflows for RayVidz shots."""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TEMPLATE = ROOT / "data/local-video/workflows/ltxv_image_to_video_simple.0.9.5.json"
OUT = ROOT / "data/local-video/workflows"

SHOTS = [
    (
        "scene-01-confrontation",
        145,
        "The camera slowly dollies toward the space between Shadow and Rimuru. Shadow's cape and hair stream in the crosswind; Rimuru's coat hem and blue hair drift gently as he hovers in place. Purple motes circle Shadow; one lightning flash silhouettes both figures and briefly illuminates the ruined towers. Keep both faces and costumes stable, no character movement beyond controlled idle motion.",
    ),
    (
        "scene-02-atomic-preparation",
        145,
        "Shadow raises the sword in one deliberate continuous motion. Violet circuits ignite at the blade tip and race outward over the cracked pavement in branching lines. The camera pushes from his torso to his glowing eyes; energy reflects across the blade. Keep his face, hands and clothing consistent; no extra gestures.",
    ),
    (
        "scene-03-uriel-activation",
        169,
        "Rimuru remains calm and nearly motionless while thin golden-blue barrier planes unfold one after another around him. The camera makes a slow partial orbit; the distant skyline bends subtly through the field. Geometric lines pulse once from the center and settle into a stable layered shell. Preserve Rimuru's face and silhouette; no symbols or lettering.",
    ),
    (
        "scene-04-i-am-atomic",
        217,
        "Shadow's lips move minimally as he whispers; the violet core brightens in three controlled pulses. He angles the sword forward, then the camera rapidly pulls back as the violet blast erupts down the ruined street and fills the frame with a brief white-purple flash. Preserve the source character design; keep the main blast expanding away from Shadow, not toward camera.",
    ),
    (
        "scene-05-absolute-defense",
        241,
        "The violet blast strikes Uriel's outer plane. The barrier bows inward, sends concentric gold-blue ripples through its nested layers, then resists and stabilizes. Rimuru watches without flinching. Dust and small rubble surge outward in three shockwaves; the camera tracks along the plane and widens to reveal the intact inner layers. No barrier break, no new characters, no face or costume changes.",
    ),
    (
        "scene-06-aftermath",
        169,
        "The white-purple glare drains away to reveal the crater. Fine ash falls and small stones settle; the last violet arcs fade from the ground. Rimuru continues hovering inside a faint steady barrier. Shadow lowers his sword and gives a subtle confident smile. The camera eases backward and holds the upper-middle sky clear for an editor-added title during the last 3.5 seconds.",
    ),
]

NEGATIVE = (
    "low quality, worst quality, deformed, distorted, disfigured, motion smear, motion artifacts, "
    "fused fingers, bad anatomy, extra limbs, duplicated characters, face morphing, costume change, "
    "unreadable symbols, subtitles, text, watermark, abrupt scene cut, palette swap, gore"
)


def build(name: str, frames: int, motion: str, *, test: bool = False) -> dict:
    workflow = json.loads(TEMPLATE.read_text(encoding="utf-8"))
    nodes = {node["id"]: node for node in workflow["nodes"]}
    nodes[38]["widgets_values"][0] = "t5xxl_fp8_e4m3fn.safetensors"
    nodes[44]["widgets_values"][0] = "ltxv-2b-0.9.6-distilled-04-25.safetensors"
    nodes[78]["widgets_values"][0] = f"{name}.png"
    nodes[6]["widgets_values"][0] = (
        "High-budget 2D Japanese anime feature-film shot, night-time ruined Japanese city, "
        "consistent Shadow / Cid Kagenou: slender young man, tousled near-black hair, crimson-violet "
        "eyes, matte black high-collar coat, dark armor, black cape, narrow sword; consistent Rimuru "
        "Tempest: youthful and androgynous, shoulder-length sky-blue hair, gold eyes, white coat with "
        "gold trim. Purple magic versus golden-blue Uriel energy, dramatic lighting, detailed hand-painted "
        "effects, sharp silhouettes, cinematic 16:9 composition. "
        + motion
    )
    nodes[7]["widgets_values"][0] = NEGATIVE
    nodes[69]["widgets_values"][0] = 24
    nodes[71]["widgets_values"][0] = 8
    nodes[72]["widgets_values"][1] = 4815162342
    nodes[72]["widgets_values"][2] = "fixed"
    nodes[72]["widgets_values"][3] = 1
    nodes[86]["mode"] = 0
    nodes[86]["widgets_values"][0] = f"RayVidz/{name}"
    nodes[86]["widgets_values"][2] = 24
    nodes[41]["widgets_values"][0] = f"RayVidz/{name}"
    nodes[41]["widgets_values"][1] = 24
    nodes[95]["widgets_values"] = [512, 288, 25 if test else frames, 1]
    return workflow


def main() -> None:
    if not TEMPLATE.exists():
        raise SystemExit(f"Starter workflow is missing: {TEMPLATE}")
    for name, frames, motion in SHOTS:
        target = OUT / f"{name}-i2v.json"
        target.write_text(json.dumps(build(name, frames, motion), ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"Wrote {target.relative_to(ROOT)} ({frames} frames at 24 fps)")
    test_name, _, test_motion = SHOTS[0]
    target = OUT / "scene-01-test-1sec-i2v.json"
    target.write_text(json.dumps(build(test_name, 25, test_motion, test=True), ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Wrote {target.relative_to(ROOT)} (25-frame smoke render)")


if __name__ == "__main__":
    main()
