from __future__ import annotations

import json

import pytest

from mykey_studio import cli
from mykey_studio.backends import BackendError
from mykey_studio.core import build_selftest_dump, load_dump, save_dump


def _write_selftest(tmp_path):
    d = build_selftest_dump()
    jp, bp = save_dump(d, tmp_path / "selftest")
    return d, jp, bp


def test_cli_selftest(capsys):
    assert cli.main(["selftest"]) == 0
    out = capsys.readouterr().out
    assert "SELFTEST: PASS" in out


def test_cli_parse(capsys, tmp_path):
    _d, jp, _bp = _write_selftest(tmp_path)
    assert cli.main(["parse", "--in", str(jp)]) == 0
    out = capsys.readouterr().out
    assert "FORMATO LEGACY MIKAI" in out
    assert "credito 0x21/0x25=0 cent" in out
    assert "lockid_marker=False" in out


def test_cli_decode_mikai_json(capsys, tmp_path):
    _d, jp, _bp = _write_selftest(tmp_path)
    assert cli.main(["decode-mikai", "--in", str(jp), "--json"]) == 0
    an = json.loads(capsys.readouterr().out)
    assert an["session_key"] == "0xA5639618"
    assert an["credit_ok"] is True


def test_cli_patch_credit_offline(capsys, tmp_path):
    _d, jp, _bp = _write_selftest(tmp_path)
    out_base = tmp_path / "patched"
    rc = cli.main([
        "patch-credit", "--in", str(jp), "--out", str(out_base),
        "--cents", "1234", "--day", "23", "--month", "12", "--year", "26",
    ])
    assert rc == 0
    out = capsys.readouterr().out
    assert "PATCH CREDITO LEGACY: 0 -> 1234" in out
    d2 = load_dump(out_base.with_suffix(".json"))
    assert d2.uid == "D0021F673CB26556"
    assert d2.blocks[0x21] == "666212DA"


def test_cli_map_and_checksum(tmp_path, capsys):
    _d, jp, _bp = _write_selftest(tmp_path)
    assert cli.main(["map"]) == 0
    assert "LOCK_ID low byte" in capsys.readouterr().out
    assert cli.main(["checksum", "--in", str(jp)]) == 0
    out = capsys.readouterr().out
    assert "Bruteforce checksum" in out


def test_cli_diff(tmp_path, capsys):
    _d, jp, _bp = _write_selftest(tmp_path)
    other = tmp_path / "other"
    d = load_dump(jp)
    d.set_block(7, b"\x00\x00\x00\x00")
    save_dump(d, other)
    assert cli.main(["diff", "--a", str(jp), "--b", str(other.with_suffix(".json"))]) == 0
    out = capsys.readouterr().out
    assert "Blocchi diversi: 1" in out


def test_cli_info_backend_error_returns_2(monkeypatch, capsys):
    def boom(_args):
        raise BackendError("Nessun lettore PC/SC trovato")

    monkeypatch.setattr(cli, "open_backend", boom)
    assert cli.main(["info", "--backend", "pcsc"]) == 2
    assert "ERRORE BACKEND" in capsys.readouterr().err


def test_cli_file_backend_dump_and_write(tmp_path, capsys):
    _d, jp, _bp = _write_selftest(tmp_path)
    out_base = tmp_path / "dump_read"
    rc = cli.main([
        "dump", "--backend", "file", "--file", str(jp),
        "--blocks", "0-15", "--out", str(out_base),
    ])
    assert rc == 0
    assert (tmp_path / "dump_read.json").exists()
    assert (tmp_path / "dump_read.bin").stat().st_size == 16 * 4
    capsys.readouterr()
    # scrittura su FileBackend: dry-run non scrive
    rc = cli.main([
        "write", "--backend", "file", "--file", str(jp),
        "--block", "0x20", "--hex", "11223344", "--dry-run", "--no-backup",
    ])
    assert rc == 0
    assert "dry-run" in capsys.readouterr().out
    rc = cli.main([
        "write", "--backend", "file", "--file", str(jp),
        "--block", "0x20", "--hex", "11223344", "--yes", "--no-backup",
        "--backup-dir", str(tmp_path),
    ])
    assert rc == 0
    working = jp.with_suffix(".working.json")
    assert working.exists()
    assert load_dump(working).blocks[0x20] == "11223344"


def test_cli_verify_file_backend(tmp_path, capsys):
    _d, jp, _bp = _write_selftest(tmp_path)
    rc = cli.main([
        "verify", "--backend", "file", "--file", str(jp),
        "--against", str(jp), "--blocks", "0-7",
    ])
    assert rc == 0
    out = capsys.readouterr().out
    assert "differenze=0/8" in out


def test_cli_encode_credit(capsys):
    assert cli.main(["encode-credit", "--cents", "1234", "--encoding", "low16_direct"]) == 0
    out = capsys.readouterr().out
    assert "hex=D204FFFF" in out


def test_cli_restore_and_tearplan(tmp_path, capsys):
    _d, jp, _bp = _write_selftest(tmp_path)
    assert cli.main(["tearplan"]) == 0
    assert "TEAR PLAN" in capsys.readouterr().out
    assert cli.main([
        "restore", "--backend", "file", "--file", str(jp),
        "--from", str(jp), "--blocks", "0-7", "--yes",
    ]) == 0
    out = capsys.readouterr().out
    assert "coincidono" in out


def test_cli_unknown_command_exit():
    with pytest.raises(SystemExit):
        cli.main(["nope"])
