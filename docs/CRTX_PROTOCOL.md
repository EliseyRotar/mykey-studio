# Protocollo CRTX, contenitore CFU e contenitore CSE

Ricavato da `FlashManager.exe` 1.36 (1.3.6.422, Delphi 7 PE32) con Ghidra 12.2.
Binario e artefatti: `artifacts\opencode\kdb\from_user\downloads_coges\` (ignorata da git).
Tool Python: `artifacts\opencode\kdb\from_user\downloads_coges\analysis\crtx_tool.py`.

## 1. Trasporto seriale

- `TCRTXProtocol` crea una propria porta `TComPort` (CPortLib): **115200 8N1, nessun flow control**
  (la DFM di `TfrmCRTXUtility` conferma `BaudRate=br115200`, `Parity=prNone`,
  `StopBits=sbOneStopBit`, `DataBits=dbEight`, `COM3` come default).
- La porta si apre con `TCRTXProtocol.Connect(protocol, 'COGES')` (`0x004eb968`).
  Se l'autenticazione fallisce, `Connect` riprova fino a 10 volte.
- `Disconnect(protocol, resetFlag)` (`0x004eb710`):
  - `resetFlag = 0` -> comando `Exit`;
  - `resetFlag = 1` -> comando `Reset`.
- Il trasporto e' half-duplex a comandi: invio frame, attesa risposta con timeout e retry
  (valori per comando in tabella), polling della porta con callback `0x004e6048`.

## 2. Frame CRTX

Tutti i multi-byte sono **little-endian**. Il checksum e' un semplice **XOR di tutti i byte
precedenti** (intestazione + comando + lunghezza + payload).

### 2.1 Richiesta

```
03  <cmd>  <len>  <payload[len]>  <xor8>
```

- `03`: byte fisso di intestazione.
- `cmd`: codice comando (tabella sotto).
- `len`: numero di byte di payload (1 byte).
- `xor8`: XOR di `03 ^ cmd ^ len ^ payload[0] ^ ...`.

### 2.2 Comandi

| cmd | Nome | Payload | len | Timeout / retry | Note |
|---|---|---|---|---|---|
| `0xAB` | Authenticate | password ASCII (5 byte) | `05` | 250 ms / 1 | password hardcoded `COGES` |
| `0x01` | FlashErase | indirizzo LE32 | `04` | 2000 ms / 1 | cancella il blocco/settore che contiene l'indirizzo |
| `0x02` | FlashWrite | addr LE32 + `n` (1 byte) + `data[n]` | `n+5` | 500 ms / 3 | `1 <= n <= 0x30` (48 byte) |
| `0x03` | FlashRead | addr LE32 + `n` (1 byte) | `05` | 500 ms / 3 | `1 <= n <= 0xF0` (240 byte) |
| `0x00` | Exit | vuoto | `00` | 250 ms / 1 | |
| `0xAC` | Reset | vuoto | `00` | 250 ms / 1 | |

Esempi (indirizzo default `0x08020000`):

```
auth COGES : 03 AB 05 43 4F 47 45 53 F0
erase      : 03 01 04 00 00 02 08 0C
read 0xF0  : 03 03 05 00 00 02 08 F0 FF
write 4 B  : 03 02 09 00 00 02 08 04 01 02 03 04 02
exit       : 03 00 00 03
reset      : 03 AC 00 AF
```

### 2.3 Risposta

Il parser (`TCRTXCmd*` metodo virtuale `+0x08`, `0x004eaa20`) verifica prima che i primi due
byte della risposta coincidano con i primi due byte della richiesta (`03`, `cmd`), poi il
checksum.

- **ACK per tutti i comandi tranne Read** (`cmd` diverso da `03`):

```
03  <cmd>  <ack/status>  <xor8>      (lunghezza totale 4)
```

  Il parser controlla solo lunghezza e XOR; il byte 2 non viene ispezionato.
- **Read** (`cmd = 0x03`):

```
03  03  <N>  <data[N]>  <xor8>       (lunghezza totale N+4)
```

  `N` deve essere uguale al campo `n` della richiesta (byte 7 della richiesta, `request[7]`),
  altrimenti stato `0xCA`. Il payload dati e' `response[3 : 3+N]` e viene salvato in
  `TCRTXCmdFlashRead+0x38` (binario) e `+0x3C` (hex).
- `response[1] = 0xFF` (ramo "device refused", stato `0x65`) e' gestito dal parser ma non e'
  raggiungibile con i sei comandi sopra, perche' il byte 1 deve prima coincidere con la richiesta.

Stati interni rilevanti: `-3` attesa, `-1` timeout senza dati, `-2` timeout con dati parziali,
`0` successo, `0x65` device refused, `0xC9` checksum errato, `0xCA` lunghezza errata,
`0x12E` non connesso.

## 3. Operazioni di alto livello

### 3.1 Lettura flash (`ProtocolRead`, `0x004eb768`)

Legge `size` byte da `startAddr` a blocchi di massimo **0xF0** byte con comando `0x03`,
accodando i dati; invoca il callback di progresso. Un blocco oltre la fine usa la dimensione
residua.

### 3.2 Scrittura flash (`ProtocolWrite`, `0x004ebe04` -> `InternalWrite`, `0x004ec6e8`)

Parametri: `data`, `progress`, due flag `preserve` (read-modify-write dei bordi) e `verify`
(rilettura di confronto). Da `TfrmCRTXUtility` entrambi sono `1`.

1. Mappa l'intervallo richiesto sui **blocchi flash** del modello selezionato (vedi 3.4).
2. Per ogni blocco intersecato, se `preserve = 1`, legge dall'hardware prefisso e suffisso
   del blocco esterni all'intervallo richiesto (`ProtocolRead` interno) e li reinserisce
   nel buffer del blocco.
3. Esegue **Erase** (`cmd 0x01`) su ciascun blocco intersecato, usando l'indirizzo iniziale
   del blocco.
4. Scrive il contenuto del blocco con comandi **Write** (`cmd 0x02`) da massimo **0x30** byte.
   Se l'intero buffer del blocco e' composto da `0xFF` (o il blocco era gia' vuoto in erase),
   la scrittura viene saltata.
5. Se `verify = 1`, rilegge l'intervallo scritto e lo confronta con il dato originale
   (errore `0x130` se differisce).

`ProtocolErase` (`0x004ec334`) costruisce un buffer di `0xFF` lungo `size`, chiama
`InternalWrite` con modalita' erase (`2`) e `preserve=1`, e fa la verifica di rilettura se
richiesta. In pratica esegue gli Erase dei blocchi intersecati e salta le Write dei blocchi
tutti `0xFF`.

### 3.3 Identificazione (`0x004ec428` / `0x004ec470`)

- Legge **0x80 byte da `0x08000700`** (descrittore kernel) e verifica il magic `KRNL`/`BOOT`.
- Calcola l'indirizzo del blocco successivo (helper `0x004ed018`) e legge **0x44 byte**
  (descrittore applicazione), verificando il magic `CRTX`.
- Riempie `TCRTXInfo` (`TKernelDescriptor` + `TApplicationDescriptor`).

### 3.4 Mappa blocchi flash (`TMemoryBlocks`, `0x004f0e44`)

Scelta dal combo `cmbFlashMicro` (`00000500`, `00000600`, `00000800`):

- **`00000500`**: 127 blocchi da **0x800** byte a partire da `0x08000800`
  (`0x08000800..0x0803FFFF`).
- **`00000600`**:
  - 4 blocchi da 0x4000 a `0x08000000`,
  - 1 blocco da 0x10000 a `0x08010000`,
  - 7 blocchi da 0x20000 a `0x08020000` (fino a `0x080FFFFF`).
- **`00000800`**: nessun blocco (non configurato per la programmazione CRTX in questa build).

L'Erase CRTX viene inviato con l'indirizzo iniziale del blocco; il dispositivo cancella il
settore corrispondente.

## 4. Formato `.cfu` (COGES CRTX Updater)

Layout verificato su `05001156.cfu` (162.717 byte, Lithos Bill Validator).

### 4.1 Blocco Welcome (0x20 byte)

```
0x00  18 byte  "COGES CRTX UPDATER" (NUL padded fino a 0x20)
0x1F  u8       versione (es. 0x01)
```

### 4.2 Blocco Descriptor (letto dal file a 0x20; `len` = 0xBC)

```
0x00  u32 LE   lunghezza descriptor (0xBC, comprende se stessa)
0x04  4 byte   magic "CRTU"
0x08  u32 LE   versione/flags A (es. 0x00000500)
0x0C  u32 LE   versione/flags B (es. 0x00000100)
0x10  128 byte nome dispositivo (NUL padded, es. "Lithos Bill Validator")
0x90  u16 LE   anno in esadecimale (es. 0x07DF = 2015)
0x92  u8       mese in esadecimale (es. 0x0C = 12)
0x93  u8       giorno in esadecimale (es. 0x16 = 22)
0x94  u32 LE   numero moduli (es. 6)
0x98  u32 LE   checksum del file: somma semplice di tutti i byte del file con questi
               4 byte azzerati (mod 2^32); in FlashManager il campo viene formattato in
               8 cifre hex e confrontato con il valore calcolato
0x9C  32 byte  padding/riservato
```

### 4.3 Moduli (ripetuti per `module_count`)

Ogni modulo inizia subito dopo il descriptor; header di **0xDC** byte:

```
0x00  u32 LE   dimensione header (0xDC)
0x04  u32 LE   flag/tipo modulo (es. 2, 0x80000002, 3, 0x80000003, 1, 10)
0x08  u32 LE   gruppo/ordine (es. 2, 3, 1, 40)
0x0C  u32 LE   ID/versione modulo (es. 0x111 kernel, 0x104 bootloader, 0x156 applicazione)
0x10  u32 LE   lunghezza payload
0x14  u32 LE   checksum payload (calcolato sul payload ancora offuscato)
0x18  u32 LE   campo indirizzo/flag (es. 0x800, 0x10000, 0xF000)
0x1C  64 byte  nome file (NUL padded, es. "PF9500001_KernelLithos111.HEX")
0x5C  128 byte descrizione (NUL padded, es. "Lithos Kernel")
0xDC  ...      payload offuscato
```

- **Checksum modulo** (`0x004e8264`):
  `sum(((b << (b & 0x1F)) | b)) mod 2^32` su tutti i byte del payload **offuscato**.
- **Offuscamento payload** (`0x004e8484`):
  per `i = 0..len-1`:
  `plain[i] = ((enc[i] ^ TABLE[i & 0xF]) - (i & 0x7F)) & 0xFF`
  con `TABLE = A1 32 E3 14 85 56 F7 48 B9 2A 9B 6C DD 7E CF B5`.
  L'inverso e' `enc[i] = ((plain[i] + (i & 0x7F)) & 0xFF) ^ TABLE[i & 0xF]`.

Il modulo applicazione Lithos (`05001156.HEX`) deoffuscato inizia con il magic `CRTX`.
I moduli con flag `0x8000000n` sono la variante da 2048 byte affiancata al modulo principale
stesso nome/descrizione.

## 5. Formato `.cse` (CSE / Softkey)

Verificato su `firmware S0257004152.cse` (219.071 byte, Eureka SP Bill Validator, MB90F867).

### 5.1 Intestazione in chiaro

Prima del primo marker `--HEX(...)`:

```
-----------------------------------------------------
Descrizione=Eureka SP Bill Validator
Vers=0152
Checksum=D95D
CodiceSw=S0257004
Destinatario=Prodotto
TipoVersione=Speciale
-----------------------------------------------------
(riga vuota)
```

### 5.2 Sezioni e cifratura delle righe

Le sezioni sono introdotte da una riga in chiaro `--` + hex del nome:

| Marker esatto | Sezione (prima riga decifrata) |
|---|---|
| `--496E666F2046696C6520435345` | `[Info File CSE]` |
| `--446973706F73697469766F446973706F73697469766F` | `[Dispositivo]` |
| `--496E666F20536F66747761726520456D626564646564` | `[Info Software Embedded]` |
| `--506172616D6574726920534654506172616D6574726920534654` | `[Parametri SFT]` |
| `--536F66747761726520456D626564646564204D6963726F` | `[Software Embedded Micro]` |

Ogni riga dati e' cifrata e codificata in hex con chiave **rolling XOR** (chiave iniziale
`0x9102` per **ogni riga**):

```
per ogni coppia hex -> byte b:
    c = b ^ (key >> 8)
    output += c
    key = ((key + c) * 0xCE6D + 0x58BF) & 0xFFFF
```

La riga in chiaro risultante inizia con **due byte uguali** (contatore progressivo
`0x21..0x7F`, poi riparte da `0x21`; vale per tutte le righe dati della sezione, marker esclusi).
Il parser scarta i primi due byte e usa il resto come testo:

```
[Info File CSE]
Vers CSE=1.00
[Dispositivo]
Descrizione=...
IdProd=75
CodFM=10
CodSK=75
MicroProduttore=Fujitsu
MicroModello=MB90F867
ByPC=True
BySK=False
ByMP=True
AddressDataBlocks=0xFF0000
AddressReservedBlocks=
[Info Software Embedded]
Vers=0152
Checksum=D95D
SizeInSft=37506
CodiceSw=S0257004
CancTotale=True
Destinatario=Prodotto
TipoVersione=Speciale
Note=
[Software Embedded Micro]
FileName=S0257004152.mhx
S00A0000457572656B613266
S214FE8BA290010000880300010000000000010000A2
...
S804000001FA
```

La sezione `Software Embedded Micro` contiene un file **Motorola S-record** (S0, S2, S8/S9)
con indirizzi a 24 bit (`0xFE0000..0xFFFFE0` nel campione).

### 5.3 Checksum CSE

`Checksum` (es. `D95D`) e' la somma semplice di tutti i byte dell'immagine firmware sui
**blocchi del modello micro** definiti in `TInfoMicro` (`0x004c6920`), con riempimento `0xFF`
per gli indirizzi non coperti dagli S-record; viene preso il risultato modulo 65536 e
formattato in 4 cifre hex maiuscole.

Per `MB90F867` (tipo 2, Fujitsu, fill `0xFF`):

| Indirizzo | Dimensione |
|---|---|
| `0xFE0000` | `0x10000` |
| `0xFF0000` | `0x8000` |
| `0xFF8000` | `0x2000` |
| `0xFFA000` | `0x2000` |
| `0xFFC000` | `0x4000` |

Altri modelli Fujitsu/Hitachi/Renesas/TI sono mappati in `TInfoMicro` (`0x004c6920`,
tipi 1..15) e il tool include i modelli Fujitsu principali.

- `AddressDataBlocks`/`AddressReservedBlocks` marcano blocchi con tipo diverso da 2: nel
  calcolo del checksum quei blocchi contribuiscono con il byte di fill `0xFF` invece che
  con i byte del file.
- `SizeInSft` e' invece la dimensione calcolata dal convertitore SFT (`0x004d8644`/`0x004d851c`),
  non la semplice somma dei byte degli S-record (infatti `37506` != `36740`).

## 6. Note operative (`TfrmCRTXUtility` / FlashManager)

- Default DFM: `edtFlashComPort = COM3`, `cmpPort` 115200 8N1, nessun flow control,
  `edtFlashStartAddress = 0x08020000`, `edtFlashSize = 0x00020000`,
  `cmbFlashMicro` = `00000500` / `00000600` / `00000800`.
- `btnFlashOpenClick` chiama `TCRTXProtocol.Connect(protocol, 'COGES')`;
  `btnFlashCloseClick` chiama `Disconnect(protocol, cbxFlashReset.Checked)`.
- `btnFlashReadClick` -> `ProtocolRead(start, size)` e mostra hex/ascii;
  `btnFlashWriteClick` -> converte l'hex in binario e chiama `ProtocolWrite(data, preserve=1,
  verify=1, start)`; `btnFlashEraseClick` -> `ProtocolErase(start, size)`.
- La tab CRTX carica `.cfu` e `Save Binary` salva il payload del modulo selezionato
  (dopo la deoffuscazione); la tab HEX converte/salva file Intel HEX.
- La finestra CSE (`TfrmGestCSE`, `TGestioneFileCSE`) genera/decritta i `.cse` con lo
  schema della sezione 5; il checksum mostrato e' quello dei blocchi micro.

## 7. Tool

`analysis\crtx_tool.py` (in `downloads_coges`, fuori git):

```
python crtx_tool.py cfu-info file.cfu
python crtx_tool.py cfu-extract file.cfu outdir
python crtx_tool.py cse-info file.cse
python crtx_tool.py cse-extract file.cse outdir
python crtx_tool.py frame auth|erase|read|write|exit|reset [--addr ...] [--size ...] [--data HEX]
```

Il tool verifica checksum CFU/CSE sui due campioni in `downloads_coges` e stampa gli header
decodificati.
