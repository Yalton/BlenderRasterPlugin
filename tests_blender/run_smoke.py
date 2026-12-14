"""Headless Blender smoke tests. Run with: blender -b -P tests_blender/run_smoke.py"""

import os
import sys
import traceback

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

from smoke_helpers import CHECKS, _reset_settings, enable_addon  # noqa: E402
import smoke_core  # noqa: E402, F401
import smoke_camera_lighting  # noqa: E402, F401
import smoke_stylize  # noqa: E402, F401
import smoke_api  # noqa: E402, F401


def main():
    enable_addon()
    for fn in CHECKS:
        _reset_settings()
        fn()
        print(f"  ok  {fn.__name__}")
    print("SMOKE OK")


if __name__ == "__main__":
    try:
        main()
    except Exception:
        traceback.print_exc()
        print("SMOKE FAIL")
        sys.exit(1)
