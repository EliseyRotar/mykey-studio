"""Avvio unificato mykey-studio: selettore animato TUI / GUI / Self-test."""
from __future__ import annotations

import os
import sys

from . import tui_art as art
from .core import BRAND, VERSION
from .tui import (
    BAR_BG,
    BOLD,
    C_CYAN,
    C_CYAN2,
    C_DIM,
    C_RED,
    C_TEXT,
    C_YEL,
    RESET,
    SEL_BG,
    SEL_BG2,
    PosixKeys,
    Terminal,
    fit,
    make_key_reader,
    pulse_color,
)

MODES: list[tuple[str, str, str, str]] = [
    ("tui", "TUI", "Terminale interattivo a schermo intero: splash animata, menu a frecce, wizard", "◉"),
    ("gui", "GUI", "Interfaccia grafica CustomTkinter: blocchi, credito, scrittura, backup", "▦"),
    ("selftest", "Self-test", "Verifica algoritmo legacy, vettore Proxmark3 e roundtrip patch", "✓"),
    ("quit", "Esci", "Chiude mykey-studio", "✕"),
]


def _banner_lines(w: int, tick: int = 0, compact: bool = False) -> list[str]:
    inner_w = max(40, min(96, w - 4))
    left_pad = " " * max(0, (w - inner_w) // 2)
    inner = inner_w - 2
    title = f"◆  M Y K E Y   S T U D I O  {VERSION}  ◆"
    sub = "Coges MyKey · SRIX4K / ST25TB04K · ISO/IEC 14443-B"
    sub2 = f"TUI animata · GUI · dump · analisi · patch credito · {BRAND}"
    top = art.gradient_text("╔" + "═" * inner + "╗", art.P_CYAN, phase=tick)
    bot = art.gradient_text("╚" + "═" * inner + "╝", art.P_CYAN, phase=tick + 2)
    grad_title = art.gradient_text(title, art.P_CYAN, phase=tick)
    grad_sub = art.gradient_text(sub[:inner], art.P_BLUE, phase=tick, bold=False)
    grad_sub2 = art.gradient_text(sub2[:inner], art.P_MAGENTA, phase=tick, bold=False)
    lines = [
        top,
        f"{C_CYAN}║{RESET}{' ' * inner}{C_CYAN}║{RESET}",
        f"{C_CYAN}║{RESET}{fit(art.center_line(grad_title, inner), inner)}{C_CYAN}║{RESET}",
        f"{C_CYAN}║{RESET}{fit(art.center_line(grad_sub, inner), inner)}{C_CYAN}║{RESET}",
        f"{C_CYAN}║{RESET}{fit(art.center_line(grad_sub2, inner), inner)}{C_CYAN}║{RESET}",
        f"{C_CYAN}║{RESET}{' ' * inner}{C_CYAN}║{RESET}",
        bot,
    ]
    return [left_pad + line for line in lines]


def render_launcher(sel: int, width: int, height: int, tick: int = 0) -> list[str]:
    w = max(40, width)
    h = max(12, height)
    compact = w < 92 or h < 30
    out: list[str] = [""]
    out.extend(art.launcher_header(tick, w, compact=compact))
    out.append("")
    out.append(fit(f"  {C_DIM}Seleziona la modalità di avvio{RESET}", w))
    out.append("")
    for i, (_key, label, desc, icon) in enumerate(MODES):
        active = i == sel
        num = i + 1
        if w >= 96:
            left = f"  {'❯' if active else ' '}  {num}  {icon}  {label:<12} "
            body = f"{left}{desc}"
            if active:
                bg = SEL_BG2 if (tick // 3) % 2 == 0 else SEL_BG
                out.append(bg + fit(body, min(w, 112)) + RESET)
            else:
                col = C_RED if label == "TUI" else (C_TEXT if label == "GUI" else (C_YEL if label == "Self-test" else C_DIM))
                line = f"  {' '}  {num}  {icon}  {col}{BOLD}{label:<12}{RESET} {C_DIM}{desc}{RESET}"
                out.append(fit(line, w))
        else:
            left = f"  {'❯' if active else ' '}  {num}  {icon}  {label}"
            if active:
                bg = SEL_BG2 if (tick // 3) % 2 == 0 else SEL_BG
                out.append(bg + fit(left, w) + RESET)
                out.append(bg + fit(f"         {desc}", w) + RESET)
            else:
                col = C_RED if label == "TUI" else (C_TEXT if label == "GUI" else (C_YEL if label == "Self-test" else C_DIM))
                out.append(fit(f"  {' '}  {num}  {icon}  {col}{BOLD}{label}{RESET}", w))
                out.append(fit(f"         {C_DIM}{desc}{RESET}", w))
    out.append("")
    out.append(fit(f"  {C_DIM}Scorciatoie:{RESET} {pulse_color(1, tick)}{BOLD}1-4{RESET} scelta diretta · {C_RED}{BOLD}T{RESET} TUI · {C_TEXT}{BOLD}G{RESET} GUI · {C_YEL}{BOLD}S{RESET} self-test · {C_DIM}Q esci{RESET}", w))
    while len(out) < max(1, h - 2):
        out.append("")
    out = out[:max(1, h - 2)]
    bar1 = f"{BAR_BG}{C_CYAN2}{BOLD} ◉ mykey-studio {VERSION} · {BRAND}{RESET}{BAR_BG}{C_DIM}  ↑↓ scegli · Invio conferma · 1-4 scelta rapida · Q esci{RESET}"
    bar2 = f"{BAR_BG}{C_DIM} github.com/EliseyRotar/mykey-studio · TUI animata con splash, logo e wizard · {BRAND}{RESET}"
    out.append(fit(bar1, w))
    out.append(fit(bar2, w))
    return [fit(line, w) for line in out[:h]]


def _plain_help() -> int:
    print(f"mykey-studio {VERSION} · {BRAND} - SRIX4K/ST25TB04K Coges MyKey toolkit")
    print()
    print("Uso:")
    print("  python mikav5.py                 selettore animato TUI / GUI / Self-test")
    print("  python mikav5.py --tui           TUI interattiva animata (splash + logo + wizard)")
    print("  python mikav5.py --tui --no-anim TUI senza animazioni")
    print("  python mikav5.py --gui           interfaccia grafica (CustomTkinter)")
    print("  python mikav5.py --selftest      self-test algoritmo legacy")
    print("  python mikav5.py --version       versione")
    print()
    print("La vecchia CLI classica è stata rimossa: usa la TUI (--tui) o la GUI (--gui).")
    return 0


def _animated_enabled(term: object) -> bool:
    if not getattr(term, "animated", False):
        return False
    return os.environ.get("MYKEY_STUDIO_NO_ANIM", "").strip().lower() not in ("1", "true", "yes", "on")


def select_mode(term: object | None = None, keys: object | None = None) -> str:
    """Mostra il selettore di modalità animato e ritorna la chiave della modalità scelta."""
    own_keys = keys is None
    if term is None:
        if not sys.stdin.isatty() or not sys.stdout.isatty():
            return "plain"
        term = Terminal()
    if keys is None:
        keys = make_key_reader()
    sel = 0
    tick = 0
    animate = _animated_enabled(term)
    term.enter()
    try:
        while True:
            w, h = term.size()
            term.frame(render_launcher(sel, w, h, tick))
            tick += 1
            key: str | None = None
            if animate:
                poll = getattr(keys, "poll_key", None)
                if poll is not None:
                    key = poll(0.09)
                    if key is None:
                        continue
                else:
                    try:
                        key = keys.read_key()  # type: ignore[attr-defined]
                    except EOFError:
                        return "quit"
            else:
                try:
                    key = keys.read_key()  # type: ignore[attr-defined]
                except EOFError:
                    return "quit"
            if key is None:
                continue
            if key == "up":
                sel = (sel - 1) % len(MODES)
            elif key == "down":
                sel = (sel + 1) % len(MODES)
            elif key == "home":
                sel = 0
            elif key == "end":
                sel = len(MODES) - 1
            elif key == "enter":
                return MODES[sel][0]
            elif key == "esc":
                return "quit"
            elif len(key) == 1:
                k = key.lower()
                if k in ("q",):
                    return "quit"
                if k in ("t",):
                    return "tui"
                if k in ("g",):
                    return "gui"
                if k in ("s",):
                    return "selftest"
                if k.isdigit():
                    n = int(k)
                    if 1 <= n <= len(MODES):
                        return MODES[n - 1][0]
    except KeyboardInterrupt:
        return "quit"
    finally:
        term.leave()
        if own_keys and isinstance(keys, PosixKeys):
            keys.close()


def dispatch_mode(mode: str) -> int:
    if mode in ("quit", "plain"):
        return _plain_help() if mode == "plain" else 0
    if mode == "gui":
        from .gui import main as gui_main

        return gui_main([])
    if mode == "tui":
        from .tui import main as tui_main

        return tui_main([])
    if mode == "selftest":
        from .cli import main as cli_main

        return cli_main(["selftest"])
    return 2


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if args:
        first = args[0]
        if first in ("--gui", "gui"):
            from .gui import main as gui_main

            return gui_main(args[1:])
        if first in ("--tui", "tui"):
            from .tui import main as tui_main

            return tui_main(args[1:])
        if first in ("--selftest", "selftest"):
            from .cli import main as cli_main

            return cli_main(["selftest"])
        if first in ("--menu", "menu"):
            return dispatch_mode(select_mode())
        if first in ("-h", "--help", "help"):
            return _plain_help()
        if first in ("--version", "-V"):
            print(f"mykey-studio {VERSION} · {BRAND}")
            return 0
        print(f"mykey-studio: opzione o comando non riconosciuto: {first}")
        print("La CLI classica è stata rimossa: usa --tui (TUI animata) oppure --gui.")
        print("Uso: python mikav5.py [--tui | --gui | --selftest | --help | --version]")
        return 2
    return dispatch_mode(select_mode())


if __name__ == "__main__":
    raise SystemExit(main())
