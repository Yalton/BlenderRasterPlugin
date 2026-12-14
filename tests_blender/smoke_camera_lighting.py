"""Smoke tests for camera framing, lighting, color/engine overrides, and exports."""

import math
import os

import bpy
import mathutils

from smoke_helpers import (
    SCRATCH,
    _ensure_probe_camera,
    _fresh_cube,
    check,
)


@check
def test_direction_and_angles_round_trip():
    from bl_ext.user_default.rastersheet.blender import camera as camera_module

    for azimuth, elevation in [(0.0, 0.0), (90.0, 0.0), (0.0, 30.0), (215.0, -45.0)]:
        direction = camera_module.direction_from(azimuth, elevation)
        back_az, back_el = camera_module.angles_from_direction(direction)
        assert abs(((back_az - azimuth + 180.0) % 360.0) - 180.0) < 1e-4, (azimuth, back_az)
        assert abs(back_el - elevation) < 1e-4, (elevation, back_el)


@check
def test_front_view_is_down_the_negative_y_axis():
    from bl_ext.user_default.rastersheet.blender import camera as camera_module

    direction = camera_module.direction_from(0.0, 0.0)
    assert abs(direction.x) < 1e-6
    assert abs(direction.y + 1.0) < 1e-6
    assert abs(direction.z) < 1e-6


@check
def test_auto_ortho_keeps_the_object_off_the_border_at_every_angle():
    import numpy as np
    import shutil

    scene = bpy.context.scene
    obj = _fresh_cube()
    # Move the object well away from the world origin: auto framing must not
    # depend on the object sitting at (0, 0, 0).
    obj.matrix_world = mathutils.Matrix.Translation((7.0, -3.0, 2.0))
    bpy.context.view_layer.objects.active = obj

    out = os.path.join(SCRATCH, "ortho_run")
    shutil.rmtree(out, ignore_errors=True)

    settings = scene.rastersheet
    settings.camera_mode = "AUTO_ORTHO"
    settings.azimuth = 0.0
    settings.elevation = 30.0
    settings.camera_margin = 1.2
    settings.pivot_mode = "BOUNDS_CENTER"
    settings.frame_count = 4
    settings.columns = 2
    settings.start_angle = 0.0
    # This test does not set rotation_axis, so it runs on whatever
    # main()'s per-check reset leaves as the declared default: LOCAL_Y
    # (verified directly -- see the task 11 fix report). The default sweep
    # (360 degrees over 4 frames) steps in exact 90-degree increments about
    # the cube's own centre on that axis -- a rotational symmetry of a
    # cube, so all four frames rendered bit-identical geometry (confirmed
    # by comparing world-space corner sets: they matched exactly). A sweep
    # whose steps are not multiples of 90 degrees makes the cube's square
    # cross-section trace a genuinely different (wider, "diamond")
    # axis-aligned footprint at each angle instead. Verified this holds for
    # this exact axis/pivot combination -- see the fix report for task 11
    # for the corner-set and rendered-pixel diffs.
    settings.sweep_angle = math.radians(250.0)
    settings.resolution_mode = "CUSTOM"
    settings.resolution_x = 64
    settings.resolution_y = 64
    settings.output_dir = out
    settings.filename_stem = "ortho"
    settings.export_frames = True
    settings.export_sheet = False
    settings.transparent = True

    before_camera = scene.camera
    before_cameras = len(bpy.data.cameras)

    assert bpy.ops.rastersheet.render() == {"FINISHED"}

    assert scene.camera == before_camera
    assert len(bpy.data.cameras) == before_cameras

    for index in range(1, 5):
        path = os.path.join(out, "ortho_frames", f"ortho_{index:04d}.png")
        image = bpy.data.images.load(path)
        try:
            pixels = np.empty(64 * 64 * 4, dtype=np.float32)
            image.pixels.foreach_get(pixels)
            alpha = pixels.reshape(64, 64, 4)[:, :, 3]
            assert alpha.max() > 0.5, f"frame {index} is empty"
            border = np.concatenate([alpha[0, :], alpha[-1, :], alpha[:, 0], alpha[:, -1]])
            assert border.max() < 0.01, f"frame {index} touches the border"
        finally:
            bpy.data.images.remove(image)


@check
def test_auto_ortho_recenters_a_subject_whose_origin_is_off_its_bounds_center():
    # The check above cannot exercise the recentring correction at all: with
    # BOUNDS_CENTER pivot, the rotation pivot IS the bound_box's own centre,
    # so bound_box (always an axis-aligned, self-symmetric box) stays exactly
    # symmetric about that pivot at every angle -- the measured residual
    # offset is mathematically zero regardless of whether the correction
    # code runs at all (confirmed by direct bug injection: deleting the
    # offset step left that check still green). Discriminating the fix
    # requires a pivot that does NOT coincide with the object's own bounds
    # centre, which only happens with ORIGIN pivot on a mesh whose geometry
    # isn't centred on the object's origin -- built here by shifting the
    # mesh data (not the object) after creation.
    import numpy as np
    import shutil
    import bmesh

    scene = bpy.context.scene
    name = "RasterSheetOffsetProbe"
    existing = bpy.data.objects.get(name)
    if existing:
        bpy.data.objects.remove(existing, do_unlink=True)
    mesh = bpy.data.meshes.new(f"{name}Mesh")
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new(name, mesh)
    scene.collection.objects.link(obj)
    # Shift the mesh data in local space, leaving the object's origin at
    # local (0, 0, 0) -- so the bound_box centre no longer coincides with
    # the ORIGIN pivot used below.
    obj.data.transform(mathutils.Matrix.Translation((0.35, 0.0, 0.0)))
    # A location distinct from every other probe object's position elsewhere
    # in this suite (several of which are never cleaned up): auto framing
    # only looks at the active object's own bounds, so any leftover probe
    # sharing this camera's tightly-fit frame would render into it too and
    # corrupt the border check below.
    obj.matrix_world = mathutils.Matrix.Translation((-40.0, 25.0, -10.0))
    bpy.context.view_layer.objects.active = obj

    out = os.path.join(SCRATCH, "ortho_offset_run")
    shutil.rmtree(out, ignore_errors=True)

    settings = scene.rastersheet
    settings.camera_mode = "AUTO_ORTHO"
    settings.azimuth = 60.0
    settings.elevation = 10.0
    settings.camera_margin = 1.15
    settings.pivot_mode = "ORIGIN"
    settings.rotation_axis = "WORLD_Z"
    settings.frame_count = 4
    settings.columns = 2
    settings.start_angle = 0.0
    # A small, non-multiple-of-90 sweep: large enough that the object's
    # off-centre geometry sweeps out a genuinely asymmetric silhouette, so a
    # missing recentring correction visibly clips. This used to carry a
    # caveat that it was "not a claim that the fix handles arbitrary sweeps";
    # that caveat is retired. `core.framing` now sizes the camera to the union
    # of every frame's camera-space points rather than to the widest single
    # frame, so arbitrary sweeps ARE handled -- the full-sweep orbit check
    # below is the one that proves it.
    settings.sweep_angle = math.radians(30.0)
    settings.resolution_mode = "CUSTOM"
    settings.resolution_x = 64
    settings.resolution_y = 64
    settings.output_dir = out
    settings.filename_stem = "offset"
    settings.export_frames = True
    settings.export_sheet = False
    settings.transparent = True

    before_camera = scene.camera
    before_cameras = len(bpy.data.cameras)

    assert bpy.ops.rastersheet.render() == {"FINISHED"}

    assert scene.camera == before_camera
    assert len(bpy.data.cameras) == before_cameras

    for index in range(1, 5):
        path = os.path.join(out, "offset_frames", f"offset_{index:04d}.png")
        image = bpy.data.images.load(path)
        try:
            pixels = np.empty(64 * 64 * 4, dtype=np.float32)
            image.pixels.foreach_get(pixels)
            alpha = pixels.reshape(64, 64, 4)[:, :, 3]
            assert alpha.max() > 0.5, f"frame {index} is empty"
            border = np.concatenate([alpha[0, :], alpha[-1, :], alpha[:, 0], alpha[:, -1]])
            assert border.max() < 0.01, f"frame {index} touches the border"
        finally:
            bpy.data.images.remove(image)


@check
def test_auto_ortho_covers_a_full_sweep_orbit_on_the_default_pivot():
    # The defect this check exists for: `core.framing` used to return the
    # MAXIMUM OF PER-FRAME extents, but `camera.py` places ONE camera at the
    # centre of the union of all frames. When the subject orbits instead of
    # spinning in place -- which is exactly what the default ORIGIN pivot does
    # to any mesh that is not centred on its object origin -- per-frame extents
    # stay small while the per-frame centres move, and the fixed camera cannot
    # cover the orbit. At these settings the per-frame maximum was 1.4142 where
    # 1.9092 was needed: a 1.35x shortfall, which the default 1.2 margin does
    # not absorb, and 4 of these 8 frames rendered clipped.
    #
    # Everything here is the property default except the frame count and the
    # resolution: ORIGIN pivot, a full 360-degree sweep, margin 1.2.
    import numpy as np
    import shutil
    import bmesh

    scene = bpy.context.scene
    name = "RasterSheetOrbitProbe"
    existing = bpy.data.objects.get(name)
    if existing:
        bpy.data.objects.remove(existing, do_unlink=True)
    mesh = bpy.data.meshes.new(f"{name}Mesh")
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new(name, mesh)
    scene.collection.objects.link(obj)
    # Shift the mesh data, not the object: the object's origin stays at local
    # (0, 0, 0) while its geometry sits 0.35 away from it, so an ORIGIN-pivot
    # rotation swings the geometry around a circle of radius 0.35.
    obj.data.transform(mathutils.Matrix.Translation((0.35, 0.0, 0.0)))
    # A location no other probe in this suite uses: the auto camera frames the
    # active object tightly, and any leftover probe inside that frame would
    # render into it and corrupt the border assertion below.
    obj.matrix_world = mathutils.Matrix.Translation((60.0, -35.0, 15.0))
    bpy.context.view_layer.objects.active = obj

    out = os.path.join(SCRATCH, "ortho_orbit_run")
    shutil.rmtree(out, ignore_errors=True)

    settings = scene.rastersheet
    settings.camera_mode = "AUTO_ORTHO"
    settings.azimuth = 0.0
    settings.elevation = 30.0
    settings.camera_margin = 1.2  # the declared default, stated for the record
    settings.pivot_mode = "ORIGIN"  # the declared default, stated for the record
    settings.rotation_axis = "WORLD_Z"
    settings.frame_count = 8
    settings.columns = 4
    settings.start_angle = 0.0
    settings.sweep_angle = math.radians(360.0)  # the declared default
    settings.resolution_mode = "CUSTOM"
    settings.resolution_x = 64
    settings.resolution_y = 64
    settings.output_dir = out
    settings.filename_stem = "orbit"
    settings.export_frames = True
    settings.export_sheet = False
    settings.transparent = True

    before_camera = scene.camera
    before_cameras = len(bpy.data.cameras)

    assert bpy.ops.rastersheet.render() == {"FINISHED"}

    assert scene.camera == before_camera
    assert len(bpy.data.cameras) == before_cameras

    clipped = []
    for index in range(1, 9):
        path = os.path.join(out, "orbit_frames", f"orbit_{index:04d}.png")
        image = bpy.data.images.load(path)
        try:
            pixels = np.empty(64 * 64 * 4, dtype=np.float32)
            image.pixels.foreach_get(pixels)
            alpha = pixels.reshape(64, 64, 4)[:, :, 3]
            assert alpha.max() > 0.5, f"frame {index} is empty"
            border = np.concatenate([alpha[0, :], alpha[-1, :], alpha[:, 0], alpha[:, -1]])
            if border.max() >= 0.01:
                clipped.append(index)
        finally:
            bpy.data.images.remove(image)
    assert not clipped, f"frames clipped by the frame border: {clipped}"


@check
def test_lighting_modes_all_render_and_restore_the_world():
    import shutil

    scene = bpy.context.scene
    obj = _fresh_cube()
    obj.matrix_world = mathutils.Matrix.Identity(4)
    bpy.context.view_layer.objects.active = obj
    _ensure_probe_camera(scene)

    settings = scene.rastersheet
    settings.camera_mode = "CURRENT"
    settings.frame_count = 2
    settings.columns = 2
    settings.resolution_mode = "CUSTOM"
    settings.resolution_x = 16
    settings.resolution_y = 16
    settings.export_frames = True
    settings.export_sheet = False

    before_world = scene.world
    before_worlds = len(bpy.data.worlds)

    for mode in ["MATERIAL_PREVIEW", "SCENE_WORLD", "SCENE_LIGHTS", "FLAT", "KEY_LIGHT"]:
        out = os.path.join(SCRATCH, f"light_{mode.lower()}")
        shutil.rmtree(out, ignore_errors=True)
        settings.lighting_mode = mode
        settings.output_dir = out
        settings.filename_stem = "light"
        assert bpy.ops.rastersheet.render() == {"FINISHED"}, mode
        assert os.path.isfile(os.path.join(out, "light_frames", "light_0001.png")), mode
        assert scene.world == before_world, mode
        assert len(bpy.data.worlds) == before_worlds, mode


@check
def test_apply_lighting_builds_the_expected_world_per_mode():
    # The end-to-end check above only proves a file gets written and the
    # world is restored afterwards -- both true even if apply_lighting were
    # a no-op, since SCENE_WORLD is already a no-op and a render succeeds
    # regardless of what lights the scene. This check calls apply_lighting
    # directly and inspects the temporary world's node values before
    # unwinding, so it actually distinguishes SCENE_LIGHTS (black
    # background) from FLAT (white background) from MATERIAL_PREVIEW (an
    # environment texture, or a white fallback with no bundled studio
    # light), and confirms SCENE_WORLD builds nothing at all.
    import contextlib

    from bl_ext.user_default.rastersheet.blender import lighting as lighting_module
    from bl_ext.user_default.rastersheet.blender import snapshot as snapshot_module

    scene = bpy.context.scene
    settings = scene.rastersheet
    before_world = scene.world
    before_worlds = len(bpy.data.worlds)
    before_images = len(bpy.data.images)

    with contextlib.ExitStack() as stack:
        snapshot_module.guard(stack, scene, "world")
        settings.lighting_mode = "SCENE_WORLD"
        lighting_module.apply_lighting(bpy.context, settings, stack)
        assert scene.world == before_world
        assert len(bpy.data.worlds) == before_worlds

    color_cases = {
        "SCENE_LIGHTS": lighting_module.BLACK,
        "FLAT": lighting_module.WHITE,
    }
    for mode, expected_color in color_cases.items():
        with contextlib.ExitStack() as stack:
            snapshot_module.guard(stack, scene, "world")
            settings.lighting_mode = mode
            lighting_module.apply_lighting(bpy.context, settings, stack)
            world = scene.world
            assert world != before_world, mode
            assert len(bpy.data.worlds) == before_worlds + 1, mode
            background = world.node_tree.nodes["Background"]
            assert tuple(background.inputs["Color"].default_value) == expected_color, mode
            assert background.inputs["Strength"].default_value == 1.0, mode
        assert scene.world == before_world, mode
        assert len(bpy.data.worlds) == before_worlds, mode

    with contextlib.ExitStack() as stack:
        snapshot_module.guard(stack, scene, "world")
        settings.lighting_mode = "MATERIAL_PREVIEW"
        lighting_module.apply_lighting(bpy.context, settings, stack)
        world = scene.world
        assert world != before_world
        tree = world.node_tree
        background = tree.nodes["Background"]
        environment_nodes = [n for n in tree.nodes if n.type == "TEX_ENVIRONMENT"]
        if settings.studio_light not in {"", "NONE"}:
            assert environment_nodes, "expected a bundled studio HDRI to attach"
            assert environment_nodes[0].image is not None
            assert len(bpy.data.images) == before_images + 1
        else:
            assert not environment_nodes
            assert tuple(background.inputs["Color"].default_value) == lighting_module.WHITE
    assert scene.world == before_world
    assert len(bpy.data.worlds) == before_worlds
    assert len(bpy.data.images) == before_images


@check
def test_custom_hdri_wires_the_users_image_and_strength():
    # CUSTOM_HDRI has zero coverage anywhere else: MATERIAL_PREVIEW exercises
    # the shared _attach_environment helper via a bundled studio light, but
    # this mode's own wiring -- bpy.path.abspath(settings.hdri_path) and
    # settings.hdri_strength -- is untested, and it is a user-facing mode.
    # Generate a throwaway image with non-uniform pixel content (so "some
    # image got loaded" can't be confused with "the right image got
    # loaded"), save it to scratch as a real file Blender can load back, and
    # assert the temp world's environment node is wired to exactly that
    # image and that Background strength reflects hdri_strength (2.5) rather
    # than the hardcoded 1.0 the MATERIAL_PREVIEW path always uses.
    import contextlib

    from bl_ext.user_default.rastersheet.blender import lighting as lighting_module
    from bl_ext.user_default.rastersheet.blender import snapshot as snapshot_module

    path = os.path.join(SCRATCH, "smoke_custom_hdri.png")
    generator = bpy.data.images.new("RasterSheetSmokeHDRIGen", width=4, height=4, alpha=False)
    pixels = [0.0] * (4 * 4 * 4)
    for y in range(4):
        for x in range(4):
            i = (y * 4 + x) * 4
            checker = (x + y) % 2 == 0
            pixels[i + 0] = 1.0 if checker else 0.0
            pixels[i + 1] = 0.0
            pixels[i + 2] = 0.0 if checker else 1.0
            pixels[i + 3] = 1.0
    generator.pixels.foreach_set(pixels)
    generator.filepath_raw = path
    generator.file_format = "PNG"
    generator.save()
    bpy.data.images.remove(generator)

    scene = bpy.context.scene
    settings = scene.rastersheet
    before_world = scene.world
    before_worlds = len(bpy.data.worlds)
    before_images = len(bpy.data.images)

    settings.lighting_mode = "CUSTOM_HDRI"
    settings.hdri_path = path
    settings.hdri_strength = 2.5

    with contextlib.ExitStack() as stack:
        snapshot_module.guard(stack, scene, "world")
        lighting_module.apply_lighting(bpy.context, settings, stack)
        world = scene.world
        assert world != before_world
        assert len(bpy.data.worlds) == before_worlds + 1
        assert len(bpy.data.images) == before_images + 1

        tree = world.node_tree
        background = tree.nodes["Background"]
        environment_nodes = [n for n in tree.nodes if n.type == "TEX_ENVIRONMENT"]
        assert len(environment_nodes) == 1
        loaded_image = environment_nodes[0].image
        assert loaded_image is not None
        assert os.path.abspath(bpy.path.abspath(loaded_image.filepath)) == os.path.abspath(path)

        # The Background input's *link* is what actually drives the shader
        # once a texture node feeds it -- not just leaving its unused
        # default_value at whatever it was, so assert the link exists and
        # comes from this environment node.
        color_links = background.inputs["Color"].links
        assert color_links and color_links[0].from_node == environment_nodes[0]

        assert background.inputs["Strength"].default_value == 2.5

    assert scene.world == before_world
    assert len(bpy.data.worlds) == before_worlds
    assert len(bpy.data.images) == before_images


@check
def test_view_transform_override_is_applied_and_restored():
    import shutil

    scene = bpy.context.scene
    obj = _fresh_cube()
    bpy.context.view_layer.objects.active = obj
    _ensure_probe_camera(scene)

    original_transform = None
    for candidate in ("AgX", "Filmic"):
        try:
            scene.view_settings.view_transform = candidate
            original_transform = candidate
            break
        except TypeError:
            continue
    if original_transform is None:
        print("  skip test_view_transform_override_is_applied_and_restored (OCIO fallback mode)")
        return
    settings = scene.rastersheet
    settings.lighting_mode = "FLAT"
    settings.view_transform_mode = "STANDARD"
    settings.camera_mode = "CURRENT"
    settings.frame_count = 2
    settings.resolution_mode = "CUSTOM"
    settings.resolution_x = 16
    settings.resolution_y = 16
    out = os.path.join(SCRATCH, "vt_run")
    shutil.rmtree(out, ignore_errors=True)
    settings.output_dir = out
    settings.filename_stem = "vt"
    settings.export_frames = True
    settings.export_sheet = False

    # Asserting only pre- and post-render equality to "AgX" cannot tell "the
    # override was applied during the render, then restored" apart from
    # "the override was never applied at all" -- both leave the same before
    # and after value. A render_pre handler samples the live value at the
    # moment Blender is actually about to render each frame, which can only
    # read "Standard" if run() really assigned it.
    seen_during_render = []

    def _spy(*_args):
        seen_during_render.append(bpy.context.scene.view_settings.view_transform)

    bpy.app.handlers.render_pre.append(_spy)
    try:
        assert bpy.ops.rastersheet.render() == {"FINISHED"}
    finally:
        bpy.app.handlers.render_pre.remove(_spy)

    assert seen_during_render, "render_pre handler never fired"
    assert all(value == "Standard" for value in seen_during_render), seen_during_render
    assert scene.view_settings.view_transform == original_transform


@check
def test_engine_override_resolves_and_restores():
    # This check used to be inert. Every assertion compared against `resolved`
    # or `before_engine`, and on this build both were BLENDER_EEVEE -- the
    # engine the scene already had -- so deleting run()'s assignment entirely
    # left it green (proven by running its body with the assignment skipped).
    #
    # The render_pre spy is necessary but not sufficient: it only defeats
    # before/after blindness when the BEFORE value differs from the expected
    # one. What makes this check discriminate is the line below, which parks
    # the scene on a third engine -- BLENDER_WORKBENCH, registered in every
    # build and never what resolve_engine() returns -- so the spy can only
    # read the resolved engine if run() really assigned it, and the
    # restoration assertion can only hold if the snapshot really put
    # Workbench back.
    import shutil

    from bl_ext.user_default.rastersheet.blender import operator as operator_module

    scene = bpy.context.scene
    obj = _fresh_cube()
    bpy.context.view_layer.objects.active = obj
    _ensure_probe_camera(scene)

    # Cycles is the branch that shipped dead: resolve_engine() used to read
    # scene.render.bl_rna.properties["engine"].enum_items, a compile-time RNA
    # stub that lists neither CYCLES nor BLENDER_WORKBENCH even though both
    # assign successfully, so validation rejected Cycles with a false claim
    # that the build lacked it. Both branches are exercised here so it cannot
    # ship dead again.
    expected = {
        "EEVEE": operator_module.resolve_engine(scene, "EEVEE"),
        "CYCLES": operator_module.resolve_engine(scene, "CYCLES"),
    }
    assert expected["EEVEE"] in {"BLENDER_EEVEE", "BLENDER_EEVEE_NEXT"}, expected
    assert expected["CYCLES"] == "CYCLES", expected

    settings = scene.rastersheet
    settings.lighting_mode = "FLAT"
    settings.camera_mode = "CURRENT"
    settings.frame_count = 2
    settings.resolution_mode = "CUSTOM"
    settings.resolution_x = 16
    settings.resolution_y = 16
    settings.export_frames = True
    settings.export_sheet = False
    # Cycles' default sample count would make this check take minutes at any
    # resolution; one sample is enough to prove which engine rendered.
    scene.cycles.samples = 1

    for mode, resolved in sorted(expected.items()):
        out = os.path.join(SCRATCH, f"engine_run_{mode.lower()}")
        shutil.rmtree(out, ignore_errors=True)
        settings.output_dir = out
        settings.filename_stem = "engine"
        settings.engine_mode = mode

        # A third engine, distinct from both the scene default and every
        # value resolve_engine() can return. Without it, "the override was
        # applied and restored" and "the override was never applied" are
        # indistinguishable.
        scene.render.engine = "BLENDER_WORKBENCH"
        before_engine = scene.render.engine
        assert before_engine != resolved, (before_engine, resolved)

        # Sample the live engine at the moment of each actual render call,
        # not just before and after.
        seen_during_render = []

        def _spy(*_args):
            seen_during_render.append(bpy.context.scene.render.engine)

        bpy.app.handlers.render_pre.append(_spy)
        try:
            assert bpy.ops.rastersheet.render() == {"FINISHED"}, mode
        finally:
            bpy.app.handlers.render_pre.remove(_spy)

        assert seen_during_render, f"render_pre handler never fired for {mode}"
        assert all(value == resolved for value in seen_during_render), (
            mode,
            seen_during_render,
        )
        assert scene.render.engine == before_engine, (mode, scene.render.engine)
        assert os.path.exists(os.path.join(out, "engine_frames", "engine_0001.png")), mode


@check
def test_full_export_writes_sheet_json_and_tres():
    import json
    import shutil

    scene = bpy.context.scene
    obj = _fresh_cube()
    obj.matrix_world = mathutils.Matrix.Identity(4)
    bpy.context.view_layer.objects.active = obj
    _ensure_probe_camera(scene)

    out = os.path.join(SCRATCH, "full_run")
    shutil.rmtree(out, ignore_errors=True)

    settings = scene.rastersheet
    settings.camera_mode = "CURRENT"
    settings.lighting_mode = "FLAT"
    settings.rotation_axis = "LOCAL_Z"
    settings.frame_count = 4
    settings.columns = 2
    settings.sheet_mode = "GRID"
    settings.resolution_mode = "CUSTOM"
    settings.resolution_x = 32
    settings.resolution_y = 32
    settings.output_dir = out
    settings.filename_stem = "full"
    settings.animation_name = "spin"
    settings.fps = 12.0
    settings.loop = True
    # Distinctive, non-default values: the default clockwise is True, the
    # default start_angle is 0, and the default sweep_angle is 360 degrees.
    # If operator.py's math.degrees() calls on start_angle/sweep_angle were
    # dropped or crossed, these numbers would come out wrong (or in radians)
    # in a way that a default-valued assertion could not distinguish.
    settings.clockwise = False
    settings.start_angle = math.radians(15.0)
    settings.sweep_angle = math.radians(200.0)
    settings.export_frames = True
    settings.export_sheet = True
    settings.export_json = True
    settings.export_godot = True
    # No trailing slash, and padded with whitespace: the assertion below is
    # only true if the operator normalizes the prefix before joining it to the
    # sheet's filename. validate() tests `godot_res_prefix.strip()`, so this
    # value is ACCEPTED -- run() used to then use the unstripped value and bake
    # the padding into the resource path.
    settings.godot_res_prefix = "  res://sprites  "

    assert bpy.ops.rastersheet.render() == {"FINISHED"}

    with open(os.path.join(out, "full.json"), encoding="utf-8") as handle:
        document = json.load(handle)
    assert document["image"] == "full.png"
    assert document["frame_count"] == 4
    assert (document["columns"], document["rows"]) == (2, 2)
    assert (document["sheet_width"], document["sheet_height"]) == (64, 64)
    assert document["rotation"]["axis"] == "LOCAL_Z"
    assert abs(document["rotation"]["start_angle"] - 15.0) < 1e-3, document["rotation"]
    assert abs(document["rotation"]["sweep_angle"] - 200.0) < 1e-3, document["rotation"]
    assert document["rotation"]["clockwise"] is False

    with open(os.path.join(out, "full.tres"), encoding="utf-8") as handle:
        tres = handle.read()
    assert 'path="res://sprites/full.png"' in tres, tres.splitlines()[2]
    assert "load_steps=6" in tres
    assert tres.count("AtlasTexture_") == 8  # one declaration and one reference each


@check
def test_godot_export_requires_a_sheet():
    scene = bpy.context.scene
    obj = _fresh_cube()
    bpy.context.view_layer.objects.active = obj
    _ensure_probe_camera(scene)

    settings = scene.rastersheet
    settings.export_sheet = False
    settings.export_godot = True
    # Same bpy.ops quirk noted on test_render_rejects_a_missing_camera_
    # without_touching_the_scene above: an ERROR-level self.report() plus a
    # {'CANCELLED'} return surfaces as a RuntimeError through bpy.ops, not as
    # the returned dict.
    try:
        result = bpy.ops.rastersheet.render()
    except RuntimeError as exc:
        assert "sheet" in str(exc).lower(), exc
    else:
        raise AssertionError(f"expected a RuntimeError, got {result}")


@check
def test_json_only_export_without_a_sheet():
    """`layout` is built unconditionally in run(), before the `export_sheet`
    gate, precisely so this combination works. Before that hoist, `layout`
    was only bound inside `if settings.export_sheet:`, so building the JSON
    document here would raise NameError.
    """
    import json
    import shutil

    scene = bpy.context.scene
    obj = _fresh_cube()
    bpy.context.view_layer.objects.active = obj
    _ensure_probe_camera(scene)

    out = os.path.join(SCRATCH, "json_only_run")
    shutil.rmtree(out, ignore_errors=True)

    settings = scene.rastersheet
    settings.camera_mode = "CURRENT"
    settings.lighting_mode = "FLAT"
    settings.frame_count = 4
    settings.columns = 2
    settings.sheet_mode = "GRID"
    settings.resolution_mode = "CUSTOM"
    settings.resolution_x = 16
    settings.resolution_y = 16
    settings.output_dir = out
    settings.filename_stem = "jsononly"
    settings.export_frames = False
    settings.export_sheet = False
    settings.export_json = True
    settings.export_godot = False

    assert bpy.ops.rastersheet.render() == {"FINISHED"}

    with open(os.path.join(out, "jsononly.json"), encoding="utf-8") as handle:
        document = json.load(handle)
    assert document["image"] == "jsononly.png"
    assert (document["columns"], document["rows"]) == (2, 2)
    assert (document["sheet_width"], document["sheet_height"]) == (32, 32)
    assert not os.path.exists(os.path.join(out, "jsononly.png"))


@check
def test_godot_export_requires_a_prefix():
    scene = bpy.context.scene
    obj = _fresh_cube()
    bpy.context.view_layer.objects.active = obj
    _ensure_probe_camera(scene)

    settings = scene.rastersheet
    settings.export_sheet = True
    settings.export_godot = True
    settings.godot_res_prefix = "   "
    # Same bpy.ops quirk noted above: ERROR-level self.report() plus a
    # {'CANCELLED'} return surfaces as a RuntimeError, not the returned dict.
    try:
        result = bpy.ops.rastersheet.render()
    except RuntimeError as exc:
        assert "prefix" in str(exc).lower(), exc
    else:
        raise AssertionError(f"expected a RuntimeError, got {result}")


