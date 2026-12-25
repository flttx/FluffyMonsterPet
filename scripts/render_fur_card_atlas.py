#!/usr/bin/env python3
"""
Render an ultra-realistic 1024x1024 Plush Fur Lock Card Atlas in Blender 5.2 Cycles.
Improvements:
  - True cylindrical 3D hair strands with rich strand-by-strand specular & shadow depth
  - Soft feathered roots & wispy tapered tips (zero hard rectangular edges!)
  - 4 distinct luxury plush/mohair clump silhouettes (dense velvety, wavy mohair, fluffy ear tuft, downy face tuft)
"""
from __future__ import annotations

import math
from pathlib import Path

import bpy
import numpy as np
from mathutils import Vector

ROOT_DIR = Path("/Users/jupiter-mac/.gemini/antigravity/scratch/FluffyMonsterPet")
OUT_DIR = ROOT_DIR / "assets/blender"
EXPORT_DIR = ROOT_DIR / "assets/android_export"


def build_cylindrical_plush_clump(
    name: str,
    x_center: float,
    strip_w: float,
    n_strands: int,
    width_scale: float,
    curl_amp: float,
    clump_pull: float,
    seed: int,
) -> bpy.types.Object:
    """Build 3D curved cylindrical-shaded plush hair fibers with soft tapered roots & wispy tips."""
    rng = np.random.default_rng(seed)
    verts = []
    faces = []
    cols = []

    n_segs = 14
    for _ in range(n_strands):
        rx = float(np.clip(rng.normal(0.0, strip_w * 0.21), -strip_w * 0.42, strip_w * 0.42))
        rz = float(rng.uniform(0.0, 0.16))
        ry = float(rng.uniform(-0.045, 0.045))

        edge_t = abs(rx) / (strip_w * 0.43)
        length = float(rng.uniform(0.52, 0.94) * (1.0 - 0.34 * edge_t * edge_t))
        if rng.random() < 0.18:
            length = min(0.97 - rz, length * 1.15)

        freq = float(rng.uniform(1.4, 3.2))
        phase = float(rng.uniform(0.0, 2.0 * math.pi))
        splay = rx * float(rng.uniform(-0.30, 0.48)) * (1.0 - clump_pull * 0.7)
        clump_x = float(rng.normal(0.0, strip_w * 0.06)) * clump_pull
        base_rad = float(rng.uniform(0.0020, 0.0042) * width_scale)
        # Distinct per-fiber shading variation so individual strands read crisply!
        strand_val = float(rng.uniform(0.68, 1.06))
        depth_ao = 0.78 + 0.24 * ((0.045 - ry) / 0.09)  # front strands slightly brighter, back darker!

        base_v = len(verts)
        for s in range(n_segs + 1):
            t = s / float(n_segs)
            x = x_center + rx * (1.0 - clump_pull * (t ** 1.25) * 0.68) + clump_x * (t ** 1.3)
            x += splay * t + math.sin(t * freq * math.pi + phase) * curl_amp * (t ** 1.05)
            z = rz + t * length
            y = ry + math.cos(t * freq * math.pi + phase) * curl_amp * 0.45 * t

            # Taper at BOTH root (soft insertion) and needle-fine silky tip!
            root_taper = min(1.0, t / 0.09) if t < 0.09 else 1.0
            tip_taper = 1.0 - 0.90 * (t ** 1.3)
            rad = base_rad * root_taper * tip_taper

            # 3-vertex arched cross-section (left edge dark, center bright silky ridge, right edge medium)
            # -> gives true cylindrical 3D hair-fiber depth!
            ao_root = 0.26 + 0.74 * (t ** 0.58)
            c_mid = max(0.18, min(1.05, ao_root * strand_val * depth_ao))
            c_edge = c_mid * 0.72

            verts.append((x - rad, y + rad * 0.5, z))
            verts.append((x,       y - rad * 0.6, z))
            verts.append((x + rad, y + rad * 0.5, z))
            cols.append((c_edge, c_edge, c_edge, 1.0))
            cols.append((c_mid,  c_mid,  c_mid,  1.0))
            cols.append((c_edge, c_edge, c_edge, 1.0))

        for s in range(n_segs):
            r0 = base_v + s * 3
            r1 = r0 + 3
            faces.append((r0, r0 + 1, r1 + 1, r1))
            faces.append((r0 + 1, r0 + 2, r1 + 2, r1 + 1))

    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(verts, [], faces)
    mesh.update()
    ca = mesh.color_attributes.new(name="StrandAO", type='BYTE_COLOR', domain='CORNER')
    for p in mesh.polygons:
        for li, vi in zip(p.loop_indices, p.vertices):
            ca.data[li].color = cols[vi]
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    return obj


def main():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.engine = 'CYCLES'
    scene.cycles.device = 'CPU'
    scene.cycles.samples = 48
    scene.cycles.use_denoising = True
    scene.cycles.transparent_max_bounces = 16
    scene.render.resolution_x = 1024
    scene.render.resolution_y = 1024
    scene.render.film_transparent = True
    scene.render.image_settings.file_format = 'PNG'
    scene.render.image_settings.color_mode = 'RGBA'
    scene.view_settings.view_transform = 'Standard'

    mat = bpy.data.materials.new("SilkyPlushFiber")
    nt = mat.node_tree
    nt.nodes.clear()
    out_n = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Roughness"].default_value = 0.42
    if "Sheen Weight" in bsdf.inputs:
        bsdf.inputs["Sheen Weight"].default_value = 0.85
    vc = nt.nodes.new("ShaderNodeVertexColor")
    vc.layer_name = "StrandAO"
    nt.links.new(vc.outputs["Color"], bsdf.inputs["Base Color"])
    nt.links.new(bsdf.outputs["BSDF"], out_n.inputs["Surface"])

    world = bpy.data.worlds.new("AtlasWorld")
    scene.world = world
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs[0].default_value = (0.88, 0.90, 0.94, 1.0)
        bg.inputs[1].default_value = 0.35

    def add_light(name, loc, energy, size):
        ld = bpy.data.lights.new(name, type='AREA')
        ld.energy = energy
        ld.size = size
        lo = bpy.data.objects.new(name, ld)
        scene.collection.objects.link(lo)
        lo.location = loc
        lo.rotation_euler = (Vector((0.0, 0.0, 0.5)) - Vector(loc)).to_track_quat('-Z', 'Y').to_euler()

    add_light("Key",  (0.7, -1.6, 1.25), 55.0, 0.9)
    add_light("Fill", (-0.9, -1.4, 0.35), 22.0, 1.4)
    add_light("Rim",  (0.0, 1.1, 1.15),  85.0, 1.1)

    specs = [
        ("Clump0_DensePlush", -0.375, 0.23, 520, 1.05, 0.016, 0.40, 111),
        ("Clump1_WavyMohair", -0.125, 0.23, 460, 1.00, 0.028, 0.56, 222),
        ("Clump2_FluffyTuft",  0.125, 0.23, 380, 0.95, 0.032, 0.72, 333),
        ("Clump3_SoftDowny",   0.375, 0.23, 600, 0.88, 0.014, 0.30, 444),
    ]
    for spec in specs:
        obj = build_cylindrical_plush_clump(*spec)
        obj.data.materials.append(mat)

    cam_d = bpy.data.cameras.new("OrthoCam")
    cam_d.type = 'ORTHO'
    cam_d.ortho_scale = 1.0
    cam = bpy.data.objects.new("OrthoCam", cam_d)
    scene.collection.objects.link(cam)
    scene.camera = cam
    cam.location = (0.0, -1.5, 0.5)
    cam.rotation_euler = (math.radians(90.0), 0.0, 0.0)

    out_png = OUT_DIR / "fur_card_atlas.png"
    scene.render.filepath = str(out_png)
    bpy.ops.render.render(write_still=True)

    # Normalize & dilate RGB into transparent edges for clean mipmapping
    img = bpy.data.images.load(str(out_png))
    w, h = img.size
    arr = np.array(img.pixels[:], dtype=np.float32).reshape(h, w, 4)
    rgb = arr[..., :3].copy()
    alpha = arr[..., 3].copy()
    valid = alpha > 0.2
    if valid.any():
        p97 = float(np.percentile(rgb[valid], 97))
        if p97 > 0.05:
            rgb = np.clip(rgb * (0.98 / p97), 0.0, 1.0)
    mask = alpha > 0.04
    for _ in range(10):
        pad_rgb = np.pad(rgb, ((1, 1), (1, 1), (0, 0)), mode='edge')
        pad_m = np.pad(mask.astype(np.float32), ((1, 1), (1, 1)), mode='edge')
        num = (
            pad_rgb[:-2, 1:-1] * pad_m[:-2, 1:-1, None]
            + pad_rgb[2:, 1:-1] * pad_m[2:, 1:-1, None]
            + pad_rgb[1:-1, :-2] * pad_m[1:-1, :-2, None]
            + pad_rgb[1:-1, 2:] * pad_m[1:-1, 2:, None]
        )
        den = pad_m[:-2, 1:-1] + pad_m[2:, 1:-1] + pad_m[1:-1, :-2] + pad_m[1:-1, 2:]
        fill = (~mask) & (den > 0.5)
        rgb[fill] = num[fill] / den[fill, None]
        mask = mask | fill

    out_arr = np.concatenate([rgb, alpha[..., None]], axis=-1)
    img.pixels.foreach_set(out_arr.ravel())
    img.save()
    img.filepath_raw = str(EXPORT_DIR / "fur_card_atlas.png")
    img.save()
    print(f"[ATLAS v2] Saved cylindrical-shaded plush hair card atlas -> {out_png}")


if __name__ == "__main__":
    main()
