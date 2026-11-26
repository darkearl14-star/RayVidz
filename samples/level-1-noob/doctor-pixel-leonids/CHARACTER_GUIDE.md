# Doctor Pixel

Doctor Pixel is RayVidz's curious explainer. He notices one surprising detail, pulls it out of the image, and shows what makes it work. He speaks directly to the viewer, uses ordinary words, and lets the visual carry each jump in scale or time. His last line is a quick, dry joke tied to what he just showed.

## Character

- Original pixel character built from flat, layered meshes on a 96 × 96 grid in Blender. The orthographic camera, transparent background, palette, and individual mesh layers are in `Doctor Pixel.blend` and `doctor_pixel.py`.
- Swept navy hair with blue highlights, teal square glasses, a cream lab coat with a coral pin, dark trousers, and dark boots. Preserve his proportions, outline, cheek colors, and quiet smile.
- Two gestures, pointing and counting, each with a closed or talking mouth. The four transparent PNGs are the exported versions of these poses. Composite them with nearest-neighbor scaling to keep the pixel edges crisp. Use a subtle vertical bob and switch to the talking pose only during narration.

## Voice

- Kokoro v1.0 ONNX, `am_fenrir`, US English, speed `1.09`. The exact settings and mix levels are in `doctor-pixel-voice.json`.
- For each episode, supply timed narration in `story.json` and run `audio.py` with the episode directory. It produces a 48 kHz stereo mix, an SRT, and narration timing for the character's mouth.
- Leave a beat after a surprising claim or joke. Speak unfamiliar names in a way Kokoro can read naturally and clean up the published spelling in captions.

## Episode treatment

- Hook with the actual post, trailer shot, or other visible evidence and one clear question. When the idea is a Reddit post, use the verified post or label a recreation if the post cannot be captured.
- Use the signature pointing pose to isolate the clue. Follow it with a simple diagram or a closer look. Credit sourced footage and research in the episode or its description.
- The Leonids pilot uses a deep navy backdrop, mint and lavender annotations, warm highlights, bold readable captions, a quiet plucked score, and brief effects tied to visual beats. `render.py` contains the framing and graphic helpers. `story.json` and `Doctor Pixel Captions.srt` preserve the first episode's delivery.
