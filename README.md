# MyKey Killer

Tool Python **by eli6** per leggere, analizzare e scrivere chiavi **Coges MyKey** basate su **SRIX4K / ST25TB04K** (ISO/IEC 14443-B, 128 blocchi da 4 byte = 512 byte).

Include:

- decodifica del formato **legacy MyKey/libmikai** (chiave di sessione, credito `0x21/0x25`, credito precedente `0x23/0x27`, contatore OTP, key ID, storico transazioni `0x34..0x3B`, puntatore `0x3C`, marker Lock ID);
- patch credito offline o su tag (calcolo + scrittura con backup e verifica readback);
- backend hardware: **ACR122U via PC/SC** (protocollo PN532 diretto), **ACR1552U / ACR1555U via PC/SC** (pseudo-APDU SRIX4K native `FF B0`/`FF D6`, escape polling `E0 00 01 20 02 47 05`), **Proxmark3 Iceman** (`hf 14b`), **libnfc/nfc-srix-tools** (`srix-dump`/`srix-restore`), **file** (dump JSON/BIN);
- **TUI interattiva** a schermo intero con apertura ASCII (chiavetta Coges 3D rotante e titolo grande animato), mini-menu animato TUI / Self-test / Esci, schermata di caricamento, menu statico ridisegnato e wizard guidato;
- GUI CustomTkinter mantenuta come opzione nascosta (`--gui`), non più nel menu di avvio;
- suite di test (`pytest`) con emulatore PN532/ACR122U, ACR1552U/ACR1555U SRIX APDU, Proxmark3 e srix-tools.

## Avvio

```bash
python mikav5.py                 # apertura animata -> mini-menu TUI / Self-test / Esci
python -m mykey_killer           # equivalente
python mikav5.py --tui           # TUI diretta (flag nascosto)
python mikav5.py --tui --no-anim # TUI senza animazioni (flag nascosto)
python mikav5.py --tui --file dumps/chiave1.json
python mikav5.py --tui --check   # verifica rendering senza terminale interattivo
python mikav5.py --selftest      # self-test algoritmo legacy (flag nascosto)
python mikav5.py --gui           # GUI (flag nascosto, non nel menu di avvio)
python mikav5.py --version
```

Senza argomenti e con terminale interattivo parte la **schermata di apertura MyKey Killer**: **chiavetta Coges 3D in ASCII** che ruota al centro, titolo grande `MYKEY KILLER` in ASCII rivelato dal centro con riflesso, sottotitolo, autore e palette rosso/nero. Resta su questa schermata finché non si preme **INVIO** (o **SPACE**) per aprire il **mini-menu animato** con le sole voci **TUI**, **Self-test**, **Esci** (`↑↓`/Invio, oppure `T`/`S`/`Q`; `Esc` = esci). Scegliendo **TUI** parte la schermata di **caricamento** (barra + percentuale + step realistici, saltabile con SPACE) e poi si apre direttamente il menu principale, senza una seconda splash.

I flag `--tui`, `--selftest`, `--gui`, `--version`, `--no-anim` restano funzionanti ma non sono pubblicizzati nel menu. La vecchia CLI classica è stata rimossa: il modulo `mykey_killer.cli` resta solo come libreria interna. Se stdin/stdout non sono un tty viene stampato solo l'aiuto.

## TUI

Tema **dark rosso/nero cyberhacker** (palette 256 colori: nero, cremisi, rosso acceso, bianco; verde neon solo per gli stati OK). Branding **MyKey Killer** e autore **eli6 / by eli6** in apertura, header, dialoghi, footer, launcher e guida.

- **Apertura ASCII**: chiavetta Coges 3D in ASCII (SDF + voxel, ombreggiatura con ` .,:;+*xX#%@`, prospettiva, z-buffer, colori ANSI; corpo nero, parte bassa rossa, logo e foro portachiavi) che ruota al centro; titolo grande `MYKEY KILLER` in ASCII (5 righe) rivelato dal centro con riflesso, sottotitolo `SRIX4K / ST25TB04K  //  COGES MYKEY TOOLKIT`, `fatto da eli6  //  by eli6` e prompt lampeggiante `PREMI INVIO PER APRIRE`. Resta animata finché non si preme INVIO/SPACE; ESC/Q esce.
- **Caricamento**: box centrale con barra di progresso e percentuale, spinner e step realistici (`Inizializzazione terminale`, `Caricamento configurazione`, `Preparazione backend NFC / PC/SC`, `Caricamento motore MyKey`, `Verifica integrità moduli`, `Avvio interfaccia MyKey Killer`). Durata ~2,6 s, saltabile con SPACE.
- **Menu principale statico e minimale**: nessuna animazione continua, nessun bordo lampeggiante; header con bordo fisso e sottotitolo; colonna sinistra con sezioni (LETTURA, ANALISI, SCRITTURA, BACKEND, SISTEMA), icone, selezione evidenziata e contatore; pannello STATO con backend, UID, dump, credito, Lock ID e **Prossimo passo**; pannello ANTEPRIMA con titolo della voce, descrizione e analisi; LOG; footer con scorciatoie.
- **Mini-menu animato**: box con bordo a gradiente ciclico, titolo e sottotitolo con gradiente in movimento, numeri animati, marcatore di selezione `❯`/`▶` e voce attiva con pulsazione; le tre voci restano selezionabili con `↑↓`/Invio, `T`/`S`/`Q` o `1`/`2`/`3`.
- Apertura, mini-menu e schermata di caricamento sono animati; il menu principale e i dialoghi restano statici (nessuna animazione continua, nessun bordo lampeggiante).
- **Avvio guidato (Z)**: wizard passo-passo che connette il backend, legge il tag, salva il dump, esegue l'analisi e propone patch/salvataggio; con Lock ID attivo blocca la patch legacy.
- **LETTURA**: avvio guidato, leggi tag (dump completo, salvataggio automatico in `dumps/`), leggi intervallo di blocchi, carica dump, salva dump.
- **ANALISI**: analisi legacy MyKey (credito, key ID, OTP, vendor, session key, storico, Lock ID, verdetto), mappa blocchi, brute-force checksum, diff tra due dump, codifica credito.
- **SCRITTURA**: patch credito con anteprima (form credito/data) e scelta applica al tag / salva dump patchato offline / torna; applica patch già calcolata; salva dump patchato offline; scrivi blocco singolo con backup e readback; verifica tag contro dump; ripristino dump sul tag; tear plan.
- **BACKEND**: connetti/cambia (PC/SC ACR122U / ACR1552U / ACR1555U, libnfc, Proxmark3, file), info lettore/tag, disconnetti.
- **SISTEMA**: elenco backup in `dumps/`, self-test, log completo, guida rapida, esci.
- Dialoghi modali: elenchi a scelta con descrizione, moduli a più campi con validazione, conferme Sì/No, report scrollabili e file picker.
- Richiede un terminale interattivo (tty), minimo 80x24 caratteri; su Windows abilita VT e UTF-8, su POSIX Raw mode + ripristino terminale in uscita. Animazioni disattivabili con `--no-anim`, `MYKEY_KILLER_NO_ANIM=1` (fallback storico `MYKEY_STUDIO_NO_ANIM=1`).

## Struttura

```
mikav5.py              shim storico di avvio MyKey Killer
mikav5_gui.py          shim GUI nascosta (mykey_killer.gui)
src/mykey_killer/
  core.py              dump format, mappa blocchi, checksum, formato legacy MyKey
  backends.py          PCSCCBackend, LibNFCBackend, PM3Backend, FileBackend
  cli.py               modulo interno legacy (selftest/tearplan; non esposto come CLI)
  gui.py               GUI CustomTkinter / Tkinter (nascosta)
  tui.py               TUI MyKey Killer (terminale, menu, dialoghi, azioni, wizard)
  tui_art.py           logo ASCII/ANSI, modello ASCII 3D chiavetta Coges, apertura, caricamento, box animato, gradienti
  launcher.py          apertura animata, mini-menu TUI/Self-test/Esci, loading e dispatch
  __main__.py          entry point python -m mykey_killer
tests/                 pytest (core, backends con mock, CLI interna, TUI/launcher/animazioni)
docs/                  protocollo, procedura dump, lettori NFC consigliati, stato Lock ID, K4U protocol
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
| `pcsc` | pyscard + driver lettore (ACS `acsdrv` su Windows, `pcscd` + `libpcsclite` su Linux) + ACR122U (PN532 raw) oppure ACR1552U / ACR1555U (SRIX4K pseudo-APDU native) |
| `libnfc` | `srix-dump`, `srix-read`, `srix-restore` nel PATH ([nfc-srix-tools](https://github.com/giacomoferretti/nfc-srix-tools)) |
| `pm3` | client Proxmark3 Iceman (`pm3` o `--pm3 <path>`, `--pm3-port COM5` / `/dev/ttyACM0`) |
| `file` | solo dump JSON/BIN |

## CLI classica (rimossa)

La vecchia CLI argparse (`--classic`, sottocomandi `dump`, `parse`, `write`, `patch-credit`, ecc.) è stata **rimossa** dall'interfaccia pubblica: tutto si fa dalla TUI animata (o dalla GUI nascosta con `--gui`). Il modulo `mykey_killer.cli` resta solo come libreria interna (usata da self-test e tear plan della TUI).

## Note backend

- I default di lettura/scrittura usano tutti i blocchi 0-127 (dump completo): serve per lo studio del Lock ID e per backup/rollback completi.
- Backend `libnfc`: usa `srix-dump -y -u -t x4k <tmp.bin>` per leggere e `srix-restore -y -t x4k <tmp.bin>` per scrivere; con versioni meno recenti prive di `-y` ritenta automaticamente senza il flag. `srix-restore -y` scrive anche l'area OTP (blocchi 0-4).
- Backend `pm3`: `hf 14b info`, `hf 14b rdbl -b N`, `hf 14b wrbl -b N -d 4BYTEHEX`.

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
python mikav5.py --selftest
ruff check src tests mikav5.py mikav5_gui.py
```

I test hardware-free coprono: vettore Proxmark3 completo, patch credito, mappa blocchi, checksum, dump JSON/BIN e validazione indici/range/hex, `PCSCCBackend` (T=1, T=0 con `61 XX` + GET RESPONSE multiplo, `6C XX`, DIRECT via `SCardControl`, configurazione registri ISO14443B2SR, continuazione MI e rifiuto NAD, write con timeout e verifica readback, range 0-127), `LibNFCBackend` (srix-dump/restore, fallback parsing stdout, retry senza `-y`, UID non inventato dai blocchi OTP), `PM3Backend` (info/rdbl/wrbl, output hex separato o contiguo, range 0-127), tutti i comandi CLI (verify UID/nessun blocco, combinazioni checksum non valide, ordine UID-check/backup, patch `--out` = input rifiutato), TUI (rendering, navigazione, dialoghi, flussi lettura/scrittura/verify/restore/patch con tag finto e abort su tag cambiato) e launcher (ownership dei keys).

## Stato Lock ID

Il formato con Lock ID attivo (`block 5` low byte `0x7F`, CRC credito legacy non valido) non è ancora decodificato: vedi `docs/LOCK_ID_STATO.md`. Senza dump di chiavi nuove/pre-post macchinetta lo studio non può proseguire. Dalle fonti pubbliche (thread Inforge ott-nov 2026) risulta pero' che il ripristino integrale di un dump Lock ID valido (rollback del credito) viene usato con successo finche' il distributore non blocca l'UID.

Ricerca Inforge completa (135 thread, 3241 post, analisi dei dump reali Zavidos/brandlee): `docs/research/INFORGE_RICERCHE.md`, corpus in `docs/research/inforge/`.

Ricerca KeyDBasePlus (Coges): nessuna copia pubblica scaricabile; unico esemplare reale nel task ANY.RUN `873d4dfc-b8b8-4595-845b-ae08d6f6c469` (hash e dettagli in `docs/research/KEYDBASEPLUS_RICERCA.md`). Ghidra 12.2, JDK 25, Node 22 e REA sono installati e il provider Ghidra e' healthy.

## Licenza

MIT - vedi [LICENSE](LICENSE).
