"""Rebuild separate, rotatable eyes from the fifth static round Tripo sculpt in Blender 5.2.
Run with Blender -b --python-exit-code 1 -P scripts/sculpt_round_eyes.py -- --review.
Dimensions are in millimetres until conversion to Blender scene units.
"""

import itertools
import math
import sys
from pathlib import Path

import bpy
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree

sys.path.insert(0, str(Path(__file__).resolve().parent))
import refine_tripo
from refine_tripo import activate, link, material
from sculpt_round_tripo import SRC, ramp, relax

OUT = SRC / "separate_eyes"
R = 59.5
CLEARANCE = 0.48
CX, DEPTH, CZ = 73.6, 124.0, 650.0
S = 0.24
C = math.sqrt(1 - S * S)


def center(side):
    return (side * CX / 1000, -DEPTH / 1000, CZ / 1000)


def lid_coords(p):
    """Mirror each orbit into a frame with the depth axis tilted out toward the ear."""
    x, y, z = p.T
    dx, dd = abs(x) - CX, -y - DEPTH
    u, v, h = C * dx - S * dd, z - CZ, S * dx + C * dd
    return u, v, h, np.hypot(u, v)


def geometry(body):
    mesh = body.data
    p = np.empty((len(mesh.vertices), 3), "f")
    mesh.vertices.foreach_get("co", p.ravel())
    p = p.astype(float) * 1000
    e = np.empty((len(mesh.edges), 2), "i")
    mesh.edges.foreach_get("vertices", e.ravel())
    return p, e


def shape_lids(body):
    mesh = body.data
    p, e = geometry(body)
    _, _, h, r = lid_coords(p)
    # Fair the old baked-in cap and eyelid folds before rebuilding the rim.
    w = (1 - ramp(46, 66, r)) * ramp(9, 23, h) * (1 - ramp(53, 74, h))
    relax(p, e, w, 180)
    u, v, h, r = lid_coords(p)
    k = v / np.maximum(r, 0.01)
    up = ramp(-0.12, 0.65, k)
    # Slightly taller upper arch, with a flatter lower rim above the cheeks.
    radius = (
        41.9 - 1.8 * np.maximum(k, 0) ** 2 - 7.4 * np.minimum(k, 0) ** 2 + 2.1 * k * u / np.maximum(r, 0.01)
    )
    edge = r - radius
    seat = np.sqrt((R + CLEARANCE) ** 2 - radius**2)
    ridge = seat + (2.5 + 4.3 * up) * np.tanh(edge / 3.0)
    w = (1 - ramp(0, 21, edge)) * ramp(7, 22, h)
    shift = (ridge - h) * w
    p[:, 0] += np.sign(p[:, 0]) * shift * S
    p[:, 1] -= shift * C
    relax(p, e, w * (1 - ramp(5, 12, abs(edge))), 12)
    mesh.vertices.foreach_set("co", (p / 1000).astype("f").ravel())
    mesh.update()
    bpy.context.view_layer.update()


def polish(body):
    mesh = body.data
    p, e = geometry(body)
    _, _, h, r = lid_coords(p)
    rim = ramp(24, 33, h) * ramp(24, 32, r) * (1 - ramp(45, 51, r))
    relax(p, e, rim, 6)
    mesh.vertices.foreach_set("co", (p / 1000).astype("f").ravel())
    mesh.update()


def sockets(body):
    cutters = []
    for side in (-1, 1):
        bpy.ops.mesh.primitive_ico_sphere_add(
            subdivisions=6, radius=(R + CLEARANCE) / 1000, location=center(side)
        )
        cutters.append(bpy.context.object)
    activate(cutters[0])
    cutters[1].select_set(True)
    bpy.ops.object.join()
    tool = bpy.context.object
    activate(body)
    mod = body.modifiers.new("Eye sockets", "BOOLEAN")
    mod.operation = "DIFFERENCE"
    mod.object = tool
    mod.solver = "MANIFOLD"
    bpy.ops.object.modifier_apply(modifier=mod.name)
    bpy.data.objects.remove(tool, do_unlink=True)
    tri = body.modifiers.new("Socket triangles", "TRIANGULATE")
    bpy.ops.object.modifier_apply(modifier=tri.name)
    if "sharp_edge" in body.data.attributes:
        body.data.attributes.remove(body.data.attributes["sharp_edge"])
    bpy.ops.object.shade_smooth()
    polish(body)


def eyes():
    mats = [
        material("Eye." + name, (val,) * 3, rough)
        for name, val, rough in [
            ("Pupil", 0.003, 0.115),
            ("Iris", 0.09, 0.18),
            ("Limbus", 0.016, 0.18),
            ("Sclera", 0.57, 0.26),
        ]
    ]
    iris = mats[1].node_tree
    value = iris.nodes.new("ShaderNodeVertexColor")
    value.layer_name = "Iris"
    iris.links.new(value.outputs["Color"], iris.nodes["Principled BSDF"].inputs["Base Color"])
    for side in (-1, 1):
        name = "Eye.L" if side == 1 else "Eye.R"
        # Ring boundaries coincide with the edge of each material zone.
        arcs = [0, *np.arcsin(np.array([26.3, 35.9, 39.1]) / R), math.pi]
        n = 161
        angles = [0.0]
        zones = []
        for i, (a, b) in enumerate(itertools.pairwise(arcs)):
            steps = math.ceil((b - a) * 36)
            angles.extend(np.linspace(a, b, steps + 1)[1:])
            zones.extend([i] * steps)
        verts = [(0, -R / 1000, 0)]
        faces = []
        indices = []
        for t in angles[1:-1]:
            for j in range(n):
                phi = 2 * math.pi * j / n
                rad = R * math.sin(t) / 1000
                verts.append((rad * math.cos(phi), -R * math.cos(t) / 1000, rad * math.sin(phi)))
        verts.append((0, R / 1000, 0))
        for i, zone in enumerate(zones):
            for j in range(n):
                a = 1 + (i - 1) * n + j
                b = 1 + (i - 1) * n + (j + 1) % n
                if i == 0:
                    faces.append((0, a + n, b + n))
                elif i == len(zones) - 1:
                    faces.append((a, len(verts) - 1, b))
                else:
                    faces.append((a, a + n, b + n, b))
                indices.append(zone)
        mesh = bpy.data.meshes.new(name)
        mesh.from_pydata(verts, [], faces)
        ob = link(name, mesh, mats[0])
        for m in mats[1:]:
            mesh.materials.append(m)
        mesh.polygons.foreach_set("material_index", np.array(indices, dtype="i"))
        # Lighter lower iris and radial fibres, carried as vertex colours.
        x, _, z = np.asarray(verts).T * 1000
        t = np.arctan2(z, x)
        band = np.clip((np.hypot(x, z) - 26.3) / 9.6, 0, 1)
        fibers = 1 + 0.085 * np.sin(61 * t) + 0.05 * np.cos(29 * t)
        g = (0.042 + 0.39 * (0.5 - 0.5 * np.sin(t)) ** 2) * (0.52 + 0.48 * np.sin(band * math.pi)) * fibers
        color = mesh.color_attributes.new(name="Iris", type="FLOAT_COLOR", domain="POINT")
        color.data.foreach_set("color", np.stack([g, g, g, np.ones_like(g)], axis=1).astype("f").ravel())
        mesh.update()
        ob.location = center(side)
        ob.rotation_euler = (math.radians(-2.0), 0, side * math.radians(7.45))
        print(name, len(mesh.vertices), len(mesh.polygons), flush=True)
    bpy.context.view_layer.update()


def portraits(shaded):
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    sc.cycles.samples = 12
    sc.cycles.use_denoising = True
    sc.world = bpy.data.worlds.new("Clay studio")
    sc.world.color = (0.55, 0.505, 0.444)
    sc.render.resolution_percentage = 100
    sc.render.resolution_x = 940
    sc.render.resolution_y = 780
    sc.view_settings.view_transform = "AgX"
    sc.view_settings.look = "AgX - Medium High Contrast"
    if not shaded:
        sc.view_layers[0].material_override = material("StoneClay", (0.57, 0.542, 0.503))
    bpy.ops.object.camera_add()
    cam = bpy.context.object
    sc.camera = cam
    cam.data.lens = 52

    def aim(o, x, y, z, target):
        o.location = (x, y, z)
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
        aim(light, x, y, z, (0, 0, 0.63))
        light.visible_glossy = not shaded
    for x, y, z, size, w in (
        [(-0.41, -1.02, 1.46, 0.40, 9), (0.58, -0.92, 1.18, 0.20, 3.2)] if shaded else []
    ):
        bpy.ops.object.light_add(type="AREA")
        light = bpy.context.object
        light.data.energy = w
        light.data.size = size
        light.data.shape = "DISK"
        light.visible_diffuse = False
        aim(light, x, y, z, (0, -0.16, 0.65))
    for angle in [0, 42, 90]:
        a = math.radians(angle)
        aim(cam, 2.14 * math.sin(a), -2.14 * math.cos(a) - 0.15, 0.565, (0, -0.15, 0.622))
        cam.data.lens = 134
        sc.render.filepath = str(OUT / (("gaze_" if shaded else "face_") + str(angle) + ".png"))
        bpy.ops.render.render(write_still=True)


def validate(ob):
    mesh = ob.data
    assert not mesh.validate(verbose=True)
    assert not ob.modifiers and not ob.parent and not ob.vertex_groups and not mesh.shape_keys
    p = np.empty((len(mesh.vertices), 3), "f")
    mesh.vertices.foreach_get("co", p.ravel())
    assert np.isfinite(p).all()
    # Check two faces per edge with opposite directed use, including eye quads.
    edges = np.empty(len(mesh.loops), "i")
    vertices = np.empty(len(mesh.loops), "i")
    mesh.loops.foreach_get("edge_index", edges)
    mesh.loops.foreach_get("vertex_index", vertices)
    end = np.empty(len(mesh.polygons), "i")
    mesh.polygons.foreach_get("loop_start", end)
    nxt = np.roll(vertices, -1)
    nxt[end - 1] = np.roll(vertices[end], 1)
    assert np.all(np.bincount(edges, minlength=len(mesh.edges)) == 2)
    assert np.all(np.bincount(edges, weights=np.sign(nxt - vertices)) == 0)
    t = np.empty((len(mesh.loop_triangles), 3), "i")
    mesh.loop_triangles.foreach_get("vertices", t.ravel())
    tree = BVHTree.FromPolygons(p, t, all_triangles=True)
    assert not tree.overlap(tree), ob.name
    print(ob.name, "closed, consistent, no self intersections", len(t), flush=True)
    if ob.name == "RoundMonster":
        # The entire rotating sphere, including any orientation, must fit.
        for side in (-1, 1):
            clearance = tree.find_nearest(center(side))[-1] * 1000 - R
            print("clearance mm", side, clearance, flush=True)
            assert clearance > 0.15
    else:
        assert np.max(abs(np.linalg.norm(p, axis=1) * 1000 - R)) < 0.001


def run():
    OUT.mkdir(exist_ok=True)
    bpy.ops.wm.open_mainfile(filepath=str(SRC / "soft_transition/round_sculpt.blend"))
    body = bpy.data.objects["RoundMonster"]
    assert len(body.data.polygons) == 1976564 and len(bpy.context.scene.objects) == 1
    shape_lids(body)
    sockets(body)
    body.data.materials.clear()
    body.data.materials.append(material("Stone", (0.57, 0.542, 0.503)))
    eyes()
    activate(body)
    assert len(bpy.context.scene.objects) == 3
    for ob in bpy.context.scene.objects:
        validate(ob)
    bpy.context.preferences.filepaths.save_version = 0
    for screen in bpy.data.screens:
        for area in screen.areas:
            if area.type == "VIEW_3D":
                area.spaces.active.shading.color_type = "MATERIAL"
    bpy.ops.wm.save_as_mainfile(filepath=str(OUT / "round_eyes.blend"), compress=True)
    bpy.ops.export_scene.gltf(
        filepath=str(OUT / "round_eyes.glb"),
        export_format="GLB",
        export_skins=False,
        export_morph=False,
        export_animations=False,
        export_normals=True,
        export_texcoords=False,
        export_vertex_color="MATERIAL",
    )
    if "--review" in sys.argv:
        refine_tripo.REVIEW = OUT
        refine_tripo.review("clay")
        bpy.ops.wm.open_mainfile(filepath=str(OUT / "round_eyes.blend"))
        portraits(False)
        bpy.ops.wm.open_mainfile(filepath=str(OUT / "round_eyes.blend"))
        portraits(True)


if __name__ == "__main__":
    run()
