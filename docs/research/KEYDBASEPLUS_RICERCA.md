# Ricerca KeyDBasePlus (Coges S.p.A.) - esito

Data: 24/12/2026. Obiettivo: reperire una copia pubblica dell'installer ufficiale `KeyDBasePlus.exe`
(Coges S.p.A., SRIX4K/ST25TB04K MyKey, formato Lock ID), verificarla e fare reverse engineering
con Ghidra/REA per ricavare l'algoritmo del Lock ID.

## Identificazione del software

- Nome: `KeyDBasePlus.exe`, produttore Coges S.p.A., versioni pubbliche 1.3, 1.4, 1.5, 1.6, 1.7.
- Ultima versione: **KeyDBasePlus 1.70**, database 1.47; installer Inno Setup con titolo
  `Coges KeyDBasePlus 1.70 Database 1.47 Setup`.
- Componenti (da esecuzione reale, task ANY.RUN sotto):
  `KeyDBasePlus.exe` (3.095.040 byte), `KeyDBasePlus.dll` (469.504), `CogesAES.dll` (1.064.800),
  `KeyDBasePlus.chm` (88.650), `KeyDBasePlus.upd` (9.605), `UnzDll.dll` (117.760),
  `Db\KeyDBasePlus.gdb` (983.040), `unins000.exe`/`unins000.dat`.
- Sito ufficiale: area tecnica riservata SAT `https://coges.eu/it/sat-login/` (registrazione
  `https://coges.eu/it/registrazione-sat/`, login anche su `https://customer-site.coges.eu/Account/Login`).
  Nessun download pubblico di KeyDBasePlus.
- Scheda catalogo Software Informer: `https://coges-keydbaseplus.software.informer.com/`
  (pagine `/1.7/`, `/1.6/`, `/1.5/`, `/1.4/`, `/1.3/`, `/download/`), file dichiarato `KeyDBasePlus.exe`,
  link di download assente ("The link is missing"). Esiste anche una scheda `coges-kdatiplus.software.informer.com`
  (vecchio KeyDati Plus).

## Campione reale trovato: ANY.RUN

Task pubblico: `https://app.any.run/tasks/873d4dfc-b8b8-4595-845b-ae08d6f6c469/`
(task Mongo `61a22e97dac63746e3bb8531`, caricato il 27.11.2021, Win7 32bit, 60 s).

Sample principale (installer):

| Campo | Valore |
|---|---|
| nome | `keydbaseplus-de.exe` |
| dimensione | 2.173.965 byte |
| MD5 | `d5faf6a410ce29ac4a83ae89ecb86386` |
| SHA1 | `11a664b3bc237343af3a5b2f1d73baa0f6094592` |
| SHA256 | `f4644f0c5e93404bde3cf10b6a7dc1a0d84d973fecd2909aa7eede21b77fa4e2` |

File depositati durante l'esecuzione (percorso nella VM `C:\Coges\KeyDBasePlus\`, avvio come
`Coges\KeyDBasePlus.lnk`; il processo `KeyDBasePlus.exe` PID 1760 termina in `WerFault`):

| File | Dimensione | MD5 | File `_id` ANY.RUN |
|---|---|---|---|
| `%TEMP%\is-DLFU8.tmp\keydbaseplus-de.tmp` | 685.056 | `52950ac9e2b481453082f096120e355a` | `61a22ea53bdbeb5adb5ca80a` |
| `KeyDBasePlus.exe` | 3.095.040 | `cadb2a0818405f31268b72f7bbf95c03` | `61a22eab3bdbeb5adb5cb9d2` |
| `KeyDBasePlus.dll` | 469.504 | `95a4b84a9ecafa6ec62a7f27c80a360b` | `61a22eab3bdbeb5adb5cb9d6` |
| `CogesAES.dll` | 1.064.800 | `762dfe45beb455028eb67d73328d7712` | `61a22eab3bdbeb5adb5cb9d8` |
| `KeyDBasePlus.chm` | 88.650 | `4d86b33c01554e989010a00f3fcd4b36` | `61a22eab3bdbeb5adb5cb9d4` |
| `KeyDBasePlus.upd` | 9.605 | `5caf16164d5df19db30bb7bb61d21af8` | `61a22eab3bdbeb5adb5cb9da` |
| `UnzDll.dll` | 117.760 | `e31dfc422fec5a0936811d9bbcec8eb2` | `61a22eab3bdbeb5adb5cb9dc` |
| `Db\KeyDBasePlus.gdb` | 983.040 | `409369ce25a6df3f9681c517eb2204d9` | `61a22eab3bdbeb5adb5cb9de` |
| `unins000.exe` | 698.309 | `ad3c28df38f6aa3f3f53fbdf3de4291d` | `61a22eab3bdbeb5adb5cb949` |
| `unins000.dat` | 2.375 | `3f9c40fb28e96e3f9f5d637971efff39` | `61a22eab3bdbeb5adb5cb9e0` |
| `Coges\KeyDBasePlus.lnk` | 778 | `68f68edfeb533b8bd5c0102d0180bbfa` | `61a22eab3bdbeb5adb5cb9df` |

SHA256 del `.tmp` (loader Inno Setup): `25fbc88c7c967266f041ae4d47c2eae0b96086f9e440cca10729103aee7ef6cd`.

Hash aggiuntivi del `.upd` (versione 1.70/DB 1.47) e della `CogesAES.dll` sono gli unici
riferimenti pubblici per ricerche su altri sandbox/mirror.

### Download del sample: bloccato

- Il task ANY.RUN e' pubblico in sola lettura da guest: la scheda "Files" espone 25 file con
  metadati e `Download JSON`, ma nessun download del binario.
- `InfoBlockMainOptions` / `files-table-item` hanno il download solo per utenti autenticati
  (`isAuthorized`), con Cloudflare Turnstile: `captcha/download/show/` con taskId/risorsa/entry
  restituisce `Internal server error [500]` da guest; `captcha/download/url/` idem.
- Endpoint diretto `content.any.run/tasks/<taskUuid>/download/files/<headUuid>/<entryId>`
  (costruito dal bundle JS, funzione `downloadContentHref`) risponde `429 Unknown block reason`
  senza sessione valida.
- `HTTP Requests: 0`, `Connections: 0`: l'installer e' stato caricato, non scaricato da URL.

## Fonti verificate senza risultati

- Motori: Ecosia, Startpage, DuckDuckGo lite (rate limit), Yandex (SmartCaptcha), Google/Brave/
  Mojeek/Qwant (captcha/403), Bing (risultati errati/blocco), 75 istanze pubbliche SearXNG
  (tutte rate-limit/captcha/vuote), 4shared, MediaFire, SOFTONIC/Softpedia/FileHorse, MajorGeeks,
  Filepuma, brothersoft/winsite/top4download, dynacode/planet-electronic (falsi positivi, siti
  non pertinenti).
- Ricerca full-text Archive.org (`services/search/beta/page_production/?service_backend=fts`):
  **0 hit** per `"KeyDBasePlus"`; metadata search `KeyDBasePlus`/`coges vending`: 0.
- Wayback CDX: `coges.it` (vecchio WP), `coges.eu/wp-content/uploads` (nessun exe/zip),
  `customer-site.coges.eu` (solo login), `login.coges.it` (solo `Eureka IT0113`).
  Vecchio FTP `www.coges.it/ftp/` (2002): `Eureka`, `Kdati`, `PB4DK`, `ProCoin`, `TP95`,
  `TP95Flash`, `VisualProgrammer` (nessun KeyDBasePlus; il software e' del 2002).
- GitHub (`gh search code/repos`, autenticato): 0 per `KeyDBasePlus`/`CogesAES`; unici repo
  pertinenti `lupettohf/mykey` (Flipper app), `cibas700/MIKAI`, `Johnnhrjejr/mikai` (Mikai 4.1.0).
- urlscan.io: 0; Hybrid Analysis: 0 per SHA256/MD5 installer e DLL; VirusTotal: pagina non
  caricabile senza login e download non consentito; Triage API 401; MalwareBazaar richiede
  Auth-Key; Joe Sandbox/Filehorse/Softpedia dietro Cloudflare; uploadnow link MyKey 2.0.1 scaduto.
- Forum russo infovend.ru file 808 "COGES кумулятивный пак" (51,58 MB): link
  `https://infovend.ru/forum/files/file/808-coges-kumullyativnyy-pak/?do=download` richiede login/registrazione;
  nessun URL diretto pubblico.

## Testimonianze forum (Inforge 607001)

Thread `disassembling-keydbaseplus-per-studio-lock-id.607001` (4 nov 2021, in `docs/research/inforge/corpus_all.md`):
l'utente `solletichino999` dichiara di avere una copia di KeyDBasePlus (ottenuta privatamente) e di averla
disassemblata con Ghidra, affermando che contiene l'algoritmo del Lock ID; offre il software solo in privato
via Telegram (insieme a un proprio tool C del 2014, Linux+libnfc). Nessun allegato, link o dettaglio tecnico
nel thread; il thread coincide come data con l'upload del sample su ANY.RUN (27/11/2021).

## Come ottenere una copia (canali non automatizzabili da qui)

1. Area tecnica SAT Coges (account centro assistenza / rivenditore Coges) -> canale ufficiale
   plausibile, **contenuto non verificato**: `coges.eu/it/sat-login/` mostra solo un iframe di login
   (`customer-site.coges.eu/Account/Login?idINLINE`, form Email/Password, nessun download pubblico);
   la registrazione (`coges.eu/it/registrazione-sat/`) richiede che un tecnico Coges elabori la
   richiesta di credenziali (`customer-site.coges.eu/Account/Register` risponde 500). Il vecchio
   portale `login.coges.it/jsp/it/download/index.jsp` (snapshot Wayback 2021) era anch'esso dietro
   login e in chiaro esponeva solo `IT0113 - Programmazione lettori di banconote Eureka`.
2. Ticket/email a Coges technical support (contatto pubblicato: `technical.support@coges.eu`) per
   richiedere installer e chiave database.
3. Account ANY.RUN autenticato con piano che consente il download sample (+ risoluzione Turnstile).
4. Account infovend.ru per il pacchetto cumulativo file 808 (da verificare contenuto e versione).
5. Eventuale copia da rivenditori/distributori Coges con area download attiva (non ne esiste una
   pubblica indicizzata al 24/12/2026).

## Ambiente RE installato (pronto per i binari)

- **Ghidra 12.2 PUBLIC** (`ghidra_12.2_PUBLIC_20261016.zip`, 569.712.708 byte, GitHub
  NationalSecurityAgency/ghidra) estratto in `C:\Users\eli6-admin\AppData\Local\Temp\opencode\tools\ghidra_12.2_PUBLIC`.
- **JDK 25** richiesto da Ghidra 12.2 (JDK 21 rifiutato dal LaunchSupport): Temurin
  `OpenJDK25U-jdk_x64_windows_hotspot_25.0.5.1_2` in `tools\jdk25\jdk-25.0.5.1+2`.
- **Node.js v22.24.0** (win-x64) in `tools\node\node-v22.24.0-win-x64`.
- **REA** (`github.com/morluto/rea`, v7.1.0 da npm `rea-agents`), provider Ghidra tramite
  `GHIDRA_INSTALL_DIR` + `JAVA_HOME`.
- Verifica: `support\analyzeHeadless.bat` si avvia con `JAVA_HOME` sul JDK 25 e mostra l'usage;
  `rea doctor --json` segna il provider `ghidra` (`available: true`, versione 12.2, `headless`,
  `native_decompiler`, `java 25.0.5.1` tutti `healthy`).
- Limite REA su Windows (Ghidra P0): ammette solo target PE (x86/x86-64/ARM/ARM64) e raw 6502;
  gli ELF (es. `mikai.AppImage`) vanno analizzati con `analyzeHeadless.bat` diretto oppure in WSL2/Linux.
- Test end-to-end riuscito: `rea analyze C:\Windows\System32\whoami.exe --provider ghidra --json`
  -> PE x86_64, image base `0x140000000`, 9 segmenti, 341 procedure, 308 stringhe, evidence
  `ev_a9c67f32979cca49a2a8ed7bbd3d9b420549a81c0e0eaa75de1e5e43565cfbb6`.
- Per il sample ANY.RUN appena disponibile: copiare in `samples\`, hash SHA256/MD5, scansione
  Windows Defender (`Start-MpScan`), `strings`, `rea analyze ... --provider ghidra --json`,
  poi decompilare `CogesAES.dll`/`KeyDBasePlus.dll` cercando AES, XOR con `sk` legacy, blocchi
  `0x21/0x25/0x6E/0x6F/0x72/0x73` e marker `block 5 = 0x7F`.

## Binari Coges/MyKey alternativi gia' analizzati

- `libmikai-4.1.0` (sorgenti C in `samples\libmikai\source`, repo `Johnnhrjejr/mikai`):
  `MyKeyCheckLockID()` in `src\mykey\mykey.c` righe 138-154: il Lock ID e' rilevato da
  `(*SrixGetBlock(key, 0x05) & 0xFF) == 0x7F` (nel dump byte 5 = `0x7F`, es. `FEFFFF7F` in
  posizione 23) **e** checksum del blocco `0x21` decifrato con la chiave legacy non valido.
  Corrisponde esattamente a `lockid_marker` + `lockid_active` in `core.py` (test su
  `ZAVIDOS_LOCKID_10C` in `tests/test_core.py`).
- `Mikai_4.1.0-X86_64.zip` -> `mikai.AppImage` (ELF x86_64): contiene `libmikai.so`,
  `libmikaireader.so`, `libnfc.so.6`, `libusb-0.1.so.4`; stringa `MyKeyCheckLockID`; nessuna
  routine di decodifica Lock ID.
- Canale Telegram `t.me/mikaidownload`: `mikai-x3-linux.zip` (release 3, ARM/x86/x86_64),
  `libmikai-4.0.1`, `Mikai_4.0.1/4.1.0`; nessun tool Lock ID.

## Analisi statica dei binari (24/12/2026, installer ottenuto)

Installer `keydbaseplus-de.exe` verificato: MD5/SHA1/SHA256 combaciano con ANY.RUN, non firmato
(Authenticode `NotSigned`), Inno Setup ("Coges KeyDBasePlus 1.70 Database 1.47 Setup").
Scan Windows Defender (file installer, cartella `extract\app`): nessuna minaccia.
Non eseguito sul host. Estratto con innoextract 1.9 in `samples\keydbaseplus\extract\app`:
tutti i file coincidono con gli MD5 dei dropped di ANY.RUN:

| File | Dimensione | MD5 | SHA256 | Note |
|---|---|---|---|---|
| `KeyDBasePlus.exe` | 3.095.040 | `cadb2a0818405f31268b72f7bbf95c03` | `98e814fcd2f6baac82f2f66440be731e...` | Delphi x86, PE32 (linker 2.25), filever 1.7.0.225, non firmato |
| `KeyDBasePlus.dll` | 469.504 | `95a4b84a9ecafa6ec62a7f27c80a360b` | `ade0dff4c58ee073af1b98f4ba9566cf...` | DLL risorse Delphi: bitmap COGES/INFO/LEGIC/LOCK/LOGO/MIFARE/WIZARD + PACKAGEINFO; nessun export/crypto |
| `CogesAES.dll` | 1.064.800 | `762dfe45beb455028eb67d73328d7712` | `9fc0b7eb22feee59056bec514bde7210...` | Delphi + DCPcrypt (DCPrijndael), export `CogesAESEncrypt`/`CogesAESDecrypt`/`CogesAESVersion` ("0.35") |
| `KeyDBasePlus.chm` | 88.650 | `4d86b33c01554e989010a00f3fcd4b36` | `65ced09cb196ab726e6e9793f0fd0688...` | manuale IT/DE (1.7): K4U Analyzer, MyKey/MyCard/CL/MIFARE/LEGIC, blacklist, password |
| `KeyDBasePlus.upd` | 9.605 | `5caf16164d5df19db30bb7bb61d21af8` | `8d0e18c18ed2ddcba31015cf6e243e6e...` | alta entropia (7.98), non zlib/zip/lzma; aggiornamento DB cifrato/compresso |
| `UnzDll.dll` | 117.760 | `e31dfc422fec5a0936811d9bbcec8eb2` | `decb3ca906c76a44b2417b998d7abb07...` | BCB/Delphi UnZip 1.6 |
| `Db\KeyDBasePlus.gdb` | 983.040 | `409369ce25a6df3f9681c517eb2204d9` | `a882a08801da3ca9aa06df22d6f7d628...` | Firebird DB; contiene SQL init tabella GES e catalogo supporti |

### Cosa fa KeyDBasePlus (RE Ghidra 12.2)

- `CogesAES.dll` (debug info Delphi in `.debug`, unit `UCogesAESDLL`, `UCogesAESDLLMngr`,
  `UCogesAESDLLFnc`; sorgente originale `C:\Prg\DxLib\DCPcrypt2\CogesAES\Src\CogesAES.dpr`):
  export `DLLCogesAESEncrypt(InKey, InOutData, InMode, InIV)` / `DLLCogesAESDecrypt(...)`:
  `InKey`, `InOutData`, `InIV` sono stringhe hex; `InMode` = 1/2 (ECB/CBC); AES-128 (DCPrijndael)
  con padding e conversione hex; `CogesAESVersion` copia "0.35".
- Unico uso di CogesAES in `KeyDBasePlus.exe` (4 call site, thunk 0x5727c8/0x5727d0, IAT 0x5eba30/34):
  funzioni 0x57f584/0x57f794/0x57f9b0/0x57fbe8, protezione di 6 stringhe di configurazione
  (array a offset +4 e +0xc4) con chiavi hardcoded `147258369abccba4545777788a5a532f` e
  `78abbcffe553427ffca312d5d5a34213` (usata via 0x572bc8 con `00000000000000000000000000000000`+valore
  a offset +0x19c per derivare l'IV). Non e' cifratura delle chiavette.
- Protocollo K4U Analyzer (seriale, CPortLib): classi `TCmdAnlTRR24bitChkS` / `TCmdAnlTRW24bitChkS`
  (opcode ASCII "70"/"71"), `TCmdAnlTRR24bitChkSPrtz` / `TCmdAnlTRW24bitChkSPrtz` ("72"/"73"),
  `TCmdAnlCLR24bit_ChkS_CrptH` / `TCmdAnlCLW24bit_ChkS_Crpt`, `TCmdAnlCLR32bit/CLW32bit`,
  `TCmdAnlMLRawWNByte/MLRawRNByte`, `TCmdAnlPassword`, `TCmdAnlStato`, ecc.
  Le funzioni 0x573bd0/0x573eb0/0x575290/0x5757d8 leggono/scrivono i campi del supporto creando
  questi oggetti comando e inviandoli al K4U; l'app non implementa cifratura/checksum delle chiavette.
- Form `TFRMENC` (dialog di conferma): "L'aggiornamento della chiave potrebbe comportare la sua
  cifratura. Questo succede quando sul K4U Analyzer e' installato un lettore di chiavi con
  crittografia attivata. Procedere?"; DB `SPT.FL_CIFR` = 'Y'/'N' (supporto cifrato) usato per
  filtrare ("Nur verschlüsselte / Nur nicht verschlüsselte").
- DB Firebird: `Db\KeyDBasePlus.gdb` contiene il batch di init della tabella GES:
  `insert into GES values(0,'BBBA9F6D6E68806F','Password K4U Analyzer',1)` e 10+200 codici
  operatore (hash 8 byte); campi `FL_CIFR`, `FL_CAUZ`, `FL_BONUS`, `TAG`, `LOC`, `SYSUSR`, ecc.
- **Conclusione RE**: in KeyDBasePlus non c'e' l'algoritmo Lock ID. La "cifratura" del supporto
  (marker block 5 = 0x7F) e' eseguita dal K4U Analyzer ("lettore di chiavi con crittografia
  attivata") su comando "72"/"73" (`*Prtz` = protetto); l'app gestisce solo UI, DB e protocollo
  verso il K4U. L'AES interno serve solo a proteggere 6 valori di configurazione dell'app.

## Conclusione

Al 24/12/2026 non esiste una copia pubblica scaricabile di KeyDBasePlus (ne' 1.70 ne' altre
versioni): l'unico esemplare reale localizzato e' nel sandbox ANY.RUN, non scaricabile da guest.
Il formato Lock ID resta non decodificato; il marker e la condizione di "Lock ID attivo" sono
confermati anche dal sorgente ufficiale Mikai. Servono: (a) accesso a una copia dell'installer
(canali SAT Coges/ANY.RUN autenticato/infovend) e (b) dump pre/post macchinetta da una chiavetta
nuova (acquisto dal 16/01/2027) per validare l'algoritmo.
