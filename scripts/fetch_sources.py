#!/usr/bin/env python3
"""Fetch official visa sources and store cleaned markdown snapshots.

Only URLs listed in data/sources.json are fetched. Each snapshot records the
source URL, organisation and fetch date so every passage in the index can be
cited back to an official page.
"""
import concurrent.futures as cf
import datetime as dt
import json
import pathlib
import re
import sys

import requests
import trafilatura

ROOT = pathlib.Path(__file__).resolve().parent.parent
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36")

def slugify(text: str) -> str:
    return re.sub(r"-+", "-", re.sub(r"[^a-z0-9]+", "-", text.lower())).strip("-")

def fetch(url: str) -> str | None:
    try:
        r = requests.get(url, headers={"User-Agent": UA}, timeout=30)
        if r.status_code != 200 or not r.text:
            return None
        return r.text
    except requests.RequestException:
        return None

def process(src: dict) -> dict:
    html = fetch(src["url"])
    if html is None:
        return {"id": src["id"], "status": "fetch_failed"}
    text = trafilatura.extract(
        html, output_format="markdown", include_links=True,
        include_tables=True, favor_recall=True,
    )
    if not text or len(text) < 400:
        return {"id": src["id"], "status": "extract_failed", "chars": len(text or "")}
    meta = trafilatura.extract_metadata(html)
    title = (meta.title if meta and meta.title else src["org"]).strip()
    today = dt.date.today().isoformat()
    header = (
        "---\n"
        f"source_id: {src['id']}\n"
        f"title: {json.dumps(title, ensure_ascii=False)}\n"
        f"url: {src['url']}\n"
        f"organisation: {json.dumps(src['org'], ensure_ascii=False)}\n"
        f"country: {json.dumps(src['country'], ensure_ascii=False)}\n"
        f"language: {src['lang']}\n"
        f"fetched: {today}\n"
        f"tags: {json.dumps(src['tags'])}\n"
        "---\n\n"
    )
    out = ROOT / "data" / "snapshots" / f"{slugify(src['id'])}.md"
    out.write_text(header + text + "\n", encoding="utf-8")
    return {"id": src["id"], "status": "ok", "chars": len(text)}

def main() -> int:
    sources = json.loads((ROOT / "data" / "sources.json").read_text())["sources"]
    only = set(sys.argv[1:])
    if only:
        sources = [s for s in sources if s["id"] in only]
    (ROOT / "data" / "snapshots").mkdir(parents=True, exist_ok=True)
    results = []
    with cf.ThreadPoolExecutor(max_workers=6) as ex:
        for res in ex.map(process, sources):
            results.append(res)
            print(f"{res['status']:14s} {res.get('chars', 0):7d} {res['id']}", flush=True)
    ok = sum(1 for r in results if r["status"] == "ok")
    print(f"\n{ok}/{len(results)} sources snapshotted")
    return 0 if ok else 1

if __name__ == "__main__":
    sys.exit(main())
