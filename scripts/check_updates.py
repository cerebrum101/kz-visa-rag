#!/usr/bin/env python3
"""Re-fetch every official source and record what changed.

Runs on a schedule in CI (see .github/workflows/update.yml). For each source
in data/sources.json it fetches the live page, extracts the text the same way
fetch_sources.py does, and diffs it against the stored snapshot. Changed
snapshots are rewritten with a fresh fetch date and the change is appended to
data/updates.json (copied to docs/updates.json for the site).

This is what turns the static corpus into a monitored one: every official
page edit - new fees, new requirements, new consulate announcements - shows
up as a dated, linked entry in the updates feed.
"""
import difflib
import datetime as dt
import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import fetch_sources  # noqa: E402

SNAP = ROOT / "data" / "snapshots"
UPDATES = ROOT / "data" / "updates.json"
MAX_HISTORY = 300


def snapshot_body(path: pathlib.Path) -> str | None:
    if not path.exists():
        return None
    text = path.read_text(encoding="utf-8")
    parts = text.split("---\n", 2)
    return parts[2] if len(parts) >= 3 else text


def norm(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def diff_stats(old: str, new: str) -> dict:
    old_lines = [l.strip() for l in old.splitlines() if l.strip()]
    new_lines = [l.strip() for l in new.splitlines() if l.strip()]
    added, removed = [], []
    for line in difflib.unified_diff(old_lines, new_lines, lineterm="", n=0):
        if line.startswith("+") and not line.startswith("+++"):
            added.append(line[1:])
        elif line.startswith("-") and not line.startswith("---"):
            removed.append(line[1:])
    samples = [l for l in (added + removed) if len(l) > 25][:6]
    return {"added_lines": len(added), "removed_lines": len(removed),
            "samples": [s[:220] for s in samples]}


def fresh_extract(src: dict) -> str | None:
    html = fetch_sources.fetch(src["url"])
    if html is None:
        return None
    import trafilatura
    text = trafilatura.extract(html, output_format="markdown", include_links=True,
                               include_tables=True, favor_recall=True)
    return text if text and len(text) >= 400 else None


def main() -> int:
    sources = json.loads((ROOT / "data" / "sources.json").read_text())["sources"]
    history = {"checked_at": None, "updates": []}
    if UPDATES.exists():
        history = json.loads(UPDATES.read_text())
    today = dt.date.today().isoformat()
    changed, failed, unchanged = 0, 0, 0
    for src in sources:
        try:
            new = fresh_extract(src)
        except Exception as exc:  # one bad page must not kill the whole run
            failed += 1
            print(f"error         {src['id']}  {type(exc).__name__}: {exc}", flush=True)
            continue
        if new is None:
            failed += 1
            print(f"fetch_failed  {src['id']}", flush=True)
            continue
        path = SNAP / f"{fetch_sources.slugify(src['id'])}.md"
        old = snapshot_body(path)
        if old is not None and norm(old) == norm(new):
            unchanged += 1
            print(f"unchanged     {src['id']}", flush=True)
            continue
        stats = diff_stats(old or "", new)
        if old is not None and stats["added_lines"] + stats["removed_lines"] < 2:
            unchanged += 1
            print(f"trivial       {src['id']}", flush=True)
            continue
        try:
            fetch_sources.process(src)  # rewrites the snapshot with today's date
        except Exception as exc:
            failed += 1
            print(f"error         {src['id']}  {type(exc).__name__}: {exc}", flush=True)
            continue
        entry = {"date": today, "source_id": src["id"],
                 "title": src.get("title") or src["org"],
                 "organisation": src["org"], "country": src["country"],
                 "url": src["url"], **stats}
        history["updates"] = [entry] + history.get("updates", [])
        changed += 1
        print(f"CHANGED       {src['id']}  +{stats['added_lines']} -{stats['removed_lines']}",
              flush=True)
    history["updates"] = history["updates"][:MAX_HISTORY]
    history["checked_at"] = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    UPDATES.write_text(json.dumps(history, ensure_ascii=False, indent=2))
    (ROOT / "docs" / "updates.json").write_text(json.dumps(history, ensure_ascii=False))
    print(f"\n{changed} changed, {unchanged} unchanged, {failed} fetch failures "
          f"out of {len(sources)} sources")
    return 0


if __name__ == "__main__":
    sys.exit(main())
