# Stato ricerca Lock ID

## Cosa e' noto (verificato)

Formato legacy MyKey (SRIX4K/ST25TB04K), ricostruito da `parsemykey.c` (Proxmark3) e libmikai e verificato con il vettore di selftest:

- scramble `encode_decode_block_mikai()` (involuzione);
- checksum blocco: `(0xFF - blockno - somma_nibble_low24) << 24 | word & 0xFFFFFF`;
- `otp = (~bswap32(block6) + 1) & 0xFFFFFFFF`;
- `vendor = ((decode(0x18) & 0xFFFF) << 16) | (decode(0x19) & 0xFFFF)`;
- `0x1C/0x1D` = copia di `0x18/0x19` con lo stesso low24 decodificato e CRC ricalcolato per il proprio block number (`vendor_mirror_ok`);
- `sk = (uid_low32 * (vendor + 1) * otp) & 0xFFFFFFFF`;
- credito `0x21/0x25`: `decode(raw ^ sk)`, credito nei 16 bit bassi, CRC sul blocco decodificato;
- credito precedente `0x23/0x27`: `decode(raw)` senza XOR;
- puntatore `0x3C`: `decode(raw ^ (keyid & 0xFFFFFF))`, slot in `(dec >> 16) & 0xFF`;
- storico `0x34..0x3B`: `day<<27 | month<<23 | year<<16 | credit`;
- marker Lock ID: byte basso di `block 5` == `0x7F`.

Stato derivato in `decode-mikai`:

- `lockid_marker = block[5][3] == 0x7F`;
- `credit_ok` = CRC legacy valido su `0x21` o `0x25`;
- `lockid_active = lockid_marker and not credit_ok`.

Vettore di riferimento (Proxmark3 selftest): UID `D0021F673CB26556`, vendor `0xFEDC0123` (reset), OTP `0x00000001`, session key `0xA5639618`, credito `0.00 EUR`, `keyid=0x954319`, 48/48 checksum blocchi, marker assente. `mikav5.py selftest` e la suite pytest verificano tutto cio'.

## Lock ID: cosa non e' noto

Quando il marker `0x7F` su block 5 e' presente e il CRC legacy `0x21/0x25` non torna, il contenuto di credito/storico non e' decodificabile con l'algoritmo legacy. Ipotesi non verificate:

- chiave di sessione diversa (derivazione che include il Lock ID o un segreto del lettore);
- vendor/OTP usati in modo diverso o cifratura a blocchi diversa;
- credito riscritto in un formato differente (es. contatore o coppia di campi);
- il marker `0x7F` stesso potrebbe essere un indice/versione (es. 0x7F = 127) invece di un semplice flag.

Nessun bypass pubblico: le fonti esaminate (libmikai 4.1.0, Proxmark3 Iceman, `flipup` di Dic 2026, nfc-srix-tools) implementano solo il formato legacy e al piu' un controllo di Lock ID (`coges_check_lock_id` in flipup), senza decodifica del contenuto Lock ID.

## Evidenze dal forum Inforge (thread 624835, ott-nov 2026)

Fonti: utenti anonimi del forum, dichiarazioni non verificate e senza dump/codice allegato. Riepilogo:

- chiavette nuova gen SRIX4K/ST25TB04K; dopo l'aggiornamento del distributore (Lock ID attivo) il tearing del blocco 6 a `FE FF FF FF` riesce ma il distributore rifiuta comunque (jaco-inforge): il Lock ID non e' il contatore OTP;
- reset Mikai + reimport vendor pre-LockID + credito: Mikai mostra `IS BOUND: yes`, chiave valida, `Lock ID: no`, ma il distributore aggiornato rifiuta (lampeggio rosso/bip). Su un distributore non aggiornato la stessa chiavetta funziona: le macchine aggiornate accettano solo il formato Lock ID;
- Babbeo2026 dichiara di riuscire a spendere piu' volte lo stesso credito con dump + ripristino di una chiavetta Lock ID con credito: e' un rollback del dump integrale, non una forgiatura. Afferma anche che la macchinetta genera una chiave di cifratura basata sull'UID e che resettando si perde lo stato Lock ID (recuperabile solo dal gestore);
- Stikki ipotizza una blacklist degli UID lato centralina (solo per macchine collegate): in quel caso nessun dump/ripristino funziona; SRIX4K non ha UID riscrivibile, servirebbe un emulatore;
- Sebirblu: se il Lock ID fosse rimovibile tornando al formato legacy la chiavetta rifunzionerebbe, a patto di non essere in blacklist;
- il blocco 6 a zero e' considerato irreversibile (Stikki);
- diversi utenti dichiarano di avere chiavette vergini o dump funzionanti (Beckdeck, Antonio1988, mrpoppy) ma nessun dump pubblico e' stato allegato al thread; contatti solo via Telegram/privati;
- jaco-inforge chiede la formula dei "checksum" per 0x18, 0x19, 0x1C, 0x1D: il formato legacy noto usa vendor in 0x18/0x19 con scramble+CRC standard (nessun checksum separato), 0x1C/0x1D non compaiono in parsemykey.c/libmikai; il ruolo di 0x1C/0x1D resta da verificare su dump reali;
- l'errore di segmentazione riportato con Mikai riguarda `libnfc.driver.acr122_usb` (lettore/tag in movimento), non il formato MyKey.

## Dati reali Lock ID (Zavidos, feb 2020) e verifica legacy

Dallo scraping Inforge (dettagli in `docs/research/INFORGE_RICERCHE.md`, corpus in `docs/research/inforge/`):

- brandlee (thread 585016): 9 dump legacy consecutivi con crediti noti + output Mikai 1.0. La nostra implementazione combacia su session key, OTP, vendor, credito, credito precedente, storico, puntatore e block checks (test in `tests/test_core.py` con vettori embedded in `tests/real_vectors.py`).
- Zavidos (thread 587360): due ST25TB04K (UID `D0021F66C91E2A9F` e `D0021F66C921F1DD`) con dump vergine + 9 ricariche note (A: 0,10,20,40,60,65,20,70,20,25 cent; B: 0,10 cent).
  - Vergine = legacy perfetto (credito 0, 48/48 checksum, keyid ok, vendor reset `0xFEDC0123`, marker assente).
  - Prima inserzione: `block 5` `FEFFFFFF` -> `FEFFFF7F`; scrittura di `0x0A-0x0E`, `0x3F-0x56`, `0x6E-0x79`, `0x7C-0x7F` (0x7A/0x7B restano FF); riscrittura cifrata di `0x10-0x17`, `0x20-0x27`, `0x18-0x1F`.
  - Ogni ricarica: cala `block 6` (OTP), si ri-cifrano `0x10-0x17` e `0x20-0x27`, cambiano solo `0x6E,0x6F,0x72,0x73` (16 byte, ipotesi MAC/firma). Il resto e' statico.
  - Storico `0x34-0x3B` e puntatore `0x3C` restano in chiaro nel formato legacy (crediti delle ricariche leggibili), anche se `0x21/0x25` non si decodificano.
  - La session key legacy si calcola ancora ma `raw21 ^ raw25` non corrisponde al diff dei plaintext legacy: non e' "legacy con un'altra sk", la cifratura del record e' diversa.
  - `0x1C/0x1D` sono copie di `0x18/0x19` con CRC ricalcolato per il proprio block number (`vendor_mirror_ok` in `mikai_analyze`).
- Altri dump Lock ID: `keydump2.bin` (Zavidos), `Dump2.bin` e `dumb 99-99...` (Dariobros, 2024/25, con `0x28-0x2B` popolati).

## Perche' e' bloccato

L'utente dispone solo di chiavi vecchie bloccate; il lettore ACR122U attuale e' rotto (nessun LED) e il sostituto e' in arrivo. La chiave nuova sara' acquistata dal 16/01/2027. Servono dump pre/post inserimento in macchinetta per ottenere esempi del formato Lock ID generati dal sistema.

## Implicazioni operative

1. Chiavetta nuova: dump completo 0-127 PRIMA di qualsiasi inserimento (verginita') e subito DOPO la prima attivazione/ricarica (stato Lock ID generato dalla macchinetta). Confronto con `diff`: e' l'unico modo per isolare i blocchi che la macchinetta scrive per il Lock ID.
2. Non azzerare la chiave Lock ID (reset OTP/vendor) finche' non c'e' un dump completo ripristinabile: lo stato Lock ID valido e' l'unica cosa che la macchinetta accetta. Salvare sempre il dump completo post-ricarica prima di spendere.
3. Rollback (dump di una chiavetta Lock ID con credito -> spendi -> `restore` integrale 0-127) e' l'unica strategia pubblica riportata come funzionante; richiede dump completo (128 blocchi) e UID identico, e fallisce se la centralina mette in blacklist l'UID o tiene stato lato server. Usare `restore` con backup completo (default 0-127).
4. Tearing del blocco 6 e reset/rebind legacy non sbloccano le macchine aggiornate: non insistire su queste strade.
5. Per il formato Lock ID servono dump reali: cercare/ottenere (senza Telegram) un dump pre-LockID e uno post-LockID della stessa chiavetta o di due chiavette identiche; i dump pubblici non esistono ancora.

## Esperimenti da fare appena disponibili i dump

1. `decode-mikai --json` su pre e post della chiave nuova; salvare entrambi gli output.
2. `diff --a pre --b post`: elencare tutti i blocchi cambiati.
3. Sui blocchi cambiati provare le stesse relazioni legacy (XOR con sk calcolata dal pre, XOR con keyid, CRC, scramble) per capire quale parte resta legacy e quale cambia.
4. Confrontare piu' chiavi bloccate note: verificare se il marker e' sempre `0x7F`, se `block 6` (OTP) e `0x18/0x19` seguono le formule legacy anche con Lock ID attivo.
5. Test di ipotesi su `0x21/0x25`: XOR con `sk` ottenuta da UID con vendor/OTP modificati, oppure con costanti del lettore; verificare CRC dopo decode.
6. Verificare il ruolo di `0x1C/0x1D` (citati sul forum come codici di associazione): confronto pre/post Lock ID e con le copie 0x18/0x19.
7. Se disponibile un secondo lettore o Proxmark3, dump incrociati per escludere errori di lettura.

Fino ad allora `decode-mikai` segnala esplicitamente `LOCK ID ATTIVO` e `patch-credit` si rifiuta di operare su dump con credito legacy non valido.

## Conferma dal sorgente Mikai e ricerca KeyDBasePlus (dic 2026)

- Sorgente `libmikai-4.1.0` (`Johnnhrjejr/mikai`, `src/mykey/mykey.c` righe 138-154): `MyKeyCheckLockID()`
  ritorna vero se `block 5` ha il byte `0x7F` e il checksum del blocco `0x21` decifrato con la chiave
  legacy non e' valido. Coincide con `lockid_marker`/`lockid_active` di `core.py` (test su
  `ZAVIDOS_LOCKID_10C`). `Mikai_4.1.0-X86_64` (AppImage) e `mikai-x3` non contengono decodifica Lock ID.
- KeyDBasePlus (Coges): non esiste copia pubblica scaricabile; l'unico campione reale e' il task
  ANY.RUN `873d4dfc-b8b8-4595-845b-ae08d6f6c469` (installer `keydbaseplus-de.exe` SHA256
  `f4644f0c...`, `KeyDBasePlus.exe`, `KeyDBasePlus.dll`, `CogesAES.dll`, `Db\KeyDBasePlus.gdb`),
  non scaricabile da guest. Dettagli e fonti verificate in `docs/research/KEYDBASEPLUS_RICERCA.md`.
- Ambiente RE pronto: Ghidra 12.2 + JDK 25 + Node 22 + REA 7.2.0 (provider Ghidra healthy), per
  decompilare subito i binari appena disponibili via area SAT Coges, ANY.RUN autenticato o infovend.
- RE di KeyDBasePlus 1.70 (installer ottenuto e verificato, hash = ANY.RUN; Defender pulito):
  l'app Delphi non contiene l'algoritmo Lock ID. La cifratura del supporto (FL_CIFR nel DB, dialogo
  TFRMENC "lettore di chiavi con crittografia attivata") e' delegata al K4U Analyzer via comandi
  seriali "70"/"71" (TR read/write ChkS) e "72"/"73" (TR read/write *Prtz*/protetto); classi
  `TCmdAnlTRR24bitChkSPrtz`/`TCmdAnlTRW24bitChkSPrtz`. `CogesAES.dll` (DCPcrypt) e' usata solo per
  6 stringhe di configurazione interne (chiavi hardcoded `147258...`/`78abbc...`), non per le
  chiavette. Dettagli e hash in `docs/research/KEYDBASEPLUS_RICERCA.md`.
- Per il Lock ID servono quindi il firmware/software del K4U Analyzer (o catture seriali K4U durante
  lettura/scrittura di una chiave cifrata) e i dump pre/post macchinetta.
- Protocollo K4U ricavato da KeyDBasePlus (opcode `00`/`02`/`05`/`06`/`07`/`30-33`/`62`/`67`/
  `68-73`/`78-81`, comandi `TCmdAnlTRR/TRW24bitChkS` e `*Prtz`): vedi `docs/K4U_PROTOCOL.md`.
  Il comando candidato per la parte protetta/Lock ID e' `72`/`73` (`TRR/TRW24bitChkSPrtz`).

## Dove risiede Lock ID e nuovi campioni (dic 2026)

- Coges (comunicato 2019, testo archiviato in `docs/research/KEYDBASEPLUS_RICERCA.md` e
  `C:\Users\eli6-admin\AppData\Local\Temp\opencode\kdb\hw_research\lockid_coges.txt`): con Lock ID
  "tutte le informazioni presenti sulla chiave MyKey subiscono un nuovo processo di cifratura".
  Attivabile su Engine (2 MB), Unica ed E.C.S. Air con qualsiasi lettore MyKey; sui sistemi piu'
  vecchi con il nuovo lettore **Key 3**, che "gestisce autonomamente la nuova funzione di cifratura".
  Quindi l'algoritmo sta nel firmware del lettore Key 3 e/o della centralina (Engine/Unica/ECS Air),
  non in KeyDBasePlus (delega al K4U con opcode `72`/`73`).
- Lettore Key 3: nessun datasheet, firmware o foto PCB pubblico. Dal manuale Unica 1.2 (2014,
  "Lector Key"): 55x55x55 mm, 50 g, IP65, flat 16 vie J20, cablaggio 346778 (Key) / 346776 (Card).
  Firmware Unica via USB: `06001vvv.cfu`; nessun `.cfu` pubblico trovato (ne' Engine ne' Unica).
- Dump Lock ID parziale nuovo (Inforge 621674, derek93, feb-mar 2025): UID `D0021F68B5D19227`,
  credito reale 0,30 EUR (MyKey 2.0.1 legge 99,99), `block 5 = FF FF FF 7F`, `block 6 = 31 FF FF FF`.
  Visibili solo i blocchi `0x00-0x2F` (trascrizione in
  `kdb\final_lockid\derek93_lockid_blocks_00_2F_partial.txt`). In questo campione
  `0x18/0x19 = 2B DF 5B 69 / F3 E4 FF A6` e `0x1C/0x1D = A5 83 CA C0 / 37 55 57 CD`:
  **0x1C/0x1D non sono copia di 0x18/0x19** (a differenza dei dump Zavidos).
- Inforge 624835 (ott-nov 2026): `jaco-inforge` offre dump pre/post tearing e vendor (contatto
  privato/TG); nessun dump pubblico. Inforge 619329: `1.bin` 512 byte NON e' Lock ID
  (`block 5 = FE FF FF FF`, checksum legacy 47/49). Thread 624166 richiesta firmware Coges: chiuso
  senza risposte.
- Canali per ottenere firmware/dump: area SAT Coges; infovend.ru file 808 (login); contatto con
  `derek93`/`jaco-inforge` su Inforge; dump hardware di un K4U Analyzer (MCU Flash U6, J9 Modu2
  10 vie / FlashManager / Softkey) o di un lettore Key 3 / centralina Engine.

## Aggiornamento dic 2026: gen3, test crittografico e saldo da storico

- Terminologia Inforge: "terza generazione" / "gen3" / "nuova generazione" = chiavette MyKey recenti
  (SRIX4K/ST25TB04K) che, inserite in un distributore con Lock ID attivo, vengono convertite al
  formato Lock ID. "Prima generazione" = chiavette vecchie non NFC; "seconda" e "terza" condividono
  lo stesso chip e la stessa lettura NFC (thread 613840, 607022, 622028, 624835). La distinzione
  utile non e' il chip ma lo stato Lock ID: `block 5` low byte `0x7F` + record credito cifrato.
- Pacchetto Lithos di Infovend (file 694) ispezionato e scartato: `05001156.cfu` e' firmware del
  validatore banconote (`COGES CRTX UPDATER / Lithos Bill Validator`), `FlashManager 1.46.exe` e
  `BillValidator 2.10 db 3.60.exe` non contengono riferimenti a MyKey/Lock ID/SRIX/ST25/K4U.
- Test crittografico sui dump Zavidos A (10 ricariche note): il record Lock ID **non** e' il formato
  legacy cifrato con una `sk` diversa. Assumendo `raw = scramble(checksum(credito, blocco)) ^ sk'`
  la `sk'` implicita cambia a ogni ricarica e differisce gia' tra `0x21` e `0x25` (es. a02: `0x21`
  -> `0xBDEE591E`, `0x25` -> `0xC54AB0FD`). La cifratura del record e' un'altra costruzione (o
  incatenata), non un semplice XOR con chiave alternativa.
- Il saldo corrente e' comunque **leggibile in chiaro** dallo storico `0x34-0x3B` quando e' presente
  almeno una ricarica: lo slot puntato da `0x3C` contiene il credito corrente (verificato su tutti
  gli 11 dump Zavidos A/B: 10/20/40/60/65/20/70/20/25 cent e 10 cent). Subito dopo la conversione
  Lock ID senza ricariche lo storico e' vuoto e il saldo non e' deducibile.
- Implementazione: `mikai_analyze` ora espone `history_credit_cents`, `history_credit_eur` e
  `history_credit_source`; CLI (`decode-mikai`), TUI e GUI mostrano il credito da storico come
  **sola lettura** quando il credito cifrato non e' decodificabile. `patch-credit` continua a
  rifiutare i dump Lock ID: leggere il saldo non significa poterlo scrivere.
- Risposta operativa: con il programma attuale **non** si possono impostare saldi arbitrari su
  chiavette di terza generazione / con Lock ID. Restano possibili solo rilevamento, lettura del
  saldo da storico, backup e rollback integrale del dump (finche' l'UID non e' in blacklist).

## Tentativi di crittanalisi offline (dic 2026)

Dettagli completi in `docs/LOCK_ID_CRYPTO_ATTEMPTS.md`. Sintesi:

- 15 dump unici con marker `0x7F` censiti; `dumb99` e' una conversione interrotta con blocchi
  ancora legacy, `Dump2` e' ibrido (`0x23/0x27` e `0x28-0x2B` ancora legacy).
- Sotto Lock ID `0x10-0x17` e `0x20-0x27` cambiano interamente a ogni ricarica; il legacy
  brandlee mostra `0x20/0x22` statici, quindi serve un block cipher da 16 byte, un nonce/OTP
  per scrittura o un chaining piu' ampio.
- Test negativi: AES/DES/Blowfish/RC4 (ECB/CBC/CFB/OFB/CTR) con 510k KDF da UID/vendor/keyid/
  session key/OTP e chiavi statiche/dinamiche, test di collisione A/B sui blocchi vendor,
  CRC32/somme/XOR sui 16 byte dinamici, XOR con plaintext legacy noto.
- KeyDBasePlus: opcode `70/71` e `72/73` sono comandi K4U senza chiave nel payload; le chiamate
  AES servono solo a 6 blocchi da 16 byte nella EEPROM raw del K4U, cifrati con chiavi hardcoded.
  Il DB contiene codici gestore offuscati con una catena byte custom `c_i = p_i XOR S_i(c_{i-1})`,
  non correlata alla cifratura delle chiavette.
- Nessun firmware K4U/Key 3/Engine/Unica trovato in locale, Infovend o web; Proxmark3 master e
  brevetti Coges non aggiungono nulla sul Lock ID.
- Per proseguire servono dump completi Lock ID con crediti/UID noti, accesso a un distributore
  con Lock ID per esperimenti controllati, catture seriali K4U `70-73`/dump EEPROM K4U, oppure
  firmware `06001vvv.cfu`/Key 3/Softkey.

## Ricerca web e firmware: lead CRTX/FlashManager (report subagente, dic 2026)

- Proxmark3 `client/src/parsers/parsemykey.c` (commit `e648438...`, 16 set 2026) e' il parser di
  riferimento aggiornato: formato legacy completo + marker Lock ID `0x7F`; nessuna decodifica del
  record cifrato. Stesso limite in `libmikai 4.1.0`, Flipper (`PR #3262`/`#3412`), `flipup`.
- Le "generazioni" commerciali MyKey (design, plastica, QR) non coincidono col chip: seconda e
  terza generazione condividono SRIX4K/ST25TB04K (Vendingpress 2020, Vai Italia 2020). La
  differenza tecnica resta legacy vs Lock ID attivo; il Lock ID e' sulla centralina e converte
  qualsiasi chiavetta inserita (Inforge 624406).
- La tesi di `solletichino999` (thread 607001) secondo cui l'algoritmo Lock ID sarebbe in
  KeyDBasePlus e' contraddetta dalla RE di 1.70: l'app delega la cifratura al K4U (`72`/`73`).
- **FlashManager 1.36** (Coges) implementa il protocollo CRTX completo (auth `COGES`, erase/write/
  read flash) e la utility con Read/Write/Save Binary: e' il modo per dumpare firmware di K4U
  Analyzer, Softkey, centralina o lettore Key 3 quando disponibile l'hardware. Dettagli, frame
  seriale e deoffuscazione `.cfu`/`.cse` in `docs/CRTX_CFU.md` (formula `.cfu` verificata su
  `05001156.cfu`: payload a `0x1B8`, decodifica con stringhe firmware leggibili).
- Restano non pubblici: firmware `06001vvv.cfu` Unica/Engine, firmware K4U/Key 3, dump hardware
  K4U, catture seriali `72`/`73`. I lead concreti sono area SAT Coges/rivenditori, un K4U o un
  lettore Key 3 fisico, e i dump completi di `derek93`/`jaco-inforge`.
- Scartati: `tinyurl.com/Mykey3Win64bit` (rickroll), archivi `Coges Key.zip`/4shared (non
  pertinenti o vecchi MyKey potenzialmente bannanti), torrent e PDF spam.
- Brevetti Coges (7 famiglie): il piu' recente e' `EP3985588A1` "A payment support" (priorita'
  19/10/2020, PDF EPO letto): descrive supporto di pagamento con codice grafico/QR + tag RFID
  accoppiati, UID/serial e codice di sicurezza per accedere a una pagina web riservata; **non**
  descrive la cifratura Lock ID. Gli altri sono meccanici/monete/lettori; nessun brevetto Coges
  pubblica l'algoritmo crittografico.
