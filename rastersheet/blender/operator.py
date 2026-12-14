"""The render operators: thin Blender UI adapters over `rastersheet.blender.api`."""

import bpy
from mathutils import Vector

from ..core.config import LOOK_SETTINGS, PRESET_VALUES, PRESETS
from . import api as api_module
from . import targets as targets_module

MAX_SHEET_SIDE = api_module.MAX_SHEET_SIDE
EEVEE_RENAMED_IN = api_module.EEVEE_RENAMED_IN
VIEW_TRANSFORMS = api_module.VIEW_TRANSFORMS

registered_engine_ids = api_module.registered_engine_ids
resolve_engine = api_module.resolve_engine
_creation_blocker = api_module._creation_blocker


def local_corners(obj, depsgraph):
    """The eight bounding-box corners in the evaluated object's local space."""
    evaluated = obj.evaluated_get(depsgraph)
    return [Vector(corner) for corner in evaluated.bound_box]


def bounds_center(obj, depsgraph):
    corners = local_corners(obj, depsgraph)
    local_center = sum(corners, Vector((0.0, 0.0, 0.0))) / len(corners)
    return obj.matrix_world @ local_center


def resolution_for(scene, settings):
    if settings.resolution_mode == "CUSTOM":
        return settings.resolution_x, settings.resolution_y
    percent = scene.render.resolution_percentage / 100.0
    return (
        max(1, int(scene.render.resolution_x * percent)),
        max(1, int(scene.render.resolution_y * percent)),
    )


def resolved_output_dir(settings):
    return api_module.resolved_output_dir(settings.output_dir)


def validate(context, settings):
    """Return a list of blocking problems. An empty list means go."""
    config = api_module.config_from_settings(settings)
    return api_module.validate_config(config, scene=context.scene, context=context)


def warnings_for(context):
    resolved, _ = targets_module.resolve_targets(context)
    return list(resolved.warnings) if resolved is not None else []


class SettingsView:
    """The scene's settings with a few values replaced for one run."""

    def __init__(self, settings, **overrides):
        self._settings = settings
        self._overrides = overrides

    def __getattr__(self, name):
        if name in self._overrides:
            return self._overrides[name]
        return getattr(self._settings, name)


class _RenderMixin:
    """The shared validate-run-report body of both render operators.

    A plain class, not an Operator: Blender cannot register an Operator that
    subclasses another registered Operator -- the base loses its Python class
    ("unable to get Python class for RNA struct") and silently stops running.
    Each concrete operator supplies `done_message` and `settings_for`.
    """

    def execute(self, context):
        settings = self.settings_for(context)
        config = api_module.config_from_settings(settings)

        problems = api_module.validate_config(config, scene=context.scene, context=context)
        if problems:
            self.report({"ERROR"}, "; ".join(problems))
            return {"CANCELLED"}

        window_manager = context.window_manager
        progress_started = False

        def on_progress(completed, total):
            nonlocal progress_started
            if not progress_started:
                window_manager.progress_begin(0, total)
                progress_started = True
            window_manager.progress_update(completed)

        def on_warning(message):
            self.report({"WARNING"}, message)

        try:
            api_module.render_sprites(
                config,
                scene=context.scene,
                context=context,
                on_progress=on_progress,
                on_warning=on_warning,
            )
        except Exception as exc:  # noqa: BLE001 - surfaced to the user, scene already restored
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        finally:
            if progress_started:
                window_manager.progress_end()

        self.report({"INFO"}, self.done_message)
        return {"FINISHED"}


class RASTERSHEET_OT_render(_RenderMixin, bpy.types.Operator):
    bl_idname = "rastersheet.render"
    bl_label = "Render Sprite Sheet"
    bl_description = "Rotate the active object and render each angle to a sprite sheet"

    done_message = "Sprite sheet generated"

    def settings_for(self, context):
        return context.scene.rastersheet


class RASTERSHEET_OT_render_still(_RenderMixin, bpy.types.Operator):
    bl_idname = "rastersheet.render_still"
    bl_label = "Render Still"
    bl_description = (
        "Render one image at the start angle to <filename>.png, ignoring the frame count "
        "and writing no frames folder, JSON, or .tres"
    )

    done_message = "Still rendered"

    def settings_for(self, context):
        return SettingsView(
            context.scene.rastersheet,
            frame_count=1,
            export_frames=False,
            export_sheet=True,
            export_json=False,
            export_godot=False,
        )


class RASTERSHEET_OT_apply_preset(bpy.types.Operator):
    bl_idname = "rastersheet.apply_preset"
    bl_label = "Apply Look Preset"
    bl_description = (
        "Set lighting and every Stylize option to a preset look. "
        "Camera, resolution and output are left alone. Undoable"
    )
    bl_options = {"REGISTER", "UNDO"}

    preset: bpy.props.EnumProperty(
        name="Preset",
        items=[(identifier, label, description) for identifier, label, description, _ in PRESETS],
    )

    def execute(self, context):
        settings = context.scene.rastersheet
        for name in LOOK_SETTINGS:
            settings.property_unset(name)
        for name, value in PRESET_VALUES[self.preset].items():
            setattr(settings, name, value)
        return {"FINISHED"}
