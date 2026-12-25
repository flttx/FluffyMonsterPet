#!/usr/bin/env python3
"""Build the Android runtime pet from the round web model.

Outputs into android-app/app/src/main/assets:
  models/fluffy_monster.glb   skeleton, animation, guard hairs and face parts
  models/coat.bin             body surface solved on the CPU each frame (skin, morphs, light, fur) and used for picking
  models/guard_data.bin       RGBA8 texture, 4 texels per guard hair (see DATA LAYOUT)
  models/face_tracks.json     morph weight tracks, blended in Kotlin
  textures/fur_volume.bin     tileable 64^3 RG8 strand field with mip chain

DATA LAYOUT per id: [flow.xyz, ao] [normal.xyz, lift] [mouthClean rgb(sqrt), a] [mouthEmote]
Requires: numpy, meshoptimizer.
"""
import ctypes
import json
import struct
from pathlib import Path

import meshoptimizer
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "web-studio/assets/fluffy_monster_round.glb"
OUT = ROOT / "android-app/app/src/main/assets"
BODY_TRIS = 17000
SHELL_TRIS = 9000
GUARD_COUNT = 6000
HIT_TRIS = 1800
IDS_PER_ROW = 256
rng = np.random.default_rng(17329)

DTYPES = {5121: np.uint8, 5123: np.uint16, 5125: np.uint32, 5126: np.float32}
WIDTH = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}


class Glb:
    def __init__(self, path):
        raw = path.read_bytes()
        n = struct.unpack("<I", raw[12:16])[0]
        self.json = json.loads(raw[20:20 + n])
        self.bin = raw[28 + n:]

    def view(self, index, dtype, count, offset=0):
        v = self.json["bufferViews"][index]
        return np.frombuffer(self.bin, dtype, count, v.get("byteOffset", 0) + offset)

    def accessor(self, index):
        a = self.json["accessors"][index]
        w, dt = WIDTH[a["type"]], DTYPES[a["componentType"]]
        if "bufferView" in a:
            out = self.view(a["bufferView"], dt, a["count"] * w, a.get("byteOffset", 0)).reshape(-1, w).copy()
        else:
            out = np.zeros((a["count"], w), dt)
        if "sparse" in a:
            s = a["sparse"]
            i = self.view(s["indices"]["bufferView"], DTYPES[s["indices"]["componentType"]], s["count"], s["indices"].get("byteOffset", 0))
            out[i] = self.view(s["values"]["bufferView"], dt, s["count"] * w, s["values"].get("byteOffset", 0)).reshape(-1, w)
        return out


class Writer:
    def __init__(self):
        self.bin = bytearray()
        self.views, self.accessors = [], []

    def add(self, arr, ctype, atype, target=None, normalized=False, minmax=False):
        while len(self.bin) % 4:
            self.bin.append(0)
        v = {"buffer": 0, "byteOffset": len(self.bin), "byteLength": arr.nbytes}
        if target:
            v["target"] = target
        self.views.append(v)
        self.bin += arr.tobytes()
        a = {"bufferView": len(self.views) - 1, "componentType": ctype, "count": len(arr), "type": atype}
        if normalized:
            a["normalized"] = True
        if minmax:
            f = arr.reshape(len(arr), -1)
            a["min"], a["max"] = f.min(0).tolist(), f.max(0).tolist()
        self.accessors.append(a)
        return len(self.accessors) - 1


def u8(x):
    return np.clip(np.round(np.asarray(x) * 255), 0, 255).astype(np.uint8)


def norm(v):
    return v / np.maximum(np.linalg.norm(v, axis=1, keepdims=True), 1e-6)


def quantized_weights(w):
    q = np.floor(w * 255).astype(np.int32)
    q[np.arange(len(q)), w.argmax(1)] += 255 - q.sum(1)
    return q.astype(np.uint8)


def simplify(idx, pos, attrs, weights, tris):
    dst = np.zeros(len(idx), np.uint32)
    n = meshoptimizer.simplify_with_attributes(
        dst, idx.astype(np.uint32), pos.astype(np.float32), attrs.astype(np.float32),
        np.asarray(weights, np.float32), target_index_count=tris * 3, target_error=ctypes.c_float(1.0))
    return dst[:n].copy()


def pack_ids(ids):
    return np.stack([(ids % IDS_PER_ROW) * 4, ids // IDS_PER_ROW], 1).astype(np.float32)


def vertex_data(flow, ao, nrm, lift, clean, emote):
    n = len(flow)
    t = np.zeros((n, 4, 4), np.uint8)
    t[:, 0] = u8(np.c_[flow * 0.5 + 0.5, ao])
    t[:, 1] = u8(np.c_[nrm * 0.5 + 0.5, lift])
    t[:, 2] = u8(np.c_[np.sqrt(np.clip(clean[:, :3], 0, 1)), clean[:, 3]])
    t[:, 3] = u8(emote)
    return t


def write_coat(path, body, shell, hit, pos, nrm, flow, dye, fur, clean, emote, joints, weights, morphs, joint_names, ibm):
    """Fur vertices come first so every shell draw touches one compact range."""
    order = np.concatenate([np.unique(shell), np.setdiff1d(np.unique(body), np.unique(shell))])
    remap = np.zeros(len(pos), np.uint16)
    remap[order] = np.arange(len(order))
    o = order
    horn = lambda a, b, x: np.clip((x - a) / (b - a), 0, 1) ** 2 * (3 - 2 * np.clip((x - a) / (b - a), 0, 1))
    mask = (1 - horn(0.005, 0.04, fur[:, 0])) * horn(0.42, 0.50, fur[:, 3]) * (1 - horn(0.62, 0.70, fur[:, 3])) * horn(0.70, 0.80, pos[:, 1])
    tint = dye + (dye * 0.48 + np.array([0.92, 0.82, 0.70]) * 0.52 * 1.02 - dye) * mask[:, None]
    head = json.dumps(joint_names).encode()
    head += b" " * (-len(head) % 4)
    out = bytearray(struct.pack("<7I", len(head), len(joint_names), len(o), len(np.unique(shell)), len(body), len(shell), len(hit)))
    out += struct.pack("<I", len(morphs)) + head + ibm.astype(np.float32).tobytes()
    for a in (pos, nrm, flow, tint, fur, clean, emote):
        out += a[o].astype(np.float32).tobytes()
    out += joints[o].astype(np.uint8).tobytes() + weights[o].tobytes()
    for dp, dn in morphs:
        k = np.nonzero(np.abs(dp[o]).max(1) > 1e-5)[0]
        out += struct.pack("<I", len(k)) + k.astype(np.uint32).tobytes()
        out += dp[o][k].astype(np.float32).tobytes() + dn[o][k].astype(np.float32).tobytes()
    for t in (body, shell, hit):
        out += remap[t].tobytes()
    path.write_bytes(bytes(out))
    print(f"coat: {len(o)} verts ({len(np.unique(shell))} furry), {len(body) // 3}/{len(shell) // 3}/{len(hit) // 3} body/shell/hit tris")


def strand_volume(size=64, cells=16):
    """Tileable 3D field: R = strand height at the texel, G = per-strand random."""
    pts = (np.stack(np.meshgrid(*[np.arange(cells)] * 3, indexing="ij"), -1).reshape(-1, 3)
           + rng.uniform(0.12, 0.88, (cells ** 3, 3))) / cells
    rand = rng.uniform(0, 1, (cells,) * 3)
    p3 = pts.reshape(cells, cells, cells, 3)
    g = (np.arange(size) + 0.5) / size
    tex = np.stack(np.meshgrid(g, g, g, indexing="ij"), -1)
    cell = np.floor(tex * cells).astype(int)
    best = np.full((size,) * 3, 9.0)
    val = np.zeros((size,) * 3)
    for d in np.ndindex(3, 3, 3):
        c = (cell + np.array(d) - 1) % cells
        delta = np.abs(p3[c[..., 0], c[..., 1], c[..., 2]] - tex)
        delta = np.minimum(delta, 1 - delta)
        dist = np.linalg.norm(delta, axis=-1) * cells
        m = dist < best
        best[m] = dist[m]
        val[m] = rand[c[..., 0], c[..., 1], c[..., 2]][m]
    height = np.clip(1.12 - (best / 0.86) ** 1.6, 0, 1) * (0.66 + 0.34 * val)
    vol = np.stack([height, val], -1).transpose(2, 1, 0, 3)
    levels = []
    while True:
        levels.append(u8(vol).tobytes())
        if vol.shape[0] == 1:
            break
        s = vol.shape[0] // 2
        vol = vol.reshape(s, 2, s, 2, s, 2, 2).mean((1, 3, 5))
    return struct.pack("<II", size, len(levels)) + b"".join(levels)


def main():
    g = Glb(SRC)
    j = g.json
    names = [n["name"] for n in j["nodes"]]
    body_node = j["nodes"][names.index("MonsterBody")]
    body_mesh = j["meshes"][body_node["mesh"]]
    prim = body_mesh["primitives"][0]
    at = {k: g.accessor(v) for k, v in prim["attributes"].items()}
    idx = g.accessor(prim["indices"]).ravel().astype(np.uint32)
    pos, nrm, dye = at["POSITION"], norm(at["NORMAL"]), at["COLOR_0"][:, :3]
    fur, joints = at["_FUR_DATA"], at["JOINTS_0"]
    weights = quantized_weights(at["WEIGHTS_0"])
    flow = at["_FUR_FLOW"]
    yup = np.c_[flow[:, 0], flow[:, 2], -flow[:, 1]]
    if np.abs((yup * nrm).sum(1)).mean() + 0.05 < np.abs((flow * nrm).sum(1)).mean():
        flow = yup
    flow = norm(flow - nrm * (flow * nrm).sum(1, keepdims=True))
    morphs = [(g.accessor(t["POSITION"]), g.accessor(t["NORMAL"])) for t in prim["targets"]]
    clean, emote = at["_MOUTH_CLEAN"], at["_MOUTH_EMOTE"]
    w = Writer()
    meshes, nodes = [], [dict(n) for n in j["nodes"]]
    rig = nodes[names.index("MonsterRig")]
    skin = body_node["skin"]

    def add_node(name, mesh):
        nodes.append({"name": name, "mesh": mesh, "skin": skin})
        rig["children"] = rig["children"] + [len(nodes) - 1]

    remap = {}
    for i, n in enumerate(nodes):
        if "mesh" not in n:
            continue
        if n["name"] == "MonsterBody":
            del n["mesh"], n["skin"]
            continue
        src = j["meshes"][n["mesh"]]
        if n["mesh"] not in remap:
            prims = []
            for sp in src["primitives"]:
                a = {}
                for k, v in sp["attributes"].items():
                    if k not in ("POSITION", "NORMAL", "JOINTS_0", "WEIGHTS_0"):
                        continue
                    arr = g.accessor(v)
                    if k == "WEIGHTS_0":
                        a[k] = w.add(quantized_weights(arr), 5121, "VEC4", 34962, True)
                    elif k == "JOINTS_0":
                        a[k] = w.add(arr.astype(np.uint8), 5121, "VEC4", 34962)
                    else:
                        a[k] = w.add(arr.astype(np.float32), 5126, "VEC3", 34962, minmax=k == "POSITION")
                ind = g.accessor(sp["indices"]).ravel().astype(np.uint16)
                prims.append({"attributes": a, "indices": w.add(ind, 5123, "SCALAR", 34963), "material": 0})
            meshes.append({"name": src["name"], "primitives": prims})
            remap[n["mesh"]] = len(meshes) - 1
        n["mesh"] = remap[n["mesh"]]

    attrs = np.c_[nrm, dye, fur[:, 0:1], fur[:, 3:4], emote[:, [0, 1, 3]], clean[:, 3:4]]
    body_tri = simplify(idx, pos, attrs, [0.05] * 3 + [0.12] * 3 + [0.12, 0.05] + [0.12] * 4, BODY_TRIS)
    t = body_tri.reshape(-1, 3)
    shell_tri = simplify(t[(fur[t, 0] > 0.0084).all(1)].ravel(), pos, attrs,
                         [0.05] * 3 + [0.12] * 3 + [0.12, 0.0] + [0.1] * 4, SHELL_TRIS)
    hit_tri = simplify(body_tri, pos, nrm, [0.01] * 3, HIT_TRIS)
    joint_names = [names[n] for n in j["skins"][skin]["joints"]]
    write_coat(OUT / "models/coat.bin", body_tri, shell_tri, hit_tri, pos, nrm, flow, dye, fur, clean, emote,
               joints, weights, morphs, joint_names, g.accessor(j["skins"][skin]["inverseBindMatrices"]))

    furry = idx.reshape(-1, 3)
    furry = furry[(fur[furry, 0] > 0.0084).all(1)].ravel()
    # Guard hairs: five-vertex tapered ribbons, billboarded in the vertex shader.
    t = furry.reshape(-1, 3)
    area = np.linalg.norm(np.cross(pos[t[:, 1]] - pos[t[:, 0]], pos[t[:, 2]] - pos[t[:, 0]]), axis=1)
    p = area * np.clip(fur[t, 0].mean(1) - 0.10, 0, 1)
    pick = t[rng.choice(len(t), GUARD_COUNT, p=p / p.sum())]
    b = rng.dirichlet((1, 1, 1), GUARD_COUNT)
    dominant = pick[np.arange(GUARD_COUNT), b.argmax(1)]

    def lerp(x):
        return (x[pick] * b[..., None]).sum(1)

    gpos, gnrm = lerp(pos), norm(lerp(nrm))
    gflow = norm(lerp(flow) - gnrm * (lerp(flow) * gnrm).sum(1, keepdims=True))
    d = vertex_data(gflow, lerp(fur)[:, 1], gnrm, lerp(fur)[:, 2], lerp(clean), lerp(emote))
    ids = np.arange(GUARD_COUNT)
    shape = np.array([[-1, 0], [1, 0], [-0.72, 0.5], [0.72, 0.5], [0, 1]], np.float32)
    rep = lambda x: np.repeat(x, 5, axis=0)
    gi = (np.array([0, 1, 2, 2, 1, 3, 2, 3, 4]) + np.arange(GUARD_COUNT)[:, None] * 5).ravel().astype(np.uint16)
    meshes.append({"name": "MonsterGuardHair", "primitives": [{
        "attributes": {
            "POSITION": w.add(rep(gpos).astype(np.float32), 5126, "VEC3", 34962, minmax=True),
            "NORMAL": w.add(rep(gnrm).astype(np.float32), 5126, "VEC3", 34962),
            "COLOR_0": w.add(rep(u8(np.c_[np.sqrt(np.clip(lerp(dye), 0, 1)), lerp(fur)[:, 0]])), 5121, "VEC4", 34962, True),
            "TEXCOORD_0": w.add(rep(pack_ids(ids)), 5126, "VEC2", 34962),
            "TEXCOORD_1": w.add(np.tile(shape, (GUARD_COUNT, 1)), 5126, "VEC2", 34962),
            "JOINTS_0": w.add(rep(joints[dominant]).astype(np.uint8), 5121, "VEC4", 34962),
            "WEIGHTS_0": w.add(rep(weights[dominant]), 5121, "VEC4", 34962, True),
        },
        "indices": w.add(gi, 5123, "SCALAR", 34963), "material": 0}]})
    add_node("MonsterGuardHair", len(meshes) - 1)

    skins = []
    for s in j["skins"]:
        s = dict(s)
        s["inverseBindMatrices"] = w.add(g.accessor(s["inverseBindMatrices"]), 5126, "MAT4")
        skins.append(s)
    anims, tracks = [], {}
    shared = {}

    def keep(i):
        if i not in shared:
            a = j["accessors"][i]
            shared[i] = w.add(g.accessor(i), a["componentType"], a["type"], minmax=a["type"] == "SCALAR")
        return shared[i]

    for a in j["animations"]:
        samplers, channels = [], []
        for c in a["channels"]:
            s = a["samplers"][c["sampler"]]
            if c["target"]["path"] == "weights":
                tm = g.accessor(s["input"]).ravel()
                v = g.accessor(s["output"]).reshape(len(tm), -1)
                tracks[a["name"]] = {"t": np.round(tm, 4).tolist(), "v": np.round(v, 3).ravel().tolist()}
                continue
            samplers.append({"input": keep(s["input"]), "output": keep(s["output"]), "interpolation": s.get("interpolation", "LINEAR")})
            channels.append({"sampler": len(samplers) - 1, "target": c["target"]})
        anims.append({"name": a["name"], "samplers": samplers, "channels": channels})

    lids = {}
    for name in ("EyelidTop_L", "EyelidBot_L", "EyelidTop_R", "EyelidBot_R"):
        node, best = names.index(name), 0.0
        rest = np.array(j["nodes"][node].get("rotation", [0, 0, 0, 1]))
        for a in j["animations"]:
            for c in a["channels"]:
                if c["target"] == {"node": node, "path": "rotation"}:
                    q = g.accessor(a["samplers"][c["sampler"]]["output"])
                    angle = 2 * np.arccos(np.clip(np.abs(q @ rest), 0, 1))
                    if angle.max() > best:
                        best = float(angle.max())
                        lids[name] = {"open": rest.tolist(), "closed": q[angle.argmax()].tolist()}

    out = {"asset": {"version": "2.0", "generator": "build_android_pet.py"}, "scene": 0, "scenes": j["scenes"],
           "nodes": nodes, "meshes": meshes, "skins": skins, "animations": anims,
           "materials": [{"name": "Placeholder"}],
           "accessors": w.accessors, "bufferViews": w.views, "buffers": [{"byteLength": len(w.bin)}]}
    js = json.dumps(out, separators=(",", ":")).encode()
    js += b" " * (-len(js) % 4)
    w.bin += b"\0" * (-len(w.bin) % 4)
    glb = struct.pack("<III", 0x46546C67, 2, 28 + len(js) + len(w.bin)) \
        + struct.pack("<II", len(js), 0x4E4F534A) + js + struct.pack("<II", len(w.bin), 0x004E4942) + bytes(w.bin)
    (OUT / "models/fluffy_monster.glb").write_bytes(glb)

    rows = -(-len(d) // IDS_PER_ROW)
    img = np.zeros((rows * IDS_PER_ROW, 4, 4), np.uint8)
    img[:len(d)] = d
    (OUT / "models/guard_data.bin").write_bytes(struct.pack("<II", IDS_PER_ROW * 4, rows) + img.tobytes())
    (OUT / "models/face_tracks.json").write_text(json.dumps(
        {"targets": body_mesh["extras"]["targetNames"], "rest": body_mesh["weights"], "lids": lids, "clips": tracks}, separators=(",", ":")))

    (OUT / "textures/fur_volume.bin").write_bytes(strand_volume())
    print(f"glb {len(glb) / 1e6:.2f} MB, guard data {rows} rows")


if __name__ == "__main__":
    main()
