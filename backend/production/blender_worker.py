"""Trusted Blender scene compiler. Run only through the validated adapter."""

from __future__ import annotations

import argparse
import json
import math
import os
import sys
from pathlib import Path

import bpy
from mathutils import Vector
from bpy_extras.object_utils import world_to_camera_view

PRIMITIVE_MESH_CACHE = {}


def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", required=True)
    parser.add_argument("--frames", required=True)
    parser.add_argument("--blend-file", required=True)
    parser.add_argument("--profile", default="standard")
    parser.add_argument("--asset-paths")
    parser.add_argument("--frame-limit", type=int)
    return parser.parse_args(argv)


def get_color(value, default=(0.5, 0.6, 0.7, 1.0)):
    if not isinstance(value, str) or len(value) != 7 or value[0] != "#":
        return default
    try:
        return tuple(int(value[i:i + 2], 16) / 255.0 for i in (1, 3, 5)) + (1.0,)
    except ValueError:
        return default


def material(name, color, emissive=0.0):
    mat = bpy.data.materials.new(name=name)
    mat.diffuse_color = color
    mat.use_nodes = True
    nodes = mat.node_tree.nodes
    shader = nodes.get("Principled BSDF")
    if shader:
        shader.inputs["Base Color"].default_value = color
        shader.inputs["Roughness"].default_value = 0.62
        if emissive > 0:
            shader.inputs["Emission Color"].default_value = color
            shader.inputs["Emission Strength"].default_value = min(20.0, max(0.0, float(emissive)))
    return mat


def image_plane_material(name, image):
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    mat.node_tree.nodes.clear()
    nodes, links = mat.node_tree.nodes, mat.node_tree.links
    texture = nodes.new("ShaderNodeTexImage")
    texture.image = image
    texture.interpolation = "Linear"
    texture.extension = "CLIP"
    texture.location = (-500, 100)
    emission = nodes.new("ShaderNodeEmission")
    emission.location = (-180, 180)
    transparent = nodes.new("ShaderNodeBsdfTransparent")
    transparent.location = (-180, -80)
    mix = nodes.new("ShaderNodeMixShader")
    mix.location = (60, 80)
    output = nodes.new("ShaderNodeOutputMaterial")
    output.location = (300, 80)
    links.new(texture.outputs["Color"], emission.inputs["Color"])
    links.new(texture.outputs["Alpha"], mix.inputs[0])
    links.new(transparent.outputs["BSDF"], mix.inputs[1])
    links.new(emission.outputs["Emission"], mix.inputs[2])
    links.new(mix.outputs["Shader"], output.inputs["Surface"])
    if hasattr(mat, "surface_render_method"):
        mat.surface_render_method = "DITHERED"
    elif hasattr(mat, "blend_method"):
        mat.blend_method = "BLEND"
    return mat


def cube_mesh(name, center, size, mat, bone_name=None, armature=None, mesh_data=None):
    sx, sy, sz = (float(value) / 2 for value in size)
    cx, cy, cz = center
    vertices = [
        (cx - sx, cy - sy, cz - sz), (cx + sx, cy - sy, cz - sz),
        (cx + sx, cy + sy, cz - sz), (cx - sx, cy + sy, cz - sz),
        (cx - sx, cy - sy, cz + sz), (cx + sx, cy - sy, cz + sz),
        (cx + sx, cy + sy, cz + sz), (cx - sx, cy + sy, cz + sz),
    ]
    faces = [(0, 1, 2, 3), (4, 7, 6, 5), (0, 4, 5, 1), (1, 5, 6, 2), (2, 6, 7, 3), (4, 0, 3, 7)]
    if mesh_data is not None:
        start = len(mesh_data["vertices"])
        mesh_data["vertices"].extend(vertices)
        mesh_data["faces"].extend(tuple(start + value for value in face) for face in faces)
        mesh_data["materials"].extend([mat] * len(faces))
        mesh_data["weights"].extend([bone_name] * len(vertices))
        return None
    mesh = bpy.data.meshes.new(name + "Mesh")
    mesh.from_pydata(vertices, [], faces)
    mesh.materials.append(mat)
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    if armature:
        group = obj.vertex_groups.new(name=bone_name or "root")
        group.add(list(range(len(vertices))), 1.0, "REPLACE")
        modifier = obj.modifiers.new("Character Rig", "ARMATURE")
        modifier.object = armature
    return obj


def primitive(name, kind, location, scale, mat, rotation=(0, 0, 0)):
    operators = {
        "cube": bpy.ops.mesh.primitive_cube_add,
        "sphere": bpy.ops.mesh.primitive_uv_sphere_add,
        "cylinder": bpy.ops.mesh.primitive_cylinder_add,
        "cone": bpy.ops.mesh.primitive_cone_add,
        "plane": bpy.ops.mesh.primitive_plane_add,
        "torus": bpy.ops.mesh.primitive_torus_add,
    }
    cached_mesh = PRIMITIVE_MESH_CACHE.get(kind)
    if cached_mesh is not None:
        obj = bpy.data.objects.new(name, cached_mesh)
        bpy.context.collection.objects.link(obj)
    else:
        operator = operators.get(kind, bpy.ops.mesh.primitive_cube_add)
        if kind == "torus":
            operator(major_radius=1.0, minor_radius=0.25, location=location)
        elif kind == "plane":
            operator(size=2.0, location=location)
        elif kind == "cylinder":
            operator(vertices=16, radius=1.0, depth=2.0, location=location)
        elif kind == "cone":
            operator(vertices=12, radius1=1.0, radius2=0.0, depth=2.0, location=location)
        elif kind == "sphere":
            operator(segments=16, ring_count=8, location=location)
        else:
            operator(location=location)
        obj = bpy.context.object
        obj.name = name
        PRIMITIVE_MESH_CACHE[kind] = obj.data
    obj.location = location
    obj.scale = scale
    obj.rotation_euler = rotation
    if obj.material_slots:
        obj.material_slots[0].link = "OBJECT"
        obj.material_slots[0].material = mat
    else:
        obj.data.materials.append(mat)
    return obj


def make_rig(character, name):
    armature_data = bpy.data.armatures.new(name + "Rig")
    armature = bpy.data.objects.new(name, armature_data)
    bpy.context.collection.objects.link(armature)
    bpy.context.view_layer.objects.active = armature
    armature.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    bones = {
        "root": ((0, 0, 0.0), (0, 0, 0.2), None),
        "hips": ((0, 0, 0.95), (0, 0, 1.4), "root"),
        "spine": ((0, 0, 1.4), (0, 0, 1.85), "hips"),
        "head": ((0, 0, 1.85), (0, 0, 2.48), "spine"),
        "eye.L": ((0.14, -0.24, 2.19), (0.14, -0.30, 2.19), "head"),
        "eye.R": ((-0.14, -0.24, 2.19), (-0.14, -0.30, 2.19), "head"),
        "brow.L": ((0.14, -0.24, 2.32), (0.14, -0.30, 2.32), "head"),
        "brow.R": ((-0.14, -0.24, 2.32), (-0.14, -0.30, 2.32), "head"),
        "jaw": ((0, -0.23, 2.00), (0, -0.31, 2.00), "head"),
        "arm.L": ((0.38, 0, 1.76), (0.66, 0, 1.38), "spine"),
        "forearm.L": ((0.66, 0, 1.38), (0.7, 0, 1.02), "arm.L"),
        "hand.L": ((0.7, 0, 1.02), (0.7, 0, 0.84), "forearm.L"),
        "arm.R": ((-0.38, 0, 1.76), (-0.66, 0, 1.38), "spine"),
        "forearm.R": ((-0.66, 0, 1.38), (-0.7, 0, 1.02), "arm.R"),
        "hand.R": ((-0.7, 0, 1.02), (-0.7, 0, 0.84), "forearm.R"),
        "leg.L": ((0.18, 0, 1.05), (0.2, 0, 0.56), "hips"),
        "shin.L": ((0.2, 0, 0.56), (0.2, 0, 0.12), "leg.L"),
        "foot.L": ((0.2, 0, 0.12), (0.2, -0.28, 0.08), "shin.L"),
        "leg.R": ((-0.18, 0, 1.05), (-0.2, 0, 0.56), "hips"),
        "shin.R": ((-0.2, 0, 0.56), (-0.2, 0, 0.12), "leg.R"),
        "foot.R": ((-0.2, 0, 0.12), (-0.2, -0.28, 0.08), "shin.R"),
    }
    for bone_name, (head, tail, parent) in bones.items():
        bone = armature_data.edit_bones.new(bone_name)
        bone.head, bone.tail = head, tail
        bone.use_deform = bone_name not in {"root"}
        if parent:
            bone.parent = armature_data.edit_bones[parent]
    bpy.ops.object.mode_set(mode="OBJECT")
    armature.select_set(False)
    armature.location = tuple(character.get("spawn_position", (0, 0, 0)))
    armature.rotation_mode = "XYZ"
    armature.rotation_euler = tuple(math.radians(float(value)) for value in character.get("spawn_rotation", (0, 0, 0)))
    return armature, bones


def make_blocky_character(character, prefix):
    armature, _ = make_rig(character, prefix)
    colors = {
        "skin": "#E8B899", "shirt": "#30AAB8", "pants": "#294C7A", "shoes": "#252A34",
        "hair": "#3B2926", "eye": "#141824", "mouth": "#682B32", "crown": "#F2C64E",
        "armor": "#81899A", "accent": "#D7A83B", "cape": "#252A32", "wood": "#8B5A32",
    }
    colors.update(character.get("materials", {}))
    facial = character.get("facial_characteristics", {})
    eye_emissive = max(0.0, min(12.0, float(facial.get("eye_emissive", 0.0) or 0.0)))
    mats = {key: material(prefix + key, get_color(value), eye_emissive if key == "eye" else 0.0) for key, value in colors.items()}
    geometry = {"vertices": [], "faces": [], "materials": [], "weights": []}
    proportions = character.get("body_proportions", {})
    head_scale = max(0.4, min(1.6, float(proportions.get("head", 1.0))))
    body_scale = max(0.5, min(1.5, float(proportions.get("body", 1.0))))
    arm_scale = max(0.5, min(1.8, float(proportions.get("arm", 1.0))))
    leg_scale = max(0.5, min(1.5, float(proportions.get("leg", 1.0))))
    parts = [
        ((0, 0, 1.61), (0.72 * body_scale, 0.42, 0.72), "shirt", "spine"),
        ((0, 0, 2.15), (0.59 * head_scale, 0.54 * head_scale, 0.59 * head_scale), "skin", "head"),
        ((0, 0, 2.46), (0.62 * head_scale, 0.58 * head_scale, 0.16 * head_scale), "hair", "head"),
        ((0.39, 0, 1.55), (0.27 * arm_scale, 0.34, 0.52 * arm_scale), "shirt", "arm.L"),
        ((0.41, 0, 1.17), (0.25 * arm_scale, 0.30, 0.39 * arm_scale), "skin", "forearm.L"),
        ((0.41, -0.01, 0.95), (0.27, 0.32, 0.20), "skin", "hand.L"),
        ((-0.39, 0, 1.55), (0.27 * arm_scale, 0.34, 0.52 * arm_scale), "shirt", "arm.R"),
        ((-0.41, 0, 1.17), (0.25 * arm_scale, 0.30, 0.39 * arm_scale), "skin", "forearm.R"),
        ((-0.41, -0.01, 0.95), (0.27, 0.32, 0.20), "skin", "hand.R"),
        ((0.18, 0, 0.80), (0.31, 0.38, 0.53 * leg_scale), "pants", "leg.L"),
        ((0.20, 0, 0.34), (0.29, 0.36, 0.40 * leg_scale), "pants", "shin.L"),
        ((0.20, -0.14, 0.10), (0.34, 0.52, 0.20), "shoes", "foot.L"),
        ((-0.18, 0, 0.80), (0.31, 0.38, 0.53 * leg_scale), "pants", "leg.R"),
        ((-0.20, 0, 0.34), (0.29, 0.36, 0.40 * leg_scale), "pants", "shin.R"),
        ((-0.20, -0.14, 0.10), (0.34, 0.52, 0.20), "shoes", "foot.R"),
    ]
    for center, size, color_key, bone in parts:
        cube_mesh(prefix + color_key, center, size, mats[color_key], bone, mesh_data=geometry)
    clothing = " ".join(str(item).lower() for item in character.get("clothing", []))
    accessories = " ".join(str(item).lower() for item in character.get("accessories", []))
    if any(word in clothing for word in ("armor", "armour", "breastplate")):
        cube_mesh(prefix + "Armor", (0, -0.232, 1.63), (0.82 * body_scale, 0.075, 0.56), mats["armor"], "spine", mesh_data=geometry)
        for side, sign in (("L", 1), ("R", -1)):
            cube_mesh(prefix + "Shoulder" + side, (sign * 0.47, 0, 1.84), (0.38, 0.48, 0.26), mats["armor"], "arm." + side, mesh_data=geometry)
    if any(word in clothing for word in ("sash", "tattered", "ragged")):
        cube_mesh(prefix + "Sash", (0.23, -0.26, 1.47), (0.14, 0.06, 0.72), mats["accent"], "spine", mesh_data=geometry)
    if "cape" in clothing:
        cube_mesh(prefix + "Cape", (0, 0.28, 1.38), (0.86, 0.16, 1.08), mats["cape"], "spine", mesh_data=geometry)
    if any(word in clothing or word in accessories for word in ("helmet", "crown")):
        cube_mesh(prefix + "Helmet", (0, 0, 2.49 * head_scale), (0.72 * head_scale, 0.62 * head_scale, 0.18), mats["accent"], "head", mesh_data=geometry)
    if "sword" in accessories:
        sword_material = mats["wood"] if "wooden sword" in accessories else mats["accent"]
        cube_mesh(prefix + "Sword", (0.70, -0.04, 1.12), (0.12, 0.14, 0.92), sword_material, "hand.R", mesh_data=geometry)
    # A clean, readable face is attached to the head bone and remains registered to the same rig.
    for x, side in ((0.14, "L"), (-0.14, "R")):
        cube_mesh(prefix + "eye", (x, -0.278 * head_scale, 2.19), (0.075, 0.035, 0.09), mats["eye"], "eye." + side, mesh_data=geometry)
        cube_mesh(prefix + "brow", (x, -0.278 * head_scale, 2.33), (0.15, 0.045, 0.045), mats["hair"], "brow." + side, mesh_data=geometry)
    cube_mesh(prefix + "mouth", (0, -0.286 * head_scale, 2.02), (0.19, 0.035, 0.04), mats["mouth"], "jaw", mesh_data=geometry)
    mesh = bpy.data.meshes.new(prefix + "Mesh")
    mesh.from_pydata(geometry["vertices"], [], geometry["faces"])
    unique_mats = list(dict.fromkeys(geometry["materials"]))
    for mat in unique_mats:
        mesh.materials.append(mat)
    for polygon, mat in zip(mesh.polygons, geometry["materials"]):
        polygon.material_index = unique_mats.index(mat)
    body = bpy.data.objects.new(prefix + "Body", mesh)
    bpy.context.collection.objects.link(body)
    for bone in sorted(set(filter(None, geometry["weights"]))):
        body.vertex_groups.new(name=bone)
    for index, bone in enumerate(geometry["weights"]):
        body.vertex_groups[bone].add([index], 1.0, "REPLACE")
    modifier = body.modifiers.new("Reusable character rig", "ARMATURE")
    modifier.object = armature
    body.parent = armature
    body.matrix_parent_inverse.identity()
    armature.hide_render = False
    return armature


def empty(name, location):
    obj = bpy.data.objects.new(name, None)
    bpy.context.collection.objects.link(obj)
    obj.location = location
    obj.empty_display_size = 0.15
    return obj


def parent_keep_transform(child, parent):
    bpy.context.view_layer.update()
    world = child.matrix_world.copy()
    child.parent = parent
    child.matrix_parent_inverse = parent.matrix_world.inverted_safe()
    child.matrix_world = world
    bpy.context.view_layer.update()


def make_prop(obj, prefix, image_paths=None):
    kind = obj["kind"]
    x, y, z = obj.get("location", (0, 0, 0))
    sx, sy, sz = obj.get("scale", (1, 1, 1))
    rotation = obj.get("rotation", (0, 0, 0))
    main = material(prefix + "Material", get_color(obj.get("color")), float(obj.get("emissive", 0)))
    accent_emission = max(float(obj.get("emissive", 0)), 2.5) if kind == "eye" else 0.0
    accent = material(prefix + "Accent", get_color(obj.get("metadata", {}).get("accent_color", "#E8BE50")), accent_emission)
    root = empty(prefix, (x, y, z))

    def piece(name, mesh_kind, offset, scale, mat=main):
        item = primitive(prefix + name, mesh_kind, (x + offset[0], y + offset[1], z + offset[2]), scale, mat)
        parent_keep_transform(item, root)
        return item

    if kind == "image_plane":
        asset_id = obj.get("image_asset_id")
        image_path = (image_paths or {}).get(asset_id)
        if not image_path or not Path(image_path).is_file():
            raise RuntimeError(f"Image plane {obj.get('id')!r} has no transferred project image asset")
        image = bpy.data.images.load(str(image_path), check_existing=True)
        image_mat = image_plane_material(prefix + "ImageMaterial", image)
        image_scale = (sx, sx * image.size[1] / max(1, image.size[0]), 1.0)
        item = primitive(prefix + "ImagePlane", "plane", (x, y, z), image_scale, image_mat, rotation=tuple(math.radians(float(value)) for value in rotation))
        parent_keep_transform(item, root)
    elif obj.get("metadata", {}).get("volumetric_fog"):
        fog_material = bpy.data.materials.new(prefix + "FogVolume")
        fog_material.use_nodes = True
        fog_nodes = fog_material.node_tree.nodes
        fog_nodes.clear()
        fog_output = fog_nodes.new("ShaderNodeOutputMaterial")
        fog_volume = fog_nodes.new("ShaderNodeVolumePrincipled")
        fog_volume.inputs["Color"].default_value = get_color(obj.get("metadata", {}).get("fog_color", obj.get("color")))
        fog_volume.inputs["Density"].default_value = max(0.0, min(0.08, float(obj.get("metadata", {}).get("density", 0.008))))
        fog_material.node_tree.links.new(fog_volume.outputs["Volume"], fog_output.inputs["Volume"])
        root.rotation_euler = tuple(math.radians(float(value)) for value in rotation)
        piece("FogVolume", "cube", (0, 0, 0), (sx, sy, sz), fog_material)
    elif kind in {"cube", "sphere", "cylinder", "cone", "plane", "torus"}:
        root.rotation_euler = tuple(math.radians(float(value)) for value in rotation)
        piece("Mesh", kind, (0, 0, 0), (sx, sy, sz))
    elif kind == "potato":
        piece("Potato", "sphere", (0, 0, 0), (sx * 0.75, sy, sz * 0.55))
        # Small, low-contrast eyes make the silhouette read as a potato rather than a ball.
        for index, offset in enumerate(((-0.16 * sx, -0.34 * sy, 0.08 * sz), (0.13 * sx, -0.37 * sy, -0.04 * sz))):
            piece(f"Spot{index}", "sphere", offset, (0.035, 0.025, 0.035), accent)
    elif kind == "door":
        width, thick, height = sx, sy, sz
        frame = material(prefix + "Frame", get_color(obj.get("metadata", {}).get("frame_color", "#E8E0CF")))
        piece("FrameLeft", "cube", (-width, 0, 0), (0.06, thick * 0.9, height + 0.10), frame)
        piece("FrameRight", "cube", (width, 0, 0), (0.06, thick * 0.9, height + 0.10), frame)
        piece("FrameTop", "cube", (0, 0, height), (width + 0.12, thick * 0.9, 0.06), frame)
        leaf = empty(prefix + "_leaf", (x - width, y, z))
        leaf.rotation_euler = tuple(math.radians(float(value)) for value in rotation)
        panel = primitive(prefix + "DoorLeaf", "cube", (x, y, z), (width * 0.92, thick * 0.8, height * 0.92), main)
        parent_keep_transform(panel, leaf)
        knob = primitive(prefix + "Knob", "sphere", (x + width * 0.34, y - thick * 0.62, z), (0.10, 0.10, 0.10), accent)
        parent_keep_transform(knob, leaf)
        parent_keep_transform(leaf, root)
    elif kind == "treasure_chest":
        piece("Base", "cube", (0, 0, 0), (sx, sy, sz * 0.58))
        lid = empty(prefix + "_lid", (x, y, z + sz * 0.29))
        lid_mesh = primitive(prefix + "Lid", "cube", (x, y, z + sz * 0.52), (sx * 1.03, sy * 1.02, sz * 0.42), accent)
        parent_keep_transform(lid_mesh, lid)
        parent_keep_transform(lid, root)
        trim = primitive(prefix + "Trim", "cube", (x, y - sy * 0.53, z + sz * 0.3), (sx * 0.14, 0.04, sz * 0.55), accent)
        parent_keep_transform(trim, root)
    elif kind == "chicken":
        body = empty(prefix + "_body", (x, y, z))
        for mesh_kind, offset, scale, mat in [
            ("sphere", (0, 0, 0), (sx * 0.6, sy * 0.6, sz * 0.55), main),
            ("sphere", (0, -sy * 0.13, sz * 0.58), (sx * 0.38, sy * 0.37, sz * 0.38), main),
            ("cone", (0, -sy * 0.52, sz * 0.56), (sx * 0.15, sy * 0.17, sz * 0.12), accent),
            ("cylinder", (0, -sy * 0.12, sz * 0.84), (sx * 0.29, sy * 0.29, sz * 0.08), accent),
        ]:
            item = primitive(prefix + "BodyPart", mesh_kind, (x + offset[0], y + offset[1], z + offset[2]), scale, mat)
            parent_keep_transform(item, body)
        for sign in (-1, 1):
            eye = primitive(prefix + "Eye", "sphere", (x + sign * sx * 0.14, y - sy * 0.46, z + sz * 0.64), (0.045, 0.04, 0.045), material(prefix + "EyeMat", get_color("#161922")))
            parent_keep_transform(eye, body)
        for peak in range(3):
            crown = primitive(prefix + "CrownPeak", "cone", (x + (peak - 1) * sx * 0.15, y - sy * 0.12, z + sz * (0.98 + (1 - abs(peak - 1)) * 0.12)), (sx * 0.10, sy * 0.10, sz * 0.20), accent)
            parent_keep_transform(crown, body)
        parent_keep_transform(body, root)
    elif kind == "eye":
        piece("Eyeball", "sphere", (0, 0, 0), (sx, sy * 0.45, sz))
        piece("Iris", "sphere", (0, -sy * 0.40, 0), (sx * 0.5, sy * 0.12, sz * 0.53), accent)
        pupil = material(prefix + "Pupil", get_color("#101728"))
        piece("Pupil", "sphere", (0, -sy * 0.51, 0), (sx * 0.22, sy * 0.08, sz * 0.28), pupil)
        light_data = bpy.data.lights.new(prefix + "Glow", type="POINT")
        light_data.energy = min(1800, max(300, float(obj.get("emissive", 3.0)) * 180))
        light_data.color = get_color(obj.get("metadata", {}).get("accent_color", "#E8BE50"))[:3]
        light_data.shadow_soft_size = max(0.3, min(2.0, sx * 0.4))
        light_obj = bpy.data.objects.new(prefix + "Glow", light_data)
        bpy.context.collection.objects.link(light_obj)
        light_obj.location = (x, y - sy * 0.35, z)
        parent_keep_transform(light_obj, root)
    light_power = max(0.0, min(2500.0, float(obj.get("metadata", {}).get("light_power", 0.0) or 0.0)))
    if light_power:
        light_data = bpy.data.lights.new(prefix + "PointLight", type="POINT")
        light_data.energy = light_power
        light_data.color = get_color(obj.get("metadata", {}).get("light_color", obj.get("color")))[:3]
        light_data.shadow_soft_size = 1.1
        light_obj = bpy.data.objects.new(prefix + "PointLight", light_data)
        bpy.context.collection.objects.link(light_obj)
        light_obj.location = (x, y, z + 0.25)
        parent_keep_transform(light_obj, root)
    return root


def key_visibility(obj, start_frame, end_frame, frame_end, visible_from_frame=None):
    objects = [obj, *obj.children_recursive]
    start_frame = max(start_frame, int(visible_from_frame or start_frame))
    hide_frame = frame_end + 1 if end_frame >= frame_end else max(start_frame + 1, end_frame)
    for item in objects:
        if start_frame > 1:
            item.hide_render = True
            item.keyframe_insert(data_path="hide_render", frame=1)
        item.hide_render = False
        item.keyframe_insert(data_path="hide_render", frame=max(1, start_frame))
        item.hide_render = False
        item.keyframe_insert(data_path="hide_render", frame=max(start_frame, end_frame - 1))
        item.hide_render = True
        item.keyframe_insert(data_path="hide_render", frame=hide_frame)


def key_visibility_intervals(obj, intervals, frame_end):
    merged = []
    for start, end in sorted(intervals):
        start = max(1, int(start))
        end = min(frame_end, int(end))
        if end < start:
            continue
        if merged and start <= merged[-1][1] + 1:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    for item in [obj, *obj.children_recursive]:
        item.hide_render = True
        item.keyframe_insert(data_path="hide_render", frame=1)
        for start, end in merged:
            if start > 1:
                item.hide_render = True
                item.keyframe_insert(data_path="hide_render", frame=start - 1)
            item.hide_render = False
            item.keyframe_insert(data_path="hide_render", frame=start)
            if end < frame_end:
                item.hide_render = True
                item.keyframe_insert(data_path="hide_render", frame=end + 1)


def frame_at(seconds, fps):
    return max(1, round(float(seconds) * fps) + 1)


def key_value(obj, prop, value, frame):
    if prop == "visible":
        obj.hide_render = not bool(value)
        obj.keyframe_insert(data_path="hide_render", frame=frame)
    elif prop == "location":
        obj.location = value
        obj.keyframe_insert(data_path="location", frame=frame)
    elif prop == "rotation":
        obj.rotation_mode = "XYZ"
        obj.rotation_euler = value
        obj.keyframe_insert(data_path="rotation_euler", frame=frame)
    elif prop == "scale":
        obj.scale = value
        obj.keyframe_insert(data_path="scale", frame=frame)


def action_character(armature, action, start, duration, fps, params):
    start_frame = frame_at(start, fps)
    end_frame = frame_at(start + duration, fps)
    bones = armature.pose.bones
    if action in {"walk", "run"}:
        speed = 2.8 if action == "run" else 1.6
        amplitude = 0.72 if action == "run" else 0.44
        distance = float(params.get("distance", 2.2 if action == "run" else 1.4))
        origin = armature.location.copy()
        if start_frame > 1:
            # Preserve the pre-action pose instead of extrapolating the first walk rotation backward.
            armature.keyframe_insert(data_path="location", frame=start_frame - 1)
            armature.keyframe_insert(data_path="rotation_euler", frame=start_frame - 1)
        destination = params.get("destination")
        try:
            destination = Vector(tuple(float(value) for value in destination)) if destination is not None and len(destination) == 3 else Vector((origin.x, origin.y + distance, origin.z))
        except (TypeError, ValueError):
            destination = Vector((origin.x, origin.y + distance, origin.z))
        steps = max(2, math.ceil(duration * speed * 2))
        for index in range(steps + 1):
            t = index / steps
            frame = round(start_frame + (end_frame - start_frame) * t)
            phase = t * math.pi * 2 * max(1.0, duration * speed / 2)
            position = origin.lerp(destination, t)
            armature.location = (position.x, position.y, position.z + abs(math.sin(phase * 2)) * (0.045 if action == "run" else 0.018))
            armature.keyframe_insert(data_path="location", frame=frame)
            travel_x, travel_y = destination.x - origin.x, destination.y - origin.y
            if abs(travel_x) + abs(travel_y) > 0.001:
                armature.rotation_euler.z = math.atan2(travel_x, -travel_y)
                armature.keyframe_insert(data_path="rotation_euler", frame=frame)
            for side, sign in (("L", 1), ("R", -1)):
                leg = bones.get(f"leg.{side}")
                arm = bones.get(f"arm.{side}")
                if leg:
                    leg.rotation_mode = "XYZ"
                    leg.rotation_euler[0] = math.sin(phase) * amplitude * sign
                    leg.keyframe_insert(data_path="rotation_euler", frame=frame)
                if arm:
                    arm.rotation_mode = "XYZ"
                    arm.rotation_euler[0] = -math.sin(phase) * amplitude * 0.85 * sign
                    arm.keyframe_insert(data_path="rotation_euler", frame=frame)
    elif action == "idle":
        for name in ("spine", "head"):
            bone = bones.get(name)
            if bone:
                bone.rotation_mode = "XYZ"
                bone.rotation_euler[0] = 0
                bone.keyframe_insert(data_path="rotation_euler", frame=start_frame)
                bone.keyframe_insert(data_path="rotation_euler", frame=end_frame)
    elif action == "blink":
        blink_start = start_frame + max(1, round((end_frame - start_frame) * .35))
        blink_end = min(end_frame, blink_start + max(1, round(fps * .08)))
        for name in ("eye.L", "eye.R"):
            eye = bones.get(name)
            if eye:
                eye.scale = (1, 1, 1)
                eye.keyframe_insert(data_path="scale", frame=start_frame)
                eye.scale = (1, 1, .08)
                eye.keyframe_insert(data_path="scale", frame=blink_start)
                eye.keyframe_insert(data_path="scale", frame=blink_end)
                eye.scale = (1, 1, 1)
                eye.keyframe_insert(data_path="scale", frame=end_frame)
    elif action in {"surprised_reaction", "frightened_reaction", "disappointed_reaction", "confused_reaction"}:
        frightened = action == "frightened_reaction"
        surprised = action == "surprised_reaction"
        confused = action == "confused_reaction"
        arm_angle = 0.78 if frightened else 0.45
        for side in ("L", "R"):
            arm = bones.get(f"arm.{side}")
            if arm and (frightened or surprised):
                arm.rotation_mode = "XYZ"
                arm.rotation_euler[1] = 0
                arm.keyframe_insert(data_path="rotation_euler", frame=start_frame)
                arm.rotation_euler[1] = arm_angle * (1 if side == "L" else -1)
                arm.keyframe_insert(data_path="rotation_euler", frame=round(start_frame + (end_frame - start_frame) * 0.22))
                arm.keyframe_insert(data_path="rotation_euler", frame=end_frame)
        head = bones.get("head")
        if head:
            head.rotation_mode = "XYZ"
            head.rotation_euler[0] = 0
            head.rotation_euler[2] = 0
            head.keyframe_insert(data_path="rotation_euler", frame=start_frame)
            head.rotation_euler[0] = 0.16 if action == "disappointed_reaction" else (-0.18 if frightened or surprised else 0)
            head.rotation_euler[2] = 0.30 if confused else 0
            head.keyframe_insert(data_path="rotation_euler", frame=round(start_frame + (end_frame - start_frame) * 0.22))
            head.keyframe_insert(data_path="rotation_euler", frame=end_frame)
        jaw = bones.get("jaw")
        if jaw:
            jaw.scale = (1, 1, 1)
            jaw.keyframe_insert(data_path="scale", frame=start_frame)
            jaw.scale = (1, 1, 2.1 if surprised or frightened else (0.65 if action == "disappointed_reaction" else 1.0))
            jaw.keyframe_insert(data_path="scale", frame=round(start_frame + (end_frame - start_frame) * 0.22))
            jaw.keyframe_insert(data_path="scale", frame=end_frame)
        brow = bones.get("brow.L")
        if brow:
            brow.rotation_mode = "XYZ"
            brow.rotation_euler[1] = 0
            brow.keyframe_insert(data_path="rotation_euler", frame=start_frame)
            brow.rotation_euler[1] = 0.38 if confused else (-0.24 if frightened else 0)
            brow.keyframe_insert(data_path="rotation_euler", frame=round(start_frame + (end_frame - start_frame) * 0.22))
            brow.keyframe_insert(data_path="rotation_euler", frame=end_frame)
    elif action == "turn":
        armature.keyframe_insert(data_path="rotation_euler", frame=start_frame)
        armature.rotation_euler.z = math.radians(float(params.get("angle_degrees", 180)))
        armature.keyframe_insert(data_path="rotation_euler", frame=end_frame)
    elif action == "jump":
        base_z = armature.location.z
        armature.location.z = base_z + float(params.get("height", 0.65))
        armature.keyframe_insert(data_path="location", frame=(start_frame + end_frame) // 2)
        armature.location.z = base_z
        armature.keyframe_insert(data_path="location", frame=end_frame)
    elif action == "look_around":
        head = bones.get("head")
        if head:
            head.rotation_mode = "XYZ"
            head.rotation_euler[2] = 0.55
            head.keyframe_insert(data_path="rotation_euler", frame=start_frame)
            head.rotation_euler[2] = -0.55
            head.keyframe_insert(data_path="rotation_euler", frame=(start_frame + end_frame) // 2)
            head.rotation_euler[2] = 0
            head.keyframe_insert(data_path="rotation_euler", frame=end_frame)
    elif action == "attack":
        arm = bones.get("arm.R")
        forearm = bones.get("forearm.R")
        if arm:
            arm.rotation_mode = "XYZ"
            arm.rotation_euler[0] = -.25
            arm.keyframe_insert(data_path="rotation_euler", frame=start_frame)
            arm.rotation_euler[0] = -1.45 * float(params.get("intensity", 1.0))
            arm.keyframe_insert(data_path="rotation_euler", frame=(start_frame + end_frame) // 2)
            arm.rotation_euler[0] = -.15
            arm.keyframe_insert(data_path="rotation_euler", frame=end_frame)
        if forearm:
            forearm.rotation_mode = "XYZ"
            forearm.rotation_euler[0] = -.45
            forearm.keyframe_insert(data_path="rotation_euler", frame=start_frame)
            forearm.rotation_euler[0] = -.05
            forearm.keyframe_insert(data_path="rotation_euler", frame=end_frame)
    elif action == "recoil":
        origin = armature.location.copy()
        armature.keyframe_insert(data_path="location", frame=start_frame)
        destination = params.get("destination")
        try:
            final_location = Vector(tuple(float(value) for value in destination)) if destination is not None and len(destination) == 3 else origin + Vector((0, -float(params.get("distance", .7)), 0))
        except (TypeError, ValueError):
            final_location = origin + Vector((0, -float(params.get("distance", .7)), 0))
        midpoint = origin.lerp(final_location, .55)
        midpoint.z += .12 * max(.1, min(2.0, float(params.get("intensity", 1.0))))
        armature.location = midpoint
        armature.keyframe_insert(data_path="location", frame=(start_frame + end_frame) // 2)
        armature.location = final_location
        armature.keyframe_insert(data_path="location", frame=end_frame)
        spine = bones.get("spine")
        if spine:
            spine.rotation_mode = "XYZ"
            spine.rotation_euler[0] = -.28
            spine.keyframe_insert(data_path="rotation_euler", frame=(start_frame + end_frame) // 2)
            spine.rotation_euler[0] = 0
            spine.keyframe_insert(data_path="rotation_euler", frame=end_frame)
    elif action == "stumble":
        origin = armature.location.copy()
        intensity = max(.1, min(2.0, float(params.get("intensity", 1.0))))
        armature.keyframe_insert(data_path="location", frame=start_frame)
        armature.location = origin + Vector((.32 * intensity, -.28 * intensity, .12 * intensity))
        armature.keyframe_insert(data_path="location", frame=(start_frame + end_frame) // 2)
        armature.location = origin + Vector((.12 * intensity, -.12 * intensity, 0))
        armature.keyframe_insert(data_path="location", frame=end_frame)
        spine = bones.get("spine")
        if spine:
            spine.rotation_mode = "XYZ"
            spine.rotation_euler[0] = .48 * intensity
            spine.keyframe_insert(data_path="rotation_euler", frame=(start_frame + end_frame) // 2)
            spine.rotation_euler[0] = .18
            spine.keyframe_insert(data_path="rotation_euler", frame=end_frame)
        for side in ("L", "R"):
            arm = bones.get("arm." + side)
            if arm:
                arm.rotation_mode = "XYZ"
                arm.rotation_euler[1] = .7 if side == "L" else -.7
                arm.keyframe_insert(data_path="rotation_euler", frame=(start_frame + end_frame) // 2)
    elif action in {"fall", "defeat"}:
        intensity = max(.2, min(1.5, float(params.get("intensity", 1.0))))
        base_location = armature.location.copy()
        armature.keyframe_insert(data_path="location", frame=start_frame)
        armature.keyframe_insert(data_path="rotation_euler", frame=start_frame)
        armature.location.z = base_location.z + float(params.get("height", .9)) * .55
        armature.rotation_euler.x += math.radians(78.0 * intensity)
        armature.rotation_euler.y += math.radians(float(params.get("side_degrees", 0.0)))
        armature.keyframe_insert(data_path="location", frame=max(start_frame + 1, (start_frame + end_frame) // 2))
        armature.keyframe_insert(data_path="rotation_euler", frame=max(start_frame + 1, (start_frame + end_frame) // 2))
        armature.location.z = float(params.get("ground_z", max(0.0, base_location.z + .18)))
        armature.rotation_euler.x = math.radians(88.0 * intensity)
        armature.keyframe_insert(data_path="location", frame=end_frame)
        armature.keyframe_insert(data_path="rotation_euler", frame=end_frame)
        for name in ("arm.L", "arm.R"):
            arm = bones.get(name)
            if arm:
                arm.rotation_mode = "XYZ"
                arm.rotation_euler[0] = -.25
                arm.keyframe_insert(data_path="rotation_euler", frame=start_frame)
                arm.rotation_euler[0] = .65 if name.endswith("L") else -.65
                arm.keyframe_insert(data_path="rotation_euler", frame=end_frame)
    elif action == "celebration":
        for side, sign in (("L", 1), ("R", -1)):
            arm = bones.get("arm." + side)
            if arm:
                arm.rotation_mode = "XYZ"
                arm.rotation_euler[1] = 0
                arm.keyframe_insert(data_path="rotation_euler", frame=start_frame)
                arm.rotation_euler[1] = sign * 1.25
                arm.keyframe_insert(data_path="rotation_euler", frame=(start_frame + end_frame) // 2)
                arm.keyframe_insert(data_path="rotation_euler", frame=end_frame)
        base_z = armature.location.z
        armature.keyframe_insert(data_path="location", frame=start_frame)
        armature.location.z = base_z + float(params.get("jump_height", .3))
        armature.keyframe_insert(data_path="location", frame=(start_frame + end_frame) // 2)
        armature.location.z = base_z
        armature.keyframe_insert(data_path="location", frame=end_frame)
    elif action == "interact":
        for side, sign in (("L", 1), ("R", -1)):
            arm = bones.get("arm." + side)
            if arm:
                arm.rotation_mode = "XYZ"
                arm.rotation_euler[1] = sign * .85
                arm.keyframe_insert(data_path="rotation_euler", frame=start_frame)
                arm.rotation_euler[1] = sign * .3
                arm.keyframe_insert(data_path="rotation_euler", frame=end_frame)
        head = bones.get("head")
        if head:
            head.rotation_mode = "XYZ"
            head.rotation_euler[0] = -.12
            head.keyframe_insert(data_path="rotation_euler", frame=start_frame)
            head.rotation_euler[0] = 0
            head.keyframe_insert(data_path="rotation_euler", frame=end_frame)


def action_object(target, action, start, duration, fps, params):
    start_frame = frame_at(start, fps)
    end_frame = frame_at(start + duration, fps)
    if action == "open_door":
        target.rotation_mode = "XYZ"
        target.rotation_euler.z = 0
        target.keyframe_insert(data_path="rotation_euler", frame=start_frame)
        target.rotation_euler.z = math.radians(float(params.get("degrees", -88)))
        target.keyframe_insert(data_path="rotation_euler", frame=end_frame)
    elif action == "jump":
        z = target.location.z
        target.location.z = z + float(params.get("height", 0.5))
        target.keyframe_insert(data_path="location", frame=(start_frame + end_frame) // 2)
        target.location.z = z
        target.keyframe_insert(data_path="location", frame=end_frame)
    elif action == "blink":
        base_scale = target.scale.copy()
        target.scale = base_scale
        target.keyframe_insert(data_path="scale", frame=start_frame)
        target.scale.z = max(0.04, base_scale.z * 0.05)
        target.keyframe_insert(data_path="scale", frame=(start_frame + end_frame) // 2)
        target.scale = base_scale
        target.keyframe_insert(data_path="scale", frame=end_frame)
    elif action == "activate_trap":
        origin = target.location.copy()
        depth = max(0.0, min(0.35, float(params.get("press_depth", 0.12))))
        contact_frame = max(start_frame + 1, min(end_frame - 1, start_frame + max(1, (end_frame - start_frame) // 3)))
        target.location = origin
        target.keyframe_insert(data_path="location", frame=start_frame)
        target.location.z = origin.z - depth
        target.keyframe_insert(data_path="location", frame=contact_frame)
        target.keyframe_insert(data_path="location", frame=end_frame)
    elif action in {"surprised_reaction", "frightened_reaction"}:
        target.scale = (1, 1, 0.05)
        target.keyframe_insert(data_path="scale", frame=start_frame)
        target.scale = (1, 1, 1)
        target.keyframe_insert(data_path="scale", frame=min(end_frame, start_frame + max(1, round(0.15 * fps))))


def setup_camera(camera_data):
    data = bpy.data.cameras.new("RayVidz Production Camera")
    camera = bpy.data.objects.new("RayVidz Production Camera", data)
    bpy.context.collection.objects.link(camera)
    camera.data.lens = float(camera_data.get("lens_mm", 50.0))
    camera.location = camera_data.get("location", (7.0, -11.0, 6.0))
    target = Vector(camera_data.get("target", (0.0, 0.0, 1.0)))
    direction = target - camera.location
    camera.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
    bpy.context.scene.camera = camera
    return camera


def add_lighting():
    world = bpy.context.scene.world
    world.color = (0.18, 0.18, 0.18)
    for name, loc, power, size, color in [
        ("Key", (2, -4, 7), 280, 5, (1.0, 0.84, 0.67)),
        ("Fill", (-4, -1, 4), 170, 4, (0.55, 0.74, 1.0)),
        ("Rim", (1, 5, 5), 310, 3, (0.45, 0.74, 1.0)),
    ]:
        data = bpy.data.lights.new(name=name, type="AREA")
        data.energy = power
        data.shape = "DISK"
        data.size = size
        data.color = color
        obj = bpy.data.objects.new(name, data)
        bpy.context.collection.objects.link(obj)
        obj.location = loc
        obj.rotation_euler = (math.radians(24), 0, math.radians(20))


def main():
    args = parse_args()
    manifest = json.loads(Path(args.manifest).read_text(encoding="utf-8"))
    image_paths = {}
    if args.asset_paths:
        try:
            raw_image_paths = json.loads(Path(args.asset_paths).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise RuntimeError(f"Image asset path map could not be read: {exc}") from exc
        if not isinstance(raw_image_paths, dict):
            raise RuntimeError("Image asset path map must be an object")
        for asset_id, raw_path in raw_image_paths.items():
            path = Path(str(raw_path)).resolve()
            if not path.is_file():
                raise RuntimeError(f"Image asset {asset_id!r} is missing from this render worker")
            image_paths[str(asset_id)] = str(path)
    fps = int(manifest["output"]["fps"])
    width = int(manifest["output"]["width"])
    height = int(manifest["output"]["height"])
    duration = max(float(scene["start"]) + float(scene["duration"]) for scene in manifest["scenes"])
    frame_end = max(1, round(duration * fps))
    if args.frame_limit is not None:
        if not 1 <= args.frame_limit <= frame_end:
            raise ValueError("Render frame limit must fit within the manifest timeline")
        frame_end = args.frame_limit
    scene = bpy.context.scene
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj, do_unlink=True)
    scene.render.engine = "BLENDER_EEVEE_NEXT" if "BLENDER_EEVEE_NEXT" in {item.identifier for item in bpy.types.RenderSettings.bl_rna.properties["engine"].enum_items} else "BLENDER_EEVEE"
    scene.render.resolution_x = width
    scene.render.resolution_y = height
    scene.render.resolution_percentage = 100
    scene.render.fps = fps
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA"
    scene.render.film_transparent = False
    scene.render.image_settings.color_depth = "8"
    scene.render.filepath = str(Path(args.frames) / "frame_")
    scene.frame_start = 1
    scene.frame_end = frame_end
    scene.render.use_file_extension = True
    transforms = {item.identifier for item in scene.view_settings.bl_rna.properties["view_transform"].enum_items}
    scene.view_settings.view_transform = "AgX" if "AgX" in transforms else "Standard"
    looks = {item.identifier for item in scene.view_settings.bl_rna.properties["look"].enum_items}
    if "Medium High Contrast" in looks:
        scene.view_settings.look = "Medium High Contrast"
    scene.display.shading.light = "STUDIO"
    scene.render.resolution_percentage = 100
    scene.render.threads_mode = "FIXED"
    scene.render.threads = max(1, min(8, os.cpu_count() or 4))
    eevee_settings = getattr(scene, "eevee", None)
    if eevee_settings:
        sample_count = 8 if args.profile in {"low_vram", "cpu_only"} else 32
        for setting_name in ("taa_render_samples", "taa_samples"):
            if hasattr(eevee_settings, setting_name):
                setattr(eevee_settings, setting_name, sample_count)
                break

    character_objects = {}
    for character in manifest.get("characters", []):
        if character.get("model_type") != "blocky_humanoid":
            raise RuntimeError(f"Blender worker does not support character model type {character.get('model_type')!r}")
        character_objects[character["id"]] = make_blocky_character(character, "character__" + character["id"])

    environment_objects = {}
    for production_scene in manifest["scenes"]:
        scene_prefix = production_scene["id"] + "__"
        for asset in production_scene.get("environment", []):
            environment_objects[(production_scene["id"], asset["id"])] = make_prop(asset, scene_prefix + asset["id"], image_paths)
            root = environment_objects[(production_scene["id"], asset["id"])]
            start = frame_at(production_scene["start"], fps)
            end = min(frame_end, frame_at(float(production_scene["start"]) + float(production_scene["duration"]), fps))
            reveal_at = asset.get("metadata", {}).get("reveal_at")
            visible_from = frame_at(reveal_at, fps) if isinstance(reveal_at, (int, float)) and not isinstance(reveal_at, bool) else start
            key_visibility(root, start, end, frame_end, visible_from)

    character_intervals = {character_id: [] for character_id in character_objects}
    for production_scene in manifest["scenes"]:
        for shot in production_scene["shots"]:
            start = frame_at(shot["start"], fps)
            end = min(frame_end, frame_at(float(shot["start"]) + float(shot["duration"]), fps))
            for character_id in shot.get("character_ids", []):
                if character_id in character_intervals:
                    character_intervals[character_id].append((start, end))
    for character_id, intervals in character_intervals.items():
        key_visibility_intervals(character_objects[character_id], intervals, frame_end)

    camera = setup_camera(manifest["scenes"][0]["shots"][0].get("camera", {}))
    add_lighting()
    framing_samples = {}
    for production_scene in manifest["scenes"]:
        for shot in production_scene["shots"]:
            start_frame = frame_at(shot["start"], fps)
            end_frame = frame_at(float(shot["start"]) + float(shot["duration"]), fps)
            for stage in shot.get("character_staging", []):
                armature = character_objects.get(stage.get("character_id"))
                if not armature:
                    continue
                armature.location = tuple(float(value) for value in stage.get("location", armature.location[:]))
                armature.rotation_euler = tuple(math.radians(float(value)) for value in stage.get("rotation", (0, 0, 0)))
                armature.scale = tuple(float(value) for value in stage.get("scale", (1, 1, 1)))
                armature.keyframe_insert(data_path="location", frame=start_frame)
                armature.keyframe_insert(data_path="rotation_euler", frame=start_frame)
                armature.keyframe_insert(data_path="scale", frame=start_frame)
            movements = {}
            for instruction in shot.get("animation", []):
                destination = instruction.get("parameters", {}).get("destination")
                if instruction.get("action") in {"walk", "run", "recoil"} and isinstance(destination, (list, tuple)) and len(destination) == 3:
                    movements[instruction["target_id"]] = {
                        "destination": [float(value) for value in destination],
                        "end_frame": frame_at(float(instruction["start"]) + float(instruction["duration"]), fps),
                    }
            sample_frames = sorted({max(start_frame, min(end_frame, round(start_frame + (end_frame - start_frame) * fraction))) for fraction in (.18, .5, .82, .98)})
            for sample_frame in sample_frames:
                framing_samples[sample_frame] = {"shot_id": shot["id"], "character_ids": list(shot.get("character_ids", [])), "movements": movements}
            camera_data = shot.get("camera", {})
            camera_start = Vector(camera_data.get("location", camera.location[:]))
            camera_target = Vector(camera_data.get("target", (0, 0, 1)))
            camera.location = camera_start
            camera.data.lens = float(camera_data.get("focal_length") or camera_data.get("lens_mm", camera.data.lens))
            camera.rotation_euler = (camera_target - camera.location).to_track_quat("-Z", "Y").to_euler()
            camera.keyframe_insert(data_path="location", frame=start_frame)
            camera.keyframe_insert(data_path="rotation_euler", frame=start_frame)
            camera.data.keyframe_insert(data_path="lens", frame=start_frame)
            camera_end = camera_start.copy()
            camera_end_target = camera_target.copy()
            movement = camera_data.get("movement", "static")
            if movement == "follow":
                focus_id = camera_data.get("focus_character_id") or next(iter(shot.get("character_ids", [])), None)
                focus = character_objects.get(focus_id) if focus_id else None
                if focus:
                    focus_position = focus.location.copy()
                    for instruction in shot.get("animation", []):
                        if instruction.get("target_id") == focus_id and instruction.get("action") in {"walk", "run"}:
                            destination = instruction.get("parameters", {}).get("destination")
                            if isinstance(destination, (tuple, list)) and len(destination) == 3:
                                focus_position = Vector(tuple(float(value) for value in destination))
                    camera_end = focus_position + (camera_start - camera_target)
                    camera_end_target = focus_position + Vector(camera_data.get("follow_target_offset", (0, 0, 1.35)))
            elif movement == "dolly":
                direction = camera_target - camera_start
                if direction.length > 0:
                    camera_end = camera_start + direction.normalized() * min(4.0, float(camera_data.get("movement_amount", 1.0)))
            elif movement == "tilt":
                camera_end_target.z += min(5.0, max(-5.0, float(camera_data.get("movement_amount", 1.0))))
            camera.location = camera_end
            camera.rotation_euler = (camera_end_target - camera.location).to_track_quat("-Z", "Y").to_euler()
            camera.keyframe_insert(data_path="location", frame=end_frame)
            camera.keyframe_insert(data_path="rotation_euler", frame=end_frame)
            if movement == "zoom":
                camera.data.lens = min(250.0, camera.data.lens * (1.0 + min(1.0, float(camera_data.get("movement_amount", 0.15)))))
            camera.data.keyframe_insert(data_path="lens", frame=end_frame)
            for character_id in shot.get("character_ids", []):
                armature = character_objects[character_id]
                for instruction in shot.get("animation", []):
                    if instruction["target_id"] == character_id:
                        action_character(armature, instruction["action"], instruction["start"], instruction["duration"], fps, instruction.get("parameters", {}))
            for instruction in shot.get("animation", []):
                target_id = instruction["target_id"]
                internal_id = target_id
                if target_id in {asset["id"] for asset in production_scene.get("environment", [])}:
                    asset_spec = next(asset for asset in production_scene["environment"] if asset["id"] == target_id)
                    if asset_spec["kind"] == "door" and instruction["action"] == "open_door":
                        internal_id = target_id + "_leaf"
                    elif asset_spec["kind"] == "treasure_chest" and instruction["action"] == "open_door":
                        internal_id = target_id + "_lid"
                    elif asset_spec["kind"] == "chicken" and instruction["action"] in {"jump", "idle"}:
                        internal_id = target_id + "_body"
                target_obj = bpy.data.objects.get(production_scene["id"] + "__" + internal_id)
                if target_obj and instruction["target_id"] not in character_objects:
                    action_object(target_obj, instruction["action"], instruction["start"], instruction["duration"], fps, instruction.get("parameters", {}))
            for keyframe in shot.get("keyframes", []):
                target_id = keyframe["target_id"]
                if target_id in character_objects:
                    target_obj = character_objects[target_id]
                else:
                    internal_id = target_id
                    for asset in production_scene.get("environment", []):
                        if asset["kind"] == "door" and target_id == asset["id"] + "_leaf":
                            internal_id = target_id
                    target_obj = bpy.data.objects.get(production_scene["id"] + "__" + internal_id)
                if target_obj:
                    value = keyframe["value"]
                    if keyframe["property"] in {"location", "rotation", "scale"}:
                        value = tuple(float(component) for component in value)
                        if keyframe["property"] == "rotation":
                            value = tuple(math.radians(component) for component in value)
                    key_value(target_obj, keyframe["property"], value, frame_at(keyframe["time"], fps))

    floor_mat = material("Hallway floor", get_color("#566274"))
    primitive("Studio floor", "plane", (0, 0, -0.03), (30, 30, 1), floor_mat)
    Path(args.frames).mkdir(parents=True, exist_ok=True)
    Path(args.blend_file).parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=str(Path(args.blend_file).resolve()))
    framing_report = {"status": "ok", "samples": [], "issues": []}
    for frame in range(1, frame_end + 1):
        scene.frame_set(frame)
        bpy.context.view_layer.update()
        if frame in framing_samples:
            sample = framing_samples[frame]
            actors = {}
            movement_qc = {}
            for character_id in sample["character_ids"]:
                body = bpy.data.objects.get("character__" + character_id + "Body")
                if body is None:
                    actors[character_id] = {"visible": False, "in_frame": False}
                    continue
                evaluated = body.evaluated_get(bpy.context.evaluated_depsgraph_get())
                corners = [world_to_camera_view(scene, camera, evaluated.matrix_world @ Vector(corner)) for corner in evaluated.bound_box]
                bounds = {
                    "left": min(point.x for point in corners), "right": max(point.x for point in corners),
                    "bottom": min(point.y for point in corners), "top": max(point.y for point in corners),
                }
                in_frame = bounds["right"] > 0 and bounds["left"] < 1 and bounds["top"] > 0 and bounds["bottom"] < 1
                safe_margin = bounds["left"] >= .025 and bounds["right"] <= .975 and bounds["bottom"] >= .025 and bounds["top"] <= .975
                actors[character_id] = {"visible": not body.hide_render, "in_frame": in_frame, "safe_margin": safe_margin, "bounds": bounds}
                if body.hide_render or not in_frame:
                    framing_report["issues"].append({"shot_id": sample["shot_id"], "frame": frame, "character_id": character_id, "issue": "missing_or_out_of_frame"})
                elif not safe_margin:
                    framing_report["issues"].append({"shot_id": sample["shot_id"], "frame": frame, "character_id": character_id, "issue": "tight_frame_margin"})
            for character_id, movement in sample.get("movements", {}).items():
                if frame >= movement["end_frame"] - 1 and character_id in character_objects:
                    actual = character_objects[character_id].location
                    expected = Vector(movement["destination"])
                    error = (actual - expected).length
                    movement_qc[character_id] = {"reached_destination": error <= .5, "destination_error": round(error, 3)}
                    if error > .5:
                        framing_report["issues"].append({"shot_id": sample["shot_id"], "frame": frame, "character_id": character_id, "issue": "movement_incomplete", "destination_error": round(error, 3)})
            framing_report["samples"].append({"shot_id": sample["shot_id"], "frame": frame, "characters": actors, "movement": movement_qc})
        scene.render.filepath = str(Path(args.frames) / f"frame_{frame:06d}.png")
        bpy.ops.render.render(write_still=True)
        if frame == 1 or frame % max(1, fps // 2) == 0 or frame == frame_end:
            pct = round(frame * 100 / frame_end)
            print(f"RAYVIDZ_PROGRESS {pct} Rendering frame {frame}/{frame_end}", flush=True)
    framing_report["status"] = "ok" if not any(item["issue"] in {"missing_or_out_of_frame", "movement_incomplete"} for item in framing_report["issues"]) else "needs_review"
    Path(args.frames, "visual-qc.json").write_text(json.dumps(framing_report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
