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
P_BONE = [250, 252, 253, 254, 255, 254, 253, 252, 250]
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

SKULL = [
    "        ▄▄████████▄▄        ",
    "      ▄███▀▀▀▀▀▀▀▀███▄      ",
    "     ███▀  ▄▄▄▄▄▄  ▀███     ",
    "    ██▀   ████████   ▀██    ",
    "   ██▌   ███    ███   ▐██   ",
    "   ██    ██      ██    ██   ",
    "   ██    ██  ▄▄  ██    ██   ",
    "   ██    ██  ▀▀  ██    ██   ",
    "   ██▌   ██      ██   ▐██   ",
    "    ██▄   ▀██████▀   ▄██    ",
    "     ███▄▄  ▀▀▀▀  ▄▄███     ",
    "       ▀███▄▄▄▄▄▄███▀       ",
    "         ███ ██ ███         ",
    "         ▀▀▀ ▀▀ ▀▀▀         ",
]

SKULL_COMPACT = [
    "   ▄▄██████▄▄   ",
    " ▄██▀▀    ▀▀██▄ ",
    " ██▀  ▄▄  ▄▄  ▀█",
    " ██   ██  ██   █",
    " ▀██▄  ▀▀▀▀  ▄██",
    "   ▀██▄▄▄▄▄▄██▀ ",
    "     ██ ██ ██   ",
    "     ▀▀ ▀▀ ▀▀   ",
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


def render_skull(tick: int = 0, compact: bool = False) -> list[str]:
    """Teschio animato (pulsazione + riflesso)."""
    rows = SKULL_COMPACT if compact else SKULL
    return _paint_art(rows, tick, P_BONE, P_MAGENTA, P_DARK, phase=tick, bold=True)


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
    lines = [fit_ansi(line, width) for line in content]
    if len(lines) > height:
        lines = lines[:height]
    if len(lines) < height:
        pad_top = (height - len(lines)) // 2
        lines = [" " * width] * pad_top + lines + [" " * width] * (height - len(lines) - pad_top)
    return [fit_ansi(center_line(line, width), width) if vis_len(line) < width else fit_ansi(line, width) for line in lines[:height]]


# ------------------------------------------------------------------ box animato

def frame_box(
    content: list[str],
    width: int,
    height: int,
    tick: int = 0,
    border_colors: list[int] | None = None,
    title: str = "",
) -> list[str]:
    """Box a doppia cornice con bordo animato; ritorna esattamente 'height' righe <= width."""
    border_colors = border_colors or P_CYAN
    w = max(20, min(width, 120))
    h = max(5, height)
    inner = w - 2
    top = ["═"] * inner
    shine = (tick * 3) % max(1, inner)
    top_chars: list[str] = []
    for i, ch in enumerate(top):
        d = abs(i - shine)
        col = 231 if d <= 2 else (203 if d <= 5 else border_colors[(i + tick) % len(border_colors)])
        top_chars.append(f"{fg(col)}{BOLD}{ch}{RESET}")
    label = f"┤ {title} ├" if title else ""
    if label and vis_len(label) <= inner:
        start = max(2, (inner - vis_len(label)) // 2)
        raw = "═" * inner
        raw = raw[:start] + label + raw[start + vis_len(label):]
        top_chars = []
        for i, ch in enumerate(raw):
            d = abs(i - shine)
            col = 231 if d <= 2 else (203 if d <= 5 else border_colors[(i + tick) % len(border_colors)])
            top_chars.append(f"{fg(col)}{BOLD}{ch}{RESET}")
    corner_l = f"{fg(border_colors[tick % len(border_colors)])}{BOLD}╔{RESET}"
    corner_r = f"{fg(border_colors[(tick + 1) % len(border_colors)])}{BOLD}╗{RESET}"
    corner_bl = f"{fg(border_colors[(tick + 2) % len(border_colors)])}{BOLD}╚{RESET}"
    corner_br = f"{fg(border_colors[(tick + 3) % len(border_colors)])}{BOLD}╝{RESET}"
    bottom = f"{fg(border_colors[(tick + 1) % len(border_colors)])}{BOLD}{'═' * inner}{RESET}"
    lines: list[str] = [corner_l + "".join(top_chars) + corner_r]
    body_h = h - 2
    side_l = f"{fg(border_colors[(tick + 2) % len(border_colors)])}║{RESET}"
    side_r = f"{fg(border_colors[(tick + 3) % len(border_colors)])}║{RESET}"
    for i in range(body_h):
        src = content[i] if i < len(content) else ""
        width_vis = vis_len(src)
        if width_vis > inner:
            src = strip_ansi(src)[:inner]
            width_vis = len(src)
        pad_left = max(0, (inner - width_vis) // 2)
        pad_right = inner - width_vis - pad_left
        lines.append(side_l + " " * pad_left + src + " " * pad_right + side_r)
    lines.append(corner_bl + bottom + corner_br)
    return lines


# ------------------------------------------------------------------ apertura / caricamento

OPENING_FRAME_COUNT = 40
OPENING_DELAY = 0.095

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


def opening_frames(width: int, height: int) -> list[list[str]]:
    """Frame dell'animazione di apertura MyKey Killer (centro -> esterno, chiavetta 3D)."""
    w = max(40, width)
    h = max(12, height)
    compact = w < 96 or h < 30
    key_cols = max(24, min(48, w - 20)) if compact else max(36, min(64, w - 24))
    key_rows = max(6, min(10, h - 13)) if compact else max(9, min(15, h - 11))
    title_text = APP_NAME.upper()
    title_w = max((len(r) for r in big_title(title_text)), default=1)
    frames: list[list[str]] = []
    for step in range(OPENING_FRAME_COUNT):
        content: list[str] = []
        if step < 5:
            radius = max(2, int((title_w / 2 + 2) * ((step + 1) / 5)))
            pulse = "·  ∙  •  ●  ◉  ◎  ◉  ●  •  ∙  ·"
            content.append(gradient_text(pulse, P_FIRE, phase=step, bold=True))
            content.append("")
            content.extend(big_title_ansi(title_text, tick=step, colors=P_FIRE, style="dots", reveal=radius))
            content.append("")
            content.append(gradient_text("MYKEY KILLER // SYSTEM BOOT", P_MAGENTA, phase=step, bold=False))
        else:
            rot_step = step - 5
            if rot_step <= 23:
                angle = (rot_step / 23.0) * math.tau
            else:
                angle = math.sin((rot_step - 23) * 0.35) * 0.16
            content.extend(render_key3d(angle, key_cols, key_rows))
            content.append("")
            if step < 19:
                frac = (step - 4) / 15.0
                radius = max(1, int((title_w / 2 + 2) * frac))
                style = "shade" if step < 13 else "hash"
                content.extend(big_title_ansi(title_text, tick=step, colors=P_FIRE, style=style, reveal=radius, shine=int(frac * title_w)))
            else:
                shine = ((step - 19) * 7) % (title_w + 16) - 8
                style = "hash" if step < 23 else "solid"
                content.extend(big_title_ansi(title_text, tick=step, colors=P_FIRE, shine=shine, style=style))
            content.append("")
            if step >= 11:
                content.append(gradient_text("SRIX4K / ST25TB04K · COGES MYKEY TOOLKIT", P_WHITE, phase=step, bold=False))
            if step >= 18:
                content.append(gradient_text("fatto da eli6  ·  by eli6", P_MAGENTA, phase=step, bold=True))
            if step >= 27 and compact:
                content.append("")
                content.append(gradient_text("● SYSTEM ONLINE", P_CYAN, phase=step, bold=False))
        frames.append(_frame_from_content(content, w, h))
    return frames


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
    """Frame della schermata di caricamento (barra, percentuale, step realistici)."""
    w = max(40, width)
    h = max(12, height)
    frames: list[list[str]] = []
    for step in range(LOADING_FRAME_COUNT):
        prog = step / max(1, LOADING_FRAME_COUNT - 1)
        pct = round(prog * 100)
        idx = _loading_step_index(pct)
        bw = max(44, min(w - 2, 86))
        bh = max(10, min(h, 19))
        inner = bw - 4
        content: list[str] = []
        content.append(gradient_text(APP_NAME.upper(), P_FIRE, phase=step, bold=True))
        content.append(gradient_text("SRIX4K / ST25TB04K · COGES MYKEY TOOLKIT", P_BLUE, phase=step, bold=False))
        content.append("")
        bar_w = max(20, min(54, inner - 9))
        filled = round(bar_w * pct / 100.0)
        bar = "█" * filled + "░" * (bar_w - filled)
        content.append(f"{fg(203)}{BOLD}▸ {RESET}{gradient_text(bar, P_FIRE, phase=step)}{RESET} {fg(231)}{BOLD}{pct:3d}%{RESET}")
        content.append("")
        spin = "◐◓◑◒"[step % 4]
        content.append(f"{fg(203)}{BOLD}{spin} {RESET}{fg(252)} {LOADING_STEPS[idx]}...{RESET}")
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
        lines = frame_box(content, bw, bh, tick=step, border_colors=P_FIRE, title=f"{APP_NAME.upper()} · CARICAMENTO")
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
