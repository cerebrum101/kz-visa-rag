"""Query complexity routing: cheap extractive path vs. LLM path.

The router estimates how hard a question is and routes it to either the
free, deterministic extractive answerer ("small") or an LLM call ("large"),
mirroring cost-aware routing setups where simple traffic stays on cheap
models. Cost units are illustrative: 1 unit per extractive answer, 20 per
LLM call.
"""
import re

import re

WORD = re.compile(r"\w+", re.UNICODE)

COUNTRY_MARKERS = {
    "us": ["usa", "u.s", "us", "united states", "america", "american", "сша", "америк"],
    "uk": ["uk", "u.k", "britain", "british", "england", "великобритан", "британ", "англи"],
    "schengen": ["schengen", "шенген"],
    "germany": ["germany", "german", "герман"],
    "france": ["france", "french", "франц"],
    "italy": ["italy", "italian", "итали"],
    "spain": ["spain", "spanish", "испан"],
    "netherlands": ["netherlands", "dutch", "нидерланд", "голланд"],
    "switzerland": ["switzerland", "swiss", "швейцар"],
    "japan": ["japan", "japanese", "япон"],
    "korea": ["korea", "korean", "коре"],
    "china": ["china", "chinese", "китай"],
    "canada": ["canada", "canadian", "канад"],
    "australia": ["australia", "australian", "австрал"],
    "turkiye": ["turkey", "turkiye", "turkish", "турц"],
    "uae": ["uae", "emirates", "dubai", "оаэ", "эмират", "дуба"],
    "india": ["india", "indian", "инди"],
    "thailand": ["thailand", "thai", "таиланд", "тайланд", "тагип"],
    "vietnam": ["vietnam", "vietnamese", "вьетнам"],
    "egypt": ["egypt", "egyptian", "египет", "египт"],
    "saudi": ["saudi", "саудов", "сауди"],
    "sri lanka": ["sri lanka", "шри-ланк", "шри ланк"],
    "indonesia": ["indonesia", "bali", "индонез", "бали"],
    "poland": ["poland", "polish", "польш", "польск"],
    "czechia": ["czech", "чехи", "чешск"],
    "hungary": ["hungary", "hungarian", "венгр"],
    "new zealand": ["new zealand", "новая зеландия", "новой зеландии"],
    "malaysia": ["malaysia", "малайз"],
    "georgia": ["georgia", "georgian", "грузи"],
    "serbia": ["serbia", "serbian", "серби"],
    "oman": ["oman", "оман"],
    "singapore": ["singapore", "сингапур"],
    "uzbekistan": ["uzbekistan", "узбекистан"],
    "azerbaijan": ["azerbaijan", "азербайджан"],
    "kyrgyzstan": ["kyrgyzstan", "кыргыз", "киргиз"],
    "russia": ["russia", "russian", "росси"],
    "belarus": ["belarus", "беларус", "белорус"],
}

COMPARE_WORDS = {"compare", "versus", "vs", "difference", "easier", "easiest",
                 "cheaper", "cheapest", "faster", "fastest", "better", "which",
                 "сравни", "разница", "проще", "дешевле", "быстрее", "лучше", "какой", "какая"}
WH_WORDS = {"what", "how", "when", "where", "why", "who", "which", "как", "что",
            "когда", "где", "почему", "зачем", "сколько", "какой", "какие"}

COST_UNITS = {"small": 1, "large": 20}


def countries_mentioned(query: str) -> set[str]:
    tokens = set(WORD.findall(query.lower()))
    q = query.lower()
    found = set()
    for country, markers in COUNTRY_MARKERS.items():
        for m in markers:
            # word-boundary match for short latin markers, substring elsewhere
            if re.fullmatch(r"[a-z.]{2,5}", m):
                if m.rstrip(".") in tokens:
                    found.add(country)
                    break
            elif m in q:
                found.add(country)
                break
    if "schengen" in found and found & {"germany", "france", "italy", "spain", "netherlands", "switzerland"}:
        found.discard("schengen")  # one trip, named country
    if "thailand" in found:
        found.discard("thailand") if "taiwan" in found else None
    return found


def route(query: str) -> dict:
    tokens = re.findall(r"\w+", query.lower(), re.UNICODE)
    tok_set = set(tokens)
    score = 0
    reasons = []
    if len(tokens) > 12:
        score += 2
        reasons.append(f"long query ({len(tokens)} tokens)")
    n_countries = len(countries_mentioned(query))
    if n_countries >= 2:
        score += 3
        reasons.append(f"mentions {n_countries} destinations")
    if tok_set & COMPARE_WORDS:
        score += 2
        reasons.append("comparison wording")
    if len(tok_set & WH_WORDS) >= 2:
        score += 1
        reasons.append("multiple question words")
    if any(ch.isdigit() for ch in query):
        score += 1
        reasons.append("contains numbers/dates")
    if re.search(r"\b(and|и)\b", query.lower()) and n_countries >= 1 and len(tokens) > 8:
        score += 1
        reasons.append("multi-part question")
    model = "large" if score >= 4 else "small"
    return {
        "model": model,
        "score": score,
        "reasons": reasons,
        "est_cost_units": COST_UNITS[model],
    }
