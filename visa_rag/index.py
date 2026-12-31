"""Build and query the passage index."""
import datetime
import json
import pathlib
import re

from .bm25 import BM25
from .chunk import chunk_document, parse_snapshot
from .synonyms import expand_tokens
from .text import tokenize

ROOT = pathlib.Path(__file__).resolve().parent.parent
SNAPSHOTS = ROOT / "data" / "snapshots"
BUILD = ROOT / "build" / "index.json"


def build_index(snapshots_dir: pathlib.Path = SNAPSHOTS) -> dict:
    passages = []
    for path in sorted(snapshots_dir.glob("*.md")):
        meta, body = parse_snapshot(path)
        for n, text in enumerate(chunk_document(meta, body)):
            passages.append(
                {
                    "id": f"{meta['source_id']}#{n:03d}",
                    "source_id": meta["source_id"],
                    "title": meta.get("title", ""),
                    "url": meta.get("url", ""),
                    "organisation": meta.get("organisation", ""),
                    "country": meta.get("country", ""),
                    "lang": meta.get("language", ""),
                    "fetched": meta.get("fetched", ""),
                    "text": text,
                }
            )
    bm = BM25().build([tokenize(p["text"]) for p in passages])
    return {
        "version": 1,
        "built_at": datetime.date.today().isoformat(),
        "passages": passages,
        "bm25": bm.to_dict(),
    }


def save_index(index: dict, path: pathlib.Path = BUILD) -> pathlib.Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(index, ensure_ascii=False))
    return path


def load_index(path: pathlib.Path = BUILD) -> dict:
    return json.loads(path.read_text())


def search(index: dict, query: str, k: int = 6) -> list[dict]:
    from .router import COUNTRY_MARKERS, countries_mentioned
    bm = BM25.from_dict(index["bm25"])
    mentioned = countries_mentioned(query)
    orig = tokenize(query)
    expanded = expand_tokens(orig)
    # original tokens and same-script variants weigh 1.0, language bridges less
    boosted = []
    for i, score in bm.search(list(expanded), k=max(k * 6, 30), weights=expanded):
        p = index["passages"][i]
        if mentioned:
            hay = (p["text"] + " " + p["country"]).lower()
            match = any(
                re.search(r"\b" + re.escape(m) + r"\b", hay)
                for c in mentioned for m in COUNTRY_MARKERS.get(c, ())
            )
            if match:
                score *= 2.2
            elif len(mentioned) == 1:
                score *= 0.55  # one destination named; off-country passage
        boosted.append((i, score))
    # "Do citizens of Kazakhstan need a visa for X" is answered by the row about
    # Kazakhstan in the destination's own country list, which ranks poorly on
    # its own because the list mentions every other country too.
    asks_nationality = re.search(r"kazakh|казахстан|казах", query.lower()) is not None
    if asks_nationality:
        for idx_, score in boosted:
            text = index["passages"][idx_]["text"]
            if re.search(r"kazakh|казахстан|казах", text, re.I) and re.search(
                    r"exempt|visa[- ]free|without a visa|required|need[s]?|e-?visa|on arrival|up to \d+ days",
                    text, re.I):
                boosted = [(i, sc * 1.9 if i == idx_ else sc) for i, sc in boosted]
    boosted.sort(key=lambda kv: kv[1], reverse=True)
    out = []
    for i, score in boosted[:k]:
        hit = dict(index["passages"][i])
        hit["score"] = round(score, 3)
        out.append(hit)
    return out
