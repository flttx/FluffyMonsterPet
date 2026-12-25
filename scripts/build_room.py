"""Builds the monster's room in Blender and renders it through the app's camera.

Design still:  blender -b -P scripts/build_room.py -- OUT.png [--zoom 0.69] [--night] [--samples 96]
App assets:    blender -b -P scripts/build_room.py -- OUT_DIR --bake [--samples 256]
               writes room.bin, room_day.jpg and room_night.jpg.
App space is Y-up (x right, z toward viewer); a(x, y, z) converts to Blender.
"""
import argparse, math, random, sys
from pathlib import Path
import bpy
from mathutils import Vector

ap = argparse.ArgumentParser()
ap.add_argument('out')
ap.add_argument('--zoom', type=float, default=0.69)
ap.add_argument('--night', action='store_true')
ap.add_argument('--samples', type=int, default=96)
ap.add_argument('--bake', action='store_true')
ap.add_argument('--size', type=int, default=2048)
args = ap.parse_args(sys.argv[sys.argv.index('--') + 1:])
ROOT = Path(__file__).resolve().parent.parent
random.seed(7)

bpy.ops.wm.read_factory_settings(use_empty=True)
sc = bpy.context.scene


def a(x, y, z):
    return Vector((x, -z, y))


def lin(h):
    return tuple(((int(h[i:i + 2], 16) / 255 + 0.055) / 1.055) ** 2.4 if int(h[i:i + 2], 16) > 10 else int(h[i:i + 2], 16) / 3294 for i in (0, 2, 4)) + (1,)


def mat(name, color, rough=0.75, emit=0.0, sheen=0.0, wood=False):
    m = bpy.data.materials.get(name)
    if m:
        return m
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    b = nt.nodes['Principled BSDF']
    b.inputs['Base Color'].default_value = lin(color)
    b.inputs['Roughness'].default_value = rough
    b.inputs['Sheen Weight'].default_value = sheen
    if emit:
        b.inputs['Emission Color'].default_value = lin(color)
        b.inputs['Emission Strength'].default_value = emit
    if wood:
        co = nt.nodes.new('ShaderNodeTexCoord')
        mp = nt.nodes.new('ShaderNodeMapping')
        mp.inputs['Scale'].default_value = (14, 1.2, 14)
        n = nt.nodes.new('ShaderNodeTexNoise')
        n.inputs['Scale'].default_value = 3
        n.inputs['Detail'].default_value = 6
        mix = nt.nodes.new('ShaderNodeMix')
        mix.data_type = 'RGBA'
        c = lin(color)
        mix.inputs['A'].default_value = tuple(v * 0.72 for v in c[:3]) + (1,)
        mix.inputs['B'].default_value = tuple(min(1, v * 1.18) for v in c[:3]) + (1,)
        nt.links.new(co.outputs['Object'], mp.inputs[0])
        nt.links.new(mp.outputs[0], n.inputs['Vector'])
        nt.links.new(n.outputs[0], mix.inputs['Factor'])
        nt.links.new(mix.outputs['Result'], b.inputs['Base Color'])
    return m


def finish(o, m, smooth=True):
    o.data.materials.append(m)
    if smooth:
        for p in o.data.polygons:
            p.use_smooth = True
    return o


def box(x, y, z, w, h, d, m, r=0.015, rot=0.0):
    bpy.ops.mesh.primitive_cube_add(size=1, location=a(x, y, z), rotation=(0, 0, rot))
    o = bpy.context.object
    o.scale = (w, d, h)
    bpy.ops.object.transform_apply(location=False, rotation=False)
    bv = o.modifiers.new('b', 'BEVEL')
    bv.width = min(r, 0.49 * min(w, h, d))
    bv.segments = 2 if min(w, h, d) > 0.05 else 1
    return finish(o, m)


def ball(x, y, z, r, m, sx=1, sy=1, sz=1):
    bpy.ops.mesh.primitive_uv_sphere_add(segments=min(28, 8 + int(r * 70)), ring_count=min(14, 5 + int(r * 36)), radius=r, location=a(x, y, z))
    o = bpy.context.object
    o.scale = (sx, sz, sy)
    return finish(o, m)


def cyl(x, y, z, r, h, m, r2=None, rot=(0, 0, 0), bevel=0.006):
    bpy.ops.mesh.primitive_cone_add(vertices=32, radius1=r, radius2=r if r2 is None else r2, depth=h, location=a(x, y, z), rotation=rot)
    o = bpy.context.object
    bv = o.modifiers.new('b', 'BEVEL')
    bv.width = bevel
    bv.segments = 2
    bv.limit_method = 'ANGLE'
    return finish(o, m)


def ring(x, y, z, r, t, m, rot=(0, 0, 0), sx=1, sz=1):
    bpy.ops.mesh.primitive_torus_add(major_radius=r, minor_radius=t, major_segments=32 if r < 0.2 else 48, minor_segments=8 if r < 0.2 else 10, location=a(x, y, z), rotation=rot)
    o = bpy.context.object
    o.scale = (sx, sz, 1)
    return finish(o, m)


def tube(points, r, m):
    c = bpy.data.curves.new('tube', 'CURVE')
    c.dimensions = '3D'
    c.bevel_depth = r
    c.bevel_resolution = 1
    c.resolution_u = 4
    s = c.splines.new('NURBS')
    s.points.add(len(points) - 1)
    for p, q in zip(s.points, points):
        p.co = (*a(*q), 1)
    s.use_endpoint_u = True
    o = bpy.data.objects.new('tube', c)
    sc.collection.objects.link(o)
    c.materials.append(m)
    return o


WALL = mat('wall', 'F0D3B4', 0.95)
PANEL = mat('panel', 'E3A98C', 0.8)
TRIM = mat('trim', 'FBEBD6', 0.6)
FLOOR = [mat(f'plank{i}', c, 0.5, wood=True) for i, c in enumerate(('C58F5E', 'BC8454', 'CD9868'))]
WOOD = mat('wood', 'B87A48', 0.5, wood=True)
CREAM = mat('cream', 'FBF0DF', 0.95, sheen=0.4)
BERRY = mat('berry', 'D9636B', 0.9, sheen=0.4)
MUSTARD = mat('mustard', 'EDB24C', 0.95, sheen=0.4)
LAGOON = mat('lagoon', '4F9CA3', 0.7)
LEAF = mat('leaf', '6E9B62', 0.6)
MINT = mat('mint', '9AD1B5', 0.6)
SKY = mat('sky', 'BFE3F2', 1, emit=1)
CLOUD = mat('cloud', 'FFFFFF', 1, emit=1)
CRESCENT = mat('crescent', 'FFE7A8', 1, emit=1)
GLOW = mat('glow', 'FFD27A', 1, emit=1)
MOON = mat('moon', 'FFE7A8', 1, emit=1)

BACK = -1.35
SIDE = 1.12

# Shell
for i in range(14):
    x = -1.43 + i * 0.22
    box(x, -0.02, 0.3, 0.216, 0.04, 3.4, FLOOR[i * 7 % 3], 0.004)
box(0, 1.2, BACK - 0.05, 3.2, 2.6, 0.1, WALL)
for s in (-1, 1):
    box(s * (SIDE + 0.05), 1.2, 0.0, 0.1, 2.6, 2.9, WALL)
box(0, 0.25, BACK + 0.008, 2.3, 0.5, 0.02, PANEL)
for i in range(17):
    box(-1.12 + i * 0.14, 0.25, BACK + 0.02, 0.012, 0.48, 0.012, PANEL, 0.004)
box(0, 0.51, BACK + 0.025, 2.3, 0.035, 0.05, TRIM, 0.01)
box(0, 0.04, BACK + 0.025, 2.3, 0.08, 0.04, TRIM, 0.01)
for s in (-1, 1):
    box(s * (SIDE - 0.008), 0.25, 0, 0.02, 0.5, 2.8, PANEL)
    box(s * (SIDE - 0.025), 0.51, 0, 0.05, 0.035, 2.8, TRIM, 0.01)

box(0, -0.06, 0.3, 3.2, 0.04, 3.4, WOOD)

# Round window
WX, WY = 0.36, 1.14
cyl(WX, WY, BACK + 0.005, 0.30, 0.012, SKY, rot=(math.pi / 2, 0, 0))
ring(WX, WY, BACK + 0.03, 0.31, 0.035, TRIM, rot=(math.pi / 2, 0, 0))
box(WX, WY, BACK + 0.03, 0.022, 0.6, 0.02, TRIM, 0.006)
box(WX, WY, BACK + 0.03, 0.6, 0.022, 0.02, TRIM, 0.006)
for dx, dy, r in ((-0.15, -0.09, 0.05), (-0.09, -0.07, 0.065), (-0.02, -0.09, 0.05), (0.14, 0.1, 0.04), (0.19, 0.09, 0.03)):
    ball(WX + dx, WY + dy, BACK + 0.012, r, CLOUD, sz=0.1)
ball(WX - 0.12, WY + 0.13, BACK + 0.012, 0.05, CRESCENT, sz=0.1)
box(WX, WY - 0.37, BACK + 0.08, 0.6, 0.03, 0.15, WOOD, 0.01)

# Bed: a padded nest with a headboard shaped like the monster's own ears and horns
BX, BZ = -0.40, -0.76
bed_before = set(bpy.data.objects)
cyl(BX, 0.07, BZ, 0.46, 0.14, WOOD, r2=0.50).scale = (1, 0.92, 1)
ring(BX, 0.17, BZ, 0.45, 0.085, CREAM, sz=0.92)
ball(BX, 0.14, BZ, 0.43, CREAM, sy=0.22, sz=0.92)
ball(BX - 0.02, 0.26, BZ - 0.26, 0.17, CREAM, sx=1.45, sy=0.5, sz=0.7)
hb = ball(BX, 0.38, BZ - 0.45, 0.34, BERRY, sx=1.1, sy=1.0, sz=0.16)
for s in (-1, 1):
    ball(BX + s * 0.36, 0.58, BZ - 0.45, 0.15, BERRY, sz=0.3)
    ball(BX + s * 0.36, 0.58, BZ - 0.41, 0.10, CREAM, sz=0.25)
    cyl(BX + s * 0.15, 0.76, BZ - 0.45, 0.045, 0.16, CREAM, r2=0.008, rot=(0, s * 0.3, 0))
bl = ball(BX + 0.02, 0.17, BZ + 0.16, 0.42, MUSTARD, sx=1.0, sy=0.62 if args.night or args.bake else 0.30, sz=0.72)
bl.name = 'PROP_blanket'
import bmesh
bm = bmesh.new()
bm.from_mesh(bl.data)
bmesh.ops.delete(bm, geom=[v for v in bm.verts if v.co.z < -0.10], context='VERTS')
bm.to_mesh(bl.data)
bm.free()
for i in range(0 if args.night or args.bake else 4):
    ball(BX - 0.27 + i * 0.19, 0.287 - abs(i - 1.5) * 0.012, BZ + 0.22, 0.022, CREAM, sy=0.5)

pivot = bpy.data.objects.new('Bed', None)
sc.collection.objects.link(pivot)
pivot.location = a(BX, 0, BZ)
bpy.context.view_layer.update()
for o in sorted(set(bpy.data.objects) - bed_before - {pivot}, key=lambda o: o.name):
    o.parent = pivot
    o.matrix_parent_inverse = pivot.matrix_world.inverted()
pivot.scale = (0.86,) * 3

# String lights and moon lamp
pts = [(-1.08 + i * 0.135, 1.62 - 0.11 * math.sin(math.pi * ((i % 8) / 8)), BACK + 0.06) for i in range(17)]
tube(pts, 0.004, WOOD)
for p in pts[1:-1]:
    ball(p[0], p[1] - 0.03, p[2], 0.021, GLOW)

# Shelf with keepsakes
box(-0.55, 1.12, BACK + 0.10, 0.52, 0.028, 0.18, WOOD, 0.008)
ball(-0.70, 1.20, BACK + 0.10, 0.065, MOON)
cyl(-0.53, 1.165, BACK + 0.10, 0.04, 0.06, BERRY, r2=0.05)
for i in range(6):
    t = i * math.tau / 6
    ball(-0.53 + 0.035 * math.cos(t), 1.225 + 0.018 * (i % 2), BACK + 0.10 + 0.035 * math.sin(t), 0.03, LEAF, sy=1.3)
for i, m in enumerate((LAGOON, MUSTARD, PANEL)):
    box(-0.41 + i * 0.034, 1.20, BACK + 0.10, 0.028, 0.13 - i * 0.012, 0.09, m, 0.004)

# Toy chest, right
TX, TZ = 0.50, -0.95
box(TX, 0.13, TZ, 0.46, 0.26, 0.32, LAGOON, 0.03)
box(TX, 0.265, TZ, 0.49, 0.03, 0.35, TRIM, 0.012)
ball(TX - 0.13, 0.345, TZ + 0.02, 0.068, mat('ballred', 'D83B36', 0.25)).name = 'PROP_ball'
ball(TX + 0.12, 0.33, TZ, 0.08, MUSTARD)
# Plush bunny peeking out
bunny_before = set(bpy.data.objects)
ball(TX + 0.01, 0.37, TZ - 0.05, 0.085, CREAM)
for s in (-1, 1):
    ball(TX + 0.01 + s * 0.035, 0.50, TZ - 0.05, 0.028, CREAM, sy=2.6)
    ball(TX + 0.01 + s * 0.03, 0.385, TZ + 0.03, 0.009, mat('ink', '2A1C18', 0.2))
for o in sorted(set(bpy.data.objects) - bunny_before, key=lambda o: o.name):
    o.name = 'PROP_bunny'
ball(TX, 0.13, TZ + 0.165, 0.05, MUSTARD, sz=0.3)

# Stacking rings and blocks, right front
SX, SZ = 0.50, -0.30
for i, (r, m) in enumerate(((0.10, BERRY), (0.085, MUSTARD), (0.07, MINT), (0.055, LAGOON))):
    o = ring(SX, 0.03 + i * 0.05, SZ, r - 0.028, 0.028, m)
    if i == 3:
        o.name = 'PROP_ring'
cyl(SX, 0.11, SZ, 0.012, 0.22, WOOD)
ball(SX, 0.225, SZ, 0.022, BERRY)
box(0.37, 0.05, 0.44, 0.10, 0.10, 0.10, MINT, 0.014, 0.4)
box(0.49, 0.05, 0.40, 0.10, 0.10, 0.10, MUSTARD, 0.014, -0.2)
box(0.43, 0.15, 0.42, 0.10, 0.10, 0.10, PANEL, 0.014, 0.15).name = 'PROP_block'

# Food bowl and berries, left front
cyl(-0.43, 0.045, 0.40, 0.13, 0.09, LAGOON, r2=0.105)
ball(-0.43, 0.085, 0.40, 0.093, WOOD, sy=0.3)
for i in range(7):
    t = i * math.tau / 6
    q = 0.05 if i < 6 else 0
    ball(-0.43 + q * math.cos(t), 0.115 + (0.02 if i == 6 else 0), 0.40 + q * math.sin(t), 0.026, mat('fruit', 'C62F46', 0.3))

# Plant
cyl(0.93, 0.13, -1.12, 0.09, 0.26, PANEL, r2=0.115)
for i in range(11):
    t = i * 2.4
    o = ball(0.93 + 0.09 * math.cos(t), 0.40 + 0.03 * (i % 4), -1.12 + 0.07 * math.sin(t), 0.10, LEAF, sx=0.35, sy=1.4, sz=0.18)
    o.rotation_euler = (0.35 * math.sin(t), 0.55 * math.cos(t), t)

# Rug
for r, h, m in ((0.60, 0.012, CREAM), (0.52, 0.016, BERRY), (0.44, 0.020, CREAM), (0.20, 0.024, MUSTARD)):
    cyl(0, h / 2, 0.02, r, h, m, bevel=0.004)

# Pet stand-in
before = set(bpy.data.objects)
bpy.ops.import_scene.gltf(filepath=str(ROOT / 'web-studio/assets/fluffy_monster_round.glb'))
new = [o for o in bpy.data.objects if o not in before]
print('PET', [(o.name, o.type) for o in new if o.type != 'EMPTY'][:20])
arm = next(o for o in new if o.type == 'ARMATURE')
print('ACTIONS', [x.name for x in bpy.data.actions])
for o in new:
    if o.name == 'Icosphere':
        o.hide_render = True
    ad = o.animation_data
    if ad:
        for t in list(ad.nla_tracks):
            ad.nla_tracks.remove(t)
        ad.action = None
for pb in arm.pose.bones:
    pb.matrix_basis.identity()
act = next((x for x in bpy.data.actions if 'happy' in x.name.lower() and 'idle' in x.name.lower()), None)
if act:
    arm.animation_data_create().action = act
    if act.slots:
        arm.animation_data.action_slot = act.slots[0]
    sc.frame_set(20)
if args.night:
    # Borrow the closed lids from the petting clip, then tuck the pet into the nest.
    lids = [b for b in arm.pose.bones if b.name.startswith('Eyelid')]
    happy = bpy.data.actions['06_react_pet_happy']
    idle = {b.name: b.matrix_basis.copy() for b in arm.pose.bones}
    arm.animation_data.action = happy
    arm.animation_data.action_slot = happy.slots[0]
    best = (-1, None)
    for f in range(int(happy.frame_range[0]), int(happy.frame_range[1]) + 1):
        sc.frame_set(f)
        k = sum(b.matrix_basis.to_quaternion().angle for b in lids)
        if k > best[0]:
            best = (k, {b.name: b.matrix_basis.copy() for b in lids})
    print('LIDS', best[0])
    arm.animation_data.action = None
    for b in arm.pose.bones:
        b.matrix_basis = best[1].get(b.name, idle[b.name])
    arm.location = a(BX, -0.21, BZ - 0.02)
    arm.rotation_mode = 'XYZ'
    arm.rotation_euler = (math.radians(-10), math.radians(9), 0)
lo = Vector((9, 9, 9)); hi = -lo
bpy.context.view_layer.update()
dg = bpy.context.evaluated_depsgraph_get()
for o in new:
    if o.type == 'MESH' and o.name.startswith('MonsterBody'):
        e = o.evaluated_get(dg)
        for v in e.bound_box:
            w = e.matrix_world @ Vector(v)
            lo = Vector(map(min, lo, w)); hi = Vector(map(max, hi, w))
print('BOUNDS', lo, hi)
root = arm
while root.parent:
    root = root.parent
print('ROOT', root.name, [o.name for o in new if o.parent is None])

# Camera identical to PetStage.placeCamera
fov = math.radians(26)
aspect = 1200 / 1920
target = 0.50
dist = max(0.445 / (math.tan(fov / 2) * aspect), 0.60 / math.tan(fov / 2)) / args.zoom
focus = target + (args.zoom - 1) * -0.10
cam = bpy.data.objects.new('cam', bpy.data.cameras.new('cam'))
sc.collection.objects.link(cam)
sc.camera = cam
cam.data.sensor_fit = 'VERTICAL'
cam.data.angle = fov
shift = -0.26 if args.night else 0.0
cam.location = a(shift, focus + 0.22, dist)
cam.rotation_euler = (a(shift, focus, 0) - cam.location).to_track_quat('-Z', 'Y').to_euler()


def area(loc, to, size, power, color):
    l = bpy.data.lights.new('l', 'AREA')
    l.size = size; l.energy = power; l.color = color
    o = bpy.data.objects.new('l', l)
    sc.collection.objects.link(o)
    o.location = loc
    o.rotation_euler = (to - loc).to_track_quat('-Z', 'Y').to_euler()


def glow(m, color, strength):
    b = m.node_tree.nodes['Principled BSDF']
    for k in ('Base Color', 'Emission Color'):
        b.inputs[k].default_value = lin(color)
    b.inputs['Emission Strength'].default_value = strength


def light(n):
    """Day or night: lamps, window and world. Geometry never changes, so both share one UV layout."""
    for o in [o for o in bpy.data.objects if o.type == 'LIGHT']:
        bpy.data.objects.remove(o, do_unlink=True)
    sky = ('24345E', 0.7) if n else ('BFE3F2', 1.6)
    glow(SKY, *sky)
    glow(CLOUD, *(sky if n else ('FFFFFF', 1.2)))
    glow(CRESCENT, *(('FFE7A8', 5) if n else sky))
    glow(GLOW, 'FFD27A', 9 if n else 4)
    glow(MOON, 'FFE7A8', 5 if n else 1.6)
    area(a(1.0, 2.6, 2.4), a(0, 0.4, 0), 1.0, 12 if n else 75, (0.55, 0.66, 1) if n else (1, 0.90, 0.76))
    area(a(-1.6, 1.6, 2.8), a(0, 0.5, 0), 2.0, 6 if n else 26, (0.6, 0.65, 1) if n else (0.86, 0.92, 1))
    for x, y in ((-0.70, 1.22), (0.0, 1.5)):
        p = bpy.data.lights.new('p', 'POINT')
        p.energy = 5 if n else 2.5; p.color = (1, 0.72, 0.4); p.shadow_soft_size = 0.1
        o = bpy.data.objects.new('p', p); sc.collection.objects.link(o); o.location = a(x, y, BACK + 0.3)
    bg = sc.world.node_tree.nodes['Background']
    bg.inputs[0].default_value = (0.12, 0.15, 0.30, 1) if n else (1, 0.90, 0.80, 1)
    bg.inputs[1].default_value = 0.35 if n else 0.45


sc.world = bpy.data.worlds.new('w')
sc.world.use_nodes = True
light(args.night)

sc.render.engine = 'CYCLES'
pr = bpy.context.preferences.addons['cycles'].preferences
try:
    pr.compute_device_type = 'METAL'; pr.get_devices()
    for d in pr.devices:
        d.use = True
    sc.cycles.device = 'GPU'
except Exception as e:
    print('CPU', e)
sc.cycles.samples = args.samples
sc.cycles.use_denoising = True
sc.view_settings.view_transform = 'AgX'
sc.view_settings.look = 'AgX - Medium High Contrast'


def bake():
    import struct
    import numpy as np
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    for o in new:
        bpy.data.objects.remove(o, do_unlink=True)
    bpy.context.view_layer.update()
    dg = bpy.context.evaluated_depsgraph_get()
    groups = {}
    for o in list(bpy.data.objects):
        if o.type not in {'MESH', 'CURVE'}:
            continue
        me = bpy.data.meshes.new_from_object(o.evaluated_get(dg), depsgraph=dg)
        me.transform(o.matrix_world)
        if o.matrix_world.determinant() < 0:
            me.flip_normals()
        groups.setdefault(o.name.split('.')[0] if o.name.startswith('PROP_') else 'room', []).append(me)
        bpy.data.objects.remove(o, do_unlink=True)
    parts = []
    for name in ['room'] + sorted(k for k in groups if k != 'room'):
        objs = [bpy.data.objects.new(name, me) for me in groups[name]]
        for o in objs:
            sc.collection.objects.link(o)
        bpy.ops.object.select_all(action='DESELECT')
        for o in objs:
            o.select_set(True)
        bpy.context.view_layer.objects.active = objs[0]
        if len(objs) > 1:
            bpy.ops.object.join()
        o = bpy.context.view_layer.objects.active
        o.name = name
        while o.data.uv_layers:
            o.data.uv_layers.remove(o.data.uv_layers[0])
        o.data.uv_layers.new(name='bake')
        if name == 'room':
            bm = bmesh.new()
            bm.from_mesh(o.data)
            gone = []
            for f in bm.faces:
                c = f.calc_center_median()
                if (abs(c.x) > SIDE - 0.01 and f.normal.x * c.x > 0.5) or abs(c.x) > SIDE + 0.12 or (abs(c.x) > SIDE and c.z > 0.01) and abs(f.normal.x) < 0.5 or c.y > -BACK + 0.012 or (c.z < 0.001 and f.normal.z < 0.5) or c.z > 2.3:
                    gone.append(f)
            bmesh.ops.delete(bm, geom=gone, context='FACES')
            bm.to_mesh(o.data)
            bm.free()
        parts.append(o)
    bpy.ops.object.select_all(action='DESELECT')
    for o in parts:
        o.select_set(True)
    bpy.context.view_layer.objects.active = parts[0]
    bpy.ops.object.mode_set(mode='EDIT')
    bpy.ops.mesh.select_all(action='SELECT')
    bpy.ops.uv.smart_project(angle_limit=math.radians(66), island_margin=0.003, area_weight=0.0)
    bpy.ops.object.mode_set(mode='OBJECT')

    img = bpy.data.images.new('bake', args.size, args.size, float_buffer=True)
    for m in bpy.data.materials:
        if m.node_tree:
            n = m.node_tree.nodes.new('ShaderNodeTexImage')
            n.image = img
            m.node_tree.nodes.active = n
    bk = sc.render.bake
    bk.margin = 10
    bk.margin_type = 'EXTEND'
    sc.cycles.use_denoising = False
    for night in (False, True):
        light(night)
        # The room is baked without the movable props so no shadow is left behind when one is picked up.
        for i, o in enumerate(parts):
            bpy.ops.object.select_all(action='DESELECT')
            o.select_set(True)
            bpy.context.view_layer.objects.active = o
            for q in parts[1:]:
                q.hide_render = q is not o
            # Props are lit alone: whatever they lean on at home would leave a black patch once they are carried away.
            parts[0].hide_render = i > 0 and o.name != 'PROP_blanket'
            bk.use_clear = i == 0
            bpy.ops.object.bake(type='COMBINED')
            print('BAKED', o.name, len(o.data.polygons))
        sc.render.image_settings.file_format = 'JPEG'
        sc.render.image_settings.quality = 93
        img.save_render(str(out / f"room_{'night' if night else 'day'}.jpg"), scene=sc)

    # room.bin: count, then per part: name[16], pivot xyz, vertex count, index count, vertices (xyz uv), u16 indices.
    blob = [struct.pack('<i', len(parts))]
    total = 0
    for o in parts:
        me = o.data
        me.calc_loop_triangles()
        uv = me.uv_layers['bake'].data
        cos = [me.vertices[l.vertex_index].co for l in me.loops]
        if o.name == 'room':
            pivot = (0.0, 0.0, 0.0)
        else:
            lo = [min(c[k] for c in cos) for k in range(3)]
            hi = [max(c[k] for c in cos) for k in range(3)]
            # Blankets scale from their base; everything else turns about its middle.
            pz = 0.15 if o.name == 'PROP_blanket' else (lo[2] + hi[2]) / 2
            pivot = ((lo[0] + hi[0]) / 2, pz, -(lo[1] + hi[1]) / 2)
        verts, index, idx = [], {}, []
        for t in me.loop_triangles:
            for li in t.loops:
                c = cos[li]
                key = (round(c.x - pivot[0], 5), round(c.z - pivot[1], 5), round(-c.y - pivot[2], 5), round(uv[li].uv.x, 5), round(1 - uv[li].uv.y, 5))
                if key not in index:
                    index[key] = len(verts)
                    verts.append(key)
                idx.append(index[key])
        assert len(verts) < 65536, (o.name, len(verts))
        total += len(idx) // 3
        blob += [o.name.replace('PROP_', '').encode().ljust(16, b'\0'), struct.pack('<3f2i', *pivot, len(verts), len(idx)),
                 np.array(verts, '<f4').tobytes(), np.array(idx, '<u2').tobytes()]
        if len(idx) % 2:
            blob.append(b'\0\0')
        print('PART', o.name, [round(v, 3) for v in pivot], len(verts), len(idx) // 3)
    (out / 'room.bin').write_bytes(b''.join(blob))
    print('TOTAL', total)


if args.bake:
    bake()
    sys.exit()

sc.render.resolution_x, sc.render.resolution_y = 900, 1440
sc.render.filepath = args.out
bpy.ops.render.render(write_still=True)
print('TRIS', sum(len(o.evaluated_get(dg).data.loop_triangles) for o in bpy.data.objects if o.type == 'MESH' and o not in new))
