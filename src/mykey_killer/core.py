"""Core offline di MyKey Killer: dump format, mappa blocchi, checksum, credito legacy MyKey.

Nessuna dipendenza hardware: tutte le funzioni lavorano su Dump/bytes.
Formato dump: 128 blocchi da 4 byte (SRIX4K/ST25TB04K), ogni blocco in ordine
"word" (stesso layout dei dump Proxmark3 e del vettore di selftest parsemykey.c).
"""
from __future__ import annotations

import binascii
import datetime as dt
import hashlib
import json
import pathlib
import struct
from collections.abc import Iterable
from dataclasses import dataclass, field

VERSION = "8.0.0"
APP_NAME = "MyKey Killer"
APP_SLUG = "mykey-killer"
BRAND = "by eli6"
BLOCK_SIZE = 4
SRIX4K_BLOCKS = 128  # 512 byte
SRIX4K_UID_LEN = 8
VENDOR_CODES = {0x18, 0x19, 0x1C, 0x1D}

MIKAI_VENDOR_RESET = 0xFEDC0123
MIKAI_LOCKID_MARK = 0x7F
MIKAI_SELFTEST_UID = "D0021F673CB26556"
MIKAI_SELFTEST_DUMP = (
    "FFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEFFFFFFFFFFFFFF6495431927102102FFFFFFFFFFFFFFFFFFFFFFFF"
    "FFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFE5640000CF954319EC000001E4040013E1640000CB954319E8000001E0040013"
    "8FCD0F48C0820007C0804040C08040008F8DCF48C042C007C0800040C0800000C040C09065235698C0660113C040C000"
    "C040809065231698C026C113C0408000FFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFF"
    "FFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFF"
    "FFFFFFFFFFFFFFFFFFFFFFFFB6640000A0954319BD000001B5040013B26400009C954319B9000001B10400138F0D0F88"
    "80C2004780C0408080C040404FCDCF888082C04780C8000080C000408080C0D08080C0C080A601538080C040808080D0"
    "808080C08066C15380808040FFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFF"
    "FFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFF"
    "FFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFF"
    "FFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFF"
)

# Mappa blocchi MyKey (allineata a parsemykey.c / libmikai).
# (ruolo, confidenza, nota)
BLOCK_MAP: dict[int, tuple[str, str, str]] = {
    0: ("OTP/UID[0:3]", "accertato", "SRIX4K: UID0-3; ST25TB: OTP block 0 (lock bits)"),
    1: ("OTP/UID[4:7]", "accertato", "SRIX4K: UID4-7; ST25TB: OTP block 1"),
    2: ("OTP/riservato", "accertato", "Area sistema/OTP (SRIX/ST25TB)"),
    3: ("OTP/riservato", "accertato", "Area OTP SRIX/ST25TB"),
    4: ("OTP/sistema", "accertato", "Ultimo blocco area OTP 0x00-0x04"),
    5: ("LOCK_ID low byte", "accertato", "Byte basso = marker Lock ID (0x7F = Lock ID attivo)"),
    6: ("OTP counter", "accertato", "Contatore countdown 32-bit; alimenta la chiave di sessione"),
    7: ("KEY_ID", "accertato", "Key ID (3 byte bassi)"),
    8: ("PRODUCED", "accertato", "Data produzione BCD (giorno/mese/anno)"),
    0x10: ("ELAPSED", "accertato", "Key ID alto + giorni dal 1995-01-01 (low16)"),
    0x11: ("KEY_ID mirror A", "accertato", "Copia di block 0x07"),
    0x12: ("OPS counter", "accertato", "Contatore operazioni"),
    0x15: ("KEY_ID mirror B", "accertato", "Copia di block 0x07"),
    0x18: ("VENDOR_HI", "accertato", "Vendor code alto (scrambled)"),
    0x19: ("VENDOR_LO", "accertato", "Vendor code basso (scrambled)"),
    0x21: ("CREDIT A", "accertato", "Credito corrente, XOR/chiave + scramble + CRC"),
    0x23: ("PREV CREDIT A", "accertato", "Credito precedente all'ultima transazione"),
    0x25: ("CREDIT B", "accertato", "Copia credito corrente"),
    0x27: ("PREV CREDIT B", "accertato", "Copia credito precedente"),
    0x3C: ("TXN_PTR", "accertato", "Puntatore slot transazioni (cifrato con key id)"),
}


def eprint(*a: object) -> None:
    import sys

    print(*a, file=sys.stderr)


def now_iso() -> str:
    return dt.datetime.now(dt.UTC).astimezone().isoformat(timespec="seconds")


def hx(b: bytes) -> str:
    return b.hex(" ").upper()


def parse_hex(s: str) -> bytes:
    s = s.strip().replace(" ", "").replace("0x", "").replace("0X", "").replace("_", "")
    if len(s) % 2:
        raise ValueError(f"hex length dispari: {s!r}")
    try:
        return bytes.fromhex(s)
    except ValueError as ex:
        raise ValueError(f"hex non valido: {s!r}") from ex


def le_u32(b: bytes) -> int:
    if len(b) != 4:
        raise ValueError("servono 4 byte")
    return struct.unpack("<I", b)[0]


def be_u32(b: bytes) -> int:
    if len(b) != 4:
        raise ValueError("servono 4 byte")
    return struct.unpack(">I", b)[0]


def u32_le(v: int) -> bytes:
    if not (0 <= v <= 0xFFFFFFFF):
        raise ValueError(f"u32 fuori range: {v}")
    return struct.pack("<I", v)


def u32_be(v: int) -> bytes:
    if not (0 <= v <= 0xFFFFFFFF):
        raise ValueError(f"u32 fuori range: {v}")
    return struct.pack(">I", v)


def cents_to_eur(cents: int) -> str:
    return f"{cents / 100:.2f} EUR"


def is_ff(b: bytes) -> bool:
    return all(x == 0xFF for x in b)


def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def _block_number(tok: str) -> int:
    t = tok.strip()
    if not t:
        raise ValueError("numero di blocco mancante")
    try:
        if t.lower().startswith(("0x", "+0x", "0o", "0b", "+0o", "+0b")):
            return int(t, 0)
        return int(t, 10)
    except ValueError as ex:
        raise ValueError(f"numero di blocco non valido: {tok!r}") from ex


def blocks_from_arg(arg: str) -> list[int]:
    if arg is None:
        raise ValueError("intervallo blocchi mancante")
    arg = str(arg).strip()
    if not arg:
        raise ValueError("intervallo blocchi vuoto")
    if arg.lower() == "all":
        return list(range(SRIX4K_BLOCKS))
    out: list[int] = []
    for part in arg.split(","):
        part = part.strip()
        if not part:
            raise ValueError(f"intervallo blocchi non valido: {arg!r}")
        if "-" in part:
            a_s, b_s = part.split("-", 1)
            if not a_s.strip() or not b_s.strip():
                raise ValueError(f"intervallo blocchi non valido: {part!r}")
            a = _block_number(a_s)
            b = _block_number(b_s)
            if a > b:
                raise ValueError(f"intervallo invertito: {part!r}")
            out.extend(range(a, b + 1))
        else:
            out.append(_block_number(part))
    bad = [x for x in out if not (0 <= x < SRIX4K_BLOCKS)]
    if bad:
        raise ValueError(f"blocchi fuori range 0..{SRIX4K_BLOCKS - 1}: {', '.join(str(x) for x in bad[:8])}")
    seen = set()
    res = []
    for x in out:
        if x not in seen:
            seen.add(x)
            res.append(x)
    return res


@dataclass
class BlockRecord:
    index: int
    data_hex: str  # 8 hex chars
    role: str
    confidence: str
    note: str

    @property
    def data(self) -> bytes:
        return parse_hex(self.data_hex)

    def to_dict(self) -> dict:
        return {
            "index": self.index,
            "data_hex": self.data_hex,
            "role": self.role,
            "confidence": self.confidence,
            "note": self.note,
        }


@dataclass
class Dump:
    uid: str
    chip: str
    blocks: dict[int, str]  # index -> 8-hex
    meta: dict[str, object] = field(default_factory=dict)

    def to_json(self) -> dict:
        return {
            "format": "mikav5.dump.v1",
            "uid": self.uid,
            "chip": self.chip,
            "timestamp": self.meta.get("timestamp", now_iso()),
            "meta": self.meta,
            "blocks": {str(k): v.upper() for k, v in sorted(self.blocks.items())},
        }

    @staticmethod
    def from_json(obj: dict) -> Dump:
        if not isinstance(obj, dict) or "blocks" not in obj:
            raise ValueError("dump JSON senza campo blocks")
        if not isinstance(obj["blocks"], dict):
            raise TypeError("dump JSON: campo blocks non e' un oggetto")
        blocks: dict[int, str] = {}
        for k, v in obj["blocks"].items():
            try:
                idx = int(str(k), 0) if str(k).strip().lower().startswith("0x") else int(str(k))
            except ValueError as ex:
                raise ValueError(f"indice blocco non valido nel dump: {k!r}") from ex
            if not (0 <= idx < SRIX4K_BLOCKS):
                raise ValueError(f"indice blocco fuori range 0..{SRIX4K_BLOCKS - 1}: {idx}")
            if idx in blocks:
                raise ValueError(f"blocco duplicato nel dump: {idx}")
            data = parse_hex(str(v))
            if len(data) != BLOCK_SIZE:
                raise ValueError(f"blocco {idx} non 4 byte: {v!r}")
            blocks[idx] = data.hex().upper()
        uid = str(obj.get("uid", "UNKNOWN")).upper()
        chip = str(obj.get("chip", "SRIX4K/ST25TB04K"))
        meta_raw = obj.get("meta", {})
        meta = dict(meta_raw) if isinstance(meta_raw, dict) else {}
        return Dump(uid=uid, chip=chip, blocks=blocks, meta=meta)

    def block_bytes(self, idx: int) -> bytes:
        if idx not in self.blocks:
            raise KeyError(f"blocco {idx} assente nel dump")
        return parse_hex(self.blocks[idx])

    def set_block(self, idx: int, data: bytes) -> None:
        if not isinstance(idx, int) or not (0 <= idx < SRIX4K_BLOCKS):
            raise ValueError(f"indice blocco fuori range 0..{SRIX4K_BLOCKS - 1}: {idx!r}")
        if len(data) != BLOCK_SIZE:
            raise ValueError("blocco deve essere 4 byte")
        self.blocks[idx] = data.hex().upper()

    def dense_bytes(self, start: int = 0, count: int = SRIX4K_BLOCKS) -> bytes:
        out = bytearray()
        for i in range(start, start + count):
            out += self.block_bytes(i)
        return bytes(out)

    def coverage(self) -> tuple[int, int]:
        return len(self.blocks), SRIX4K_BLOCKS


def save_dump(d: Dump, out_base: pathlib.Path) -> tuple[pathlib.Path, pathlib.Path]:
    out_base = pathlib.Path(out_base)
    out_base.parent.mkdir(parents=True, exist_ok=True)
    json_path = out_base.with_suffix(".json")
    bin_path = out_base.with_suffix(".bin")
    for idx in d.blocks:
        if not (0 <= int(idx) < SRIX4K_BLOCKS):
            raise ValueError(f"indice blocco fuori range 0..{SRIX4K_BLOCKS - 1}: {idx}")
    if d.blocks:
        lo = min(d.blocks)
        hi = max(d.blocks)
        blob = bytearray()
        holes = []
        for i in range(lo, hi + 1):
            if i in d.blocks:
                data = parse_hex(d.blocks[i])
                if len(data) != BLOCK_SIZE:
                    raise ValueError(f"blocco {i} non 4 byte: {d.blocks[i]!r}")
                blob += data
            else:
                blob += b"\x00\x00\x00\x00"
                holes.append(i)
        d.meta["bin_range"] = [lo, hi]
        d.meta["bin_holes"] = holes
    else:
        blob = bytearray()
        d.meta.pop("bin_range", None)
        d.meta.pop("bin_holes", None)
    bin_path.write_bytes(bytes(blob))
    d.meta["bin_sha256"] = sha256_bytes(bytes(blob))
    d.meta["bin_file"] = str(bin_path.name)
    d.meta.setdefault("timestamp", now_iso())
    d.meta["saved_at"] = now_iso()
    json_path.write_text(json.dumps(d.to_json(), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return json_path, bin_path


def dump_from_raw_blob(blob: bytes, uid: str = "UNKNOWN", chip: str = "SRIX4K/ST25TB04K",
                       meta: dict | None = None) -> Dump:
    if len(blob) % BLOCK_SIZE != 0:
        raise ValueError(f"BIN size non multipla di 4: {len(blob)}")
    if len(blob) > SRIX4K_BLOCKS * BLOCK_SIZE:
        raise ValueError(f"BIN troppo grande: {len(blob)} byte (max {SRIX4K_BLOCKS * BLOCK_SIZE})")
    blocks = {i: blob[i * 4:(i + 1) * 4].hex().upper() for i in range(len(blob) // BLOCK_SIZE)}
    return Dump(uid=uid.upper(), chip=chip, blocks=blocks, meta=dict(meta or {}))


def load_dump(path: pathlib.Path) -> Dump:
    path = pathlib.Path(path)
    if path.suffix.lower() == ".json":
        try:
            obj = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as ex:
            raise ValueError(f"JSON non valido in {path}: {ex}") from ex
        return Dump.from_json(obj)
    if path.suffix.lower() == ".bin":
        data = path.read_bytes()
        if len(data) % BLOCK_SIZE != 0:
            raise ValueError(f"BIN size non multipla di 4: {len(data)}")
        if len(data) > SRIX4K_BLOCKS * BLOCK_SIZE:
            raise ValueError(f"BIN troppo grande: {len(data)} byte (max {SRIX4K_BLOCKS * BLOCK_SIZE})")
        blocks = {i: data[i * 4:(i + 1) * 4].hex().upper() for i in range(len(data) // BLOCK_SIZE)}
        sidecar = path.with_suffix(".json")
        meta: dict[str, object] = {"source": str(path), "timestamp": now_iso()}
        uid = "UNKNOWN"
        chip = "SRIX4K/ST25TB04K"
        if sidecar.exists():
            try:
                d2 = Dump.from_json(json.loads(sidecar.read_text(encoding="utf-8")))
            except Exception as ex:
                meta["sidecar_error"] = str(ex)
            else:
                uid = d2.uid
                chip = d2.chip
                meta.update(d2.meta)
                if d2.blocks == blocks:
                    return d2
        d = Dump(uid=uid, chip=chip, blocks=blocks, meta=meta)
        d.uid = infer_uid(d)
        return d
    raise ValueError(f"formato non supportato: {path} (attesi .json o .bin)")


# ------------------------- parsing / map -------------------------

def role_for(block: int) -> tuple[str, str, str]:
    if block in BLOCK_MAP:
        return BLOCK_MAP[block]
    if 0x34 <= block <= 0x3B:
        return (f"TXN slot {block - 0x34}", "accertato", "day<<27 | month<<23 | year<<16 | credit16")
    if 0x09 <= block <= 0x0F:
        return ("LOCKABLE EEPROM", "accertato", "Blocco bloccabile (blocco 0x07-0x0F)")
    if block >= 0x10:
        return ("APP DATA", "ipotesi", "EEPROM applicativa; usare diff pre/post per attribuire ruolo")
    return ("UNKNOWN", "ipotesi", "Fuori mappa")


def _bcd(v: int) -> int:
    return ((v >> 4) & 0x0F) * 10 + (v & 0x0F)


def _swap_nibble(v: int) -> int:
    return ((v & 0x0F) << 4) | ((v >> 4) & 0x0F)


def annotate_block(idx: int, data: bytes, d: Dump | None = None) -> str:
    parts: list[str] = []
    le = le_u32(data)
    be = be_u32(data)
    if idx in (0, 1):
        parts.append(f"raw={hx(data)}")
    elif idx in (2, 3, 4):
        parts.append("ALL_FF" if is_ff(data) else f"raw={hx(data)}")
    elif idx == 5:
        if data[3] == MIKAI_LOCKID_MARK:
            parts.append("LOCK_ID marker 0x7F (byte basso)")
        elif is_ff(data):
            parts.append("ALL_FF (nessun Lock ID)")
        else:
            parts.append(f"lock_id_low_byte=0x{data[3]:02X}")
            parts.append(f"raw={hx(data)}")
    elif idx == 6:
        if be == 0xFFFFFFFF:
            parts.append("ALL_FF")
        else:
            otp = ((~bswap32(be)) + 1) & 0xFFFFFFFF
            parts.append(f"word=0x{be:08X}")
            parts.append(f"otp=0x{otp:08X}")
            if otp < 0x100000:
                parts.append(f"otp_dec={otp}")
    elif idx == 7:
        if be == 0xFFFFFFFF:
            parts.append("ALL_FF")
        else:
            parts.append(f"key_id=0x{be & 0xFFFFFF:06X}")
    elif idx == 8:
        if be == 0xFFFFFFFF:
            parts.append("ALL_FF")
        else:
            day = _bcd(data[0])
            month = _bcd(data[1])
            year = _bcd(_swap_nibble(data[3])) * 100 + _bcd(data[2])
            if 1 <= day <= 31 and 1 <= month <= 12 and 1900 <= year <= 2100:
                parts.append(f"produced={year:04d}-{month:02d}-{day:02d} (BCD)")
            else:
                parts.append(f"raw=0x{be:08X}")
    elif idx == 0x10:
        if be == 0xFFFFFFFF:
            parts.append("ALL_FF")
        else:
            parts.append(f"elapsed_days={be & 0xFFFF} key_id_hi=0x{(be >> 16) & 0xFF:02X}")
    elif idx in (0x11, 0x15):
        if be == 0xFFFFFFFF:
            parts.append("ALL_FF")
        else:
            parts.append(f"key_id_mirror=0x{be & 0xFFFFFF:06X}")
    elif idx == 0x12:
        if be == 0xFFFFFFFF:
            parts.append("ALL_FF")
        else:
            parts.append(f"ops_raw=0x{be:08X}")
    elif idx in (0x18, 0x19):
        if be == 0xFFFFFFFF:
            parts.append("ALL_FF")
        else:
            parts.append(f"decoded=0x{encode_decode_block_mikai(be):08X}")
    elif idx in (0x21, 0x23, 0x25, 0x27):
        if be == 0xFFFFFFFF:
            parts.append("ALL_FF")
        else:
            parts.append("campo credito legacy (richiede chiave sessione; vedi decode-mikai)")
    elif 0x34 <= idx <= 0x3B:
        if be == 0xFFFFFFFF:
            parts.append("ALL_FF (slot libero)")
        else:
            day = (be >> 27) & 0x1F
            month = (be >> 23) & 0x0F
            year = 2000 + ((be >> 16) & 0x7F)
            parts.append(f"day={day} month={month} year={year} credit={be & 0xFFFF}")
    elif idx == 0x3C:
        if be == 0xFFFFFFFF:
            parts.append("ALL_FF")
        else:
            parts.append(f"raw=0x{be:08X} (puntatore cifrato; vedi decode-mikai)")
    else:
        if is_ff(data):
            parts.append("ALL_FF")
        elif data == b"\x00\x00\x00\x00":
            parts.append("ALL_00")
        else:
            parts.append(f"BE=0x{be:08X} LE=0x{le:08X}")
    return "; ".join(parts)


def parse_dump(d: Dump) -> list[BlockRecord]:
    recs: list[BlockRecord] = []
    for idx in sorted(d.blocks):
        role, conf, note = role_for(idx)
        data = d.block_bytes(idx)
        note_extra = annotate_block(idx, data, d)
        if note_extra:
            note = note + " | " + note_extra
        recs.append(BlockRecord(index=idx, data_hex=d.blocks[idx], role=role, confidence=conf, note=note))
    return recs


def uid_from_blocks(d: Dump) -> str | None:
    """UID solo se i blocchi 0-1 contengono davvero un UID ST (prefisso D0 02).

    Su SRIX4K/ST25TB04K i blocchi 0-1 sono area OTP (lock bits), non l'UID:
    l'UID e' in ROM e si legge col comando Get_UID. Il controllo sul prefisso
    evita di scambiare bit OTP programmati per un UID.
    """
    if 0 not in d.blocks or 1 not in d.blocks:
        return None
    raw = d.block_bytes(0) + d.block_bytes(1)
    if raw[0] == 0xD0 and raw[1] == 0x02:
        return raw.hex().upper()
    if raw[7] == 0xD0 and raw[6] == 0x02:
        return raw[::-1].hex().upper()
    return None


def infer_uid(d: Dump) -> str:
    uid = (d.uid or "").strip().upper()
    if uid not in ("", "UNKNOWN", "FFFFFFFFFFFFFFFF"):
        return uid
    return uid_from_blocks(d) or "UNKNOWN"


# ------------------------- checksum / integrity -------------------------

def crc16_modbus(data: bytes) -> int:
    crc = 0xFFFF
    for b in data:
        crc ^= b
        for _ in range(8):
            crc = (crc >> 1) ^ 0xA001 if (crc & 1) else (crc >> 1)
    return crc & 0xFFFF


def crc16_ccitt(data: bytes, init: int = 0xFFFF) -> int:
    crc = init
    for b in data:
        crc ^= b << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) & 0xFFFF if (crc & 0x8000) else (crc << 1) & 0xFFFF
    return crc & 0xFFFF


def crc32_std(data: bytes) -> int:
    return binascii.crc32(data) & 0xFFFFFFFF


def lrc_sum(data: bytes) -> int:
    return (-sum(data)) & 0xFF


def sum16(data: bytes) -> int:
    return sum(data) & 0xFFFF


def sum32(data: bytes) -> int:
    return sum(data) & 0xFFFFFFFF


def xor_bytes(data: bytes) -> int:
    x = 0
    for b in data:
        x ^= b
    return x


def not_sum16(data: bytes) -> int:
    return (~sum(data)) & 0xFFFF


CHECK_ALGOS = {
    "sum8": lambda d: sum(d) & 0xFF,
    "sum16_le": lambda d: sum16(d),
    "sum16_be": lambda d: sum16(d),
    "sum32_le": lambda d: sum32(d),
    "xor8": xor_bytes,
    "lrc8": lrc_sum,
    "crc16_modbus": crc16_modbus,
    "crc16_ccitt_ffff": lambda d: crc16_ccitt(d, 0xFFFF),
    "crc16_ccitt_0000": lambda d: crc16_ccitt(d, 0x0000),
    "crc32": crc32_std,
    "not_sum16": not_sum16,
    "not_sum8": lambda d: (~sum(d)) & 0xFF,
}


def collect_blocks(d: Dump, indices: Iterable[int]) -> bytes:
    out = bytearray()
    for i in indices:
        out += d.block_bytes(i)
    return bytes(out)


def candidate_windows() -> list[tuple[str, list[int]]]:
    return [
        ("b0_3", [0, 1, 2, 3]),
        ("b0_7", [0, 1, 2, 3, 4, 5, 6, 7]),
        ("b4_7", [4, 5, 6, 7]),
        ("b4_6", [4, 5, 6]),
        ("b5_6", [5, 6]),
        ("b0_1", [0, 1]),
        ("b0_15", list(range(16))),
    ]


def candidate_checksum_locations() -> list[tuple[int, str, int, str]]:
    out = []
    for blk in range(32):
        out.append((blk, "full", 4, "le32"))
        out.append((blk, "full", 4, "be32"))
        out.append((blk, "low16", 2, "le16"))
        out.append((blk, "high16", 2, "le16"))
        out.append((blk, "low16", 2, "be16"))
        out.append((blk, "byte0", 1, "u8"))
        out.append((blk, "byte1", 1, "u8"))
        out.append((blk, "byte2", 1, "u8"))
        out.append((blk, "byte3", 1, "u8"))
    return out


def read_location(data: bytes, where: str, size: int, endian: str) -> int:
    if where == "full" and size == 4:
        return le_u32(data) if endian == "le32" else be_u32(data)
    if where == "low16" and size == 2:
        v = struct.unpack("<H", data[:2])[0]
        return v if endian == "le16" else struct.unpack(">H", data[:2])[0]
    if where == "high16" and size == 2:
        v = struct.unpack("<H", data[2:4])[0]
        return v if endian == "le16" else struct.unpack(">H", data[2:4])[0]
    if where.startswith("byte") and size == 1:
        idx = int(where[-1])
        return data[idx]
    raise ValueError("location non supportata")


def format_match(name: str, window: str, loc: tuple[int, str, int, str], value: int) -> str:
    blk, where, size, endian = loc
    return f"algo={name} window={window} block={blk} where={where} size={size} endian={endian} value=0x{value:X}"


def brute_checksum(d: Dump, algo_filter: str | None = None) -> list[str]:
    matches: list[str] = []
    locs = candidate_checksum_locations()
    for wname, indices in candidate_windows():
        if any(i not in d.blocks for i in indices):
            continue
        window = collect_blocks(d, indices)
        for name, fn in CHECK_ALGOS.items():
            if algo_filter and algo_filter != "auto" and algo_filter != name:
                continue
            try:
                val = fn(window)
            except Exception:
                continue
            for loc in locs:
                blk, where, size, endian = loc
                if blk not in d.blocks:
                    continue
                try:
                    got = read_location(d.block_bytes(blk), where, size, endian)
                except Exception:
                    continue
                mask = (1 << (size * 8)) - 1
                if (val & mask) == (got & mask):
                    flag = "SELF" if blk in indices else "OK"
                    matches.append(f"[{flag}] {format_match(name, wname, loc, val & mask)}")
    seen = set()
    out = []
    for m in sorted(matches, key=lambda x: (0 if x.startswith("[OK]") else 1, x)):
        if m not in seen:
            seen.add(m)
            out.append(m)
    return out


# ------------------------- credit encoding -------------------------

def encode_credit_low16_direct(cents: int) -> bytes:
    if not (0 <= cents <= 0xFFFF):
        raise ValueError("cents fuori range 0..65535")
    return struct.pack("<H", cents) + b"\xFF\xFF"


def encode_credit_low16_dec(cents: int) -> bytes:
    if not (0 <= cents <= 0xFFFF):
        raise ValueError("cents fuori range 0..65535")
    return struct.pack("<H", 0xFFFF - cents) + b"\xFF\xFF"


def encode_credit_le32(cents: int) -> bytes:
    return u32_le(cents)


def encode_credit_le32_dec(cents: int) -> bytes:
    if not (0 <= cents <= 0xFFFFFFFF):
        raise ValueError("cents fuori range")
    return u32_le(0xFFFFFFFF - cents)


CREDIT_ENCODINGS = {
    "le32_direct": encode_credit_le32,
    "le32_dec": encode_credit_le32_dec,
    "low16_direct": encode_credit_low16_direct,
    "low16_dec": encode_credit_low16_dec,
}


def decode_credit(data: bytes) -> dict:
    le = le_u32(data)
    low = struct.unpack("<H", data[:2])[0]
    return {
        "raw": data.hex().upper(),
        "le32": le,
        "le32_inv": 0xFFFFFFFF - le,
        "low16": low,
        "low16_inv": 0xFFFF - low,
        "low16_direct_eur": cents_to_eur(low),
        "low16_inv_eur": cents_to_eur(0xFFFF - low),
        "le32_direct_eur": cents_to_eur(le) if le <= 100000 else None,
        "le32_inv_eur": cents_to_eur(0xFFFFFFFF - le) if (0xFFFFFFFF - le) <= 100000 else None,
    }


# ------------------------- legacy mikai/libmikai format -------------------------
# Algoritmo MyKey "legacy" verificato contro il vettore di selftest di
# Proxmark3 (client/src/parsers/parsemykey.c) e libmikai 4.1.0.

def encode_decode_block_mikai(block: int) -> int:
    b = block & 0xFFFFFFFF
    b ^= ((b & 0x00C00000) << 6) | ((b & 0x0000C000) << 12) | ((b & 0x000000C0) << 18) | ((b & 0x000C0000) >> 6) | ((b & 0x00030000) >> 12) | ((b & 0x00000300) >> 6)
    b &= 0xFFFFFFFF
    b ^= ((b & 0x30000000) >> 6) | ((b & 0x0C000000) >> 12) | ((b & 0x03000000) >> 18) | ((b & 0x00003000) << 6) | ((b & 0x00000030) << 12) | ((b & 0x0000000C) << 6)
    b &= 0xFFFFFFFF
    b ^= ((b & 0x00C00000) << 6) | ((b & 0x0000C000) << 12) | ((b & 0x000000C0) << 18) | ((b & 0x000C0000) >> 6) | ((b & 0x00030000) >> 12) | ((b & 0x00000300) >> 6)
    return b & 0xFFFFFFFF


def calculate_block_checksum_mikai(block: int, block_num: int) -> int:
    b = block & 0xFFFFFFFF
    checksum = (0xFF - block_num - (b & 0x0F) - ((b >> 4) & 0x0F) - ((b >> 8) & 0x0F) - ((b >> 12) & 0x0F) - ((b >> 16) & 0x0F) - ((b >> 20) & 0x0F)) & 0xFF
    return ((checksum << 24) | (b & 0x00FFFFFF)) & 0xFFFFFFFF


def mikai_crc_ok(block: int, block_num: int) -> bool:
    b = block & 0xFFFFFFFF
    return calculate_block_checksum_mikai(b, block_num) == b


def bswap32(v: int) -> int:
    return struct.unpack(">I", struct.pack("<I", v & 0xFFFFFFFF))[0]


def _mikai_word(d: Dump, idx: int) -> int:
    return int.from_bytes(d.block_bytes(idx), "big")


def mikai_uid_candidates(d: Dump) -> list[tuple[str, int]]:
    cands: list[tuple[str, int]] = []
    seen = set()

    def add(src: str, v: int) -> None:
        if v in (0, 0xFFFFFFFFFFFFFFFF) or v in seen:
            return
        seen.add(v)
        cands.append((src, v))

    s = (d.uid or "").strip().replace(" ", "").replace(":", "").replace("-", "").upper()
    if len(s) == 16:
        try:
            add("uid string", int(s, 16))
            add("uid string reversed", int.from_bytes(bytes.fromhex(s)[::-1], "big"))
        except ValueError:
            pass
    blk_uid = uid_from_blocks(d)
    if blk_uid and blk_uid != s:
        add("blocks 0-1", int(blk_uid, 16))
        add("blocks 0-1 reversed", int.from_bytes(bytes.fromhex(blk_uid)[::-1], "big"))
    return cands


def _mikai_decode_credit_word(raw: int, block_num: int, sk: int = 0) -> dict:
    v = encode_decode_block_mikai(raw ^ (sk & 0xFFFFFFFF))
    return {
        "raw": f"0x{raw:08X}",
        "decoded": f"0x{v:08X}",
        "credit_cents": v & 0xFFFF,
        "crc_ok": mikai_crc_ok(v, block_num),
    }


def mikai_analyze(d: Dump) -> dict:
    out: dict = {"available": False, "missing": []}
    required = [6, 0x18, 0x19, 0x21]
    missing = [b for b in required if b not in d.blocks]
    if missing:
        out["missing"] = missing
        out["note"] = "blocchi legacy mancanti: " + ", ".join(f"0x{b:02X}" for b in missing)
        return out
    out["available"] = True
    b6 = _mikai_word(d, 6)
    b18 = _mikai_word(d, 0x18)
    b19 = _mikai_word(d, 0x19)
    otp = ((~bswap32(b6)) + 1) & 0xFFFFFFFF
    dec18 = encode_decode_block_mikai(b18)
    dec19 = encode_decode_block_mikai(b19)
    vendor = (((dec18 & 0xFFFF) << 16) | (dec19 & 0xFFFF)) & 0xFFFFFFFF
    vendor_plus = (vendor + 1) & 0xFFFFFFFF
    vendor_reset = vendor == MIKAI_VENDOR_RESET
    vendor_mirror_ok: bool | None = None
    if 0x1C in d.blocks and 0x1D in d.blocks:
        # 0x1C/0x1D sono copie di 0x18/0x19 con CRC ricalcolato per il proprio block number
        b1c = _mikai_word(d, 0x1C)
        b1d = _mikai_word(d, 0x1D)
        dec1c = encode_decode_block_mikai(b1c)
        dec1d = encode_decode_block_mikai(b1d)
        vendor_mirror_ok = bool(
            mikai_crc_ok(dec18, 0x18) and mikai_crc_ok(dec19, 0x19)
            and mikai_crc_ok(dec1c, 0x1C) and mikai_crc_ok(dec1d, 0x1D)
            and (dec18 & 0xFFFFFF) == (dec1c & 0xFFFFFF)
            and (dec19 & 0xFFFFFF) == (dec1d & 0xFFFFFF)
        )

    raw21 = _mikai_word(d, 0x21)
    raw25 = _mikai_word(d, 0x25) if 0x25 in d.blocks else None
    raw23 = _mikai_word(d, 0x23) if 0x23 in d.blocks else None
    raw27 = _mikai_word(d, 0x27) if 0x27 in d.blocks else None

    candidates = mikai_uid_candidates(d)
    best = None
    tried = []
    for src, uid_int in candidates:
        sk = ((uid_int & 0xFFFFFFFF) * vendor_plus * otp) & 0xFFFFFFFF
        c21 = _mikai_decode_credit_word(raw21, 0x21, sk)
        c25 = _mikai_decode_credit_word(raw25, 0x25, sk) if raw25 is not None else None
        score = (1 if c21["crc_ok"] else 0) + (1 if c25 and c25["crc_ok"] else 0)
        tried.append({"source": src, "uid": f"0x{uid_int:016X}", "session_key": f"0x{sk:08X}", "score": score})
        if best is None or score > best["score"]:
            best = {"score": score, "source": src, "uid_int": uid_int, "sk": sk, "c21": c21, "c25": c25}
    if best is None:
        best = {"score": 0, "source": "none", "uid_int": None, "sk": 0, "c21": _mikai_decode_credit_word(raw21, 0x21, 0), "c25": (_mikai_decode_credit_word(raw25, 0x25, 0) if raw25 is not None else None)}

    c21 = best["c21"]
    c25 = best["c25"]
    credit_ok = bool(c21["crc_ok"] or (c25 and c25["crc_ok"]))
    if c21["crc_ok"]:
        credit_cents = c21["credit_cents"]
        credit_source = "0x21"
    elif c25 and c25["crc_ok"]:
        credit_cents = c25["credit_cents"]
        credit_source = "0x25"
    else:
        credit_cents = None
        credit_source = None
    credit_mismatch = bool(c21["crc_ok"] and c25 and c25["crc_ok"] and c21["credit_cents"] != c25["credit_cents"])

    c23 = _mikai_decode_credit_word(raw23, 0x23, 0) if raw23 is not None else None
    c27 = _mikai_decode_credit_word(raw27, 0x27, 0) if raw27 is not None else None
    prev_cents = None
    if c23 and c23["crc_ok"]:
        prev_cents = c23["credit_cents"]
    elif c27 and c27["crc_ok"]:
        prev_cents = c27["credit_cents"]

    lockid_marker: bool | None = None
    if 5 in d.blocks:
        lockid_marker = d.block_bytes(5)[3] == MIKAI_LOCKID_MARK
    lockid_active = bool(lockid_marker) and not credit_ok

    ptr: int | None = None
    if 0x3C in d.blocks:
        raw3c = _mikai_word(d, 0x3C)
        if raw3c != 0xFFFFFFFF:
            keymask = (_mikai_word(d, 7) & 0x00FFFFFF) if 7 in d.blocks else 0
            v = encode_decode_block_mikai(raw3c ^ keymask)
            if mikai_crc_ok(v, 0x3C):
                p = (v >> 16) & 0xFF
                if p <= 7:
                    ptr = p
    txns = []
    for i in range(8):
        idx = 0x34 + i
        if idx not in d.blocks:
            continue
        t = _mikai_word(d, idx)
        if t == 0xFFFFFFFF:
            continue
        txns.append({
            "slot": i,
            "block": f"0x{idx:02X}",
            "day": (t >> 27) & 0x1F,
            "month": (t >> 23) & 0x0F,
            "year": 2000 + ((t >> 16) & 0x7F),
            "credit_cents": t & 0xFFFF,
            "current": (ptr == i),
        })

    current_tx = next((t for t in txns if t["current"]), None)
    history_credit_cents = current_tx["credit_cents"] if current_tx else None
    history_credit_source = current_tx["block"] if current_tx else None

    block_checks = None
    if 7 in d.blocks:
        keymask = _mikai_word(d, 7) & 0x00FFFFFF
        ok = total = 0
        for i in range(0x10, SRIX4K_BLOCKS):
            if i not in d.blocks:
                continue
            b = _mikai_word(d, i)
            if b == 0xFFFFFFFF:
                continue
            if 0x34 <= i < 0x3C:
                continue
            total += 1
            if (mikai_crc_ok(b, i) or mikai_crc_ok(encode_decode_block_mikai(b), i)
                    or mikai_crc_ok(encode_decode_block_mikai(b ^ best["sk"]), i)
                    or mikai_crc_ok(encode_decode_block_mikai(b ^ keymask), i)):
                ok += 1
        block_checks = {"ok": ok, "total": total}

    keyid: int | None = None
    keyid_ok: bool | None = None
    if 7 in d.blocks:
        keyid = _mikai_word(d, 7) & 0x00FFFFFF
        if 0x11 in d.blocks and 0x15 in d.blocks:
            m1 = _mikai_word(d, 0x11)
            m2 = _mikai_word(d, 0x15)
            keyid_ok = bool(
                keyid not in (0, 0xFFFFFF)
                and (m1 & 0x00FFFFFF) == keyid
                and (m2 & 0x00FFFFFF) == keyid
                and mikai_crc_ok(m1, 0x11)
                and mikai_crc_ok(m2, 0x15)
            )

    if lockid_active:
        verdict = "LOCK ID ATTIVO: marker 0x7F su block 0x05 e CRC credito non valido; il lettore usa formato/chiave Lock ID, il formato legacy non si applica"
    elif lockid_marker and credit_ok:
        verdict = "marker 0x7F presente su block 0x05 ma credito legacy valido: formato riconoscibile, il lettore potrebbe comunque richiedere Lock ID"
    elif credit_ok and keyid_ok is False:
        verdict = "CRC credito legacy valido ma key ID/mirror 0x07/0x11/0x15 non coerenti: dump parziale o atipico, verificare prima di scrivere"
    elif credit_ok:
        verdict = "formato legacy Mikai valido (nessun Lock ID); patch credito applicabile"
    else:
        verdict = "formato non riconosciuto: CRC 0x21/0x25 non valido (UID/vendor errati, dump parziale o chiave nuova)"

    out.update({
        "uid_source": best["source"],
        "uid_int": f"0x{best['uid_int']:016X}" if best["uid_int"] is not None else None,
        "keyid": f"0x{keyid:06X}" if keyid is not None else None,
        "keyid_ok": keyid_ok,
        "otp": f"0x{otp:08X}",
        "block18_decoded": f"0x{dec18:08X}",
        "block19_decoded": f"0x{dec19:08X}",
        "vendor": f"0x{vendor:08X}",
        "vendor_reset": vendor_reset,
        "vendor_mirror_ok": vendor_mirror_ok,
        "session_key": f"0x{best['sk']:08X}",
        "uid_candidates": tried,
        "credit_ok": credit_ok,
        "credit_cents": credit_cents,
        "credit_eur": cents_to_eur(credit_cents) if credit_cents is not None else None,
        "credit_source": credit_source,
        "credit_0x21": c21,
        "credit_0x25": c25,
        "credit_mismatch": credit_mismatch,
        "prev_cents": prev_cents,
        "prev_eur": cents_to_eur(prev_cents) if prev_cents is not None else None,
        "prev_0x23": c23,
        "prev_0x27": c27,
        "lockid_marker": lockid_marker,
        "lockid_active": lockid_active,
        "transactions": txns,
        "tx_pointer": ptr,
        "history_credit_cents": history_credit_cents,
        "history_credit_eur": cents_to_eur(history_credit_cents) if history_credit_cents is not None else None,
        "history_credit_source": history_credit_source,
        "block_checks": block_checks,
        "verdict": verdict,
    })
    return out


def mikai_encode_block(credit_cents: int, block_num: int, sk: int = 0) -> bytes:
    v = calculate_block_checksum_mikai(credit_cents & 0xFFFF, block_num)
    v = encode_decode_block_mikai(v) ^ (sk & 0xFFFFFFFF)
    return struct.pack(">I", v & 0xFFFFFFFF)


def mikai_plan_credit(d: Dump, new_cents: int, day: int | None = None,
                      month: int | None = None, year: int | None = None) -> dict:
    if not (0 <= int(new_cents) <= 0xFFFF):
        raise ValueError("credito fuori range 0..65535 centesimi")
    new_cents = int(new_cents)
    an = mikai_analyze(d)
    if not an.get("available"):
        raise ValueError("blocchi legacy mancanti: " + ", ".join(f"0x{b:02X}" for b in an.get("missing", [])))
    if not an.get("credit_ok"):
        raise ValueError("credito legacy non decodificabile (CRC 0x21/0x25 fallito): probabile Lock ID attivo o formato non legacy; patch legacy non applicabile")
    if 7 not in d.blocks:
        raise ValueError("block 0x07 assente: serve per il puntatore transazioni")
    today = dt.date.today()
    day = today.day if day is None else int(day)
    month = today.month if month is None else int(month)
    if year is None:
        year = today.year % 100
    else:
        year = int(year)
        if year > 100:
            year -= 2000
    if not (1 <= day <= 31):
        raise ValueError("giorno fuori range 1..31")
    if not (1 <= month <= 12):
        raise ValueError("mese fuori range 1..12")
    if not (0 <= year <= 99):
        raise ValueError("anno fuori range (0..99 o 2000..2099)")

    sk = int(an["session_key"], 16)
    keymask = _mikai_word(d, 7) & 0x00FFFFFF
    current = 7
    if 0x3C in d.blocks:
        raw3c = _mikai_word(d, 0x3C)
        if raw3c != 0xFFFFFFFF:
            v = encode_decode_block_mikai(raw3c ^ keymask)
            if mikai_crc_ok(v, 0x3C):
                p = (v >> 16) & 0xFF
                if p <= 7:
                    current = p
    slot = (current + 1) & 7
    old_credit = int(an["credit_cents"])

    blocks: dict[int, bytes] = {}
    blocks[0x21] = mikai_encode_block(new_cents, 0x21, sk)
    blocks[0x25] = mikai_encode_block(new_cents, 0x25, sk)
    blocks[0x23] = mikai_encode_block(old_credit, 0x23, 0)
    blocks[0x27] = mikai_encode_block(old_credit, 0x27, 0)
    hist_word = ((day & 0x1F) << 27) | ((month & 0x0F) << 23) | ((year & 0x7F) << 16) | (new_cents & 0xFFFF)
    blocks[0x34 + slot] = struct.pack(">I", hist_word)
    ptr_block = calculate_block_checksum_mikai((slot << 16) & 0xFFFFFFFF, 0x3C)
    ptr_block = encode_decode_block_mikai(ptr_block) ^ keymask
    blocks[0x3C] = struct.pack(">I", ptr_block & 0xFFFFFFFF)

    changes = []
    for idx in sorted(blocks):
        old = d.blocks.get(idx, "--------")
        changes.append({"block": idx, "old": old, "new": blocks[idx].hex().upper()})

    return {
        "uid": d.uid,
        "session_key": an["session_key"],
        "old_credit_cents": old_credit,
        "old_credit_eur": cents_to_eur(old_credit),
        "new_credit_cents": new_cents,
        "new_credit_eur": cents_to_eur(new_cents),
        "slot": slot,
        "date": f"{day:02d}/{month:02d}/{2000 + year:04d}",
        "blocks": {k: v.hex().upper() for k, v in blocks.items()},
        "changes": changes,
        "date_tuple": (day, month, year),
    }


def apply_plan_to_dump(d: Dump, plan: dict) -> Dump:
    out = Dump(uid=d.uid, chip=d.chip, blocks=dict(d.blocks), meta=dict(d.meta))
    for k, v in plan["blocks"].items():
        out.set_block(int(k), bytes.fromhex(v))
    return out


def build_selftest_dump() -> Dump:
    raw = bytes.fromhex(MIKAI_SELFTEST_DUMP)
    if len(raw) != SRIX4K_BLOCKS * BLOCK_SIZE:
        raise ValueError(f"selftest dump size errata: {len(raw)}")
    blocks = {i: raw[i * 4:(i + 1) * 4].hex().upper() for i in range(SRIX4K_BLOCKS)}
    return Dump(uid=MIKAI_SELFTEST_UID, chip="ST25TB04K", blocks=blocks, meta={"source": "proxmark3 selftest"})


def run_selftest(echo: bool = True) -> int:
    """Selftest algoritmo legacy + patch offline. Ritorna numero di fallimenti."""
    failures = 0

    def check(name: str, cond: bool, detail: str = "") -> None:
        nonlocal failures
        if not cond:
            failures += 1
        if echo:
            print(f"[{'OK' if cond else 'FAIL'}] {name}" + (f" ({detail})" if detail else ""))

    for enc, dec in [(0xC04F42C5, 0xD7003139), (0xC1484807, 0xD4002943), (0xC0C60848, 0xF1001A20)]:
        check(f"scramble {enc:08X}->{dec:08X}", encode_decode_block_mikai(enc) == dec and encode_decode_block_mikai(dec) == enc)
    d = build_selftest_dump()
    an = mikai_analyze(d)
    check("analyze available", bool(an.get("available")))
    check("vendor reset", an.get("vendor") == f"0x{MIKAI_VENDOR_RESET:08X}", str(an.get("vendor")))
    check("session key", an.get("session_key") == "0xA5639618", str(an.get("session_key")))
    check("credit 0.00", bool(an.get("credit_ok")) and an.get("credit_cents") == 0, str(an.get("credit_cents")))
    bc = an.get("block_checks") or {}
    check("block checks 48/48", bc.get("ok") == 48 and bc.get("total") == 48, f"{bc.get('ok')}/{bc.get('total')}")
    check("lockid marker assente", an.get("lockid_marker") is False, str(an.get("lockid_marker")))
    plan = mikai_plan_credit(d, 1234, day=23, month=12, year=26)
    d2 = apply_plan_to_dump(d, plan)
    an2 = mikai_analyze(d2)
    check("patch credit 1234", bool(an2.get("credit_ok")) and an2.get("credit_cents") == 1234, str(an2.get("credit_cents")))
    check("patch prev 0", an2.get("prev_cents") == 0, str(an2.get("prev_cents")))
    txs = an2.get("transactions") or []
    check("patch history slot 0", len(txs) == 1 and txs[0]["slot"] == 0 and txs[0]["credit_cents"] == 1234 and txs[0]["current"], str(txs))
    check("patch pointer 0", an2.get("tx_pointer") == 0, str(an2.get("tx_pointer")))
    bc2 = an2.get("block_checks") or {}
    check("block checks post-patch", bc2.get("ok") == bc2.get("total") and bc2.get("total", 0) > 48, f"{bc2.get('ok')}/{bc2.get('total')}")
    if echo:
        print(f"SELFTEST: {'PASS' if failures == 0 else 'FAIL'} (errori={failures})")
    return failures
