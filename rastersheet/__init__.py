"""RasterSheet: render a rotating object into a sprite sheet."""

from .core.config import RenderConfig, RenderResult


def register():
    from .blender import registration

    registration.register()


def unregister():
    from .blender import registration

    registration.unregister()


def __getattr__(name):
    if name == "render_sprites":
        from .blender.api import render_sprites

        return render_sprites
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


__all__ = ["RenderConfig", "RenderResult", "register", "render_sprites", "unregister"]
