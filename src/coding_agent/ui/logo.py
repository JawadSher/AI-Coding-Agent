"""Rasterize the HashCode SVG wordmark into truecolor terminal pixels."""

from __future__ import annotations

import math
import re
import xml.etree.ElementTree as ElementTree
from functools import lru_cache
from pathlib import Path

from rich.text import Text

_LOGO_PATH = Path(__file__).resolve().parent.parent / "assets" / "hashcode.svg"
_NUMBER_OR_COMMAND = re.compile(r"[MLZ]|[-+]?(?:\d+(?:\.\d*)?|\.\d+)")

# Brand glyphs from assets/hashcode_logo.py: 4 cells wide x 6 rows.
# X = solid, D = shaded counter, . = empty.
_LOGO_FONT = {
    "h": ["X...", "XXX.", "X..X", "XDDX", "XDDX", "XDDX"],
    "a": ["....", "XXXX", "...X", "XXXX", "XDDX", "XXXX"],
    "s": ["....", "XXXX", "X...", "XXXX", "DDDX", "XXXX"],
    "c": ["....", "XXXX", "X...", "XDDD", "XDDD", "XXXX"],
    "o": ["....", "XXXX", "X..X", "XDDX", "XDDX", "XXXX"],
    "d": ["...X", "XXXX", "X..X", "XDDX", "XDDX", "XXXX"],
    "e": ["....", "XXXX", "X..X", "XXXX", "XDDD", "XXXX"],
}
_BLACK = (0, 0, 0)
_HASH_COLORS = ((116, 116, 116), (28, 28, 28))
_CODE_COLORS = ((255, 255, 255), (61, 61, 61))
_LETTERS = [(character, *_HASH_COLORS) for character in "hash"] + [
    (character, *_CODE_COLORS) for character in "code"
]
_HASH_COLUMNS = 5
_LOGO_GAP = 1
_GLYPH_COLUMNS = 4
_LETTER_GAP = 1


def wordmark_layout() -> tuple[int, int, int]:
    """Return the ``#`` width, gap, and connected ``hashcode`` width in cells."""
    letters_width = len(_LETTERS) * _GLYPH_COLUMNS + (len(_LETTERS) - 1) * _LETTER_GAP
    return _HASH_COLUMNS, _LOGO_GAP, letters_width


def wordmark_width() -> int:
    """Return the full terminal-cell width of the block wordmark."""
    return sum(wordmark_layout())


def wordmark_height() -> int:
    """Return the number of terminal rows occupied by the half-block wordmark."""
    return 3


def _hash_bitmap() -> list[list[tuple[int, int, int]]]:
    """The ``#`` mark: five cells wide with two stems and two cross bars."""
    stems = {1, 3}
    return [
        [_HASH_COLORS[0] if (x in stems or y in (1, 3)) else _BLACK for x in range(5)]
        for y in range(6)
    ]


def _logo_pixels() -> list[list[tuple[int, int, int]]]:
    """Rasterize the wordmark at one pixel per glyph cell."""
    rows = _hash_bitmap()
    # Keep a clear column between the ``#`` mark and the connected wordmark.
    for row in rows:
        row.extend([_BLACK] * _LOGO_GAP)
    for index, (character, solid, shade) in enumerate(_LETTERS):
        if index:
            for row in rows:
                row.extend([_BLACK] * _LETTER_GAP)
        glyph = [
            [{"X": solid, "D": shade}.get(cell, _BLACK) for cell in line]
            for line in _LOGO_FONT[character]
        ]
        for row, glyph_row in zip(rows, glyph):
            row.extend(glyph_row)
    return rows


def supports_logo(encoding: str | None = None) -> bool:
    """Whether the output encoding can represent the half-block logo."""
    try:
        "▀".encode(encoding or "utf-8")
    except UnicodeEncodeError, LookupError:
        return False
    return True


def render_wordmark() -> Text:
    """Return the branded block wordmark as truecolor Rich text."""
    pixels = _logo_pixels()
    text = Text()
    for y in range(0, len(pixels), 2):
        if y:
            text.append("\n")
        top_row = pixels[y]
        bottom_row = pixels[y + 1] if y + 1 < len(pixels) else [_BLACK] * len(top_row)
        for top, bottom in zip(top_row, bottom_row):
            if top == _BLACK and bottom == _BLACK:
                text.append(" ")
                continue
            foreground = "#%02x%02x%02x" % top
            background = "#%02x%02x%02x" % bottom
            text.append("▀", style=f"{foreground} on {background}")
    return text


@lru_cache(maxsize=1)
def _read_svg() -> (
    tuple[
        float, float, list[tuple[tuple[int, int, int], list[list[tuple[float, float]]]]]
    ]
    | None
):
    """Read the local polygon-only wordmark SVG and its fill colors."""
    try:
        root = ElementTree.parse(_LOGO_PATH).getroot()
        view_box = [float(value) for value in root.attrib["viewBox"].split()]
    except OSError, ElementTree.ParseError, KeyError, ValueError:
        return None
    if len(view_box) != 4 or view_box[2] <= 0 or view_box[3] <= 0:
        return None

    paths = []
    for element in root.iter():
        if not element.tag.endswith("path"):
            continue
        color = _parse_color(element.attrib.get("fill", ""))
        polygons = _parse_path(element.attrib.get("d", ""))
        if color and polygons:
            paths.append((color, polygons))
    if not paths:
        return None
    return view_box[2], view_box[3], paths


def _parse_color(value: str) -> tuple[int, int, int] | None:
    if not re.fullmatch(r"#[0-9a-fA-F]{6}", value):
        return None
    return tuple(int(value[index : index + 2], 16) for index in (1, 3, 5))


def _parse_path(data: str) -> list[list[tuple[float, float]]]:
    """Parse the SVG's absolute M/L/Z polygon commands."""
    tokens = _NUMBER_OR_COMMAND.findall(data)
    polygons: list[list[tuple[float, float]]] = []
    current: list[tuple[float, float]] = []
    command = ""
    index = 0
    while index < len(tokens):
        token = tokens[index]
        if token in {"M", "L", "Z"}:
            command = token
            index += 1
            if command == "Z":
                if len(current) >= 3:
                    polygons.append(current)
                current = []
            continue
        if command not in {"M", "L"} or index + 1 >= len(tokens):
            return []
        point = (float(token), float(tokens[index + 1]))
        if command == "M":
            if len(current) >= 3:
                polygons.append(current)
            current = [point]
        else:
            current.append(point)
        index += 2
    if len(current) >= 3:
        polygons.append(current)
    return polygons


def _contains(x: float, y: float, polygons: list[list[tuple[float, float]]]) -> bool:
    """Apply the SVG even-odd fill rule to a collection of subpaths."""
    inside = False
    for polygon in polygons:
        polygon_inside = False
        previous_x, previous_y = polygon[-1]
        for current_x, current_y in polygon:
            if (current_y > y) != (previous_y > y):
                crossing_x = (previous_x - current_x) * (y - current_y) / (
                    previous_y - current_y
                ) + current_x
                if x < crossing_x:
                    polygon_inside = not polygon_inside
            previous_x, previous_y = current_x, current_y
        if polygon_inside:
            inside = not inside
    return inside


def load_logo(width: int) -> Text | None:
    """Rasterize the SVG at terminal-cell width using upper-half block pixels."""
    if width < 1:
        return None
    svg = _read_svg()
    if svg is None:
        return None
    source_width, source_height, paths = svg
    pixel_height = max(1, round(width * source_height / source_width))
    cell_rows = math.ceil(pixel_height / 2)
    lines: list[str] = []

    for cell_row in range(cell_rows):
        pieces: list[str] = []
        for column in range(width):
            x = (column + 0.5) * source_width / width
            top_y = (cell_row * 2 + 0.5) * source_height / pixel_height
            bottom_y = (cell_row * 2 + 1.5) * source_height / pixel_height
            top = _pixel_color(x, top_y, paths)
            bottom = (
                _pixel_color(x, bottom_y, paths)
                if cell_row * 2 + 1 < pixel_height
                else (0, 0, 0)
            )
            pieces.append(
                f"\x1b[38;2;{top[0]};{top[1]};{top[2]}m"
                f"\x1b[48;2;{bottom[0]};{bottom[1]};{bottom[2]}m▀"
            )
        lines.append("".join(pieces) + "\x1b[0m")
    return Text.from_ansi("\n".join(lines))


def _pixel_color(
    x: float,
    y: float,
    paths: list[tuple[tuple[int, int, int], list[list[tuple[float, float]]]]],
) -> tuple[int, int, int]:
    color = (0, 0, 0)
    for fill, polygons in paths:
        if _contains(x, y, polygons):
            color = fill
    return color
