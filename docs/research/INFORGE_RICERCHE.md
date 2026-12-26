# Inforge: scraping completo e sintesi tecnica (MyKey / Mikai / Lock ID)

Scraping di sola lettura delle pagine pubbliche di Inforge (forum XenForo) fatto a dicembre 2026.
Corpus e dataset: `docs/research/inforge/` (indice in `threads_index.tsv`, testo integrale in `corpus_all.md`, dump in `datasets/`).

## Copertura

- 135 thread: 129 trovati nel `sitemap.php` di Inforge filtrando i titoli su `mikai`, `coges`, `mykey`, `lock-id`, `srix`, `st25`, `keydbase`, `acr122`, `pn532` + 6 thread trovati con ricerca web (DAI, Coven, vari).
- 3.241 post, tutte le pagine di ogni thread (1-11 pagine per thread).
- 254 allegati unici (immagini webp/jpg/png, zip, txt, pdf): 251 scaricati; i 48 non-immagine sono stati estratti (zip) e classificati.
- 105 dump estraibili: 49 con marker Lock ID (`block 5` byte basso `0x7F`), gli altri legacy/parziali/vuoti; 11 dump completi postati come testo inline (3 legacy verificati).
- Ricostruzione del corpus: gli script locali usati per lo scraping sono in `C:\Users\eli6-admin\AppData\Local\Temp\opencode\inforge\` (fuori repo); il risultato è tutto in `docs/research/inforge/`.

## 1. Formato legacy: verificato su dati reali del forum

I dataset del forum confermano l'implementazione di `core.py`:

- **brandlee, thread 585016** (`datasets/brandlee_legacy/`): chiavetta ST25TB04K UID `D00200334A0E0C72`, dump completo dopo ognuna di 8 ricariche Mikai 1.0 (5, 10, 20, 50, 100, 200, 20, 10 cent) + output Mikai per ogni dump. I nostri `decode-mikai`/`analyze` combaciano campo per campo: session key (`0x820CA3E0` → `0x5C06D7C4` → ...), OTP (`0x004006B8` → ...), vendor `0x11537981`, credito, credito precedente, storico, puntatore, `block_checks`.
- **Elchavo96, thread 585582** (`Chiave Blu/Gialla/Arancione/Rossa.txt`): 4 chiavette con UID e dump completo, tutte decodificate (credito 0 / 11,61 / 16,82 / 19,74 EUR, 48-50 checksum ok).
- Dump inline in thread 585582: dav26 (UID `D0021F66C78FC545`, 106 cent, 49/49), wk1ller (UID `D0021F67A649B79E`, 950 cent, 49/49), Elchavo96 (UID `D00202501A432146`, 0 cent, 47/48).
- **Mikai 1.0/2.0**: `Master Key = UID_low32 * (vendor + 1)`; `Session Key = Master Key * otp` con `otp = (~bswap32(block 6) + 1) & 0xFFFFFFFF`. Mikai stampa `OTP` = `~bswap32(block6)` (1 in meno di quello usato nei calcoli), ma la session key combacia con la nostra formula. Esempio brandlee: master `D9FA33E4`, otp interno `0x004006B8`, session `0x820CA3E0`.
- **0x1C/0x1D = copia di 0x18/0x19 (vendor)**: stesso low24 decodificato, CRC ricalcolato per il proprio block number. Confermato dal sorgente Mikai 2.0 (`mykey.c`: "Copy vendor blocks 18 and 19 to their copy 1C and 1D" + "Change checksum adapting to new blocks") e dai dump reali (`dec(0x18) ^ dec(0x1C)` = solo il byte CRC, differenza di 4 = differenza di block number). Il checksum dei 4 blocchi è lo stesso scramble+CRC standard: `decode(blocco)` dà CRC valido per il proprio indice (0x18, 0x19, 0x1C, 0x1D). Aggiunto `vendor_mirror_ok` in `mikai_analyze` e nei comandi `parse`/`decode-mikai`.
- L'errore "corrupted data at 23/27" riportato da brandlee con Mikai 1.0/2.0 è un bug del software (scrive 0x23/0x27 con CRC non valido): nei suoi dump `block_checks` è 47/49 o 45/49 finché non si riscrive il credito con una versione corretta. La nostra patch offline genera 0x23/0x27 validi.
- Mikai 3 richiede la doppia procedura reset+scrittura (bug); Mikai 4+ no. Mikai 4.0.1 (by Lilz): menu 0 = cerca lettore, 2 = leggi, 4 = credito (in centesimi: 100 = 1 EUR), 5 = reset, 12 = scrivi.

## 2. Lock ID: dati reali (Zavidos, febbraio 2020)

`datasets/zavidos_lockid_A/` e `_B/` (thread 587360, allegati di Zavidos): due chiavette ST25TB04K (UID `D0021F66C91E2A9F` e `D0021F66C921F1DD`) con dump completo **vergine** + 9 dump consecutivi dopo ricariche note (A: 0, 10, 20, 40, 60, 65, 20, 70, 20, 25 cent; B: 0, 10 cent) + output Mikai 2.0 beta1.

Cosa si osserva:

- **Vergine (`a00`, `b00`)**: formato legacy perfetto. Credito 0, `block_checks` 48/48, `keyid_ok` True, vendor reset `0xFEDC0123`, OTP 1, `block 5` = `FEFFFFFF`, nessun Lock ID. Le chiavette nascono legacy: il Lock ID lo mette la macchinetta.
- **Prima inserzione (`a00` → `a01`, 71 blocchi cambiati)**:
  - `block 5`: `FEFFFFFF` → `FEFFFF7F` (marker Lock ID);
  - scrittura di `0x0A-0x0E` (`0x0E` = `C0C00040` come sulle legacy, `0x0A-0x0D` = dati nuovi);
  - riscrittura completa di `0x10-0x17` e `0x20-0x27` (16 blocchi, due copie del record contabile);
  - riscrittura di `0x18-0x1F` (vendor e mirror, ora non più CRC-validi nel formato legacy);
  - scrittura di `0x3F-0x56` (dati applicativi cifrati, statici poi);
  - scrittura di `0x6E-0x79` e `0x7C-0x7F` (`0x7A`/`0x7B` restano `FFFFFFFF`);
  - `0x3C` = puntatore storico; `0x34-0x3B` restano vuoti.
- **Ogni ricarica successiva (a01→a02→...→a10)** cambiano sempre e solo 23 blocchi:
  - `block 6` decrementa di 1 (OTP legacy, es. `FFFFFFFF` → `FEFFFFFF` → ... → `F6FFFFFF`);
  - `0x10-0x17` e `0x20-0x27` (16 blocchi): ri-cifrati ad ogni scrittura;
  - `0x6E`, `0x6F`, `0x72`, `0x73` (16 byte): cambiano ad ogni scrittura → firma/MAC del record;
  - lo slot storico `0x34 + slot` (in chiaro) e il puntatore `0x3C` (in chiaro, decodificabile con `decode(raw ^ keyid)`).
- **Cosa resta costante dopo l'attivazione**: `0x0A-0x0F`, `0x18-0x1F` (vendor, ora non decodificabile come legacy), `0x28-0x33`, `0x3E-0x56`, `0x70`, `0x71`, `0x74-0x79`, `0x7C-0x7F`.
- **Lo storico `0x34-0x3B` e il puntatore `0x3C` restano leggibili in chiaro** anche con Lock ID attivo: i crediti delle 8 ricariche si leggono (10/20/40/60/65/20/70/20/25). Mikai 2.0 li stampa; il credito corrente `0x21/0x25` no ("Corrupted credit").
- **La session key legacy si calcola ancora** (Mikai la stampa: es. B `Master Key 006F99B8`, `Session Key 00DF3370`) ma `decode(raw ^ sk)` su `0x21/0x25` non dà CRC valido. Test fatto: non è "legacy con un'altra sk" - `raw21 ^ raw25` non corrisponde a `plain21 ^ plain25` legacy (che è `0x00004000`/`0x0000C000`), e la `sk'` implicita `raw ^ scramble(checksum(credito, blocco))` cambia a ogni ricarica e differisce già tra `0x21` e `0x25`. Quindi il Lock ID applica una cifratura diversa (o incatenata) sui blocchi del record, non il solo XOR con una chiave differente.
- **Credito corrente da storico**: con Lock ID attivo lo slot puntato da `0x3C` in `0x34-0x3B` contiene il credito corrente in chiaro (verificato su tutti i dump Zavidos A/B). Il programma lo espone come `history_credit_cents`/`history_credit_eur` in sola lettura; la scrittura resta bloccata.
- **Terminologia**: su Inforge "terza generazione" / "gen3" indica le chiavette recenti convertite al Lock ID; la prima generazione è quella vecchia non NFC, seconda e terza condividono chip SRIX4K/ST25TB04K e lettura NFC.
- **Ipotesi di struttura (da confermare)**: `0x10-0x17` e `0x20-0x27` = due copie cifrate del record contabile (credito, credito precedente, contatori, key id); `0x6E-0x73` = MAC/firma aggiornata ad ogni scrittura (16 byte: `0x6E,0x6F,0x72,0x73` variabili); `0x70-0x71`, `0x74-0x79`, `0x7C-0x7F` = materiale chiave per-scheda scritto all'attivazione (48 byte statici); `0x3F-0x56` = dati app cifrati statici. Coerente con l'affermazione ricorrente sul forum: "la macchinetta genera una chiave di cifratura sulla base della UID".
- **Dariobros (2024/25, thread 585582, `Dump 1.zip` / `dumb 99-99 - 1e-6f-1941.zip`)**: altra chiavetta Lock ID (`Dump2.bin`, marker `7F`, `block_checks` 9/69) con anche `0x28-0x2B` popolati e storico `0x34-0x3B` leggibile (puntatore 3): generazione più recente, stessa struttura.
- **`keydump2.bin`** (Zavidos, thread 587360/585016): altra chiavetta Lock ID (marker `7F`, 2/65 checksum) usata come esempio di dump "bloccato".

## 3. Fonti e lead per l'algoritmo Lock ID

- **KeyDBasePlus** (software ufficiale Coges per caricare le chiavette): `solletichino999` (thread 607001, 2021) dichiara di averlo disassemblato con Ghidra e che "sicuramente lì in mezzo c'è l'algoritmo del Lock ID"; l'ha passato solo in privato/Telegram e nessuno l'ha pubblicato. Resta il lead diretto più forte: se si trova una copia del binario/installer, si può fare reverse.
- **SEG0C, thread 624166 (maggio 2026)**: cerca installatori/manutentori Coges per raccogliere software, manuali, firmware "Coges engine"; nessun allegato/risposta.
- **Mikai 2.0 source** (allegato thread 585016, `1_5035546436675043510.zip`): contiene `mykey.c`, `srix.c`, `srix_flag.c`, libmikai statiche e `libnfc.so`; `checkLockID()` controlla solo il CRC legacy del blocco 0x21. Nessuna decodifica Lock ID. Mikai X (lilz0C, 2020) e Mikai 4.0.1 (Lilz) sono riscritture del solo formato legacy.
- **Emulatori**: `github.com/Ptr-srix4k/SRIX4K-Emulator` (ATmega328, funzionante secondo miomao59 2022), `github.com/gentilkiwi/st25tb_kiemul` (TRF7970A + MSP430), `gitlab.com/juvann/st25tb_emu_flipperzero` (2026, incompleto). "Black Phoenix" (STM32+TRF7970A, 2020) mai rilasciato.
- **Tearoff/tearing**: blog `gentilkiwi.com/Smartcards/NFC/st25tb/st25tb+-+tearing`; commit RfidResearchGroup/proxmark3 (2025) con script e patch; la patch `tearoff.txt` (allegata al thread 622141) aggiunge `CMD_HF_ST_WRITE_COUNTER` e funziona su blocco 5/6 (solo se il blocco 6 non è zero). Non risolve il Lock ID; blocco 6 a zero = chiavetta irrecuperabile.
- **Blacklist UID**: ipotesi ricorrente (Stikki, Mondial light) per chiavette manipolate su centraline collegate; su distributori non aggiornati la stessa chiavetta resettata funziona.
- **Rollback**: Babbeo2026 (thread 624835, 2026) dichiara di spendere più volte lo stesso credito con dump + ripristino di una chiavetta Lock ID con credito; non è forgiatura, è il `restore` integrale 0-127 finché l'UID non è in blacklist.

## 4. DAI / Coven

- **DAI**: thread 619606 (maggio 2024) chiede un dump di chiavetta DAI, nessuno lo pubblica; un utente dice di averlo chiesto all'azienda. L'allegato `Dai.zip` (thread 585582, 2026) contiene `DaiOK.mkg` (16 byte: `C1 4C 81 4C C0 88 00 C1 C1 4C 41 4C C0 48 C0 C1`, formato "gestore" Mikai) e `dai42cent.bin` = 512 byte tutti `0x00` (dump vuoto/non valido). Nessuna informazione su macchine DAI con panini su Inforge.
- **Coven** (tessera/app distributori): ecosistema distinto (`hackerare-tessera-coven`, `come-modificare-il-credito-sull-app-coven...`, `coven-distributori-automatici`), non è MyKey/SRIX.
- **Vecchie ECS**: programmabili solo con lettore dedicato Coges (non ACR122U), non con MyKey/Mikai; su macchine aggiornate con Lock ID le ECS sono disabilitate (thread 612926, 624406).

## 5. Cosa NON c'è nel forum

- Nessun algoritmo/decodifica Lock ID pubblica, nessuna chiave di macchina, nessun firmware "Coges engine", nessun dump pubblico di chiavetta pre-LockID **con la stessa chiave** dopo l'attivazione (Zavidos è l'unico set pre/post completo, del 2020, con crediti noti).
- Nessuna conferma che il tearing sblocchi il Lock ID (anzi: test 2026 falliti, thread 624835).
- Nessuno script Python pubblico stile Mikai per Proxmark3 ("chi sa programmare si è creato uno script, non è pubblico").
- Nessuna risposta alla richiesta di SEG0C di documentazione/firmware Coges.

## 6. Impatto per mykey-studio

- Test aggiunti con dump reali: `tests/data/brandlee_legacy_5a.bin`, `tests/data/zavidos_legacy_virgin.bin`, `tests/data/zavidos_lockid_10c.bin`.
- `mikai_analyze` ora riporta `vendor_mirror_ok` (0x18/0x19 vs 0x1C/0x1D) e `parse`/`decode-mikai` lo stampano.
- Procedura consigliata per la chiavetta nuova: dump completo 0-127 **prima** di inserirla, dump completo dopo la prima ricarica, `diff`; backup completo post-ricarica prima di spendere (rollback). Non resettare una chiavetta Lock ID e non contare sul tearing.
- Se arriva una copia di KeyDBasePlus o di un dump Lock ID con lo stesso UID prima/dopo più ricariche, il set Zavidos è il riferimento per testare l'algoritmo: 0x10-0x17/0x20-0x27 cambiano ogni volta, 0x6E/0x6F/0x72/0x73 sono la firma, il resto è statico.
