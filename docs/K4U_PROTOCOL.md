# Protocollo K4U Analyzer ricavato da KeyDBasePlus 1.70

Fonti: decompilato con Ghidra 12.2 di `KeyDBasePlus.exe` (Delphi x86, PE32) e dei dati
`KeyDBasePlus.dll` (`resource`). Il terminale K4U Analyzer e' il dispositivo che esegue
fisicamente le operazioni sulle chiavette (SRIX4K/ST25TB04K, MyCard, CL, MIFARE, LEGIC);
KeyDBasePlus costruisce comandi seriali e ne interpreta le risposte.

## Trasporto (lato PC)

- Classi Delphi `TCmdAnl*` (unita' `UCmdAnl*`); le istanze si creano con `FUN_0056e330(PTR_PTR_vmt, 1)`
  e si eseguono con `FUN_0056ddec(Application, cmd)` / `FUN_005709ac(cmd)`.
- Ogni comando imposta: timeout (`FUN_0056e490`, 500/1000/3000 ms), stringa di comando a 2 cifre
  ASCII (`FUN_0056e450`) e payload testuale (`FUN_0056e464`).
- Le risposte sono stringhe che il comando taglia a partire dal 4o carattere
  (`FUN_00404ccc(resp, 3, len-2, out)`), quindi il frame ha un'intestazione e una coda (checksum)
  gestiti dal trasporto, non dal singolo comando.
- Il tratto seriale e' gestito da `CPortLib` (TurboPower Async Professional) e dal VCL; la
  comunicazione PC<->K4U avviene in modalita' "PC connect" (RS232, connettore lato K4U).

## Tabella comandi (opcode ASCII)

| Opcode | Classe | Descrizione / uso in KeyDBasePlus |
|---|---|---|
| `00` | TCmdAnlStato | stato terminale (timeout 1000 ms) |
| `02` | TCmdAnlCodiceGestore | codice gestore |
| `05` | TCmdAnlStatoEsteso | stato esteso (campi a offset 5,7,9,0xB,0xD,20 char, ecc.) |
| `06` | TCmdAnlMLRawRNByte | lettura raw di N byte (payload concatenato) |
| `07` | TCmdAnlMLRawWNByte | scrittura raw di N byte (timeout 1000 ms) |
| `30` | TCmdAnlCLR24bit_ChkS | lettura CL 24 bit con checksum |
| `31` | TCmdAnlCLW24bit_ChkS | scrittura CL 24 bit con checksum |
| `32` | TCmdAnlCLR24bit_ChkS_CrptH | lettura CL 24 bit checksum + hash crittografico |
| `33` | TCmdAnlCLW24bit_ChkS_Crpt | scrittura CL 24 bit checksum + cifratura |
| `62` | TCmdAnlSelezAreaCreditoD | selezione area credito |
| `67` | TCmdAnlDispositivo | tipo/dispositivo |
| `68` | TCmdAnlTRR32bit | lettura transponder (MyKey) 32 bit |
| `69` | TCmdAnlTRW32bit | scrittura transponder 32 bit |
| `70` | TCmdAnlTRR24bitChkS | lettura transponder 24 bit con checksum |
| `71` | TCmdAnlTRW24bitChkS | scrittura transponder 24 bit con checksum |
| `72` | TCmdAnlTRR24bitChkSPrtz | lettura transponder 24 bit ChkS "Prtz" (protezione) |
| `73` | TCmdAnlTRW24bitChkSPrtz | scrittura transponder 24 bit ChkS "Prtz" |
| `78` | TCmdAnlPassword | password analizzatore (timeout 3000 ms) |
| `79` | TCmdAnlLeggiIDGestore | lettura ID gestore |
| `80` | TCmdAnlCambioIDGestore | cambio ID gestore |
| `81` | TCmdAnlVelocitaSeriale | velocita' seriale (payload `00`/`01`) |

Classi `TCmdAnlTR*` = transponder MyKey (SRIX4K/ST25TB04K); `TCmdAnlCL*` = chiavi E.C.S. CL;
`MLRaw*` = accesso raw; `TR*24bit*Prtz` = variante "protetta" usata nel flusso di
lettura/scrittura dei record del supporto.

## Flussi applicativi

- Lettura supporto: `FUN_00573bd0` (sottotipi 2/3, comandi CL) e `FUN_00573eb0` (sottotipi 4/5,
  comandi TR/MyKey) leggono i campi in 32 stringhe (offset +4..+0x84 dell'oggetto supporto) tramite
  sequenze di comandi `68/70/72/30/32...`; `FUN_00575aa8`/`0x575e18` fanno la lettura CL.
- Scrittura: `FUN_00575290`/`0x5757d8` (CL) e `0x57e9a8`/`0x57ec78` (TR/CL) scrivono i campi con
  `69/71/73/31/33...`; i comandi `72/73` sono usati nel flusso normale insieme ai `70/71`.
- `TFRMENC` avverte che la scrittura puo' cifrare il supporto se sul K4U e' montato il lettore
  chiavi con crittografia attivata; e' il K4U (non KeyDBasePlus) a eseguire la cifratura.
- `TFRMGESTSUPP` legge/scrive i campi del supporto e il flag `SPT.FL_CIFR` ('Y'/'N').
- AES in `CogesAES.dll` (DCPcrypt): usato solo per 6 stringhe di configurazione dell'app con
  chiavi hardcoded, non per il protocollo K4U ne' per le chiavette.

## Aggiornamento firmware del K4U (dal manuale "Terminale K4U Analyzer rel. 3.2")

- Il K4U Analyzer ha un microprocessore con memoria Flash (U6) e due canali di aggiornamento:
  1. **Softkey / USB Softkey** (chiave di servizio E.C.S. CL): il firmware viene programmato sulla
     Softkey con `FlashManager`, poi la chiave inserita nel K4U in modalita' Stand Alone aggiorna il
     microprocessore. Il K4U mostra la versione software ("Stand Alone * x.y.zz ...") o "Error".
  2. **PC**: si apre il terminale, si collega un connettore **Modu2 10 vie al connettore J9** della
     scheda di controllo (cablaggio seriale con DB9 maschio + Molex 4 vie per alimentazione, schema
     a pag. 42 del manuale: +12V, Rx/Tx, GND), si avvia `FlashManager` sul PC, si attendono le
     operazioni, si scollega il Modu2 da J9 e si riavvia il K4U. Il connettore va tolto a fine
     aggiornamento per non entrare in modalita' programmazione durante l'uso normale.
- Non esiste un download pubblico del firmware K4U: e' distribuito tramite l'area tecnica Coges
  (login SAT) o Softkey. Per ottenerlo: dump della Flash U6 di un K4U fisico (programmatore su J9 /
  chip) oppure cattura del flashing tramite FlashManager.

## Note per il reverse del Lock ID

- Il comando `73` (`TRW24bitChkSPrtz`) e' il candidato principale per la scrittura della parte
  protetta del transponder; il `72` per la rilettura. I payload sono stringhe hex; nessuna chiave
  crittografica viene passata dal PC -> la chiave segreta e l'algoritmo risiedono nel firmware K4U
  (o nel modulo Flex Reader con crittografia).
- Per decodificare il formato dei frame completi (intestazione/checksum) servono una cattura
  seriale RS232 K4U<->PC o un dump del firmware del K4U / del lettore Flex Reader.

## Vedi anche: protocollo CRTX e firmware CFU/CSE

Il protocollo CRTX di `FlashManager` (comandi `0xAB/0x01/0x02/0x03/0x00/0xAC`, frame
`03 cmd len payload xor`, mappa blocchi flash, formato `.cfu` e cifratura `.cse`) e' descritto
in `docs/CRTX_PROTOCOL.md`. Non va confuso con il protocollo K4U/KeyDBasePlus di questo
documento: CRTX e' il canale di programmazione firmware dei dispositivi Coges compatibili
(es. validatori Lithos/Eureka), mentre K4U Analyzer usa i comandi ASCII sopra.
