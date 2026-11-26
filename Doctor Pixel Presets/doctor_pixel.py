"""Author the editable native Blender source for Doctor Pixel's sprite poses."""
from pathlib import Path
import sys

import bpy

ROOT=Path(__file__).resolve().parent
bpy.ops.object.select_all(action="SELECT")
bpy.ops.object.delete(use_global=False)
scene=bpy.context.scene
scene.render.engine="BLENDER_WORKBENCH"
scene.render.resolution_x=scene.render.resolution_y=96
scene.render.resolution_percentage=100
scene.render.film_transparent=True
scene.render.image_settings.color_mode="RGBA"
scene.render.image_settings.file_format="PNG"
scene.display.render_aa="OFF"
scene.display.shading.light="FLAT"
scene.display.shading.color_type="MATERIAL"
scene.display.shading.show_shadows=False
scene.display.shading.show_cavity=False
scene.display.shading.show_specular_highlight=False
scene.view_settings.view_transform="Standard"
bpy.context.preferences.filepaths.save_version=0

colors=dict(ink="131632",hair="233358",curl="637bb0",skin="eeaf84",shade="cf806d",pink="e58175",
            coat="f6f0dc",fold="abbaca",teal="3fc8b0",glass="175569",eye="fff7e0",gold="f5bb69",
            navy="263750",shoe="17203a",pin="ff7d70")
materials={}
for name,rgb in colors.items():
    mat=bpy.data.materials.new(name)
    c=tuple(((v/255+.055)/1.055)**2.4 for v in bytes.fromhex(rgb))
    mat.diffuse_color=(*c,1)
    materials[name]=mat


def pixels(name,boxes,level,tag="always"):
    mesh=bpy.data.meshes.new(name)
    object=bpy.data.objects.new(name,mesh)
    scene.collection.objects.link(object)
    vertices,faces,inks=[],[],[]
    for x0,y0,x1,y1,ink in boxes:
        start=len(vertices)
        vertices.extend([(x0,-level,96-y0),(x1,-level,96-y0),(x1,-level,96-y1),(x0,-level,96-y1)])
        faces.append(tuple(range(start,start+4)))
        inks.append(ink)
        if materials[ink].name not in mesh.materials:
            mesh.materials.append(materials[ink])
    mesh.from_pydata(vertices,[],faces)
    for face,ink in zip(mesh.polygons,inks):
        face.material_index=mesh.materials.find(materials[ink].name)
    object["pose"]=tag
    return object


pixels("Pixel Doctor · silhouette",[(31,8,61,12,"ink"),(25,12,65,18,"ink"),(21,18,69,38,"ink"),
       (23,38,67,54,"ink"),(27,54,63,60,"ink"),(20,58,68,80,"ink"),(25,80,65,87,"ink"),
       (23,86,43,92,"ink"),(48,86,68,92,"ink")],1)
pixels("Coat, trousers, boots",[(25,60,66,78,"coat"),(25,73,65,80,"fold"),(32,61,60,80,"coat"),
       (34,61,46,74,"teal"),(46,62,52,71,"navy"),(44,61,48,80,"fold"),(45,65,47,79,"coat"),
       (26,80,42,89,"navy"),(49,80,64,89,"navy"),(23,88,41,91,"shoe"),(50,88,66,91,"shoe"),
       (52,71,62,77,"fold"),(54,70,61,72,"coat"),(53,63,57,67,"pin")],2)
pixels("Face and hair",[(24,17,67,35,"hair"),(26,15,63,28,"hair"),(29,12,60,23,"hair"),
       (28,29,64,48,"skin"),(31,47,61,56,"skin"),(35,55,57,59,"shade"),
       (25,34,28,43,"shade"),(64,33,67,44,"shade"),(60,26,64,32,"hair"),
       (26,23,32,36,"hair"),(34,14,55,17,"curl"),(30,17,52,20,"curl"),
       (30,44,34,47,"pink"),(58,44,62,47,"pink"),(44,46,49,48,"shade"),
       (64,30,67,36,"gold")],3)
pixels("Teal square glasses",[(27,32,44,43,"glass"),(49,32,65,43,"glass"),(43,36,50,39,"glass"),
       (29,34,42,41,"teal"),(51,34,63,41,"teal"),(34,35,38,40,"ink"),(54,35,58,40,"ink"),
       (34,35,36,37,"eye"),(54,35,56,37,"eye")],4)
pixels("Quiet smile",[(41,50,53,52,"ink"),(43,52,51,53,"shade")],4,"closed")
pixels("Talking mouth",[(42,49,53,54,"ink"),(44,50,51,51,"eye"),(46,52,51,54,"pink")],4,"open")
pixels("Pause or explanation gesture",[(15,61,30,70,"ink"),(13,59,24,67,"ink"),(15,61,22,66,"skin"),
       (21,63,30,68,"coat"),(62,65,72,72,"ink"),(69,60,82,71,"ink"),(79,58,85,65,"ink"),
       (64,66,70,69,"coat"),(70,63,82,69,"skin"),(79,60,85,64,"skin")],4,"point")
pixels("Counting gesture",[(14,63,29,72,"ink"),(13,58,22,66,"ink"),(15,61,21,66,"skin"),
       (21,65,29,69,"coat"),(64,61,77,72,"ink"),(71,51,81,66,"ink"),(74,48,78,56,"ink"),
       (69,63,74,68,"coat"),(74,54,79,64,"skin"),(75,49,77,55,"skin")],4,"count")

camera=bpy.data.cameras.new("Pixel orthographic camera")
obj=bpy.data.objects.new("Pixel orthographic camera",camera)
scene.collection.objects.link(obj)
obj.location=(48,-100,48)
obj.rotation_euler=(1.57079632679,0,0)
camera.type,camera.ortho_scale="ORTHO",96
scene.camera=obj


def show(expression,gesture):
    for obj in scene.objects:
        if "pose" in obj:
            obj.hide_render = obj["pose"] not in ("always",expression,gesture)
            obj.hide_set(obj.hide_render)


show("closed","point")
bpy.ops.wm.save_as_mainfile(filepath=str(ROOT/"Doctor Pixel.blend"))
for gesture in ("point","count"):
    for expression in ("closed","open"):
        show(expression,gesture)
        scene.render.filepath=str(ROOT/f"pixel-{gesture}-{expression}.png")
        bpy.ops.render.render(write_still=True)
