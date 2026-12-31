"""Grounded answer composition with citations.

Extractive mode (default, fully offline): picks the strongest sentences from
the top retrieved passages and presents them with numbered citations to the
official sources they came from. LLM mode composes fluently via llm.py when
credentials exist; citations still point at the same source list.

Selection rules that keep an extractive answer honest:

* a sentence must come from a passage that is close to the best retrieval
  score, so weak tail hits cannot contribute;
* when the question names one destination, sentences from sources about a
  different country are dropped instead of being quoted at the reader;
* page furniture (image alt text, cookie/newsletter banners, navigation
  asides), headings and sentence fragments are not answers and are skipped;
* at most two sentences per passage, the second discounted, so one verbose
  page cannot crowd out the other sources.
"""
import re

from . import llm
from .index import search
from .router import COUNTRY_MARKERS, countries_mentioned
from .synonyms import expand_tokens
from .text import split_sentences, strip_md_links, tokenize

MAX_PER_PASSAGE = 2
PASSAGE_FLOOR = 0.45  # a passage must score at least this share of the best hit

_MONEY = re.compile(
    r"(\$|€|£|₸)\s?\d"
    r"|\d[\d.,]*\s?(usd|eur|gbp|kzt|tenge|us dollars?|dollars?|euros?|pounds?"
    r"|доллар\w*|евро|тенге|фунт\w*)",
    re.I,
)
_DAYS = re.compile(
    r"\d+\s*(working |business )?(days|weeks|months)|рабочих дней|дней|недел\w*|месяц\w*", re.I
)
_PLACE = re.compile(
    r"astana|almaty|астана|алматы|street|strasse|avenue|улица|проспект|floor|office", re.I
)

_VISA_CLASS = re.compile(
    r"subclass\s*\d{2,3}"
    r"|(visitor|tourist|transit|student|work|business)\s+visa"
    r"|visa\s+stream|tourist\s+stream"
    r"|e-?visa|\beta\b|schengen\s+visa|visa\s+type\s+[A-D]"
    r"|виз[аы]\s+(типа|категории)?\s*[A-D]\b",
    re.I,
)
# A rule about the traveller's own passport answers "do I need a visa" questions.
_NATIONALITY_RULE = re.compile(
    r"(kazakh|казахстан|казах)\w*[^.]{0,160}?"
    r"(exempt|visa[- ]free|without a visa|no visa|required?|need a visa|e-?visa|must obtain|visa on arrival)",
    re.I,
)

_INTENTS = [
    (re.compile(r"which\s+(\w+\s+){0,2}visa|what\s+(\w+\s+){0,2}visa|kind of visa|type of visa"
                r"|какую визу|какая виза"), _VISA_CLASS, 3.5),
    (re.compile(r"do i need a visa|need a visa|visa[- ]free|без визы|нужна ли виза"), _NATIONALITY_RULE, 3.0),
    (re.compile(r"cost|fee|price|much|сколько|стоит|стоимость"), _MONEY, 4.0),
    (re.compile(r"how long|processing|duration|долго|срок|рассмотр"), _DAYS, 3.0),
    (re.compile(r"where|address|located|где|адрес|находится"), _PLACE, 2.5),
]

# Page furniture and navigation asides that survive sentence splitting.
_BOILERPLATE = re.compile(
    r"cookie|newsletter|subscribe|all rights reserved|follow us|click here|sign up"
    r"|advise the security staff|additional fee requirement|this (website|site) uses"
    r"|privacy policy|terms of (use|service)|share this|back to top|skip to (content|main)"
    r"|javascript|browser|accessibility|sitemap",
    re.I,
)


def _intent_boost(query: str, sentence: str) -> float:
    boost = 1.0
    q = query.lower()
    for intent_re, sent_re, mult in _INTENTS:
        if intent_re.search(q) and sent_re.search(sentence):
            boost = max(boost, mult)
    return boost


# A fee table is laid out one cell per line, so the amount often lands alone on
# its own line and the label that says what it pays for is the line above.
_BARE_VALUE = re.compile(r"^[-–—•*\s]*[\$€£₸]?\s?\d[\d.,]*\s*"
                         r"(usd|eur|gbp|kzt|tenge|dollars?|euros?|pounds?|доллар\w*|евро|тенге)?"
                         r"\s*[.)]?$", re.I)


def _rejoin_values(sentences: list[str]) -> list[str]:
    """Put a table's bare amount back on the sentence that names it."""
    out = []
    for sentence in sentences:
        stripped = sentence.strip()
        if out and stripped and _BARE_VALUE.match(stripped) and len(stripped) <= 14:
            out[-1] = out[-1].rstrip() + " " + stripped
            continue
        out.append(sentence)
    return out


# A city block on an embassy page is a short line that names the place, with the
# address underneath it: "Astana" then "Address: Kabanbay Batyr avenue 6/1".
_PLACE_HEADING = re.compile(r"^[^\W\d_][\w \-'’.]{0,29}$")


# "in Astana", "at the centre in Almaty", "в Астане": the word a question uses
# when it asks where something is.
_LOCATIVE = re.compile(r"\b(?:in|at|to|near|from|в|во|на)\s+([^\W\d_][\w\-']{2,})", re.I)


def _place_scope(query: str, sentences: list[str]) -> set[str]:
    """The place the question asks about, when the page lays places out as headings.

    Only fires when a one-word heading in the passage is the place the question
    names after a locative ("in Astana"): an embassy page that lists Almaty,
    Astana and Atyrau one under the other can otherwise hand back the address of
    the wrong city, which is worse than no answer at all. A heading like "Cost"
    or "Fees" is not a place and must not narrow anything.
    """
    wanted = {m.group(1).lower() for m in _LOCATIVE.finditer(query)}
    if not wanted:
        return set()
    heads = {_heading(s).rstrip(".") for s in sentences
             if _PLACE_HEADING.match(_heading(s)) and " " not in _heading(s)}
    return {h for h in heads if len(h) >= 4 and h in wanted}


def _heading(sentence: str) -> str:
    """A line stripped of markdown emphasis, so "**Astana**" reads as "Astana"."""
    return sentence.strip().strip("*|#_ ").strip().lower()


def _nearest_heading(sentences: list[str], upto: int) -> str:
    for j in range(upto - 1, -1, -1):
        candidate = sentences[j].strip().strip("*|#_ ").strip()
        if _PLACE_HEADING.match(candidate.lower()):
            return candidate
    return ""


def _is_furniture(clean: str) -> bool:
    """True for sentences that are page chrome, headings or fragments."""
    if clean.startswith("!"):
        return True  # image alt text ("!Woman at the train station")
    if _BOILERPLATE.search(clean):
        return True
    if clean.lstrip('"\'«„““”').strip()[:1].islower():
        return True  # continuation of a sentence that was split
    if clean.endswith((":", ";", ",")):
        return True  # lead-in to a list, not an answer
    if (not clean.endswith((".", "!", "?", ")", "”", '"')) and len(clean) < 90
            and not re.search(r"\d", clean)):
        return True  # fragment with no predicate and no figure
    return False


# Countries the corpus writes out in full under a different name.
_COUNTRY_ALIASES = {
    "us": ("united states", "usa", "america"),
    "uk": ("united kingdom", "great britain", "britain", "england"),
    "uae": ("united arab emirates",),
    "turkiye": ("turkiye", "turkey"),
    "korea": ("korea", "south korea", "republic of korea"),
    "czechia": ("czechia", "czech republic"),
    "new zealand": ("new zealand",),
    "sri lanka": ("sri lanka",),
    "netherlands": ("netherlands", "holland"),
}
# Outbound aggregator pages list rules for every destination, so their country
# label says nothing about which destination a passage is about.
_AGGREGATOR_PREFIXES = ("kazakhstan",)


def _marker_hit(marker: str, hay: str) -> bool:
    if re.fullmatch(r"[a-z.]{2,5}", marker):
        return re.search(r"\b" + re.escape(marker.rstrip(".")) + r"\b", hay) is not None
    return marker in hay


def _is_country_of(country: str, key: str) -> bool:
    """True when a corpus country label names the country the question asks about."""
    if country.startswith(_AGGREGATOR_PREFIXES):
        return True
    names = _COUNTRY_ALIASES.get(key, ())
    if any(n in country for n in names):
        return True
    if country.startswith(key):
        return True
    return any(_marker_hit(m, country) for m in COUNTRY_MARKERS.get(key, ()))


def _country_alignment(hit: dict, mentioned: set[str], sentence: str) -> float:
    """1.2 for a source about the destination, 1.0 for neutral, 0.0 for a mismatch."""
    if len(mentioned) != 1:
        return 1.0
    country = (hit.get("country") or "").strip().lower()
    if not country:
        return 1.0
    return 1.2 if _is_country_of(country, next(iter(mentioned))) else 0.0


def _sentence_scores(query_idf: dict[str, float], hits: list[dict], query: str,
                     mentioned: set[str] | None = None,
                     floor: float | None = None) -> list[tuple[float, str, int]]:
    """Score sentences of the top passages, weighted by passage rank and intent."""
    mentioned = mentioned or set()
    top = hits[0]["score"] if hits else 1.0
    floor = floor if floor is not None else 0.1
    scored = []
    for h_idx, hit in enumerate(hits):
        if hit["score"] < floor * top:
            continue  # far off-topic passage
        # rank by retrieval, but let a well-matching sentence from a slightly
        # weaker passage beat a generic one from the top passage
        passage_weight = (hit["score"] / top) ** 1.5
        sentences = _rejoin_values(split_sentences(hit["text"]))
        scope = _place_scope(query, sentences)
        for sent_idx, sent in enumerate(sentences):
            clean = strip_md_links(sent)
            if sent.startswith("[") and "·" in sent:
                continue  # passage context line, not content
            alpha = [c for c in clean if c.isalpha()]
            if (alpha and sum(c.isupper() for c in alpha) / len(alpha) > 0.6
                    and not re.search(r"\d", clean)):
                # An ALL-CAPS heading is page furniture; an ALL-CAPS line that
                # carries a figure is a price table row and an answer
                # ("VISTI SCHENGEN (TIPO C): 90 euro").
                continue
            clean = clean.strip("*|# ").strip()
            toks = tokenize(clean)
            if not (30 <= len(clean) <= 400) or len(toks) < 5:
                continue
            if _is_furniture(clean):
                continue
            matched = {t for t in set(toks) if t in query_idf}
            gain = sum(query_idf[t] for t in matched)
            if gain <= 0:
                continue
            # a sentence that covers more of the question beats one that repeats a single term
            gain *= 1 + 0.6 * (len(matched) / max(len(query_idf), 1))
            align = _country_alignment(hit, mentioned, clean)
            if align == 0.0:
                continue
            gain *= _intent_boost(query, clean) * align
            if scope:
                heading = _nearest_heading(sentences, sent_idx)
                in_scope = any(p in heading.lower() or p in clean.lower() for p in scope)
                if not in_scope:
                    continue  # an address under another city's heading
                heading = heading.rstrip(".").strip()
                if heading and not any(p in clean.lower() for p in scope):
                    # the page lists addresses city by city; an address on its own
                    # does not say which city it is in, so carry the heading in
                    clean = f"{heading}: {clean}"
                gain *= 1.25
            scored.append((passage_weight * gain / (1 + 0.03 * len(toks)), clean, h_idx))
    scored.sort(key=lambda x: x[0], reverse=True)
    return scored


_WHICH_VISA = re.compile(
    r"which\s+(\w+\s+){0,2}visa|what\s+(\w+\s+){0,2}visa|kind of visa|type of visa"
    r"|какую визу|какая виза",
    re.I,
)


def compose(query: str, index: dict, k: int = 6, max_sentences: int = 4,
            use_llm: bool = True) -> dict:
    if _WHICH_VISA.search(query):
        # the page that defines the visa often ranks below the six best
        # passages, which are its sub-sections; widen before answering
        k = max(k, 10)
    hits = search(index, query, k=k)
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

    mentioned = countries_mentioned(query)
    extract, per_passage, seen_norm = [], {}, set()
    # A strict passage floor keeps the answer tight; when it leaves the answer
    # nearly empty, widen the search rather than show one lonely sentence.
    for score, sent, h_idx in _sentence_scores(q_idf, hits, query, mentioned):
        if len(extract) >= max_sentences:
            break
        if per_passage.get(h_idx, 0) >= MAX_PER_PASSAGE:
            continue
        norm = sent.lower()[:60]
        if norm in seen_norm:
            continue
        seen_norm.add(norm)
        per_passage[h_idx] = per_passage.get(h_idx, 0) + 1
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
        return ("No matching information found in the snapshot corpus. "
                "Check the official sources listed in data/sources.json.")
    lines = []
    if result["mode"] == "llm":
        lines.append(result["llm_text"])
    else:
        for e in result["extract"]:
            lines.append(f"- {e['text']} [{e['cite']}]")
        lines.append("")
        lines.append("(extractive answer: sentences quoted from the sources below; "
                     "set GEMINI_API_KEY or OPENAI_API_KEY for composed answers)")
    lines.append("")
    lines.append("Sources:")
    for s in result["sources"]:
        lines.append(f"[{s['n']}] {s['organisation']} — {s['title']}")
        lines.append(f"    {s['url']} (snapshot {s['fetched']})")
    lines.append("")
    lines.append("Not legal advice. Visa rules change; verify with the official source or embassy.")
    return "\n".join(lines)
