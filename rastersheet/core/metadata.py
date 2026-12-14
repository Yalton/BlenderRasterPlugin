"""The engine-agnostic JSON sidecar."""


def build_metadata(
    image_name,
    layout,
    animation_name,
    fps,
    loop,
    axis,
    start_deg,
    sweep_deg,
    clockwise,
    *,
    timeline_frames=None,
    frame_entries=None,
):
    document = {
        "image": image_name,
        "frame_count": len(layout.cells),
        "columns": layout.columns,
        "rows": layout.rows,
        "frame_width": layout.frame_width,
        "frame_height": layout.frame_height,
        "sheet_width": layout.sheet_width,
        "sheet_height": layout.sheet_height,
        "layout": layout.mode,
        "fps": fps,
        "loop": loop,
        "animation": animation_name,
        "rotation": {
            "axis": axis,
            "start_angle": start_deg,
            "sweep_angle": sweep_deg,
            "clockwise": clockwise,
        },
    }
    if timeline_frames is not None:
        document["timeline_frames"] = [int(f) for f in timeline_frames]
    if frame_entries is not None:
        document["frames"] = [
            {
                "index": cell_index,
                "angle_index": angle_index,
                "angle_deg": angle_deg,
                "timeline_frame": timeline_frame,
                "x": layout.cells[cell_index].x,
                "y": layout.cells[cell_index].y,
                "width": layout.cells[cell_index].width,
                "height": layout.cells[cell_index].height,
            }
            for cell_index, angle_index, angle_deg, timeline_frame in frame_entries
        ]
    return document
