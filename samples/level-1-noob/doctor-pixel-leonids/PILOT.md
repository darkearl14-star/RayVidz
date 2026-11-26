# Doctor Pixel Explains · The Night It Looked Like the Stars Were Falling

35 seconds, vertical 720×1280.

| Time | Picture |
|---|---|
| 0:00–0:04 | The Reddit post excerpt appears with its artwork, date and approximate vote count. Push into the 1833 sky. |
| 0:04–0:12 | Doctor Pixel selects one streak and pulls it out of the picture. It resolves to a speck of dust. |
| 0:12–0:23 | Animate Earth crossing the trail left by comet Tempel-Tuttle. Follow a grain into the atmosphere and label the light a meteor. |
| 0:23–0:35 | Show the dense patch that produced the 1833 storm, then return to the engraved sky. Doctor Pixel gives up trying to count. |

## Sources

The opening excerpt cites the November 15, 2026 r/spaceporn post title and available vote count. Its Reddit artwork is not redistributed in this repository. When that image is absent, `render.py` draws an original procedural meteor-sky illustration for the sample card. The 100,000-per-hour figure appears as part of the quoted post title. [Source post](https://www.reddit.com/r/spaceporn/comments/1xx9qm6/famous_1833_leonids_when_people_saw_100000/)

NASA explains that Earth passes through the Leonid dust stream from comet Tempel-Tuttle each November. In 1833 Earth passed through a particularly dense part. NASA credits Adolf Vollmy for the engraving and Karl Jauslin for the original art. The episode adds illustrative meteor motion to the engraving. [NASA on the 1833 storm](https://science.nasa.gov/image-article/apod-2024-december-10-the-great-meteor-storm-of-1833/) · [NASA on Tempel-Tuttle](https://science.nasa.gov/solar-system/comets/55p-tempel-tuttle/)

## Build

The Blender file holds the editable Doctor Pixel sprite geometry. `doctor_pixel.py` renders the four transparent poses with Blender Workbench. `audio.py` uses the local Kokoro voice with an original synthesized score and effects. `render.py` composites and encodes 2D diagrams, either a locally supplied artwork file or an original procedural meteor-sky fallback, the sprite, and captions. The Reddit artwork file is excluded from the public repository; a permitted local copy placed next to `render.py` recreates the original card.
