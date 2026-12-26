from __future__ import annotations

import pathlib
import subprocess

import pytest

from mykey_killer import backends as bk
from mykey_killer.backends import BackendError, LibNFCBackend, PCSCCBackend, PM3Backend

UID_DISPLAY = "D0021A7B449012E1"
UID_AIR = bytes.fromhex(UID_DISPLAY)[::-1]


class FakePN532:
    def __init__(self, uid_air: bytes = UID_AIR):
        self.regs = {0x6302: 0x00, 0x6303: 0x00, 0x6305: 0x00, 0x6318: 0x00, 0x6319: 0x00}
        self.mem = {i: b"\xFF\xFF\xFF\xFF" for i in range(128)}
        self.uid_air = uid_air
        self.chip_id = 0x5A
        self.selected = False
        self.split_uid = False
        self.frames: list[list[int]] = []
        self.reg_writes: list[tuple[int, int]] = []
        self.initial_rf_off = False
        self.fail_next_status: int | None = None

    def _thru(self, payload: list[int]) -> list[int]:
        if payload == [0x06, 0x00]:
            self.selected = False
            return [0xD5, 0x43, 0x00, self.chip_id]
        if payload == [0x0E, self.chip_id]:
            self.selected = True
            return [0xD5, 0x43, 0x00, 0x00]
        if not self.selected:
            return [0xD5, 0x43, 0x01]
        if payload == [0x0B]:
            if self.split_uid:
                return [0xD5, 0x43, 0x40] + list(self.uid_air[:3])
            return [0xD5, 0x43, 0x00] + list(self.uid_air)
        if payload and payload[0] == 0x08 and len(payload) == 2:
            return [0xD5, 0x43, 0x00] + list(self.mem[payload[1]])
        if payload and payload[0] == 0x09 and len(payload) == 6:
            self.mem[payload[1]] = bytes(payload[2:6])
            return [0xD5, 0x43, 0x01]
        return [0xD5, 0x43, 0x12]

    def handle(self, frame: list[int]) -> list[int] | None:
        self.frames.append(frame)
        if frame == [0xFF, 0x00, 0x48, 0x00, 0x00]:
            return list(b"ACR122U212")
        assert frame[:4] == [0xFF, 0x00, 0x00, 0x00], frame
        lc = frame[4]
        body = frame[5:5 + lc]
        assert body[0] == 0xD4
        cmd = body[1:]
        code = cmd[0]
        if code == 0x06:
            addr = (cmd[1] << 8) | cmd[2]
            return [0xD5, 0x07, self.regs.get(addr, 0)]
        if code == 0x08:
            addr = (cmd[1] << 8) | cmd[2]
            self.regs[addr] = cmd[3]
            self.reg_writes.append((addr, cmd[3]))
            return [0xD5, 0x09]
        if code == 0x42:
            payload = cmd[1:]
            if payload == []:
                if self.split_uid:
                    return [0xD5, 0x43, 0x00] + list(self.uid_air[3:])
                return [0xD5, 0x43, 0x01]
            if self.fail_next_status is not None:
                st = self.fail_next_status
                self.fail_next_status = None
                return [0xD5, 0x43, st]
            return self._thru(payload)
        raise AssertionError(f"cmd sconosciuto {code:#x}")


class FakeT1Connection:
    def __init__(self, chip: FakePN532):
        self.chip = chip
        self.protocol = 2
        self.connected = False

    def getProtocol(self):
        return self.protocol

    def connect(self, **kwargs):
        self.connected = True

    def disconnect(self):
        self.connected = False

    def release(self):
        pass

    def transmit(self, frame):
        resp = self.chip.handle(list(frame))
        if resp is None:
            return [], 0x63, 0x00
        return list(resp), 0x90, 0x00

    def control(self, code, frame):
        raise AssertionError("control non atteso in T=1")


class FakeT0Connection(FakeT1Connection):
    def __init__(self, chip: FakePN532):
        super().__init__(chip)
        self.protocol = 1
        self.pending: list[int] = []

    def transmit(self, frame):
        frame = list(frame)
        if frame[:2] == [0xFF, 0xC0]:
            le = frame[4]
            assert le == len(self.pending)
            data = self.pending[:-2]
            self.pending = []
            return list(data), 0x90, 0x00
        resp = self.chip.handle(frame)
        payload = list(resp) + [0x90, 0x00]
        self.pending = payload
        return [], 0x61, len(payload)


class FakeDirectConnection(FakeT1Connection):
    def __init__(self, chip: FakePN532):
        super().__init__(chip)
        self.protocol = 0
        self.control_codes: list[int] = []

    def transmit(self, frame):
        raise AssertionError("transmit non atteso in DIRECT")

    def control(self, code, frame):
        self.control_codes.append(code)
        resp = self.chip.handle(list(frame))
        return list(resp) + [0x90, 0x00]


class FakeSrixApduConnection:
    def __init__(self, uid_display: str = UID_DISPLAY):
        self.protocol = 2
        self.mem = {i: b"\xFF\xFF\xFF\xFF" for i in range(128)}
        self.uid_air = bytes.fromhex(uid_display)[::-1]
        self.frames: list[list[int]] = []
        self.polling: list[int] | None = None

    def getProtocol(self):
        return self.protocol

    def connect(self, **kwargs):
        pass

    def disconnect(self):
        pass

    def release(self):
        pass

    def control(self, code, frame):
        raise RuntimeError("control non disponibile in questo test")

    def transmit(self, frame):
        frame = list(frame)
        self.frames.append(frame)
        if frame == bk.ACR_ESCAPE_SET_SRIX_POLLING:
            self.polling = list(frame)
            return [0xE1, 0x00, 0x00, 0x00, 0x02, 0x47, 0x05], 0x90, 0x00
        if frame == bk.ACR_ESCAPE_GET_FIRMWARE:
            fw = b"ACR1552 R FW 1.00.00"
            return [0xE1, 0x00, 0x00, 0x00, len(fw)] + list(fw), 0x90, 0x00
        if frame == [0xFF, 0xCA, 0x00, 0x00, 0x00]:
            return list(self.uid_air), 0x90, 0x00
        if frame[:3] == [0xFF, 0xB0, 0x00] and len(frame) == 5:
            blk = frame[3]
            return list(self.mem[blk]), 0x90, 0x00
        if frame[:3] == [0xFF, 0xD6, 0x00] and len(frame) == 9:
            blk = frame[3]
            self.mem[blk] = bytes(frame[5:9])
            return [], 0x90, 0x00
        raise AssertionError(f"APDU inatteso: {frame}")


class FakeSrixReader:
    def __init__(self, name: str = "ACS ACR1552 1S CL Reader PICC 0"):
        self.name = name
        self.polling_enabled = False
        self.normal_attempts = 0

    def __str__(self) -> str:
        return self.name

    def createConnection(self):
        reader = self

        class Conn:
            def __init__(self):
                self.protocol = 0

            def setProtocol(self, p):
                self.protocol = p

            def connect(self, protocol=None, mode=None, disposition=None):
                if protocol is None:
                    return
                reader.normal_attempts += 1
                if not reader.polling_enabled:
                    raise RuntimeError("No smart card inserted")

            def control(self, code, frame):
                if list(frame) == bk.ACR_ESCAPE_SET_SRIX_POLLING:
                    reader.polling_enabled = True
                    return [0xE1, 0x00, 0x00, 0x00, 0x02, 0x47, 0x05]
                raise RuntimeError("escape non supportato")

            def disconnect(self):
                pass

            def release(self):
                pass

            def getProtocol(self):
                return 2

        return Conn()


def make_backend(conn, chip):
    b = PCSCCBackend.__new__(PCSCCBackend)
    b._scard = None
    b._direct = conn.protocol == 0
    b.reader = object()
    b.connection = conn
    b.firmware = ""
    b.reader_index = 0
    b.transport_mode = b._detect_mode()
    b._srix_configured = False
    b._srix_selected = False
    b._apdu_mode = False
    b._srix_apdu_configured = False
    return b


def test_pcsc_acr1552u_srix_apdu():
    conn = FakeSrixApduConnection()
    b = PCSCCBackend(reader=FakeSrixReader(), connection=conn)
    assert b._apdu_mode is True
    assert b.transport_mode == "T1"
    assert b.get_uid() == UID_DISPLAY
    assert conn.polling == bk.ACR_ESCAPE_SET_SRIX_POLLING
    assert conn.frames.count(bk.ACR_ESCAPE_SET_SRIX_POLLING) == 1
    conn.mem[7] = bytes.fromhex("64954319")
    assert b.read_block(7) == bytes.fromhex("64954319")
    new = bytes.fromhex("DEADBEEF")
    b.write_block(7, new)
    assert conn.mem[7] == new
    assert [0xFF, 0xD6, 0x00, 0x07, 0x04, 0xDE, 0xAD, 0xBE, 0xEF] in conn.frames
    info = b.info()
    assert info["firmware"] == "ACR1552 R FW 1.00.00"
    assert "ACR1552" in info["reader"]


def test_pcsc_acr1552u_detects_and_reenables_polling():
    reader = FakeSrixReader()
    b = PCSCCBackend.__new__(PCSCCBackend)
    b._scard = None
    b._direct = False
    b._apdu_mode = PCSCCBackend._is_acr_srix_reader(reader)
    b._srix_apdu_configured = False
    assert b._apdu_mode is True
    conn = b._connect_reader(reader)
    assert conn.getProtocol() == 2
    assert reader.polling_enabled is True
    assert reader.normal_attempts >= 2


def test_pcsc_acr_reader_detection():
    assert PCSCCBackend._is_acr_srix_reader("ACS ACR1552 1S CL Reader PICC 0")
    assert PCSCCBackend._is_acr_srix_reader("ACS ACR1555U Secure Bluetooth NFC Reader")
    assert not PCSCCBackend._is_acr_srix_reader("ACS ACR122U PICC Interface 0")
    assert not PCSCCBackend._is_acr_srix_reader(object())


def test_pcsc_full_flow_t1():
    chip = FakePN532()
    conn = FakeT1Connection(chip)
    b = make_backend(conn, chip)
    assert b.transport_mode == "T1"
    assert b.get_uid() == UID_DISPLAY
    data = bytes.fromhex("64954319")
    chip.mem[7] = data
    assert b.read_block(7) == data
    new = bytes.fromhex("DEADBEEF")
    b.write_block(7, new)
    assert chip.mem[7] == new
    # configurazione registri ISO14443B2SR
    assert chip.regs[0x6302] == 0x83  # framing B + CRC, speed 106
    assert chip.regs[0x6303] == 0x83
    assert chip.regs[0x6305] == 0x07
    assert chip.regs[0x6318] == 0x3F
    assert chip.regs[0x6319] == 0x12
    # comandi SRIX inviati
    thru = [f[7:] for f in chip.frames if f[:4] == [0xFF, 0, 0, 0] and f[5] == 0xD4 and f[6] == 0x42]
    assert [0x06, 0x00] in thru
    assert [0x0E, chip.chip_id] in thru
    assert [0x0B] in thru
    assert [0x08, 7] in thru
    assert [0x09, 7] + list(new) in thru


def test_pcsc_t0_get_response():
    chip = FakePN532()
    conn = FakeT0Connection(chip)
    b = make_backend(conn, chip)
    assert b.transport_mode == "T0"
    assert b.get_uid() == UID_DISPLAY
    assert b.read_block(7) == b"\xFF\xFF\xFF\xFF"


def test_pcsc_direct_mode():
    chip = FakePN532()
    conn = FakeDirectConnection(chip)
    b = make_backend(conn, chip)
    assert b.transport_mode == "DIRECT"
    assert b.get_uid() == UID_DISPLAY
    info = b.info()
    assert info["transport"] == "DIRECT"
    assert info["firmware"] == "ACR122U212"
    from smartcard.scard import SCARD_CTL_CODE
    assert conn.control_codes and all(c == SCARD_CTL_CODE(3500) for c in conn.control_codes)


def test_pcsc_mi_continuation():
    chip = FakePN532()
    chip.split_uid = True
    conn = FakeT1Connection(chip)
    b = make_backend(conn, chip)
    assert b.get_uid() == UID_DISPLAY
    cont = [f for f in chip.frames if f[:4] == [0xFF, 0, 0, 0] and f[4] == 2 and f[5:7] == [0xD4, 0x42]]
    assert len(cont) >= 1


def test_pcsc_write_timeout_is_ok():
    chip = FakePN532()
    conn = FakeT1Connection(chip)
    b = make_backend(conn, chip)
    b.write_block(5, b"\xFE\xFF\xFF\xFF")
    assert chip.mem[5] == b"\xFE\xFF\xFF\xFF"


def test_pcsc_write_verify_mismatch():
    chip = FakePN532()
    conn = FakeT1Connection(chip)

    b = make_backend(conn, chip)
    orig_thru = b._thru

    def sabotage(payload, allow_timeout=False):
        if payload and payload[0] == 0x09:
            return b""
        return orig_thru(payload, allow_timeout=allow_timeout)

    b._thru = sabotage
    with pytest.raises(BackendError, match="verify mismatch"):
        b.write_block(5, b"\x01\x02\x03\x04")


def test_pcsc_select_recovery_after_error():
    chip = FakePN532()
    conn = FakeT1Connection(chip)
    b = make_backend(conn, chip)
    assert b.get_uid() == UID_DISPLAY
    chip.fail_next_status = 0x01
    with pytest.raises(BackendError, match="status 0x01"):
        b.read_block(3)
    assert b._srix_selected is False
    assert b.read_block(3) == b"\xFF\xFF\xFF\xFF"


def test_pcsc_register_rmw_skips_equal_write():
    chip = FakePN532()
    conn = FakeT1Connection(chip)
    b = make_backend(conn, chip)
    b._configure_srix()
    n = len(chip.reg_writes)
    b._srix_configured = False
    b._configure_srix()
    assert len(chip.reg_writes) == n


def _fake_run_factory(chip_mem: dict, chip_uid: str, calls: list):
    def fake_run(args, capture_output=True, text=True, timeout=60, check=False, **kwargs):
        calls.append(list(args))
        exe = pathlib.Path(args[0]).name
        if exe.endswith("srix-dump"):
            out_path = pathlib.Path(args[-1])
            out_path.write_bytes(b"".join(chip_mem[i] for i in range(128)))
            stdout = f"UID: {chip_uid}\n" + "\n".join(
                f"[{i:02X}] {' '.join(f'{b:02X}' for b in chip_mem[i])} --- eeprom" for i in range(4)
            )
            return subprocess.CompletedProcess(args, 0, stdout, "")
        if exe.endswith("srix-restore"):
            path = pathlib.Path(args[-1])
            data = path.read_bytes()
            for i in range(128):
                chip_mem[i] = data[i * 4:(i + 1) * 4]
            return subprocess.CompletedProcess(args, 0, "restored", "")
        if exe.endswith("srix-read"):
            return subprocess.CompletedProcess(args, 0, "read", "")
        raise AssertionError(args)
    return fake_run


def test_libnfc_backend(monkeypatch):
    chip_mem = {i: b"\xFF\xFF\xFF\xFF" for i in range(128)}
    chip_mem[7] = bytes.fromhex("DEADBEEF")
    calls: list = []
    fake_run = _fake_run_factory(chip_mem, UID_DISPLAY, calls)
    monkeypatch.setattr(bk, "_which", lambda name: f"/usr/bin/{name}")
    monkeypatch.setattr(bk.subprocess, "run", fake_run)
    b = LibNFCBackend()
    assert b.get_uid() == UID_DISPLAY
    assert b.read_block(7) == bytes.fromhex("DEADBEEF")
    b.write_block(7, bytes.fromhex("CAFEBABE"))
    assert chip_mem[7] == bytes.fromhex("CAFEBABE")
    assert b.read_block(7) == bytes.fromhex("CAFEBABE")
    names = [pathlib.Path(c[0]).name for c in calls]
    assert names[0] == "srix-dump" and "srix-restore" in names
    assert b.info()["backend"] == "libnfc"


def test_libnfc_parse_stdout_fallback(monkeypatch):
    calls: list = []
    chip_mem = {i: b"\xFF\xFF\xFF\xFF" for i in range(128)}
    chip_mem[5] = bytes.fromhex("FEFFFFFF")
    chip_mem[6] = bytes.fromhex("01020304")

    def fake_run(args, capture_output=True, text=True, timeout=60, check=False, **kwargs):
        calls.append(args)
        stdout = f"UID: {UID_DISPLAY}\n"
        for i in (5, 6):
            stdout += f"[{i:02X}] {' '.join(f'{x:02X}' for x in chip_mem[i])} --- eeprom\n"
        return subprocess.CompletedProcess(args, 0, stdout, "")

    monkeypatch.setattr(bk, "_which", lambda name: name if "srix" in name else None)
    monkeypatch.setattr(bk.subprocess, "run", fake_run)
    b = LibNFCBackend()
    assert b.read_block(5) == bytes.fromhex("FEFFFFFF")
    assert b.read_blocks([5, 6])[6] == bytes.fromhex("01020304")
    assert b.get_uid() == UID_DISPLAY


def test_libnfc_missing_tool(monkeypatch):
    monkeypatch.setattr(bk, "_which", lambda name: None)
    with pytest.raises(BackendError):
        LibNFCBackend()


def _make_pm3(monkeypatch, mem: dict, uid: str = UID_DISPLAY):
    calls: list = []

    def fake_run(args, capture_output=True, text=True, timeout=60, check=False, **kwargs):
        calls.append(list(args))
        cmd = args[args.index("-c") + 1]
        if cmd == "hf 14b info":
            out = f"[+] UID: {' '.join(uid[i:i+2] for i in range(0, 16, 2))}\n"
            return subprocess.CompletedProcess(args, 0, out, "")
        if cmd.startswith("hf 14b rdbl -b "):
            blk = int(cmd.split()[-1])
            d = mem[blk]
            out = f"[+] block {blk:02d}... {d[0]:02X} {d[1]:02X} {d[2]:02X} {d[3]:02X} | ....\n"
            return subprocess.CompletedProcess(args, 0, out, "")
        if cmd.startswith("hf 14b wrbl -b "):
            parts = cmd.split()
            blk = int(parts[4])
            hexs = parts[6]
            mem[blk] = bytes.fromhex(hexs)
            out = "[+] SRx write block ( ok )\n"
            return subprocess.CompletedProcess(args, 0, out, "")
        raise AssertionError(cmd)

    monkeypatch.setattr(bk, "_which", lambda name: "pm3")
    monkeypatch.setattr(bk.subprocess, "run", fake_run)
    return PM3Backend(), calls


def test_pm3_backend(monkeypatch):
    mem = {i: b"\xFF\xFF\xFF\xFF" for i in range(128)}
    mem[7] = bytes.fromhex("11223344")
    b, calls = _make_pm3(monkeypatch, mem)
    assert b.get_uid() == UID_DISPLAY
    assert b.read_block(7) == bytes.fromhex("11223344")
    b.write_block(7, bytes.fromhex("55667788"))
    assert mem[7] == bytes.fromhex("55667788")
    cmds = [c[c.index("-c") + 1] for c in calls]
    assert "hf 14b info" in cmds
    assert "hf 14b rdbl -b 7" in cmds
    assert "hf 14b wrbl -b 7 -d 55667788" in cmds


def test_pm3_write_failure(monkeypatch):
    def fake_run(args, capture_output=True, text=True, timeout=60, check=False, **kwargs):
        cmd = args[args.index("-c") + 1]
        if cmd.startswith("hf 14b wrbl"):
            return subprocess.CompletedProcess(args, 0, "[!] SRx write block ( fail )\n", "")
        out = "[+] block 00... FF FF FF FF | ....\n"
        return subprocess.CompletedProcess(args, 0, out, "")

    monkeypatch.setattr(bk, "_which", lambda name: "pm3")
    monkeypatch.setattr(bk.subprocess, "run", fake_run)
    b = PM3Backend()
    with pytest.raises(BackendError):
        b.write_block(0, b"\x00\x00\x00\x00")


class FakeMultiGRConnection(FakeT1Connection):
    def __init__(self, chip):
        super().__init__(chip)
        self.protocol = 1
        self.step = 0
        self.gr_calls: list[int] = []

    def transmit(self, frame):
        frame = list(frame)
        if frame[:2] == [0xFF, 0xC0]:
            self.gr_calls.append(frame[4])
            self.step += 1
            if self.step == 1:
                return [0xD5, 0x03], 0x61, 3
            return [0x32, 0x06, 0x07], 0x90, 0x00
        return [], 0x61, 5


class Fake6CConnection(FakeT1Connection):
    def __init__(self, chip):
        super().__init__(chip)
        self.protocol = 1
        self.gr_calls: list[int] = []

    def transmit(self, frame):
        frame = list(frame)
        if frame[:2] == [0xFF, 0xC0]:
            self.gr_calls.append(frame[4])
            return [0xD5, 0x03, 0x32, 0x06, 0x07], 0x90, 0x00
        return [], 0x6C, 5


def test_pcsc_get_response_loop():
    chip = FakePN532()
    conn = FakeMultiGRConnection(chip)
    b = make_backend(conn, chip)
    assert b._send_frame([0x02]) == [0x32, 0x06, 0x07]
    assert conn.gr_calls == [5, 3]


def test_pcsc_get_response_6c_retry():
    chip = FakePN532()
    conn = Fake6CConnection(chip)
    b = make_backend(conn, chip)
    assert b._send_frame([0x02]) == [0x32, 0x06, 0x07]
    assert conn.gr_calls == [5]


class FakeNadContinuationConnection(FakeT1Connection):
    def __init__(self, chip):
        super().__init__(chip)
        self.protocol = 1

    def transmit(self, frame):
        frame = list(frame)
        if frame == [0xFF, 0x00, 0x00, 0x00, 3, 0xD4, 0x42, 0x0B]:
            return [0xD5, 0x43, 0x40, 0xE1, 0x12, 0x90, 0x44], 0x90, 0x00
        if frame == [0xFF, 0x00, 0x00, 0x00, 2, 0xD4, 0x42]:
            return [0xD5, 0x43, 0x80], 0x90, 0x00
        raise AssertionError(frame)


def test_pcsc_mi_continuation_rejects_nad():
    chip = FakePN532()
    conn = FakeNadContinuationConnection(chip)
    b = make_backend(conn, chip)
    with pytest.raises(BackendError, match="NAD"):
        b._thru([0x0B])


def test_pcsc_block_range_127():
    chip = FakePN532()
    conn = FakeT1Connection(chip)
    b = make_backend(conn, chip)
    with pytest.raises(ValueError):
        b.read_block(128)
    with pytest.raises(ValueError):
        b.write_block(128, b"\x00\x00\x00\x00")
    with pytest.raises(ValueError):
        b.read_block(-1)


def test_libnfc_retry_without_y(monkeypatch):
    calls: list = []
    chip_mem = {i: b"\xFF\xFF\xFF\xFF" for i in range(128)}
    chip_mem[7] = bytes.fromhex("CAFEBABE")

    def fake_run(args, capture_output=True, text=True, timeout=60, check=False, **kwargs):
        calls.append(list(args))
        exe = pathlib.Path(args[0]).name
        if "-y" in args:
            if exe.endswith("srix-dump"):
                return subprocess.CompletedProcess(args, 2, "", "invalid option -- 'y'")
            return subprocess.CompletedProcess(args, 0, f"Usage: {args[0]} <dump.bin> [-h] [-v] [-t x4k|512]\n", "")
        if exe.endswith("srix-dump"):
            pathlib.Path(args[-1]).write_bytes(b"".join(chip_mem[i] for i in range(128)))
            return subprocess.CompletedProcess(args, 0, f"UID: {UID_DISPLAY}\n", "")
        if exe.endswith("srix-restore"):
            data = pathlib.Path(args[-1]).read_bytes()
            for i in range(128):
                chip_mem[i] = data[i * 4:(i + 1) * 4]
            return subprocess.CompletedProcess(args, 0, "ok", "")
        raise AssertionError(args)

    monkeypatch.setattr(bk, "_which", lambda name: f"/usr/bin/{name}")
    monkeypatch.setattr(bk.subprocess, "run", fake_run)
    b = LibNFCBackend()
    assert b.get_uid() == UID_DISPLAY
    b.write_block(7, bytes.fromhex("DEADBEEF"))
    assert chip_mem[7] == bytes.fromhex("DEADBEEF")
    dump_calls = [c for c in calls if "dump" in c[0]]
    assert any("-y" in c for c in dump_calls) and any("-y" not in c for c in dump_calls)
    restore_calls = [c for c in calls if "restore" in c[0]]
    assert any("-y" in c for c in restore_calls) and any("-y" not in c for c in restore_calls)


def test_libnfc_uid_not_inferred_from_otp_blocks(monkeypatch):
    chip_mem = {i: b"\xFF\xFF\xFF\xFF" for i in range(128)}

    def fake_run(args, capture_output=True, text=True, timeout=60, check=False, **kwargs):
        pathlib.Path(args[-1]).write_bytes(b"".join(chip_mem[i] for i in range(128)))
        return subprocess.CompletedProcess(args, 0, "no uid line here\n", "")

    monkeypatch.setattr(bk, "_which", lambda name: f"/usr/bin/{name}")
    monkeypatch.setattr(bk.subprocess, "run", fake_run)
    b = LibNFCBackend()
    with pytest.raises(BackendError, match="UID non disponibile"):
        b.get_uid()


def test_libnfc_block_range_127(monkeypatch):
    chip_mem = {i: b"\xFF\xFF\xFF\xFF" for i in range(128)}

    def fake_run(args, capture_output=True, text=True, timeout=60, check=False, **kwargs):
        pathlib.Path(args[-1]).write_bytes(b"".join(chip_mem[i] for i in range(128)))
        return subprocess.CompletedProcess(args, 0, f"UID: {UID_DISPLAY}\n", "")

    monkeypatch.setattr(bk, "_which", lambda name: f"/usr/bin/{name}")
    monkeypatch.setattr(bk.subprocess, "run", fake_run)
    b = LibNFCBackend()
    with pytest.raises(ValueError):
        b.read_block(128)
    with pytest.raises(ValueError):
        b.write_block(128, b"\x00\x00\x00\x00")


def test_pm3_contiguous_hex_output(monkeypatch):
    def fake_run(args, capture_output=True, text=True, timeout=60, check=False, **kwargs):
        cmd = args[args.index("-c") + 1]
        if cmd == "hf 14b info":
            return subprocess.CompletedProcess(args, 0, f" UID: {UID_DISPLAY}\n", "")
        if cmd.startswith("hf 14b rdbl -b "):
            return subprocess.CompletedProcess(args, 0, "[+] block 07... 11223344 | ..\"3\n", "")
        raise AssertionError(cmd)

    monkeypatch.setattr(bk, "_which", lambda name: "pm3")
    monkeypatch.setattr(bk.subprocess, "run", fake_run)
    b = PM3Backend()
    assert b.get_uid() == UID_DISPLAY
    assert b.read_block(7) == bytes.fromhex("11223344")
    with pytest.raises(ValueError):
        b.read_block(128)
    with pytest.raises(ValueError):
        b.write_block(128, b"\x00\x00\x00\x00")


def test_file_backend_block_range_127(tmp_path):
    from mykey_killer.core import build_selftest_dump, save_dump

    jp, _bp = save_dump(build_selftest_dump(), tmp_path / "d")
    fb = bk.FileBackend(str(jp))
    with pytest.raises(ValueError):
        fb.read_block(128)
    with pytest.raises(ValueError):
        fb.write_block(-1, b"\x00\x00\x00\x00")
