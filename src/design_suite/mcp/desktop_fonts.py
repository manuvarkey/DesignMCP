"""Resolve the system UI and monospace fonts for Qt widgets."""

import ast
import ctypes
from ctypes.util import find_library
import os
import subprocess
import sys

from PySide6.QtGui import QFont, QFontDatabase


def _gnome_font(setting: str, fallback: QFont) -> QFont:
    environment = os.environ.copy()
    if getattr(sys, "frozen", False):
        if "LD_LIBRARY_PATH_ORIG" in environment:
            environment["LD_LIBRARY_PATH"] = environment["LD_LIBRARY_PATH_ORIG"]
        else:
            environment.pop("LD_LIBRARY_PATH", None)
    try:
        result = subprocess.run(
            ["gsettings", "get", "org.gnome.desktop.interface", setting],
            capture_output=True, encoding="utf-8", check=True, timeout=1, env=environment,
        )
        description = ast.literal_eval(result.stdout.strip())
        if isinstance(description, str) and description:
            return _pango_font(description, fallback)
    except (OSError, subprocess.SubprocessError, ValueError, SyntaxError):
        pass
    return fallback


def _pango_font(description: str, fallback: QFont) -> QFont:
    # GNOME uses Pango descriptions, where family names can include spaces.
    pango = ctypes.CDLL(find_library("pango-1.0") or "libpango-1.0.so.0")
    parse = pango.pango_font_description_from_string
    parse.argtypes = [ctypes.c_char_p]
    parse.restype = ctypes.c_void_p
    get_family = pango.pango_font_description_get_family
    get_family.argtypes = [ctypes.c_void_p]
    get_family.restype = ctypes.c_char_p
    get_size = pango.pango_font_description_get_size
    get_size.argtypes = [ctypes.c_void_p]
    get_size.restype = ctypes.c_int
    is_absolute = pango.pango_font_description_get_size_is_absolute
    is_absolute.argtypes = [ctypes.c_void_p]
    is_absolute.restype = ctypes.c_int
    free = pango.pango_font_description_free
    free.argtypes = [ctypes.c_void_p]
    free.restype = None

    pointer = parse(description.encode("utf-8"))
    if not pointer:
        return fallback
    try:
        family = get_family(pointer)
        # Pango sizes are stored in units of 1/1024 point, or pixel for absolute sizes.
        points = get_size(pointer) / 1024
        if is_absolute(pointer):
            points *= 72 / 96
        font = QFont(fallback)
        if family:
            font.setFamily(family.decode("utf-8"))
        if points > 0:
            font.setPointSizeF(points)
        return font
    finally:
        free(pointer)


def desktop_fonts() -> tuple[QFont, QFont]:
    """Use desktop preferences, including the separate GNOME font settings."""
    general = QFontDatabase.systemFont(QFontDatabase.SystemFont.GeneralFont)
    fixed = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
    desktop = os.environ.get("XDG_CURRENT_DESKTOP", "").casefold().split(":")
    if sys.platform.startswith("linux") and "gnome" in desktop:
        return _gnome_font("font-name", general), _gnome_font("monospace-font-name", fixed)
    return general, fixed
