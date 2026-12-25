"""Repair the unbound round Tripo A-pose in Blender 5.2.
Run with Blender --factory-startup -b --python-exit-code 1 -P scripts/sculpt_round_tripo.py
By default, rebuild assets/tripo/round_apose/sculpt from the raw model.
Pass -- --soften-face to work from that sculpt and save separately under soft_face.
Pass -- --balance-face to work from soft_face and save separately under face_balance.
Pass -- --round-contour to work from face_balance and save separately under round_contour.
Pass -- --soft-transition to work from round_contour and save separately under soft_transition.
"""

import sys
from pathlib import Path

import bpy
import numpy as np
from mathutils.bvhtree import BVHTree


def ramp(low, high, t):
    f = np.clip((t - low) / (high - low), 0, 1)
    return f * f * (3 - 2 * f)


def relax(p, edges, weight, count):
    # Weighted one-ring relaxation, with a fixed boundary around the selection.
    active = np.flatnonzero(weight > 1e-5)
    local = np.full(len(p), -1, dtype=np.int32)
    local[active] = np.arange(len(active))
    i, j = edges.T
    source = np.r_[i, j]
    dest = local[np.r_[j, i]]
    keep = dest >= 0
    source, dest = source[keep], dest[keep]
    degree = np.bincount(dest)
    move = weight[active, None] * 0.69
    for _ in range(count):
        mean = np.stack([np.bincount(dest, weights=p[source, k]) / degree for k in range(3)], axis=1)
        p[active] += move * (mean - p[active])


def repair_eye(p, edges, side):
    x, y, z = p.T
    a = side * x
    ix = np.flatnonzero((a > 49) & (a < 126) & (z > 611) & (z < 695) & (-y > 128) & (-y < 171))

    def basis():
        u = (side * x[ix] - 80) / 40
        v = (z[ix] - 650) / 40
        return np.column_stack(
            [np.ones_like(u), u, v, u * u, v * v, u * v, u**3, u * u * v, u * v * v, v**3]
        )

    A = basis()
    u, v = A[:, 1], A[:, 2]
    # Fit each exposed cornea from below the highlights. Extend the inlier
    # set around the cap without admitting the eyelid, blush or bumps.
    inside = (np.hypot((u - 0.2) / 0.85, v / 0.87) < 1) & (v < 0.13)
    for tolerance in (4, 2, 1.4, 0.9, 0.8, 0.6, 0.5, 0.45):
        coeff = np.linalg.lstsq(A[inside], -y[ix][inside], rcond=None)[0]
        residual = -y[ix] - A @ coeff
        inside = (abs(residual) < tolerance) & (np.hypot(u - 0.2, v) < 1.03)
    X, Z = a[ix], z[ix]
    inner = np.hypot((X - 62.3) / 7.8, (Z - 663.5) / 8.1)
    outer = np.hypot((X - 102.0 + 0.35 * (Z - 668)) / 10, (Z - 668) / 11.3)
    blend = 1 - ramp(0.86, 1.38, np.minimum(inner, outer))
    # Exclude the steep fold immediately adjacent to the inner canthus.
    blend *= ramp(54.7, 57, X) * (1 - ramp(5.0, 7.5, residual) * (X < 75))
    blend *= 1 - ramp(6.8, 8.4, residual) * (X > 75)
    weight = np.zeros(len(p))
    weight[ix] = blend
    print(
        "eye",
        side,
        "fit samples",
        inside.sum(),
        "selected",
        (blend > 0).sum(),
        "peak",
        residual[blend > 0.75].max(),
    )
    relax(p, edges, weight, 24)
    # Feather across the surrounding globe rather than fading at the
    # outline of each highlight, where the old tangent is steepest.
    cap = ramp(51, 60, X) * (1 - ramp(110, 121, X)) * ramp(632, 655, Z) * (1 - ramp(679, 688, Z))
    cap *= 1 - ramp(0.75, 2.5, abs(residual))
    cover = np.maximum(blend, cap)
    y[ix] += cover * (-basis() @ coeff - y[ix])
    weight[ix] = cover
    relax(p, edges, weight, 7)
    y[ix] += cover * (-basis() @ coeff - y[ix])


def sculpt(p, edges):
    for side in [-1, 1]:
        repair_eye(p, edges, side)
    x, y, z = p.T
    a = abs(x)
    d = -y
    # The knurled lip near each ear root and the rough seam where the
    # folded ear joins the temple need different amounts of smoothing.
    ear = ramp(151, 189, a) * (1 - ramp(254, 318, a)) * ramp(505, 557, z) * (1 - ramp(783, 832, z))
    ear *= ramp(-138, -73, d) * (1 - ramp(74, 142, d))
    rim = (
        ramp(190, 221, a)
        * (1 - ramp(323, 389, a))
        * ramp(677, 737, z)
        * (1 - ramp(779, 809, z))
        * ramp(-26, 15, d)
    )
    jaw = (1 - ramp(155, 219, a)) * ramp(428, 458, z) * (1 - ramp(490, 554, z)) * ramp(36, 96, d)
    # Roll the projecting ledge below the smile into the underside.
    ledge = np.exp(-((a / 60) ** 2) - ((z - 530) / 29) ** 2) * ramp(145, 194, d) * (1 - ramp(535, 561, z))
    y[:] += 6 * ledge
    # Fill the groove between the point of the chin and the lower cheek.
    hollow = np.exp(-(((a - 83) / 38) ** 2) - ((z - 527) / 30) ** 2) * ramp(118, 163, d)
    y[:] -= 6 * hollow
    jaw_pad = ramp(475, 511, z) * (1 - ramp(538, 560, z)) * (1 - ramp(109, 163, a)) * ramp(85, 147, d)
    relax(p, edges, jaw_pad, 268)
    z[:] += jaw * (5 + 6 * ramp(30, 159, a))
    # Smooth the small burrs at the upper temple where it meets the ear.
    temple = (
        ramp(118, 146, a)
        * (1 - ramp(184, 217, a))
        * ramp(724, 774, z)
        * (1 - ramp(817, 854, z))
        * ramp(-79, -43, d)
    )
    temple *= 1 - ramp(86, 131, d)
    # Ease the top of the ear into a broad upturned fold.
    root = ear * np.exp(-(((a - 220) / 42) ** 2) - ((z - 738) / 57) ** 2)
    z[:] -= 6 * root
    y[:] -= 4.5 * root
    # Remove the scan terraces from the ear rim and relax the remaining
    # rough edge on the far side of the chin, outside the visible smile.
    lip = ramp(230, 307, a) * ramp(501, 553, z) * (1 - ramp(793, 825, z))
    neck = ramp(416, 463, z) * (1 - ramp(476, 523, z)) * (1 - ramp(141, 199, a)) * (1 - ramp(35, 92, d))
    relax(
        p,
        edges,
        np.maximum.reduce([ear * 0.68, rim * 0.55, jaw, temple * 0.34, lip * 0.64, neck * 0.66]),
        115,
    )
    return p


def refine_expression(p, edges):
    """Adjust depth in the local front view. Sculpture units are millimetres."""
    x, y, z = p.T
    a, d = abs(x), -y
    # Lift the recessed globe and socket bed together. Use the sloping
    # cheek plane to taper the correction across the rim and nasal bridge.
    r = np.hypot((a - 87) / 49, (z - 662) / 54)
    socket = (1 - ramp(0.64, 1.78, r)) * ramp(82, 116, d)
    recess = 174 - 0.29 * (a - 85) - d
    lift = (6 + np.clip(0.31 * recess, -6, 9)) * socket
    y[:] -= lift * (1 - ramp(176, 201, d))
    # Keep a fine upper lid and blend the groove into the brow.
    y[:] -= 3.0 * np.exp(-(((a - 91) / 46) ** 2) - ((z - 698) / 22) ** 2) * ramp(97, 138, d)
    relax(p, edges, (1 - ramp(0.8, 1.4, r)) * ramp(100, 128, d) * ramp(670, 685, z), 7)
    # Reduce the dark pits at the two smile ends without closing the lip.
    corner = np.hypot((a - 80) / 22, (z - 575) / 16)
    w = (1 - ramp(0.22, 1.5, corner)) * ramp(130, 165, d)
    y[:] -= 0.39 * w * np.maximum(0, 192 - 0.35 * (a - 80) - d)
    relax(p, edges, w, 22)
    # Roll the lower edge of the chin toward the cheek, easing the central
    # shelf and rounding the transition down into the throat.
    a, d = abs(x), -y
    face = ramp(38, 110, d) * (1 - ramp(160, 217, a))
    jaw = ramp(434, 473, z) * (1 - ramp(485, 551, z)) * face
    z[:] += jaw * (-2 + 6 * ramp(20, 175, a))
    # Broaden the chin and round its underside while keeping the smile intact.
    patch = ramp(465, 503, z) * (1 - ramp(530, 558, z)) * ramp(70, 143, d) * (1 - ramp(110, 184, a))
    slope = np.exp(-(((z - 506) / 32) ** 2))
    y[:] -= 4.2 * slope * np.exp(-(((a - 87) / 57) ** 2)) * face * (1 - ramp(526, 557, z))
    # Reduce the squarish corners where the lower cheek meets the throat.
    contour = ramp(457, 498, z) * (1 - ramp(512, 566, z)) * ramp(69, 193, a) * (1 - ramp(218, 236, a))
    contour *= ramp(-35, 47, d)
    x[:] -= np.sign(x) * 3.6 * contour
    z[:] += 1.4 * contour
    y[:] += patch * (1.9 * np.exp(-(((z - 536) / 30) ** 2)) - 2.4 * np.exp(-(((z - 498) / 28) ** 2)))
    relax(p, edges, np.maximum(patch, contour), 225)
    # Remove the step where the underside of each cheek meets the chin.
    cheek = (
        ramp(75, 115, a)
        * (1 - ramp(184, 213, a))
        * ramp(476, 520, z)
        * (1 - ramp(553, 592, z))
        * ramp(50, 128, d)
    )
    relax(p, edges, np.maximum(jaw * 0.28, cheek), 220)
    return p


def balance_face(p, edges):
    x, y, z = p.T
    a, d = abs(x), -y
    # Push the exposed eye surface forward with a broad falloff into the lids.
    r2 = ((a - 87) / 47) ** 2 + ((z - 651) / 49) ** 2
    eye = np.maximum(0, 1 - r2 / 1.93) ** 2 * ramp(99, 138, d)
    y[:] -= 10.5 * eye

    # Widen the eye opening locally, holding the bridge and cheeks in place.
    opening = (1 - ramp(0.78, 2.55, r2)) * ramp(108, 137, d) * (1 - ramp(178, 204, d))
    x[:] += 0.094 * np.sign(x) * (a - 87) * opening
    z[:] += 0.045 * (z - 651) * opening
    relax(p, edges, opening * ramp(660, 685, z), 6)

    # Compress the two muzzle lobes towards the cheek plane. Protect the
    # nose tip and the crease between the upper lip and the chin.
    plane = 216.3664 - 0.0044 * x**2
    excess = d - plane
    height = 0.5 * (excess + np.hypot(excess, 3))
    pad = (1 - ramp(58, 94, a)) * ramp(543, 567, z) * (1 - ramp(599, 626, z)) * ramp(147, 184, d)
    nose = (1 - ramp(18, 44, a)) * ramp(582, 605, z)
    y[:] += pad * (0.46 * height * (1 - nose) + 4.5 * nose)
    # Keep a narrow indentation from the nose down to the smile.
    y[:] += (
        2.6 * np.exp(-((x / 4.2) ** 2)) * ramp(555, 566, z) * (1 - ramp(582, 592, z)) * ramp(194, 209, d)
    )
    blend = ramp(36, 67, a) * (1 - ramp(74, 108, a)) * ramp(563, 584, z) * (1 - ramp(600, 619, z))
    relax(p, edges, blend * ramp(147, 185, d), 85)
    return p


def round_contour(p, edges):
    x, y, z = p.T
    a, d = abs(x), -y
    # Fill the curved underside of the chin. Taper to zero below the lip.
    chin = ramp(439, 483, z) * (1 - ramp(480, 551, z)) * ramp(65, 149, d)
    central = np.exp(-((x / 125) ** 2))
    # Taper the outer cheek between the smile and the ear root.
    side = (
        ramp(474, 523, z)
        * (1 - ramp(525, 609, z))
        * ramp(99, 188, a)
        * (1 - ramp(209, 246, a))
        * ramp(-85, 40, d)
    )
    # Wrap the surface underneath each cheek around the mouth corners.
    cheek = (
        ramp(464, 508, z)
        * (1 - ramp(510, 592, z))
        * ramp(6, 118, a)
        * (1 - ramp(144, 212, a))
        * ramp(20, 129, d)
    )
    cheek *= 1 - ramp(509, 552, z) * (1 - ramp(84, 131, a))
    y[:] -= (8 + 5 * central) * chin + 7 * cheek
    z[:] -= (4 + 6 * central) * chin
    x[:] -= np.sign(x) * (1 + 6 * ramp(496, 568, z)) * side
    relax(p, edges, np.maximum.reduce([side, chin, cheek]), 420)
    return p


def soft_transition(p, edges):
    x, y, z = p.T
    a, d = abs(x), -y
    # Blend the jaw into the cheeks. Preserve the front lip and the throat.
    jaw = ramp(446, 491, z) * (1 - ramp(491, 551, z)) * ramp(45, 140, d) * (1 - ramp(130, 193, a))
    side = ramp(15, 130, a)
    y[:] -= (3 + 6 * side) * jaw
    x[:] += np.sign(x) * 4 * side * jaw

    # Keep a soft arc beneath each cheek, tapering to zero around the smile.
    cheek = (
        ramp(84, 139, a)
        * (1 - ramp(174, 221, a))
        * ramp(472, 522, z)
        * (1 - ramp(565, 605, z))
        * ramp(32, 130, d)
    )
    y[:] -= 4 * np.exp(-(((z - 572) / 34) ** 2)) * cheek
    z[:] += 3.5 * cheek
    relax(p, edges, np.maximum(cheek, jaw), 410)

    # Soften the bend under the chin while keeping the neck visible.
    neck = ramp(419, 454, z) * (1 - ramp(473, 515, z)) * ramp(-47, 42, d) * (1 - ramp(153, 192, a))
    relax(p, edges, neck, 225)
    return p


ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "assets/tripo/round_apose"


def main():
    if "--soft-transition" in sys.argv:
        source, out = SRC / "round_contour/round_sculpt.blend", SRC / "soft_transition"
        operation = soft_transition
    elif "--round-contour" in sys.argv:
        source, out = SRC / "face_balance/round_sculpt.blend", SRC / "round_contour"
        operation = round_contour
    elif "--balance-face" in sys.argv:
        source, out = SRC / "soft_face/round_sculpt.blend", SRC / "face_balance"
        operation = balance_face
    elif "--soften-face" in sys.argv:
        source, out = SRC / "sculpt/round_sculpt.blend", SRC / "soft_face"
        operation = refine_expression
    else:
        source, out = SRC / "tripo_round.blend", SRC / "sculpt"
        operation = sculpt
    out.mkdir(exist_ok=True)
    bpy.ops.wm.open_mainfile(filepath=str(source))
    bpy.context.preferences.filepaths.save_version = 0
    ob = bpy.data.objects["RoundMonster"]
    assert ob.type == "MESH" and not ob.modifiers and not ob.parent
    bpy.context.view_layer.objects.active = ob
    ob.select_set(True)
    mesh = ob.data
    assert len(mesh.polygons) == 1976564
    if operation is sculpt:
        # Reconnect the vertices duplicated along the imported UV seams
        # before sculpting. Keep UV coordinates per corner.
        if mesh.has_custom_normals:
            bpy.ops.mesh.customdata_custom_splitnormals_clear()
        bpy.ops.object.shade_smooth()
        if "sharp_edge" in mesh.attributes:
            mesh.attributes.remove(mesh.attributes["sharp_edge"])
        weld = ob.modifiers.new("Reconnect seams", "WELD")
        weld.merge_threshold = 1e-7
        bpy.ops.object.modifier_apply(modifier=weld.name)
        mesh = ob.data
    v = np.empty((len(mesh.vertices), 3), dtype="f")
    e = np.empty((len(mesh.edges), 2), dtype="i")
    mesh.vertices.foreach_get("co", v.ravel())
    mesh.edges.foreach_get("vertices", e.ravel())
    # All sculpt masks are in millimetres on the 964 mm A-pose.
    result = operation(v.astype(float) * 1000, e)
    assert np.isfinite(result).all()
    v[:] = result / 1000
    mesh.vertices.foreach_set("co", v.ravel())
    mesh.update()
    bpy.context.view_layer.update()
    assert not mesh.validate(verbose=True)
    assert len(mesh.polygons) == 1976564
    f = np.empty((len(mesh.polygons), 3), dtype="i")
    mesh.loops.foreach_get("vertex_index", f.ravel())
    edge_ids = np.empty(len(mesh.loops), dtype="i")
    mesh.loops.foreach_get("edge_index", edge_ids)
    assert np.all(np.bincount(edge_ids, minlength=len(e)) == 2)
    directed = np.sign(np.roll(f, -1, axis=1) - f).ravel()
    assert np.all(np.bincount(edge_ids, weights=directed) == 0)
    tree = BVHTree.FromPolygons(v, f, all_triangles=True)
    assert not tree.overlap(tree), "Self intersections"
    del tree
    print(
        "Closed mesh, consistent winding, no self intersections",
        len(v),
        "vertices",
        len(f),
        "faces",
        flush=True,
    )
    bpy.ops.wm.save_as_mainfile(filepath=str(out / "round_sculpt.blend"), compress=True)
    bpy.ops.export_scene.gltf(
        filepath=str(out / "round_sculpt.glb"),
        export_format="GLB",
        export_skins=False,
        export_morph=False,
        export_animations=False,
        export_normals=True,
        export_texcoords=False,
    )
    if "--review" in sys.argv:
        sys.path.insert(0, str(ROOT / "scripts"))
        import refine_tripo

        refine_tripo.REVIEW = out
        refine_tripo.review("clay")


if __name__ == "__main__":
    main()
