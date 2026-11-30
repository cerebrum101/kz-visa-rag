"""Hand-built multilingual query expansion lexicon.

The corpus is multilingual (EN, RU, FR, IT, KO, ZH) while users ask in any
language. A BM25 index has no cross-lingual signal, so query tokens are
expanded with equivalents from curated synonym groups before retrieval and
sentence scoring. Groups are deliberately small and high-precision.
"""

GROUPS = [
    {"visa", "виза", "визы", "визу", "визовая", "визовый", "visti", "비자", "签证"},
    {"schengen", "шенген", "шенгенская", "шенгенскую", "шенгенский"},
    {"usa", "america", "american", "u.s", "сша", "америка", "американская", "американскую"},
    {"uk", "britain", "british", "england", "британия", "британская", "великобритания", "англия"},
    {"france", "french", "франция", "французская", "францию", "france-visas"},
    {"germany", "german", "германия", "немецкая"},
    {"italy", "italian", "италия", "итальянская", "италию"},
    {"spain", "spanish", "испания", "испанская", "испанию"},
    {"netherlands", "dutch", "нидерланды", "голландия"},
    {"switzerland", "swiss", "швейцария"},
    {"japan", "japanese", "япония", "японскую", "японская", "японию"},
    {"korea", "korean", "корея", "корейская", "корею"},
    {"china", "chinese", "китай", "китайская", "китайскую"},
    {"canada", "canadian", "канада", "канадская", "канаду"},
    {"australia", "australian", "австралия", "австралийская", "австралию"},
    {"turkey", "turkiye", "turkish", "турция", "турецкая", "турцию"},
    {"uae", "emirates", "dubai", "оаэ", "эмираты", "дубай"},
    {"kazakhstan", "kazakhstani", "казахстан", "казахстана", "казахстанцев", "қазақстан"},
    {"fee", "fees", "cost", "price", "стоимость", "сколько", "стоит", "euro", "eur", "usd", "costa"},
    {"documents", "document", "docs", "документы", "документов", "документы", "paperwork"},
    {"appointment", "appointments", "запись", "записаться", "slot"},
    {"biometrics", "fingerprints", "биометрия", "биометрию"},
    {"tourist", "tourism", "visitor", "туристическая", "турист", "туристическую", "туризм"},
    {"b1", "b2", "business", "nonimmigrant"},
    {"apply", "application", "applying", "подать", "подача", "заявление", "оформить", "оформление", "demander"},
    {"centre", "center", "центр", "vac"},
    {"embassy", "consulate", "посольство", "консульство", "ambasciata", "ambassade"},
    {"requirements", "required", "требования", "нужно", "нужны", "need"},
    {"interview", "интервью", "собеседование"},
    {"processing", "рассмотрение", "обработка"},
    {"address", "адрес", "находится", "located"},
]

LOOKUP: dict[str, set[str]] = {}
for group in GROUPS:
    for token in group:
        LOOKUP.setdefault(token, set()).update(group - {token})


def _script(token: str) -> str:
    if any("\u0430" <= c <= "\u044f" or c == "\u0451" for c in token):
        return "cyrillic"
    if any("a" <= c <= "z" for c in token):
        return "latin"
    return "other"


CROSS_WEIGHT = 0.6


def expand_tokens(tokens: list[str]) -> dict[str, float]:
    """Query tokens with expansion weights.

    Original tokens and same-script morphological variants weigh 1.0;
    cross-language bridges weigh CROSS_WEIGHT so a Russian question can
    reach an English document without drowning out Russian sources on
    generic terms.
    """
    out = {t: 1.0 for t in tokens}
    for t in tokens:
        for extra in LOOKUP.get(t, ()):
            if extra in out or " " in extra:
                continue
            out[extra] = 1.0 if _script(extra) == _script(t) else CROSS_WEIGHT
    return out
