from __future__ import annotations

import pytest
from real_vectors import BRANDLEE_LEGACY_5A, ZAVIDOS_LEGACY_VIRGIN, ZAVIDOS_LOCKID_10C

from mykey_killer import core
from mykey_killer.core import (
    BLOCK_SIZE,
    SRIX4K_BLOCKS,
    Dump,
    blocks_from_arg,
    build_selftest_dump,
    calculate_block_checksum_mikai,
    encode_decode_block_mikai,
    infer_uid,
    load_dump,
    mikai_analyze,
    mikai_plan_credit,
    parse_hex,
    run_selftest,
    save_dump,
)


def _real_dump(hex_blob: str, uid: str) -> Dump:
    raw = bytes.fromhex(hex_blob)
    assert len(raw) == SRIX4K_BLOCKS * BLOCK_SIZE
    return Dump(uid=uid, chip="ST25TB04K", blocks={i: raw[i * 4:(i + 1) * 4].hex().upper() for i in range(SRIX4K_BLOCKS)})


def test_real_legacy_dump_brandlee():
    d = _real_dump(BRANDLEE_LEGACY_5A, "D00200334A0E0C72")
    an = mikai_analyze(d)
    assert an["available"] and an["credit_ok"] and an["credit_cents"] == 100
    assert an["prev_cents"] == 0
    assert an["credit_source"] == "0x21" and an["credit_mismatch"] is False
    assert an["session_key"] == "0xC3EFA754"
    assert an["otp"] == "0x004006BD"
    assert an["vendor"] == "0x11537981"
    assert an["vendor_mirror_ok"] is True
    assert an["keyid"] == "0x745467" and an["keyid_ok"] is True
    assert an["tx_pointer"] == 5
    tx = {t["slot"]: t for t in an["transactions"]}
    assert tx[5]["credit_cents"] == 100 and tx[5]["current"] is True
    assert tx[5]["day"] == 3 and tx[5]["month"] == 3 and tx[5]["year"] == 2020
    assert an["block_checks"] == {"ok": 49, "total": 49}
    assert an["lockid_marker"] is False and an["lockid_active"] is False
    assert an["history_credit_cents"] == 100 and an["history_credit_source"] == "0x39"


def test_real_legacy_virgin_dump_zavidos():
    d = _real_dump(ZAVIDOS_LEGACY_VIRGIN, "D0021F66C91E2A9F")
    an = mikai_analyze(d)
    assert an["available"] and an["credit_ok"] and an["credit_cents"] == 0
    assert an["vendor"] == "0xFEDC0123" and an["vendor_reset"] is True
    assert an["vendor_mirror_ok"] is True
    assert an["otp"] == "0x00000001"
    assert an["keyid"] == "0x288621" and an["keyid_ok"] is True
    assert an["block_checks"] == {"ok": 48, "total": 48}
    assert an["lockid_marker"] is False and an["lockid_active"] is False
    assert an["history_credit_cents"] is None and an["history_credit_source"] is None


def test_real_lockid_dump_zavidos():
    d = _real_dump(ZAVIDOS_LOCKID_10C, "D0021F66C91E2A9F")
    an = mikai_analyze(d)
    assert an["available"] and an["lockid_marker"] is True and an["lockid_active"] is True
    assert an["credit_ok"] is False and an["credit_cents"] is None
    assert an["vendor_mirror_ok"] is False
    assert an["tx_pointer"] == 1
    tx = {t["slot"]: t for t in an["transactions"]}
    assert tx[1]["credit_cents"] == 10 and tx[1]["current"] is True
    assert tx[1]["day"] == 25 and tx[1]["month"] == 2 and tx[1]["year"] == 2020
    assert an["history_credit_cents"] == 10 and an["history_credit_eur"] == "0.10 EUR"
    assert an["history_credit_source"] == "0x35"
    assert an["block_checks"]["total"] == 65 and an["block_checks"]["ok"] <= 2
    with pytest.raises(ValueError):
        mikai_plan_credit(d, 100)


def test_vendor_mirror_selftest_dump():
    an = mikai_analyze(build_selftest_dump())
    assert an["vendor_mirror_ok"] is True


def test_selftest_passes():
    assert run_selftest(echo=False) == 0


def test_selftest_vector_fields():
    d = build_selftest_dump()
    assert len(d.blocks) == SRIX4K_BLOCKS
    an = mikai_analyze(d)
    assert an["available"] is True
    assert an["vendor"] == "0xFEDC0123"
    assert an["otp"] == "0x00000001"
    assert an["session_key"] == "0xA5639618"
    assert an["credit_ok"] is True and an["credit_cents"] == 0
    assert an["block_checks"] == {"ok": 48, "total": 48}
    assert an["lockid_marker"] is False and an["lockid_active"] is False
    assert an["keyid_ok"] is True
    assert an["tx_pointer"] is None


@pytest.mark.parametrize("enc,dec", [(0xC04F42C5, 0xD7003139), (0xC1484807, 0xD4002943), (0xC0C60848, 0xF1001A20)])
def test_scramble_involution(enc, dec):
    assert encode_decode_block_mikai(enc) == dec
    assert encode_decode_block_mikai(dec) == enc


def test_checksum_function():
    v = calculate_block_checksum_mikai(0x00000000, 0x10)
    assert v == 0xEF000000


def test_patch_plan_roundtrip():
    d = build_selftest_dump()
    plan = mikai_plan_credit(d, 1234, day=23, month=12, year=26)
    assert plan["slot"] == 0
    for k, hx in plan["blocks"].items():
        d.set_block(int(k), bytes.fromhex(hx))
    an = mikai_analyze(d)
    assert an["credit_ok"] and an["credit_cents"] == 1234
    assert an["prev_cents"] == 0
    assert an["tx_pointer"] == 0
    assert an["transactions"][0]["current"] is True


def test_patch_requires_valid_credit():
    d = build_selftest_dump()
    d.set_block(0x21, b"\x00\x00\x00\x00")
    d.set_block(0x25, b"\x00\x00\x00\x00")
    with pytest.raises(ValueError):
        mikai_plan_credit(d, 100)


def test_save_and_load_dump(tmp_path):
    d = build_selftest_dump()
    jp, bp = save_dump(d, tmp_path / "x")
    assert jp.exists() and bp.exists() and bp.stat().st_size == SRIX4K_BLOCKS * BLOCK_SIZE
    d2 = load_dump(jp)
    assert d2.blocks == d.blocks and d2.uid == d.uid
    d3 = load_dump(bp)
    assert d3.blocks == d.blocks


def test_infer_uid_from_dump():
    d = build_selftest_dump()
    d.uid = "UNKNOWN"
    assert infer_uid(d) == "UNKNOWN"
    d.set_block(0, bytes.fromhex("D0021A7B"))
    d.set_block(1, bytes.fromhex("449012E1"))
    assert infer_uid(d) == "D0021A7B449012E1"


def test_blocks_from_arg():
    assert blocks_from_arg("0,1,5-7") == [0, 1, 5, 6, 7]
    assert blocks_from_arg("0-0") == [0]
    assert len(blocks_from_arg("all")) == SRIX4K_BLOCKS


def test_parse_hex_invalid():
    with pytest.raises(ValueError):
        parse_hex("ZZ")
    with pytest.raises(ValueError):
        parse_hex("ABC")
    assert parse_hex(" 0xDE AD BE EF ") == bytes.fromhex("DEADBEEF")


def test_lockid_marker_active_verdict():
    d = build_selftest_dump()
    d.set_block(5, b"\x00\x00\x00\x7F")
    d.set_block(0x21, b"\x11\x22\x33\x44")
    d.set_block(0x25, b"\x11\x22\x33\x45")
    an = mikai_analyze(d)
    assert an["lockid_marker"] is True
    assert an["lockid_active"] is True
    assert "LOCK ID" in an["verdict"]


def test_credit_encodings():
    assert core.CREDIT_ENCODINGS["low16_direct"](1234).hex().upper() == "D204FFFF"
    assert core.CREDIT_ENCODINGS["le32_direct"](1234).hex().upper() == "D2040000"
    assert core.CREDIT_ENCODINGS["low16_dec"](0).hex().upper() == "FFFFFFFF"
    assert core.CREDIT_ENCODINGS["low16_dec"](1234).hex().upper() == "2DFBFFFF"

def test_blocks_from_arg_hex_and_errors():
    assert blocks_from_arg("0x0,0x21-0x23") == [0, 0x21, 0x22, 0x23]
    assert blocks_from_arg(" 7 , 08 ") == [7, 8]
    assert blocks_from_arg("ALL") == list(range(SRIX4K_BLOCKS))
    for bad in ("", "5-3", "128", "-1", "0-", "x", "0,", "0x80", "1-200", "0xZZ"):
        with pytest.raises(ValueError):
            blocks_from_arg(bad)


def test_parse_hex_upper_prefix():
    assert parse_hex("0XDEADBEEF") == bytes.fromhex("DEADBEEF")
    assert parse_hex("0x12 0X34") == bytes.fromhex("1234")


def test_dump_validation():
    with pytest.raises(ValueError):
        Dump.from_json({"blocks": {"128": "FFFFFFFF"}})
    with pytest.raises(ValueError):
        Dump.from_json({"blocks": {"x": "FFFFFFFF"}})
    with pytest.raises(TypeError):
        Dump.from_json({"blocks": []})
    d = build_selftest_dump()
    with pytest.raises(ValueError):
        d.set_block(128, b"\x00" * 4)
    with pytest.raises(ValueError):
        d.set_block(-1, b"\x00" * 4)
    jd = Dump.from_json({"blocks": {"0": "FFFFFFFF"}, "meta": []})
    assert jd.meta == {}


def test_save_dump_empty_blocks_and_saved_at(tmp_path):
    d = Dump(uid="UNKNOWN", chip="SRIX4K", blocks={})
    jp, bp = save_dump(d, tmp_path / "empty")
    assert jp.exists() and bp.exists() and bp.stat().st_size == 0
    assert "saved_at" in d.meta and "bin_range" not in d.meta
    d2 = load_dump(jp)
    assert d2.blocks == {}


def test_load_dump_rejects_oversize_bin(tmp_path):
    p = tmp_path / "big.bin"
    p.write_bytes(b"\xFF" * ((SRIX4K_BLOCKS + 1) * 4))
    with pytest.raises(ValueError):
        load_dump(p)


def test_infer_uid_ignores_otp_garbage():
    d = build_selftest_dump()
    d.uid = "UNKNOWN"
    d.set_block(0, b"\x00\x00\x00\x0F")
    d.set_block(1, b"\xFF\xFF\xFF\xFF")
    assert infer_uid(d) == "UNKNOWN"
    d.set_block(0, bytes.fromhex("E1129044"))
    d.set_block(1, bytes.fromhex("7B1A02D0"))
    assert infer_uid(d) == "D0021A7B449012E1"
    d.set_block(0, bytes.fromhex("D0021A7B"))
    d.set_block(1, bytes.fromhex("449012E1"))
    assert infer_uid(d) == "D0021A7B449012E1"
