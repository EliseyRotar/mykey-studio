# CRTX, FlashManager e firmware `.cfu`/`.cse`

Riferimenti: FlashManager 1.36 (`SHA256 830AE112A20D02916C524B9427038F4B096C08920180E706C937A83C7CBBEBFA`,
stringhe estratte in `artifacts/opencode/kdb/from_user/downloads_coges/analysis/fm136_strings.txt`),
report di ricerca web dic 2026, verifica locale su `05001156.cfu` (Lithos Bill Validator, Infovend 694).

## A cosa serve

FlashManager e' il tool Coges per programmare via seriale/USB centraline, Softkey e K4U Analyzer:

- modalita' `/F1` microprocessore, `/F2` K4U -> Softkey, `/F3` USB Softkey, `/F4` Maxi Programmer,
  `/F5` Softkey Programmer;
- CLI: `FlashManager.exe file.cse|file.cfu /F<n> /C<com> /T`;
- utility CRTX (`.cfu`) con **Read / Write / Save Binary** della flash del dispositivo:
  indirizzo iniziale di default `0x08020000`, dimensione `0x00020000`.

Non contiene l'algoritmo MyKey/Lock ID, ma e' il ponte per dumpare il firmware di K4U Analyzer,
Softkey, centralina o lettore Key 3 quando si ha l'hardware.

## Protocollo CRTX (seriale 115200 8N1, senza flow control)

Frame richiesta: `03 <cmd> <len> <payload> <xor8>`, dove `xor8` e' lo XOR di tutti i byte
precedenti del frame (incluso `0x03`).

| Cmd | Funzione | Note |
|---|---|---|
| `0xAB` | Authenticate | payload ASCII `COGES` (5 byte) |
| `0x01` | Flash erase | |
| `0x02` | Flash write | max `0x30` byte per frame |
| `0x03` | Flash read | max `0xF0` byte per frame |
| `0x00` | Exit | |
| `0xAC` | Reset | |

Esempi:

```
auth COGES : 03 AB 05 43 4F 47 45 53 F0
read 0xF0  : 03 03 05 00 00 02 08 F0 FF    (indirizzo 0x08020000, 0xF0 byte)
```

Classi Delphi osservate nelle stringhe di FlashManager 1.36:
`TCRTXCmdAuthenticate`, `TCRTXCmdFlashErase`, `TCRTXCmdFlashWrite`, `TCRTXCmdFlashReadx`,
`TCRTXCmdExit`, `TCRTXCmdReset`, `TCRTXWellcome100`, `TCRTXDescriptor100`, `TCRTXModule100`,
`TCRTXModules100`, `TCRTXFile100`, `UCRTXProtocol` (`UCRTXInfo.pas`).

## Formato `.cfu`

Struttura osservata nell'esempio `05001156.cfu` (162.717 byte, firmware validatore banconote Lithos):

- `0x0000`: welcome `COGES CRTX UPDATER` + padding;
- `0x0020`: lunghezza descrittore (`0xBC`), poi `0x0024` magic `CRTU`;
- descrittore con hardware ID/versione, descrizione (`Lithos Bill Validator`), data, numero moduli, CRC;
- tabella moduli con ID, tipo, versione, size, CRC, address, nome file (`PF9500001_KernelLithos111.HEX`),
  descrizione (`Lithos Kernel`);
- il payload del firmware parte in questo esempio a `0x01B8` ed e' offuscato.

Deoffuscazione payload (indice `i` relativo all'inizio del payload, non all'inizio del file):

```python
TABLE = bytes.fromhex("A132E3148556F748B92A9B6CDD7ECFB5")
plain[i] = ((enc[i] ^ TABLE[i & 0x0F]) - (i & 0x7F)) & 0xFF
```

Verificato su `05001156.cfu`: decodificando da `0x01B8` compaiono stringhe firmware coerenti
(es. `KRNLBOOT`). Il checksum modulo usato dal formato e' riportato come
`sum((b << (b & 31)) | b)`.

## Formato `.cse`

Intestazione in chiaro e sezioni cifrate in hex con XOR rolling:

```text
key = ((key + c) * 0xCE6D + 0x58BF) & 0xFFFF   # chiave iniziale 0x9102 per riga
```

Il payload decifrato e' un Motorola S-record. Esempio: `S0257004152.cse` (Eureka SP, 219.071 byte).

## Uso pratico per il Lock ID

1. Con K4U/Softkey/centralina disponibili: `CRTX Utility -> Read` (o dump diretto MCU) e
   `Save Binary`; conservare indirizzo e size usati.
2. Cercare nel firmware le routine che leggono/scrivono il block `0x05` e confrontano `0x7F`,
   e la cifratura del record `0x10-0x17`/`0x20-0x27`.
3. In parallelo, catturare il traffico seriale K4U <-> KeyDBasePlus durante lettura/scrittura di
   una chiavetta Lock ID: opcode `72`/`73` (`TRR/TRW24bitChkSPrtz`) e `70`/`71`.
4. Non scrivere la flash senza backup e verifica: modelli e versioni firmware sono diversi
   (`06001vvv.cfu` per Unica, `.cfu`/`.cse` per K4U/Softkey/centraline).
