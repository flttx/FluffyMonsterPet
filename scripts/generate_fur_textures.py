#!/usr/bin/env python3
"""
Generate an ultra-fine 1024x1024 seamless photorealistic plush/mohair fiber texture:
  - 90,000+ microscopic hair-thin tapered strands grouped into natural soft plush clumps
  - Per-strand height variation (some fine guard hairs extend further for soft halo!)
  - Per-strand subtle tonal warmth/value variation (woven plush yarn realism)
  - Companion fine fiber tangent-space normal map
Run with Blender's bundled Python (numpy).
"""
from __future__ import annotations

import struct
import zlib
from pathlib import Path
import numpy as np

OUT_DIR = Path("/Users/jupiter-mac/.gemini/antigravity/scratch/FluffyMonsterPet/assets/blender")
EXPORT_DIR = Path("/Users/jupiter-mac/.gemini/antigravity/scratch/FluffyMonsterPet/assets/android_export")
OUT_DIR.mkdir(parents=True, exist_ok=True)
EXPORT_DIR.mkdir(parents=True, exist_ok=True)


def write_png_rgba(path: Path, rgba: np.ndarray) -> None:
    h, w, c = rgba.shape
    assert c == 4 and rgba.dtype == np.uint8

    def chunk(tag: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(tag + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)

    raw = b"".join(b"\x00" + rgba[y].tobytes() for y in range(h))
    ihdr = struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0)
    png = (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", ihdr)
        + chunk(b"IDAT", zlib.compress(raw, level=6))
        + chunk(b"IEND", b"")
    )
    path.write_bytes(png)


def tileable_value_noise(size: int, grid: int, rng: np.random.Generator) -> np.ndarray:
    base = rng.random((grid, grid), dtype=np.float32)
    coords = np.linspace(0, grid, size, endpoint=False, dtype=np.float32)
    x0 = np.floor(coords).astype(np.int32) % grid
    x1 = (x0 + 1) % grid
    fx = coords - np.floor(coords)
    ux = fx * fx * fx * (fx * (fx * 6.0 - 15.0) + 10.0)
    y0, y1, uy = x0[:, None], x1[:, None], ux[:, None]
    nx0 = base[y0, x0[None, :]] * (1.0 - ux[None, :]) + base[y0, x1[None, :]] * ux[None, :]
    nx1 = base[y1, x0[None, :]] * (1.0 - ux[None, :]) + base[y1, x1[None, :]] * ux[None, :]
    return nx0 * (1.0 - uy) + nx1 * uy


def tileable_voronoi_clumps(size: int, cells: int, rng: np.random.Generator) -> tuple[np.ndarray, np.ndarray]:
    """Tileable soft Voronoi plush lock clumping field (distance to clump center + clump height)."""
    px = (np.arange(cells)[None, :] + rng.uniform(0.15, 0.85, (cells, cells))).astype(np.float32)
    py = (np.arange(cells)[:, None] + rng.uniform(0.15, 0.85, (cells, cells))).astype(np.float32)
    ch = rng.uniform(0.68, 1.0, (cells, cells)).astype(np.float32)

    gy, gx = np.mgrid[0:size, 0:size].astype(np.float32) * (cells / float(size))
    ix = np.floor(gx).astype(np.int32)
    iy = np.floor(gy).astype(np.int32)

    min_d2 = np.full((size, size), 1e9, dtype=np.float32)
    best_h = np.ones((size, size), dtype=np.float32)
    for dy in (-1, 0, 1):
        for dx in (-1, 0, 1):
            nx = (ix + dx) % cells
            ny = (iy + dy) % cells
            cx = px[ny, nx] + (ix + dx - nx)
            cy = py[ny, nx] + (iy + dy - ny)
            d2 = (gx - cx) ** 2 + (gy - cy) ** 2
            closer = d2 < min_d2
            min_d2 = np.where(closer, d2, min_d2)
            best_h = np.where(closer, ch[ny, nx], best_h)

    dist = np.sqrt(min_d2)
    # Soft peaked plush lock profile (tall in center of lock, tucked slightly between locks)
    clump_profile = np.clip(1.0 - dist * 0.85, 0.0, 1.0) ** 0.75 * best_h
    return clump_profile.astype(np.float32), best_h.astype(np.float32)


def generate_hd_plush_fur(size: int = 1024) -> None:
    rng = np.random.default_rng(2026)

    # 1. Natural plush lock clumping (soft organic groups of hairs)
    clump_macro, _ = tileable_voronoi_clumps(size, 22, rng)
    clump_mid, _ = tileable_voronoi_clumps(size, 48, rng)
    clump = 0.55 * clump_macro + 0.45 * clump_mid

    # 2. Vectorized microscopic hair-thin strand grid (true cellular hair cross-sections!)
    # Using a dense jittered Voronoi hair cell grid guarantees 100% uniform, zero-blob,
    # hair-thin tapered cylinders (~2.5-3.5 px radius in 1024x1024 = sub-millimeter fibers!)
    hair_dense, hair_h1 = tileable_voronoi_clumps(size, 180, rng)  # 32,400 dense undercoat fibers
    hair_fine, hair_h2 = tileable_voronoi_clumps(size, 280, rng)   # 78,400 ultra-fine guard fibers!

    # Each cell's distance -> sharp conical tapered fiber (broad at root, needle-fine at tip)
    # Random per-fiber max height creates wispy soft backlit guard hairs!
    f1 = np.clip((hair_dense ** 0.85) * (0.55 + 0.45 * hair_h1), 0.0, 1.0)
    f2 = np.clip((hair_fine ** 0.95) * (0.40 + 0.60 * hair_h2), 0.0, 1.0)

    # Combine dense velvety under-fibers + fine wispy guard hairs, shaped gently by plush clumps
    strand_height = np.maximum(f1 * 0.92, f2 * 1.05) * (0.62 + 0.48 * clump)
    # Boost contrast cleanly so tips taper smoothly from 0..1
    p995 = float(np.percentile(strand_height, 99.6))
    strand_height = np.clip(strand_height / max(p995, 1e-4), 0.0, 1.0)

    # Subtle per-fiber tonal variation (woven plush yarn realism)
    fiber_var = 0.5 * tileable_value_noise(size, 160, rng) + 0.5 * hair_h2

    # Pack fur_strands_hd.png:
    # R = tapered hair strand height (0..1)
    # G = soft clump lock field (0..1)
    # B = per-fiber subtle tonal variation (0..1)
    # A = 255
    rgba = np.zeros((size, size, 4), dtype=np.uint8)
    rgba[..., 0] = np.clip(strand_height * 255.0, 0, 255).astype(np.uint8)
    rgba[..., 1] = np.clip(clump * 255.0, 0, 255).astype(np.uint8)
    rgba[..., 2] = np.clip(fiber_var * 255.0, 0, 255).astype(np.uint8)
    rgba[..., 3] = 255

    for dest in (OUT_DIR / "fur_strands.png", EXPORT_DIR / "fur_strands.png"):
        write_png_rgba(dest, rgba)

    # Tangent-space fine fiber normal map (for velvety undercoat micro-shading)
    gx = (np.roll(strand_height, -1, axis=1) - np.roll(strand_height, 1, axis=1)) * 1.6
    gy = (np.roll(strand_height, -1, axis=0) - np.roll(strand_height, 1, axis=0)) * 1.6
    nx, ny, nz = -gx, -gy, np.ones_like(strand_height)
    inv_l = 1.0 / np.sqrt(nx * nx + ny * ny + nz * nz)
    n_rgba = np.zeros((size, size, 4), dtype=np.uint8)
    n_rgba[..., 0] = np.clip((nx * inv_l * 0.5 + 0.5) * 255.0, 0, 255).astype(np.uint8)
    n_rgba[..., 1] = np.clip((ny * inv_l * 0.5 + 0.5) * 255.0, 0, 255).astype(np.uint8)
    n_rgba[..., 2] = np.clip((nz * inv_l * 0.5 + 0.5) * 255.0, 0, 255).astype(np.uint8)
    n_rgba[..., 3] = 255
    for dest in (OUT_DIR / "fur_normal.png", EXPORT_DIR / "fur_normal.png"):
        write_png_rgba(dest, n_rgba)

    print(f"[FUR HD] Generated 1024x1024 micro-fiber plush maps ({size}x{size}, ~110k fibers/tile)")


if __name__ == "__main__":
    generate_hd_plush_fur(1024)
