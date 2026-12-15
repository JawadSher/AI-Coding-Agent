"""Rasterize the HashCode SVG wordmark into truecolor terminal pixels."""

from __future__ import annotations

import math
import re
import xml.etree.ElementTree as ElementTree
from functools import lru_cache
from pathlib import Path

from rich.text import Text

_LOGO_PATH = Path(__file__).resolve().parents[3] / "assets" / "hashcode.svg"
_NUMBER_OR_COMMAND = re.compile(r"[MLZ]|[-+]?(?:\d+(?:\.\d*)?|\.\d+)")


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
