"""Ensure toupcam.py from the vendored SDK is importable."""
from __future__ import annotations

import os
import shutil
import sys

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "toupcamsdk.20260128", "python"))


def _native_name() -> str:
    if sys.platform == "darwin":
        return "libtoupcam.dylib"
    if sys.platform.startswith("linux"):
        return "libtoupcam.so"
    if sys.platform == "win32":
        return "toupcam.dll"
    return "libtoupcam.dylib"


def _ensure_dylib_from_env() -> None:
    """
    If TOUPCAM_DYLIB is set to the absolute path of the SDK native library,
    copy or symlink it next to toupcam.py so ctypes finds it (matches vendor behavior).

    Example (macOS):
      export TOUPCAM_DYLIB="$HOME/Downloads/ToupCamSDK/mac/libtoupcam.dylib"
    """
    override = os.environ.get("TOUPCAM_DYLIB", "").strip()
    if not override:
        return
    src = os.path.abspath(os.path.expanduser(override))
    if not os.path.isfile(src):
        return
    dest = os.path.join(_ROOT, _native_name())
    try:
        if os.path.isfile(dest) or os.path.islink(dest):
            if os.path.realpath(dest) == os.path.realpath(src):
                return
            os.remove(dest)
        if sys.platform == "win32":
            shutil.copy2(src, dest)
        else:
            os.symlink(src, dest)
    except OSError:
        pass


def _ensure_dylib_vendor_layout() -> None:
    """
    Official SDK zips ship the native library under sdk/mac/libtoupcam.dylib (etc.), while
    toupcam.py only searches sdk/python/. Link from the bundled folder if present.
    """
    dest = os.path.join(_ROOT, _native_name())
    if os.path.isfile(dest) or os.path.islink(dest):
        return
    sdk_root = os.path.dirname(_ROOT)
    if sys.platform == "darwin":
        bundled = os.path.join(sdk_root, "mac", "libtoupcam.dylib")
    elif sys.platform.startswith("linux"):
        bundled = os.path.join(sdk_root, "linux", "libtoupcam.so")
    else:
        return
    if not os.path.isfile(bundled):
        return
    try:
        os.symlink(os.path.relpath(bundled, _ROOT), dest)
    except OSError:
        try:
            shutil.copy2(bundled, dest)
        except OSError:
            pass


_ensure_dylib_from_env()
_ensure_dylib_vendor_layout()

if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
