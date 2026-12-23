"""Grounded answer composition with citations.

Extractive mode (default, fully offline): picks the strongest sentences from
the top retrieved passages and presents them with numbered citations to the
official sources they came from. LLM mode composes fluently via llm.py when
credentials exist; citations still point at the same source list.
"""
import re

from . import llm
from .index import search
from .regime import regime_answer, scope_hits, match_destinations, table_rows
from .synonyms import expand_tokens
from .text import split_sentences, strip_md_links, tokenize

_INTENTS = [
    (re.compile(r"cost|fee|price|much|сколько|стоит|стоимость"),
     re.compile(r"(\$|€|£)\s?\d|\d[\d.,]*\s?(usd|eur|euro|gbp|доллар\w*|евро|тенге|сом)", re.I),
     4.0),
    (re.compile(r"how long|processing|duration|долго|срок|рассмотр"),
     re.compile(r"\d+\s*(working |business )?(days|weeks|months)|рабочих дней|дней|недел\w*|месяц\w*", re.I),
     3.0),
    (re.compile(r"where|address|located|где|адрес|находится"),
     re.compile(r"astana|almaty|астана|алматы|street|strasse|avenue|улица|проспект|floor|office", re.I),
     2.5),
]


def _intent_boost(query: str, sentence: str) -> float:
    boost = 1.0
    for intent_re, sent_re, mult in _INTENTS:
        if intent_re.search(query.lower()) and sent_re.search(sentence):
            boost = max(boost, mult)
    return boost


def _sentence_scores(query_idf: dict[str, float], hits: list[dict], query: str) -> list[tuple[float, str, int]]:
    """Score sentences of the top passages, weighted by passage rank and intent."""
    top = hits[0]["score"] if hits else 1.0
    scored = []
    for h_idx, hit in enumerate(hits):
        if hit["score"] < 0.35 * top:
            continue  # off-topic passage
        passage_weight = hit["score"] / top
        for sent in split_sentences(hit["text"]):
            clean = strip_md_links(sent)
            if sent.startswith("[") and "·" in sent:
                continue  # passage context line, not content
            alpha = [c for c in clean if c.isalpha()]
            if alpha and sum(c.isupper() for c in alpha) / len(alpha) > 0.6:
                continue  # ALL-CAPS heading or notice banner, not a sentence
            clean = clean.strip("*|# ").strip()
            toks = tokenize(clean)
            if not (30 <= len(clean) <= 400) or len(toks) < 5:
                continue
            gain = sum(query_idf.get(t, 0.0) for t in set(toks))
            if gain <= 0:
                continue
            gain *= _intent_boost(query, clean)
            scored.append((passage_weight * gain / (1 + 0.03 * len(toks)), clean, h_idx))
    scored.sort(key=lambda x: x[0], reverse=True)
    return scored


def _italy_short_stay_fee(query: str, index: dict) -> dict | None:
    """Quote standard Type-C tariff and age category directly; avoid treaty rates."""
    if not re.search(r"fee|cost|price|how much|стоимост|сколько|сбор",query,re.I):
        return None
    if match_destinations(query,table_rows(index)) != {"Italy"}:
        return None
    if not re.search(r"schengen|шенген|type[- ]?c|тип\s*[cс]",query,re.I):
        return None
    # Cases claiming exemptions or special nationality arrangements need individualized evidence.
    if re.search(r"exempt|treaty|agreement|waiv|освобожд|соглашен|льгот",query,re.I):
        return {"query":query,"mode":"none","extract":[],"sources":[],"hits":[],"notice":"Special fee categories require official eligibility verification."}
    for p in index["passages"]:
        if p["source_id"]!="it-ambastana-costa": continue
        lines=p["text"].splitlines()
        standard=next((x for x in lines if re.match(r"VISTI SCHENGEN \(TIPO C\):\s*\d+ euro$",x)),None)
        child=next((x for x in lines if re.match(r"– per i minori di età compresa tra 6 e 12 anni:\s*\d+ euro$",x)),None)
        if standard and child:
            return {"query":query,"mode":"extractive","extract":[{"text":standard,"cite":1},{"text":child,"cite":1}],"sources":[{"n":1,**{k:p[k] for k in ("source_id","title","organisation","country","url","fetched")}}],"hits":[{"passage_id":p["id"],"source_id":p["source_id"],"score":None}],"notice":"Standard Type C consular fee and age 6–12 tariff, from dated official snapshot. Other age, special eligibility and additional service charges may differ; verify before paying."}
    return {"query":query,"mode":"none","extract":[],"sources":[],"hits":[],"notice":"No exact Type C fee categories found."}


def compose(query: str, index: dict, k: int = 6, max_sentences: int = 4,
            use_llm: bool = True) -> dict:
    if k <= 0 or not query.strip():
        return {"query": query, "mode": "none", "extract": [], "sources": [], "hits": []}
    policy = regime_answer(query, index)
    if policy is not None:
        return policy
    fee = _italy_short_stay_fee(query,index)
    if fee is not None:
        return fee
    hits = scope_hits(query, index, search(index, query, k=max(30,k*6)), k)
    if not hits:
        return {"query": query, "mode": "none", "extract": [], "sources": [], "hits": []}

    from .bm25 import BM25
    bm = BM25.from_dict(index["bm25"])
    q_weights = expand_tokens(tokenize(query))
    q_idf = {t: bm.idf(t) * w for t, w in q_weights.items()}

    # Citation numbering: ordered by retrieval rank, so [1] is the best source.
    sources, seen = [], {}
    for hit in hits:
        sid = hit["source_id"]
        if sid not in seen:
            seen[sid] = len(sources) + 1
            sources.append({
                "n": len(sources) + 1, "source_id": sid, "title": hit["title"],
                "organisation": hit["organisation"], "country": hit["country"],
                "url": hit["url"], "fetched": hit["fetched"],
            })

    extract, used_passages, seen_norm = [], set(), set()
    for score, sent, h_idx in _sentence_scores(q_idf, hits, query):
        if len(extract) >= max_sentences:
            break
        if h_idx in used_passages:
            continue
        norm = sent.lower()[:60]
        if norm in seen_norm:
            continue
        seen_norm.add(norm)
        used_passages.add(h_idx)
        extract.append({"text": sent, "cite": seen[hits[h_idx]["source_id"]]})

    result = {
        "query": query,
        "mode": "extractive",
        "extract": extract,
        "sources": sources,
        "hits": [{"passage_id": h["id"], "source_id": h["source_id"], "score": h["score"]} for h in hits],
    }
    if use_llm:
        text = llm.generate(query, hits)
        if text:
            result["mode"] = "llm"
            result["llm_text"] = text
    return result


def render(result: dict) -> str:
    """Human-readable rendering for the CLI."""
    if result["mode"] == "none":
        return result.get("notice") or ("No matching information found in the snapshot corpus. "
                "Check the official sources listed in data/sources.json.")
    lines = []
    if result["mode"] == "llm":
        lines.append(result["llm_text"])
    else:
        if result.get("notice"):
            lines.append(result["notice"]+"\n")
        for e in result["extract"]:
            lines.append(f"- {e['text']} [{e['cite']}]")
        lines.append("")
        if result["mode"] == "regime":
            lines.append("(passport-specific cells quoted from the frozen official table)")
        else:
            lines.append("(extractive answer: source excerpts; verify applicability on the official page)")
    lines.append("")
    lines.append("Sources:")
    for s in result["sources"]:
        lines.append(f"[{s['n']}] {s['organisation']} — {s['title']}")
        lines.append(f"    {s['url']} (snapshot {s['fetched']})")
    lines.append("")
    lines.append("Not legal advice. Visa rules change; verify with the official source or embassy.")
    return "\n".join(lines)
