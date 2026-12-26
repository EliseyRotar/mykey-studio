from __future__ import annotations

import json

import pytest

from real_vectors import ZAVIDOS_LOCKID_10C

from mykey_killer import cli
from mykey_killer.backends import BackendError
from mykey_killer.core import BLOCK_SIZE, SRIX4K_BLOCKS, Dump, build_selftest_dump, load_dump, save_dump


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


def test_cli_decode_mikai_lockid_history_credit(capsys, tmp_path):
    raw = bytes.fromhex(ZAVIDOS_LOCKID_10C)
    assert len(raw) == SRIX4K_BLOCKS * BLOCK_SIZE
    d = Dump(
        uid="D0021F66C91E2A9F",
        chip="ST25TB04K",
        blocks={i: raw[i * 4:(i + 1) * 4].hex().upper() for i in range(SRIX4K_BLOCKS)},
    )
    jp, _bp = save_dump(d, tmp_path / "lockid")
    assert cli.main(["decode-mikai", "--in", str(jp)]) == 0
    out = capsys.readouterr().out
    assert "LOCK ID attivo: True" in out
    assert "CREDITO DA STORICO 0x34-0x3B" in out
    assert "10 cent (0.10 EUR)" in out and "0x35" in out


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


def test_cli_verify_uid_mismatch_and_no_blocks(tmp_path, capsys):
    d = build_selftest_dump()
    jp, _bp = save_dump(d, tmp_path / "ref")
    other = load_dump(jp)
    other.uid = "D0021A7B449012E1"
    jp2, _bp = save_dump(other, tmp_path / "tag")
    rc = cli.main(["verify", "--backend", "file", "--file", str(jp2), "--against", str(jp), "--blocks", "0-7"])
    assert rc == 1
    out = capsys.readouterr().out
    assert "uid_mismatch=True" in out
    rc = cli.main(["verify", "--backend", "file", "--file", str(jp), "--against", str(jp2), "--blocks", "0-7"])
    assert rc == 1
    assert "uid_mismatch=True" in capsys.readouterr().out
    from mykey_killer.core import Dump

    part = Dump(uid=d.uid, chip=d.chip, blocks={0: d.blocks[0]})
    pp, _bp = save_dump(part, tmp_path / "part")
    rc = cli.main(["verify", "--backend", "file", "--file", str(jp), "--against", str(pp), "--blocks", "5-7"])
    assert rc == 2
    assert "nessun blocco in comune" in capsys.readouterr().err


def test_cli_checksum_verify_invalid_combo(tmp_path, capsys):
    _d, jp, _bp = _write_selftest(tmp_path)
    rc = cli.main(["checksum", "--in", str(jp), "--verify-block", "5", "--verify-where", "full",
                   "--verify-size", "2", "--verify-endian", "le16"])
    assert rc == 1
    assert "richiede" in capsys.readouterr().err
    rc = cli.main(["checksum", "--in", str(jp), "--verify-block", "128"])
    assert rc == 1
    assert "fuori range" in capsys.readouterr().err
    rc = cli.main(["checksum", "--in", str(jp), "--verify-block", "5", "--verify-where", "byte0",
                   "--verify-size", "2", "--verify-endian", "u8"])
    assert rc == 1
    assert "richiede" in capsys.readouterr().err
    rc = cli.main(["checksum", "--in", str(jp), "--verify-block", "5", "--verify-where", "low16",
                   "--verify-size", "2", "--verify-endian", "le16", "--window", "0-7", "--algo", "sum16_le"])
    assert rc in (0, 1)
    capsys.readouterr()


def test_cli_patch_credit_refuses_out_equal_input(tmp_path, capsys):
    _d, jp, _bp = _write_selftest(tmp_path)
    rc = cli.main(["patch-credit", "--in", str(jp), "--out", str(jp.with_suffix("")), "--cents", "100"])
    assert rc == 1
    assert "coincide" in capsys.readouterr().err


def test_cli_write_block_range_and_uid_before_backup(tmp_path, capsys):
    d = build_selftest_dump()
    jp, _bp = save_dump(d, tmp_path / "tag")
    rc = cli.main(["write", "--backend", "file", "--file", str(jp), "--block", "128", "--hex", "11223344",
                   "--dry-run", "--no-backup"])
    assert rc == 1
    assert "fuori range" in capsys.readouterr().err
    ref = build_selftest_dump()
    ref.uid = "D0021A7B449012E1"
    rp, _bp = save_dump(ref, tmp_path / "ref")
    bdir = tmp_path / "bk"
    rc = cli.main(["write", "--backend", "file", "--file", str(jp), "--block", "5", "--hex", "FEFFFFFF",
                   "--ref", str(rp), "--backup-dir", str(bdir), "--yes"])
    assert rc == 2
    assert "UID mismatch" in capsys.readouterr().err
    assert not bdir.exists() or not list(bdir.glob("*"))


def test_cli_dump_default_all_blocks(tmp_path, capsys):
    _d, jp, _bp = _write_selftest(tmp_path)
    out = tmp_path / "full"
    rc = cli.main(["dump", "--backend", "file", "--file", str(jp), "--out", str(out)])
    assert rc == 0
    assert out.with_suffix(".bin").stat().st_size == 512
    capsys.readouterr()


def test_cli_parse_no_fake_credit_block5(tmp_path, capsys):
    _d, jp, _bp = _write_selftest(tmp_path)
    assert cli.main(["parse", "--in", str(jp)]) == 0
    out = capsys.readouterr().out
    assert "INTERPRETAZIONE CREDITO" not in out
    assert "LOCK ID (byte basso 0x7F" in out
