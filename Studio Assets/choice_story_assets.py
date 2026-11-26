"""Reusable blocky props and dragon parts for choice-led RayVidz stories."""
import math
import bpy
import variety_pack as p


def _empty(name, parent=None, location=(0, 0, 0)):
    ob = bpy.data.objects.new(name, None)
    bpy.context.scene.collection.objects.link(ob)
    ob.parent = parent
    ob.location = location
    return ob


def _cube(name, parent, loc, size, mat, bevel=.04):
    ob = p.box(name, (0, 0, 0), size, mat, bevel)
    ob.parent = parent
    ob.location = loc
    return ob


def _ball(name, parent, loc, size, mat):
    ob = p.sphere(name, (0, 0, 0), size, mat)
    ob.parent = parent
    ob.location = loc
    return ob


def dragon(name, location=(0, 0, 0), scale=1, baby=False):
    """Articulated horned dragon; separate from the existing animal and monster assets."""
    root = _empty(name, location=location)
    root.scale = (scale, scale, scale)
    skin = p.material(name+' emerald scales', (.11, .37, .29) if not baby else (.20, .69, .47))
    belly = p.material(name+' golden belly', (.96, .57, .12))
    horn = p.material(name+' cream horns', (.96, .88, .66))
    eye = p.material(name+(' curious eye white' if baby else ' amber eye'),
                     (.97, .96, .83) if baby else (1.0, .67, .06))
    black = p.material(name+' mouth', (.06, .025, .04))
    _cube(name+' body', root, (0, 0, 1.35), (1.85, .95, 1.35), skin, .12)
    _cube(name+' belly', root, (0, -.49, 1.32), (1.04, .11, .91), belly, .08)
    neck = _empty(name+' neck pivot', root, (0, -.03, 1.85))
    _cube(name+' neck', neck, (0, -.55, .2), (.94, .92, .76), skin, .08)
    _cube(name+' head', neck, (0, -1.0, .48), (1.34, .95, .83), skin, .1)
    _cube(name+' muzzle', neck, (0, -1.45, .30), (1.0, .4, .34), belly, .08)
    _cube(name+' mouth', neck, (0, -1.68, .04), (.82, .09, .23), black, .02)
    jaw = _empty(name+' jaw pivot', neck, (0, -1.43, -.02))
    _cube(name+' lower jaw', jaw, (0, -.04, -.14), (.89, .34, .17), skin, .06)
    for sign in (-1,1):
        bpy.ops.mesh.primitive_cone_add(vertices=4,radius1=.045,depth=.17)
        fang=bpy.context.object;fang.name=name+' visible fang';fang.parent=neck
        fang.location=(sign*.27,-1.72,.09);fang.data.materials.append(horn)
    for sign in (-1, 1):
        _cube(name+' eye', neck, (sign*.39, -1.485, .57),
              (.29, .08, .27) if baby else (.22, .08, .2), eye, .05 if baby else .04)
        _cube(name+' eye slit', neck, (sign*.39, -1.535, .57),
              (.085, .025, .17) if baby else (.055, .025, .15), black, .02 if baby else .01)
        bpy.ops.mesh.primitive_cone_add(vertices=5, radius1=.14 if not baby else .08,
                                        depth=.52 if not baby else .3)
        h = bpy.context.object
        h.name = name+' swept horn'
        h.parent = root
        h.location = (sign*.42, -.06, 2.47 if not baby else 2.28)
        h.rotation_euler[1] = sign*.25
        h.data.materials.append(horn)
        _cube(name+' front leg', root, (sign*.58, -.48, .42), (.35, .55, .7), skin, .07)
        _cube(name+' back leg', root, (sign*.62, .48, .42), (.39, .62, .74), skin, .07)
        wing = _empty(name+(' left wing' if sign < 0 else ' right wing'), root,
                      (sign*.78, .22, 1.8))
        _cube(name+' wing bone', wing, (sign*.54, .12, .05), (1.05, .16, .18), belly, .025)
        for j in range(3):
            rib = _cube(name+' wing rib', wing, (sign*(.28 + .33*j), -.12, -.04-.14*j),
                        (.12, .16, .55 + .17*j), skin, .025)
            rib.rotation_euler[1] = sign * math.radians(18 + j*16)
    tail = _empty(name+' tail pivot', root, (0, .62, 1.35))
    for i in range(4):
        _cube(name+' tail segment', tail, (0, .28+i*.25, -.03*i),
              (.68-.12*i, .42, .6-.1*i), skin, .06)
    bpy.ops.mesh.primitive_cone_add(vertices=5, radius1=.25 if not baby else .12, depth=.5)
    spike = bpy.context.object
    spike.name = name+' tail spade'
    spike.parent = tail
    spike.location = (0, 1.26, -.16)
    spike.rotation_euler[0] = math.pi/2
    spike.data.materials.append(belly)
    return {'root': root, 'neck': neck, 'jaw': jaw, 'tail': tail,
            'wings': [o for o in root.children if name+' wing' in o.name]}


def food_cart(name, location=(0, 0, 0), scale=1):
    root = _empty(name, location=location)
    root.scale = (scale, scale, scale)
    wood = p.material(name+' cherry wood', (.55, .16, .11))
    gold = p.material(name+' brass', (.97, .64, .13))
    cream = p.material(name+' canvas', (1.0, .84, .54))
    blue = p.material(name+' blue trim', (.10, .48, .83))
    _cube(name+' counter', root, (0, 0, 1.15), (2.0, 1.2, .25), wood)
    _cube(name+' cart body', root, (0, .08, .72), (1.8, 1.1, .75), wood)
    for x in (-.72, .72):
        bpy.ops.mesh.primitive_cylinder_add(vertices=16, radius=.32, depth=.14)
        wheel = bpy.context.object
        wheel.name = name+' wheel'
        wheel.parent = root
        wheel.location = (x, .48, .34)
        wheel.rotation_euler[0] = math.pi/2
        wheel.data.materials.append(gold)
    for x in (-.76, -.25, .25, .76):
        _cube(name+' striped awning', root, (x, -.08, 2.0), (.46, .9, .12),
              cream if int((x+.76)*10)%2==0 else blue)
    _cube(name+' awning bar', root, (0, -.08, 2.09), (2.15, .11, .12), gold)
    return {'root': root}


def bowl_noodles(name, location, scale=1):
    root = _empty(name, location=location); root.scale=(scale,)*3
    red=p.material(name+' bowl red',(.82,.12,.09)); noodle=p.material(name+' noodles',(.98,.73,.17)); steam=p.material(name+' steam',(.94,.9,.72))
    bpy.ops.mesh.primitive_cylinder_add(vertices=16, radius=.53, depth=.37)
    bowl=bpy.context.object;bowl.name=name+' bowl';bowl.parent=root;bowl.location=(0,0,.2);bowl.data.materials.append(red)
    for i in range(5):
        a=i*math.pi*2/5
        s=p.sphere(name+' noodle curl',(0,0,0),(.22,.12,.06),noodle);s.parent=root;s.location=(math.cos(a)*.18,math.sin(a)*.18,.43)
    for i in (-1,0,1):
        st=p.sphere(name+' steam puff',(0,0,0),(.055,.055,.3),steam);st.parent=root;st.location=(i*.17,0,.78)
    return root


def burger(name, location, scale=1):
    root = _empty(name, location=location); root.scale=(scale,)*3
    bun=p.material(name+' toasted bun',(.91,.53,.19));patty=p.material(name+' patty',(.28,.095,.045));lettuce=p.material(name+' lettuce',(.17,.62,.15));cheese=p.material(name+' cheese',(.98,.73,.08))
    for z,h,mat in [(.13,.24,bun),(.35,.17,patty),(.50,.09,lettuce),(.61,.11,cheese),(.78,.28,bun)]:
        bpy.ops.mesh.primitive_cylinder_add(vertices=16,radius=.7,depth=h)
        o=bpy.context.object;o.name=name+' layer';o.parent=root;o.location=(0,0,z);o.data.materials.append(mat)
    for i in range(5):
        ses=p.sphere(name+' sesame',(0,0,0),(.045,.035,.02),cheese);ses.parent=root;ses.location=((i-2)*.2,-.16,.93)
    return root


def sushi_tray(name, location, scale=1):
    root = _empty(name, location=location); root.scale=(scale,)*3
    tray=p.material(name+' tray',(.08,.22,.25));rice=p.material(name+' rice',(.97,.95,.83));fish=p.material(name+' salmon',(.98,.32,.22));nori=p.material(name+' nori',(.035,.12,.09))
    _cube(name+' tray base',root,(0,0,.08),(1.65,.95,.14),tray)
    for i in range(3):
        x=(i-1)*.48
        _cube(name+' rice block',root,(x,0,.25),(.38,.48,.22),rice)
        _cube(name+' salmon cap',root,(x,0,.38),(.42,.49,.12),fish)
        _cube(name+' nori band',root,(x,-.1,.28),(.11,.5,.22),nori)
    return root
