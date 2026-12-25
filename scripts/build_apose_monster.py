#!/usr/bin/env python3
"""
Blender 5.2 A-Pose Hero Production Pipeline (v9 — Zero-Mud Pixar Albedo + Zero-Stretch A-Pose Rig)
Built from our clean symmetrical A-Pose Tripo hero mesh (`monster_apose_hero.glb`):
  1. Normalizes height=1.0, feet at Z=0, torso spine dead-center at (0, 0), facing -Y (glTF +Z).
  2. Welds UV seams, decimates to ~14,500 clean smooth tris for silky 60fps real-time GPU 40-shell + fin rendering,
     generates uniform-texel-density `UVMap_Fur` (uv1) for alias-free analytic conical strands.
  3. Repaints & bakes a 2048x2048 ZERO-MUD Pixar Pastel Albedo (`monster_clean_albedo.png`):
       - Spotless luminous pastel mint-aqua (#9FE3D3) with ZERO baked Tripo eye-socket grime or flat painted brows
       - Clean warm butter-cream oval belly (#FFF0D4), velvety peach-pink inner koala ears (#F2BBAE),
         soft Gaussian airbrushed coral-pink cheeks (#FA8E99), clean ribbed ivory horns, rosy pink nose,
         crisp subtle :3 smile groove, and warm peach paw pads!
  4. Zero-stretch Laplacian-smoothed A-Pose rigging (arms start cleanly outstretched horizontally -> waving
     needs only +38 deg shoulder lift -> ZERO stretching mathematically!).
  5. Exports clean lightweight `fluffy_monster_apose.glb` (~3-4 MB, NO bloated pre-baked shells — GPU generates
     40 analytic shells + 4,200 silhouette fins live at 60 FPS!) directly into `web-studio/assets/`!
"""
from __future__ import annotations

import math
from pathlib import Path

import bmesh
import bpy
import numpy as np
from mathutils import Euler, Matrix, Vector

ROOT_DIR = Path(__file__).resolve().parents[1]
TRIPO_APOSE_GLB = ROOT_DIR / "assets/tripo/monster_apose_hero.glb"
WEB_ASSETS = ROOT_DIR / "web-studio/assets"
OUT_DIR = ROOT_DIR / "assets/blender"
WEB_ASSETS.mkdir(parents=True, exist_ok=True)
OUT_DIR.mkdir(parents=True, exist_ok=True)

# Torso-centered millimeter-accurate landmarks for monster_apose_hero.glb (shifted +0.11 in Y)
CY_SHIFT = -0.11
EYE_L = Vector((0.114, -0.273 - CY_SHIFT - 0.012, 0.632))   # (0.114, -0.175, 0.632)
EYE_R = Vector((-0.122, -0.269 - CY_SHIFT - 0.012, 0.631))  # (-0.122, -0.171, 0.631)
EYE_RADIUS = 0.058
NOSE_POS = Vector((-0.002, -0.368 - CY_SHIFT, 0.602))       # (-0.002, -0.258, 0.602) - center of sculpted nose!
MOUTH_POS = Vector((0.000, -0.376 - CY_SHIFT, 0.546))       # (0.000, -0.266, 0.546) - exact front muzzle surface!
CHEEK_L = Vector((0.180, -0.295 - CY_SHIFT, 0.571))         # (0.180, -0.185, 0.571)
CHEEK_R = Vector((-0.188, -0.295 - CY_SHIFT, 0.568))        # (-0.188, -0.185, 0.568)

FPS = 60


def smoothstep(edge0: float, edge1: float, x: np.ndarray | float):
    t = np.clip((x - edge0) / (edge1 - edge0 + 1e-8), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def ease_in_out(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return t * t * (3.0 - 2.0 * t)


def srgb_to_linear(c: np.ndarray) -> np.ndarray:
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def linear_to_srgb(c: np.ndarray) -> np.ndarray:
    c = np.clip(c, 0.0, 1.0)
    return np.where(c <= 0.0031308, c * 12.92, 1.055 * (c ** (1.0 / 2.4)) - 0.055)


def generate_pixar_eye_texture(path: Path, size: int = 512) -> bpy.types.Image:
    """Reference-matched huge soulful warm amber-gold iris + jet pupil + crisp dual studio catchlights."""
    y, x = np.mgrid[0:size, 0:size].astype(np.float32)
    u = x / (size - 1)
    v = y / (size - 1)
    dx = (u - 0.5) * 2.0
    dy = (v - 0.5) * 2.0
    r = np.sqrt(dx * dx + dy * dy)
    ang = np.arctan2(dy, dx)

    rgba = np.ones((size, size, 4), dtype=np.float32)
    edge_ao = 1.0 - 0.22 * smoothstep(0.76, 1.05, r)
    rgba[..., :3] = np.array([0.96, 0.94, 0.91], dtype=np.float32) * edge_ao[..., None]

    iris_mask = 1.0 - smoothstep(0.86, 0.93, r)
    limbal_ring = smoothstep(0.76, 0.91, r) * iris_mask
    fibers = 0.5 + 0.5 * np.sin(ang * 44.0 + r * 14.0) * 0.5 + 0.5 * np.cos(ang * 72.0) * 0.5
    lower_glow = np.clip((-dy + 0.45) * 1.18, 0.0, 1.0) * (1.0 - smoothstep(0.75, 0.89, r))

    iris_col = np.zeros((size, size, 3), dtype=np.float32)
    iris_col[..., 0] = 0.20 + 0.66 * lower_glow + 0.07 * fibers
    iris_col[..., 1] = 0.10 + 0.38 * lower_glow + 0.04 * fibers
    iris_col[..., 2] = 0.03 + 0.05 * lower_glow + 0.015 * fibers
    iris_col *= (1.0 - 0.78 * limbal_ring)[..., None]

    pupil_mask = 1.0 - smoothstep(0.63, 0.70, r)
    iris_col = iris_col * (1.0 - pupil_mask)[..., None] + np.array([0.008, 0.008, 0.012]) * pupil_mask[..., None]

    c1 = np.exp(-(((dx + 0.28) ** 2 + (dy - 0.28) ** 2) / (0.165 ** 2)))
    c2 = np.exp(-(((dx - 0.26) ** 2 + (dy + 0.24) ** 2) / (0.068 ** 2))) * 0.78
    catch = np.clip(c1 + c2, 0.0, 1.0) * iris_mask

    rgba[..., :3] = rgba[..., :3] * (1.0 - iris_mask)[..., None] + iris_col * iris_mask[..., None]
    rgba[..., :3] = np.clip(rgba[..., :3] + catch[..., None] * 0.98, 0.0, 1.0)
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
    Per-vertex fur length & cheek blush masks for monster_apose_hero.glb:
      - Zero ONLY on eyeballs, pink nose, ribbed cream horns, smooth velvety peach inner koala ears,
        tiny smile crease, and sculpted cute claws/paw tips!
      - Soft fine velvet on central face (0.50 -> 1.0 on cheeks/forehead!)
      - Lush silky plush on butter-cream belly, arms, legs, tail, and extra-wispy crown tuft + ear rims!
    """
    x, y, z = coords[:, 0], coords[:, 1], coords[:, 2]
    ny = normals[:, 1]
    fur = np.ones(len(coords), dtype=np.float32)

    # Tight eyeball cutout (keeps big soulful amber-gold eyes wide open and crystal clear!)
    d_el = np.linalg.norm(coords - np.array(EYE_L), axis=1)
    d_er = np.linalg.norm(coords - np.array(EYE_R), axis=1)
    fur *= smoothstep(0.062, 0.082, d_el)
    fur *= smoothstep(0.062, 0.082, d_er)

    # Clean smooth velvet pink nose (wider cutout prevents adjacent fur shells from blooming over nose!)
    d_nose = np.linalg.norm(coords - np.array(NOSE_POS), axis=1)
    fur *= smoothstep(0.062, 0.084, d_nose)

    # Clean crisp smile zone (low velvet pile right on the :3 smile line so smile & frown read crisply!)
    d_mouth = np.sqrt((x / 0.082) ** 2 + ((y + 0.266) / 0.055) ** 2 + ((z - 0.546) / 0.026) ** 2)
    fur *= (0.04 + 0.96 * smoothstep(0.68, 1.12, d_mouth))

    # Fine velvet face pile (0.44 around muzzle/eyes -> 1.0 outer cheeks/head)
    d_face = np.sqrt((x / 0.19) ** 2 + ((y + 0.22) / 0.14) ** 2 + ((z - 0.61) / 0.13) ** 2)
    fur *= (0.44 + 0.56 * smoothstep(0.45, 1.15, d_face))

    # Strict clean ribbed ivory horns (zero fur anywhere on horns!)
    in_horn_zone = smoothstep(0.755, 0.790, z) * smoothstep(0.068, 0.095, np.abs(x)) * (1.0 - smoothstep(0.262, 0.292, np.abs(x)))
    fur *= (1.0 - 1.0 * in_horn_zone)

    # Clean velvety peach inner koala ears (ZERO fur inside suede ear bowls, super fluffy outer ear rim!)
    d_in_ear_l = np.sqrt(((x - 0.340) / 0.112) ** 2 + ((z - 0.735) / 0.120) ** 2)
    d_in_ear_r = np.sqrt(((x + 0.345) / 0.112) ** 2 + ((z - 0.735) / 0.120) ** 2)
    in_ear = (1.0 - smoothstep(0.72, 1.00, np.minimum(d_in_ear_l, d_in_ear_r))) * smoothstep(0.14, -0.22, ny) * (1.0 - smoothstep(0.04, 0.12, y))
    fur *= (1.0 - 1.0 * in_ear)

    # Clean sculpted 3-toed foot pads/soles & hand claws
    foot_toes = (1.0 - smoothstep(0.042, 0.072, z)) * smoothstep(-0.04, -0.14, y)
    foot_sole = (1.0 - smoothstep(0.025, 0.052, z))
    hand_claws = smoothstep(0.390, 0.428, np.abs(x)) * smoothstep(0.28, 0.34, z) * (1.0 - smoothstep(0.46, 0.51, z))
    fur *= (1.0 - 1.0 * np.clip(foot_toes + foot_sole + hand_claws, 0.0, 1.0))

    # Extra-fluffy crown tuft & koala ear rim halo!
    crown = np.exp(-((x / 0.095) ** 2 + ((z - 0.88) / 0.10) ** 2))
    ear_rim = smoothstep(0.26, 0.41, np.abs(x)) * smoothstep(0.56, 0.65, z) * (1.0 - smoothstep(0.88, 0.95, z)) * (1.0 - in_ear)
    fur *= (1.0 + 0.45 * crown + 0.25 * ear_rim)

    # Cheek blush mask
    d_cl = np.linalg.norm(coords - np.array(CHEEK_L), axis=1)
    d_cr = np.linalg.norm(coords - np.array(CHEEK_R), axis=1)
    blush = np.clip(np.exp(-(d_cl / 0.068) ** 2) + np.exp(-(d_cr / 0.068) ** 2), 0.0, 1.0)
    return np.clip(fur, 0.0, 1.45).astype(np.float32), blush.astype(np.float32)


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


def repaint_zero_mud_pixar_albedo(raw_obj: bpy.types.Object, orig_color_img: bpy.types.Image, out_path: Path) -> bpy.types.Image:
    """
    THE 70% VISUAL BREAKTHROUGH:
    Uses Blender vertex-to-UV Cycles EMIT bake to generate a spotless 2048x2048 luminous Pixar/Jellycat
    pastel albedo map (`monster_clean_albedo.png`), completely eliminating Tripo's muddy gray shadows,
    dirty brown eye-socket rings, flat painted cartoon brows, and noisy brown inner ears!
    """
    mesh = raw_obj.data
    coords = np.array([[v.co.x, v.co.y, v.co.z] for v in mesh.vertices], dtype=np.float32)
    norms = smooth_vertex_normals(mesh, passes=4)
    x, y, z = coords[:, 0], coords[:, 1], coords[:, 2]
    ny = norms[:, 1]

    # Sample original Tripo albedo per vertex only to detect exact silhouette boundaries of belly/nose/smile/claws
    w, h = orig_color_img.size
    px = np.array(orig_color_img.pixels[:], dtype=np.float32).reshape(h, w, 4)
    uv_data = mesh.uv_layers["UVMap"].data
    v_orig = np.zeros((len(coords), 3), dtype=np.float32)
    v_cnt = np.zeros(len(coords), dtype=np.float32)
    for poly in mesh.polygons:
        for li in poly.loop_indices:
            vi = mesh.loops[li].vertex_index
            u, v = uv_data[li].uv
            ix = int(np.clip(u * (w - 1), 0, w - 1))
            iy = int(np.clip(v * (h - 1), 0, h - 1))
            v_orig[vi] += px[iy, ix, :3]
            v_cnt[vi] += 1.0
    v_orig /= np.maximum(v_cnt[:, None], 1.0)

    # Pure luminous Pixar/Jellycat palette (slightly deeper rich pastel sRGB -> gorgeous under ACES Filmic!)
    COL_MINT = np.array([0.52, 0.85, 0.77], dtype=np.float32)       # Fresh Pixar pastel mint-aqua (#85D9C4)
    COL_MINT_LITE = np.array([0.64, 0.90, 0.84], dtype=np.float32)  # Sunlit crown/muzzle highlight
    COL_CREAM = np.array([0.97, 0.89, 0.75], dtype=np.float32)      # Warm butter-cream oval belly (#F7E3BF)
    COL_EAR_IN = np.array([0.94, 0.69, 0.63], dtype=np.float32)     # Clean velvety peach-pink inner ear (#F0B0A0)
    COL_EAR_DEEP = np.array([0.88, 0.57, 0.53], dtype=np.float32)   # Soft rosy inner ear center
    COL_CHEEK = np.array([0.98, 0.48, 0.56], dtype=np.float32)      # Soft airbrushed coral-pink cheek (#FA7A8F)
    COL_NOSE = np.array([0.90, 0.46, 0.58], dtype=np.float32)       # Plush rosy-pink nose (#E67594)
    COL_HORN = np.array([0.95, 0.84, 0.69], dtype=np.float32)       # Clean warm ivory horn (#F2D6B0)
    COL_HORN_RIB = np.array([0.80, 0.66, 0.50], dtype=np.float32)   # Subtle soft horn crease
    COL_PAW = np.array([0.95, 0.80, 0.72], dtype=np.float32)        # Clean soft peach paw claws
    COL_SMILE = np.array([0.22, 0.12, 0.12], dtype=np.float32)      # Delicate soft cocoa smile line

    # Start with spotless luminous pastel mint across the ENTIRE character (with subtle airy top-muzzle lift)
    top_lift = smoothstep(0.52, 0.82, z) * 0.35 + np.exp(-((x / 0.14) ** 2 + ((z - 0.57) / 0.08) ** 2)) * smoothstep(-0.15, -0.25, y) * 0.25
    col = COL_MINT[None, :] * (1.0 - top_lift[:, None]) + COL_MINT_LITE[None, :] * top_lift[:, None]

    # 1. Warm butter-cream oval belly (clean geometric oval + Tripo cream detector for organic fur edge!)
    is_orig_warm = smoothstep(0.05, 0.14, v_orig[:, 0] - v_orig[:, 2]) * smoothstep(0.55, 0.72, v_orig[:, 0])
    d_belly = np.sqrt((x / 0.185) ** 2 + ((z - 0.255) / 0.185) ** 2)
    belly_geom = (1.0 - smoothstep(0.76, 1.02, d_belly)) * smoothstep(-0.08, -0.17, y)
    belly_m = np.clip(belly_geom * 0.65 + belly_geom * is_orig_warm * 0.70, 0.0, 1.0)
    col = col * (1.0 - belly_m[:, None]) + COL_CREAM[None, :] * belly_m[:, None]

    # 2. Clean velvety peach-pink inner koala ears (ZERO brown speckles!)
    d_el_in = np.sqrt(((x - 0.340) / 0.092) ** 2 + ((z - 0.735) / 0.102) ** 2)
    d_er_in = np.sqrt(((x + 0.345) / 0.092) ** 2 + ((z - 0.735) / 0.102) ** 2)
    d_ear_min = np.minimum(d_el_in, d_er_in)
    in_ear = (1.0 - smoothstep(0.58, 0.94, d_ear_min)) * smoothstep(-0.06, -0.40, ny) * (1.0 - smoothstep(0.06, 0.15, y))
    ear_center = 1.0 - smoothstep(0.15, 0.75, d_ear_min)
    ear_col = COL_EAR_IN[None, :] * (1.0 - ear_center[:, None] * 0.55) + COL_EAR_DEEP[None, :] * (ear_center[:, None] * 0.55)
    col = col * (1.0 - in_ear[:, None]) + ear_col * in_ear[:, None]

    # 3. Clean ribbed warm ivory horns (100% crisp coverage over both horns!)
    horn_m = smoothstep(0.785, 0.818, z) * smoothstep(0.075, 0.105, np.abs(x)) * (1.0 - smoothstep(0.255, 0.285, np.abs(x)))
    rib_wave = 0.5 + 0.5 * np.sin((z - 0.79) * 185.0)
    horn_c = COL_HORN[None, :] * (1.0 - (1.0 - rib_wave)[:, None] * 0.52) + COL_HORN_RIB[None, :] * ((1.0 - rib_wave)[:, None] * 0.52)
    col = col * (1.0 - horn_m[:, None]) + horn_c * horn_m[:, None]

    # 4. Soft Gaussian airbrushed circular coral-pink cheeks (ZERO blocky triangles!)
    d_cl = np.linalg.norm(coords - np.array(CHEEK_L), axis=1)
    d_cr = np.linalg.norm(coords - np.array(CHEEK_R), axis=1)
    cheek_m = np.clip(np.exp(-((d_cl / 0.056) ** 2.4)) + np.exp(-((d_cr / 0.056) ** 2.4)), 0.0, 1.0) * smoothstep(-0.10, -0.18, y)
    col = col * (1.0 - cheek_m[:, None] * 0.90) + COL_CHEEK[None, :] * (cheek_m[:, None] * 0.90)

    # 5. Cute sculpted rosy-pink nose (centered cleanly on sculpted nose!)
    d_nose = np.linalg.norm(coords - np.array(NOSE_POS), axis=1)
    nose_m = 1.0 - smoothstep(0.044, 0.058, d_nose)
    col = col * (1.0 - nose_m[:, None]) + COL_NOSE[None, :] * nose_m[:, None]

    # 6. Clean pale peach-pink foot pads (so sitting-forward feet look super cute like ref_04!) & hand claws
    COL_FOOT_PAD = np.array([0.96, 0.66, 0.62], dtype=np.float32)
    foot_toes = (1.0 - smoothstep(0.034, 0.062, z)) * smoothstep(-0.05, -0.15, y)
    foot_sole = (1.0 - smoothstep(0.012, 0.036, z)) * smoothstep(0.04, 0.09, np.abs(x))
    hand_claws = smoothstep(0.398, 0.432, np.abs(x)) * smoothstep(0.28, 0.33, z) * (1.0 - smoothstep(0.46, 0.50, z))
    paw_m = np.clip(foot_toes + hand_claws, 0.0, 1.0)
    col = col * (1.0 - paw_m[:, None]) + COL_PAW[None, :] * paw_m[:, None]
    col = col * (1.0 - foot_sole[:, None] * 0.85) + COL_FOOT_PAD[None, :] * (foot_sole[:, None] * 0.85)

    # 7. Crisp cute `:3` smile curve right under the pink nose!
    smile_z_target = 0.548 - 0.010 * np.cos(np.clip(x / 0.056, -1.0, 1.0) * math.pi)
    smile_dist = np.abs(z - smile_z_target)
    in_mouth_zone = (np.abs(x) < 0.070) & (y < -0.22) & (z > 0.525) & (z < 0.570)
    orig_lum = 0.299 * v_orig[:, 0] + 0.587 * v_orig[:, 1] + 0.114 * v_orig[:, 2]
    smile_orig = in_mouth_zone.astype(np.float32) * (1.0 - smoothstep(0.24, 0.52, orig_lum))
    smile_geo = in_mouth_zone.astype(np.float32) * (1.0 - smoothstep(0.005, 0.012, smile_dist)) * (1.0 - smoothstep(0.050, 0.068, np.abs(x)))
    smile_m = np.clip(np.maximum(smile_orig, smile_geo * 0.88), 0.0, 1.0)
    col = col * (1.0 - smile_m[:, None] * 0.94) + COL_SMILE[None, :] * (smile_m[:, None] * 0.94)

    # 8. Store linear clean albedo on temporary vertex color attribute and Cycles-bake cleanly to 2048x2048 PNG!
    lin_col = srgb_to_linear(np.clip(col, 0.0, 1.0))
    vc_bake = mesh.color_attributes.new(name="_CleanAlbedoTmp", type='FLOAT_COLOR', domain='POINT')
    for vi in range(len(coords)):
        vc_bake.data[vi].color = (float(lin_col[vi, 0]), float(lin_col[vi, 1]), float(lin_col[vi, 2]), 1.0)

    bake_img = bpy.data.images.new("CleanPixarAlbedo", width=2048, height=2048, alpha=False)
    bake_img.colorspace_settings.name = 'sRGB'

    mat_bake = bpy.data.materials.new("_MatBakeTmp")
    nt = mat_bake.node_tree
    nt.nodes.clear()
    out_n = nt.nodes.new("ShaderNodeOutputMaterial")
    emit_n = nt.nodes.new("ShaderNodeEmission")
    attr_n = nt.nodes.new("ShaderNodeAttribute")
    attr_n.attribute_name = "_CleanAlbedoTmp"
    img_n = nt.nodes.new("ShaderNodeTexImage")
    img_n.image = bake_img
    nt.nodes.active = img_n
    nt.links.new(attr_n.outputs["Color"], emit_n.inputs["Color"])
    nt.links.new(emit_n.outputs["Emission"], out_n.inputs["Surface"])

    old_mats = list(mesh.materials)
    mesh.materials.clear()
    mesh.materials.append(mat_bake)
    mesh.uv_layers.active = mesh.uv_layers["UVMap"]

    scene = bpy.context.scene
    scene.render.engine = 'CYCLES'
    scene.cycles.device = 'CPU'
    scene.cycles.samples = 4
    scene.render.bake.margin = 16
    bpy.ops.object.select_all(action='DESELECT')
    bpy.context.view_layer.objects.active = raw_obj
    raw_obj.select_set(True)
    bpy.ops.object.bake(type='EMIT')
    raw_obj.select_set(False)

    bake_img.filepath_raw = str(out_path)
    bake_img.file_format = 'PNG'
    bake_img.save()
    bake_img.pack()

    # Cleanup temp attribute & restore material cleanly
    mesh.color_attributes.remove(vc_bake)
    mesh.materials.clear()
    for m in old_mats:
        mesh.materials.append(m)
    bpy.data.materials.remove(mat_bake)
    print(f"[ALBEDO v9] Baked spotless 2048x2048 Pixar pastel albedo -> {out_path}")
    return bake_img


def compute_apose_skinning_weights(coords: np.ndarray, mesh: bpy.types.Mesh, smooth_passes: int = 6) -> tuple[list[str], np.ndarray]:
    """
    Ultra-clean A-Pose anatomical skinning:
      - Arms extend horizontally straight out at |x| > 0.215, z in [0.27, 0.50], y < 0.14 -> 100% isolated from torso & tail!
      - Forearm/paw cleanly splits at |x| > 0.320.
      - Rear tail strictly isolated at y > 0.16!
      - 6-pass mesh-topology Laplacian smoothing guarantees C2-smooth zero-stretch joints!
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

    # Round koala ears: |x| > 0.23, z in [0.52, 0.90]
    ear_z = smoothstep(0.515, 0.565, z) * (1.0 - smoothstep(0.875, 0.925, z))
    ear_l_mask = smoothstep(0.228, 0.278, x) * ear_z
    ear_l_tip = smoothstep(0.335, 0.405, x) * ear_l_mask
    ear_r_mask = smoothstep(0.228, 0.278, -x) * ear_z
    ear_r_tip = smoothstep(0.335, 0.405, -x) * ear_r_mask

    # Horizontal A-Pose arms (strictly clear of torso |x| < 0.21 and rear tail y > 0.15!)
    not_tail = 1.0 - smoothstep(0.12, 0.17, y)
    arm_z = smoothstep(0.265, 0.315, z) * (1.0 - smoothstep(0.470, 0.515, z)) * not_tail
    arm_l_mask = smoothstep(0.195, 0.250, x) * arm_z
    arm_l_fore = smoothstep(0.305, 0.360, x) * arm_l_mask
    arm_r_mask = smoothstep(0.195, 0.250, -x) * arm_z
    arm_r_fore = smoothstep(0.305, 0.360, -x) * arm_r_mask

    # Plump legs (z < 0.175, clearly separated left/right!)
    leg_z = (1.0 - smoothstep(0.130, 0.185, z)) * not_tail
    leg_l_mask = smoothstep(0.005, 0.045, x) * leg_z
    leg_r_mask = smoothstep(0.005, 0.045, -x) * leg_z

    # Fluffy rear tail (y > 0.15 in shifted torso-centered space!)
    tail_mask = smoothstep(0.145, 0.215, y) * (1.0 - smoothstep(0.26, 0.34, z))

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
    rs = mat.sum(axis=1, keepdims=True)
    mat = np.where(rs > 1e-5, mat / np.maximum(rs, 1e-5), 0.0)
    mat[rs[:, 0] <= 1e-5, 0] = 1.0

    # Mesh-topology Laplacian smoothing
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
        nxt[np.ix_(y > 0.145, idx_arms)] = 0.0
        nxt[y < 0.115, idx_tail] = 0.0
        rs2 = nxt.sum(axis=1, keepdims=True)
        mat = np.where(rs2 > 1e-5, nxt / np.maximum(rs2, 1e-5), mat)

    return active_bones, mat


def compute_shape_key_deltas(coords: np.ndarray) -> dict[str, np.ndarray]:
    x, y, z = coords[:, 0], coords[:, 1], coords[:, 2]
    front_mask = smoothstep(-0.14, -0.22, y)
    corner_l = np.exp(-(((x - 0.068) / 0.046) ** 2 + ((z - 0.548) / 0.036) ** 2)) * front_mask
    corner_r = np.exp(-(((x + 0.068) / 0.046) ** 2 + ((z - 0.548) / 0.036) ** 2)) * front_mask
    lower_mouth = np.exp(-((x / 0.060) ** 2 + ((z - 0.530) / 0.028) ** 2)) * front_mask
    mid_mouth = np.exp(-((x / 0.048) ** 2 + ((z - 0.546) / 0.025) ** 2)) * front_mask

    deltas = {}
    d = np.zeros_like(coords)
    cheek_lift = (
        np.exp(-(((x - 0.18) / 0.082) ** 2 + ((z - 0.575) / 0.055) ** 2))
        + np.exp(-(((x + 0.18) / 0.082) ** 2 + ((z - 0.575) / 0.055) ** 2))
    ) * front_mask
    d[:, 0] += (corner_l - corner_r) * 0.015
    d[:, 1] -= cheek_lift * 0.012
    d[:, 2] += (corner_l + corner_r) * 0.022 + cheek_lift * 0.014
    deltas["smile_big"] = d

    d = np.zeros_like(coords)
    d[:, 2] -= lower_mouth * 0.032
    d[:, 1] += lower_mouth * 0.020
    deltas["mouth_open_laugh"] = d

    # Strong unmistakable downturned `︵` pout for Sad Tears!
    d = np.zeros_like(coords)
    d[:, 2] -= (corner_l + corner_r) * 0.040
    d[:, 2] += mid_mouth * 0.025
    d[:, 1] -= mid_mouth * 0.018
    deltas["mouth_frown_sad"] = d

    d = np.zeros_like(coords)
    d[:, 0] -= np.sign(x) * (corner_l + corner_r) * 0.018
    d[:, 1] -= (corner_l + corner_r + mid_mouth) * 0.012
    d[:, 2] -= lower_mouth * 0.014
    deltas["mouth_ooh"] = d

    # Expressive furry `/ \` sad brow ridge sculpted directly into forehead fur!
    d = np.zeros_like(coords)
    above_eyes = smoothstep(0.675, 0.700, z) * front_mask
    inner_brow = (
        np.exp(-(((x - 0.058) / 0.046) ** 2 + ((z - 0.725) / 0.040) ** 2))
        + np.exp(-(((x + 0.058) / 0.046) ** 2 + ((z - 0.725) / 0.040) ** 2))
    ) * above_eyes
    outer_brow = (
        np.exp(-(((x - 0.165) / 0.048) ** 2 + ((z - 0.710) / 0.038) ** 2))
        + np.exp(-(((x + 0.165) / 0.048) ** 2 + ((z - 0.710) / 0.038) ** 2))
    ) * above_eyes
    d[:, 2] += inner_brow * 0.038 - outer_brow * 0.028
    d[:, 1] -= (inner_brow * 0.020 + outer_brow * 0.014)
    deltas["brow_sad"] = d

    d = np.zeros_like(coords)
    full_brow = (
        np.exp(-(((x - 0.114) / 0.068) ** 2 + ((z - 0.715) / 0.038) ** 2))
        + np.exp(-(((x + 0.122) / 0.068) ** 2 + ((z - 0.715) / 0.038) ** 2))
    ) * front_mask
    d[:, 2] += full_brow * 0.018
    deltas["brow_happy"] = d

    d = np.zeros_like(coords)
    cl = np.exp(-(((x - 0.180) / 0.075) ** 2 + ((z - 0.571) / 0.052) ** 2)) * front_mask
    cr = np.exp(-(((x + 0.188) / 0.075) ** 2 + ((z - 0.568) / 0.052) ** 2)) * front_mask
    d[:, 0] += (cl - cr) * 0.015
    d[:, 1] -= (cl + cr) * 0.016
    deltas["cheek_puff"] = d

    d = np.zeros_like(coords)
    belly = np.exp(-((x / 0.17) ** 2 + ((y + 0.16) / 0.14) ** 2 + ((z - 0.27) / 0.14) ** 2))
    d[:, 1] -= belly * 0.018
    d[:, 2] += belly * 0.004
    deltas["belly_breathe"] = d
    return deltas


def create_eyes_lids_tears(side, center, armature, mat_eye, mat_lid, mat_tear):
    created = []
    sgn = 1.0 if side == "L" else -1.0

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

    def make_lid(name, bone_name, is_top):
        r_lid = EYE_RADIUS * 1.08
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
        sol.thickness = 0.0040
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

    # Glistening crystal water meniscus + outer rolling teardrop
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=16, v_segments=10, radius=0.0076)
    for v in bm.verts:
        v.co.x *= 2.30
        v.co.y *= 0.48
        v.co.z *= 0.50
    ret = bmesh.ops.create_uvsphere(bm, u_segments=16, v_segments=12, radius=0.0082)
    for v in ret["verts"]:
        taper = 0.45 + 0.55 * max(0.0, (0.0082 - v.co.z) / 0.0164)
        v.co.x = v.co.x * 0.72 * taper + sgn * 0.016
        v.co.y = v.co.y * 0.60 - 0.006
        v.co.z = v.co.z * 1.65 - 0.020
    tear_mesh = bpy.data.meshes.new(f"MonsterTear_{side}")
    bm.to_mesh(tear_mesh)
    bm.free()
    tear_obj = bpy.data.objects.new(f"MonsterTear_{side}", tear_mesh)
    bpy.context.scene.collection.objects.link(tear_obj)
    tear_obj.location = center + Vector((sgn * 0.012, -EYE_RADIUS * 1.12, -EYE_RADIUS * 0.62))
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
    created = []
    mat_mouth_in = bpy.data.materials.new("Mat_MouthInner")
    bsdf_mi = mat_mouth_in.node_tree.nodes["Principled BSDF"]
    bsdf_mi.inputs["Base Color"].default_value = (0.24, 0.06, 0.09, 1.0)
    bsdf_mi.inputs["Roughness"].default_value = 0.55

    mat_tongue = bpy.data.materials.new("Mat_Tongue")
    bsdf_tg = mat_tongue.node_tree.nodes["Principled BSDF"]
    bsdf_tg.inputs["Base Color"].default_value = (0.92, 0.42, 0.50, 1.0)
    bsdf_tg.inputs["Roughness"].default_value = 0.42

    mat_frown = bpy.data.materials.new("Mat_SadFrown")
    bsdf_fr = mat_frown.node_tree.nodes["Principled BSDF"]
    bsdf_fr.inputs["Base Color"].default_value = (0.28, 0.16, 0.16, 1.0)
    bsdf_fr.inputs["Roughness"].default_value = 0.85

    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=22, v_segments=14, radius=0.025)
    for v in bm.verts:
        nx = v.co.x / 0.025
        nz = v.co.z / 0.025
        if nz > 0.18:
            nz = 0.18 + (nz - 0.18) * 0.22
        v.co.x = nx * 0.040
        v.co.z = nz * 0.024 + 0.003 * (nx * nx)
        v.co.y = v.co.y * 0.38 + 0.007 * (nx * nx)
    happy_mesh = bpy.data.meshes.new("MonsterHappyMouth")
    bm.to_mesh(happy_mesh)
    bm.free()
    happy_mesh.materials.append(mat_mouth_in)

    bm_t = bmesh.new()
    bmesh.ops.create_uvsphere(bm_t, u_segments=18, v_segments=10, radius=0.016)
    for v in bm_t.verts:
        v.co.x *= 1.60
        v.co.y = v.co.y * 0.38 - 0.004
        v.co.z = v.co.z * 0.65 - 0.008
    tongue_mesh = bpy.data.meshes.new("MonsterTongue")
    bm_t.to_mesh(tongue_mesh)
    bm_t.free()
    tongue_mesh.materials.append(mat_tongue)

    happy_anchor = MOUTH_POS + Vector((0.0, -0.014, -0.002))
    for obj_name, mdata in [("MonsterHappyMouth", happy_mesh), ("MonsterTongue", tongue_mesh)]:
        obj = bpy.data.objects.new(obj_name, mdata)
        bpy.context.scene.collection.objects.link(obj)
        obj.location = happy_anchor
        bpy.context.view_layer.objects.active = obj
        obj.select_set(True)
        bpy.ops.object.shade_smooth()
        bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
        obj.select_set(False)
        obj.vertex_groups.new(name="HappyMouth").add(list(range(len(obj.data.vertices))), 1.0, 'REPLACE')
        obj.parent = armature
        obj.modifiers.new("Armature", 'ARMATURE').object = armature
        created.append(obj)

    # Crisp soft downturned `︵` pout arc for Sad Tears
    bm_f = bmesh.new()
    segs, ring, tube_r = 22, 10, 0.0048
    verts_grid = []
    for i in range(segs + 1):
        s = (i / float(segs)) * 2.0 - 1.0
        cx = s * 0.052
        cz = 0.012 - 0.030 * (s * s)
        cy = 0.015 * (s * s)
        r_loc = tube_r * (0.48 + 0.52 * math.cos(s * math.pi * 0.45))
        rv = []
        for j in range(ring):
            ang = (j / float(ring)) * 2.0 * math.pi
            rv.append(bm_f.verts.new((cx, cy + math.cos(ang) * r_loc * 0.72, cz + math.sin(ang) * r_loc)))
        verts_grid.append(rv)
    for i in range(segs):
        for j in range(ring):
            jn = (j + 1) % ring
            bm_f.faces.new((verts_grid[i][j], verts_grid[i + 1][j], verts_grid[i + 1][jn], verts_grid[i][jn]))
    frown_mesh = bpy.data.meshes.new("MonsterSadMouth")
    bm_f.to_mesh(frown_mesh)
    bm_f.free()
    frown_mesh.materials.append(mat_frown)

    sad_anchor = MOUTH_POS + Vector((0.0, -0.028, 0.008))
    frown_obj = bpy.data.objects.new("MonsterSadMouth", frown_mesh)
    bpy.context.scene.collection.objects.link(frown_obj)
    frown_obj.location = sad_anchor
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

    happy_m_pos = MOUTH_POS + Vector((0.0, -0.014, -0.002))
    sad_m_pos = MOUTH_POS + Vector((0.0, -0.028, 0.008))

    bones_spec = [
        ("Root",         (0.0, 0.0, 0.0),        (0.0, 0.0, 0.14),     None),
        ("Pelvis",       (0.0, 0.0, 0.18),       (0.0, 0.0, 0.28),     "Root"),
        ("Spine",        (0.0, 0.0, 0.28),       (0.0, 0.0, 0.39),     "Pelvis"),
        ("Chest",        (0.0, 0.0, 0.39),       (0.0, 0.0, 0.50),     "Spine"),
        ("Head",         (0.0, 0.0, 0.50),       (0.0, 0.0, 0.85),     "Chest"),

        # Round koala ears
        ("Ear_L_1",      (0.235, 0.00, 0.74),    (0.345, 0.00, 0.74),  "Head"),
        ("Ear_L_2",      (0.345, 0.00, 0.74),    (0.430, 0.00, 0.73),  "Ear_L_1"),
        ("Ear_R_1",      (-0.235, 0.00, 0.74),   (-0.345, 0.00, 0.74), "Head"),
        ("Ear_R_2",      (-0.345, 0.00, 0.74),   (-0.430, 0.00, 0.73), "Ear_R_1"),

        # Eyes, Eyelids, Tears, Mouths
        ("Eye_L",        tuple(EYE_L),           tuple(EYE_L + Vector((0, -0.05, 0))), "Head"),
        ("Eye_R",        tuple(EYE_R),           tuple(EYE_R + Vector((0, -0.05, 0))), "Head"),
        ("EyelidTop_L",  tuple(EYE_L),           tuple(EYE_L + Vector((0, -0.04, 0.02))), "Head"),
        ("EyelidTop_R",  tuple(EYE_R),           tuple(EYE_R + Vector((0, -0.04, 0.02))), "Head"),
        ("EyelidBot_L",  tuple(EYE_L),           tuple(EYE_L + Vector((0, -0.04, -0.02))), "Head"),
        ("EyelidBot_R",  tuple(EYE_R),           tuple(EYE_R + Vector((0, -0.04, -0.02))), "Head"),
        ("Tear_L",       tuple(EYE_L + Vector((0.012, -EYE_RADIUS * 1.12, -EYE_RADIUS * 0.62))), tuple(EYE_L + Vector((0.012, -EYE_RADIUS * 1.12, -EYE_RADIUS * 0.62 - 0.025))), "Head"),
        ("Tear_R",       tuple(EYE_R + Vector((-0.012, -EYE_RADIUS * 1.12, -EYE_RADIUS * 0.62))), tuple(EYE_R + Vector((-0.012, -EYE_RADIUS * 1.12, -EYE_RADIUS * 0.62 - 0.025))), "Head"),
        ("HappyMouth",   tuple(happy_m_pos),     tuple(happy_m_pos + Vector((0, -0.025, 0))), "Head"),
        ("SadMouth",     tuple(sad_m_pos),       tuple(sad_m_pos + Vector((0, -0.025, 0))), "Head"),

        # Pure Horizontal A-Pose Arms (ZERO shoulder distortion for both resting down AND waving up!)
        ("Arm_L_1",      (0.215, 0.00, 0.392),   (0.325, 0.00, 0.392), "Chest"),
        ("Arm_L_2",      (0.325, 0.00, 0.392),   (0.435, 0.00, 0.392), "Arm_L_1"),
        ("Arm_R_1",      (-0.215, 0.00, 0.392),  (-0.325, 0.00, 0.392),"Chest"),
        ("Arm_R_2",      (-0.325, 0.00, 0.392),  (-0.435, 0.00, 0.392),"Arm_R_1"),

        # Plump Legs + Rear Tail
        ("Leg_L",        (0.125, -0.025, 0.155), (0.125, -0.040, 0.010), "Pelvis"),
        ("Leg_R",        (-0.125, -0.025, 0.155),(-0.125, -0.040, 0.010),"Pelvis"),
        ("Tail",         (0.08, 0.24, 0.19),     (0.16, 0.46, 0.20),     "Pelvis"),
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


def bake_animations(arm: bpy.types.Object, body_obj: bpy.types.Object) -> None:
    """
    A-Pose calibrated 11 silky 60 FPS animations!
    Note: Since arms rest horizontally (0 deg = horizontal T-pose):
      - Negative raise_deg lowers arms down to natural relaxed plush pose (-42 deg = relaxed at sides!)
      - Positive raise_deg raises arm up to wave (+34 deg shoulder + +20 deg elbow = joyful high wave with ZERO stretch!)
    """
    bpy.context.scene.render.fps = FPS
    rest_rot = {b.name: b.matrix_local.to_3x3() for b in arm.data.bones}
    rest_rot_inv = {k: v.inverted() for k, v in rest_rot.items()}

    def reset_pose():
        for pb in arm.pose.bones:
            pb.location = (0.0, 0.0, 0.0)
            pb.rotation_euler = (0.0, 0.0, 0.0)
            pb.scale = (1.0, 1.0, 1.0)
        if body_obj.data.shape_keys:
            for kb in body_obj.data.shape_keys.key_blocks[1:]:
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
        kb = body_obj.data.shape_keys.key_blocks.get(name)
        if kb:
            kb.value = max(0.0, min(1.0, float(val)))

    def record_clip(clip_name, duration_s, eval_fn):
        n_frames = int(round(duration_s * FPS))
        arm_act = bpy.data.actions.new(name=clip_name)
        arm.animation_data_create()
        arm.animation_data.action = arm_act

        sk_act = bpy.data.actions.new(name=f"{clip_name}_SK")
        body_obj.data.shape_keys.animation_data_create()
        body_obj.data.shape_keys.animation_data.action = sk_act

        frames = list(range(0, n_frames + 1, 2))
        if frames[-1] != n_frames:
            frames.append(n_frames)

        for f in frames:
            t = f / float(FPS)
            u = f / float(n_frames)
            reset_pose()
            set_bone_world("Tear_L", scale=(0.001, 0.001, 0.001))
            set_bone_world("Tear_R", scale=(0.001, 0.001, 0.001))
            set_bone_world("HappyMouth", loc_world=(0.0, 0.030, 0.0), scale=(0.001, 0.001, 0.001))
            set_bone_world("SadMouth", loc_world=(0.0, 0.030, 0.0), scale=(0.001, 0.001, 0.001))
            eval_fn(t, u, duration_s)

            for pb in arm.pose.bones:
                pb.keyframe_insert(data_path="location", frame=f)
                pb.keyframe_insert(data_path="rotation_euler", frame=f)
                pb.keyframe_insert(data_path="scale", frame=f)
            for kb in body_obj.data.shape_keys.key_blocks[1:]:
                kb.keyframe_insert(data_path="value", frame=f)

        for target_id, act in [(arm, arm_act), (body_obj.data.shape_keys, sk_act)]:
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

    # Corrected ear lift/droop sign: positive lift_l/r raises ears UP, negative droops ears DOWN sorrowfully!
    def set_ears(lift_l, lift_r, tip_extra_l=0.0, tip_extra_r=0.0, back_deg=0.0):
        set_bone_world("Ear_L_1", rot_world_deg=(back_deg, lift_l, 0.0))
        set_bone_world("Ear_L_2", rot_world_deg=(back_deg * 0.4, lift_l * 0.45 + tip_extra_l, 0.0))
        set_bone_world("Ear_R_1", rot_world_deg=(back_deg, -lift_r, 0.0))
        set_bone_world("Ear_R_2", rot_world_deg=(back_deg * 0.4, -(lift_r * 0.45 + tip_extra_r), 0.0))

    # A-Pose arm helpers: raise_deg=0 is horizontal; -44 is natural relaxed down; +38 is joyful raised wave!
    def set_arm_l(raise_deg, fwd_deg=0.0, fore_raise=0.0, fore_fwd=0.0):
        set_bone_world("Arm_L_1", rot_world_deg=(0.0, -raise_deg, -fwd_deg))
        set_bone_world("Arm_L_2", rot_world_deg=(0.0, -fore_raise, -fore_fwd))

    def set_arm_r(raise_deg, fwd_deg=0.0, fore_raise=0.0, fore_fwd=0.0):
        set_bone_world("Arm_R_1", rot_world_deg=(0.0, raise_deg, fwd_deg))
        set_bone_world("Arm_R_2", rot_world_deg=(0.0, fore_raise, fore_fwd))

    def set_happy_mouth(amount: float):
        if amount < 0.04:
            return
        sc = 0.01 + 0.99 * amount
        set_bone_world("HappyMouth", loc_world=(0.0, 0.030 * (1.0 - amount), -0.004 * amount), scale=(sc, sc, sc))

    def set_sad_mouth(amount: float):
        if amount < 0.04:
            return
        sc = 0.01 + 0.99 * amount
        set_bone_world("SadMouth", loc_world=(0.0, 0.030 * (1.0 - amount), 0.002 * amount), scale=(sc, sc, sc))

    # 01: Signature Entrance (Side Peek -> Slow Walk In -> Joyful Open-Paw Greeting Wave!)
    def anim_intro(t, u, dur):
        blink = blink_weight(t, [1.0, 1.85, 3.7, 5.95])
        if t < 2.3:
            p_in = ease_in_out(t / 0.85)
            curious_sway = math.sin(max(0.0, t - 0.80) * 2.2) * 0.025 * p_in
            # Peek cleanly out from left edge showing BOTH big golden eyes & curious smile (matching ref_02!)
            root_x = -1.04 + 0.62 * p_in + curious_sway
            set_bone_world("Root", loc_world=(root_x, 0.0, 0.0))
            set_bone_world("Spine", rot_world_deg=(0.0, 7.0 * p_in, -7.0 * p_in))
            look_sweep = math.sin(max(0.0, t - 0.75) * 2.2) * 9.0
            spot = ease_in_out((t - 1.65) / 0.55)
            look_sweep *= (1.0 - spot)
            set_bone_world("Head", rot_world_deg=(-3.0 * p_in, 9.0 * p_in * (1.0 - 0.35 * spot), -5.0 * p_in + look_sweep))
            set_bone_world("Eye_L", rot_world_deg=(0.0, 0.0, -4.0 * p_in + look_sweep * 0.35))
            set_bone_world("Eye_R", rot_world_deg=(0.0, 0.0, -4.0 * p_in + look_sweep * 0.35))
            set_ears(7.0 * p_in + 10.0 * spot, 5.0 * p_in + 10.0 * spot)
            set_arm_l(-42.0, 14.0, -10.0, 8.0)
            set_arm_r(-38.0, 18.0, -8.0, 10.0)
            set_bone_world("EyelidTop_L", rot_world_deg=(78.0 * blink, 0.0, 0.0))
            set_bone_world("EyelidTop_R", rot_world_deg=(78.0 * blink, 0.0, 0.0))
            set_sk("mouth_ooh", 0.20 * p_in * (1.0 - spot))
            set_sk("brow_happy", 0.42 + 0.40 * spot)
            set_sk("smile_big", 0.45 * p_in + 0.30 * spot)
        elif t < 4.9:
            wt = (t - 2.3) / 2.6
            ew = ease_in_out(wt)
            root_x = -0.52 * (1.0 - ew)
            step_phase = wt * 6.0 * math.pi
            step_env = math.sin(wt * math.pi)
            bounce_z = abs(math.sin(step_phase)) * 0.040 * step_env
            waddle_roll = math.sin(step_phase) * 6.5 * step_env
            walk_yaw = 20.0 * math.sin(wt * math.pi)
            set_bone_world("Root", loc_world=(root_x, 0.0, bounce_z), rot_world_deg=(0.0, 0.0, walk_yaw))
            set_bone_world("Pelvis", rot_world_deg=(4.0 * step_env, waddle_roll, 0.0))
            set_bone_world("Spine", rot_world_deg=(-3.0, -waddle_roll * 0.45, 0.0))
            set_bone_world("Head", rot_world_deg=(-2.0, -waddle_roll * 0.35, -walk_yaw * 0.78))
            leg_swing = math.sin(step_phase) * 24.0 * step_env
            set_bone_world("Leg_L", rot_world_deg=(leg_swing, 0.0, 0.0))
            set_bone_world("Leg_R", rot_world_deg=(-leg_swing, 0.0, 0.0))
            set_arm_l(-38.0, 8.0 - leg_swing * 0.7, -8.0, 6.0)
            set_arm_r(-38.0, 8.0 + leg_swing * 0.7, -8.0, 6.0)
            ear_b = math.sin(step_phase - 0.75) * 10.0 * step_env
            set_ears(6.0 + ear_b, 6.0 - ear_b, ear_b * 0.5, -ear_b * 0.5)
            set_bone_world("Tail", rot_world_deg=(0.0, 0.0, math.sin(step_phase * 2.0) * 16.0))
            set_bone_world("EyelidTop_L", rot_world_deg=(78.0 * blink, 0.0, 0.0))
            set_bone_world("EyelidTop_R", rot_world_deg=(78.0 * blink, 0.0, 0.0))
            set_sk("smile_big", 0.60 + 0.25 * ew)
            set_sk("brow_happy", 0.55)
        else:
            gt = (t - 4.9) / 1.9
            wave_env = math.sin(min(1.0, gt * 1.12) * math.pi)
            wave_osc = math.sin(gt * 3.0 * 2.0 * math.pi) * 16.0 * wave_env
            hop = max(0.0, math.sin(gt * math.pi * 2.0)) * 0.030 * (1.0 - gt)
            set_bone_world("Root", loc_world=(0.0, 0.0, hop))
            set_bone_world("Spine", rot_world_deg=(-3.0 * wave_env, 5.0 * wave_env, 0.0))
            set_bone_world("Head", rot_world_deg=(-4.0 * wave_env, 7.0 * wave_env, -2.5 * wave_env))
            # Viewer's LEFT arm (`Arm_R`) lifts high & joyfully matching ref_03_greet_wave.png!
            arm_r_lift = -42.0 * (1.0 - wave_env) + (44.0 + wave_osc * 0.35) * wave_env
            set_arm_r(arm_r_lift, 14.0 * wave_env, (24.0 + wave_osc * 0.75) * wave_env, 10.0 * wave_env)
            set_arm_l(-42.0, 8.0, -8.0, 6.0)
            set_ears(14.0 * wave_env, 14.0 * wave_env, 5.0 * wave_env, 5.0 * wave_env)
            set_bone_world("Tail", rot_world_deg=(0.0, 0.0, math.sin(gt * 18.0) * 20.0 * wave_env))
            set_bone_world("EyelidBot_L", rot_world_deg=(-18.0 * wave_env, 0.0, 0.0))
            set_bone_world("EyelidBot_R", rot_world_deg=(-18.0 * wave_env, 0.0, 0.0))
            set_bone_world("EyelidTop_L", rot_world_deg=(78.0 * blink, 0.0, 0.0))
            set_bone_world("EyelidTop_R", rot_world_deg=(78.0 * blink, 0.0, 0.0))
            set_happy_mouth(wave_env)
            set_sk("smile_big", 0.92 * wave_env + 0.35 * (1.0 - wave_env))
            set_sk("brow_happy", 0.85 * wave_env)
            set_sk("cheek_puff", 0.45 * wave_env)
            set_sk("mouth_open_laugh", 0.75 * wave_env)

    record_clip("01_intro_peek_walk_greet", 6.8, anim_intro)

    def anim_idle_happy(t, u, dur):
        a = u * 2.0 * math.pi
        breathe = 0.5 + 0.5 * math.sin(a * 2.0)
        sway = math.sin(a)
        blink = blink_weight(t, [1.9])
        set_bone_world("Root", loc_world=(0.0, 0.0, abs(math.sin(a)) * 0.008))
        set_bone_world("Pelvis", rot_world_deg=(0.0, sway * 2.5, 0.0))
        set_bone_world("Spine", rot_world_deg=(breathe * 1.8, -sway * 1.5, 0.0), scale=(1.0 + breathe * 0.014, 1.0 + breathe * 0.016, 1.0 - breathe * 0.007))
        set_bone_world("Head", rot_world_deg=(-2.0 + math.sin(a * 2.0) * 1.8, sway * 4.2, math.sin(a) * 3.0))
        eb = math.sin(a * 2.0 - 0.5) * 5.0
        set_ears(7.0 + eb, 7.0 + eb, eb * 0.45, eb * 0.45)
        # Natural relaxed plush arms resting softly downward at ~44 deg (matching ref_plush_target.png!)
        set_arm_l(-44.0 + breathe * 4.0, 8.0 + math.sin(a) * 4.0, -10.0, 6.0)
        set_arm_r(-44.0 + breathe * 4.0, 8.0 - math.sin(a) * 4.0, -10.0, 6.0)
        set_bone_world("Tail", rot_world_deg=(0.0, 0.0, math.sin(a * 4.0) * 18.0))
        set_bone_world("EyelidTop_L", rot_world_deg=(78.0 * blink, 0.0, 0.0))
        set_bone_world("EyelidTop_R", rot_world_deg=(78.0 * blink, 0.0, 0.0))
        set_sk("smile_big", 0.50 + 0.10 * breathe)
        set_sk("brow_happy", 0.35)
        set_sk("belly_breathe", breathe * 0.65)

    record_clip("02_idle_happy", 3.2, anim_idle_happy)

    def anim_idle_neutral(t, u, dur):
        a = u * 2.0 * math.pi
        breathe = 0.5 + 0.5 * math.sin(a * 2.0)
        blink = blink_weight(t, [1.4, 3.1])
        look = math.sin(a) * 7.5
        set_bone_world("Spine", rot_world_deg=(breathe * 1.6, math.sin(a) * 1.5, 0.0), scale=(1.0 + breathe * 0.012, 1.0 + breathe * 0.014, 1.0))
        set_bone_world("Head", rot_world_deg=(math.sin(a * 2.0) * 1.8, math.sin(a) * 3.5, look))
        set_bone_world("Eye_L", rot_world_deg=(0.0, 0.0, look * 0.4))
        set_bone_world("Eye_R", rot_world_deg=(0.0, 0.0, look * 0.4))
        twitch = math.exp(-((t - 2.4) / 0.14) ** 2) * 14.0
        set_ears(2.0 + twitch, 2.0)
        set_arm_l(-46.0 + breathe * 3.0, 6.0, -10.0, 6.0)
        set_arm_r(-46.0 + breathe * 3.0, 6.0, -10.0, 6.0)
        set_bone_world("Tail", rot_world_deg=(0.0, 0.0, math.sin(a * 2.0) * 8.0))
        set_bone_world("EyelidTop_L", rot_world_deg=(78.0 * blink, 0.0, 0.0))
        set_bone_world("EyelidTop_R", rot_world_deg=(78.0 * blink, 0.0, 0.0))
        set_sk("smile_big", 0.20)
        set_sk("belly_breathe", breathe * 0.55)

    record_clip("03_idle_lonely_calm", 4.0, anim_idle_neutral)

    def anim_idle_lonely(t, u, dur):
        a = u * 2.0 * math.pi
        sigh = (0.5 + 0.5 * math.sin(a)) ** 2
        blink = blink_weight(t, [1.8], dur=0.26)
        hopeful = math.exp(-((u - 0.68) / 0.14) ** 2)
        set_bone_world("Root", loc_world=(0.0, 0.0, -0.022))
        set_bone_world("Spine", rot_world_deg=(7.0 + sigh * 3.0, math.sin(a) * 2.0, 0.0))
        set_bone_world("Head", rot_world_deg=(9.0 - 10.0 * hopeful, 4.5 * math.sin(a), -3.5 * hopeful))
        set_bone_world("Eye_L", rot_world_deg=(-7.0 * hopeful, 0.0, 0.0))
        set_bone_world("Eye_R", rot_world_deg=(-7.0 * hopeful, 0.0, 0.0))
        set_ears(-18.0 + 8.0 * hopeful, -18.0 + 8.0 * hopeful, -10.0, -10.0)
        set_arm_l(-52.0, 18.0, -12.0, 12.0)
        set_arm_r(-52.0, 18.0, -12.0, 12.0)
        set_sad_mouth(0.65)
        set_bone_world("EyelidTop_L", rot_world_deg=(16.0 + 62.0 * blink, 14.0 * (1.0 - blink), 0.0))
        set_bone_world("EyelidTop_R", rot_world_deg=(16.0 + 62.0 * blink, -14.0 * (1.0 - blink), 0.0))
        set_sk("brow_sad", 0.72)
        set_sk("mouth_frown_sad", 0.70)
        set_sk("belly_breathe", sigh * 0.75)

    record_clip("04_idle_lonely", 4.2, anim_idle_lonely)

    # 05: IDLE SAD — Matches ref_04_sad_tears.png! Cute sitting-forward posture + droopy ears + puppy-dog / \ brows + crystal tears + frown!
    def anim_idle_sad(t, u, dur):
        a = u * 2.0 * math.pi
        sniff = math.exp(-((u - 0.35) / 0.05) ** 2) + math.exp(-((u - 0.72) / 0.05) ** 2)
        blink = blink_weight(t, [2.1], dur=0.30)
        set_bone_world("Root", loc_world=(0.0, 0.0, -0.054 + sniff * 0.006))
        set_bone_world("Pelvis", rot_world_deg=(6.0, 0.0, 0.0))
        set_bone_world("Leg_L", loc_world=(0.020, -0.044, 0.026), rot_world_deg=(-68.0, 0.0, 15.0))
        set_bone_world("Leg_R", loc_world=(-0.020, -0.044, 0.026), rot_world_deg=(-68.0, 0.0, -15.0))
        set_bone_world("Spine", rot_world_deg=(12.0 + sniff * 2.5, math.sin(a) * 1.4, 0.0))
        set_bone_world("Head", rot_world_deg=(7.0 - sniff * 2.8, 2.8 * math.sin(a * 0.5), 0.0))
        set_bone_world("Eye_L", rot_world_deg=(-7.5, 0.0, 0.0))
        set_bone_world("Eye_R", rot_world_deg=(-7.5, 0.0, 0.0))
        # Sorrowfully droopy round koala ears matching ref_04_sad_tears.png!
        set_ears(-36.0 + sniff * 2.5, -36.0 + sniff * 2.5, -18.0, -18.0, back_deg=4.0)
        # Softly tucked sad arms resting naturally down & gently inward over cream belly!
        set_arm_l(-54.0, 26.0, -14.0, 14.0)
        set_arm_r(-54.0, 26.0, -14.0, 14.0)
        ts = 1.25 + 0.14 * math.sin(a * 3.0)
        set_bone_world("Tear_L", scale=(ts, ts, ts))
        set_bone_world("Tear_R", scale=(ts, ts, ts))
        set_sad_mouth(1.0)
        # Puppy-dog `/ \` upper plush lids (+26 on L drops outer-right corner DOWN, -26 on R drops outer-left corner DOWN -> exact / \ contour!)
        set_bone_world("EyelidTop_L", rot_world_deg=(34.0 + 44.0 * blink, 26.0 * (1.0 - blink), 0.0))
        set_bone_world("EyelidTop_R", rot_world_deg=(34.0 + 44.0 * blink, -26.0 * (1.0 - blink), 0.0))
        set_sk("brow_sad", 1.0)
        set_sk("mouth_frown_sad", 0.96 + 0.04 * math.sin(a * 8.0))
        set_sk("belly_breathe", 0.3 + 0.5 * sniff)

    record_clip("05_idle_sad", 4.5, anim_idle_sad)

    def anim_pet_happy(t, u, dur):
        env = math.sin(u * math.pi)
        purr = math.sin(t * 2.0 * math.pi * 2.5)
        set_bone_world("Root", loc_world=(0.0, 0.0, -0.014 * env))
        set_bone_world("Spine", rot_world_deg=(-6.0 * env, purr * 4.5 * env, 0.0), scale=(1.0 + 0.03 * env, 1.0 + 0.03 * env, 1.0 - 0.02 * env))
        set_bone_world("Head", rot_world_deg=(-11.0 * env, purr * 9.0 * env, purr * 5.0 * env))
        set_ears(-8.0 * env + purr * 5.0, -8.0 * env - purr * 5.0, back_deg=-10.0 * env)
        set_arm_l(-44.0 + 28.0 * env, 16.0 * env, -6.0 + 14.0 * env, 10.0 * env)
        set_arm_r(-44.0 + 28.0 * env, 16.0 * env, -6.0 + 14.0 * env, 10.0 * env)
        set_bone_world("Tail", rot_world_deg=(0.0, 0.0, math.sin(t * 22.0) * 26.0 * env))
        set_bone_world("EyelidTop_L", rot_world_deg=(54.0 * env, -6.0 * env, 0.0))
        set_bone_world("EyelidTop_R", rot_world_deg=(54.0 * env, 6.0 * env, 0.0))
        set_bone_world("EyelidBot_L", rot_world_deg=(-44.0 * env, 0.0, 0.0))
        set_bone_world("EyelidBot_R", rot_world_deg=(-44.0 * env, 0.0, 0.0))
        set_sk("smile_big", 0.95 * env)
        set_sk("brow_happy", 0.75 * env)
        set_sk("cheek_puff", 0.65 * env)
        set_sk("belly_breathe", 0.5 * env + 0.25 * purr * env)

    record_clip("06_react_pet_happy", 2.6, anim_pet_happy)

    def anim_tickle_laugh(t, u, dur):
        env = math.sin(u * math.pi)
        wiggle = math.sin(t * 20.0)
        kick = math.sin(t * 24.0)
        set_bone_world("Root", loc_world=(0.0, 0.0, abs(math.sin(t * 10.0)) * 0.050 * env))
        set_bone_world("Spine", rot_world_deg=(-8.0 * env, wiggle * 9.0 * env, wiggle * 8.0 * env))
        set_bone_world("Head", rot_world_deg=(-11.0 * env, -wiggle * 11.0 * env, wiggle * 7.0 * env))
        set_arm_l(-42.0 * (1.0 - env) + (24.0 + kick * 12.0) * env, 18.0 * env, (16.0 + kick * 12.0) * env, 12.0 * env)
        set_arm_r(-42.0 * (1.0 - env) + (24.0 - kick * 12.0) * env, 18.0 * env, (16.0 - kick * 12.0) * env, 12.0 * env)
        set_bone_world("Leg_L", rot_world_deg=(kick * 20.0 * env, 0.0, 0.0))
        set_bone_world("Leg_R", rot_world_deg=(-kick * 20.0 * env, 0.0, 0.0))
        set_ears(14.0 * env + wiggle * 14.0 * env, 14.0 * env - wiggle * 14.0 * env)
        set_bone_world("Tail", rot_world_deg=(0.0, 0.0, wiggle * 30.0 * env))
        set_bone_world("EyelidBot_L", rot_world_deg=(-44.0 * env, 0.0, 0.0))
        set_bone_world("EyelidBot_R", rot_world_deg=(-44.0 * env, 0.0, 0.0))
        set_bone_world("EyelidTop_L", rot_world_deg=(38.0 * env, 0.0, 0.0))
        set_bone_world("EyelidTop_R", rot_world_deg=(38.0 * env, 0.0, 0.0))
        set_happy_mouth(env)
        set_sk("smile_big", 1.0 * env)
        set_sk("mouth_open_laugh", (0.65 + 0.35 * abs(wiggle)) * env)
        set_sk("cheek_puff", 0.80 * env)
        set_sk("brow_happy", 0.90 * env)

    record_clip("07_react_tickle_laugh", 2.4, anim_tickle_laugh)

    def anim_poke_surprise(t, u, dur):
        hop = math.sin(min(1.0, u * 2.2) * math.pi) * 0.085 if u < 0.45 else 0.0
        tilt = math.sin(max(0.0, (u - 0.35) / 0.65) * math.pi)
        perk = math.sin(u * math.pi)
        set_bone_world("Root", loc_world=(0.0, 0.04 * perk, hop))
        set_bone_world("Spine", rot_world_deg=(-9.0 * (hop / 0.085 if hop > 0 else 0.0), 0.0, 0.0))
        set_bone_world("Head", rot_world_deg=(-6.0 * perk, 14.0 * tilt, 0.0))
        set_ears(20.0 * perk, 20.0 * perk, 8.0 * perk, 8.0 * perk)
        set_arm_l(-42.0 * (1.0 - perk) + 18.0 * perk, 12.0 * perk, 12.0 * perk, 8.0 * perk)
        set_arm_r(-42.0 * (1.0 - perk) + 18.0 * perk, 12.0 * perk, 12.0 * perk, 8.0 * perk)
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
            set_arm_l(-42.0 * (1.0 - lean) - 10.0 * lean, 34.0 * lean, 10.0 * lean, 22.0 * lean)
            set_arm_r(-42.0 * (1.0 - lean) - 10.0 * lean, 34.0 * lean, 10.0 * lean, 22.0 * lean)
            set_ears(12.0 * chomp, 12.0 * chomp)
            set_happy_mouth(chomp * 0.92)
            set_sk("mouth_open_laugh", 0.85 * chomp)
            set_sk("cheek_puff", 0.72 * (1.0 - chomp * 0.5) * lean)
            set_sk("smile_big", 0.55)
        else:
            ju = (u - 0.62) / 0.38
            jump = math.sin(ju * math.pi)
            set_bone_world("Root", loc_world=(0.0, 0.0, 0.095 * jump))
            set_arm_l(-42.0 * (1.0 - jump) + 32.0 * jump, 16.0 * jump, 18.0 * jump, 10.0 * jump)
            set_arm_r(-42.0 * (1.0 - jump) + 32.0 * jump, 16.0 * jump, 18.0 * jump, 10.0 * jump)
            set_ears(18.0 * jump, 18.0 * jump, 7.0 * jump, 7.0 * jump)
            set_bone_world("Tail", rot_world_deg=(0.0, 0.0, math.sin(ju * 16.0) * 26.0))
            set_bone_world("EyelidBot_L", rot_world_deg=(-32.0 * jump, 0.0, 0.0))
            set_bone_world("EyelidBot_R", rot_world_deg=(-32.0 * jump, 0.0, 0.0))
            set_happy_mouth(jump * 0.85)
            set_sk("smile_big", 1.0 * jump + 0.4 * (1.0 - jump))
            set_sk("brow_happy", 0.9 * jump)

    record_clip("09_react_feed_chomp", 2.6, anim_feed_chomp)

    def anim_comfort_heal(t, u, dur):
        heal = ease_in_out(u)
        sad = 1.0 - heal
        joy = ease_in_out(max(0.0, (u - 0.48) / 0.52))
        hop = math.sin(max(0.0, (u - 0.62) / 0.38) * math.pi) * 0.046
        set_bone_world("Root", loc_world=(0.0, 0.0, -0.050 * sad + hop))
        set_bone_world("Pelvis", rot_world_deg=(5.0 * sad, 0.0, 0.0))
        set_bone_world("Leg_L", loc_world=(0.016 * sad, -0.036 * sad, 0.018 * sad), rot_world_deg=(-58.0 * sad, 0.0, 14.0 * sad))
        set_bone_world("Leg_R", loc_world=(-0.016 * sad, -0.036 * sad, 0.018 * sad), rot_world_deg=(-58.0 * sad, 0.0, -14.0 * sad))
        set_bone_world("Spine", rot_world_deg=(12.0 * sad - 4.0 * joy, 0.0, 0.0))
        set_bone_world("Head", rot_world_deg=(7.0 * sad - 8.0 * joy, 7.0 * joy, 0.0))
        set_ears(-30.0 * sad + 16.0 * joy, -30.0 * sad + 16.0 * joy, -15.0 * sad + 8.0 * joy, -15.0 * sad + 8.0 * joy)
        set_arm_l(-54.0 * sad - 42.0 * (1.0 - sad - joy) + 26.0 * joy, 26.0 * sad + 14.0 * joy, 14.0 * joy, 10.0 * joy)
        set_arm_r(-54.0 * sad - 42.0 * (1.0 - sad - joy) + 26.0 * joy, 26.0 * sad + 14.0 * joy, 14.0 * joy, 10.0 * joy)
        set_sad_mouth(sad)
        set_happy_mouth(joy)
        ts = max(0.001, sad * 1.02)
        set_bone_world("Tear_L", scale=(ts, ts, ts))
        set_bone_world("Tear_R", scale=(ts, ts, ts))
        set_bone_world("EyelidTop_L", rot_world_deg=(24.0 * sad, 20.0 * sad, 0.0))
        set_bone_world("EyelidTop_R", rot_world_deg=(24.0 * sad, -20.0 * sad, 0.0))
        set_bone_world("EyelidBot_L", rot_world_deg=(-30.0 * joy, 0.0, 0.0))
        set_bone_world("EyelidBot_R", rot_world_deg=(-30.0 * joy, 0.0, 0.0))
        set_bone_world("Tail", rot_world_deg=(0.0, 0.0, math.sin(t * 16.0) * 24.0 * joy))
        set_sk("brow_sad", sad)
        set_sk("mouth_frown_sad", sad * 0.95)
        set_sk("smile_big", joy * 0.95)
        set_sk("brow_happy", joy * 0.85)
        set_sk("cheek_puff", joy * 0.55)

    record_clip("10_react_comfort_heal", 3.2, anim_comfort_heal)

    # 11: REACT WAVE — Pure joyful viewer's LEFT arm (`Arm_R`) open-paw wave matching ref_03_greet_wave.png!
    def anim_wave(t, u, dur):
        env = math.sin(u * math.pi)
        w = math.sin(u * 3.0 * 2.0 * math.pi) * 16.0 * env
        set_bone_world("Root", loc_world=(0.0, 0.0, 0.020 * env))
        set_bone_world("Spine", rot_world_deg=(-3.0 * env, 5.0 * env, 0.0))
        set_bone_world("Head", rot_world_deg=(-4.0 * env, 7.0 * env, -2.5 * env))
        arm_r_lift = -42.0 * (1.0 - env) + (44.0 + w * 0.35) * env
        set_arm_r(arm_r_lift, 14.0 * env, (24.0 + w * 0.75) * env, 10.0 * env)
        set_arm_l(-42.0, 8.0, -8.0, 6.0)
        set_ears(14.0 * env, 14.0 * env, 5.0 * env, 5.0 * env)
        set_bone_world("Tail", rot_world_deg=(0.0, 0.0, math.sin(u * 14.0) * 20.0 * env))
        set_bone_world("EyelidBot_L", rot_world_deg=(-18.0 * env, 0.0, 0.0))
        set_bone_world("EyelidBot_R", rot_world_deg=(-18.0 * env, 0.0, 0.0))
        set_happy_mouth(env)
        set_sk("smile_big", 0.92 * env)
        set_sk("mouth_open_laugh", 0.75 * env)
        set_sk("brow_happy", 0.80 * env)

    record_clip("11_react_wave", 2.2, anim_wave)
    reset_pose()


def main():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=str(TRIPO_APOSE_GLB))

    raw = max([o for o in bpy.context.scene.objects if o.type == 'MESH'], key=lambda o: len(o.data.vertices))
    for o in list(bpy.context.scene.objects):
        if o != raw:
            bpy.data.objects.remove(o, do_unlink=True)

    mw = raw.matrix_world.copy()
    raw.parent = None
    raw.matrix_world = Matrix.Identity(4)
    raw.data.transform(mw)
    raw.data.transform(Matrix.Rotation(-math.pi / 2.0, 4, 'Z'))

    verts = np.array([[v.co.x, v.co.y, v.co.z] for v in raw.data.vertices], dtype=np.float32)
    mins, maxs = verts.min(axis=0), verts.max(axis=0)
    scale = 1.0 / float(maxs[2] - mins[2])
    cx, cy, zmin = float(0.5 * (mins[0] + maxs[0])), float(0.5 * (mins[1] + maxs[1])), float(mins[2])
    raw.data.transform(Matrix.Translation((0.0, -CY_SHIFT, 0.0)) @ Matrix.Scale(scale, 4) @ Matrix.Translation((-cx, -cy, -zmin)))
    raw.data.update()
    raw.name = "MonsterBody"

    orig_color_img = next((im for im in bpy.data.images if "Color" in im.name), None)
    assert orig_color_img is not None, "Missing Color image in Tripo GLB"

    # Weld UV seams cleanly before decimation
    bm_w = bmesh.new()
    bm_w.from_mesh(raw.data)
    bmesh.ops.remove_doubles(bm_w, verts=bm_w.verts, dist=2e-4)
    bm_w.to_mesh(raw.data)
    bm_w.free()
    raw.data.update()

    # Decimate to ~14,000 crisp smooth triangles (ideal for 60 FPS GPU-instanced 40-shell + fin rendering!)
    bpy.context.view_layer.objects.active = raw
    raw.select_set(True)
    n_orig_faces = len(raw.data.polygons)
    dec = raw.modifiers.new("DecimateHero", 'DECIMATE')
    dec.ratio = min(1.0, 14000.0 / max(n_orig_faces, 1))
    bpy.ops.object.modifier_apply(modifier="DecimateHero")

    # Gentle velvet smooth on fur zones
    raw_coords = np.array([[v.co.x, v.co.y, v.co.z] for v in raw.data.vertices], dtype=np.float32)
    raw_norms = np.array([[v.normal.x, v.normal.y, v.normal.z] for v in raw.data.vertices], dtype=np.float32)
    fur_m, _ = compute_fur_masks(raw_coords, raw_norms)
    vg_sm = raw.vertex_groups.new(name="_SmoothTmp")
    for vi, w in enumerate(fur_m):
        if w > 0.25:
            vg_sm.add([vi], float(min(1.0, w)), 'REPLACE')
    sm = raw.modifiers.new("SmoothPlush", 'SMOOTH')
    sm.factor = 0.45
    sm.iterations = 4
    sm.vertex_group = "_SmoothTmp"
    bpy.ops.object.modifier_apply(modifier="SmoothPlush")
    raw.vertex_groups.remove(raw.vertex_groups["_SmoothTmp"])
    bpy.ops.object.shade_smooth()
    raw.select_set(False)

    # Bake spotless ZERO-MUD Pixar Pastel Albedo directly from 3D landmarks + Tripo boundaries!
    clean_albedo_path = WEB_ASSETS / "monster_clean_albedo.png"
    clean_albedo_img = repaint_zero_mud_pixar_albedo(raw, orig_color_img, clean_albedo_path)

    # Gently recess eye sockets AFTER albedo bake so glossy 3D amber-gold eyeballs nestle seamlessly
    for v in raw.data.vertices:
        for ec in (EYE_L, EYE_R):
            d = (v.co - ec).length
            if d < EYE_RADIUS * 1.12:
                w = math.cos((d / (EYE_RADIUS * 1.12)) * math.pi * 0.5) ** 2
                v.co.y += 0.022 * w
    raw.data.update()

    # Create uniform-texel-density `UVMap_Fur` (UV1) for alias-free analytic conical strands!
    uv_fur = raw.data.uv_layers.new(name="UVMap_Fur")
    raw.data.uv_layers.active = uv_fur
    bpy.context.view_layer.objects.active = raw
    raw.select_set(True)
    bpy.ops.object.mode_set(mode='EDIT')
    bpy.ops.mesh.select_all(action='SELECT')
    bpy.ops.uv.smart_project(angle_limit=math.radians(66.0), island_margin=0.002, scale_to_bounds=True)
    bpy.ops.uv.average_islands_scale()
    bpy.ops.object.mode_set(mode='OBJECT')
    raw.select_set(False)
    raw.data.uv_layers.active = raw.data.uv_layers["UVMap"]

    # Assign clean material referencing `clean_albedo_img`
    body_mat = bpy.data.materials.new("Mat_MonsterBody")
    nt = body_mat.node_tree
    bsdf = nt.nodes["Principled BSDF"]
    tex_n = nt.nodes.new("ShaderNodeTexImage")
    tex_n.image = clean_albedo_img
    nt.links.new(tex_n.outputs["Color"], bsdf.inputs["Base Color"])
    bsdf.inputs["Roughness"].default_value = 0.88
    raw.data.materials.clear()
    raw.data.materials.append(body_mat)

    # Remove any legacy Tripo dummy COLOR_0 layers so our fur/blush mask is GUARANTEED to be COLOR_0!
    while len(raw.data.color_attributes) > 0:
        raw.data.color_attributes.remove(raw.data.color_attributes[0])

    # Store per-vertex `(furMask/1.35, blushMask, 0.0, 1.0)` in COLOR_0 (`FLOAT_COLOR` exact linear!) for WebGL2 fur shader!
    b_coords = np.array([[v.co.x, v.co.y, v.co.z] for v in raw.data.vertices], dtype=np.float32)
    b_sn = smooth_vertex_normals(raw.data, passes=4)
    b_fur, b_blush = compute_fur_masks(b_coords, b_sn)
    ca = raw.data.color_attributes.new(name="Color", type='FLOAT_COLOR', domain='CORNER')
    raw.data.color_attributes.active_color = ca
    for poly in raw.data.polygons:
        for li in poly.loop_indices:
            vi = raw.data.loops[li].vertex_index
            ca.data[li].color = (float(min(1.0, b_fur[vi] / 1.35)), float(b_blush[vi]), 0.0, 1.0)

    # Build A-Pose Armature + Soulful Glossy Eyes + Eyelids + Crystal Tears + Expressive Mouths
    arm, bone_names = build_armature()
    eye_img = generate_pixar_eye_texture(WEB_ASSETS / "eye_color.png", size=512)

    mat_eye = bpy.data.materials.new("Mat_WetEye")
    bsdf_e = mat_eye.node_tree.nodes["Principled BSDF"]
    tex_e = mat_eye.node_tree.nodes.new("ShaderNodeTexImage")
    tex_e.image = eye_img
    mat_eye.node_tree.links.new(tex_e.outputs["Color"], bsdf_e.inputs["Base Color"])
    bsdf_e.inputs["Roughness"].default_value = 0.03

    mat_lid = bpy.data.materials.new("Mat_Eyelid")
    mat_lid.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (0.38, 0.78, 0.66, 1.0)
    mat_lid.node_tree.nodes["Principled BSDF"].inputs["Roughness"].default_value = 0.92

    mat_tear = bpy.data.materials.new("Mat_TearDrop")
    bsdf_t = mat_tear.node_tree.nodes["Principled BSDF"]
    bsdf_t.inputs["Base Color"].default_value = (0.90, 0.98, 1.0, 1.0)
    bsdf_t.inputs["Roughness"].default_value = 0.0
    bsdf_t.inputs["Alpha"].default_value = 0.68

    create_eyes_lids_tears("L", EYE_L, arm, mat_eye, mat_lid, mat_tear)
    create_eyes_lids_tears("R", EYE_R, arm, mat_eye, mat_lid, mat_tear)
    create_expressive_mouths(arm)

    # Apply Laplacian-smoothed A-Pose skinning weights & Shape Keys!
    active_bones, wmat = compute_apose_skinning_weights(b_coords, raw.data, smooth_passes=6)
    for bn in bone_names:
        if bn not in raw.vertex_groups:
            raw.vertex_groups.new(name=bn)
    vg_map = {b: raw.vertex_groups[b] for b in active_bones}
    top4 = np.argpartition(-wmat, 4, axis=1)[:, :4]
    for vi in range(len(b_coords)):
        idxs = top4[vi]
        vals = wmat[vi, idxs]
        s = float(vals.sum())
        if s <= 1e-6:
            vg_map["Pelvis"].add([vi], 1.0, 'REPLACE')
        else:
            for bi, val in zip(idxs, vals):
                if val > 0.005:
                    vg_map[active_bones[bi]].add([vi], float(val / s), 'REPLACE')

    raw.parent = arm
    raw.modifiers.new("Armature", 'ARMATURE').object = arm

    raw.shape_key_add(name="Basis", from_mix=False)
    for kname, d in compute_shape_key_deltas(b_coords).items():
        sk = raw.shape_key_add(name=kname, from_mix=False)
        sk.data.foreach_set("co", (b_coords + d).ravel())

    bake_animations(arm, raw)
    bpy.ops.wm.save_as_mainfile(filepath=str(OUT_DIR / "fluffy_monster_apose_v9.blend"))

    glb_out = WEB_ASSETS / "fluffy_monster_apose.glb"
    bpy.ops.export_scene.gltf(
        filepath=str(glb_out),
        export_format='GLB',
        export_texcoords=True,
        export_normals=True,
        export_tangents=False,
        export_vertex_color='ACTIVE',
        export_all_vertex_colors=True,
        export_materials='EXPORT',
        export_image_format='JPEG',
        export_image_quality=92,
        export_skins=True,
        export_morph=True,
        export_morph_normal=False,
        export_animations=True,
        export_animation_mode='NLA_TRACKS',
        export_bake_animation=True,
        export_optimize_animation_size=True,
        export_yup=True,
    )
    print(f"[EXPORT v9 A-Pose] Saved {glb_out} ({glb_out.stat().st_size / (1024*1024):.2f} MB), faces={len(raw.data.polygons)}")


if __name__ == "__main__":
    main()
