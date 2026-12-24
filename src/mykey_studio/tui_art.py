"""Arte ASCII/ANSI, logo e animazioni per la TUI di mykey-studio.

Funzioni pure (nessun I/O, nessun sleep) usate da tui.py e launcher.py.
"""
from __future__ import annotations

import re

from .core import BRAND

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


# palette 256 colori (sicure su Windows Terminal / conhost VT / Linux)
P_CYAN = [52, 88, 124, 160, 196, 203, 196, 160, 124, 88]
P_MAGENTA = [53, 89, 125, 161, 197, 204, 197, 161, 125, 89]
P_BLUE = [52, 88, 124, 160, 196]
P_FIRE = [88, 124, 160, 196, 202, 208, 202, 196, 160, 124]
P_BONE = [250, 252, 253, 254, 255, 254, 253, 252, 250]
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
    " ": ["  ", "  ", "  ", "  ", "  "],
}


def big_title(text: str) -> list[str]:
    """Titolo a blocchi (5 righe), largo al massimo ~70 colonne."""
    rows = ["", "", "", "", ""]
    for ch in text.upper():
        glyph = _GLYPHS.get(ch)
        if glyph is None:
            glyph = ["█", "█", "█", "█", "█"]
        for i in range(5):
            rows[i] += glyph[i] + " "
    return [r.rstrip() for r in rows]


# ------------------------------------------------------------------ chiavetta 3D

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
    """Colora un'arte a blocchi con gradiente, riflesso e faccia laterale 3D."""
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
        line = f"{BOLD if bold else ''}{''.join(buf)}{side}{RESET}"
        out.append(line)
    return out


def render_key(tick: int = 0, compact: bool = False) -> list[str]:
    """Chiavetta 3D animata (rotazione/bob/riflesso)."""
    rows = _KEY_COMPACT if compact else _KEY_FULL
    return _paint_art(rows, tick, P_CYAN, P_WHITE, P_DARK, phase=tick, bold=True)


def render_skull(tick: int = 0, compact: bool = False) -> list[str]:
    """Teschio animato (pulsazione + riflesso)."""
    rows = SKULL_COMPACT if compact else SKULL
    return _paint_art(rows, tick, P_BONE, P_MAGENTA, P_DARK, phase=tick, bold=True)


def render_mini_logo(tick: int = 0, width: int = 10) -> list[str]:
    """Mini logo 4 righe per l'header."""
    pal = P_CYAN if tick % 8 < 4 else P_MAGENTA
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


def big_title_ansi(text: str, tick: int = 0, colors: list[int] | None = None, shine: int | None = None) -> list[str]:
    colors = colors or P_CYAN
    rows = big_title(text)
    out: list[str] = []
    for y, row in enumerate(rows):
        buf: list[str] = []
        for x, ch in enumerate(row):
            if ch == " ":
                buf.append(" ")
                continue
            if shine is not None and abs(x - shine) <= 3:
                col = 231
            elif shine is not None and 3 < abs(x - shine) <= 6:
                col = 203
            else:
                col = colors[(x + y * 2 + tick) % len(colors)]
            buf.append(f"{fg(col)}{BOLD}{ch}{RESET}")
        out.append("".join(buf))
    return out


def glitch(lines: list[str], step: int = 0, rate: int = 19) -> list[str]:
    """Glitch deterministico per la splash (sostituisce pochi blocchi)."""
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
    corner_l = f"{fg(border_colors[(tick) % len(border_colors)])}{BOLD}╔{RESET}"
    corner_r = f"{fg(border_colors[(tick + 1) % len(border_colors)])}{BOLD}╗{RESET}"
    corner_bl = f"{fg(border_colors[(tick + 2) % len(border_colors)])}{BOLD}╚{RESET}"
    corner_br = f"{fg(border_colors[(tick + 3) % len(border_colors)])}{BOLD}╝{RESET}"
    bottom = f"{fg(border_colors[(tick + 1) % len(border_colors)])}{BOLD}{'═' * inner}{RESET}"
    lines: list[str] = [corner_l + "".join(top_chars) + corner_r]
    body_h = h - 2
    side_l = f"{fg(border_colors[(tick + 2) % len(border_colors)])}{BOLD}║{RESET}"
    side_r = f"{fg(border_colors[(tick + 3) % len(border_colors)])}{BOLD}║{RESET}"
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


# ------------------------------------------------------------------ splash frames

_SPLASH_STATUS = [
    "inizializzazione terminale…",
    "caricamento motore MyKey…",
    "preparazione backend…",
    "lettura configurazione…",
    "pronto",
]

SPLASH_FRAME_COUNT = 18
SPLASH_DELAY = 0.095


def splash_frames(width: int, height: int) -> list[list[str]]:
    """Frame della animazione di avvio (lista di schermate, ognuna di 'height' righe)."""
    w = max(40, width)
    h = max(12, height)
    compact = h < 30 or w < 96
    frames: list[list[str]] = []
    for step in range(SPLASH_FRAME_COUNT):
        content: list[str] = []
        if step <= 2:
            art = render_key(step, compact=True)
            content.extend(art)
            content.append("")
            content.append(gradient_text("M Y K E Y   S T U D I O", P_CYAN, phase=step))
            content.append(gradient_text(BRAND, P_WHITE, phase=step))
            content.append(gradient_text("avvio in corso" + "." * (step + 1), P_MAGENTA, phase=step, bold=False))
        elif step <= 8:
            art = render_key(step, compact=compact)
            content.extend(art)
            content.append("")
            if w >= 78:
                content.extend(big_title_ansi("MYKEY STUDIO", tick=step, colors=P_CYAN, shine=(step * 7) % 68))
            else:
                content.append(gradient_text("M Y K E Y   S T U D I O", P_CYAN, phase=step))
            content.append(gradient_text(f"Coges MyKey toolkit · SRIX4K / ST25TB04K · {BRAND}", P_BLUE, phase=step, bold=False))
        elif step <= 11:
            art = render_skull(step, compact=compact)
            if step in (9, 11):
                art = glitch(art, step)
            content.extend(art)
            content.append("")
            content.append(gradient_text("M Y K E Y   S T U D I O", P_MAGENTA, phase=step))
            content.append(gradient_text(f"ISO/IEC 14443-B · dump · analisi · patch · {BRAND}", P_CYAN, phase=step, bold=False))
        else:
            if w >= 96 and not compact:
                content.append("")
                content.extend(big_title_ansi("MYKEY STUDIO", tick=step, colors=P_CYAN, shine=(step * 5) % 70))
                content.append("")
                sub = gradient_text(f"Coges MyKey toolkit · SRIX4K / ST25TB04K · ISO/IEC 14443-B · {BRAND}", P_BLUE, phase=step, bold=False)
                content.append(sub)
            else:
                content.extend(render_key(step, compact=True))
                content.append("")
                content.append(gradient_text("M Y K E Y   S T U D I O", P_CYAN, phase=step))
                content.append(gradient_text(BRAND, P_WHITE, phase=step))
                content.append(gradient_text("SRIX4K / ST25TB04K · ISO/IEC 14443-B", P_BLUE, phase=step, bold=False))
            content.append("")
            pct_idx = min(4, (step - 12))
            pct = [15, 40, 68, 90, 100][pct_idx]
            bar_w = max(20, min(48, w - 30))
            filled = int(bar_w * pct / 100)
            bar = "█" * filled + "░" * (bar_w - filled)
            bar_ansi = gradient_text(bar, P_CYAN, phase=step)
            content.append(f"{fg(203)}{BOLD}▸ {RESET}{bar_ansi} {fg(231)}{BOLD}{pct:3d}%{RESET}")
            msg = _SPLASH_STATUS[min(len(_SPLASH_STATUS) - 1, pct_idx)]
            content.append(gradient_text(msg, P_MAGENTA, phase=step, bold=False))
        # box dimensionato al terminale
        bw = max(44, min(w - 2, 100))
        bh = max(10, min(h - 1, len(content) + 4, 32))
        # taglia righe in eccesso e centra verticalmente il contenuto
        max_inner = bh - 2
        if len(content) > max_inner:
            content = content[:max_inner]
        if len(content) < max_inner:
            pad_top = (max_inner - len(content)) // 2
            content = [""] * pad_top + content + [""] * (max_inner - len(content) - pad_top)
        box = frame_box(content, bw, bh, tick=step, border_colors=P_CYAN, title=f"MYKEY STUDIO · {BRAND}")
        top_pad = max(0, (h - len(box)) // 2)
        left_pad = max(0, (w - bw) // 2)
        screen: list[str] = []
        for _ in range(top_pad):
            screen.append(" " * w)
        for line in box:
            plain_len = vis_len(line)
            pad_r = max(0, w - left_pad - plain_len)
            screen.append(" " * left_pad + line + " " * pad_r)
        while len(screen) < h:
            screen.append(" " * w)
        frames.append(screen[:h])
    return frames


# ------------------------------------------------------------------ launcher art

def launcher_header(tick: int = 0, width: int = 80, compact: bool | None = None) -> list[str]:
    """Logo compatto animato per il selettore di avvio."""
    w = max(40, width)
    if compact is None:
        compact = w < 90
    left: list[str] = render_key(tick, compact=compact)
    right: list[str] = []
    if w >= 78 and not compact:
        right.extend(big_title_ansi("MYKEY STUDIO", tick=tick, colors=P_CYAN, shine=(tick * 6) % 68))
    else:
        right.append(gradient_text("M Y K E Y   S T U D I O", P_CYAN, phase=tick))
    right.append(gradient_text(f"Coges MyKey toolkit · SRIX4K / ST25TB04K · {BRAND}", P_BLUE, phase=tick, bold=False))
    right.append(gradient_text(f"ACR122U / PN532 · Proxmark3 · libnfc · dump · analisi · patch credito · {BRAND}", P_MAGENTA, phase=tick, bold=False))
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
