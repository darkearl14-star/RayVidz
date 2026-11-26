"""Reusable monster, school facade, and superhero equipment for story videos."""
import bpy, math
from mathutils import Vector
import variety_pack as p

def empty(name, parent=None, location=(0,0,0)):
    obj=bpy.data.objects.new(name,None);bpy.context.scene.collection.objects.link(obj)
    obj.parent=parent;obj.location=location;return obj

def local_box(name,parent,location,size,mat):
    obj=p.box(name,(0,0,0),size,mat);obj.parent=parent;obj.location=location;return obj

def local_ball(name,parent,location,size,mat):
    obj=p.sphere(name,(0,0,0),size,mat);obj.parent=parent;obj.location=location;return obj

def monster(name='Shadow monster',location=(0,0,0),scale=1):
    """A blocky fantasy villain with articulated arms, jaw and animated eyes."""
    purple=p.material('monster dark violet',(.105,.035,.20));violet=p.material('monster violet armor',(.27,.075,.40))
    pink=p.material('monster hot pink',(.98,.05,.25));ivory=p.material('monster ivory teeth',(.94,.85,.65));black=p.material('monster mouth',(.025,.006,.04))
    bsdf=pink.node_tree.nodes.get('Principled BSDF');bsdf.inputs['Emission Color'].default_value=(1,.03,.12,1);bsdf.inputs['Emission Strength'].default_value=1.5
    root=empty(name,location=location);root.scale=(scale,)*3
    local_box(name+' torso',root,(0,0,1.55),(1.35,.72,1.5),purple)
    local_box(name+' chest plate',root,(0,-.4,1.65),(1.0,.1,.8),violet)
    local_box(name+' head',root,(0,0,2.65),(1.3,.8,1.0),violet)
    local_box(name+' mouth',root,(0,-.415,2.42),(.98,.06,.35),black)
    jaw=empty(name+' jaw',root,(0,0,2.35));local_box(name+' lower jaw',jaw,(0,-.38,0),(.9,.22,.18),purple)
    for x in (-.36,-.18,0,.18,.36):
        bpy.ops.mesh.primitive_cone_add(vertices=4,radius1=.085,depth=.22)
        tooth=bpy.context.object;tooth.name=name+' pointed fang';tooth.parent=root;tooth.location=(x,-.47,2.46);tooth.rotation_euler.x=math.pi;tooth.data.materials.append(ivory)
    for x in (-.35,.35):
        local_box(name+' glowing eye',root,(x,-.43,2.76),(.31,.08,.16),pink)
        brow=local_box(name+' heavy brow',root,(x,-.47,2.91),(.43,.09,.12),purple);brow.rotation_euler.y=math.copysign(.25,-x)
    for x in (-.48,.48):
        bpy.ops.mesh.primitive_cone_add(vertices=5,radius1=.18,depth=.62)
        o=bpy.context.object;o.name=name+' horn';o.parent=root;o.location=(x,0,3.37);o.rotation_euler.y=math.copysign(.32,x);o.data.materials.append(ivory)
    arms=[]
    for sign in (-1,1):
        arm=empty(name+(' left arm' if sign<0 else ' right arm'),root,(sign*.85,0,2.0));arms.append(arm)
        local_box(name+' upper arm',arm,(sign*.24,0,-.28),(.52,.62,.9),purple)
        local_box(name+' claw fist',arm,(sign*.25,-.03,-.8),(.62,.65,.4),violet)
        for j in (-1,0,1):
            bpy.ops.mesh.primitive_cone_add(vertices=4,radius1=.09,depth=.35)
            claw=bpy.context.object;claw.name=name+' sharp claw';claw.parent=arm;claw.location=(sign*.25+j*.18,-.38,-1.05);claw.rotation_euler.x=math.pi;claw.data.materials.append(ivory)
        for j in (-1,0,1):
            bpy.ops.mesh.primitive_cone_add(vertices=4,radius1=.16,depth=.45)
            spike=bpy.context.object;spike.name=name+' shoulder spike';spike.parent=arm;spike.location=(sign*.25,j*.2,.1);spike.data.materials.append(ivory)
        leg=local_box(name+' leg',root,(sign*.38,0,.4),(.52,.64,.8),purple)
        local_box(name+' foot',root,(sign*.38,-.18,.1),(.6,.95,.2),violet)
    return {'root':root,'arms':arms,'jaw':jaw}

def school(origin=(0,0,0),scale=1):
    x,y,z=origin;s=scale
    wall=p.material('school lavender',(.40,.46,.81));trim=p.material('school white',(.96,.91,.8));glass=p.material('school windows',(.2,.76,.93));door=p.material('school doors',(.18,.28,.55))
    objs=[p.box('school walls',(x,y,z+1.7*s),(8*s,1.5*s,3.4*s),wall)]
    objs.append(p.box('school roof',(x,y,z+3.55*s),(8.4*s,1.8*s,.3*s),trim))
    objs.append(p.box('school doors',(x,y-.8*s,z+.8*s),(1.3*s,.1*s,1.6*s),door))
    for dx in (-3,-2,2,3):
        for dz in (1.0,2.3):objs.append(p.box('school window',(x+dx*s,y-.8*s,z+dz*s),(.75*s,.08*s,.7*s),glass))
    return objs

def equipment(ch,kind):
    """Attach recognizable equipment to a kit hand; values are hand-local."""
    gold=p.material('hero gold',(.98,.65,.08));blue=p.material('tank blue',(.06,.36,.83));pink=p.material('pencil pink',(.95,.15,.42));wood=p.material('bow wood',(.42,.20,.08));white=p.material('holy sword',(.92,.95,1))
    hand=p.motion.hand(ch,'armL' if kind=='shield' else 'armR')
    if kind=='shield':
        local_box('tank shield',hand,(0,-.3,-.35),(1.7,.25,2.0),blue)
        local_box('tank shield cross',hand,(0,-.47,-.35),(.28,.09,1.55),gold)
        local_box('tank shield crossbar',hand,(0,-.48,-.35),(1.2,.09,.25),gold)
    elif kind in ('sword','pencil_sword'):
        length=4.0 if kind=='pencil_sword' else 2.7
        local_box(kind+' blade',hand,(0,-.1,-.32-length*.5),(.35,.25,length),white if kind=='sword' else gold)
        local_box(kind+' crossguard',hand,(0,-.1,-.32),(.9,.3,.17),gold if kind=='sword' else pink)
        local_box(kind+' handle',hand,(0,-.1,-.04),(.22,.22,.48),pink if kind=='pencil_sword' else gold)
        if kind=='pencil_sword':
            bpy.ops.mesh.primitive_cone_add(vertices=6,radius1=.20,depth=.45)
            point=bpy.context.object;point.name='holy pencil pointed tip';point.parent=hand;point.location=(0,-.1,-.32-length-.20);point.rotation_euler.x=math.pi;point.data.materials.append(white)
            local_box('holy pencil eraser',hand,(0,-.1,.25),(.35,.3,.22),pink)
    elif kind=='bow':
        local_box('archer bow grip',hand,(0,-.15,-.35),(.13,.16,1.8),wood)
        for a in (-1,1):
            o=local_box('archer bow limb',hand,(a*.2,-.15,-.35+a*.85),(.13,.16,.85),wood);o.rotation_euler.y=a*.4
        local_box('archer bow string',hand,(0,-.15,-.35),(.04,.05,2.6),white)
    else:raise ValueError(kind)
