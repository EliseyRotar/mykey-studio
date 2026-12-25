"""Avvio MyKey Killer: apertura animata, mini-menu TUI / Self-test / Esci, caricamento."""
from __future__ import annotations

import os
import sys
import time

from . import tui_art as art
from .core import APP_NAME, APP_SLUG, BRAND, VERSION
from .tui import (
    BOLD,
    C_DIM,
    C_RED,
    C_TEXT,
    RESET,
    SEL_BG,
    SEL_BG2,
    PosixKeys,
    Terminal,
    fit,
    make_key_reader,
)

MODES: list[tuple[str, str, str, str]] = [
    ("tui", "TUI", "Terminale completo · dump · analisi · patch", "◉"),
    ("selftest", "Self-test", "Verifica algoritmo, vettore Proxmark3 e patch", "✓"),
    ("quit", "Esci", "Chiude MyKey Killer", "✕"),
]


def _plain_help() -> int:
    print(f"{APP_NAME} {VERSION} · {BRAND} - SRIX4K/ST25TB04K Coges MyKey toolkit")
    print()
    print("Uso:")
    print("  python mikav5.py              avvio con animazione e menu (TUI / Self-test / Esci)")
    print("  python -m mykey_killer        equivalente")
    print()
    print("La GUI non e' piu' nel menu di avvio; le opzioni avanzate restano disponibili.")
    return 0


def _animated_enabled(term: object, force_off: bool = False) -> bool:
    if force_off or not getattr(term, "animated", False):
        return False
    for name in ("MYKEY_KILLER_NO_ANIM", "MYKEY_STUDIO_NO_ANIM"):
        if os.environ.get(name, "").strip().lower() in ("1", "true", "yes", "on"):
            return False
    return True


def _wait_key_delay(keys: object, delay: float) -> str | None:
    poll = getattr(keys, "poll_key", None)
    end = time.monotonic() + max(0.0, delay)
    if poll is None:
        time.sleep(max(0.0, delay))
        return None
    if delay <= 0:
        try:
            return poll(0.0)
        except EOFError:
            return "eof"
    while True:
        remaining = end - time.monotonic()
        if remaining <= 0:
            return None
        try:
            key = poll(min(0.04, remaining))
        except EOFError:
            return "eof"
        if key is not None:
            return key


def _close_owned_keys(keys: object) -> None:
    if isinstance(keys, PosixKeys):
        keys.close()


def play_opening(term: object, keys: object, animate: bool = True, delay: float | None = None) -> bool:
    """Riproduce l'animazione di apertura. Ritorna True se saltata o interrotta."""
    if not animate:
        return False
    wait = art.OPENING_DELAY if delay is None else delay
    w, h = term.size()
    for frame in art.opening_frames(w, h):
        term.frame(frame)
        key = _wait_key_delay(keys, wait)
        if key in (" ", "space", "esc", "q", "eof"):
            return True
    return False


def play_loading(term: object, keys: object, animate: bool = True, delay: float | None = None) -> bool:
    """Riproduce la schermata di caricamento. Ritorna True se saltata."""
    if not animate:
        return False
    wait = art.LOADING_DELAY if delay is None else delay
    w, h = term.size()
    for frame in art.loading_frames(w, h):
        term.frame(frame)
        key = _wait_key_delay(keys, wait)
        if key in (" ", "space", "esc", "eof"):
            return True
    return False


def render_launcher(sel: int, width: int, height: int, tick: int = 0) -> list[str]:
    """Mini-menu centrale con le sole tre voci TUI / Self-test / Esci."""
    w = max(40, width)
    h = max(12, height)
    bw = max(48, min(w - 2, 82))
    content_w = bw - 4
    content: list[str] = []
    title_plain = APP_NAME.upper()
    title_width = max((art.vis_len(r) for r in art.big_title(title_plain)), default=1)
    if title_width <= content_w:
        for line in art.big_title_ansi(title_plain, tick=tick, colors=art.P_FIRE, shine=(tick * 7) % max(1, title_width + 12)):
            content.append(art.center_line(line, content_w))
    else:
        content.append(art.center_line(art.gradient_text(title_plain, art.P_FIRE, phase=tick), content_w))
    content.append(art.center_line(art.gradient_text("SRIX4K / ST25TB04K · COGES MYKEY TOOLKIT", art.P_BLUE, phase=tick, bold=False), content_w))
    content.append("")
    for i, (_key, label, desc, icon) in enumerate(MODES):
        active = i == sel
        num = f"{i + 1:02d}"
        if active:
            bg = SEL_BG2 if (tick // 3) % 2 == 0 else SEL_BG
            line = f"{bg}{BOLD} ❯ {num}  {icon}  {label:<10} {desc}{RESET}"
            content.append(fit(line, content_w))
        else:
            col = C_RED if label == "TUI" else (C_TEXT if label == "Self-test" else C_DIM)
            line = f"   {num}  {icon}  {col}{BOLD}{label:<10}{RESET} {C_DIM}{desc}{RESET}"
            content.append(fit(line, content_w))
        content.append("")
    content.append(art.center_line(art.gradient_text("↑↓ naviga · Invio conferma · T TUI · S Self-test · Q Esci", art.P_MAGENTA, phase=tick, bold=False), content_w))
    content.append(art.center_line(art.gradient_text(f"github.com/EliseyRotar/{APP_SLUG} · {BRAND}", art.P_CYAN, phase=tick, bold=False), content_w))
    bh = min(h, max(12, len(content) + 2))
    box = art.frame_box(content, bw, bh, tick=tick, border_colors=art.P_FIRE, title=f"{APP_NAME.upper()} · {BRAND}")
    left_pad = max(0, (w - bw) // 2)
    top_pad = max(0, (h - len(box)) // 2)
    out = [" " * w] * top_pad
    for line in box:
        out.append(" " * left_pad + line + " " * max(0, w - left_pad - art.vis_len(line)))
    while len(out) < h:
        out.append(" " * w)
    return [art.fit_ansi(line, w) for line in out[:h]]


def _select_mode_loop(term: object, keys: object, animate: bool) -> str:
    sel = 0
    tick = 0
    while True:
        w, h = term.size()
        term.frame(render_launcher(sel, w, h, tick))
        tick += 1
        key: str | None = None
        if animate:
            poll = getattr(keys, "poll_key", None)
            if poll is not None:
                try:
                    key = poll(0.09)
                except EOFError:
                    return "quit"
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
            if k == "q":
                return "quit"
            if k == "t":
                return "tui"
            if k == "s":
                return "selftest"
            if k.isdigit():
                n = int(k)
                if 1 <= n <= len(MODES):
                    return MODES[n - 1][0]


def select_mode(term: object | None = None, keys: object | None = None) -> str:
    """Mostra il mini-menu TUI / Self-test / Esci e ritorna la modalita' scelta."""
    own_keys = keys is None
    if term is None:
        if not sys.stdin.isatty() or not sys.stdout.isatty():
            return "plain"
        term = Terminal()
    if keys is None:
        keys = make_key_reader()
    animate = _animated_enabled(term)
    term.enter()
    try:
        return _select_mode_loop(term, keys, animate)
    except KeyboardInterrupt:
        return "quit"
    finally:
        term.leave()
        if own_keys:
            _close_owned_keys(keys)


def run_interactive(term: object | None = None, keys: object | None = None, force_no_anim: bool = False) -> int:
    """Flusso completo: apertura -> mini-menu -> caricamento (TUI) -> menu TUI."""
    own_keys = keys is None
    if term is None:
        if not sys.stdin.isatty() or not sys.stdout.isatty():
            return _plain_help()
        term = Terminal()
    if keys is None:
        keys = make_key_reader()
    animate = _animated_enabled(term, force_off=force_no_anim)
    term.enter()
    mode = "quit"
    try:
        if animate:
            play_opening(term, keys, animate=True)
        mode = _select_mode_loop(term, keys, animate)
        if mode == "tui" and animate:
            play_loading(term, keys, animate=True)
    except KeyboardInterrupt:
        mode = "quit"
    finally:
        term.leave()
        if own_keys:
            _close_owned_keys(keys)
    return dispatch_mode(mode)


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
    force_no_anim = False
    if args and args[0] == "--no-anim":
        force_no_anim = True
        args = args[1:]
    if not args:
        if not sys.stdin.isatty() or not sys.stdout.isatty():
            return _plain_help()
        return run_interactive(force_no_anim=force_no_anim)
    first = args[0]
    if first in ("--gui", "gui"):
        from .gui import main as gui_main

        return gui_main(args[1:])
    if first in ("--tui", "tui"):
        from .tui import main as tui_main

        extra = (["--no-anim"] if force_no_anim else []) + args[1:]
        return tui_main(extra)
    if first in ("--selftest", "selftest"):
        from .cli import main as cli_main

        return cli_main(["selftest"])
    if first in ("--menu", "menu"):
        return dispatch_mode(select_mode())
    if first in ("-h", "--help", "help"):
        return _plain_help()
    if first in ("--version", "-V"):
        print(f"{APP_NAME} {VERSION} · {BRAND}")
        return 0
    print(f"{APP_NAME}: opzione o comando non riconosciuto: {first}")
    print("Uso: python mikav5.py (avvio animato) · python -m mykey_killer")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
