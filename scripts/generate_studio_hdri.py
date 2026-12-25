#!/usr/bin/env python3
"""
Generate a photorealistic warm cozy studio softbox HDRI (.hdr RGBE format)
designed specifically for plush fur rim-lighting and glossy eye catchlights.
"""
from __future__ import annotations

import math
import struct
from pathlib import Path

OUT_PATH = Path("/Users/jupiter-mac/.gemini/antigravity/scratch/FluffyMonsterPet/assets/blender/cozy_studio.hdr")
OUT_PATH.parent.mkdir(parents=True, exist_ok=True)


def rgb_to_rgbe(r: float, g: float, b: float) -> bytes:
    v = max(r, g, b)
    if v < 1e-32:
        return b"\x00\x00\x00\x00"
    m, e = math.frexp(v)
    scale = (m * 256.0) / v
    return bytes((
        min(255, max(0, int(r * scale))),
        min(255, max(0, int(g * scale))),
        min(255, max(0, int(b * scale))),
        min(255, max(0, e + 128)),
    ))


def dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def norm(v):
    l = math.sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2])
    return (v[0] / l, v[1] / l, v[2] / l)


def generate_hdr(width: int = 512, height: int = 256) -> None:
    # Directional studio softboxes in world space (+Y up, +Z front/camera, +X right)
    lights = [
        # Main warm key softbox (front-right-top) - primary plush shaping & eye catchlight
        {"dir": norm((0.62, 0.58, 0.52)), "color": (1.00, 0.94, 0.85), "intensity": 5.5, "power": 10.0},
        # Crisp eye catchlight pinpoint inside key softbox
        {"dir": norm((0.46, 0.52, 0.72)), "color": (1.00, 0.98, 0.95), "intensity": 14.0, "power": 180.0},
        # Cool sky fill softbox (left-front) - lush luminous shadows on mint fur
        {"dir": norm((-0.78, 0.35, 0.52)), "color": (0.76, 0.88, 1.00), "intensity": 2.4, "power": 6.0},
        # Strong golden Rim/Back light (back-top-left & back-top-right) - plush silhouette halo!
        {"dir": norm((-0.45, 0.55, -0.70)), "color": (1.00, 0.92, 0.78), "intensity": 7.5, "power": 14.0},
        {"dir": norm((0.48, 0.48, -0.73)), "color": (0.90, 0.97, 1.00), "intensity": 5.2, "power": 16.0},
        # Overhead soft dome
        {"dir": norm((0.0, 1.0, 0.0)), "color": (0.98, 0.96, 0.93), "intensity": 1.4, "power": 3.0},
    ]

    header = (
        "#?RADIANCE\n"
        "FORMAT=32-bit_rle_rgbe\n\n"
        f"-Y {height} +X {width}\n"
    ).encode("ascii")

    pixels = bytearray()
    for y in range(height):
        # theta: 0 (zenith +Y) to pi (nadir -Y)
        theta = (y + 0.5) / height * math.pi
        sin_t = math.sin(theta)
        cos_t = math.cos(theta)

        # Warm cozy room vertical ambient gradient
        up_t = max(0.0, min(1.0, (cos_t + 1.0) * 0.5))
        # Warm cream floor bounce -> soft neutral-warm mid -> airy pale sky top
        base_r = 0.28 * (1.0 - up_t) + 0.42 * up_t
        base_g = 0.25 * (1.0 - up_t) + 0.44 * up_t
        base_b = 0.23 * (1.0 - up_t) + 0.48 * up_t

        for x in range(width):
            phi = (x + 0.5) / width * 2.0 * math.pi - math.pi
            dx = sin_t * math.sin(phi)
            dy = cos_t
            dz = sin_t * math.cos(phi)
            d = (dx, dy, dz)

            r, g, b = base_r, base_g, base_b
            for lt in lights:
                nd = max(0.0, dot(d, lt["dir"]))
                if nd > 0.0:
                    w = (nd ** lt["power"]) * lt["intensity"]
                    r += lt["color"][0] * w
                    g += lt["color"][1] * w
                    b += lt["color"][2] * w

            pixels.extend(rgb_to_rgbe(r, g, b))

    OUT_PATH.write_bytes(header + bytes(pixels))
    print(f"[HDRI] Generated {OUT_PATH} ({OUT_PATH.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    generate_hdr()
