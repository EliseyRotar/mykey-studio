# Lock ID: tentativi di crittanalisi e reverse engineering (dic 2026)

Obiettivo: ricostruire la cifratura Lock ID delle chiavette Coges MyKey
(SRIX4K/ST25TB04K) e capire se e' possibile forgiare il saldo senza firmware
Coges o hardware K4U/Key 3.

## Dati usati

- Zavidos A (thread Inforge 587360): UID `D0021F66C91E2A9F`, 11 dump
  (`a00` vergine + `a01`..`a10` con crediti 0/0/10/20/40/60/65/20/70/20/25 cent).
- Zavidos B: UID `D0021F66C921F1DD`, `b00` vergine, `b01` 0 cent, `b02` 10 cent.
- Altri 512 byte con marker `block 5` low byte `0x7F` (15 file unici totali):
  `keydump2.txt`, `Dump2.bin`, `dumb 99-99 - 1e-6f-1941.bin`.
- Parziale `derek93` (solo `0x00-0x2F`, UID `D0021F68B5D19227`).
- Brandlee legacy (9 ricariche note) e vettore selftest Proxmark3 per il formato
  legacy verificato.

## Struttura osservata

- Alla prima inserzione in distributore con Lock ID: `block 5` `FEFFFFFF` ->
  `FEFFFF7F`; riscrittura di `0x0A-0x0E`, `0x10-0x27`, `0x3F-0x56`,
  `0x6E-0x79`, `0x7C-0x7F`.
- A ogni ricarica cambiano solo: `block 6` (OTP), `0x10-0x17`, `0x20-0x27`,
  slot storico `0x34-0x3B`, puntatore `0x3C` (restano legacy in chiaro) e i
  blocchi `0x6E`, `0x6F`, `0x72`, `0x73` (16 byte).
- Legacy (brandlee): `0x20` e `0x22` restano costanti tra ricariche; `0x21` e
  `0x23`/`0x27` cambiano. Sotto Lock ID tutti i byte di `0x10-0x17` e
  `0x20-0x27` cambiano a ogni ricarica: compatibile con cifratura a blocchi da
  16 byte, con nonce/OTP per scrittura o con chaining piu' ampio; non con un
  semplice XOR a flusso fisso per byte.
- `dumb99` e' una conversione interrotta: restano legacy `0x12`, `0x16`,
  `0x18-0x1F`, `0x23`, `0x27` (e `0x20` passa CRC raw per coincidenza), mentre
  `0x10/0x11/0x14/0x15`, `0x20-0x22`, `0x24-0x26` sono gia' cambiati; `0x3F-0x56`
  e `0x6E-0x7F` pieni.
- `Dump2` e' ibrido: `0x23/0x27` sono una coppia legacy valida (credito
  precedente `0x0006EC` = 17,72 EUR), `0x28-0x2B` sono legacy-validi
  (`D6000001`, `B208DF00`, `B108DF00`, `D4000000`), `0x3C` punta allo slot 3;
  il resto e' cifrato.

## Test crittografici eseguiti (tutti negativi)

- `sk'` implicita assunta legacy: `raw ^ scramble(checksum(credito, blocco))`
  varia a ogni ricarica e differisce gia' tra `0x21` e `0x25`; non e' il formato
  legacy con un'altra `sk`.
- Relazioni tra copie `0x10/0x14`, `0x11/0x15`, `0x12/0x16`, `0x13/0x17`,
  `0x20/0x24`, `0x21/0x25`, `0x22/0x26`, `0x23/0x27`: XOR e decode(raw) senza
  struttura.
- Known plaintext su `0x18-0x1B`/`0x1C-0x1F` (plaintext legacy vendor identico
  tra A e B): AES/DES/Blowfish, ECB/CBC/CFB/OFB/CTR e vari IV (zero, blocchi
  statici, UID, chiavi hardcoded `147258...`/`78abbc...`), 510.121 KDF
  candidate derivate da UID/vendor/keyid/session key/master/OTP (SHA/MD5/
  BLAKE2/HMAC, concatenazioni, padding) e test di collisione A/B sui blocchi
  vendor: 0 hit.
- Chiavi candidate da tutte le finestre allineate 8/16/24/32 byte dei dump
  (per-tag e per-stato), incluse le 16 word statiche `0x6E-0x7F` e varianti
  reverse/word-swap/XOR UID: 0 hit.
- RC4 con chiavi da tutte le finestre del dump per stato contro il plaintext
  legacy ricostruito del record crediti: 0 hit.
- CRC32 / somma / XOR di ogni regione contigua contro i 16 byte dinamici
  `0x6E/0x6F/0x72/0x73`: nessuna relazione valida su tutti gli stati; nessun
  checksum semplice per byte nelle word cifrate.
- `C ^ plaintext_legacy` su a01 (vendor + backup `0x3F-0x56`): 48 word tutte
  diverse, nessuna relazione con i blocchi statici.

## KeyDBasePlus: cosa c'e' e cosa manca

- Classi K4U accertate: `70/71` = `TCmdAnlTRR/TRW24bitChkS`; `72/73` =
  `TCmdAnlTRR/TRW24bitChkSPrtz` (payload = ID campo + valore; nessuna chiave
  inviata dal PC); `68/69` = 32bit; `06/07` = raw read/write N byte.
- Le 4 chiamate a `CogesAES.dll` in KeyDBasePlus servono a leggere/scrivere
  6 blocchi da 16 byte nella memoria raw del K4U (opcodes `06`/`07`), cifrati
  con chiavi hardcoded `147258369abccba4545777788a5a532f` e
  `78abbcffe553427ffca312d5d5a34213`. Potrebbe essere configurazione o slot
  chiave del K4U: serve un dump EEPROM del K4U per leggerli.
- Il file `KeyDBasePlus.upd` (9.605 byte, entropia 7,98) non si decifra con le
  due chiavi AES sopra in ECB/CBC.
- Il DB `KeyDBasePlus.gdb` contiene 211 codici gestore offuscati a 8 byte.
  Analisi: `c_i = p_i XOR S_i(c_{i-1})` con S_i non lineare e diversa per
  posizione (verifica su 179 codici, 0 conflitti per posizione). Non e' una
  S-box standard/AES/CRC ne' una tabella presente nei binari; e' una cifratura
  catena custom Coges, ma non e' quella delle chiavette.
- Nessun firmware K4U/Key 3/Engine/Unica nei file locali, in Infovend
  (scaricati 808 e 694: solo Aeterna/Eureka/Lithos) o su SAT Coges.

## Fonti esterne e limiti

- Proxmark3 master: `parsemykey.c` identico a `docs/research/ref/parsemykey.c`,
  decodifica solo legacy + marker Lock ID.
- Brevetti Coges (7 famiglie, PDF EPO): tutti meccanici/monete/QR-RFID; nessuno
  descrive la cifratura Lock ID.
- PDF Telegram "Guida prox" = guida generica Mifare Classic 1K, non pertinente.
- Subagenti web/OSINT bloccati dal rate-limit del modello (deepseek-v4.1-flash)
  su contenuti di questo tipo.
- Dump Telegram Desktop trovati: 3 MyKey legacy (`hf-14b-...`, `SRIX4K_...`) e
  vari dump ATAC ST25TB04K (payload cifrato/firmato server-side), nessun Lock ID.

## Cosa serve per andare avanti

1. Dump completi 0-127 di Lock ID con UID e crediti noti (derek93/jaco/Telegram).
2. Esperimento controllato su distributore con Lock ID: dump vergine -> prima
   inserzione -> ricariche note -> dump; possibilmente con 2+ chiavette e
   stesso gestore.
3. Cattura seriale K4U <-> KeyDBasePlus durante lettura/scrittura di una chiave
   Lock ID (opcode 70-73) o dump EEPROM K4U.
4. Firmware: `06001vvv.cfu` (Unica/Engine), firmware K4U/Softkey, firmware
   lettore Key 3 (dump hardware o update).
5. Eventuale accesso SAT Coges o contatto tecnico con firmware/software.
