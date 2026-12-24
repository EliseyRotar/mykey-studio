# mykey-studio

Tool Python (CLI + GUI) per leggere, analizzare e scrivere chiavi **Coges MyKey** basate su **SRIX4K / ST25TB04K** (ISO/IEC 14443-B, 128 blocchi da 4 byte = 512 byte).

Include:

- decodifica del formato **legacy MyKey/libmikai** (chiave di sessione, credito `0x21/0x25`, credito precedente `0x23/0x27`, contatore OTP, key ID, storico transazioni `0x34..0x3B`, puntatore `0x3C`, marker Lock ID);
- patch credito offline o su tag (calcolo + scrittura con backup e verifica readback);
- backend hardware: **ACR122U via PC/SC** (protocollo PN532 diretto), **Proxmark3 Iceman** (`hf 14b`), **libnfc/nfc-srix-tools** (`srix-dump`/`srix-restore`), **file** (dump JSON/BIN);
- GUI CustomTkinter con fallback Tkinter/ttk;
- **TUI interattiva** a schermo intero (menu a frecce/Invio e scorciatoie, senza digitare comandi) con launcher unico GUI/CLI;
- suite di test (`pytest`) con emulatore PN532/ACR122U, Proxmark3 e srix-tools.

## Avvio unico

```bash
python mikav5.py                 # selettore interattivo: GUI · CLI (TUI) · CLI classica · Self-test · Esci
python mikav5.py --gui           # interfaccia grafica
python mikav5.py --tui           # TUI interattiva a schermo intero
python mikav5.py --tui --file dumps/chiave1.json
python mikav5.py --tui --check   # verifica rendering senza terminale interattivo
python mikav5.py --classic ...   # oppure: python mikav5.py <comando> ...  (CLI classica)
python -m mykey_studio           # equivalente a python mikav5.py
```

Senza argomenti e con terminale interattivo si apre il selettore (↑↓/Invio, oppure 1-5, G/C/S/Q). Se stdin/stdout non sono un tty viene stampato l'aiuto e la CLI classica resta invariata.

## TUI

Menu a due colonne: voci raggruppate (LETTURA, ANALISI, SCRITTURA, BACKEND, SISTEMA) a sinistra; a destra STATO (backend, UID, dump, credito, Lock ID, patch), ANTEPRIMA della voce selezionata/analisi e LOG in tempo reale. Navigazione con ↑↓/PgUp/PgDn/Home/End, Invio esegue, Esc annulla; scorciatoie dirette in evidenza su ogni voce e nella barra in basso.

- **LETTURA**: leggi tag (dump completo, salvataggio automatico in `dumps/`), leggi intervallo di blocchi, carica dump, salva dump.
- **ANALISI**: analisi legacy MyKey (credito, key ID, OTP, vendor, session key, storico, Lock ID, verdetto), mappa blocchi, brute-force checksum, diff tra due dump, codifica credito.
- **SCRITTURA**: patch credito con anteprima (form credito/data) e scelta applica al tag / salva dump patchato offline / torna; applica patch già calcolata; salva dump patchato offline; scrivi blocco singolo con backup e readback; verifica tag contro dump; ripristino dump sul tag; tear plan.
- **BACKEND**: connetti/cambia (PC/SC ACR122U, libnfc, Proxmark3, file), info lettore/tag, disconnetti.
- **SISTEMA**: elenco backup in `dumps/`, self-test, log completo, guida rapida, esci.
- Dialoghi modali: elenchi a scelta con descrizione, moduli a più campi con validazione (cursore, Backspace, Tab), conferme Sì/No (Y/N), report scrollabili e file picker (cartelle, `*.json`/`*.bin`, percorso digitato con G).
- Le operazioni lunghe girano in un thread con spinner e avanzamento; errori backend mostrati in dialogo e registrati nei log.
- Scorciatoie menu: `L` leggi tutto, `R` intervallo, `F` carica, `S` salva, `A` analisi, `M` mappa, `K` checksum, `D` diff, `E` encoding, `P` patch, `W` applica patch, `O` patch offline, `B` scrivi blocco, `V` verifica, `T` ripristina, `J` tear plan, `C` connetti, `I` info, `N` disconnetti, `U` backup, `?` self-test, `G` log, `H` guida, `Q` esci.
- Richiede un terminale interattivo (tty), minimo 80x24 caratteri; su Windows abilita VT e UTF-8, su POSIX Raw mode + ripristino terminale in uscita.

## Struttura

```
mikav5.py              shim launcher (selettore GUI/CLI) + CLI classica con argomenti
mikav5_gui.py          shim GUI (mykey_studio.gui)
src/mykey_studio/
  core.py              dump format, mappa blocchi, checksum, formato legacy MyKey
  backends.py          PCSCCBackend, LibNFCBackend, PM3Backend, FileBackend
  cli.py               sottocomandi CLI
  gui.py               GUI CustomTkinter / Tkinter
  tui.py               TUI interattiva (terminale, menu, dialoghi, azioni)
  launcher.py          selettore modalità e dispatch
  __main__.py          entry point python -m mykey_studio
tests/                 pytest (core, backends con mock, CLI, TUI/launcher)
docs/                  protocollo, procedura dump, stato Lock ID
dumps/                 locale, ignorato da git (mai committare dump/chiavi)
```

## Installazione

```bash
python -m venv .venv
. .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -r requirements.txt
# oppure come pacchetto:
pip install -e ".[pcsc,gui,dev]"
```

Requisiti per backend:

| Backend | Requisiti |
|---|---|
| `pcsc` | pyscard + driver lettore (ACS `acsdrv` su Windows, `pcscd` + `libpcsclite` su Linux) + ACR122U |
| `libnfc` | `srix-dump`, `srix-read`, `srix-restore` nel PATH ([nfc-srix-tools](https://github.com/giacomoferretti/nfc-srix-tools)) |
| `pm3` | client Proxmark3 Iceman (`pm3` o `--pm3 <path>`, `--pm3-port COM5` / `/dev/ttyACM0`) |
| `file` | solo dump JSON/BIN |

## CLI

Esempi:

```bash
python mikav5.py selftest
python mikav5.py info --backend pcsc
python mikav5.py dump --backend pcsc --blocks 0-127 --out dumps/chiave1
python mikav5.py parse --in dumps/chiave1.json
python mikav5.py decode-mikai --in dumps/chiave1.json
python mikav5.py decode-mikai --in dumps/chiave1.json --json
python mikav5.py map
python mikav5.py map --in dumps/chiave1.json
python mikav5.py diff --a dumps/pre.json --b dumps/post.json
python mikav5.py checksum --in dumps/chiave1.json
python mikav5.py encode-credit --cents 1234 --encoding low16_direct
python mikav5.py tearplan --block 6 --value 800
```

Patch credito legacy offline:

```bash
python mikav5.py patch-credit --in dumps/chiave1.json --out dumps/chiave1_patched --cents 1234
```

Scrittura:

```bash
# singolo blocco (backup automatico, verifica readback)
python mikav5.py write --backend pcsc --block 0x21 --hex 666212DA --ref dumps/chiave1.json

# patch credito legacy sul tag
python mikav5.py patch-credit --backend pcsc --cents 1234 --yes

# restore / verify da dump (default: tutti i blocchi presenti nel dump; backup completo 0-127)
python mikav5.py restore --backend pcsc --from dumps/chiave1.json --yes
python mikav5.py verify  --backend pcsc --against dumps/chiave1.json
```

I default di `dump`, `--backup-blocks`, `restore --blocks`, `verify --blocks` e `--read-blocks` sono `all` (0-127): un dump completo serve per lo studio del Lock ID. Si può restringere con `--blocks 0-63`, `--blocks 0x20-0x2F`, `--blocks 0,5,6`, ecc.

Backend `file` (senza hardware):

```bash
python mikav5.py dump --backend file --file dumps/chiave1.json --out dumps/copia
python mikav5.py verify --backend file --file dumps/chiave1.json --against dumps/chiave1.json --blocks 0-127
```

Backend `libnfc`: usa `srix-dump -y -u -t x4k <tmp.bin>` per leggere e `srix-restore -y -t x4k <tmp.bin>` per scrivere (write_block rilegge il dump, modifica un blocco, ripristina e verifica con `srix-dump`); con versioni meno recenti prive di `-y` ritenta automaticamente senza il flag. `srix-restore -y` scrive anche l'area OTP (blocchi 0-4): usare `restore` con `--blocks` espliciti se non si vuole toccarla.

Backend `pm3`: `hf 14b info`, `hf 14b rdbl -b N`, `hf 14b wrbl -b N -d 4BYTEHEX`.

## Formato dump

- JSON (`mikav5.dump.v1`): `uid`, `chip`, `meta`, `blocks` con chiavi decimali (`"0"`..`"127"`, indici 0-127 validati) e 8 hex char per blocco; BIN affiancato = blocchi concatenati (4 byte per blocco) dall'indice minimo al massimo (scritto sempre, 0 byte se non ci sono blocchi).
- Ordine byte di ogni blocco: ordine di trasmissione via aria SRIX/ST25TB (stesso layout di `parsemykey.c` e dei dump Proxmark3). Il blocco è interpretato come word big-endian (`MemBeToUint4byte`).
- UID: 8 byte in ordine display (es. `D0021A7B449012E1`); `GET_UID` SRIX restituisce i byte in ordine inverso (`raw[::-1]`). L'UID è in ROM e **non** fa parte dei 128 blocchi EEPROM: i blocchi 0-1 sono area OTP (lock bits). Il tool ricava l'UID dai blocchi 0-1 solo se contengono il prefisso ST `D0 02` (altrimenti `UNKNOWN`).

## Formato legacy MyKey (verificato)

Algoritmo ricostruito da `parsemykey.c` (Proxmark3) e libmikai, verificato contro il vettore di selftest di Proxmark3 (`D0021F673CB26556`, vendor reset `0xFEDC0123`, OTP 1, session key `0xA5639618`, 48/48 checksum blocchi, credito 0):

- scramble `encode_decode_block_mikai()` (involuzione): mescola i nibble/bit come in `parsemykey.c`;
- checksum blocco: `((0xFF - blockno - somma_nibble_low24) & 0xFF) << 24 | (word & 0xFFFFFF)`;
- OTP: `otp = (~bswap32(block6) + 1) & 0xFFFFFFFF`;
- vendor: `((decode(0x18) & 0xFFFF) << 16) | (decode(0x19) & 0xFFFF)`;
- session key: `sk = (uid_low32 * (vendor + 1) * otp) & 0xFFFFFFFF`;
- credito `0x21/0x25`: `decode(raw ^ sk)` (con CRC valido → credito in centesimi nei 16 bit bassi);
- credito precedente `0x23/0x27`: `decode(raw)` senza XOR;
- puntatore transazioni `0x3C`: `decode(raw ^ (keyid & 0xFFFFFF))` con CRC valido, slot = `(dec >> 16) & 0xFF`;
- storico `0x34..0x3B` (8 slot): `day<<27 | month<<23 | year<<16 | credit` (anno = 2000+);
- Lock ID marker: `block[5][3] == 0x7F`; `lockid_active = marker and not credit_ok`.

`patch-credit` riscrive `0x21`, `0x25` (nuovo credito), `0x23`, `0x27` (vecchio credito), lo slot storico successivo e `0x3C`.

## GUI

```bash
python mikav5_gui.py --file dumps/chiave1.json
python mikav5_gui.py --check      # verifica costruzione UI ed esce
python mikav5_gui.py --selftest
```

Aree: connessione backend (pcsc/libnfc/pm3/file), tabella blocchi con ruolo/note, analisi legacy, calcolo/applicazione patch credito (tag o file), scrittura singolo blocco, backup/restore.

L'area di testo usa `TextArea` (tk.Text + scrollbar propria) e non `CTkTextbox`: in CustomTkinter 6.0.0 il loop interno `_check_if_scrollbars_needed` del `CTkTextbox` solleva eccezioni nel callback `after` su Python 3.14 (`_apply_argument_scaling`).

## Test

```bash
python -m pytest
python mikav5.py selftest
ruff check src tests mikav5.py mikav5_gui.py
```

I test hardware-free coprono: vettore Proxmark3 completo, patch credito, mappa blocchi, checksum, dump JSON/BIN e validazione indici/range/hex, `PCSCCBackend` (T=1, T=0 con `61 XX` + GET RESPONSE multiplo, `6C XX`, DIRECT via `SCardControl`, configurazione registri ISO14443B2SR, continuazione MI e rifiuto NAD, write con timeout e verifica readback, range 0-127), `LibNFCBackend` (srix-dump/restore, fallback parsing stdout, retry senza `-y`, UID non inventato dai blocchi OTP), `PM3Backend` (info/rdbl/wrbl, output hex separato o contiguo, range 0-127), tutti i comandi CLI (verify UID/nessun blocco, combinazioni checksum non valide, ordine UID-check/backup, patch `--out` = input rifiutato), TUI (rendering, navigazione, dialoghi, flussi lettura/scrittura/verify/restore/patch con tag finto e abort su tag cambiato) e launcher (ownership dei keys).

## Stato Lock ID

Il formato con Lock ID attivo (`block 5` low byte `0x7F`, CRC credito legacy non valido) non è ancora decodificato: vedi `docs/LOCK_ID_STATO.md`. Senza dump di chiavi nuove/pre-post macchinetta lo studio non può proseguire. Dalle fonti pubbliche (thread Inforge ott-nov 2026) risulta pero' che il ripristino integrale di un dump Lock ID valido (rollback del credito) viene usato con successo finche' il distributore non blocca l'UID.

Ricerca Inforge completa (135 thread, 3241 post, analisi dei dump reali Zavidos/brandlee): `docs/research/INFORGE_RICERCHE.md`, corpus in `docs/research/inforge/`.

Ricerca KeyDBasePlus (Coges): nessuna copia pubblica scaricabile; unico esemplare reale nel task ANY.RUN `873d4dfc-b8b8-4595-845b-ae08d6f6c469` (hash e dettagli in `docs/research/KEYDBASEPLUS_RICERCA.md`). Ghidra 12.2, JDK 25, Node 22 e REA sono installati e il provider Ghidra e' healthy.

## Licenza

MIT - vedi [LICENSE](LICENSE).
