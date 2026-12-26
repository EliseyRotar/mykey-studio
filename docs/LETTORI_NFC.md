# Lettori NFC per Coges MyKey (SRIX4K / ST25TB04K)

Ricerca aggiornata al 26/12/2026. Fonti: datasheet e reference manual ACS, manuale
ST25TB04K, sorgenti libnfc/Proxmark3/Flipper, forum Inforge.

## Perche' "legge ISO14443B" non basta

Le MyKey usano **SRIX4K / ST25TB04K**: ISO/IEC 14443-2/-3 **Type B**, 13,56 MHz,
106 kbit/s, 128 blocchi x 4 byte (512 byte utente). Il chip **non risponde a REQB**:
usa i comandi proprietari `Initiate` (`06 00`), `Select` (`0E chip_id`), `Get_UID`
(`0B`), `Read_block` (`08 blk`), `Write_block` (`09 blk data[4]`), `Completion`
(`0F`). Serve un lettore che parli ISO14443-B2 SR raw oppure abbia pseudo-APDU
SRIX native. Gli smartphone con NFC integrato non rilevano ST25TB (polling Android
basato su REQB); funzionano solo via USB OTG con ACR122U/PN532.

`SRIX4K` e' il predecessore di `ST25TB04K`: stessa sequenza Initiate/Select/Read/Write
e stessa mappa 128x4 byte. I manuali ACS nominano SRIX4K/SRT512, non ST25TB04K:
la compatibilita' ST25TB04K e' un'inferenza forte ma va verificata su una chiavetta
spare.

## Classifica consigliata

| Categoria | Modello | Prezzo (dic 2026) | Note |
|---|---|---|---|
| **Miglior USB** | **ACS ACR1552U-M1 / -MF** | EUR 35-70 ($68 ACS Store) | SRI/SRIX documentato, `FF B0`/`FF D6`, escape polling, 848 kbps, antenna 50x40 mm, 70 mm, PC/SC, firmware aggiornabile. Supporto nativo in MyKey Killer. |
| **Miglior wireless** | **ACS ACR1555U** | EUR 55-110 ($74 ACS Store) | BLE 5.2 + USB-C + batteria 450 mAh, stesse pseudo-APDU SRIX4K; PC/SC BLE documentato solo Windows. Supporto nativo in MyKey Killer. |
| **Miglior avanzato (economico)** | **Proxmark3 Easy 512 KB Iceman** | EUR 80-91 | Stessi comandi `hf 14b` del RDV4: `info`, `rdbl`, `wrbl`, `dump`, `restore`, `view` (parser MyKey/COGES), `tearoff`. Antenna fissa, field 10-40 mm. |
| **Miglior overall / tearing / pro** | **Proxmark3 RDV4.01 + BlueShark** | EUR 330-381 + 99-115 | Antenna HF superiore e swappabile, `hf 14b tearoff` nativo, 256 KB flash, Bluetooth 2.0 + batteria 400 mAh. Costo ~EUR 430-500. |
| **Portatile consumer** | **Flipper Zero + app community** | EUR 179 | Legge ST25TB/SRIX4K stock; il firmware stock **non scrive** ST25TB. App `lupettohf/mykey` (modifica MyKey) e `SecLabz/flipper-zero-st25-lab` (write + tearoff). Antenna piccola, tearoff meno preciso. |

### Da evitare per questo scopo

- **ACR122U nuovo**: end-of-life dal 2021, moltissimi cloni difettosi. Se hai un
  originale funziona ancora con MyKey Killer (PN532 raw), ma non comprarlo nuovo.
- **ACR1252U**: `FF B0`/`FF D6` SRIX4K non documentati (solo `FF C2` raw da testare).
- **ACR1255U-J1**: sostituito dall'ACR1555U, nessuna pseudo-APDU SRIX4K documentata.
- **Identiv uTrust 3700 F / 4701 F**: dichiara SRIX4K ma API raw ISO14443B non
  documentata pubblicamente.
- **Sony RC-S300 / RC-S320**: ISO14443B standard o solo FeliCa, niente raw.
- **Chameleon Ultra stock**: solo ISO14443A.
- **Smartphone con NFC integrato**: non rileva ST25TB.
- **iCopy-X**: costoso, nessun flusso ST25TB/MyKey dedicato.

## Protocollo ACR1552U / ACR1555U (verificato sui reference manual ACS)

Reference manual: ACR1552U Series 1.09 (sez. 5.3.3, 6.1.6, 6.1.9, 6.2.1);
ACR1555U 2.02 (sez. 5.5.3, 6.1.6).

1. **Polling SRIX**: disabilitato di default (Byte 1 = `07h` = ISO14443A/B/FeliCa).
   Abilitarlo con escape command (SCardControl `SCARD_CTL_CODE(3500)`):
   `E0 00 01 20 02 47 05` -> risposta attesa `E1 00 00 00 02 47 05`.
   Su ACR1555U il bit SRI/SRIX richiede firmware >= 1.03.00.
2. **UID**: `FF CA 00 00 00` -> 8 byte UID (in MyKey Killer si sceglie l'ordine che
   inizia con `D0 02`, altrimenti si inverte come per Get_UID PN532).
3. **Lettura blocco**: `FF B0 00 <blk> 04` -> 4 byte + `90 00`
   (`blk` 0x00-0x7F; `FF` = system area).
4. **Scrittura blocco**: `FF D6 00 <blk> 04 <4 byte>` -> `90 00`; rileggere per
   verificare.
5. **Firmware**: `E0 00 00 18 00` -> `E1 00 00 00 <len> <ascii>`.
6. **ATR SRI**: `3B 8F 80 01 80 4F 0C A0 00 00 03 06 06 00 07 00 00 00 00 69`.

Attenzione: scrivere solo blocchi 0-127 con backup completo; non toccare a caso
blocchi OTP, contatori 5/6 o system area. Il blocco 6 a `00000000` rende la chiavetta
irrecuperabile. Su chiavette con Lock ID attivo il credito non e' decodificabile col
formato legacy.

## Implementazione in MyKey Killer

`PCSCCBackend` rileva dal nome del lettore se e' un **ACR1552U / ACR1555U** e usa il
percorso pseudo-APDU SRIX4K; per ACR122U resta il percorso PN532 raw. Se il polling
SRIX non e' attivo, la connessione viene aperta in DIRECT, inviato l'escape di
abilitazione, poi si riconnette al tag.

## Fonti principali

- ACS ACR1552U: https://www.acs.com.hk/en/products/575/acr1552u-usb-nfc-reader-iv/
  (Reference Manual 1.09: https://www.acs.com.hk/download-manual/13473/REF-ACR1552U-Series-1.09.pdf)
- ACS ACR1555U: https://www.acs.com.hk/en/products/622/acr1555u-secure-bluetooth%C2%AE-nfc-reader/
  (Reference Manual 2.02: https://www.acs.com.hk/download-manual/14203/REF-ACR1555U-2.02-EN.pdf)
- ACS ACR122U (EOL, cloni): https://www.acs.com.hk/en/products/3/acr122u-usb-nfc-reader
- ST25TB04K: https://www.st.com/en/nfc/st25tb04k.html
- Proxmark3 Iceman: https://github.com/RfidResearchGroup/proxmark3
  (`client/src/cmdhf14b.c`, `client/src/parsers/parsemykey.c`, `armsrc/Standalone/hf_st25_tearoff.c`)
- libnfc e `nfc-st25tb`: https://github.com/nfc-tools/libnfc/blob/master/examples/nfc-st25tb.c
- Flipper Zero: https://docs.flipper.net/zero/nfc/read ;
  https://github.com/lupettohf/mykey ; https://github.com/SecLabz/flipper-zero-st25-lab
- Inforge thread ACR1552U: https://www.inforge.net/forum/threads/coges-mykey-vergine-come-attivarla.624041
- Inforge thread tearoff/MyKey nuova gen: https://www.inforge.net/forum/threads/mykey-nuova-gen-%E2%80%93-lockid-attivo-tearing-riuscito-distributore-rifiuta-cerco-dump-pre-lockid-e-aiuto-tecnico.624835/
