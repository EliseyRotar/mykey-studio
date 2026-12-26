"""CLI interna di MyKey Killer: stessi sottocomandi di mikav5 v5.x."""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import pathlib
import struct

from .backends import BackendError, TagBackend, open_backend, read_full_dump
from .core import (
    CHECK_ALGOS,
    CREDIT_ENCODINGS,
    VERSION,
    Dump,
    annotate_block,
    apply_plan_to_dump,
    blocks_from_arg,
    brute_checksum,
    cents_to_eur,
    collect_blocks,
    decode_credit,
    eprint,
    hx,
    infer_uid,
    le_u32,
    load_dump,
    mikai_analyze,
    mikai_plan_credit,
    now_iso,
    parse_dump,
    parse_hex,
    read_location,
    role_for,
    run_selftest,
    save_dump,
)

# ------------------------- high level ops -------------------------


def print_map_table(d: Dump | None = None) -> None:
    print("BLOCCO | HEX      | RUOLO                 | CONF      | NOTE")
    print("-------|----------|-----------------------|-----------|-----")
    indices = sorted(d.blocks.keys()) if d else list(range(32))
    for i in indices:
        role, conf, note = role_for(i)
        data_hex = d.blocks[i] if (d and i in d.blocks) else "--------"
        extra = ""
        if d and i in d.blocks:
            extra = annotate_block(i, d.block_bytes(i), d)
        full_note = note + ((" | " + extra) if extra else "")
        print(f"{i:03d}    | {data_hex:<8} | {role:<21} | {conf:<9} | {full_note}")


def print_plan(plan: dict) -> None:
    print(
        f"PATCH CREDITO LEGACY: {plan['old_credit_cents']} -> {plan['new_credit_cents']} cent "
        f"({plan['old_credit_eur']} -> {plan['new_credit_eur']})"
    )
    print(f"  uid={plan['uid']} session_key={plan['session_key']} slot={plan['slot']} data={plan['date']}")
    print("  BLOCCO | OLD      | NEW")
    for ch in plan["changes"]:
        print(f"  0x{ch['block']:02X}   | {ch['old']:<8} | {ch['new']}")


def ensure_backup(backend: TagBackend, out_dir: pathlib.Path, label: str, blocks: list[int]) -> pathlib.Path:
    d = read_full_dump(backend, blocks, echo=False)
    if d.uid == "UNKNOWN" and 0 in d.blocks and 1 in d.blocks:
        d.uid = infer_uid(d)
    ts = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
    base = out_dir / f"{label}_{d.uid}_{ts}"
    jp, _ = save_dump(d, base)
    eprint(f"[backup] salvato {jp}")
    return jp


def verify_uid_match(backend: TagBackend, expected_uid: str) -> None:
    got = backend.get_uid().upper()
    exp = expected_uid.upper()
    if exp not in ("UNKNOWN", "", "FFFFFFFFFFFFFFFF") and got != exp:
        raise BackendError(f"UID mismatch: atteso {exp} letto {got}. Interrompo per sicurezza.")


def pre_write_integrity(backend: TagBackend, dump: Dump, blocks_to_write: list[int]) -> dict:
    result: dict = {"ok": True, "warnings": [], "errors": []}
    try:
        tag_uid = backend.get_uid().upper()
    except Exception as ex:
        result["warnings"].append(f"uid_read_failed: {ex}")
        tag_uid = "UNKNOWN"
    if dump.uid.upper() not in ("UNKNOWN", "") and tag_uid != "UNKNOWN" and tag_uid != dump.uid.upper():
        result["ok"] = False
        result["errors"].append(f"uid_mismatch expected={dump.uid} got={tag_uid}")
    for b in blocks_to_write:
        try:
            cur = backend.read_block(b)
        except Exception as ex:
            result["ok"] = False
            result["errors"].append(f"block_{b}_unreadable: {ex}")
            continue
        if b in dump.blocks and cur.hex().upper() != dump.blocks[b].upper():
            result["warnings"].append(
                f"block_{b}_differs_from_dump current={cur.hex().upper()} dump={dump.blocks[b]}"
            )
    sample = [i for i in sorted(dump.blocks.keys()) if i not in blocks_to_write][:8]
    for b in sample:
        try:
            cur = backend.read_block(b)
            if cur.hex().upper() != dump.blocks[b].upper():
                result["warnings"].append(
                    f"non_target_block_{b}_differs current={cur.hex().upper()} dump={dump.blocks[b]}"
                )
        except Exception as ex:
            result["warnings"].append(f"non_target_block_{b}_read_error: {ex}")
    matches = brute_checksum(dump, algo_filter="auto")
    ok_matches = [m for m in matches if m.startswith("[OK]")]
    result["checksum_ok_matches"] = len(ok_matches)
    if ok_matches:
        result["warnings"].append(f"checksum_candidates_found={len(ok_matches)} (ricalcolare dopo write)")
    return result


def cmd_dump(args: argparse.Namespace) -> int:
    backend = open_backend(args)
    try:
        blocks = blocks_from_arg(args.blocks)
        eprint(f"[dump] backend={args.backend} blocks={len(blocks)}")
        d = read_full_dump(backend, blocks, chip=args.chip)
        if d.uid == "UNKNOWN" and 0 in d.blocks and 1 in d.blocks:
            d.uid = infer_uid(d)
        out_base = pathlib.Path(args.out)
        jp, bp = save_dump(d, out_base)
        eprint(f"[dump] UID={d.uid}")
        eprint(f"[dump] JSON: {jp}")
        eprint(f"[dump] BIN : {bp}")
        eprint(f"[dump] blocchi letti: {len(d.blocks)}/{len(blocks)} errori={len(d.meta.get('errors', {}))}")
        return 0 if d.blocks else 2
    finally:
        backend.close()


def cmd_parse(args: argparse.Namespace) -> int:
    d = load_dump(pathlib.Path(args.input))
    d.uid = infer_uid(d) if d.uid == "UNKNOWN" else d.uid
    print(f"UID: {d.uid}")
    print(f"CHIP: {d.chip}")
    print(f"BLOCCHI: {len(d.blocks)}")
    print()
    recs = parse_dump(d)
    print("BLOCCO | HEX      | LE_u32       | INV_LE_u32   | RUOLO                 | CONF      | NOTE")
    print("-------|----------|--------------|--------------|-----------------------|-----------|-----")
    for r in recs:
        b = r.data
        le = le_u32(b)
        inv = 0xFFFFFFFF - le
        print(f"{r.index:03d}    | {r.data_hex:<8} | {le:12} | {inv:12} | {r.role:<21} | {r.confidence:<9} | {r.note}")
    print()
    print("NOTA: block 0x05 = LOCK ID (byte basso 0x7F = Lock ID attivo), block 0x06 = contatore OTP;")
    print("      il credito MyKey non e' in chiaro in block 5/6: vedi formato legacy 0x21/0x25 sotto.")
    an = mikai_analyze(d)
    print()
    if an.get("available"):
        print("FORMATO LEGACY MIKAI:")
        print(f"  uid={an['uid_int']} source={an['uid_source']} keyid={an.get('keyid')} keyid_ok={an.get('keyid_ok')}")
        print(
            f"  otp={an['otp']} vendor={an['vendor']} vendor_reset={an['vendor_reset']} "
            f"vendor_mirror_ok={an.get('vendor_mirror_ok')}"
        )
        print(f"  session_key={an['session_key']}")
        if an["credit_ok"]:
            print(
                f"  credito 0x21/0x25={an['credit_cents']} cent ({an['credit_eur']}) "
                f"da {an['credit_source']} mismatch={an['credit_mismatch']}"
            )
        else:
            print(f"  credito 0x21/0x25: CRC NON VALIDO (raw 0x21={an['credit_0x21']['raw']})")
        if an["prev_cents"] is not None:
            print(f"  credito precedente 0x23/0x27={an['prev_cents']} cent ({an['prev_eur']})")
        print(f"  lockid_marker={an['lockid_marker']} lockid_active={an['lockid_active']}")
        if an["block_checks"]:
            bc = an["block_checks"]
            print(f"  checksum blocchi app: {bc['ok']}/{bc['total']}")
        print(f"  VERDETTO: {an['verdict']}")
    else:
        print(f"FORMATO LEGACY MIKAI: non disponibile ({an.get('note')})")
    return 0


def cmd_checksum(args: argparse.Namespace) -> int:
    d = load_dump(pathlib.Path(args.input))
    algo = args.algo
    print(f"UID: {d.uid}")
    print(f"Bruteforce checksum: algo={algo}")
    matches = brute_checksum(d, algo_filter=None if algo == "auto" else algo)
    ok = [m for m in matches if m.startswith("[OK]")]
    selfm = [m for m in matches if m.startswith("[SELF]")]
    print(f"Match totali: {len(matches)} (OK={len(ok)} SELF={len(selfm)})")
    print()
    print("== MATCH OK (checksum fuori dalla finestra) ==")
    for m in ok[:200]:
        print(m)
    if not ok:
        print("(nessuno)")
    print()
    print("== MATCH SELF (checksum dentro la finestra, meno affidabili) ==")
    for m in selfm[:80]:
        print(m)
    if not selfm:
        print("(nessuno)")
    if args.verify_block is not None:
        blk = args.verify_block
        where = args.verify_where
        size = args.verify_size
        endian = args.verify_endian
        if not (0 <= blk < 128):
            raise ValueError(f"--verify-block fuori range 0..127: {blk}")
        if where == "full" and (size != 4 or endian not in ("le32", "be32")):
            raise ValueError("--verify-where full richiede --verify-size 4 e --verify-endian le32|be32")
        if where in ("low16", "high16") and (size != 2 or endian not in ("le16", "be16")):
            raise ValueError(f"--verify-where {where} richiede --verify-size 2 e --verify-endian le16|be16")
        if where.startswith("byte") and (size != 1 or endian != "u8"):
            raise ValueError(f"--verify-where {where} richiede --verify-size 1 e --verify-endian u8")
        if blk not in d.blocks:
            raise ValueError(f"blocco {blk} assente nel dump")
        indices = blocks_from_arg(args.window)
        missing = [i for i in indices if i not in d.blocks]
        if missing:
            raise ValueError(f"blocchi della finestra assenti nel dump: {missing[:8]}")
        name = args.algo if args.algo != "auto" else "sum16_le"
        if name not in CHECK_ALGOS:
            print(f"Algo sconosciuto: {name}")
            return 2
        window = collect_blocks(d, indices)
        val = CHECK_ALGOS[name](window) & ((1 << (size * 8)) - 1)
        got = read_location(d.block_bytes(blk), where, size, endian)
        print()
        print(f"VERIFY: algo={name} window={indices} block={blk} where={where} size={size} endian={endian}")
        print(f"  computed=0x{val:X} stored=0x{got:X} match={val == got}")
        return 0 if val == got else 1
    if args.report:
        rp = pathlib.Path(args.report)
        rp.parent.mkdir(parents=True, exist_ok=True)
        report = {
            "uid": d.uid,
            "timestamp": now_iso(),
            "algo": algo,
            "ok_matches": ok,
            "self_matches": selfm[:200],
            "total": len(matches),
        }
        rp.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"\nReport salvato: {rp}")
    return 0


def cmd_diff(args: argparse.Namespace) -> int:
    a = load_dump(pathlib.Path(args.a))
    b = load_dump(pathlib.Path(args.b))
    keys = sorted(set(a.blocks) | set(b.blocks))
    print(f"A: {args.a} UID={a.uid}")
    print(f"B: {args.b} UID={b.uid}")
    print()
    print("BLOCCO | A        | B        | DELTA")
    print("-------|----------|----------|------")
    changes = 0
    for k in keys:
        va = a.blocks.get(k, "--------")
        vb = b.blocks.get(k, "--------")
        if va != vb:
            changes += 1
            delta = ""
            if va != "--------" and vb != "--------":
                ba = parse_hex(va)
                bb = parse_hex(vb)
                delta = f"xor={bytes(x ^ y for x, y in zip(ba, bb)).hex().upper()} le_a={le_u32(ba)} le_b={le_u32(bb)}"
            print(f"{k:03d}    | {va:<8} | {vb:<8} | {delta}")
    print()
    print(f"Blocchi diversi: {changes}")
    return 0


def cmd_write(args: argparse.Namespace) -> int:
    backend = open_backend(args)
    try:
        block = args.block
        if block is None:
            raise SystemExit("--block richiesto")
        if args.value_hex is None and args.credit is None:
            raise SystemExit("specificare --hex oppure --credit")
        if not (0 <= block < 128):
            raise ValueError(f"--block fuori range 0..127: {block}")
        if args.value_hex is not None:
            data = parse_hex(args.value_hex)
        else:
            enc = args.encoding
            if enc not in CREDIT_ENCODINGS:
                raise SystemExit(f"encoding sconosciuto: {enc}. Validi: {list(CREDIT_ENCODINGS)}")
            data = CREDIT_ENCODINGS[enc](int(args.credit))
        if len(data) != 4:
            raise SystemExit(f"il valore deve essere 4 byte, ottenuto {len(data)}")
        print(f"[write] target block={block} data={data.hex().upper()} backend={args.backend} dry_run={args.dry_run}")

        ref = load_dump(pathlib.Path(args.ref)) if args.ref else None
        if ref:
            # controllo UID in sola lettura PRIMA di qualsiasi backup o scrittura
            verify_uid_match(backend, ref.uid)

        backup_blocks = blocks_from_arg(args.backup_blocks)
        if not args.no_backup:
            bk = ensure_backup(backend, pathlib.Path(args.backup_dir), "prewrite", backup_blocks)
            print(f"[write] backup: {bk}")
        else:
            print("[write] ATTENZIONE: backup disabilitato (--no-backup)")

        if ref:
            integ = pre_write_integrity(backend, ref, [block])
            print("[write] pre-write integrity:")
            print(json.dumps(integ, indent=2, ensure_ascii=False))
            if not integ["ok"] and not args.force:
                raise SystemExit("[write] integrita' FALLITA. Usa --force solo se sai cosa fai.")
            if integ["warnings"]:
                eprint(f"[write] warnings: {len(integ['warnings'])}")

        cur = backend.read_block(block)
        print(f"[write] current block {block}: {cur.hex().upper()}")
        print(f"[write] new     block {block}: {data.hex().upper()}")

        if args.dry_run:
            print("[write] dry-run: nessuna scrittura eseguita")
            return 0

        if not args.yes:
            ans = input(f"Confermi scrittura blocco {block} con {data.hex().upper()}? [yes/NO]: ").strip()
            if ans != "yes":
                print("[write] annullato")
                return 1

        backend.write_block(block, data)
        rb = backend.read_block(block)
        ok = rb == data
        print(f"[write] readback block {block}: {rb.hex().upper()} ok={ok}")
        if not ok:
            print("[write] ERRORE: readback mismatch")
            return 2

        post = read_full_dump(backend, list(range(128)), echo=False)
        if post.uid == "UNKNOWN" and ref is not None:
            post.uid = ref.uid
        ts = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
        post_base = pathlib.Path(args.backup_dir) / f"postwrite_{post.uid}_{ts}"
        jp, _ = save_dump(post, post_base)
        print(f"[write] post-dump: {jp}")
        return 0
    finally:
        backend.close()


def cmd_restore(args: argparse.Namespace) -> int:
    backend = open_backend(args)
    try:
        ref = load_dump(pathlib.Path(args.dump))
        blocks = blocks_from_arg(args.blocks)
        blocks = [b for b in blocks if b in ref.blocks]
        if not blocks:
            raise SystemExit("nessun blocco da ripristinare (controlla --blocks e contenuto dump)")
        print(f"[restore] dump={args.dump} uid={ref.uid} blocks={len(blocks)} dry_run={args.dry_run}")

        if not args.no_backup:
            bk = ensure_backup(backend, pathlib.Path(args.backup_dir), "prerestore", blocks_from_arg(args.backup_blocks))
            print(f"[restore] backup corrente: {bk}")

        verify_uid_match(backend, ref.uid)

        mismatches = []
        for b in blocks:
            cur = backend.read_block(b)
            want = ref.block_bytes(b)
            if cur != want:
                mismatches.append((b, cur, want))
                print(f"[restore] block {b:03d} current={cur.hex().upper()} want={want.hex().upper()}")
            else:
                print(f"[restore] block {b:03d} OK (identico)")

        if not mismatches:
            print("[restore] nulla da fare: tutti i blocchi coincidono")
            return 0

        if args.dry_run:
            print(f"[restore] dry-run: {len(mismatches)} blocchi da scrivere")
            return 0

        if not args.yes:
            ans = input(f"Confermi ripristino di {len(mismatches)} blocchi? [yes/NO]: ").strip()
            if ans != "yes":
                print("[restore] annullato")
                return 1

        errors = 0
        for b, cur, want in mismatches:
            try:
                backend.write_block(b, want)
                rb = backend.read_block(b)
                if rb != want:
                    print(f"[restore] ERRORE verify block {b}: {rb.hex().upper()} != {want.hex().upper()}")
                    errors += 1
                else:
                    print(f"[restore] scritto block {b:03d} OK")
            except Exception as ex:
                print(f"[restore] ERRORE block {b}: {ex}")
                errors += 1

        print(f"[restore] completato errori={errors}")
        return 1 if errors else 0
    finally:
        backend.close()


def cmd_verify(args: argparse.Namespace) -> int:
    backend = open_backend(args)
    try:
        ref = load_dump(pathlib.Path(args.dump))
        blocks = blocks_from_arg(args.blocks)
        blocks = [b for b in blocks if b in ref.blocks]
        if not blocks:
            eprint(f"[verify] nessun blocco in comune tra --blocks e il dump {args.dump} ({len(ref.blocks)} blocchi)")
            return 2
        print(f"[verify] dump={args.dump} uid_ref={ref.uid} blocks={len(blocks)}")
        uid_mismatch = False
        try:
            uid = backend.get_uid().upper()
            print(f"[verify] uid_tag={uid}")
            exp = ref.uid.strip().upper()
            if exp not in ("UNKNOWN", "", "FFFFFFFFFFFFFFFF") and uid != exp:
                uid_mismatch = True
                print(f"[verify] WARNING: UID tag {uid} diverso da UID ref {exp}")
        except Exception as ex:
            print(f"[verify] uid_tag=ERROR:{ex}")
        diffs = 0
        for b in blocks:
            cur = backend.read_block(b)
            want = ref.block_bytes(b)
            if cur != want:
                diffs += 1
                print(f"[DIFF] block {b:03d} tag={cur.hex().upper()} ref={want.hex().upper()}")
            else:
                print(f"[OK]   block {b:03d} {cur.hex().upper()}")
        print(f"[verify] differenze={diffs}/{len(blocks)}" + (" uid_mismatch=True" if uid_mismatch else ""))
        return 0 if (diffs == 0 and not uid_mismatch) else 1
    finally:
        backend.close()


def cmd_info(args: argparse.Namespace) -> int:
    backend = open_backend(args)
    try:
        print(json.dumps(backend.info(), indent=2, ensure_ascii=False))
        try:
            uid = backend.get_uid()
            print(f"UID: {uid}")
        except Exception as ex:
            print(f"UID: ERROR: {ex}")
        return 0
    finally:
        backend.close()


def cmd_tearplan(args: argparse.Namespace) -> int:
    block = args.block
    cents = args.value
    encoding = args.encoding
    if encoding not in CREDIT_ENCODINGS:
        raise SystemExit(f"encoding sconosciuto: {encoding}")
    target = CREDIT_ENCODINGS[encoding](cents)
    print("TEAR PLAN (manuale, controllo fisico richiesto)")
    print(f"  block={block} target_cents={cents} encoding={encoding} target_raw={target.hex().upper()}")
    print()
    print("Sequenza:")
    print("  1. Dump completo pre-tear (backup).")
    print(f"  2. Scrivi block {block} = {target.hex().upper()} (valore alto).")
    print("  3. Conferma readback = target.")
    print("  4. Avvia scrittura verso valore piu' basso (simula spesa) e strappa RF nel punto critico:")
    print("     - metodo A: distacco fisico tag dal campo durante UPDATE BLOCK")
    print("     - metodo B: pm3 hw tear-off se supportato (hf 14b raw -a ... con timing)")
    print("  5. Rileggi block 5 e 6: cerca stato intermedio (uno aggiornato, l'altro no).")
    print("  6. Se block 6 torna a FE FF FF FF ma 5 resta alto -> hai trovato asimmetria; prova sulla macchina.")
    print("  7. Se la macchina rifiuta comunque: il Lock ID invalida il dump, non il contatore.")
    print()
    print("Criterio successo tearing:")
    print("  - readback mostra coppia (block5,block6) inconsistente ma plausibile")
    print("  - la macchina accetta la chiavetta (LED verde / credito mostrato)")
    print("Criterio fallimento:")
    print("  - macchina rifiuta con stesso sintomo (LED rosso + bip raffica) => tearing inutile, problema e' Lock ID")
    print()
    print("Coppie osservate (da dati fornitura):")
    observed = [
        ("9D FD FF FF", "contatore osservato"),
        ("EA FF FF FF", "contatore osservato"),
        ("DC FF FF FF", "contatore osservato"),
        ("A7 FD FF FF", "contatore osservato"),
        ("FE FF FF FF", "post-tear block6 osservato -> rifiutato"),
    ]
    for hxv, note in observed:
        b = parse_hex(hxv)
        low = struct.unpack("<H", b[:2])[0]
        print(f"  {hxv}  low16=0x{low:04X} inv={0xFFFF - low} ({cents_to_eur(0xFFFF - low)})  {note}")
    return 0


def cmd_map(args: argparse.Namespace) -> int:
    d = load_dump(pathlib.Path(args.input)) if args.input else None
    if d:
        d.uid = infer_uid(d) if d.uid == "UNKNOWN" else d.uid
        print(f"UID: {d.uid}")
    print_map_table(d)
    return 0


def cmd_encode_credit(args: argparse.Namespace) -> int:
    enc = args.encoding
    data = CREDIT_ENCODINGS[enc](args.cents)
    print(f"cents={args.cents} eur={cents_to_eur(args.cents)} encoding={enc} hex={data.hex().upper()} bytes={hx(data)}")
    print(json.dumps(decode_credit(data), indent=2))
    return 0


def cmd_decode_mikai(args: argparse.Namespace) -> int:
    d = load_dump(pathlib.Path(args.input))
    if d.uid == "UNKNOWN":
        d.uid = infer_uid(d)
    an = mikai_analyze(d)
    if args.json:
        print(json.dumps(an, indent=2, ensure_ascii=False))
        return 0 if an.get("available") else 2
    print(f"UID: {d.uid}")
    print(f"BLOCCHI: {len(d.blocks)}")
    if not an.get("available"):
        print(f"LEGACY: non disponibile ({an.get('note')})")
        return 2
    print(f"UID usato: {an['uid_int']} ({an['uid_source']})")
    print(f"KEY ID: {an.get('keyid')} keyid_ok={an.get('keyid_ok')}")
    print(
        f"OTP: {an['otp']}  vendor: {an['vendor']}  vendor_reset={an['vendor_reset']}  "
        f"vendor_mirror_ok={an.get('vendor_mirror_ok')}"
    )
    print(f"SESSION KEY: {an['session_key']}")
    print(
        f"Block 0x21: raw={an['credit_0x21']['raw']} dec={an['credit_0x21']['decoded']} "
        f"crc_ok={an['credit_0x21']['crc_ok']} credit={an['credit_0x21']['credit_cents']}"
    )
    if an["credit_0x25"]:
        c = an["credit_0x25"]
        print(f"Block 0x25: raw={c['raw']} dec={c['decoded']} crc_ok={c['crc_ok']} credit={c['credit_cents']}")
    if an["credit_ok"]:
        print(
            f"CREDITO 0x21/0x25: {an['credit_cents']} cent ({an['credit_eur']}) "
            f"da {an['credit_source']} mismatch={an['credit_mismatch']}"
        )
    else:
        print("CREDITO 0x21/0x25: non decodificabile")
        if an.get("lockid_active") and an.get("history_credit_cents") is not None:
            print(
                f"CREDITO DA STORICO 0x34-0x3B (in chiaro, sola lettura): {an['history_credit_cents']} cent "
                f"({an['history_credit_eur']}) da {an['history_credit_source']}"
            )
    if an["prev_cents"] is not None:
        print(f"CREDITO PRECEDENTE 0x23/0x27: {an['prev_cents']} cent ({an['prev_eur']})")
    print(f"LOCK ID marker (block 0x05 low byte == 0x7F): {an['lockid_marker']}")
    print(f"LOCK ID attivo: {an['lockid_active']}")
    print(f"TX pointer: {an['tx_pointer']}")
    for t in an["transactions"]:
        mark = ">" if t["current"] else " "
        print(
            f"  {mark} slot {t['slot']} {t['block']}: {t['day']:02d}/{t['month']:02d}/{t['year']:04d} "
            f"{t['credit_cents']} cent ({cents_to_eur(t['credit_cents'])})"
        )
    if an["block_checks"]:
        bc = an["block_checks"]
        print(f"CHECKSUM BLOCCHI APP: {bc['ok']}/{bc['total']}")
    print(f"VERDETTO: {an['verdict']}")
    return 0


def cmd_patch_credit(args: argparse.Namespace) -> int:
    if args.backend:
        backend = open_backend(args)
        try:
            blocks = blocks_from_arg(args.read_blocks)
            eprint(f"[patch] leggo {len(blocks)} blocchi da {args.backend}...")
            d = read_full_dump(backend, blocks, echo=False)
            if d.uid == "UNKNOWN" and 0 in d.blocks and 1 in d.blocks:
                d.uid = infer_uid(d)
            plan = mikai_plan_credit(d, args.cents, args.day, args.month, args.year)
            print_plan(plan)
            if args.dry_run:
                print("[patch] dry-run: nessuna scrittura")
                return 0
            target_blocks = sorted(int(k) for k in plan["blocks"])
            if d.uid.upper() not in ("UNKNOWN", ""):
                verify_uid_match(backend, d.uid)
            integ = pre_write_integrity(backend, d, target_blocks)
            if not integ["ok"]:
                print("[patch] integrita' pre-write FALLITA:")
                print(json.dumps(integ, indent=2, ensure_ascii=False))
                print("[patch] scrittura annullata")
                return 1
            if integ["warnings"]:
                eprint(f"[patch] warnings pre-write: {len(integ['warnings'])}")
            if not args.no_backup:
                ts = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
                base = pathlib.Path(args.backup_dir) / f"prepatch_{d.uid}_{ts}"
                jp, _ = save_dump(d, base)
                print(f"[patch] backup: {jp}")
            if not args.yes:
                ans = input(f"Scrivere {len(plan['blocks'])} blocchi su {d.uid}? [yes/NO]: ").strip()
                if ans != "yes":
                    print("[patch] annullato")
                    return 1
            errors = 0
            for idx in target_blocks:
                data = bytes.fromhex(plan["blocks"][idx])
                try:
                    backend.write_block(idx, data)
                    rb = backend.read_block(idx)
                    ok = rb == data
                    print(f"[patch] block 0x{idx:02X} = {data.hex().upper()} readback={rb.hex().upper()} ok={ok}")
                    if not ok:
                        errors += 1
                        print("[patch] readback mismatch: scrittura interrotta")
                        break
                except Exception as ex:
                    errors += 1
                    print(f"[patch] ERRORE block 0x{idx:02X}: {ex} (scrittura interrotta)")
                    break
            post_blocks = list(range(128))
            post = read_full_dump(backend, post_blocks, echo=False)
            post.uid = d.uid
            post.meta["patch"] = {
                "old_credit": plan["old_credit_cents"],
                "new_credit": plan["new_credit_cents"],
                "errors": errors,
            }
            ts = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
            post_base = pathlib.Path(args.backup_dir) / f"postpatch_{d.uid}_{ts}"
            jp, _ = save_dump(post, post_base)
            print(f"[patch] post-dump: {jp} errori={errors}")
            return 1 if errors else 0
        finally:
            backend.close()
    if not args.input:
        raise SystemExit("serve --in dump.json (offline) oppure --backend")
    d = load_dump(pathlib.Path(args.input))
    if d.uid == "UNKNOWN":
        d.uid = infer_uid(d)
    plan = mikai_plan_credit(d, args.cents, args.day, args.month, args.year)
    print_plan(plan)
    out_d = apply_plan_to_dump(d, plan)
    out_path = (
        pathlib.Path(args.out)
        if args.out
        else pathlib.Path(args.input).with_name(pathlib.Path(args.input).stem + ".patched.json")
    )
    if out_path.with_suffix(".json").resolve() == pathlib.Path(args.input).resolve():
        raise ValueError("--out coincide con il file di input: scegliere un altro percorso")
    out_d.meta["patch"] = {
        "source": str(args.input),
        "old_credit_cents": plan["old_credit_cents"],
        "new_credit_cents": plan["new_credit_cents"],
        "date": plan["date"],
        "slot": plan["slot"],
    }
    jp, bp = save_dump(out_d, out_path.with_suffix(""))
    print(f"[patch] offline: scritto {jp}")
    print(f"[patch] offline: scritto {bp}")
    return 0


def cmd_selftest(args: argparse.Namespace) -> int:
    return 0 if run_selftest(echo=True) == 0 else 1


# ------------------------- CLI -------------------------


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="mikav5",
        description="Mikai v5 - SRIX4K/ST25TB04K MyKey dump/parse/write/verify tool",
    )
    p.add_argument("--version", action="version", version=f"mikav5 {VERSION}")
    sub = p.add_subparsers(dest="cmd", required=True)

    def add_backend(sp: argparse.ArgumentParser, required: bool = True) -> None:
        sp.add_argument("--backend", choices=["pcsc", "libnfc", "pm3", "file"], required=required)
        sp.add_argument("--reader-index", type=int, default=0, help="PC/SC reader index")
        sp.add_argument("--pm3", default="pm3", help="pm3 executable")
        sp.add_argument("--pm3-port", default=None, help="pm3 port (es. COM5, /dev/ttyACM0)")
        sp.add_argument("--srix-prefix", default="srix", help="prefisso tool nfc-srix-tools")
        sp.add_argument("--file", default=None, help="path dump per backend=file")

    sp = sub.add_parser("dump", help="Legge blocchi e salva dump JSON+BIN")
    add_backend(sp)
    sp.add_argument("--blocks", default="all", help="default all (0-127); es. 0-31 | 0-63 | 0x20-0x2F | 0,1,5,6")
    sp.add_argument("--out", default="dumps/dump", help="base path output (senza estensione)")
    sp.add_argument("--chip", default="SRIX4K/ST25TB04K")
    sp.set_defaults(func=cmd_dump)

    sp = sub.add_parser("parse", help="Parsa un dump e mostra mappa blocchi")
    sp.add_argument("--in", dest="input", required=True, help="dump .json o .bin")
    sp.set_defaults(func=cmd_parse)

    sp = sub.add_parser("checksum", help="Bruteforce/calcolo checksum su dump")
    sp.add_argument("--in", dest="input", required=True)
    sp.add_argument("--algo", default="auto", help="auto o nome algo (sum16_le, crc16_modbus, xor8, ...)")
    sp.add_argument("--report", default=None, help="salva report JSON")
    sp.add_argument("--verify-block", type=int, default=None)
    sp.add_argument("--verify-where", default="full", choices=["full", "low16", "high16", "byte0", "byte1", "byte2", "byte3"])
    sp.add_argument("--verify-size", type=int, default=4, choices=[1, 2, 4])
    sp.add_argument("--verify-endian", default="le32", choices=["le32", "be32", "le16", "be16", "u8"])
    sp.add_argument("--window", default="0-7", help="finestra blocchi per verifica")
    sp.set_defaults(func=cmd_checksum)

    sp = sub.add_parser("diff", help="Confronta due dump")
    sp.add_argument("--a", required=True)
    sp.add_argument("--b", required=True)
    sp.set_defaults(func=cmd_diff)

    sp = sub.add_parser("write", help="Scrive un blocco (con backup e verify)")
    add_backend(sp)
    sp.add_argument("--block", type=lambda s: int(s, 0), required=True)
    sp.add_argument("--hex", dest="value_hex", default=None, help="4 byte hex, es. 860B0000")
    sp.add_argument("--credit", type=int, default=None, help="credito in centesimi (usa --encoding)")
    sp.add_argument("--encoding", default="low16_direct", choices=list(CREDIT_ENCODINGS.keys()))
    sp.add_argument("--ref", default=None, help="dump JSON di riferimento per UID/integrity check")
    sp.add_argument("--backup-dir", default="dumps")
    sp.add_argument("--backup-blocks", default="all", help="default all (0-127) per un dump completo")
    sp.add_argument("--no-backup", action="store_true")
    sp.add_argument("--dry-run", action="store_true")
    sp.add_argument("--force", action="store_true")
    sp.add_argument("--yes", action="store_true", help="non chiedere conferma")
    sp.set_defaults(func=cmd_write)

    sp = sub.add_parser("restore", help="Ripristina blocchi da dump")
    add_backend(sp)
    sp.add_argument("--from", dest="dump", required=True)
    sp.add_argument("--blocks", default="all", help="default all: tutti i blocchi presenti nel dump")
    sp.add_argument("--backup-dir", default="dumps")
    sp.add_argument("--backup-blocks", default="all", help="default all (0-127) per un dump completo")
    sp.add_argument("--no-backup", action="store_true")
    sp.add_argument("--dry-run", action="store_true")
    sp.add_argument("--yes", action="store_true")
    sp.set_defaults(func=cmd_restore)

    sp = sub.add_parser("verify", help="Confronta tag con dump")
    add_backend(sp)
    sp.add_argument("--against", dest="dump", required=True)
    sp.add_argument("--blocks", default="all", help="default all: tutti i blocchi presenti nel dump")
    sp.set_defaults(func=cmd_verify)

    sp = sub.add_parser("info", help="Info backend/tag")
    add_backend(sp)
    sp.set_defaults(func=cmd_info)

    sp = sub.add_parser("tearplan", help="Piano tearing contatore (manuale)")
    sp.add_argument("--block", type=lambda s: int(s, 0), default=6)
    sp.add_argument("--value", type=int, default=800, help="centesimi target")
    sp.add_argument("--encoding", default="low16_direct", choices=list(CREDIT_ENCODINGS.keys()))
    sp.set_defaults(func=cmd_tearplan)

    sp = sub.add_parser("map", help="Stampa mappa blocchi nota")
    sp.add_argument("--in", dest="input", default=None)
    sp.set_defaults(func=cmd_map)

    sp = sub.add_parser("encode-credit", help="Calcola encoding credito")
    sp.add_argument("--cents", type=int, required=True)
    sp.add_argument("--encoding", default="low16_direct", choices=list(CREDIT_ENCODINGS.keys()))
    sp.set_defaults(func=cmd_encode_credit)

    sp = sub.add_parser("decode-mikai", help="Decodifica formato legacy Mikai (chiave sessione, credito 0x21/0x25, Lock ID, storico)")
    sp.add_argument("--in", dest="input", required=True, help="dump .json o .bin")
    sp.add_argument("--json", action="store_true", help="output JSON")
    sp.set_defaults(func=cmd_decode_mikai)

    sp = sub.add_parser("patch-credit", help="Imposta credito in formato legacy Mikai (0x21/0x25/0x23/0x27/0x3C/storico)")
    add_backend(sp, required=False)
    sp.add_argument("--in", dest="input", default=None, help="dump sorgente (offline o riferimento)")
    sp.add_argument("--out", dest="out", default=None, help="dump output offline")
    sp.add_argument("--cents", type=int, required=True, help="nuovo credito in centesimi")
    sp.add_argument("--day", type=int, default=None)
    sp.add_argument("--month", type=int, default=None)
    sp.add_argument("--year", type=int, default=None, help="anno 0..99 oppure 2000..2099")
    sp.add_argument("--read-blocks", default="all", help="blocchi da leggere dal tag (default all = 0-127)")
    sp.add_argument("--backup-dir", default="dumps")
    sp.add_argument("--no-backup", action="store_true")
    sp.add_argument("--dry-run", action="store_true")
    sp.add_argument("--yes", action="store_true")
    sp.set_defaults(func=cmd_patch_credit)

    sp = sub.add_parser("selftest", help="Selftest algoritmo legacy con vettore Proxmark3")
    sp.set_defaults(func=cmd_selftest)

    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if getattr(args, "backend", None) == "file" and not getattr(args, "file", None):
        candidate = getattr(args, "dump", None) or getattr(args, "input", None) or getattr(args, "ref", None)
        if candidate:
            args.file = candidate
    try:
        return int(args.func(args))
    except BackendError as ex:
        eprint(f"ERRORE BACKEND: {ex}")
        return 2
    except KeyboardInterrupt:
        eprint("Interrotto")
        return 130
    except Exception as ex:
        eprint(f"ERRORE: {ex}")
        if os.environ.get("MIKAV5_DEBUG"):
            raise
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
