"""Fit the lids, nose and smile to the groomed Tripo body. All offsets are in mm."""

import math
import sys
from pathlib import Path

import bpy
import numpy as np
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_round_plush import BLEND as SOURCE
from build_round_plush import activate, unit
from sculpt_round_eyes import C, S, geometry, lid_coords
from sculpt_round_tripo import SRC, ramp

OUT = SRC / "plush_face"
BLEND = OUT / "round_plush.blend"
EYE_OFFSET = (6.5, 3, -6.0)


def bell(t):
    return np.exp(-t * t)


def sculpt(p):
    x, y, z = p.T
    a, d = abs(x), -y
    s = np.sign(x)
    u, v, h, r = lid_coords(p)
    ball = np.hypot(r, h)
    k = v / np.maximum(r, 0.01)
    edge = r - (
        41.9 - 1.8 * np.maximum(k, 0) ** 2 - 7.4 * np.minimum(k, 0) ** 2 + 2.1 * k * u / np.maximum(r, 0.01)
    )
    # Move the seats and their eyes together, fading into the bridge and the temples.
    influence = (1 - ramp(62, 94, ball)) * ramp(0, 11, a)
    move = np.column_stack(
        (s * EYE_OFFSET[0], np.full(len(p), EYE_OFFSET[1]), np.full(len(p), EYE_OFFSET[2]))
    )
    q = p + move * influence[:, None]
    # Slide the rims over the globe, preserving the socket radius.
    near = ramp(18, 38, h) * (1 - ramp(4, 30, abs(edge)))
    up = ramp(-0.15, 0.76, k)
    dv = near * (3.6 * up + 3.15 * ramp(0.04, 0.74, -k) - 1.65 * u / 45)
    du = near * (1.4 * u / 42)
    dh = np.sqrt(np.maximum(0, h * h - 2 * u * du - du * du - 2 * v * dv - dv * dv)) - abs(h)
    # Rounded upper lid followed by a soft fold into the brow.
    ridge = (2.7 + 6 * up) * bell((edge - 9) / 10.5) - 2.25 * up * bell((edge - 25) / 8)
    fold = ramp(23, 40, h) * ramp(60, 64, ball) * (1 - ramp(33, 47, abs(edge)))
    dh += ridge * fold
    q[:, 0] += s * (C * du + S * dh)
    q[:, 1] -= C * dh - S * du
    q[:, 2] += dv
    # Give the two muzzle pads volume and sink a curved seam between lips and chin.
    front = ramp(149, 182, d) * ramp(62, 78, ball)
    line = np.interp(
        a,
        [0, 6, 15, 26, 39, 51, 60, 68, 74, 80, 86],
        [565, 562, 559, 557, 556, 558, 561, 565, 570, 575, 575],
    )
    smile = bell((z - line) / 5.0) * (1 - ramp(72, 87, a))
    corner = bell((a - 77) / 13) * bell((z - 575) / 10)
    pad = bell((a - 36) / 33) * bell((z - 582) / 23)
    chin = bell(a / 91) * bell((z - 529) / 30)
    philtrum = bell(a / 5) * bell((z - 580) / 17)
    nose = bell(a / 31) * bell((z - 612) / 19) * ramp(204, 221, d)
    wing = bell((a - 17) / 6) * bell((z - 603) / 4) * ramp(210, 218, d)
    cheeks = bell((a - 124) / 41) * bell((z - 579) / 38)
    depth = (
        6.8 * pad
        - 4.1 * smile
        - 3.3 * corner
        - 5.6 * chin
        - 2 * philtrum
        + 6.1 * nose
        - 1.15 * wing
        + 5.6 * cheeks
    )
    # Shallow roll of the lower lip catches light below the inset smile.
    lower = bell((z - line + 6) / 6.8) * (1 - ramp(58, 77, a))
    depth += 1.25 * lower
    q[:, 1] -= front * depth
    q[:, 0] += front * (x * 0.12 * bell(a / 48) * bell((z - 611) / 19) + s * 1.9 * pad)
    q[:, 2] += front * (
        (3.2 - 0.07 * (z - 614)) * bell(a / 42) * bell((z - 615) / 19)
        + bell((z - 567) / 21) * (4.1 * bell((a - 75) / 17) - 3.1 * bell((a - 34) / 24))
        + 3 * cheeks
    )
    # Shorter, more saturated pile at the lip seam and in the upper lid fold.
    orbit = ramp(18, 37, h) * bell((edge - 2) / 13) * (0.23 + 0.42 * up)
    # The thin welt below the nose and the lip recess use a dark, dense nap.
    welt = bell((z - 632 + 0.014 * a * a) / 3.4) * ramp(195, 208, d) * (1 - ramp(22, 35, a))
    tint = 1 - orbit - front * (0.53 * smile + 0.16 * corner + 0.27 * wing + 0.54 * welt + 0.12 * philtrum)
    trim = 1 - orbit * 0.54 - front * (0.43 * smile + 0.34 * corner + 0.16 * chin + 0.19 * pad)
    fixed = (z >= 777) | (z <= 465) | (d <= 40) | (a >= 199)
    q[fixed] = p[fixed]
    tint[fixed] = 1
    trim[fixed] = 1
    return q, tint, trim


def eye_fit(rig):
    sclera = bpy.data.materials["Eye.Sclera"].node_tree.nodes["Principled BSDF"]
    sclera.inputs["Base Color"].default_value = (0.31, 0.259, 0.219, 1)
    activate(rig)
    bpy.ops.object.mode_set(mode="EDIT")
    for sign, side in [(1, "L"), (-1, "R")]:
        name = "Eye." + side
        change = Vector((sign * EYE_OFFSET[0], *EYE_OFFSET[1:])) / 1000
        bone = rig.data.edit_bones[name]
        bone.head += change
        bone.tail += change
        eye = bpy.data.objects[name]
        eye.location += change
        eye.rotation_euler.z += sign * math.radians(1.55)
        eye.rotation_euler.x -= math.radians(1.55)
        iris = eye.data.color_attributes["Iris"]
        dye = np.empty((len(iris.data), 4), "f")
        iris.data.foreach_get("color", dye.ravel())
        dye[:, :3] *= (1.14, 1.10, 0.79)
        iris.data.foreach_set("color", dye.ravel())
        # Expand the pupil and iris arcs while retaining the spherical eyeball.
        p, _ = geometry(eye)
        angles = np.arctan2(np.hypot(p[:, 0], p[:, 2]), -p[:, 1])
        phi = angles * (1 + 0.111 * (1 - ramp(0.62, 1.22, angles)))
        scale = np.sin(phi) / np.maximum(np.sin(angles), 1e-6)
        p[:, 0] *= scale
        p[:, 2] *= scale
        p[:, 1] = -59.5 * np.cos(phi)
        eye.data.vertices.foreach_set("co", (p * 0.001).astype("f").ravel())
        eye.data.update()
    bpy.ops.object.mode_set(mode="OBJECT")


def follow(coat, q, tint, trim):
    data = coat.data
    n = len(data.curves)
    idx = np.empty((n, 3), "f")
    data.attributes["Triangle"].data.foreach_get("vector", idx.ravel())
    idx = idx.astype(int)
    rgb = np.empty((n, 3), "f")
    data.attributes["Fiber"].data.foreach_get("vector", rgb.ravel())
    rgb *= tint[idx].mean(1)[:, None]
    data.attributes["Fiber"].data.foreach_set("vector", rgb.ravel())
    local = np.empty((n, 5, 3), "f")
    data.attributes["Frame"].data.foreach_get("vector", local.ravel())
    local += (local - local[:, :1]) * (trim[idx].mean(1) - 1)[:, None, None]
    data.attributes["Frame"].data.foreach_set("vector", local.ravel())
    # Rebuild the resting curve positions in their original triangle frames.
    origin = q[idx[:, 0]]
    t = unit(q[idx[:, 1]] - origin)
    normal = unit(np.cross(t, q[idx[:, 2]] - origin))
    basis = np.stack((t, np.cross(normal, t), normal), axis=2)
    points = np.einsum("njk,nik->nij", basis, local) + origin[:, None, :] * 0.001
    data.attributes["position"].data.foreach_set("vector", points.astype("f").ravel())


def build(save=True):
    bpy.ops.wm.open_mainfile(filepath=str(SOURCE))
    sc = bpy.context.scene
    sc.frame_set(1)
    body = bpy.data.objects["RoundMonster"]
    p, _ = geometry(body)
    q, tint, trim = sculpt(p)
    body.data.vertices.foreach_set("co", (q * 0.001).astype("f").ravel())
    attr = body.data.color_attributes["Coat"]
    colors = np.empty((len(p), 4), "f")
    attr.data.foreach_get("color", colors.ravel())
    colors[:, :3] *= tint[:, None]
    attr.data.foreach_set("color", colors.ravel())
    body.data.update()
    eye_fit(bpy.data.objects["RoundRig"])
    # Keep the window reflections, soften the saturated reflected cheek colour in the pupils.
    tree = bpy.data.materials["Silk | fine fur"].node_tree
    ray = tree.nodes.new("ShaderNodeLightPath")
    ray.location = (-1490, 820)
    bounce = tree.nodes.new("ShaderNodeMixRGB")
    bounce.location = (-751, 842)
    bounce.inputs[2].default_value = (0.064, 0.077, 0.085, 1)
    dye = next(n for n in tree.nodes if n.type == "VECT_MATH" and n.operation == "SCALE")
    tree.links.new(ray.outputs["Is Glossy Ray"], bounce.inputs[0])
    tree.links.new(dye.inputs[0].links[0].from_socket, bounce.inputs[1])
    tree.links.new(bounce.outputs[0], dye.inputs[0])
    follow(bpy.data.objects["Plush • surface fur"], q, tint, trim)
    sc.frame_set(1)
    if save:
        OUT.mkdir(exist_ok=True)
        bpy.context.preferences.filepaths.save_version = 0
        bpy.ops.wm.save_as_mainfile(filepath=str(BLEND), compress=True)
    return sc


def view(sc, path, angle=0, w=1050, h=730, samples=18, scale=0.5):
    cam = sc.camera
    theta = math.radians(angle)
    target = Vector((0, -0.152, 0.618))
    cam.location = target + Vector((3.6 * math.sin(theta), -3.6 * math.cos(theta), 0.145))
    cam.rotation_euler = (target - cam.location).to_track_quat("-Z", "Y").to_euler()
    cam.data.ortho_scale = scale
    sc.render.resolution_x = w
    sc.render.resolution_y = h
    sc.cycles.samples = samples
    sc.render.filepath = str(path)
    bpy.ops.render.render(write_still=True)


if __name__ == "__main__":
    if "--existing" not in sys.argv:
        build()
    if "--review" in sys.argv:
        bpy.ops.wm.open_mainfile(filepath=str(BLEND))
        scene = bpy.context.scene
        scene.render.resolution_x = scene.render.resolution_y = 1280
        scene.cycles.samples = 24
        scene.render.filepath = str(OUT / "portrait.png")
        bpy.ops.render.render(write_still=True)
        view(scene, OUT / "face.png", samples=24)
        view(scene, OUT / "angle.png", 35, 900, 626)
        scene.frame_set(24)
        scene.camera.location = (0, -3.6, 0.635)
        scene.camera.rotation_euler = (
            (Vector((0, 0, 0.49)) - scene.camera.location).to_track_quat("-Z", "Y").to_euler()
        )
        scene.camera.data.ortho_scale = 1.13
        scene.render.resolution_x = scene.render.resolution_y = 900
        scene.cycles.samples = 14
        scene.render.filepath = str(OUT / "wave.png")
        bpy.ops.render.render(write_still=True)
    if "--clay" in sys.argv:
        from refine_tripo import material

        for source, label in [(SOURCE, "before"), (BLEND, "after")]:
            bpy.ops.wm.open_mainfile(filepath=str(source))
            scene = bpy.context.scene
            bpy.data.objects["Plush • surface fur"].hide_render = True
            scene.view_layers[0].material_override = material("Clay", (0.47, 0.47, 0.47), 0.79)
            scene.render.use_compositing = False
            for angle in (0, 35):
                view(scene, OUT / f"clay_{label}_{angle}.png", angle, 800, 560, 7, 0.43)
