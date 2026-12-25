"""Arte ASCII/ANSI, logo e animazioni per MyKey Killer.

Funzioni pure (nessun I/O, nessun sleep) usate da tui.py e launcher.py.
"""
from __future__ import annotations

import math
import re
from functools import lru_cache

from .core import APP_NAME, APP_SLUG, BRAND

CSI = "\x1b["
RESET = CSI + "0m"
BOLD = CSI + "1m"
DIM = CSI + "2m"

_ANSI_RE = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")


def fg(n: int) -> str:
    return f"{CSI}38;5;{n}m"


def bg(n: int) -> str:
    return f"{CSI}48;5;{n}m"


def strip_ansi(text: str) -> str:
    return _ANSI_RE.sub("", text)


def vis_len(text: str) -> int:
    return len(strip_ansi(text))


def fit_ansi(text: str, width: int) -> str:
    if width <= 0:
        return ""
    out: list[str] = []
    vis = 0
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if ch == "\x1b":
            m = _ANSI_RE.match(text, i)
            if m:
                out.append(m.group(0))
                i = m.end()
                continue
        if ch in ("\r", "\n"):
            i += 1
            continue
        if vis < width:
            out.append(ch)
            vis += 1
        i += 1
    if vis < width:
        out.append(" " * (width - vis))
    return "".join(out)


# palette 256 colori (sicure su Windows Terminal / conhost VT / Linux)
P_CYAN = [52, 88, 124, 160, 196, 203, 196, 160, 124, 88]
P_MAGENTA = [53, 89, 125, 161, 197, 204, 197, 161, 125, 89]
P_BLUE = [52, 88, 124, 160, 196]
P_FIRE = [52, 88, 124, 160, 196, 202, 208, 202, 196, 160, 124, 88]
P_WHITE = [231, 224, 217, 210, 203, 196]
P_DARK = [52, 88, 124, 160, 52]

# ------------------------------------------------------------------ glifi

_GLYPHS: dict[str, list[str]] = {
    "M": ["█▄ ▄█", "██▀██", "█ ▀ █", "█   █", "█   █"],
    "Y": ["█   █", "▀█ █▀", " █ █ ", "  █  ", "  █  "],
    "K": ["█   █", "█  █ ", "███  ", "█  █ ", "█   █"],
    "E": ["█████", "█    ", "████ ", "█    ", "█████"],
    "S": [" ████", "█    ", " ███ ", "    █", "████ "],
    "T": ["█████", "  █  ", "  █  ", "  █  ", "  █  "],
    "U": ["█   █", "█   █", "█   █", "█   █", " ███ "],
    "D": ["████ ", "█   █", "█   █", "█   █", "████ "],
    "I": ["███  ", " █   ", " █   ", " █   ", "███  "],
    "O": [" ███ ", "█   █", "█   █", "█   █", " ███ "],
    "L": ["█    ", "█    ", "█    ", "█    ", "█████"],
    "R": ["████ ", "█   █", "████ ", "█  █ ", "█   █"],
    "N": ["█   █", "██  █", "█ █ █", "█  ██", "█   █"],
    "A": [" ███ ", "█   █", "█████", "█   █", "█   █"],
    "B": ["████ ", "█   █", "████ ", "█   █", "████ "],
    "C": [" ████", "█    ", "█    ", "█    ", " ████"],
    "F": ["█████", "█    ", "████ ", "█    ", "█    "],
    "G": [" ████", "█    ", "█  ██", "█   █", " ████"],
    "H": ["█   █", "█   █", "█████", "█   █", "█   █"],
    "J": ["  ███", "   █ ", "   █ ", "█  █ ", " ██  "],
    "P": ["████ ", "█   █", "████ ", "█    ", "█    "],
    "Q": [" ███ ", "█   █", "█   █", "█  ██", " ██ █"],
    "V": ["█   █", "█   █", "█   █", " █ █ ", "  █  "],
    "W": ["█   █", "█   █", "█ █ █", "██ ██", "█   █"],
    "X": ["█   █", " █ █ ", "  █  ", " █ █ ", "█   █"],
    "Z": ["█████", "   █ ", "  █  ", " █   ", "█████"],
    " ": ["  ", "  ", "  ", "  ", "  "],
}


def big_title(text: str) -> list[str]:
    """Titolo a blocchi (5 righe)."""
    rows = ["", "", "", "", ""]
    for ch in text.upper():
        glyph = _GLYPHS.get(ch)
        if glyph is None:
            glyph = ["█████", "█   █", "█   █", "█   █", "█████"]
        for i in range(5):
            rows[i] += glyph[i] + " "
    return [r.rstrip() for r in rows]


_STYLE_CHARS = {
    "solid": {},
    "shade": {"█": "▓", "▀": "▒", "▄": "▒"},
    "dots": {"█": "░", "▀": "▒", "▄": "▒"},
    "hash": {"█": "#", "▀": "/", "▄": "\\"},
    "outline": {"█": "▒", "▀": "▄", "▄": "▀"},
}


def big_title_ansi(
    text: str,
    tick: int = 0,
    colors: list[int] | None = None,
    shine: int | None = None,
    style: str = "solid",
    reveal: int | None = None,
) -> list[str]:
    colors = colors or P_CYAN
    rows = big_title(text)
    maxw = max((len(r) for r in rows), default=0)
    center = maxw / 2.0
    mapping = _STYLE_CHARS.get(style, {})
    out: list[str] = []
    for y, row in enumerate(rows):
        row = row.ljust(maxw)
        buf: list[str] = []
        for x, ch in enumerate(row):
            if reveal is not None and abs(x - center) > reveal:
                buf.append(" ")
                continue
            if ch == " ":
                buf.append(" ")
                continue
            shown = mapping.get(ch, ch)
            if shine is not None and abs(x - shine) <= 3:
                col = 231
            elif shine is not None and 3 < abs(x - shine) <= 6:
                col = 203
            else:
                col = colors[(x + y * 2 + tick) % len(colors)]
            buf.append(f"{fg(col)}{BOLD}{shown}{RESET}")
        out.append("".join(buf))
    return out


# ------------------------------------------------------------------ chiavetta 2D/3D

_KEY_FULL = [
    "  ▄▄▄▄▄▄▄▄▄▄  ",
    " █▀        ▀█ ",
    "█▌  ▄▄▄▄▄▄  ▐█",
    "█▌  █▀▀▀▀█  ▐█",
    "█▌  ▀▀▀▀▀▀  ▐█",
    " █▄        ▄█ ",
    "  ▀████████▀  ",
    "      ████    ",
    "      ██      ",
    "      ████    ",
    "      ██      ",
    "      ████    ",
    "      ██      ",
    "      ██      ",
]

_KEY_COMPACT = [
    "  ▄████████▄  ",
    " ██▀  ▄▄  ▀██ ",
    " ██  ████  ██ ",
    " ▀██▄ ▀▀ ▄██▀ ",
    "   ▀▀████▀▀   ",
    "     ████     ",
    "     ██       ",
    "     ████     ",
]

MINI_LOGO = [
    "  ▄███▄  ",
    " ██▀▀▀██ ",
    " ▀█▄ ▄█▀ ",
    "   ▀█▀   ",
]


def _shift(line: str, off: int) -> str:
    if off > 0:
        return " " * off + line
    if off < 0:
        return line[-off:] if len(line) > -off else ""
    return line


def _paint_art(
    rows: list[str],
    tick: int,
    palette: list[int],
    edge_colors: list[int],
    side_colors: list[int],
    phase: int = 0,
    bold: bool = True,
) -> list[str]:
    out: list[str] = []
    n = max(1, len(rows))
    glow = (tick * 2) % (n + 4) - 2
    depth_base = [1, 2, 2, 1][tick % 4]
    offset = [0, 1, 1, 0, -1, -1][tick % 6]
    for y, row in enumerate(rows):
        if not row.strip():
            out.append("")
            continue
        row = _shift(row, offset)
        near = abs(y - glow) <= 1
        depth = depth_base + (1 if (y + tick) % 5 == 0 else 0)
        buf: list[str] = []
        for x, ch in enumerate(row):
            if ch == " ":
                buf.append(" ")
                continue
            if near:
                col = edge_colors[(x + y + phase) % len(edge_colors)]
            elif ch in "▀▄▌▐":
                col = edge_colors[(x + y + phase + 2) % len(edge_colors)]
            else:
                col = palette[(x + y + phase) % len(palette)]
            buf.append(f"{fg(col)}{BOLD if bold else ''}{ch}")
        side = "".join(f"{fg(side_colors[(i + y + phase) % len(side_colors)])}▓" for i in range(depth))
        out.append(f"{BOLD if bold else ''}{''.join(buf)}{side}{RESET}")
    return out


def render_key(tick: int = 0, compact: bool = False) -> list[str]:
    """Chiavetta 2D animata (usata in progress e fallback)."""
    rows = _KEY_COMPACT if compact else _KEY_FULL
    return _paint_art(rows, tick, P_CYAN, P_WHITE, P_DARK, phase=tick, bold=True)


def render_mini_logo(tick: int = 0, width: int = 10) -> list[str]:
    pal = P_FIRE if tick % 8 < 4 else P_MAGENTA
    out: list[str] = []
    for y, row in enumerate(MINI_LOGO):
        buf = []
        for x, ch in enumerate(row):
            if ch == " ":
                buf.append(" ")
            else:
                col = pal[(x + y + tick) % len(pal)]
                buf.append(f"{fg(col)}{BOLD}{ch}{RESET}")
        out.append("".join(buf))
    return out


def _vsub(a: tuple[float, float, float], b: tuple[float, float, float]) -> tuple[float, float, float]:
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _vdot(a: tuple[float, float, float], b: tuple[float, float, float]) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _vcross(a: tuple[float, float, float], b: tuple[float, float, float]) -> tuple[float, float, float]:
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def _vnorm(a: tuple[float, float, float]) -> tuple[float, float, float]:
    n = math.sqrt(_vdot(a, a)) or 1.0
    return (a[0] / n, a[1] / n, a[2] / n)


def _box_faces(x0: float, x1: float, y0: float, y1: float, z0: float, z1: float, mat: str) -> list[tuple[list[tuple[float, float, float]], str]]:
    v = [
        (x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0),
        (x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1),
    ]
    quads = [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (3, 7, 6, 2), (0, 4, 7, 3), (1, 2, 6, 5)]
    box_c = ((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2)
    out: list[tuple[list[tuple[float, float, float]], str]] = []
    for q in quads:
        verts = [v[i] for i in q]
        n = _vcross(_vsub(verts[1], verts[0]), _vsub(verts[2], verts[0]))
        fc = (sum(p[0] for p in verts) / 4, sum(p[1] for p in verts) / 4, sum(p[2] for p in verts) / 4)
        if _vdot(n, _vsub(fc, box_c)) < 0:
            verts = list(reversed(verts))
        out.append((verts, mat))
    return out


@lru_cache(maxsize=1)
def _key_model() -> tuple[tuple[tuple[float, float, float], ...], str]:
    faces: list[tuple[list[tuple[float, float, float]], str]] = []
    y_shift = -0.27
    for box in (
        (-1.6, 1.6, -1.0, 1.0, -0.09, 0.09, "body"),
        (-0.28, 0.28, 0.98, 1.55, -0.06, 0.06, "stem"),
        (-0.78, 0.78, -0.32, 0.32, 0.10, 0.125, "chip"),
    ):
        x0, x1, y0, y1, z0, z1, mat = box
        for verts, m in _box_faces(x0, x1, y0 + y_shift, y1 + y_shift, z0, z1, mat):
            faces.append((verts, m))
    flat: list[tuple[tuple[float, float, float], ...], str] = []
    for verts, m in faces:
        flat.append((tuple(verts), m))
    return tuple(flat)


def _point_in_poly(px: float, py: float, poly: list[tuple[float, float]]) -> bool:
    inside = False
    n = len(poly)
    j = n - 1
    for i in range(n):
        xi, yi = poly[i]
        xj, yj = poly[j]
        if ((yi > py) != (yj > py)) and (px < (xj - xi) * (py - yi) / (yj - yi + 1e-9) + xi):
            inside = not inside
        j = i
    return inside


def _rotate(p: tuple[float, float, float], angle: float, tilt: float) -> tuple[float, float, float]:
    x, y, z = p
    ca, sa = math.cos(angle), math.sin(angle)
    x, z = x * ca + z * sa, -x * sa + z * ca
    ct, st = math.cos(tilt), math.sin(tilt)
    y, z = y * ct - z * st, y * st + z * ct
    return (x, y, z)


_STYLE_CHARS_BODY = "░▒▓█"
_STYLE_CHARS_CHIP = "#@%&"
_STYLE_CHARS_STEM = "▒▓█"
_BODY_COLORS = [52, 88, 124, 160, 196, 203, 231]
_STEM_COLORS = [88, 124, 160, 196, 203, 231]
_CHIP_COLORS = [51, 45, 87, 123, 159, 195, 231]


@lru_cache(maxsize=256)
def _render_key3d_cached(angle_q: int, cols: int, rows: int) -> tuple[str, ...]:
    angle = angle_q / 1000.0
    tilt = -0.22
    scale = min((cols * 0.80) / 3.9, (rows * 0.86) / (2.9 * 0.52))
    scale = max(scale, 1.0)
    cx = cols / 2.0
    cy = rows / 2.0
    faces = _key_model()
    cells: dict[tuple[int, int], tuple[str, int, float, str]] = {}
    zbuf: dict[tuple[int, int], float] = {}
    cam = (0.0, 0.0, 5.5)
    light = _vnorm((-0.35, 0.55, 0.75))
    for verts, mat in faces:
        rv = [_rotate(p, angle, tilt) for p in verts]
        fc = (sum(p[0] for p in rv) / len(rv), sum(p[1] for p in rv) / len(rv), sum(p[2] for p in rv) / len(rv))
        n = _vnorm(_vcross(_vsub(rv[1], rv[0]), _vsub(rv[2], rv[0])))
        if _vdot(n, _vsub(cam, fc)) <= 0:
            continue
        intensity = max(0.0, _vdot(n, light))
        proj: list[tuple[float, float, float]] = []
        for p in rv:
            persp = 5.5 / (5.5 - p[2])
            proj.append((cx + p[0] * persp * scale, cy - p[1] * persp * scale * 0.52, p[2]))
        poly2 = [(p[0], p[1]) for p in proj]
        minx = max(0, math.floor(min(p[0] for p in proj)))
        maxx = min(cols - 1, math.ceil(max(p[0] for p in proj)))
        miny = max(0, math.floor(min(p[1] for p in proj)))
        maxy = min(rows - 1, math.ceil(max(p[1] for p in proj)))
        if minx > maxx or miny > maxy:
            continue
        depth = sum(p[2] for p in rv) / len(rv)
        if mat == "chip":
            chars = _STYLE_CHARS_CHIP
            colors = _CHIP_COLORS
            bright = min(1.0, intensity + 0.25)
        elif mat == "stem":
            chars = _STYLE_CHARS_STEM
            colors = _STEM_COLORS
            bright = intensity
        else:
            chars = _STYLE_CHARS_BODY
            colors = _BODY_COLORS
            bright = intensity
        ci = min(len(chars) - 1, max(0, int(bright * len(chars))))
        col = colors[min(len(colors) - 1, max(0, int(bright * (len(colors) - 1))))]
        for y in range(miny, maxy + 1):
            for x in range(minx, maxx + 1):
                if not _point_in_poly(x + 0.5, y + 0.5, poly2):
                    continue
                key = (x, y)
                if depth > zbuf.get(key, -1e9):
                    zbuf[key] = depth
                    cells[key] = (chars[ci], col, depth, mat)
    if not cells:
        return tuple(" " * cols for _ in range(rows))
    occupied = set(cells)
    lines: list[str] = []
    for y in range(rows):
        buf: list[str] = []
        for x in range(cols):
            item = cells.get((x, y))
            if item is None:
                buf.append(" ")
                continue
            ch, col, _depth, mat = item
            edge = ((x - 1, y) not in occupied or (x + 1, y) not in occupied
                    or (x, y - 1) not in occupied or (x, y + 1) not in occupied)
            if edge:
                ch = "@" if (x + y) % 2 == 0 else "#"
                col = 231 if (x + y) % 3 == 0 else 203
            buf.append(f"{fg(col)}{BOLD}{ch}")
        lines.append("".join(buf) + RESET)
    return tuple(lines)


def render_key3d(angle: float = 0.0, cols: int = 40, rows: int = 12) -> list[str]:
    """Chiavetta 3D in ASCII/Unicode con prospettiva, ombreggiatura e silhouette."""
    cols = max(8, int(cols))
    rows = max(4, int(rows))
    aq = round(float(angle) * 1000.0)
    return list(_render_key3d_cached(aq, cols, rows))


# ------------------------------------------------------------------ testo / gradienti

def gradient_text(text: str, colors: list[int] | None = None, phase: int = 0, bold: bool = True) -> str:
    colors = colors or P_CYAN
    out: list[str] = []
    for i, ch in enumerate(text):
        if ch == " ":
            out.append(" ")
            continue
        col = colors[(i + phase) % len(colors)]
        out.append(f"{fg(col)}{BOLD if bold else ''}{ch}{RESET}")
    return "".join(out)


def glitch(lines: list[str], step: int = 0, rate: int = 19) -> list[str]:
    """Glitch deterministico (sostituisce pochi blocchi)."""
    repl = "░▒▓█▀▄"
    out: list[str] = []
    for y, line in enumerate(lines):
        plain = strip_ansi(line)
        buf: list[str] = []
        for x, ch in enumerate(plain):
            if ch != " " and (x * 7 + y * 13 + step * 5) % rate == 0:
                buf.append(f"{fg(196)}{BOLD}{repl[(x + y + step) % len(repl)]}{RESET}")
            else:
                buf.append(ch)
        out.append("".join(buf))
    return out


def center_line(text: str, width: int) -> str:
    """Centra una riga ANSI in 'width' colonne visibili."""
    if width <= 0:
        return ""
    n = vis_len(text)
    if n >= width:
        return text
    left = (width - n) // 2
    return " " * left + text + " " * (width - n - left)


def center_lines(lines: list[str], width: int, height: int | None = None) -> list[str]:
    out = [center_line(ln, width) for ln in lines]
    if height is not None and len(out) < height:
        pad_top = (height - len(out)) // 2
        out = [""] * pad_top + out
        out += [""] * max(0, height - len(out))
    return out


def _frame_from_content(content: list[str], width: int, height: int) -> list[str]:
    lines: list[str] = []
    for line in content:
        if vis_len(line) < width:
            line = center_line(line, width)
        lines.append(fit_ansi(line, width))
    if len(lines) > height:
        lines = lines[:height]
    if len(lines) < height:
        pad_top = (height - len(lines)) // 2
        lines = [" " * width] * pad_top + lines + [" " * width] * (height - len(lines) - pad_top)
    return [fit_ansi(line, width) for line in lines[:height]]


# ------------------------------------------------------------------ box animato

def frame_box(
    content: list[str],
    width: int,
    height: int,
    tick: int = 0,
    border_colors: list[int] | None = None,
    title: str = "",
) -> list[str]:
    """Box a cornice statica; ritorna esattamente 'height' righe <= width."""
    border_colors = border_colors or P_CYAN
    w = max(20, min(width, 120))
    h = max(5, height)
    inner = w - 2
    edge = border_colors[0]
    top = "═" * inner
    label = ""
    label_start = -1
    if title and vis_len(title) + 6 <= inner:
        label = f"┤ {title} ├"
        label_start = max(2, (inner - vis_len(label)) // 2)
        top = top[:label_start] + label + top[label_start + vis_len(label):]
    if tick:
        def paint_run(chars: str, offset: int, start: int = 0, label_range: tuple[int, int] | None = None) -> str:
            parts: list[str] = []
            for i, ch in enumerate(chars):
                pos = start + i
                if label_range and label_range[0] <= pos < label_range[1]:
                    parts.append(f"{fg(231)}{BOLD}{ch}")
                else:
                    parts.append(f"{fg(border_colors[(pos + tick + offset) % len(border_colors)])}{BOLD}{ch}")
            return "".join(parts)

        lr = (label_start, label_start + len(label)) if label_start >= 0 else None
        top_body = paint_run(top, 0, 0, lr)
        bottom_body = paint_run("═" * inner, 3)
        corner_a = border_colors[tick % len(border_colors)]
        corner_b = border_colors[(tick + 3) % len(border_colors)]
        side_col = border_colors[(tick // 2) % len(border_colors)]
        top_line = f"{fg(corner_a)}{BOLD}╔{RESET}{top_body}{RESET}{fg(corner_a)}{BOLD}╗{RESET}"
        bottom = f"{fg(corner_b)}{BOLD}╚{RESET}{bottom_body}{RESET}{fg(corner_b)}{BOLD}╝{RESET}"
        side_l = f"{fg(side_col)}{BOLD}║{RESET}"
        side_r = f"{fg(side_col)}{BOLD}║{RESET}"
    else:
        top_line = f"{fg(203)}{BOLD}╔{RESET}{fg(edge)}{BOLD}{top}{RESET}{fg(203)}{BOLD}╗{RESET}"
        bottom = f"{fg(203)}{BOLD}╚{RESET}{fg(edge)}{BOLD}{'═' * inner}{RESET}{fg(203)}{BOLD}╝{RESET}"
        side_l = f"{fg(edge)}║{RESET}"
        side_r = f"{fg(edge)}║{RESET}"
    lines: list[str] = [top_line]
    body_h = h - 2
    for i in range(body_h):
        src = content[i] if i < len(content) else ""
        width_vis = vis_len(src)
        if width_vis > inner:
            src = strip_ansi(src)[:inner]
            width_vis = len(src)
        pad_left = max(0, (inner - width_vis) // 2)
        pad_right = inner - width_vis - pad_left
        lines.append(side_l + " " * pad_left + src + " " * pad_right + side_r)
    lines.append(bottom)
    return lines


# ------------------------------------------------------------------ modello ASCII 3D chiavetta Coges

_ASCII_RAMP = " .,:;+*xX#%@"
_KEY_BLACK_COLORS = [240, 244, 248, 252, 255, 231]
_KEY_RED_COLORS = [88, 124, 160, 196, 203, 231]
_KEY_LOGO_COLORS = [255, 231]


def _vlen3(x: float, y: float, z: float) -> float:
    return math.sqrt(x * x + y * y + z * z)


def _sd_round_box3(x: float, y: float, z: float, cx: float, cy: float, cz: float, hx: float, hy: float, hz: float, r: float) -> float:
    px = abs(x - cx) - hx + r
    py = abs(y - cy) - hy + r
    pz = abs(z - cz) - hz + r
    return _vlen3(max(px, 0.0), max(py, 0.0), max(pz, 0.0)) + min(max(px, py, pz), 0.0) - r


def _sd_round_rect2(x: float, y: float, cx: float, cy: float, hx: float, hy: float, r: float) -> float:
    qx = abs(x - cx) - hx + r
    qy = abs(y - cy) - hy + r
    return min(max(qx, qy), 0.0) + math.hypot(max(qx, 0.0), max(qy, 0.0)) - r


def _coges_key_sdf(x: float, y: float, z: float) -> float:
    body = _sd_round_box3(x, y, z, 0.0, 0.0, 0.0, 0.95, 1.55, 0.19, 0.26)
    top_slot = _sd_round_rect2(x, y, 0.0, 1.16, 0.34, 0.07, 0.05)
    ring_hole = _sd_round_rect2(x, y, 0.0, -0.98, 0.42, 0.24, 0.10)
    return max(body, -top_slot, -ring_hole)


def _coges_key_material(x: float, y: float, z: float) -> str:
    if z > 0.03:
        if (x / 0.50) ** 2 + ((y - 0.48) / 0.25) ** 2 < 1.0:
            return "logo"
        if (x / 0.46) ** 2 + ((y + 0.52) / 0.22) ** 2 < 1.0:
            return "logo"
    return "red" if y < -0.32 else "black"


def _sdf_normal(fn, x: float, y: float, z: float, e: float = 0.035) -> tuple[float, float, float]:
    dx = fn(x + e, y, z) - fn(x - e, y, z)
    dy = fn(x, y + e, z) - fn(x, y - e, z)
    dz = fn(x, y, z + e) - fn(x, y, z - e)
    n = _vlen3(dx, dy, dz) or 1.0
    return dx / n, dy / n, dz / n


@lru_cache(maxsize=4)
def _build_ascii_model(step: float) -> tuple[tuple[float, float, float, float, float, float, str], ...]:
    fn, matfn = _coges_key_sdf, _coges_key_material
    x0, x1, y0, y1, z0, z1 = -1.10, 1.10, -1.70, 1.70, -0.32, 0.32
    nx = int((x1 - x0) / step) + 1
    ny = int((y1 - y0) / step) + 1
    nz = int((z1 - z0) / step) + 1
    offs = ((step, 0, 0), (-step, 0, 0), (0, step, 0), (0, -step, 0), (0, 0, step), (0, 0, -step))
    out: list[tuple[float, float, float, float, float, float, str]] = []
    for ix in range(nx):
        x = x0 + ix * step
        for iy in range(ny):
            y = y0 + iy * step
            for iz in range(nz):
                z = z0 + iz * step
                if fn(x, y, z) >= 0:
                    continue
                if all(fn(x + dx, y + dy, z + dz) < 0 for dx, dy, dz in offs):
                    continue
                n = _sdf_normal(fn, x, y, z)
                out.append((x, y, z, n[0], n[1], n[2], matfn(x, y, z)))
    return tuple(out)


def _rot3(x: float, y: float, z: float, angle: float, tilt: float) -> tuple[float, float, float]:
    ca, sa = math.cos(angle), math.sin(angle)
    x, z = x * ca + z * sa, -x * sa + z * ca
    ct, st = math.cos(tilt), math.sin(tilt)
    y, z = y * ct - z * st, y * st + z * ct
    return x, y, z


@lru_cache(maxsize=256)
def _render_ascii_model_cached(angle_q: int, cols: int, rows: int) -> tuple[str, ...]:
    angle = angle_q / 1000.0
    vox = _build_ascii_model(0.065)
    roll = 0.35
    cr, sr = math.cos(roll), math.sin(roll)
    w_units = 2.1 * cr + 3.3 * sr
    h_units = 2.1 * sr + 3.3 * cr
    scale = min((cols * 0.84) / w_units, (rows * 0.92) / (h_units * 0.5))
    scale = max(scale, 1.0)
    cx, cy = cols / 2.0, rows / 2.0
    tilt = -0.16
    lx, ly, lz = -0.35, 0.55, 0.75
    ln = _vlen3(lx, ly, lz)
    lx, ly, lz = lx / ln, ly / ln, lz / ln
    cells: dict[tuple[int, int], tuple[str, int, float]] = {}
    zbuf: dict[tuple[int, int], float] = {}
    for x, y, z, nx, ny, nz, mat in vox:
        if roll:
            x, y = x * cr - y * sr, x * sr + y * cr
            nx, ny = nx * cr - ny * sr, nx * sr + ny * cr
        rx, ry, rz = _rot3(x, y, z, angle, tilt)
        persp = 5.5 / (5.5 - rz)
        col = round(cx + rx * persp * scale - 0.5)
        row = round(cy - ry * persp * scale * 0.5 - 0.5)
        if col < 0 or col >= cols or row < 0 or row >= rows:
            continue
        key = (col, row)
        if rz <= zbuf.get(key, -1e9):
            continue
        zbuf[key] = rz
        rnx, rny, rnz = _rot3(nx, ny, nz, angle, tilt)
        inten = max(0.0, rnx * lx + rny * ly + rnz * lz)
        bright = 0.20 + 0.80 * inten
        idx = min(len(_ASCII_RAMP) - 1, int(bright * (len(_ASCII_RAMP) - 1)))
        ch = _ASCII_RAMP[idx]
        if mat == "logo":
            ch = "@" if bright > 0.55 else "#"
            color = 231 if bright > 0.45 else 255
        elif mat == "red":
            color = _KEY_RED_COLORS[min(len(_KEY_RED_COLORS) - 1, int(bright * (len(_KEY_RED_COLORS) - 1)))]
        else:
            color = _KEY_BLACK_COLORS[min(len(_KEY_BLACK_COLORS) - 1, int(bright * (len(_KEY_BLACK_COLORS) - 1)))]
        cells[key] = (ch, color, bright)
    if cells:
        min_col = min(c for c, _r in cells)
        max_col = max(c for c, _r in cells)
        shift_x = (cols - (max_col - min_col + 1)) // 2 - min_col
        if shift_x:
            cells = {(c + shift_x, r): v for (c, r), v in cells.items() if 0 <= c + shift_x < cols}
    lines: list[str] = []
    for row in range(rows):
        buf: list[str] = []
        for col in range(cols):
            item = cells.get((col, row))
            if item is None:
                buf.append(" ")
            else:
                ch, color, _bright = item
                buf.append(f"{fg(color)}{BOLD}{ch}")
        lines.append("".join(buf) + RESET)
    return tuple(lines)


def render_ascii_coges_key(angle: float, cols: int = 34, rows: int = 14) -> list[str]:
    return list(_render_ascii_model_cached(round(float(angle) * 1000.0), max(8, int(cols)), max(5, int(rows))))


# ------------------------------------------------------------------ apertura / caricamento

OPENING_FRAME_COUNT = 30
OPENING_DELAY = 0.075

LOADING_FRAME_COUNT = 28
LOADING_DELAY = 0.095
LOADING_STEPS = [
    "Inizializzazione terminale",
    "Caricamento configurazione",
    "Preparazione backend NFC / PC/SC",
    "Caricamento motore MyKey",
    "Verifica integrità moduli",
    "Avvio interfaccia MyKey Killer",
]

_ASCII_BIG = {
    "M": ["#   #", "## ##", "# # #", "#   #", "#   #"],
    "Y": ["#   #", " # # ", "  #  ", "  #  ", "  #  "],
    "K": ["#  # ", "# #  ", "##   ", "# #  ", "#  # "],
    "E": ["#####", "#    ", "#### ", "#    ", "#####"],
    "L": ["#    ", "#    ", "#    ", "#    ", "#####"],
    "I": ["#####", "  #  ", "  #  ", "  #  ", "#####"],
    "R": ["#### ", "#   #", "#### ", "#  # ", "#   #"],
    " ": ["  ", "  ", "  ", "  ", "  "],
}


def big_title_ascii_rows(text: str) -> list[str]:
    rows = ["", "", "", "", ""]
    for ch in text.upper():
        glyph = _ASCII_BIG.get(ch, ["#####", "#   #", "#   #", "#   #", "#####"])
        for i in range(5):
            rows[i] += glyph[i] + " "
    return [r.rstrip() for r in rows]


def big_title_ascii_ansi(
    text: str,
    tick: int = 0,
    colors: list[int] | None = None,
    shine: int | None = None,
    reveal: int | None = None,
) -> list[str]:
    colors = colors or P_FIRE
    rows = big_title_ascii_rows(text)
    maxw = max((len(r) for r in rows), default=0)
    center = maxw / 2.0
    out: list[str] = []
    for y, row in enumerate(rows):
        row = row.ljust(maxw)
        buf: list[str] = []
        for x, ch in enumerate(row):
            if reveal is not None and abs(x - center) > reveal:
                buf.append(" ")
                continue
            if ch == " ":
                buf.append(" ")
                continue
            if shine is not None and abs(x - shine) <= 2:
                col = 231
            elif shine is not None and abs(x - shine) <= 5:
                col = 203
            elif shine is not None and abs(x - shine) <= 8:
                col = 196
            else:
                col = colors[(x + y * 2 + tick) % len(colors)]
            buf.append(f"{fg(col)}{BOLD}{ch}{RESET}")
        out.append("".join(buf))
    return out


def opening_frame(width: int, height: int, tick: int = 0) -> list[str]:
    """Schermata di apertura persistente: chiavetta Coges 3D ASCII che ruota e titolo grande."""
    w = max(40, width)
    h = max(12, height)
    obj_w = max(28, min(46, w - 16))
    obj_h = max(7, min(17, h - 10))
    angle = math.tau * (tick % 48) / 48.0
    key = render_ascii_coges_key(angle, obj_w, obj_h)
    content: list[str] = list(key)
    content.append("")
    title = "MYKEY KILLER"
    title_w = max((len(r) for r in big_title_ascii_rows(title)), default=1)
    if tick < 14:
        frac = (tick + 1) / 14.0
        radius = max(1, int((title_w / 2 + 1) * frac))
        shine = None
    else:
        radius = None
        shine = ((tick - 14) * 5) % (title_w + 16) - 8
    content.extend(big_title_ascii_ansi(title, tick=tick, colors=P_FIRE, shine=shine, reveal=radius))
    content.append(gradient_text("SRIX4K / ST25TB04K  //  COGES MYKEY TOOLKIT", P_BLUE, phase=tick // 2, bold=False))
    content.append(gradient_text("fatto da eli6  //  by eli6", P_MAGENTA, phase=tick // 2, bold=True))
    content.append("")
    if tick >= 14:
        pulse = (tick // 3) % 2 == 0
        left = ">>" if pulse else " >"
        right = "<<" if pulse else "< "
        prompt = f"{left}  PREMI INVIO PER APRIRE  {right}"
        content.append(gradient_text(prompt, P_WHITE if pulse else P_MAGENTA, phase=tick // 2, bold=True))
    else:
        content.append("")
    return _frame_from_content(content, w, h)


def opening_frames(width: int, height: int, count: int | None = None) -> list[list[str]]:
    n = OPENING_FRAME_COUNT if count is None else max(1, int(count))
    return [opening_frame(width, height, i) for i in range(n)]


SPLASH_FRAME_COUNT = OPENING_FRAME_COUNT
SPLASH_DELAY = OPENING_DELAY


def splash_frames(width: int, height: int) -> list[list[str]]:
    """Alias storico dell'animazione di apertura."""
    return opening_frames(width, height)


def _loading_step_index(pct: int) -> int:
    if pct >= 100:
        return len(LOADING_STEPS) - 1
    return min(len(LOADING_STEPS) - 1, int(pct * len(LOADING_STEPS) / 100.0))


def loading_frames(width: int, height: int) -> list[list[str]]:
    """Schermata di caricamento centrata: barra, percentuale, step realistici."""
    w = max(40, width)
    h = max(12, height)
    frames: list[list[str]] = []
    for step in range(LOADING_FRAME_COUNT):
        prog = step / max(1, LOADING_FRAME_COUNT - 1)
        pct = round(prog * 100)
        idx = _loading_step_index(pct)
        bw = max(48, min(w - 8, 72))
        bh = max(10, min(h, 19))
        inner = bw - 4
        content: list[str] = []
        content.append(gradient_text(APP_NAME.upper(), P_FIRE, phase=0, bold=True))
        content.append(gradient_text("SRIX4K / ST25TB04K · COGES MYKEY TOOLKIT", P_BLUE, phase=0, bold=False))
        content.append("")
        bar_w = max(20, min(48, inner - 9))
        filled = round(bar_w * pct / 100.0)
        bar = "█" * filled + "░" * (bar_w - filled)
        content.append(f"{fg(203)}{BOLD}▸ {RESET}{gradient_text(bar, P_FIRE, phase=0)}{RESET} {fg(231)}{BOLD}{pct:3d}%{RESET}")
        content.append("")
        content.append(f"{fg(203)}{BOLD}◈ {RESET}{fg(252)} {LOADING_STEPS[idx]}...{RESET}")
        content.append("")
        for j, name in enumerate(LOADING_STEPS):
            if j < idx:
                content.append(f"{fg(154)}{BOLD}✔ {name}{RESET}")
            elif j == idx:
                content.append(f"{fg(203)}{BOLD}▸ {name}{RESET}")
            else:
                content.append(f"{fg(244)}· {name}{RESET}")
        if bh >= 17:
            content.append("")
            content.append(f"{fg(244)}SPACE per saltare{RESET}")
        lines = frame_box(content, bw, bh, border_colors=P_FIRE, title=f"{APP_NAME.upper()} · CARICAMENTO")
        frames.append(_frame_from_content(lines, w, h))
    return frames


# ------------------------------------------------------------------ launcher art

def launcher_header(tick: int = 0, width: int = 80, compact: bool | None = None) -> list[str]:
    """Header compatto con logo e titolo MyKey Killer."""
    w = max(40, width)
    if compact is None:
        compact = w < 90
    left: list[str] = render_key3d(0.0, 28 if compact else 36, 8 if compact else 10)
    right: list[str] = []
    if not compact:
        right.extend(big_title_ansi(APP_NAME.upper(), tick=tick, colors=P_FIRE, shine=(tick * 6) % 68))
    else:
        right.append(gradient_text(APP_NAME.upper(), P_FIRE, phase=tick))
    right.append(gradient_text(f"SRIX4K / ST25TB04K · COGES MYKEY TOOLKIT · {BRAND}", P_BLUE, phase=tick, bold=False))
    right.append(gradient_text(f"dump · analisi · patch · {APP_SLUG}", P_MAGENTA, phase=tick, bold=False))
    gap = 2
    left_w = max((vis_len(x) for x in left), default=0) + gap
    rows = max(len(left), len(right))
    out: list[str] = []
    for i in range(rows):
        l = left[i] if i < len(left) else " " * (left_w - gap)
        if vis_len(l) < left_w:
            l = l + " " * (left_w - vis_len(l))
        r = right[i] if i < len(right) else ""
        out.append((l + r).rstrip())
    return center_lines(out, w)
