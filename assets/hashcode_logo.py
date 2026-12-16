#!/usr/bin/env python3
"""
#hashcode logo
  - Terminal renderer for Windows (cmd / PowerShell / Windows Terminal), no dependencies
  - SVG exporter (same glyph data, so both outputs always match)

Usage:
    python hashcode_logo.py                  # large render (89 cols x 6 rows)
    python hashcode_logo.py --size small     # small render (45 cols x 3 rows)
    python hashcode_logo.py --plain          # no color codes, block characters only
    python hashcode_logo.py --svg logo.svg   # write SVG (black background)
    python hashcode_logo.py --svg logo.svg --transparent

In your own app:
    from hashcode_logo import print_logo
    print_logo()            # or print_logo("small")
"""
import argparse
import os
import sys

# ── Colors (measured from the original JPG) ─────────────────────────────
BLACK = (0, 0, 0)
GRAY, GRAY_SHADE = (116, 116, 116), (28, 28, 28)       # "#hash"
WHITE, WHITE_SHADE = (255, 255, 255), (61, 61, 61)     # "code"

# ── Glyphs: 4 cells wide x 6 rows. X = solid, D = shaded counter, . = empty
FONT = {
    "h": ["X...", "XXX.", "X..X", "XDDX", "XDDX", "XDDX"],
    "a": ["....", "XXXX", "...X", "XXXX", "XDDX", "XXXX"],
    "s": ["....", "XXXX", "X...", "XXXX", "DDDX", "XXXX"],
    "c": ["....", "XXXX", "X...", "XDDD", "XDDD", "XXXX"],
    "o": ["....", "XXXX", "X..X", "XDDX", "XDDX", "XXXX"],
    "d": ["...X", "XXXX", "X..X", "XDDX", "XDDX", "XXXX"],
    "e": ["....", "XXXX", "X..X", "XXXX", "XDDD", "XXXX"],
}
# (letter, solid color, shade color) for the 8 letters after '#'
LETTERS = [(c, GRAY, GRAY_SHADE) for c in "hash"] + \
          [(c, WHITE, WHITE_SHADE) for c in "code"]


# ════════════════════════════ TERMINAL ═════════════════════════════════
def _hash_bitmap(scale):
    """'#' as a bitmap. scale=2: half-cell vertical offset like the original."""
    if scale == 2:   # 8 px wide x 12 px tall
        stems = {1, 2, 5, 6}
        return [[GRAY if (x in stems or y in (3, 4, 7, 8)) else BLACK
                 for x in range(8)] for y in range(12)]
    # scale=1: 5 x 6, bars at rows 1 and 3
    stems = {1, 3}
    return [[GRAY if (x in stems or y in (1, 3)) else BLACK
             for x in range(5)] for y in range(6)]


def build_pixels(scale=2, pad_x=2, pad_y=2):
    """2D list of RGB tuples. scale=2 -> 2x2 px per cell; scale=1 -> 1x1 px per cell."""
    gap_after_hash = 3 if scale == 2 else 1   # '#' sits a bit further from the 'h'
    gap = scale                               # one cell between letters
    rows = _hash_bitmap(scale)
    for i, (ch, solid, shade) in enumerate(LETTERS):
        for r in rows:
            r.extend([BLACK] * (gap_after_hash if i == 0 else gap))
        glyph = []
        for line in FONT[ch]:
            px = []
            for c in line:
                col = {"X": solid, "D": shade}.get(c, BLACK)
                px.extend([col] * scale)
            glyph.extend([px] * scale)
        for r, gpx in zip(rows, glyph):
            r.extend(gpx)
    w = len(rows[0])
    blank = [BLACK] * (w + 2 * pad_x)
    out = [blank[:] for _ in range(pad_y)]
    out += [[BLACK] * pad_x + r + [BLACK] * pad_x for r in rows]
    out += [blank[:] for _ in range(pad_y)]
    return out


def enable_ansi():
    """Turn on ANSI/VT processing on Windows 10+ and force UTF-8 output."""
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8")
        except Exception:
            pass
    if os.name == "nt":
        try:
            import ctypes
            k32 = ctypes.windll.kernel32
            handle = k32.GetStdHandle(-11)  # STD_OUTPUT_HANDLE
            mode = ctypes.c_uint32()
            if k32.GetConsoleMode(handle, ctypes.byref(mode)):
                k32.SetConsoleMode(handle, mode.value | 0x0004)  # ENABLE_VIRTUAL_TERMINAL_PROCESSING
        except Exception:
            os.system("")  # older trick that also flips VT mode on


def _fg(c): return f"\x1b[38;2;{c[0]};{c[1]};{c[2]}m"
def _bg(c): return f"\x1b[48;2;{c[0]};{c[1]};{c[2]}m"
RESET = "\x1b[0m"


def render(size="large", plain=False):
    px = build_pixels(2 if size == "large" else 1)
    if len(px) % 2:
        px.append([BLACK] * len(px[0]))
    if plain:
        ch = {GRAY: "█", WHITE: "█", GRAY_SHADE: "▒", WHITE_SHADE: "▒", BLACK: " "}
        lines = []
        for y in range(0, len(px), 2):  # merge 2 pixel rows into 1 text row
            lines.append("".join(
                ch[t] if t != BLACK else ch[b] for t, b in zip(px[y], px[y + 1])))
        return "\n".join(lines)
    out = []
    for y in range(0, len(px), 2):      # upper-half block: fg = top px, bg = bottom px
        out.append("".join(_fg(t) + _bg(b) + "▀" for t, b in zip(px[y], px[y + 1])) + RESET)
    return "\n".join(out)


def print_logo(size="large", plain=None):
    enable_ansi()
    if plain is None:
        plain = (not sys.stdout.isatty()) or "NO_COLOR" in os.environ
    print(render(size, plain))


# ═══════════════════════════════ SVG ═══════════════════════════════════
def to_svg(transparent=False):
    # Coordinates measured from the 1344x756 original, cropped to the logo + 40px padding
    CX, CY, CW, CH = 63.0, 253.0, 1218.0, 250.0
    Y0, UY, UX = 293.0, 170.0 / 6, 25.4
    hexc = lambda c: "#%02x%02x%02x" % c
    paths = {}  # color -> list of path segments

    def rect(col, x, y, w, h):
        paths.setdefault(col, []).append(
            f"M{x - CX:.1f} {y - CY:.1f}h{w:.1f}v{h:.1f}h-{w:.1f}z")

    # '#': two full-height stems + two bars (bars sit half a row lower than the letter grid)
    rect(GRAY, 122, Y0, 26, 170)
    rect(GRAY, 174, Y0, 25.5, 170)
    rect(GRAY, 103, 335.6, 115, UY)
    rect(GRAY, 103, 392.3, 115, UY)

    for i, (ch, solid, shade) in enumerate(LETTERS):
        x0 = 252.0 + 126.9 * i
        for sym, col in (("X", solid), ("D", shade)):
            # merge horizontal runs, then merge identical runs on consecutive rows
            runs = {}
            for y, line in enumerate(FONT[ch]):
                x = 0
                while x < 4:
                    if line[x] == sym:
                        s = x
                        while x < 4 and line[x] == sym:
                            x += 1
                        runs.setdefault((s, x), []).append(y)
                    else:
                        x += 1
            for (s, e), ys in runs.items():
                start = prev = ys[0]
                for y in ys[1:] + [None]:
                    if y is not None and y == prev + 1:
                        prev = y
                        continue
                    rect(col, x0 + s * UX, Y0 + start * UY, (e - s) * UX, (prev - start + 1) * UY)
                    if y is not None:
                        start = prev = y

    body = "\n".join(f'  <path fill="{hexc(c)}" d="{"".join(d)}"/>' for c, d in paths.items())
    bg = "" if transparent else '  <rect width="100%" height="100%" fill="#000"/>\n'
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {CW:g} {CH:g}" '
            f'role="img" aria-labelledby="t" shape-rendering="crispEdges">\n'
            f'  <title id="t">#hashcode</title>\n{bg}{body}\n</svg>\n')


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="#hashcode logo")
    ap.add_argument("--size", choices=("large", "small"), default="large")
    ap.add_argument("--plain", action="store_true", help="no color codes")
    ap.add_argument("--svg", metavar="FILE", help="write SVG to FILE instead of printing")
    ap.add_argument("--transparent", action="store_true", help="SVG without the black background")
    a = ap.parse_args()
    if a.svg:
        with open(a.svg, "w", encoding="utf-8") as f:
            f.write(to_svg(a.transparent))
        print(f"wrote {a.svg}")
    else:
        print_logo(a.size, True if a.plain else None)
