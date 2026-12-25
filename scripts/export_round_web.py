"""Export the latest round plush sculpt (plush_portrait) with a precision Blender Cat Rig (v6).

Reads assets/tripo/round_apose/plush_portrait/round_plush.blend (READ-ONLY) and cached
assets/tripo/round_apose/tripo_rigged.glb, producing TWO artifacts:
  1. Editable master Blender rig: assets/blender/fluffy_monster_cat_rig.blend
     - 54 precision feline deform joints (Neck, Clavicle_L/R, 3-seg radar/airplane Ears,
       3-seg question-mark Tail, Jaw, UpperLip, LowerLip, MuzzlePad_L/R, MouthCorner_L/R,
       NoseTip, Cheek_L/R, BrowIn/Out_L/R + all legacy MonsterRig names preserved)
     - 7 non-deform animator control bones: Leg IK (IK_Foot_L/R + Pole_Knee_L/R) and
       binocular EyeTarget_Root/L/R (DAMPED_TRACK on Eye_L/R)
     - Native Bezier (AUTO_CLAMPED) F-Curves across all 11 feline animation clips
  2. Lightweight real-time WebGL GLB: web-studio/assets/fluffy_monster_round.glb
     - 54 deform joints (export_def_bones=True), strictly 4-bone normalized WEIGHTS_0 == 1.0
     - Single-primitive MonsterBody (31,998 tris) + single-primitive outward-normal MonsterEye_L/R
     - Cycles-matched attributes:
         COLOR_0 (Coat): plush albedo (Iris linear RGB on eyes)
         _FUR_DATA (VEC4): [fur_length_norm, baked_ao, lift_norm, roughness]
         _FUR_FLOW (VEC3): glTF Y-up tangent-plane comb vector
         _MOUTH_CLEAN (VEC4): [cleanR, cleanG, cleanB, smile_mask] (erases baked :3 smile)
         _MOUTH_EMOTE (VEC4): [sad_pout_seam, open_cavity_mask, philtrum_soft, nose_blush]
     - Zero-sticker plush mouths (MonsterSadMouth permanently hidden; sad pout shaded natively
       on MonsterBody + 155k fur strands via _MOUTH_EMOTE.r + drooping facial bones/morphs)
     - All 11 feline animations baked at 30fps with 0 antipodal quaternion flips & 0 horn fur.
"""

import json
import math
import struct
import sys
from pathlib import Path

import bmesh
import bpy
import numpy as np
from mathutils import Euler, Vector
from mathutils.bvhtree import BVHTree

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from build_round_plush import blend, horn_limit, paint, trims, unit
from sculpt_plush_face import sculpt as face_sculpt
from sculpt_round_tripo import ramp

SOURCE = ROOT / "assets/tripo/round_apose/plush_portrait/round_plush.blend"
TRIPO_RIGGED = ROOT / "assets/tripo/round_apose/tripo_rigged.glb"
OUT_BLEND = ROOT / "assets/blender/fluffy_monster_cat_rig.blend"
OUT_GLB = ROOT / "web-studio/assets/fluffy_monster_round.glb"

FPS = 30
TARGET_BODY_TRIS = 32000
EYE_RADIUS = 0.0595


def smoothstep(edge0, edge1, x):
    t = np.clip((x - edge0) / (edge1 - edge0), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def smootherstep(t: float) -> float:
    t = max(0.0, min(1.0, float(t)))
    return t * t * t * (t * (6.0 * t - 15.0) + 10.0)


def overshoot_ease(t: float, k: float = 1.35) -> float:
    t = max(0.0, min(1.0, float(t)))
    u = t - 1.0
    return 1.0 + u * u * ((k + 1.0) * u + k)


def asymmetric_breathe(u: float) -> float:
    """Organic feline breathing: ~42% quicker inhale, buoyant crest, ~58% softer exhale."""
    cyc = u % 1.0
    return 0.5 - 0.5 * math.cos(2.0 * math.pi * (cyc ** 0.82))


def saccade_step(t: float, t0: float, dur: float = 0.05) -> float:
    """Weightless 50ms cubic ease-out eye dart (eyes lead head by 80-120ms)."""
    if t <= t0:
        return 0.0
    if t >= t0 + dur:
        return 1.0
    x = (t - t0) / dur
    return 1.0 - (1.0 - x) ** 3


def activate(obj):
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj


def mesh_coords(mesh) -> np.ndarray:
    co = np.empty(len(mesh.vertices) * 3, dtype=np.float32)
    mesh.vertices.foreach_get("co", co)
    return co.reshape(-1, 3)


def mesh_normals(mesh) -> np.ndarray:
    no = np.empty(len(mesh.vertices) * 3, dtype=np.float32)
    mesh.vertices.foreach_get("normal", no)
    return no.reshape(-1, 3)


def decimate(obj, target_tris: int):
    """Uniformly decimate body to target_tris, then locally subdivide ONLY the mouth/lip patch (4x density)."""
    activate(obj)
    obj.data.calc_loop_triangles()
    cur = len(obj.data.loop_triangles)
    if cur > target_tris:
        mod = obj.modifiers.new("WebDecimate", "DECIMATE")
        mod.ratio = max(0.005, min(1.0, target_tris / float(cur)))
        bpy.ops.object.modifier_move_to_index(modifier=mod.name, index=0)
        bpy.ops.object.modifier_apply(modifier=mod.name)

    # Locally subdivide ONLY the front mouth/lip patch (~450 faces -> ~1,800 silky smooth faces!)
    # Keeps horns, ears, and body 100% intact while giving 4x resolution along the lip rims & concave cavity!
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    mouth_edges = set()
    for f in bm.faces:
        c = f.calc_center_median()
        if abs(c.x) < 0.106 and c.y < -0.142 and 0.500 < c.z < 0.598:
            for e in f.edges:
                mouth_edges.add(e)
    if mouth_edges:
        bmesh.ops.subdivide_edges(
            bm,
            edges=list(mouth_edges),
            cuts=1,
            use_grid_fill=True,
            smooth=0.25,
            quad_corner_type="STRAIGHT_CUT",
        )
        bmesh.ops.triangulate(bm, faces=[f for f in bm.faces if len(f.verts) > 3])
        bm.to_mesh(obj.data)
        obj.data.update()
    bm.free()


def compute_baked_ao(body_obj, eyes, samples=48, max_dist=0.24) -> np.ndarray:
    """48-sample dual-radius hemisphere raycast AO against body + eyeballs + ground plane."""
    all_verts = []
    all_polys = []
    offset = 0
    for ob in [body_obj, *eyes]:
        m = ob.data
        v_co = mesh_coords(m)
        mat = np.array(ob.matrix_world, dtype=np.float32)
        v_w = v_co @ mat[:3, :3].T + mat[:3, 3]
        all_verts.append(v_w)
        m.calc_loop_triangles()
        tris = np.empty(len(m.loop_triangles) * 3, dtype=np.int32)
        m.loop_triangles.foreach_get("vertices", tris)
        all_polys.append(tris.reshape(-1, 3) + offset)
        offset += len(v_w)

    floor_v = np.array(
        [[-1.6, -1.6, -0.001], [1.6, -1.6, -0.001], [1.6, 1.6, -0.001], [-1.6, 1.6, -0.001]],
        dtype=np.float32,
    )
    floor_p = np.array([[0, 1, 2], [0, 2, 3]], dtype=np.int32) + offset
    all_verts.append(floor_v)
    all_polys.append(floor_p)

    verts_np = np.vstack(all_verts)
    polys_np = np.vstack(all_polys)
    bvh = BVHTree.FromPolygons(verts_np.tolist(), polys_np.tolist(), all_triangles=True)

    p = mesh_coords(body_obj.data)
    n = unit(mesh_normals(body_obj.data))

    k = np.arange(samples, dtype=np.float32) + 0.5
    phi = np.arccos(np.sqrt(1.0 - k / samples))
    theta = k * (math.pi * (3.0 - math.sqrt(5.0)))
    hem = np.stack(
        [np.sin(phi) * np.cos(theta), np.sin(phi) * np.sin(theta), np.cos(phi)],
        axis=1,
    )

    short_dist = 0.052
    ao_broad = np.ones(len(p), dtype=np.float32)
    ao_short = np.ones(len(p), dtype=np.float32)
    eps = 0.0016
    for i in range(len(p)):
        nz = n[i]
        up = (
            np.array([0.0, 0.0, 1.0], dtype=np.float32)
            if abs(nz[2]) < 0.9
            else np.array([1.0, 0.0, 0.0], dtype=np.float32)
        )
        tx = np.cross(up, nz)
        tx /= max(float(np.linalg.norm(tx)), 1e-8)
        ty = np.cross(nz, tx)
        origin = Vector((p[i] + nz * eps).tolist())
        occ_b = 0.0
        occ_s = 0.0
        for d in hem:
            direction = tx * d[0] + ty * d[1] + nz * d[2]
            hit, _, _, dist = bvh.ray_cast(origin, Vector(direction.tolist()), max_dist)
            if hit is not None:
                occ_b += 1.0 - (dist / max_dist) * 0.68
                if dist < short_dist:
                    occ_s += 1.0 - (dist / short_dist)
        ao_broad[i] = 1.0 - (occ_b / samples)
        ao_short[i] = 1.0 - (occ_s / samples)

    ao = np.clip(0.58 * ao_broad + 0.42 * ao_short, 0.0, 1.0)
    edges = np.empty(len(body_obj.data.edges) * 2, dtype=np.int32)
    body_obj.data.edges.foreach_get("vertices", edges)
    e0, e1 = edges[0::2], edges[1::2]
    deg = np.maximum(np.bincount(np.r_[e0, e1], minlength=len(p)).astype(np.float32), 1.0)
    acc = np.bincount(e0, weights=ao[e1], minlength=len(p)) + np.bincount(e1, weights=ao[e0], minlength=len(p))
    ao = 0.62 * ao + 0.38 * (acc / deg)

    ao = np.clip(0.24 + 0.80 * (ao ** 1.12), 0.24, 1.0)
    return ao.astype(np.float32)


def compute_round_fur_fields(body_obj, horn_bvh: BVHTree, eye_l_pos: Vector, eye_r_pos: Vector):
    """Port exact Cycles plush_groom + plush_face fur length, Y-up comb flow, lift, and roughness."""
    p_m = mesh_coords(body_obj.data)
    p = p_m * 1000.0  # mm
    n = unit(mesh_normals(body_obj.data))

    x, y, z = p.T
    ax = np.abs(x)
    s = np.sign(x)
    d = -y

    ex_mm = abs(float(eye_l_pos.x)) * 1000.0
    ey_mm = float(eye_l_pos.y) * 1000.0
    ez_mm = float(eye_l_pos.z) * 1000.0
    ball_actual = np.sqrt((ax - ex_mm) ** 2 + (y - ey_mm) ** 2 + (z - ez_mm) ** 2)
    inv_inf = (1.0 - ramp(62.0, 94.0, ball_actual)) * ramp(0.0, 11.0, ax)
    p_pre = p.copy()
    p_pre[:, 0] -= s * 6.5 * inv_inf
    p_pre[:, 1] -= 3.0 * inv_inf
    p_pre[:, 2] += 6.0 * inv_inf

    _, length, rough = paint(p_pre)
    _, _, trim = face_sculpt(p_pre)
    length = length * trim

    # v12: Restore full continuous plush muzzle fur length across the :3 smile line & upturned corners!
    # (paint() put `line` in `solid` -> length=0, and face_sculpt trimmed smile/corner -> bald smile trench!)
    # furShader.js dynamically trims only the crisp :3 line when uMouthHide==0, so poke/sad/tickle/feed
    # grow back 100% seamless plush nap with ZERO bald upturned smile trench!
    nosew_f = np.interp(
        z, [587, 590, 592, 596, 604, 612, 617, 621, 625, 629, 632], [0, 5, 9, 13, 25, 32, 33, 32, 27, 15, 0]
    )
    nose_f = (
        (1.0 - ramp(-1.5, 2.0, ax - nosew_f))
        * ramp(585.0, 590.0, z)
        * (1.0 - ramp(629.0, 634.0, z))
        * ramp(195.0, 212.0, d)
    )
    not_nose_f = nose_f < 0.05
    smilez_f = np.interp(
        ax,
        [0, 6, 15, 26, 39, 51, 60, 68, 74, 80, 86, 98, 108],
        [565, 562, 559, 557, 556, 558, 561, 565, 570, 575, 576, 577, 578],
    )
    front_f = ramp(142.0, 174.0, d)
    smile_bald = (
        (front_f > 0.10)
        & not_nose_f
        & (ball_actual > EYE_RADIUS * 1000.0 + 7.0)
        & (
            ((np.abs(z - smilez_f) < 10.0) & (ax < 104.0))
            | ((ax < 7.0) & (z > 556.0) & (z < 587.0))
            | ((np.hypot((ax - 82.0) / 22.0, (z - 575.0) / 14.0) < 1.0))
        )
    )
    if np.any(smile_bald):
        edges_f = np.empty(len(body_obj.data.edges) * 2, dtype=np.int32)
        body_obj.data.edges.foreach_get("vertices", edges_f)
        ef0, ef1 = edges_f[0::2], edges_f[1::2]
        deg_f = np.maximum(np.bincount(np.r_[ef0, ef1], minlength=len(p)).astype(np.float32), 1.0)
        len_filled = length.copy()
        # 220 harmonic inpainting passes over the 4x-subdivided muzzle so smile fur == surrounding muzzle nap!
        for _ in range(220):
            acc_l = np.bincount(ef0, weights=len_filled[ef1], minlength=len(p)) + np.bincount(
                ef1, weights=len_filled[ef0], minlength=len(p)
            )
            len_filled[smile_bald] = acc_l[smile_bald] / deg_f[smile_bald]
        length[smile_bald] = np.maximum(length[smile_bald], len_filled[smile_bald])

    eye_clear = ramp(EYE_RADIUS * 1000.0 + 1.8, EYE_RADIUS * 1000.0 + 6.5, ball_actual)
    length *= eye_clear

    horn, collar, border = trims(p)
    length *= (horn <= 0.001).astype(np.float32)
    ids = np.flatnonzero((z > 640.0) & (ax < 340.0))
    if len(ids) > 0:
        dists = np.array([horn_bvh.find_nearest(Vector(pt.tolist()))[-1] for pt in p[ids]], dtype=np.float32)
        length[ids] = np.where(dists < 2.2, 0.0, np.minimum(length[ids], np.maximum(0.0, dists - 2.2) * 0.62))

    bound = np.maximum.reduce(
        [
            0.8 * (805.0 - z - 0.75 * (ax - 126.0)),
            74.0 - ax,
            ax - horn_limit(z),
            770.0 - z,
        ]
    )
    length = np.minimum(length, np.maximum(0.0, bound) * 0.62)

    ear = ramp(186, 240, ax) * ramp(440, 530, z)
    bowl = np.hypot((ax - 274.0 - 0.15 * (z - 686.0)) / 103.0, (z - 686.0) / 110.0)
    ear_lip = ear * (1.0 - ramp(22, 62, y - 0.25 * (ax - 266.0)))
    length *= 1.0 - 0.80 * ear_lip * (1.0 - ramp(0.95, 1.21, bowl))
    length = np.minimum(length, 60.0)
    length = np.where(length < 1.2, 0.0, length)

    head = ramp(440, 530, z)
    face = head * ramp(35, 164, d)
    arm = ramp(190, 245, ax) * (1.0 - ramp(409, 470, z))
    brow = ramp(597, 715, z)

    comb = np.zeros_like(p)
    comb[:, 0] = s * (0.17 + 0.62 * arm + 0.65 * face + 0.63 * ear) * ramp(0, 54, ax)
    comb[:, 1] = 0.38 * head - 0.55 * (1.0 - head) - 0.16 * ear
    comb[:, 2] = -1.0 + 0.76 * face + 0.46 * arm + ear * 1.16
    comb[:, 2] += face * (brow * 0.92 - 0.51 * (1.0 - brow))
    comb[:, 2] -= 0.92 * face * np.exp(-(((z - 495.0) / 60.0) ** 2))

    u = ax - ex_mm
    v = z - ez_mm
    ring = face * np.exp(-(((np.hypot(u, v) - 47.0) / 19.0) ** 2))
    comb[:, 0] += s * u / 26.0 * ring
    comb[:, 2] += v / 32.0 * ring

    bridge = face * ramp(613, 668, z) * (1.0 - ramp(740, 820, z))
    arc = np.column_stack((s * ramp(0, 90, ax), np.full(len(p), 0.12), 1.22 - 1.86 * ramp(38, 145, ax)))
    comb = blend(comb, arc, bridge * ramp(48, 83, np.hypot(u, v)))

    muzzle = face * (1.0 - ramp(66, 106, ax)) * ramp(543, 582, z) * (1.0 - ramp(600, 630, z))
    comb = blend(comb, np.column_stack((s * ramp(0, 30, ax), np.full(len(p), -0.1), (ax - 65.0) / 105.0)), muzzle)

    blush = face * (1.0 - ramp(30, 52, np.hypot(ax - 127.0, z - 577.0)))
    cheek = np.column_stack((s * (ax - 119.0) / 40.0, np.full(len(p), -0.18), (z - 589.0) / 44.0))
    comb = blend(comb, cheek, blush * 0.81)

    bib = ramp(62, 120, d) * (1.0 - ramp(140, 191, ax)) * (1.0 - head) * ramp(35, 145, z)
    flow = np.column_stack(
        (x / 114.0 * (1.16 * ramp(133, 366, z) - 0.52), np.full(len(p), -0.10), np.full(len(p), -1.0))
    )
    comb = blend(comb, flow, bib)

    comb = blend(comb, np.column_stack((s * 0.88, -0.28 * np.ones(len(p)), -0.58 * np.ones(len(p)))), collar)
    comb = blend(comb, np.column_stack((s * (z - 673.0) / 115.0, -0.42 * np.ones(len(p)), -(ax - 275.0) / 112.0)), border)

    tangent_bl = unit(comb - n * (comb * n).sum(axis=1, keepdims=True))
    tangent_gltf = unit(np.column_stack((tangent_bl[:, 0], tangent_bl[:, 2], -tangent_bl[:, 1])))

    trim_edge = np.maximum(collar, border)
    lift = np.clip(0.55 + 0.16 * trim_edge - 0.15 * face + 0.22 * blush, 0.25, 0.95).astype(np.float32)
    length_norm = np.clip(length / 60.0, 0.0, 1.0).astype(np.float32)
    rough = np.clip(rough, 0.12, 0.96).astype(np.float32)
    return length_norm, lift, rough, tangent_gltf.astype(np.float32)


def compute_mouth_attributes(body_obj) -> tuple[np.ndarray, np.ndarray]:
    """Compute _mouth_clean [cleanRGB, smile_mask] and _mouth_emote [sad_pout_seam, open_cavity, philtrum, nose_blush].

    Zero-sticker plush mouth contract (CAT_RIG_MOTION_SPEC §3):
      - _mouth_clean erases the baked :3 dark smile line & groove AO on both skin & 155k fur strands.
      - _mouth_emote.r paints a soft, feathered downturned baby-cat (⌒) pout crevice directly on MonsterBody
        so sad tears needs NO glued-on MonsterSadMouth wire!
      - _mouth_emote.g paints the feathered inner-lip shadow when Jaw truly opens.
      - _mouth_emote.b preserves soft philtrum continuity below the glossy pink nose.
    """
    mesh = body_obj.data
    p = mesh_coords(mesh) * 1000.0  # mm
    x, y, z = p.T
    ax = np.abs(x)
    d = -y

    coat_attr = mesh.color_attributes["Coat"]
    coat_rgba = np.empty(len(p) * 4, dtype=np.float32)
    coat_attr.data.foreach_get("color", coat_rgba)
    coat_rgb = coat_rgba.reshape(-1, 4)[:, :3]

    # Exact nose exclusion mask so glossy pink nose is NEVER altered
    nosew = np.interp(
        z, [587, 590, 592, 596, 604, 612, 617, 621, 625, 629, 632], [0, 5, 9, 13, 25, 32, 33, 32, 27, 15, 0]
    )
    nose = (
        (1.0 - ramp(-2.0, 2.0, ax - nosew))
        * ramp(584.0, 589.0, z)
        * (1.0 - ramp(629.0, 634.0, z))
        * ramp(195.0, 210.0, d)
    )
    not_nose = 1.0 - ramp(0.02, 0.24, nose)

    smilez = np.interp(
        ax,
        [0, 6, 15, 26, 39, 51, 60, 68, 74, 80, 86, 98, 108],
        [565, 562, 559, 557, 556, 558, 561, 565, 570, 575, 576, 577, 578],
    )
    front = ramp(140.0, 174.0, d)
    # Crisp :3 smile line + philtrum stem (value -> 1.0: drives dynamic fur trim at rest & full erasure when hidden)
    happy_crisp = (1.0 - ramp(1.4, 4.2, np.abs(z - smilez))) * (1.0 - ramp(77.0, 86.0, ax))
    stem_crisp = (1.0 - ramp(0.9, 3.4, ax)) * ramp(558.0, 563.0, z) * (1.0 - ramp(583.0, 587.5, z))
    crisp_line = front * np.clip(happy_crisp + stem_crisp, 0.0, 1.0) * not_nose

    # Widened halo covering the ENTIRE upturned Tripo smile corners & dimples up to blush inner edge (|x| <= 108mm)
    # Kept around 0.50 in _MOUTH_CLEAN.a so rest fur stays lush while uMouthHide*a*2.2 erases 100% of corner color/AO!
    smile_halo = np.exp(-(((z - smilez) / 8.5) ** 2)) * (1.0 - ramp(84.0, 108.0, ax))
    corner_dimp = np.exp(-(((ax - 84.0) / 19.0) ** 2 + ((z - 576.0) / 14.0) ** 2))
    halo_zone = front * np.clip(0.55 * smile_halo + 0.52 * corner_dimp, 0.0, 0.55) * not_nose

    inpaint_zone = np.maximum(crisp_line, halo_zone)

    edges = np.empty(len(mesh.edges) * 2, dtype=np.int32)
    mesh.edges.foreach_get("vertices", edges)
    e0, e1 = edges[0::2], edges[1::2]
    deg = np.maximum(np.bincount(np.r_[e0, e1], minlength=len(p)).astype(np.float32), 1.0)

    inpaint_mask = inpaint_zone >= 0.04
    clean_rgb = coat_rgb.copy()
    for _ in range(60):
        nxt = np.empty_like(clean_rgb)
        for c in range(3):
            acc = np.bincount(e0, weights=clean_rgb[e1, c], minlength=len(p)) + np.bincount(
                e1, weights=clean_rgb[e0, c], minlength=len(p)
            )
            nxt[:, c] = acc / deg
        clean_rgb[inpaint_mask] = nxt[inpaint_mask]

    acc_c = np.bincount(e0, weights=crisp_line[e1], minlength=len(p)) + np.bincount(
        e1, weights=crisp_line[e0], minlength=len(p)
    )
    crisp_smooth = np.clip((0.72 * crisp_line + 0.28 * (acc_c / deg)) * 1.15, 0.0, 1.0) * not_nose
    smile_mask = np.maximum(crisp_smooth, halo_zone) * not_nose
    smile_mask = np.where(smile_mask < 0.01, 0.0, smile_mask).astype(np.float32)

    # _MOUTH_EMOTE channels (v11 exact per-shape cavity masks for zero-hair-poke fur retraction & berry shading):
    # .r = sad_pout_seam: soft feathered baby-cat downturned (⌒) arch (cos(s*pi/2), zero sharp ^ beak!)
    s_arc = np.clip(ax / 52.0, 0.0, 1.0)
    pout_z = 561.0 - 13.0 * (1.0 - np.cos(s_arc * math.pi * 0.5))
    sad_pout_seam = (
        front
        * np.exp(-(((z - pout_z) / 3.4) ** 2))
        * (1.0 - ramp(36.0, 56.0, ax))
        * not_nose
    )
    # .g = open_laugh_cavity: exact interior of D/U-shaped mouth_open_laugh (ref_03_greet_wave.png style!)
    u_laugh = np.clip(ax / 54.0, 0.0, 1.0)
    z_top_mm = 567.0 + 11.5 * (u_laugh ** 1.7)
    z_bot_mm = 528.0 + 50.5 * (u_laugh ** 2.15)
    below_top = 1.0 - smoothstep(z_top_mm - 5.0, z_top_mm + 2.5, z)
    above_bot = smoothstep(z_bot_mm - 3.5, z_bot_mm + 5.0, z)
    in_laugh_w = 1.0 - smoothstep(43.0, 54.0, ax)
    open_laugh_cavity = front * below_top * above_bot * in_laugh_w * not_nose

    # .b = philtrum_soft: delicate vertical philtrum under pink nose (for sad pout continuity)
    philtrum_soft = (
        front
        * np.exp(-((ax / 3.2) ** 2))
        * ramp(558.0, 564.0, z)
        * (1.0 - ramp(583.0, 588.5, z))
        * not_nose
    )
    # .a = open_ooh_cavity: exact compact circular interior of mouth_ooh ("o" surprise mouth!)
    r_ooh = np.hypot(ax / 21.0, (z - 554.0) / 23.0)
    open_ooh_cavity = front * (1.0 - smoothstep(0.56, 0.92, r_ooh)) * not_nose

    mouth_clean = np.column_stack((np.clip(clean_rgb, 0.0, 1.0), smile_mask)).astype(np.float32)
    mouth_emote = np.column_stack(
        (
            np.clip(sad_pout_seam, 0.0, 1.0),
            np.clip(open_laugh_cavity, 0.0, 1.0),
            np.clip(philtrum_soft, 0.0, 1.0),
            np.clip(open_ooh_cavity, 0.0, 1.0),
        )
    ).astype(np.float32)

    print(
        f"Computed _mouth_clean ({(smile_mask > 0.05).sum()} verts) & _mouth_emote "
        f"(sad_seam={(sad_pout_seam > 0.25).sum()}, open_laugh={(open_laugh_cavity > 0.25).sum()}, "
        f"phil={(philtrum_soft > 0.25).sum()}, open_ooh={(open_ooh_cavity > 0.25).sum()})",
        flush=True,
    )
    return mouth_clean, mouth_emote


def make_eye_material():
    """Single glossy PBR material reading Iris vertex color (zero glTF warnings)."""
    mat = bpy.data.materials.new("Mat_Eye")
    tree = mat.node_tree
    bsdf = tree.nodes["Principled BSDF"]
    vc = tree.nodes.new("ShaderNodeVertexColor")
    vc.layer_name = "Iris"
    tree.links.new(vc.outputs["Color"], bsdf.inputs["Base Color"])
    bsdf.inputs["Roughness"].default_value = 0.06
    bsdf.inputs["Coat Weight"].default_value = 1.0
    bsdf.inputs["Coat Roughness"].default_value = 0.03
    return mat


def build_clean_eye(name: str, bone_name: str, center: Vector, rot_euler: Euler, mat_eye):
    """Build single-primitive outward-normal polar UV sphere matching Cycles Eye.L/R exactly."""
    n_seg = 48
    rings_deg = [
        0.0, 7.0, 15.0, 22.0, 28.4, 29.14,
        29.7, 32.0, 35.0, 38.0, 40.5, 41.20,
        41.8, 43.5, 45.32,
        46.1, 52.0, 62.0, 75.0, 92.0, 112.0, 134.0, 156.0, 180.0,
    ]
    rings_rad = [math.radians(d) for d in rings_deg]

    local_verts = [(0.0, -EYE_RADIUS, 0.0)]
    uv_per_vert = [(0.5, 0.5)]
    theta_per_vert = [0.0]
    phi_per_vert = [0.0]

    for th in rings_rad[1:-1]:
        rad = EYE_RADIUS * math.sin(th)
        y_loc = -EYE_RADIUS * math.cos(th)
        r_uv = (th / math.pi) * 0.5
        for j in range(n_seg):
            ph = 2.0 * math.pi * j / n_seg
            local_verts.append((rad * math.cos(ph), y_loc, rad * math.sin(ph)))
            uv_per_vert.append((0.5 + r_uv * math.cos(ph), 0.5 + r_uv * math.sin(ph)))
            theta_per_vert.append(th)
            phi_per_vert.append(ph)

    local_verts.append((0.0, EYE_RADIUS, 0.0))
    uv_per_vert.append((0.5, 0.5))
    theta_per_vert.append(math.pi)
    phi_per_vert.append(0.0)

    faces = []
    n_mid = len(rings_rad) - 2
    for j in range(n_seg):
        jn = (j + 1) % n_seg
        faces.append((0, 1 + j, 1 + jn))
    for i in range(n_mid - 1):
        base0 = 1 + i * n_seg
        base1 = 1 + (i + 1) * n_seg
        for j in range(n_seg):
            jn = (j + 1) % n_seg
            faces.append((base0 + j, base1 + j, base1 + jn, base0 + jn))
    south = len(local_verts) - 1
    last_base = 1 + (n_mid - 1) * n_seg
    for j in range(n_seg):
        jn = (j + 1) % n_seg
        faces.append((last_base + j, south, last_base + jn))

    rot_m = rot_euler.to_matrix()
    world_verts = [tuple(rot_m @ Vector(v) + center) for v in local_verts]

    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(world_verts, [], faces)
    mesh.materials.append(mat_eye)

    bm_chk = bmesh.new()
    bm_chk.from_mesh(mesh)
    bmesh.ops.recalc_face_normals(bm_chk, faces=bm_chk.faces)
    bm_chk.to_mesh(mesh)
    bm_chk.free()
    mesh.update()
    co_chk = mesh_coords(mesh)
    no_chk = mesh_normals(mesh)
    rad_dir = unit(co_chk - np.array(center, dtype=np.float32)[None, :])
    mean_dot = float((rad_dir * no_chk).sum(axis=1).mean())
    if mean_dot < 0.0:
        mesh.flip_normals()
        mesh.update()
        no_chk = mesh_normals(mesh)
        mean_dot = float((rad_dir * no_chk).sum(axis=1).mean())
    assert mean_dot > 0.99, f"{name} eye normals not outward! mean_dot={mean_dot:.4f}"
    print(f"Built single-primitive {name}: {len(mesh.vertices)} verts, mean radial normal dot={mean_dot:.5f}", flush=True)

    uv_layer = mesh.uv_layers.new(name="UVMap")
    for poly in mesh.polygons:
        for li in poly.loop_indices:
            vi = mesh.loops[li].vertex_index
            uv_layer.data[li].uv = uv_per_vert[vi]

    th_deg = np.degrees(np.asarray(theta_per_vert, dtype=np.float32))
    ph_arr = np.asarray(phi_per_vert, dtype=np.float32)

    band = np.clip((th_deg - 29.14) / (41.20 - 29.14), 0.0, 1.0)
    fibers = 1.0 + 0.085 * np.sin(61.0 * ph_arr) + 0.05 * np.cos(29.0 * ph_arr)
    g = (0.042 + 0.39 * (0.5 - 0.5 * np.sin(ph_arr)) ** 2) * (0.52 + 0.48 * np.sin(band * math.pi)) * fibers
    iris_rgb = np.column_stack((g * 2.109, g * 0.792, g * 0.1074))

    pupil_rgb = np.array([0.003, 0.003, 0.003], dtype=np.float32)
    limbus_rgb = np.array([0.016, 0.016, 0.016], dtype=np.float32)
    sclera_rgb = np.array([0.310, 0.259, 0.219], dtype=np.float32)

    w_iris = smoothstep(28.5, 29.6, th_deg)
    w_limbus = smoothstep(40.6, 41.7, th_deg)
    w_sclera = smoothstep(44.8, 46.0, th_deg)

    col = pupil_rgb[None, :] * (1.0 - w_iris[:, None]) + iris_rgb * w_iris[:, None]
    col = col * (1.0 - w_limbus[:, None]) + limbus_rgb[None, :] * w_limbus[:, None]
    col = col * (1.0 - w_sclera[:, None]) + sclera_rgb[None, :] * w_sclera[:, None]
    rgba = np.column_stack((np.clip(col, 0.0, 1.0), np.ones(len(col), dtype=np.float32))).astype(np.float32)

    ca = mesh.color_attributes.new(name="Iris", type="FLOAT_COLOR", domain="POINT")
    ca.data.foreach_set("color", rgba.ravel())
    mesh.color_attributes.active_color = ca
    mesh.color_attributes.render_color_index = 0
    mesh.update()

    ob = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(ob)
    activate(ob)
    bpy.ops.object.shade_smooth()
    ob.vertex_groups.new(name=bone_name).add(list(range(len(mesh.vertices))), 1.0, "REPLACE")
    return ob


def build_cat_hybrid_weights(body_obj) -> dict[str, tuple[tuple[float, float, float], tuple[float, float, float]]] | None:
    """Build 54-joint precision cat weights: Tripo neural biped core/limbs + Neck/Clavicle/3-seg Ear/Tail + 14 Cat Face bones.

    Strictly enforces <= 4 normalized influences per vertex (WEIGHTS_0.sum() == 1.000000).
    """
    n_verts = len(body_obj.data.vertices)
    p = mesh_coords(body_obj.data)
    x, y, z = p.T
    ax_mm = np.abs(x) * 1000.0
    y_mm = y * 1000.0
    z_mm = z * 1000.0
    d_mm = -y_mm

    # Save RoundRig's refined ear total mask (refined_ears) before transferring Tripo body weights
    old_by_idx = {vg.index: vg.name for vg in body_obj.vertex_groups}
    ear_l_saved = np.zeros(n_verts, dtype=np.float32)
    ear_r_saved = np.zeros(n_verts, dtype=np.float32)
    for v in body_obj.data.vertices:
        for g in v.groups:
            nm = old_by_idx.get(g.group)
            if nm in ("Ear.L", "EarTip.L"):
                ear_l_saved[v.index] += g.weight
            elif nm in ("Ear.R", "EarTip.R"):
                ear_r_saved[v.index] += g.weight

    pivots = None
    tripo_mapping = {
        "Pelvis": ["tripo::1_Left_Limb_0"],
        "Spine": ["tripo::Spine_0"],
        "Chest": ["tripo::Spine_1", "bone_18", "bone_19"],
        "Head": ["tripo::Head_0", "tripo::Head_1", "tripo::Head_2", "bone_15", "bone_16", "bone_17"],
        "Tail": ["bone_29", "bone_31", "bone_30"],
        "Arm_L_1": ["bone_3", "bone_4"],
        "Arm_L_2": ["tripo::0_Right_Limb_0"],
        "Paw_L": ["tripo::0_Right_Limb_1"],
        "Arm_R_1": ["tripo::Spine_2", "tripo::0_Left_Limb_0"],
        "Arm_R_2": ["tripo::0_Left_Limb_1"],
        "Paw_R": ["tripo::0_Left_Limb_2"],
        "Leg_L": ["tripo::1_Left_Limb_1"],
        "Shin_L": ["tripo::1_Left_Limb_2"],
        "Foot_L": ["tripo::1_Left_Limb_3"],
        "Leg_R": ["bone_26"],
        "Shin_R": ["bone_27"],
        "Foot_R": ["bone_28"],
    }

    base_accum = {k: np.zeros(n_verts, dtype=np.float32) for k in tripo_mapping}

    if TRIPO_RIGGED.exists():
        before_objs = set(bpy.data.objects)
        bpy.ops.import_scene.gltf(filepath=str(TRIPO_RIGGED))
        imported = [o for o in bpy.data.objects if o not in before_objs]
        tripo_mesh = next((o for o in imported if o.type == "MESH" and len(o.vertex_groups) > 0), None)
        tripo_arm = next((o for o in imported if o.type == "ARMATURE"), None)
        if tripo_mesh is not None and tripo_arm is not None:
            body_h = float(p[:, 2].max() - p[:, 2].min())
            scale_f = body_h / 1.0
            tripo_arm.parent = None
            tripo_mesh.parent = None
            tripo_mesh.modifiers.clear()
            t_co = mesh_coords(tripo_mesh.data)
            t_co[:, 2] += 0.5
            t_aligned = np.column_stack((t_co[:, 1], -t_co[:, 0], t_co[:, 2])) * scale_f
            tripo_mesh.data.vertices.foreach_set("co", t_aligned.ravel())
            tripo_mesh.location = (0.0, 0.0, 0.0)
            tripo_mesh.rotation_euler = (0.0, 0.0, 0.0)
            tripo_mesh.scale = (1.0, 1.0, 1.0)
            tripo_mesh.data.update()

            def tripo_pt(bname, attr="head_local"):
                b = tripo_arm.data.bones.get(bname)
                if b is None:
                    return None
                w = tripo_arm.matrix_world @ getattr(b, attr)
                return Vector((w.y * scale_f, -w.x * scale_f, w.z * scale_f))

            body_obj.vertex_groups.clear()
            activate(body_obj)
            dt = body_obj.modifiers.new("TripoTransfer", "DATA_TRANSFER")
            dt.object = tripo_mesh
            dt.use_vert_data = True
            dt.data_types_verts = {"VGROUP_WEIGHTS"}
            dt.vert_mapping = "POLYINTERP_NEAREST"
            bpy.ops.object.datalayout_transfer(modifier=dt.name)
            bpy.ops.object.modifier_apply(modifier=dt.name)

            t_by_idx = {vg.index: vg.name for vg in body_obj.vertex_groups}
            rev = {o: dst for dst, olds in tripo_mapping.items() for o in olds}
            for v in body_obj.data.vertices:
                vi = v.index
                for g in v.groups:
                    dst = rev.get(t_by_idx.get(g.group))
                    if dst is not None:
                        base_accum[dst][vi] += g.weight

            def sym_pair(b_l, b_r):
                hl, tl = tripo_pt(b_l, "head_local"), tripo_pt(b_l, "tail_local")
                hr, tr = tripo_pt(b_r, "head_local"), tripo_pt(b_r, "tail_local")
                if None in (hl, tl, hr, tr):
                    return None, None
                h_avg = Vector(((abs(hl.x) + abs(hr.x)) * 0.5, (hl.y + hr.y) * 0.5, (hl.z + hr.z) * 0.5))
                t_avg = Vector(((abs(tl.x) + abs(tr.x)) * 0.5, (tl.y + tr.y) * 0.5, (tl.z + tr.z) * 0.5))
                return (tuple(h_avg), tuple(t_avg)), ((-h_avg.x, h_avg.y, h_avg.z), (-t_avg.x, t_avg.y, t_avg.z))

            pivots = {}
            for pair_l, pair_r, nl, nr in [
                ("bone_4", "tripo::0_Left_Limb_0", "Arm_L_1", "Arm_R_1"),
                ("tripo::0_Right_Limb_0", "tripo::0_Left_Limb_1", "Arm_L_2", "Arm_R_2"),
                ("tripo::0_Right_Limb_1", "tripo::0_Left_Limb_2", "Paw_L", "Paw_R"),
                ("tripo::1_Left_Limb_1", "bone_26", "Leg_L", "Leg_R"),
                ("tripo::1_Left_Limb_2", "bone_27", "Shin_L", "Shin_R"),
                ("tripo::1_Left_Limb_3", "bone_28", "Foot_L", "Foot_R"),
            ]:
                pl, pr = sym_pair(pair_l, pair_r)
                if pl and pr:
                    pivots[nl] = pl
                    pivots[nr] = pr

        for o in imported:
            if o.name in bpy.data.objects:
                bpy.data.objects.remove(o, do_unlink=True)
    else:
        # Fallback to RoundRig groups if tripo_rigged.glb is unavailable
        rr_map = {
            "Pelvis": ["Pelvis"], "Spine": ["Spine"], "Chest": ["Chest"], "Head": ["Head"],
            "Tail": ["Tail", "TailTip"],
            "Arm_L_1": ["UpperArm.L"], "Arm_L_2": ["Forearm.L"], "Paw_L": ["Paw.L"],
            "Arm_R_1": ["UpperArm.R"], "Arm_R_2": ["Forearm.R"], "Paw_R": ["Paw.R"],
            "Leg_L": ["Thigh.L"], "Shin_L": ["Shin.L"], "Foot_L": ["Foot.L"],
            "Leg_R": ["Thigh.R"], "Shin_R": ["Shin.R"], "Foot_R": ["Foot.R"],
        }
        rev = {o: dst for dst, olds in rr_map.items() for o in olds}
        for v in body_obj.data.vertices:
            for g in v.groups:
                dst = rev.get(old_by_idx.get(g.group))
                if dst is not None:
                    base_accum[dst][v.index] += g.weight

    # Gentle 3-pass smoothing on core/limb bridges for clean decimated deformation
    edges = np.empty(len(body_obj.data.edges) * 2, dtype=np.int32)
    body_obj.data.edges.foreach_get("vertices", edges)
    e0, e1 = edges[0::2], edges[1::2]
    deg = np.maximum(np.bincount(np.r_[e0, e1], minlength=n_verts).astype(np.float32), 1.0)
    for _ in range(3):
        for k in ("Arm_L_1", "Arm_L_2", "Arm_R_1", "Arm_R_2", "Chest", "Spine", "Pelvis", "Leg_L", "Leg_R"):
            w = base_accum[k]
            acc = np.bincount(e0, weights=w[e1], minlength=n_verts) + np.bincount(e1, weights=w[e0], minlength=n_verts)
            base_accum[k] = 0.65 * w + 0.35 * (acc / deg)

    # Overlay refined 3-segment Ears (Ear_*_1 base swivel, Ear_*_2 mid bend, Ear_*_3 soft tip)
    ear_mask = np.clip(ear_l_saved + ear_r_saved, 0.0, 1.0)
    for k in base_accum:
        base_accum[k] *= (1.0 - ear_mask)

    w_e2 = ramp(252.0, 316.0, ax_mm)
    w_e3 = ramp(322.0, 376.0, ax_mm)
    accum = dict(base_accum)
    accum["Ear_L_1"] = ear_l_saved * (1.0 - w_e2)
    accum["Ear_L_2"] = ear_l_saved * w_e2 * (1.0 - w_e3)
    accum["Ear_L_3"] = ear_l_saved * w_e3
    accum["Ear_R_1"] = ear_r_saved * (1.0 - w_e2)
    accum["Ear_R_2"] = ear_r_saved * w_e2 * (1.0 - w_e3)
    accum["Ear_R_3"] = ear_r_saved * w_e3

    # Split 3-segment Cat Tail (Tail -> Tail_2 -> Tail_3 for '?' greeting hook!)
    tail_total = accum.pop("Tail")
    w_t2 = ramp(142.0, 182.0, y_mm)
    w_t3 = ramp(186.0, 224.0, y_mm)
    accum["Tail"] = tail_total * (1.0 - w_t2)
    accum["Tail_2"] = tail_total * w_t2 * (1.0 - w_t3)
    accum["Tail_3"] = tail_total * w_t3

    # Split Neck cleanly from Chest + lower Head transition band (z in [425, 515]mm)
    neck_band = (
        np.exp(-(((z_mm - 462.0) / 34.0) ** 2))
        * (1.0 - ramp(145.0, 195.0, ax_mm))
        * (1.0 - ear_mask)
        * 0.62
    )
    take_chest = accum["Chest"] * neck_band
    take_head = accum["Head"] * neck_band
    accum["Chest"] -= take_chest
    accum["Head"] -= take_head
    accum["Neck"] = take_chest + take_head

    # Split Clavicle_L/R cleanly from inner-shoulder collar (Chest + inner Arm_*_1)
    for side, sgn in [("L", 1.0), ("R", -1.0)]:
        half = (sgn * x >= 0.0).astype(np.float32)
        clav_band = (
            half
            * np.exp(-(((ax_mm - 126.0) / 42.0) ** 2 + ((z_mm - 406.0) / 38.0) ** 2))
            * (1.0 - ear_mask)
            * 0.56
        )
        tc = accum["Chest"] * clav_band
        ta = accum[f"Arm_{side}_1"] * (clav_band * 0.45)
        accum["Chest"] -= tc
        accum[f"Arm_{side}_1"] -= ta
        accum[f"Clavicle_{side}"] = tc + ta

    # Carve 14 localized anatomical Cat Face bones smoothly out of Head (maintaining <= 4 influences!)
    head_w = accum["Head"].copy()
    front_face = ramp(115.0, 168.0, d_mm) * ramp(495.0, 525.0, z_mm) * (1.0 - ear_mask)

    def gauss3(cx, cy, cz, rx, ry, rz):
        return np.exp(-(((x - cx) / rx) ** 2 + ((y - cy) / ry) ** 2 + ((z - cz) / rz) ** 2))

    # Avoid eyeball socket rims where Head must stay rigid around the eyeballs
    eye_dist_l = np.sqrt((x - 0.0801) ** 2 + (y + 0.121) ** 2 + (z - 0.644) ** 2)
    eye_dist_r = np.sqrt((x + 0.0801) ** 2 + (y + 0.121) ** 2 + (z - 0.644) ** 2)
    eye_safe = ramp(0.062, 0.078, np.minimum(eye_dist_l, eye_dist_r))

    face_specs = {
        "Jaw": gauss3(0.0, -0.185, 0.530, 0.072, 0.075, 0.032) * front_face * eye_safe * 0.68,
        "LowerLip": gauss3(0.0, -0.210, 0.546, 0.044, 0.036, 0.018) * front_face * eye_safe * 0.72,
        "UpperLip": gauss3(0.0, -0.214, 0.576, 0.036, 0.032, 0.016) * front_face * eye_safe * 0.58,
        "MuzzlePad_L": gauss3(0.038, -0.205, 0.578, 0.034, 0.036, 0.022) * front_face * eye_safe * 0.66,
        "MuzzlePad_R": gauss3(-0.038, -0.205, 0.578, 0.034, 0.036, 0.022) * front_face * eye_safe * 0.66,
        "MouthCorner_L": gauss3(0.070, -0.190, 0.566, 0.028, 0.034, 0.024) * front_face * eye_safe * 0.68,
        "MouthCorner_R": gauss3(-0.070, -0.190, 0.566, 0.028, 0.034, 0.024) * front_face * eye_safe * 0.68,
        "NoseTip": gauss3(0.0, -0.226, 0.610, 0.030, 0.030, 0.020) * front_face * 0.78,
        "Cheek_L": gauss3(0.128, -0.175, 0.578, 0.048, 0.048, 0.038) * front_face * eye_safe * 0.64,
        "Cheek_R": gauss3(-0.128, -0.175, 0.578, 0.048, 0.048, 0.038) * front_face * eye_safe * 0.64,
        "BrowIn_L": gauss3(0.052, -0.180, 0.744, 0.038, 0.046, 0.030) * front_face * eye_safe * 0.66,
        "BrowIn_R": gauss3(-0.052, -0.180, 0.744, 0.038, 0.046, 0.030) * front_face * eye_safe * 0.66,
        "BrowOut_L": gauss3(0.130, -0.155, 0.734, 0.040, 0.046, 0.030) * front_face * eye_safe * 0.62,
        "BrowOut_R": gauss3(-0.130, -0.155, 0.734, 0.040, 0.046, 0.030) * front_face * eye_safe * 0.62,
    }

    # Cap total facial fraction to <= 0.80 so Head always keeps >= 0.20 smooth anchor weight
    face_sum = np.zeros(n_verts, dtype=np.float32)
    for fw in face_specs.values():
        face_sum += fw
    cap_scale = np.where(face_sum > 0.80, 0.80 / np.maximum(face_sum, 1e-6), 1.0)
    used_face = np.zeros(n_verts, dtype=np.float32)
    for fname, fw in face_specs.items():
        w_eff = head_w * fw * cap_scale
        accum[fname] = w_eff
        used_face += w_eff
    accum["Head"] = np.maximum(0.0, head_w - used_face)

    # Final strict 4-bone normalized assignment
    body_obj.vertex_groups.clear()
    all_names = list(accum.keys())
    W = np.stack([accum[k] for k in all_names], axis=1)
    row_sum = W.sum(axis=1)
    bad = row_sum < 1e-4
    if np.any(bad):
        W[bad, all_names.index("Chest")] = 1.0

    order = np.argsort(W, axis=1)[:, -4:]
    keep = np.take_along_axis(W, order, axis=1)
    keep = keep / np.maximum(keep.sum(axis=1, keepdims=True), 1e-6)
    for col_k, bname in enumerate(all_names):
        vg = body_obj.vertex_groups.new(name=bname)
        rows, cols = np.where((order == col_k) & (keep > 1e-4))
        vals = keep[rows, cols]
        for vi, wv in zip(rows.tolist(), vals.tolist()):
            vg.add([vi], float(wv), "REPLACE")

    print(
        f"Built precision 54-joint cat skinning weights ({len(all_names)} body deform groups, "
        f"Tripo pivots={len(pivots) if pivots else 0}, strict 4-bone normalized).",
        flush=True,
    )
    return pivots


def build_cat_rig(eye_l: Vector, eye_r: Vector, mouth_pos: Vector, tripo_pivots=None):
    """Build 54-deform + 7-control Precision Cat Rig with Leg IK and EyeTarget DAMPED_TRACK."""
    arm_data = bpy.data.armatures.new("MonsterRig")
    arm_obj = bpy.data.objects.new("MonsterRig", arm_data)
    bpy.context.scene.collection.objects.link(arm_obj)
    activate(arm_obj)
    arm_data.display_type = "STICK"
    arm_obj.show_in_front = True
    bpy.ops.object.mode_set(mode="EDIT")

    happy_m_pos = mouth_pos + Vector((0.0, 0.006, -0.006))
    sad_m_pos = mouth_pos + Vector((0.0, 0.010, -0.006))
    ooh_m_pos = mouth_pos + Vector((0.0, 0.006, -0.006))

    def piv(name, default_h, default_t):
        if tripo_pivots and name in tripo_pivots:
            return tripo_pivots[name]
        return default_h, default_t

    arm_l1_h, arm_l1_t = piv("Arm_L_1", (0.151, -0.014, 0.408), (0.237, -0.019, 0.351))
    arm_r1_h, arm_r1_t = piv("Arm_R_1", (-0.151, -0.014, 0.408), (-0.237, -0.019, 0.351))
    leg_l_h, leg_l_t = piv("Leg_L", (0.105, -0.006, 0.165), (0.105, -0.018, 0.106))
    shin_l_h, shin_l_t = piv("Shin_L", (0.105, -0.018, 0.106), (0.108, -0.005, 0.056))
    foot_l_h, foot_l_t = piv("Foot_L", (0.108, -0.005, 0.056), (0.112, -0.129, 0.031))
    leg_r_h, leg_r_t = piv("Leg_R", (-0.105, -0.006, 0.165), (-0.105, -0.018, 0.106))
    shin_r_h, shin_r_t = piv("Shin_R", (-0.105, -0.018, 0.106), (-0.108, -0.005, 0.056))
    foot_r_h, foot_r_t = piv("Foot_R", (-0.108, -0.005, 0.056), (-0.112, -0.129, 0.031))

    # (name, head, tail, parent, use_deform, use_connect)
    bones_spec = [
        # Core & Neck (6)
        ("Root", (0.0, 0.0, 0.0), (0.0, 0.0, 0.14), None, True, False),
        ("Pelvis", (0.0, -0.015, 0.155), (0.0, -0.015, 0.249), "Root", True, False),
        ("Spine", (0.0, -0.015, 0.249), (0.0, -0.015, 0.355), "Pelvis", True, False),
        ("Chest", (0.0, -0.015, 0.355), (0.0, -0.015, 0.432), "Spine", True, False),
        ("Neck", (0.0, -0.015, 0.432), (0.0, -0.015, 0.485), "Chest", True, False),
        ("Head", (0.0, -0.015, 0.485), (0.0, -0.015, 0.816), "Neck", True, False),
        # 3-Segment Radar / Airplane Ears (6)
        ("Ear_L_1", (0.198, 0.003, 0.668), (0.280, 0.024, 0.686), "Head", True, False),
        ("Ear_L_2", (0.280, 0.024, 0.686), (0.348, 0.035, 0.698), "Ear_L_1", True, False),
        ("Ear_L_3", (0.348, 0.035, 0.698), (0.394, 0.040, 0.706), "Ear_L_2", True, False),
        ("Ear_R_1", (-0.198, 0.003, 0.668), (-0.280, 0.024, 0.686), "Head", True, False),
        ("Ear_R_2", (-0.280, 0.024, 0.686), (-0.348, 0.035, 0.698), "Ear_R_1", True, False),
        ("Ear_R_3", (-0.348, 0.035, 0.698), (-0.394, 0.040, 0.706), "Ear_R_2", True, False),
        # Anatomical Cat Face Deform Bones (14)
        ("Jaw", (0.0, -0.085, 0.568), (0.0, -0.202, 0.542), "Head", True, False),
        ("LowerLip", (0.0, -0.202, 0.550), (0.0, -0.228, 0.550), "Jaw", True, False),
        ("UpperLip", (0.0, -0.205, 0.576), (0.0, -0.232, 0.576), "Head", True, False),
        ("MuzzlePad_L", (0.038, -0.190, 0.580), (0.038, -0.222, 0.580), "Head", True, False),
        ("MuzzlePad_R", (-0.038, -0.190, 0.580), (-0.038, -0.222, 0.580), "Head", True, False),
        ("MouthCorner_L", (0.072, -0.182, 0.568), (0.078, -0.208, 0.568), "Head", True, False),
        ("MouthCorner_R", (-0.072, -0.182, 0.568), (-0.078, -0.208, 0.568), "Head", True, False),
        ("NoseTip", (0.0, -0.218, 0.608), (0.0, -0.248, 0.608), "Head", True, False),
        ("Cheek_L", (0.125, -0.165, 0.578), (0.135, -0.200, 0.578), "Head", True, False),
        ("Cheek_R", (-0.125, -0.165, 0.578), (-0.135, -0.200, 0.578), "Head", True, False),
        ("BrowIn_L", (0.052, -0.175, 0.742), (0.052, -0.205, 0.742), "Head", True, False),
        ("BrowIn_R", (-0.052, -0.175, 0.742), (-0.052, -0.205, 0.742), "Head", True, False),
        ("BrowOut_L", (0.128, -0.155, 0.732), (0.134, -0.185, 0.732), "Head", True, False),
        ("BrowOut_R", (-0.128, -0.155, 0.732), (-0.134, -0.185, 0.732), "Head", True, False),
        # Eyes, Eyelids, Tears & Mouth Pockets (11)
        ("Eye_L", tuple(eye_l), tuple(eye_l + Vector((0, -0.0595, 0))), "Head", True, False),
        ("Eye_R", tuple(eye_r), tuple(eye_r + Vector((0, -0.0595, 0))), "Head", True, False),
        ("EyelidTop_L", tuple(eye_l), tuple(eye_l + Vector((0, -0.04, 0.02))), "Head", True, False),
        ("EyelidTop_R", tuple(eye_r), tuple(eye_r + Vector((0, -0.04, 0.02))), "Head", True, False),
        ("EyelidBot_L", tuple(eye_l), tuple(eye_l + Vector((0, -0.04, -0.02))), "Head", True, False),
        ("EyelidBot_R", tuple(eye_r), tuple(eye_r + Vector((0, -0.04, -0.02))), "Head", True, False),
        (
            "Tear_L",
            tuple(eye_l + Vector((0.014, -EYE_RADIUS * 0.96, -EYE_RADIUS * 0.62))),
            tuple(eye_l + Vector((0.014, -EYE_RADIUS * 0.96, -EYE_RADIUS * 0.62 - 0.025))),
            "Head", True, False,
        ),
        (
            "Tear_R",
            tuple(eye_r + Vector((-0.014, -EYE_RADIUS * 0.96, -EYE_RADIUS * 0.62))),
            tuple(eye_r + Vector((-0.014, -EYE_RADIUS * 0.96, -EYE_RADIUS * 0.62 - 0.025))),
            "Head", True, False,
        ),
        ("HappyMouth", tuple(happy_m_pos), tuple(happy_m_pos + Vector((0, -0.025, 0))), "Head", True, False),
        ("SadMouth", tuple(sad_m_pos), tuple(sad_m_pos + Vector((0, -0.025, 0))), "Head", True, False),
        ("OohMouth", tuple(ooh_m_pos), tuple(ooh_m_pos + Vector((0, -0.025, 0))), "Head", True, False),
        # Clavicles + 3-Bone Arms (8)
        ("Clavicle_L", (0.072, -0.014, 0.412), arm_l1_h, "Chest", True, False),
        ("Arm_L_1", arm_l1_h, arm_l1_t, "Clavicle_L", True, False),
        ("Arm_L_2", *piv("Arm_L_2", (0.237, -0.019, 0.351), (0.282, -0.025, 0.298)), "Arm_L_1", True, False),
        ("Paw_L", *piv("Paw_L", (0.282, -0.025, 0.298), (0.310, -0.032, 0.253)), "Arm_L_2", True, False),
        ("Clavicle_R", (-0.072, -0.014, 0.412), arm_r1_h, "Chest", True, False),
        ("Arm_R_1", arm_r1_h, arm_r1_t, "Clavicle_R", True, False),
        ("Arm_R_2", *piv("Arm_R_2", (-0.237, -0.019, 0.351), (-0.282, -0.025, 0.298)), "Arm_R_1", True, False),
        ("Paw_R", *piv("Paw_R", (-0.282, -0.025, 0.298), (-0.310, -0.032, 0.253)), "Arm_R_2", True, False),
        # Legs (6 deform, connected knee for clean Leg IK)
        ("Leg_L", leg_l_h, shin_l_h, "Pelvis", True, False),
        ("Shin_L", shin_l_h, shin_l_t, "Leg_L", True, True),
        ("Foot_L", shin_l_t, foot_l_t, "Shin_L", True, False),
        ("Leg_R", leg_r_h, shin_r_h, "Pelvis", True, False),
        ("Shin_R", shin_r_h, shin_r_t, "Leg_R", True, True),
        ("Foot_R", shin_r_t, foot_r_t, "Shin_R", True, False),
        # 3-Segment Question-Mark Cat Tail (3)
        ("Tail", (0.0, 0.102, 0.197), (0.0, 0.165, 0.205), "Pelvis", True, False),
        ("Tail_2", (0.0, 0.165, 0.205), (0.0, 0.210, 0.213), "Tail", True, False),
        ("Tail_3", (0.0, 0.210, 0.213), (0.0, 0.245, 0.226), "Tail_2", True, False),
        # Non-Deform Animator Controls (7 — saved in .blend, excluded from GLB by export_def_bones=True)
        ("IK_Foot_L", shin_l_t, (shin_l_t[0], shin_l_t[1] - 0.08, shin_l_t[2]), "Root", False, False),
        ("IK_Foot_R", shin_r_t, (shin_r_t[0], shin_r_t[1] - 0.08, shin_r_t[2]), "Root", False, False),
        ("Pole_Knee_L", (0.105, -0.35, 0.115), (0.105, -0.42, 0.115), "Root", False, False),
        ("Pole_Knee_R", (-0.105, -0.35, 0.115), (-0.105, -0.42, 0.115), "Root", False, False),
        ("EyeTarget_Root", (0.0, -0.85, 0.644), (0.0, -0.95, 0.644), "Root", False, False),
        ("EyeTarget_L", (float(eye_l.x), -0.85, float(eye_l.z)), (float(eye_l.x), -0.92, float(eye_l.z)), "EyeTarget_Root", False, False),
        ("EyeTarget_R", (float(eye_r.x), -0.85, float(eye_r.z)), (float(eye_r.x), -0.92, float(eye_r.z)), "EyeTarget_Root", False, False),
    ]

    ebones = {}
    for name, head, tail, parent, use_deform, use_connect in bones_spec:
        eb = arm_data.edit_bones.new(name)
        eb.head, eb.tail, eb.roll = Vector(head), Vector(tail), 0.0
        eb.use_deform = use_deform
        if parent:
            eb.parent = ebones[parent]
            eb.use_connect = use_connect
        ebones[name] = eb

    bpy.ops.object.mode_set(mode="POSE")
    for pb in arm_obj.pose.bones:
        pb.rotation_mode = "QUATERNION"

    # Real Blender Leg IK constraints (chain_count=2, pole ahead of knees)
    for side in ("L", "R"):
        shin_pb = arm_obj.pose.bones[f"Shin_{side}"]
        ik = shin_pb.constraints.new("IK")
        ik.name = "CatLegIK"
        ik.target = arm_obj
        ik.subtarget = f"IK_Foot_{side}"
        ik.pole_target = arm_obj
        ik.pole_subtarget = f"Pole_Knee_{side}"
        ik.pole_angle = math.radians(-90.0)
        ik.chain_count = 2
        ik.influence = 0.0  # Keyframed 1.0 on crouch/peek/walk, 0.0 on sit/hops

        eye_pb = arm_obj.pose.bones[f"Eye_{side}"]
        dt = eye_pb.constraints.new("DAMPED_TRACK")
        dt.name = "CatEyeTrack"
        dt.target = arm_obj
        dt.subtarget = f"EyeTarget_{side}"
        dt.track_axis = "TRACK_Y"
        dt.influence = 1.0

    bpy.ops.object.mode_set(mode="OBJECT")
    deform_count = sum(1 for b in arm_data.bones if b.use_deform)
    ctrl_count = sum(1 for b in arm_data.bones if not b.use_deform)
    print(f"Built MonsterRig: {deform_count} deform joints + {ctrl_count} IK/EyeTarget controls.", flush=True)
    return arm_obj


def make_mat(name, rgb, rough=0.8):
    m = bpy.data.materials.new(name)
    bsdf = m.node_tree.nodes["Principled BSDF"]
    bsdf.inputs["Base Color"].default_value = (*rgb, 1.0)
    bsdf.inputs["Roughness"].default_value = rough
    return m


def build_expression_meshes(arm, eye_l: Vector, eye_r: Vector, rot_l: Euler, rot_r: Euler, mouth_pos: Vector):
    """Create snug eyelids, plump tears, and deep recessed internal open-mouth pockets (zero glued tubes)."""
    mat_lid = make_mat("Mat_Lids", (0.255, 0.495, 0.525), 0.88)
    mat_tear = make_mat("Mat_Water", (0.64, 0.90, 1.0), 0.02)
    mat_mouth = make_mat("Mat_MouthInner", (0.042, 0.006, 0.011), 0.94)
    mat_tongue = make_mat("Mat_Tongue", (0.82, 0.16, 0.21), 0.62)
    mat_frown = make_mat("Mat_SadFrown", (0.08, 0.022, 0.025), 0.88)

    created = []
    for side, center, erot in [("L", eye_l, rot_l), ("R", eye_r, rot_r)]:
        sgn = 1.0 if side == "L" else -1.0
        for is_top in (True, False):
            part = "Top" if is_top else "Bot"
            name = f"MonsterEyelid{part}_{side}"
            bone_name = f"Eyelid{part}_{side}"
            bm = bmesh.new()
            # Offset EyelidBot 0.8mm inside EyelidTop so closed slow-blink meeting seam has ZERO z-fighting!
            lid_rad = EYE_RADIUS * (1.022 if is_top else 1.008)
            bmesh.ops.create_uvsphere(bm, u_segments=26, v_segments=14, radius=lid_rad)
            for v in list(bm.verts):
                if is_top:
                    if v.co.z < -0.002 or v.co.y > -0.012:
                        bm.verts.remove(v)
                else:
                    if v.co.z > 0.002 or v.co.y > -0.012:
                        bm.verts.remove(v)
            mesh = bpy.data.meshes.new(name)
            bm.to_mesh(mesh)
            bm.free()
            ob = bpy.data.objects.new(name, mesh)
            bpy.context.scene.collection.objects.link(ob)
            ob.location = center
            activate(ob)
            bpy.ops.object.shade_smooth()
            sol = ob.modifiers.new("Solidify", "SOLIDIFY")
            sol.thickness = 0.0016
            sol.offset = 1.0
            bpy.ops.object.modifier_apply(modifier="Solidify")
            retract_x = math.radians(-78.0 if is_top else 74.0)
            ob.rotation_euler = (erot.x + retract_x, erot.y, erot.z)
            bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
            ob.data.materials.append(mat_lid)
            ob.vertex_groups.new(name=bone_name).add(list(range(len(ob.data.vertices))), 1.0, "REPLACE")
            ob.parent = arm
            ob.modifiers.new("Armature", "ARMATURE").object = arm
            created.append(ob)

        # Plump glistening lower-lid watery meniscus + sparkling teardrop proud of cheek fur
        bm = bmesh.new()
        segs, ring = 20, 10
        grid = []
        r_orb = EYE_RADIUS * 1.044
        for i in range(segs + 1):
            u = i / float(segs)
            az = sgn * math.radians(-20.0 + 52.0 * u)
            el = math.radians(-35.0 - 4.5 * math.sin(u * math.pi))
            cx = r_orb * math.cos(el) * math.sin(az)
            cy = -r_orb * math.cos(el) * math.cos(az)
            cz = r_orb * math.sin(el)
            tube_r = 0.0052 * (0.40 + 0.60 * math.sin(u * math.pi) ** 0.65)
            rv = []
            for j in range(ring):
                ang = (j / float(ring)) * 2.0 * math.pi
                rv.append(bm.verts.new((cx, cy + math.cos(ang) * tube_r * 0.72, cz + math.sin(ang) * tube_r * 0.90)))
            grid.append(rv)
        for i in range(segs):
            for j in range(ring):
                jn = (j + 1) % ring
                bm.faces.new((grid[i][j], grid[i + 1][j], grid[i + 1][jn], grid[i][jn]))
        ret = bmesh.ops.create_uvsphere(bm, u_segments=18, v_segments=12, radius=0.0092)
        for v in ret["verts"]:
            taper = 0.36 + 0.64 * max(0.0, (0.0092 - v.co.z) / 0.0184)
            v.co.x = v.co.x * 0.72 * taper + sgn * 0.024
            v.co.y = v.co.y * 0.58 - EYE_RADIUS * 0.98
            v.co.z = v.co.z * 1.75 - EYE_RADIUS * 0.72
        tm = bpy.data.meshes.new(f"MonsterTear_{side}")
        bm.to_mesh(tm)
        bm.free()
        to = bpy.data.objects.new(f"MonsterTear_{side}", tm)
        bpy.context.scene.collection.objects.link(to)
        to.location = center
        to.rotation_euler = erot
        activate(to)
        bpy.ops.object.shade_smooth()
        bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
        to.data.materials.append(mat_tear)
        to.vertex_groups.new(name=f"Tear_{side}").add(list(range(len(to.data.vertices))), 1.0, "REPLACE")
        to.parent = arm
        to.modifiers.new("Armature", "ARMATURE").object = arm
        created.append(to)

    # Recessed internal dark-berry mouth bowl + plump curved rosy kitten tongue (ref_03_greet_wave.png style!)
    # Strictly nested INSIDE the 34mm concave mouth_open_laugh cavity (never pasted flat in front of lips!)
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=28, v_segments=16, radius=0.024)
    for v in bm.verts:
        nx = v.co.x / 0.024
        nz = v.co.z / 0.024
        # Smooth D/U-shaped inner mouth silhouette curving upward toward corners
        v.co.x = nx * 0.044
        if nz > 0.0:
            v.co.z = nz * 0.014 + 0.008 * (nx * nx)
        else:
            v.co.z = nz * 0.023 + 0.012 * (nx * nx)
        # Follow curved face contour rearward at corners
        v.co.y = v.co.y * 0.22 + 0.018 * (nx * nx)
    hm = bpy.data.meshes.new("MonsterHappyMouth")
    bm.to_mesh(hm)
    bm.free()
    hm.materials.append(mat_mouth)

    bm_t = bmesh.new()
    bmesh.ops.create_uvsphere(bm_t, u_segments=24, v_segments=14, radius=0.016)
    for v in bm_t.verts:
        nx = v.co.x / 0.016
        nz = v.co.z / 0.016
        # Plump rounded rosy kitten tongue nestled inside the lower U-lip with soft central midline dimple
        mid_dimple = 0.0014 * math.exp(-((nx / 0.28) ** 2)) * max(0.0, nz)
        v.co.x = nx * 0.0285
        v.co.z = nz * 0.0108 - 0.0092 + 0.0045 * (nx * nx) - mid_dimple
        v.co.y = v.co.y * 0.26 - 0.0022 + 0.012 * (nx * nx)
    tgm = bpy.data.meshes.new("MonsterTongue")
    bm_t.to_mesh(tgm)
    bm_t.free()
    tgm.materials.append(mat_tongue)

    happy_anchor = Vector((0.0, float(mouth_pos.y) + 0.006, 0.553))
    for nm, md in [("MonsterHappyMouth", hm), ("MonsterTongue", tgm)]:
        ob = bpy.data.objects.new(nm, md)
        bpy.context.scene.collection.objects.link(ob)
        ob.location = happy_anchor
        activate(ob)
        bpy.ops.object.shade_smooth()
        bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
        ob.vertex_groups.new(name="HappyMouth").add(list(range(len(ob.data.vertices))), 1.0, "REPLACE")
        ob.parent = arm
        ob.modifiers.new("Armature", "ARMATURE").object = arm
        created.append(ob)

    # Backwards-compatible MonsterSadMouth kept permanently parked hidden (scale=0.001)
    # because real sad pout is rendered natively via _MOUTH_EMOTE.r + drooping plush muzzle!
    bm_f = bmesh.new()
    bmesh.ops.create_uvsphere(bm_f, u_segments=12, v_segments=8, radius=0.005)
    fm = bpy.data.meshes.new("MonsterSadMouth")
    bm_f.to_mesh(fm)
    bm_f.free()
    fm.materials.append(mat_frown)
    fo = bpy.data.objects.new("MonsterSadMouth", fm)
    bpy.context.scene.collection.objects.link(fo)
    fo.location = mouth_pos + Vector((0.0, 0.010, -0.006))
    activate(fo)
    bpy.ops.object.shade_smooth()
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    fo.vertex_groups.new(name="SadMouth").add(list(range(len(fo.data.vertices))), 1.0, "REPLACE")
    fo.parent = arm
    fo.modifiers.new("Armature", "ARMATURE").object = arm
    created.append(fo)

    # Neat recessed oval "o" surprise throat (seated strictly inside the 32mm concave mouth_ooh pocket!)
    bm_o = bmesh.new()
    bmesh.ops.create_uvsphere(bm_o, u_segments=22, v_segments=14, radius=0.019)
    for v in bm_o.verts:
        nx = v.co.x / 0.019
        v.co.x *= 0.94
        v.co.y = v.co.y * 0.26 + 0.004 * (nx * nx)
        v.co.z *= 1.06
    om = bpy.data.meshes.new("MonsterOohMouth")
    bm_o.to_mesh(om)
    bm_o.free()
    om.materials.append(mat_mouth)
    oo = bpy.data.objects.new("MonsterOohMouth", om)
    bpy.context.scene.collection.objects.link(oo)
    oo.location = Vector((0.0, float(mouth_pos.y) + 0.006, 0.554))
    activate(oo)
    bpy.ops.object.shade_smooth()
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    oo.vertex_groups.new(name="OohMouth").add(list(range(len(oo.data.vertices))), 1.0, "REPLACE")
    oo.parent = arm
    oo.modifiers.new("Armature", "ARMATURE").object = arm
    created.append(oo)
    return created


def compute_cat_shape_keys(body_obj, coords: np.ndarray, mouth_emote: np.ndarray) -> dict[str, np.ndarray]:
    """Corrective plush shape keys built directly on a 60-pass Laplacian smile-free reference muzzle p_flat!"""
    x, y, z = coords[:, 0], coords[:, 1], coords[:, 2]
    ax_mm = np.abs(x) * 1000.0
    z_mm = z * 1000.0
    d_mm = -y * 1000.0
    front = smoothstep(-0.12, -0.19, y)

    # Exact nose exclusion so the sculpted pink nose is NEVER flattened
    nosew = np.interp(
        z_mm, [587, 590, 592, 596, 604, 612, 617, 621, 625, 629, 632], [0, 5, 9, 13, 25, 32, 33, 32, 27, 15, 0]
    )
    nose_m = (
        (1.0 - ramp(-3.0, 3.0, ax_mm - nosew))
        * ramp(583.0, 588.5, z_mm)
        * (1.0 - ramp(629.0, 635.0, z_mm))
        * ramp(190.0, 208.0, d_mm)
    )
    not_nose = 1.0 - ramp(0.02, 0.30, nose_m)

    # Build a genuinely smooth, plump, smile-free reference muzzle `p_flat` that erases BOTH the original
    # Tripo smile trench/corner dimples AND sculpt_plush_face's seam (eliminating bent NORMAL shadows!)
    flat_zone = (
        ramp(136.0, 168.0, d_mm)
        * (1.0 - ramp(94.0, 118.0, ax_mm))
        * ramp(514.0, 532.0, z_mm)
        * (1.0 - ramp(584.0, 598.0, z_mm))
        * not_nose
    )
    # Keep eye socket rims strictly untouched
    eye_dist_l = np.sqrt((x - 0.0801) ** 2 + (y + 0.121) ** 2 + (z - 0.644) ** 2)
    eye_dist_r = np.sqrt((x + 0.0801) ** 2 + (y + 0.121) ** 2 + (z - 0.644) ** 2)
    flat_zone *= ramp(0.062, 0.076, np.minimum(eye_dist_l, eye_dist_r))

    edges = np.empty(len(body_obj.data.edges) * 2, dtype=np.int32)
    body_obj.data.edges.foreach_get("vertices", edges)
    e0, e1 = edges[0::2], edges[1::2]
    deg = np.maximum(np.bincount(np.r_[e0, e1], minlength=len(coords)).astype(np.float32), 1.0)

    # First gently lift the deepest smile trench outward before Laplacian relaxation so muzzle stays plump!
    smilez_mm = np.interp(
        ax_mm,
        [0, 6, 15, 26, 39, 51, 60, 68, 74, 80, 86, 98, 108],
        [565, 562, 559, 557, 556, 558, 561, 565, 570, 575, 576, 577, 578],
    )
    trench_lift = (
        np.exp(-(((z_mm - smilez_mm) / 6.5) ** 2)) * (1.0 - ramp(82.0, 106.0, ax_mm))
        + 0.75 * np.exp(-(((ax_mm - 82.0) / 18.0) ** 2 + ((z_mm - 576.0) / 13.0) ** 2))
    ) * flat_zone
    p_flat = coords.copy()
    p_flat[:, 1] -= trench_lift * 0.0065

    # 60 passes of strong Laplacian smoothing strictly across the muzzle/smile zone to erase EVERY Tripo groove!
    smooth_mask = flat_zone > 0.01
    for _ in range(60):
        nxt = np.empty_like(p_flat)
        for c in range(3):
            acc = np.bincount(e0, weights=p_flat[e1, c], minlength=len(coords)) + np.bincount(
                e1, weights=p_flat[e0, c], minlength=len(coords)
            )
            nxt[:, c] = acc / deg
        p_flat[smooth_mask] = (
            coords[smooth_mask] * (1.0 - flat_zone[smooth_mask, None])
            + nxt[smooth_mask] * flat_zone[smooth_mask, None]
        )
    # Subtle outward pillow compensation (+2.6mm) so the smoothed muzzle stays round & plush, never flat!
    pillow = flat_zone * np.exp(-((x / 0.078) ** 2 + ((z - 562.0 / 1000.0) / 0.032) ** 2))
    p_flat[:, 1] -= pillow * 0.0026
    d_flat = p_flat - coords

    corner_l = np.exp(-(((x - 0.072) / 0.044) ** 2 + ((z - 0.568) / 0.034) ** 2)) * front
    corner_r = np.exp(-(((x + 0.072) / 0.044) ** 2 + ((z - 0.568) / 0.034) ** 2)) * front
    lower_mouth = np.exp(-((x / 0.046) ** 2 + ((z - 0.532) / 0.022) ** 2)) * front
    sad_seam = mouth_emote[:, 0]
    open_laugh_cav = mouth_emote[:, 1]
    open_ooh_cav = mouth_emote[:, 3]

    deltas = {}

    # 1. Soft compact kitten smile (ZERO Cheshire wide stretch or cheek creasing!)
    d = np.zeros_like(coords)
    cheek_lift = (
        np.exp(-(((x - 0.130) / 0.068) ** 2 + ((z - 0.578) / 0.050) ** 2))
        + np.exp(-(((x + 0.130) / 0.068) ** 2 + ((z - 0.578) / 0.050) ** 2))
    ) * front
    d[:, 0] += (corner_l - corner_r) * 0.0016
    d[:, 1] -= cheek_lift * 0.0038
    d[:, 2] += (corner_l + corner_r) * 0.0036 + cheek_lift * 0.0048
    deltas["smile_big"] = d

    # 2. Genuine 34mm deep concave D/U-shaped plush open laugh/bite cavity built directly on smile-free p_flat!
    d = d_flat.copy()
    u_l = np.clip(ax_mm / 54.0, 0.0, 1.0)
    z_top_m = (567.0 + 11.5 * (u_l ** 1.7)) / 1000.0
    z_bot_m = (528.0 + 50.5 * (u_l ** 2.15)) / 1000.0
    upper_lip_roll = (
        front
        * np.exp(-(((z - (z_top_m + 0.006)) / 0.009) ** 2))
        * (1.0 - smoothstep(0.048, 0.066, np.abs(x)))
        * (1.0 - open_laugh_cav)
    )
    lower_lip_roll = (
        front
        * np.exp(-(((z - (z_bot_m - 0.006)) / 0.011) ** 2))
        * (1.0 - smoothstep(0.042, 0.062, np.abs(x)))
        * (1.0 - open_laugh_cav)
    )
    chin_drop = front * np.exp(-((x / 0.056) ** 2 + ((z - 0.518) / 0.024) ** 2)) * (1.0 - open_laugh_cav)
    d[:, 1] += open_laugh_cav * 0.034 - upper_lip_roll * 0.0024 - lower_lip_roll * 0.0020
    d[:, 2] += upper_lip_roll * 0.0032 - lower_lip_roll * 0.0060 - chin_drop * 0.0075
    deltas["mouth_open_laugh"] = d

    # 3. Real plush kitten downturned (⌒) pout built directly on smile-free p_flat (ZERO upturned corner shadows!)
    d = d_flat.copy()
    upper_muzzle_cushion = np.exp(-((x / 0.050) ** 2 + ((z - 0.574) / 0.017) ** 2)) * front
    lower_lip_pout = np.exp(-((x / 0.042) ** 2 + ((z - 0.544) / 0.014) ** 2)) * front
    pout_outer = (
        np.exp(-(((x - 0.048) / 0.030) ** 2 + ((z - 0.554) / 0.022) ** 2))
        + np.exp(-(((x + 0.048) / 0.030) ** 2 + ((z - 0.554) / 0.022) ** 2))
    ) * front
    d[:, 1] += sad_seam * 0.0038 - upper_muzzle_cushion * 0.0044 - lower_lip_pout * 0.0022
    d[:, 2] -= pout_outer * 0.0095
    deltas["mouth_frown_sad"] = d

    # 4. Cute pursed recessed "o" surprise cavity built directly on smile-free p_flat (ZERO upturned smile lines!)
    d = d_flat.copy()
    r_ooh = np.hypot(x / 0.021, (z - 0.554) / 0.023)
    ooh_ring = front * np.exp(-(((r_ooh - 1.08) / 0.42) ** 2)) * (1.0 - open_ooh_cav)
    d[:, 0] -= np.sign(x) * (corner_l + corner_r) * 0.0050
    d[:, 1] += open_ooh_cav * 0.032 - ooh_ring * 0.0042
    d[:, 2] -= lower_mouth * 0.0038
    deltas["mouth_ooh"] = d

    # 5. CatFACS / Puss-in-Boots sad inner-brow lift + outer-brow droop
    d = np.zeros_like(coords)
    above = smoothstep(0.695, 0.720, z) * front
    inner_b = (
        np.exp(-(((x - 0.054) / 0.042) ** 2 + ((z - 0.750) / 0.036) ** 2))
        + np.exp(-(((x + 0.054) / 0.042) ** 2 + ((z - 0.750) / 0.036) ** 2))
    ) * above
    outer_b = (
        np.exp(-(((x - 0.134) / 0.044) ** 2 + ((z - 0.735) / 0.036) ** 2))
        + np.exp(-(((x + 0.134) / 0.044) ** 2 + ((z - 0.735) / 0.036) ** 2))
    ) * above
    d[:, 2] += inner_b * 0.024 - outer_b * 0.020
    d[:, 1] -= inner_b * 0.012 + outer_b * 0.009
    deltas["brow_sad"] = d

    # 6. Curious / happy brow lift
    d = np.zeros_like(coords)
    full_b = (
        np.exp(-(((x - 0.085) / 0.060) ** 2 + ((z - 0.745) / 0.036) ** 2))
        + np.exp(-(((x + 0.085) / 0.060) ** 2 + ((z - 0.745) / 0.036) ** 2))
    ) * front
    d[:, 2] += full_b * 0.014
    deltas["brow_happy"] = d

    # 7. Plump plush cheeks
    d = np.zeros_like(coords)
    cl = np.exp(-(((x - 0.128) / 0.060) ** 2 + ((z - 0.578) / 0.048) ** 2)) * front
    cr = np.exp(-(((x + 0.128) / 0.060) ** 2 + ((z - 0.578) / 0.048) ** 2)) * front
    d[:, 0] += (cl - cr) * 0.011
    d[:, 1] -= (cl + cr) * 0.011
    deltas["cheek_puff"] = d

    # 8. Soft feline belly breathing
    d = np.zeros_like(coords)
    belly = np.exp(-((x / 0.16) ** 2 + ((y + 0.14) / 0.13) ** 2 + ((z - 0.26) / 0.14) ** 2))
    d[:, 1] -= belly * 0.016
    d[:, 2] += belly * 0.004
    deltas["belly_breathe"] = d

    return deltas


def fit_expression_meshes_to_surface(body_obj, p: np.ndarray, deltas: dict[str, np.ndarray]):
    """Seat recessed internal mouth bowls strictly INSIDE the 34mm concave lip pockets (never proud/sticker-like!)."""
    # Smooth open-mouth morph deltas with 3 Laplacian passes for butter-smooth plush rolled lip rims!
    mesh = body_obj.data
    edges = np.empty(len(mesh.edges) * 2, dtype=np.int32)
    mesh.edges.foreach_get("vertices", edges)
    e0, e1 = edges[0::2], edges[1::2]
    deg = np.maximum(np.bincount(np.r_[e0, e1], minlength=len(p)).astype(np.float32), 1.0)
    for sk_name in ("mouth_open_laugh", "mouth_ooh"):
        arr = deltas[sk_name].copy()
        for _ in range(3):
            nxt = np.empty_like(arr)
            for c in range(3):
                acc = np.bincount(e0, weights=arr[e1, c], minlength=len(p)) + np.bincount(
                    e1, weights=arr[e0, c], minlength=len(p)
                )
                nxt[:, c] = 0.55 * arr[:, c] + 0.45 * (acc / deg)
            arr = nxt
        deltas[sk_name] = arr

    polys = [f.vertices[:] for f in body_obj.data.polygons]
    surf_rest = BVHTree.FromPolygons(p.tolist(), polys)
    hit_r, _, _, _ = surf_rest.ray_cast((0.0, -0.45, 0.554), (0.0, 1.0, 0.0))
    base_y = hit_r.y if hit_r is not None else -0.212

    # 1. Seat HappyMouth (11mm behind outer lip rim) + Tongue (8mm behind outer lip rim) strictly inside concave cavity!
    surf_happy = BVHTree.FromPolygons((p + deltas["mouth_open_laugh"]).tolist(), polys)
    hit_c, _, _, _ = surf_happy.ray_cast((0.0, -0.45, 0.548), (0.0, 1.0, 0.0))
    cav_y = hit_c.y if hit_c is not None else (base_y + 0.034)
    # Clamp strictly between base_y + 9mm (behind outer lip!) and cav_y - 11mm (in front of concave back wall!)
    hm_front_y = min(cav_y - 0.011, base_y + 0.011)
    hm_mesh = bpy.data.objects["MonsterHappyMouth"].data
    hm_co = mesh_coords(hm_mesh)
    hm_co[:, 1] += hm_front_y - float(hm_co[:, 1].min())
    hm_mesh.vertices.foreach_set("co", hm_co.ravel())
    hm_mesh.update()

    tg_front_y = min(cav_y - 0.014, base_y + 0.0080)
    tg_mesh = bpy.data.objects["MonsterTongue"].data
    tg_co = mesh_coords(tg_mesh)
    tg_co[:, 1] += tg_front_y - float(tg_co[:, 1].min())
    tg_mesh.vertices.foreach_set("co", tg_co.ravel())
    tg_mesh.update()

    # 2. Seat OohMouth strictly INSIDE the 32mm concave mouth_ooh throat (10mm behind puckered "o" lip rim!)
    surf_ooh = BVHTree.FromPolygons((p + deltas["mouth_ooh"]).tolist(), polys)
    hit_o, _, _, _ = surf_ooh.ray_cast((0.0, -0.45, 0.554), (0.0, 1.0, 0.0))
    ooh_cav_y = hit_o.y if hit_o is not None else (base_y + 0.032)
    ooh_front_y = min(ooh_cav_y - 0.010, base_y + 0.010)
    om_mesh = bpy.data.objects["MonsterOohMouth"].data
    om_co = mesh_coords(om_mesh)
    om_co[:, 1] += ooh_front_y - float(om_co[:, 1].min())
    om_mesh.vertices.foreach_set("co", om_co.ravel())
    om_mesh.update()

    # 3. Seat teardrops cleanly ~2-3mm proud of the cheek fur surface
    for side in ("L", "R"):
        tm = bpy.data.objects[f"MonsterTear_{side}"].data
        tco = mesh_coords(tm)
        for i in range(len(tco)):
            hit, _, _, _ = surf_rest.ray_cast((float(tco[i, 0]), -0.45, float(tco[i, 2])), (0.0, 1.0, 0.0))
            if hit is not None:
                desired_min_y = hit.y - 0.0105
                desired_max_y = hit.y - 0.0055
                if tco[i, 1] < desired_min_y:
                    tco[i, 1] = desired_min_y
                elif tco[i, 1] > desired_max_y and tco[i, 2] < 0.606:
                    tco[i, 1] = desired_max_y
        tm.vertices.foreach_set("co", tco.ravel())
        tm.update()


def bake_cat_animations(arm, body_obj):
    """Author all 11 feline animations with native Bezier F-Curves, Leg IK, EyeTarget, and Cat Face bones."""
    bpy.context.scene.render.fps = FPS
    rest_rot = {b.name: b.matrix_local.to_3x3() for b in arm.data.bones}
    rest_rot_inv = {k: v.inverted() for k, v in rest_rot.items()}
    ik_l = arm.pose.bones["Shin_L"].constraints["CatLegIK"]
    ik_r = arm.pose.bones["Shin_R"].constraints["CatLegIK"]

    def reset_pose():
        for pb in arm.pose.bones:
            pb.location = (0.0, 0.0, 0.0)
            pb.rotation_quaternion = (1.0, 0.0, 0.0, 0.0)
            pb.scale = (1.0, 1.0, 1.0)
        ik_l.influence = 0.0
        ik_r.influence = 0.0
        if body_obj.data.shape_keys:
            for kb in body_obj.data.shape_keys.key_blocks[1:]:
                kb.value = 0.0

    def set_bone_world(name, loc_world=None, rot_world_deg=None, scale=None):
        pb = arm.pose.bones[name]
        if loc_world is not None:
            pb.location = rest_rot_inv[name] @ Vector(loc_world)
        if rot_world_deg is not None:
            rw = Euler(tuple(math.radians(a) for a in rot_world_deg), "XYZ").to_matrix()
            pb.rotation_quaternion = (rest_rot_inv[name] @ rw @ rest_rot[name]).to_quaternion()
        if scale is not None:
            pb.scale = scale

    def set_sk(name, val):
        kb = body_obj.data.shape_keys.key_blocks.get(name)
        if kb:
            kb.value = max(0.0, min(1.0, float(val)))

    def set_leg_ik(inf_l: float, inf_r: float, foot_l_off=(0.0, 0.0, 0.0), foot_r_off=(0.0, 0.0, 0.0)):
        ik_l.influence = max(0.0, min(1.0, float(inf_l)))
        ik_r.influence = max(0.0, min(1.0, float(inf_r)))
        set_bone_world("IK_Foot_L", loc_world=foot_l_off)
        set_bone_world("IK_Foot_R", loc_world=foot_r_off)

    def set_eye_gaze(yaw_deg: float = 0.0, pitch_deg: float = 0.0):
        """Drive binocular EyeTarget_Root in world space relative to Root/Head (~0.73m in front of eyes)."""
        dist = 0.73
        dx = math.sin(math.radians(yaw_deg)) * dist
        dz = math.sin(math.radians(-pitch_deg)) * dist  # negative pitch = look UP (+Z)!
        set_bone_world("EyeTarget_Root", loc_world=(dx, 0.0, dz))

    def asym_blink(t: float, times, close_s=0.065, hold_s=0.035, open_s=0.115):
        def eval_one(tt):
            w = 0.0
            for bt in times:
                dt = tt - (bt - close_s)
                if 0.0 <= dt < close_s:
                    x = dt / close_s
                    w = max(w, x * x)
                elif close_s <= dt < close_s + hold_s:
                    w = 1.0
                elif close_s + hold_s <= dt < close_s + hold_s + open_s:
                    x = (dt - close_s - hold_s) / open_s
                    w = max(w, (1.0 - x) ** 3)
            return w

        return eval_one(t), eval_one(t - 0.014)

    def set_blink_lids(bl, br, top_base_l=0.0, top_base_r=0.0, top_roll_l=0.0, top_roll_r=0.0, bot_base=0.0):
        # Eyelids start retracted -78° (top) / +74° (bot), so +82° / -42° closes smoothly with zero gap!
        set_bone_world("EyelidTop_L", rot_world_deg=(top_base_l + (82.0 - top_base_l) * bl, top_roll_l * (1.0 - bl), 0.0))
        set_bone_world("EyelidTop_R", rot_world_deg=(top_base_r + (82.0 - top_base_r) * br, top_roll_r * (1.0 - br), 0.0))
        set_bone_world("EyelidBot_L", rot_world_deg=(bot_base + (-42.0 - bot_base) * bl, 0.0, 0.0))
        set_bone_world("EyelidBot_R", rot_world_deg=(bot_base + (-42.0 - bot_base) * br, 0.0, 0.0))

    # 3-Segment Cat Radar / Airplane Ear Helper!
    # lift_l/r > 0 perks up, < 0 flattens; yaw_l/r > 0 swivels ear BACK (airplane), < 0 swivels FORWARD (radar)!
    def set_cat_ears(
        lift_l, lift_r,
        mid_l=0.0, mid_r=0.0,
        tip_l=0.0, tip_r=0.0,
        back_l=0.0, back_r=None,
        yaw_l=0.0, yaw_r=None,
    ):
        if back_r is None:
            back_r = back_l
        if yaw_r is None:
            yaw_r = yaw_l
        set_bone_world("Ear_L_1", rot_world_deg=(back_l, -lift_l * 0.68, yaw_l))
        set_bone_world("Ear_L_2", rot_world_deg=(back_l * 0.45, -(lift_l * 0.24 + mid_l * 0.62), yaw_l * 0.35))
        set_bone_world("Ear_L_3", rot_world_deg=(back_l * 0.20, -(tip_l * 0.68), 0.0))
        set_bone_world("Ear_R_1", rot_world_deg=(back_r, lift_r * 0.68, -yaw_r))
        set_bone_world("Ear_R_2", rot_world_deg=(back_r * 0.45, lift_r * 0.24 + mid_r * 0.62, -yaw_r * 0.35))
        set_bone_world("Ear_R_3", rot_world_deg=(back_r * 0.20, tip_r * 0.68, 0.0))

    # 3-Segment Cat Question-Mark Tail Helper!
    # hook=1.0 lifts tail high upright and curls Tail_3 into the classic affectionate cat '?' hook!
    def set_cat_tail(wag_deg, lag1_deg=None, lag2_deg=None, pitch_base=0.0, hook=0.0):
        if lag1_deg is None:
            lag1_deg = wag_deg
        if lag2_deg is None:
            lag2_deg = lag1_deg
        # Negative X rotation lifts a +Y-pointing tail UPWARD toward +Z!
        set_bone_world("Tail", rot_world_deg=(pitch_base - 52.0 * hook, 0.0, wag_deg))
        set_bone_world("Tail_2", rot_world_deg=(pitch_base * 0.5 - 22.0 * hook, 0.0, lag1_deg * 0.78))
        set_bone_world("Tail_3", rot_world_deg=(pitch_base * 0.3 + 42.0 * hook, 0.0, lag2_deg * 0.90))

    # Clavicle + 3-Bone Feline Arm Helper (supports soft drooped kitten paw pitch!)
    def set_arm_l(
        lift_deg, fwd_deg=0.0, fore_lift=0.0, fore_fwd=0.0,
        paw_lift=0.0, paw_fwd=0.0, fore_pitch=0.0, paw_pitch=0.0,
        clav_lift=0.0, clav_fwd=0.0,
    ):
        set_bone_world("Clavicle_L", rot_world_deg=(0.0, -max(-8.0, min(12.0, clav_lift)), -max(-8.0, min(16.0, clav_fwd))))
        d1 = max(-10.0, min(36.0, float(lift_deg)))
        f1 = max(-8.0, min(40.0, float(fwd_deg)))
        if d1 < -5.0:
            f1 = max(f1, 10.0)
        d2 = max(-10.0, min(42.0, float(fore_lift)))
        f2 = max(-6.0, min(34.0, float(fore_fwd)))
        dp = max(-18.0, min(18.0, float(paw_lift)))
        fp = max(-12.0, min(16.0, float(paw_fwd)))
        set_bone_world("Arm_L_1", rot_world_deg=(0.0, -d1, -f1))
        set_bone_world("Arm_L_2", rot_world_deg=(fore_pitch, -d2, -f2))
        set_bone_world("Paw_L", rot_world_deg=(paw_pitch, -dp, -fp))

    def set_arm_r(
        lift_deg, fwd_deg=0.0, fore_lift=0.0, fore_fwd=0.0,
        paw_lift=0.0, paw_fwd=0.0, fore_pitch=0.0, paw_pitch=0.0,
        clav_lift=0.0, clav_fwd=0.0,
    ):
        set_bone_world("Clavicle_R", rot_world_deg=(0.0, max(-8.0, min(12.0, clav_lift)), max(-8.0, min(16.0, clav_fwd))))
        d1 = max(-10.0, min(36.0, float(lift_deg)))
        f1 = max(-8.0, min(40.0, float(fwd_deg)))
        if d1 < -5.0:
            f1 = max(f1, 10.0)
        d2 = max(-10.0, min(42.0, float(fore_lift)))
        f2 = max(-6.0, min(34.0, float(fore_fwd)))
        dp = max(-18.0, min(18.0, float(paw_lift)))
        fp = max(-12.0, min(16.0, float(paw_fwd)))
        set_bone_world("Arm_R_1", rot_world_deg=(0.0, d1, f1))
        set_bone_world("Arm_R_2", rot_world_deg=(fore_pitch, d2, f2))
        set_bone_world("Paw_R", rot_world_deg=(paw_pitch, dp, fp))

    def set_leg_fk(side, thigh_x, shin_x=0.0, foot_x=0.0, splay_z=0.0, loc=None):
        sgn = 1.0 if side == "L" else -1.0
        set_bone_world(f"Leg_{side}", loc_world=loc, rot_world_deg=(thigh_x, 0.0, sgn * splay_z))
        set_bone_world(f"Shin_{side}", rot_world_deg=(shin_x, 0.0, 0.0))
        set_bone_world(f"Foot_{side}", rot_world_deg=(foot_x, 0.0, 0.0))

    # Anatomical Cat Face Helpers (single-source, zero bone+morph double-stacking!)
    def set_cat_smile_face(amount: float):
        """Soft cozy cheek & whisker-pad warmth without stretching the compact native :3 smile corners!"""
        a = max(0.0, min(1.0, float(amount)))
        set_bone_world("MuzzlePad_L", loc_world=(0.0005 * a, -0.0012 * a, 0.0012 * a))
        set_bone_world("MuzzlePad_R", loc_world=(-0.0005 * a, -0.0012 * a, 0.0012 * a))
        set_bone_world("MouthCorner_L", loc_world=(0.0, 0.0, 0.0012 * a))
        set_bone_world("MouthCorner_R", loc_world=(0.0, 0.0, 0.0012 * a))
        set_bone_world("Cheek_L", loc_world=(0.0018 * a, -0.0022 * a, 0.0035 * a))
        set_bone_world("Cheek_R", loc_world=(-0.0018 * a, -0.0022 * a, 0.0035 * a))

    def set_cat_sad_face(amount: float, sniff_twitch: float = 0.0, quiver: float = 0.0):
        """Plump crease-free sad kitten muzzle paired gently with mouth_frown_sad (zero double-stacking!)."""
        a = max(0.0, min(1.0, float(amount)))
        set_bone_world("MuzzlePad_L", loc_world=(-0.0010 * a, -0.0016 * a, -0.0025 * a + quiver * 0.0005))
        set_bone_world("MuzzlePad_R", loc_world=(0.0010 * a, -0.0016 * a, -0.0025 * a + quiver * 0.0005))
        set_bone_world("MouthCorner_L", loc_world=(-0.0010 * a, 0.0005 * a, -0.0035 * a))
        set_bone_world("MouthCorner_R", loc_world=(0.0010 * a, 0.0005 * a, -0.0035 * a))
        set_bone_world("LowerLip", loc_world=(0.0, -0.0006 * a, -0.0012 * a + quiver * 0.0006))
        set_bone_world("BrowIn_L", loc_world=(-0.001 * a, -0.003 * a, 0.008 * a))
        set_bone_world("BrowIn_R", loc_world=(0.001 * a, -0.003 * a, 0.008 * a))
        set_bone_world("BrowOut_L", loc_world=(0.001 * a, -0.001 * a, -0.006 * a))
        set_bone_world("BrowOut_R", loc_world=(-0.001 * a, -0.001 * a, -0.006 * a))
        if sniff_twitch > 0.001:
            set_bone_world("NoseTip", loc_world=(0.0, -0.0025 * sniff_twitch, 0.0032 * sniff_twitch))

    def set_jaw_open(amount: float, pocket: str = "happy"):
        """Gentle chin follow paired with deep concave morphs; reveals recessed mouth bowl strictly inside cavity!"""
        a = max(0.0, min(1.0, float(amount)))
        jaw_deg = (4.2 if pocket == "happy" else 2.6) * a
        set_bone_world("Jaw", rot_world_deg=(jaw_deg, 0.0, 0.0))
        if a < 0.05:
            return
        # Smooth scale-in strictly inside the hollowing pocket so it NEVER pokes through closed skin!
        vis = smootherstep((a - 0.05) / 0.55)
        sc = 0.08 + 0.92 * vis
        recess = 0.018 * (1.0 - vis)
        if pocket == "happy":
            set_bone_world("HappyMouth", loc_world=(0.0, recess, -0.0015 * a), scale=(sc, sc, sc))
        elif pocket == "ooh":
            set_bone_world("OohMouth", loc_world=(0.0, recess, 0.0), scale=(sc, sc, sc))

    def record_clip(clip_name, duration_s, eval_fn):
        n_frames = int(round(duration_s * FPS))
        arm_act = bpy.data.actions.new(name=clip_name)
        arm.animation_data_create()
        arm.animation_data.action = arm_act

        sk_act = bpy.data.actions.new(name=f"{clip_name}_SK")
        body_obj.data.shape_keys.animation_data_create()
        body_obj.data.shape_keys.animation_data.action = sk_act

        frames = list(range(0, n_frames + 1))
        prev_quats = {}

        for f in frames:
            t = f / float(FPS)
            u = f / float(n_frames)
            reset_pose()
            # Park expression pockets hidden by default (SadMouth ALWAYS stays parked hidden in v6!)
            set_bone_world("Tear_L", scale=(0.001, 0.001, 0.001))
            set_bone_world("Tear_R", scale=(0.001, 0.001, 0.001))
            set_bone_world("HappyMouth", loc_world=(0.0, 0.026, 0.0), scale=(0.001, 0.001, 0.001))
            set_bone_world("SadMouth", loc_world=(0.0, 0.032, 0.0), scale=(0.001, 0.001, 0.001))
            set_bone_world("OohMouth", loc_world=(0.0, 0.026, 0.0), scale=(0.001, 0.001, 0.001))
            set_eye_gaze(0.0, 0.0)
            eval_fn(t, u, duration_s)

            # Keyframe IK constraint influences
            ik_l.keyframe_insert(data_path="influence", frame=f)
            ik_r.keyframe_insert(data_path="influence", frame=f)

            for pb in arm.pose.bones:
                q = pb.rotation_quaternion.normalized()
                pq = prev_quats.get(pb.name)
                if pq is not None and q.dot(pq) < 0.0:
                    q.negate()
                pb.rotation_quaternion = q
                prev_quats[pb.name] = q.copy()
                pb.keyframe_insert(data_path="location", frame=f)
                pb.keyframe_insert(data_path="rotation_quaternion", frame=f)
                pb.keyframe_insert(data_path="scale", frame=f)
            for kb in body_obj.data.shape_keys.key_blocks[1:]:
                kb.keyframe_insert(data_path="value", frame=f)

        # Convert all F-Curves in the editable master .blend to smooth Bezier AUTO_CLAMPED
        for act in (arm_act, sk_act):
            # Blender 5.2 layered actions or legacy fcurves
            fcurves = getattr(act, "fcurves", None)
            if fcurves is None and hasattr(act, "layers"):
                fcurves = []
                for layer in act.layers:
                    for strip in layer.strips:
                        for cbag in getattr(strip, "channelbags", []):
                            fcurves.extend(cbag.fcurves)
            for fc in fcurves or []:
                for kp in fc.keyframe_points:
                    kp.interpolation = "BEZIER"
                    kp.handle_left_type = "AUTO_CLAMPED"
                    kp.handle_right_type = "AUTO_CLAMPED"

        for target_id, act in [(arm, arm_act), (body_obj.data.shape_keys, sk_act)]:
            ad = target_id.animation_data
            track = ad.nla_tracks.new()
            track.name = clip_name
            strip = track.strips.new(clip_name, 0, act)
            strip.name = clip_name
            ad.action = None

    # =========================================================================
    # 01: v7 Screen-Edge Cat Peek (ANIM_EDGE_X = -1.00m, Head + Paw First!) ->
    #     Whole Body Walks Smoothly to Center -> Kawaii Cat Paw-Beckon (6.80s)
    # =========================================================================
    def anim_intro(t, u, dur):
        bl, br = asym_blink(t, [1.54, 3.65])
        # Affectionate cat mini slow-blink near end of paw-beckon greet (6.15-6.55s)
        sbl, sbr = asym_blink(t, [6.30], close_s=0.13, hold_s=0.09, open_s=0.15)
        bl, br = max(bl, sbl), max(br, sbr)

        if t < 2.20:
            # Canonical virtual screen-left edge: ANIM_EDGE_X = -1.00 m
            # Stage A (0.00-0.28): fully off-screen left (Root.x = -1.50; even Ear_L tip < -1.08)
            # Stage B (0.28-0.75): head + screen-side Paw_L emerge FIRST across x = -1.00 while torso/legs stay < -1.00
            # Stage C (0.75-1.75): HERO HEAD + PAW SCREEN-EDGE PEEK (locked at t = 1.28s!)
            # Stage D (1.75-2.20): spots user! Ears perk, happy anticipation bounce, paw pulls back, leans upright to -1.00
            if t < 0.28:
                c = smootherstep(t / 0.28)
                root_x = -1.52
                crouch = 0.022 * c
                neck_ext, paw_peek, disc, radar = 0.0, 0.0, 0.0, 0.0
            elif t < 0.75:
                p1 = smootherstep((t - 0.28) / 0.47)
                root_x = -1.52 + 0.49 * p1            # -> -1.03 by 0.75s (~-1.22 at 0.55s: ear+1 eye+paw emerge!)
                crouch = 0.022 + 0.004 * p1
                neck_ext = 0.94 * p1
                paw_peek = smootherstep((t - 0.30) / 0.36) * 0.96
                disc = 0.0
                radar = smootherstep((t - 0.28) / 0.22)
            elif t < 1.75:
                # Subtle shy kitten micro-hesitation (0.75-0.96s), settled cleanly by 1.18s (< 1.28s hero lock!)
                if t < 0.96:
                    pb = smootherstep((t - 0.75) / 0.21)
                    root_x = -1.03 - 0.03 * pb        # -> -1.06 shy kitten micro-tuck!
                    neck_ext = 0.94 - 0.08 * pb
                    paw_peek = 0.96 - 0.08 * pb
                else:
                    p2 = smootherstep((t - 0.96) / 0.22)
                    sway = math.sin(max(0.0, t - 1.32) * 2.1) * 0.004 * smootherstep((t - 1.32) / 0.24)
                    root_x = -1.06 + 0.055 * p2 + sway  # -> -1.005 at t=1.28s (edgeFactor==1.0, BOTH eyes+nose+paw visible!)
                    neck_ext = 0.86 + 0.14 * p2         # -> 1.00 full curious head+neck screen-edge lean!
                    paw_peek = 0.88 + 0.12 * p2         # -> 1.00 cute paw peeking right beside head!
                crouch = 0.024
                disc = 0.0
                radar = 1.0
            else:
                disc = smootherstep((t - 1.75) / 0.18)
                u_out = smootherstep((t - 1.80) / 0.40)  # reaches 1.0 smoothly at t=2.20s!
                pop = math.sin(max(0.0, min(1.0, (t - 1.75) / 0.26)) * math.pi) * 0.022
                root_x = -1.005 + 0.185 * u_out       # -> -0.82 at t=2.20s (head keeps moving right as torso un-leans!)
                crouch = 0.024 * (1.0 - u_out) - pop
                neck_ext = 1.0 - u_out
                paw_peek = 1.0 - smootherstep((t - 1.78) / 0.28)
                radar = 1.0 - 0.55 * u_out

            # Keep Root.y = 0.0 so viewport-edge projection matches z=0 identically at all aspect ratios!
            # Shift Pelvis/Legs subtly left while leaning right so torso & feet stay concealed (< -1.00) while
            # BOTH eyes, pink nose, ':3' smile, perked Ear_L, and cute Paw_L pop cleanly past x = -1.00!
            set_bone_world("Root", loc_world=(root_x, 0.0, 0.0))
            set_bone_world("Pelvis", loc_world=(-0.022 * neck_ext, 0.0, -crouch), rot_world_deg=(3.0 * neck_ext, 6.0 * neck_ext, 0.0))
            set_leg_ik(1.0, 1.0, (-0.075 * neck_ext, 0.0, 0.0), (-0.045 * neck_ext, 0.0, 0.0))

            # Organic sideways feline screen-edge lean: torso/legs stay concealed < -1.00 while head peeks cleanly past -1.00!
            set_bone_world("Spine", rot_world_deg=(2.0 * neck_ext - 2.0 * disc, 13.5 * neck_ext, -2.0 * neck_ext))
            set_bone_world("Chest", rot_world_deg=(1.0 * neck_ext, 9.5 * neck_ext, -2.0 * neck_ext))
            set_bone_world("Neck", rot_world_deg=(-4.0 * neck_ext, 10.5 * neck_ext, -3.5 * neck_ext))
            set_bone_world("Head", rot_world_deg=(-2.5 * neck_ext - 2.0 * disc, 6.0 * neck_ext, -5.5 * neck_ext))

            # Binocular EyeTarget gaze: curious scan across screen -> locks warmly onto viewer by 1.28s!
            gaze_yaw = (
                12.0 * saccade_step(t, 0.30, 0.05)
                - 15.0 * saccade_step(t, 0.72, 0.06)
                + 3.0 * saccade_step(t, 1.06, 0.05)
                + 5.0 * saccade_step(t, 1.44, 0.05) * (1.0 - saccade_step(t, 1.74, 0.05))
                - 3.0 * saccade_step(t, 1.74, 0.05)
            )
            set_eye_gaze(yaw_deg=gaze_yaw, pitch_deg=-2.0 * disc)

            # Radar ear perks forward with curious twitch at 0.50s & 1.46s; both ears perk high on discovery!
            ear_flick = (
                math.exp(-((t - 0.50) / 0.055) ** 2) * 8.5
                + math.exp(-((t - 1.46) / 0.055) ** 2) * 6.5
            )
            pb_dip = -4.0 * math.sin(max(0.0, min(1.0, (t - 0.75) / 0.21)) * math.pi)
            disc_tip = overshoot_ease((t - 1.78) / 0.25, 1.4) if t >= 1.78 else 0.0
            set_cat_ears(
                12.0 * radar + ear_flick + pb_dip + 5.0 * disc,
                -6.0 * neck_ext * (1.0 - disc) + 14.0 * disc,
                mid_l=5.0 * radar + 6.0 * disc_tip,
                mid_r=-3.0 * neck_ext * (1.0 - disc) + 6.0 * disc_tip,
                tip_l=4.0 * radar + 6.0 * disc_tip,
                tip_r=-3.0 * neck_ext * (1.0 - disc) + 6.0 * disc_tip,
                back_l=-5.0 * radar,
                back_r=8.0 * neck_ext * (1.0 - disc),
                yaw_l=-16.0 * radar * (1.0 - disc),
                yaw_r=10.0 * neck_ext * (1.0 - disc),
            )

            # Screen-side Arm_L reaches forward & slightly up so cute little Paw_L peeks right out
            # alongside/below the head at the left screen edge (x > -1.00)! Off-screen Arm_R stays relaxed.
            set_arm_l(
                -5.0 + 29.0 * paw_peek,
                10.0 + 24.0 * paw_peek,
                -2.0 + 26.0 * paw_peek,
                8.0 + 18.0 * paw_peek,
                paw_lift=8.0 * paw_peek,
                paw_fwd=10.0 * paw_peek,
                fore_pitch=-8.0 * paw_peek,
                paw_pitch=14.0 + 18.0 * paw_peek,
                clav_lift=8.0 * paw_peek,
                clav_fwd=12.0 * paw_peek,
            )
            set_arm_r(-6.0, 6.0, -3.0, 6.0, paw_pitch=14.0)

            # Tail rises into affectionate cat '?' hook on recognition (t >= 1.75s)!
            set_cat_tail(
                math.sin(t * 4.5) * 8.0 * radar + math.sin(t * 10.0) * 10.0 * disc,
                math.sin(t * 4.5 - 0.7) * 8.0 * radar,
                math.sin(t * 4.5 - 1.3) * 10.0 * radar,
                pitch_base=6.0 * (1.0 - disc),
                hook=0.85 * disc,
            )

            # Cute nose sniff at 0.88s & 1.12s; sweet native :3 shy cat smile (uMouthHide=0!)
            sniff = math.exp(-((t - 0.88) / 0.05) ** 2) + 0.8 * math.exp(-((t - 1.12) / 0.05) ** 2)
            if sniff > 0.01:
                set_bone_world("NoseTip", loc_world=(0.0, -0.002 * sniff, 0.0028 * sniff))
            set_cat_smile_face(0.40 * neck_ext + 0.25 * disc)
            set_blink_lids(bl, br, bot_base=-3.0 * neck_ext - 5.0 * disc)
            set_sk("brow_happy", 0.30 * neck_ext + 0.35 * disc)
            set_sk("smile_big", 0.26 * neck_ext + 0.12 * disc)
            set_sk("cheek_puff", 0.16 * neck_ext + 0.16 * disc)
            set_sk("belly_breathe", asymmetric_breathe(t / 1.8) * 0.45)

        elif t < 4.65:
            # Stage E1 (2.20-4.65s): Whole body walks smoothly out from left edge (-0.82 -> 0.00) into center!
            wt = (t - 2.20) / 2.45
            ew = smootherstep(wt)
            root_x = -0.82 * (1.0 - ew)
            sp = wt * 6.0 * math.pi
            se = math.sin(wt * math.pi) ** 0.75

            bounce_z = (abs(math.sin(sp)) ** 0.75) * 0.024 * se
            roll = math.sin(sp) * 5.2 * se
            yaw = 10.0 * math.sin(wt * math.pi)

            set_bone_world("Root", loc_world=(root_x, 0.0, 0.0), rot_world_deg=(0.0, 0.0, yaw))
            set_bone_world("Pelvis", loc_world=(0.0, 0.0, bounce_z - 0.008 * se), rot_world_deg=(2.5 * se, roll, 0.0))
            set_bone_world("Spine", rot_world_deg=(-2.0 * se, -math.sin(sp - 0.35) * 2.6 * se, 0.0))
            set_bone_world("Neck", rot_world_deg=(-1.5 * se, -math.sin(sp - 0.50) * 2.0 * se, -yaw * 0.35))
            set_bone_world("Head", rot_world_deg=(-1.0 * se, -math.sin(sp - 0.65) * 1.8 * se, -yaw * 0.48))

            # Light feline IK paw lift on swing phase, firm ground plant on stance phase (zero foot slip!)
            s_l = math.sin(sp)
            s_r = -s_l
            fl_z = max(0.0, s_l) * 0.032 * se
            fl_y = -math.cos(sp) * 0.036 * se if s_l > 0 else -s_l * 0.020 * se
            fr_z = max(0.0, s_r) * 0.032 * se
            fr_y = math.cos(sp) * 0.036 * se if s_r > 0 else -s_r * 0.020 * se
            set_leg_ik(1.0, 1.0, (0.0, fl_y, fl_z), (0.0, fr_y, fr_z))

            set_arm_l(-2.0 + s_l * 3.5 * se, 8.0 + s_l * 10.0 * se, 4.0, 8.0 + math.sin(sp - 0.5) * 5.0 * se, paw_pitch=12.0)
            set_arm_r(-2.0 + s_r * 3.5 * se, 8.0 + s_r * 10.0 * se, 4.0, 8.0 + math.sin(sp - 0.5) * -5.0 * se, paw_pitch=12.0)

            eb = math.sin(sp - 0.85) * 6.5 * se
            et = math.sin(sp - 1.40) * 6.0 * se
            set_cat_ears(7.0 + eb, 7.0 - eb, mid_l=et * 0.6, mid_r=-et * 0.6, tip_l=et * 0.5, tip_r=-et * 0.5)
            # Happy upright '?' cat greeting tail swaying behind!
            set_cat_tail(
                math.sin(sp * 1.5 - 0.7) * 14.0 * se,
                math.sin(sp * 1.5 - 1.2) * 16.0 * se,
                math.sin(sp * 1.5 - 1.7) * 18.0 * se,
                hook=0.90,
            )
            set_cat_smile_face(0.28)
            set_blink_lids(bl, br, bot_base=-5.5)
            set_sk("smile_big", 0.16 + 0.04 * ew)
            set_sk("brow_happy", 0.36)
            set_sk("cheek_puff", 0.14)
        else:
            # Stage E2 (4.65-6.80s): Stops cleanly at center (x=0) & Kawaii Cat Paw-Beckon Greeting!
            gt = t - 4.65  # 0 .. 2.15s
            antic = math.sin(max(0.0, min(1.0, gt / 0.22)) * math.pi)
            we = smootherstep((gt - 0.16) / 0.32) * (1.0 - smootherstep((gt - 1.62) / 0.48))
            we_fore = smootherstep((gt - 0.26) / 0.30) * (1.0 - smootherstep((gt - 1.68) / 0.42))

            b_phase = max(0.0, gt - 0.34) * 2.2 * 2.0 * math.pi
            beckon_nod = 0.5 + 0.5 * math.sin(b_phase - 1.1)  # smooth 0..1 kitten wrist nod!
            paw_pitch = (14.0 + 30.0 * beckon_nod) * we_fore
            paw_sway = math.sin(b_phase - 1.5) * 8.0 * we_fore

            set_bone_world("Root", loc_world=(0.0, 0.0, 0.0))
            set_bone_world("Pelvis", loc_world=(0.014 * we, 0.0, -0.010 * antic + 0.008 * we), rot_world_deg=(0.0, 3.0 * we, 0.0))
            set_leg_ik(1.0, 1.0, (0.0, 0.0, 0.0), (0.0, 0.0, 0.0))
            set_bone_world("Spine", rot_world_deg=(-2.0 * we, 2.0 * we, 0.0))
            set_bone_world("Neck", rot_world_deg=(-1.5 * we, 4.0 * we, -1.5 * we))
            set_bone_world("Head", rot_world_deg=(-3.0 * we, 7.0 * we, -3.5 * we))

            # Cozy kitten beckoning arm (Arm_R): bent elbow near cheek/chest, softly drooped nodding paw!
            set_arm_r(
                -3.0 * antic + (26.0 + math.sin(b_phase) * 3.5) * we,
                28.0 * we,
                (34.0 + math.sin(b_phase - 0.8) * 5.5) * we_fore,
                18.0 * we_fore,
                paw_lift=paw_sway,
                paw_fwd=4.0 * we_fore,
                fore_pitch=-10.0 * we_fore,
                paw_pitch=paw_pitch,
                clav_lift=-3.0 * antic + 7.0 * we,
                clav_fwd=6.0 * we,
            )
            set_arm_l(-5.0, 10.0, -2.0, 10.0, paw_pitch=12.0)

            eb = math.sin(b_phase - 0.8) * 3.5 * we
            set_cat_ears(10.0 * we + eb, 10.0 * we - eb, mid_l=4.0 * we, mid_r=4.0 * we, tip_l=3.0 * we, tip_r=3.0 * we, yaw_l=-6.0 * we, yaw_r=-6.0 * we)
            set_cat_tail(
                math.sin(gt * 9.0) * 10.0 * we,
                math.sin(gt * 9.0 - 0.7) * 14.0 * we,
                math.sin(gt * 9.0 - 1.3) * 18.0 * we,
                hook=0.95 * we + 0.35 * (1.0 - we),
            )
            set_cat_smile_face(0.42 * we + 0.20 * (1.0 - we))
            set_blink_lids(bl, br, bot_base=-10.0 * we - 4.0 * (1.0 - we))
            set_sk("smile_big", 0.20 * we + 0.14 * (1.0 - we))
            set_sk("brow_happy", 0.46 * we + 0.22 * (1.0 - we))
            set_sk("cheek_puff", 0.22 * we + 0.12 * (1.0 - we))

    record_clip("01_intro_peek_walk_greet", 6.8, anim_intro)

    # =========================================================================
    # 02: Happy Cat Idle (3.20s seamless loop; ?pose=happy still at t=0.20s)
    # =========================================================================
    def anim_idle_happy(t, u, dur):
        a = u * 2.0 * math.pi
        breathe = asymmetric_breathe(u * 2.0)
        sway = math.sin(a)
        bl, br = asym_blink(t, [1.65])

        gaze_yaw = (
            3.0 * saccade_step(t, 0.72, 0.05) * (1.0 - saccade_step(t, 1.48, 0.07))
            - 2.6 * saccade_step(t, 2.38, 0.05) * (1.0 - saccade_step(t, 2.98, 0.08))
        )
        set_bone_world("Root", loc_world=(0.0, 0.0, 0.0))
        set_bone_world("Pelvis", loc_world=(0.0, 0.0, abs(math.sin(a)) * 0.004), rot_world_deg=(0.0, sway * 2.0, 0.0))
        set_leg_ik(1.0, 1.0, (0.0, 0.0, 0.0), (0.0, 0.0, 0.0))
        set_bone_world(
            "Spine",
            rot_world_deg=(breathe * 1.2, -sway * 1.2, 0.0),
            scale=(1.0 + breathe * 0.011, 1.0 + breathe * 0.012, 1.0 - breathe * 0.006),
        )
        set_bone_world("Chest", rot_world_deg=(breathe * 0.8, 0.0, 0.0))
        set_bone_world("Neck", rot_world_deg=(-0.8 + math.sin(a * 2.0 - 0.3) * 0.8, math.sin(a - 0.4) * 1.5, 0.0))
        set_bone_world("Head", rot_world_deg=(-1.0 + math.sin(a * 2.0 - 0.5) * 1.1, math.sin(a - 0.6) * 2.6, math.sin(a - 0.45) * 2.0))
        set_eye_gaze(yaw_deg=gaze_yaw, pitch_deg=0.0)

        # Brief independent cat radar ear twitch at t=2.35s!
        tw = math.exp(-((t - 2.35) / 0.055) ** 2) * 11.0
        eb = math.sin(a * 2.0 - 0.50) * 3.8
        et = math.sin(a * 2.0 - 1.05) * 3.2
        set_cat_ears(4.5 + eb + tw, 4.5 + eb, mid_l=et + tw * 0.4, mid_r=et, tip_l=et * 0.8, tip_r=et * 0.8, yaw_l=-tw * 0.9, yaw_r=0.0)
        set_arm_l(-3.5 + breathe * 3.5, 6.0 + math.sin(a) * 2.5, -1.5 + breathe * 1.5, 6.0, paw_pitch=8.0, clav_lift=breathe * 1.2)
        set_arm_r(-3.5 + breathe * 3.5, 6.0 - math.sin(a) * 2.5, -1.5 + breathe * 1.5, 6.0, paw_pitch=8.0, clav_lift=breathe * 1.2)
        set_cat_tail(math.sin(a * 2.0) * 12.0, math.sin(a * 2.0 - 0.7) * 15.0, math.sin(a * 2.0 - 1.3) * 17.0, hook=0.55)
        set_cat_smile_face(0.22 + 0.08 * breathe)
        set_blink_lids(bl, br, bot_base=-4.5)
        set_sk("smile_big", 0.14 + 0.04 * breathe)
        set_sk("brow_happy", 0.20 + 0.04 * breathe)
        set_sk("cheek_puff", 0.12 + 0.03 * breathe)
        set_sk("belly_breathe", breathe * 0.55)

    record_clip("02_idle_happy", 3.2, anim_idle_happy)

    # =========================================================================
    # 03: Curious Cat Alert — Radar Ear Leads Eye Leads Neck/Head (4.00s loop)
    # =========================================================================
    def anim_idle_neutral(t, u, dur):
        a = u * 2.0 * math.pi
        breathe = asymmetric_breathe(u * 2.0)
        bl, br = asym_blink(t, [1.92])

        # Cat radar sequence: Ear swivels FIRST (0.45s L / 1.85s R) -> EyeTarget darts +0.08s -> Neck/Head +0.10s!
        ear_l_rad = smootherstep((t - 0.45) / 0.14) * (1.0 - smootherstep((t - 1.65) / 0.35))
        ear_r_rad = smootherstep((t - 1.85) / 0.14) * (1.0 - smootherstep((t - 3.10) / 0.35))
        gaze_yaw = (
            10.0 * saccade_step(t, 0.53, 0.05)
            - 19.0 * saccade_step(t, 1.93, 0.05)
            + 9.0 * saccade_step(t, 3.22, 0.06)
        )
        head_yaw = (
            7.5 * smootherstep((t - 0.64) / 0.42)
            - 14.5 * smootherstep((t - 2.04) / 0.44)
            + 7.0 * smootherstep((t - 3.34) / 0.50)
        )
        head_roll = (
            3.0 * smootherstep((t - 0.64) / 0.42)
            - 5.8 * smootherstep((t - 2.04) / 0.44)
            + 2.8 * smootherstep((t - 3.34) / 0.50)
        )
        set_bone_world("Pelvis", loc_world=(0.0, 0.0, 0.0))
        set_leg_ik(1.0, 1.0, (0.0, 0.0, 0.0), (0.0, 0.0, 0.0))
        set_bone_world("Spine", rot_world_deg=(breathe * 1.2, head_roll * 0.25, head_yaw * 0.22))
        set_bone_world("Neck", rot_world_deg=(breathe * 0.5, head_roll * 0.45, head_yaw * 0.38))
        set_bone_world("Head", rot_world_deg=(math.sin(a * 2.0) * 1.2, head_roll * 0.75, head_yaw * 0.65))
        set_eye_gaze(yaw_deg=gaze_yaw, pitch_deg=0.0)

        set_cat_ears(
            3.0 + 11.0 * ear_l_rad,
            3.0 + 11.0 * ear_r_rad,
            mid_l=5.0 * ear_l_rad,
            mid_r=5.0 * ear_r_rad,
            yaw_l=-20.0 * ear_l_rad,
            yaw_r=-20.0 * ear_r_rad,
        )
        set_arm_l(-4.5 + breathe * 2.2, 6.0, -2.0, 5.0, paw_pitch=9.0)
        set_arm_r(-4.5 + breathe * 2.2, 6.0, -2.0, 5.0, paw_pitch=9.0)
        set_cat_tail(math.sin(a * 2.0) * 7.5, math.sin(a * 2.0 - 0.8) * 9.0, math.sin(a * 2.0 - 1.4) * 11.0, hook=0.25)
        set_blink_lids(bl, br, bot_base=-1.5)
        set_sk("smile_big", 0.14)
        set_sk("belly_breathe", breathe * 0.50)

    record_clip("03_idle_lonely_calm", 4.0, anim_idle_neutral)

    # =========================================================================
    # 04: Lonely Kitten Sigh — Half-Airplane Ears & Hopeful Upward Glance (4.20s)
    # =========================================================================
    def anim_idle_lonely(t, u, dur):
        a = u * 2.0 * math.pi
        bl, br = asym_blink(t, [3.30], close_s=0.09, hold_s=0.055, open_s=0.15)
        sigh_in = smootherstep((t - 0.25) / 0.60) * (1.0 - smootherstep((t - 0.85) / 0.70))
        sigh_drop = math.sin(max(0.0, min(1.0, (t - 0.90) / 0.75)) * math.pi)
        eye_hope = saccade_step(t, 2.55, 0.06) * (1.0 - smootherstep((t - 3.30) / 0.35))
        head_hope = smootherstep((t - 2.65) / 0.32) * (1.0 - smootherstep((t - 3.28) / 0.42))

        set_bone_world("Pelvis", loc_world=(0.0, 0.0, -0.016 + 0.005 * sigh_in - 0.005 * sigh_drop))
        set_leg_ik(1.0, 1.0, (0.0, 0.0, 0.0), (0.0, 0.0, 0.0))
        set_bone_world("Spine", rot_world_deg=(5.5 - 1.8 * sigh_in + 2.5 * sigh_drop, math.sin(a) * 1.4, 0.0))
        set_bone_world("Neck", rot_world_deg=(4.0 - 3.5 * head_hope + 1.5 * sigh_drop, 0.0, 0.0))
        set_bone_world("Head", rot_world_deg=(6.0 - 7.5 * head_hope + 1.5 * sigh_drop, 3.0 * math.sin(a), -2.0 * head_hope))
        set_eye_gaze(yaw_deg=-2.0 * eye_hope, pitch_deg=-9.5 * eye_hope)

        ear_lift = -14.0 - 4.0 * sigh_drop + 8.0 * head_hope
        set_cat_ears(
            ear_lift, ear_lift, mid_l=-8.0, mid_r=-8.0, tip_l=-5.0, tip_r=-5.0,
            back_l=12.0 * (1.0 - 0.4 * head_hope), yaw_l=14.0 * (1.0 - 0.4 * head_hope),
        )
        set_arm_l(-7.0 - 2.0 * sigh_drop, 16.0, -4.0, 10.0, paw_pitch=14.0, clav_lift=-3.5 - 1.5 * sigh_drop, clav_fwd=8.0)
        set_arm_r(-7.0 - 2.0 * sigh_drop, 16.0, -4.0, 10.0, paw_pitch=14.0, clav_lift=-3.5 - 1.5 * sigh_drop, clav_fwd=8.0)
        set_cat_tail(math.sin(a) * 3.5, math.sin(a - 0.9) * 3.5, math.sin(a - 1.5) * 4.0, pitch_base=14.0, hook=0.0)
        set_cat_sad_face(0.65)
        set_blink_lids(bl, br, top_base_l=14.0, top_base_r=14.0, top_roll_l=11.0, top_roll_r=-11.0)
        set_sk("brow_sad", 0.65)
        set_sk("mouth_frown_sad", 0.65)  # drives _MOUTH_EMOTE.r plush pout natively (zero wire!)
        set_sk("belly_breathe", 0.25 + 0.55 * sigh_in)

    record_clip("04_idle_lonely", 4.2, anim_idle_lonely)

    # =========================================================================
    # 05: Sad Kitten Tears — Airplane Ears, Puss-in-Boots Gaze, Plush Pout & Nose Sniff
    # (4.50s seamless loop; Hero Still Lock at t=1.50s — ZERO glued MonsterSadMouth wire!)
    # =========================================================================
    def anim_idle_sad(t, u, dur):
        a = u * 2.0 * math.pi
        bl, br = asym_blink(t, [2.40], close_s=0.095, hold_s=0.060, open_s=0.165)

        def sniff_pulse(t0):
            dt = t - t0
            if -0.14 <= dt < 0.0:
                return smootherstep((dt + 0.14) / 0.14)
            if 0.0 <= dt < 0.28:
                return 1.0 - smootherstep(dt / 0.28)
            return 0.0

        sniff = max(sniff_pulse(1.15), sniff_pulse(3.15))
        quiv_env = math.exp(-((t - 0.98) / 0.16) ** 2) + math.exp(-((t - 2.98) / 0.16) ** 2)
        quiver = math.sin(2.0 * math.pi * 6.0 * t) * quiv_env

        # Seated vulnerable kitten posture (FK legs forward, tan paw pads up, zero clipping)
        set_bone_world("Root", loc_world=(0.0, 0.0, -0.052 + sniff * 0.007))
        set_bone_world("Pelvis", rot_world_deg=(7.5, 0.0, 0.0))
        set_leg_ik(0.0, 0.0)
        set_leg_fk("L", -52.0, -5.0, -5.0, splay_z=14.0, loc=(0.014, -0.025, 0.018))
        set_leg_fk("R", -52.0, -5.0, -5.0, splay_z=14.0, loc=(-0.014, -0.025, 0.018))

        # Hunched shoulders + lowered Neck/Head while EyeTarget aims straight at viewer camera
        # (because seated + tilted head drops eyes ~8cm, pitch_deg=+5.0 aims gently UP relative to head
        # with big dilated Puss-in-Boots pupils and ZERO exposed white lower sclera!)
        set_bone_world("Spine", rot_world_deg=(8.5 + sniff * 2.2, math.sin(a) * 1.0, 0.0))
        set_bone_world("Neck", rot_world_deg=(4.5 + sniff * 0.8, 0.0, 0.0))
        set_bone_world("Head", rot_world_deg=(6.5 - sniff * 2.2, 2.0 * math.sin(a), 0.0))
        set_eye_gaze(yaw_deg=0.0, pitch_deg=11.0)

        # True Cat Airplane Ears (flattened -25° & swept back yaw ±24°, back +16°!)
        set_cat_ears(
            -25.0 + sniff * 3.0, -25.0 + sniff * 3.0,
            mid_l=-14.0, mid_r=-14.0,
            tip_l=-8.0, tip_r=-8.0,
            back_l=16.0, yaw_l=24.0,
        )
        # Hunched clavicles + timid paws tucked gently inward in front of cream belly!
        set_arm_l(-7.0 + sniff * 3.0, 24.0, -4.0, 22.0, paw_lift=-2.0, paw_fwd=10.0, paw_pitch=16.0, clav_lift=-5.0 + sniff * 3.0, clav_fwd=12.0)
        set_arm_r(-7.0 + sniff * 3.0, 24.0, -4.0, 22.0, paw_lift=-2.0, paw_fwd=10.0, paw_pitch=16.0, clav_lift=-5.0 + sniff * 3.0, clav_fwd=12.0)
        set_cat_tail(18.0 + math.sin(a) * 2.5, 22.0, 24.0, pitch_base=18.0, hook=0.0)

        # Full glistening meniscus + teardrop; MonsterSadMouth stays parked hidden (scale=0.001)!
        ts = 1.06 + 0.08 * math.sin(a * 2.0) + 0.06 * sniff
        tear_drop_z = -0.004 * (0.5 + 0.5 * math.sin(a * 2.0 - 0.6))
        set_bone_world("Tear_L", loc_world=(0.0, 0.0, tear_drop_z), scale=(ts, ts, ts))
        set_bone_world("Tear_R", loc_world=(0.0, 0.0, tear_drop_z), scale=(ts, ts, ts))

        set_cat_sad_face(1.0, sniff_twitch=sniff, quiver=quiver)
        set_blink_lids(bl, br, top_base_l=18.0, top_base_r=18.0, top_roll_l=18.0, top_roll_r=-18.0, bot_base=-1.5)
        set_sk("brow_sad", 0.95)
        set_sk("mouth_frown_sad", 0.96 + 0.04 * quiver)  # real plush pout + _MOUTH_EMOTE.r!
        set_sk("belly_breathe", 0.28 + 0.45 * sniff + 0.12 * asymmetric_breathe(u * 2.0))

    record_clip("05_idle_sad", 4.5, anim_idle_sad)

    # =========================================================================
    # 06: Cat Petting — Weighted Slow-Blink, Cheek Bunt & Kitten Kneading (2.60s)
    # =========================================================================
    def anim_pet_happy(t, u, dur):
        antic = math.sin(max(0.0, min(1.0, t / 0.24)) * math.pi)
        env = smootherstep((t - 0.14) / 0.28) * (1.0 - smootherstep((t - 2.05) / 0.52))
        bunt = math.sin(t * 2.0 * math.pi * 1.35)
        knead = math.sin(t * 2.0 * math.pi * 1.65)
        purr_hf = math.sin(t * 2.0 * math.pi * 6.5)

        set_bone_world("Root", loc_world=(0.0, 0.0, 0.0))
        set_bone_world("Pelvis", loc_world=(0.0, 0.0, 0.005 * antic - 0.014 * env))
        set_leg_ik(1.0, 1.0, (0.0, 0.0, 0.0), (0.0, 0.0, 0.0))
        set_bone_world(
            "Spine",
            rot_world_deg=(-4.0 * env, bunt * 3.5 * env, 0.0),
            scale=(1.0 + 0.024 * env, 1.0 + 0.024 * env, 1.0 - 0.016 * env),
        )
        set_bone_world("Chest", rot_world_deg=(purr_hf * 0.65 * env, 0.0, 0.0))
        set_bone_world("Neck", rot_world_deg=(-4.5 * env, bunt * 4.5 * env, 0.0))
        set_bone_world("Head", rot_world_deg=(-4.0 * antic - 6.5 * env, bunt * 7.5 * env, math.sin(t * 2.0 * math.pi * 0.8) * 5.0 * env))

        # Relaxed half-back blissful ears
        set_cat_ears(
            5.0 * antic - 10.0 * env + bunt * 3.0 * env,
            5.0 * antic - 10.0 * env - bunt * 3.0 * env,
            mid_l=-4.0 * env, mid_r=-4.0 * env,
            back_l=14.0 * env, yaw_l=10.0 * env,
        )
        # Alternating kitten paw kneading ("making biscuits") — cozy tucked-in arms in front of chest!
        kn_l = 0.5 + 0.5 * knead
        kn_r = 0.5 - 0.5 * knead
        set_arm_l(
            (-7.0 + 4.5 * kn_l) * env, 34.0 * env, (-2.0 + 4.5 * kn_l) * env, 28.0 * env,
            paw_pitch=(8.0 + 30.0 * kn_l) * env, clav_lift=1.0 * kn_l * env, clav_fwd=12.0 * env,
        )
        set_arm_r(
            (-7.0 + 4.5 * kn_r) * env, 34.0 * env, (-2.0 + 4.5 * kn_r) * env, 28.0 * env,
            paw_pitch=(8.0 + 30.0 * kn_r) * env, clav_lift=1.0 * kn_r * env, clav_fwd=12.0 * env,
        )
        set_cat_tail(math.sin(t * 10.0) * 14.0 * env, math.sin(t * 10.0 - 0.7) * 18.0 * env, math.sin(t * 10.0 - 1.3) * 20.0 * env, hook=0.90 * env + 0.35 * (1.0 - env))

        # True closed happy crescent cat slow-blink ("cat kiss" — lids retract -78°/+74°, so +82°/-76° seals corners!)
        lid_env = smootherstep((t - 0.20) / 0.24) * (1.0 - smootherstep((t - 1.92) / 0.38))
        set_bone_world("EyelidTop_L", rot_world_deg=(82.0 * lid_env, -3.0 * lid_env, 0.0))
        set_bone_world("EyelidTop_R", rot_world_deg=(82.0 * lid_env, 3.0 * lid_env, 0.0))
        set_bone_world("EyelidBot_L", rot_world_deg=(-76.0 * lid_env, -3.0 * lid_env, 0.0))
        set_bone_world("EyelidBot_R", rot_world_deg=(-76.0 * lid_env, 3.0 * lid_env, 0.0))

        set_cat_smile_face(0.45 * env + 0.20 * (1.0 - env))
        set_sk("smile_big", 0.22 * env + 0.14 * (1.0 - env))
        set_sk("brow_happy", 0.48 * env + 0.22 * (1.0 - env))
        set_sk("cheek_puff", 0.28 * env + 0.12 * (1.0 - env))
        set_sk("belly_breathe", 0.45 * env + 0.12 * purr_hf * env)

    record_clip("06_react_pet_happy", 2.6, anim_pet_happy)

    # =========================================================================
    # 07: Playful Kitten Tickle Squirm — Paw Bats & Recessed Jaw Laugh (2.40s)
    # =========================================================================
    def anim_tickle_laugh(t, u, dur):
        flinch = math.sin(max(0.0, min(1.0, t / 0.18)) * math.pi)
        env = smootherstep((t - 0.14) / 0.22) * (1.0 - smootherstep((t - 1.92) / 0.46))
        wiggle = math.sin(t * 20.0)
        wiggle_lag = math.sin(t * 20.0 - 0.60)
        kick = math.sin(t * 22.0)

        set_bone_world("Root", loc_world=(0.0, 0.0, -0.010 * flinch + abs(math.sin(t * 10.0)) * 0.038 * env))
        set_leg_ik(0.0, 0.0)
        set_bone_world("Spine", rot_world_deg=(5.0 * flinch - 6.0 * env, wiggle * 7.5 * env, wiggle * 6.5 * env))
        set_bone_world("Neck", rot_world_deg=(-3.0 * env, -wiggle_lag * 4.5 * env, 0.0))
        set_bone_world("Head", rot_world_deg=(-6.5 * env, -wiggle_lag * 7.5 * env, wiggle_lag * 5.5 * env))

        set_arm_l(
            6.0 * flinch + (14.0 + kick * 9.0) * env, 20.0 * env, (16.0 + math.sin(t * 22.0 - 0.8) * 10.0) * env, 14.0 * env,
            paw_pitch=(18.0 + kick * 14.0) * env, clav_lift=5.0 * flinch + 4.0 * env,
        )
        set_arm_r(
            6.0 * flinch + (14.0 - kick * 9.0) * env, 20.0 * env, (16.0 - math.sin(t * 22.0 - 0.8) * 10.0) * env, 14.0 * env,
            paw_pitch=(18.0 - kick * 14.0) * env, clav_lift=5.0 * flinch + 4.0 * env,
        )
        set_leg_fk("L", kick * 15.0 * env, max(0.0, kick) * 14.0 * env, 0.0)
        set_leg_fk("R", -kick * 15.0 * env, max(0.0, -kick) * 14.0 * env, 0.0)

        eb = math.sin(t * 20.0 - 0.8) * 11.0 * env
        et = math.sin(t * 20.0 - 1.35) * 9.0 * env
        set_cat_ears(10.0 * env + eb, 10.0 * env - eb, mid_l=et, mid_r=-et, tip_l=et * 0.8, tip_r=-et * 0.8)
        set_cat_tail(wiggle * 22.0 * env, wiggle_lag * 24.0 * env, wiggle_lag * 26.0 * env, hook=0.65 * env)

        bl, br = asym_blink(t, [0.10])
        set_bone_world("EyelidTop_L", rot_world_deg=(max(34.0 * env, 66.0 * bl), 0.0, 0.0))
        set_bone_world("EyelidTop_R", rot_world_deg=(max(34.0 * env, 66.0 * br), 0.0, 0.0))
        set_bone_world("EyelidBot_L", rot_world_deg=(-36.0 * env, 0.0, 0.0))
        set_bone_world("EyelidBot_R", rot_world_deg=(-36.0 * env, 0.0, 0.0))

        giggle_open = (0.78 + 0.22 * abs(wiggle)) * env
        set_jaw_open(giggle_open, pocket="happy")
        set_cat_smile_face(0.28 * env)
        set_sk("smile_big", 0.14 * (1.0 - giggle_open))
        set_sk("mouth_open_laugh", 0.96 * giggle_open)
        set_sk("cheek_puff", 0.32 * env)
        set_sk("brow_happy", 0.62 * env)

    record_clip("07_react_tickle_laugh", 2.4, anim_tickle_laugh)

    # =========================================================================
    # 08: Cat Startle Hop — Arched Back, Straight-Up Tail, Curious Radar & "o" (1.60s)
    # =========================================================================
    def anim_poke_surprise(t, u, dur):
        coil = math.sin(max(0.0, min(1.0, t / 0.08)) * math.pi)
        hop = math.sin(max(0.0, min(1.0, (t - 0.08) / 0.46)) * math.pi) if 0.08 <= t <= 0.54 else 0.0
        land_sq = math.sin(max(0.0, min(1.0, (t - 0.53) / 0.15)) * math.pi)
        tilt = smootherstep((t - 0.68) / 0.22) * (1.0 - smootherstep((t - 1.18) / 0.38))
        eye_dart = saccade_step(t, 0.60, 0.05) * (1.0 - smootherstep((t - 1.22) / 0.28))
        bl, br = asym_blink(t, [1.24])

        set_bone_world("Root", loc_world=(0.0, 0.030 * hop, -0.016 * coil + 0.072 * hop - 0.012 * land_sq))
        set_leg_ik(0.0, 0.0)
        # Classic cat Halloween-arch spine during startle hop!
        set_bone_world(
            "Spine",
            rot_world_deg=(5.0 * coil + 8.0 * hop + 3.0 * land_sq, 2.5 * tilt, 0.0),
            scale=(1.0 + 0.03 * (coil + land_sq) - 0.02 * hop, 1.0 + 0.03 * (coil + land_sq) - 0.02 * hop, 1.0 - 0.03 * (coil + land_sq) + 0.03 * hop),
        )
        set_bone_world("Neck", rot_world_deg=(-6.0 * hop, 4.5 * tilt, -2.0 * tilt))
        set_bone_world("Head", rot_world_deg=(-4.0 * hop - 1.5 * tilt, 11.0 * tilt, -3.0 * tilt))
        set_eye_gaze(yaw_deg=-8.0 * eye_dart, pitch_deg=3.0 * eye_dart)

        # Brief startle airplane-ear flash on jump -> curious asymmetric forward radar swivel on land!
        flash_ap = math.sin(max(0.0, min(1.0, (t - 0.08) / 0.24)) * math.pi) if 0.08 <= t <= 0.32 else 0.0
        set_cat_ears(
            -14.0 * flash_ap + 14.0 * tilt,
            -14.0 * flash_ap + 6.0 * tilt,
            mid_l=-6.0 * flash_ap + 5.0 * tilt,
            mid_r=-6.0 * flash_ap,
            back_l=14.0 * flash_ap - 4.0 * tilt,
            yaw_l=18.0 * flash_ap - 16.0 * tilt,
            yaw_r=18.0 * flash_ap - 6.0 * tilt,
        )
        set_arm_l(18.0 * hop - 2.0 * (1.0 - hop), 14.0 * hop + 6.0, 12.0 * hop, 10.0 * hop, paw_pitch=16.0 * hop, clav_lift=5.0 * hop)
        set_arm_r(18.0 * hop - 2.0 * (1.0 - hop), 14.0 * hop + 6.0, 12.0 * hop, 10.0 * hop, paw_pitch=16.0 * hop, clav_lift=5.0 * hop)
        set_leg_fk("L", -12.0 * hop, 16.0 * hop, 0.0)
        set_leg_fk("R", -12.0 * hop, 16.0 * hop, 0.0)
        # Straight-up bristled startle tail!
        set_cat_tail(math.sin(t * 14.0) * 6.0 * hop, 0.0, 0.0, pitch_base=-68.0 * hop, hook=0.25 * tilt)
        set_blink_lids(bl, br, top_base_l=-3.5 * hop, top_base_r=-3.5 * hop)

        ooh_amt = min(1.0, 1.05 * hop + 0.55 * tilt)
        set_jaw_open(ooh_amt, pocket="ooh")
        set_sk("mouth_ooh", ooh_amt)
        set_sk("brow_happy", 0.85 * hop + 0.45 * tilt)
        set_sk("smile_big", 0.16 * smootherstep((t - 1.15) / 0.38))

    record_clip("08_react_poke_surprise", 1.6, anim_poke_surprise)

    # =========================================================================
    # 09: Feed — Eager NoseTip Double-Sniff + Crisp Bite #1 -> Chubby-Cheek Munch ->
    #     Bite #2 -> Gulp -> Joyful '?' Tail Hop (2.60s)
    # =========================================================================
    def anim_feed_chomp(t, u, dur):
        if t < 1.74:
            lean = smootherstep(t / 0.24) * (1.0 - smootherstep((t - 1.48) / 0.24))
            gulp_sq = math.sin(max(0.0, min(1.0, (t - 1.54) / 0.20)) * math.pi)
            # Eager kitten NoseTip double-sniff during 0.04-0.28s!
            sniff = math.exp(-((t - 0.11) / 0.038) ** 2) + math.exp(-((t - 0.21) / 0.038) ** 2)
            # Two clean crisp treat bites (0.30-0.66s & 1.24-1.54s) framing adorable closed-mouth chubby-cheek chewing!
            open_w = 0.0
            chew_cyc = 0.0
            if 0.30 <= t < 0.66:
                bt = (t - 0.30) / 0.36
                open_w = smootherstep(bt / 0.42) if bt < 0.42 else 1.0 - smootherstep((bt - 0.42) / 0.58)
            elif 0.66 <= t < 1.24:
                chew_cyc = math.sin(((t - 0.66) / 0.58) * 3.0 * 2.0 * math.pi)
            elif 1.24 <= t < 1.54:
                bt = (t - 1.24) / 0.30
                open_w = (smootherstep(bt / 0.40) if bt < 0.40 else 1.0 - smootherstep((bt - 0.40) / 0.60)) * 0.86

            set_bone_world("Pelvis", loc_world=(0.0, 0.0, -0.018 * gulp_sq))
            set_leg_ik(1.0, 1.0, (0.0, 0.0, 0.0), (0.0, 0.0, 0.0))
            set_bone_world("Spine", rot_world_deg=(6.0 * lean + 3.0 * gulp_sq, 0.0, 0.0))
            set_bone_world("Neck", rot_world_deg=(3.0 * lean - 2.0 * open_w, 0.0, 0.0))
            set_bone_world("Head", rot_world_deg=(-3.5 * open_w + 4.5 * (1.0 - open_w) * lean + 4.5 * gulp_sq, chew_cyc * 3.6, 0.0))
            set_eye_gaze(yaw_deg=0.0, pitch_deg=6.0 * lean)

            if sniff > 0.01:
                set_bone_world("NoseTip", loc_world=(0.0, -0.0028 * sniff, 0.0032 * sniff))
            paw_tuck = 1.0 + 0.18 * open_w
            set_arm_l(-3.0 * lean, 24.0 * lean, 14.0 * lean * paw_tuck, 20.0 * lean, paw_pitch=16.0 * lean, clav_fwd=8.0 * lean)
            set_arm_r(-3.0 * lean, 24.0 * lean, 14.0 * lean * paw_tuck, 20.0 * lean, paw_pitch=16.0 * lean, clav_fwd=8.0 * lean)
            set_cat_ears(10.0 * open_w + 6.0 * lean, 10.0 * open_w + 6.0 * lean, mid_l=4.0 * open_w, mid_r=4.0 * open_w, yaw_l=-10.0 * lean)
            set_cat_tail(math.sin(t * 14.0) * 12.0 * lean, math.sin(t * 14.0 - 0.7) * 15.0 * lean, math.sin(t * 14.0 - 1.3) * 18.0 * lean, hook=0.75 * lean)

            if open_w > 0.02:
                set_jaw_open(open_w * 0.94, pocket="happy")
            else:
                # Cute closed-mouth kitten chew micro-motion on Jaw & soft whisker pads!
                chew_pos = max(0.0, chew_cyc)
                set_bone_world("Jaw", rot_world_deg=(2.2 * chew_pos, 0.0, 0.0))
                set_bone_world("MuzzlePad_L", loc_world=(0.0014 * chew_pos, -0.0020 * chew_pos, 0.0012 * chew_pos))
                set_bone_world("MuzzlePad_R", loc_world=(-0.0014 * chew_pos, -0.0020 * chew_pos, 0.0012 * chew_pos))
            chew_puff = (0.34 + 0.22 * max(0.0, chew_cyc)) * lean * (1.0 - 0.5 * open_w)
            set_sk("mouth_open_laugh", 0.92 * open_w)
            set_sk("cheek_puff", chew_puff)
            set_sk("smile_big", 0.16 * lean * (1.0 - open_w))
        else:
            ju = (t - 1.74) / 0.86
            hop = math.sin(max(0.0, min(1.0, (t - 1.74) / 0.56)) * math.pi) if t <= 2.30 else 0.0
            land = math.sin(max(0.0, min(1.0, (t - 2.26) / 0.26)) * math.pi)
            set_bone_world("Root", loc_world=(0.0, 0.0, 0.074 * hop - 0.012 * land))
            set_leg_ik(0.0, 0.0)
            set_bone_world("Spine", rot_world_deg=(-4.0 * hop + 3.0 * land, 0.0, 0.0))
            set_bone_world("Head", rot_world_deg=(-4.5 * hop, math.sin(ju * math.pi) * 5.0, 0.0))
            set_arm_l(26.0 * hop, 18.0 * hop + 4.0, 20.0 * hop, 12.0 * hop, paw_pitch=16.0 * hop, clav_lift=5.0 * hop)
            set_arm_r(26.0 * hop, 18.0 * hop + 4.0, 20.0 * hop, 12.0 * hop, paw_pitch=16.0 * hop, clav_lift=5.0 * hop)
            set_leg_fk("L", -12.0 * hop, 14.0 * hop, 0.0)
            set_leg_fk("R", -12.0 * hop, 14.0 * hop, 0.0)
            set_cat_ears(14.0 * hop, 14.0 * hop, mid_l=6.0 * hop, mid_r=6.0 * hop)
            set_cat_tail(math.sin(ju * 16.0) * 16.0, math.sin(ju * 16.0 - 0.7) * 20.0, math.sin(ju * 16.0 - 1.3) * 22.0, hook=0.95)
            set_bone_world("EyelidBot_L", rot_world_deg=(-26.0 * hop, 0.0, 0.0))
            set_bone_world("EyelidBot_R", rot_world_deg=(-26.0 * hop, 0.0, 0.0))
            set_cat_smile_face(0.45 * hop + 0.20 * (1.0 - hop))
            set_sk("smile_big", 0.20 * hop + 0.14 * (1.0 - hop))
            set_sk("brow_happy", 0.65 * hop + 0.20 * (1.0 - hop))
            set_sk("cheek_puff", 0.28 * hop)

    record_clip("09_react_feed_chomp", 2.6, anim_feed_chomp)

    # =========================================================================
    # 10: Comfort & Heal — Airplane Ears Unfold -> Stand-Up -> Cat Slow-Blink & '?' Tail (3.20s)
    # =========================================================================
    def anim_comfort_heal(t, u, dur):
        # Grateful cat slow-blink at 2.35-2.75s!
        bl, br = asym_blink(t, [2.50], close_s=0.13, hold_s=0.09, open_s=0.16)
        seated = 1.0 - smootherstep((t - 1.30) / 0.70)
        push_fwd = math.sin(max(0.0, min(1.0, (t - 1.25) / 0.50)) * math.pi)
        eye_lift = smootherstep((t - 0.65) / 0.25)
        head_lift = smootherstep((t - 0.78) / 0.48)
        tear_w = 1.0 - smootherstep((t - 0.90) / 0.60)
        sad_m = 1.0 - smootherstep((t - 0.95) / 0.60)
        joy = smootherstep((t - 1.75) / 0.45) * (1.0 - smootherstep((t - 2.90) / 0.30))
        hop = math.sin(max(0.0, min(1.0, (t - 2.08) / 0.42)) * math.pi) * 0.032

        set_bone_world("Root", loc_world=(0.0, 0.0, -0.052 * seated + hop))
        set_bone_world("Pelvis", rot_world_deg=(7.5 * seated, math.sin(push_fwd * math.pi) * 2.5, 0.0))
        set_leg_ik(0.0, 0.0)
        set_leg_fk("L", -52.0 * seated, -5.0 * seated, -5.0 * seated, splay_z=14.0 * seated, loc=(0.014 * seated, -0.025 * seated, 0.018 * seated))
        set_leg_fk("R", -52.0 * seated, -5.0 * seated, -5.0 * seated, splay_z=14.0 * seated, loc=(-0.014 * seated, -0.025 * seated, 0.018 * seated))

        set_bone_world("Spine", rot_world_deg=(8.5 * seated + 5.5 * push_fwd - 3.0 * joy, 0.0, 0.0))
        set_bone_world("Neck", rot_world_deg=(4.5 * (1.0 - head_lift) - 2.0 * joy, 3.0 * joy, 0.0))
        set_bone_world("Head", rot_world_deg=(6.5 * (1.0 - head_lift) - 4.5 * joy, 6.0 * joy, 0.0))
        set_eye_gaze(yaw_deg=0.0, pitch_deg=11.0 * (1.0 - eye_lift))

        # Airplane ears gradually unfold upright & forward!
        ap = 1.0 - smootherstep((t - 0.65) / 0.75)
        set_cat_ears(
            -25.0 * ap + 11.0 * joy, -25.0 * ap + 11.0 * joy,
            mid_l=-14.0 * ap + 5.0 * joy, mid_r=-14.0 * ap + 5.0 * joy,
            tip_l=-8.0 * ap + 4.0 * joy, tip_r=-8.0 * ap + 4.0 * joy,
            back_l=16.0 * ap, yaw_l=24.0 * ap - 6.0 * joy,
        )
        set_arm_l(
            -7.0 * seated + 14.0 * joy, 24.0 * seated + 16.0 * joy, -4.0 * seated + 14.0 * joy, 22.0 * seated + 12.0 * joy,
            paw_pitch=16.0 * seated + 18.0 * joy, clav_lift=-5.0 * seated + 4.0 * joy, clav_fwd=12.0 * seated + 4.0 * joy,
        )
        set_arm_r(
            -7.0 * seated + 14.0 * joy, 24.0 * seated + 16.0 * joy, -4.0 * seated + 14.0 * joy, 22.0 * seated + 12.0 * joy,
            paw_pitch=16.0 * seated + 18.0 * joy, clav_lift=-5.0 * seated + 4.0 * joy, clav_fwd=12.0 * seated + 4.0 * joy,
        )
        # Tail rises smoothly into affectionate '?' hook!
        set_cat_tail(
            18.0 * seated + math.sin(t * 11.0) * 14.0 * joy,
            22.0 * seated + math.sin(t * 11.0 - 0.7) * 16.0 * joy,
            24.0 * seated + math.sin(t * 11.0 - 1.3) * 18.0 * joy,
            pitch_base=18.0 * seated,
            hook=0.95 * joy,
        )

        ts = max(0.001, tear_w * 1.05)
        set_bone_world("Tear_L", scale=(ts, ts, ts))
        set_bone_world("Tear_R", scale=(ts, ts, ts))
        if sad_m > 0.02:
            set_cat_sad_face(sad_m)
        elif joy > 0.02:
            set_cat_smile_face(joy * 0.45)
        set_blink_lids(bl, br, top_base_l=18.0 * sad_m, top_base_r=18.0 * sad_m, top_roll_l=18.0 * sad_m, top_roll_r=-18.0 * sad_m, bot_base=-16.0 * joy)
        set_sk("brow_sad", sad_m * 0.95)
        set_sk("mouth_frown_sad", sad_m * 0.95)  # fades cleanly to 0 before native :3 smile returns!
        set_sk("smile_big", joy * 0.20 + 0.14 * smootherstep((t - 2.65) / 0.50))
        set_sk("brow_happy", joy * 0.55)
        set_sk("cheek_puff", joy * 0.24)

    record_clip("10_react_comfort_heal", 3.2, anim_comfort_heal)

    # =========================================================================
    # 11: Kawaii Cat Paw-Beckon Greeting (2.20s; Hero Still Lock at t=1.10s!)
    # Maneki-neko bent elbow + softly drooped nodding paw + upright '?' tail +
    # sweet plump native ':3' cat smile (ZERO pasted dark mouth sticker!) + slow-blink!
    # =========================================================================
    def anim_wave(t, u, dur):
        # Affectionate cat mini slow-blink at 1.55-1.92s (keeps t=1.10s hero still wide & bright!)
        bl, br = asym_blink(t, [1.70], close_s=0.13, hold_s=0.09, open_s=0.15)
        antic = math.sin(max(0.0, min(1.0, t / 0.22)) * math.pi)
        we = smootherstep((t - 0.16) / 0.32) * (1.0 - smootherstep((t - 1.66) / 0.48))
        we_fore = smootherstep((t - 0.26) / 0.30) * (1.0 - smootherstep((t - 1.72) / 0.42))

        # 2.5 adorable kitten beckoning wrist nods; calibrated so t=1.10s shows open cute toe-beans curve!
        b_phase = (t - 0.38) * 2.2 * 2.0 * math.pi
        beckon_nod = 0.5 + 0.5 * math.sin(b_phase - 0.9)
        paw_pitch = (14.0 + 30.0 * beckon_nod) * we_fore
        paw_sway = math.sin(b_phase - 1.4) * 8.0 * we_fore

        set_bone_world("Root", loc_world=(0.0, 0.0, 0.0))
        set_bone_world("Pelvis", loc_world=(0.014 * we, 0.0, -0.010 * antic + 0.008 * we), rot_world_deg=(0.0, 3.0 * we, 0.0))
        set_leg_ik(1.0, 1.0, (0.0, 0.0, 0.0), (0.0, 0.0, 0.0))
        set_bone_world("Spine", rot_world_deg=(-2.0 * we, 2.0 * we, 0.0))
        set_bone_world("Neck", rot_world_deg=(-1.5 * we, 4.0 * we, -1.5 * we))
        set_bone_world("Head", rot_world_deg=(-3.0 * we, 7.0 * we, -4.0 * we))

        # Cozy kitten paw-beckon arm (Arm_R, viewer's left): bent near cheek/chest, softly drooped nodding wrist!
        set_arm_r(
            -3.0 * antic + (26.0 + math.sin(b_phase) * 3.5) * we,
            28.0 * we,
            (34.0 + math.sin(b_phase - 0.8) * 5.5) * we_fore,
            18.0 * we_fore,
            paw_lift=paw_sway,
            paw_fwd=4.0 * we_fore,
            fore_pitch=-10.0 * we_fore,
            paw_pitch=paw_pitch,
            clav_lift=-3.0 * antic + 7.0 * we,
            clav_fwd=6.0 * we,
        )
        set_arm_l(-5.0, 10.0 + math.sin(b_phase) * 2.0 * we, -2.0, 10.0, paw_pitch=12.0)

        eb = math.sin(b_phase - 0.8) * 3.5 * we
        set_cat_ears(
            10.0 * we + eb, 10.0 * we - eb,
            mid_l=4.5 * we + eb * 0.5, mid_r=4.5 * we - eb * 0.5,
            tip_l=3.5 * we, tip_r=3.5 * we,
            yaw_l=-6.0 * we, yaw_r=-6.0 * we,
        )
        # Signature upright '?' question-mark cat greeting tail with playful tip quiver!
        set_cat_tail(
            math.sin(t * 9.0) * 10.0 * we,
            math.sin(t * 9.0 - 0.7) * 14.0 * we,
            math.sin(t * 9.0 - 1.3) * 18.0 * we,
            hook=0.95 * we + 0.35 * (1.0 - we),
        )
        set_blink_lids(bl, br, bot_base=-10.0 * we - 4.0 * (1.0 - we))

        # Sweet plump native ':3' cat smile at t=1.10s (uMouthHide=0 — ZERO pasted dark chin patch, ZERO Cheshire stretch!)
        set_cat_smile_face(0.42 * we + 0.20 * (1.0 - we))
        set_sk("smile_big", 0.20 * we + 0.14 * (1.0 - we))
        set_sk("brow_happy", 0.46 * we + 0.22 * (1.0 - we))
        set_sk("cheek_puff", 0.22 * we + 0.12 * (1.0 - we))

    record_clip("11_react_wave", 2.2, anim_wave)
    reset_pose()


def enforce_glb_quaternion_continuity(glb_path: Path) -> tuple[int, float]:
    """Post-process exported GLB rotation tracks in-place so adjacent quaternions stay hemisphere-compatible."""
    raw = bytearray(glb_path.read_bytes())
    magic, version, total_len = struct.unpack_from("<4sII", raw, 0)
    assert magic == b"glTF" and version == 2
    json_len, json_type = struct.unpack_from("<I4s", raw, 12)
    assert json_type == b"JSON"
    gltf = json.loads(raw[20 : 20 + json_len].decode("utf-8"))
    bin_hdr = 20 + json_len
    bin_len, bin_type = struct.unpack_from("<I4s", raw, bin_hdr)
    assert bin_type == b"BIN\x00"
    bin_start = bin_hdr + 8

    fixed = 0
    min_dot = 1.0
    visited_accessors = set()
    for anim in gltf.get("animations", []):
        samplers = anim.get("samplers", [])
        for ch in anim.get("channels", []):
            if ch.get("target", {}).get("path") != "rotation":
                continue
            acc_idx = samplers[ch["sampler"]]["output"]
            if acc_idx in visited_accessors:
                continue
            visited_accessors.add(acc_idx)
            acc = gltf["accessors"][acc_idx]
            if acc["componentType"] != 5126 or acc["type"] != "VEC4":
                continue
            bv = gltf["bufferViews"][acc["bufferView"]]
            off = bin_start + bv.get("byteOffset", 0) + acc.get("byteOffset", 0)
            count = acc["count"]
            if count < 2:
                continue
            arr = np.frombuffer(raw, dtype=np.float32, count=count * 4, offset=off).reshape(count, 4).copy()
            changed = False
            for i in range(1, count):
                if float(np.dot(arr[i], arr[i - 1])) < 0.0:
                    arr[i] = -arr[i]
                    fixed += 1
                    changed = True
            dots = (arr[1:] * arr[:-1]).sum(axis=1)
            min_dot = min(min_dot, float(dots.min()))
            if changed:
                raw[off : off + arr.nbytes] = arr.tobytes()

    if fixed > 0:
        glb_path.write_bytes(bytes(raw))
    return fixed, min_dot


def main():
    print(f"Loading latest round high-poly sculpt (READ-ONLY): {SOURCE}", flush=True)
    bpy.ops.wm.open_mainfile(filepath=str(SOURCE))
    sc = bpy.context.scene
    sc.frame_set(1)

    body = bpy.data.objects["RoundMonster"]
    eye_l_obj = bpy.data.objects["Eye.L"]
    eye_r_obj = bpy.data.objects["Eye.R"]
    old_rig = bpy.data.objects["RoundRig"]
    old_rig.data.pose_position = "REST"

    keep = {body, eye_l_obj, eye_r_obj}
    for obj in list(bpy.data.objects):
        if obj not in keep:
            bpy.data.objects.remove(obj, do_unlink=True)

    for obj in (body, eye_l_obj, eye_r_obj):
        mw = obj.matrix_world.copy()
        obj.parent = None
        obj.matrix_world = mw
        obj.modifiers.clear()

    # High-res horn BVH BEFORE decimation for exact 0-fur horn exclusion
    p_hi = mesh_coords(body.data) * 1000.0
    horn_mask, _, _ = trims(p_hi)
    tris_hi = np.empty((len(body.data.polygons), 3), dtype=np.int32)
    body.data.loops.foreach_get("vertex_index", tris_hi.ravel())
    horn_tris = tris_hi[np.any(horn_mask[tris_hi] > 0.001, axis=1)]
    horn_bvh = BVHTree.FromPolygons(p_hi.tolist(), horn_tris.tolist(), all_triangles=True)
    del p_hi, horn_mask, tris_hi, horn_tris

    eye_l_pos = eye_l_obj.location.copy()
    eye_r_pos = eye_r_obj.location.copy()
    eye_l_rot = eye_l_obj.rotation_euler.copy()
    eye_r_rot = eye_r_obj.rotation_euler.copy()
    bpy.data.objects.remove(eye_l_obj, do_unlink=True)
    bpy.data.objects.remove(eye_r_obj, do_unlink=True)

    decimate(body, TARGET_BODY_TRIS)
    body.name = "MonsterBody"
    body.data.name = "MonsterBody"
    while len(body.data.uv_layers) > 0:
        body.data.uv_layers.remove(body.data.uv_layers[0])
    print(f"Decimated MonsterBody: {len(body.data.vertices)} verts, {len(body.data.polygons)} polys", flush=True)

    mat_eye = make_eye_material()
    eye_l_obj = build_clean_eye("MonsterEye_L", "Eye_L", eye_l_pos, eye_l_rot, mat_eye)
    eye_r_obj = build_clean_eye("MonsterEye_R", "Eye_R", eye_r_pos, eye_r_rot, mat_eye)

    # Fur fields + 48-sample dual-radius AO + dynamic plush mouth attributes (_mouth_clean & _mouth_emote)
    length_norm, lift, rough, tangent_gltf = compute_round_fur_fields(body, horn_bvh, eye_l_pos, eye_r_pos)
    ao = compute_baked_ao(body, [eye_l_obj, eye_r_obj], samples=48, max_dist=0.24)
    mouth_clean, mouth_emote = compute_mouth_attributes(body)

    mesh = body.data
    for attr_name in ("_fur_data", "_fur_flow", "_mouth_clean", "_mouth_emote"):
        if attr_name in mesh.attributes:
            mesh.attributes.remove(mesh.attributes[attr_name])
    fur_data = np.column_stack((length_norm, ao, lift, rough)).astype(np.float32)
    mesh.attributes.new(name="_fur_data", type="FLOAT_COLOR", domain="POINT").data.foreach_set("color", fur_data.ravel())
    mesh.attributes.new(name="_fur_flow", type="FLOAT_VECTOR", domain="POINT").data.foreach_set("vector", tangent_gltf.ravel())
    mesh.attributes.new(name="_mouth_clean", type="FLOAT_COLOR", domain="POINT").data.foreach_set("color", mouth_clean.ravel())
    mesh.attributes.new(name="_mouth_emote", type="FLOAT_COLOR", domain="POINT").data.foreach_set("color", mouth_emote.ravel())

    # Precision 54-joint cat deform weights (Tripo neural core/limbs + Neck/Clavicle/3-seg Ears/Tail + 14 Face bones)
    tripo_pivots = build_cat_hybrid_weights(body)

    p_body = mesh_coords(mesh)
    mouth_mask = (np.abs(p_body[:, 0]) < 0.018) & (np.abs(p_body[:, 2] - 0.564) < 0.010) & (p_body[:, 1] < -0.15)
    mouth_y = float(np.median(p_body[mouth_mask, 1])) if np.any(mouth_mask) else -0.205
    mouth_pos = Vector((0.0, mouth_y, 0.564))

    arm = build_cat_rig(eye_l_pos, eye_r_pos, mouth_pos, tripo_pivots=tripo_pivots)
    for ob in (body, eye_l_obj, eye_r_obj):
        ob.parent = arm
        ob.modifiers.new("Armature", "ARMATURE").object = arm

    expr_objs = build_expression_meshes(arm, eye_l_pos, eye_r_pos, eye_l_rot, eye_r_rot, mouth_pos)

    body.shape_key_add(name="Basis", from_mix=False)
    deltas = compute_cat_shape_keys(body, p_body, mouth_emote)
    fit_expression_meshes_to_surface(body, p_body, deltas)
    for sk_name, delta in deltas.items():
        kb = body.shape_key_add(name=sk_name, from_mix=False)
        kb.data.foreach_set("co", (p_body + delta).ravel())

    bake_cat_animations(arm, body)

    # 1. Save full editable master Blender Cat Rig (.blend with IK, EyeTarget, Bezier F-Curves)
    OUT_BLEND.parent.mkdir(parents=True, exist_ok=True)
    bpy.context.preferences.filepaths.save_version = 0
    bpy.ops.wm.save_as_mainfile(filepath=str(OUT_BLEND), compress=True)
    print(f"Saved editable master Cat Rig: {OUT_BLEND} ({OUT_BLEND.stat().st_size / 1024 / 1024:.2f} MB)", flush=True)

    # 2. Export clean runtime WebGL GLB (only deform bones, 4 influences/vert, 30fps sampled)
    bpy.ops.object.select_all(action="DESELECT")
    for ob in [arm, body, eye_l_obj, eye_r_obj, *expr_objs]:
        ob.select_set(True)
    bpy.context.view_layer.objects.active = arm
    bpy.context.view_layer.update()

    OUT_GLB.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.export_scene.gltf(
        filepath=str(OUT_GLB),
        export_format="GLB",
        use_selection=True,
        export_skins=True,
        export_def_bones=True,
        export_all_influences=False,
        export_normals=True,
        export_texcoords=True,
        export_vertex_color="MATERIAL",
        export_all_vertex_colors=False,
        export_attributes=True,
        export_morph=True,
        export_morph_normal=True,
        export_animations=True,
        export_animation_mode="NLA_TRACKS",
        export_bake_animation=True,
        export_force_sampling=True,
        export_optimize_animation_size=True,
    )
    fixed_flips, min_q_dot = enforce_glb_quaternion_continuity(OUT_GLB)
    assert min_q_dot > 0.0, f"Antipodal quaternion flip remained! min_dot={min_q_dot}"
    print(
        f"Exported {OUT_GLB} ({OUT_GLB.stat().st_size / 1024 / 1024:.2f} MB) | "
        f"Quaternion continuity pass fixed {fixed_flips} flips (min adj dot={min_q_dot:.5f})",
        flush=True,
    )


if __name__ == "__main__":
    main()
