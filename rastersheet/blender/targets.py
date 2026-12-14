"""Target resolution, combined bounds, and scene isolation for Blender objects."""

from collections.abc import Iterable
from dataclasses import dataclass

import bpy
from mathutils import Vector

from . import snapshot

RENDERABLE_TYPES = frozenset({"MESH", "CURVE", "SURFACE", "META", "FONT"})


@dataclass(frozen=True)
class ResolvedTarget:
    """Resolved target objects separated into renderable meshes and rotation roots."""

    all_objects: tuple
    renderable_objects: tuple
    rotation_roots: tuple
    warnings: tuple[str, ...] = ()


def _resolve_single_object(item, problems):
    if isinstance(item, bpy.types.Object):
        return item
    if isinstance(item, str):
        obj = bpy.data.objects.get(item)
        if obj is None:
            problems.append(f"Target object {item!r} was not found")
        return obj
    problems.append(f"Unsupported target item {item!r}; expected Object or object name")
    return None


def _collect_target_objects(target, include_children, problems):
    if isinstance(target, (bpy.types.Object, str)):
        raw_items = [target]
    elif isinstance(target, Iterable):
        raw_items = list(target)
        if not raw_items:
            problems.append("Target sequence is empty")
            return []
    else:
        problems.append(f"Unsupported target {target!r}; expected Object, name, or sequence")
        return []

    collected = []
    seen = set()
    for item in raw_items:
        obj = _resolve_single_object(item, problems)
        if obj is None:
            continue
        if obj not in seen:
            seen.add(obj)
            collected.append(obj)
        if include_children:
            for child in obj.children_recursive:
                if child not in seen:
                    seen.add(child)
                    collected.append(child)
    return collected


def _collect_collection_objects(collection, include_children, problems):
    if isinstance(collection, bpy.types.Collection):
        col = collection
    elif isinstance(collection, str):
        col = bpy.data.collections.get(collection)
        if col is None:
            problems.append(f"Target collection {collection!r} was not found")
            return []
    else:
        problems.append(
            f"Unsupported collection {collection!r}; expected Collection or collection name"
        )
        return []

    collected = []
    seen = set()
    for obj in col.all_objects:
        if obj not in seen:
            seen.add(obj)
            collected.append(obj)
        if include_children:
            for child in obj.children_recursive:
                if child not in seen:
                    seen.add(child)
                    collected.append(child)
    return collected


def resolve_targets(context, *, target=None, collection=None, include_children=True):
    """Resolve `target` and/or `collection` into `(ResolvedTarget | None, problems)`.

    When both `target` and `collection` are None, falls back to
    `context.active_object` (the Blender UI behavior).
    """
    problems = []
    collected = []
    seen = set()

    if target is None and collection is None:
        obj = getattr(context, "active_object", None) if context is not None else None
        if obj is None:
            return None, ["No active object"]
        if obj.type not in RENDERABLE_TYPES and not (include_children and obj.children_recursive):
            return None, [f"Active object {obj.name!r} has no renderable geometry"]
        collected.append(obj)
        seen.add(obj)
        if include_children and obj.type not in RENDERABLE_TYPES:
            for child in obj.children_recursive:
                if child not in seen:
                    seen.add(child)
                    collected.append(child)
    else:
        if target is not None:
            for obj in _collect_target_objects(target, include_children, problems):
                if obj not in seen:
                    seen.add(obj)
                    collected.append(obj)
        if collection is not None:
            for obj in _collect_collection_objects(collection, include_children, problems):
                if obj not in seen:
                    seen.add(obj)
                    collected.append(obj)

    if problems:
        return None, problems

    renderable = tuple(obj for obj in collected if obj.type in RENDERABLE_TYPES)
    if not renderable:
        return None, ["Target has no renderable geometry"]

    # Rotation roots: objects in `seen` whose parent is NOT also in `seen`.
    # Rotating only roots avoids double-rotating child objects in hierarchies.
    roots = tuple(obj for obj in collected if obj.parent not in seen)

    warnings = []
    for obj in roots:
        if obj.constraints or (obj.animation_data and obj.animation_data.drivers):
            warnings.append(
                f"{obj.name!r} has constraints or drivers; its world matrix is recomputed "
                "during evaluation, so the rotation will not apply"
            )

    return ResolvedTarget(
        all_objects=tuple(collected),
        renderable_objects=renderable,
        rotation_roots=roots,
        warnings=tuple(warnings),
    ), []


def combined_world_corners(renderable_objects, depsgraph):
    """World-space bounding-box corners across every object in `renderable_objects`."""
    corners = []
    for obj in renderable_objects:
        evaluated = obj.evaluated_get(depsgraph)
        matrix = evaluated.matrix_world
        corners.extend(matrix @ Vector(corner) for corner in evaluated.bound_box)
    return corners


def combined_bounds_center(renderable_objects, depsgraph):
    """Center of the world-space AABB enclosing all `renderable_objects`."""
    corners = combined_world_corners(renderable_objects, depsgraph)
    if not corners:
        return Vector((0.0, 0.0, 0.0))
    low = Vector([min(p[i] for p in corners) for i in range(3)])
    high = Vector([max(p[i] for p in corners) for i in range(3)])
    return (low + high) * 0.5


def isolate_targets(scene, target_objects, stack):
    """Hide all non-target renderable objects in `scene` for the duration of `stack`.

    Lights, cameras, and empties are left untouched so scene lighting and
    cameras continue to work normally.
    """
    keep = set(target_objects)
    for obj in scene.objects:
        if obj.type in RENDERABLE_TYPES and obj not in keep:
            snapshot.guard(stack, obj, "hide_render")
            obj.hide_render = True
