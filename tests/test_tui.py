from __future__ import annotations

import datetime as dt

import pytest

from mykey_killer import launcher, tui
from mykey_killer.backends import BackendError, FileBackend, TagBackend
from mykey_killer.core import build_selftest_dump, load_dump, save_dump
from mykey_killer.tui import (
    FakeTerminal,
    ScriptedKeys,
    TuiApp,
    fit,
    parse_date_text,
    parse_eur_text,
    parse_int_text,
    strip_ansi,
    vis_len,
    wrap_text,
)


class FakeHW(TagBackend):
    name = "fake"

    def __init__(self, dump):
        self.dump = dump
        self.uid = dump.uid
        self.closed = False
        self.writes: list[tuple[int, str]] = []

    def get_uid(self) -> str:
        return self.uid

    def read_block(self, block: int) -> bytes:
        if block not in self.dump.blocks:
            raise BackendError(f"blocco {block} non leggibile")
        return self.dump.block_bytes(block)

    def write_block(self, block: int, data: bytes) -> None:
        self.dump.set_block(block, data)
        self.writes.append((block, data.hex().upper()))

    def info(self) -> dict:
        return {"backend": "fake", "uid": self.uid, "blocchi": len(self.dump.blocks)}

    def close(self) -> None:
        self.closed = True


def _app(tmp_path, keys: list[str], width: int = 108, height: int = 30):
    term = FakeTerminal(width, height)
    key_reader = ScriptedKeys(list(keys))
    app = TuiApp(term, key_reader, root=tmp_path)
    return app, term, key_reader


def _push(app, *keys: str) -> None:
    app.keys.keys.extend(keys)


def _write_file(tmp_path, name: str = "ref"):
    d = build_selftest_dump()
    jp, bp = save_dump(d, tmp_path / name)
    return d, jp, bp


# ------------------------------------------------------------------ helper testo


def test_ansi_helpers():
    raw = f"{tui.C_CYAN}{tui.BOLD}ciao{tui.RESET}"
    assert strip_ansi(raw) == "ciao"
    assert vis_len(raw) == 4
    assert strip_ansi(fit(raw, 8)) == "ciao    "
    assert vis_len(fit(raw, 2)) == 2
    assert fit("abcdef", 3) == "abc"
    assert fit("abc", 0) == ""


def test_wrap_text():
    lines = wrap_text("uno due tre quattro cinque sei", 12)
    assert all(len(x) <= 12 for x in lines)
    assert " ".join(lines) == "uno due tre quattro cinque sei"
    assert wrap_text("", 20) == [""]
    assert len(wrap_text("a b\nc d", 3)) >= 2


# ------------------------------------------------------------------ arte / animazioni


def test_tui_art_logo_and_key():
    assert len(tui.art.big_title("MYKEY KILLER")) == 5
    assert all(len(x) <= 80 for x in tui.art.big_title("MYKEY KILLER"))
    title = tui.art.big_title_ansi("MYKEY KILLER", tick=2, shine=10)
    assert len(title) == 5 and all(vis_len(x) > 0 for x in title)
    assert strip_ansi(tui.art.gradient_text("CIAO", phase=1)) == "CIAO"
    key = tui.art.render_key(0)
    assert key and any("█" in strip_ansi(x) for x in key)
    assert tui.art.render_key(1) != tui.art.render_key(0)
    key3d = tui.art.render_key3d(0.0, 40, 12)
    assert len(key3d) == 12 and all(vis_len(x) <= 40 for x in key3d)
    assert "\n".join(strip_ansi(x) for x in key3d).strip()
    assert tui.art.render_key3d(0.7, 40, 12) != key3d
    ascii_key = tui.art.render_ascii_coges_key(0.0, 34, 14)
    assert len(ascii_key) == 14 and all(vis_len(x) <= 34 for x in ascii_key)
    assert tui.art.render_ascii_coges_key(0.8, 34, 14) != ascii_key
    assert not hasattr(tui.art, "render_ascii_skull")
    assert not hasattr(tui.art, "render_skull")
    hdr = tui.art.launcher_header(3, 100)
    assert any("█" in strip_ansi(x) or "▄" in strip_ansi(x) for x in hdr)
    glitched = tui.art.glitch(key, 9)
    assert len(glitched) == len(key)


def test_tui_opening_frames_sizes():
    for w, h in ((80, 24), (96, 32), (120, 40)):
        frames = tui.art.opening_frames(w, h)
        assert len(frames) == tui.art.OPENING_FRAME_COUNT
        for fr in frames:
            assert len(fr) == h
            assert all(vis_len(x) <= w for x in fr)
            assert "\ufffd" not in "\n".join(fr)
    final = "\n".join(strip_ansi(x) for x in tui.art.opening_frames(116, 34)[-1])
    assert "SRIX4K / ST25TB04K" in final
    assert "fatto da eli6" in final and "by eli6" in final
    assert "PREMI INVIO PER APRIRE" in final
    assert "S K U L L" not in final and "C O G E S   K E Y" not in final
    assert all(ord(ch) < 128 for ch in final)
    title_rows = tui.art.big_title_ascii_rows("MYKEY KILLER")
    assert all(row in final for row in title_rows)
    first = "\n".join(strip_ansi(x) for x in tui.art.opening_frames(80, 24)[0])
    final_80 = "\n".join(strip_ansi(x) for x in tui.art.opening_frames(80, 24)[-1])
    assert first != final_80
    assert "PREMI INVIO PER APRIRE" not in first
    assert "PREMI INVIO PER APRIRE" in final_80
    assert tui.art.opening_frame(80, 24, 0) != tui.art.opening_frame(80, 24, 8)
    assert tui.art.opening_frame(80, 24, 8) != tui.art.opening_frame(80, 24, 16)


def test_tui_loading_frames_sizes():
    for w, h in ((80, 24), (116, 34)):
        frames = tui.art.loading_frames(w, h)
        assert len(frames) == tui.art.LOADING_FRAME_COUNT
        for fr in frames:
            assert len(fr) == h
            assert all(vis_len(x) <= w for x in fr)
            assert "\ufffd" not in "\n".join(fr)
    text = "\n".join(strip_ansi(x) for x in tui.art.loading_frames(80, 24)[-1])
    assert "MYKEY KILLER" in text and "100%" in text and "SPACE per saltare" in text


def test_tui_centered_layouts():
    for w, h in ((80, 24), (116, 34)):
        opening = tui.art.opening_frames(w, h)[-1]
        for line in opening:
            plain = strip_ansi(line)
            if any(key in plain for key in ("fatto da eli6", "SRIX4K / ST25TB04K", "PREMI INVIO PER APRIRE", *tui.art.big_title_ascii_rows("MYKEY KILLER"))):
                lead = len(plain) - len(plain.lstrip())
                trail = len(plain) - len(plain.rstrip())
                assert abs(lead - trail) <= 1, (w, h, lead, trail, plain)
        key_lines = [
            strip_ansi(x)
            for x in tui.art.render_ascii_coges_key(0.0, 46, 14)
            if strip_ansi(x).strip()
        ]
        if key_lines:
            cols = [len(ln) - len(ln.lstrip()) for ln in key_lines]
            right = [len(ln) - len(ln.rstrip()) for ln in key_lines]
            left_edge = min(cols)
            right_edge = min(right)
            assert abs(left_edge - right_edge) <= 1
        for frame in (tui.art.loading_frames(w, h)[-1], launcher.render_launcher(0, w, h)):
            for line in frame:
                plain = strip_ansi(line)
                if not plain.strip():
                    continue
                lead = len(plain) - len(plain.lstrip())
                trail = len(plain) - len(plain.rstrip())
                assert abs(lead - trail) <= 1, (w, h, lead, trail, plain)


def test_tui_opening_skip_space():
    class AnimTerm(FakeTerminal):
        animated = True

    term = AnimTerm(80, 24)
    keys = ScriptedKeys([" "])
    assert launcher.play_opening(term, keys, animate=True, delay=0.0) == "open"
    assert len(term.frames) < tui.art.OPENING_FRAME_COUNT
    assert "PREMI INVIO PER APRIRE" not in term.last
    term_enter = AnimTerm(80, 24)
    assert launcher.play_opening(term_enter, ScriptedKeys(["enter"]), animate=True, delay=0.0) == "open"
    assert len(term_enter.frames) == 1
    term_prompt = AnimTerm(80, 24)
    assert launcher.play_opening(term_prompt, ScriptedKeys(["x"] * 14 + ["enter"]), animate=True, delay=0.0) == "open"
    assert "PREMI INVIO PER APRIRE" in term_prompt.last
    term_quit = AnimTerm(80, 24)
    assert launcher.play_opening(term_quit, ScriptedKeys(["esc"]), animate=True, delay=0.0) == "quit"
    term2 = AnimTerm(80, 24)
    assert launcher.play_loading(term2, ScriptedKeys([" "]), animate=True, delay=0.0) is True
    assert len(term2.frames) < tui.art.LOADING_FRAME_COUNT


def test_tui_splash_and_tick_animation(tmp_path):
    term = FakeTerminal(108, 30)
    app = TuiApp(term, ScriptedKeys([]), animate=True)
    app._sleep_poll = lambda delay: None  # type: ignore[method-assign]
    app._splash()
    assert len(term.frames) == tui.art.OPENING_FRAME_COUNT
    app0, _term, _keys = _app(tmp_path, [])
    a = app0.render(tick=0)
    b = app0.render(tick=5)
    assert len(a) == len(b) == 30
    assert all(vis_len(x) == 108 for x in a)
    assert a == b


def test_tui_static_default_no_continuous_animation():
    term = FakeTerminal()
    term.animated = True
    app = TuiApp(term, ScriptedKeys([]))
    assert app.animate is False
    assert TuiApp(term, ScriptedKeys([]), animate=True).animate is True
    app0 = TuiApp(FakeTerminal(108, 30), ScriptedKeys([]))
    a = app0.render(tick=0)
    b = app0.render(tick=7)
    assert a == b


def test_parse_eur_text():
    assert parse_eur_text("12,50") == 1250
    assert parse_eur_text("3.00") == 300
    assert parse_eur_text("€ 1,00") == 100
    assert parse_eur_text("0") == 0
    with pytest.raises(ValueError):
        parse_eur_text("")
    with pytest.raises(ValueError):
        parse_eur_text("abc")
    with pytest.raises(ValueError):
        parse_eur_text("-1")


def test_parse_date_text():
    assert parse_date_text("24/12/2026") == dt.date(2026, 12, 24)
    assert parse_date_text("2026-12-24") == dt.date(2026, 12, 24)
    assert parse_date_text("1.2.2026") == dt.date(2026, 2, 1)
    with pytest.raises(ValueError):
        parse_date_text("domani")


def test_parse_int_text():
    assert parse_int_text("0x21", "blocco") == 33
    assert parse_int_text(" 42 ") == 42
    with pytest.raises(ValueError):
        parse_int_text("", "blocco")
    with pytest.raises(ValueError):
        parse_int_text("zz", "blocco")


# ------------------------------------------------------------------ rendering


def test_render_main_menu(tmp_path):
    app, _term, _keys = _app(tmp_path, [])
    lines = [strip_ansi(x) for x in app.render()]
    joined = "\n".join(lines)
    assert len(lines) == 30
    assert all(len(x) == 108 for x in lines)
    assert "MYKEY KILLER" in joined
    assert "by eli6" in joined
    assert "MENU  1/" in joined
    assert "LETTURA" in joined and "ANALISI" in joined
    assert "SCRITTURA" in joined and "BACKEND" in joined
    assert "STATO" in joined and "ANTEPRIMA" in joined and "LOG" in joined
    assert "non connesso" in joined
    app.sel = len(app.flat) - 1
    joined_end = "\n".join(strip_ansi(x) for x in app.render())
    assert "SISTEMA" in joined_end and "Esci" in joined_end
    assert "LETTURA" not in joined_end


def test_render_with_dump(tmp_path):
    app, _term, _keys = _app(tmp_path, [])
    app._set_dump(build_selftest_dump(), "selftest")
    joined = "\n".join(strip_ansi(x) for x in app.render())
    assert "128 blocchi" in joined
    assert "0.00 EUR (0 cent)" in joined
    assert "D0021F673CB26556" in joined
    assert "Anteprima analisi" in joined


def test_render_small_and_24_rows(tmp_path):
    app, _term, _keys = _app(tmp_path, [], width=60, height=20)
    out = app.render()
    assert "Terminale troppo piccolo" in strip_ansi("\n".join(out))
    app, _term, _keys = _app(tmp_path, [], width=80, height=24)
    lines = app.render()
    assert len(lines) == 24
    assert all(vis_len(x) <= 80 for x in lines)
    app, _term, _keys = _app(tmp_path, [], width=116, height=34)
    lines = app.render()
    assert len(lines) == 34
    assert all(vis_len(x) <= 116 for x in lines)
    text = "\n".join(strip_ansi(x) for x in lines)
    assert "MYKEY KILLER" in text and "STATO" in text and "ANTEPRIMA" in text


def test_navigation_keys(tmp_path):
    app, _term, _keys = _app(tmp_path, [])
    n = len(app.flat)
    app.handle_main_key("down")
    assert app.sel == 1
    app.handle_main_key("up")
    assert app.sel == 0
    app.handle_main_key("up")
    assert app.sel == n - 1
    app.handle_main_key("home")
    assert app.sel == 0
    app.handle_main_key("pgdn")
    assert app.sel == min(n - 1, 6)
    app.handle_main_key("pgup")
    assert app.sel == 0
    app.handle_main_key("end")
    assert app.sel == n - 1
    app.toast = ("info", "x")
    app.handle_main_key("esc")
    assert app.toast is None


def test_hotkey_exit(tmp_path):
    app, _term, _keys = _app(tmp_path, [])
    app.handle_main_key("q")
    assert app.running is False


# ------------------------------------------------------------------ dialoghi


def test_report_scroll_and_close(tmp_path):
    app, term, _keys = _app(tmp_path, ["down", "pgdn", "end", "home", "pgup", "up", "enter"])
    app._report("Titolo", [f"riga {i}" for i in range(120)])
    assert len(term.frames) == 7
    assert "Titolo" in strip_ansi(term.frames[-1])
    assert "righe" in strip_ansi(term.frames[-1])


def test_choice_navigation(tmp_path):
    app, _term, _keys = _app(tmp_path, ["down", "down", "up", "enter"])
    opts = [("a", "desc a"), ("b", "desc b"), ("c", "desc c")]
    assert app._choice("Scegli", opts) == 1
    app.keys.keys = ["2"]
    assert app._choice("Scegli", opts) == 1
    app.keys.keys = ["esc"]
    assert app._choice("Scegli", opts) is None
    app.keys.keys = ["end", "enter"]
    assert app._choice("Scegli", opts, start=0) == 2
    app.keys.keys = ["home", "enter"]
    assert app._choice("Scegli", opts) == 0


def test_form_editing(tmp_path):
    app, _term, _keys = _app(
        tmp_path,
        ["backspace", "X", "left", "left", "Y", "enter"],
    )
    res = app._form("Modulo", [("Campo", "abc")], desc="prova")
    assert res == ["aYbX"]


def test_form_multi_field_and_validate(tmp_path):
    app, _term, _keys = _app(tmp_path, ["enter", "down", "x", "enter"])
    seen: list[list[str]] = []

    def validate(vals: list[str]) -> str | None:
        seen.append(list(vals))
        return None if len(vals[1]) == 2 else "serve almeno 2 caratteri"

    res = app._form("Modulo", [("A", "1"), ("B", "k")], validate=validate)
    assert res == ["1", "kx"]
    assert seen == [["1", "k"], ["1", "kx"]]

    app.keys.keys = ["backspace", "z", "y", "enter"]
    res = app._form("Modulo", [("A", "k"), ("B", "1")], validate=lambda v: "lungo" if len(v[0]) < 2 else None)
    assert res == ["zy", "1"]


def test_confirm(tmp_path):
    app, _term, _keys = _app(tmp_path, ["y"])
    assert app._confirm("Sicuro?", "procedo") is True
    app.keys.keys = ["n"]
    assert app._confirm("Sicuro?", "procedo") is False
    app.keys.keys = ["enter"]
    assert app._confirm("Sicuro?", "procedo", default_yes=False) is False
    app.keys.keys = ["enter"]
    assert app._confirm("Sicuro?", "procedo", default_yes=True) is True
    app.keys.keys = ["left", "enter"]
    assert app._confirm("Sicuro?", "procedo", default_yes=False) is True
    app.keys.keys = ["esc"]
    assert app._confirm("Sicuro?", "procedo", default_yes=True) is False


def test_pick_file_and_folders(tmp_path):
    (tmp_path / "sub").mkdir()
    _, jp, _ = _write_file(tmp_path, "a")
    _write_file(tmp_path, "b")
    (tmp_path / "note.txt").write_text("x", encoding="utf-8")

    app, _term, _keys = _app(tmp_path, ["down", "down", "down", "enter"])
    picked = app._pick_file("Scegli", start=tmp_path)
    assert picked == jp

    app.keys.keys = ["down", "enter", "backspace", "down", "down", "down", "down", "enter"]
    picked = app._pick_file("Scegli", start=tmp_path)
    assert picked is not None and picked.suffix == ".bin"

    app.keys.keys = ["esc"]
    assert app._pick_file("Scegli", start=tmp_path) is None


# ------------------------------------------------------------------ stato dump


def test_load_and_save_dump(tmp_path):
    d, jp, _bp = _write_file(tmp_path, "carico")
    app, _term, _keys = _app(tmp_path, [])
    assert app.load_file(jp) is True
    assert app.dump is not None and app.dump.uid == d.uid
    assert app.analysis is not None and app.analysis["available"] is True
    assert app.load_file(tmp_path / "manca.json") is False
    assert app.toast[0] == "error"

    base = tmp_path / "copia"
    app._report = lambda *a, **k: None  # type: ignore[method-assign]
    app._form = lambda *a, **k: [str(base)]  # type: ignore[method-assign]
    app.action_save()
    assert base.with_suffix(".json").exists()
    assert base.with_suffix(".bin").exists()


def test_action_analysis_report(tmp_path):
    app, _term, _keys = _app(tmp_path, ["enter"])
    app._set_dump(build_selftest_dump(), "selftest")
    report = app._legacy_lines(app.analysis)
    text = strip_ansi("\n".join(report))
    assert "Session key     : 0xA5639618" in text
    assert "Credito         : 0.00 EUR (0 cent)" in text
    assert "Lock ID attivo  : no" in text
    assert "VERDETTO:" in text


def test_action_map_checksum_guide(tmp_path):
    app, _term, _keys = _app(tmp_path, [])
    app._set_dump(build_selftest_dump(), "selftest")

    frames: list[list[str]] = []
    app._report = lambda title, lines, level="info": frames.append([title, *lines])  # type: ignore[method-assign]

    app.action_analysis()
    assert "Analisi legacy MyKey" in frames[-1][0]
    app.action_map()
    assert "Mappa blocchi" in frames[-1][0]
    assert "006" in strip_ansi("\n".join(frames[-1]))
    app.action_checksum()
    assert "Checksum" in frames[-1][0]
    app.action_guide()
    assert "Guida rapida" in frames[-1][0]
    app.action_show_log()
    assert "Log sessione" in frames[-1][0]
    app.action_selftest()
    assert "Self-test" in frames[-1][0]
    assert app.logs


def test_action_encode_credit(tmp_path):
    app, _term, _keys = _app(tmp_path, [])
    frames: list[list[str]] = []
    app._report = lambda title, lines, level="info": frames.append([title, *lines])  # type: ignore[method-assign]
    app.keys.keys = ["1", "backspace" * 4, "1", "2", "3", "4", "enter"]
    app.action_encode_credit()
    assert "Credito codificato" in frames[-1][0]
    assert any("hex" in strip_ansi(x) for x in frames[-1])


def test_action_diff(tmp_path):
    d = build_selftest_dump()
    dumps = tmp_path / "dd"
    save_dump(d, dumps / "a")
    d.set_block(6, bytes.fromhex("11223344"))
    save_dump(d, dumps / "b")
    for p in dumps.glob("*.bin"):
        p.unlink()
    app, _term, _keys = _app(tmp_path, [])
    frames: list[list[str]] = []
    app._report = lambda title, lines, level="info": frames.append([title, *lines])  # type: ignore[method-assign]
    app.dump_dir = dumps
    app.keys.keys = ["down", "enter", "down", "down", "enter"]
    app.action_diff()
    assert "Diff dump" in frames[-1][0]
    text = strip_ansi("\n".join(frames[-1]))
    assert "006" in text
    assert "Blocchi diversi: 1" in text


def test_action_tearplan(tmp_path):
    app, _term, _keys = _app(tmp_path, [])
    frames: list[list[str]] = []
    app._report = lambda title, lines, level="info": frames.append([title, *lines])  # type: ignore[method-assign]
    app.keys.keys = ["enter", "enter", "1"]
    app.action_tearplan()
    assert "Tear plan" in frames[-1][0]
    assert len(frames[-1]) > 3


# ------------------------------------------------------------------ hardware finto


def test_read_full_saves_dump(tmp_path):
    app, _term, _keys = _app(tmp_path, [])
    src = build_selftest_dump()
    hw = FakeHW(build_selftest_dump())
    app.backend = hw
    app.backend_kind = "pcsc"
    frames: list[tuple[str, list[str], str]] = []
    app._report = lambda title, lines, level="info": frames.append((title, list(lines), level))  # type: ignore[method-assign]
    app._progress = lambda title, fn: fn()  # type: ignore[method-assign]
    app.action_read_full()
    assert app.dump is not None and len(app.dump.blocks) == 128
    assert app.dump.uid == src.uid
    saved = list((tmp_path / "dumps").glob("tag_*.json"))
    assert saved, "dump non salvato in dumps/"
    loaded = load_dump(saved[0])
    assert len(loaded.blocks) == 128
    assert frames[-1][2] == "ok"


def test_patch_apply_on_fake_tag(tmp_path):
    app, _term, _keys = _app(tmp_path, [])
    hw = FakeHW(build_selftest_dump())
    app.backend = hw
    app.backend_kind = "pcsc"
    app._set_dump(build_selftest_dump(), "selftest")
    app._progress = lambda title, fn: fn()  # type: ignore[method-assign]
    frames: list[tuple[str, list[str], str]] = []
    app._report = lambda title, lines, level="info": frames.append((title, list(lines), level))  # type: ignore[method-assign]
    app._choice = lambda *a, **k: 2  # type: ignore[method-assign]
    app._form = lambda *a, **k: ["12,34", "24/12/2026"]  # type: ignore[method-assign]
    app._confirm = lambda *a, **k: True  # type: ignore[method-assign]
    app.action_patch_preview()
    assert app.plan is not None
    assert app.plan["new_credit_cents"] == 1234
    assert hw.writes == []
    app.action_patch_apply()
    assert hw.writes, "nessuna scrittura sul tag finto"
    assert app.dump is not None
    assert app.analysis is not None
    assert app.analysis["credit_cents"] == 1234
    assert app.plan is None
    assert frames[-1][2] == "ok"
    assert list((tmp_path / "dumps").glob("prepatch_*.json"))
    assert list((tmp_path / "dumps").glob("postpatch_*.json"))


def test_patch_refused_without_valid_credit(tmp_path):
    app, _term, _keys = _app(tmp_path, [])
    d = build_selftest_dump()
    d.blocks[0x21] = "DEADBEEF"
    d.blocks[0x25] = "DEADBEEF"
    d.blocks[0x05] = "0000007F"
    app._set_dump(d, "lockid")
    assert app.analysis["lockid_active"] is True
    frames: list[tuple[str, str]] = []
    app._report = lambda title, lines, level="info": frames.append((title, level))  # type: ignore[method-assign]
    app._make_plan()
    assert app.plan is None
    assert frames and frames[-1][1] == "error"


def test_patch_offline_flow(tmp_path):
    app, _term, _keys = _app(tmp_path, [])
    app._set_dump(build_selftest_dump(), "selftest")
    app._progress = lambda title, fn: fn()  # type: ignore[method-assign]
    frames: list[tuple[str, str]] = []
    app._report = lambda title, lines, level="info": frames.append((title, level))  # type: ignore[method-assign]
    app._form = lambda *a, **k: ["5,00", "01/02/2027"] if k.get("desc", "").startswith("Calcola") else [str(tmp_path / "off")]  # type: ignore[method-assign]
    app.action_patch_offline()
    out = load_dump(tmp_path / "off.json")
    assert out.blocks[0x21] != build_selftest_dump().blocks[0x21]
    from mykey_killer.core import mikai_analyze

    an = mikai_analyze(out)
    assert an["available"] and an["credit_ok"]
    assert an["credit_cents"] == 500
    assert frames[-1][1] == "ok"


def test_write_block_flow(tmp_path):
    app, _term, _keys = _app(tmp_path, [])
    hw = FakeHW(build_selftest_dump())
    app.backend = hw
    app.backend_kind = "pcsc"
    app._set_dump(build_selftest_dump(), "selftest")
    app._progress = lambda title, fn: fn()  # type: ignore[method-assign]
    frames: list[tuple[str, str]] = []
    app._report = lambda title, lines, level="info": frames.append((title, level))  # type: ignore[method-assign]
    app._confirm = lambda *a, **k: True  # type: ignore[method-assign]

    def form(*a, **k):
        return ["6", "AABBCCDD"]

    app._form = form  # type: ignore[method-assign]
    app.action_write_block()
    assert hw.writes[-1] == (6, "AABBCCDD")
    assert app.dump is not None and app.dump.blocks[6] == "AABBCCDD"
    assert frames[-1][1] == "ok"
    assert list((tmp_path / "dumps").glob("prewrite_*.json"))
    assert list((tmp_path / "dumps").glob("postwrite_*.json"))


def test_verify_and_restore_on_fake_tag(tmp_path):
    app, _term, _keys = _app(tmp_path, [])
    ref = build_selftest_dump()
    hw_dump = build_selftest_dump()
    hw_dump.set_block(6, bytes.fromhex("00000000"))
    hw = FakeHW(hw_dump)
    app.backend = hw
    app.backend_kind = "pcsc"
    app._set_dump(build_selftest_dump(), "selftest")
    app._progress = lambda title, fn: fn()  # type: ignore[method-assign]
    frames: list[tuple[str, list[str], str]] = []
    app._report = lambda title, lines, level="info": frames.append((title, list(lines), level))  # type: ignore[method-assign]

    app._choice = lambda *a, **k: 0  # type: ignore[method-assign]
    app._form = lambda *a, **k: ["0-31"]  # type: ignore[method-assign]
    app.action_verify()
    text = strip_ansi("\n".join(frames[-1][1]))
    assert "diversi: 1" in text
    assert "block 006" in text
    assert frames[-1][2] == "warn"

    ref_path = tmp_path / "ref.json"
    save_dump(ref, tmp_path / "ref")
    app._confirm = lambda *a, **k: True  # type: ignore[method-assign]
    app.keys.keys = ["esc"]
    app._pick_file = lambda *a, **k: ref_path  # type: ignore[method-assign]
    app.action_restore()
    assert hw.dump.blocks[6] == ref.blocks[6]
    assert frames[-1][2] == "ok"
    assert list((tmp_path / "dumps").glob("prerestore_*.json"))


def test_verify_uid_mismatch_on_patch(tmp_path):
    app, _term, _keys = _app(tmp_path, [])
    hw_dump = build_selftest_dump()
    hw_dump.uid = "AA11BB22CC33DD44"
    hw = FakeHW(hw_dump)
    app.backend = hw
    app.backend_kind = "pcsc"
    app._set_dump(build_selftest_dump(), "selftest")
    app._progress = lambda title, fn: fn()  # type: ignore[method-assign]
    frames: list[tuple[str, str, str]] = []
    app._report = lambda title, lines, level="info": frames.append((title, str(lines), level))  # type: ignore[method-assign]
    app._choice = lambda *a, **k: 2  # type: ignore[method-assign]
    app._form = lambda *a, **k: ["1,00", "24/12/2026"]  # type: ignore[method-assign]
    app._confirm = lambda *a, **k: True  # type: ignore[method-assign]
    app.action_patch_preview()
    app.handle_main_key("w")
    assert hw.writes == []
    assert frames[-1][0] == "Errore backend"
    assert "UID mismatch" in frames[-1][1]
    assert frames[-1][2] == "error"


def test_action_connect_file_backend(tmp_path):
    d = build_selftest_dump()
    save_dump(d, tmp_path / "dumps" / "file")
    app, _term, _keys = _app(tmp_path, [])
    frames: list[tuple[str, list[str], str]] = []
    app._report = lambda title, lines, level="info": frames.append((title, list(lines), level))  # type: ignore[method-assign]
    app._progress = lambda title, fn: fn()  # type: ignore[method-assign]
    app._choice = lambda *a, **k: 3  # type: ignore[method-assign]
    app._pick_file = lambda *a, **k: app.pick  # type: ignore[method-assign]
    app.pick = tmp_path / "dumps" / "file.json"
    app.action_connect()
    assert isinstance(app.backend, FileBackend)
    assert app.dump is not None and app.dump.uid == d.uid
    assert frames[-1][2] == "ok"
    app.action_info()
    assert "Info lettore" in frames[-1][0]
    app.action_disconnect()
    assert app.backend is None


def test_action_require_dump_and_hw(tmp_path):
    app, _term, _keys = _app(tmp_path, [])
    frames: list[tuple[str, str]] = []
    app._report = lambda title, lines, level="info": frames.append((title, level))  # type: ignore[method-assign]
    app.action_analysis()
    assert frames[-1][1] == "warn"
    app.action_write_block()
    assert frames[-1][1] == "warn"
    app._set_dump(build_selftest_dump(), "selftest")
    app.action_write_block()
    assert frames[-1][1] == "warn"
    app.action_patch_apply()
    assert frames[-1][1] == "warn"
    app.action_disconnect()
    app.action_info()
    assert frames[-1][1] == "warn"


def test_action_list_backups(tmp_path):
    app, _term, _keys = _app(tmp_path, [])
    frames: list[tuple[str, list[str]]] = []
    app._report = lambda title, lines, level="info": frames.append((title, list(lines)))  # type: ignore[method-assign]
    app.action_list_backups()
    assert "inesistente" in "\n".join(frames[-1][1])
    save_dump(build_selftest_dump(), tmp_path / "dumps" / "x")
    app.action_list_backups()
    assert "x.json" in "\n".join(frames[-1][1])


def test_run_loop_scripted(tmp_path):
    app, term, _keys = _app(tmp_path, ["?", "enter", "h", "enter", "q"])
    rc = app.run()
    assert rc == 0
    assert term.active is False
    assert len(term.frames) >= 3
    assert any("Self-test" in f for f in term.frames)


def test_run_loop_handles_eof(tmp_path):
    app, term, _keys = _app(tmp_path, [])
    assert app.run() == 0
    assert term.active is False


def test_run_item_catches_errors(tmp_path):
    app, _term, _keys = _app(tmp_path, [])
    app._report = lambda *a, **k: None  # type: ignore[method-assign]
    item = tui.MenuItem("x", "boom", "d", lambda: (_ for _ in ()).throw(RuntimeError("kaboom")), "")
    app._run_item(item)
    assert any("kaboom" in x for x in app.logs)


def test_require_hw_rejects_file_backend(tmp_path):
    _, jp, _bp = _write_file(tmp_path, "f")
    app, _term, _keys = _app(tmp_path, [])
    app.backend = FileBackend(str(jp))
    app.backend_kind = "file"
    frames: list[tuple[str, str]] = []
    app._report = lambda title, lines, level="info": frames.append((title, level))  # type: ignore[method-assign]
    assert app._require_hw() is None
    assert frames[-1][0] == "Backend file"


def test_tui_check_and_version(capsys):
    assert tui.main(["--check"]) == 0
    out = capsys.readouterr().out
    assert "TUI OK" in out
    with pytest.raises(SystemExit):
        tui.main(["--version"])


def test_tui_check_with_file(capsys, tmp_path):
    _d, jp, _bp = _write_file(tmp_path, "f")
    assert tui.main(["--check", "--file", str(jp)]) == 0
    assert "TUI OK" in capsys.readouterr().out


def test_windows_key_table():
    assert tui._WIN_EXT_KEYS["H"] == "up"
    assert tui._WIN_EXT_KEYS["P"] == "down"


# ------------------------------------------------------------------ launcher


def test_render_launcher():
    lines = launcher.render_launcher(0, 100, 26, tick=3)
    text = "\n".join(strip_ansi(x) for x in lines)
    assert len(lines) == 26
    assert all(vis_len(x) <= 100 for x in lines)
    assert "MYKEY KILLER" in text and "by eli6" in text
    assert "TUI" in text and "Self-test" in text and "Esci" in text
    assert "GUI" not in text
    assert "GUI" not in "\n".join(strip_ansi(x) for x in launcher.render_launcher(0, 80, 24))
    assert "github.com/EliseyRotar/mykey-killer" in text
    small = [strip_ansi(x) for x in launcher.render_launcher(0, 80, 24)]
    assert len(small) == 24
    assert all(len(x) <= 80 for x in small)
    assert any("TUI" in x for x in small)
    big = [strip_ansi(x) for x in launcher.render_launcher(1, 110, 34, tick=5)]
    assert len(big) == 34 and all(len(x) <= 110 for x in big)
    assert any("MYKEY KILLER" in x for x in big)
    assert any("═" in x for x in big)


def test_launcher_modes_no_classic():
    keys = [m[0] for m in launcher.MODES]
    assert keys == ["tui", "selftest", "quit"]
    assert "gui" not in keys and "classic" not in keys
    assert all(len(m) == 4 for m in launcher.MODES)


def test_select_mode_scripted():
    term = FakeTerminal(100, 26)
    assert launcher.select_mode(term, ScriptedKeys(["enter"])) == "tui"
    assert launcher.select_mode(term, ScriptedKeys(["down", "enter"])) == "selftest"
    assert launcher.select_mode(term, ScriptedKeys(["down", "down", "enter"])) == "quit"
    assert launcher.select_mode(term, ScriptedKeys(["1"])) == "tui"
    assert launcher.select_mode(term, ScriptedKeys(["2"])) == "selftest"
    assert launcher.select_mode(term, ScriptedKeys(["3"])) == "quit"
    assert launcher.select_mode(term, ScriptedKeys(["t"])) == "tui"
    assert launcher.select_mode(term, ScriptedKeys(["s"])) == "selftest"
    assert launcher.select_mode(term, ScriptedKeys(["q"])) == "quit"
    assert launcher.select_mode(term, ScriptedKeys(["esc"])) == "quit"
    assert launcher.select_mode(term, ScriptedKeys(["up", "enter"])) == "quit"
    assert launcher.select_mode(term, ScriptedKeys(["end", "enter"])) == "quit"
    assert term.active is False


def test_select_mode_static():
    term = FakeTerminal(100, 26)
    assert launcher.select_mode(term, ScriptedKeys(["down", "enter"])) == "selftest"
    assert len(term.frames) == 2
    assert term.active is False


def test_select_mode_animated():
    class AnimTerm(FakeTerminal):
        animated = True

    term = AnimTerm(100, 26)
    assert launcher.select_mode(term, ScriptedKeys(["down", "enter"])) == "selftest"
    assert len(term.frames) == 2
    assert term.frames[0] != term.frames[1]
    assert "TUI" in term.frames[0] and "Self-test" in term.frames[0] and "Esci" in term.frames[0]
    assert term.active is False
    term_quit = AnimTerm(100, 26)
    assert launcher.select_mode(term_quit, ScriptedKeys(["esc"])) == "quit"
    assert term_quit.active is False


def test_run_interactive_flow(monkeypatch):
    class AnimTerm(FakeTerminal):
        animated = True

    called: list[str] = []
    monkeypatch.setattr(launcher, "dispatch_mode", lambda mode: called.append(mode) or 0)
    term = AnimTerm(80, 24)
    term.animated = True
    keys = ScriptedKeys([" ", "enter", " "])
    assert launcher.run_interactive(term, keys) == 0
    assert called == ["tui"]
    assert len(term.frames) >= 3
    assert term.active is False
    text = "\n".join(strip_ansi(x) for x in term.frames)
    assert "MYKEY KILLER" in text
    assert "TUI" in text and "Self-test" in text and "Esci" in text
    assert "CARICAMENTO" in text and "Inizializzazione terminale" in text
    menu = tui.TuiApp(FakeTerminal(80, 24), ScriptedKeys([]), animate=False).render()
    assert "LETTURA" in "\n".join(strip_ansi(x) for x in menu)


def test_no_old_branding_user_facing(tmp_path):
    from pathlib import Path

    readme = Path("README.md").read_text(encoding="utf-8")
    assert "MYKEY STUDIO" not in readme
    assert "mykey-studio" not in readme
    app, _term, _keys = _app(tmp_path, [], width=116, height=34)
    surfaces = [
        "\n".join(strip_ansi(x) for x in app.render()),
        "\n".join(strip_ansi(x) for x in launcher.render_launcher(0, 80, 24)),
        "\n".join(strip_ansi(x) for x in tui.art.opening_frames(80, 24)[-1]),
        "\n".join(strip_ansi(x) for x in tui.art.loading_frames(80, 24)[-1]),
    ]
    joined = "\n".join(surfaces)
    assert "MYKEY STUDIO" not in joined and "mykey-studio" not in joined
    assert "MYKEY KILLER" in joined and "MyKey Killer" in readme


def test_launcher_hidden_flags(capsys):
    assert launcher.main(["--no-anim", "--tui", "--check"]) == 0
    assert "TUI OK" in capsys.readouterr().out
    assert launcher.main(["--gui", "--check"]) == 0
    assert "GUI OK" in capsys.readouterr().out
    assert launcher.main(["--version"]) == 0
    out = capsys.readouterr().out
    assert "MyKey Killer" in out and "8.0.0" in out


def test_dispatch_modes(capsys):
    assert launcher.dispatch_mode("quit") == 0
    assert launcher.dispatch_mode("plain") == 0
    out = capsys.readouterr().out
    assert "Uso:" in out and "MyKey Killer" in out
    assert "GUI non e' piu' nel menu" in out
    assert launcher.dispatch_mode("classic") == 2
    assert launcher.dispatch_mode("selftest") == 0
    assert "SELFTEST: PASS" in capsys.readouterr().out
    assert launcher.dispatch_mode("sconosciuto") == 2
    assert launcher.dispatch_mode("tui") == 2
    assert "TUI richiede" in capsys.readouterr().out


def test_launcher_main_dispatch(capsys, monkeypatch):
    assert launcher.main([]) == 0
    out = capsys.readouterr().out
    assert "MyKey Killer" in out and "Uso:" in out

    assert launcher.main(["--tui", "--check"]) == 0
    assert "TUI OK" in capsys.readouterr().out

    assert launcher.main(["selftest"]) == 0
    assert "SELFTEST: PASS" in capsys.readouterr().out

    assert launcher.main(["--selftest"]) == 0
    assert "SELFTEST: PASS" in capsys.readouterr().out

    assert launcher.main(["--classic", "selftest"]) == 2
    assert "non riconosciuto" in capsys.readouterr().out

    assert launcher.main(["tui", "--check"]) == 0
    assert "TUI OK" in capsys.readouterr().out

    assert launcher.main(["gui", "--check"]) == 0
    assert "GUI OK" in capsys.readouterr().out

    assert launcher.main(["--version"]) == 0
    out = capsys.readouterr().out
    assert tui.VERSION in out and "MyKey Killer" in out and "by eli6" in out


def test_launcher_menu_dispatch(capsys, monkeypatch):
    monkeypatch.setattr(launcher, "select_mode", lambda: "selftest")
    assert launcher.main(["--menu"]) == 0
    assert "SELFTEST: PASS" in capsys.readouterr().out


def test_python_module_entry(capsys, monkeypatch):
    import runpy

    monkeypatch.setattr("sys.argv", ["mykey-killer"])
    with pytest.raises(SystemExit) as exc:
        runpy.run_module("mykey_killer", run_name="__main__")
    assert exc.value.code == 0
    assert "Uso:" in capsys.readouterr().out


def test_action_tearplan_invalid_params(tmp_path):
    app, _term, _keys = _app(tmp_path, [])
    alerts: list[tuple[str, str, str]] = []
    app._alert = lambda title, message, level="info": alerts.append((title, str(message), level))  # type: ignore[method-assign]
    app._form = lambda *a, **k: ["200", "800"]  # type: ignore[method-assign]
    app.action_tearplan()
    assert alerts and alerts[-1][2] == "error"
    assert "fuori range" in alerts[-1][1]


def test_patch_apply_aborts_if_tag_changed(tmp_path):
    app, _term, _keys = _app(tmp_path, [])
    hw = FakeHW(build_selftest_dump())
    app.backend = hw
    app.backend_kind = "pcsc"
    app._set_dump(build_selftest_dump(), "selftest")
    app._progress = lambda title, fn: fn()  # type: ignore[method-assign]
    frames: list[tuple[str, str, str]] = []
    app._alert = lambda title, lines, level="info": frames.append((title, str(lines), level))  # type: ignore[method-assign]
    app._confirm = lambda *a, **k: True  # type: ignore[method-assign]
    app._form = lambda *a, **k: ["5,00", "01/02/2027"]  # type: ignore[method-assign]
    app._choice = lambda *a, **k: 0  # type: ignore[method-assign]
    assert app._make_plan() is not None
    assert app.plan is not None
    hw.dump.set_block(0x21, b"\x00\x00\x00\x00")
    app._report = lambda title, lines, level="info": frames.append((title, str(lines), level))  # type: ignore[method-assign]
    with pytest.raises(BackendError, match="non piu' valido"):
        app.action_patch_apply()
    assert hw.writes == []


def test_write_block_backup_complete(tmp_path):
    app, _term, _keys = _app(tmp_path, [])
    hw = FakeHW(build_selftest_dump())
    app.backend = hw
    app.backend_kind = "pcsc"
    app._set_dump(build_selftest_dump(), "selftest")
    app._progress = lambda title, fn: fn()  # type: ignore[method-assign]
    app._alert = lambda *a, **k: None  # type: ignore[method-assign]
    app._confirm = lambda *a, **k: True  # type: ignore[method-assign]
    app._form = lambda *a, **k: ["7", "AABBCCDD"]  # type: ignore[method-assign]
    app.action_write_block()
    pre = sorted((tmp_path / "dumps").glob("prewrite_*.json"))
    assert pre
    d = load_dump(pre[0])
    assert len(d.blocks) == 128
    post = sorted((tmp_path / "dumps").glob("postwrite_*.json"))
    assert post and len(load_dump(post[0]).blocks) == 128


def test_select_mode_does_not_close_borrowed_keys(monkeypatch):
    closed: list[bool] = []

    class DummyKeys:
        def read_key(self):
            return "enter"

        def close(self):
            closed.append(True)

    monkeypatch.setattr(launcher, "PosixKeys", DummyKeys)
    term = FakeTerminal()
    owned = DummyKeys()
    assert launcher.select_mode(term, owned) == "tui"
    assert closed == []
    assert term.frames and term.active is False


def test_select_mode_closes_owned_keys(monkeypatch):
    closed: list[bool] = []

    class DummyKeys:
        def read_key(self):
            return "enter"

        def close(self):
            closed.append(True)

    monkeypatch.setattr(launcher, "PosixKeys", DummyKeys)
    monkeypatch.setattr(launcher, "make_key_reader", lambda: DummyKeys())
    term = FakeTerminal()
    assert launcher.select_mode(term, None) == "tui"
    assert closed == [True]


def test_action_wizard_flow(tmp_path):
    app, _term, _keys = _app(tmp_path, [])
    hw = FakeHW(build_selftest_dump())
    app.backend = hw
    app.backend_kind = "pcsc"
    app._progress = lambda title, fn: fn()  # type: ignore[method-assign]
    reports: list[tuple[str, str]] = []
    app._report = lambda title, lines, level="info": reports.append((title, level))  # type: ignore[method-assign]
    app._choice = lambda *a, **k: 2  # type: ignore[method-assign]
    app.action_wizard()
    assert app.dump is not None and len(app.dump.blocks) == 128
    assert app.analysis is not None and app.analysis["credit_ok"] is True
    titles = [t for t, _lvl in reports]
    assert any(t == "Lettura completata" for t in titles)
    assert any(str(t).startswith("Analisi legacy MyKey") for t in titles)
