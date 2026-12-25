"""Relight the rigged portrait. The saved Blender file has no plugin dependencies."""

import math
import sys
from pathlib import Path

import bpy
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
from sculpt_plush_face import BLEND as SOURCE
from sculpt_plush_face import SRC, view

OUT = SRC / "plush_portrait"
BLEND = OUT / "round_plush.blend"
FOCUS = Vector((0, -0.16, 0.612))


def pile_normals(coat, strength):
    # Inherit the skinned surface normal as a smooth shading guide for each strand.
    g = coat.modifiers["Surface attachment"].node_group
    nodes, connect = g.nodes, g.links.new
    n = nodes.new("GeometryNodeInputNormal")
    n.location = (-760, -740)
    sample = nodes.new("GeometryNodeSampleIndex")
    sample.data_type = "FLOAT_VECTOR"
    sample.domain = "POINT"
    sample.location = (-485, -615)
    connect(nodes["Object Info"].outputs["Geometry"], sample.inputs["Geometry"])
    connect(n.outputs["Normal"], sample.inputs["Value"])
    connect(nodes["Separate XYZ"].outputs[0], sample.inputs["Index"])
    store = nodes.new("GeometryNodeStoreNamedAttribute")
    store.location = (1680, 430)
    store.data_type = "FLOAT_VECTOR"
    store.domain = "CURVE"
    store.inputs["Name"].default_value = "SurfaceNormal"
    connect(nodes["Set Position"].outputs[0], store.inputs["Geometry"])
    connect(sample.outputs[0], store.inputs["Value"])
    nodes["Group Output"].location = (1950, 430)
    connect(store.outputs[0], nodes["Group Output"].inputs[0])
    tree = coat.data.materials[0].node_tree
    nodes, connect = tree.nodes, tree.links.new
    v = nodes.new("ShaderNodeAttribute")
    v.attribute_name = "SurfaceNormal"
    v.location = (-1270, -495)
    transform = nodes.new("ShaderNodeVectorTransform")
    transform.vector_type = "NORMAL"
    transform.convert_from = "OBJECT"
    transform.convert_to = "WORLD"
    transform.location = (-1020, -470)
    connect(v.outputs["Vector"], transform.inputs[0])
    normal = nodes.new("ShaderNodeNewGeometry")
    normal.location = (-1270, -170)
    mix = nodes.new("ShaderNodeMix")
    mix.data_type = "VECTOR"
    mix.label = "Follow body normals"
    mix.location = (-778, -352)
    mix.inputs[0].default_value = strength
    connect(normal.outputs["Normal"], mix.inputs[4])
    connect(transform.outputs[0], mix.inputs[5])
    norm = nodes.new("ShaderNodeVectorMath")
    norm.operation = "NORMALIZE"
    norm.location = (-566, -295)
    connect(mix.outputs[1], norm.inputs[0])
    connect(norm.outputs[0], nodes["Principled BSDF"].inputs["Normal"])
    return mix


def illuminate(sc):
    # Large softbox above camera right. Preserve the warm sweep and isolate the catchlights.
    objects = bpy.data.objects
    key = objects["Key"]
    azimuth, elevation = map(math.radians, (44, 50))
    key.location = FOCUS + 1.44 * Vector(
        (
            math.sin(azimuth) * math.cos(elevation),
            -math.cos(azimuth) * math.cos(elevation),
            math.sin(elevation),
        )
    )
    key.rotation_euler = (FOCUS - key.location).to_track_quat("-Z", "Y").to_euler()
    key.data.size, key.data.size_y = 0.77, 0.94
    for name, watts in {
        "Key": 51,
        "Fill": 8,
        "Rim": 68,
        "Warm edge": 49,
        "Skylight": 4,
        "Low return": 1.75,
    }.items():
        objects[name].data.energy = watts
    objects["Window"].data.size = 0.71
    objects["Window"].data.size_y = 1.0
    objects["Bounce"].data.size = 0.62
    objects["Bounce"].data.size_y = 0.92
    sc.world.color = (0.018, 0.022, 0.029)
    sc.cycles.max_bounces = 3
    sc.cycles.caustics_reflective = False
    sc.cycles.caustics_refractive = False
    sc.view_settings.exposure = -0.21
    pile_normals(objects["Plush • surface fur"], 0.57)


def build():
    OUT.mkdir(exist_ok=True)
    bpy.ops.wm.open_mainfile(filepath=str(SOURCE))
    sc = bpy.context.scene
    sc.frame_set(1)
    illuminate(sc)
    bpy.context.view_layer.update()
    bpy.context.preferences.filepaths.save_version = 0
    bpy.ops.wm.save_as_mainfile(filepath=str(BLEND), compress=True)


def review():
    bpy.ops.wm.open_mainfile(filepath=str(BLEND))
    sc = bpy.context.scene
    camera = sc.camera
    original = camera.matrix_world.copy()
    scale = camera.data.ortho_scale
    sc.render.resolution_x = sc.render.resolution_y = 1280
    sc.cycles.samples = 24
    sc.render.filepath = str(OUT / "portrait.png")
    bpy.ops.render.render(write_still=True)
    view(sc, OUT / "face.png", samples=24)
    settings = sc.render.image_settings
    settings.file_format = "OPEN_EXR"
    settings.color_depth = "16"
    bpy.data.images["Render Result"].save_render(filepath=str(OUT / "face.exr"), scene=sc)
    settings.file_format = "PNG"
    settings.color_depth = "8"
    view(sc, OUT / "angle.png", 35, 900, 626, 18)
    sc.frame_set(24)
    camera.matrix_world = original
    camera.data.ortho_scale = scale
    sc.render.resolution_x = sc.render.resolution_y = 900
    sc.cycles.samples = 16
    sc.render.filepath = str(OUT / "wave.png")
    bpy.ops.render.render(write_still=True)


if __name__ == "__main__":
    if "--existing" not in sys.argv:
        build()
    if "--review" in sys.argv:
        review()
