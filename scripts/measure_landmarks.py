import bpy, math, json
import numpy as np
from mathutils import Matrix

GLB = "/Users/jupiter-mac/.gemini/antigravity/scratch/FluffyMonsterPet/assets/tripo/monster_v3_chibi_plush.glb"
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=GLB)

obj = max([o for o in bpy.context.scene.objects if o.type == 'MESH'], key=lambda o: len(o.data.vertices))
# Bake world matrix directly into mesh data & unparent
mat_w = obj.matrix_world.copy()
obj.parent = None
obj.matrix_world = Matrix.Identity(4)
obj.data.transform(mat_w)
# Rotate -90 deg around Z so monster faces -Y (standard Blender Front -> glTF +Z)
# Wait: raw monster faced +X, so +X rotated by -90 deg around Z -> -Y!
obj.data.transform(Matrix.Rotation(-math.pi / 2.0, 4, 'Z'))

verts = np.array([[v.co.x, v.co.y, v.co.z] for v in obj.data.vertices], dtype=np.float32)
mins = verts.min(axis=0)
maxs = verts.max(axis=0)
scale = 1.0 / float(maxs[2] - mins[2])
cx = float((mins[0] + maxs[0]) * 0.5)
cy = float((mins[1] + maxs[1]) * 0.5)
zmin = float(mins[2])

T = Matrix.Scale(scale, 4) @ Matrix.Translation((-cx, -cy, -zmin))
obj.data.transform(T)
obj.data.update()

verts = np.array([[v.co.x, v.co.y, v.co.z] for v in obj.data.vertices], dtype=np.float32)

img = next(i for i in bpy.data.images if "Color" in i.name)
w, h = img.size
pix = np.array(img.pixels[:], dtype=np.float32).reshape(h, w, 4)

uv_layer = obj.data.uv_layers.active.data
mesh = obj.data
v_col = np.zeros((len(mesh.vertices), 3), dtype=np.float32)
v_cnt = np.zeros(len(mesh.vertices), dtype=np.float32)
for poly in mesh.polygons:
    for li in poly.loop_indices:
        vi = mesh.loops[li].vertex_index
        u, v = uv_layer[li].uv
        px = int(np.clip(u * (w - 1), 0, w - 1))
        py = int(np.clip(v * (h - 1), 0, h - 1))
        v_col[vi] += pix[py, px, :3]
        v_cnt[vi] += 1.0
v_col /= np.maximum(v_cnt[:, None], 1.0)

front = (verts[:, 1] < -0.10) & (verts[:, 2] > 0.45) & (verts[:, 2] < 0.85)
lum = 0.299 * v_col[:, 0] + 0.587 * v_col[:, 1] + 0.114 * v_col[:, 2]
redness = v_col[:, 0] - v_col[:, 2]

def stats(mask):
    pts = verts[mask]
    if len(pts) == 0:
        return {"count": 0}
    return {
        "count": int(len(pts)),
        "mean": [round(float(x), 4) for x in pts.mean(axis=0)],
        "min": [round(float(x), 4) for x in pts.min(axis=0)],
        "max": [round(float(x), 4) for x in pts.max(axis=0)],
    }

landmarks = {
    "eye_L": stats(front & (lum < 0.16) & (verts[:, 0] > 0.03) & (verts[:, 0] < 0.20) & (verts[:, 2] > 0.56) & (verts[:, 2] < 0.78)),
    "eye_R": stats(front & (lum < 0.16) & (verts[:, 0] < -0.03) & (verts[:, 0] > -0.20) & (verts[:, 2] > 0.56) & (verts[:, 2] < 0.78)),
    "nose": stats(front & (redness > 0.12) & (np.abs(verts[:, 0]) < 0.05) & (verts[:, 2] > 0.56) & (verts[:, 2] < 0.70)),
    "mouth": stats(front & (lum < 0.35) & (np.abs(verts[:, 0]) < 0.10) & (verts[:, 2] > 0.50) & (verts[:, 2] < 0.62)),
    "cheek_L": stats(front & (redness > 0.06) & (verts[:, 0] > 0.10) & (verts[:, 0] < 0.28) & (verts[:, 2] > 0.50) & (verts[:, 2] < 0.68)),
    "cheek_R": stats(front & (redness > 0.06) & (verts[:, 0] < -0.10) & (verts[:, 0] > -0.28) & (verts[:, 2] > 0.50) & (verts[:, 2] < 0.68)),
    "ear_L": stats((verts[:, 0] > 0.24) & (verts[:, 2] > 0.50)),
    "ear_R": stats((verts[:, 0] < -0.24) & (verts[:, 2] > 0.50)),
    "horn_L": stats((verts[:, 0] > 0.10) & (verts[:, 0] < 0.30) & (verts[:, 2] > 0.84)),
    "horn_R": stats((verts[:, 0] < -0.10) & (verts[:, 0] > -0.30) & (verts[:, 2] > 0.84)),
    "arm_L": stats((verts[:, 0] > 0.20) & (verts[:, 2] > 0.22) & (verts[:, 2] < 0.50)),
    "arm_R": stats((verts[:, 0] < -0.20) & (verts[:, 2] > 0.22) & (verts[:, 2] < 0.50)),
    "leg_L": stats((verts[:, 0] > 0.02) & (verts[:, 2] < 0.22)),
    "leg_R": stats((verts[:, 0] < -0.02) & (verts[:, 2] < 0.22)),
    "tail": stats((verts[:, 1] > 0.18) & (verts[:, 2] > 0.14) & (verts[:, 2] < 0.38) & (np.abs(verts[:, 0]) < 0.12)),
}
out = {
    "bounds": {
        "x": [round(float(verts[:,0].min()), 4), round(float(verts[:,0].max()), 4)],
        "y": [round(float(verts[:,1].min()), 4), round(float(verts[:,1].max()), 4)],
        "z": [round(float(verts[:,2].min()), 4), round(float(verts[:,2].max()), 4)],
    },
    "landmarks": landmarks,
}
open("/Users/jupiter-mac/.gemini/antigravity/scratch/FluffyMonsterPet/assets/blender/landmarks.json", "w").write(json.dumps(out, indent=2))
print(json.dumps(out, indent=2))
