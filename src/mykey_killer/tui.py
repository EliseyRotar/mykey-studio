"""TUI interattiva di MyKey Killer (menu a schermo intero, senza digitare comandi).

Avvio:
  python mikav5.py --tui
  python mikav5.py --tui --file dumps/dump.json
  python mikav5.py --tui --check     (verifica rendering senza terminale interattivo)
"""
from __future__ import annotations

import argparse
import contextlib
import datetime as dt
import io
import json
import os
import pathlib
import re
import shutil
import sys
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass

from . import tui_art as art
from .backends import (
    BackendError,
    FileBackend,
    TagBackend,
    get_backend,
    list_readers,
    read_full_dump,
)
from .core import (
    APP_NAME,
    BRAND,
    CREDIT_ENCODINGS,
    SRIX4K_BLOCKS,
    VERSION,
    Dump,
    annotate_block,
    apply_plan_to_dump,
    blocks_from_arg,
    brute_checksum,
    cents_to_eur,
    decode_credit,
    infer_uid,
    load_dump,
    mikai_analyze,
    mikai_plan_credit,
    parse_hex,
    role_for,
    run_selftest,
    save_dump,
)

# ------------------------------------------------------------------ ANSI / stile

CSI = "\x1b["
RESET = CSI + "0m"
BOLD = CSI + "1m"
DIM = CSI + "2m"
CURSOR_BLOCK = CSI + "7m"
CURSOR_OFF = CSI + "27m"
SEL_BG = CSI + "48;5;52m" + CSI + "38;5;231m" + BOLD
BAR_BG = CSI + "48;5;234m"


def fg(n: int) -> str:
    return f"{CSI}38;5;{n}m"


C_CYAN = fg(203)
C_CYAN2 = fg(196)
C_BLUE = fg(160)
C_MAG = fg(210)
C_PINK = fg(204)
C_GREEN = fg(154)
C_YEL = fg(214)
C_ORANGE = fg(208)
C_RED = fg(196)
C_WHITE = fg(231)
C_TEXT = fg(252)
C_DIM = fg(244)
C_VIOLET = fg(88)
C_GOLD = fg(214)
C_MINT = fg(118)
SEL_BG2 = CSI + "48;5;88m" + CSI + "38;5;231m" + BOLD
BAR_BG2 = CSI + "48;5;52m"
C_ACCENT = [52, 88, 124, 160, 196, 203, 231]


def pulse_color(n: int, tick: int = 0) -> str:
    return fg(C_ACCENT[(n + tick) % len(C_ACCENT)])

_ANSI_RE = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")


def strip_ansi(text: str) -> str:
    return _ANSI_RE.sub("", text)


def vis_len(text: str) -> int:
    return len(strip_ansi(text))


def fit(text: str, width: int) -> str:
    """Taglia/padda una stringa ANSI alla larghezza visibile richiesta."""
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


def wrap_text(text: str, width: int) -> list[str]:
    width = max(8, width)
    lines: list[str] = []
    for para in str(text).splitlines() or [""]:
        words = para.split()
        if not words:
            lines.append("")
            continue
        cur = ""
        for word in words:
            if not cur:
                cur = word
            elif len(cur) + 1 + len(word) <= width:
                cur += " " + word
            else:
                lines.append(cur)
                cur = word
        if cur:
            lines.append(cur)
    return lines or [""]


def enable_vt() -> None:
    if os.name != "nt":
        return
    try:
        import ctypes

        kernel32 = ctypes.windll.kernel32
        handle = kernel32.GetStdHandle(-11)
        mode = ctypes.c_uint32()
        if kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
            kernel32.SetConsoleMode(handle, mode.value | 0x0004)
    except Exception:
        pass


def term_size() -> tuple[int, int]:
    sz = shutil.get_terminal_size((110, 32))
    return max(40, sz.columns), max(12, sz.lines)


class Terminal:
    """Terminale con schermo alternativo e frame a larghezza piena."""

    def __init__(self) -> None:
        self.active = False
        self.animated = True

    def enter(self) -> None:
        enable_vt()
        try:
            if hasattr(sys.stdout, "reconfigure"):
                sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
        sys.stdout.write(CSI + "?1049h" + CSI + "?25l" + CSI + "2J" + CSI + "H")
        sys.stdout.flush()
        self.active = True

    def leave(self) -> None:
        if self.active:
            sys.stdout.write(RESET + CSI + "?25h" + CSI + "?1049l")
            sys.stdout.flush()
            self.active = False

    def size(self) -> tuple[int, int]:
        return term_size()

    def frame(self, lines: list[str]) -> None:
        w, h = self.size()
        parts: list[str] = []
        for i in range(h):
            raw = lines[i] if i < len(lines) else ""
            parts.append(f"{CSI}{i + 1};1H" + fit(raw, w) + RESET)
        sys.stdout.write("".join(parts) + CSI + "0J")
        sys.stdout.flush()


class FakeTerminal:
    """Terminale finto per test: memorizza i frame senza output."""

    def __init__(self, width: int = 116, height: int = 34) -> None:
        self.width = width
        self.height = height
        self.frames: list[str] = []
        self.active = False
        self.animated = False

    def enter(self) -> None:
        self.active = True

    def leave(self) -> None:
        self.active = False

    def size(self) -> tuple[int, int]:
        return self.width, self.height

    def frame(self, lines: list[str]) -> None:
        self.frames.append("\n".join(strip_ansi(line) for line in lines))

    @property
    def last(self) -> str:
        return self.frames[-1] if self.frames else ""


class ScriptedKeys:
    def __init__(self, keys: list[str]) -> None:
        self.keys = list(keys)

    def read_key(self) -> str:
        if not self.keys:
            raise EOFError("script di tasti esaurito")
        return self.keys.pop(0)

    def poll_key(self, timeout: float = 0.1) -> str | None:
        if not self.keys:
            return None
        return self.keys.pop(0)


_WIN_EXT_KEYS = {
    "H": "up",
    "P": "down",
    "K": "left",
    "M": "right",
    "I": "pgup",
    "Q": "pgdn",
    "G": "home",
    "O": "end",
    "S": "delete",
}


class WindowsKeys:
    def _decode(self, ch: str) -> str:
        import msvcrt

        while True:
            if ch in ("\x00", "\xe0"):
                code = msvcrt.getwch()
                return _WIN_EXT_KEYS.get(code, "unknown")
            if ch == "\r":
                return "enter"
            if ch == "\x1b":
                return "esc"
            if ch == "\x08":
                return "backspace"
            if ch == "\t":
                return "tab"
            if ch == "\x03":
                raise KeyboardInterrupt
            if ch == "\x00":
                ch = msvcrt.getwch()
                continue
            return ch

    def read_key(self) -> str:
        import msvcrt

        return self._decode(msvcrt.getwch())

    def poll_key(self, timeout: float = 0.1) -> str | None:
        import msvcrt

        end = time.monotonic() + max(0.0, timeout)
        while True:
            if msvcrt.kbhit():
                return self._decode(msvcrt.getwch())
            if time.monotonic() >= end:
                return None
            time.sleep(0.015)


class PosixKeys:
    def __init__(self) -> None:
        import termios
        import tty

        self._fd = sys.stdin.fileno()
        self._old = termios.tcgetattr(self._fd)
        tty.setraw(self._fd)

    def close(self) -> None:
        import termios

        termios.tcsetattr(self._fd, termios.TCSADRAIN, self._old)

    def __del__(self) -> None:
        try:
            self.close()
        except Exception:
            pass

    def _seq(self) -> str:
        import select

        out = ""
        while select.select([self._fd], [], [], 0.03)[0]:
            chunk = os.read(self._fd, 1)
            if not chunk:
                break
            out += chunk.decode("latin-1", errors="replace")
            if len(out) >= 8:
                break
        return out

    def read_key(self) -> str:
        ch = os.read(self._fd, 1)
        if not ch:
            raise EOFError
        if ch == b"\x1b":
            rest = self._seq()
            if not rest:
                return "esc"
            seq = rest
            mapping = {
                "[A": "up", "[B": "down", "[C": "right", "[D": "left",
                "[H": "home", "[F": "end", "OH": "home", "OF": "end",
                "[5~": "pgup", "[6~": "pgdn", "[3~": "delete", "[1~": "home", "[4~": "end",
            }
            return mapping.get(seq, "unknown")
        if ch in (b"\r", b"\n"):
            return "enter"
        if ch == b"\x08" or ch == b"\x7f":
            return "backspace"
        if ch == b"\t":
            return "tab"
        if ch == b"\x03":
            raise KeyboardInterrupt
        try:
            return ch.decode("utf-8")
        except UnicodeDecodeError:
            return ""

    def poll_key(self, timeout: float = 0.1) -> str | None:
        import select

        if select.select([self._fd], [], [], max(0.0, timeout))[0]:
            return self.read_key()
        return None


def make_key_reader() -> object:
    return WindowsKeys() if os.name == "nt" else PosixKeys()


# ------------------------------------------------------------------ helper input


def parse_eur_text(text: str) -> int:
    s = text.strip().replace("€", "").replace("EUR", "").replace("eur", "").replace(",", ".").strip()
    if not s:
        raise ValueError("credito vuoto")
    try:
        value = float(s)
    except ValueError:
        raise ValueError(f"credito non valido: {text!r}") from None
    if value < 0:
        raise ValueError("il credito non può essere negativo")
    return round(value * 100)


def parse_date_text(text: str) -> dt.date:
    s = text.strip()
    for fmt in ("%d/%m/%Y", "%d/%m/%y", "%Y-%m-%d", "%d-%m-%Y", "%d.%m.%Y"):
        try:
            return dt.datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    raise ValueError(f"data non valida: {text!r} (usa GG/MM/AAAA)")


def parse_int_text(text: str, what: str = "valore") -> int:
    s = text.strip()
    if not s:
        raise ValueError(f"{what} vuoto")
    try:
        return int(s, 0)
    except ValueError:
        raise ValueError(f"{what} non valido: {text!r}") from None


def _ts() -> str:
    return dt.datetime.now().strftime("%Y%m%d_%H%M%S")


# ------------------------------------------------------------------ menu

@dataclass
class MenuItem:
    key: str
    label: str
    desc: str
    action: Callable[[], None]
    hotkey: str = ""
    icon: str = "•"


class TuiApp:
    def __init__(self, term: object, keys: object, root: pathlib.Path | None = None, animate: bool | None = None) -> None:
        self.term = term
        self.keys = keys
        self.root = pathlib.Path(root or os.getcwd())
        self.dump_dir = self.root / "dumps"
        self.backend: TagBackend | None = None
        self.backend_kind: str | None = None
        self.backend_detail: str = ""
        self.uid: str = ""
        self.dump: Dump | None = None
        self.dump_source: str = ""
        self.analysis: dict | None = None
        self.plan: dict | None = None
        self.logs: list[str] = []
        self.toast: tuple[str, str] | None = None
        self.sel = 0
        self.running = True
        self._progress_note = ""
        self.tick = 0
        if animate is None:
            disabled = any(
                os.environ.get(name, "").strip().lower() in ("1", "true", "yes", "on")
                for name in ("MYKEY_KILLER_NO_ANIM", "MYKEY_STUDIO_NO_ANIM")
            )
            animate = bool(getattr(term, "animated", False)) and not disabled
        self.animate = bool(animate)
        self.menu = self._build_menu()
        self.flat: list[MenuItem] = [it for _sec, items in self.menu for it in items]

    # ---- menu definition ----
    def _build_menu(self) -> list[tuple[str, list[MenuItem]]]:
        return [
            ("LETTURA", [
                MenuItem("wizard", "Avvio guidato (wizard)", "Wizard per chi inizia: connette il backend, legge il tag, esegue l'analisi e propone i passi successivi.", self.action_wizard, "Z", "★"),
                MenuItem("read_all", "Leggi tag (tutto)", "Legge i 128 blocchi dal tag con il backend connesso, salva automaticamente il dump in dumps/ e mostra l'analisi.", self.action_read_full, "L", "◉"),
                MenuItem("read_custom", "Leggi intervallo", "Scegli quali blocchi leggere dal tag (es. 0-63 o 0-31) e salva il dump.", self.action_read_custom, "R", "◎"),
                MenuItem("load", "Carica dump da file", "Apre un dump JSON/BIN salvato (dumps/ o altra cartella) e calcola l'analisi legacy.", self.action_load, "F", "▤"),
                MenuItem("save", "Salva dump corrente", "Salva il dump caricato/letto in JSON + BIN nel percorso che scegli.", self.action_save, "S", "▼"),
            ]),
            ("ANALISI", [
                MenuItem("analysis", "Analisi legacy MyKey", "Decodifica completa: UID, Key ID, OTP, vendor, session key, credito, storico, Lock ID, verdetto.", self.action_analysis, "A", "◈"),
                MenuItem("map", "Mappa blocchi", "Tabella dei blocchi con ruolo, confidenza e note (con annotazioni se un dump è caricato).", self.action_map, "M", "▦"),
                MenuItem("checksum", "Checksum & verifica", "Bruteforce checksum sul dump corrente (algoritmi e posizioni candidate).", self.action_checksum, "K", "∑"),
                MenuItem("diff", "Diff due dump", "Confronta due dump blocco per blocco (utile pre/post inserimento in macchinetta).", self.action_diff, "D", "⇄"),
                MenuItem("encode", "Codifica credito", "Calcola i 4 byte di un credito nei vari encoding supportati e ne mostra la decodifica.", self.action_encode_credit, "E", "✎"),
            ]),
            ("SCRITTURA", [
                MenuItem("patch_preview", "Patch credito (anteprima)", "Calcola la patch legacy (0x21/0x25, 0x23/0x27, storico, puntatore) e mostra i blocchi da scrivere.", self.action_patch_preview, "P", "✦"),
                MenuItem("patch_apply", "Applica patch al tag", "Scrive sul tag i blocchi del piano già calcolato (backup, readback, dump post).", self.action_patch_apply, "W", "➤"),
                MenuItem("patch_offline", "Salva patch offline", "Applica il piano a una copia del dump e salva JSON+BIN senza toccare il tag.", self.action_patch_offline, "O", "▣"),
                MenuItem("write_block", "Scrivi blocco singolo", "Legge il blocco, salva backup, scrive 4 byte hex, verifica readback e salva il post-dump.", self.action_write_block, "B", "✚"),
                MenuItem("verify", "Verifica tag vs dump", "Confronta i blocchi del tag con un dump di riferimento e mostra le differenze.", self.action_verify, "V", "✓"),
                MenuItem("restore", "Ripristina dump", "Riscrive sul tag i blocchi diversi da un dump (pre-backup e verifica readback).", self.action_restore, "T", "↺"),
                MenuItem("tearplan", "Tear plan (simulazione)", "Genera il piano di tearing manuale del contatore con criterio di successo/fallimento.", self.action_tearplan, "J", "⚡"),
            ]),
            ("BACKEND", [
                MenuItem("connect", "Connetti / cambia", "PC/SC (ACR122U), libnfc (srix-dump/srix-restore), Proxmark3 (hf 14b), file di dump.", self.action_connect, "C", "◉"),
                MenuItem("info", "Info lettore / tag", "Mostra info backend (firmware, trasporto, ATR, UID).", self.action_info, "I", "ⓘ"),
                MenuItem("disconnect", "Disconnetti", "Chiude la connessione al backend corrente.", self.action_disconnect, "N", "⏻"),
            ]),
            ("SISTEMA", [
                MenuItem("backups", "Backup in dumps/", "Elenca i dump/backup presenti in dumps/ con dimensione e data.", self.action_list_backups, "U", "▤"),
                MenuItem("selftest", "Self-test legacy", "Esegue le verifiche sul vettore Proxmark3 e sul roundtrip patch credito.", self.action_selftest, "?", "✓"),
                MenuItem("log", "Log completo", "Mostra tutte le righe di log della sessione.", self.action_show_log, "G", "≡"),
                MenuItem("guide", "Guida rapida", "Scorciatoie, flusso consigliato e note di sicurezza.", self.action_guide, "H", "?"),
                MenuItem("exit", "Esci", "Chiude MyKey Killer.", self.action_exit, "Q", "✕"),
            ]),
        ]

    # ---- logging / notifiche ----
    def log(self, msg: str) -> None:
        ts = dt.datetime.now().strftime("%H:%M:%S")
        self.logs.append(f"{ts} {msg}")
        if len(self.logs) > 500:
            self.logs = self.logs[-500:]

    def notify(self, msg: str, level: str = "info") -> None:
        self.toast = (level, msg)
        self.log(msg)

    def progress_note(self, msg: str) -> None:
        self._progress_note = msg

    def _alert(self, title: str, message: str | list[str], level: str = "info") -> None:
        lines = message.splitlines() if isinstance(message, str) else list(message)
        self._report(title, lines, level)

    # ---- frame helpers ----
    def _bar(self, title: str, right: str = "", color: str = C_CYAN) -> str:
        w, _ = self.term.size()
        icon = art.gradient_text("◆", art.P_CYAN, phase=self.tick, bold=True)
        left = f" {icon} {color}{BOLD}{title}{RESET}"
        r = f"{right} "
        pad = max(1, w - vis_len(left) - vis_len(r))
        return f"{BAR_BG}{left}{' ' * pad}{C_DIM}{r}{RESET}"

    def _bar_hint(self, hint: str) -> str:
        w, _ = self.term.size()
        return f"{BAR_BG}{C_DIM} {fit(hint, w - 2)}{RESET}"

    @staticmethod
    def _box(title: str, lines: list[str], width: int, height: int, color: str = C_CYAN) -> list[str]:
        height = max(3, height)
        width = max(8, width)
        inner = width - 2
        t = f"─ ◆ {title} "
        top = color + BOLD + "╭" + RESET + color + t + "─" * max(0, inner - vis_len(t)) + "╮" + RESET
        out = [top]
        for i in range(height - 2):
            content = lines[i] if i < len(lines) else ""
            out.append(color + "│" + RESET + " " + fit(content, width - 4) + " " + color + "│" + RESET)
        out.append(color + "╰" + "─" * inner + "╯" + RESET)
        return out

    @staticmethod
    def _border_line(w: int, tick: int, corners: tuple[str, str], glyph: str = "═", dots: str = "") -> str:
        inner = max(1, w - 2)
        pos = (tick * 3) % inner
        chars: list[str] = []
        for i in range(inner):
            d = abs(i - pos)
            if d <= 2:
                col = 231
            elif d <= 5:
                col = 159
            else:
                col = C_ACCENT[(i // 4 + tick // 2) % len(C_ACCENT)]
            chars.append(f"{fg(col)}{BOLD}{glyph}{RESET}")
        body = "".join(chars)
        if dots:
            start = max(2, (inner - vis_len(dots)) // 2)
            raw = glyph * inner
            raw = raw[:start] + dots + raw[start + vis_len(dots):]
            body = "".join(
                f"{fg(231 if abs(i - pos) <= 2 else C_ACCENT[(i // 4 + tick // 2) % len(C_ACCENT)])}{BOLD}{ch}{RESET}"
                for i, ch in enumerate(raw)
            )
        return f"{fg(196)}{BOLD}{corners[0]}{RESET}{body}{fg(203)}{BOLD}{corners[1]}{RESET}"

    def _header(self, w: int, tick: int = 0) -> list[str]:
        top = self._border_line(w, tick, ("╔", "╗"), "═", dots=f" ◢ {APP_NAME.upper()} ◣ · {BRAND} ")
        brand = f"◆ {APP_NAME.upper()} {VERSION}"
        grad = art.gradient_text(brand, art.P_FIRE, phase=tick)
        spin = "◐◓◑◒"[tick % 4]
        right_txt = f"{spin} SRIX4K · ST25TB04K · ISO/IEC 14443-B"
        pad1 = max(1, w - 2 - vis_len(grad) - vis_len(right_txt) - 2)
        row1 = f" {grad}{' ' * pad1}{C_DIM}{right_txt}{RESET} "
        if w < 96:
            sub = " ◈ COGES MyKey · ACR122U · PN532 · Proxmark3 · libnfc · dump/analisi/patch"
            if vis_len(sub) > w - 4:
                sub = " ◈ COGES MyKey · ACR122U · PN532 · Proxmark3 · dump/analisi/patch"
        else:
            sub = " ◈ COGES MyKey toolkit · ACR122U / PN532 · Proxmark3 · libnfc · dump / analisi / patch credito"
        row2 = f"{C_TEXT}{sub}{RESET}"
        bottom = self._border_line(w, tick + 2, ("╚", "╝"), "═", dots=" ◈ ◈ ◈ ")
        return [
            top,
            f"{fg(203)}║{RESET}{fit(row1, w - 2)}{fg(203)}║{RESET}",
            f"{fg(203)}║{RESET}{fit(row2, w - 2)}{fg(203)}║{RESET}",
            bottom,
        ]

    def _footer(self, w: int, tick: int = 0) -> list[str]:
        sep = self._border_line(w, tick + 1, ("╠", "╣"), "═")
        if self.toast is not None:
            level, msg = self.toast
            color = {"error": C_RED, "warn": C_YEL, "ok": C_GREEN}.get(level, C_CYAN2)
            icon = {"error": "✖", "warn": "▲", "ok": "✔"}.get(level, "◆")
            beat = BOLD if (tick // 2) % 2 == 0 else ""
            line = f" {color}{beat}{icon} {msg}{RESET}"
        else:
            if w < 96:
                hints = [("↑↓", "naviga"), ("Invio", "esegui"), ("Z", "wizard"), ("?", "guida"), ("Q", "esci")]
            else:
                hints = [
                    ("↑↓", "naviga"), ("Invio", "esegui"), ("Z", "wizard"), ("L", "leggi"),
                    ("C", "connetti"), ("A", "analisi"), ("P", "patch"), ("G", "log"),
                    ("H", "guida"), ("Q", "esci"),
                ]
            sep_dot = f"{C_DIM}·{RESET}"
            line = " " + f" {sep_dot} ".join(
                f"{pulse_color(i, tick)}{BOLD}{k}{RESET} {C_TEXT}{v}{RESET}" for i, (k, v) in enumerate(hints)
            )
        return [sep, fit(line, w)]

    def _next_step(self) -> str:
        if self.dump is not None:
            an = self.analysis
            if an and an.get("available"):
                if an.get("lockid_active"):
                    return "Lock ID attivo: no patch"
                if self.plan:
                    return "patch (W) o offline (O)"
                if an.get("credit_ok"):
                    return "patch (P) o salva (S)"
            return "analisi (A) o salva (S)"
        if self.backend is not None:
            return "leggi il tag (L)"
        return "connetti (C) o dump (F)"

    def _status_lines(self, tick: int = 0) -> list[str]:
        spin = "◐◓◑◒"[tick % 4]
        if self.backend is not None:
            backend = (
                f"{C_GREEN}{BOLD}● ONLINE{RESET} {C_DIM}·{RESET} "
                f"{C_CYAN2}{BOLD}{self.backend_kind or self.backend.name}{RESET}"
                f"{(' · ' + self.backend_detail) if self.backend_detail else ''} {C_DIM}{spin}{RESET}"
            )
        else:
            backend = f"{C_RED}○ OFFLINE{RESET} {C_DIM}· non connesso{RESET}"
        uid = self.uid or (self.dump.uid if self.dump else "—")
        credit = "—"
        lockid = "—"
        an = self.analysis
        if an and an.get("available"):
            if an.get("credit_ok"):
                credit = f"{C_GREEN}{BOLD}{an['credit_eur']}{RESET} {C_DIM}({an['credit_cents']} cent){RESET}"
            else:
                credit = f"{C_RED}non decodificabile{RESET}"
            if an.get("lockid_active"):
                blink = (tick // 2) % 2 == 0
                lockid = f"{C_RED}{BOLD}{'▲ LOCK ID ATTIVO ▲' if blink else '  Lock ID attivo  '}{RESET}"
            else:
                lockid = f"{C_GREEN}✔ non attivo{RESET}" if an.get("lockid_marker") is not None else "n.d."
        elif self.dump is not None:
            credit = "n.d. (legacy non disponibile)"
        dump_txt = "—"
        if self.dump is not None:
            src = pathlib.Path(self.dump_source).name if self.dump_source else "in memoria"
            filled = round(10 * min(1.0, len(self.dump.blocks) / SRIX4K_BLOCKS))
            bar = f"{C_GREEN}{'█' * filled}{C_DIM}{'░' * (10 - filled)}{RESET}"
            dump_txt = f"{bar} {len(self.dump.blocks)} blocchi {C_DIM}·{RESET} {src}"
        patch_txt = "—"
        if self.plan:
            patch_txt = f"{C_MAG}{BOLD}pronta{RESET}: {self.plan['old_credit_eur']} → {self.plan['new_credit_eur']} {C_DIM}(slot {self.plan['slot']}){RESET}"
        lines = [
            f"{C_DIM}▸ Backend{RESET} : {backend}",
            f"{C_DIM}▸ UID    {RESET} : {C_YEL}{BOLD}{uid}{RESET}",
            f"{C_DIM}▸ Dump   {RESET} : {dump_txt}",
            f"{C_DIM}▸ Credito{RESET} : {credit}",
            f"{C_DIM}▸ Lock ID{RESET} : {lockid}",
        ]
        if self.plan:
            lines[3] = f"{C_DIM}▸ Credito{RESET} : {credit}  {C_DIM}·{RESET} {patch_txt}"
        lines.append(f"{C_CYAN2}{BOLD}➤ Prossimo{RESET}: {C_TEXT}{self._next_step()}{RESET}")
        return lines

    def _menu_visual(self, inner: int, rows: int, tick: int = 0) -> list[str]:
        entries: list[tuple[str, str | MenuItem, int | None]] = []
        for sec, items in self.menu:
            entries.append(("sec", sec, None))
            for it in items:
                entries.append(("item", it, self.flat.index(it)))
        sel_line = 0
        for i, (kind, _data, idx) in enumerate(entries):
            if kind == "item" and idx == self.sel:
                sel_line = i
                break
        start = 0
        if len(entries) > rows:
            start = max(0, min(sel_line - rows // 2, len(entries) - rows))
        rendered: list[str] = []
        for kind, data, idx in entries[start:start + rows]:
            if kind == "sec":
                sec_txt = f"▸ {str(data).upper()}"
                line = f"{pulse_color(2, tick)}{BOLD}{sec_txt}{RESET}"
                dash = f"{C_DIM}{'─' * max(1, inner - vis_len(sec_txt) - 2)}{RESET}"
                rendered.append(fit(f" {line} {dash}", inner))
                continue
            it = data
            assert isinstance(it, MenuItem)
            hot = f"[{it.hotkey}]" if it.hotkey else ""
            icon = it.icon or "•"
            if idx == self.sel:
                arrow = "▶" if (tick // 2) % 3 else "▷"
                plain = f" {arrow} {icon} {it.label}"
                gap = max(1, inner - len(plain) - len(hot))
                bg = SEL_BG2 if (tick // 3) % 2 == 0 else SEL_BG
                rendered.append(bg + fit(f"{plain}{' ' * gap}{hot}", inner) + RESET)
            else:
                plain = f"   {icon} {it.label}"
                gap = max(1, inner - len(plain) - len(hot))
                rendered.append(fit(f"{C_TEXT}{plain}{RESET}{' ' * gap}{C_DIM}{hot}{RESET}", inner))
        while len(rendered) < rows:
            rendered.append("")
        return rendered

    def _log_tail(self, count: int, inner: int) -> list[str]:
        if count <= 0:
            return []
        logs = self.logs[-count:]
        out: list[str] = []
        for line in logs:
            low = line.lower()
            if "errore" in low or "failed" in low or "fallito" in low:
                col = C_RED
            elif "avviato" in low or "connesso" in low or "salvato" in low:
                col = C_GREEN
            else:
                col = C_DIM
            out.append(f"{col}{line}{RESET}")
        while len(out) < count:
            out.insert(0, "")
        return [fit(x, inner) for x in out]

    def render(self, tick: int | None = None) -> list[str]:
        tick = self.tick if tick is None else int(tick)
        w, h = self.term.size()
        if w < 80 or h < 24:
            return ["Terminale troppo piccolo: servono almeno 80x24 caratteri."]
        header = self._header(w, tick)
        footer = self._footer(w, tick)
        body_h = h - len(header) - len(footer)
        left_w = max(38, min(56, int(w * 0.42)))
        right_w = w - left_w - 2
        if right_w < 34:
            left_w = w - 36
            right_w = w - left_w - 2

        item = self.flat[self.sel]
        left_content = self._menu_visual(left_w - 4, body_h - 2, tick)
        sec_name = next((sec for sec, sec_items in self.menu if item in sec_items), "")
        menu_title = f"MENU  {self.sel + 1}/{len(self.flat)} · {sec_name}"
        left_box = self._box(menu_title, left_content, left_w, body_h, C_RED)

        status_lines = self._status_lines(tick)
        status_h = min(body_h - 8, max(5, len(status_lines) + 2))
        status_h = max(5, status_h)
        log_h = 7 if body_h >= 24 else 5
        preview_h = body_h - status_h - log_h
        if preview_h < 4:
            log_h = 5
            preview_h = max(3, body_h - status_h - log_h)
        right_w = max(34, right_w)

        status_box = self._box("STATO", status_lines, right_w, status_h, C_BLUE)

        inner = right_w - 4
        preview: list[str] = []
        preview.append(fit(f"{pulse_color(2, tick)}{BOLD}▸ {item.icon} {item.label}{RESET}", inner))
        preview.append(f"{C_DIM}{'─' * max(1, inner)}{RESET}")
        for line in wrap_text(item.desc, inner):
            preview.append(f"{C_TEXT}{line}{RESET}")
        if preview_h >= 8:
            preview.append("")
        if self.analysis and self.analysis.get("available"):
            an = self.analysis
            preview.append(f"{C_DIM}Anteprima analisi {C_DIM}{'◐◓◑◒'[tick % 4]}{RESET}")
            verdict = an.get("verdict", "")
            vcol = C_RED if an.get("lockid_active") else (C_GREEN if an.get("credit_ok") else C_YEL)
            for line in wrap_text(verdict, inner):
                preview.append(f"{vcol}{line}{RESET}")
            if an.get("credit_ok"):
                preview.append(f"Credito: {C_GREEN}{an['credit_eur']}{RESET}  ·  slot tx {an.get('tx_pointer')}")
            preview.append(f"Vendor {an['vendor']}  ·  OTP {an['otp']}")
            preview.append(f"Session key {C_CYAN2}{an['session_key']}{RESET}")
            if an.get("block_checks"):
                bc = an["block_checks"]
                preview.append(f"Checksum blocchi: {bc['ok']}/{bc['total']}")
        elif self.dump is not None:
            preview.append(f"{C_DIM}Dump caricato: {len(self.dump.blocks)} blocchi, UID {self.dump.uid}{RESET}")
            preview.append(f"{C_DIM}Premi A per l'analisi legacy completa.{RESET}")
        else:
            preview.append(f"{C_YEL}Nessun dump caricato.{RESET}")
            preview.append(f"{C_DIM}Premi C per connettere un backend, F per caricare un file o Z per l'avvio guidato.{RESET}")
        preview_box = self._box("ANTEPRIMA", preview, right_w, preview_h, C_MAG)

        log_content = self._log_tail(log_h - 2, right_w - 4)
        log_box = self._box("LOG", log_content, right_w, log_h, C_DIM)

        body: list[str] = []
        for i in range(body_h):
            left_line = left_box[i] if i < len(left_box) else " " * left_w
            if i < len(status_box):
                right_line = status_box[i]
            elif i < len(status_box) + len(preview_box):
                right_line = preview_box[i - len(status_box)]
            else:
                j = i - len(status_box) - len(preview_box)
                right_line = log_box[j] if j < len(log_box) else " " * right_w
            body.append(left_line + "  " + right_line)
        return (header + body + footer)[:h]

    def _draw_main(self) -> None:
        self.term.frame(self.render(self.tick))

    # ---- input helper ----
    def _read_key(self) -> str:
        return self.keys.read_key()

    def _dialog_key(self, out: list[str], h: int, bar_factory: Callable[[], str]) -> str:
        """Legge un tasto; se le animazioni sono attive ridisegna la barra mentre attende."""
        if not self.animate:
            return self._read_key()
        while True:
            key = self._poll_key(0.09)
            if key is not None:
                return key
            self.tick += 1
            if out:
                out[0] = bar_factory()
            self.term.frame(out[:h])

    # ---- dialoghi ----
    def _report(self, title: str, lines: list[str], level: str = "info") -> None:
        lines = [str(x) for x in (lines or ["(vuoto)"])]
        color = {"error": C_RED, "ok": C_GREEN, "warn": C_YEL}.get(level, C_CYAN)
        top = 0
        while True:
            w, h = self.term.size()
            body = max(1, h - 3)
            max_top = max(0, len(lines) - body)
            top = max(0, min(top, max_top))
            out = [self._bar(title, f"MyKey Killer {VERSION} · {BRAND}", color)]
            for i in range(body):
                idx = top + i
                if idx < len(lines):
                    out.append(" " + fit(lines[idx], max(1, w - 2)))
                else:
                    out.append("")
            info = (
                f" ↑↓ PgUp PgDn Home End scorri · righe {top + 1}-{min(len(lines), top + body)}/{len(lines)}"
                " · Invio/Esc torna"
            )
            out.append(self._bar_hint(info))
            out.extend([""] * max(0, h - len(out)))
            self.term.frame(out[:h])
            key = self._dialog_key(out, h, lambda: self._bar(title, f"MyKey Killer {VERSION} · {BRAND}", color))
            if key in ("esc", "enter", "q", "left"):
                return
            if key == "up":
                top -= 1
            elif key == "down":
                top += 1
            elif key == "pgup":
                top -= body
            elif key == "pgdn":
                top += body
            elif key == "home":
                top = 0
            elif key == "end":
                top = max_top

    def _choice(self, title: str, options: list, desc: str = "", start: int = 0) -> int | None:
        labels: list[str] = []
        details: list[str] = []
        for opt in options:
            if isinstance(opt, tuple):
                labels.append(str(opt[0]))
                details.append(str(opt[1]) if len(opt) > 1 else "")
            else:
                labels.append(str(opt))
                details.append("")
        if not labels:
            return None
        sel = max(0, min(start, len(labels) - 1))
        top = 0
        while True:
            w, h = self.term.size()
            out = [self._bar(title, f"MyKey Killer {VERSION} · {BRAND}")]
            if desc:
                for line in wrap_text(desc, max(20, w - 4)):
                    out.append(f"  {C_DIM}{line}{RESET}")
                out.append("")
            body_h = max(1, h - len(out) - 1)
            has_details = any(details)
            detail_lines: list[str] = []
            if has_details:
                detail_lines = wrap_text(details[sel], max(20, w - 6))
                detail_reserve = min(len(detail_lines) + 1, max(1, body_h // 2))
            else:
                detail_reserve = 0
            list_h = max(1, body_h - detail_reserve)
            if len(labels) > list_h:
                if sel < top:
                    top = sel
                elif sel >= top + list_h:
                    top = sel - list_h + 1
                top = max(0, min(top, len(labels) - list_h))
            else:
                top = 0
            for i in range(list_h):
                idx = top + i
                if idx < len(labels):
                    if idx == sel:
                        out.append(SEL_BG + fit(f" ❯ {labels[idx]}", w) + RESET)
                    else:
                        out.append(fit(f"   {labels[idx]}", w))
                else:
                    out.append("")
            if detail_reserve:
                out.append("")
                for line in detail_lines[:detail_reserve - 1]:
                    out.append(f"  {C_DIM}{line}{RESET}")
            while len(out) < h - 1:
                out.append("")
            out = out[:h - 1]
            out.append(self._bar_hint(" ↑↓ scegli · Invio conferma · Esc annulla · 1-9 scelta rapida"))
            self.term.frame(out[:h])
            key = self._dialog_key(out, h, lambda: self._bar(title, f"MyKey Killer {VERSION} · {BRAND}"))
            if key == "esc":
                return None
            if key == "enter":
                return sel
            if key == "up":
                sel = (sel - 1) % len(labels)
            elif key == "down":
                sel = (sel + 1) % len(labels)
            elif key == "home":
                sel = 0
            elif key == "end":
                sel = len(labels) - 1
            elif key == "pgup":
                sel = max(0, sel - list_h)
            elif key == "pgdn":
                sel = min(len(labels) - 1, sel + list_h)
            elif len(key) == 1 and key.isdigit():
                n = int(key)
                if 1 <= n <= len(labels):
                    return n - 1

    def _form(self, title: str, fields: list[tuple[str, str]], desc: str = "",
              validate: Callable[[list[str]], str | None] | None = None) -> list[str] | None:
        labels = [str(f[0]) for f in fields]
        values = [str(f[1]) for f in fields]
        curs = [len(v) for v in values]
        sel = 0
        err = ""
        while True:
            w, h = self.term.size()
            out = [self._bar(title, f"MyKey Killer {VERSION} · {BRAND}")]
            if desc:
                for line in wrap_text(desc, max(20, w - 4)):
                    out.append(f"  {C_DIM}{line}{RESET}")
                out.append("")
            boxw = max(24, min(w - 6, 76))
            for i, (lab, val) in enumerate(zip(labels, values)):
                active = i == sel
                arrow = "❯" if active else " "
                col = C_CYAN2 if active else C_TEXT
                out.append(f"  {col}{BOLD if active else ''}{arrow} {lab}{RESET}")
                c = max(0, min(curs[i], len(val)))
                if active:
                    before = val[:c]
                    at = val[c] if c < len(val) else " "
                    after = val[c + 1:] if c < len(val) else ""
                    shown = f"{before}{CURSOR_BLOCK}{at}{CURSOR_OFF}{after}"
                    body = fit(f" {shown}", boxw - 2)
                    out.append(f"  {C_CYAN}╭{'─' * (boxw - 2)}╮{RESET}")
                    out.append(f"  {C_CYAN}│{RESET}{body}{C_CYAN}│{RESET}")
                    out.append(f"  {C_CYAN}╰{'─' * (boxw - 2)}╯{RESET}")
                else:
                    body = fit(f" {val}", boxw - 2)
                    out.append(f"  {C_DIM}│{RESET}{body}{C_DIM}│{RESET}")
                out.append("")
            if err:
                for line in wrap_text(f"ERRORE: {err}", max(20, w - 6)):
                    out.append(f"  {C_RED}{BOLD}{line}{RESET}")
                out.append("")
            while len(out) < h - 1:
                out.append("")
            out = out[:h - 1]
            out.append(self._bar_hint(" ↑↓/Tab campo · ←→/Home/End cursore · Invio conferma · Esc annulla · Backspace cancella"))
            self.term.frame(out[:h])
            key = self._dialog_key(out, h, lambda: self._bar(title, f"MyKey Killer {VERSION} · {BRAND}"))
            if key == "esc":
                return None
            if key == "enter":
                if validate is not None:
                    try:
                        msg = validate(values)
                    except Exception as ex:
                        msg = str(ex)
                    if msg:
                        err = msg
                        continue
                return values
            if key in ("up",):
                sel = (sel - 1) % len(labels)
                err = ""
                continue
            if key in ("down", "tab"):
                sel = (sel + 1) % len(labels)
                err = ""
                continue
            val = values[sel]
            c = max(0, min(curs[sel], len(val)))
            if key == "left":
                curs[sel] = max(0, c - 1)
            elif key == "right":
                curs[sel] = min(len(val), c + 1)
            elif key == "home":
                curs[sel] = 0
            elif key == "end":
                curs[sel] = len(val)
            elif key == "backspace":
                if c > 0:
                    values[sel] = val[:c - 1] + val[c:]
                    curs[sel] = c - 1
            elif key == "delete":
                if c < len(val):
                    values[sel] = val[:c] + val[c + 1:]
            elif len(key) == 1 and key >= " " and key != "\x7f":
                values[sel] = val[:c] + key + val[c:]
                curs[sel] = c + 1

    def _confirm(self, title: str, message: str, default_yes: bool = False) -> bool:
        choice = 0 if default_yes else 1
        while True:
            w, h = self.term.size()
            out = [self._bar(title, "conferma", C_YEL)]
            out.append("")
            for line in wrap_text(message, max(20, w - 8)):
                out.append(f"  {C_TEXT}{line}{RESET}")
            out.append("")
            yes = f"{SEL_BG}  Sì  {RESET}" if choice == 0 else f"{C_DIM}  Sì  {RESET}"
            no = f"{SEL_BG}  No  {RESET}" if choice == 1 else f"{C_DIM}  No  {RESET}"
            out.append(f"  {'❯' if choice == 0 else ' '} {yes}      {'❯' if choice == 1 else ' '} {no}")
            while len(out) < h - 1:
                out.append("")
            out = out[:h - 1]
            out.append(self._bar_hint(" ←→/Tab scegli · Invio conferma · Y sì · N/Esc annulla"))
            self.term.frame(out[:h])
            key = self._dialog_key(out, h, lambda: self._bar(title, "conferma", C_YEL))
            if key in ("left", "right", "tab", "up", "down"):
                choice = 1 - choice
            elif key in ("y", "Y"):
                return True
            elif key in ("n", "N", "esc"):
                return False
            elif key == "enter":
                return choice == 0

    def _pick_file(self, title: str, start: pathlib.Path | None = None,
                   patterns: tuple[str, ...] = ("*.json", "*.bin")) -> pathlib.Path | None:
        cur = pathlib.Path(start) if start else (self.dump_dir if self.dump_dir.exists() else self.root)
        if cur.is_file():
            cur = cur.parent
        if not cur.exists():
            cur = self.root
        sel = 0
        top = 0
        err = ""
        while True:
            try:
                cur = cur.resolve()
            except Exception:
                cur = cur.absolute()
            options: list[tuple[str, pathlib.Path | None, str]] = []
            if cur.parent != cur:
                options.append(("..  (cartella superiore)", cur.parent, "Torna alla cartella superiore"))
            try:
                children = sorted(cur.iterdir(), key=lambda p: p.name.lower())
            except Exception as ex:
                children = []
                err = f"cartella non leggibile: {ex}"
            for p in children:
                if p.is_dir() and not p.name.startswith("."):
                    options.append((f"/ {p.name}/", p, "Cartella"))
            files: list[pathlib.Path] = []
            for pat in patterns:
                for p in children:
                    if p.is_file() and p.match(pat) and p not in files:
                        files.append(p)
            files.sort(key=lambda p: p.name.lower())
            for p in files:
                try:
                    size = p.stat().st_size
                except Exception:
                    size = 0
                options.append((f"  {p.name}", p, f"{size} byte"))
            options.append(("[ Digita o incolla un percorso... ]", None, "Scrivi un percorso file o cartella e premi Invio"))
            sel = max(0, min(sel, len(options) - 1))
            w, h = self.term.size()
            out = [self._bar(title, f"MyKey Killer {VERSION} · {BRAND}")]
            out.append(f"  {C_DIM}Cartella:{RESET} {C_CYAN2}{cur}{RESET}")
            if err:
                out.append(f"  {C_RED}{err}{RESET}")
            else:
                out.append("")
            list_h = max(1, h - len(out) - 1)
            if len(options) > list_h:
                if sel < top:
                    top = sel
                elif sel >= top + list_h:
                    top = sel - list_h + 1
                top = max(0, min(top, len(options) - list_h))
            else:
                top = 0
            for i in range(list_h):
                idx = top + i
                if idx < len(options):
                    label = options[idx][0]
                    if idx == sel:
                        out.append(SEL_BG + fit(f" {label}", w) + RESET)
                    else:
                        col = C_CYAN2 if label.startswith("/") else C_TEXT
                        out.append(fit(f" {col}{label}{RESET}", w))
                else:
                    out.append("")
            while len(out) < h - 1:
                out.append("")
            out = out[:h - 1]
            out.append(self._bar_hint(" ↑↓ scegli · Invio apri/seleziona · Backspace su · G digita percorso · Esc annulla"))
            self.term.frame(out[:h])
            key = self._dialog_key(out, h, lambda: self._bar(title, f"MyKey Killer {VERSION} · {BRAND}"))
            if key == "esc":
                return None
            if key == "up":
                sel = (sel - 1) % len(options)
            elif key == "down":
                sel = (sel + 1) % len(options)
            elif key == "home":
                sel = 0
            elif key == "end":
                sel = len(options) - 1
            elif key == "pgup":
                sel = max(0, sel - list_h)
            elif key == "pgdn":
                sel = min(len(options) - 1, sel + list_h)
            elif key == "backspace":
                if cur.parent != cur:
                    cur = cur.parent
                    sel = 0
                    top = 0
                    err = ""
            elif key in ("g", "G"):
                res = self._form("Percorso", [("File o cartella", str(cur) + os.sep)], desc="Incolla o scrivi un percorso (assoluto o relativo).")
                if res:
                    p = pathlib.Path(res[0]).expanduser()
                    if not p.is_absolute():
                        p = cur / p
                    if p.exists():
                        if p.is_dir():
                            cur = p
                            sel = 0
                            top = 0
                            err = ""
                        else:
                            return p
                    else:
                        err = f"percorso non trovato: {res[0]}"
            elif key == "enter":
                _label, path, _detail = options[sel]
                if path is None:
                    res = self._form("Percorso", [("File o cartella", str(cur) + os.sep)], desc="Incolla o scrivi un percorso (assoluto o relativo).")
                    if res:
                        p = pathlib.Path(res[0]).expanduser()
                        if not p.is_absolute():
                            p = cur / p
                        if p.exists():
                            if p.is_dir():
                                cur = p
                                sel = 0
                                top = 0
                                err = ""
                            else:
                                return p
                        else:
                            err = f"percorso non trovato: {res[0]}"
                elif path.is_dir():
                    cur = path
                    sel = 0
                    top = 0
                    err = ""
                else:
                    return path

    def _progress(self, title: str, fn: Callable[[], object]) -> object:
        box: dict[str, object] = {}

        def worker() -> None:
            try:
                box["v"] = fn()
            except BaseException as ex:
                box["e"] = ex

        self._progress_note = ""
        th = threading.Thread(target=worker, daemon=True)
        th.start()
        spinner = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"
        start = time.monotonic()
        i = 0
        while th.is_alive():
            w, h = self.term.size()
            lines = [self._bar(title, f"MyKey Killer {VERSION} · {BRAND}", C_CYAN2), ""]
            if w >= 86 and h >= 22:
                art_lines = art.render_key(i, compact=True)
                for al in art_lines:
                    lines.append(" " * max(0, (w - vis_len(al)) // 2) + al)
                lines.append("")
            spin = f"{pulse_color(2, i)}{BOLD}{spinner[i % len(spinner)]}{RESET}"
            text = f"{spin}  {C_TEXT}{title}...{RESET}"
            lines.append(" " * max(0, (w - vis_len(text)) // 2) + text)
            if self._progress_note:
                note = f"{C_DIM}{self._progress_note}{RESET}"
                lines.append(" " * max(0, (w - vis_len(self._progress_note)) // 2) + note)
            else:
                lines.append("")
            bar_w = max(20, min(44, w - 30))
            pos = (i * 2) % (bar_w + 10) - 5
            cells: list[str] = []
            for c in range(bar_w):
                if 0 <= c - pos < 8:
                    cells.append(f"{fg(231)}{BOLD}█{RESET}")
                else:
                    cells.append(f"{pulse_color((c // 3 + i // 3) % 6, i)}{BOLD}{'▓' if c % 2 == 0 else '▒'}{RESET}")
            bar_line = f"{fg(196)}▸{RESET} {''.join(cells)} {fg(203)}{BOLD}{time.monotonic() - start:5.1f}s{RESET}"
            lines.append(" " * max(0, (w - (bar_w + 8)) // 2) + bar_line)
            while len(lines) < h - 1:
                lines.append("")
            lines.append(self._bar_hint(" operazione in corso, attendere...  (animazione attiva)"))
            self.term.frame(lines[:h])
            time.sleep(0.08)
            i += 1
        th.join()
        self._progress_note = ""
        if "e" in box:
            raise box["e"]  # type: ignore[misc]
        return box.get("v")

    # ---- stato dump ----
    def _set_dump(self, d: Dump, source: str) -> None:
        if d.uid == "UNKNOWN" and 0 in d.blocks and 1 in d.blocks:
            d.uid = infer_uid(d)
        self.dump = d
        self.dump_source = source
        self.uid = d.uid
        self.analysis = mikai_analyze(d)
        self.plan = None

    def _require_dump(self) -> Dump | None:
        if self.dump is None:
            self._alert("Nessun dump", "Nessun dump caricato. Usa 'Leggi tag' oppure 'Carica dump da file'.", "warn")
            return None
        return self.dump

    def _require_hw(self) -> TagBackend | None:
        if self.backend is None:
            self._alert("Nessun backend", "Nessun backend connesso. Usa 'Connetti / cambia backend' (C).", "warn")
            return None
        if isinstance(self.backend, FileBackend):
            self._alert("Backend file", "Questa operazione richiede un backend hardware (pcsc, libnfc o pm3).", "warn")
            return None
        return self.backend

    def _legacy_lines(self, an: dict) -> list[str]:
        if not an.get("available"):
            return [f"{C_RED}Formato legacy non disponibile: {an.get('note')}{RESET}"]
        lines: list[str] = []
        lines.append(f"UID usato       : {an['uid_int']}  {C_DIM}({an['uid_source']}){RESET}")
        lines.append(f"Key ID          : {an.get('keyid')}  keyid_ok={an.get('keyid_ok')}")
        lines.append(f"OTP             : {an['otp']}   vendor: {an['vendor']}  reset={an['vendor_reset']}")
        lines.append(f"Session key     : {C_CYAN2}{BOLD}{an['session_key']}{RESET}")
        if an.get("credit_ok"):
            lines.append(
                f"Credito         : {C_GREEN}{BOLD}{an['credit_eur']} ({an['credit_cents']} cent){RESET} "
                f"da {an['credit_source']}  mismatch={an['credit_mismatch']}"
            )
        else:
            lines.append(f"Credito         : {C_RED}CRC 0x21/0x25 non valido{RESET}  raw 0x21={an['credit_0x21']['raw']}")
        if an.get("prev_cents") is not None:
            lines.append(f"Credito prec.   : {an['prev_eur']} ({an['prev_cents']} cent)")
        lines.append(f"Lock ID marker  : {'SÌ' if an.get('lockid_marker') else 'no'}  (block 0x05 low byte == 0x7F)")
        if an.get("lockid_active"):
            lines.append(f"Lock ID attivo  : {C_RED}{BOLD}SÌ — credito non decodificabile col formato legacy{RESET}")
        else:
            lines.append(f"Lock ID attivo  : {C_GREEN}no{RESET}")
        lines.append(f"TX pointer      : {an.get('tx_pointer')}")
        txs = an.get("transactions") or []
        if txs:
            lines.append("")
            lines.append(f"{C_DIM}Storico transazioni{RESET}")
            for t in txs:
                mark = f"{C_GREEN}❯{RESET}" if t.get("current") else " "
                lines.append(
                    f" {mark} slot {t['slot']}  blocco 0x{t['block']:02X}  {t['day']:02d}/{t['month']:02d}/{t['year']:04d}  "
                    f"{t['credit_cents']} cent  ({cents_to_eur(t['credit_cents'])})"
                )
        bc = an.get("block_checks")
        if bc:
            lines.append("")
            col = C_GREEN if bc["ok"] == bc["total"] else C_YEL
            lines.append(f"Checksum blocchi: {col}{bc['ok']}/{bc['total']}{RESET}")
        lines.append("")
        verdict = an.get("verdict", "")
        if an.get("lockid_active"):
            vcol = C_RED
        elif an.get("credit_ok"):
            vcol = C_GREEN
        else:
            vcol = C_YEL
        lines.append(f"VERDETTO: {vcol}{BOLD}{verdict}{RESET}")
        return lines

    def _summary_lines(self, d: Dump) -> list[str]:
        an = self.analysis if (self.dump is d and self.analysis) else mikai_analyze(d)
        lines = [f"UID     : {C_YEL}{d.uid}{RESET}", f"Blocchi : {len(d.blocks)}"]
        if an.get("available"):
            if an.get("credit_ok"):
                lines.append(f"Credito : {C_GREEN}{an['credit_eur']} ({an['credit_cents']} cent){RESET}")
            else:
                lines.append(f"Credito : {C_RED}non decodificabile{RESET}")
            lines.append(f"Lock ID : {C_RED + 'ATTIVO' + RESET if an.get('lockid_active') else C_GREEN + 'non attivo' + RESET}")
            lines.append(f"Verdetto: {an.get('verdict')}")
        else:
            lines.append(f"Legacy  : {an.get('note')}")
        return lines

    def _save_to(self, d: Dump, base: pathlib.Path) -> tuple[pathlib.Path, pathlib.Path]:
        jp, bp = save_dump(d, base)
        self.log(f"dump salvato: {jp} · {bp}")
        return jp, bp

    # ---- azioni: lettura ----
    def _do_read(self, blocks: list[int], label: str) -> None:
        backend = self._require_hw()
        if backend is None:
            return
        if not blocks:
            self._alert("Blocchi", "Nessun blocco da leggere.", "warn")
            return

        def job() -> Dump:
            self.progress_note(f"lettura {len(blocks)} blocchi ({label})")
            return read_full_dump(backend, blocks, echo=False)

        d = self._progress(f"Lettura tag — {label}", job)
        assert isinstance(d, Dump)
        if not d.blocks:
            raise BackendError("nessun blocco letto dal tag")
        self._set_dump(d, f"{self.backend_kind}:tag")
        errors = d.meta.get("errors", {})
        self.log(f"letti {len(d.blocks)}/{len(blocks)} blocchi da {self.backend_kind}; UID={d.uid}; errori={len(errors)}")
        for bnum, emsg in list(errors.items())[:5]:
            self.log(f"  blocco {bnum}: {emsg}")
        saved = ""
        try:
            self.dump_dir.mkdir(parents=True, exist_ok=True)
            base = self.dump_dir / f"tag_{d.uid}_{_ts()}"
            jp, _bp = self._save_to(d, base)
            self.dump_source = str(jp)
            saved = f"\n{C_GREEN}Salvato:{RESET} {jp}"
        except Exception as ex:
            self.log(f"salvataggio automatico fallito: {ex}")
            saved = f"\n{C_YEL}Salvataggio automatico fallito: {ex}{RESET}"
        lines = self._summary_lines(d)
        if errors:
            lines.append(f"{C_YEL}Errori di lettura:{RESET} {len(errors)} blocchi")
        if saved:
            lines.append(saved)
        self._alert("Lettura completata", lines, "ok")

    def action_wizard(self) -> None:
        """Avvio guidato: connette, legge/carica, analizza e propone il passo successivo."""
        if self.backend is None and self.dump is None:
            self._alert(
                "Avvio guidato",
                [
                    f"{C_CYAN2}{BOLD}Primo passo: connetti il lettore o carica un dump.{RESET}",
                    "",
                    " 1. Scegli il backend (ACR122U/PCSC, libnfc, Proxmark3 o file).",
                    " 2. Inserisci la chiavetta nel lettore.",
                    " 3. Il wizard legge il dump, lo salva in dumps/ e lancia l'analisi.",
                    "",
                    f"{C_DIM}Premi Invio per aprire la scelta del backend.{RESET}",
                ],
                "info",
            )
            self.action_connect()
            if self.backend is None:
                return
        if self.dump is None:
            if isinstance(self.backend, FileBackend):
                self._set_dump(self.backend.dump, str(self.backend.path))
            else:
                self.action_read_full()
            if self.dump is None:
                return
        self.action_analysis()
        if self.dump is not None and self.analysis and self.analysis.get("lockid_active"):
            self._alert(
                "Avvio guidato — Lock ID attivo",
                [
                    f"{C_RED}{BOLD}Lock ID attivo: il credito non è decodificabile col formato legacy.{RESET}",
                    "",
                    "Sono possibili solo lettura, backup, diff e ripristino (rollback) del dump.",
                    "La patch credito legacy è bloccata per sicurezza.",
                ],
                "warn",
            )
            return
        idx = self._choice(
            "Avvio guidato completato",
            [
                ("Patch credito: calcola anteprima", "Apri il calcolo della patch legacy sul dump corrente"),
                ("Salva il dump", "Salva JSON + BIN nel percorso che scegli"),
                ("Torna al menu", "Chiudi il wizard"),
            ],
            desc="Il dump è letto e analizzato. Scegli il prossimo passo.",
        )
        if idx == 0:
            self.action_patch_preview()
        elif idx == 1:
            self.action_save()

    def action_read_full(self) -> None:
        self._do_read(list(range(SRIX4K_BLOCKS)), "0-127")

    def action_read_custom(self) -> None:
        idx = self._choice(
            "Intervallo di blocchi",
            [
                ("0-127  (tutto, 512 byte)", "Dump completo della chiave SRIX4K/ST25TB04K"),
                ("0-63   (standard MyKey)", "Blocchi applicativi MyKey"),
                ("0-31   (intestazione)", "Header, UID, OTP, credito"),
                ("0-15   (solo header)", "Lettura rapida dei primi 16 blocchi"),
                ("Personalizzato...", "Scrivi l'intervallo, es. 0-31 oppure 0,5,6,0x21"),
            ],
        )
        if idx is None:
            return
        ranges = ["0-127", "0-63", "0-31", "0-15"]
        if idx < len(ranges):
            arg = ranges[idx]
        else:
            res = self._form("Blocchi personalizzati", [("Blocchi", "0-127")], desc="Esempi: 0-31 · 0-127 · 0,5,6 · 0x20-0x2F")
            if not res:
                return
            arg = res[0]
        try:
            blocks = blocks_from_arg(arg)
        except Exception as ex:
            self._alert("Intervallo non valido", str(ex), "error")
            return
        self._do_read(blocks, arg)

    def load_file(self, path: str | pathlib.Path) -> bool:
        try:
            d = load_dump(pathlib.Path(path))
        except Exception as ex:
            self.log(f"caricamento fallito: {path}: {ex}")
            self.toast = ("error", f"Caricamento fallito: {ex}")
            return False
        self._set_dump(d, str(path))
        self.log(f"dump caricato: {path} UID={d.uid} blocchi={len(d.blocks)}")
        return True

    def action_load(self) -> None:
        p = self._pick_file("Carica dump", self.dump_dir if self.dump_dir.exists() else self.root)
        if p is None:
            return
        if not self.load_file(p):
            self._alert("Caricamento fallito", f"Impossibile caricare {p}\nVedi log (G).", "error")
            return
        assert self.dump is not None
        lines = self._summary_lines(self.dump)
        lines.append(f"File    : {p}")
        self._alert("Dump caricato", lines, "ok")

    def action_save(self) -> None:
        d = self._require_dump()
        if d is None:
            return
        default = self.dump_dir / f"dump_{d.uid}_{_ts()}"
        res = self._form("Salva dump", [("Percorso base (senza estensione)", str(default))],
                         desc="Vengono scritti <percorso>.json e <percorso>.bin")
        if not res:
            return
        base = pathlib.Path(res[0]).expanduser()
        if not base.is_absolute():
            base = self.root / base
        try:
            jp, bp = self._save_to(d, base)
        except Exception as ex:
            self._alert("Errore salvataggio", str(ex), "error")
            return
        self._alert("Dump salvato", [f"JSON: {C_GREEN}{jp}{RESET}", f"BIN : {C_GREEN}{bp}{RESET}"], "ok")

    # ---- azioni: analisi ----
    def action_analysis(self) -> None:
        d = self._require_dump()
        if d is None:
            return
        self.analysis = mikai_analyze(d)
        self._report(f"Analisi legacy MyKey — {d.uid}", self._legacy_lines(self.analysis))

    def action_map(self) -> None:
        d = self.dump
        lines: list[str] = []
        if d is not None:
            lines.append(f"{C_DIM}UID: {d.uid} · blocchi: {len(d.blocks)}{RESET}")
            lines.append("")
        header = f"{C_CYAN}{BOLD}{'BLOCCO':<7} {'HEX':<8} {'RUOLO':<23} {'CONF':<10} NOTE{RESET}"
        lines.append(header)
        lines.append(f"{C_DIM}{'─' * 100}{RESET}")
        indices = sorted(d.blocks) if d is not None else list(range(32))
        for i in indices:
            role, conf, note = role_for(i)
            data = d.blocks.get(i, "--------") if d is not None else "--------"
            extra = annotate_block(i, d.block_bytes(i), d) if d is not None and i in d.blocks else ""
            full = note + ((" | " + extra) if extra else "")
            lines.append(f"{i:03d}     {data:<8} {role:<23} {conf:<10} {full}")
        self._report("Mappa blocchi", lines)

    def action_checksum(self) -> None:
        d = self._require_dump()
        if d is None:
            return
        matches = brute_checksum(d, algo_filter=None)
        ok = [m for m in matches if m.startswith("[OK]")]
        selfm = [m for m in matches if m.startswith("[SELF]")]
        lines = [
            f"{C_DIM}UID: {d.uid}{RESET}",
            f"Match totali: {len(matches)}  {C_GREEN}OK={len(ok)}{RESET}  {C_YEL}SELF={len(selfm)}{RESET}",
            "",
            f"{C_GREEN}{BOLD}== MATCH OK (checksum fuori dalla finestra) =={RESET}",
        ]
        lines.extend(ok[:120] if ok else ["(nessuno)"])
        lines.append("")
        lines.append(f"{C_YEL}{BOLD}== MATCH SELF (checksum dentro la finestra) =={RESET}")
        lines.extend(selfm[:60] if selfm else ["(nessuno)"])
        self._report("Checksum & verifica", lines)

    def action_diff(self) -> None:
        a = self._pick_file("Diff — seleziona dump A", self.dump_dir if self.dump_dir.exists() else self.root)
        if a is None:
            return
        b = self._pick_file("Diff — seleziona dump B", a.parent)
        if b is None:
            return
        try:
            da = load_dump(a)
            db = load_dump(b)
        except Exception as ex:
            self._alert("Diff", f"Errore caricamento: {ex}", "error")
            return
        keys = sorted(set(da.blocks) | set(db.blocks))
        lines = [
            f"A: {a}  UID={da.uid}",
            f"B: {b}  UID={db.uid}",
            "",
            f"{C_CYAN}{BOLD}BLOCCO {'A':<9} {'B':<9} DELTA{RESET}",
            f"{C_DIM}{'─' * 96}{RESET}",
        ]
        changes = 0
        for k in keys:
            va = da.blocks.get(k, "--------")
            vb = db.blocks.get(k, "--------")
            if va == vb:
                continue
            changes += 1
            delta = ""
            if va != "--------" and vb != "--------":
                ba = parse_hex(va)
                bb = parse_hex(vb)
                delta = f"xor={bytes(x ^ y for x, y in zip(ba, bb)).hex().upper()} le_a={int.from_bytes(ba, 'little')} le_b={int.from_bytes(bb, 'little')}"
            col = C_YEL if k in (5, 6) else C_TEXT
            lines.append(f"{col}{k:03d}    {va:<9} {vb:<9}{RESET} {delta}")
        lines.append("")
        lines.append(f"{BOLD}Blocchi diversi: {changes}{RESET}")
        self._report("Diff dump", lines)

    def action_encode_credit(self) -> None:
        encs = list(CREDIT_ENCODINGS.keys())
        idx = self._choice("Encoding credito", [(e, f"Encoding {e}") for e in encs])
        if idx is None:
            return
        enc = encs[idx]
        res = self._form("Codifica credito", [("Credito in centesimi", "1234")], desc=f"Encoding: {enc}")
        if not res:
            return
        try:
            cents = parse_int_text(res[0], "centesimi")
            data = CREDIT_ENCODINGS[enc](cents)
        except Exception as ex:
            self._alert("Credito non valido", str(ex), "error")
            return
        lines = [
            f"cents   : {cents}  ({cents_to_eur(cents)})",
            f"encoding: {enc}",
            f"hex     : {C_CYAN2}{BOLD}{data.hex().upper()}{RESET}",
            "",
            f"{C_DIM}Decodifica:{RESET}",
        ]
        lines.extend(json.dumps(decode_credit(data), indent=2).splitlines())
        self._report("Credito codificato", lines)

    # ---- azioni: patch credito ----
    def _make_plan(self) -> dict | None:
        d = self._require_dump()
        if d is None:
            return None
        an = mikai_analyze(d)
        self.analysis = an
        if not an.get("available"):
            self._alert("Patch non applicabile", an.get("note", "formato legacy non disponibile"), "error")
            return None
        if not an.get("credit_ok"):
            self._alert(
                "Lock ID attivo / formato non legacy",
                "Il credito 0x21/0x25 non ha CRC legacy valido: probabile Lock ID attivo.\n"
                "La patch legacy non è applicabile a questo dump.",
                "error",
            )
            return None
        cur_cents = int(an.get("credit_cents") or 0)
        res = self._form(
            "Nuovo credito",
            [
                ("Credito EUR", f"{cur_cents / 100:.2f}"),
                ("Data (GG/MM/AAAA)", dt.date.today().strftime("%d/%m/%Y")),
            ],
            desc="Calcola la patch legacy: 0x21/0x25 nuovo credito, 0x23/0x27 vecchio, storico, puntatore 0x3C.",
        )
        if not res:
            return None
        try:
            cents = parse_eur_text(res[0])
            date = parse_date_text(res[1])
            plan = mikai_plan_credit(d, cents, day=date.day, month=date.month, year=date.year % 100)
        except Exception as ex:
            self._alert("Parametri non validi", str(ex), "error")
            return None
        self.plan = plan
        self.log(
            f"piano patch: {plan['old_credit_cents']} -> {plan['new_credit_cents']} cent "
            f"slot={plan['slot']} data={plan['date']}"
        )
        return plan

    def _plan_lines(self, plan: dict) -> list[str]:
        lines = [
            f"Credito : {plan['old_credit_eur']} ({plan['old_credit_cents']} cent)  ->  {C_GREEN}{BOLD}{plan['new_credit_eur']} ({plan['new_credit_cents']} cent){RESET}",
            f"UID     : {plan['uid']}   session_key={plan['session_key']}",
            f"Slot tx : {plan['slot']}   data: {plan['date']}",
            "",
            f"{C_CYAN}{BOLD}BLOCCO  OLD        NEW{RESET}",
            f"{C_DIM}{'─' * 40}{RESET}",
        ]
        for ch in plan["changes"]:
            lines.append(f"0x{ch['block']:02X}    {ch['old']:<10} {C_GREEN}{ch['new']}{RESET}")
        return lines

    def action_patch_preview(self) -> None:
        plan = self._make_plan()
        if plan is None:
            return
        self._report("Anteprima patch credito", self._plan_lines(plan))
        idx = self._choice(
            "Piano patch pronto",
            [
                ("Applica al tag (hardware)", "Scrive i blocchi sul tag con backup, readback e dump post"),
                ("Salva dump patchato offline", "Salva JSON+BIN senza toccare il tag"),
                ("Torna al menu", "Tiene il piano in memoria per dopo"),
            ],
        )
        if idx == 0:
            self.action_patch_apply()
        elif idx == 1:
            self.action_patch_offline()

    def action_patch_apply(self) -> None:
        if self.plan is None:
            self._alert("Patch", "Nessun piano patch in memoria. Usa prima 'Patch credito: calcola e anteprima' (P).", "warn")
            return
        backend = self._require_hw()
        d = self._require_dump()
        if backend is None or d is None:
            return
        plan = self.plan
        if not self._confirm(
            "Applica patch al tag",
            f"Scrivere {len(plan['blocks'])} blocchi sul tag {d.uid}?\n"
            f"Credito: {plan['old_credit_eur']} -> {plan['new_credit_eur']} (slot {plan['slot']}, data {plan['date']})\n\n"
            "Vengono creati backup pre-patch e dump post-patch in dumps/.",
            default_yes=False,
        ):
            return
        backup_dir = self.dump_dir

        def job() -> dict:
            self.progress_note("verifica UID")
            try:
                tag_uid = backend.get_uid().upper()
            except Exception:
                tag_uid = "UNKNOWN"
            if d.uid.upper() not in ("UNKNOWN", "") and tag_uid != "UNKNOWN" and tag_uid != d.uid.upper():
                raise BackendError(f"UID mismatch: atteso {d.uid} letto {tag_uid}; scrittura annullata")
            backup_dir.mkdir(parents=True, exist_ok=True)
            ts = _ts()
            self.progress_note("backup completo pre-patch (0-127)")
            pre = read_full_dump(backend, list(range(SRIX4K_BLOCKS)), echo=False)
            if pre.uid == "UNKNOWN":
                pre.uid = d.uid
            pre_path, _ = save_dump(pre, backup_dir / f"prepatch_{pre.uid}_{ts}")
            idxs = sorted(int(k) for k in plan["blocks"])
            stale = []
            for idx in idxs:
                cur = backend.read_block(idx)
                if cur.hex().upper() != d.blocks.get(idx, "").upper():
                    stale.append(f"block 0x{idx:02X} attuale {cur.hex().upper()} != dump {d.blocks.get(idx, '--------')}")
            if stale:
                raise BackendError("piano non piu' valido, tag cambiato: " + "; ".join(stale))
            written: list[int] = []
            errors: list[str] = []
            for n, idx in enumerate(idxs, 1):
                self.progress_note(f"scrittura blocco 0x{idx:02X} ({n}/{len(idxs)})")
                data = bytes.fromhex(plan["blocks"][idx])
                try:
                    backend.write_block(idx, data)
                    rb = backend.read_block(idx)
                    if rb == data:
                        written.append(idx)
                    else:
                        errors.append(f"block 0x{idx:02X}: readback {rb.hex().upper()} != {data.hex().upper()} (scrittura interrotta)")
                        break
                except Exception as ex:
                    errors.append(f"block 0x{idx:02X}: {ex} (scrittura interrotta)")
                    break
            self.progress_note("dump post-patch")
            post = read_full_dump(backend, list(range(SRIX4K_BLOCKS)), echo=False)
            post.uid = pre.uid
            post.meta["patch"] = {
                "old_credit": plan["old_credit_cents"],
                "new_credit": plan["new_credit_cents"],
                "errors": errors,
            }
            post_path, _ = save_dump(post, backup_dir / f"postpatch_{pre.uid}_{ts}")
            return {
                "written": written,
                "errors": errors,
                "backup": str(pre_path),
                "post": str(post_path),
                "post_dump": post,
            }

        res = self._progress("Applicazione patch", job)
        assert isinstance(res, dict)
        self.log(f"patch applicata: scritti={len(res['written'])} errori={len(res['errors'])}")
        for e in res["errors"]:
            self.log(f"  {e}")
        lines = [
            f"Scritti : {len(res['written'])} blocchi ({', '.join(f'0x{x:02X}' for x in res['written']) or '—'})",
            f"Errori  : {len(res['errors'])}",
        ]
        lines.extend(f"  {C_RED}{e}{RESET}" for e in res["errors"])
        lines.append(f"Backup  : {res['backup']}")
        lines.append(f"Post    : {res['post']}")
        if not res["errors"]:
            post_dump = res.get("post_dump")
            if isinstance(post_dump, Dump):
                self.dump = post_dump
            else:
                self.dump = apply_plan_to_dump(d, plan)
            self.dump_source = str(res["post"])
            self.analysis = mikai_analyze(self.dump)
            self.plan = None
            lines.append("")
            lines.append(f"{C_GREEN}{BOLD}Patch completata e verificata.{RESET}")
            self._alert("Patch applicata", lines, "ok")
        else:
            if res["written"]:
                for idx in res["written"]:
                    d.set_block(idx, bytes.fromhex(plan["blocks"][idx]))
                self.analysis = mikai_analyze(d)
            self._alert("Patch con errori", lines, "warn")

    def action_patch_offline(self) -> None:
        d = self._require_dump()
        if d is None:
            return
        plan = self.plan or self._make_plan()
        if plan is None:
            return
        default = self.dump_dir / f"patched_{d.uid}_{_ts()}"
        res = self._form("Salva dump patchato", [("Percorso base (senza estensione)", str(default))],
                         desc="Il dump originale non viene modificato; il piano è applicato alla copia.")
        if not res:
            return
        base = pathlib.Path(res[0]).expanduser()
        if not base.is_absolute():
            base = self.root / base
        try:
            out = apply_plan_to_dump(d, plan)
            out.meta["patch"] = {
                "source": self.dump_source,
                "old_credit_cents": plan["old_credit_cents"],
                "new_credit_cents": plan["new_credit_cents"],
                "date": plan["date"],
                "slot": plan["slot"],
            }
            jp, bp = self._save_to(out, base)
        except Exception as ex:
            self._alert("Errore salvataggio", str(ex), "error")
            return
        self._alert("Patch offline salvata", [f"JSON: {C_GREEN}{jp}{RESET}", f"BIN : {C_GREEN}{bp}{RESET}"], "ok")

    # ---- azioni: scrittura ----
    def action_write_block(self) -> None:
        backend = self._require_hw()
        if backend is None:
            return

        def validate(vals: list[str]) -> str | None:
            b = parse_int_text(vals[0], "blocco")
            if not (0 <= b < SRIX4K_BLOCKS):
                raise ValueError("blocco fuori range 0..127")
            data = parse_hex(vals[1])
            if len(data) != 4:
                raise ValueError(f"servono 4 byte hex (ottenuti {len(data)})")
            return None

        default_hex = ""
        if self.dump is not None and 5 in self.dump.blocks:
            default_hex = self.dump.blocks[5]
        res = self._form(
            "Scrivi blocco singolo",
            [("Blocco (dec o 0x..)", "5"), ("Hex 4 byte", default_hex)],
            desc="Verranno letti il blocco attuale, creato un backup, scritto il nuovo valore e verificato il readback.",
            validate=validate,
        )
        if not res:
            return
        block = parse_int_text(res[0], "blocco")
        data = parse_hex(res[1])
        if not self._confirm(
            "Conferma scrittura blocco",
            f"Scrivere sul tag il blocco {block} (0x{block:02X}) = {data.hex().upper()}?",
            default_yes=False,
        ):
            return
        backup_dir = self.dump_dir

        def job() -> dict:
            self.progress_note("lettura blocco attuale")
            cur = backend.read_block(block)
            try:
                uid = backend.get_uid()
            except Exception:
                uid = "UNKNOWN"
            backup_dir.mkdir(parents=True, exist_ok=True)
            ts = _ts()
            self.progress_note("backup completo pre-write (0-127)")
            bk_dump = read_full_dump(backend, list(range(SRIX4K_BLOCKS)), echo=False)
            if bk_dump.uid == "UNKNOWN":
                bk_dump.uid = uid
            uid = bk_dump.uid
            bk_dump.meta["source"] = "prewrite"
            bk_path, _ = save_dump(bk_dump, backup_dir / f"prewrite_{uid}_{ts}")
            self.progress_note(f"scrittura blocco {block}")
            backend.write_block(block, data)
            self.progress_note("verifica readback")
            rb = backend.read_block(block)
            self.progress_note("dump post-write")
            try:
                post = read_full_dump(backend, list(range(SRIX4K_BLOCKS)), echo=False)
                post.uid = uid
                post_path, _ = save_dump(post, backup_dir / f"postwrite_{uid}_{ts}")
            except Exception as ex:
                post_path = None
                self.log(f"post-dump fallito: {ex}")
            return {
                "block": block,
                "old": cur.hex().upper(),
                "new": data.hex().upper(),
                "rb": rb.hex().upper(),
                "ok": rb == data,
                "backup": str(bk_path),
                "post": str(post_path) if post_path else "",
                "uid": uid,
            }

        result = self._progress("Scrittura blocco", job)
        assert isinstance(result, dict)
        self.log(
            f"write block {block}: {result['old']} -> {result['new']} readback={result['rb']} ok={result['ok']}"
        )
        lines = [
            f"Blocco  : {result['block']} (0x{result['block']:02X})",
            f"Vecchio : {result['old']}",
            f"Nuovo   : {result['new']}",
            f"Readback: {result['rb']}  {'OK' if result['ok'] else 'MISMATCH'}",
            f"Backup  : {result['backup']}",
            f"Post    : {result['post'] or '—'}",
        ]
        if result["ok"]:
            if self.dump is not None and (self.dump.uid == result["uid"] or not result["uid"]):
                self.dump.set_block(block, data)
                self.analysis = mikai_analyze(self.dump)
                self.plan = None
            self._alert("Blocco scritto", lines, "ok")
        else:
            self._alert("Readback mismatch", lines, "error")

    def action_verify(self) -> None:
        backend = self._require_hw()
        if backend is None:
            return
        ref_path: pathlib.Path | None = None
        if self.dump is not None:
            idx = self._choice(
                "Dump di riferimento",
                [
                    ("Usa dump corrente", f"{self.dump_source or 'in memoria'} · UID {self.dump.uid}"),
                    ("Scegli file...", "Apri un dump JSON/BIN da confrontare"),
                ],
            )
            if idx is None:
                return
            if idx == 1:
                ref_path = self._pick_file("Dump di riferimento", self.dump_dir if self.dump_dir.exists() else self.root)
                if ref_path is None:
                    return
        else:
            ref_path = self._pick_file("Dump di riferimento", self.dump_dir if self.dump_dir.exists() else self.root)
            if ref_path is None:
                return
        try:
            ref = self.dump if ref_path is None else load_dump(ref_path)
        except Exception as ex:
            self._alert("Dump non valido", str(ex), "error")
            return
        assert ref is not None

        def validate(vals: list[str]) -> str | None:
            b = blocks_from_arg(vals[0])
            if not b:
                raise ValueError("nessun blocco nell'intervallo")
            return None

        res = self._form("Verifica tag", [("Blocchi", "0-127")], desc=f"Confronto col dump UID {ref.uid}", validate=validate)
        if not res:
            return
        blocks = [b for b in blocks_from_arg(res[0]) if b in ref.blocks]
        if not blocks:
            self._alert("Verifica", "Nessun blocco in comune col dump di riferimento.", "warn")
            return

        def job() -> dict:
            self.progress_note(f"confronto {len(blocks)} blocchi")
            diffs: list[tuple[int, str, str]] = []
            ok = 0
            try:
                tag_uid = backend.get_uid()
            except Exception as ex:
                tag_uid = f"ERROR:{ex}"
            for n, b in enumerate(blocks, 1):
                if n % 8 == 0:
                    self.progress_note(f"blocco {b} ({n}/{len(blocks)})")
                cur = backend.read_block(b)
                want = ref.block_bytes(b)
                if cur != want:
                    diffs.append((b, cur.hex().upper(), want.hex().upper()))
                else:
                    ok += 1
            return {"uid": tag_uid, "ok": ok, "diffs": diffs, "total": len(blocks)}

        ans = self._progress("Verifica tag", job)
        assert isinstance(ans, dict)
        lines = [
            f"UID tag : {ans['uid']}",
            f"UID ref : {ref.uid}",
            f"Confrontati: {ans['total']} blocchi  ·  uguali: {C_GREEN}{ans['ok']}{RESET}  ·  diversi: {C_RED}{len(ans['diffs'])}{RESET}",
            "",
        ]
        for b, cur, want in ans["diffs"][:200]:
            lines.append(f"{C_RED}[DIFF]{RESET} block {b:03d}  tag={cur}  ref={want}")
        if len(ans["diffs"]) > 200:
            lines.append(f"... e altri {len(ans['diffs']) - 200} blocchi diversi")
        if not ans["diffs"]:
            lines.append(f"{C_GREEN}{BOLD}Tutti i blocchi coincidono.{RESET}")
        self.log(f"verify: differenze={len(ans['diffs'])}/{ans['total']}")
        self._report("Verifica tag", lines, "ok" if not ans["diffs"] else "warn")

    def action_restore(self) -> None:
        backend = self._require_hw()
        if backend is None:
            return
        p = self._pick_file("Ripristino — dump di riferimento", self.dump_dir if self.dump_dir.exists() else self.root)
        if p is None:
            return
        try:
            ref = load_dump(p)
        except Exception as ex:
            self._alert("Dump non valido", str(ex), "error")
            return
        res = self._form(
            "Ripristina sul tag",
            [("Blocchi", "0-127")],
            desc=f"Riscrive i blocchi diversi dal dump {p.name} (UID {ref.uid}). Backup completo e readback automatici.",
            validate=lambda vals: None if blocks_from_arg(vals[0]) else "nessun blocco",
        )
        if not res:
            return
        blocks = [b for b in blocks_from_arg(res[0]) if b in ref.blocks]
        if not blocks:
            self._alert("Ripristino", "Nessun blocco valido da ripristinare.", "warn")
            return
        if not self._confirm(
            "Conferma ripristino",
            f"Ripristinare {len(blocks)} blocchi dal dump {p.name} sul tag?\n"
            "I blocchi 0-15 contengono UID/OTP/header: verifica di volerli includere.",
            default_yes=False,
        ):
            return
        backup_dir = self.dump_dir

        def job() -> dict:
            self.progress_note("verifica UID")
            try:
                tag_uid = backend.get_uid().upper()
            except Exception:
                tag_uid = "UNKNOWN"
            if ref.uid.upper() not in ("UNKNOWN", "") and tag_uid != "UNKNOWN" and tag_uid != ref.uid.upper():
                raise BackendError(f"UID mismatch: atteso {ref.uid} letto {tag_uid}; ripristino annullato")
            backup_dir.mkdir(parents=True, exist_ok=True)
            self.progress_note("backup completo pre-restore (0-127)")
            pre = read_full_dump(backend, list(range(SRIX4K_BLOCKS)), echo=False)
            if pre.uid == "UNKNOWN":
                pre.uid = ref.uid
            pre_path, _ = save_dump(pre, backup_dir / f"prerestore_{pre.uid}_{_ts()}")
            written: list[int] = []
            errors: list[str] = []
            same = 0
            for n, blk in enumerate(blocks, 1):
                if n % 8 == 0:
                    self.progress_note(f"blocco {blk} ({n}/{len(blocks)})")
                want = ref.block_bytes(blk)
                cur = backend.read_block(blk)
                if cur == want:
                    same += 1
                    continue
                try:
                    backend.write_block(blk, want)
                    rb = backend.read_block(blk)
                    if rb == want:
                        written.append(blk)
                    else:
                        errors.append(f"block {blk}: readback {rb.hex().upper()} != {want.hex().upper()} (ripristino interrotto)")
                        break
                except Exception as ex:
                    errors.append(f"block {blk}: {ex} (ripristino interrotto)")
                    break
            post_dump: Dump | None = None
            if not errors:
                self.progress_note("dump post-restore (0-127)")
                post_dump = read_full_dump(backend, list(range(SRIX4K_BLOCKS)), echo=False)
                post_dump.uid = pre.uid
            return {"written": written, "errors": errors, "same": same, "backup": str(pre_path), "uid": pre.uid, "post_dump": post_dump}

        ans = self._progress("Ripristino dump", job)
        assert isinstance(ans, dict)
        self.log(f"restore: scritti {len(ans['written'])} blocchi, gia' uguali {ans['same']}, errori={len(ans['errors'])}")
        lines = [
            f"UID     : {ans['uid']}",
            f"Scritti : {len(ans['written'])} blocchi ({', '.join(str(x) for x in ans['written']) or '—'})",
            f"Già uguali: {ans['same']}",
            f"Errori  : {len(ans['errors'])}",
            f"Backup  : {ans['backup']}",
        ]
        lines.extend(f"  {C_RED}{e}{RESET}" for e in ans["errors"])
        if not ans["errors"] and isinstance(ans.get("post_dump"), Dump):
            self.dump = ans["post_dump"]
            self.dump_source = f"restore:{p}"
            self.analysis = mikai_analyze(self.dump)
            self.plan = None
        self._alert("Ripristino completato", lines, "ok" if not ans["errors"] else "warn")

    def action_tearplan(self) -> None:
        res = self._form("Tear plan", [("Blocco contatore", "6"), ("Valore target (centesimi)", "800")],
                         desc="Simulazione del piano di tearing manuale; non scrive nulla.")
        if not res:
            return
        try:
            block = parse_int_text(res[0], "blocco")
            value = parse_int_text(res[1], "valore")
            if not (0 <= block < SRIX4K_BLOCKS):
                raise ValueError(f"blocco fuori range 0..{SRIX4K_BLOCKS - 1}")
            if not (0 <= value <= 0xFFFF):
                raise ValueError("valore fuori range 0..65535 centesimi")
        except ValueError as ex:
            self._alert("Parametri non validi", str(ex), "error")
            return
        encs = list(CREDIT_ENCODINGS.keys())
        idx = self._choice("Encoding credito", [(e, f"Encoding {e}") for e in encs])
        if idx is None:
            return
        enc = encs[idx]
        from . import cli as cli_mod

        ns = argparse.Namespace(block=block, value=value, encoding=enc)
        buf = io.StringIO()
        try:
            with contextlib.redirect_stdout(buf):
                rc = cli_mod.cmd_tearplan(ns)
        except Exception as ex:
            self._alert("Tear plan", f"{type(ex).__name__}: {ex}", "error")
            return
        lines = buf.getvalue().splitlines()
        if rc:
            lines.append(f"cmd_tearplan exit={rc}")
        self._report("Tear plan", lines)

    # ---- azioni: backend ----
    def action_connect(self) -> None:
        idx = self._choice(
            "Connessione backend",
            [
                ("PC/SC · ACR122U (PN532 diretto)", "pyscard + lettore ACR122U; parla col PN532 via pseudo-APDU"),
                ("libnfc · nfc-srix-tools", "srix-dump / srix-restore nel PATH"),
                ("Proxmark3 · Iceman", "hf 14b info / rdbl / wrbl via client pm3"),
                ("File · dump JSON/BIN", "Nessun hardware: legge un dump e simula la scrittura su .working.json"),
            ],
            desc="Scegli il backend da usare. Per chiavi reali su Windows/ACR122U usa PC/SC.",
        )
        if idx is None:
            return
        new_backend: TagBackend | None = None
        detail = ""
        kind = ""
        if idx == 0:
            try:
                readers = list_readers()
            except Exception as ex:
                self._alert("PC/SC non disponibile", str(ex), "error")
                return
            if not readers:
                self._alert(
                    "Nessun lettore PC/SC",
                    "Nessun lettore trovato.\n\nControlla che l'ACR122U sia collegato, che il driver ACS sia installato e che il servizio PC/SC (pcscd su Linux) sia attivo.",
                    "error",
                )
                return
            r_idx = 0
            if len(readers) > 1:
                pick = self._choice(
                    "Seleziona lettore PC/SC",
                    [(f"Lettore {i}", r) for i, r in enumerate(readers)],
                )
                if pick is None:
                    return
                r_idx = pick
            new_backend = self._progress("Connessione PC/SC", lambda: get_backend("pcsc", reader_index=r_idx))
            kind = "pcsc"
            detail = f"reader {r_idx}: {readers[r_idx]}"
        elif idx == 1:
            res = self._form("libnfc / nfc-srix-tools", [("Prefisso tool", "srix"), ("Tipo tag", "x4k")],
                             desc="I binari cercati saranno <prefisso>-dump, <prefisso>-restore, <prefisso>-read.")
            if not res:
                return
            prefix, tag_type = res[0].strip() or "srix", res[1].strip() or "x4k"
            new_backend = self._progress("Connessione libnfc", lambda: get_backend("libnfc", srix_prefix=prefix, tag_type=tag_type))
            kind = "libnfc"
            detail = f"{prefix}-* · {tag_type}"
        elif idx == 2:
            res = self._form("Proxmark3 Iceman", [("Eseguibile pm3", "pm3"), ("Porta (vuoto = default)", "")],
                             desc="Es. eseguibile: pm3 oppure C:\\tools\\pm3\\pm3.exe; porta: COM5 oppure /dev/ttyACM0.")
            if not res:
                return
            pm3_path = res[0].strip() or "pm3"
            port = res[1].strip() or None
            new_backend = self._progress("Connessione Proxmark3", lambda: get_backend("pm3", pm3_path=pm3_path, port=port))
            kind = "pm3"
            detail = pm3_path + (f" · {port}" if port else "")
        else:
            p = self._pick_file("Backend file — seleziona dump", self.dump_dir if self.dump_dir.exists() else self.root)
            if p is None:
                return
            new_backend = get_backend("file", path=str(p))
            kind = "file"
            detail = str(p)
        assert new_backend is not None
        self._close_backend()
        self.backend = new_backend
        self.backend_kind = kind
        self.backend_detail = detail
        info = self.backend.info()
        self.log(f"connesso backend={kind} ({detail})")
        self.log(f"info: {json.dumps(info, ensure_ascii=False)}")
        lines = [f"Backend: {C_CYAN2}{BOLD}{kind}{RESET}  {detail}", ""]
        lines.extend(json.dumps(info, indent=2, ensure_ascii=False).splitlines())
        if isinstance(self.backend, FileBackend):
            self._set_dump(self.backend.dump, str(p))
            lines.append("")
            lines.extend(self._summary_lines(self.dump))
            self.toast = ("ok", f"Backend file connesso: {p.name}")
        else:
            try:
                uid = self.backend.get_uid()
                self.uid = uid
                lines.append("")
                lines.append(f"UID: {C_YEL}{uid}{RESET}")
            except Exception as ex:
                lines.append("")
                lines.append(f"{C_YEL}UID non letto: {ex}{RESET}")
        self._alert("Connessione riuscita", lines, "ok")

    def action_info(self) -> None:
        if self.backend is None:
            self._alert("Info", "Nessun backend connesso.", "warn")
            return
        lines = [f"Backend: {self.backend_kind}  {self.backend_detail}", ""]
        lines.extend(json.dumps(self.backend.info(), indent=2, ensure_ascii=False).splitlines())
        lines.append("")
        try:
            lines.append(f"UID: {C_YEL}{self.backend.get_uid()}{RESET}")
        except Exception as ex:
            lines.append(f"UID: {C_RED}ERRORE: {ex}{RESET}")
        if hasattr(self.backend, "get_atr"):
            try:
                atr = self.backend.get_atr()
                lines.append(f"ATR: {atr}")
            except Exception as ex:
                lines.append(f"ATR: ERRORE: {ex}")
        self._report("Info lettore / tag", lines)

    def action_disconnect(self) -> None:
        if self.backend is None:
            self._alert("Disconnessione", "Nessun backend connesso.", "info")
            return
        kind = self.backend_kind
        self._close_backend()
        self.log(f"backend {kind} disconnesso")
        self._alert("Disconnesso", f"Backend {kind} chiuso.", "ok")

    def _close_backend(self) -> None:
        if self.backend is not None:
            try:
                self.backend.close()
            except Exception:
                pass
        self.backend = None
        self.backend_kind = None
        self.backend_detail = ""

    # ---- azioni: sistema ----
    def action_list_backups(self) -> None:
        if not self.dump_dir.exists():
            self._alert("Backup", f"Cartella {self.dump_dir} inesistente.", "info")
            return
        files = sorted(
            [p for p in self.dump_dir.iterdir() if p.is_file() and p.suffix.lower() in (".json", ".bin")],
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )
        lines = [f"{C_DIM}Cartella: {self.dump_dir} · {len(files)} file{RESET}", ""]
        lines.append(f"{C_CYAN}{BOLD}{'DATA':<20} {'DIM':>9}  NOME{RESET}")
        lines.append(f"{C_DIM}{'─' * 80}{RESET}")
        for p in files:
            try:
                st = p.stat()
                when = dt.datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M:%S")
                lines.append(f"{when:<20} {st.st_size:>9}  {p.name}")
            except Exception:
                lines.append(f"{'?':<20} {'?':>9}  {p.name}")
        if not files:
            lines.append("(nessun file)")
        self._report("Backup in dumps/", lines)

    def action_selftest(self) -> None:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            failures = run_selftest(echo=True)
        lines = buf.getvalue().splitlines()
        if failures == 0:
            self.log("self-test PASS")
            self._alert("Self-test", lines, "ok")
        else:
            self.log(f"self-test FAIL ({failures})")
            self._alert("Self-test fallito", lines, "error")

    def action_show_log(self) -> None:
        self._report("Log sessione", list(self.logs) or ["(nessun log)"])

    def action_guide(self) -> None:
        lines = [
            f"{C_CYAN2}{BOLD}MYKEY KILLER {VERSION} · {BRAND} - guida rapida{RESET}",
            f"{C_DIM}MyKey Killer · SRIX4K/ST25TB04K · creato da eli6{RESET}",
            "",
            f"{C_YEL}{BOLD}Flusso tipico{RESET}",
            " 1. C  Connetti / cambia backend  →  PC/SC (ACR122U)",
            " 2. L  Leggi tag (dump completo)  →  salva automaticamente in dumps/",
            " 3. A  Analisi legacy MyKey       →  credito, Lock ID, storico, verdetto",
            " 4. P  Patch credito              →  calcola anteprima, poi applica o salva offline",
            " 5. V  Verifica tag contro dump   →  controlla che i blocchi coincidano",
            "",
            f"{C_YEL}{BOLD}Navigazione{RESET}",
            "  ↑ ↓ / PgUp PgDn / Home End  muovi la selezione o scorri i report",
            "  Invio                       esegue la voce selezionata / conferma nei dialoghi",
            "  Esc                         annulla il dialogo o torna al menu",
            "  Nei moduli: Tab/↑↓ cambia campo, ←→ sposta il cursore, Backspace cancella",
            "",
            f"{C_YEL}{BOLD}Scorciatoie menu principale{RESET}",
            "  L leggi tutto · R leggi intervallo · F carica file · S salva dump",
            "  A analisi · M mappa · K checksum · D diff · E encoding credito",
            "  P patch (calcola) · W applica patch · O patch offline · B scrivi blocco",
            "  V verifica · T ripristina · J tear plan",
            "  C connetti · I info · N disconnetti · U backup · G log · H guida · Q esci",
            "",
            f"{C_RED}{BOLD}Sicurezza{RESET}",
            "  - Prima di ogni scrittura: dump completo, backup e verifica readback.",
            "  - Se il Lock ID è attivo (block 0x05 low byte 0x7F e CRC credito non valido)",
            "    la patch legacy viene rifiutata: non tentare scritture alla cieca.",
            "  - I dump restano in dumps/ (ignorata da git): non committare chiavi o dump.",
            "  - Su macchine o chiavi di terzi: solo lettura.",
            "",
            f"{C_DIM}Tasti nei dialoghi: Invio/Esc chiudono i report; Y/N rispondono alle conferme.{RESET}",
        ]
        self._report("Guida rapida", lines)

    def action_exit(self) -> None:
        self.running = False

    # ---- loop principale ----
    def _run_item(self, item: MenuItem) -> None:
        self.toast = None
        try:
            item.action()
        except KeyboardInterrupt:
            raise
        except BackendError as ex:
            self.log(f"ERRORE BACKEND: {ex}")
            self._alert("Errore backend", str(ex), "error")
        except Exception as ex:
            self.log(f"ERRORE: {ex}")
            self._alert("Errore", f"{type(ex).__name__}: {ex}", "error")

    def handle_main_key(self, key: str) -> None:
        n = len(self.flat)
        if key == "up":
            self.sel = (self.sel - 1) % n
            self.toast = None
        elif key == "down":
            self.sel = (self.sel + 1) % n
            self.toast = None
        elif key == "pgup":
            self.sel = max(0, self.sel - 6)
        elif key == "pgdn":
            self.sel = min(n - 1, self.sel + 6)
        elif key == "home":
            self.sel = 0
        elif key == "end":
            self.sel = n - 1
        elif key == "enter":
            self._run_item(self.flat[self.sel])
        elif key == "esc":
            self.toast = None
        elif len(key) == 1:
            k = key.lower()
            if k == "q":
                self.action_exit()
                return
            for i, it in enumerate(self.flat):
                if it.hotkey and it.hotkey.lower() == k:
                    self.sel = i
                    self._run_item(it)
                    return

    # ---- animazioni ----
    def _poll_key(self, timeout: float = 0.08) -> str | None:
        poll = getattr(self.keys, "poll_key", None)
        if poll is None:
            return None
        try:
            return poll(timeout)
        except KeyboardInterrupt:
            raise
        except Exception:
            return None

    def _sleep_poll(self, delay: float) -> str | None:
        end = time.monotonic() + delay
        while True:
            remaining = end - time.monotonic()
            if remaining <= 0:
                return None
            key = self._poll_key(min(0.04, remaining))
            if key is not None:
                return key

    def _splash(self) -> None:
        if not self.animate:
            return
        w, h = self.term.size()
        frames = art.splash_frames(w, h)
        for fr in frames:
            self.term.frame(fr)
            key = self._sleep_poll(art.SPLASH_DELAY)
            if key is not None and key not in ("ctrl-c",):
                return

    def _wait_key_animated(self) -> str | None:
        while self.running:
            key = self._poll_key(0.08)
            if key is not None:
                return key
            self.tick += 1
            self._draw_main()
        return None

    def run(self) -> int:
        self.term.enter()
        try:
            self.log(f"MyKey Killer {VERSION} · {BRAND} avviato")
            while self.running:
                self._draw_main()
                if self.animate:
                    try:
                        key = self._wait_key_animated()
                    except EOFError:
                        break
                    if key is None:
                        break
                else:
                    try:
                        key = self._read_key()
                    except EOFError:
                        break
                if key == "ctrl-c":
                    break
                self.handle_main_key(key)
                self.tick += 1
        except KeyboardInterrupt:
            pass
        finally:
            self._close_backend()
            self.term.leave()
        return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="mykey-killer --tui", description=f"TUI interattiva MyKey Killer {VERSION} · {BRAND}")
    ap.add_argument("--version", action="version", version=f"MyKey Killer {VERSION} · {BRAND}")
    ap.add_argument("--file", default=None, help="dump JSON/BIN da caricare all'avvio")
    ap.add_argument("--check", action="store_true", help="verifica rendering TUI senza terminale interattivo")
    ap.add_argument("--no-anim", action="store_true", help="disattiva le animazioni")
    args = ap.parse_args(argv)

    if args.check:
        term = FakeTerminal()
        keys = ScriptedKeys(["q"])
        app = TuiApp(term, keys, animate=False)
        if args.file:
            app.load_file(args.file)
        app.run()
        assert term.frames, "nessun frame renderizzato"
        ok = "MYKEY KILLER" in term.last and "LETTURA" in term.last
        print(f"TUI {'OK' if ok else 'FAIL'} (frame={len(term.frames)}, size={term.width}x{term.height}, VERSION={VERSION}, {BRAND})")
        return 0 if ok else 1

    if not sys.stdin.isatty() or not sys.stdout.isatty():
        print("TUI richiede un terminale interattivo (stdin/stdout tty).")
        return 2
    term = Terminal()
    keys = make_key_reader()
    app = TuiApp(term, keys, animate=False if args.no_anim else None)
    if args.file:
        app.load_file(args.file)
    try:
        return app.run()
    finally:
        if isinstance(keys, PosixKeys):
            keys.close()


if __name__ == "__main__":
    raise SystemExit(main())
