# Protocollo: ACR122U/PN532, SRIX4TB, Proxmark3, nfc-srix-tools

Note tecniche verificate sui sorgenti di riferimento: libnfc (`pn53x.c`, `pn53x-internal.h`, `drivers/acr122_pcsc.c`), nfc-srix-tools (`dump_tag.c`, `restore_dump.c`), Proxmark3 Iceman (`cmdhf14b.c`, `parsemykey.c`), libmikai (`reader.c`, `srix.c`, `mykey.c`).

## 1. Trasporto PC/SC verso ACR122U

Frame host -> lettore (pseudo-APDU, comando PN532 incluso nel data field):

```
FF 00 00 00 <Lc> D4 <cmd...>        Lc = len(cmd) + 1
```

Risposta lettore: `D5 <cmd+1> <payload...> 90 00`; payload = risposta senza `D5 <cmd+1>` e senza `90 00`.

pyscard (`PCSCCardConnection`):

- connessione normale: `conn.connect(protocol=T0_protocol|T1_protocol, mode=SCARD_SHARE_EXCLUSIVE, disposition=SCARD_LEAVE_CARD)`;
- fallback/uso diretto: `conn.setProtocol(0)` poi `conn.connect(protocol=None, mode=SCARD_SHARE_DIRECT, disposition=SCARD_LEAVE_CARD)`; in DIRECT `transmit` non si usa, si invia con `conn.control(SCARD_CTL_CODE(3500), frame)` (Windows 3225264; Linux `SCARD_CTL_CODE(1)` via pyscard);
- T=0: `SCardTransmit` restituisce `SW=61 XX` (spesso data vuota) → seguire con GET RESPONSE `FF C0 00 00 XX` che restituisce il frame completo con `SW=90 00`;
- T=1 / DIRECT: risposta diretta (in DIRECT può comunque terminare con `90 00`, rimosso);
- `SW=63 XX` = frame rifiutato dal lettore;
- firmware/versione lettore: `FF 00 48 00 00` → stringa ASCII (es. `ACR122U212`).

`_send_frame(cmd)` in `backends.py` accetta `cmd = [codice, ...]` (senza `D4`), costruisce il frame, gestisce i tre trasporti e restituisce il payload dopo `D5 <cmd+1>`.

## 2. Configurazione PN532 per ISO14443-B2 SR (SRIX4K/ST25TB04K)

Sequenza di `pn53x_initiator_select_passive_target_ext` per `NMT_ISO14443B2SR`:

1. `NP_FORCE_ISO14443_B`: TxMode/RxMode, `framing` (mask `0x03`) = `0x03`;
2. `NP_FORCE_SPEED_106`: TxMode/RxMode, `speed` (mask `0x70`) = `0x00`;
3. `NP_HANDLE_CRC`: TxMode/RxMode, `crc` (mask `0x80`) = `0x80`;
4. `NP_EASY_FRAMING=false`: si usa `InCommunicateThru` diretto;
5. `WriteRegister(TxAuto 0x6305, mask 0xEF, val 0x07)`;
6. `WriteRegister(CWGsP 0x6318, mask 0x3F, val 0x3F)`;
7. `WriteRegister(ModGsP 0x6319, mask 0x3F, val 0x12)`.

`WriteRegister` e' sempre read-modify-write: `new = (val & mask) | (old & ~mask)`, e si scrive solo se `new != old` (come `pn53x_write_register`).

Comandi PN532 usati:

| Comando | Byte | Note |
|---|---|---|
| ReadRegister | `06 hi lo` | risposta `D5 07 <val>` |
| WriteRegister | `08 hi lo val` | risposta `D5 09` |
| InCommunicateThru | `42 <payload...>` | risposta `D5 43 <status> <data...>` |

`InCommunicateThru`:

- status = primo byte: bit7 NAD (inatteso), bit6 MI (More Information), bit5:0 codice;
- codici: `0x00` ok, `0x01` timeout, `0x02` CRC, `0x03` parity, `0x04` bit count, `0x05` framing, `0x06` collision, `0x07` small buffer, `0x0B` RF proto, `0x12` unknown command;
- se MI=1 inviare `D4 42` vuoto (solo `InCommunicateThru`, 2 byte) e accumulare i byte successivi; ogni risposta di continuazione ha il proprio status in testa;
- timeout (`0x01`) senza dati: normale per `WRITE_BLOCK` SRIX (nessuna risposta attesa).

## 3. Comandi SRIX/ST25TB (via InCommunicateThru)

| Operazione | Payload | Risposta |
|---|---|---|
| Initiate | `06 00` | 1 byte Chip_ID |
| Select | `0E <chip_id>` | 1 byte |
| Get UID | `0B` | 8 byte in ordine aria (`uid_display = raw[::-1]`) |
| Read block | `08 <blk>` | 4 byte in ordine aria (= ordine dump) |
| Write block | `09 <blk> d0 d1 d2 d3` | nessuna risposta (timeout) |

Dopo Select il tag è nello stato Selected; in caso di errore il backend azzera `_srix_selected` e riseleziona (`Initiate` + `Select`) alla lettura successiva. `write_block` verifica sempre rileggendo il blocco.

## 4. Proxmark3 Iceman (`hf 14b`)

- `hf 14b info` → `UID: XX XX ...` (8 byte in ordine display/UID);
- `hf 14b rdbl -b N` → `[+] block NN... AA BB CC DD | ascii` (4 byte = ordine dump);
- `hf 14b wrbl -b N -d 4BYTEHEX` → atteso `[+] SRx write block ( ok )`;
- `hf 14b dump -f <file>` / `restore -f <file>` / `tearoff` disponibili lato client.

`PM3Backend` esegue `pm3 [-p port] -c "<comando>"`, rimuove le sequenze ANSI e verifica `( ok )` e readback.

## 5. libnfc / nfc-srix-tools

- `srix-dump [out.bin] -t x4k [-y] [-u] [-r]`: dump 512 byte (ordine aria per blocco); con `-u` stampa `UID: <16 hex>` in ordine display (`uid = bytes[7]<<56|...|bytes[0]`, quindi `raw[::-1]`); con `-r` inverte solo la stampa a schermo; stdout stampa anche righe `[XX] B0 B1 B2 B3 --- tipo`; `-y` (presente nei sorgenti `dump_tag.c`/`restore_dump.c` upstream, assente nel README) salta le conferme; `srix-restore -y` riscrive tutti i blocchi diversi, inclusa l'area OTP 0-4;
- `srix-restore <dump.bin> -t x4k [-y]`: riscrive tutti i blocchi;
- `srix-read <dump.bin> [-c 1|2]`: ispezione di un dump;
- `srix-reset`: reset OTP.

`LibNFCBackend` esegue `srix-dump` su file temporaneo (fallback: parsing delle righe `[XX]` da stdout), tiene il dump in cache e per `write_block` rigenera il file, modifica il blocco, invoca `srix-restore` e rilegge. Se una versione di srix-dump/srix-restore non accetta `-y` (getopt fallisce o stampa Usage) ritenta senza il flag; stdin e' `DEVNULL` per evitare prompt bloccanti.

L'UID non e' nei blocchi 0-1 (che sono OTP): viene letto solo da `-u` / `hf 14b info` / `GET_UID`. `infer_uid()` accetta i blocchi 0-1 solo se contengono il prefisso ST `D0 02`.

## 6. ACS ACR1552U / ACR1555U (pseudo-APDU SRIX4K native)

Reference Manual ACR1552U 1.09 sez. 5.3.3/6.1.6; ACR1555U 2.02 sez. 5.5.3/6.1.6.
Il backend `pcsc` riconosce il lettore dal nome (`ACR1552`, `ACR1555`) e usa:

- polling SRIX (disabilitato di default): escape `E0 00 01 20 02 47 05` via
  `SCardControl(SCARD_CTL_CODE(3500))` (fallback `SCardTransmit`); risposta attesa
  `E1 00 00 00 02 47 05`;
- UID: `FF CA 00 00 00` (8 byte; si preferisce l'ordine con prefisso `D0 02`);
- read block: `FF B0 00 <blk> 04` -> 4 byte + `90 00` (blk 0x00-0x7F);
- write block: `FF D6 00 <blk> 04 <4 byte>` -> `90 00`, poi rilettura di verifica;
- firmware: escape `E0 00 00 18 00` -> `E1 00 00 00 <len> <ascii>`;
- ATR SRI: `3B 8F 80 01 80 4F 0C A0 00 00 03 06 06 00 07 00 00 00 00 69`.

Se il polling SRIX non e' attivo la connessione viene aperta in `SCARD_SHARE_DIRECT`
solo per inviare l'escape, poi si riconnette in T=0/T=1. Vedi `docs/LETTORI_NFC.md`.

## 7. Ordine byte

Per tutti i backend il valore di un blocco e' la sequenza dei 4 byte cosi' come viaggia in aria su SRIX (`READ` block) e come la stampa il Proxmark3. Le routine del formato legacy (`parsemykey.c`, `core.py`) leggono questi 4 byte come word big-endian (`word = int.from_bytes(block, "big")`).
