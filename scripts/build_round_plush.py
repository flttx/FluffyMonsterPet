"""Skinning, FK rig, a pose test and surface-bound Blender fur for the round sculpt."""

import math
import sys
from pathlib import Path

import bpy
import numpy as np
from mathutils import Quaternion, Vector

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from refine_tripo import activate, material
from sculpt_round_eyes import geometry
from sculpt_round_tripo import SRC, ramp

MM = 0.001


def armature():
    data = bpy.data.armatures.new("Plush skeleton")
    rig = bpy.data.objects.new("RoundRig", data)
    bpy.context.scene.collection.objects.link(rig)
    activate(rig)
    data.display_type = "STICK"
    rig.show_in_front = True
    bpy.ops.object.mode_set(mode="EDIT")

    def bone(name, a, b, parent=None):
        k = data.edit_bones.new(name)
        k.head = Vector(a) * MM
        k.tail = Vector(b) * MM
        if parent:
            k.parent = data.edit_bones[parent]
        k.use_deform = name != "Root"

    bone("Root", (0, 0, 0), (0, -140, 0))
    bone("Pelvis", (0, -15, 155), (0, -15, 249), "Root")
    bone("Spine", (0, -15, 249), (0, -15, 355), "Pelvis")
    bone("Chest", (0, -15, 355), (0, -15, 460), "Spine")
    bone("Head", (0, -15, 460), (0, -15, 816), "Chest")
    bone("Tail", (0, 102, 197), (0, 171, 202), "Pelvis")
    bone("TailTip", (0, 171, 202), (0, 224, 211), "Tail")
    for s, suffix in [(1, ".L"), (-1, ".R")]:

        def limb(name, a, b, parent, s=s, suffix=suffix):
            bone(
                name + suffix,
                (a[0] * s, *a[1:]),
                (b[0] * s, *b[1:]),
                parent if parent in ("Head", "Chest", "Pelvis") else parent + suffix,
            )

        limb("UpperArm", (151, -14, 408), (237, -19, 351), "Chest")
        limb("Forearm", (237, -19, 351), (282, -25, 298), "UpperArm")
        limb("Paw", (282, -25, 298), (310, -32, 253), "Forearm")
        limb("Thigh", (105, -6, 165), (105, -18, 106), "Pelvis")
        limb("Shin", (105, -18, 106), (108, -5, 56), "Thigh")
        limb("Foot", (108, -5, 56), (112, -129, 31), "Shin")
        limb("Ear", (202, 3, 668), (293, 32, 691), "Head")
        limb("EarTip", (293, 32, 691), (387, 38, 702), "Ear")
        eye = Vector(bpy.data.objects["Eye" + suffix].location) * 1000
        limb("Eye", (abs(eye.x), eye.y, eye.z), (abs(eye.x), eye.y - 59.5, eye.z), "Head")
    bpy.ops.object.mode_set(mode="OBJECT")
    return rig


def bind(ob, rig):
    ob.parent = rig
    m = ob.modifiers.new("Skin", "ARMATURE")
    m.object = rig


def weights(body, p, e, rig):
    x, y, z = p.T
    a = abs(x)
    # Separate arms from ribs through the gap in the A pose, feather across the shoulder.
    line = 184 - 0.56 * (z - 344)
    width = 6 + 52 * ramp(326, 408, z)
    arm = ramp(-1, 1, (a - line) / width) * ramp(210, 238, z) * (1 - ramp(428, 472, z))
    # Relax only the shoulder bridge. The arm and flank share no vertices below the armpit.
    i, j = e.T
    band = (a > 105) & (a < 262) & (z > 313) & (z < 472)
    ix = np.flatnonzero(band)
    loc = np.full(len(p), -1, "i")
    loc[ix] = np.arange(len(ix))
    src = np.r_[i[band[j]], j[band[i]]]
    dst = loc[np.r_[j[band[j]], i[band[i]]]]
    denom = np.bincount(dst)
    for _ in range(750):
        arm[ix] = 0.24 * arm[ix] + 0.76 * np.bincount(dst, weights=arm[src]) / denom
    limb = 0.72 * (a - 237) - 0.69 * (z - 351)
    elbow = ramp(-66, 60, limb)
    paw = ramp(25, 106, limb)
    leg = (1 - ramp(96, 192, z)) * ramp(0, 69, a)
    leg = np.maximum(leg, 1 - ramp(86, 112, z))
    ankle = 1 - ramp(37, 83, z)
    knee = 1 - ramp(74, 141, z)
    tail = ramp(113, 177, y) * (1 - ramp(245, 310, z)) * (1 - ramp(135, 162, a))
    tip = ramp(153, 223, y)
    ear = (
        ramp(179, 260, a)
        * ramp(510, 582, z)
        * (1 - ramp(766, 819, z) * (1 - ramp(208, 240, a)))
        * ramp(-98, -31, y)
    )
    fold = ramp(240, 359, a)
    head = ramp(414, 493, z)
    head = np.maximum(head, ramp(455, 482, z) * ramp(100, 159, -y))
    spine = ramp(172, 316, z)
    chest = ramp(264, 416, z)
    core = (1 - arm) * (1 - tail) * (1 - leg) * (1 - head)
    maps = {
        "Pelvis": core * (1 - spine),
        "Spine": core * spine * (1 - chest),
        "Chest": core * spine * chest,
        "Head": head * (1 - ear) * (1 - arm),
        "Tail": tail * (1 - tip),
        "TailTip": tail * tip,
    }
    for sign, suf in [(1, ".L"), (-1, ".R")]:
        half = sign * x >= 0
        ar = arm * half
        le = leg * half * (1 - tail)
        er = ear * half
        maps.update(
            {
                "UpperArm" + suf: ar * (1 - elbow),
                "Forearm" + suf: ar * elbow * (1 - paw),
                "Paw" + suf: ar * paw,
                "Thigh" + suf: le * (1 - knee),
                "Shin" + suf: le * knee * (1 - ankle),
                "Foot" + suf: le * ankle,
                "Ear" + suf: er * (1 - fold),
                "EarTip" + suf: er * fold,
            }
        )
        eye = bpy.data.objects["Eye" + suf]
        eye.vertex_groups.new(name="Eye" + suf).add(range(len(eye.data.vertices)), 1, "REPLACE")
        bind(eye, rig)
    w = np.stack(list(maps.values()), axis=1).astype("f")
    assert w.sum(axis=1).min() > 0.4
    w /= w.sum(axis=1, keepdims=True)
    # Four normalized influences per vertex, shared by Blender and glTF.
    order = np.argsort(w, axis=1)[:, -4:]
    keep = np.take_along_axis(w, order, axis=1)
    keep /= keep.sum(axis=1, keepdims=True)
    units = np.rint(keep * 16384).astype("i")
    units[:, -1] += 16384 - units.sum(axis=1)
    assert units.min() >= 0 and np.all(units.sum(axis=1) == 16384)
    for k, name in enumerate(maps):
        rows, col = np.where((order == k) & (units > 0))
        v = units[rows, col]
        idx = np.argsort(v)
        group = body.vertex_groups.new(name=name)
        for block in np.split(idx, np.flatnonzero(np.diff(v[idx])) + 1):
            if len(block):
                group.add(rows[block].tolist(), float(v[block[0]]) / 16384, "REPLACE")
    bind(body, rig)


def pose_test(rig):
    sc = bpy.context.scene
    sc.render.fps = 24
    sc.frame_start = 1
    sc.frame_end = 73

    def set_pose(name, ang):
        bone = rig.pose.bones[name]
        orientation = bone.bone.matrix_local.to_quaternion()
        q = Quaternion()
        for axis, x in zip(((1, 0, 0), (0, 1, 0), (0, 0, 1)), ang):
            q = Quaternion(axis, math.radians(x)) @ q
        bone.rotation_mode = "QUATERNION"
        bone.rotation_quaternion = orientation.inverted() @ q @ orientation
        bone.keyframe_insert("rotation_quaternion", group=name)

    for frame, v, t in [
        (1, 0, 0),
        (12, 0.34, 0),
        (24, 1, 1),
        (33, 1, -1),
        (42, 1, 1),
        (51, 1, -1),
        (63, 0.4, 0),
        (73, 0, 0),
    ]:
        sc.frame_set(frame)
        set_pose("UpperArm.L", (0, -33 * v, -21 * v))
        set_pose("Forearm.L", (0, -(32 * v + 7 * t), -8 * v))
        set_pose("Paw.L", (0, -11 * t, 0))
        set_pose("UpperArm.R", (0, -11 * v, 6 * v))
        set_pose("Head", (2 * v, -6 * v, 5 * v))
        set_pose("Spine", (0, -2 * v, 0))
        for sign, suf in ((1, ".L"), (-1, ".R")):
            set_pose("Ear" + suf, (0, sign * (5 * v - 3 * t), sign * 7 * v))
            set_pose("EarTip" + suf, (0, sign * 5 * t, sign * 6 * v))
            set_pose("Eye" + suf, (2 * v, 0, -4 * v))
        set_pose("Tail", (6 * v, 0, 12 * t))
        set_pose("TailTip", (4 * v, 0, 8 * t))
    rig.animation_data.action.name = "Hello"
    sc.frame_set(1)


def horn_limit(z):
    # Centre of the gap between each ear and horn, sampled from the A-pose in mm.
    return np.interp(z, [770, 774, 780, 789, 798, 807, 816], [178, 181, 186.5, 193, 199, 207, 216]).astype(
        "f"
    )


def trims(p):
    x, y, z = p.T
    a = abs(x)
    # Fit the horn bases above the notch at the upper ear roots.
    base = z + 0.75 * (a - 126)
    limit = horn_limit(z)
    horn = (
        ramp(805, 808, base)
        * ramp(74, 81, a)
        * (1 - ramp(limit - 0.9, limit + 0.9, a))
        * (1 - ramp(62, 81, abs(y - 5)))
    )
    horn *= ramp(770, 775, z)
    collar = (
        ramp(717, 793, z)
        * (1 - ramp(812, 838, z))
        * ramp(46, 92, a)
        * (1 - ramp(184, 247, a))
        * (1 - ramp(79, 156, abs(y)))
    )
    radial = np.hypot((a - 272 - 0.15 * (z - 686)) / 106, (z - 686) / 112)
    border = ramp(186, 245, a) * ramp(512, 565, z) * (1 - ramp(820, 855, z)) * ramp(0.86, 1.03, radial)
    return horn, collar, border


def blend(base, other, f):
    return base + (np.asarray(other) - base) * f[:, None]


def paint(p):
    x, y, z = p.T
    a, d = abs(x), -y
    # Face markings on the original surface. Distances here are in mm.
    cheek = np.hypot((a - 127) / 45, (z - 577) / 43)
    blush = (1 - ramp(0.73, 1.13, cheek)) * ramp(113, 172, d)
    muzzle = (1 - ramp(0.82, 1.22, np.hypot(x / 87, (z - 588) / 50))) * ramp(166, 193, d)
    belly = (1 - ramp(0.96, 1.05, np.hypot(x / 153, (z - 257) / 152))) * ramp(78, 130, d)
    horn, collar, border = trims(p)
    ear = ramp(187, 239, a) * ramp(502, 558, z) * (1 - ramp(821, 848, z))
    bowl = np.hypot((a - 274 - 0.15 * (z - 686)) / 103, (z - 686) / 110)
    inner = (1 - ramp(0.91, 1.01, bowl)) * ramp(189, 229, a) * (1 - ramp(30, 55, y - 0.25 * (a - 266)))
    nosew = np.interp(
        z, [587, 590, 592, 596, 604, 612, 617, 621, 625, 629, 632], [0, 5, 9, 13, 25, 32, 33, 32, 27, 15, 0]
    )
    nose = (
        (1 - ramp(-0.9, 1.3, a - nosew)) * ramp(587, 591, z) * (1 - ramp(629, 632, z)) * ramp(204, 215, d)
    )
    smilez = np.interp(
        a,
        [0, 6, 15, 26, 39, 51, 60, 68, 74, 80, 86],
        [565, 562, 559, 557, 556, 558, 561, 565, 570, 575, 575],
    )
    happy = (1 - ramp(0.85, 2.8, abs(z - smilez))) * (1 - ramp(78, 84, a))
    stem = (1 - ramp(0.55, 2.05, a)) * ramp(561, 566, z) * (1 - ramp(590, 595, z))
    line = np.maximum(happy, stem) * ramp(156, 179, d)
    eyebrow = (
        (1 - ramp(1.1, 3.4, abs(z - (754 - 0.014 * (a - 80) ** 2))))
        * ramp(59, 73, a)
        * (1 - ramp(97, 118, a))
        * ramp(116, 144, d)
    )
    u = 0.97077 * (a - 73.6) - 0.24 * (d - 124)
    v = z - 650
    h = 0.24 * (a - 73.6) + 0.97077 * (d - 124)
    r = np.hypot(u, v)
    k = v / np.maximum(r, 0.01)
    edge = r - (
        41.9 - 1.8 * np.maximum(k, 0) ** 2 - 7.4 * np.minimum(k, 0) ** 2 + 2.1 * k * u / np.maximum(r, 0.01)
    )
    socket = np.sqrt((a - 73.6) ** 2 + (d - 124) ** 2 + v**2) < 60.45
    rim = np.maximum((1 - ramp(0.3, 2.5 + 3 * ramp(0, 34, v), edge)) * ramp(23, 41, h), socket)
    feet = (1 - ramp(47, 77, z)) * ramp(76, 114, d)
    toe = np.minimum.reduce(
        [np.hypot((a - c) / w, (z - 27) / 35) for c, w in [(68, 24), (116, 26), (167, 22)]]
    )
    feet *= 1 - ramp(0.88, 1.15, toe)
    thumb = (1 - ramp(0.8, 1.08, np.hypot((a - 277) / 16, (z - 278) / 19))) * ramp(70, 82, d)
    fingers = np.minimum(np.hypot((a - 303) / 20, (y + 43) / 17), np.hypot((a - 307) / 17, (y + 7) / 15))
    paw = np.maximum(thumb, (1 - ramp(0.88, 1.15, fingers)) * (1 - ramp(256, 271, z)))
    solid = np.maximum.reduce([feet, paw, nose, line, horn, rim, eyebrow])
    coat = blend(np.array([0.209, 0.421, 0.451]), [0.294, 0.558, 0.577], ramp(420, 695, z))
    coat = blend(coat, [0.16, 0.37, 0.38], ear * 0.42)
    coat = blend(coat, [0.97, 0.795, 0.526], belly)
    coat = blend(coat, [0.485, 0.78, 0.754], muzzle)
    coat = blend(coat, [0.97, 0.214, 0.253], blush)
    coat = blend(coat, [0.42, 0.25, 0.195], inner)
    coat = blend(coat, [0.77, 0.49, 0.247], np.maximum.reduce([horn, feet, paw]))
    coat = blend(coat, [0.013, 0.009, 0.012], rim)
    coat = blend(coat, [0.044, 0.106, 0.104], eyebrow)
    coat = blend(coat, [0.072, 0.013, 0.015], line)
    coat = blend(coat, [0.89, 0.118, 0.149], nose)
    # Keep a low, rounded crown and a close velvet nap inside each ear.
    length = (31 + 14 * ramp(80, 220, z)) * (1 - 0.25 * ramp(460, 550, z))
    length += 9 * belly
    length *= 1 - 0.28 * ramp(770, 850, z) * (1 - ramp(95, 180, a))
    length *= 1 - 0.26 * ear
    length *= 1 - 0.39 * ramp(114, 192, d) * ramp(482, 560, z)
    length *= 1 - 0.59 * np.maximum(muzzle, blush)
    length *= 1 - 0.22 * ramp(104, 158, d) * ramp(604, 682, z)
    length *= 1 - 0.15 * ramp(188, 242, a) * (1 - ramp(428, 504, z))
    length += 8 * collar + 15 * border
    length *= 1 - 0.981 * inner
    length *= 1 - 0.38 * (1 - ramp(1, 14, abs(z - (754 - 0.014 * (a - 80) ** 2)))) * ramp(48, 68, a) * (
        1 - ramp(100, 120, a)
    ) * ramp(104, 144, d)
    length *= 1 - ramp(0.005, 0.42, solid)
    length *= ramp(0.5, 10, z)
    length *= 1 - 0.74 * ramp(214, 275, a) * (1 - ramp(268, 322, z))
    length *= 1 - 0.57 * (1 - ramp(59, 111, z))
    length *= 1 - 0.70 * ramp(206, 251, a) * ramp(369, 426, z) * (1 - ramp(443, 476, z))
    length *= 1 - (1 - ramp(1, 11, edge)) * ramp(20, 38, h)
    length *= 1 - 0.87 * (1 - ramp(0, 8, abs(z - smilez))) * (1 - ramp(79, 86, a)) * ramp(150, 185, d)
    rough = 0.74 - 0.50 * nose - 0.18 * horn + 0.12 * inner
    return coat.astype("f"), length.astype("f"), rough.astype("f")


def palette(body, p):
    cols, length, rough = paint(p)
    c = body.data.color_attributes.new(name="Coat", type="FLOAT_COLOR", domain="POINT")
    c.data.foreach_set("color", np.column_stack((cols, np.ones(len(cols)))).astype("f").ravel())
    base = material("Lagoon | plush", (0.22, 0.54, 0.56), 0.71)
    tree = base.node_tree
    col = tree.nodes.new("ShaderNodeVertexColor")
    col.layer_name = "Coat"
    col.location = (-480, 330)
    tree.links.new(col.outputs["Color"], tree.nodes["Principled BSDF"].inputs["Base Color"])
    tree.nodes["Principled BSDF"].inputs["Sheen Weight"].default_value = 0.15
    sheen = body.data.attributes.new(name="Roughness", type="FLOAT", domain="POINT")
    sheen.data.foreach_set("value", rough)
    finish = tree.nodes.new("ShaderNodeAttribute")
    finish.attribute_name = "Roughness"
    finish.location = (-470, 40)
    tree.links.new(finish.outputs["Fac"], tree.nodes["Principled BSDF"].inputs["Roughness"])
    # Fine tooth in the exposed suede, much finer than a strand of wool.
    tex = tree.nodes.new("ShaderNodeTexCoord")
    tex.location = (-1000, -245)
    grain = tree.nodes.new("ShaderNodeTexNoise")
    grain.location = (-740, -230)
    grain.inputs["Scale"].default_value = 590
    grain.inputs["Detail"].default_value = 2
    bump = tree.nodes.new("ShaderNodeBump")
    bump.location = (-450, -210)
    bump.inputs["Strength"].default_value = 0.22
    bump.inputs["Distance"].default_value = 0.00045
    tree.links.new(tex.outputs["Object"], grain.inputs["Vector"])
    tree.links.new(grain.outputs["Fac"], bump.inputs["Height"])
    tree.links.new(bump.outputs["Normal"], tree.nodes["Principled BSDF"].inputs["Normal"])
    body.data.materials.clear()
    body.data.materials.append(base)
    for region in ("Pupil", "Iris", "Limbus"):
        eye_shader = bpy.data.materials["Eye." + region].node_tree.nodes["Principled BSDF"]
        eye_shader.inputs["Coat Weight"].default_value = 0.44
        eye_shader.inputs["Coat Roughness"].default_value = 0.12
    for side in ("L", "R"):
        eye = bpy.data.objects["Eye." + side].data
        ca = eye.color_attributes["Iris"]
        rgb = np.empty((len(ca.data), 4), "f")
        ca.data.foreach_get("color", rgb.ravel())
        rgb[:, :3] *= [1.85, 0.72, 0.136]
        ca.data.foreach_set("color", rgb.ravel())
    return cols, length


def studio(resolution=768, samples=12):
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    sc.cycles.samples = samples
    sc.cycles.use_denoising = True
    sc.cycles.pixel_filter_type = "BLACKMAN_HARRIS"
    sc.cycles.filter_width = 1.12
    # Preserve the fine edges that the denoiser tends to erase from wispy hair.
    compositor = bpy.data.node_groups.new("Fibre detail", "CompositorNodeTree")
    sc.compositing_node_group = compositor
    compositor.interface.new_socket(name="Image", in_out="OUTPUT", socket_type="NodeSocketColor")
    layers = compositor.nodes.new("CompositorNodeRLayers")
    mix = compositor.nodes.new("ShaderNodeMix")
    mix.data_type = "RGBA"
    mix.inputs[0].default_value = 0.070
    mix.location = (330, 0)
    output = compositor.nodes.new("NodeGroupOutput")
    output.location = (600, 0)
    compositor.links.new(layers.outputs["Image"], mix.inputs[6])
    compositor.links.new(layers.outputs["Noisy Image"], mix.inputs[7])
    compositor.links.new(mix.outputs[2], output.inputs[0])
    sc.cycles.max_bounces = 5
    sc.cycles.diffuse_bounces = 2
    sc.render.resolution_percentage = 100
    sc.render.resolution_x = sc.render.resolution_y = resolution
    sc.render.hair_type = "STRAND"
    sc.render.hair_subdiv = 1
    sc.view_settings.view_transform = "AgX"
    sc.view_settings.look = "AgX - Medium High Contrast"
    sc.world = bpy.data.worlds.new("Soft fill")
    sc.world.color = (0.107, 0.119, 0.144)
    stage = bpy.data.collections.new("Portrait studio")
    sc.collection.children.link(stage)

    def place(o):
        for collection in list(o.users_collection):
            collection.objects.unlink(o)
        stage.objects.link(o)

    def aim(o, target):
        o.rotation_euler = (Vector(target) - o.location).to_track_quat("-Z", "Y").to_euler()

    bpy.ops.object.camera_add(location=(0, -3.6, 0.635))
    cam = bpy.context.object
    cam.name = "Portrait"
    sc.camera = cam
    place(cam)
    cam.data.type = "ORTHO"
    cam.data.ortho_scale = 1.13
    aim(cam, (0, 0, 0.49))
    # Continuous studio sweep for the contact shadow and warm background.
    profile = [(-9, -0.001), (0.36, -0.001)]
    for t in np.linspace(0, math.pi / 2, 48)[1:]:
        profile.append((0.36 + 0.68 * math.sin(t), 0.679 - 0.68 * math.cos(t)))
    profile.append((1.04, 5))
    surface = bpy.data.meshes.new("Studio sweep")
    surface.from_pydata(
        [(x, y, z) for y, z in profile for x in (-8, 8)],
        [],
        [(i, i + 1, i + 3, i + 2) for i in range(0, len(profile) * 2 - 2, 2)],
    )
    surface.polygons.foreach_set("use_smooth", np.ones(len(surface.polygons), bool))
    floor = bpy.data.objects.new("Warm sand", surface)
    stage.objects.link(floor)
    floor.visible_glossy = False
    floor.data.materials.append(material("Peach studio", (0.785, 0.542, 0.298), 0.94))
    # Broad key and rear grazing panels model the edges without washing out the underside.
    for name, loc, size, power, tint, gloss in [
        ("Key", (1.28, -1.1, 1.69), (1.11, 1.55), 56, (1, 0.953, 0.92), False),
        ("Fill", (-1.45, -1.3, 0.97), (1.38, 1.21), 22, (0.82, 0.921, 1), False),
        ("Rim", (-0.72, 0.53, 1.28), (0.5, 0.91), 79, (0.94, 0.982, 1), False),
        ("Warm edge", (0.86, 0.45, 1.43), (0.63, 1.10), 68, (1, 0.925, 0.785), False),
        ("Skylight", (0, 0.07, 2.18), (0.86, 0.84), 45, (1, 0.97, 0.908), False),
        ("Low return", (-0.08, -1.14, 0.19), (1.48, 0.51), 5.5, (1, 0.914, 0.782), False),
        ("Window", (0.84, -1.12, 1.55), (0.59, 0.83), 26, (1, 0.96, 0.91), True),
        ("Bounce", (-1.03, -0.96, 1.39), (0.51, 0.70), 11.5, (0.76, 0.84, 1), True),
    ]:
        bpy.ops.object.light_add(type="AREA", location=loc)
        ob = bpy.context.object
        place(ob)
        ob.name = name
        ob.data.energy = power
        ob.data.color = tint
        ob.data.shape = "ELLIPSE" if gloss else "RECTANGLE"
        ob.data.size, ob.data.size_y = size
        ob.visible_glossy = gloss
        ob.visible_diffuse = not gloss
        aim(ob, (0, -0.1, 0.59))
    floor.data.materials[0].node_tree.nodes["Principled BSDF"].inputs["Emission Color"].default_value = (
        0.46,
        0.30,
        0.155,
        1,
    )
    floor.data.materials[0].node_tree.nodes["Principled BSDF"].inputs[
        "Emission Strength"
    ].default_value = 0.015
    tree = floor.data.materials[0].node_tree
    gradient = tree.nodes.new("ShaderNodeTexCoord")
    split = tree.nodes.new("ShaderNodeSeparateXYZ")
    band = tree.nodes.new("ShaderNodeValToRGB")
    gradient.location = (-1080, 150)
    split.location = (-870, 150)
    band.location = (-660, 150)
    band.color_ramp.elements[0].position = 0.015
    band.color_ramp.elements[0].color = (0.717, 0.456, 0.208, 1)
    band.color_ramp.elements[1].position = 0.225
    band.color_ramp.elements[1].color = (0.114, 0.075, 0.042, 1)
    band.color_ramp.interpolation = "EASE"
    tree.links.new(gradient.outputs["Generated"], split.inputs[0])
    tree.links.new(split.outputs[2], band.inputs[0])
    # Reduce the orange colour cast from the seamless backdrop on indirect rays.
    ray = tree.nodes.new("ShaderNodeLightPath")
    ray.location = (-870, -160)
    bounce = tree.nodes.new("ShaderNodeMixRGB")
    bounce.location = (-388, 100)
    bounce.inputs[1].default_value = (0.164, 0.133, 0.096, 1)
    tree.links.new(ray.outputs["Is Camera Ray"], bounce.inputs[0])
    tree.links.new(band.outputs[0], bounce.inputs[2])
    tree.links.new(bounce.outputs[0], tree.nodes["Principled BSDF"].inputs["Base Color"])
    return sc


def unit(v):
    return v / np.maximum(np.linalg.norm(v, axis=1, keepdims=True), 1.0e-10)


def groom(body, p, colors, length, number):
    rng = np.random.default_rng(173)
    mesh = body.data
    tris = np.empty((len(mesh.polygons), 3), "i")
    mesh.loops.foreach_get("vertex_index", tris.ravel())
    a, b, c = (p[i] for i in tris.T)
    area = np.linalg.norm(np.cross(b - a, c - a), axis=1)
    mean = length[tris].mean(axis=1)
    field = area * (mean > 1) * np.where(mean < 13, 1.8, 1)
    horn, collar, border = trims(p)
    # A triangle touching the horn material is never a hair emitter.
    forbidden = np.any(horn[tris] > 0, axis=1)
    field[forbidden] = 0
    field *= 1 + 1.9 * collar[tris[:, 0]] + 1.55 * border[tris[:, 0]]
    prob = field.cumsum()
    idx = np.searchsorted(prob, rng.uniform(0, prob[-1], number))
    faces = tris[idx]
    del a, b, c, tris, area, mean, field, prob
    mix = rng.exponential(size=(number, 3)).astype("f")
    mix /= mix.sum(axis=1, keepdims=True)

    def sample(arr):
        return np.einsum("ij,ijk->ik", mix, arr[faces])

    sizes = sample(length[:, None])[:, 0]
    active = sizes > 1
    sizes, faces, mix = sizes[active], faces[active], mix[active]
    n = len(faces)
    root = sample(p)
    rgb = sample(colors)
    normals = np.empty((len(mesh.vertices), 3), "f")
    mesh.vertices.foreach_get("normal", normals.ravel())
    norm = unit(sample(normals))
    x, y, z = root.T
    ax = abs(x)
    s = np.sign(x)
    # Comb the face out from the bridge, the body downwards and the paws along each limb.
    head = ramp(440, 530, z)
    face = head * ramp(35, 164, -y)
    arm = ramp(190, 245, ax) * (1 - ramp(409, 470, z))
    ear = ramp(186, 240, ax) * head
    brow = ramp(597, 715, z)
    comb = np.zeros_like(root)
    comb[:, 0] = s * (0.17 + 0.62 * arm + 0.65 * face + 0.63 * ear) * ramp(0, 54, ax)
    comb[:, 1] = 0.38 * head - 0.55 * (1 - head) - 0.16 * ear
    comb[:, 2] = -1 + 0.76 * face + 0.46 * arm + ear * 1.16
    comb[:, 2] += face * (brow * 0.92 - 0.51 * (1 - brow))
    comb[:, 2] -= 0.92 * face * np.exp(-(((z - 495) / 60) ** 2))
    # Keep the short pile flowing away from the eyelids.
    u = ax - 85
    v = z - 650
    ring = face * np.exp(-(((np.hypot(u, v) - 47) / 19) ** 2))
    comb[:, 0] += s * u / 26 * ring
    comb[:, 2] += v / 32 * ring
    # The forehead opens into two arcs above the eyes; the muzzle sweeps out from the nose.
    bridge = face * ramp(613, 668, z) * (1 - ramp(740, 820, z))
    arc = np.column_stack((s * ramp(0, 90, ax), np.full(n, 0.12), 1.22 - 1.86 * ramp(38, 145, ax)))
    comb = blend(comb, arc, bridge * ramp(48, 83, np.hypot(u, v)))
    muzzle = face * (1 - ramp(66, 106, ax)) * ramp(543, 582, z) * (1 - ramp(600, 630, z))
    comb = blend(comb, np.column_stack((s * ramp(0, 30, ax), np.full(n, -0.1), (ax - 65) / 105)), muzzle)
    # Radial short nap on the rose cheek patches.
    blush = face * (1 - ramp(30, 52, np.hypot(ax - 127, z - 577)))
    cheek = np.column_stack((s * (ax - 119) / 40, np.full(n, -0.18), (z - 589) / 44))
    comb = blend(comb, cheek, blush * 0.81)
    # Spread the bib below the collar and let the tips return towards the midline.
    bib = ramp(62, 120, -y) * (1 - ramp(140, 191, ax)) * (1 - head) * ramp(35, 145, z)
    flow = np.column_stack(
        (x / 114 * (1.16 * ramp(133, 366, z) - 0.52), np.full(n, -0.10), np.full(n, -1.0))
    )
    comb = blend(comb, flow, bib)
    _, collar, border = trims(root)
    # Comb parallel to the horn boundary and fan out at the tips of the ears.
    comb = blend(comb, np.column_stack((s * 0.88, -0.28 * np.ones(n), -0.58 * np.ones(n))), collar)
    comb = blend(
        comb, np.column_stack((s * (z - 673) / 115, -0.42 * np.ones(n), -(ax - 275) / 112)), border
    )
    noise = np.column_stack(
        (
            np.sin(x * 0.09 + y * 0.081 + z * 0.07),
            np.cos(x * 0.13 - z * 0.075),
            np.sin(x * 0.064 - y * 0.105),
        )
    )
    # Adjacent strands follow broad waves. Only the outer hairs break from the lay.
    layer = rng.random(n)
    guard_hair = (layer > 0.928).astype("f") * ramp(10, 26, sizes)
    undercoat = (layer < 0.42).astype("f")
    comb += 0.087 * noise + (0.057 + 0.13 * guard_hair[:, None]) * rng.normal(size=(n, 3))
    trim = np.maximum(collar, border)
    comb += 0.073 * trim[:, None] * rng.standard_normal((n, 3))
    tangent = unit(comb - norm * (comb * norm).sum(axis=1, keepdims=True))
    side = np.cross(norm, tangent)
    jitter = rng.standard_normal((n, 3)).astype("f")
    sizes *= np.clip(1 + 0.114 * jitter[:, 0], 0.66, 1.32)
    sizes *= 1 - 0.374 * undercoat + 0.36 * guard_hair
    # Trim the inner lip before long tips can stray across the suede.
    bowl = np.hypot((ax - 274 - 0.15 * (z - 686)) / 103, (z - 686) / 110)
    ear_lip = ear * (1 - ramp(22, 62, y - 0.25 * (ax - 266)))
    sizes *= 1 - 0.80 * ear_lip * (1 - ramp(0.95, 1.21, bowl))
    sizes = np.minimum(sizes, 82)
    sizes = np.minimum(sizes, z * 1.1 + 0.65)
    # Limit even the long guard hairs with the distance to the actual horn faces.
    from mathutils.bvhtree import BVHTree

    ids = np.flatnonzero((z > 648) & (ax < 334))
    tri = np.empty((len(mesh.polygons), 3), "i")
    mesh.loops.foreach_get("vertex_index", tri.ravel())
    guard = BVHTree.FromPolygons(p, tri[forbidden], all_triangles=True)
    distances = np.array([guard.find_nearest(pt)[-1] for pt in root[ids]])
    sizes[ids] = np.minimum(sizes[ids], 0.63 * distances)
    # Leave a clean edge in front view, including the fine hairs on the brow.
    bound = np.maximum.reduce(
        [
            0.8 * (805 - z - 0.75 * (ax - 126)),
            74 - ax,
            ax - horn_limit(z),
            770 - z,
        ]
    )
    sizes = np.minimum(sizes, np.maximum(0, bound) * 0.62)
    del guard, tri
    rgb *= np.clip(
        1.21 + 0.158 * jitter[:, 1:2] + 0.24 * guard_hair[:, None] - 0.21 * undercoat[:, None], 0.61, 1.72
    )
    rgb *= (1 + 0.145 * face + 0.095 * bib + 0.19 * blush)[:, None]
    rgb = np.clip(rgb, 0, 1.65)
    # Store each point in a local orthonormal frame on its root triangle.
    origin = p[faces[:, 0]]
    t = unit(p[faces[:, 1]] - origin)
    normal = unit(np.cross(t, p[faces[:, 2]] - origin))
    basis = np.stack((t, np.cross(normal, t), normal), axis=2)
    points = np.empty((n, 5, 3), "f")
    coords = np.empty_like(points)
    widths = np.empty((n, 5), "f")
    lift = np.clip(0.85 + 0.10 * jitter[:, 2:3], 0.55, 1.1)
    lift += (0.18 * trim + 0.16 * undercoat + 0.125 * guard_hair - 0.18 * face + 0.25 * blush)[:, None]
    rad = np.clip(0.209 + 0.027 * rng.normal(size=n), 0.12, 0.31)
    rad *= (1 + 0.17 * undercoat - 0.16 * guard_hair) * (0.82 + 0.18 * ramp(2, 18, sizes))
    bend = 0.039 * jitter[:, 0:1] + 0.069 * noise[:, 1:2]
    for i, f in enumerate([0, 0.24, 0.5, 0.77, 1]):
        delta = norm * (lift * (1.33 * f - 0.76 * f * f) - 0.03) + tangent * (0.53 * f + 0.35 * f * f)
        delta += side * (bend * f * f + 0.014 * math.sin(f * 5.1) * jitter[:, 2:3])
        loc = root + delta * sizes[:, None]
        points[:, i] = loc * 0.001
        coords[:, i] = np.einsum("ij,ijk->ik", loc - origin, basis) * 0.001
        widths[:, i] = rad * (1 - 0.925 * f**1.47) * 0.001
    # Exclude sub-millimetre remnants and verify clearance of the complete spline.
    reach = np.linalg.norm(points[ids] * 1000 - root[ids, None, :], axis=2).max(axis=1)
    valid = sizes > 1
    valid[ids] &= reach + 0.65 < distances
    faces, coords, points, widths, rgb = (arr[valid] for arr in (faces, coords, points, widths, rgb))
    n = len(faces)
    assert not np.any(horn[faces] > 0)
    print("Horn exclusion checked", n, flush=True)
    hair = bpy.data.hair_curves.new("Combed plush")
    hair.add_curves([5] * n)
    hair.set_types(type="CATMULL_ROM")
    hair.attributes["position"].data.foreach_set("vector", points.ravel())
    for key, typ, domain, values in [
        ("radius", "FLOAT", "POINT", widths),
        ("Frame", "FLOAT_VECTOR", "POINT", coords),
        ("Triangle", "FLOAT_VECTOR", "CURVE", faces),
        ("Fiber", "FLOAT_VECTOR", "CURVE", rgb),
    ]:
        attr = hair.attributes.new(key, typ, domain)
        attr.data.foreach_set("value" if typ == "FLOAT" else "vector", values.astype("f").ravel())
    coat = bpy.data.objects.new("Plush • surface fur", hair)
    bpy.context.scene.collection.objects.link(coat)
    coat.parent = body.parent
    mat = material("Silk | fine fur", (0.23, 0.52, 0.54), 0.72)
    tree = mat.node_tree
    fiber = tree.nodes.new("ShaderNodeAttribute")
    fiber.attribute_name = "Fiber"
    fiber.location = (-990, 495)
    strand = tree.nodes.new("ShaderNodeHairInfo")
    strand.location = (-1000, 40)
    fade = tree.nodes.new("ShaderNodeMapRange")
    fade.location = (-775, 80)
    fade.inputs["To Min"].default_value = 0.48
    fade.inputs["To Max"].default_value = 1.51
    tree.links.new(strand.outputs["Intercept"], fade.inputs["Value"])
    dye = tree.nodes.new("ShaderNodeVectorMath")
    dye.operation = "SCALE"
    dye.location = (-545, 420)
    tree.links.new(fiber.outputs["Color"], dye.inputs[0])
    tree.links.new(fade.outputs[0], dye.inputs["Scale"])
    bsdf = tree.nodes["Principled BSDF"]
    bsdf.location = (-270, 445)
    tree.links.new(dye.outputs[0], bsdf.inputs["Base Color"])
    bsdf.inputs["Specular IOR Level"].default_value = 0.24
    bsdf.inputs["Sheen Weight"].default_value = 0.14
    scatter = tree.nodes.new("ShaderNodeBsdfTranslucent")
    scatter.location = (-272, -28)
    tree.links.new(dye.outputs[0], scatter.inputs["Color"])
    mix = tree.nodes.new("ShaderNodeMixShader")
    mix.location = (77, 377)
    mix.inputs[0].default_value = 0.19
    tree.links.new(bsdf.outputs[0], mix.inputs[1])
    tree.links.new(scatter.outputs[0], mix.inputs[2])
    output = tree.nodes["Material Output"]
    output.location = (339, 381)
    tree.links.new(mix.outputs[0], output.inputs["Surface"])
    hair.materials.append(mat)
    attach(coat, body)
    print("Fur strands", n, flush=True)
    return coat


def attach(coat, body):
    # Reconstruct each sample in its moving triangle frame, after skinning.
    graph = bpy.data.node_groups.new("Follow skinned triangles", "GeometryNodeTree")
    for direction in ["INPUT", "OUTPUT"]:
        graph.interface.new_socket(name="Geometry", in_out=direction, socket_type="NodeSocketGeometry")

    def node(typ, x, y):
        nd = graph.nodes.new(typ)
        nd.location = (x, y)
        return nd

    link = graph.links.new
    src = node("NodeGroupInput", -1220, 480)
    target = node("NodeGroupOutput", 1690, 400)
    obj = node("GeometryNodeObjectInfo", -1230, 50)
    obj.transform_space = "RELATIVE"
    obj.inputs["Object"].default_value = body

    def components(key, x, y):
        nd = node("GeometryNodeInputNamedAttribute", x, y)
        nd.data_type = "FLOAT_VECTOR"
        nd.inputs["Name"].default_value = key
        split = node("ShaderNodeSeparateXYZ", x + 220, y)
        link(nd.outputs[0], split.inputs[0])
        return split.outputs

    triangle = components("Triangle", -1260, -345)
    local = components("Frame", 85, -685)
    pos = node("GeometryNodeInputPosition", -970, -152)
    verts = []
    for i in range(3):
        sm = node("GeometryNodeSampleIndex", -720, 180 - 280 * i)
        sm.data_type = "FLOAT_VECTOR"
        sm.domain = "POINT"
        link(obj.outputs["Geometry"], sm.inputs["Geometry"])
        link(pos.outputs[0], sm.inputs["Value"])
        link(triangle[i], sm.inputs["Index"])
        verts.append(sm.outputs[0])

    def vec(op, x, y, a, b=None):
        nd = node("ShaderNodeVectorMath", x, y)
        nd.operation = op
        link(a, nd.inputs[0])
        if b is not None:
            link(b, nd.inputs["Scale"] if op == "SCALE" else nd.inputs[1])
        return nd.outputs[0]

    a, b, c = verts
    ab = vec("SUBTRACT", -470, 60, b, a)
    ac = vec("SUBTRACT", -470, -205, c, a)
    tangent = vec("NORMALIZE", -226, 75, ab)
    cross = vec("CROSS_PRODUCT", -225, -205, ab, ac)
    normal = vec("NORMALIZE", 10, -205, cross)
    bitangent = vec("CROSS_PRODUCT", 240, 0, normal, tangent)
    result = a
    for i, direction in enumerate([tangent, bitangent, normal]):
        offset = vec("SCALE", 490, 103 - 224 * i, direction, local[i])
        result = vec("ADD", 712 + i * 210, 275 - 110 * i, result, offset)
    # Evaluate a smaller subset of splines in the interactive viewport.
    delete = node("GeometryNodeDeleteGeometry", -320, 650)
    delete.domain = "CURVE"
    isview = node("GeometryNodeIsViewport", -950, 760)
    index = node("GeometryNodeInputIndex", -1270, 620)
    limit = node("ShaderNodeMath", -920, 610)
    limit.operation = "GREATER_THAN"
    limit.inputs[1].default_value = 49000
    link(index.outputs[0], limit.inputs[0])
    condition = node("FunctionNodeBooleanMath", -650, 690)
    condition.operation = "AND"
    link(isview.outputs[0], condition.inputs[0])
    link(limit.outputs[0], condition.inputs[1])
    link(src.outputs[0], delete.inputs[0])
    link(condition.outputs[0], delete.inputs["Selection"])
    move = node("GeometryNodeSetPosition", 1410, 438)
    link(delete.outputs[0], move.inputs[0])
    link(result, move.inputs["Position"])
    link(move.outputs[0], target.inputs[0])
    coat.modifiers.new("Surface attachment", "NODES").node_group = graph


def game_copy(body, rig, path):
    # This runs on a disposable copy. Keep the full-resolution emitter for the groom.
    sc = bpy.context.scene
    sc.frame_set(1)
    rig.data.pose_position = "REST"
    activate(body)
    mod = body.modifiers.new("Lightweight body", "DECIMATE")
    mod.ratio = 0.115
    bpy.ops.object.modifier_move_to_index(modifier=mod.name, index=0)
    bpy.ops.object.modifier_apply(modifier=mod.name)
    bpy.ops.object.vertex_group_limit_total(group_select_mode="ALL", limit=4)
    bpy.ops.object.vertex_group_normalize_all(lock_active=False)
    rig.data.pose_position = "POSE"
    for o in (rig, body, bpy.data.objects["Eye.L"], bpy.data.objects["Eye.R"]):
        o.select_set(True)
    bpy.context.view_layer.objects.active = rig
    bpy.context.view_layer.update()
    bpy.ops.export_scene.gltf(
        filepath=str(path),
        export_format="GLB",
        use_selection=True,
        export_skins=True,
        export_normals=True,
        export_texcoords=False,
        export_vertex_color="MATERIAL",
        export_morph=False,
        export_animations=True,
        export_animation_mode="ACTIONS",
        export_bake_animation=True,
        export_force_sampling=True,
        export_frame_range=True,
        export_optimize_animation_size=True,
    )


OUT = SRC / "plush_groom"
BLEND = OUT / "round_plush.blend"


def setup():
    OUT.mkdir(exist_ok=True)
    bpy.ops.wm.open_mainfile(filepath=str(SRC / "refined_ears/round_ears.blend"))
    body = bpy.data.objects["RoundMonster"]
    assert len(body.data.polygons) == 1998774 and len(bpy.context.scene.objects) == 3
    rig = armature()
    p, e = geometry(body)
    weights(body, p, e, rig)
    pose_test(rig)
    cols, length = palette(body, p)
    coat = groom(body, p, cols, length, 840000)
    coat["notes"] = "Rest triangle indices refer to RoundMonster. Preserve vertex order."
    rig["notes"] = "Frame 1 = A pose. Play Hello on frames 1–73 at 24 fps."
    sc = studio(1440, 36)
    sc.render.fps = 24
    sc.frame_set(1)
    sc.render.filepath = "//renders/frame_"
    sc.render.image_settings.file_format = "PNG"
    for ob in bpy.data.collections["Portrait studio"].objects:
        ob.hide_set(True)
    activate(rig)
    for area in bpy.context.screen.areas:
        if area.type == "VIEW_3D":
            space = area.spaces.active
            space.region_3d.view_perspective = "ORTHO"
            space.region_3d.view_rotation = Quaternion((1, 0, 0), math.pi / 2)
            space.region_3d.view_location = Vector((0, 0, 0.49))
            space.region_3d.view_distance = 1.70
            space.shading.type = "SOLID"
            space.shading.color_type = "MATERIAL"
            space.overlay.show_floor = False
            space.overlay.show_relationship_lines = False
    bpy.context.preferences.filepaths.save_version = 0
    bpy.ops.wm.save_as_mainfile(filepath=str(BLEND), compress=True)


def stills():
    bpy.ops.wm.open_mainfile(filepath=str(BLEND))
    sc = bpy.context.scene

    def render(name, frame, angle, scale, z, w, h, samples):
        sc.frame_set(frame)
        cam = sc.camera
        theta = math.radians(angle)
        tx = 0.13 if name == "ear_angle" else 0
        cam.location = (tx + 3.6 * math.sin(theta), -3.6 * math.cos(theta), z + 0.145)
        cam.rotation_euler = (Vector((tx, 0, z)) - cam.location).to_track_quat("-Z", "Y").to_euler()
        cam.data.ortho_scale = scale
        sc.render.resolution_x = w
        sc.render.resolution_y = h
        sc.cycles.samples = samples
        sc.render.filepath = str(OUT / (name + ".png"))
        bpy.ops.render.render(write_still=True)

    render("portrait", 1, 0, 1.13, 0.49, 1440, 1440, 36)
    render("ears", 1, 0, 0.937, 0.723, 1440, 840, 24)
    render("ear_angle", 1, 43, 0.68, 0.724, 980, 796, 18)
    render("wave", 24, 0, 1.13, 0.49, 960, 960, 18)
    render("quarter", 1, 34, 1.13, 0.49, 880, 880, 16)


def export():
    bpy.ops.wm.open_mainfile(filepath=str(BLEND))
    bpy.data.objects.remove(bpy.data.objects["Plush • surface fur"], do_unlink=True)
    game_copy(bpy.data.objects["RoundMonster"], bpy.data.objects["RoundRig"], OUT / "round_skin.glb")


if __name__ == "__main__":
    if "--existing" not in sys.argv:
        setup()
    if "--review" in sys.argv:
        stills()
    if "--glb" in sys.argv:
        export()
