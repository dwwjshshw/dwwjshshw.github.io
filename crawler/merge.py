#!/usr/bin/env python3
"""把分片抓取结果（crawler/collect.py --emit-dir）合并进 data/raw.json 并发布站点数据。"""
import argparse
import datetime as dt
import glob
import json
import os
import sys

from collect import (BOOKS_OUT, META_OUT, RAW, LANGS, build_record, log,
                     publish, save_json)

CJK = __import__("re").compile(r"[\u3400-\u4dbf\u4e00-\u9fff]")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--emit-dir", required=True)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    today = dt.date.today().isoformat()
    raw = {}
    if os.path.exists(RAW):
        with open(RAW, encoding="utf-8") as f:
            raw = json.load(f)

    chunks = []
    for path in sorted(glob.glob(os.path.join(args.emit_dir, "*.json"))):
        try:
            with open(path, encoding="utf-8") as f:
                chunks.append(json.load(f))
        except Exception as exc:  # noqa: BLE001
            log(f"skip {path}: {exc}")

    if not chunks:
        log("ERROR: 没有可合并的分片结果")
        return 2

    lang_by_label = {l["label"]: l for l in LANGS}
    lang_by_code = {l["code"]: l for l in LANGS}
    found_all = {}
    details_all = {}
    ran_codes = set()
    for chunk in chunks:
        for code in (chunk.get("langs") or {}):
            ran_codes.add(code)
        found_all.update(chunk.get("found") or {})
        details_all.update(chunk.get("details") or {})
    log(f"merge {len(chunks)} chunks: {len(found_all)} free asins, "
        f"{len(details_all)} details, langs={sorted(ran_codes)}")

    added, rejected = 0, 0
    for asin, detail in details_all.items():
        if asin in raw:
            continue
        if not detail.get("free"):
            rejected += 1
            continue
        card = found_all.get(asin) or {}
        code = card.get("lang_code") or ""
        lang = lang_by_code.get(code)
        if not lang:
            # 老分片没有 lang_code 时，用商品页语言字段兜底
            field = (detail.get("details") or {}).get("Language", "")
            lang = next((l for l in LANGS if l.get("field") and l["field"] in field), None)
        if not lang:
            rejected += 1
            continue
        title = detail.get("title", "")
        if lang["code"] == "zh" and not CJK.search(title):
            field = (detail.get("details") or {}).get("Language", "")
            if "Chinese" not in field:
                rejected += 1
                continue
        raw[asin] = build_record(asin, card, detail, lang, today)
        added += 1
    log(f"  added {added}, rejected {rejected}")

    for asin, card in found_all.items():
        rec = raw.get(asin)
        if not rec:
            continue
        rec["last_seen"] = today
        rec["missing_days"] = 0
        rec["active"] = True
        if not rec.get("author") and card.get("author"):
            rec["author"] = card["author"]

    for asin, rec in raw.items():
        code = rec.get("lang")
        if code not in ran_codes and not str(code).startswith(("简", "繁")):
            continue
        if rec.get("last_seen") != today:
            rec["missing_days"] = rec.get("missing_days", 0) + 1
            if rec["missing_days"] >= 3:
                rec["active"] = False

    published = publish(raw)
    meta = {
        "updated_at": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "date": today,
        "total": len(published),
        "added_today": added,
        "seen_today": len(found_all),
        "langs": [{"code": l["code"], "label": l["label"],
                   "count": sum(1 for b in published if b["lang"] == l["code"])} for l in LANGS],
    }
    log(f"publish: {len(published)} books (+{added})")
    if args.dry_run:
        log("dry run, nothing written")
        return 0
    save_json(RAW, raw)
    save_json(BOOKS_OUT, published)
    save_json(META_OUT, meta)
    return 0


if __name__ == "__main__":
    sys.exit(main())
