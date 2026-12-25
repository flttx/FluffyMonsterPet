#!/usr/bin/env python3
"""
Master Blender 5.2 Character Production Pipeline (v8 — Zero-Stretch Rig + Reference-Aligned 4 Actions)
Built on our Tripo image_to_model hero sculpt (`monster_hero_ref3d.glb`):
  - Laplacian-smoothed anatomical skinning with exact diagonal armpit boundary & strict rear-tail isolation
    (ZERO armpit/tail deformation stretching when waving or sitting!).
  - Exact nearest-anchor KDTree weight transfer from MonsterBody -> all 36 silky plush shells (100% locked!).
  - Pure 36-shell FURRY sculpted sad `/ \\` eyebrows (removed fake floating smooth pill brows!),
    joyful open-laugh mouth (`MonsterHappyMouth`), clear sad downturned frown (`MonsterSadMouth`),
    and crystal-clear refractive glassy teardrops (`Mat_TearDrop`).
  - Reference-matched poses for all 4 hero actions + seamless curved warm cream studio cyclorama!
"""
from __future__ import annotations

import math
from pathlib import Path

import bmesh
import bpy
import numpy as np
from mathutils import Euler, Matrix, Vector
from mathutils.kdtree import KDTree

ROOT_DIR = Path("/Users/jupiter-mac/.gemini/antigravity/scratch/FluffyMonsterPet")
TRIPO_GLB = ROOT_DIR / "assets/tripo/monster_hero_ref3d.glb"
OUT_DIR = ROOT_DIR / "assets/blender"
EXPORT_DIR = ROOT_DIR / "assets/android_export"
RENDER_DIR = ROOT_DIR / "assets/renders"
for d in (OUT_DIR, EXPORT_DIR, RENDER_DIR):
    d.mkdir(parents=True, exist_ok=True)

# Torso-centered millimeter-accurate landmarks for monster_hero_ref3d.glb (cy shift = -0.13)
CY_SHIFT = -0.13
EYE_L = Vector((0.091, -0.334 - CY_SHIFT + 0.010, 0.642))   # (0.091, -0.194, 0.642)
EYE_R = Vector((-0.084, -0.331 - CY_SHIFT + 0.010, 0.644))  # (-0.084, -0.191, 0.644)
EYE_RADIUS = 0.0475
NOSE_POS = Vector((0.006, -0.406 - CY_SHIFT, 0.600))        # (0.006, -0.276, 0.600)
MOUTH_POS = Vector((0.006, -0.398 - CY_SHIFT, 0.548))       # (0.006, -0.268, 0.548)
CHEEK_L = Vector((0.178, -0.310 - CY_SHIFT, 0.592))         # (0.178, -0.180, 0.592)
CHEEK_R = Vector((-0.168, -0.300 - CY_SHIFT, 0.592))        # (-0.168, -0.170, 0.592)

FPS = 60


def smoothstep(edge0: float, edge1: float, x: np.ndarray | float):
    t = np.clip((x - edge0) / (edge1 - edge0 + 1e-8), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def ease_in_out(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return t * t * (3.0 - 2.0 * t)


def enhance_albedo_for_plush(img: bpy.types.Image) -> None:
    """Keep ref_plush_target's luminous fresh pastel mint + warm butter-cream + coral-pink cheek vibrancy."""
    w, h = img.size
    arr = np.array(img.pixels[:], dtype=np.float32).reshape(h, w, 4)
    rgb = arr[..., :3]
    lum = 0.299 * rgb[..., 0] + 0.587 * rgb[..., 1] + 0.114 * rgb[..., 2]
    sat = lum[..., None] + (rgb - lum[..., None]) * 1.14
    arr[..., :3] = np.clip(sat * 1.03 + 0.008, 0.0, 1.0)
    img.pixels.foreach_set(arr.ravel())


def generate_pixar_eye_texture(path: Path, size: int = 512) -> bpy.types.Image:
    """Reference-matched huge soulful glossy eyes: glowing warm amber-gold iris ring + deep jet pupil + dual catchlights."""
    y, x = np.mgrid[0:size, 0:size].astype(np.float32)
    u = x / (size - 1)
    v = y / (size - 1)
    dx = (u - 0.5) * 2.0
    dy = (v - 0.5) * 2.0
    r = np.sqrt(dx * dx + dy * dy)
    ang = np.arctan2(dy, dx)

    rgba = np.ones((size, size, 4), dtype=np.float32)
    # Soft warm sclera with gentle edge AO
    edge_ao = 1.0 - 0.28 * smoothstep(0.76, 1.05, r)
    rgba[..., :3] = np.array([0.93, 0.91, 0.88], dtype=np.float32) * edge_ao[..., None]

    # Huge iris (0.93) matching ref_plush_target.png & ref_04_sad_tears.png (virtually zero stark white ring!)
    iris_mask = 1.0 - smoothstep(0.87, 0.94, r)
    limbal_ring = smoothstep(0.78, 0.92, r) * iris_mask
    fibers = 0.5 + 0.5 * np.sin(ang * 44.0 + r * 14.0) * 0.5 + 0.5 * np.cos(ang * 72.0) * 0.5
    lower_glow = np.clip((-dy + 0.42) * 1.15, 0.0, 1.0) * (1.0 - smoothstep(0.76, 0.90, r))

    iris_col = np.zeros((size, size, 3), dtype=np.float32)
    iris_col[..., 0] = 0.18 + 0.62 * lower_glow + 0.07 * fibers
    iris_col[..., 1] = 0.09 + 0.35 * lower_glow + 0.035 * fibers
    iris_col[..., 2] = 0.03 + 0.04 * lower_glow + 0.015 * fibers
    iris_col *= (1.0 - 0.80 * limbal_ring)[..., None]

    pupil_mask = 1.0 - smoothstep(0.64, 0.71, r)
    iris_col = iris_col * (1.0 - pupil_mask)[..., None] + np.array([0.008, 0.008, 0.012]) * pupil_mask[..., None]

    # Crisp Pixar studio catchlights (big round upper-left softbox + small sparkling lower-right dot)
    c1 = np.exp(-(((dx + 0.28) ** 2 + (dy - 0.28) ** 2) / (0.16 ** 2)))
    c2 = np.exp(-(((dx - 0.26) ** 2 + (dy + 0.24) ** 2) / (0.068 ** 2))) * 0.72
    catch = np.clip(c1 + c2, 0.0, 1.0) * iris_mask

    rgba[..., :3] = rgba[..., :3] * (1.0 - iris_mask)[..., None] + iris_col * iris_mask[..., None]
    rgba[..., :3] = np.clip(rgba[..., :3] + catch[..., None] * 0.96, 0.0, 1.0)
    rgba[..., 3] = 1.0

    img = bpy.data.images.new("PixarEyeColor", width=size, height=size, alpha=True)
    img.pixels.foreach_set(rgba.ravel())
    img.filepath_raw = str(path)
    img.file_format = 'PNG'
    img.save()
    img.pack()
    return img


def compute_fur_masks(coords: np.ndarray, normals: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """
    Reference-matched silky fur length mask for monster_hero_ref3d.glb:
      - Zero ONLY on eyeballs, pink heart nose, tiny smile groove, ribbed cream horns,
        smooth warm-taupe inner koala ears, and cute sculpted paw toes!
      - Soft fine velvet hugs snugly around the eyes, cheeks, and chin (ZERO plastic face!).
      - Lush silky medium-long fur on warm cream belly, chubby arms & legs!
      - Extra wispy backlit fluff on crown tuft & round koala ear outer rims!
    """
    x, y, z = coords[:, 0], coords[:, 1], coords[:, 2]
    ny = normals[:, 1]
    fur = np.ones(len(coords), dtype=np.float32)

    # Tight eyeball cutout so plush hugs right around the golden-amber eyes
    d_el = np.linalg.norm(coords - np.array(EYE_L), axis=1)
    d_er = np.linalg.norm(coords - np.array(EYE_R), axis=1)
    fur *= smoothstep(0.049, 0.068, d_el)
    fur *= smoothstep(0.049, 0.068, d_er)

    # Clean pink heart nose
    d_nose = np.linalg.norm(coords - np.array(NOSE_POS), axis=1)
    fur *= smoothstep(0.028, 0.044, d_nose)

    # Tight smile curve keep-clear so :3 smile stays crisp inside soft plush muzzle
    d_mouth = np.sqrt(((x - 0.006) / 0.074) ** 2 + ((y + 0.268) / 0.045) ** 2 + ((z - 0.550) / 0.018) ** 2)
    fur *= (0.16 + 0.84 * smoothstep(0.68, 1.15, d_mouth))

    # Fine soft silky face pile (0.44 around central face -> 1.0 on cheeks/forehead!)
    d_face = np.sqrt((x / 0.165) ** 2 + ((y + 0.24) / 0.13) ** 2 + ((z - 0.61) / 0.13) ** 2)
    fur *= (0.44 + 0.56 * smoothstep(0.45, 1.15, d_face))

    # Strict clean ribbed cream horns (left & right top head)
    horn_l = np.sqrt(((x - 0.168) / 0.088) ** 2 + ((y - 0.005) / 0.095) ** 2 + ((z - 0.885) / 0.115) ** 2)
    horn_r = np.sqrt(((x + 0.167) / 0.088) ** 2 + ((y + 0.004) / 0.095) ** 2 + ((z - 0.880) / 0.115) ** 2)
    fur *= smoothstep(0.76, 1.06, horn_l)
    fur *= smoothstep(0.76, 1.06, horn_r)

    # Clean warm-taupe recessed suede inner koala ears (front-facing cavity only, keeping outer ear rim super fluffy!)
    d_in_ear_l = np.sqrt(((x - 0.335) / 0.092) ** 2 + ((z - 0.725) / 0.095) ** 2)
    d_in_ear_r = np.sqrt(((x + 0.335) / 0.092) ** 2 + ((z - 0.710) / 0.095) ** 2)
    in_ear = (1.0 - smoothstep(0.65, 1.00, np.minimum(d_in_ear_l, d_in_ear_r))) * smoothstep(-0.12, -0.52, ny) * (1.0 - smoothstep(0.05, 0.14, y))
    fur *= (1.0 - 0.99 * in_ear)

    # Clean sculpted 3-toed foot pads & hand paw tips
    foot_toes = (1.0 - smoothstep(0.032, 0.068, z)) * smoothstep(-0.04, -0.14, y)
    paw_tips = (1.0 - smoothstep(0.18, 0.24, z)) * smoothstep(0.14, 0.18, z) * smoothstep(0.24, 0.31, np.abs(x))
    fur *= (1.0 - 0.95 * np.clip(foot_toes + paw_tips, 0.0, 1.0))

    # Lush silky medium-long fur on warm cream belly (0.80)
    d_belly = np.sqrt((x / 0.175) ** 2 + ((y + 0.18) / 0.14) ** 2 + ((z - 0.29) / 0.17) ** 2)
    fur *= (0.80 + 0.20 * smoothstep(0.55, 1.15, d_belly))

    # Extra-fluffy wispy crown tuft & koala ear rim halo!
    crown = np.exp(-((x / 0.095) ** 2 + ((z - 0.92) / 0.10) ** 2))
    ear_rim = smoothstep(0.24, 0.40, np.abs(x)) * smoothstep(0.54, 0.64, z) * (1.0 - smoothstep(0.84, 0.90, z)) * (1.0 - in_ear)
    fur *= (1.0 + 0.42 * crown + 0.20 * ear_rim)

    # Cheek blush mask
    d_cl = np.linalg.norm(coords - np.array(CHEEK_L), axis=1)
    d_cr = np.linalg.norm(coords - np.array(CHEEK_R), axis=1)
    blush = np.clip(np.exp(-(d_cl / 0.082) ** 2) + np.exp(-(d_cr / 0.082) ** 2), 0.0, 1.0)
    return np.clip(fur, 0.0, 1.45).astype(np.float32), blush.astype(np.float32)


def compute_comb_direction(p: np.ndarray, n: np.ndarray) -> np.ndarray:
    """Exact ref_plush_target.png combing flow."""
    if p[2] > 0.77 and abs(p[0]) < 0.13:
        d = np.array([p[0] * 1.1, 0.22, 0.96], dtype=np.float32)
    elif p[2] > 0.53 and abs(p[0]) > 0.23:
        # Radial fluffy fringe around round koala ears!
        ec = np.array([0.335 if p[0] > 0 else -0.335, 0.04, 0.72], dtype=np.float32)
        rad = p - ec
        rl = float(np.linalg.norm(rad))
        d = (rad / max(rl, 1e-4)) * 0.85 + np.array([0.0, 0.12, -0.25], dtype=np.float32)
    elif p[2] > 0.47 and p[1] < -0.04:
        radial = p - np.array(NOSE_POS, dtype=np.float32)
        rl = float(np.linalg.norm(radial))
        radial = radial / max(rl, 1e-4)
        up_bias = 0.36 if p[2] > 0.64 else -0.32
        d = radial * 0.82 + np.array([0.0, 0.0, up_bias], dtype=np.float32)
    else:
        v_drape = -p[0] * 0.40 if (p[1] < -0.06 and abs(p[0]) < 0.18 and 0.12 < p[2] < 0.46) else math.sin(p[0] * 10.0 + p[2] * 7.0) * 0.10
        d = np.array([v_drape, 0.06, -1.0], dtype=np.float32)

    d = d - float(np.dot(d, n)) * n
    dl = float(np.linalg.norm(d))
    if dl < 1e-5:
        d = np.array([0.0, 0.0, -1.0], dtype=np.float32)
        d = d - float(np.dot(d, n)) * n
        dl = float(np.linalg.norm(d))
    return (d / max(dl, 1e-5)).astype(np.float32)


def smooth_vertex_normals(mesh: bpy.types.Mesh, passes: int = 5) -> np.ndarray:
    v_no = np.array([[v.normal.x, v.normal.y, v.normal.z] for v in mesh.vertices], dtype=np.float32)
    adj = [[] for _ in range(len(v_no))]
    for e in mesh.edges:
        a, b = e.vertices[0], e.vertices[1]
        adj[a].append(b)
        adj[b].append(a)
    sn = v_no.copy()
    for _ in range(passes):
        nxt = sn.copy()
        for vi, nbs in enumerate(adj):
            if nbs:
                avg = sn[vi] + sn[nbs].mean(axis=0)
                l = float(np.linalg.norm(avg))
                if l > 1e-6:
                    nxt[vi] = avg / l
        sn = nxt
    return sn


def compute_skinning_weights_array(coords: np.ndarray, mesh: bpy.types.Mesh | None = None, smooth_passes: int = 6) -> tuple[list[str], np.ndarray]:
    """
    Zero-stretch anatomical skinning measured directly on monster_hero_ref3d.glb:
      - Strict rear-tail isolation (`y < 0.085` for arms/legs; tail strictly `y > 0.095`) -> ZERO tail fin stretching!
      - Exact diagonal armpit crease `x_armpit(z) = 0.258 - 0.365 * max(0, z - 0.21)` -> leaves torso/hip intact!
      - Mesh-topology Laplacian weight smoothing across edges -> C2-smooth zero-crease joint deformation!
    """
    x, y, z = coords[:, 0], coords[:, 1], coords[:, 2]
    n = len(coords)
    active_bones = [
        "Pelvis", "Spine", "Chest", "Head",
        "Ear_L_1", "Ear_L_2", "Ear_R_1", "Ear_R_2",
        "Arm_L_1", "Arm_L_2", "Arm_R_1", "Arm_R_2",
        "Leg_L", "Leg_R", "Tail",
    ]
    w = {bn: np.zeros(n, dtype=np.float32) for bn in active_bones}
    head_t = smoothstep(0.455, 0.525, z)

    # Round koala ears: |x| > 0.225, z in [0.52, 0.88] (strictly outside horns!)
    ear_z = smoothstep(0.515, 0.565, z) * (1.0 - smoothstep(0.845, 0.895, z))
    ear_l_mask = smoothstep(0.222, 0.270, x) * ear_z
    ear_l_tip = smoothstep(0.328, 0.398, x) * ear_l_mask
    ear_r_mask = smoothstep(0.222, 0.270, -x) * ear_z
    ear_r_tip = smoothstep(0.328, 0.398, -x) * ear_r_mask

    # Strict rear-tail exclusion: arms live in y in [-0.155, +0.075]; tail starts at y >= +0.102!
    not_tail = 1.0 - smoothstep(0.068, 0.098, y)

    # Diagonal armpit boundary following the exact anatomical torso-arm crease
    x_armpit = 0.258 - 0.365 * np.maximum(0.0, z - 0.21)
    arm_z_band = smoothstep(0.155, 0.210, z) * (1.0 - smoothstep(0.432, 0.478, z)) * not_tail
    arm_l_mask = smoothstep(x_armpit - 0.018, x_armpit + 0.032, x) * arm_z_band
    arm_r_mask = smoothstep(x_armpit - 0.018, x_armpit + 0.032, -x) * arm_z_band

    # Clean elbow split below z = 0.315 (distal forearm/paw bends freely without pulling armpit!)
    elbow_t = smoothstep(0.330, 0.268, z)
    arm_l_fore = arm_l_mask * elbow_t
    arm_r_fore = arm_r_mask * elbow_t

    # Plump legs cleanly separated below z = 0.175 (for walking + cute sitting-forward sad pose!)
    leg_z = (1.0 - smoothstep(0.135, 0.195, z)) * not_tail
    leg_l_mask = smoothstep(0.005, 0.048, x) * leg_z
    leg_r_mask = smoothstep(0.005, 0.048, -x) * leg_z

    # Fluffy rear tail strictly behind y >= 0.098
    tail_mask = smoothstep(0.098, 0.165, y) * (1.0 - smoothstep(0.27, 0.35, z))

    w["Ear_L_2"] = ear_l_tip
    w["Ear_L_1"] = np.clip(ear_l_mask - ear_l_tip, 0.0, 1.0)
    w["Ear_R_2"] = ear_r_tip
    w["Ear_R_1"] = np.clip(ear_r_mask - ear_r_tip, 0.0, 1.0)
    w["Arm_L_2"] = arm_l_fore
    w["Arm_L_1"] = np.clip(arm_l_mask - arm_l_fore, 0.0, 1.0)
    w["Arm_R_2"] = arm_r_fore
    w["Arm_R_1"] = np.clip(arm_r_mask - arm_r_fore, 0.0, 1.0)
    w["Leg_L"] = leg_l_mask
    w["Leg_R"] = leg_r_mask
    w["Tail"] = tail_mask

    limb_sum = ear_l_mask + ear_r_mask + arm_l_mask + arm_r_mask + leg_l_mask + leg_r_mask + tail_mask
    core = np.clip(1.0 - limb_sum, 0.0, 1.0)
    w["Head"] = core * head_t
    torso = core * (1.0 - head_t)
    chest_t = smoothstep(0.32, 0.44, z)
    pelvis_t = 1.0 - smoothstep(0.18, 0.30, z)
    spine_t = np.clip(1.0 - chest_t - pelvis_t, 0.0, 1.0)
    w["Chest"] = torso * chest_t
    w["Spine"] = torso * spine_t
    w["Pelvis"] = torso * pelvis_t

    mat = np.stack([w[b] for b in active_bones], axis=1)
    row_s = mat.sum(axis=1, keepdims=True)
    mat = np.where(row_s > 1e-5, mat / np.maximum(row_s, 1e-5), 0.0)
    mat[row_s[:, 0] <= 1e-5, 0] = 1.0

    # Mesh-topology Laplacian weight smoothing (prevents any abrupt crease or stretched polygon!)
    if mesh is not None and smooth_passes > 0:
        adj = [[] for _ in range(n)]
        for e in mesh.edges:
            a, b = e.vertices[0], e.vertices[1]
            adj[a].append(b)
            adj[b].append(a)
        idx_tail = active_bones.index("Tail")
        idx_arms = [active_bones.index(b) for b in ("Arm_L_1", "Arm_L_2", "Arm_R_1", "Arm_R_2")]
        for _ in range(smooth_passes):
            nxt = mat.copy()
            for vi, nbs in enumerate(adj):
                if nbs:
                    nxt[vi] = 0.55 * mat[vi] + 0.45 * mat[nbs].mean(axis=0)
            # Hard-enforce zero arm weight on rear tail vertices after every smoothing pass!
            tail_verts = (y > 0.095)
            nxt[np.ix_(tail_verts, idx_arms)] = 0.0
            # Hard-enforce zero tail weight on front arm vertices!
            nxt[y < 0.065, idx_tail] = 0.0
            rs = nxt.sum(axis=1, keepdims=True)
            mat = np.where(rs > 1e-5, nxt / np.maximum(rs, 1e-5), mat)

    return active_bones, mat


def apply_weight_matrix_to_object(obj, bone_names, active_bones, mat):
    for bn in bone_names:
        if bn not in obj.vertex_groups:
            obj.vertex_groups.new(name=bn)
    vg_map = {b: obj.vertex_groups[b] for b in active_bones}
    top4_idx = np.argpartition(-mat, 4, axis=1)[:, :4]
    for vi in range(len(mat)):
        idxs = top4_idx[vi]
        vals = mat[vi, idxs]
        s = float(vals.sum())
        if s <= 1e-6:
            vg_map["Pelvis"].add([vi], 1.0, 'REPLACE')
            continue
        for bi, val in zip(idxs, vals):
            if val > 0.005:
                vg_map[active_bones[bi]].add([vi], float(val / s), 'REPLACE')


def transfer_weights_via_kdtree(src_coords: np.ndarray, src_mat: np.ndarray, dst_anchors: np.ndarray) -> np.ndarray:
    """Lock every fur shell vertex to its exact underlying MonsterBody smoothed skinning weights!"""
    kd = KDTree(len(src_coords))
    for i, co in enumerate(src_coords):
        kd.insert(Vector((float(co[0]), float(co[1]), float(co[2]))), i)
    kd.balance()
    out = np.zeros((len(dst_anchors), src_mat.shape[1]), dtype=np.float32)
    for i, co in enumerate(dst_anchors):
        _, idx, _ = kd.find(Vector((float(co[0]), float(co[1]), float(co[2]))))
        out[i] = src_mat[idx]
    return out


def compute_shape_key_deltas(sample_coords: np.ndarray) -> dict[str, np.ndarray]:
    x, y, z = sample_coords[:, 0], sample_coords[:, 1], sample_coords[:, 2]
    front_mask = smoothstep(-0.14, -0.22, y)
    corner_l = np.exp(-(((x - 0.062) / 0.044) ** 2 + ((z - 0.552) / 0.035) ** 2)) * front_mask
    corner_r = np.exp(-(((x + 0.052) / 0.044) ** 2 + ((z - 0.552) / 0.035) ** 2)) * front_mask
    lower_mouth = np.exp(-(((x - 0.006) / 0.058) ** 2 + ((z - 0.535) / 0.026) ** 2)) * front_mask
    mid_mouth = np.exp(-(((x - 0.006) / 0.046) ** 2 + ((z - 0.550) / 0.024) ** 2)) * front_mask

    deltas = {}
    d = np.zeros_like(sample_coords)
    cheek_lift = (
        np.exp(-(((x - 0.16) / 0.080) ** 2 + ((z - 0.585) / 0.052) ** 2))
        + np.exp(-(((x + 0.15) / 0.080) ** 2 + ((z - 0.585) / 0.052) ** 2))
    ) * front_mask
    d[:, 0] += (corner_l * 0.015 - corner_r * 0.015)
    d[:, 1] -= cheek_lift * 0.010
    d[:, 2] += (corner_l + corner_r) * 0.022 + cheek_lift * 0.014
    deltas["smile_big"] = d

    d = np.zeros_like(sample_coords)
    d[:, 2] -= lower_mouth * 0.030
    d[:, 1] += lower_mouth * 0.018
    deltas["mouth_open_laugh"] = d

    # Strong unmistakable sad downturned frown matching ref_04_sad_tears.png!
    d = np.zeros_like(sample_coords)
    d[:, 2] -= (corner_l + corner_r) * 0.038
    d[:, 2] += mid_mouth * 0.024
    d[:, 1] -= mid_mouth * 0.016
    deltas["mouth_frown_sad"] = d

    d = np.zeros_like(sample_coords)
    d[:, 0] -= np.sign(x - 0.006) * (corner_l + corner_r) * 0.018
    d[:, 1] -= (corner_l + corner_r + mid_mouth) * 0.012
    d[:, 2] -= lower_mouth * 0.014
    deltas["mouth_ooh"] = d

    # Pure 36-shell FURRY puppy-dog sad `/ \` brow ridge sculpted directly into forehead fur (ZERO plastic brow stickers!)
    d = np.zeros_like(sample_coords)
    above_eyes = smoothstep(0.668, 0.692, z) * front_mask
    inner_brow = (
        np.exp(-(((x - 0.052) / 0.044) ** 2 + ((z - 0.720) / 0.038) ** 2))
        + np.exp(-(((x + 0.046) / 0.044) ** 2 + ((z - 0.720) / 0.038) ** 2))
    ) * above_eyes
    outer_brow = (
        np.exp(-(((x - 0.140) / 0.046) ** 2 + ((z - 0.706) / 0.036) ** 2))
        + np.exp(-(((x + 0.134) / 0.046) ** 2 + ((z - 0.706) / 0.036) ** 2))
    ) * above_eyes
    d[:, 2] += inner_brow * 0.034 - outer_brow * 0.026
    d[:, 1] -= (inner_brow * 0.018 + outer_brow * 0.012)
    deltas["brow_sad"] = d

    d = np.zeros_like(sample_coords)
    full_brow = (
        np.exp(-(((x - 0.091) / 0.065) ** 2 + ((z - 0.705) / 0.036) ** 2))
        + np.exp(-(((x + 0.084) / 0.065) ** 2 + ((z - 0.705) / 0.036) ** 2))
    ) * front_mask
    d[:, 2] += full_brow * 0.016
    deltas["brow_happy"] = d

    d = np.zeros_like(sample_coords)
    cl = np.exp(-(((x - 0.178) / 0.072) ** 2 + ((z - 0.592) / 0.052) ** 2)) * front_mask
    cr = np.exp(-(((x + 0.168) / 0.072) ** 2 + ((z - 0.592) / 0.052) ** 2)) * front_mask
    d[:, 0] += (cl - cr) * 0.014
    d[:, 1] -= (cl + cr) * 0.016
    deltas["cheek_puff"] = d

    d = np.zeros_like(sample_coords)
    belly = np.exp(-((x / 0.16) ** 2 + ((y + 0.16) / 0.14) ** 2 + ((z - 0.28) / 0.14) ** 2))
    d[:, 1] -= belly * 0.018
    d[:, 2] += belly * 0.004
    deltas["belly_breathe"] = d
    return deltas


def add_shape_keys_from_anchors(obj, anchor_coords):
    if obj.data.shape_keys is None:
        obj.shape_key_add(name="Basis", from_mix=False)
    base = np.array([[v.co.x, v.co.y, v.co.z] for v in obj.data.vertices], dtype=np.float32)
    for kname, d in compute_shape_key_deltas(anchor_coords).items():
        sk = obj.shape_key_add(name=kname, from_mix=False)
        sk.data.foreach_set("co", (base + d).ravel())


def build_36_shell_silky_plush(body_obj, color_img, fur_strand_img):
    """36 ultra-tight curved combed silky plush shells (~95k tris, 0.58mm step spacing!)."""
    fur_src = body_obj.copy()
    fur_src.data = body_obj.data.copy()
    fur_src.name = "SilkyBaseTmp"
    bpy.context.scene.collection.objects.link(fur_src)
    bpy.context.view_layer.objects.active = fur_src
    fur_src.select_set(True)
    dec = fur_src.modifiers.new("DecSilky", 'DECIMATE')
    dec.ratio = 0.14  # ~2,700 clean tris * 36 shells = ~94k tris!
    bpy.ops.object.modifier_apply(modifier="DecSilky")
    bpy.ops.object.shade_smooth()

    f_coords = np.array([[v.co.x, v.co.y, v.co.z] for v in fur_src.data.vertices], dtype=np.float32)
    f_sn = smooth_vertex_normals(fur_src.data, passes=5)
    f_len, _ = compute_fur_masks(f_coords, f_sn)

    bm = bmesh.new()
    bm.from_mesh(fur_src.data)
    bm.verts.ensure_lookup_table()
    bm.faces.ensure_lookup_table()
    for face in list(bm.faces):
        if all(f_len[v.index] < 0.05 for v in face.verts):
            bm.faces.remove(face)
    for v in list(bm.verts):
        if len(v.link_faces) == 0:
            bm.verts.remove(v)
    bm.to_mesh(fur_src.data)
    bm.free()
    fur_src.data.update()

    uv_fur_src = fur_src.data.uv_layers.new(name="UVMap_Fur")
    fur_src.data.uv_layers.active = uv_fur_src
    bpy.ops.object.mode_set(mode='EDIT')
    bpy.ops.mesh.select_all(action='SELECT')
    bpy.ops.uv.smart_project(angle_limit=math.radians(66.0), island_margin=0.002, scale_to_bounds=True)
    bpy.ops.uv.average_islands_scale()
    bpy.ops.object.mode_set(mode='OBJECT')
    fur_src.select_set(False)

    f_coords = np.array([[v.co.x, v.co.y, v.co.z] for v in fur_src.data.vertices], dtype=np.float32)
    f_sn = smooth_vertex_normals(fur_src.data, passes=5)
    f_len, f_blush = compute_fur_masks(f_coords, f_sn)
    comb_dirs = np.array([compute_comb_direction(f_coords[i], f_sn[i]) for i in range(len(f_coords))], dtype=np.float32)

    NUM_SHELLS = 36
    MAX_LEN = 0.0215     # 2.15cm silky plush (~3.1cm on crown tuft!) across 36 ultra-tight 0.58mm shells!
    BASE_BIAS = 0.0018
    COMB_CURVE = 0.74

    src_mesh = fur_src.data
    src_uv0 = src_mesh.uv_layers["UVMap"].data
    src_uv1 = src_mesh.uv_layers["UVMap_Fur"].data
    n_v = len(src_mesh.vertices)
    all_verts, all_faces, all_uv0, all_uv1, all_cols, all_anchors = [], [], [], [], [], []
    src_polys = [
        (
            list(p.vertices),
            [tuple(src_uv0[li].uv) for li in p.loop_indices],
            [tuple(src_uv1[li].uv) for li in p.loop_indices],
        )
        for p in src_mesh.polygons
    ]

    for s in range(1, NUM_SHELLS + 1):
        h = s / float(NUM_SHELLS)
        v_off = len(all_verts)
        for vi in range(n_v):
            lm = float(f_len[vi])
            L = lm * MAX_LEN
            pos = f_coords[vi] + f_sn[vi] * (BASE_BIAS * min(lm, 1.0) + h * L) + comb_dirs[vi] * ((h * h) * L * COMB_CURVE)
            all_verts.append((float(pos[0]), float(pos[1]), float(pos[2])))
            all_anchors.append(f_coords[vi])
        for vidxs, uvs0, uvs1 in src_polys:
            all_faces.append([v_off + vi for vi in vidxs])
            for vi, uv0, uv1 in zip(vidxs, uvs0, uvs1):
                all_uv0.append(uv0)
                all_uv1.append(uv1)
                all_cols.append((h, min(1.0, float(f_len[vi])), float(f_blush[vi]), 1.0))

    shell_mesh = bpy.data.meshes.new("MonsterFurShells")
    shell_mesh.from_pydata(all_verts, [], all_faces)
    shell_mesh.update()

    uv0_l = shell_mesh.uv_layers.new(name="UVMap")
    for li, uv in enumerate(all_uv0):
        uv0_l.data[li].uv = uv
    uv1_l = shell_mesh.uv_layers.new(name="UVMap_Fur")
    for li, uv in enumerate(all_uv1):
        uv1_l.data[li].uv = uv
    shell_mesh.uv_layers.active = uv0_l

    ca = shell_mesh.color_attributes.new(name="Color", type='BYTE_COLOR', domain='CORNER')
    shell_mesh.color_attributes.active_color = ca
    for li, c in enumerate(all_cols):
        ca.data[li].color = c
    shell_mesh.validate(clean_customdata=False)
    shell_mesh.update()

    mat_sh = bpy.data.materials.new("Mat_FurShell")
    nt = mat_sh.node_tree
    nt.nodes.clear()
    out_n = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Roughness"].default_value = 0.84
    if "Sheen Weight" in bsdf.inputs:
        bsdf.inputs["Sheen Weight"].default_value = 0.45
        bsdf.inputs["Sheen Roughness"].default_value = 0.48
        bsdf.inputs["Sheen Tint"].default_value = (1.0, 0.99, 0.96, 1.0)
    nt.links.new(bsdf.outputs["BSDF"], out_n.inputs["Surface"])

    uv0_n = nt.nodes.new("ShaderNodeUVMap")
    uv0_n.uv_map = "UVMap"
    col_tex = nt.nodes.new("ShaderNodeTexImage")
    col_tex.image = color_img
    nt.links.new(uv0_n.outputs["UV"], col_tex.inputs["Vector"])

    uv1_n = nt.nodes.new("ShaderNodeUVMap")
    uv1_n.uv_map = "UVMap_Fur"
    map_uv = nt.nodes.new("ShaderNodeMapping")
    map_uv.inputs["Scale"].default_value = (2.7, 2.7, 1.0)
    nt.links.new(uv1_n.outputs["UV"], map_uv.inputs["Vector"])
    fur_tex = nt.nodes.new("ShaderNodeTexImage")
    fur_tex.image = fur_strand_img
    nt.links.new(map_uv.outputs["Vector"], fur_tex.inputs["Vector"])
    sep_fur = nt.nodes.new("ShaderNodeSeparateColor")
    nt.links.new(fur_tex.outputs["Color"], sep_fur.inputs["Color"])

    vc_n = nt.nodes.new("ShaderNodeVertexColor")
    vc_n.layer_name = "Color"
    sep_vc = nt.nodes.new("ShaderNodeSeparateColor")
    nt.links.new(vc_n.outputs["Color"], sep_vc.inputs["Color"])

    # Saturated Subsurface Root Occlusion (`pow(col, 1.72)`) -> fresh teal-mint & warm honey-cream!
    gamma_root = nt.nodes.new("ShaderNodeGamma")
    gamma_root.inputs["Gamma"].default_value = 1.72
    nt.links.new(col_tex.outputs["Color"], gamma_root.inputs["Color"])

    tip_mix = nt.nodes.new("ShaderNodeMix")
    tip_mix.data_type = 'RGBA'
    tip_mix.inputs[0].default_value = 0.16
    tip_mix.inputs[7].default_value = (1.0, 0.99, 0.96, 1.0)
    nt.links.new(col_tex.outputs["Color"], tip_mix.inputs[6])

    pow_h = nt.nodes.new("ShaderNodeMath")
    pow_h.operation = 'POWER'
    pow_h.inputs[1].default_value = 0.56
    nt.links.new(sep_vc.outputs["Red"], pow_h.inputs[0])

    fur_col_mix = nt.nodes.new("ShaderNodeMix")
    fur_col_mix.data_type = 'RGBA'
    nt.links.new(pow_h.outputs["Value"], fur_col_mix.inputs[0])
    nt.links.new(gamma_root.outputs["Color"], fur_col_mix.inputs[6])
    nt.links.new(tip_mix.outputs[2], fur_col_mix.inputs[7])

    yarn_map = nt.nodes.new("ShaderNodeMapRange")
    yarn_map.inputs["To Min"].default_value = 0.93
    yarn_map.inputs["To Max"].default_value = 1.07
    nt.links.new(sep_fur.outputs["Blue"], yarn_map.inputs["Value"])
    comb_y = nt.nodes.new("ShaderNodeCombineColor")
    nt.links.new(yarn_map.outputs["Result"], comb_y.inputs["Red"])
    nt.links.new(yarn_map.outputs["Result"], comb_y.inputs["Green"])
    nt.links.new(yarn_map.outputs["Result"], comb_y.inputs["Blue"])

    final_col = nt.nodes.new("ShaderNodeMix")
    final_col.data_type = 'RGBA'
    final_col.blend_type = 'MULTIPLY'
    final_col.inputs[0].default_value = 1.0
    nt.links.new(fur_col_mix.outputs[2], final_col.inputs[6])
    nt.links.new(comb_y.outputs["Color"], final_col.inputs[7])
    nt.links.new(final_col.outputs[2], bsdf.inputs["Base Color"])

    lw_n = nt.nodes.new("ShaderNodeLayerWeight")
    lw_n.inputs["Blend"].default_value = 0.30
    rim_pow = nt.nodes.new("ShaderNodeMath")
    rim_pow.operation = 'POWER'
    rim_pow.inputs[1].default_value = 2.4
    nt.links.new(lw_n.outputs["Facing"], rim_pow.inputs[0])
    rim_mul = nt.nodes.new("ShaderNodeMath")
    rim_mul.operation = 'MULTIPLY'
    nt.links.new(rim_pow.outputs["Value"], rim_mul.inputs[0])
    nt.links.new(sep_vc.outputs["Red"], rim_mul.inputs[1])
    rim_sc = nt.nodes.new("ShaderNodeMath")
    rim_sc.operation = 'MULTIPLY'
    rim_sc.inputs[1].default_value = 0.28
    nt.links.new(rim_mul.outputs["Value"], rim_sc.inputs[0])
    if "Emission Color" in bsdf.inputs:
        nt.links.new(tip_mix.outputs[2], bsdf.inputs["Emission Color"])
        nt.links.new(rim_sc.outputs["Value"], bsdf.inputs["Emission Strength"])

    gt_n = nt.nodes.new("ShaderNodeMath")
    gt_n.operation = 'GREATER_THAN'
    nt.links.new(sep_fur.outputs["Red"], gt_n.inputs[0])
    mul_h = nt.nodes.new("ShaderNodeMath")
    mul_h.operation = 'MULTIPLY'
    mul_h.inputs[1].default_value = 0.90
    nt.links.new(sep_vc.outputs["Red"], mul_h.inputs[0])
    nt.links.new(mul_h.outputs["Value"], gt_n.inputs[1])
    nt.links.new(gt_n.outputs["Value"], bsdf.inputs["Alpha"])

    shell_mesh.materials.append(mat_sh)
    shell_obj = bpy.data.objects.new("MonsterFurShells", shell_mesh)
    bpy.context.scene.collection.objects.link(shell_obj)
    bpy.context.view_layer.objects.active = shell_obj
    shell_obj.select_set(True)
    bpy.ops.object.shade_smooth()
    shell_obj.select_set(False)
    bpy.data.objects.remove(fur_src, do_unlink=True)
    print(f"[FUR v7] Built {NUM_SHELLS} silky shells: {len(shell_mesh.vertices)} verts, {len(shell_mesh.polygons)} polys")
    return shell_obj, np.array(all_anchors, dtype=np.float32)


def create_eyes_lids_tears(side, center, armature, mat_eye, mat_lid, mat_tear):
    """
    Create Pixar golden-amber glossy eyeball, plush blink/squint eyelids,
    and crystal-clear glistening water meniscus + delicate outer dewdrop tear!
    (Sad `/ \` brows are pure 36-shell sculpted furry forehead morphs — ZERO fake brow stickers!)
    """
    created = []
    sgn = 1.0 if side == "L" else -1.0

    # 1. Soulful Glossy Golden-Amber Eyeball
    bpy.ops.mesh.primitive_uv_sphere_add(segments=28, ring_count=18, radius=EYE_RADIUS, location=center)
    eye = bpy.context.active_object
    eye.name = f"MonsterEye_{side}"
    mesh = eye.data
    bpy.ops.object.shade_smooth()
    uv_layer = mesh.uv_layers.active.data
    for poly in mesh.polygons:
        for li in poly.loop_indices:
            vi = mesh.loops[li].vertex_index
            co = mesh.vertices[vi].co
            u = 0.5 + (co.x / (EYE_RADIUS * 2.15))
            v = 0.5 + (co.z / (EYE_RADIUS * 2.15))
            if co.y > 0.008:
                u, v = 0.04, 0.04
            uv_layer[li].uv = (max(0.0, min(1.0, u)), max(0.0, min(1.0, v)))
    mesh.materials.append(mat_eye)
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    eye.vertex_groups.new(name=f"Eye_{side}").add(list(range(len(eye.data.vertices))), 1.0, 'REPLACE')
    eye.parent = armature
    eye.modifiers.new("Armature", 'ARMATURE').object = armature
    created.append(eye)

    # 2. Plush Blink / Happy-Squint Eyelids (tucked completely out of sight when open)
    def make_lid(name, bone_name, is_top):
        r_lid = EYE_RADIUS * 1.07
        bm = bmesh.new()
        bmesh.ops.create_uvsphere(bm, u_segments=24, v_segments=14, radius=r_lid)
        for v in list(bm.verts):
            if is_top:
                if v.co.z < -0.002 or v.co.y > 0.020:
                    bm.verts.remove(v)
            else:
                if v.co.z > 0.002 or v.co.y > 0.015:
                    bm.verts.remove(v)
        lid_mesh = bpy.data.meshes.new(name)
        bm.to_mesh(lid_mesh)
        bm.free()
        lid_obj = bpy.data.objects.new(name, lid_mesh)
        bpy.context.scene.collection.objects.link(lid_obj)
        lid_obj.location = center
        bpy.context.view_layer.objects.active = lid_obj
        lid_obj.select_set(True)
        bpy.ops.object.shade_smooth()
        sol = lid_obj.modifiers.new("Solidify", 'SOLIDIFY')
        sol.thickness = 0.0038
        sol.offset = 1.0
        bpy.ops.object.modifier_apply(modifier="Solidify")
        lid_obj.rotation_euler = (math.radians(-92.0 if is_top else 84.0), 0.0, 0.0)
        bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
        lid_obj.select_set(False)
        lid_obj.data.materials.append(mat_lid)
        lid_obj.vertex_groups.new(name=bone_name).add(list(range(len(lid_obj.data.vertices))), 1.0, 'REPLACE')
        lid_obj.parent = armature
        lid_obj.modifiers.new("Armature", 'ARMATURE').object = armature
        return lid_obj

    created.append(make_lid(f"MonsterEyelidTop_{side}", f"EyelidTop_{side}", True))
    created.append(make_lid(f"MonsterEyelidBot_{side}", f"EyelidBot_{side}", False))

    # 3. Crystal-Clear Glistening Water Tear Rim + Sparkling Outer Rolling Dewdrop (matches ref_04_sad_tears.png!)
    bm = bmesh.new()
    # Shimmering watery meniscus pooling along lower eye rim
    bmesh.ops.create_uvsphere(bm, u_segments=16, v_segments=10, radius=0.0072)
    for v in bm.verts:
        v.co.x *= 2.25
        v.co.y *= 0.48
        v.co.z *= 0.50
    # Sparkling crystal teardrop pearling down the outer lower cheek
    ret = bmesh.ops.create_uvsphere(bm, u_segments=16, v_segments=12, radius=0.0078)
    for v in ret["verts"]:
        taper = 0.45 + 0.55 * max(0.0, (0.0078 - v.co.z) / 0.0156)
        v.co.x = v.co.x * 0.72 * taper + sgn * 0.015
        v.co.y = v.co.y * 0.60 - 0.005
        v.co.z = v.co.z * 1.65 - 0.018
    tear_mesh = bpy.data.meshes.new(f"MonsterTear_{side}")
    bm.to_mesh(tear_mesh)
    bm.free()
    tear_obj = bpy.data.objects.new(f"MonsterTear_{side}", tear_mesh)
    bpy.context.scene.collection.objects.link(tear_obj)
    tear_obj.location = center + Vector((sgn * 0.010, -EYE_RADIUS * 0.96, -EYE_RADIUS * 0.65))
    bpy.context.view_layer.objects.active = tear_obj
    tear_obj.select_set(True)
    bpy.ops.object.shade_smooth()
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    tear_obj.select_set(False)
    tear_obj.data.materials.append(mat_tear)
    tear_obj.vertex_groups.new(name=f"Tear_{side}").add(list(range(len(tear_obj.data.vertices))), 1.0, 'REPLACE')
    tear_obj.parent = armature
    tear_obj.modifiers.new("Armature", 'ARMATURE').object = armature
    created.append(tear_obj)
    return created


def create_expressive_mouths(armature):
    """
    Create two subtle expressive mouth accents hidden cleanly inside muzzle at scale 0.001 when neutral:
      1. `MonsterHappyMouth`: joyful open D-shaped smile with cute rosy tongue (for Wave, Laugh, Chomp — matches ref_03!).
      2. `MonsterSadMouth`: crisp soft dark-cocoa curved `︵` pout arc (for Sad Tears — matches ref_04!).
    """
    created = []
    # Materials
    mat_mouth_in = bpy.data.materials.new("Mat_MouthInner")
    bsdf_mi = mat_mouth_in.node_tree.nodes["Principled BSDF"]
    bsdf_mi.inputs["Base Color"].default_value = (0.24, 0.07, 0.10, 1.0)
    bsdf_mi.inputs["Roughness"].default_value = 0.55

    mat_tongue = bpy.data.materials.new("Mat_Tongue")
    bsdf_tg = mat_tongue.node_tree.nodes["Principled BSDF"]
    bsdf_tg.inputs["Base Color"].default_value = (0.86, 0.36, 0.44, 1.0)
    bsdf_tg.inputs["Roughness"].default_value = 0.45

    mat_frown = bpy.data.materials.new("Mat_SadFrown")
    bsdf_fr = mat_frown.node_tree.nodes["Principled BSDF"]
    bsdf_fr.inputs["Base Color"].default_value = (0.28, 0.18, 0.17, 1.0)
    bsdf_fr.inputs["Roughness"].default_value = 0.85

    # 1. Joyful Open Smile D-cavity + cute rosy tongue
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=22, v_segments=14, radius=0.024)
    for v in bm.verts:
        nx = v.co.x / 0.024
        nz = v.co.z / 0.024
        # Flatten top lip straight-ish, round lower smile bowl
        if nz > 0.18:
            nz = 0.18 + (nz - 0.18) * 0.22
        v.co.x = nx * 0.036
        v.co.z = nz * 0.022 + 0.003 * (nx * nx)
        v.co.y = v.co.y * 0.38 + 0.006 * (nx * nx)
    happy_mesh = bpy.data.meshes.new("MonsterHappyMouth")
    bm.to_mesh(happy_mesh)
    bm.free()
    happy_mesh.materials.append(mat_mouth_in)

    # Add cute rosy tongue nestled in lower half of open smile
    bm_t = bmesh.new()
    bmesh.ops.create_uvsphere(bm_t, u_segments=18, v_segments=10, radius=0.015)
    for v in bm_t.verts:
        v.co.x *= 1.55
        v.co.y = v.co.y * 0.38 - 0.0035
        v.co.z = v.co.z * 0.65 - 0.0075
    tongue_mesh = bpy.data.meshes.new("MonsterTongue")
    bm_t.to_mesh(tongue_mesh)
    bm_t.free()
    tongue_mesh.materials.append(mat_tongue)

    mouth_anchor = MOUTH_POS + Vector((0.0, -0.006, 0.001))
    for obj_name, mdata in [("MonsterHappyMouth", happy_mesh), ("MonsterTongue", tongue_mesh)]:
        obj = bpy.data.objects.new(obj_name, mdata)
        bpy.context.scene.collection.objects.link(obj)
        obj.location = mouth_anchor
        bpy.context.view_layer.objects.active = obj
        obj.select_set(True)
        bpy.ops.object.shade_smooth()
        bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
        obj.select_set(False)
        obj.vertex_groups.new(name="HappyMouth").add(list(range(len(obj.data.vertices))), 1.0, 'REPLACE')
        obj.parent = armature
        obj.modifiers.new("Armature", 'ARMATURE').object = armature
        created.append(obj)

    # 2. Crisp Soft Downturned Sad Frown Arc (`︵`) matching ref_04_sad_tears.png!
    bm_f = bmesh.new()
    segs = 20
    ring = 10
    tube_r = 0.0034
    verts_grid = []
    for i in range(segs + 1):
        s = (i / float(segs)) * 2.0 - 1.0  # -1..+1
        # Smooth inverted parabola frown arc curving tightly along front muzzle surface
        cx = s * 0.044
        cz = 0.009 - 0.024 * (s * s)
        cy = 0.014 * (s * s)
        # Taper tips gracefully
        r_loc = tube_r * (0.45 + 0.55 * math.cos(s * math.pi * 0.45))
        ring_v = []
        for j in range(ring):
            ang = (j / float(ring)) * 2.0 * math.pi
            vy = cy + math.cos(ang) * r_loc * 0.72
            vz = cz + math.sin(ang) * r_loc
            ring_v.append(bm_f.verts.new((cx, vy, vz)))
        verts_grid.append(ring_v)
    for i in range(segs):
        for j in range(ring):
            jn = (j + 1) % ring
            bm_f.faces.new((verts_grid[i][j], verts_grid[i + 1][j], verts_grid[i + 1][jn], verts_grid[i][jn]))
    frown_mesh = bpy.data.meshes.new("MonsterSadMouth")
    bm_f.to_mesh(frown_mesh)
    bm_f.free()
    frown_mesh.materials.append(mat_frown)

    frown_obj = bpy.data.objects.new("MonsterSadMouth", frown_mesh)
    bpy.context.scene.collection.objects.link(frown_obj)
    frown_obj.location = MOUTH_POS + Vector((0.0, -0.021, 0.011))
    bpy.context.view_layer.objects.active = frown_obj
    frown_obj.select_set(True)
    bpy.ops.object.shade_smooth()
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    frown_obj.select_set(False)
    frown_obj.vertex_groups.new(name="SadMouth").add(list(range(len(frown_obj.data.vertices))), 1.0, 'REPLACE')
    frown_obj.parent = armature
    frown_obj.modifiers.new("Armature", 'ARMATURE').object = armature
    created.append(frown_obj)
    return created


def build_armature() -> tuple[bpy.types.Object, list[str]]:
    arm_data = bpy.data.armatures.new("MonsterRig")
    arm_obj = bpy.data.objects.new("MonsterRig", arm_data)
    bpy.context.scene.collection.objects.link(arm_obj)
    bpy.context.view_layer.objects.active = arm_obj
    bpy.ops.object.mode_set(mode='EDIT')

    happy_m_pos = MOUTH_POS + Vector((0.0, -0.006, 0.001))
    sad_m_pos = MOUTH_POS + Vector((0.0, -0.021, 0.011))

    bones_spec = [
        ("Root",         (0.0, 0.0, 0.0),       (0.0, 0.0, 0.14),     None),
        ("Pelvis",       (0.0, 0.0, 0.19),      (0.0, 0.0, 0.29),     "Root"),
        ("Spine",        (0.0, 0.0, 0.29),      (0.0, 0.0, 0.40),     "Pelvis"),
        ("Chest",        (0.0, 0.0, 0.40),      (0.0, 0.0, 0.50),     "Spine"),
        ("Head",         (0.0, 0.0, 0.50),      (0.0, 0.0, 0.85),     "Chest"),

        # Round koala ears
        ("Ear_L_1",      (0.225, 0.05, 0.72),   (0.34, 0.05, 0.73),   "Head"),
        ("Ear_L_2",      (0.34, 0.05, 0.73),    (0.44, 0.05, 0.72),   "Ear_L_1"),
        ("Ear_R_1",      (-0.225, 0.05, 0.72),  (-0.34, 0.05, 0.72),  "Head"),
        ("Ear_R_2",      (-0.34, 0.05, 0.72),   (-0.44, 0.05, 0.71),  "Ear_R_1"),

        # Eyes, Eyelids, Tears, Expressive Mouth Accents
        ("Eye_L",        tuple(EYE_L),          tuple(EYE_L + Vector((0, -0.05, 0))), "Head"),
        ("Eye_R",        tuple(EYE_R),          tuple(EYE_R + Vector((0, -0.05, 0))), "Head"),
        ("EyelidTop_L",  tuple(EYE_L),          tuple(EYE_L + Vector((0, -0.04, 0.02))), "Head"),
        ("EyelidTop_R",  tuple(EYE_R),          tuple(EYE_R + Vector((0, -0.04, 0.02))), "Head"),
        ("EyelidBot_L",  tuple(EYE_L),          tuple(EYE_L + Vector((0, -0.04, -0.02))), "Head"),
        ("EyelidBot_R",  tuple(EYE_R),          tuple(EYE_R + Vector((0, -0.04, -0.02))), "Head"),
        ("Tear_L",       tuple(EYE_L + Vector((0.010, -0.045, -0.031))), tuple(EYE_L + Vector((0.010, -0.045, -0.054))), "Head"),
        ("Tear_R",       tuple(EYE_R + Vector((-0.010, -0.045, -0.031))), tuple(EYE_R + Vector((-0.010, -0.045, -0.054))), "Head"),
        ("HappyMouth",   tuple(happy_m_pos),    tuple(happy_m_pos + Vector((0, -0.025, 0))), "Head"),
        ("SadMouth",     tuple(sad_m_pos),      tuple(sad_m_pos + Vector((0, -0.025, 0))), "Head"),

        # Anatomical Arms (shoulder right in deltoid, elbow right where forearm clears torso -> ZERO stretch!)
        ("Arm_L_1",      (0.215, -0.045, 0.390), (0.285, -0.055, 0.305), "Chest"),
        ("Arm_L_2",      (0.285, -0.055, 0.305), (0.325, -0.065, 0.205), "Arm_L_1"),
        ("Arm_R_1",      (-0.215, -0.045, 0.390), (-0.285, -0.055, 0.305), "Chest"),
        ("Arm_R_2",      (-0.285, -0.055, 0.305), (-0.325, -0.065, 0.205), "Arm_R_1"),

        # Plump Legs (hip at z=0.155 -> pitches cleanly forward for cute sitting-sad pose!)
        ("Leg_L",        (0.125, -0.040, 0.155), (0.125, -0.055, 0.010), "Pelvis"),
        ("Leg_R",        (-0.120, -0.040, 0.155), (-0.120, -0.055, 0.010), "Pelvis"),
        ("Tail",         (0.06, 0.145, 0.18),    (0.14, 0.38, 0.19),     "Pelvis"),
    ]
    ebones = {}
    for name, head, tail, parent in bones_spec:
        eb = arm_data.edit_bones.new(name)
        eb.head, eb.tail, eb.roll = Vector(head), Vector(tail), 0.0
        if parent:
            eb.parent = ebones[parent]
        ebones[name] = eb

    bpy.ops.object.mode_set(mode='OBJECT')
    for pb in arm_obj.pose.bones:
        pb.rotation_mode = 'XYZ'
    return arm_obj, [b[0] for b in bones_spec]


def bake_animations(arm: bpy.types.Object, morphed_objs: list[bpy.types.Object]) -> None:
    bpy.context.scene.render.fps = FPS
    rest_rot = {b.name: b.matrix_local.to_3x3() for b in arm.data.bones}
    rest_rot_inv = {k: v.inverted() for k, v in rest_rot.items()}

    def reset_pose():
        for pb in arm.pose.bones:
            pb.location = (0.0, 0.0, 0.0)
            pb.rotation_euler = (0.0, 0.0, 0.0)
            pb.scale = (1.0, 1.0, 1.0)
        for obj in morphed_objs:
            if obj.data.shape_keys:
                for kb in obj.data.shape_keys.key_blocks[1:]:
                    kb.value = 0.0

    def set_bone_world(name, loc_world=None, rot_world_deg=None, scale=None):
        pb = arm.pose.bones[name]
        if loc_world is not None:
            pb.location = rest_rot_inv[name] @ Vector(loc_world)
        if rot_world_deg is not None:
            rw = Euler(tuple(math.radians(a) for a in rot_world_deg), 'XYZ').to_matrix()
            pb.rotation_euler = (rest_rot_inv[name] @ rw @ rest_rot[name]).to_euler('XYZ')
        if scale is not None:
            pb.scale = scale

    def set_sk(name, val):
        v = max(0.0, min(1.0, float(val)))
        for obj in morphed_objs:
            kb = obj.data.shape_keys.key_blocks.get(name)
            if kb:
                kb.value = v

    def record_clip(clip_name, duration_s, eval_fn):
        n_frames = int(round(duration_s * FPS))
        arm_act = bpy.data.actions.new(name=clip_name)
        arm.animation_data_create()
        arm.animation_data.action = arm_act

        sk_acts = []
        for idx, obj in enumerate(morphed_objs):
            act = bpy.data.actions.new(name=f"{clip_name}_SK{idx}")
            obj.data.shape_keys.animation_data_create()
            obj.data.shape_keys.animation_data.action = act
            sk_acts.append((obj.data.shape_keys, act))

        frames = list(range(0, n_frames + 1, 2))
        if frames[-1] != n_frames:
            frames.append(n_frames)

        for f in frames:
            t = f / float(FPS)
            u = f / float(n_frames)
            reset_pose()
            # Default: tears & expressive mouth accents completely hidden inside muzzle unless active
            set_bone_world("Tear_L", scale=(0.001, 0.001, 0.001))
            set_bone_world("Tear_R", scale=(0.001, 0.001, 0.001))
            set_bone_world("HappyMouth", loc_world=(0.0, 0.025, 0.0), scale=(0.001, 0.001, 0.001))
            set_bone_world("SadMouth", loc_world=(0.0, 0.025, 0.0), scale=(0.001, 0.001, 0.001))
            eval_fn(t, u, duration_s)

            for pb in arm.pose.bones:
                pb.keyframe_insert(data_path="location", frame=f)
                pb.keyframe_insert(data_path="rotation_euler", frame=f)
                pb.keyframe_insert(data_path="scale", frame=f)
            for obj in morphed_objs:
                for kb in obj.data.shape_keys.key_blocks[1:]:
                    kb.keyframe_insert(data_path="value", frame=f)

        for target_id, act in [(arm, arm_act)] + sk_acts:
            ad = target_id.animation_data
            track = ad.nla_tracks.new()
            track.name = clip_name
            strip = track.strips.new(clip_name, 0, act)
            strip.name = clip_name
            ad.action = None

    def blink_weight(t, times, dur=0.15):
        w = 0.0
        for bt in times:
            dt = abs(t - bt)
            if dt < dur * 0.5:
                w = max(w, math.cos((dt / (dur * 0.5)) * math.pi * 0.5) ** 2)
        return w

    def set_ears(lift_l, lift_r, tip_extra_l=0.0, tip_extra_r=0.0, back_deg=0.0):
        set_bone_world("Ear_L_1", rot_world_deg=(back_deg, -lift_l, 0.0))
        set_bone_world("Ear_L_2", rot_world_deg=(back_deg * 0.4, -(lift_l * 0.45 + tip_extra_l), 0.0))
        set_bone_world("Ear_R_1", rot_world_deg=(back_deg, lift_r, 0.0))
        set_bone_world("Ear_R_2", rot_world_deg=(back_deg * 0.4, (lift_r * 0.45 + tip_extra_r), 0.0))

    def set_arm_l(raise_deg, fwd_deg=0.0, fore_raise=0.0, fore_fwd=0.0):
        set_bone_world("Arm_L_1", rot_world_deg=(fwd_deg, -raise_deg, 0.0))
        set_bone_world("Arm_L_2", rot_world_deg=(fore_fwd, -fore_raise, 0.0))

    def set_arm_r(raise_deg, fwd_deg=0.0, fore_raise=0.0, fore_fwd=0.0):
        set_bone_world("Arm_R_1", rot_world_deg=(fwd_deg, raise_deg, 0.0))
        set_bone_world("Arm_R_2", rot_world_deg=(fore_fwd, fore_raise, 0.0))

    def set_happy_mouth(amount: float):
        if amount < 0.04:
            return
        sc = 0.01 + 0.99 * amount
        set_bone_world("HappyMouth", loc_world=(0.0, 0.025 * (1.0 - amount), -0.004 * amount), scale=(sc, sc, sc))

    def set_sad_mouth(amount: float):
        if amount < 0.04:
            return
        sc = 0.01 + 0.99 * amount
        set_bone_world("SadMouth", loc_world=(0.0, 0.025 * (1.0 - amount), 0.002 * amount), scale=(sc, sc, sc))

    # 01: Signature Entrance (Reference-Matched Side Peek -> Slow Walk In -> Zero-Stretch Greeting Wave!)
    def anim_intro(t, u, dur):
        blink = blink_weight(t, [1.0, 1.85, 3.7, 5.95])
        if t < 2.3:
            p_in = ease_in_out(t / 0.85)
            curious_sway = math.sin(max(0.0, t - 0.80) * 2.2) * 0.025 * p_in
            # Peek cleanly out from left screen edge showing full adorable face & right ear (matching ref_02_side_peek!)
            root_x = -1.12 + 0.56 * p_in + curious_sway
            set_bone_world("Root", loc_world=(root_x, 0.0, 0.0))
            set_bone_world("Spine", rot_world_deg=(0.0, 8.0 * p_in, -8.0 * p_in))
            look_sweep = math.sin(max(0.0, t - 0.75) * 2.2) * 10.0
            spot = ease_in_out((t - 1.65) / 0.55)
            look_sweep *= (1.0 - spot)
            # Curious gentle tilt looking RIGHT AT THE VIEWER with sparkling eyes!
            set_bone_world("Head", rot_world_deg=(-3.0 * p_in, 10.0 * p_in * (1.0 - 0.35 * spot), -6.0 * p_in + look_sweep))
            set_bone_world("Eye_L", rot_world_deg=(0.0, 0.0, -5.0 * p_in + look_sweep * 0.35))
            set_bone_world("Eye_R", rot_world_deg=(0.0, 0.0, -5.0 * p_in + look_sweep * 0.35))
            set_ears(8.0 * p_in + 10.0 * spot, 6.0 * p_in + 10.0 * spot)
            set_arm_l(6.0 * p_in, 10.0 * p_in)
            set_arm_r(10.0 * p_in, 16.0 * p_in)
            set_bone_world("EyelidTop_L", rot_world_deg=(78.0 * blink, 0.0, 0.0))
            set_bone_world("EyelidTop_R", rot_world_deg=(78.0 * blink, 0.0, 0.0))
            set_sk("mouth_ooh", 0.22 * p_in * (1.0 - spot))
            set_sk("brow_happy", 0.42 + 0.40 * spot)
            set_sk("smile_big", 0.45 * p_in + 0.30 * spot)
        elif t < 4.9:
            wt = (t - 2.3) / 2.6
            ew = ease_in_out(wt)
            root_x = -0.56 * (1.0 - ew)
            step_phase = wt * 6.0 * math.pi
            step_env = math.sin(wt * math.pi)
            bounce_z = abs(math.sin(step_phase)) * 0.042 * step_env
            waddle_roll = math.sin(step_phase) * 6.5 * step_env
            walk_yaw = 22.0 * math.sin(wt * math.pi)
            set_bone_world("Root", loc_world=(root_x, 0.0, bounce_z), rot_world_deg=(0.0, 0.0, walk_yaw))
            set_bone_world("Pelvis", rot_world_deg=(4.0 * step_env, waddle_roll, 0.0))
            set_bone_world("Spine", rot_world_deg=(-3.0, -waddle_roll * 0.45, 0.0))
            set_bone_world("Head", rot_world_deg=(-2.0, -waddle_roll * 0.35, -walk_yaw * 0.78))
            leg_swing = math.sin(step_phase) * 24.0 * step_env
            set_bone_world("Leg_L", rot_world_deg=(leg_swing, 0.0, 0.0))
            set_bone_world("Leg_R", rot_world_deg=(-leg_swing, 0.0, 0.0))
            set_arm_l(10.0, -leg_swing * 0.65)
            set_arm_r(10.0, leg_swing * 0.65)
            ear_b = math.sin(step_phase - 0.75) * 11.0 * step_env
            set_ears(6.0 + ear_b, 6.0 - ear_b, ear_b * 0.5, -ear_b * 0.5)
            set_bone_world("Tail", rot_world_deg=(0.0, 0.0, math.sin(step_phase * 2.0) * 16.0))
            set_bone_world("EyelidTop_L", rot_world_deg=(78.0 * blink, 0.0, 0.0))
            set_bone_world("EyelidTop_R", rot_world_deg=(78.0 * blink, 0.0, 0.0))
            set_sk("smile_big", 0.60 + 0.25 * ew)
            set_sk("brow_happy", 0.55)
        else:
            gt = (t - 4.9) / 1.9
            wave_env = math.sin(min(1.0, gt * 1.12) * math.pi)
            wave_osc = math.sin(gt * 3.0 * 2.0 * math.pi) * 18.0 * wave_env
            hop = max(0.0, math.sin(gt * math.pi * 2.0)) * 0.032 * (1.0 - gt)
            set_bone_world("Root", loc_world=(0.0, 0.0, hop))
            # Gentle joyful lean + viewer's LEFT arm (`Arm_R`) articulated shoulder+elbow wave (matches ref_03_greet_wave.png, ZERO stretch!)
            set_bone_world("Spine", rot_world_deg=(-3.0 * wave_env, 5.5 * wave_env, 0.0))
            set_bone_world("Head", rot_world_deg=(-4.0 * wave_env, 7.5 * wave_env, -3.0 * wave_env))
            set_arm_r(56.0 * wave_env + wave_osc * 0.28, 18.0 * wave_env, 44.0 * wave_env + wave_osc * 0.85, 16.0 * wave_env)
            set_arm_l(6.0 * wave_env, 4.0 * wave_env)
            set_ears(14.0 * wave_env, 14.0 * wave_env, 5.0 * wave_env, 5.0 * wave_env)
            set_bone_world("Tail", rot_world_deg=(0.0, 0.0, math.sin(gt * 18.0) * 20.0 * wave_env))
            set_bone_world("EyelidBot_L", rot_world_deg=(-20.0 * wave_env, 0.0, 0.0))
            set_bone_world("EyelidBot_R", rot_world_deg=(-20.0 * wave_env, 0.0, 0.0))
            set_bone_world("EyelidTop_L", rot_world_deg=(78.0 * blink, 0.0, 0.0))
            set_bone_world("EyelidTop_R", rot_world_deg=(78.0 * blink, 0.0, 0.0))
            set_happy_mouth(wave_env)
            set_sk("smile_big", 0.92 * wave_env + 0.35 * (1.0 - wave_env))
            set_sk("brow_happy", 0.85 * wave_env)
            set_sk("cheek_puff", 0.50 * wave_env)
            set_sk("mouth_open_laugh", 0.75 * wave_env)

    record_clip("01_intro_peek_walk_greet", 6.8, anim_intro)

    def anim_idle_happy(t, u, dur):
        a = u * 2.0 * math.pi
        breathe = 0.5 + 0.5 * math.sin(a * 2.0)
        sway = math.sin(a)
        blink = blink_weight(t, [1.9])
        set_bone_world("Root", loc_world=(0.0, 0.0, abs(math.sin(a)) * 0.010))
        set_bone_world("Pelvis", rot_world_deg=(0.0, sway * 3.0, 0.0))
        set_bone_world("Spine", rot_world_deg=(breathe * 2.0, -sway * 1.8, 0.0), scale=(1.0 + breathe * 0.015, 1.0 + breathe * 0.018, 1.0 - breathe * 0.008))
        set_bone_world("Head", rot_world_deg=(-2.0 + math.sin(a * 2.0) * 2.0, sway * 5.0, math.sin(a) * 3.5))
        eb = math.sin(a * 2.0 - 0.5) * 6.0
        set_ears(8.0 + eb, 8.0 + eb, eb * 0.5, eb * 0.5)
        set_arm_l(6.0 + breathe * 4.0, math.sin(a) * 4.0)
        set_arm_r(6.0 + breathe * 4.0, -math.sin(a) * 4.0)
        set_bone_world("Tail", rot_world_deg=(0.0, 0.0, math.sin(a * 4.0) * 20.0))
        set_bone_world("EyelidTop_L", rot_world_deg=(78.0 * blink, 0.0, 0.0))
        set_bone_world("EyelidTop_R", rot_world_deg=(78.0 * blink, 0.0, 0.0))
        set_sk("smile_big", 0.55 + 0.12 * breathe)
        set_sk("brow_happy", 0.40)
        set_sk("belly_breathe", breathe * 0.65)

    record_clip("02_idle_happy", 3.2, anim_idle_happy)

    def anim_idle_neutral(t, u, dur):
        a = u * 2.0 * math.pi
        breathe = 0.5 + 0.5 * math.sin(a * 2.0)
        blink = blink_weight(t, [1.4, 3.1])
        look = math.sin(a) * 8.0
        set_bone_world("Spine", rot_world_deg=(breathe * 1.8, math.sin(a) * 1.8, 0.0), scale=(1.0 + breathe * 0.014, 1.0 + breathe * 0.016, 1.0))
        set_bone_world("Head", rot_world_deg=(math.sin(a * 2.0) * 2.0, math.sin(a) * 4.0, look))
        set_bone_world("Eye_L", rot_world_deg=(0.0, 0.0, look * 0.4))
        set_bone_world("Eye_R", rot_world_deg=(0.0, 0.0, look * 0.4))
        twitch = math.exp(-((t - 2.4) / 0.14) ** 2) * 14.0
        set_ears(2.0 + twitch, 2.0)
        set_arm_l(2.0 + breathe * 3.0)
        set_arm_r(2.0 + breathe * 3.0)
        set_bone_world("Tail", rot_world_deg=(0.0, 0.0, math.sin(a * 2.0) * 8.0))
        set_bone_world("EyelidTop_L", rot_world_deg=(78.0 * blink, 0.0, 0.0))
        set_bone_world("EyelidTop_R", rot_world_deg=(78.0 * blink, 0.0, 0.0))
        set_sk("smile_big", 0.22)
        set_sk("belly_breathe", breathe * 0.55)

    record_clip("03_idle_lonely_calm", 4.0, anim_idle_neutral)

    def anim_idle_lonely(t, u, dur):
        a = u * 2.0 * math.pi
        sigh = (0.5 + 0.5 * math.sin(a)) ** 2
        blink = blink_weight(t, [1.8], dur=0.26)
        hopeful = math.exp(-((u - 0.68) / 0.14) ** 2)
        set_bone_world("Root", loc_world=(0.0, 0.0, -0.020))
        set_bone_world("Spine", rot_world_deg=(7.0 + sigh * 3.0, math.sin(a) * 2.0, 0.0))
        set_bone_world("Head", rot_world_deg=(10.0 - 12.0 * hopeful, 5.0 * math.sin(a), -4.0 * hopeful))
        set_bone_world("Eye_L", rot_world_deg=(-8.0 * hopeful, 0.0, 0.0))
        set_bone_world("Eye_R", rot_world_deg=(-8.0 * hopeful, 0.0, 0.0))
        set_ears(-18.0 + 8.0 * hopeful, -18.0 + 8.0 * hopeful, -10.0, -10.0)
        set_arm_l(-8.0, 14.0)
        set_arm_r(-8.0, 14.0)
        set_sad_mouth(0.65)
        set_bone_world("EyelidTop_L", rot_world_deg=(78.0 * blink, 0.0, 0.0))
        set_bone_world("EyelidTop_R", rot_world_deg=(78.0 * blink, 0.0, 0.0))
        set_sk("brow_sad", 0.72)
        set_sk("mouth_frown_sad", 0.70)
        set_sk("belly_breathe", sigh * 0.75)

    record_clip("04_idle_lonely", 4.2, anim_idle_lonely)

    # 05: IDLE SAD — Matches ref_04_sad_tears.png! Cute sitting-forward slumped posture + puppy-dog / \ droopy lids & furry brows + crystal tears + clear frown!
    def anim_idle_sad(t, u, dur):
        a = u * 2.0 * math.pi
        sniff = math.exp(-((u - 0.35) / 0.05) ** 2) + math.exp(-((u - 0.72) / 0.05) ** 2)
        blink = blink_weight(t, [2.1], dur=0.30)
        # Cute slumped sitting posture with plump paws pitched FORWARD (-58 deg around X -> toes point toward viewer!)
        set_bone_world("Root", loc_world=(0.0, 0.0, -0.052 + sniff * 0.006))
        set_bone_world("Pelvis", rot_world_deg=(5.0, 0.0, 0.0))
        set_bone_world("Leg_L", loc_world=(0.016, -0.036, 0.018), rot_world_deg=(-58.0, 0.0, 14.0))
        set_bone_world("Leg_R", loc_world=(-0.016, -0.036, 0.018), rot_world_deg=(-58.0, 0.0, -14.0))
        set_bone_world("Spine", rot_world_deg=(12.0 + sniff * 2.5, math.sin(a) * 1.5, 0.0))
        set_bone_world("Head", rot_world_deg=(7.0 - sniff * 3.0, 3.0 * math.sin(a * 0.5), 0.0))
        # Huge glossy golden-amber eyes looking slightly UP pleadingly at the user!
        set_bone_world("Eye_L", rot_world_deg=(-7.5, 0.0, 0.0))
        set_bone_world("Eye_R", rot_world_deg=(-7.5, 0.0, 0.0))
        # Droopy sad koala ears!
        set_ears(-30.0 + sniff * 2.5, -30.0 + sniff * 2.5, -15.0, -15.0, back_deg=4.0)
        # Chubby arms hanging softly down & tucked gently forward along belly!
        set_arm_l(-10.0, 20.0, -6.0, 12.0)
        set_arm_r(-10.0, 20.0, -6.0, 12.0)
        # Shimmering crystal teardrops + unmistakable sad downturned `︵` frown + puppy-dog `/ \` upper lids & furry brows!
        ts = 1.05 + 0.14 * math.sin(a * 3.0)
        set_bone_world("Tear_L", scale=(ts, ts, ts))
        set_bone_world("Tear_R", scale=(ts, ts, ts))
        set_sad_mouth(1.0)
        # Gentle puppy-dog `/ \` tilt on upper plush lids (only top-outer 22% of eye, keeping huge golden iris wide & soulful!)
        set_bone_world("EyelidTop_L", rot_world_deg=(24.0 + 54.0 * blink, 20.0 * (1.0 - blink), 0.0))
        set_bone_world("EyelidTop_R", rot_world_deg=(24.0 + 54.0 * blink, -20.0 * (1.0 - blink), 0.0))
        set_sk("brow_sad", 1.0)
        set_sk("mouth_frown_sad", 0.96 + 0.04 * math.sin(a * 8.0))
        set_sk("belly_breathe", 0.3 + 0.5 * sniff)

    record_clip("05_idle_sad", 4.5, anim_idle_sad)

    def anim_pet_happy(t, u, dur):
        env = math.sin(u * math.pi)
        purr = math.sin(t * 2.0 * math.pi * 2.5)
        set_bone_world("Root", loc_world=(0.0, 0.0, -0.014 * env))
        set_bone_world("Spine", rot_world_deg=(-6.0 * env, purr * 4.5 * env, 0.0), scale=(1.0 + 0.03 * env, 1.0 + 0.03 * env, 1.0 - 0.02 * env))
        set_bone_world("Head", rot_world_deg=(-12.0 * env, purr * 10.0 * env, purr * 6.0 * env))
        set_ears(-8.0 * env + purr * 5.0, -8.0 * env - purr * 5.0, back_deg=-10.0 * env)
        set_arm_l(22.0 * env, 10.0 * env)
        set_arm_r(22.0 * env, 10.0 * env)
        set_bone_world("Tail", rot_world_deg=(0.0, 0.0, math.sin(t * 22.0) * 28.0 * env))
        set_bone_world("EyelidTop_L", rot_world_deg=(54.0 * env, -6.0 * env, 0.0))
        set_bone_world("EyelidTop_R", rot_world_deg=(54.0 * env, 6.0 * env, 0.0))
        set_bone_world("EyelidBot_L", rot_world_deg=(-46.0 * env, 0.0, 0.0))
        set_bone_world("EyelidBot_R", rot_world_deg=(-46.0 * env, 0.0, 0.0))
        set_sk("smile_big", 0.95 * env)
        set_sk("brow_happy", 0.75 * env)
        set_sk("cheek_puff", 0.65 * env)
        set_sk("belly_breathe", 0.5 * env + 0.25 * purr * env)

    record_clip("06_react_pet_happy", 2.6, anim_pet_happy)

    def anim_tickle_laugh(t, u, dur):
        env = math.sin(u * math.pi)
        wiggle = math.sin(t * 20.0)
        kick = math.sin(t * 24.0)
        set_bone_world("Root", loc_world=(0.0, 0.0, abs(math.sin(t * 10.0)) * 0.052 * env))
        set_bone_world("Spine", rot_world_deg=(-8.0 * env, wiggle * 10.0 * env, wiggle * 9.0 * env))
        set_bone_world("Head", rot_world_deg=(-12.0 * env, -wiggle * 12.0 * env, wiggle * 8.0 * env))
        set_arm_l(44.0 * env + kick * 12.0 * env, 18.0 * env, 24.0 * env + kick * 14.0 * env, 12.0 * env)
        set_arm_r(44.0 * env - kick * 12.0 * env, 18.0 * env, 24.0 * env - kick * 14.0 * env, 12.0 * env)
        set_bone_world("Leg_L", rot_world_deg=(kick * 22.0 * env, 0.0, 0.0))
        set_bone_world("Leg_R", rot_world_deg=(-kick * 22.0 * env, 0.0, 0.0))
        set_ears(14.0 * env + wiggle * 16.0 * env, 14.0 * env - wiggle * 16.0 * env)
        set_bone_world("Tail", rot_world_deg=(0.0, 0.0, wiggle * 32.0 * env))
        set_bone_world("EyelidBot_L", rot_world_deg=(-46.0 * env, 0.0, 0.0))
        set_bone_world("EyelidBot_R", rot_world_deg=(-46.0 * env, 0.0, 0.0))
        set_bone_world("EyelidTop_L", rot_world_deg=(40.0 * env, 0.0, 0.0))
        set_bone_world("EyelidTop_R", rot_world_deg=(40.0 * env, 0.0, 0.0))
        set_happy_mouth(env)
        set_sk("smile_big", 1.0 * env)
        set_sk("mouth_open_laugh", (0.65 + 0.35 * abs(wiggle)) * env)
        set_sk("cheek_puff", 0.85 * env)
        set_sk("brow_happy", 0.9 * env)

    record_clip("07_react_tickle_laugh", 2.4, anim_tickle_laugh)

    def anim_poke_surprise(t, u, dur):
        hop = math.sin(min(1.0, u * 2.2) * math.pi) * 0.090 if u < 0.45 else 0.0
        tilt = math.sin(max(0.0, (u - 0.35) / 0.65) * math.pi)
        perk = math.sin(u * math.pi)
        set_bone_world("Root", loc_world=(0.0, 0.04 * perk, hop))
        set_bone_world("Spine", rot_world_deg=(-10.0 * (hop / 0.090 if hop > 0 else 0.0), 0.0, 0.0))
        set_bone_world("Head", rot_world_deg=(-6.0 * perk, 16.0 * tilt, 0.0))
        set_ears(22.0 * perk, 22.0 * perk, 10.0 * perk, 10.0 * perk)
        set_arm_l(42.0 * perk, 14.0 * perk, 22.0 * perk, 10.0 * perk)
        set_arm_r(42.0 * perk, 14.0 * perk, 22.0 * perk, 10.0 * perk)
        set_sk("mouth_ooh", 0.95 * perk)
        set_sk("brow_happy", 0.90 * perk)

    record_clip("08_react_poke_surprise", 1.6, anim_poke_surprise)

    def anim_feed_chomp(t, u, dur):
        if u < 0.62:
            cu = u / 0.62
            chomp = abs(math.sin(cu * 4.0 * math.pi))
            lean = math.sin(cu * math.pi)
            set_bone_world("Spine", rot_world_deg=(8.0 * lean, 0.0, 0.0))
            set_bone_world("Head", rot_world_deg=(6.0 * chomp, math.sin(cu * 6.0 * math.pi) * 5.0, 0.0))
            set_arm_l(28.0 * lean, 28.0 * lean, 22.0 * lean, 16.0 * lean)
            set_arm_r(28.0 * lean, 28.0 * lean, 22.0 * lean, 16.0 * lean)
            set_ears(12.0 * chomp, 12.0 * chomp)
            set_happy_mouth(chomp * 0.92)
            set_sk("mouth_open_laugh", 0.85 * chomp)
            set_sk("cheek_puff", 0.75 * (1.0 - chomp * 0.5) * lean)
            set_sk("smile_big", 0.55)
        else:
            ju = (u - 0.62) / 0.38
            jump = math.sin(ju * math.pi)
            set_bone_world("Root", loc_world=(0.0, 0.0, 0.100 * jump))
            set_arm_l(52.0 * jump, 18.0 * jump, 32.0 * jump, 14.0 * jump)
            set_arm_r(52.0 * jump, 18.0 * jump, 32.0 * jump, 14.0 * jump)
            set_ears(20.0 * jump, 20.0 * jump, 8.0 * jump, 8.0 * jump)
            set_bone_world("Tail", rot_world_deg=(0.0, 0.0, math.sin(ju * 16.0) * 28.0))
            set_bone_world("EyelidBot_L", rot_world_deg=(-36.0 * jump, 0.0, 0.0))
            set_bone_world("EyelidBot_R", rot_world_deg=(-36.0 * jump, 0.0, 0.0))
            set_happy_mouth(jump * 0.85)
            set_sk("smile_big", 1.0 * jump + 0.4 * (1.0 - jump))
            set_sk("brow_happy", 0.9 * jump)

    record_clip("09_react_feed_chomp", 2.6, anim_feed_chomp)

    def anim_comfort_heal(t, u, dur):
        heal = ease_in_out(u)
        sad = 1.0 - heal
        joy = ease_in_out(max(0.0, (u - 0.48) / 0.52))
        hop = math.sin(max(0.0, (u - 0.62) / 0.38) * math.pi) * 0.048
        set_bone_world("Root", loc_world=(0.0, 0.0, -0.054 * sad + hop))
        set_bone_world("Pelvis", rot_world_deg=(5.0 * sad, 0.0, 0.0))
        set_bone_world("Leg_L", loc_world=(0.016 * sad, -0.036 * sad, 0.018 * sad), rot_world_deg=(-58.0 * sad, 0.0, 14.0 * sad))
        set_bone_world("Leg_R", loc_world=(-0.016 * sad, -0.036 * sad, 0.018 * sad), rot_world_deg=(-58.0 * sad, 0.0, -14.0 * sad))
        set_bone_world("Spine", rot_world_deg=(12.0 * sad - 4.0 * joy, 0.0, 0.0))
        set_bone_world("Head", rot_world_deg=(6.5 * sad - 8.0 * joy, 8.0 * joy, 0.0))
        set_ears(-26.0 * sad + 16.0 * joy, -26.0 * sad + 16.0 * joy, -14.0 * sad + 8.0 * joy, -14.0 * sad + 8.0 * joy)
        set_arm_l(-10.0 * sad + 40.0 * joy, 22.0 * sad + 16.0 * joy, 24.0 * joy, 10.0 * joy)
        set_arm_r(-10.0 * sad + 40.0 * joy, 22.0 * sad + 16.0 * joy, 24.0 * joy, 10.0 * joy)
        set_sad_mouth(sad)
        set_happy_mouth(joy)
        ts = max(0.001, sad * 0.95)
        set_bone_world("Tear_L", scale=(ts, ts, ts))
        set_bone_world("Tear_R", scale=(ts, ts, ts))
        set_bone_world("EyelidBot_L", rot_world_deg=(-32.0 * joy, 0.0, 0.0))
        set_bone_world("EyelidBot_R", rot_world_deg=(-32.0 * joy, 0.0, 0.0))
        set_bone_world("Tail", rot_world_deg=(0.0, 0.0, math.sin(t * 16.0) * 24.0 * joy))
        set_sk("brow_sad", sad)
        set_sk("mouth_frown_sad", sad * 0.95)
        set_sk("smile_big", joy * 0.95)
        set_sk("brow_happy", joy * 0.85)
        set_sk("cheek_puff", joy * 0.55)

    record_clip("10_react_comfort_heal", 3.2, anim_comfort_heal)

    def anim_wave(t, u, dur):
        env = math.sin(u * math.pi)
        w = math.sin(u * 3.0 * 2.0 * math.pi) * 18.0 * env
        set_bone_world("Root", loc_world=(0.0, 0.0, 0.022 * env))
        set_bone_world("Spine", rot_world_deg=(-3.0 * env, 5.5 * env, 0.0))
        set_bone_world("Head", rot_world_deg=(-4.0 * env, 7.5 * env, -3.0 * env))
        # Viewer's LEFT arm (`Arm_R`) articulated zero-stretch wave matching ref_03_greet_wave.png!
        set_arm_r(56.0 * env + w * 0.28, 18.0 * env, 44.0 * env + w * 0.85, 16.0 * env)
        set_arm_l(6.0 * env, 4.0 * env)
        set_ears(14.0 * env, 14.0 * env, 5.0 * env, 5.0 * env)
        set_bone_world("Tail", rot_world_deg=(0.0, 0.0, math.sin(u * 14.0) * 20.0 * env))
        set_bone_world("EyelidBot_L", rot_world_deg=(-20.0 * env, 0.0, 0.0))
        set_bone_world("EyelidBot_R", rot_world_deg=(-20.0 * env, 0.0, 0.0))
        set_happy_mouth(env)
        set_sk("smile_big", 0.92 * env)
        set_sk("mouth_open_laugh", 0.75 * env)
        set_sk("brow_happy", 0.80 * env)

    record_clip("11_react_wave", 2.2, anim_wave)
    reset_pose()


def main():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=str(TRIPO_GLB))

    raw = max([o for o in bpy.context.scene.objects if o.type == 'MESH'], key=lambda o: len(o.data.vertices))
    for o in list(bpy.context.scene.objects):
        if o != raw:
            bpy.data.objects.remove(o, do_unlink=True)

    mat_w = raw.matrix_world.copy()
    raw.parent = None
    raw.matrix_world = Matrix.Identity(4)
    raw.data.transform(mat_w)
    raw.data.transform(Matrix.Rotation(-math.pi / 2.0, 4, 'Z'))

    verts = np.array([[v.co.x, v.co.y, v.co.z] for v in raw.data.vertices], dtype=np.float32)
    mins, maxs = verts.min(axis=0), verts.max(axis=0)
    scale = 1.0 / float(maxs[2] - mins[2])
    cx = float((mins[0] + maxs[0]) * 0.5)
    cy = float((mins[1] + maxs[1]) * 0.5)
    zmin = float(mins[2])
    # Normalize height=1.0, feet at Z=0, torso centered cleanly at Y=0 (compensating rear tail offset CY_SHIFT)
    raw.data.transform(Matrix.Translation((0.0, -CY_SHIFT, 0.0)) @ Matrix.Scale(scale, 4) @ Matrix.Translation((-cx, -cy, -zmin)))
    raw.data.update()
    raw.name = "MonsterBody"

    color_img = None
    for img in bpy.data.images:
        if "Color" in img.name:
            img.scale(2048, 2048)
            enhance_albedo_for_plush(img)
            img.filepath_raw = str(EXPORT_DIR / "monster_base_color.png")
            img.file_format = 'PNG'
            img.save()
            img.pack()
            color_img = img
        elif "Normal" in img.name or "ORM" in img.name:
            img.scale(1024, 1024)
            img.pack()

    # Weld duplicate UV-seam vertices cleanly
    bm_w = bmesh.new()
    bm_w.from_mesh(raw.data)
    bmesh.ops.remove_doubles(bm_w, verts=bm_w.verts, dist=2e-4)
    bm_w.to_mesh(raw.data)
    bm_w.free()
    raw.data.update()

    bpy.context.view_layer.objects.active = raw
    raw.select_set(True)
    dec = raw.modifiers.new("DecimateBody", 'DECIMATE')
    dec.ratio = 0.042
    bpy.ops.object.modifier_apply(modifier="DecimateBody")

    # Very light velvet smooth (new hero sculpt is already super clean!)
    raw_coords = np.array([[v.co.x, v.co.y, v.co.z] for v in raw.data.vertices], dtype=np.float32)
    raw_norms = np.array([[v.normal.x, v.normal.y, v.normal.z] for v in raw.data.vertices], dtype=np.float32)
    fur_m, _ = compute_fur_masks(raw_coords, raw_norms)
    vg_sm = raw.vertex_groups.new(name="_SmoothTmp")
    for vi, w in enumerate(fur_m):
        if w > 0.20:
            vg_sm.add([vi], float(min(1.0, w)), 'REPLACE')
    sm = raw.modifiers.new("SmoothPlush", 'SMOOTH')
    sm.factor = 0.45
    sm.iterations = 4
    sm.vertex_group = "_SmoothTmp"
    bpy.ops.object.modifier_apply(modifier="SmoothPlush")
    if "_SmoothTmp" in raw.vertex_groups:
        raw.vertex_groups.remove(raw.vertex_groups["_SmoothTmp"])
    bpy.ops.object.shade_smooth()
    raw.select_set(False)

    # Gently recess baked eye sockets so glossy 3D amber-gold eyeballs nestle seamlessly
    for v in raw.data.vertices:
        for ec in (EYE_L, EYE_R):
            d = (v.co - ec).length
            if d < EYE_RADIUS * 1.08:
                w = math.cos((d / (EYE_RADIUS * 1.08)) * math.pi * 0.5) ** 2
                v.co.y += 0.018 * w
    raw.data.update()

    body_mat = raw.data.materials[0]
    body_mat.name = "Mat_MonsterBody"
    bsdf = next((n for n in body_mat.node_tree.nodes if n.type == 'BSDF_PRINCIPLED'), None)
    if bsdf:
        for n in body_mat.node_tree.nodes:
            if n.type == 'NORMAL_MAP':
                n.inputs["Strength"].default_value = 0.18
        bsdf.inputs["Roughness"].default_value = 0.90
        if "Sheen Weight" in bsdf.inputs:
            bsdf.inputs["Sheen Weight"].default_value = 0.35

    b_coords = np.array([[v.co.x, v.co.y, v.co.z] for v in raw.data.vertices], dtype=np.float32)
    b_sn = smooth_vertex_normals(raw.data, passes=4)
    b_fur, b_blush = compute_fur_masks(b_coords, b_sn)
    ca_body = raw.data.color_attributes.new(name="Color", type='BYTE_COLOR', domain='CORNER')
    raw.data.color_attributes.active_color = ca_body
    for poly in raw.data.polygons:
        for li in poly.loop_indices:
            vi = raw.data.loops[li].vertex_index
            ca_body.data[li].color = (0.0, float(min(1.0, b_fur[vi])), float(b_blush[vi]), 1.0)

    fur_strand_img = bpy.data.images.load(str(OUT_DIR / "fur_strands.png"))
    fur_strand_img.pack()

    shells_obj, shells_anchors = build_36_shell_silky_plush(raw, color_img, fur_strand_img)

    arm, bone_names = build_armature()
    eye_img = generate_pixar_eye_texture(EXPORT_DIR / "eye_color.png", size=512)

    mat_eye = bpy.data.materials.new("Mat_WetEye")
    bsdf_e = mat_eye.node_tree.nodes["Principled BSDF"]
    tex_e = mat_eye.node_tree.nodes.new("ShaderNodeTexImage")
    tex_e.image = eye_img
    mat_eye.node_tree.links.new(tex_e.outputs["Color"], bsdf_e.inputs["Base Color"])
    bsdf_e.inputs["Roughness"].default_value = 0.03
    if "Coat Weight" in bsdf_e.inputs:
        bsdf_e.inputs["Coat Weight"].default_value = 1.0
        bsdf_e.inputs["Coat Roughness"].default_value = 0.015

    # Soft velvety mint matching the face fur (for blink lids)
    mat_lid = bpy.data.materials.new("Mat_Eyelid")
    bsdf_l = mat_lid.node_tree.nodes["Principled BSDF"]
    bsdf_l.inputs["Base Color"].default_value = (0.58, 0.84, 0.82, 1.0)
    bsdf_l.inputs["Roughness"].default_value = 0.92
    if "Sheen Weight" in bsdf_l.inputs:
        bsdf_l.inputs["Sheen Weight"].default_value = 0.70

    # Crystal-clear glossy translucent water tears with luminous specular glint!
    mat_tear = bpy.data.materials.new("Mat_TearDrop")
    if hasattr(mat_tear, "surface_render_method"):
        mat_tear.surface_render_method = 'BLENDED'
    bsdf_t = mat_tear.node_tree.nodes["Principled BSDF"]
    bsdf_t.inputs["Base Color"].default_value = (0.86, 0.97, 1.0, 1.0)
    bsdf_t.inputs["Roughness"].default_value = 0.0
    bsdf_t.inputs["IOR"].default_value = 1.333
    if "Transmission Weight" in bsdf_t.inputs:
        bsdf_t.inputs["Transmission Weight"].default_value = 0.72
    if "Specular IOR Level" in bsdf_t.inputs:
        bsdf_t.inputs["Specular IOR Level"].default_value = 1.0
    bsdf_t.inputs["Alpha"].default_value = 0.62
    if "Coat Weight" in bsdf_t.inputs:
        bsdf_t.inputs["Coat Weight"].default_value = 1.0
        bsdf_t.inputs["Coat Roughness"].default_value = 0.0
    if "Emission Color" in bsdf_t.inputs:
        bsdf_t.inputs["Emission Color"].default_value = (0.88, 0.97, 1.0, 1.0)
        bsdf_t.inputs["Emission Strength"].default_value = 0.35

    create_eyes_lids_tears("L", EYE_L, arm, mat_eye, mat_lid, mat_tear)
    create_eyes_lids_tears("R", EYE_R, arm, mat_eye, mat_lid, mat_tear)
    create_expressive_mouths(arm)

    # Zero-stretch Laplacian-smoothed skinning on MonsterBody -> exact KDTree transfer to all 36 fur shells!
    active_bones, body_wmat = compute_skinning_weights_array(b_coords, mesh=raw.data, smooth_passes=6)
    shells_wmat = transfer_weights_via_kdtree(b_coords, body_wmat, shells_anchors)

    morphed = [raw, shells_obj]
    for obj, anc, wmat in [(raw, b_coords, body_wmat), (shells_obj, shells_anchors, shells_wmat)]:
        apply_weight_matrix_to_object(obj, bone_names, active_bones, wmat)
        obj.parent = arm
        obj.modifiers.new("Armature", 'ARMATURE').object = arm
        add_shape_keys_from_anchors(obj, anc)

    bake_animations(arm, morphed)
    bpy.ops.wm.save_as_mainfile(filepath=str(OUT_DIR / "fluffy_monster_master.blend"))

    glb_out = EXPORT_DIR / "fluffy_monster.glb"
    bpy.ops.export_scene.gltf(
        filepath=str(glb_out),
        export_format='GLB',
        export_texcoords=True,
        export_normals=True,
        export_tangents=True,
        export_vertex_color='ACTIVE',
        export_all_vertex_colors=True,
        export_materials='EXPORT',
        export_image_format='JPEG',
        export_image_quality=90,
        export_skins=True,
        export_morph=True,
        export_morph_normal=False,
        export_animations=True,
        export_animation_mode='NLA_TRACKS',
        export_bake_animation=True,
        export_optimize_animation_size=True,
        export_yup=True,
    )
    print(f"[EXPORT v8 Zero-Stretch] Saved {glb_out} ({glb_out.stat().st_size / (1024*1024):.2f} MB)")

    # Reference-Matched Seamless Curved Warm Cream-Peach Infinity Cyclorama Studio!
    scene = bpy.context.scene
    scene.render.engine = 'BLENDER_EEVEE'
    scene.eevee.taa_render_samples = 64
    scene.render.resolution_x = 900
    scene.render.resolution_y = 900
    scene.view_settings.view_transform = 'AgX'
    scene.view_settings.look = 'AgX - Punchy'

    world = bpy.data.worlds.new("StudioWorld")
    scene.world = world
    wn = world.node_tree.nodes
    wn.clear()
    w_out = wn.new("ShaderNodeOutputWorld")
    w_bg = wn.new("ShaderNodeBackground")
    w_bg.inputs[0].default_value = (0.96, 0.86, 0.72, 1.0)
    w_bg.inputs[1].default_value = 0.85
    world.node_tree.links.new(w_bg.outputs[0], w_out.inputs[0])

    # Seamless curved L-cove infinity studio backdrop (eliminates ugly gray wall & sharp horizon line!)
    bm_cyc = bmesh.new()
    prof_pts = [(-3.0, 0.0), (1.0, 0.0)]
    curve_r = 1.6
    for k in range(1, 13):
        ang = (k / 12.0) * (math.pi * 0.5)
        prof_pts.append((1.0 + math.sin(ang) * curve_r, curve_r - math.cos(ang) * curve_r))
    prof_pts.append((1.0 + curve_r, 5.5))
    cyc_rows = []
    for py, pz in prof_pts:
        cyc_rows.append((bm_cyc.verts.new((-5.5, py, pz)), bm_cyc.verts.new((5.5, py, pz))))
    for k in range(len(cyc_rows) - 1):
        bm_cyc.faces.new((cyc_rows[k][0], cyc_rows[k][1], cyc_rows[k + 1][1], cyc_rows[k + 1][0]))
    cyc_mesh = bpy.data.meshes.new("StudioCyclorama")
    bm_cyc.to_mesh(cyc_mesh)
    bm_cyc.free()
    cyc_obj = bpy.data.objects.new("StudioCyclorama", cyc_mesh)
    scene.collection.objects.link(cyc_obj)
    bpy.context.view_layer.objects.active = cyc_obj
    cyc_obj.select_set(True)
    bpy.ops.object.shade_smooth()
    cyc_obj.select_set(False)

    mat_fl = bpy.data.materials.new("Mat_Floor")
    bsdf_fl = mat_fl.node_tree.nodes["Principled BSDF"]
    bsdf_fl.inputs["Base Color"].default_value = (0.96, 0.85, 0.71, 1.0)
    bsdf_fl.inputs["Roughness"].default_value = 0.94
    cyc_obj.data.materials.append(mat_fl)

    def add_area_light(name, loc, target, energy, size, color):
        ld = bpy.data.lights.new(name, type='AREA')
        ld.energy, ld.size, ld.color = energy, size, color
        lo = bpy.data.objects.new(name, ld)
        scene.collection.objects.link(lo)
        lo.location = loc
        lo.rotation_euler = (Vector(target) - Vector(loc)).to_track_quat('-Z', 'Y').to_euler()

    add_area_light("KeyWarm",  (1.4, -1.8, 1.75), (0, 0, 0.5), 118.0, 1.8, (1.0, 0.96, 0.89))
    add_area_light("FillCool", (-1.8, -1.3, 1.05), (0, 0, 0.5), 46.0, 2.2, (0.88, 0.95, 1.0))
    add_area_light("RimGold",  (-0.4, 1.65, 1.45), (0, 0, 0.55), 185.0, 1.4, (1.0, 0.95, 0.84))
    add_area_light("RimCool",  (0.95, 1.6, 1.25),  (0, 0, 0.55), 95.0, 1.3, (0.90, 0.98, 1.0))

    cam_d = bpy.data.cameras.new("RenderCam")
    cam_d.lens = 58
    cam = bpy.data.objects.new("RenderCam", cam_d)
    scene.collection.objects.link(cam)
    scene.camera = cam

    def activate_clip_frame(clip_name, frame, out_name, cam_pos=(0.0, -2.05, 0.54), target=(0.0, 0.0, 0.48)):
        for target_id in [arm] + [o.data.shape_keys for o in morphed]:
            for tr in target_id.animation_data.nla_tracks:
                tr.mute = (tr.name != clip_name)
        scene.frame_set(frame)
        cam.location = cam_pos
        cam.rotation_euler = (Vector(target) - cam.location).to_track_quat('-Z', 'Y').to_euler()
        scene.render.filepath = str(RENDER_DIR / out_name)
        bpy.ops.render.render(write_still=True)

    activate_clip_frame("02_idle_happy", 10, "verify_01_hero_happy.png", (0.14, -2.10, 0.54))
    activate_clip_frame("01_intro_peek_walk_greet", 78, "verify_02_side_peek.png", (0.0, -2.28, 0.54))
    activate_clip_frame("01_intro_peek_walk_greet", 336, "verify_03_greet_wave.png", (0.0, -2.14, 0.54))
    activate_clip_frame("05_idle_sad", 100, "verify_04_sad_tears.png", (0.06, -1.96, 0.49), target=(0.0, 0.0, 0.44))
    activate_clip_frame("02_idle_happy", 10, "verify_05_fur_closeup.png", (0.10, -1.12, 0.61), target=(0.01, -0.04, 0.57))
    print("[RENDERS v8 Zero-Stretch] All 5 renders saved!")


if __name__ == "__main__":
    main()
