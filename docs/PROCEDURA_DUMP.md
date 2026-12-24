# Procedura di dump chiavi

Obiettivo: raccogliere dump completi (128 blocchi) di chiavi vecchie bloccate e di una chiave nuova, prima e dopo l'inserimento in macchinetta, per caratterizzare il formato Lock ID.

## Regole operative

- I dump contengono dati della chiave e dell'esercente: restano in `dumps/` (ignorata da git), mai committare dump o chiavi.
- Prima di ogni scrittura su tag: dump completo, patch offline, verifica con `decode-mikai --json`, poi scrittura con backup automatico.
- Su chiavi di terzi o in produzione: non scrivere; solo lettura.

## 1. Lettura chiavi vecchie (tutte bloccate)

Con ACR122U collegato (backend `pcsc`, nessun lettore virtuale attivo):

```bash
python mikav5.py info --backend pcsc
python mikav5.py dump --backend pcsc --blocks 0-127 --out dumps/vecchia_<id>
python mikav5.py parse --in dumps/vecchia_<id>.json
python mikav5.py decode-mikai --in dumps/vecchia_<id>.json
python mikav5.py decode-mikai --in dumps/vecchia_<id>.json --json > dumps/vecchia_<id>_analisi.json
```

In alternativa con Proxmark3:

```bash
python mikav5.py dump --backend pm3 --blocks 0-127 --out dumps/vecchia_<id>_pm3
```

oppure con libnfc (`srix-dump`):

```bash
python mikav5.py dump --backend libnfc --blocks 0-127 --out dumps/vecchia_<id>_libnfc
```

Ogni chiave vecchia va etichettata (id interno, data, sintomo mostrato dalla macchinetta: LED/bip/messaggio). Cio' che conta e' il blocco 5 (byte basso `0x7F` = marker Lock ID) e se il CRC credito legacy `0x21/0x25` e' valido o no.

A 128 blocchi conviene sempre leggere tutto: i blocchi `0x00-0x3F` sono quelli rilevanti per MyKey, `0x40-0x7F` servono a verificare blocchi bloccati/sistema.

## 2. Chiave nuova (da acquistare il 16/01/2027)

Sequenza tassativa:

1. **PRE**: appena ricevuta, PRIMA di qualsiasi inserimento in macchinetta:
   ```bash
   python mikav5.py dump --backend pcsc --blocks 0-127 --out dumps/nuova_pre
   python mikav5.py decode-mikai --in dumps/nuova_pre.json --json > dumps/nuova_pre_analisi.json
   ```
2. **MACCHINETTA**: inserire la chiave nella macchinetta una sola volta e registrare cosa mostra (credito iniziale, eventuale messaggio di attivazione). Non ricaricare/usare altre funzioni oltre a quella minima necessaria a far registrare la chiave.
3. **POST**: nuovo dump completo:
   ```bash
   python mikav5.py dump --backend pcsc --blocks 0-127 --out dumps/nuova_post
   python mikav5.py decode-mikai --in dumps/nuova_post.json --json > dumps/nuova_post_analisi.json
   ```
4. **DIFF**:
   ```bash
   python mikav5.py diff --a dumps/nuova_pre.json --b dumps/nuova_post.json
   ```
   Il diff isola i blocchi riscritti dal lettore/gestore: tipicamente OTP (`0x06`), Lock ID (`0x05`), key ID (`0x07/0x11/0x15`), campi credito (`0x21..0x27`), storico (`0x34..0x3B`), puntatore (`0x3C`) e il vendor (`0x18/0x19`).
5. Salvare anche `parse` e `checksum` del post per riferimento.

Se la chiave nuova viene rifiutata dalla macchinetta (la registrazione non va a buon fine), ripetere un dump e salvare comunque lo stato: e' il caso piu' informativo per capire cosa il lettore si aspetta.

## 3. Cosa analizzare

- confronto `0x18/0x19` pre/post: se il vendor cambia, la chiave di sessione legacy cambia di conseguenza;
- `0x06` (OTP) pre/post: verifica della formula `otp = (~bswap32(word)+1)`;
- `0x21/0x25` post: se il CRC legacy e' valido e il credito corrisponde a quello mostrato in macchinetta, il formato e' legacy anche dopo la registrazione; se non lo e', il lettore ha applicato il Lock ID;
- `0x05` byte basso: presenza di `0x7F`;
- `0x3C` e `0x34..0x3B`: verificare se il puntatore e' decodificabile con `keyid & 0xFFFFFF` e se lo storico contiene date/crediti coerenti;
- blocchi `0x0C..0x0F`, `0x1A..0x1F`, `0x22`, `0x24`, `0x26`, `0x28..0x33`, `0x3D..0x3F`: annotare i valori non `0xFF` perche' non mappati.
