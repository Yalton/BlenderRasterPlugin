"""Shared fixtures and registry for headless Blender smoke tests."""

import math
import os
import tempfile

import bpy

MODULE = "bl_ext.user_default.rastersheet"

SCRATCH = os.environ.get(
    "RASTERSHEET_SCRATCH",
    os.path.join(tempfile.gettempdir(), "rastersheet-smoke"),
)


def _fresh_cube(name="RasterSheetProbe"):
    existing = bpy.data.objects.get(name)
    if existing:
        bpy.data.objects.remove(existing, do_unlink=True)
    mesh = bpy.data.meshes.new(f"{name}Mesh")
    import bmesh

    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    return obj


def _ensure_probe_camera(scene):
    camera = bpy.data.objects.get("ProbeCam")
    if camera is None:
        camera_data = bpy.data.cameras.new("ProbeCam")
        camera = bpy.data.objects.new("ProbeCam", camera_data)
        scene.collection.objects.link(camera)
    camera.location = (0.0, -5.0, 0.0)
    camera.rotation_euler = (math.radians(90.0), 0.0, 0.0)
    scene.camera = camera
    return camera


def _matrices_close(a, b, tol=1e-6):
    """Component-wise comparison of the full 4x4 matrix, not just translation.

    Comparing only `to_translation()` is blind to rotation: under the
    default ORIGIN pivot, translation is mathematically constant across the
    entire frame loop (T(pivot) @ R @ T(-pivot) @ base leaves the
    translation column untouched at every angle), so a translation-only
    check passes even if the object is left mid-spin with restoration
    completely broken.
    """
    for row_a, row_b in zip(a, b):
        for value_a, value_b in zip(row_a, row_b):
            if abs(value_a - value_b) > tol:
                return False
    return True


def enable_addon():
    bpy.ops.preferences.addon_enable(module=MODULE)


def _reset_settings():
    """Return every rastersheet setting to its declared default.

    Without this, checks silently inherit whatever the previous check left
    behind -- there is no other reset anywhere in this runner, and property
    values on scene.rastersheet persist for the lifetime of the Blender
    process. property_unset() is Blender's own "go back to the property's
    declared default" primitive; iterating bl_rna.properties (skipping the
    handful that are read-only, like rna_type) unsets everything without
    this function needing to know the property list by name.
    """
    settings = bpy.context.scene.rastersheet
    for prop in settings.bl_rna.properties:
        if prop.is_readonly:
            continue
        settings.property_unset(prop.identifier)


CHECKS = []


def check(fn):
    CHECKS.append(fn)
    return fn


