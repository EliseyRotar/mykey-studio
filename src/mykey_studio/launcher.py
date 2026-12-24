"""Avvio unificato mykey-studio: selettore GUI / CLI (TUI) / CLI classica."""
from __future__ import annotations

import sys

from .core import VERSION
from .tui import (
    BAR_BG,
    BOLD,
    C_CYAN,
    C_CYAN2,
    C_DIM,
    C_GREEN,
    C_TEXT,
    RESET,
    SEL_BG,
    PosixKeys,
    Terminal,
    fit,
    make_key_reader,
)

MODES: list[tuple[str, str, str]] = [
    ("gui", "GUI", "Interfaccia grafica CustomTkinter: blocchi, credito, scrittura, backup"),
    ("tui", "CLI", "Terminale interattivo a schermo intero (TUI): tutto con frecce e Invio"),
    ("classic", "CLI classica", "Comandi argparse per script: dump, parse, write, patch-credit, ..."),
    ("selftest", "Self-test", "Verifica algoritmo legacy, vettore Proxmark3 e roundtrip patch"),
    ("quit", "Esci", "Chiude mykey-studio"),
]


def _banner_lines(w: int) -> list[str]:
    inner_w = max(40, min(94, w - 4))
    left_pad = " " * max(0, (w - inner_w) // 2)
    inner = inner_w - 2
    title = f"◆  M Y K E Y   S T U D I O  {VERSION}  ◆"
    sub = "Coges MyKey · SRIX4K / ST25TB04K · ISO/IEC 14443-B"[:inner]
    sub2 = "ACR122U / PN532 · Proxmark3 · libnfc · dump · analisi · patch credito"[:inner]
    tpad = " " * max(0, (inner - len(title)) // 2)
    spad = " " * max(0, (inner - len(sub)) // 2)
    s2pad = " " * max(0, (inner - len(sub2)) // 2)
    lines = [
        f"{C_CYAN}╔{'═' * inner}╗{RESET}",
        f"{C_CYAN}║{RESET}{' ' * inner}{C_CYAN}║{RESET}",
        f"{C_CYAN}║{RESET}{fit(tpad + C_CYAN2 + BOLD + title + RESET, inner)}{C_CYAN}║{RESET}",
        f"{C_CYAN}║{RESET}{fit(spad + C_TEXT + sub + RESET, inner)}{C_CYAN}║{RESET}",
        f"{C_CYAN}║{RESET}{fit(s2pad + C_DIM + sub2 + RESET, inner)}{C_CYAN}║{RESET}",
        f"{C_CYAN}║{RESET}{' ' * inner}{C_CYAN}║{RESET}",
        f"{C_CYAN}╚{'═' * inner}╝{RESET}",
    ]
    return [left_pad + line for line in lines]


def render_launcher(sel: int, width: int, height: int) -> list[str]:
    w = max(40, width)
    out: list[str] = [""] + _banner_lines(w)
    out.append("")
    out.append(fit(f"  {C_DIM}Seleziona la modalità di avvio{RESET}", w))
    out.append("")
    compact = w >= 104
    for i, (_key, label, desc) in enumerate(MODES):
        active = i == sel
        num = i + 1
        if compact:
            left = f"  {'❯' if active else ' '}  {num}  {label:<15} "
            body = f"{left}{desc}"
            if active:
                out.append(SEL_BG + fit(body, min(w, 112)) + RESET)
            else:
                col = C_GREEN if label == "GUI" else (C_CYAN2 if label == "CLI" else C_TEXT)
                line = f"  {' '}  {num}  {col}{BOLD}{label:<15}{RESET} {C_DIM}{desc}{RESET}"
                out.append(fit(line, w))
        else:
            left = f"  {'❯' if active else ' '}  {num}  {label}"
            if active:
                out.append(SEL_BG + fit(left, w) + RESET)
                out.append(SEL_BG + fit(f"         {desc}", w) + RESET)
            else:
                col = C_GREEN if label == "GUI" else (C_CYAN2 if label == "CLI" else C_TEXT)
                out.append(f"  {' '}  {num}  {col}{BOLD}{label}{RESET}")
                out.append(f"         {C_DIM}{desc}{RESET}")
    out.append("")
    out.append(fit(f"  {C_DIM}Scorciatoie:{RESET} 1-5 scelta diretta · G GUI · C CLI · S self-test · Q esci", w))
    while len(out) < max(1, height - 2):
        out.append("")
    bar = f"{BAR_BG}{C_DIM} ↑↓ scegli · Invio conferma · 1-5 scelta rapida · Q esci{RESET}"
    out.append(fit(bar, w))
    out.append(fit(f"{BAR_BG}{C_DIM} mykey-studio {VERSION} · github.com/EliseyRotar/mykey-studio{RESET}", w))
    return [fit(line, w) for line in out[:height]]


def _plain_help() -> int:
    print(f"mykey-studio {VERSION} - SRIX4K/ST25TB04K Coges MyKey toolkit")
    print()
    print("Uso:")
    print("  python mikav5.py                 selettore interattivo GUI / CLI")
    print("  python mikav5.py --gui           interfaccia grafica (CustomTkinter)")
    print("  python mikav5.py --tui           terminale interattivo a schermo intero")
    print("  python mikav5.py <comando> ...   CLI classica (es. selftest, parse, dump, write)")
    print()
    print("Comandi CLI classica: dump, parse, checksum, diff, write, restore, verify, info,")
    print("tearplan, map, encode-credit, decode-mikai, patch-credit, selftest")
    print()
    print("Per l'aiuto di un comando: python mikav5.py <comando> --help")
    return 0


def select_mode(term: object | None = None, keys: object | None = None) -> str:
    """Mostra il selettore di modalità e ritorna la chiave della modalità scelta."""
    owns = term is None or keys is None
    if term is None:
        if not sys.stdin.isatty() or not sys.stdout.isatty():
            return "plain"
        term = Terminal()
    if keys is None:
        keys = make_key_reader()
    sel = 0
    term.enter()
    try:
        while True:
            w, h = term.size()
            lines = render_launcher(sel, w, h)
            term.frame(lines)
            try:
                key = keys.read_key()
            except EOFError:
                return "quit"
            if key == "up":
                sel = (sel - 1) % len(MODES)
            elif key == "down":
                sel = (sel + 1) % len(MODES)
            elif key in ("home",):
                sel = 0
            elif key in ("end",):
                sel = len(MODES) - 1
            elif key == "enter":
                return MODES[sel][0]
            elif key == "esc":
                return "quit"
            elif len(key) == 1:
                k = key.lower()
                if k in ("q",):
                    return "quit"
                if k in ("g",):
                    return "gui"
                if k in ("c",):
                    return "tui"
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
        if owns and isinstance(keys, PosixKeys):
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
    if mode == "classic":
        from .cli import build_parser

        try:
            build_parser().print_help()
        except SystemExit:
            pass
        return 0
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
        if first in ("--classic", "classic"):
            if len(args) > 1:
                from .cli import main as cli_main

                return cli_main(args[1:])
            from .cli import build_parser

            try:
                build_parser().print_help()
            except SystemExit:
                pass
            return 0
        if first in ("--menu", "menu"):
            return dispatch_mode(select_mode())
        from .cli import main as cli_main

        return cli_main(args)
    return dispatch_mode(select_mode())


if __name__ == "__main__":
    raise SystemExit(main())
