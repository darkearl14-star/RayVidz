---
name: rayvidz
description: Create, animate, render, and quality-check short videos in the local RayVidz workspace, especially Roblox-style story Shorts.
---

# RayVidz video production

Use this skill for creative video work in this RayVidz Windows workspace. The workspace's production notes and the user's latest instructions outrank upstream RBLX ANIMATES examples. The old generic RBLX skill still contains macOS, ElevenLabs, and approval rules that do not describe this local workflow; use the kit for useful rigs and animation helpers, not as the authority for voice or render procedure.

## Read the local source of truth

Before production, check the relevant parts of:

- `VIDEO-PREFERENCES.md` for current owner preferences.
- `PRODUCTION_PIPELINE.md` and `RAYVIDZ_V2_HUB.md` for app and deliverable behavior.
- `tools/RENDER_PROGRESS.md` for render monitoring and manual token estimates.
- `rblx-animates-kit/RAYVIDZ-WINDOWS.md` for the local Kokoro adapter and Windows limitations.
- `Studio Assets/README.md` for reusable characters and scenery, and `Doctor Pixel Presets/CHARACTER_GUIDE.md` when Dr Pixel is in the video.
- Recent episode `story-flow-script.md`, `production-log.md`, and QC artifacts for working examples. `Episode Sources/reference-paint-study/STUDY.md` records the paint video as a visual target, not a claim that our work already matches it.

For educational or historical videos, research factual claims from reliable primary sources and save the evidence with the episode. For fictional stories, focus on a clear hook, escalation, understandable action, a satisfying climax or twist, and an ending that pays off the setup.

## Creative direction

- For new short Roblox stories, default to about 40 seconds and 30 fps unless the user specifies otherwise. Use vertical 1080x1920 when requested or when no resolution is specified and the scene/render budget supports it; respect an explicit 720p or other resolution choice. Dr Pixel explainer videos default to 24 fps. Offer 40 fps only when the user wants it and the added render time is acceptable.
- Make the first three seconds visually legible and active: begin on the premise, danger, surprise, or payoff tease. Use quick, purposeful cuts and maintain motion through the scene. Faster pacing means more story beats and visual changes, not arbitrary cuts that obscure the action.
- Stage full-body character actions with readable anticipation, contact, follow-through, and reaction. Vary shot size, camera angle, camera movement, lighting, and location. Build environments around the story; avoid holding one background for a sequence that needs changing scenery.
- Use distinct reusable characters and props. Do not fill crowds with identical copies of Nooby or another rig. Start from `Studio Assets/variety_pack.py` and the rblx kit rigs; add new looks, roles, houses, trees, farms, and settings as each story needs them, then preserve useful additions for later episodes.
- Keep color choices vivid and intentional, with a clear focal color and enough contrast for faces, props, captions, and story-critical details to read on a phone. Use the supplied paint-town reference study for camera, scenery, music, and action goals without copying its characters, plot, or audio.
- Use Dr Pixel only when his explainer role fits the story or the user asks for him. Introduce him with a clear story reason and place his comment at a natural beat; do not interrupt the emotional action.
- Match music to the story and edit: establish a lively or warm bed where appropriate, shift into suspense at the twist, make room for a short pause when requested, then resolve into the payoff. Add local or properly licensed music and effects that land on visible actions. Keep narration clear above the mix.
- Every finished Short includes a cheerful narrated like-and-subscribe line, a visible end card, and a notification-bell cue. Let the story ending land first, then hold the CTA long enough to hear and read it. This user preference overrides templates that omit a CTA.

## Production workflow

1. **Shape the story.** Use the user's premise and requested characters, emotional tone, duration, and twist. Turn it into a tight story flow and a shot/beat plan. If the user asks only to develop the story first, return the script for review. If they ask to proceed or render, treat that as authorization to continue; do not add an unrequested look-approval pause. Honor an explicit request to bypass look-dev while still doing internal technical and visual checks.
2. **Set up the episode.** Create or continue a dedicated folder under `Episode Sources/<slug>/`. Keep the story flow, narration script, `story.json`, Blender source, narration, music/SFX mix, render/finish scripts, logs, QC notes, and token estimate together. Reuse existing local rigs and assets when useful; create distinct assets for this episode where the story needs them.
3. **Make the animation.** Prefer native Blender scene work with the kit's independently animatable rigs and local helpers. Plan each beat around a concrete action and camera purpose. Inspect the installed Blender version and the selected render device before relying on version-specific features or saying Iris Xe/GPU rendering is active. Do not assume GPU use from the hardware name alone.
4. **Create narration and sound.** Use the local Kokoro ONNX workflow; the usual Dr Pixel setting is `am_fenrir` at 1.09. Select a fitting voice and delivery for a character. For high-energy kid narration, the Black Friday Egg Sale is a local reference: `am_puck` at 1.31 and +1.5 semitones, with duration preserved. Treat those settings as an episode-specific choice, not a universal voice preset. Do not call ElevenLabs scripts or paid APIs. Use bundled/local effects or original sound; do not clone a creator's voice or rip copyrighted music.
5. **Prepare timing and mix.** Keep narration, captions, music, effects, bell cue, and animation beats aligned. Preserve speech intelligibility, include any requested suspense pause, and give the CTA its own end-card timing.
6. **Estimate and track.** Before starting the render, record the best available per-video token estimate or actual usage with `tools/render_progress.py --episode '<episode path>' --record-tokens INPUT OUTPUT --estimate`. The monitor does not measure model tokens; label manually supplied estimates honestly and do not invent exact platform billing. Record production start time and expected frame count/duration in the episode log. Rendering and encoding on the laptop use no AI tokens, although later assistant analysis can.
7. **Render and monitor.** Adapt the episode's `render_worker.ps1` and `render_final.ps1` for the target `.blend`, output, frame count, FPS, and duration. Use `tools/render_progress.py` with the episode path and matching totals; `--start` starts and monitors, `--once` attaches for a snapshot, and `--resume` is only for a partial render with existing frames. Check both frame rendering and final encoding. The frame counter reaching 100% alone does not mean the MP4 is finished.
8. **Quality-check and deliver.** Confirm the final MP4 exists and decodes; check duration, dimensions, FPS, audio, captions, the CTA/bell, and sampled frames or a contact sheet. Inspect actual scene/action clarity and note visible defects. Save elapsed render/encode time and QC outcome in `production-log.md`. Report the file, technical format, render time, and token estimate/measurement status. Never claim an unverified final render or GPU path. Do not publish or upload externally without the user's explicit instruction for that file.

## Windows and project boundaries

Run local scripts from the RayVidz workspace in PowerShell and use its configured Python, Blender, FFmpeg, and FFprobe paths. `PRODUCTION_PIPELINE.md` describes the app's typed-script/manifest and job features; new advanced creative scenes use the native-Blender handoff described in `RAYVIDZ_V2_HUB.md`. RayVidz does not automatically execute uploaded Blender scripts. Do not treat local video production as permission to change unrelated apps, accounts, credentials, or external services.

Keep the workspace's internal workflow practical: previews are useful for catching composition and motion issues, but the user has repeatedly chosen to skip a separate look-OK gate when asking for a ready render. Continue directly when they say so, while retaining final QC. Record user-approved workflow improvements in the episode artifacts and update this skill when the user asks or when they confirm the improvement should become a general default.
