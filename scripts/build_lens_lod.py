"""Writes lighter index lists for glasses-free 3D, where five small pictures share one GPU.

Each eye is 576 px tall, about 0.0036 units per pixel at the pet, so detail below that cannot be seen.
Only indices change: vertices, skinning, morphs and baked light stay shared with the full mesh.

    pip install numpy meshoptimizer
    python scripts/build_lens_lod.py     (after build_android_pet.py or build_room.py --bake)

lens_lod.bin: int lists, then per list: int count, uint16[count], padded to 4 bytes.
Order: body, shell, then every part of room.bin.
"""
import ctypes
import struct
from pathlib import Path

import meshoptimizer as mo
import numpy as np
from meshoptimizer.simplifier import lib

# The wrapper declares no argument types, so stack arguments arrive misaligned on Apple silicon.
_i, _f, _n = ctypes.POINTER(ctypes.c_uint), ctypes.POINTER(ctypes.c_float), ctypes.c_size_t
lib.meshopt_simplifyWithAttributes.argtypes = [
    _i, _i, _n, _f, _n, _n, _f, _n, _f, _n, ctypes.POINTER(ctypes.c_ubyte), _n, ctypes.c_float, ctypes.c_uint, _f]
lib.meshopt_simplifyWithAttributes.restype = _n

ASSETS = Path(__file__).resolve().parents[1] / "android-app/app/src/main/assets"
PIXEL = 0.0036
LOCK_BORDER = 1


def simplify(idx, pos, attrs, weights, error, lock=None, target=0.0, options=0):
    idx = np.ascontiguousarray(idx, np.uint32)
    pos = np.ascontiguousarray(pos, np.float32)
    attrs = np.ascontiguousarray(attrs, np.float32)
    out = np.zeros_like(idx)
    used = np.unique(idx)
    extent = float(np.ptp(pos, axis=0).max())
    err = np.zeros(1, np.float32)
    n = mo.simplify_with_attributes(
        out, idx, pos, attrs, np.asarray(weights, np.float32), vertex_lock=lock,
        target_index_count=int(len(idx) * target) // 3 * 3, target_error=error / extent, options=options, result_error=err)
    print(f"  {len(idx) // 3} -> {n // 3} triangles, {len(used)} -> {len(np.unique(out[:n]))} vertices, error {err[0] * extent:.4f}")
    return out[:n].astype(np.uint16)


def pet():
    raw = (ASSETS / "models/coat.bin").read_bytes()
    head, nj, count, furry, nb, ns, nh, nm = struct.unpack_from("<8i", raw)
    at = 32 + head + nj * 64

    def take(dtype, n, width):
        nonlocal at
        a = np.frombuffer(raw, dtype, n * width, at).reshape(n, width)
        at += a.nbytes
        return a

    pos, nrm, flow, dye = (take("<f4", count, 3) for _ in range(4))
    fur, clean, emote = (take("<f4", count, 4) for _ in range(3))
    joints, weights = take("u1", count, 4), take("u1", count, 4)
    slide = np.zeros(count, np.float32)
    for _ in range(nm):
        n = struct.unpack_from("<i", raw, at)[0]
        at += 4
        moved = np.frombuffer(raw, "<i4", n, at)
        by = np.linalg.norm(np.frombuffer(raw, "<f4", n * 3, at + n * 4).reshape(n, 3), axis=1)
        slide[moved] = np.maximum(slide[moved], by)
        at += n * 28
    body, shell = (np.frombuffer(raw, "<u2", n, o) for n, o in ((nb, at), (ns, at + nb * 2)))
    # Keep every vertex the face really moves; lips and lids fold there.
    lock = (slide > 4 * PIXEL).astype(np.uint8)
    print("body: locked", int(lock.sum()), "of", count, "joints", nj)
    skin = np.zeros((count, nj), np.float32)
    np.add.at(skin, (np.arange(count)[:, None], joints), weights / 255.0)
    # meshoptimizer takes 32 attributes at most; the leading directions hold nearly all of the skinning.
    u, sv, _ = np.linalg.svd(skin - skin.mean(0), full_matrices=False)
    k = min(12, nj)
    print(f"  skinning kept {(sv[:k] ** 2).sum() / (sv ** 2).sum():.4f}")
    # Colour and light live on the vertices, so markings, horn ridges and the face need their edges kept.
    attrs = np.hstack([nrm, dye, fur[:, :2], clean, emote, (u * sv)[:, :k]])
    w = [0.15] * 3 + [0.6] * 3 + [0.05, 0.3] + [0.15] * 8 + [0.02] * k
    return simplify(body, pos, attrs, w, PIXEL / 2, lock), simplify(shell, pos[:furry], attrs[:furry], w, PIXEL, lock[:furry], options=LOCK_BORDER)


def seen(tris, pos):
    """Keeps triangles that face at least one place the camera can go; walls have backs nobody visits."""
    a = np.linspace(-0.62, 0.62, 9)
    # PetStage.placeCamera and PetDirector's orbit limit, with room to spare.
    eyes = np.array([(np.sin(t) * d + x, y, np.cos(t) * d) for t in a for d in (1.9, 4.9) for x in (-0.6, 0.6) for y in (-0.1, 1.7)])
    p = pos[tris]
    n = np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0])
    return tris[(np.einsum("ti,ei->te", n, eyes) > (n * p[:, 0]).sum(1)[:, None]).any(1)]


def room():
    raw = (ASSETS / "room/room.bin").read_bytes()
    parts, at = struct.unpack_from("<i", raw)[0], 4
    for _ in range(parts):
        name = raw[at:at + 16].rstrip(b"\0").decode()
        nv, ni = struct.unpack_from("<2i", raw, at + 28)
        at += 36
        v = np.frombuffer(raw, "<f4", nv * 5, at).reshape(nv, 5)
        at += nv * 20
        idx = np.frombuffer(raw, "<u2", ni, at)
        at += (ni + 1) // 2 * 4
        print(name)
        # The rug lies millimetres above the floor: moved rims would let the dark underside through.
        low = ((v[:, 1] > 0.001) & (v[:, 1] < 0.05) & (np.hypot(v[:, 0], v[:, 2]) < 1.1)).astype(np.uint8)
        light = simplify(idx, v[:, :3], v[:, 3:], [1.0] * 2, PIXEL * (2 if name == "room" else 1), low if name == "room" else None)
        # Nearest first, so depth testing rejects the walls behind the furniture.
        tris = light.reshape(-1, 3)
        if name == "room":
            tris = seen(tris, v[:, :3])
            print(f"  facing the camera: {len(tris)} triangles, {len(np.unique(tris))} vertices")
        yield tris[np.argsort(-v[tris, 2].max(1), kind="stable")].ravel()


lists = [*pet(), *room()]
with open(ASSETS / "models/lens_lod.bin", "wb") as f:
    f.write(struct.pack("<i", len(lists)))
    for l in lists:
        f.write(struct.pack("<i", len(l)) + l.astype("<u2").tobytes() + b"\0" * (len(l) % 2 * 2))
