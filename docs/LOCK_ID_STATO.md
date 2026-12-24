# Stato ricerca Lock ID

## Cosa e' noto (verificato)

Formato legacy MyKey (SRIX4K/ST25TB04K), ricostruito da `parsemykey.c` (Proxmark3) e libmikai e verificato con il vettore di selftest:

- scramble `encode_decode_block_mikai()` (involuzione);
- checksum blocco: `(0xFF - blockno - somma_nibble_low24) << 24 | word & 0xFFFFFF`;
- `otp = (~bswap32(block6) + 1) & 0xFFFFFFFF`;
- `vendor = ((decode(0x18) & 0xFFFF) << 16) | (decode(0x19) & 0xFFFF)`;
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

## Perche' e' bloccato

L'utente dispone solo di chiavi vecchie bloccate; il lettore ACR122U attuale e' rotto (nessun LED) e il sostituto e' in arrivo. La chiave nuova sara' acquistata dal 16/01/2027. Servono dump pre/post inserimento in macchinetta per ottenere esempi del formato Lock ID generati dal sistema.

## Esperimenti da fare appena disponibili i dump

1. `decode-mikai --json` su pre e post della chiave nuova; salvare entrambi gli output.
2. `diff --a pre --b post`: elencare tutti i blocchi cambiati.
3. Sui blocchi cambiati provare le stesse relazioni legacy (XOR con sk calcolata dal pre, XOR con keyid, CRC, scramble) per capire quale parte resta legacy e quale cambia.
4. Confrontare piu' chiavi bloccate note: verificare se il marker e' sempre `0x7F`, se `block 6` (OTP) e `0x18/0x19` seguono le formule legacy anche con Lock ID attivo.
5. Test di ipotesi su `0x21/0x25`: XOR con `sk` ottenuta da UID con vendor/OTP modificati, oppure con costanti del lettore; verificare CRC dopo decode.
6. Se disponibile un secondo lettore o Proxmark3, dump incrociati per escludere errori di lettura.

Fino ad allora `decode-mikai` segnala esplicitamente `LOCK ID ATTIVO` e `patch-credit` si rifiuta di operare su dump con credito legacy non valido.
