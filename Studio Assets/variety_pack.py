"""Reusable rigged townspeople and lightweight 3D scenery for RayVidz.

Run inside Blender. Import this file and call character(), tree(), house(),
or farm() with a world-space origin; each returns the created rig or objects.
"""
import math
import sys
from pathlib import Path
import bpy

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'rblx-animates-kit'/'kit'))
from rbx import cast, motion, core
core.FPS = 30

CHARACTERS = {
    'teen_storyteller': (cast.host, 'happy'),
    'skater_friend': (cast.bestie, 'happy'),
    'teen_friend': (cast.crush, 'happy'),
    'mayor': (cast.mayor, 'smile'),
    'mother': (cast.mom, 'smile'),
    'father': (cast.dad, 'smile'),
    'grandfather': (cast.grandpa, 'smile'),
    'grandmother': (cast.grandma, 'smile'),
}

def character(kind, name, location=(0,0,0), scale=.32, start=0, end=10):
    """Create an independently animatable kit character, without default handheld props."""
    maker, expression = CHARACTERS[kind]
    return maker(start, end, name=name, loc=location, scale=scale,
                 expr=expression, rim=False, live=False, prop=False)

def material(name, color):
    key='VarietyPack '+name
    mat=bpy.data.materials.get(key)
    if mat is None:
        mat=bpy.data.materials.new(key);mat.diffuse_color=(*color,1);mat.use_nodes=True
        mat.node_tree.nodes.get('Principled BSDF').inputs['Base Color'].default_value=(*color,1)
    return mat

def box(name, loc, size, mat, bevel=.04):
    bpy.ops.mesh.primitive_cube_add(size=1, location=loc);o=bpy.context.object;o.name=name;o.dimensions=size
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True);o.data.materials.append(mat)
    if bevel:
        mod=o.modifiers.new('soft corners','BEVEL');mod.width=bevel;mod.segments=2
        o.modifiers.new('normals','WEIGHTED_NORMAL')
    return o

def sphere(name, loc, scale, mat):
    bpy.ops.mesh.primitive_uv_sphere_add(segments=16, ring_count=8, location=loc)
    o=bpy.context.object;o.name=name;o.scale=scale;o.data.materials.append(mat);return o

def tree(kind, origin=(0,0,0), scale=1):
    """Three silhouettes: leafy, apple, and conifer; returns all objects."""
    if kind not in ('leafy','apple','conifer'):raise ValueError(kind)
    x,y,z=origin;s=scale;created=[]
    trunk=material('bark',(.31,.15,.065));green=material('foliage',(.10,.43,.16));dark=material('conifer',(.035,.28,.16));red=material('apple',(.85,.035,.025))
    created.append(box(kind+' tree trunk',(x,y,z+.75*s),(.34*s,.34*s,1.5*s),trunk))
    if kind=='conifer':
        for h,r in [(1.4,.92),(2.0,.7),(2.55,.47)]:
            bpy.ops.mesh.primitive_cone_add(vertices=9, radius1=r*s, depth=1.25*s, location=(x,y,z+h*s));o=bpy.context.object;o.name='conifer crown';o.data.materials.append(dark);created.append(o)
    else:
        for dx,dy,dz,r in [(0,0,2.0,.75),(-.48,0,1.85,.55),(.48,.03,1.9,.55),(0,.04,2.42,.56)]:created.append(sphere(kind+' crown',(x+dx*s,y+dy*s,z+dz*s),(r*s,r*.75*s,r*s),green))
        if kind=='apple':
            for dx,dy,dz in [(-.5,-.4,1.9),(.45,-.38,2.05),(.02,-.52,2.42),(.55,-.22,1.65)]:created.append(sphere('apple',(x+dx*s,y+dy*s,z+dz*s),(.12*s,.12*s,.12*s),red))
    return created

def house(kind, origin=(0,0,0), scale=1):
    """Cottage, shop and barn facades with real depth, doors and windows."""
    if kind not in ('cottage','shop','barn'):raise ValueError(kind)
    x,y,z=origin;s=scale;created=[]
    colors={'cottage':(.36,.66,.79),'shop':(.96,.73,.28),'barn':(.68,.12,.10)}
    wall=material(kind+' wall',colors[kind]);roof=material('roof red',(.47,.10,.08));trim=material('cream trim',(.94,.89,.73));glass=material('sky glass',(.32,.76,.88));wood=material('door',(.30,.13,.075))
    height=2.85 if kind=='barn' else 2.3
    width=3.25 if kind=='shop' else 2.8
    created.append(box(kind+' walls',(x,y,z+height*.5*s),(width*s,1.6*s,height*s),wall))
    if kind=='shop':
        created.append(box('shop flat roof',(x,y,z+2.35*s),(3.55*s,1.9*s,.2*s),roof))
    else:
        for sign in (-1,1):
            o=box(kind+' roof',(x+sign*.72*s,y,z+(height+.18)*s),(1.7*s,1.9*s,.16*s),roof);o.rotation_euler[1]=sign*math.radians(29);created.append(o)
    if kind=='barn':
        created.append(box('barn loft door',(x,y-.83*s,z+2.25*s),(.7*s,.08*s,.55*s),wood))
    created.append(box(kind+' door',(x,y-.82*s,z+.72*s),(.65*s,.08*s,1.44*s),wood))
    for dx in (-.88,.88):
        created.append(box(kind+' window frame',(x+dx*s,y-.84*s,z+1.38*s),(.64*s,.09*s,.64*s),trim))
        created.append(box(kind+' window glass',(x+dx*s,y-.90*s,z+1.38*s),(.49*s,.04*s,.49*s),glass))
    if kind=='shop':
        created.append(box('shop sign',(x,y-.89*s,z+2.05*s),(1.2*s,.12*s,.3*s),trim))
        for i in range(5):created.append(box('awning stripe',(x+(i-2)*.29*s,y-1.03*s,z+1.82*s),(.28*s,.5*s,.08*s),roof if i%2==0 else trim))
    if kind=='barn':
        for sign in (-1,1):
            o=box('barn door brace',(x,y-.88*s,z+.74*s),(.08*s,.06*s,1.35*s),trim);o.rotation_euler[1]=sign*.43;created.append(o)
    return created

def farm(origin=(0,0,0), scale=1):
    """A small crop plot and fence, suitable for combining with the barn."""
    x,y,z=origin;s=scale;created=[]
    soil=material('soil',(.32,.16,.075));plant=material('crop green',(.15,.55,.12));carrot=material('carrot',(.95,.30,.03));fence=material('fence',(.79,.64,.41))
    created.append(box('farm soil',(x,y,z+.05*s),(3.6*s,2.5*s,.1*s),soil))
    for dx in (-1.2,-.4,.4,1.2):
        for dy in (-.8,0,.8):
            created.append(sphere('crop',(x+dx*s,y+dy*s,z+.16*s),(.12*s,.12*s,.16*s),carrot))
            created.append(sphere('crop leaves',(x+dx*s,y+dy*s,z+.31*s),(.12*s,.12*s,.14*s),plant))
    for dx in (-1.8,-.6,.6,1.8):created.append(box('fence post',(x+dx*s,y+1.5*s,z+.45*s),(.12*s,.12*s,.9*s),fence))
    for dz in (.35,.7):created.append(box('fence rail',(x,y+1.5*s,z+dz*s),(3.7*s,.1*s,.1*s),fence))
    return created
