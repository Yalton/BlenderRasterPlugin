import pytest

from rastersheet import RenderConfig, RenderResult
from rastersheet.core.config import (
    PRESET_VALUES,
    frame_schedule,
    normalize_cycles_device,
    normalize_engine_mode,
    normalize_mode,
    normalize_view_transform_mode,
    resolve_angle_count,
    resolve_preset_config,
    resolve_timeline_frames,
)
from rastersheet.core.layout import sheet_layout
from rastersheet.core.metadata import build_metadata


def test_render_config_defaults_and_properties():
    cfg = RenderConfig(output_dir="/tmp/out", filename_stem="hero")
    assert cfg.mode == "turntable"
    assert cfg.engine_mode == "SCENE"
    assert cfg.view_transform_mode == "STANDARD"
    assert cfg.tile_width == 256
    assert cfg.tile_height == 256
    assert cfg.include_children is True
    assert cfg.isolate_target is False
    assert cfg.cycles_samples is None
    assert cfg.cycles_use_denoising is None
    assert cfg.cycles_device is None


def test_normalize_modes_and_aliases():
    assert normalize_mode("turntable") == "turntable"
    assert normalize_mode("STILL") == "still"
    with pytest.raises(ValueError):
        normalize_mode("orbit")

    assert normalize_engine_mode("cycles") == "CYCLES"
    assert normalize_engine_mode("BLENDER_EEVEE_NEXT") == "EEVEE"
    assert normalize_engine_mode("BLENDER_EEVEE") == "EEVEE"
    assert normalize_engine_mode("workbench") == "WORKBENCH"
    assert normalize_engine_mode("BLENDER_WORKBENCH") == "WORKBENCH"
    with pytest.raises(ValueError):
        normalize_engine_mode("OCTANE")

    assert normalize_view_transform_mode("agx") == "AGX"
    assert normalize_view_transform_mode("Standard") == "STANDARD"
    with pytest.raises(ValueError):
        normalize_view_transform_mode("ACES")

    assert normalize_cycles_device(None) is None
    assert normalize_cycles_device("auto") == "AUTO"
    assert normalize_cycles_device("cpu") == "CPU"
    assert normalize_cycles_device("gpu") == "GPU"
    with pytest.raises(ValueError):
        normalize_cycles_device("TPU")


def test_resolve_angle_count_respects_still_mode():
    assert resolve_angle_count("turntable", 8) == 8
    assert resolve_angle_count("still", 16) == 1
    with pytest.raises(ValueError):
        resolve_angle_count("turntable", 0)


def test_resolve_timeline_frames_variants():
    # Default: no animation
    assert resolve_timeline_frames(None, None, None, 1, default_frame=5) == ([5], False)

    # Explicit frame range with step
    assert resolve_timeline_frames(None, 1, 7, 2, default_frame=1) == ([1, 3, 5, 7], True)

    # Explicit frame list overrides range
    assert resolve_timeline_frames([10, 20, 30], 1, 5, 1, default_frame=1) == ([10, 20, 30], True)

    # Partial range falls back to scene_start / scene_end
    assert resolve_timeline_frames(
        None, 3, None, 1, default_frame=1, scene_start=1, scene_end=6
    ) == ([3, 4, 5, 6], True)

    # Invalid inputs
    with pytest.raises(ValueError):
        resolve_timeline_frames([], None, None, 1, default_frame=1)
    with pytest.raises(ValueError):
        resolve_timeline_frames(None, 1, 5, 0, default_frame=1)
    with pytest.raises(ValueError):
        resolve_timeline_frames(None, 10, 5, 1, default_frame=1)


def test_resolve_preset_config_applies_defaults_and_preserves_explicit_overrides():
    cfg = RenderConfig(preset="comic", silhouette_width=9)
    resolved = resolve_preset_config(cfg)
    assert resolved.engine == "EEVEE"
    assert resolved.lighting_mode == "KEY_LIGHT"
    assert resolved.stylize_toon is True
    assert resolved.stylize_outline_3d is True
    assert resolved.stylize_silhouette is True
    # Explicit override is preserved instead of overwritten by preset's 4
    assert resolved.silhouette_width == 9

    for name in PRESET_VALUES:
        assert resolve_preset_config(RenderConfig(preset=name)) is not None

    with pytest.raises(ValueError):
        resolve_preset_config(RenderConfig(preset="nonexistent"))


def test_frame_schedule_and_metadata_entries():
    schedule = frame_schedule([0.0, 90.0], [1, 5, 10])
    assert schedule == [
        (0, 0, 0.0, 1),
        (1, 0, 0.0, 5),
        (2, 0, 0.0, 10),
        (3, 1, 90.0, 1),
        (4, 1, 90.0, 5),
        (5, 1, 90.0, 10),
    ]

    layout = sheet_layout(len(schedule), 3, "GRID", 64, 64)
    doc = build_metadata(
        image_name="walk.png",
        layout=layout,
        animation_name="walk",
        fps=12.0,
        loop=True,
        axis="WORLD_Z",
        start_deg=0.0,
        sweep_deg=90.0,
        clockwise=False,
        timeline_frames=[1, 5, 10],
        frame_entries=schedule,
    )
    assert doc["timeline_frames"] == [1, 5, 10]
    assert len(doc["frames"]) == 6
    assert doc["frames"][0] == {
        "index": 0,
        "angle_index": 0,
        "angle_deg": 0.0,
        "timeline_frame": 1,
        "x": 0,
        "y": 0,
        "width": 64,
        "height": 64,
    }
    assert doc["frames"][4] == {
        "index": 4,
        "angle_index": 1,
        "angle_deg": 90.0,
        "timeline_frame": 5,
        "x": 64,
        "y": 64,
        "width": 64,
        "height": 64,
    }


def test_render_result_fields():
    result = RenderResult(
        sheet_path="/tmp/out/hero.png",
        metadata_path="/tmp/out/hero.json",
        godot_tres_path=None,
        frame_paths=(),
        sheet_width=512,
        sheet_height=256,
        frame_width=256,
        frame_height=256,
        frame_count=2,
        columns=2,
        rows=1,
        metadata={"frame_count": 2},
    )
    assert result.sheet_width == 512
    assert result.frame_count == 2
    assert result.warnings == ()
