import bpy, mathutils, json, math
from pathlib import Path

GLB = "/Users/jupiter-mac/.gemini/antigravity/scratch/FluffyMonsterPet/assets/tripo/monster_v3_chibi_plush.glb"
OUT = Path("/Users/jupiter-mac/.gemini/antigravity/scratch/FluffyMonsterPet/assets/blender")
OUT.mkdir(parents=True, exist_ok=True)

bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=GLB)

meshes = [o for o in bpy.context.scene.objects if o.type == 'MESH']
print(f"Imported meshes: {[m.name for m in meshes]}")

# Apply transforms and compute world bounds
info = {}
for m in meshes:
    bpy.context.view_layer.objects.active = m
    m.select_set(True)
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    m.select_set(False)
    verts = [v.co for v in m.data.vertices]
    xs = [v.x for v in verts]
    ys = [v.y for v in verts]
    zs = [v.z for v in verts]
    info[m.name] = {
        "verts": len(m.data.vertices),
        "polys": len(m.data.polygons),
        "uv_layers": [u.name for u in m.data.uv_layers],
        "materials": [mat.name for mat in m.data.materials if mat],
        "bounds": {
            "x": [round(min(xs), 4), round(max(xs), 4)],
            "y": [round(min(ys), 4), round(max(ys), 4)],
            "z": [round(min(zs), 4), round(max(zs), 4)],
        }
    }

# Inspect materials & packed images
imgs = []
for img in bpy.data.images:
    imgs.append({"name": img.name, "size": list(img.size), "channels": img.channels})
info["images"] = imgs

# Sample silhouette slices along Z (height in Blender) to locate head/neck/ears/arms/legs
main_m = max(meshes, key=lambda o: len(o.data.vertices))
verts = [v.co for v in main_m.data.vertices]
zmin = min(v.z for v in verts)
zmax = max(v.z for v in verts)
slices = []
for i in range(12):
    z0 = zmin + (zmax - zmin) * (i / 12.0)
    z1 = zmin + (zmax - zmin) * ((i + 1) / 12.0)
    sv = [v for v in verts if z0 <= v.z < z1]
    if sv:
        slices.append({
            "z_mid": round((z0 + z1) / 2, 3),
            "x_range": [round(min(v.x for v in sv), 3), round(max(v.x for v in sv), 3)],
            "y_range": [round(min(v.y for v in sv), 3), round(max(v.y for v in sv), 3)],
            "count": len(sv),
        })
info["z_slices"] = slices

# Render Front, Side, Back quick workbench/eevee inspection renders
scene = bpy.context.scene
scene.render.engine = 'BLENDER_EEVEE'
scene.render.resolution_x = 640
scene.render.resolution_y = 640
scene.render.film_transparent = False
world = bpy.data.worlds.new("World")
scene.world = world
world.use_nodes = True
bg = world.node_tree.nodes.get("Background")
if bg:
    bg.inputs[0].default_value = (0.92, 0.94, 0.96, 1.0)
    bg.inputs[1].default_value = 1.2

# Sun light
ldata = bpy.data.lights.new("Sun", type='SUN')
ldata.energy = 2.5
lobj = bpy.data.objects.new("Sun", ldata)
scene.collection.objects.link(lobj)
lobj.rotation_euler = (math.radians(45), math.radians(15), math.radians(30))

cx = (info[main_m.name]["bounds"]["x"][0] + info[main_m.name]["bounds"]["x"][1]) / 2
cy = (info[main_m.name]["bounds"]["y"][0] + info[main_m.name]["bounds"]["y"][1]) / 2
cz = (zmin + zmax) / 2
h = zmax - zmin

cam_data = bpy.data.cameras.new("Cam")
cam_data.lens = 50
cam = bpy.data.objects.new("Cam", cam_data)
scene.collection.objects.link(cam)
scene.camera = cam

views = [
    ("front", (cx, cy - h * 2.2, cz)),
    ("back",  (cx, cy + h * 2.2, cz)),
    ("right", (cx + h * 2.2, cy, cz)),
]
for vname, pos in views:
    cam.location = pos
    direction = mathutils.Vector((cx, cy, cz)) - cam.location
    cam.rotation_euler = direction.to_track_quat('-Z', 'Y').to_euler()
    scene.render.filepath = str(OUT / f"inspect_{vname}.png")
    bpy.ops.render.render(write_still=True)

(OUT / "inspect.json").write_text(json.dumps(info, indent=2))
print(json.dumps(info, indent=2))
