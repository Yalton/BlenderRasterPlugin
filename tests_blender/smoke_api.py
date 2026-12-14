"""Headless Blender smoke tests for the programmatic Python API.

Covers:
  - programmatic single still (`mode="still"`)
  - programmatic turntable sheet (`mode="turntable"`) with JSON + Godot `.tres`
  - multi-object & EMPTY-hierarchy target with `include_children=True` + isolation
  - collection target
  - timeline animation frames (single-angle and multi-angle x multi-frame)
  - Cycles sample, denoising, and device controls + snapshot restoration
  - complete scene state restoration (transforms, hide_render, frame_current, Cycles)
"""

import json
import os
import shutil

import bpy
from mathutils import Vector

from smoke_helpers import MODULE, SCRATCH, _fresh_cube, _matrices_close, check


def _api():
    import importlib

    return importlib.import_module(f"{MODULE}.blender.api")


def _load_rgba(path):
    import numpy as np

    image = bpy.data.images.load(path, check_existing=False)
    try:
        w, h = image.size
        buf = np.empty(w * h * 4, dtype=np.float32)
        image.pixels.foreach_get(buf)
        return buf.reshape(h, w, 4), (w, h)
    finally:
        bpy.data.images.remove(image)


@check
def test_api_programmatic_still_without_active_object():
    api = _api()
    cube = _fresh_cube("ApiStillCube")
    cube.location = (0.0, 0.0, 0.0)
    # Explicitly clear active object and selection to prove headless API does not need them.
    bpy.context.view_layer.objects.active = None
    for obj in bpy.context.scene.objects:
        obj.select_set(False)

    out = os.path.join(SCRATCH, "api_still")
    shutil.rmtree(out, ignore_errors=True)

    config = api.RenderConfig(
        output_dir=out,
        filename_stem="card_still",
        mode="still",
        target="ApiStillCube",
        tile_width=32,
        tile_height=32,
        engine="WORKBENCH",
        lighting_mode="FLAT",
        camera_mode="AUTO_ORTHO",
        export_sheet=True,
        export_frames=False,
        export_json=True,
        export_godot=False,
    )
    result = api.render_sprites(config)

    assert result.frame_count == 1
    assert (result.sheet_width, result.sheet_height) == (32, 32)
    assert (result.frame_width, result.frame_height) == (32, 32)
    assert result.sheet_path == os.path.join(out, "card_still.png")
    assert result.metadata_path == os.path.join(out, "card_still.json")
    assert result.godot_tres_path is None
    assert result.frame_paths == ()
    assert os.path.isfile(result.sheet_path)
    assert os.path.isfile(result.metadata_path)
    assert not os.path.exists(os.path.join(out, "card_still_frames"))

    pixels, size = _load_rgba(result.sheet_path)
    assert size == (32, 32)
    assert (pixels[..., 3] > 0.5).any(), "still render produced an empty transparent image"
    assert bpy.context.view_layer.objects.active is None


@check
def test_api_programmatic_turntable_sheet_and_godot():
    api = _api()
    cube = _fresh_cube("ApiTurnCube")
    before_matrix = cube.matrix_world.copy()
    bpy.context.view_layer.objects.active = None

    out = os.path.join(SCRATCH, "api_turntable")
    shutil.rmtree(out, ignore_errors=True)

    config = api.RenderConfig(
        output_dir=out,
        filename_stem="hero_spin",
        mode="turntable",
        target=cube,
        tile_width=24,
        tile_height=24,
        frame_count=4,
        columns=2,
        engine="WORKBENCH",
        lighting_mode="FLAT",
        camera_mode="AUTO_ORTHO",
        export_sheet=True,
        export_frames=True,
        export_json=True,
        export_godot=True,
        godot_res_prefix="res://sprites/",
        animation_name="spin",
    )
    result = api.render_sprites(config)

    assert result.frame_count == 4
    assert (result.columns, result.rows) == (2, 2)
    assert (result.sheet_width, result.sheet_height) == (48, 48)
    assert len(result.frame_paths) == 4
    assert all(os.path.isfile(p) for p in result.frame_paths)
    assert os.path.isfile(result.sheet_path)
    assert os.path.isfile(result.metadata_path)
    assert os.path.isfile(result.godot_tres_path)

    with open(result.metadata_path, encoding="utf-8") as handle:
        meta = json.load(handle)
    assert meta["frame_count"] == 4
    assert len(meta["frames"]) == 4
    assert [f["angle_deg"] for f in meta["frames"]] == [0.0, -90.0, -180.0, -270.0]
    assert _matrices_close(cube.matrix_world, before_matrix)


@check
def test_api_empty_hierarchy_and_isolation_restores_state():
    api = _api()
    scene = bpy.context.scene

    parent = bpy.data.objects.new("ApiRigEmpty", None)
    scene.collection.objects.link(parent)
    parent.location = (1.0, 0.0, 0.0)

    child_a = _fresh_cube("ApiRigChildA")
    child_b = _fresh_cube("ApiRigChildB")
    child_a.parent = parent
    child_b.parent = parent
    child_a.location = (-1.5, 0.0, 0.0)
    child_b.location = (1.5, 0.0, 0.0)

    bystander = _fresh_cube("ApiBystander")
    bystander.location = (0.0, 0.0, 0.0)
    bystander.hide_render = False

    bpy.context.view_layer.update()
    parent_before = parent.matrix_world.copy()
    child_a_before = child_a.matrix_world.copy()
    child_b_before = child_b.matrix_world.copy()

    out = os.path.join(SCRATCH, "api_hierarchy")
    shutil.rmtree(out, ignore_errors=True)

    bystander_hidden_during_render = []

    def _spy(*_args):
        bystander_hidden_during_render.append(bystander.hide_render)

    bpy.app.handlers.render_pre.append(_spy)
    try:
        result = api.render_sprites(
            api.RenderConfig(
                output_dir=out,
                filename_stem="rig",
                target=parent,
                include_children=True,
                isolate_target=True,
                tile_width=32,
                tile_height=32,
                frame_count=2,
                engine="WORKBENCH",
                lighting_mode="FLAT",
                camera_mode="AUTO_ORTHO",
            )
        )
    finally:
        bpy.app.handlers.render_pre.remove(_spy)

    assert result.frame_count == 2
    assert bystander_hidden_during_render and all(bystander_hidden_during_render)
    assert bystander.hide_render is False
    assert _matrices_close(parent.matrix_world, parent_before)
    assert _matrices_close(child_a.matrix_world, child_a_before)
    assert _matrices_close(child_b.matrix_world, child_b_before)

    bpy.data.objects.remove(child_a, do_unlink=True)
    bpy.data.objects.remove(child_b, do_unlink=True)
    bpy.data.objects.remove(parent, do_unlink=True)
    bpy.data.objects.remove(bystander, do_unlink=True)


@check
def test_api_collection_target():
    api = _api()
    scene = bpy.context.scene
    col = bpy.data.collections.new("ApiSubjectCol")
    scene.collection.children.link(col)

    part_a = _fresh_cube("ApiColA")
    part_b = _fresh_cube("ApiColB")
    scene.collection.objects.unlink(part_a)
    scene.collection.objects.unlink(part_b)
    col.objects.link(part_a)
    col.objects.link(part_b)
    part_a.location = (-1.0, 0.0, 0.0)
    part_b.location = (1.0, 0.0, 0.0)

    bpy.context.view_layer.update()
    before_a = part_a.matrix_world.copy()
    before_b = part_b.matrix_world.copy()

    out = os.path.join(SCRATCH, "api_collection")
    shutil.rmtree(out, ignore_errors=True)

    result = api.render_sprites(
        api.RenderConfig(
            output_dir=out,
            filename_stem="col_sheet",
            collection="ApiSubjectCol",
            tile_width=32,
            tile_height=32,
            frame_count=2,
            engine="WORKBENCH",
            lighting_mode="FLAT",
            camera_mode="AUTO_ORTHO",
        )
    )

    assert result.frame_count == 2
    assert os.path.isfile(result.sheet_path)
    assert _matrices_close(part_a.matrix_world, before_a)
    assert _matrices_close(part_b.matrix_world, before_b)

    bpy.data.objects.remove(part_a, do_unlink=True)
    bpy.data.objects.remove(part_b, do_unlink=True)
    bpy.data.collections.remove(col)


@check
def test_api_timeline_animation_frames_and_restore():
    api = _api()
    scene = bpy.context.scene
    scene.frame_set(7)

    cube = _fresh_cube("ApiAnimCube")
    cube.location = Vector((0.0, 0.0, 0.0))
    cube.keyframe_insert(data_path="location", frame=1)
    cube.location = Vector((0.0, 0.0, 2.0))
    cube.keyframe_insert(data_path="location", frame=5)

    out = os.path.join(SCRATCH, "api_anim")
    shutil.rmtree(out, ignore_errors=True)

    seen_frames = []

    def _spy(*_args):
        seen_frames.append(bpy.context.scene.frame_current)

    bpy.app.handlers.render_pre.append(_spy)
    try:
        result = api.render_sprites(
            api.RenderConfig(
                output_dir=out,
                filename_stem="anim_sheet",
                mode="turntable",
                target=cube,
                frame_count=2,
                frame_start=1,
                frame_end=5,
                frame_step=2,
                columns=3,
                tile_width=24,
                tile_height=24,
                engine="WORKBENCH",
                lighting_mode="FLAT",
                camera_mode="AUTO_ORTHO",
                export_json=True,
            )
        )
    finally:
        bpy.app.handlers.render_pre.remove(_spy)

    # 2 angles x 3 timeline frames (1, 3, 5) = 6 cells
    assert result.frame_count == 6
    assert (result.columns, result.rows) == (3, 2)
    assert set(seen_frames) == {1, 3, 5}, seen_frames
    assert result.metadata["timeline_frames"] == [1, 3, 5]
    assert len(result.metadata["frames"]) == 6
    assert [f["timeline_frame"] for f in result.metadata["frames"]] == [1, 3, 5, 1, 3, 5]
    assert [f["angle_index"] for f in result.metadata["frames"]] == [0, 0, 0, 1, 1, 1]
    # Original timeline frame restored
    assert scene.frame_current == 7

    bpy.data.objects.remove(cube, do_unlink=True)


@check
def test_api_cycles_controls_and_restoration():
    api = _api()
    scene = bpy.context.scene
    if "CYCLES" not in api.registered_engine_ids():
        print("  skip test_api_cycles_controls_and_restoration (Cycles unavailable)")
        return

    cube = _fresh_cube("ApiCyclesCube")
    before_samples = scene.cycles.samples
    before_denoise = scene.cycles.use_denoising
    before_device = scene.cycles.device
    before_engine = scene.render.engine

    out = os.path.join(SCRATCH, "api_cycles")
    shutil.rmtree(out, ignore_errors=True)

    seen = []

    def _spy(*_args):
        seen.append(
            (
                bpy.context.scene.render.engine,
                bpy.context.scene.cycles.samples,
                bpy.context.scene.cycles.use_denoising,
                bpy.context.scene.cycles.device,
            )
        )

    bpy.app.handlers.render_pre.append(_spy)
    try:
        result = api.render_sprites(
            api.RenderConfig(
                output_dir=out,
                filename_stem="cycles_still",
                mode="still",
                target=cube,
                tile_width=16,
                tile_height=16,
                engine="CYCLES",
                cycles_samples=4,
                cycles_use_denoising=False,
                cycles_device="AUTO",
                lighting_mode="FLAT",
                camera_mode="AUTO_ORTHO",
            )
        )
    finally:
        bpy.app.handlers.render_pre.remove(_spy)

    assert result.frame_count == 1
    assert os.path.isfile(result.sheet_path)
    assert seen, "render_pre never fired"
    assert seen[0][0] == "CYCLES"
    assert seen[0][1] == 4
    assert seen[0][2] is False
    assert seen[0][3] in {"CPU", "GPU"}

    # All Cycles & engine settings restored
    assert scene.render.engine == before_engine
    assert scene.cycles.samples == before_samples
    assert scene.cycles.use_denoising == before_denoise
    assert scene.cycles.device == before_device

    bpy.data.objects.remove(cube, do_unlink=True)
