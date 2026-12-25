"""Blender 5.2: reshape the original Tripo mesh BEFORE decimation or rigging.

blender -b --python-exit-code 1 -P scripts/refine_tripo.py
Add -- --rig for the Web Studio LOD, --review for neutral clay views.
Use -- --from-blend --rig to rebuild exports from the hand-edited sculpt.
The v9 .blend, Tripo inputs and previous web exports are never overwritten.
"""

import math
import sys
from pathlib import Path

import bmesh
import bpy
import numpy as np
from mathutils import Matrix, Vector

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import build_apose_monster as rig

OUT = ROOT / "assets/blender"
REVIEW = ROOT / "assets/renders/sculpt"
WEB = ROOT / "web-studio/assets"
S = rig.smoothstep
EYE_X, EYE_Y, EYE_Z = 0.087, -0.171, 0.647
EYE_RADIUS = 0.053
BLUSH_X, BLUSH_Z = 0.145, 0.567


def coords(mesh):
    data = np.empty(len(mesh.vertices) * 3, dtype=np.float32)
    mesh.vertices.foreach_get("co", data)
    return data.reshape(-1, 3)


def activate(obj):
    bpy.ops.object.select_all(action="DESELECT")
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)


def smooth(obj, iterations, factor=0.52):
    activate(obj)
    mod = obj.modifiers.new("Polish", "SMOOTH")
    mod.iterations, mod.factor = iterations, factor
    bpy.ops.object.modifier_apply(modifier=mod.name)


def sculpt():
    bpy.ops.import_scene.gltf(filepath=str(rig.TRIPO_APOSE_GLB))
    body = bpy.context.object
    body.name = "MonsterBody"
    m = body.data
    m.name = "Tripo_Sculpt"
    m.materials.clear()
    bm = bmesh.new()
    bm.from_mesh(m)
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=0.00004)
    boundary = [edge for edge in bm.edges if edge.is_boundary]
    if boundary:
        bmesh.ops.holes_fill(bm, edges=boundary, sides=24)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    bm.to_mesh(m)
    bm.free()
    m.transform(Matrix.Translation((0, 0.11, 0.5)) @ Matrix.Rotation(-math.pi / 2, 4, "Z"))
    p = coords(m)
    x, y, z = p.T
    a, sign, f = abs(x), np.sign(x), -y
    # Erase the spherical nose, smile cut and raised brows from the scanned
    # surface. Make a smooth nasal bridge without pushing the chin backwards.
    bridge = S(0.162, 0.202, f) * (1 - S(0.062, 0.104, a)) * (1 - S(0.054, 0.096, abs(z - 0.596)))
    y[:] += bridge * (f - (0.215 - 1.1 * x * x - 0.8 * (z - 0.60) ** 2))
    # Preserve the forehead curvature. Only shallow stamped eyebrow grooves
    # need smoothing, not a planar replacement of the forehead.
    # Compress the old irregular horn ridges inside the skull cap. The voxel
    # union below removes the buried folds before the new lofts are mounted.
    horn = S(0.064, 0.119, a) * (1 - S(0.235, 0.279, a)) * S(0.778, 0.828, z) * S(-0.036, 0.005, f)
    z[:] -= np.maximum(z - (0.865 - 1.6 * x * x - 0.98 * y * y), 0) * horn
    # Isolate each outstretched arm from the cheeks in the A-pose.
    wrist = S(0.241, 0.389, a) * S(0.27, 0.32, z) * (1 - S(0.482, 0.533, z)) * (1 - S(0.079, 0.106, f))
    face = S(0.421, 0.49, z) * (1 - S(0.73, 0.837, z)) * (1 - wrist)
    face *= 1 - S(0.562, 0.68, z) * (1 - S(-0.11, 0.024, f))
    jaw = 1 - S(0.46, 0.70, z)
    x[:] *= 1 - face * (0.069 + 0.086 * jaw + 0.051 * S(0.145, 0.29, a))
    z[:] += face * jaw * (0.018 + 0.007 * S(0.10, 0.29, a))
    # Round out and lower the ears, preserving their concave inner surface.
    ear = S(0.194, 0.265, a) * S(0.548, 0.642, z) * (1 - S(0.0, 0.055, f)) * S(-0.191, -0.135, f)
    # The top of the generated ear is fused to the old horns. Recess it
    # into the skull and replace the folded area with a continuous cup.
    x[:] += ear * (sign * (0.209 + 0.125 * (a - 0.31)) - x)
    z[:] += ear * (0.701 + 0.56 * (z - 0.705) - z)
    y[:] += ear * (0.031 - y) * 0.35
    # Keep the old ear/temple seam below the top of the skull.
    cap = S(0.158, 0.206, a) * S(0.763, 0.834, z) * S(-0.18, -0.11, -y)
    z[:] -= cap * np.maximum(0, z - (0.844 - 1.32 * x * x))
    # Shorten the lower jaw and soften the lower corners.
    z[:] += 0.005 * S(0.41, 0.465, z) * (1 - S(0.465, 0.61, z)) * S(0.075, 0.151, -y)
    # Round the two lower corners in both depth and width.
    corner = S(0.408, 0.47, z) * (1 - S(0.47, 0.56, z)) * S(0.125, 0.244, a)
    x[:] *= 1 - 0.071 * corner
    z[:] += 0.018 * corner
    # The imported mesh contains cheek disks. Ease their relief into the cheek.
    y[:] += (
        0.012 * np.exp(-(((a - 0.183) / 0.055) ** 2) - ((z - 0.573) / 0.042) ** 2) * S(0.12, 0.18, -y)
    )
    # Broaden the chin arc immediately below the muzzle.
    y[:] -= 0.009 * np.exp(-((a / 0.14) ** 2) - ((z - 0.498) / 0.046) ** 2) * S(0.12, 0.17, -y)
    # Blend the original triangular tail into a rounder tuft.
    x[:] -= 0.023 * sign * S(0.321, 0.503, y) * (1 - S(0.16, 0.31, z))
    z[:] += wrist * (0.378 + (z - 0.384) * 0.81 - z)
    y[:] *= 1 - 0.14 * wrist
    x[:] += sign * 0.035 * wrist
    # Pull the chin down at the centre and roll the corners upwards,
    # preserving a continuous round jawline above the shoulders.
    chin = S(0.402, 0.463, z) * (1 - S(0.464, 0.565, z)) * S(0.012, 0.131, -y)
    z[:] += chin * (0.018 * S(0.068, 0.228, a) - 0.005)
    x[:] *= 1 - 0.066 * chin * S(0.065, 0.182, a)
    # Shorten the noisy tail, and enlarge the three toes without lifting
    # the soles off the ground plane.
    y[:] -= 0.30 * np.maximum(y - 0.229, 0) * (1 - S(0.285, 0.37, z))
    feet = (1 - S(0.052, 0.115, z)) * S(0.05, 0.105, a)
    x[:] += feet * (x - sign * 0.134) * 0.13
    z[:] += feet * z * 0.18
    y[:] -= 0.027 * feet * S(-0.036, 0.053, -y)
    y[:] -= 0.012 * np.exp(-(((z - 0.483) / 0.041) ** 2) - (x / 0.119) ** 2) * S(0.10, 0.15, -y)
    # The Tripo crown includes several solid spikes. Remove them before
    # remeshing so the replacement dome has no buried or folded tips.
    z[:] = np.minimum(z, 0.858)
    m.vertices.foreach_set("co", p.ravel())
    m.update()
    # Reconstruct a closed surface at full resolution. The original was one
    # shell with UV splits, embossed brows, rough tail and fused nostrils.
    activate(body)
    m.remesh_voxel_size = 0.0045
    m.use_remesh_preserve_volume = False
    bpy.ops.object.voxel_remesh()
    smooth(body, 22)
    # Smooth high-frequency bumps selectively, so claws, dimples and
    # the lip of each ear survive the second pass.
    x, y, z = coords(body.data).T
    a = abs(x)
    weights = np.maximum.reduce(
        [
            S(0.68, 0.725, z) * (1 - S(0.76, 0.825, z)) * (1 - S(0.15, 0.198, a)) * S(0.09, 0.145, -y),
            S(0.75, 0.802, z) * (1 - S(0.877, 0.925, z)) * S(0.073, 0.105, a),
            S(0.429, 0.476, z) * (1 - S(0.517, 0.575, z)) * S(0.087, 0.176, a),
            S(0.196, 0.257, y) * (1 - S(0.256, 0.331, z)),
            S(0.243, 0.304, a) * S(0.534, 0.63, z),
        ]
    )
    group = body.vertex_groups.new(name="Polish")
    for i in np.flatnonzero(weights > 0.01):
        group.add([int(i)], float(weights[i]), "REPLACE")
    mod = body.modifiers.new("Detail polish", "SMOOTH")
    mod.vertex_group = group.name
    mod.factor = 0.88
    mod.iterations = 112
    bpy.ops.object.modifier_apply(modifier=mod.name)
    body.vertex_groups.remove(body.vertex_groups["Polish"])
    # Blend a single dome into the measured curvature of the forehead
    # and occiput. The horns are separate parts, added after remeshing.
    p = coords(body.data)
    x, y, z = p.T
    radius = np.hypot(x, y + 0.003)
    dome = 0.898 - 2.25 * radius**2 - 7.5 * radius**4
    z[:] += (dome - z) * S(0.798, 0.851, z) * (1 - S(0.145, 0.191, radius))
    body.data.vertices.foreach_set("co", p.ravel())
    body.data.update()
    # A second union closes slivers left by collapsed scan details.
    body.data.remesh_voxel_size = 0.0035
    body.data.use_remesh_preserve_volume = False
    bpy.ops.object.voxel_remesh()
    smooth(body, 15)
    # Relax isolated pits with a local median pass. Only the body is
    # affected, never the crisp features added below.
    bm = bmesh.new()
    bm.from_mesh(body.data)
    bm.normal_update()
    # Retain the exterior body and discard tiny enclosed voxel islands.
    seed = min(bm.verts, key=lambda v: v.co.z)
    stack = [seed]
    island = set()
    while stack:
        v = stack.pop()
        if v in island:
            continue
        island.add(v)
        stack.extend(e.other_vert(v) for e in v.link_edges)
    bmesh.ops.delete(bm, geom=[v for v in bm.verts if v not in island], context="VERTS")
    pits = [v for v in bm.verts if v.calc_shell_factor() > 1.003]
    ring = {e.other_vert(v) for v in pits for e in v.link_edges}
    for _ in range(4):
        ring.update({e.other_vert(v) for v in ring for e in v.link_edges})
    for _ in range(19):
        bmesh.ops.smooth_vert(
            bm, verts=list(ring), factor=0.7, use_axis_x=True, use_axis_y=True, use_axis_z=True
        )
    bm.to_mesh(body.data)
    bm.free()
    x, y, z = coords(body.data).T
    soft = S(0.389, 0.45, z) * (1 - S(0.57, 0.63, z)) * S(0.02, 0.16, -y)
    group = body.vertex_groups.new(name="Jaw")
    for i in np.flatnonzero(soft > 0.01):
        group.add([int(i)], float(soft[i]), "REPLACE")
    mod = body.modifiers.new("Round jaw", "SMOOTH")
    mod.vertex_group = group.name
    mod.factor = 0.89
    mod.iterations = 227
    bpy.ops.object.modifier_apply(modifier=mod.name)
    body.vertex_groups.remove(body.vertex_groups["Jaw"])
    # Lift the two lower corners of the jaw into a continuous chin arc.
    p = coords(body.data)
    x, y, z = p.T
    lower = S(0.399, 0.458, z) * (1 - S(0.47, 0.552, z)) * S(0.051, 0.14, -y)
    z[:] += lower * (0.027 * S(0.028, 0.185, abs(x)) - 0.002)
    x[:] *= 1.0 - 0.04 * lower
    # Preserve the temple transition of the original dome sculpt.
    socket = np.hypot(abs(x) - 0.106, z - 0.641)
    rim = np.exp(-(((socket - 0.06) / 0.025) ** 2))
    y[:] -= 0.009 * rim * S(0.085, 0.145, -y) * S(0.584, 0.669, z)
    body.data.vertices.foreach_set("co", p.ravel())
    body.data.update()
    bpy.ops.object.shade_smooth()
    return body


def material(name, rgb, rough=0.72):
    mat = bpy.data.materials.new(name)
    mat.diffuse_color = (*rgb, 1)
    node = mat.node_tree.nodes["Principled BSDF"]
    node.inputs["Base Color"].default_value = (*rgb, 1)
    node.inputs["Roughness"].default_value = rough
    return mat


def link(name, mesh, mat):
    ob = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(ob)
    mesh.materials.append(mat)
    mesh.polygons.foreach_set("use_smooth", np.ones(len(mesh.polygons), dtype=bool))
    return ob


def horn(side, mat):
    # Cross sections perpendicular to a curved centreline, with softened
    # raised bands and a rounded taper. Independent left/right mesh parts.
    def center(t):
        return Vector(
            (side * (0.145 + 0.057 * math.sin(2.24 * t)), -0.038 - 0.032 * t, 0.798 + 0.166 * t)
        )

    rings, steps = 100, 48
    verts, faces = [], []
    for i in range(rings):
        t = -0.21 + 1.21 * i / rings
        tangent = (center(t + 0.001) - center(t - 0.001)).normalized()
        radial = Vector((0, 1, 0)).cross(tangent).normalized()
        depth = tangent.cross(radial)
        phase = math.tau * (4.15 * t + 0.78 * t * t)
        radius = (0.061 - 0.045 * t) * (1 - 0.105 * math.exp(-10 * (1 - math.cos(phase))))
        if t > 0.91:
            radius *= math.sqrt(1 - ((t - 0.91) / 0.09) ** 2)
        for j in range(steps):
            a = math.tau * j / steps
            verts.append(center(t) + radius * (math.cos(a) * radial + math.sin(a) * depth))
            if i:
                k = i * steps + j
                l = i * steps + (j + 1) % steps
                faces.append((k - steps, l - steps, l, k))
    verts.append(center(1))
    for j in range(steps):
        faces.append(((rings - 1) * steps + j, (rings - 1) * steps + (j + 1) % steps, len(verts) - 1))
    faces.append(tuple(reversed(range(steps))))
    mesh = bpy.data.meshes.new("Ivory_Loft")
    mesh.from_pydata(verts, [], faces)
    mesh.update()
    return link("Horn_" + ("L" if side > 0 else "R"), mesh, mat)


def oval(name, center, radii, mat, nose=False):
    bpy.ops.mesh.primitive_uv_sphere_add(segments=48, ring_count=32)
    ob = bpy.context.object
    ob.name = name
    p = coords(ob.data)
    if nose:
        p[:, 0] *= 0.88 + 0.40 * p[:, 2]
        p[:, 2] -= 0.15 * np.exp(-((p[:, 0] * 4) ** 2)) * np.maximum(-p[:, 2], 0)
    p[:] = p * radii + center
    ob.data.vertices.foreach_set("co", p.ravel())
    ob.data.update()
    ob.data.materials.append(mat)
    bpy.ops.object.shade_smooth()
    return ob


def line(name, points, radius, mat):
    curve = bpy.data.curves.new(name, "CURVE")
    curve.dimensions = "3D"
    curve.bevel_depth = radius
    curve.bevel_resolution = 3
    curve.use_fill_caps = True
    sp = curve.splines.new("BEZIER")
    sp.bezier_points.add(len(points) - 1)
    for bp, point in zip(sp.bezier_points, points):
        bp.co = point[:3]
        bp.handle_left_type = bp.handle_right_type = "AUTO"
        bp.radius = point[3] if len(point) > 3 else 1.0
    ob = bpy.data.objects.new(name, curve)
    bpy.context.collection.objects.link(ob)
    curve.materials.append(mat)
    activate(ob)
    bpy.ops.object.convert(target="MESH")
    return ob


def ear_cup(side):
    # Revolve a rounded section from the bowl centre over the lip and back
    # to the rear pole. Shared rings keep the rim continuous from all angles.
    sections, slices = 64, 96
    vertices, faces, colors = [], [], []
    for i in range(sections + 1):
        t = math.pi * i / sections
        r = math.sin(t)
        depth = 0.076 * math.cos(t) - 0.086 * math.exp(-3.15 * r * r) * max(0, math.cos(t))
        for j in range(slices if i not in (0, sections) else 1):
            a = math.tau * j / slices
            u = side * r * math.cos(a)
            v = r * math.sin(a)
            # Broader outer lobes, with a narrower, swept-back attachment.
            dx = side * (0.126 * u + 0.008 * v)
            dz = 0.145 * v * (1 + 0.145 * u) + 0.01 * u
            vertices.append(
                (side * 0.317 + dx, 0.041 - depth + 0.023 * u + 0.012 * v**2, 0.695 + dz)
            )
            w = float(1 - S(0.776, 0.828, r)) if i < sections / 2 else 0.0
            colors.append(
                tuple(np.array([0.258, 0.565, 0.50]) * (1 - w) + np.array([0.63, 0.317, 0.208]) * w)
                + (1.0,)
            )
    for j in range(slices):
        n = (j + 1) % slices
        faces.append((0, 1 + j, 1 + n))
        for k in range(sections - 2):
            b = 1 + k * slices
            faces.append((b + j, b + j + slices, b + n + slices, b + n))
        b = 1 + (sections - 2) * slices
        faces.append((b + j, len(vertices) - 1, b + n))
    mesh = bpy.data.meshes.new("EarCup")
    mesh.from_pydata(vertices, [], faces)
    mesh.update()
    ob = link("EarCup_" + ("L" if side > 0 else "R"), mesh, bpy.data.materials["Mint plush"])
    attr = mesh.color_attributes.new(name="Plush", type="FLOAT_COLOR", domain="POINT")
    attr.data.foreach_set("color", np.asarray(colors, dtype=np.float32).ravel())
    mesh.color_attributes.active_color = attr
    return ob


def shape_face(body):
    # Work on the actual continuous high-poly surface. Leave the silhouette
    # of the dome and the rest of the scan outside the facial falloff.
    p = coords(body.data)
    x, y, z = p.T
    a = abs(x)
    depth = -y
    front = S(0.085, 0.14, depth)
    # Resurface the old, wide sockets. The sloping outer rim lets the eyes
    # sit inside the cheeks without burying the inner corners.
    r = np.hypot(a - EYE_X, z - EYE_Z)
    socket = 0.196 - 0.32 * (a - EYE_X) - 0.017 * np.exp(-(r / 0.035) ** 2)
    socket += 0.006 * np.exp(-((r - 0.054) / 0.016) ** 2) * S(0.635, 0.68, z)
    depth += front * (1 - S(0.047, 0.090, r)) * (socket - depth)

    # Roll the cheek volume down from the lower lid. A broad, low pad on
    # each side of the philtrum fades into the same mesh at the corners.
    cheek = np.exp(-((a - 0.136) / 0.066) ** 2 - ((z - 0.55) / 0.055) ** 2)
    depth += 0.013 * cheek * front
    bridge = np.exp(-(x / 0.042) ** 2 - ((z - 0.602) / 0.040) ** 2)
    pad = np.exp(-((np.hypot(x, 0.012) - 0.036) / 0.051) ** 2 - ((z - 0.575) / 0.036) ** 2)
    groove = np.exp(-(x / 0.007) ** 2 - ((z - 0.57) / 0.019) ** 2)
    depth += front * (0.009 * bridge + 0.030 * pad - 0.002 * groove)
    # Under the lip the pad rolls into the chin instead of ending in a seam.
    depth += front * 0.008 * np.exp(-((a - 0.041) / 0.041) ** 2 - ((z - 0.566) / 0.019) ** 2)
    y[:] = -depth
    body.data.vertices.foreach_set("co", p.ravel())
    body.data.update()
    # Tripo's split normals no longer match the reconstructed topology.
    # Recalculate smooth normals from the sculpt to avoid dark pinholes.
    if body.data.has_custom_normals:
        activate(body)
        bpy.ops.mesh.customdata_custom_splitnormals_clear()
    # Relax the transition from the lower eyelids into the cheeks.
    bm = bmesh.new()
    bm.from_mesh(body.data)
    region = [v for v in bm.verts if v.co.y < -0.085 and 0.44 < v.co.z < 0.788 and abs(v.co.x) < 0.205]
    for _ in range(14):
        bmesh.ops.smooth_vert(bm, verts=region, factor=0.65, use_axis_x=True, use_axis_y=True, use_axis_z=True)
    bm.to_mesh(body.data)
    bm.free()
    body.data.update()
    bpy.context.view_layer.update()


def round_lower_face(body):
    """Blend the lower face into rounded cross sections around the jaw."""
    p = coords(body.data)
    x, y, z = p.T
    a, depth = abs(x), -y
    # The intended half-width and forward reach at each horizontal section.
    # Cubic Hermite interpolation keeps the normals continuous at each ring.
    levels = np.array(
        [0.404, 0.430, 0.445, 0.455, 0.470, 0.490, 0.515, 0.540, 0.563, 0.592, 0.635, 0.68, 0.740]
    )

    def profile(samples, height):
        slopes = np.gradient(samples, levels)
        i = np.clip(np.searchsorted(levels, height) - 1, 0, len(levels) - 2)
        gap = levels[i + 1] - levels[i]
        f = np.clip((height - levels[i]) / gap, 0.0, 1.0)
        v = np.array(samples)
        return (
            v[i]
            + (v[i + 1] - v[i]) * f * f * (3 - 2 * f)
            + gap * f * (1 - f) * ((1 - f) * slopes[i] - f * slopes[i + 1])
        )

    width = profile(
        [0.176, 0.146, 0.140, 0.141, 0.146, 0.169, 0.199, 0.213, 0.218, 0.217, 0.211, 0.207, 0.199], z
    )
    height = z - 0.016 * S(0.015, 0.175, a) * (1 - S(0.510, 0.585, z))
    reach = profile(
        [0.159, 0.141, 0.140, 0.151, 0.178, 0.205, 0.218, 0.224, 0.226, 0.216, 0.211, 0.205, 0.192], height
    )
    # Work around the smile and eye sockets. Carry the lower arc into
    # the cheeks while retaining the original shoulder and ear attachment.
    flank = S(0.092, 0.158, a)
    amount = S(0.415, 0.462, z) * (1 - S(0.685, 0.779, z))
    amount *= S(-0.073, 0.026, depth) * (1 - S(0.242, 0.273, a))
    amount *= 1 - (1 - S(0.471, 0.535, z)) * (1 - S(0.052, 0.111, depth))
    amount *= 1 - S(0.502, 0.545, z) * (1 - flank)
    amount *= 1 - S(0.565, 0.650, z) * (1 - S(0.142, 0.21, a))
    cy = 0.052
    power = 2.22
    radius = ((a / width) ** power + (abs(depth - cy) / (reach - cy)) ** power) ** (1 / power)
    scale = amount * (1 / np.maximum(radius, 0.5) - 1)
    x[:] += x * scale
    y[:] -= (depth - cy) * scale

    # Smooth the join without touching any of the facial landmarks.
    mask = S(0.395, 0.474, z) * (1 - S(0.707, 0.79, z)) * S(-0.051, 0.077, depth)
    mask *= 1 - S(0.222, 0.256, a)
    mask *= 1 - S(0.491, 0.545, z) * (1 - S(0.09, 0.149, a))
    mask *= 1 - S(0.575, 0.606, z) * (1 - S(0.137, 0.182, a))
    mask *= 1 - (1 - S(0.474, 0.531, z)) * (1 - S(0.044, 0.1, depth))
    body.data.vertices.foreach_set("co", p.ravel())
    body.data.update()
    group = body.vertex_groups.new(name="Cheek transition")
    for i in np.flatnonzero(mask > 0.001):
        group.add([int(i)], float(mask[i]), "REPLACE")
    activate(body)
    mod = body.modifiers.new("Round cheeks", "SMOOTH")
    mod.vertex_group = group.name
    mod.factor = 0.84
    mod.iterations = 155
    bpy.ops.object.modifier_apply(modifier=mod.name)
    body.vertex_groups.remove(body.vertex_groups["Cheek transition"])
    bpy.context.view_layer.update()


def face_details(body):
    pink = material("Rose nose", (0.88, 0.096, 0.136), 0.29)
    cocoa = material("Cocoa stitching", (0.066, 0.018, 0.015))

    def surface(x, z):
        hit, point, _, _ = body.ray_cast((x, -0.5, z), (0, 1, 0))
        assert hit, (x, z)
        return point.y

    for side, suffix in [(-1, "R"), (1, "L")]:
        points = []
        for u in np.linspace(-1, 1, 9):
            x = side * (EYE_X + 0.029 * u)
            z = 0.748 - 0.011 * u * u - 0.003 * u
            points.append((x, surface(x, z) - 0.0013 + 0.002 * u**4, z, 0.12 + 0.88 * (1 - u * u)))
        line("Brow_" + suffix, points, 0.0031, cocoa)
    oval("Nose", (0, -0.24, 0.604), (0.037, 0.018, 0.020), pink, True)

    def stitch(x, z, width=1):
        return (x, surface(x, z) - 0.0014, z, width)

    line("Philtrum", [stitch(0, z) for z in np.linspace(0.59, 0.558, 9)], 0.0019, cocoa)
    points = []
    for x in np.linspace(-0.083, 0.083, 45):
        u = abs(x) / 0.083
        z = 0.548 + 0.010 * (1 - 2 * u) ** 2 + 0.013 * u**4
        points.append(stitch(x, z, 1 - 0.62 * u**6))
    line("Smile", points, 0.0021, cocoa)


def features(body):
    ivory = material("Warm ivory", (0.817, 0.561, 0.312))
    face_details(body)
    paw = material("Honey velvet", (0.585, 0.345, 0.17))
    pad = material("Apricot pads", (0.91, 0.335, 0.239))
    for side, suffix in [(-1, "R"), (1, "L")]:
        horn(side, ivory)
        ear_cup(side)
        for k, (x, z) in enumerate(((0.436, 0.348), (0.455, 0.382), (0.432, 0.419))):
            oval(f"Claw_{suffix}_{k}", (side * x, -0.037, z), (0.022, 0.026, 0.022), paw)
        for k, x in enumerate((0.092, 0.131, 0.17)):
            oval(
                f"Toe_{suffix}_{k}",
                (side * x, -0.087 + abs(k - 1) * 0.006, 0.031),
                (0.024, 0.034, 0.026 if k != 1 else 0.029),
                paw,
            )
        oval("Pad_" + suffix, (side * 0.132, 0.004, 0.009), (0.061, 0.072, 0.012), pad)


def paint(body):
    x, y, z = coords(body.data).T
    a = abs(x)
    col = np.ones((len(x), 4), np.float32)
    col[:, :3] = (0.231, 0.493, 0.462)

    def tint(mask, rgb):
        w = mask[:, None]
        col[:, :3] = col[:, :3] * (1 - w) + np.asarray(rgb) * w

    tint(
        (1 - S(0.839, 1.02, np.hypot(x / 0.18, (z - 0.251) / 0.195))) * S(0.077, 0.147, -y),
        (0.97, 0.741, 0.444),
    )
    tint(
        (1 - S(0.45, 1.2, np.hypot(x / 0.097, (z - 0.58) / 0.053))) * S(0.14, 0.20, -y),
        (0.356, 0.616, 0.543),
    )
    tint(
        (1 - S(0.73, 1.11, np.hypot((a - BLUSH_X) / 0.051, (z - BLUSH_Z) / 0.048))) * S(0.08, 0.16, -y),
        (1.0, 0.229, 0.213),
    )
    tint(
        np.maximum(
            (1 - S(0.04, 0.064, z)) * S(0.021, 0.089, -y), S(0.412, 0.452, a) * (1 - S(0.47, 0.55, z))
        ),
        (0.82, 0.487, 0.271),
    )
    attr = body.data.color_attributes.new(name="Plush", type="FLOAT_COLOR", domain="POINT")
    attr.data.foreach_set("color", col.ravel())
    body.data.color_attributes.active_color = attr
    mat = material("Mint plush", (0.231, 0.493, 0.462))
    tree = mat.node_tree
    node = tree.nodes.new("ShaderNodeVertexColor")
    node.layer_name = attr.name
    tree.links.new(node.outputs["Color"], tree.nodes["Principled BSDF"].inputs["Base Color"])
    body.data.materials.append(mat)


def review(prefix):
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.samples = 8
    scene.cycles.use_denoising = True
    scene.render.resolution_x = scene.render.resolution_y = 720
    scene.render.resolution_percentage = 100
    scene.world = bpy.data.worlds.new("Neutral")
    scene.world.color = (0.37, 0.34, 0.30)
    scene.view_layers[0].material_override = material("Clay", (0.58, 0.53, 0.461))
    bpy.ops.object.camera_add()
    cam = bpy.context.object
    scene.camera = cam
    cam.data.type = "ORTHO"
    cam.data.ortho_scale = 1.18

    def aim(obj, x, y, z):
        obj.location = (x, y, z)
        obj.rotation_euler = (Vector((0, 0, 0.5)) - obj.location).to_track_quat("-Z", "Y").to_euler()

    for x, y, z, size, w in [(-1, -1.7, 2.3, 1.45, 61), (1, -0.8, 1.1, 1.4, 11), (0.3, 1, 1.6, 1, 48)]:
        bpy.ops.object.light_add(type="AREA")
        light = bpy.context.object
        light.data.energy = w
        light.data.shape = "DISK"
        light.data.size = size
        aim(light, x, y, z)
    for angle in (0, 42, 90):
        aim(cam, 3 * math.sin(math.radians(angle)), -3 * math.cos(math.radians(angle)), 0.53)
        scene.render.filepath = str(REVIEW / f"{prefix}_{angle}.png")
        bpy.ops.render.render(write_still=True)


def export(path, animated=False):
    bpy.ops.export_scene.gltf(
        filepath=str(path),
        export_format="GLB",
        export_yup=True,
        export_vertex_color="ACTIVE",
        export_normals=True,
        export_skins=animated,
        export_morph=animated,
        export_morph_normal=False,
        export_animations=animated,
        export_animation_mode="NLA_TRACKS",
        export_bake_animation=True,
        export_optimize_animation_size=True,
    )


def decimate(ob, triangles):
    activate(ob)
    mod = ob.modifiers.new("Web detail", "DECIMATE")
    mod.ratio = min(1.0, triangles / max(1, len(ob.data.loop_triangles)))
    bpy.ops.object.modifier_apply(modifier=mod.name)


def skin(ob, arm):
    ob.parent = arm
    ob.modifiers.new("Armature", "ARMATURE").object = arm


def follow_expressions(body):
    # The stitching sits on the continuous facial surface. Share its NLA
    # actions and deform the seams in the same bind space as the skin.
    for name in ("Brow_L", "Brow_R", "Philtrum", "Smile"):
        ob = bpy.data.objects[name]
        p = coords(ob.data)
        ob.shape_key_add(name="Basis", from_mix=False)
        for key_name, delta in rig.compute_shape_key_deltas(p).items():
            key = ob.shape_key_add(name=key_name, from_mix=False)
            key.data.foreach_set("co", (p + delta).ravel())
        ad = ob.data.shape_keys.animation_data_create()
        for src in body.data.shape_keys.animation_data.nla_tracks:
            track = ad.nla_tracks.new()
            track.name = src.name
            track.strips.new(src.name, 0, src.strips[0].action)


def fit_frown(body, p, delta):
    # Fit the centreline of the frown tube to the pouting face. The sad
    # action raises its bone 2 mm relative to the head at full expression.
    from mathutils.bvhtree import BVHTree

    surface = BVHTree.FromPolygons(p + delta, [f.vertices[:] for f in body.data.polygons])
    mesh = bpy.data.objects["MonsterSadMouth"].data
    rings = coords(mesh).reshape(-1, 10, 3)
    for ring in rings:
        center_y = ring[:, 1].mean()
        for vertex in ring:
            x, y, z = vertex
            point, _, _, _ = surface.ray_cast((x, -0.5, z + 0.002), (0, 1, 0))
            vertex[1] = point.y - 0.002 + (y - center_y)
    mesh.vertices.foreach_set("co", rings.ravel())
    # The open tube from the legacy rig winds inward. Show the outside
    # of the stitch, so the lips cannot occlude its centre.
    mesh.flip_normals()
    mesh.update()


def web_lod(body, eye):
    # Only the derived copy is triangulated and bound. The editable body
    # and independent parts on disk still have their original resolution.
    for suffix in ["L", "R"]:
        bpy.data.objects.remove(bpy.data.objects["Eye_" + suffix], do_unlink=True)
    decimate(body, 22000)
    parts = [o for o in bpy.context.scene.objects if o.type == "MESH" and o != body]
    for ob in parts:
        if ob.name.startswith("EarCup"):
            decimate(ob, 3100)
            ob.vertex_groups.new(name="Cup").add(range(len(ob.data.vertices)), 1.0, "REPLACE")
        elif ob.name.startswith(("Claw", "Toe", "Pad")):
            decimate(ob, 460)
        elif ob.name.startswith("Horn"):
            decimate(ob, 3000)
    activate(body)
    for ob in parts:
        if ob.name.startswith("EarCup"):
            ob.select_set(True)
    bpy.ops.object.join()
    cup = body.vertex_groups["Cup"]
    is_ear = np.array([any(g.group == cup.index for g in v.groups) for v in body.data.vertices])
    body.vertex_groups.remove(cup)
    rig.EYE_L, rig.EYE_R = (Vector((side * EYE_X, EYE_Y, EYE_Z)) for side in (1, -1))
    rig.EYE_RADIUS = EYE_RADIUS
    rig.MOUTH_POS = Vector((0, -0.231, 0.546))
    arm, _ = rig.build_armature()
    for ob in list(bpy.context.scene.objects):
        if ob.type != "MESH" or ob == body:
            continue
        bone = "Head"
        if ob.name.startswith(("Toe_", "Pad_")):
            bone = "Leg_" + ob.name.split("_")[1]
        elif ob.name.startswith("Claw_"):
            bone = "Arm_" + ob.name.split("_")[1] + "_2"
        ob.vertex_groups.new(name=bone).add(range(len(ob.data.vertices)), 1.0, "REPLACE")
        skin(ob, arm)

    lids = material("Lids", (0.22, 0.53, 0.44))
    tears = material("Water", (0.58, 0.87, 1.0), 0.02)
    for side, center in [("L", rig.EYE_L), ("R", rig.EYE_R)]:
        rig.create_eyes_lids_tears(side, center, arm, eye, lids, tears)
    rig.create_expressive_mouths(arm)
    for name in ("MonsterHappyMouth", "MonsterTongue"):
        mesh = bpy.data.objects[name].data
        p = coords(mesh)
        p[:, 2] = 0.545 + (p[:, 2] - 0.544) * 1.45 + 0.012 * (p[:, 0] / 0.04) ** 2
        p[:, 0] *= 1.68
        mesh.vertices.foreach_set("co", p.ravel())
        mesh.update()

    p = coords(body.data)
    x, y, z = p.T
    a = abs(x)
    bones, w = rig.compute_apose_skinning_weights(p, body.data, smooth_passes=4)
    # The jaw, ear cup and projecting fingertips must not inherit shoulder
    # rotation. Blend only near their anatomical attachment points.
    head = S(0.436, 0.508, z)
    w *= 1 - head[:, None]
    w[:, bones.index("Head")] += head
    arm_weight = (
        S(0.229, 0.286, a)
        * S(0.271, 0.32, z)
        * (1 - S(0.467 + 0.05 * S(0.27, 0.35, a), 0.507 + 0.05 * S(0.27, 0.35, a), z))
    )
    arm_weight *= S(-0.107, -0.059, y) * S(-0.144, -0.102, -y)
    w *= 1 - arm_weight[:, None]
    elbow = S(0.302, 0.377, a)
    for side, mask in [("L", x >= 0), ("R", x < 0)]:
        w[:, bones.index("Arm_" + side + "_1")] += mask * arm_weight * (1 - elbow)
        w[:, bones.index("Arm_" + side + "_2")] += mask * arm_weight * elbow
        ear = is_ear & mask
        w[ear, :] = 0.0
        tip = S(0.34, 0.423, a[ear])
        w[ear, bones.index("Ear_" + side + "_1")] = 1 - tip
        w[ear, bones.index("Ear_" + side + "_2")] = tip
    groups = [body.vertex_groups.new(name=b) for b in bones]
    for vi, idx in enumerate(np.argpartition(-w, 4, axis=1)[:, :4]):
        total = float(w[vi, idx].sum())
        for j in idx:
            if w[vi, j] > 0.0:
                groups[j].add([vi], float(w[vi, j]) / total, "REPLACE")
    skin(body, arm)
    body.shape_key_add(name="Basis", from_mix=False)
    deltas = rig.compute_shape_key_deltas(p)
    fit_frown(body, p, deltas["mouth_frown_sad"])
    for name, delta in deltas.items():
        key = body.shape_key_add(name=name, from_mix=False)
        key.data.foreach_set("co", (p + delta).ravel())
    rig.bake_animations(arm, body)
    follow_expressions(body)
    export(WEB / "fluffy_monster_refined.glb", True)


def validate_sculpt(body):
    from mathutils.bvhtree import BVHTree

    deps = bpy.context.evaluated_depsgraph_get()
    trees = {o.name: BVHTree.FromObject(o, deps) for o in bpy.context.scene.objects if o.type == "MESH"}
    connected = {"MonsterBody"}
    while True:
        more = {
            k
            for k, t in trees.items()
            if k not in connected and any(t.overlap(trees[n]) for n in connected)
        }
        if not more:
            break
        connected.update(more)
    assert connected == trees.keys(), f"Detached parts: {set(trees) - connected}"
    print("All", len(trees), "parts in contact. Body faces:", len(body.data.polygons), flush=True)


def export_sculpt(source):
    export(OUT / "fluffy_monster_sculpt.glb")
    if "--review" in sys.argv:
        review("refined")
        sc = bpy.context.scene
        sc.view_layers[0].material_override = None
        cam = sc.camera
        cam.location = (0.68, -3, 0.595)
        cam.rotation_euler = (Vector((0, 0, 0.5)) - cam.location).to_track_quat("-Z", "Y").to_euler()
        sc.render.filepath = str(REVIEW / "sculpt_color.png")
        bpy.ops.render.render(write_still=True)
        bpy.ops.wm.open_mainfile(filepath=str(source))
    if "--rig" in sys.argv:
        web_lod(bpy.data.objects["MonsterBody"], bpy.data.materials["Amber glass"])


def main():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.preferences.filepaths.save_version = 0
    REVIEW.mkdir(exist_ok=True, parents=True)
    if "--from-blend" in sys.argv:
        source = OUT / "fluffy_monster_sculpt.blend"
        bpy.ops.wm.open_mainfile(filepath=str(source))
        export_sculpt(source)
        return
    if "--review" in sys.argv:
        bpy.ops.import_scene.gltf(filepath=str(rig.TRIPO_APOSE_GLB))
        bpy.context.object.data.transform(
            Matrix.Translation((0, 0.11, 0.5)) @ Matrix.Rotation(-math.pi / 2, 4, "Z")
        )
        review("original")
        bpy.ops.wm.read_factory_settings(use_empty=True)
        bpy.context.preferences.filepaths.save_version = 0
    body = sculpt()
    shape_face(body)
    paint(body)
    round_lower_face(body)
    features(body)
    eye = material("Amber glass", (0.012, 0.005, 0.003), 0.18)
    image = rig.generate_pixar_eye_texture(OUT / "refined_iris.png")
    tree = eye.node_tree
    tex = tree.nodes.new("ShaderNodeTexImage")
    tex.image = image
    tree.links.new(tex.outputs["Color"], tree.nodes["Principled BSDF"].inputs["Base Color"])
    for side in (-1, 1):
        ob = oval(
            "Eye_" + ("L" if side > 0 else "R"),
            (EYE_X * side, EYE_Y, EYE_Z),
            (EYE_RADIUS,) * 3,
            eye,
        )
        for loop in ob.data.loops:
            pos = ob.data.vertices[loop.vertex_index].co
            ob.data.uv_layers.active.data[loop.index].uv = (
                0.5 + (pos.x - EYE_X * side) / 0.115,
                0.5 + (pos.z - EYE_Z) / 0.115,
            )
    validate_sculpt(body)
    activate(body)
    bpy.ops.outliner.orphans_purge(do_recursive=True)
    for area in bpy.context.screen.areas:
        if area.type == "VIEW_3D":
            space = area.spaces.active
            space.region_3d.view_location = (0, 0, 0.49)
            space.region_3d.view_distance = 1.7
            space.region_3d.view_rotation = (0.707107, 0.707107, 0, 0)
            space.region_3d.view_perspective = "ORTHO"
            space.overlay.show_overlays = False
    source = OUT / "fluffy_monster_sculpt.blend"
    bpy.ops.wm.save_as_mainfile(filepath=str(source), compress=True)
    export_sculpt(source)


if __name__ == "__main__":
    main()
