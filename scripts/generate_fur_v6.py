#!/usr/bin/env python3
from __future__ import annotations
import struct, zlib
from pathlib import Path
import numpy as np

OUT_DIR = Path("/Users/jupiter-mac/.gemini/antigravity/scratch/FluffyMonsterPet/assets/blender")
EXPORT_DIR = Path("/Users/jupiter-mac/.gemini/antigravity/scratch/FluffyMonsterPet/assets/android_export")

def write_png_rgba(path: Path, rgba: np.ndarray) -> None:
    h, w, c = rgba.shape
    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
    raw = b"".join(b"\x00" + rgba[y].tobytes() for y in range(h))
    ihdr = struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0)
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b""))

def tileable_voronoi(size: int, cells: int, rng: np.random.Generator):
    px = (np.arange(cells)[None, :] + rng.uniform(0.12, 0.88, (cells, cells))).astype(np.float32)
    py = (np.arange(cells)[:, None] + rng.uniform(0.12, 0.88, (cells, cells))).astype(np.float32)
    ch = rng.uniform(0.45, 1.0, (cells, cells)).astype(np.float32)
    gy, gx = np.mgrid[0:size, 0:size].astype(np.float32) * (cells / float(size))
    ix, iy = np.floor(gx).astype(np.int32), np.floor(gy).astype(np.int32)
    min_d2 = np.full((size, size), 1e9, dtype=np.float32)
    best_h = np.ones((size, size), dtype=np.float32)
    for dy in (-1, 0, 1):
        for dx in (-1, 0, 1):
            nx, ny = (ix + dx) % cells, (iy + dy) % cells
            cx = px[ny, nx] + (ix + dx - nx)
            cy = py[ny, nx] + (iy + dy - ny)
            d2 = (gx - cx) ** 2 + (gy - cy) ** 2
            closer = d2 < min_d2
            min_d2 = np.where(closer, d2, min_d2)
            best_h = np.where(closer, ch[ny, nx], best_h)
    dist = np.sqrt(min_d2)
    return np.clip(1.0 - dist * 1.05, 0.0, 1.0).astype(np.float32), best_h

def main(size: int = 1024):
    rng = np.random.default_rng(202606)
    # Soft organic plush micro-clumping (subtle natural groupings like ref_plush_target.png)
    clump, _ = tileable_voronoi(size, 36, rng)
    clump = 0.72 + 0.32 * (clump ** 0.6)

    # Dense silky under-fur (220x220 = 48,400 hairs) + ultra-fine guard hairs (360x360 = 129,600 needle hairs!)
    d1, h1 = tileable_voronoi(size, 220, rng)
    d2, h2 = tileable_voronoi(size, 360, rng)

    # Smooth needle-fine tapered profiles; sparse tall wispy guard hairs reach 1.0 for backlit halo!
    under = (d1 ** 0.78) * (0.48 + 0.42 * h1)
    # Guard hairs: ~20% tall wispy strands reaching all the way to the outermost shell!
    guard_boost = np.where(h2 > 0.82, 1.18, 0.85)
    guard = (d2 ** 0.92) * (0.36 + 0.64 * h2) * guard_boost

    strand_h = np.maximum(under, guard) * clump
    p997 = float(np.percentile(strand_h, 99.7))
    strand_h = np.clip(strand_h / max(p997, 1e-4), 0.0, 1.0)

    rgba = np.zeros((size, size, 4), dtype=np.uint8)
    rgba[..., 0] = np.clip(strand_h * 255.0, 0, 255).astype(np.uint8)
    rgba[..., 1] = np.clip(clump * 200.0, 0, 255).astype(np.uint8)
    rgba[..., 2] = np.clip(h2 * 255.0, 0, 255).astype(np.uint8)
    rgba[..., 3] = 255

    for p in (OUT_DIR / "fur_strands.png", EXPORT_DIR / "fur_strands.png"):
        write_png_rgba(p, rgba)
    print("[FUR v6] Generated 1024x1024 178k-fiber silky plush + wispy guard-hair map!")

if __name__ == "__main__":
    main()
