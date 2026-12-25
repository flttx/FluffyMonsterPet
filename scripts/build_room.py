"""Builds the monster's room in Blender and renders it through the app's camera.

blender -b -P scripts/build_room.py -- OUT.png [--zoom 0.72] [--night] [--samples 96]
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
    bv.segments = 5
    return finish(o, m)


def ball(x, y, z, r, m, sx=1, sy=1, sz=1):
    bpy.ops.mesh.primitive_uv_sphere_add(segments=48, ring_count=24, radius=r, location=a(x, y, z))
    o = bpy.context.object
    o.scale = (sx, sz, sy)
    return finish(o, m)


def cyl(x, y, z, r, h, m, r2=None, rot=(0, 0, 0), bevel=0.006):
    bpy.ops.mesh.primitive_cone_add(vertices=64, radius1=r, radius2=r if r2 is None else r2, depth=h, location=a(x, y, z), rotation=rot)
    o = bpy.context.object
    bv = o.modifiers.new('b', 'BEVEL')
    bv.width = bevel
    bv.segments = 4
    bv.limit_method = 'ANGLE'
    return finish(o, m)


def ring(x, y, z, r, t, m, rot=(0, 0, 0), sx=1, sz=1):
    bpy.ops.mesh.primitive_torus_add(major_radius=r, minor_radius=t, major_segments=96, minor_segments=20, location=a(x, y, z), rotation=rot)
    o = bpy.context.object
    o.scale = (sx, sz, 1)
    return finish(o, m)


def tube(points, r, m):
    c = bpy.data.curves.new('tube', 'CURVE')
    c.dimensions = '3D'
    c.bevel_depth = r
    c.bevel_resolution = 4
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
SKY = mat('sky', '24345E' if args.night else 'BFE3F2', 1, emit=0.7 if args.night else 1.6)
GLOW = mat('glow', 'FFD27A', 1, emit=9 if args.night else 4)
MOON = mat('moon', 'FFE7A8', 1, emit=5 if args.night else 1.6)

BACK = -1.35
SIDE = 1.12

# Shell
for i in range(14):
    x = -1.43 + i * 0.22
    box(x, -0.02, 0.2, 0.216, 0.04, 3.4, FLOOR[i * 7 % 3], 0.004)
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

box(0, -0.06, 0.2, 3.2, 0.04, 3.4, WOOD)

# Round window
WX, WY = 0.36, 1.14
cyl(WX, WY, BACK + 0.005, 0.30, 0.012, SKY, rot=(math.pi / 2, 0, 0))
ring(WX, WY, BACK + 0.03, 0.31, 0.035, TRIM, rot=(math.pi / 2, 0, 0))
box(WX, WY, BACK + 0.03, 0.022, 0.6, 0.02, TRIM, 0.006)
box(WX, WY, BACK + 0.03, 0.6, 0.022, 0.02, TRIM, 0.006)
if args.night:
    ball(WX + 0.13, WY + 0.13, BACK + 0.02, 0.05, MOON, sz=0.2)
else:
    for dx, dy, r in ((-0.15, -0.09, 0.05), (-0.09, -0.07, 0.065), (-0.02, -0.09, 0.05), (0.14, 0.1, 0.04), (0.19, 0.09, 0.03)):
        ball(WX + dx, WY + dy, BACK + 0.015, r, mat('cloud', 'FFFFFF', 1, emit=1.2), sz=0.12)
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
bl = ball(BX + 0.02, 0.17, BZ + 0.16, 0.42, MUSTARD, sx=1.0, sy=0.62 if args.night else 0.30, sz=0.72)
for i in range(0 if args.night else 4):
    ball(BX - 0.27 + i * 0.19, 0.287 - abs(i - 1.5) * 0.012, BZ + 0.22, 0.022, CREAM, sy=0.5)

pivot = bpy.data.objects.new('Bed', None)
sc.collection.objects.link(pivot)
pivot.location = a(BX, 0, BZ)
bpy.context.view_layer.update()
for o in set(bpy.data.objects) - bed_before - {pivot}:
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
ball(TX - 0.13, 0.35, TZ + 0.02, 0.095, mat('ballred', 'D83B36', 0.25))
ball(TX + 0.12, 0.33, TZ, 0.08, MUSTARD)
# Plush bunny peeking out
ball(TX + 0.01, 0.37, TZ - 0.05, 0.085, CREAM)
for s in (-1, 1):
    ball(TX + 0.01 + s * 0.035, 0.50, TZ - 0.05, 0.028, CREAM, sy=2.6)
    ball(TX + 0.01 + s * 0.03, 0.385, TZ + 0.03, 0.009, mat('ink', '2A1C18', 0.2))
ball(TX, 0.13, TZ + 0.165, 0.05, MUSTARD, sz=0.3)

# Stacking rings and blocks, right front
SX, SZ = 0.55, -0.42
for i, (r, m) in enumerate(((0.10, BERRY), (0.085, MUSTARD), (0.07, MINT), (0.055, LAGOON))):
    ring(SX, 0.03 + i * 0.05, SZ, r - 0.028, 0.028, m)
ball(SX, 0.245, SZ, 0.034, BERRY)
box(0.40, 0.05, 0.26, 0.10, 0.10, 0.10, MINT, 0.014, 0.4)
box(0.52, 0.05, 0.22, 0.10, 0.10, 0.10, MUSTARD, 0.014, -0.2)
box(0.46, 0.15, 0.24, 0.10, 0.10, 0.10, PANEL, 0.014, 0.15)

# Food bowl and berries, left front
cyl(-0.47, 0.045, 0.16, 0.13, 0.09, LAGOON, r2=0.105)
ball(-0.47, 0.085, 0.16, 0.093, WOOD, sy=0.3)
for i in range(7):
    t = i * math.tau / 6
    q = 0.05 if i < 6 else 0
    ball(-0.47 + q * math.cos(t), 0.115 + (0.02 if i == 6 else 0), 0.16 + q * math.sin(t), 0.026, mat('fruit', 'C62F46', 0.3))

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


n = args.night
area(a(1.0, 2.6, 2.4), a(0, 0.4, 0), 1.0, 12 if n else 75, (0.55, 0.66, 1) if n else (1, 0.90, 0.76))
area(a(-1.6, 1.6, 2.8), a(0, 0.5, 0), 2.0, 6 if n else 26, (0.6, 0.65, 1) if n else (0.86, 0.92, 1))
for x, y in ((-0.70, 1.22), (0.0, 1.5)):
    p = bpy.data.lights.new('p', 'POINT')
    p.energy = 5 if n else 2.5; p.color = (1, 0.72, 0.4); p.shadow_soft_size = 0.1
    o = bpy.data.objects.new('p', p); sc.collection.objects.link(o); o.location = a(x, y, BACK + 0.3)
w = bpy.data.worlds.new('w'); sc.world = w; w.use_nodes = True
w.node_tree.nodes['Background'].inputs[0].default_value = (0.12, 0.15, 0.30, 1) if n else (1, 0.90, 0.80, 1)
w.node_tree.nodes['Background'].inputs[1].default_value = 0.35 if n else 0.45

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
sc.render.resolution_x, sc.render.resolution_y = 900, 1440
sc.render.filepath = args.out
bpy.ops.render.render(write_still=True)
print('TRIS', sum(len(o.evaluated_get(dg).data.loop_triangles) for o in bpy.data.objects if o.type == 'MESH' and o not in new))
