"""Backend di comunicazione per MyKey Killer.

- PCSCCBackend : ACR122U via PC/SC (pyscard) con PN532 diretto (pseudo-APDU
                 FF 00 00 00 Lc D4 ..., registri ISO14443B2SR, InCommunicateThru
                 Initiate/Select/Get_UID/Read_block/Write_block) e ACR1552U /
                 ACR1555U con pseudo-APDU SRIX4K native (FF B0 / FF D6, UID FF CA,
                 escape E0 00 01 20 02 47 05 per abilitare il polling SRIX).
- LibNFCBackend: wrapper su nfc-srix-tools (srix-dump / srix-read / srix-restore).
- PM3Backend  : Proxmark3 Iceman (hf 14b info / rdbl / wrbl).
- FileBackend : dump offline su file JSON/BIN.
"""
from __future__ import annotations

import json
import os
import pathlib
import re
import subprocess
import tempfile
import time
from collections.abc import Iterable
from shutil import which as _which

from .core import (
    SRIX4K_BLOCKS,
    VERSION,
    Dump,
    eprint,
    hx,
    infer_uid,
    load_dump,
    now_iso,
    uid_from_blocks,
)

# PN532 command codes (pn53x-internal.h)
PN532_GET_FIRMWARE = 0x02
PN532_READ_REGISTER = 0x06
PN532_WRITE_REGISTER = 0x08
PN532_IN_COMMUNICATE_THRU = 0x42

# PN532 register addresses (CIU)
REG_TX_MODE = 0x6302
REG_RX_MODE = 0x6303
REG_TX_AUTO = 0x6305
REG_CW_GSP = 0x6318
REG_MOD_GSP = 0x6319

# SRIX/ST25TB commands (ISO14443-B2 SR)
SRIX_CMD_INITIATE = 0x06
SRIX_CMD_SELECT = 0x0E
SRIX_CMD_GET_UID = 0x0B
SRIX_CMD_READ_BLOCK = 0x08
SRIX_CMD_WRITE_BLOCK = 0x09

# PN532 InCommunicateThru status (low 6 bit of first response byte)
PN532_STATUS_OK = 0x00
PN532_STATUS_TIMEOUT = 0x01
PN532_STATUS_MI = 0x40

# ACS ACR1552U / ACR1555U: pseudo-APDU native SRIX4K/SRT512 + escape polling
ACR_SRIX_APDU_READERS = ("ACR1552", "ACR1555")
ACR_ESCAPE_SET_SRIX_POLLING = [0xE0, 0x00, 0x01, 0x20, 0x02, 0x47, 0x05]
ACR_ESCAPE_GET_FIRMWARE = [0xE0, 0x00, 0x00, 0x18, 0x00]


class BackendError(RuntimeError):
    pass


class TagBackend:
    name = "base"

    def read_block(self, block: int) -> bytes:
        raise NotImplementedError

    def read_blocks(self, blocks: Iterable[int]) -> dict[int, bytes]:
        return {b: self.read_block(b) for b in blocks}

    def write_block(self, block: int, data: bytes) -> None:
        raise NotImplementedError

    def get_uid(self) -> str:
        raise NotImplementedError

    def info(self) -> dict:
        return {"backend": self.name}

    def close(self) -> None:
        return None


def _strip_ansi(text: str) -> str:
    return re.sub(r"\x1b\[[0-9;]*[A-Za-z]", "", text)


class PCSCCBackend(TagBackend):
    """Lettori PC/SC: ACR122U (PN532 raw) e ACR1552U / ACR1555U (pseudo-APDU SRIX).

    ACR122U / PN532 (verificato su libnfc acr122_pcsc.c / pn53x.c):
      frame host->lettore : FF 00 00 00 Lc D4 <cmd...>   (Lc = len(cmd)+1)
      risposta            : D5 <cmd+1> <payload...> 90 00
      T=0: il lettore risponde prima 61 <len>, poi serve GET RESPONSE
           FF C0 00 00 <len> che restituisce il frame completo.
      DIRECT (SCARD_SHARE_DIRECT): SCardControl(SCARD_CTL_CODE(3500), frame).
    Setup ISO14443B2SR: WriteRegister con read-modify-write dei registri
    TxMode/RxMode (framing 14443B, 106 kbps, CRC hardware), TxAuto, CWGsP, ModGsP.

    ACR1552U / ACR1555U (Reference Manual ACS, sezione 5.3.3 e 6.1.6):
      polling SRIX di default disabilitato: escape E0 00 01 20 02 47 05;
      UID: FF CA 00 00 00; lettura: FF B0 00 <blk> 04; scrittura: FF D6 00 <blk> 04 <data>.
    """
    name = "pcsc"

    def __init__(self, reader_index: int = 0, connection: object | None = None,
                 reader: object | None = None, scard: object | None = None):
        self._scard = scard
        self._direct = False
        self.reader = reader
        self.connection = connection
        self.firmware: str = ""
        self.reader_index = reader_index
        self._apdu_mode = self._is_acr_srix_reader(reader)
        self._srix_apdu_configured = False

        if self.connection is None:
            try:
                import smartcard.scard as scard_mod
                from smartcard.System import readers
            except Exception as ex:
                raise BackendError(
                    "pyscard non disponibile. Installa: pip install pyscard"
                ) from ex
            if self._scard is None:
                self._scard = scard_mod
            r = readers()
            if not r:
                raise BackendError("Nessun lettore PC/SC trovato")
            if reader_index >= len(r):
                raise BackendError(f"reader_index {reader_index} fuori range; lettori: {r}")
            self.reader = r[reader_index]
            self._apdu_mode = self._is_acr_srix_reader(self.reader)
            self.connection = self._connect_reader(self.reader)

        self.transport_mode = self._detect_mode()
        self._srix_configured = False
        self._srix_selected = False

    # ---- connessione ----
    @staticmethod
    def _is_acr_srix_reader(reader: object) -> bool:
        name = str(reader or "").upper()
        return any(tag in name for tag in ACR_SRIX_APDU_READERS)

    def _connect_reader(self, reader: object) -> object:
        from smartcard.CardConnection import CardConnection

        sc = self._scard
        mode_ex = getattr(sc, "SCARD_SHARE_EXCLUSIVE", 1)
        mode_dir = getattr(sc, "SCARD_SHARE_DIRECT", 3)
        leave = getattr(sc, "SCARD_LEAVE_CARD", 0)

        def connect_normal() -> object:
            c = reader.createConnection()
            c.connect(
                protocol=CardConnection.T0_protocol | CardConnection.T1_protocol,
                mode=mode_ex,
                disposition=leave,
            )
            return c

        if getattr(self, "_apdu_mode", False):
            try:
                conn = connect_normal()
                self._direct = False
                return conn
            except Exception as ex_first:
                last = ex_first
            # SRIX polling e' disabilitato di default su ACR1552U/ACR1555U:
            # va abilitato in DIRECT via escape command, poi si riconnette al tag.
            try:
                dconn = reader.createConnection()
                dconn.setProtocol(0)
                dconn.connect(protocol=None, mode=mode_dir, disposition=leave)
                try:
                    dconn.control(self._ctl_code(), ACR_ESCAPE_SET_SRIX_POLLING)
                except Exception:
                    pass
                try:
                    dconn.disconnect()
                except Exception:
                    pass
            except Exception:
                pass
            for _ in range(10):
                try:
                    conn = connect_normal()
                    self._direct = False
                    return conn
                except Exception as ex:
                    last = ex
                    time.sleep(0.1)
            raise BackendError(f"Connessione al lettore ACR155x fallita dopo polling SRIX: {last}")

        try:
            conn = connect_normal()
            self._direct = False
            return conn
        except Exception as ex1:
            last = ex1
        # fallback: SCARD_SHARE_DIRECT senza protocollo negoziato
        try:
            conn = reader.createConnection()
            conn.setProtocol(0)
            conn.connect(protocol=None, mode=mode_dir, disposition=leave)
            self._direct = True
            return conn
        except Exception as ex2:
            raise BackendError(f"Connessione al lettore fallita (T0/T1: {last}; DIRECT: {ex2})") from ex2

    def _detect_mode(self) -> str:
        if self._direct:
            return "DIRECT"
        proto = None
        try:
            proto = self.connection.getProtocol()
        except Exception:
            proto = None
        if proto in (0, None):
            return "DIRECT"
        t0 = t1 = None
        try:
            from smartcard.CardConnection import CardConnection
            t0 = CardConnection.T0_protocol
            t1 = CardConnection.T1_protocol
        except Exception:
            t0, t1 = 1, 2
        if proto == t0:
            return "T0"
        if proto == t1:
            return "T1"
        if isinstance(proto, int) and (proto & (t0 | t1)) == 0:
            return "DIRECT"
        # T0|T1 (nessun protocollo attivo): T1 di norma, con fallback
        return "T1"

    def _ctl_code(self) -> int:
        try:
            from smartcard.scard import SCARD_CTL_CODE
            return int(SCARD_CTL_CODE(3500))
        except Exception:
            return (0x31 << 16) | (3500 << 2)

    # ---- trasporto ----
    @staticmethod
    def _strip_sw(raw: list[int]) -> list[int]:
        out = list(raw)
        while len(out) >= 2 and out[-2] == 0x90 and out[-1] == 0x00:
            out = out[:-2]
        return out

    def _parse_pn532(self, raw: list[int], cmd_code: int) -> list[int]:
        if len(raw) >= 2 and raw[0] == 0xD5 and raw[1] == ((cmd_code + 1) & 0xFF):
            return raw[2:]
        # alcuni firmware PN533 premettono un byte di status prima di D5
        if len(raw) >= 3 and raw[1] == 0xD5 and raw[2] == ((cmd_code + 1) & 0xFF):
            return raw[3:]
        raise BackendError(
            f"risposta PN532 inattesa per cmd 0x{cmd_code:02X}: {bytes(raw).hex(' ').upper()}"
        )

    def _send_frame(self, cmd: list[int]) -> list[int]:
        """Invia D4 <cmd...> al PN532 e ritorna il payload dopo D5 <cmd+1>."""
        cmd = list(cmd)
        if not cmd:
            raise ValueError("comando PN532 vuoto")
        frame = [0xFF, 0x00, 0x00, 0x00, len(cmd) + 1, 0xD4] + cmd
        cmd_code = cmd[0]
        mode = self.transport_mode

        if mode == "DIRECT":
            try:
                raw = list(self.connection.control(self._ctl_code(), frame))
            except Exception as ex:
                raise BackendError(f"SCardControl fallito: {ex}") from ex
            raw = self._strip_sw(raw)
            return self._parse_pn532(raw, cmd_code)

        try:
            data, sw1, sw2 = self.connection.transmit(frame)
        except Exception as ex:
            raise BackendError(f"SCardTransmit fallito: {ex}") from ex
        data = list(data)
        sw1, sw2 = int(sw1), int(sw2)

        for _ in range(8):
            if sw1 == 0x6C:
                # Le errata: riprende con la lunghezza indicata dal lettore
                try:
                    data, sw1, sw2 = self.connection.transmit([0xFF, 0xC0, 0x00, 0x00, sw2 & 0xFF])
                except Exception as ex:
                    raise BackendError(f"GET RESPONSE (6C) fallita: {ex}") from ex
                data = list(data)
                sw1, sw2 = int(sw1), int(sw2)
                continue
            if sw1 != 0x61:
                break
            # T=0: ACK con lunghezza, serve GET RESPONSE (anche piu' volte se il frame e' lungo)
            length = sw2 & 0xFF
            if length == 0:
                length = 256
            try:
                more, sw1, sw2 = self.connection.transmit([0xFF, 0xC0, 0x00, 0x00, length])
            except Exception as ex:
                raise BackendError(f"GET RESPONSE fallita: {ex}") from ex
            data = list(data) + list(more)
            sw1, sw2 = int(sw1), int(sw2)

        if sw1 == 0x63:
            raise BackendError(f"ACR122U ha rifiutato il frame PN532 (SW=63{sw2:02X}) per cmd 0x{cmd_code:02X}")
        if sw1 == 0x61:
            raise BackendError(f"GET RESPONSE: troppe risposte parziali per cmd 0x{cmd_code:02X}")
        if (sw1, sw2) != (0x90, 0x00):
            raise BackendError(
                f"Pseudo-APDU cmd 0x{cmd_code:02X} fallita SW={sw1:02X}{sw2:02X} data={bytes(data).hex(' ').upper()}"
            )
        raw = self._strip_sw(data)
        return self._parse_pn532(raw, cmd_code)

    # ---- registri PN532 ----
    def _read_register(self, addr: int) -> int:
        resp = self._send_frame([PN532_READ_REGISTER, (addr >> 8) & 0xFF, addr & 0xFF])
        if len(resp) < 1:
            raise BackendError(f"ReadRegister 0x{addr:04X}: risposta vuota")
        return resp[0] & 0xFF

    def _write_register_raw(self, addr: int, value: int) -> None:
        self._send_frame([PN532_WRITE_REGISTER, (addr >> 8) & 0xFF, addr & 0xFF, value & 0xFF])

    def _write_register(self, addr: int, mask: int, value: int) -> None:
        """Read-modify-write come pn53x_write_register (scrive solo se cambia)."""
        cur = self._read_register(addr)
        new = ((value & mask) | (cur & (~mask & 0xFF))) & 0xFF
        if new != cur:
            self._write_register_raw(addr, new)

    def _configure_srix(self) -> None:
        if self._srix_configured:
            return
        # NP_FORCE_ISO14443_B + NP_FORCE_SPEED_106 + NP_HANDLE_CRC
        self._write_register(REG_TX_MODE, 0x03, 0x03)
        self._write_register(REG_RX_MODE, 0x03, 0x03)
        self._write_register(REG_TX_MODE, 0x70, 0x00)
        self._write_register(REG_RX_MODE, 0x70, 0x00)
        self._write_register(REG_TX_MODE, 0x80, 0x80)
        self._write_register(REG_RX_MODE, 0x80, 0x80)
        # sequenza NMT_ISO14443B2SR di pn53x_initiator_select_passive_target_ext
        self._write_register(REG_TX_AUTO, 0xEF, 0x07)
        self._write_register(REG_CW_GSP, 0x3F, 0x3F)
        self._write_register(REG_MOD_GSP, 0x3F, 0x12)
        self._srix_configured = True

    # ---- InCommunicateThru ----
    def _thru(self, payload: list[int], allow_timeout: bool = False) -> bytes:
        payload = list(payload)
        resp = self._send_frame([PN532_IN_COMMUNICATE_THRU] + payload)
        if not resp:
            if allow_timeout:
                return b""
            raise BackendError(
                f"InCommunicateThru senza risposta per {bytes(payload).hex(' ').upper()}"
            )
        status = resp[0]
        status_low = status & 0x3F
        if status & 0x80:
            raise BackendError(
                f"InCommunicateThru NAD inatteso (0x{status:02X}) per {bytes(payload).hex(' ').upper()}"
            )
        mi = bool(status & PN532_STATUS_MI)
        data = bytearray(resp[1:])
        guard = 0
        while mi:
            guard += 1
            if guard > 32:
                raise BackendError("InCommunicateThru: troppi frame MI")
            more = self._send_frame([PN532_IN_COMMUNICATE_THRU])
            if not more:
                break
            if more[0] & 0x80:
                raise BackendError(
                    f"InCommunicateThru NAD inatteso nel frame di continuazione (0x{more[0]:02X}) "
                    f"per {bytes(payload).hex(' ').upper()}"
                )
            status_low = more[0] & 0x3F
            mi = bool(more[0] & PN532_STATUS_MI)
            data += bytes(more[1:])
        if status_low == PN532_STATUS_OK:
            return bytes(data)
        if allow_timeout and status_low == PN532_STATUS_TIMEOUT:
            return bytes(data)
        raise BackendError(
            f"InCommunicateThru status 0x{status_low:02X} (raw 0x{status:02X}) "
            f"per {bytes(payload).hex(' ').upper()}"
        )

    # ---- protocollo SRIX ----
    def _select_srix(self) -> None:
        self._configure_srix()
        self._srix_selected = False
        chip = self._thru([SRIX_CMD_INITIATE, 0x00])
        if len(chip) < 1:
            raise BackendError("SRIX Initiate: nessun Chip_ID ricevuto")
        chip_id = chip[0] & 0xFF
        sel = self._thru([SRIX_CMD_SELECT, chip_id])
        if len(sel) < 1:
            raise BackendError("SRIX Select: nessuna risposta")
        self._srix_selected = True

    def _ensure_selected(self) -> None:
        if not self._srix_selected:
            self._select_srix()

    def _transmit_apdu(self, apdu: list[int]) -> tuple[list[int], int, int]:
        mode = self.transport_mode
        if mode == "DIRECT":
            try:
                raw = list(self.connection.control(self._ctl_code(), apdu))
            except Exception as ex:
                raise BackendError(f"SCardControl fallito: {ex}") from ex
            if len(raw) >= 2 and raw[-2:] == [0x90, 0x00]:
                return raw[:-2], 0x90, 0x00
            return raw, 0x90, 0x00
        try:
            data, sw1, sw2 = self.connection.transmit(apdu)
        except Exception as ex:
            raise BackendError(f"SCardTransmit fallito: {ex}") from ex
        data = list(data)
        sw1, sw2 = int(sw1), int(sw2)
        for _ in range(8):
            if sw1 == 0x6C:
                try:
                    data, sw1, sw2 = self.connection.transmit([0xFF, 0xC0, 0x00, 0x00, sw2 & 0xFF])
                except Exception as ex:
                    raise BackendError(f"GET RESPONSE (6C) fallita: {ex}") from ex
                data = list(data)
                sw1, sw2 = int(sw1), int(sw2)
                continue
            if sw1 != 0x61:
                break
            length = sw2 & 0xFF
            if length == 0:
                length = 256
            try:
                more, sw1, sw2 = self.connection.transmit([0xFF, 0xC0, 0x00, 0x00, length])
            except Exception as ex:
                raise BackendError(f"GET RESPONSE fallita: {ex}") from ex
            data = list(data) + list(more)
            sw1, sw2 = int(sw1), int(sw2)
        return data, sw1, sw2

    def _escape(self, payload: list[int]) -> list[int]:
        errors: list[str] = []
        try:
            raw = list(self.connection.control(self._ctl_code(), payload))
            if len(raw) >= 2 and raw[-2:] == [0x90, 0x00]:
                raw = raw[:-2]
            if raw:
                return raw
            errors.append("risposta vuota")
        except Exception as ex:
            errors.append(str(ex))
        try:
            data, sw1, sw2 = self._transmit_apdu(payload)
            if (sw1, sw2) == (0x90, 0x00):
                return data
            errors.append(f"SW={sw1:02X}{sw2:02X}")
        except Exception as ex:
            errors.append(str(ex))
        raise BackendError("Escape command ACR155x fallito: " + "; ".join(errors))

    def _ensure_srix_apdu(self) -> None:
        if getattr(self, "_srix_apdu_configured", False):
            return
        self._escape(ACR_ESCAPE_SET_SRIX_POLLING)
        self._srix_apdu_configured = True

    def _apdu_get_uid(self) -> str:
        self._ensure_srix_apdu()
        data, sw1, sw2 = self._transmit_apdu([0xFF, 0xCA, 0x00, 0x00, 0x00])
        if (sw1, sw2) != (0x90, 0x00):
            raise BackendError(f"ACR155x Get Data UID fallita SW={sw1:02X}{sw2:02X}")
        if len(data) < 8:
            raise BackendError(f"ACR155x Get Data UID: attesi 8 byte, ricevuti {len(data)} ({bytes(data).hex().upper()})")
        raw = bytes(data[:8])
        candidates = (raw.hex().upper(), raw[::-1].hex().upper())
        for cand in candidates:
            if cand.startswith("D002"):
                return cand
        return candidates[1]

    def _apdu_read_block(self, block: int) -> bytes:
        self._ensure_srix_apdu()
        data, sw1, sw2 = self._transmit_apdu([0xFF, 0xB0, 0x00, block & 0xFF, 0x04])
        if (sw1, sw2) != (0x90, 0x00):
            raise BackendError(
                f"ACR155x Read Binary Blocks {block} fallita SW={sw1:02X}{sw2:02X} data={bytes(data).hex().upper()}"
            )
        if len(data) < 4:
            raise BackendError(f"ACR155x Read Binary Blocks {block}: attesi 4 byte, ricevuti {len(data)}")
        return bytes(data[:4])

    def _apdu_write_block(self, block: int, data: bytes) -> None:
        self._ensure_srix_apdu()
        apdu = [0xFF, 0xD6, 0x00, block & 0xFF, 0x04] + list(data)
        resp, sw1, sw2 = self._transmit_apdu(apdu)
        if (sw1, sw2) != (0x90, 0x00):
            raise BackendError(
                f"ACR155x Update Binary Blocks {block} fallita SW={sw1:02X}{sw2:02X} data={bytes(resp).hex().upper()}"
            )
        rb = self.read_block(block)
        if rb != data:
            raise BackendError(
                f"WRITE block {block} verify mismatch: wrote={data.hex().upper()} read={rb.hex().upper()}"
            )

    def get_uid(self) -> str:
        if getattr(self, "_apdu_mode", False):
            return self._apdu_get_uid()
        self._ensure_selected()
        try:
            resp = self._thru([SRIX_CMD_GET_UID])
        except BackendError:
            self._srix_selected = False
            raise
        if len(resp) < 8:
            self._srix_selected = False
            raise BackendError(f"SRIX Get_UID: attesi 8 byte, ricevuti {len(resp)} ({resp.hex().upper()})")
        raw = bytes(resp[:8])  # aria: LSB first
        return raw[::-1].hex().upper()

    def read_block(self, block: int) -> bytes:
        if not (0 <= block < SRIX4K_BLOCKS):
            raise ValueError(f"block fuori range 0-{SRIX4K_BLOCKS - 1}")
        if getattr(self, "_apdu_mode", False):
            return self._apdu_read_block(block)
        self._ensure_selected()
        try:
            resp = self._thru([SRIX_CMD_READ_BLOCK, block & 0xFF])
        except BackendError:
            self._srix_selected = False
            raise
        if len(resp) < 4:
            self._srix_selected = False
            raise BackendError(f"SRIX Read_block {block}: attesi 4 byte, ricevuti {len(resp)} ({resp.hex().upper()})")
        return bytes(resp[:4])

    def write_block(self, block: int, data: bytes) -> None:
        if not (0 <= block < SRIX4K_BLOCKS):
            raise ValueError(f"block fuori range 0-{SRIX4K_BLOCKS - 1}")
        if len(data) != 4:
            raise ValueError("data deve essere 4 byte")
        if getattr(self, "_apdu_mode", False):
            self._apdu_write_block(block, data)
            return
        self._ensure_selected()
        try:
            self._thru([SRIX_CMD_WRITE_BLOCK, block & 0xFF] + list(data), allow_timeout=True)
        except BackendError:
            self._srix_selected = False
            raise
        # Write_block SRIX non ha risposta: verifica con Read_block
        rb = self.read_block(block)
        if rb != data:
            raise BackendError(
                f"WRITE block {block} verify mismatch: wrote={data.hex().upper()} read={rb.hex().upper()}"
            )

    # ---- info ----
    def _read_firmware(self) -> str:
        if getattr(self, "_apdu_mode", False):
            try:
                raw = self._escape(ACR_ESCAPE_GET_FIRMWARE)
                if len(raw) >= 5 and raw[0] == 0xE1:
                    ln = raw[4]
                    text = bytes(raw[5:5 + ln]).decode("ascii", errors="replace")
                    return "".join(ch for ch in text if 32 <= ord(ch) < 127).strip()
            except Exception:
                return ""
            return ""
        cmd = [0xFF, 0x00, 0x48, 0x00, 0x00]
        try:
            if self.transport_mode == "DIRECT":
                raw = list(self.connection.control(self._ctl_code(), cmd))
                text = bytes(raw).decode("ascii", errors="replace")
            else:
                data = self.connection.transmit(cmd)[0]
                text = bytes(data).decode("ascii", errors="replace")
        except Exception:
            return ""
        clean = "".join(ch for ch in text if 32 <= ord(ch) < 127)
        return clean.strip()

    def get_atr(self) -> str:
        try:
            atr = bytes(self.connection.getATR())
            return atr.hex().upper()
        except Exception:
            return ""

    def info(self) -> dict:
        if not self.firmware:
            self.firmware = self._read_firmware()
        return {
            "backend": self.name,
            "reader": str(self.reader) if self.reader is not None else "",
            "transport": self.transport_mode,
            "firmware": self.firmware,
            "atr": self.get_atr(),
        }

    def close(self) -> None:
        conn = getattr(self, "connection", None)
        if conn is None:
            return
        try:
            conn.disconnect()
        except Exception:
            pass
        try:
            conn.release()
        except Exception:
            pass
        self.connection = None


class LibNFCBackend(TagBackend):
    """libnfc tramite nfc-srix-tools (https://github.com/giacomoferretti/nfc-srix-tools).

    Tool usati (sorgenti upstream dump_tag.c / restore_dump.c):
      srix-dump    [dump.bin] -y -u -t x4k|512   (dump completo + UID su stdout)
      srix-restore <dump.bin> -y -t x4k|512      (riscrive i blocchi diversi)
    srix-read e' disponibile per ispezione manuale dei dump.
    I dump binari prodotti sono nell'ordine byte del dump MyKey (stesso layout Proxmark).
    write_block riscrive l'intero dump tramite srix-restore (solo i blocchi diversi
    vengono programmati); backup e verifica sono a carico del chiamante/CLI.
    Le versioni meno recenti di srix-dump/srix-restore non accettano -y: in quel
    caso il backend ritenta automaticamente senza il flag.
    """
    name = "libnfc"

    def __init__(self, tool_prefix: str = "srix", tag_type: str = "x4k",
                 workdir: str | None = None):
        self.tool_prefix = tool_prefix
        self.tag_type = tag_type if tag_type in ("x4k", "512") else "x4k"
        self.blocks_count = SRIX4K_BLOCKS if self.tag_type == "x4k" else 16
        self.size = self.blocks_count * 4
        self.workdir = workdir
        self.dump_bin = _which(f"{tool_prefix}-dump") or _which("srix-dump")
        self.read_bin = _which(f"{tool_prefix}-read") or _which("srix-read")
        self.restore_bin = _which(f"{tool_prefix}-restore") or _which("srix-restore")
        if not self.dump_bin:
            raise BackendError(
                f"{tool_prefix}-dump/srix-dump non trovato nel PATH. "
                "Installa nfc-srix-tools (https://github.com/giacomoferretti/nfc-srix-tools) "
                "oppure usa --backend pcsc / pm3 / file."
            )
        self._cache_blob: bytes | None = None
        self._cache_uid: str | None = None

    def _run(self, args: list[str], timeout: int = 60) -> subprocess.CompletedProcess:
        try:
            return subprocess.run(args, capture_output=True, text=True, timeout=timeout, check=False, stdin=subprocess.DEVNULL)
        except subprocess.TimeoutExpired as ex:
            raise BackendError(f"timeout eseguendo {args[0]}") from ex
        except OSError as ex:
            raise BackendError(f"impossibile eseguire {args[0]}: {ex}") from ex

    def _mkstemp(self) -> str:
        fd, path = tempfile.mkstemp(prefix="srix_", suffix=".bin", dir=self.workdir)
        os.close(fd)
        return path

    def invalidate(self) -> None:
        self._cache_blob = None
        self._cache_uid = None

    @staticmethod
    def _parse_uid(cp: subprocess.CompletedProcess) -> str | None:
        out = _strip_ansi(cp.stdout or "")
        m = re.search(r"UID:\s*([0-9A-Fa-f]{2}(?:[ \t]*[0-9A-Fa-f]{2}){7})(?![0-9A-Fa-f])", out)
        if m:
            return re.sub(r"\s+", "", m.group(1)).upper()
        return None

    def _parse_dump(self, cp: subprocess.CompletedProcess, path: str) -> bytes | None:
        if cp.returncode != 0:
            return None
        if os.path.exists(path) and os.path.getsize(path) >= self.size:
            return pathlib.Path(path).read_bytes()[:self.size]
        # fallback: parse stdout "[00] AA BB CC DD --- tipo"
        buf = bytearray(b"\xff" * self.size)
        found = 0
        for m in re.finditer(
            r"^\s*\[([0-9A-Fa-f]{2})\]\s+((?:[0-9A-Fa-f]{2}\s+){3}[0-9A-Fa-f]{2})",
            _strip_ansi(cp.stdout or ""),
            re.MULTILINE,
        ):
            idx = int(m.group(1), 16)
            if idx < self.blocks_count:
                buf[idx * 4:(idx + 1) * 4] = bytes.fromhex(m.group(2).replace(" ", ""))
                found += 1
        if found == 0:
            return None
        return bytes(buf)

    def _refresh(self, force: bool = False) -> None:
        if self._cache_blob is not None and not force:
            return
        path = self._mkstemp()
        try:
            cp = self._run([self.dump_bin, "-y", "-u", "-t", self.tag_type, path], timeout=120)
            blob = self._parse_dump(cp, path)
            if blob is None:
                # compatibilita' con versioni di srix-dump senza -y
                try:
                    os.unlink(path)
                except OSError:
                    pass
                cp2 = self._run([self.dump_bin, "-u", "-t", self.tag_type, path], timeout=120)
                blob = self._parse_dump(cp2, path) if cp2.returncode == 0 else None
                if blob is not None:
                    cp = cp2
            if blob is None:
                raise BackendError(
                    f"srix-dump fallito rc={cp.returncode}: {cp.stdout[-400:]!r} {cp.stderr[-400:]!r}"
                )
            self._cache_uid = self._parse_uid(cp)
            self._cache_blob = blob
        finally:
            try:
                os.unlink(path)
            except OSError:
                pass

    def read_block(self, block: int) -> bytes:
        if not (0 <= block < self.blocks_count):
            raise ValueError(f"block fuori range 0-{self.blocks_count - 1}")
        self._refresh()
        assert self._cache_blob is not None
        return self._cache_blob[block * 4:(block + 1) * 4]

    def read_blocks(self, blocks: Iterable[int]) -> dict[int, bytes]:
        self._refresh()
        assert self._cache_blob is not None
        out: dict[int, bytes] = {}
        for b in blocks:
            if not (0 <= b < self.blocks_count):
                raise ValueError(f"block fuori range 0-{self.blocks_count - 1}")
            out[b] = self._cache_blob[b * 4:(b + 1) * 4]
        return out

    def get_uid(self) -> str:
        self._refresh()
        if self._cache_uid:
            return self._cache_uid
        if self._cache_blob and self.blocks_count >= 2:
            d = Dump(uid="UNKNOWN", chip="SRIX4K", blocks={0: self._cache_blob[0:4].hex().upper(), 1: self._cache_blob[4:8].hex().upper()})
            blk_uid = uid_from_blocks(d)
            if blk_uid:
                return blk_uid
        raise BackendError("UID non disponibile da srix-dump (usare -u; l'UID non e' nei blocchi OTP 0-1)")

    def write_block(self, block: int, data: bytes) -> None:
        if not (0 <= block < self.blocks_count):
            raise ValueError(f"block fuori range 0-{self.blocks_count - 1}")
        if len(data) != 4:
            raise ValueError("data deve essere 4 byte")
        if not self.restore_bin:
            raise BackendError(
                f"{self.tool_prefix}-restore/srix-restore non trovato nel PATH"
            )
        self._refresh(force=True)
        assert self._cache_blob is not None
        blob = bytearray(self._cache_blob)
        blob[block * 4:(block + 1) * 4] = data
        path = self._mkstemp()
        try:
            pathlib.Path(path).write_bytes(bytes(blob))
            cp = self._run([self.restore_bin, "-y", "-t", self.tag_type, path], timeout=600)
            if cp.returncode != 0 or "Usage:" in (cp.stdout or ""):
                # compatibilita' con versioni di srix-restore senza -y
                cp = self._run([self.restore_bin, "-t", self.tag_type, path], timeout=600)
            if cp.returncode != 0:
                raise BackendError(
                    f"srix-restore fallito rc={cp.returncode}: {cp.stdout[-400:]!r} {cp.stderr[-400:]!r}"
                )
        finally:
            try:
                os.unlink(path)
            except OSError:
                pass
            self.invalidate()
        rb = self.read_block(block)
        if rb != data:
            raise BackendError(
                f"WRITE block {block} verify mismatch: wrote={data.hex().upper()} read={rb.hex().upper()}"
            )

    def info(self) -> dict:
        return {
            "backend": self.name,
            "srix-dump": self.dump_bin,
            "srix-read": self.read_bin,
            "srix-restore": self.restore_bin,
            "tag_type": self.tag_type,
        }


class PM3Backend(TagBackend):
    """Proxmark3 Iceman via client CLI: pm3 [-p port] -c "<comando>".

    Comandi (client/src/cmdhf14b.c):
      hf 14b info            -> UID (8 byte) per ST25TB/SRIX
      hf 14b rdbl -b N       -> "block NN... AA BB CC DD | ascii"
      hf 14b wrbl -b N -d HEX -> verifica "SRx write block ( ok )"
    """
    name = "pm3"

    def __init__(self, pm3_path: str = "pm3", port: str | None = None, timeout: int = 20):
        self.pm3 = _which(pm3_path) or _which("proxmark3")
        if not self.pm3:
            raise BackendError("pm3/proxmark3 non trovato nel PATH")
        self.port = port
        self.timeout = timeout

    def _run_cmd(self, cmd: str, timeout: int | None = None) -> tuple[int, str]:
        args = [self.pm3]
        if self.port:
            args += ["-p", str(self.port)]
        args += ["-c", cmd]
        try:
            cp = subprocess.run(args, capture_output=True, text=True, timeout=timeout or self.timeout, check=False)
        except subprocess.TimeoutExpired as ex:
            raise BackendError(f"pm3 timeout su {cmd!r}") from ex
        except OSError as ex:
            raise BackendError(f"impossibile eseguire {self.pm3}: {ex}") from ex
        out = _strip_ansi((cp.stdout or "") + (("\n" + cp.stderr) if cp.stderr else ""))
        return cp.returncode, out

    def get_uid(self) -> str:
        _rc, out = self._run_cmd("hf 14b info")
        # sprint_hex Iceman puo' stampare i byte separati da spazio oppure contigui
        for rx in (
            r"UID\s*:\s*([0-9A-Fa-f]{2}(?:[ \t]+[0-9A-Fa-f]{2}){7})(?![0-9A-Fa-f])",
            r"UID\s*:\s*([0-9A-Fa-f]{16})(?![0-9A-Fa-f])",
        ):
            m = re.search(rx, out)
            if m:
                return re.sub(r"\s+", "", m.group(1)).upper()
        raise BackendError(f"pm3 'hf 14b info': UID non trovato nell'output:\n{out.strip()[-800:]}")

    def read_block(self, block: int) -> bytes:
        if not (0 <= block < SRIX4K_BLOCKS):
            raise ValueError(f"block fuori range 0-{SRIX4K_BLOCKS - 1}")
        rc, out = self._run_cmd(f"hf 14b rdbl -b {block}")
        m = re.search(
            r"block\s+(\d+)\.\.\.\s+([0-9A-Fa-f]{2}[ \t]*[0-9A-Fa-f]{2}[ \t]*[0-9A-Fa-f]{2}[ \t]*[0-9A-Fa-f]{2})(?![0-9A-Fa-f])",
            out,
        )
        if m and int(m.group(1)) == block:
            hexs = re.sub(r"\s+", "", m.group(2))
            return bytes.fromhex(hexs)
        raise BackendError(
            f"pm3 rdbl block {block} (rc={rc}) non parseabile:\n{out.strip()[-800:]}"
        )

    def write_block(self, block: int, data: bytes) -> None:
        if not (0 <= block < SRIX4K_BLOCKS):
            raise ValueError(f"block fuori range 0-{SRIX4K_BLOCKS - 1}")
        if len(data) != 4:
            raise ValueError("data deve essere 4 byte")
        hexs = data.hex().upper()
        rc, out = self._run_cmd(f"hf 14b wrbl -b {block} -d {hexs}", timeout=self.timeout * 2)
        low = out.lower()
        if rc != 0 or "failed" in low or "( ok )" not in low:
            raise BackendError(
                f"pm3 wrbl block {block} fallito rc={rc}:\n{out.strip()[-800:]}"
            )
        rb = self.read_block(block)
        if rb != data:
            raise BackendError(
                f"WRITE block {block} verify mismatch: wrote={data.hex().upper()} read={rb.hex().upper()}"
            )

    def info(self) -> dict:
        return {"backend": self.name, "pm3": self.pm3, "port": self.port}


class FileBackend(TagBackend):
    """Backend offline su dump file (JSON o BIN). Utile per test/parse/verify senza hw."""
    name = "file"

    def __init__(self, path: str):
        self.path = pathlib.Path(path)
        self.dump = load_dump(self.path)

    def get_uid(self) -> str:
        return infer_uid(self.dump)

    def read_block(self, block: int) -> bytes:
        if not (0 <= block < SRIX4K_BLOCKS):
            raise ValueError(f"block fuori range 0-{SRIX4K_BLOCKS - 1}")
        return self.dump.block_bytes(block)

    def write_block(self, block: int, data: bytes) -> None:
        if not (0 <= block < SRIX4K_BLOCKS):
            raise ValueError(f"block fuori range 0-{SRIX4K_BLOCKS - 1}")
        if len(data) != 4:
            raise ValueError("data deve essere 4 byte")
        old = self.dump.block_bytes(block) if block in self.dump.blocks else None
        self.dump.set_block(block, data)
        wp = self.path.with_suffix(".working.json")
        wp.write_text(json.dumps(self.dump.to_json(), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        eprint(f"[file] block {block} {old.hex().upper() if old else '--------'} -> {data.hex().upper()} ({wp})")

    def info(self) -> dict:
        return {"backend": self.name, "path": str(self.path)}


def list_readers() -> list[str]:
    try:
        from smartcard.System import readers
    except Exception as ex:
        raise BackendError("pyscard non disponibile. Installa: pip install pyscard") from ex
    return [str(r) for r in readers()]


def get_backend(name: str, **kwargs) -> TagBackend:
    name = (name or "").lower()
    if name == "pcsc":
        return PCSCCBackend(reader_index=int(kwargs.get("reader_index", 0) or 0))
    if name == "libnfc":
        return LibNFCBackend(
            tool_prefix=kwargs.get("srix_prefix", "srix") or "srix",
            tag_type=kwargs.get("tag_type", "x4k") or "x4k",
        )
    if name == "pm3":
        return PM3Backend(pm3_path=kwargs.get("pm3_path", "pm3") or "pm3", port=kwargs.get("port"))
    if name == "file":
        path = kwargs.get("path") or kwargs.get("file")
        if not path:
            raise BackendError("backend=file richiede --file <dump.json>")
        return FileBackend(str(path))
    raise BackendError(f"backend sconosciuto: {name}")


def open_backend(args: object, file_override: str | None = None) -> TagBackend:
    name = getattr(args, "backend", None) or "file"
    if name == "file":
        fp = file_override or getattr(args, "file", None)
        if not fp:
            fp = getattr(args, "dump", None) or getattr(args, "input", None) or getattr(args, "ref", None)
        if not fp:
            raise BackendError("backend=file richiede --file <dump.json>")
        return FileBackend(str(fp))
    return get_backend(
        name,
        reader_index=getattr(args, "reader_index", 0),
        pm3_path=getattr(args, "pm3", "pm3"),
        port=getattr(args, "pm3_port", None),
        srix_prefix=getattr(args, "srix_prefix", "srix"),
    )


def read_full_dump(backend: TagBackend, blocks: Iterable[int], chip: str = "SRIX4K/ST25TB04K",
                   echo: bool = True) -> Dump:
    uid = "UNKNOWN"
    try:
        uid = backend.get_uid()
    except Exception as ex:
        eprint(f"[warn] get_uid fallito: {ex}")
    blocks = list(blocks)
    data: dict[int, str] = {}
    errors: dict[int, str] = {}
    try:
        got = backend.read_blocks(blocks)
    except Exception as ex:
        eprint(f"[warn] read_blocks bulk fallito ({ex}); fallback blocco per blocco")
        got = {}
        for b in blocks:
            try:
                got[b] = backend.read_block(b)
            except Exception as exb:
                errors[b] = str(exb)
    for b in blocks:
        if b in errors:
            if echo:
                eprint(f"[{b:03d}] ERRORE: {errors[b]}")
            continue
        v = got.get(b)
        if v is None:
            try:
                v = backend.read_block(b)
            except Exception as ex:
                errors[b] = str(ex)
                if echo:
                    eprint(f"[{b:03d}] ERRORE: {ex}")
                continue
        data[b] = v.hex().upper()
        if echo:
            print(f"[{b:03d}] {v.hex().upper()}  {hx(v)}")
    meta = {
        "timestamp": now_iso(),
        "tool": f"mykey-killer/{VERSION}",
        "backend": backend.info(),
        "errors": errors,
        "chip": chip,
    }
    return Dump(uid=uid, chip=chip, blocks=data, meta=meta)
