"""Programmatic headless Python API and shared render orchestration.

Public entry points:
    from rastersheet.blender.api import RenderConfig, RenderResult, render_sprites
    from rastersheet import RenderConfig, RenderResult, render_sprites
"""

import math
import os
import shutil
import tempfile

import bpy
from mathutils import Matrix

from ..core.angles import frame_angles
from ..core.config import (
    RenderConfig,
    RenderResult,
    frame_schedule,
    normalize_cycles_device,
    normalize_engine_mode,
    normalize_mode,
    normalize_view_transform_mode,
    resolve_angle_count,
    resolve_preset_config,
    resolve_timeline_frames,
)
from ..core.godot import sprite_frames_tres
from ..core.layout import sheet_layout
from ..core.metadata import build_metadata
from ..core.paths import build_output_paths, frame_filename
from ..core.rotation import axis_vector
from . import camera as camera_module
from . import export as export_module
from . import lighting as lighting_module
from . import packing as packing_module
from . import render as render_module
from . import snapshot
from . import stylize as stylize_module
from . import targets as targets_module

MAX_SHEET_SIDE = 16384
EEVEE_RENAMED_IN = (4, 5, 0)

VIEW_TRANSFORMS = {
    "STANDARD": "Standard",
    "AGX": "AgX",
    "FILMIC": "Filmic",
}

_GPU_BACKENDS = ("OPTIX", "CUDA", "HIP", "METAL", "ONEAPI")


def registered_engine_ids():
    """Every engine identifier registered in the *running* build."""
    found = set()

    def walk(cls):
        for subclass in cls.__subclasses__():
            identifier = getattr(subclass, "bl_idname", None)
            if identifier:
                found.add(identifier)
            walk(subclass)

    walk(bpy.types.RenderEngine)
    return found


def resolve_engine(scene, mode):
    """Map an engine choice onto this Blender build's engine identifier."""
    del scene  # kept in signature for compatibility with callers
    normalized = normalize_engine_mode(mode)
    if normalized == "EEVEE":
        return "BLENDER_EEVEE" if bpy.app.version >= EEVEE_RENAMED_IN else "BLENDER_EEVEE_NEXT"
    if normalized == "CYCLES":
        if "CYCLES" in registered_engine_ids():
            return "CYCLES"
        raise RuntimeError("Cycles is not available in this Blender build")
    if normalized == "WORKBENCH":
        return "BLENDER_WORKBENCH"
    raise RuntimeError(f"Unknown engine mode {mode!r}")


def resolution_for(scene, config):
    if config.tile_width is not None and config.tile_height is not None:
        return int(config.tile_width), int(config.tile_height)
    percent = scene.render.resolution_percentage / 100.0
    width = (
        int(config.tile_width)
        if config.tile_width is not None
        else max(1, int(scene.render.resolution_x * percent))
    )
    height = (
        int(config.tile_height)
        if config.tile_height is not None
        else max(1, int(scene.render.resolution_y * percent))
    )
    return width, height


def resolved_output_dir(output_dir):
    return os.path.abspath(bpy.path.abspath(output_dir))


def _creation_blocker(path):
    current = os.path.abspath(path)
    blocker = None
    while not os.path.isdir(current):
        if os.path.exists(current):
            blocker = current
        parent = os.path.dirname(current)
        if parent == current:
            break
        current = parent
    return current, blocker


def config_from_settings(settings, *, mode="turntable", overrides=None):
    """Convert a Blender `RasterSheetSettings` PropertyGroup into a `RenderConfig`."""
    raw = {
        "output_dir": settings.output_dir,
        "filename_stem": settings.filename_stem,
        "mode": mode,
        "target": None,
        "collection": None,
        "include_children": True,
        "isolate_target": False,
        "tile_width": settings.resolution_x if settings.resolution_mode == "CUSTOM" else None,
        "tile_height": settings.resolution_y if settings.resolution_mode == "CUSTOM" else None,
        "transparent": settings.transparent,
        "engine": settings.engine_mode,
        "view_transform": settings.view_transform_mode,
        "frame_count": settings.frame_count,
        "rotation_axis": settings.rotation_axis,
        "pivot_mode": settings.pivot_mode,
        "clockwise": settings.clockwise,
        "start_angle": math.degrees(settings.start_angle),
        "sweep_angle": math.degrees(settings.sweep_angle),
        "camera_mode": settings.camera_mode,
        "azimuth": settings.azimuth,
        "elevation": settings.elevation,
        "camera_margin": settings.camera_margin,
        "lighting_mode": settings.lighting_mode,
        "studio_light": settings.studio_light,
        "hdri_path": settings.hdri_path,
        "hdri_strength": settings.hdri_strength,
        "key_elevation": settings.key_elevation,
        "key_side": settings.key_side,
        "key_strength": settings.key_strength,
        "key_ambient": settings.key_ambient,
        "stylize_toon": settings.stylize_toon,
        "toon_bands": settings.toon_bands,
        "toon_matte": settings.toon_matte,
        "toon_smooth": settings.toon_smooth,
        "toon_flat_color": settings.toon_flat_color,
        "toon_faceted": settings.toon_faceted,
        "toon_rim": settings.toon_rim,
        "toon_rim_color": tuple(settings.toon_rim_color),
        "toon_rim_width": settings.toon_rim_width,
        "toon_brightness": settings.toon_brightness,
        "toon_saturation": settings.toon_saturation,
        "toon_ink_shadows": settings.toon_ink_shadows,
        "stylize_outline_3d": settings.stylize_outline_3d,
        "outline_3d_width": settings.outline_3d_width,
        "stylize_silhouette": settings.stylize_silhouette,
        "silhouette_width": settings.silhouette_width,
        "ink_color": tuple(settings.ink_color),
        "stylize_glow": settings.stylize_glow,
        "glow_threshold": settings.glow_threshold,
        "glow_radius": settings.glow_radius,
        "glow_intensity": settings.glow_intensity,
        "stylize_posterize": settings.stylize_posterize,
        "posterize_levels": settings.posterize_levels,
        "stylize_pixelate": settings.stylize_pixelate,
        "pixel_size": settings.pixel_size,
        "pixel_hard_alpha": settings.pixel_hard_alpha,
        "sheet_mode": settings.sheet_mode,
        "columns": settings.columns,
        "export_sheet": settings.export_sheet,
        "export_frames": settings.export_frames,
        "export_json": settings.export_json,
        "export_godot": settings.export_godot,
        "godot_res_prefix": settings.godot_res_prefix,
        "animation_name": settings.animation_name,
        "fps": settings.fps,
        "loop": settings.loop,
    }
    if overrides:
        raw.update(overrides)
    return RenderConfig(**raw)


def _validate_options(config, scene, problems):
    try:
        normalize_mode(config.mode)
    except ValueError as exc:
        problems.append(str(exc))

    engine_mode = None
    try:
        engine_mode = normalize_engine_mode(config.engine)
    except ValueError as exc:
        problems.append(str(exc))

    try:
        normalize_view_transform_mode(config.view_transform)
    except ValueError as exc:
        problems.append(str(exc))

    try:
        normalize_cycles_device(config.cycles_device)
    except ValueError as exc:
        problems.append(str(exc))

    if config.cycles_samples is not None and config.cycles_samples < 1:
        problems.append("cycles_samples must be at least 1")

    if config.tile_width is not None and config.tile_width < 1:
        problems.append("tile_width must be at least 1")
    if config.tile_height is not None and config.tile_height < 1:
        problems.append("tile_height must be at least 1")

    if engine_mode is not None and engine_mode != "SCENE":
        try:
            resolve_engine(scene, engine_mode)
        except RuntimeError as exc:
            problems.append(str(exc))

    if config.stylize_toon:
        active_engine = scene.render.engine
        if engine_mode is not None and engine_mode != "SCENE":
            try:
                active_engine = resolve_engine(scene, engine_mode)
            except RuntimeError:
                pass
        if not stylize_module.is_eevee(active_engine):
            problems.append("Toon shading needs Eevee (Shader to RGB is Eevee-only)")


def _validate_output_dir(output_dir_raw, problems):
    if not bpy.data.filepath and output_dir_raw.startswith("//"):
        problems.append(
            "Output directory is relative to the .blend file, which has not been "
            "saved yet: save the .blend first, or set an absolute output directory"
        )
        return
    output_dir = resolved_output_dir(output_dir_raw)
    ancestor, blocker = _creation_blocker(output_dir)
    if blocker is not None:
        problems.append(
            f"Output directory cannot be created: {blocker} is a file, not a directory"
        )
    elif not os.access(ancestor, os.W_OK):
        problems.append(f"Output directory is not writable: {output_dir}")


def validate_config(config: RenderConfig, *, scene=None, context=None) -> list[str]:
    """Return a list of blocking validation errors. An empty list means valid."""
    context = context if context is not None else bpy.context
    scene = scene if scene is not None else context.scene
    problems = []

    try:
        config = resolve_preset_config(config)
    except ValueError as exc:
        problems.append(str(exc))

    _, target_problems = targets_module.resolve_targets(
        context,
        target=config.target,
        collection=config.collection,
        include_children=config.include_children,
    )
    problems.extend(target_problems)

    if config.camera_mode == "CURRENT" and scene.camera is None:
        problems.append("Camera mode is Current Camera but the scene has no camera")

    if config.export_godot and not config.export_sheet:
        problems.append("Godot export needs the sprite sheet enabled")

    if config.export_godot and not config.godot_res_prefix.strip():
        problems.append("Godot export needs a non-empty resource path prefix")

    if scene.render.pixel_aspect_x != 1.0 or scene.render.pixel_aspect_y != 1.0:
        problems.append("Non-square pixel aspect ratios are not supported")

    _validate_options(config, scene, problems)

    if config.lighting_mode == "CUSTOM_HDRI":
        path = bpy.path.abspath(config.hdri_path)
        if not path or not os.path.isfile(path):
            problems.append("Custom HDRI mode needs a readable image path")

    angle_count = None
    try:
        angle_count = resolve_angle_count(config.mode, config.frame_count)
    except ValueError as exc:
        problems.append(str(exc))

    timeline_frames = None
    try:
        timeline_frames, _ = resolve_timeline_frames(
            config.frames,
            config.frame_start,
            config.frame_end,
            config.frame_step,
            scene.frame_current,
            scene_start=scene.frame_start,
            scene_end=scene.frame_end,
        )
    except ValueError as exc:
        problems.append(str(exc))

    if angle_count is not None and timeline_frames is not None:
        total_frames = angle_count * len(timeline_frames)
        width, height = resolution_for(scene, config)
        if width >= 1 and height >= 1:
            try:
                layout = sheet_layout(total_frames, config.columns, config.sheet_mode, width, height)
            except ValueError as exc:
                problems.append(str(exc))
            else:
                if layout.sheet_width > MAX_SHEET_SIDE or layout.sheet_height > MAX_SHEET_SIDE:
                    problems.append(
                        f"Sheet would be {layout.sheet_width}x{layout.sheet_height}, "
                        f"over Blender's {MAX_SHEET_SIDE}px limit"
                    )

    _validate_output_dir(config.output_dir, problems)
    return problems


def _enable_cycles_gpu(context, scene, stack):
    addons = getattr(getattr(context, "preferences", None), "addons", None)
    cycles_addon = addons.get("cycles") if addons is not None else None
    prefs = getattr(cycles_addon, "preferences", None)
    if prefs is None:
        return False

    snapshot.guard(stack, prefs, "compute_device_type")
    for backend in _GPU_BACKENDS:
        try:
            prefs.compute_device_type = backend
            prefs.get_devices()
        except (TypeError, ValueError, RuntimeError):
            continue
        gpu_devices = [d for d in prefs.devices if getattr(d, "type", None) == backend]
        if gpu_devices:
            for dev in prefs.devices:
                snapshot.guard(stack, dev, "use")
                dev.use = getattr(dev, "type", None) == backend
            scene.cycles.device = "GPU"
            return True
    return False


def configure_cycles(context, scene, config, stack, warn):
    """Apply optional Cycles sample, denoising, and device controls."""
    if not hasattr(scene, "cycles"):
        return
    if config.cycles_samples is not None:
        scene.cycles.samples = int(config.cycles_samples)
    if config.cycles_use_denoising is not None:
        scene.cycles.use_denoising = bool(config.cycles_use_denoising)

    device = normalize_cycles_device(config.cycles_device)
    if device is None:
        return
    if device == "CPU":
        scene.cycles.device = "CPU"
        return
    if not _enable_cycles_gpu(context, scene, stack):
        scene.cycles.device = "CPU"
        if device == "GPU":
            warn("Cycles GPU device unavailable; falling back to CPU")


def _configure_scene(context, scene, config, stack, width, height, warn):
    scene.render.resolution_x = width
    scene.render.resolution_y = height
    scene.render.resolution_percentage = 100
    scene.render.film_transparent = config.transparent
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA" if config.transparent else "RGB"
    scene.render.image_settings.color_depth = "8"

    if config.engine_mode != "SCENE":
        scene.render.engine = resolve_engine(scene, config.engine_mode)

    configure_cycles(context, scene, config, stack, warn)

    if config.view_transform_mode != "SCENE":
        name = VIEW_TRANSFORMS[config.view_transform_mode]
        try:
            scene.view_settings.view_transform = name
        except TypeError:
            warn(f"View transform {name!r} is unavailable; keeping the scene's")

    lighting_module.apply_lighting(context, config, stack, scene=scene)

    styled = stylize_module.styled_objects(context, scene=scene)
    if config.stylize_toon:
        for warning in stylize_module.apply_toon(
            stack, styled, stylize_module.toon_look(config)
        ):
            warn(warning)
    if config.stylize_outline_3d:
        for warning in stylize_module.apply_outline(
            stack, styled, config.outline_3d_width, config.ink_color
        ):
            warn(warning)


def _get_depsgraph(context, scene):
    if context is not None and scene == context.scene:
        return context.evaluated_depsgraph_get()
    scene.view_layers[0].update()
    return bpy.context.evaluated_depsgraph_get()


def _framing_world_points(
    context, scene, renderable_objects, angles, timeline_frames, axis, pivot, is_animated
):
    """Collect world-space bound corners across every `(timeline_frame, angle)`."""
    deltas = [
        Matrix.Translation(pivot) @ Matrix.Rotation(angle, 4, axis) @ Matrix.Translation(-pivot)
        for angle in angles
    ]
    world_points = []
    for frame_num in timeline_frames:
        if is_animated or frame_num != scene.frame_current:
            scene.frame_set(frame_num)
        depsgraph = _get_depsgraph(context, scene)
        corners = targets_module.combined_world_corners(renderable_objects, depsgraph)
        for delta in deltas:
            world_points.extend(delta @ corner for corner in corners)
    return world_points


def _write_outputs(config, paths, frame_paths, width, height, timeline_frames, schedule):
    options = stylize_module.post_options(config)
    if options is not None:
        stylize_module.post_process(frame_paths, options)

    layout = sheet_layout(
        len(frame_paths),
        config.columns,
        config.sheet_mode,
        width,
        height,
    )

    sheet_path = None
    if config.export_sheet:
        packing_module.pack_sheet(frame_paths, layout, paths.sheet)
        sheet_path = paths.sheet

    image_name = os.path.basename(paths.sheet)
    metadata = build_metadata(
        image_name=image_name,
        layout=layout,
        animation_name=config.animation_name,
        fps=config.fps,
        loop=config.loop,
        axis=config.rotation_axis,
        start_deg=config.start_angle,
        sweep_deg=config.sweep_angle,
        clockwise=config.clockwise,
        timeline_frames=timeline_frames,
        frame_entries=schedule,
    )

    metadata_path = None
    if config.export_json:
        export_module.write_metadata(paths.json, metadata)
        metadata_path = paths.json

    godot_tres_path = None
    if config.export_godot:
        prefix = config.godot_res_prefix.strip()
        if prefix and not prefix.endswith("/"):
            prefix += "/"
        text = sprite_frames_tres(
            f"{prefix}{image_name}",
            layout,
            config.animation_name,
            config.fps,
            config.loop,
        )
        export_module.write_tres(paths.tres, text)
        godot_tres_path = paths.tres

    return layout, metadata, sheet_path, metadata_path, godot_tres_path


def render_sprites(
    config: RenderConfig,
    *,
    scene=None,
    context=None,
    on_progress=None,
    on_warning=None,
) -> RenderResult:
    """Render a sprite sheet or still from `config` and return a `RenderResult`.

    Works headlessly without relying on UI state, `bpy.ops` selection, or
    `context.active_object` (when `config.target` or `config.collection` is set).
    Restores all scene, transform, visibility, timeline, and Cycles state.
    """
    context = context if context is not None else bpy.context
    scene = scene if scene is not None else context.scene

    problems = validate_config(config, scene=scene, context=context)
    if problems:
        raise ValueError("; ".join(problems))

    config = resolve_preset_config(config)
    warnings_list = []

    def warn(message):
        warnings_list.append(message)
        if on_warning is not None:
            on_warning(message)

    resolved, _ = targets_module.resolve_targets(
        context,
        target=config.target,
        collection=config.collection,
        include_children=config.include_children,
    )
    for warning in resolved.warnings:
        warn(warning)

    angle_count = resolve_angle_count(config.mode, config.frame_count)
    timeline_frames, is_animated = resolve_timeline_frames(
        config.frames,
        config.frame_start,
        config.frame_end,
        config.frame_step,
        scene.frame_current,
        scene_start=scene.frame_start,
        scene_end=scene.frame_end,
    )
    angles = frame_angles(angle_count, config.start_angle, config.sweep_angle, config.clockwise)
    angles_deg = [math.degrees(a) for a in angles]
    schedule = frame_schedule(angles_deg, timeline_frames)
    total_frames = len(schedule)

    output_dir = resolved_output_dir(config.output_dir)
    paths = build_output_paths(output_dir, config.filename_stem)
    os.makedirs(output_dir, exist_ok=True)

    temp_frames_dir = None
    if config.export_frames:
        frames_dir = paths.frames_dir
        os.makedirs(frames_dir, exist_ok=True)
    else:
        temp_frames_dir = tempfile.mkdtemp(prefix="rastersheet_")
        frames_dir = temp_frames_dir

    width, height = resolution_for(scene, config)

    try:
        with snapshot.scene_snapshot(scene, resolved.rotation_roots) as stack:
            if config.isolate_target:
                targets_module.isolate_targets(scene, resolved.all_objects, stack)

            depsgraph = _get_depsgraph(context, scene)
            primary_matrix = resolved.rotation_roots[0].matrix_world.copy()
            if config.pivot_mode == "BOUNDS_CENTER" or len(resolved.rotation_roots) > 1:
                pivot = targets_module.combined_bounds_center(
                    resolved.renderable_objects, depsgraph
                )
            else:
                pivot = primary_matrix.to_translation()
            axis = axis_vector(config.rotation_axis, primary_matrix)

            _configure_scene(context, scene, config, stack, width, height, warn)

            if config.camera_mode == "AUTO_ORTHO":
                world_points = _framing_world_points(
                    context,
                    scene,
                    resolved.renderable_objects,
                    angles,
                    timeline_frames,
                    axis,
                    pivot,
                    is_animated,
                )
            else:
                world_points = []
            scene.camera = camera_module.resolve_camera_for_points(
                scene, config, stack, world_points, width / height
            )
            if config.lighting_mode == "KEY_LIGHT":
                lighting_module.add_key_light(context, config, stack, scene=scene)

            jobs = render_module.render_frames(
                context,
                scene,
                resolved.rotation_roots,
                angles,
                timeline_frames,
                axis,
                pivot,
                frames_dir,
                paths.stem,
                is_animated=is_animated,
            )
            for completed in jobs:
                if on_progress is not None:
                    on_progress(completed + 1, total_frames)

        frame_paths = [
            os.path.join(frames_dir, frame_filename(paths.stem, index))
            for index in range(total_frames)
        ]
        layout, metadata, sheet_path, metadata_path, godot_tres_path = _write_outputs(
            config, paths, frame_paths, width, height, timeline_frames, schedule
        )
        kept_frames = tuple(frame_paths) if config.export_frames else ()
    finally:
        if temp_frames_dir is not None:
            shutil.rmtree(temp_frames_dir, ignore_errors=True)

    return RenderResult(
        sheet_path=sheet_path,
        metadata_path=metadata_path,
        godot_tres_path=godot_tres_path,
        frame_paths=kept_frames,
        sheet_width=layout.sheet_width,
        sheet_height=layout.sheet_height,
        frame_width=layout.frame_width,
        frame_height=layout.frame_height,
        frame_count=total_frames,
        columns=layout.columns,
        rows=layout.rows,
        metadata=metadata,
        warnings=tuple(warnings_list),
    )


__all__ = [
    "RenderConfig",
    "RenderResult",
    "config_from_settings",
    "configure_cycles",
    "render_sprites",
    "resolve_engine",
    "validate_config",
]
