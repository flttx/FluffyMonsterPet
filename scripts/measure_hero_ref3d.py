import bpy, math, json
import numpy as np
from mathutils import Matrix, Vector

GLB = "/Users/jupiter-mac/.gemini/antigravity/scratch/FluffyMonsterPet/assets/tripo/monster_hero_ref3d.glb"
OUT = "/Users/jupiter-mac/.gemini/antigravity/scratch/FluffyMonsterPet/assets/blender"

bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=GLB)

obj = max([o for o in bpy.context.scene.objects if o.type == 'MESH'], key=lambda o: len(o.data.vertices))
mat_w = obj.matrix_world.copy()
obj.parent = None
obj.matrix_world = Matrix.Identity(4)
obj.data.transform(mat_w)

verts0 = np.array([[v.co.x, v.co.y, v.co.z] for v in obj.data.vertices], dtype=np.float32)
print("Raw bounds X:", verts0[:,0].min().round(3), verts0[:,0].max().round(3),
      "Y:", verts0[:,1].min().round(3), verts0[:,1].max().round(3),
      "Z:", verts0[:,2].min().round(3), verts0[:,2].max().round(3))

# Check which horizontal axis is wider (ears span!) -> rotate so ears span X and face looks -Y!
x_span = verts0[:,0].max() - verts0[:,0].min()
y_span = verts0[:,1].max() - verts0[:,1].min()
if y_span > x_span:
    obj.data.transform(Matrix.Rotation(-math.pi / 2.0, 4, 'Z'))

verts = np.array([[v.co.x, v.co.y, v.co.z] for v in obj.data.vertices], dtype=np.float32)
mins, maxs = verts.min(axis=0), verts.max(axis=0)
scale = 1.0 / float(maxs[2] - mins[2])
cx, cy, zmin = float((mins[0] + maxs[0]) * 0.5), float((mins[1] + maxs[1]) * 0.5), float(mins[2])
obj.data.transform(Matrix.Scale(scale, 4) @ Matrix.Translation((-cx, -cy, -zmin)))
obj.data.update()

verts = np.array([[v.co.x, v.co.y, v.co.z] for v in obj.data.vertices], dtype=np.float32)
# Sample Color texture to locate eyes, nose, cheeks, belly, ears, horns, arms, legs!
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
        v_col[vi] += pix[int(np.clip(v*(h-1),0,h-1)), int(np.clip(u*(w-1),0,w-1)), :3]
        v_cnt[vi] += 1.0
v_col /= np.maximum(v_cnt[:, None], 1.0)

# Check if front face (eyes/nose) is on -Y or +Y!
lum = 0.299*v_col[:,0] + 0.587*v_col[:,1] + 0.114*v_col[:,2]
dark_neg_y = ((verts[:,1] < -0.10) & (verts[:,2] > 0.52) & (verts[:,2] < 0.78) & (np.abs(verts[:,0]) < 0.22) & (lum < 0.14)).sum()
dark_pos_y = ((verts[:,1] >  0.10) & (verts[:,2] > 0.52) & (verts[:,2] < 0.78) & (np.abs(verts[:,0]) < 0.22) & (lum < 0.14)).sum()
print(f"Dark eye verts: -Y={dark_neg_y}, +Y={dark_pos_y}")
if dark_pos_y > dark_neg_y:
    obj.data.transform(Matrix.Rotation(math.pi, 4, 'Z'))
    verts = np.array([[v.co.x, v.co.y, v.co.z] for v in obj.data.vertices], dtype=np.float32)

front = (verts[:,1] < -0.08) & (verts[:,2] > 0.45) & (verts[:,2] < 0.85)
redness = v_col[:,0] - v_col[:,2]

def stats(mask):
    pts = verts[mask]
    if len(pts) == 0: return {"count": 0}
    return {"count": int(len(pts)), "mean": [round(float(x),4) for x in pts.mean(axis=0)],
            "min": [round(float(x),4) for x in pts.min(axis=0)], "max": [round(float(x),4) for x in pts.max(axis=0)]}

lm = {
    "bounds": {"x": [round(float(verts[:,0].min()),4), round(float(verts[:,0].max()),4)],
               "y": [round(float(verts[:,1].min()),4), round(float(verts[:,1].max()),4)],
               "z": [round(float(verts[:,2].min()),4), round(float(verts[:,2].max()),4)]},
    "rot_extra_pi": bool(dark_pos_y > dark_neg_y),
    "y_wider": bool(y_span > x_span),
    "eye_L": stats(front & (lum < 0.14) & (verts[:,0] > 0.03) & (verts[:,0] < 0.22) & (verts[:,2] > 0.52) & (verts[:,2] < 0.78)),
    "eye_R": stats(front & (lum < 0.14) & (verts[:,0] < -0.03) & (verts[:,0] > -0.22) & (verts[:,2] > 0.52) & (verts[:,2] < 0.78)),
    "nose": stats(front & (redness > 0.22) & (np.abs(verts[:,0]) < 0.055) & (verts[:,2] > 0.52) & (verts[:,2] < 0.68)),
    "cheek_L": stats(front & (redness > 0.16) & (verts[:,0] > 0.08) & (verts[:,0] < 0.26) & (verts[:,2] > 0.46) & (verts[:,2] < 0.66)),
    "cheek_R": stats(front & (redness > 0.16) & (verts[:,0] < -0.08) & (verts[:,0] > -0.26) & (verts[:,2] > 0.46) & (verts[:,2] < 0.66)),
    "ear_L": stats((verts[:,0] > 0.23) & (verts[:,2] > 0.50)),
    "ear_R": stats((verts[:,0] < -0.23) & (verts[:,2] > 0.50)),
    "horn_L": stats((verts[:,0] > 0.08) & (verts[:,0] < 0.28) & (verts[:,2] > 0.78)),
    "horn_R": stats((verts[:,0] < -0.08) & (verts[:,0] > -0.28) & (verts[:,2] > 0.78)),
    "arm_L": stats((verts[:,0] > 0.18) & (verts[:,2] > 0.16) & (verts[:,2] < 0.48)),
    "arm_R": stats((verts[:,0] < -0.18) & (verts[:,2] > 0.16) & (verts[:,2] < 0.48)),
    "leg_L": stats((verts[:,0] > 0.02) & (verts[:,2] < 0.18)),
    "leg_R": stats((verts[:,0] < -0.02) & (verts[:,2] < 0.18)),
    "tail": stats((verts[:,1] > 0.16) & (verts[:,2] > 0.10) & (verts[:,2] < 0.36)),
}
open(f"{OUT}/landmarks_hero_ref3d.json", "w").write(json.dumps(lm, indent=2))
print(json.dumps(lm, indent=2))
