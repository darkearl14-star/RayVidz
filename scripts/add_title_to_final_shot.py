"""Add the required timed end title to the last LTX shot and re-encode VP9."""

from __future__ import annotations

import argparse
from fractions import Fraction
from pathlib import Path

import av
import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "data/local-video/comfyui/output/RayVidz/scene-06-aftermath_00002_.webm"
DESTINATION = ROOT / "data/local-video/comfyui/output/RayVidz/scene-06-aftermath-title.webm"
TITLE = "I AM ATOMIC vs URIEL — WHO WINS?"
TITLE_START_FRAME = 84  # 3.5 seconds into this seven-second shot.


def overlay_title(rgb: np.ndarray, frame_index: int, font: ImageFont.FreeTypeFont) -> np.ndarray:
    image = Image.fromarray(rgb, mode="RGB").convert("RGBA")
    overlay = Image.new("RGBA", image.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    bounds = draw.textbbox((0, 0), TITLE, font=font, stroke_width=1)
    text_width = bounds[2] - bounds[0]
    text_height = bounds[3] - bounds[1]
    x = (image.width - text_width) // 2
    y = 28
    fade = min(1.0, max(0.0, (frame_index - TITLE_START_FRAME) / 7.0))
    alpha = round(235 * fade)
    panel_alpha = round(150 * fade)
    draw.rounded_rectangle(
        (x - 18, y - 9, x + text_width + 18, y + text_height + 12),
        radius=9,
        fill=(8, 9, 22, panel_alpha),
        outline=(174, 137, 255, round(125 * fade)),
        width=1,
    )
    draw.text(
        (x, y - bounds[1]),
        TITLE,
        font=font,
        fill=(255, 255, 255, alpha),
        stroke_width=2,
        stroke_fill=(32, 12, 64, alpha),
    )
    return np.asarray(Image.alpha_composite(image, overlay).convert("RGB"), dtype=np.uint8)


def add_title(source: Path, destination: Path) -> None:
    font_candidates = (Path(r"C:\Windows\Fonts\impact.ttf"), Path(r"C:\Windows\Fonts\arialbd.ttf"))
    font_path = next((path for path in font_candidates if path.is_file()), None)
    if font_path is None:
        raise SystemExit("A bold Windows font is required for the final title overlay")

    with av.open(str(source)) as reader:
        input_stream = reader.streams.video[0]
        width = input_stream.codec_context.width
        height = input_stream.codec_context.height
        source_rate = input_stream.average_rate
        rate = (
            Fraction(int(source_rate.numerator), int(source_rate.denominator))
            if source_rate
            else Fraction(24, 1)
        )
        frame_time_base = 1 / rate
        font_size = 25
        font = ImageFont.truetype(str(font_path), font_size)
        probe = ImageDraw.Draw(Image.new("RGB", (width, height)))
        while probe.textbbox((0, 0), TITLE, font=font, stroke_width=1)[2] > width - 36 and font_size > 12:
            font_size -= 1
            font = ImageFont.truetype(str(font_path), font_size)

        destination.parent.mkdir(parents=True, exist_ok=True)
        frame_count = 0
        with av.open(str(destination), mode="w", format="webm") as writer:
            output_stream = writer.add_stream("libvpx-vp9", rate=rate)
            output_stream.width = width
            output_stream.height = height
            output_stream.pix_fmt = "yuv420p"
            output_stream.time_base = frame_time_base
            output_stream.options = {"crf": "22", "b": "0", "deadline": "good", "cpu-used": "2"}
            for frame_index, frame in enumerate(reader.decode(video=0)):
                rgb = frame.to_ndarray(format="rgb24")
                if frame_index >= TITLE_START_FRAME:
                    rgb = overlay_title(rgb, frame_index, font)
                output_frame = av.VideoFrame.from_ndarray(rgb, format="rgb24")
                output_frame.pts = frame_index
                output_frame.time_base = frame_time_base
                for packet in output_stream.encode(output_frame):
                    writer.mux(packet)
                frame_count += 1
            for packet in output_stream.encode():
                writer.mux(packet)

    if frame_count < TITLE_START_FRAME + 8:
        destination.unlink(missing_ok=True)
        raise RuntimeError(f"The final shot has too few frames for the end title ({frame_count} frames)")
    print(f"Wrote {destination.relative_to(ROOT)} with {TITLE!r} from 3.5 seconds onward ({frame_count} frames)")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", type=Path, default=SOURCE)
    parser.add_argument("--output", type=Path, default=DESTINATION)
    args = parser.parse_args()
    source = args.source if args.source.is_absolute() else ROOT / args.source
    destination = args.output if args.output.is_absolute() else ROOT / args.output
    add_title(source, destination)


if __name__ == "__main__":
    main()
