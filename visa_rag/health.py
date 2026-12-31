"""Snapshot health: which sources are too thin to answer from.

A snapshot can be "present" and still be useless: government pages that render
their content with JavaScript come back as a navigation shell, and the passage
index then quotes menu items as if they were facts. This module measures each
source instead of trusting that a file exists, so a dead snapshot shows up in
the corpus report rather than silently degrading answers.
"""
import re

from .text import split_sentences, strip_md_links

# Lines that are page chrome wherever they appear.
CHROME = re.compile(
    r"^(skip to|menu$|home$|search$|back$|cancel$|loading$|close$|select language"
    r"|english$|pop-up content|you have entered feedback mode|immiaccount$|log ?in$"
    r"|sign ?in$|print$|share$|×$|need a hand\?|portfolio$|popular searches)",
    re.I,
)

MIN_SENTENCES = 3
MAX_CHROME_SHARE = 0.5


def _chrome_share(passages: list[dict]) -> float:
    lines = 0
    chrome = 0
    for p in passages:
        for line in p["text"].splitlines():
            line = strip_md_links(line).strip().lstrip("#*->|").strip()
            if not line or line.startswith("["):
                continue
            lines += 1
            if CHROME.search(line):
                chrome += 1
    return chrome / lines if lines else 1.0


def _real_sentences(passages: list[dict]) -> int:
    n = 0
    for p in passages:
        for sent in split_sentences(p["text"]):
            sent = strip_md_links(sent).strip()
            if len(sent) < 40 or CHROME.search(sent):
                continue
            if not sent.endswith((".", "!", "?", ")")):
                continue
            n += 1
    return n


def source_health(index: dict, min_sentences: int = MIN_SENTENCES,
                  max_chrome_share: float = MAX_CHROME_SHARE) -> list[dict]:
    """Per-source health rows, worst first."""
    by_source: dict[str, list[dict]] = {}
    for p in index["passages"]:
        by_source.setdefault(p["source_id"], []).append(p)
    rows = []
    for sid, passages in by_source.items():
        first = passages[0]
        sentences = _real_sentences(passages)
        chrome = _chrome_share(passages)
        status = "ok"
        if sentences < min_sentences or chrome > max_chrome_share:
            status = "unusable" if chrome > 0.75 or sentences == 0 else "thin"
        rows.append({
            "source_id": sid,
            "country": first.get("country", ""),
            "organisation": first.get("organisation", ""),
            "url": first.get("url", ""),
            "fetched": first.get("fetched", ""),
            "passages": len(passages),
            "sentences": sentences,
            "chrome_share": round(chrome, 2),
            "status": status,
        })
    rows.sort(key=lambda r: (r["status"] == "ok", r["sentences"], -r["chrome_share"]))
    return rows


def summary(rows: list[dict]) -> dict:
    bad = [r for r in rows if r["status"] != "ok"]
    return {
        "sources": len(rows),
        "ok": len(rows) - len(bad),
        "thin": sum(r["status"] == "thin" for r in bad),
        "unusable": sum(r["status"] == "unusable" for r in bad),
        "flagged": bad,
    }
