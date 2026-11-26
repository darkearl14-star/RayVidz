# RayVidz variety pack

This is a reusable starting library for future Roblox-style stories. The cast uses the local rblx-animates character rigs, so each person can be posed and animated independently with the kit's `motion` and acting functions.

- **Eight character bases:** teen storyteller, skater, teen friend, mayor, mother, father, grandfather, and grandmother. These are existing kit designs, assembled here as a reusable cast—not eight newly sculpted characters.
- **Trees:** leafy, apple, and conifer. The apple tree includes apples.
- **Buildings:** cottage, flat-roof shop, and taller barn. Each has 3D depth, doors and windows.
- **Farm:** crop plot with carrots and fence.

`RayVidz Variety Pack Showcase.blend` contains a visual lineup and a short keyed movement sample. `variety-pack-preview.png` is a still of the pack.

For a new Blender scene, import the library and build only what the story needs:

```python
import sys
from pathlib import Path
sys.path.insert(0, str((Path.cwd() / 'Studio Assets').resolve()))
import variety_pack as assets

neighbor = assets.character('grandmother', 'Neighbor', (0, 0, 0), scale=.3, end=12)
assets.motion.run(neighbor, 1, 3, [(0, 0, 0), (2, 0, 0)])
assets.house('cottage', (2, 4, 0))
assets.tree('apple', (-2, 2, 0))
assets.farm((4, 0, 0), scale=.8)
```

The pack is a foundation, not a complete town: the doors and windows are static meshes and the crop plot is a small prop. Give individual extras different actions, timing, blocking, and camera positions; placing a different rig on screen does not automatically make a crowd feel alive. Add more unique hair, clothes, roles, interiors and environments as new stories need them.
