"""Build a reusable-asset showcase with rigged characters and a short walk cycle."""
from pathlib import Path
import sys, math
import bpy
from mathutils import Vector
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
import variety_pack as pack

bpy.ops.object.select_all(action='SELECT');bpy.ops.object.delete(use_global=False)
s=bpy.context.scene;s.render.engine='BLENDER_EEVEE';s.eevee.taa_render_samples=16
s.render.resolution_x=1920;s.render.resolution_y=1080;s.render.resolution_percentage=100;s.render.fps=30;s.frame_start=1;s.frame_end=90
sky=pack.material('showcase ground',(.28,.54,.27));pack.box('ground',(0,1,-.12),(22,13,.24),sky)
road=pack.material('showcase path',(.58,.46,.34));pack.box('path',(0,-2,-.01),(21,3,.08),road)
for kind,x in [('cottage',-6),('shop',0),('barn',6)]:pack.house(kind,(x,3,0),1.1)
for kind,x,y,scale in [('leafy',-9,2,.9),('apple',-3.2,3,.8),('conifer',3,3,.95),('apple',9,2,.75)]:pack.tree(kind,(x,y,0),scale)
pack.farm((8,.0,0),.55)
for i,kind in enumerate(pack.CHARACTERS):
    x=-7.2+i*2.05
    ch=pack.character(kind,'Showcase '+kind,(x,-2,0),scale=.30,start=0,end=3)
    pack.motion.run(ch,.2,2.7,[(x,-2,0),(x+.45,-2,0)],rate=1.8)
    ch.pose(0,rot=0);ch.pose(2.8,rot=0)
world=bpy.data.worlds.new('daylight') if not bpy.data.worlds else bpy.data.worlds[0];s.world=world;world.use_nodes=True;world.node_tree.nodes['Background'].inputs[0].default_value=(.35,.55,.8,1);world.node_tree.nodes['Background'].inputs[1].default_value=.65
bpy.ops.object.light_add(type='AREA',location=(0,-9,15));light=bpy.context.object;light.data.energy=4500;light.data.shape='DISK';light.data.size=14
bpy.ops.object.camera_add(location=(0,-21,11));cam=bpy.context.object;cam.rotation_euler=(Vector((0,1,1.2))-cam.location).to_track_quat('-Z','Y').to_euler();cam.data.type='ORTHO';cam.data.ortho_scale=20;s.camera=cam
s.frame_set(1);s.render.image_settings.file_format='PNG';s.render.filepath=str(HERE/'variety-pack-preview.png')
bpy.ops.wm.save_as_mainfile(filepath=str(HERE/'RayVidz Variety Pack Showcase.blend'))
bpy.ops.render.render(write_still=True)
