"""The per-frame render loop.

This is a generator that yields once per completed frame. V1 drives it to
completion synchronously, but writing it this way means a modal timer operator
can drive the same code later without a rewrite.
"""

import os

import bpy

from ..core.paths import frame_filename
from ..core.rotation import frame_matrix


def _render_still(context, scene):
    if context is not None and scene != context.scene:
        with context.temp_override(scene=scene):
            bpy.ops.render.render(write_still=True)
    else:
        bpy.ops.render.render(write_still=True)


def _update_view_layer(context, scene):
    if context is not None and scene == context.scene:
        context.view_layer.update()
    else:
        scene.view_layers[0].update()


def frame_jobs(context, scene, obj, frame_matrices, frames_dir, stem):
    for index, matrix in enumerate(frame_matrices):
        obj.matrix_world = matrix
        _update_view_layer(context, scene)
        scene.render.filepath = os.path.join(frames_dir, frame_filename(stem, index))
        _render_still(context, scene)
        yield index


def render_frames(
    context,
    scene,
    rotation_roots,
    angles,
    timeline_frames,
    axis,
    pivot,
    frames_dir,
    stem,
    *,
    is_animated=False,
):
    """Render every `(angle, timeline_frame)` pair, yielding completed count.

    Loops outer over timeline frames (so `scene.frame_set(f)` runs once per
    unique timeline frame) and inner over angles, writing each PNG to its
    row-major cell index `angle_index * len(timeline_frames) + timeline_index`.
    """
    original_matrices = {obj: obj.matrix_world.copy() for obj in rotation_roots}
    num_timeline = len(timeline_frames)
    completed = 0

    for t_idx, frame_num in enumerate(timeline_frames):
        if is_animated or frame_num != scene.frame_current:
            for obj, orig in original_matrices.items():
                obj.matrix_world = orig
            scene.frame_set(frame_num)

        base_matrices = {obj: obj.matrix_world.copy() for obj in rotation_roots}

        for a_idx, angle in enumerate(angles):
            for obj in rotation_roots:
                obj.matrix_world = frame_matrix(base_matrices[obj], axis, angle, pivot)
            _update_view_layer(context, scene)
            cell_index = a_idx * num_timeline + t_idx
            scene.render.filepath = os.path.join(frames_dir, frame_filename(stem, cell_index))
            _render_still(context, scene)
            completed += 1
            yield completed - 1
