"""Smoke tests for stylize effects, Render Still, key light, and look presets."""

import math
import os

import bpy

from smoke_helpers import (
    SCRATCH,
    _ensure_probe_camera,
    _fresh_cube,
    _matrices_close,
    check,
)


def _stylize_probe(name, out):
    """A cube with one material, a camera, and settings for a tiny render."""
    import shutil

    scene = bpy.context.scene
    # Stylize applies to every visible object, so earlier checks' probes --
    # all at the origin -- would render into this one. Clear them out.
    for leftover in [o for o in scene.objects if o.type in {"MESH", "CURVE", "FONT"}]:
        bpy.data.objects.remove(leftover, do_unlink=True)
    obj = _fresh_cube(name)
    bpy.context.view_layer.objects.active = obj
    _ensure_probe_camera(scene)
    shutil.rmtree(out, ignore_errors=True)

    settings = scene.rastersheet
    settings.frame_count = 2
    settings.resolution_mode = "CUSTOM"
    settings.resolution_x = 32
    settings.resolution_y = 32
    settings.output_dir = out
    settings.filename_stem = "probe"
    settings.export_frames = True
    settings.export_sheet = True
    settings.export_json = False
    settings.export_godot = False
    settings.camera_mode = "AUTO_ORTHO"
    settings.engine_mode = "EEVEE"
    return scene, obj, settings


def _spy_during_render(read):
    """Run `read()` inside each frame's render_pre and collect what it saw."""
    seen = []

    def spy(*_args):
        seen.append(read())

    bpy.app.handlers.render_pre.append(spy)
    return seen, spy


@check
def test_stylize_effects_are_all_off_by_default():
    settings = bpy.context.scene.rastersheet
    flags = [p.identifier for p in settings.bl_rna.properties if p.identifier.startswith("stylize_")]
    assert len(flags) == 6, flags
    toon = settings.bl_rna.properties
    neutral = {"toon_matte": False, "toon_smooth": False, "toon_flat_color": False,
               "toon_faceted": False, "toon_rim": False, "toon_brightness": 1.0,
               "toon_saturation": 1.0, "toon_ink_shadows": 0.0}
    for name, value in neutral.items():
        assert toon[name].default == value, (name, toon[name].default)
    assert not any(getattr(settings, flag) for flag in flags), flags


@check
def test_toon_and_ink_outline_apply_during_render_and_unwind():
    import os

    scene, obj, settings = _stylize_probe("StylizeProbe", os.path.join(SCRATCH, "stylize_run"))
    original = bpy.data.materials.new("StylizeProbeMaterial")
    original.use_nodes = True
    obj.data.materials.append(original)
    settings.stylize_toon = True
    settings.stylize_outline_3d = True

    materials_before = set(bpy.data.materials)
    seen, spy = _spy_during_render(
        lambda: (
            [slot.material.name if slot.material else None for slot in obj.material_slots],
            [modifier.type for modifier in obj.modifiers],
        )
    )
    try:
        result = bpy.ops.rastersheet.render()
    finally:
        bpy.app.handlers.render_pre.remove(spy)
    assert result == {"FINISHED"}, result

    slot_names, modifiers = seen[0]
    # Slot 0 rendered with a toon copy, never the authored material, and the
    # outline material rode along as an extra slot behind a Solidify hull.
    assert slot_names[0] not in {None, "StylizeProbeMaterial"}, slot_names
    assert slot_names[-1] == "RasterSheet Outline", slot_names
    assert modifiers == ["SOLIDIFY"], modifiers

    assert [slot.material for slot in obj.material_slots] == [original]
    assert len(obj.data.materials) == 1
    assert len(obj.modifiers) == 0
    assert set(bpy.data.materials) == materials_before
    # The authored node tree was never rewired.
    assert not any(node.bl_idname == "ShaderNodeShaderToRGB" for node in original.node_tree.nodes)


@check
def test_toon_and_ink_outline_handle_a_mesh_with_no_materials():
    import os

    scene, obj, settings = _stylize_probe("StylizeBareProbe", os.path.join(SCRATCH, "stylize_bare"))
    settings.stylize_toon = True
    settings.stylize_outline_3d = True

    materials_before = set(bpy.data.materials)
    seen, spy = _spy_during_render(lambda: [slot.material.name if slot.material else None for slot in obj.material_slots])
    try:
        result = bpy.ops.rastersheet.render()
    finally:
        bpy.app.handlers.render_pre.remove(spy)
    assert result == {"FINISHED"}, result

    # The object's own faces must not be drawn by the outline material.
    assert seen[0][0] not in {None, "RasterSheet Outline"}, seen[0]
    assert len(obj.data.materials) == 0
    assert len(obj.modifiers) == 0
    assert set(bpy.data.materials) == materials_before


@check
def test_ink_outline_hull_stays_within_its_width_at_sharp_corners():
    # A frag grenade's lever rendered a black triangle the size of the
    # grenade: Solidify's even-thickness mode blows a vertex out at a
    # near-degenerate corner. A needle-thin wedge reproduces that corner.
    import contextlib

    import bmesh

    from bl_ext.user_default.rastersheet.blender import stylize as stylize_module

    name = "OutlineNeedleProbe"
    existing = bpy.data.objects.get(name)
    if existing:
        bpy.data.objects.remove(existing, do_unlink=True)
    mesh = bpy.data.meshes.new(name)
    bm = bmesh.new()
    verts = [bm.verts.new(co) for co in ((0, 0, 0), (1, 0, 0), (1, 0.001, 0), (0.5, 0, 0.001))]
    for face in ((0, 1, 2), (0, 3, 1), (1, 3, 2), (2, 3, 0)):
        bm.faces.new([verts[i] for i in face])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)

    width = 0.02
    try:
        with contextlib.ExitStack() as stack:
            stylize_module.apply_outline(stack, [obj], width, (0.0, 0.0, 0.0, 1.0))
            evaluated = obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
            reach = max(abs(c) for corner in evaluated.bound_box for c in corner)
        assert reach <= 1.0 + 2 * width, reach
    finally:
        bpy.data.objects.remove(obj, do_unlink=True)


@check
def test_toon_matte_and_smooth_rewire_only_the_copy():
    import contextlib

    from bl_ext.user_default.rastersheet.blender import stylize as stylize_module

    obj = _fresh_cube("ToonDetailProbe")
    material = bpy.data.materials.new("ToonDetailMaterial")
    material.use_nodes = True
    tree = material.node_tree
    principled = tree.nodes["Principled BSDF"]
    output = tree.get_output_node("ALL")
    noise = tree.nodes.new("ShaderNodeTexNoise")
    normal_map = tree.nodes.new("ShaderNodeNormalMap")
    displacement = tree.nodes.new("ShaderNodeDisplacement")
    tree.links.new(noise.outputs["Fac"], principled.inputs["Metallic"])
    tree.links.new(noise.outputs["Fac"], principled.inputs["Roughness"])
    tree.links.new(noise.outputs["Color"], principled.inputs["Base Color"])
    tree.links.new(normal_map.outputs["Normal"], principled.inputs["Normal"])
    tree.links.new(displacement.outputs[0], output.inputs["Displacement"])
    obj.data.materials.append(material)

    def linked(node_tree, node_type, socket):
        node = next(n for n in node_tree.nodes if n.bl_idname == node_type)
        return node.inputs[socket].is_linked, node.inputs[socket]

    with contextlib.ExitStack() as stack:
        stylize_module.apply_toon(stack, [obj], stylize_module.ToonLook(matte=True, smooth=True))
        copy = obj.material_slots[0].material.node_tree
        metallic_linked, metallic = linked(copy, "ShaderNodeBsdfPrincipled", "Metallic")
        assert not metallic_linked and metallic.default_value == 0.0
        for socket in ("Roughness", "Normal"):
            assert not linked(copy, "ShaderNodeBsdfPrincipled", socket)[0], socket
        assert not linked(copy, "ShaderNodeOutputMaterial", "Displacement")[0]
        # Paint survives: color textures are not lighting detail.
        assert linked(copy, "ShaderNodeBsdfPrincipled", "Base Color")[0]

    for socket in ("Metallic", "Roughness", "Normal", "Base Color"):
        assert principled.inputs[socket].is_linked, socket
    assert output.inputs["Displacement"].is_linked
    bpy.data.objects.remove(obj, do_unlink=True)


@check
def test_toon_flat_color_faceted_and_rim_rewire_only_the_copy():
    import contextlib

    from bl_ext.user_default.rastersheet.blender import stylize as stylize_module

    obj = _fresh_cube("ToonFlatProbe")
    material = bpy.data.materials.new("ToonFlatMaterial")
    material.use_nodes = True
    tree = material.node_tree
    principled = tree.nodes["Principled BSDF"]
    image = bpy.data.images.new("ToonFlatTexture", 2, 1, alpha=False)
    image.pixels.foreach_set([1.0, 0.0, 0.0, 1.0, 0.0, 0.0, 1.0, 1.0])  # red | blue
    texture = tree.nodes.new("ShaderNodeTexImage")
    texture.image = image
    tree.links.new(texture.outputs["Color"], principled.inputs["Base Color"])
    obj.data.materials.append(material)

    look = stylize_module.ToonLook(flat_color=True, faceted=True, rim=True)
    try:
        with contextlib.ExitStack() as stack:
            stylize_module.apply_toon(stack, [obj], look)
            copy = obj.material_slots[0].material.node_tree
            bsdf = next(n for n in copy.nodes if n.bl_idname == "ShaderNodeBsdfPrincipled")
            base = bsdf.inputs["Base Color"]
            assert not base.is_linked
            # The mean of pure red and pure blue, averaged in linear space.
            r, g, b, _ = base.default_value
            assert abs(r - 0.5) < 0.02 and g < 0.02 and abs(b - 0.5) < 0.02, tuple(base.default_value)
            normal_source = bsdf.inputs["Normal"].links[0].from_socket
            assert normal_source.name == "True Normal", normal_source.name
            assert any(n.bl_idname == "ShaderNodeLayerWeight" for n in copy.nodes)

        assert principled.inputs["Base Color"].is_linked
        assert not principled.inputs["Normal"].is_linked
        assert not any(n.bl_idname == "ShaderNodeLayerWeight" for n in tree.nodes)
    finally:
        bpy.data.objects.remove(obj, do_unlink=True)
        bpy.data.images.remove(image)


@check
def test_toon_shading_refuses_a_non_eevee_engine():
    import os

    scene, obj, settings = _stylize_probe("StylizeCyclesProbe", os.path.join(SCRATCH, "stylize_cycles"))
    settings.engine_mode = "CYCLES"
    settings.stylize_toon = True
    try:
        result = bpy.ops.rastersheet.render()
    except RuntimeError as exc:
        assert "Eevee" in str(exc), exc
    else:
        raise AssertionError(f"expected a RuntimeError, got {result}")


@check
def test_post_effects_change_pixels_but_not_frame_size():
    import os

    import numpy as np

    def pixels(path):
        image = bpy.data.images.load(path, check_existing=False)
        try:
            buffer = np.empty(image.size[0] * image.size[1] * 4, dtype=np.float32)
            image.pixels.foreach_get(buffer)
            return tuple(image.size), buffer
        finally:
            bpy.data.images.remove(image)

    out = os.path.join(SCRATCH, "stylize_post")
    scene, obj, settings = _stylize_probe("StylizePostProbe", out)
    settings.camera_margin = 2.0  # room around the cube for the ink band
    assert bpy.ops.rastersheet.render() == {"FINISHED"}
    plain_size, plain = pixels(os.path.join(out, "probe_frames", "probe_0001.png"))

    settings.stylize_silhouette = True
    settings.silhouette_width = 2
    settings.stylize_posterize = True
    settings.stylize_glow = True
    settings.stylize_pixelate = True
    settings.pixel_size = 2
    assert bpy.ops.rastersheet.render() == {"FINISHED"}
    styled_size, styled = pixels(os.path.join(out, "probe_frames", "probe_0001.png"))
    sheet_size, _ = pixels(os.path.join(out, "probe.png"))

    assert styled_size == plain_size == (32, 32), (styled_size, plain_size)
    assert sheet_size == (64, 32), sheet_size
    # The ink band covers pixels the plain render left transparent.
    assert (styled[3::4] > 0.5).sum() > (plain[3::4] > 0.5).sum()


@check
def test_a_single_frame_renders_a_one_cell_sheet():
    import os

    out = os.path.join(SCRATCH, "still_run")
    scene, obj, settings = _stylize_probe("StillProbe", out)
    settings.frame_count = 1
    before = obj.matrix_world.copy()
    assert bpy.ops.rastersheet.render() == {"FINISHED"}
    assert sorted(os.listdir(os.path.join(out, "probe_frames"))) == ["probe_0001.png"]
    assert os.path.isfile(os.path.join(out, "probe.png"))
    assert _matrices_close(obj.matrix_world, before)


@check
def test_render_still_writes_one_image_and_leaves_the_settings_alone():
    import os

    out = os.path.join(SCRATCH, "still_button")
    scene, obj, settings = _stylize_probe("StillButtonProbe", out)
    settings.frame_count = 8
    settings.export_json = True
    assert bpy.ops.rastersheet.render_still() == {"FINISHED"}

    assert sorted(os.listdir(out)) == ["probe.png"], sorted(os.listdir(out))
    image = bpy.data.images.load(os.path.join(out, "probe.png"), check_existing=False)
    try:
        assert tuple(image.size) == (32, 32), tuple(image.size)
    finally:
        bpy.data.images.remove(image)
    assert settings.frame_count == 8
    assert settings.export_frames and settings.export_json


@check
def test_toon_ink_shadows_and_brightness_darken_the_render():
    import os

    import numpy as np

    out = os.path.join(SCRATCH, "toon_look")
    scene, obj, settings = _stylize_probe("ToonLookProbe", out)
    material = bpy.data.materials.new("ToonLookMaterial")
    material.use_nodes = True
    # Mid grey: white under flat white light renders brighter than 1.0, and a
    # band above 1 is correctly never inked, even at the maximum threshold.
    principled = material.node_tree.nodes["Principled BSDF"]
    principled.inputs["Base Color"].default_value = (0.3, 0.3, 0.3, 1.0)
    obj.data.materials.append(material)
    settings.lighting_mode = "FLAT"
    settings.stylize_toon = True

    def mean_opaque_brightness():
        assert bpy.ops.rastersheet.render_still() == {"FINISHED"}
        image = bpy.data.images.load(os.path.join(out, "probe.png"), check_existing=False)
        try:
            buffer = np.empty(image.size[0] * image.size[1] * 4, dtype=np.float32)
            image.pixels.foreach_get(buffer)
        finally:
            bpy.data.images.remove(image)
        pixels = buffer.reshape(-1, 4)
        opaque = pixels[pixels[:, 3] > 0.99]
        assert len(opaque) > 0
        return float(opaque[:, :3].mean())

    plain = mean_opaque_brightness()
    settings.toon_brightness = 0.5
    dimmed = mean_opaque_brightness()
    settings.toon_brightness = 1.0
    settings.toon_ink_shadows = 1.0
    inked = mean_opaque_brightness()

    assert plain > 0.2, plain
    assert dimmed < plain * 0.75, (dimmed, plain)
    assert inked < 0.02, inked


@check
def test_key_light_is_placed_relative_to_the_camera_and_removed():
    import os

    from mathutils import Vector

    scene, obj, settings = _stylize_probe("KeyLightProbe", os.path.join(SCRATCH, "key_light"))
    settings.lighting_mode = "KEY_LIGHT"
    settings.key_elevation = 35.0
    settings.key_side = -35.0
    lights_before = set(bpy.data.lights)
    objects_before = set(bpy.data.objects)

    def read():
        sun = bpy.data.objects.get("RasterSheet Key Light")
        if sun is None:
            return None
        camera = scene.camera.matrix_world
        to_light = sun.matrix_world.to_quaternion() @ Vector((0.0, 0.0, 1.0))
        # The light's direction in the camera's own frame: up is +Y, left is -X.
        local = camera.to_quaternion().inverted() @ to_light
        return sun.data.type, local

    seen, spy = _spy_during_render(read)
    try:
        assert bpy.ops.rastersheet.render_still() == {"FINISHED"}
    finally:
        bpy.app.handlers.render_pre.remove(spy)

    assert seen[0] is not None, "no key light during the render"
    light_type, local = seen[0]
    assert light_type == "SUN"
    assert local.y > 0.3, f"key light is not above the camera: {tuple(local)}"
    assert local.x < -0.3, f"key light is not left of the camera: {tuple(local)}"
    assert local.z > 0.3, f"key light is not in front of the subject: {tuple(local)}"
    assert set(bpy.data.lights) == lights_before
    assert set(bpy.data.objects) == objects_before


@check
def test_presets_set_the_look_and_leave_output_alone():
    from bl_ext.user_default.rastersheet.blender.operator import LOOK_SETTINGS, PRESETS

    def matches(actual, value):
        if isinstance(value, tuple):
            return all(abs(a - b) < 1e-6 for a, b in zip(actual, value))
        return actual == value or abs(actual - value) < 1e-6

    settings = bpy.context.scene.rastersheet
    settings.output_dir = "/tmp/keep_me/"
    settings.resolution_x = 123
    settings.frame_count = 7

    for identifier, _, _, values in PRESETS:
        # Dirty a setting the preset does not name; the preset must reset it.
        settings.stylize_pixelate = True
        assert bpy.ops.rastersheet.apply_preset(preset=identifier) == {"FINISHED"}
        for name, value in values.items():
            assert matches(getattr(settings, name), value), (identifier, name, getattr(settings, name))
        if "stylize_pixelate" not in values:
            assert settings.stylize_pixelate is False, identifier

    assert bpy.ops.rastersheet.apply_preset(preset="PLAIN") == {"FINISHED"}
    for name in LOOK_SETTINGS:
        prop = settings.bl_rna.properties[name]
        default = tuple(prop.default_array) if getattr(prop, "is_array", False) else prop.default
        assert matches(getattr(settings, name), default), (name, getattr(settings, name), default)

    assert settings.output_dir == "/tmp/keep_me/"
    assert settings.resolution_x == 123
    assert settings.frame_count == 7


