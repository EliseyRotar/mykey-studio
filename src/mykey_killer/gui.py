"""GUI MyKey Killer (CustomTkinter con fallback Tkinter/ttk).

Avvio:
  python mikav5_gui.py [--file dump.json] [--selftest] [--check]
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import pathlib
import queue
import threading
import traceback
from collections.abc import Callable

try:
    import customtkinter as ctk

    HAVE_CTK = True
except Exception:  # pragma: no cover - fallback senza CustomTkinter
    ctk = None
    HAVE_CTK = False

import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from mykey_killer import BRAND, VERSION
from mykey_killer.backends import (
    BackendError,
    FileBackend,
    TagBackend,
    get_backend,
    read_full_dump,
)
from mykey_killer.core import (
    SRIX4K_BLOCKS,
    Dump,
    annotate_block,
    apply_plan_to_dump,
    infer_uid,
    load_dump,
    mikai_analyze,
    mikai_plan_credit,
    parse_hex,
    role_for,
    run_selftest,
    save_dump,
)

# ------------------------------------------------------------------ adattatori UI


class TextArea:
    """Area di testo con scrollbar propria (tk.Text + scrollbar).

    Sostituisce CTkTextbox, il cui loop interno `_check_if_scrollbars_needed`
    in CustomTkinter 6.0.0 solleva eccezioni nel callback `after` su Python
    3.14 (grid della scrollbar -> _apply_argument_scaling).
    """

    def __init__(self, parent: tk.Misc, height: int = 8, **kw: object):
        if HAVE_CTK:
            self.frame = ctk.CTkFrame(parent, fg_color=("#ffffff", "#1f1f1f"), corner_radius=6)
            bg, fg, sel = "#1f1f1f", "#e6e6e6", "#264f78"
            text_kw: dict = {
                "height": height, "wrap": "word", "relief": "flat", "borderwidth": 0,
                "highlightthickness": 0, "bg": bg, "fg": fg, "insertbackground": fg,
                "selectbackground": sel, "padx": 6, "pady": 6, "font": ("Consolas", 10),
                "undo": False,
            }
            for key in ("state", "wrap"):
                if key in kw:
                    text_kw[key] = kw[key]
            self._text = tk.Text(self.frame, **text_kw)
            self._scroll = ctk.CTkScrollbar(
                self.frame, command=self._text.yview,
                fg_color="transparent",
                button_color=("#3a7ebf", "#3a7ebf"),
                button_hover_color=("#4a8ed0", "#4a8ed0"),
            )
            self._text.configure(yscrollcommand=self._scroll.set)
            self._text.pack(side="left", fill="both", expand=True, padx=(6, 0), pady=6)
            self._scroll.pack(side="right", fill="y", padx=(2, 4), pady=6)
        else:
            self.frame = ttk.Frame(parent)
            self._text = tk.Text(self.frame, height=height, wrap="word", relief="sunken", borderwidth=1, **kw)
            self._scroll = ttk.Scrollbar(self.frame, orient="vertical", command=self._text.yview)
            self._text.configure(yscrollcommand=self._scroll.set)
            self._text.pack(side="left", fill="both", expand=True)
            self._scroll.pack(side="right", fill="y")

    # geometria delegata al frame contenitore
    def pack(self, **kw: object) -> None:
        self.frame.pack(**kw)

    def grid(self, **kw: object) -> None:
        self.frame.grid(**kw)

    def place(self, **kw: object) -> None:
        self.frame.place(**kw)

    def pack_forget(self) -> None:
        self.frame.pack_forget()

    def grid_forget(self) -> None:
        self.frame.grid_forget()

    # API minimale di tk.Text / CTkTextbox usata dalla GUI
    def insert(self, index: str, text: str, *tags: str) -> None:
        self._text.insert(index, text, *tags)
        self._text.see("end")

    def delete(self, start: str, end: str | None = None) -> None:
        self._text.delete(start, end)

    def see(self, index: str) -> None:
        self._text.see(index)

    def configure(self, **kw: object) -> None:
        self._text.configure(**kw)

    def yview(self, *args: object) -> object:
        return self._text.yview(*args)

    def bind(self, *args: object, **kw: object) -> object:
        return self._text.bind(*args, **kw)

    def focus_set(self) -> None:
        self._text.focus_set()

    def winfo_exists(self) -> bool:
        return bool(self._text.winfo_exists())


class Widgets:
    """Piccolo strato di compatibilita' tra CustomTkinter e Tkinter/ttk."""

    def __init__(self, root: tk.Misc):
        self.root = root
        self.bg = "#1f1f1f" if HAVE_CTK else root.cget("bg")
        self.fg = "#e6e6e6" if HAVE_CTK else "black"

    def frame(self, parent: tk.Misc, **kw) -> tk.Misc:
        if HAVE_CTK:
            return ctk.CTkFrame(parent, **kw)
        return ttk.Frame(parent, **kw)

    def label(self, parent: tk.Misc, text: str = "", **kw) -> tk.Misc:
        if HAVE_CTK:
            return ctk.CTkLabel(parent, text=text, anchor="w", **kw)
        return ttk.Label(parent, text=text, **kw)

    def button(self, parent: tk.Misc, text: str, command: Callable[[], None], **kw) -> tk.Misc:
        if HAVE_CTK:
            return ctk.CTkButton(parent, text=text, command=command, **kw)
        return ttk.Button(parent, text=text, command=command, **kw)

    def entry(self, parent: tk.Misc, textvariable: tk.StringVar, **kw) -> tk.Misc:
        if HAVE_CTK:
            return ctk.CTkEntry(parent, textvariable=textvariable, **kw)
        return ttk.Entry(parent, textvariable=textvariable, **kw)

    def option(self, parent: tk.Misc, var: tk.StringVar, values: list[str], command=None, **kw) -> tk.Misc:
        if HAVE_CTK:
            w = ctk.CTkOptionMenu(parent, values=values, variable=var, command=command, **kw)
            return w
        w = ttk.Combobox(parent, textvariable=var, values=values, state="readonly", **kw)
        if command:
            w.bind("<<ComboboxSelected>>", lambda _e: command(var.get()))
        return w

    def textbox(self, parent: tk.Misc, height: int = 8, **kw: object) -> TextArea:
        return TextArea(parent, height=height, **kw)

    def set_text(self, widget: TextArea, text: str) -> None:
        widget.delete("1.0", "end")
        widget.insert("1.0", text)
        try:
            widget.see("end")
        except Exception:
            pass

    def notebook(self, parent: tk.Misc) -> ttk.Notebook:
        return ttk.Notebook(parent)

    def tree(self, parent: tk.Misc, columns: list[str], widths: dict[str, int]) -> ttk.Treeview:
        tv = ttk.Treeview(parent, columns=columns, show="headings", selectmode="browse")
        for c in columns:
            tv.heading(c, text=c)
            tv.column(c, width=widths.get(c, 90), anchor="w", stretch=False)
        return tv


def eur_text_to_cents(text: str) -> int:
    s = text.strip().replace("EUR", "").replace("eur", "").replace(",", ".").strip()
    if not s:
        raise ValueError("valore vuoto")
    return round(float(s) * 100)


def parse_date_text(text: str) -> dt.date:
    s = text.strip()
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d/%m/%y"):
        try:
            return dt.datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    raise ValueError(f"data non valida: {text!r} (usa AAAA-MM-GG oppure GG/MM/AAAA)")


# ------------------------------------------------------------------ GUI


class Mikav5GUI:
    def __init__(self, root: tk.Tk, initial_file: str | None = None):
        self.root = root
        self.root.title(f"MyKey Killer {VERSION} · {BRAND} - MyKey Coges / ACR122U")
        self.root.geometry("1320x880")
        self.w = Widgets(root)
        self.initial_file = initial_file

        self.backend: TagBackend | None = None
        self.dump: Dump | None = None
        self.analysis: dict | None = None
        self.plan: dict | None = None
        self.busy = False
        self.q: queue.Queue[tuple] = queue.Queue()

        self.backend_var = tk.StringVar(value="pcsc")
        self.reader_var = tk.StringVar(value="0")
        self.path_var = tk.StringVar(value=initial_file or "")
        self.popup_var = tk.StringVar(value="popup")
        self.pm3_var = tk.StringVar(value="pm3")
        self.port_var = tk.StringVar(value="")
        self.start_var = tk.StringVar(value="0")
        self.count_var = tk.StringVar(value="128")
        self.status_var = tk.StringVar(value="Pronto")

        self.credit_var = tk.StringVar(value="0.00")
        self.credit_date_var = tk.StringVar(value=dt.date.today().isoformat())
        self.write_block_var = tk.StringVar(value="5")
        self.write_hex_var = tk.StringVar(value="")
        self.backup_dir_var = tk.StringVar(value="dumps")

        self._build_ui()
        self._sync_backend_controls()
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        self.root.after(100, self._drain)
        if initial_file:
            self.root.after(150, lambda: self.load_file(initial_file))

    # ---- costruzione ----
    def _build_ui(self) -> None:
        w = self.w
        top = w.frame(self.root)
        top.pack(fill="x", padx=8, pady=(8, 4))

        w.label(top, "Backend").grid(row=0, column=0, padx=4, pady=2, sticky="w")
        w.option(top, self.backend_var, ["pcsc", "libnfc", "pm3", "file"], command=lambda _v: self._sync_backend_controls()).grid(row=0, column=1, padx=4, pady=2, sticky="w")
        w.label(top, "Reader idx").grid(row=0, column=2, padx=4, pady=2, sticky="w")
        self._reader_entry = w.entry(top, self.reader_var, width=5)
        self._reader_entry.grid(row=0, column=3, padx=4, pady=2, sticky="w")
        w.label(top, "File / pm3").grid(row=0, column=4, padx=4, pady=2, sticky="w")
        self._path_entry = w.entry(top, self.path_var, width=56)
        self._path_entry.grid(row=0, column=5, padx=4, pady=2, sticky="we")
        self._browse_btn = w.button(top, "Sfoglia...", self.choose_file)
        self._browse_btn.grid(row=0, column=6, padx=4, pady=2)
        w.button(top, "Connetti", self.connect).grid(row=0, column=7, padx=4, pady=2)
        w.button(top, "Disconnetti", self.disconnect).grid(row=0, column=8, padx=4, pady=2)
        top.grid_columnconfigure(5, weight=1)

        mid = w.frame(self.root)
        mid.pack(fill="both", expand=True, padx=8, pady=4)

        left = w.frame(mid)
        left.pack(side="left", fill="both", expand=True)
        bar = w.frame(left)
        bar.pack(fill="x")
        w.label(bar, "Blocchi (start)").pack(side="left", padx=2)
        w.entry(bar, self.start_var, width=5).pack(side="left", padx=2)
        w.label(bar, "count").pack(side="left", padx=2)
        w.entry(bar, self.count_var, width=5).pack(side="left", padx=2)
        w.button(bar, "Leggi tag", self.read_card).pack(side="left", padx=2)
        w.button(bar, "Carica dump", lambda: self.load_file(self.path_var.get())).pack(side="left", padx=2)
        w.button(bar, "Salva dump", self.save_current_dump).pack(side="left", padx=2)

        cols = ["Block", "Hex", "Role", "Note"]
        self.tree = w.tree(left, cols, {"Block": 55, "Hex": 85, "Role": 170, "Note": 560})
        self.tree.pack(fill="both", expand=True, pady=(4, 0))
        ysb = ttk.Scrollbar(left, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscroll=ysb.set)
        ysb.pack(side="right", fill="y")

        right = w.frame(mid)
        right.pack(side="right", fill="both", padx=(8, 0))
        nb = w.notebook(right)
        nb.pack(fill="both", expand=True)
        self.nb = nb

        self.tab_credit = w.frame(nb)
        self.tab_write = w.frame(nb)
        self.tab_backup = w.frame(nb)
        self.tab_log = w.frame(nb)
        nb.add(self.tab_credit, text="Credito")
        nb.add(self.tab_write, text="Scrittura")
        nb.add(self.tab_backup, text="Backup/Restore")
        nb.add(self.tab_log, text="Log")
        self._build_credit_tab(self.tab_credit)
        self._build_write_tab(self.tab_write)
        self._build_backup_tab(self.tab_backup)

        self.log_box = w.textbox(self.tab_log, height=20)
        self.log_box.pack(fill="both", expand=True, padx=6, pady=6)

        bott = w.frame(self.root)
        bott.pack(fill="x", padx=8, pady=(0, 8))
        w.label(bott, "", textvariable=self.status_var).pack(side="left", padx=4)
        w.label(bott, f"MyKey Killer {VERSION} · {BRAND}").pack(side="right", padx=4)

    def _build_credit_tab(self, parent: tk.Misc) -> None:
        w = self.w
        info = w.frame(parent)
        info.pack(fill="x", padx=6, pady=6)
        w.label(info, "Analisi dump").pack(anchor="w")
        self.analysis_box = w.textbox(info, height=13)
        self.analysis_box.pack(fill="x", pady=4)

        form = w.frame(parent)
        form.pack(fill="x", padx=6, pady=6)
        w.label(form, "Nuovo credito EUR").grid(row=0, column=0, padx=4, pady=2, sticky="w")
        w.entry(form, self.credit_var, width=12).grid(row=0, column=1, padx=4, pady=2, sticky="w")
        w.label(form, "Data (AAAA-MM-GG)").grid(row=0, column=2, padx=4, pady=2, sticky="w")
        w.entry(form, self.credit_date_var, width=12).grid(row=0, column=3, padx=4, pady=2, sticky="w")
        btns = w.frame(form)
        btns.grid(row=1, column=0, columnspan=4, sticky="w", pady=4)
        w.button(btns, "Calcola patch", self.calc_patch).pack(side="left", padx=4)
        w.button(btns, "Applica al tag", self.apply_patch).pack(side="left", padx=4)
        w.button(btns, "Salva patched offline", self.save_patch_offline).pack(side="left", padx=4)

        self.plan_box = w.textbox(parent, height=11)
        self.plan_box.pack(fill="both", expand=True, padx=6, pady=6)

    def _build_write_tab(self, parent: tk.Misc) -> None:
        w = self.w
        f = w.frame(parent)
        f.pack(fill="x", padx=6, pady=6)
        w.label(f, "Blocco").grid(row=0, column=0, padx=4, pady=4, sticky="w")
        w.entry(f, self.write_block_var, width=8).grid(row=0, column=1, padx=4, pady=4, sticky="w")
        w.label(f, "Hex 4 byte").grid(row=0, column=2, padx=4, pady=4, sticky="w")
        w.entry(f, self.write_hex_var, width=14).grid(row=0, column=3, padx=4, pady=4, sticky="w")
        w.button(f, "Scrivi blocco", self.write_block).grid(row=0, column=4, padx=6, pady=4)
        w.label(f, "Legge il blocco, salva backup, scrive e verifica readback.").grid(row=1, column=0, columnspan=5, sticky="w", padx=4, pady=4)

    def _build_backup_tab(self, parent: tk.Misc) -> None:
        w = self.w
        f = w.frame(parent)
        f.pack(fill="x", padx=6, pady=6)
        w.label(f, "Cartella backup").grid(row=0, column=0, padx=4, pady=4, sticky="w")
        w.entry(f, self.backup_dir_var, width=28).grid(row=0, column=1, padx=4, pady=4, sticky="w")
        w.button(f, "Aggiorna elenco", self.refresh_backups).grid(row=0, column=2, padx=4, pady=4)
        self.backup_list = tk.Listbox(f, height=12, width=52)
        self.backup_list.grid(row=1, column=0, columnspan=3, padx=4, pady=4, sticky="we")
        w.button(f, "Carica selezionato", self.load_selected_dump).grid(row=2, column=0, padx=4, pady=4)
        w.button(f, "Ripristina selezionato", self.restore_selected).grid(row=2, column=1, padx=4, pady=4)

    # ---- helpers ----
    @staticmethod
    def _set_widget_state(widget: object, enabled: bool) -> None:
        try:
            widget.configure(state="normal" if enabled else "disabled")  # type: ignore[attr-defined]
        except Exception:
            pass

    def _sync_backend_controls(self) -> None:
        name = self.backend_var.get()
        self._set_widget_state(getattr(self, "_reader_entry", None), name == "pcsc")
        self._set_widget_state(getattr(self, "_path_entry", None), name == "file")
        self._set_widget_state(getattr(self, "_browse_btn", None), name == "file")

    def _append_log(self, msg: str) -> None:
        ts = dt.datetime.now().strftime("%H:%M:%S")
        line = f"[{ts}] {msg}\n"
        try:
            self.log_box.insert("end", line)
            self.log_box.see("end")
        except Exception:
            pass

    def log(self, msg: str) -> None:
        self.q.put(("log", msg))

    def _set_status(self, msg: str) -> None:
        self.status_var.set(msg)

    def _drain(self) -> None:
        try:
            while True:
                kind, payload = self.q.get_nowait()
                if kind == "log":
                    self._append_log(str(payload))
                elif kind == "done":
                    fn, res = payload
                    self.busy = False
                    self._set_status("Pronto")
                    fn(res)
                elif kind == "error":
                    self.busy = False
                    self._set_status("Errore")
                    self._append_log("ERRORE: " + str(payload))
        except queue.Empty:
            pass
        self.root.after(100, self._drain)

    def _bg(self, fn: Callable[[], object], on_done: Callable[[object], None] | None = None) -> None:
        if self.busy:
            self._append_log("operazione in corso, attendere")
            return
        self.busy = True
        self._set_status("Lavoro in corso...")

        def runner() -> None:
            try:
                res = fn()
                self.q.put(("done", (on_done or (lambda _r: None), res)))
            except Exception as ex:
                detail = traceback.format_exc(limit=3) if not isinstance(ex, (BackendError, ValueError)) else ""
                self.q.put(("error", f"{ex}" + (("\n" + detail) if detail else "")))

        threading.Thread(target=runner, daemon=True).start()

    def choose_file(self) -> None:
        p = filedialog.askopenfilename(title="Dump JSON/BIN", filetypes=[("Dump", "*.json *.bin"), ("Tutti", "*.*")])
        if p:
            self.path_var.set(p)

    # ---- connessione ----
    def _open_backend(self, name: str, path: str | None, reader_idx: int) -> TagBackend:
        if name == "file":
            if not path:
                raise BackendError("backend=file richiede un file di dump")
            return FileBackend(path)
        if name == "pcsc":
            return get_backend("pcsc", reader_index=reader_idx)
        if name == "libnfc":
            return get_backend("libnfc")
        if name == "pm3":
            return get_backend("pm3", pm3_path=self.pm3_var.get().strip() or "pm3", port=self.port_var.get().strip() or None)
        raise BackendError(f"backend sconosciuto: {name}")

    def connect(self) -> None:
        name = self.backend_var.get()
        path = self.path_var.get().strip() or None
        try:
            idx = int(self.reader_var.get() or "0")
        except ValueError:
            idx = 0
        if self.backend is not None:
            self.disconnect()

        def job() -> dict:
            b = self._open_backend(name, path, idx)
            info = b.info()
            uid = ""
            try:
                uid = b.get_uid()
            except Exception as ex:
                uid = f"ERRORE: {ex}"
            return {"backend": b, "info": info, "uid": uid}

        self._bg(job, self._on_connected)

    def _on_connected(self, res: dict) -> None:
        self.backend = res["backend"]
        self._append_log(f"connesso: {json.dumps(res['info'], ensure_ascii=False)}")
        self._append_log(f"UID: {res['uid']}")
        if isinstance(self.backend, FileBackend):
            self._load_dump_into_view(self.backend.dump)

    def disconnect(self) -> None:
        if self.backend is not None:
            try:
                self.backend.close()
            except Exception:
                pass
            self.backend = None
            self._append_log("disconnesso")

    # ---- lettura ----
    def read_card(self) -> None:
        if self.backend is None:
            self._append_log("nessun backend connesso")
            return
        try:
            start = int(self.start_var.get(), 0)
            count = int(self.count_var.get(), 0)
        except ValueError:
            self._append_log("start/count non validi")
            return
        if not (0 <= start < SRIX4K_BLOCKS) or count <= 0:
            self._append_log(f"start/count fuori range (start 0..{SRIX4K_BLOCKS - 1}, count > 0)")
            return
        blocks = list(range(start, min(start + count, SRIX4K_BLOCKS)))
        b = self.backend

        def job() -> Dump:
            return read_full_dump(b, blocks, echo=False)

        self._bg(job, self._on_dump)

    def _on_dump(self, d: Dump) -> None:
        if d.uid == "UNKNOWN" and 0 in d.blocks and 1 in d.blocks:
            d.uid = infer_uid(d)
        self._load_dump_into_view(d, keep_plan=False)

    def _load_dump_into_view(self, d: Dump, keep_plan: bool = True) -> None:
        self.dump = d
        if not keep_plan:
            self.plan = None
        an = mikai_analyze(d)
        self.analysis = an
        self._populate_tree(d, an)
        self._update_analysis(d, an)

    def _legacy_extras(self, an: dict | None, d: Dump) -> dict[int, str]:
        extra: dict[int, str] = {}
        if not an or not an.get("available"):
            return extra
        if an.get("credit_ok"):
            extra[0x21] = f"credito={an['credit_cents']} cent ({an['credit_eur']})"
        if an.get("prev_cents") is not None:
            extra[0x23] = f"credito precedente={an['prev_cents']} cent"
        for t in an.get("transactions", []):
            mark = ">" if t.get("current") else " "
            extra[0x34 + t["slot"]] = (
                f"{mark} txn {t['day']:02d}/{t['month']:02d}/{t['year']:04d} {t['credit_cents']} cent"
            )
        if an.get("tx_pointer") is not None:
            extra[0x3C] = f"ptr slot={an['tx_pointer']}"
        return extra

    def _populate_tree(self, d: Dump, an: dict | None = None) -> None:
        for i in self.tree.get_children():
            self.tree.delete(i)
        if an is None:
            an = self.analysis if (self.dump is d and self.analysis) else mikai_analyze(d)
        extras = self._legacy_extras(an, d)
        for idx in sorted(d.blocks):
            role, _conf, note = role_for(idx)
            extra = annotate_block(idx, d.block_bytes(idx), d)
            full = note + ((" | " + extra) if extra else "")
            if idx in extras:
                full = extras[idx] + " | " + full
            self.tree.insert("", "end", values=(f"{idx:03d}", d.blocks[idx], role, full))

    def _update_analysis(self, d: Dump, an: dict | None = None) -> None:
        if an is None:
            an = self.analysis if (self.dump is d and self.analysis) else mikai_analyze(d)
        self.analysis = an
        lines = [f"UID: {d.uid}  chip: {d.chip}  blocchi: {len(d.blocks)}"]
        if not an.get("available"):
            lines.append(f"legacy: non disponibile ({an.get('note')})")
        else:
            lines.append(f"uid usato: {an['uid_int']} ({an['uid_source']})")
            lines.append(f"vendor: {an['vendor']}  otp: {an['otp']}  session_key: {an['session_key']}")
            lines.append(f"keyid: {an.get('keyid')}  keyid_ok={an.get('keyid_ok')}")
            if an.get("credit_ok"):
                lines.append(
                    f"credito: {an['credit_cents']} cent ({an['credit_eur']}) da {an['credit_source']}  "
                    f"mismatch={an['credit_mismatch']}"
                )
            else:
                lines.append(f"credito: NON decodificabile (raw 0x21={an['credit_0x21']['raw']})")
                if an.get("lockid_active") and an.get("history_credit_cents") is not None:
                    lines.append(
                        f"credito da storico 0x34-0x3B (sola lettura): {an['history_credit_cents']} cent "
                        f"({an['history_credit_eur']}) da {an['history_credit_source']}"
                    )
            if an.get("prev_cents") is not None:
                lines.append(f"credito precedente: {an['prev_cents']} cent ({an['prev_eur']})")
            lines.append(f"lockid marker: {an['lockid_marker']}  lockid attivo: {an['lockid_active']}")
            for t in an.get("transactions", []):
                mark = ">" if t.get("current") else " "
                lines.append(
                    f" {mark} slot {t['slot']} {t['block']}: {t['day']:02d}/{t['month']:02d}/{t['year']:04d} "
                    f"{t['credit_cents']} cent"
                )
            if an.get("block_checks"):
                bc = an["block_checks"]
                lines.append(f"checksum blocchi APP: {bc['ok']}/{bc['total']}")
            lines.append(f"VERDETTO: {an['verdict']}")
            if an.get("credit_ok"):
                self.credit_var.set(f"{an['credit_cents'] / 100:.2f}")
        self.w.set_text(self.analysis_box, "\n".join(lines))
        self.w.set_text(self.plan_box, "")

    def save_current_dump(self) -> None:
        if not self.dump:
            self._append_log("nessun dump caricato")
            return
        p = filedialog.asksaveasfilename(title="Salva dump", defaultextension=".json", filetypes=[("Dump JSON", "*.json")])
        if not p:
            return
        base = pathlib.Path(p).with_suffix("")
        try:
            jp, bp = save_dump(self.dump, base)
        except Exception as ex:
            self._append_log(f"salvataggio fallito: {ex}")
            return
        self._append_log(f"salvato {jp} e {bp}")

    def load_file(self, path: str | None) -> None:
        if not path:
            self._append_log("indicare un file di dump")
            return
        try:
            d = load_dump(pathlib.Path(path))
        except Exception as ex:
            self._append_log(f"caricamento fallito: {ex}")
            return
        if d.uid == "UNKNOWN" and 0 in d.blocks and 1 in d.blocks:
            d.uid = infer_uid(d)
        self._append_log(f"dump caricato: {path} UID={d.uid} blocchi={len(d.blocks)}")
        self._load_dump_into_view(d)

    # ---- credito legacy ----
    def calc_patch(self) -> None:
        if not self.dump:
            self._append_log("nessun dump caricato")
            return
        try:
            cents = eur_text_to_cents(self.credit_var.get())
            date = parse_date_text(self.credit_date_var.get())
            plan = mikai_plan_credit(self.dump, cents, day=date.day, month=date.month, year=date.year % 100)
        except Exception as ex:
            self.w.set_text(self.plan_box, f"ERRORE: {ex}")
            self._append_log(f"calcolo patch fallito: {ex}")
            return
        self.plan = plan
        lines = [
            (
                f"PATCH CREDITO LEGACY: {plan['old_credit_cents']} -> {plan['new_credit_cents']} cent "
                f"({plan['old_credit_eur']} -> {plan['new_credit_eur']})"
            ),
            f"uid={plan['uid']} session_key={plan['session_key']} slot={plan['slot']} data={plan['date']}",
            "BLOCCO | OLD      | NEW",
        ]
        for ch in plan["changes"]:
            lines.append(f"0x{ch['block']:02X}   | {ch['old']:<8} | {ch['new']}")
        self.w.set_text(self.plan_box, "\n".join(lines))

    def apply_patch(self) -> None:
        if self.backend is None or isinstance(self.backend, FileBackend):
            self._append_log("applica al tag richiede un backend hardware connesso")
            return
        if not self.plan or not self.dump:
            self._append_log("prima calcola la patch")
            return
        if not messagebox.askyesno("Conferma", f"Scrivere {len(self.plan['blocks'])} blocchi sul tag {self.dump.uid}?"):
            return
        plan = self.plan
        d = self.dump
        b = self.backend
        backup_dir = pathlib.Path(self.backup_dir_var.get() or "dumps")

        def job() -> dict:
            ts = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
            backup_dir.mkdir(parents=True, exist_ok=True)
            idxs = sorted(int(k) for k in plan["blocks"])
            # rilegge il tag: verifica UID e che i blocchi da modificare siano quelli su cui
            # e' stato calcolato il piano, poi salva il backup completo (0-127) dal tag
            tag_uid = ""
            try:
                tag_uid = b.get_uid().upper()
            except Exception:
                tag_uid = "UNKNOWN"
            if d.uid.upper() not in ("UNKNOWN", "") and tag_uid != "UNKNOWN" and tag_uid != d.uid.upper():
                return {"written": [], "errors": [f"UID mismatch: atteso {d.uid} letto {tag_uid}; scrittura annullata"],
                        "backup": "", "post": "", "aborted": True}
            pre = read_full_dump(b, list(range(SRIX4K_BLOCKS)), echo=False)
            if pre.uid == "UNKNOWN":
                pre.uid = d.uid
            pre_path, _ = save_dump(pre, backup_dir / f"prepatch_{pre.uid}_{ts}")
            stale = []
            for idx in idxs:
                cur = b.read_block(idx)
                if cur.hex().upper() != d.blocks.get(idx, "").upper():
                    stale.append(f"block 0x{idx:02X} diverso dal dump ({cur.hex().upper()})")
            if stale:
                return {"written": [], "errors": ["piano non piu' valido, tag cambiato: " + "; ".join(stale)],
                        "backup": str(pre_path), "post": "", "aborted": True}
            written = []
            errors = []
            for idx in idxs:
                data = bytes.fromhex(plan["blocks"][idx])
                try:
                    b.write_block(idx, data)
                    rb = b.read_block(idx)
                    if rb == data:
                        written.append(idx)
                    else:
                        errors.append(f"block 0x{idx:02X} readback {rb.hex().upper()}")
                        break
                except Exception as ex:
                    errors.append(f"block 0x{idx:02X}: {ex}")
                    break
            post = read_full_dump(b, list(range(SRIX4K_BLOCKS)), echo=False)
            post.uid = pre.uid
            post.meta["patch"] = {
                "old_credit_cents": plan["old_credit_cents"],
                "new_credit_cents": plan["new_credit_cents"],
                "errors": errors,
            }
            post_path, _ = save_dump(post, backup_dir / f"postpatch_{pre.uid}_{ts}")
            return {"written": written, "errors": errors, "backup": str(pre_path), "post": str(post_path), "aborted": False}

        self._bg(job, self._on_patch_applied)

    def _on_patch_applied(self, res: dict) -> None:
        self._append_log(f"patch applicata: scritti={res['written']} errori={len(res['errors'])}")
        for e in res["errors"]:
            self._append_log("  " + e)
        if res["backup"]:
            self._append_log(f"backup={res['backup']}")
        if res["post"]:
            self._append_log(f"post={res['post']}")
        if self.dump and self.plan and res["written"]:
            for idx in res["written"]:
                self.dump.set_block(idx, bytes.fromhex(self.plan["blocks"][idx]))
            if not res["errors"]:
                self.plan = None
            self.analysis = mikai_analyze(self.dump)
            self._populate_tree(self.dump, self.analysis)
            self._update_analysis(self.dump, self.analysis)

    def save_patch_offline(self) -> None:
        if not self.dump:
            self._append_log("nessun dump caricato")
            return
        if not self.plan:
            self.calc_patch()
        if not self.plan:
            return
        out = apply_plan_to_dump(self.dump, self.plan)
        p = filedialog.asksaveasfilename(title="Salva dump patchato", defaultextension=".json", filetypes=[("Dump JSON", "*.json")])
        if not p:
            return
        jp, bp = save_dump(out, pathlib.Path(p).with_suffix(""))
        self._append_log(f"patch offline salvata: {jp} e {bp}")

    # ---- scrittura singolo blocco ----
    def write_block(self) -> None:
        if self.backend is None or isinstance(self.backend, FileBackend):
            self._append_log("serve un backend hardware connesso")
            return
        try:
            block = int(self.write_block_var.get(), 0)
            if not (0 <= block < SRIX4K_BLOCKS):
                raise ValueError(f"blocco fuori range 0..{SRIX4K_BLOCKS - 1}")
            data = parse_hex(self.write_hex_var.get())
            if len(data) != 4:
                raise ValueError("servono 4 byte hex")
        except Exception as ex:
            self._append_log(f"parametri non validi: {ex}")
            return
        if not messagebox.askyesno("Conferma", f"Scrivere blocco {block} = {data.hex().upper()}?"):
            return
        b = self.backend
        backup_dir = pathlib.Path(self.backup_dir_var.get() or "dumps")

        def job() -> dict:
            ts = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
            backup_dir.mkdir(parents=True, exist_ok=True)
            old = b.read_block(block)
            bk_dump = read_full_dump(b, list(range(SRIX4K_BLOCKS)), echo=False)
            if bk_dump.uid == "UNKNOWN":
                bk_dump.uid = self.dump.uid if self.dump else "UNKNOWN"
            jp, _ = save_dump(bk_dump, backup_dir / f"prewrite_{bk_dump.uid}_{ts}")
            b.write_block(block, data)
            rb = b.read_block(block)
            return {"block": block, "old": old.hex().upper(), "new": data.hex().upper(), "rb": rb.hex().upper(), "ok": rb == data, "backup": str(jp)}

        self._bg(job, self._on_write_done)

    def _on_write_done(self, res: dict) -> None:
        self._append_log(
            f"write block {res['block']}: {res['old']} -> {res['new']} readback={res['rb']} ok={res['ok']} backup={res['backup']}"
        )
        if self.dump and res["ok"]:
            self.dump.set_block(res["block"], bytes.fromhex(res["new"]))
            self._populate_tree(self.dump)
            self._update_analysis(self.dump)

    # ---- backup / restore ----
    def refresh_backups(self) -> None:
        d = pathlib.Path(self.backup_dir_var.get() or "dumps")
        self.backup_list.delete(0, "end")
        if not d.exists():
            return
        files = sorted(d.glob("*.json"))
        self._backup_files = files
        for f in files:
            self.backup_list.insert("end", f.name)

    def _selected_backup(self) -> pathlib.Path | None:
        sel = self.backup_list.curselection()
        if not sel:
            return None
        files = getattr(self, "_backup_files", [])
        if sel[0] < len(files):
            return files[sel[0]]
        return None

    def load_selected_dump(self) -> None:
        p = self._selected_backup()
        if p:
            self.load_file(str(p))

    def restore_selected(self) -> None:
        p = self._selected_backup()
        if not p:
            self._append_log("seleziona un backup")
            return
        if self.backend is None or isinstance(self.backend, FileBackend):
            self._append_log("serve un backend hardware connesso")
            return
        if not messagebox.askyesno("Conferma", f"Ripristinare i blocchi del dump {p.name} sul tag?"):
            return
        b = self.backend
        ref = load_dump(p)
        blocks = sorted(ref.blocks.keys())
        backup_dir = pathlib.Path(self.backup_dir_var.get() or "dumps")

        def job() -> dict:
            ts = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
            backup_dir.mkdir(parents=True, exist_ok=True)
            tag_uid = ""
            try:
                tag_uid = b.get_uid().upper()
            except Exception:
                tag_uid = "UNKNOWN"
            if ref.uid.upper() not in ("UNKNOWN", "") and tag_uid != "UNKNOWN" and tag_uid != ref.uid.upper():
                return {"written": [], "errors": [f"UID mismatch: atteso {ref.uid} letto {tag_uid}; ripristino annullato"], "backup": ""}
            pre = read_full_dump(b, list(range(SRIX4K_BLOCKS)), echo=False)
            if pre.uid == "UNKNOWN":
                pre.uid = ref.uid
            pre_path, _ = save_dump(pre, backup_dir / f"prerestore_{pre.uid}_{ts}")
            written = []
            errors = []
            for blk in blocks:
                want = ref.block_bytes(blk)
                cur = b.read_block(blk)
                if cur == want:
                    continue
                try:
                    b.write_block(blk, want)
                    rb = b.read_block(blk)
                    if rb == want:
                        written.append(blk)
                    else:
                        errors.append(f"block {blk}: readback {rb.hex().upper()} != {want.hex().upper()}")
                        break
                except Exception as ex:
                    errors.append(f"block {blk}: {ex}")
                    break
            return {"written": written, "errors": errors, "backup": str(pre_path)}

        self._bg(job, self._on_restored)

    def _on_restored(self, res: dict) -> None:
        self._append_log(f"restore: scritti {len(res['written'])} blocchi, errori={len(res['errors'])} backup={res['backup']}")
        for e in res["errors"]:
            self._append_log("  " + e)

    def _on_close(self) -> None:
        self.disconnect()
        self.root.destroy()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="mikav5_gui", description="MyKey Killer GUI")
    ap.add_argument("--version", action="version", version=f"MyKey Killer {VERSION} · {BRAND}")
    ap.add_argument("--file", default=None, help="dump JSON/BIN da caricare all'avvio")
    ap.add_argument("--selftest", action="store_true", help="esegue selftest algoritmo legacy")
    ap.add_argument("--check", action="store_true", help="verifica costruzione UI ed esce")
    args = ap.parse_args(argv)

    if args.selftest:
        return 0 if run_selftest(echo=True) == 0 else 1

    if HAVE_CTK:
        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("blue")
        root = ctk.CTk()
    else:
        root = tk.Tk()
        try:
            ttk.Style().theme_use("clam")
        except Exception:
            pass

    Mikav5GUI(root, initial_file=args.file)
    if args.check:
        root.update_idletasks()
        print(f"GUI OK ({'customtkinter' if HAVE_CTK else 'tkinter'}), VERSION={VERSION}, {BRAND}")
        root.destroy()
        return 0
    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
