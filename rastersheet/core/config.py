"""Pure-Python configuration, result dataclasses, presets, and schedule helpers.

Kept strictly free of `bpy` so every config, validation, preset, and schedule
helper can be unit-tested outside Blender.
"""

from collections.abc import Sequence
from dataclasses import dataclass, fields, replace
from typing import Any

# Every look setting reset/applied by a preset. Matches RasterSheetSettings
# property names in `rastersheet/blender/properties.py`.
LOOK_SETTINGS = (
    "engine_mode",
    "lighting_mode",
    "key_elevation",
    "key_side",
    "key_strength",
    "key_ambient",
    "stylize_toon",
    "toon_bands",
    "toon_matte",
    "toon_smooth",
    "toon_flat_color",
    "toon_faceted",
    "toon_rim",
    "toon_rim_color",
    "toon_rim_width",
    "toon_brightness",
    "toon_saturation",
    "toon_ink_shadows",
    "stylize_outline_3d",
    "outline_3d_width",
    "stylize_silhouette",
    "silhouette_width",
    "ink_color",
    "stylize_glow",
    "glow_threshold",
    "glow_radius",
    "glow_intensity",
    "stylize_posterize",
    "posterize_levels",
    "stylize_pixelate",
    "pixel_size",
    "pixel_hard_alpha",
)

_COMIC = {
    "engine_mode": "EEVEE",
    "lighting_mode": "KEY_LIGHT",
    "stylize_toon": True,
    "toon_bands": 3,
    "toon_matte": True,
    "toon_smooth": True,
    "toon_flat_color": True,
    "toon_rim": True,
    "toon_rim_color": (0.3, 0.9, 1.0),
    "toon_rim_width": 0.3,
    "toon_brightness": 0.6,
    "toon_saturation": 1.2,
    "toon_ink_shadows": 0.3,
    "stylize_outline_3d": True,
    "outline_3d_width": 0.02,
    "stylize_silhouette": True,
    "silhouette_width": 4,
}

# (identifier, label, description, values)
PRESETS = (
    ("PLAIN", "Plain", "Every look setting back to default: no Stylize, studio lighting", {}),
    ("COMIC", "Comic", "Inked flat fills, upper-left key light, cyan rim", _COMIC),
    (
        "NEON",
        "Neon",
        "Comic in near-black with a wide glowing cyan rim",
        {
            **_COMIC,
            "toon_rim_width": 0.4,
            "toon_brightness": 0.5,
            "toon_saturation": 1.4,
            "toon_ink_shadows": 0.35,
            "silhouette_width": 3,
            "stylize_glow": True,
            "glow_threshold": 0.55,
            "glow_radius": 20,
            "glow_intensity": 1.5,
        },
    ),
    (
        "MAGENTA",
        "Magenta",
        "Comic with a hot magenta rim and a soft glow",
        {
            **_COMIC,
            "toon_rim_color": (1.0, 0.2, 0.55),
            "stylize_glow": True,
            "glow_threshold": 0.6,
            "glow_radius": 14,
        },
    ),
    (
        "NOIR",
        "Noir",
        "Two bands, deep ink shadows, muted color, thin white rim, heavy outline",
        {
            **_COMIC,
            "key_elevation": 45.0,
            "key_side": -55.0,
            "toon_bands": 2,
            "toon_rim_color": (1.0, 1.0, 1.0),
            "toon_rim_width": 0.15,
            "toon_brightness": 0.8,
            "toon_saturation": 0.6,
            "toon_ink_shadows": 0.45,
            "silhouette_width": 6,
        },
    ),
)

PRESET_VALUES = {identifier: values for identifier, _, _, values in PRESETS}

_PRESET_TO_CONFIG_FIELD = {
    "engine_mode": "engine",
}

VALID_MODES = ("turntable", "still")
VALID_ENGINES = ("SCENE", "CYCLES", "EEVEE", "WORKBENCH")
VALID_VIEW_TRANSFORMS = ("SCENE", "STANDARD", "AGX", "FILMIC")
VALID_CYCLES_DEVICES = ("AUTO", "CPU", "GPU")

_ENGINE_ALIASES = {
    "SCENE": "SCENE",
    "CYCLES": "CYCLES",
    "EEVEE": "EEVEE",
    "BLENDER_EEVEE": "EEVEE",
    "BLENDER_EEVEE_NEXT": "EEVEE",
    "WORKBENCH": "WORKBENCH",
    "BLENDER_WORKBENCH": "WORKBENCH",
}

_VIEW_TRANSFORM_ALIASES = {
    "SCENE": "SCENE",
    "STANDARD": "STANDARD",
    "AGX": "AGX",
    "FILMIC": "FILMIC",
}


@dataclass(frozen=True)
class RenderConfig:
    """Explicit configuration for headless/programmatic sprite rendering."""

    # Output
    output_dir: str = "//sprite_output/"
    filename_stem: str = "sprite"

    # Mode: "turntable" (multi-angle sweep) or "still" (single angle at start_angle)
    mode: str = "turntable"

    # Targets: Blender Object(s), object name(s), EMPTY hierarchy, or Collection/name
    target: Any = None
    collection: Any = None
    include_children: bool = True
    isolate_target: bool = False

    # Tile resolution & film (None uses scene resolution)
    tile_width: int | None = 256
    tile_height: int | None = 256
    transparent: bool = True

    # Engine & color management
    engine: str = "SCENE"
    view_transform: str = "STANDARD"

    # Cycles controls (None leaves scene/preference setting unchanged)
    cycles_samples: int | None = None
    cycles_use_denoising: bool | None = None
    cycles_device: str | None = None

    # Rotation (angles in degrees)
    frame_count: int = 16
    rotation_axis: str = "LOCAL_Y"
    pivot_mode: str = "ORIGIN"
    clockwise: bool = True
    start_angle: float = 0.0
    sweep_angle: float = 360.0

    # Timeline animation frames (None renders only the scene's current frame)
    frame_start: int | None = None
    frame_end: int | None = None
    frame_step: int = 1
    frames: Sequence[int] | None = None

    # Camera
    camera_mode: str = "AUTO_ORTHO"
    azimuth: float = 0.0
    elevation: float = 30.0
    camera_margin: float = 1.2

    # Lighting
    lighting_mode: str = "MATERIAL_PREVIEW"
    studio_light: str = ""
    hdri_path: str = ""
    hdri_strength: float = 1.0
    key_elevation: float = 35.0
    key_side: float = -35.0
    key_strength: float = 4.0
    key_ambient: float = 0.0

    # Stylize preset & controls
    preset: str | None = None
    stylize_toon: bool = False
    toon_bands: int = 3
    toon_matte: bool = False
    toon_smooth: bool = False
    toon_flat_color: bool = False
    toon_faceted: bool = False
    toon_rim: bool = False
    toon_rim_color: tuple[float, float, float] = (0.3, 0.9, 1.0)
    toon_rim_width: float = 0.3
    toon_brightness: float = 1.0
    toon_saturation: float = 1.0
    toon_ink_shadows: float = 0.0
    stylize_outline_3d: bool = False
    outline_3d_width: float = 0.02
    stylize_silhouette: bool = False
    silhouette_width: int = 3
    ink_color: tuple[float, float, float, float] = (0.0, 0.0, 0.0, 1.0)
    stylize_glow: bool = False
    glow_threshold: float = 0.75
    glow_radius: int = 12
    glow_intensity: float = 1.0
    stylize_posterize: bool = False
    posterize_levels: int = 6
    stylize_pixelate: bool = False
    pixel_size: int = 4
    pixel_hard_alpha: bool = True

    # Sheet layout & exports
    sheet_mode: str = "GRID"
    columns: int = 4
    export_sheet: bool = True
    export_frames: bool = False
    export_json: bool = True
    export_godot: bool = False
    godot_res_prefix: str = "res://"
    animation_name: str = "spin"
    fps: float = 12.0
    loop: bool = True

    @property
    def engine_mode(self) -> str:
        return normalize_engine_mode(self.engine)

    @property
    def view_transform_mode(self) -> str:
        return normalize_view_transform_mode(self.view_transform)


@dataclass(frozen=True)
class RenderResult:
    """Structured output returned by `render_sprites`."""

    sheet_path: str | None
    metadata_path: str | None
    godot_tres_path: str | None
    frame_paths: tuple[str, ...]
    sheet_width: int
    sheet_height: int
    frame_width: int
    frame_height: int
    frame_count: int
    columns: int
    rows: int
    metadata: dict[str, Any]
    warnings: tuple[str, ...] = ()


_DEFAULT_CONFIG = RenderConfig()
_DEFAULT_VALUES = {f.name: getattr(_DEFAULT_CONFIG, f.name) for f in fields(RenderConfig)}


def normalize_mode(mode: str) -> str:
    normalized = str(mode).strip().lower()
    if normalized not in VALID_MODES:
        raise ValueError(f"Unknown render mode {mode!r}; expected one of {VALID_MODES}")
    return normalized


def normalize_engine_mode(engine: str) -> str:
    key = str(engine).strip().upper()
    if key not in _ENGINE_ALIASES:
        raise ValueError(f"Unknown engine mode {engine!r}; expected one of {VALID_ENGINES}")
    return _ENGINE_ALIASES[key]


def normalize_view_transform_mode(view_transform: str) -> str:
    key = str(view_transform).strip().upper()
    if key not in _VIEW_TRANSFORM_ALIASES:
        raise ValueError(
            f"Unknown view transform {view_transform!r}; expected one of {VALID_VIEW_TRANSFORMS}"
        )
    return _VIEW_TRANSFORM_ALIASES[key]


def normalize_cycles_device(device: str | None) -> str | None:
    if device is None:
        return None
    key = str(device).strip().upper()
    if key not in VALID_CYCLES_DEVICES:
        raise ValueError(
            f"Unknown cycles_device {device!r}; expected one of {VALID_CYCLES_DEVICES}"
        )
    return key


def resolve_angle_count(mode: str, frame_count: int) -> int:
    normalized = normalize_mode(mode)
    if normalized == "still":
        return 1
    if frame_count < 1:
        raise ValueError("frame_count must be at least 1")
    return int(frame_count)


def resolve_timeline_frames(
    frames: Sequence[int] | None,
    frame_start: int | None,
    frame_end: int | None,
    frame_step: int,
    default_frame: int,
    scene_start: int | None = None,
    scene_end: int | None = None,
) -> tuple[list[int], bool]:
    """Return `(timeline_frames, is_animated)` for a render run.

    When neither `frames` nor `frame_start`/`frame_end` is specified, returns
    `([default_frame], False)` so single-frame renders behave identically to
    non-animated runs.
    """
    if frames is not None:
        resolved = [int(f) for f in frames]
        if not resolved:
            raise ValueError("frames must not be empty")
        return resolved, True

    if frame_start is not None or frame_end is not None:
        start = int(frame_start if frame_start is not None else (scene_start if scene_start is not None else default_frame))
        end = int(frame_end if frame_end is not None else (scene_end if scene_end is not None else start))
        step = int(frame_step)
        if step < 1:
            raise ValueError("frame_step must be at least 1")
        if start > end:
            raise ValueError(f"frame_start ({start}) must be <= frame_end ({end})")
        return list(range(start, end + 1, step)), True

    return [int(default_frame)], False


def resolve_preset_config(config: RenderConfig) -> RenderConfig:
    """Apply `config.preset` to any look fields left at their default values."""
    if config.preset is None:
        return config
    preset_id = str(config.preset).strip().upper()
    if preset_id not in PRESET_VALUES:
        raise ValueError(
            f"Unknown preset {config.preset!r}; expected one of {tuple(PRESET_VALUES)}"
        )

    updates = {}
    for key, value in PRESET_VALUES[preset_id].items():
        field_name = _PRESET_TO_CONFIG_FIELD.get(key, key)
        if getattr(config, field_name) == _DEFAULT_VALUES[field_name]:
            updates[field_name] = value
    return replace(config, **updates) if updates else config


def frame_schedule(
    angles_deg: Sequence[float],
    timeline_frames: Sequence[int],
) -> list[tuple[int, int, float, int]]:
    """Return `(cell_index, angle_index, angle_deg, timeline_frame)` entries.

    Ordered row-major by `(angle_index, timeline_index)` so all animation frames
    for a given angle are contiguous in the sheet.
    """
    entries = []
    cell_index = 0
    for angle_index, angle_deg in enumerate(angles_deg):
        for timeline_frame in timeline_frames:
            entries.append((cell_index, angle_index, float(angle_deg), int(timeline_frame)))
            cell_index += 1
    return entries
