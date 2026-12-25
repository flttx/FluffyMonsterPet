"""Refine the ears on the unbound round monster with independent eyes.
Blender 5.2, run headless with -- --review for matched ear renders.
"""

import math
import sys
from pathlib import Path

import bpy
import numpy as np
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
import refine_tripo
from sculpt_round_eyes import geometry, material, validate
from sculpt_round_tripo import SRC, ramp, relax

SOURCE = SRC / "separate_eyes/round_eyes.blend"
OUT = SRC / "refined_ears"


def shape_ears(p, e):
    x, y, z = p.T
    a = abs(x)
    # Keep the cheek, horns and back of the head fixed.
    gate = ramp(182, 246, a) * ramp(485, 526, z) * (1 - ramp(823, 855, z)) * ramp(-95, -49, y)
    gate *= 1 - (1 - ramp(202, 228, a)) * ramp(756, 779, z)
    u, v = a - 268 - 0.095 * (z - 675), z - 675
    r = np.hypot(u / 130, v / 148)
    plane = 0.25 * (a - 266)
    front = 1 - ramp(9, 54, y - plane)
    # Compress the back, gently cup the inner ear and roll its rim forward.
    top = ramp(-20, 89, v)
    y[:] -= (0.39 - 0.13 * front) * (y - plane) * gate
    y[:] += gate * front * (14 * (1 - ramp(0.15, 0.86, r)) - 10 * np.exp(-(((r - 0.822) / 0.115) ** 2)))
    flare = gate * front * (1 - ramp(0.62, 1.04, r))
    x[:] += np.sign(x) * (u * 0.035 * flare + gate * 0.049 * v)
    z[:] += v * (0.024 + 0.081 * top) * flare + gate * (10 - 0.065 * v + 0.033 * (a - 285))
    # Thin the upper root fold and round the lower attachment.
    base = np.exp(-(((a - 219) / 34) ** 2)) * gate
    z[:] += base * (2 * ramp(683, 758, z) + 9 * (1 - ramp(550, 625, z)))
    y[:] += 12 * base * front * ramp(671, 720, z) * (1 - ramp(733, 793, z))
    root = (
        ramp(181, 215, a)
        * (1 - ramp(226, 268, a))
        * ramp(652, 694, z)
        * (1 - ramp(756, 791, z))
        * ramp(-89, -35, y)
        * (1 - ramp(26, 56, y))
    )
    relax(p, e, np.maximum(gate * 0.42, root), 230)
    return p


def ear_views(folder, shaded=False):
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    sc.cycles.samples = 10
    sc.cycles.use_denoising = True
    sc.world = bpy.data.worlds.new("Neutral")
    sc.world.color = (0.55, 0.505, 0.444)
    sc.render.resolution_percentage = 100
    sc.view_settings.view_transform = "AgX"
    sc.view_settings.look = "AgX - Medium High Contrast"
    if not shaded:
        sc.view_layers[0].material_override = material("ClayEar", (0.57, 0.542, 0.503))
    bpy.ops.object.camera_add()
    cam = bpy.context.object
    sc.camera = cam
    cam.data.type = "ORTHO"

    def aim(o, position, target):
        o.location = position
        o.rotation_euler = (Vector(target) - o.location).to_track_quat("-Z", "Y").to_euler()

    for x, y, z, size, w in [
        (-0.76, -1.3, 1.72, 1.12, 40),
        (1, -0.7, 0.97, 1.28, 11),
        (0.3, 1, 1.6, 0.94, 56),
    ]:
        bpy.ops.object.light_add(type="AREA")
        light = bpy.context.object
        light.data.energy = w
        light.data.size = size
        light.data.shape = "DISK"
        light.visible_glossy = not shaded
        aim(light, (x, y, z), (0, 0, 0.65))
    if shaded:
        for x, y, z, size, w in [(-0.41, -1.02, 1.46, 0.4, 9), (0.58, -0.92, 1.18, 0.2, 3.2)]:
            bpy.ops.object.light_add(type="AREA")
            light = bpy.context.object
            light.data.energy = w
            light.data.size = size
            light.data.shape = "DISK"
            light.visible_diffuse = False
            aim(light, (x, y, z), (0, -0.16, 0.65))
    for a in [0] if shaded else [0, 36, 90]:
        tx, ty, tz = (0.277, 0.023, 0.676) if a else (0, 0, 0.696)
        beta = math.radians(a)
        aim(cam, (tx + 2 * math.sin(beta), ty - 2 * math.cos(beta), tz), (tx, ty, tz))
        cam.data.ortho_scale = 0.392 if a else 0.884
        sc.render.resolution_x, sc.render.resolution_y = (600, 600) if a else (1200, 800)
        sc.render.filepath = str(folder / ("gaze.png" if shaded else "ear_" + str(a) + ".png"))
        bpy.ops.render.render(write_still=True)


def run():
    OUT.mkdir(exist_ok=True)
    bpy.ops.wm.open_mainfile(filepath=str(SOURCE))
    ob = bpy.data.objects["RoundMonster"]
    assert len(ob.data.polygons) == 1998774 and len(bpy.context.scene.objects) == 3
    p, e = geometry(ob)
    q = shape_ears(p.copy(), e)
    fixed = (abs(p[:, 0]) < 179) | (p[:, 2] < 485) | (p[:, 2] > 855) | (p[:, 1] < -95)
    assert np.array_equal(q[fixed], p[fixed])
    ob.data.vertices.foreach_set("co", (q / 1000).astype("f").ravel())
    ob.data.update()
    bpy.context.view_layer.update()
    for mesh in bpy.context.scene.objects:
        validate(mesh)
    bpy.context.preferences.filepaths.save_version = 0
    blend = OUT / "round_ears.blend"
    bpy.ops.wm.save_as_mainfile(filepath=str(blend), compress=True)
    bpy.ops.export_scene.gltf(
        filepath=str(OUT / "round_ears.glb"),
        export_format="GLB",
        export_skins=False,
        export_morph=False,
        export_animations=False,
        export_normals=True,
        export_texcoords=False,
        export_vertex_color="MATERIAL",
    )
    if "--review" in sys.argv:
        ear_views(OUT)
        bpy.ops.wm.open_mainfile(filepath=str(blend))
        ear_views(OUT, True)
        bpy.ops.wm.open_mainfile(filepath=str(blend))
        refine_tripo.REVIEW = OUT
        refine_tripo.review("clay")
        bpy.ops.wm.open_mainfile(filepath=str(SOURCE))
        ear_views(OUT / "before")


if __name__ == "__main__":
    run()
