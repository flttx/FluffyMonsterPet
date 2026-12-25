"""Check the full Cycles groom against both horns, without saving any changes."""

import sys
from pathlib import Path

import bpy
import numpy as np
from mathutils.bvhtree import BVHTree

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_round_plush import BLEND, trims


def vertices(obj):
    positions = np.empty((len(obj.data.vertices), 3), "f")
    obj.data.vertices.foreach_get("co", positions.ravel())
    return positions * 1000


def hull(points):
    # Each Catmull-Rom span lies inside the hull of its four cubic Bezier controls.
    left = np.concatenate((points[:, :1], points[:, :-1]), axis=1)
    right = np.concatenate((points[:, 1:], points[:, -1:]), axis=1)
    handles = (right - left) / 6
    return np.stack(
        (points[:, :-1], points[:, :-1] + handles[:, :-1], points[:, 1:] - handles[:, 1:], points[:, 1:]),
        axis=2,
    )


def check_pose(points, surface, faces, frame):
    low, high = surface[faces].min((0, 1)), surface[faces].max((0, 1))
    # In mm, a 116 mm reach permits a further 2 * 116 / 6 mm for the control handles.
    roots = points[:, :1]
    assert np.max(np.linalg.norm(points - roots, axis=2)) < 116
    box_distance = np.maximum(low - points[:, 0], points[:, 0] - high).max(1)
    spans = hull(points[box_distance < 160])
    keep = ((spans.max(2) >= low - 0.51) & (spans.min(2) <= high + 0.51)).all(2)
    spans = spans[keep]
    centers = spans.mean(1)
    radius = np.linalg.norm(spans - centers[:, None], axis=2).max(1) + 0.50
    tree = BVHTree.FromPolygons(surface, faces, all_triangles=True)
    # Conservative test. A hit means that the span merits further inspection.
    candidates = sum(tree.find_nearest(c, float(r))[0] is not None for c, r in zip(centers, radius))
    print(f"Frame {frame}: {len(spans)} nearby spans, {candidates} possible contacts", flush=True)
    assert candidates == 0


def verify():
    source = BLEND
    if "--face" in sys.argv:
        from sculpt_plush_face import BLEND as source
    bpy.ops.wm.open_mainfile(filepath=str(source))
    scene = bpy.context.scene
    body = bpy.data.objects["RoundMonster"]
    coat = bpy.data.objects["Plush • surface fur"]
    mask = trims(vertices(body))[0] > 0
    triangles = np.empty((len(body.data.polygons), 3), "i")
    body.data.loops.foreach_get("vertex_index", triangles.ravel())
    protected = triangles[np.any(mask[triangles], axis=1)]
    roots = np.empty((len(coat.data.curves), 3), "f")
    coat.data.attributes["Triangle"].data.foreach_get("vector", roots.ravel())
    assert not mask[roots.astype(int)].any()
    radii = np.empty(len(coat.data.points), "f")
    coat.data.attributes["radius"].data.foreach_get("value", radii)
    assert radii.max() * 1000 < 0.48
    # Override viewport thinning in memory for this check only.
    for node in coat.modifiers["Surface attachment"].node_group.nodes:
        if node.type == "MATH" and node.operation == "GREATER_THAN":
            node.inputs[1].default_value = len(roots)
    points = np.empty((len(roots), 5, 3), "f")
    for frame in range(scene.frame_start, scene.frame_end + 1):
        scene.frame_set(frame)
        deps = bpy.context.evaluated_depsgraph_get()
        curves = coat.evaluated_get(deps).data
        assert len(curves.curves) == len(roots)
        curves.attributes["position"].data.foreach_get("vector", points.ravel())
        points *= 1000
        assert np.isfinite(points).all()
        check_pose(points, vertices(body.evaluated_get(deps)), protected, frame)


if __name__ == "__main__":
    verify()
