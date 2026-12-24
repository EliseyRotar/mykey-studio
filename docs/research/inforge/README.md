# Corpus Inforge (scraping pubblico)

Contenuto (testo, tracciato in git):

- `threads_index.tsv`: elenco dei 135 thread (slug, post, pagine, titolo, URL).
- `corpus_all.md`: testo integrale dei post (3.241 post), con allegati elencati per post.

Dataset binari citati nella sintesi `../INFORGE_RICERCHE.md` (non committati per la regola `*.bin`/dump del repo; restano in locale e si riscaricano dagli allegati pubblici):

- brandlee, thread 585016 post 118: `test_chiavetta_C.zip` → 9 dump legacy (ST25TB04K UID `D00200334A0E0C72`, ricariche 5→10→20→50→100→200→20→10 cent) + output Mikai 1.0.
- Zavidos, thread 587360 post 28 e 32: `LockID dump Zavidos 20200225.zip` e `20200227.zip` → chiavette Lock ID (UID `D0021F66C91E2A9F` e `D0021F66C921F1DD`) con dump vergine + 9 ricariche note (A) / 3 dump (B) + output Mikai 2.0 beta1.
- juvann, thread 622141 post 3: `tearoff.txt` → patch Proxmark3 (ST25TB tearoff/write counter).
- marzietto, thread 585582 post 798: `Dai.zip` → `DaiOK.mkg` (16 byte) e `dai42cent.bin` (512 byte tutti 0x00).
- Elchavo96, thread 585582 post 45: `Chiave Blu/Gialla/Arancione/Rossa.txt` → 4 dump legacy completi con UID.

Note:

- I file `dump_C_*.ricar.txt` sono dump binari da 512 byte con estensione `.txt` (così erano nello zip originale).
- Lo scraping è stato fatto sulle pagine pubbliche dei thread (`/forum/threads/<slug>.<id>/` e `/page-N/`); la ricerca del forum richiede login e non è stata usata. Gli allegati sono stati scaricati dagli URL pubblici `/forum/attachments/...`.
- I thread sono stati selezionati dal `sitemap.php` di Inforge (129) più 6 thread da ricerca web; il corpus copre tutti i post di ciascun thread alla data dello scraping (dicembre 2026).
