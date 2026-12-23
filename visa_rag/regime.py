"""Exact, passport-aware lookup of the frozen MFA visa-regime table.

Do not infer a current law, choose an arbitrary conflicting row, or read a
foreign country's own passport-policy table as Kazakhstan's requirements.
"""
import re
import unicodedata
from functools import lru_cache

SOURCE_ID = "kz-govkz-visafree"
PASSPORT_LABELS = {"D": "diplomatic", "S": "service/official", "N": "ordinary"}
ALIASES = {
    "United States": ["US", "USA", "U.S.", "U.S.A.", "America", "American", "США", "Америка", "Америку"],
    "United Kingdom": ["UK", "U.K.", "Britain", "British", "England", "Великобритания", "Великобританию", "Британия", "Британию", "Англия", "Англию"],
    "United Arab Emirates": ["UAE", "U.A.E.", "Emirates", "Dubai", "ОАЭ", "Эмираты", "Дубай"],
    "Turkey": ["Türkiye", "Turkiye", "Turkish", "Турция", "Турцию", "Турции"],
    "Russian Federation": ["Russia", "Russian", "Россия", "Россию", "России"],
    "Republic of Korea": ["South Korea", "Korea", "Korean", "Южная Корея", "Южную Корею", "Корея", "Корею", "Кореи", "대한민국", "한국"],
    "DPRK (North Korea)": ["DPRK", "North Korea", "Северная Корея", "Северную Корею", "КНДР"],
    "Czech Republic": ["Czechia", "Czech", "Чехия", "Чехию", "Чехии"],
    "Côte d’Ivoire": ["Ivory Coast", "Cote d Ivoire", "Кот-д'Ивуар", "Кот д Ивуар"],
    "Cabo Verde": ["Cape Verde", "Кабо-Верде"],
    "Kongo-Kinshasa": ["DR Congo", "Democratic Republic of the Congo", "Democratic Republic of Congo", "Congo Kinshasa", "ДР Конго"],
    "Congo": ["Republic of the Congo", "Congo Brazzaville", "Конго"],
    "Burma (Myanmar)": ["Burma", "Myanmar", "Мьянма", "Мьянму"],
    "East Timor": ["Timor Leste", "Тимор-Лесте"],
    "Eswatini (until 2018, Swaziland)": ["Eswatini", "Swaziland", "Эсватини"],
    "Hong Kong (PRC)": ["Hong Kong", "Гонконг", "香港"],
    "Macao (PRC)": ["Macao", "Macau", "Макао", "澳门"],
    "Canada": ["Canadian", "Канада", "Канаду", "Канады", "Канаде"],
    "Japan": ["Japanese", "Япония", "Японию", "Японии", "日本"],
    "China": ["Chinese", "Китай", "Китая", "Китае", "中国"],
    "Germany": ["German", "Германия", "Германию", "Германии"],
    "France": ["French", "Франция", "Францию", "Франции"],
    "Italy": ["Italian", "Италия", "Италию", "Италии", "Итальянский", "Итальянская", "Итальянского"],
    "Spain": ["Spanish", "Испания", "Испанию", "Испании"],
    "Poland": ["Polish", "Польша", "Польшу", "Польше", "Польши"],
    "Netherlands": ["Dutch", "Holland", "Нидерланды", "Нидерландах", "Голландия"],
    "Switzerland": ["Swiss", "Швейцария", "Швейцарию", "Швейцарии"],
    "Hungary": ["Hungarian", "Венгрия", "Венгрию", "Венгрии"],
    "Australia": ["Australian", "Австралия", "Австралию", "Австралии"],
    "India": ["Indian", "Индия", "Индию", "Индии"],
    "Thailand": ["Thai", "Таиланд", "Тайланд", "Таиланда"],
    "Egypt": ["Egyptian", "Египет", "Египте", "Египта"],
    "Indonesia": ["Indonesian", "Bali", "Индонезия", "Индонезию", "Бали"],
    "Vietnam": ["Vietnamese", "Вьетнам", "Вьетнаме"],
    "Georgia": ["Georgian", "Грузия", "Грузию", "Грузии"],
    "Serbia": ["Serbian", "Сербия", "Сербию", "Сербии"],
    "Oman": ["Оман", "Омане"], "Singapore": ["Сингапур", "Сингапуре"],
    "Malaysia": ["Малайзия", "Малайзию", "Малайзии"],
    "New Zealand": ["Новая Зеландия", "Новую Зеландию", "Новой Зеландии"],
    "Uzbekistan": ["Узбекистан", "Узбекистане"], "Kyrgyzstan": ["Кыргызстан", "Киргизия", "Кыргызстане"],
    "Azerbaijan": ["Азербайджан", "Азербайджане", "Baku", "Баку"], "Belarus": ["Беларусь", "Белоруссия", "Беларуси"],
    "Saudi Arabia": ["Саудовская Аравия", "Саудовскую Аравию", "Саудовской Аравии"],
    "Sri Lanka": ["Шри-Ланка", "Шри-Ланку", "Шри-Ланке"],
    "Montenegro": ["Черногория", "Черногорию", "Черногории"],
    "Tajikistan": ["Таджикистан", "Таджикистане"],
    "Dominican Republic": ["Доминиканская Республика", "Доминиканскую Республику", "Доминиканской Республике"],
    "Dominica": ["Доминика", "Доминику", "Доминике"],
    "Burundi": ["Бурунди"],
    "Zambia": ["Замбия", "Замбию", "Замбии"],
    "Mexico": ["Мексика", "Мексику", "Мексике"],
    "Syria": ["Сирия", "Сирию", "Сирии"],
    "San Marino": ["Сан-Марино"],
    "North Macedonia": ["Северная Македония", "Северную Македонию"],
    "Argentina": ["Аргентина", "Аргентину", "Аргентине"],
}


@lru_cache(maxsize=2048)
def normalized(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text.casefold())
    cleaned = "".join(c for c in decomposed if not unicodedata.combining(c))
    return " ".join(re.findall(r"[^\W_]+", cleaned, re.UNICODE))


def table_rows(index: dict) -> list[dict]:
    rows = []
    for passage in index.get("passages", []):
        if passage.get("source_id") != SOURCE_ID:
            continue
        for line in passage.get("text", "").splitlines():
            if not line.startswith("|"):
                continue
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if len(cells) != 5 or not re.fullmatch(r"\d+\.?", cells[0]) or not all(cells[1:]):
                continue
            rows.append({"country": cells[1], "values": dict(zip(("D", "S", "N"), cells[2:])), "passage": passage})
    return rows


def match_destinations(query: str, rows: list[dict]) -> set[str]:
    """Exact phrase matches; the longer overlapping country wins (e.g. South Sudan)."""
    q = f" {normalized(query)} "
    found = []
    for name in sorted({r["country"] for r in rows}):
        for alias in [name, *ALIASES.get(name, [])]:
            alias = normalized(alias)
            if not alias:
                continue
            # A casual pronoun 'us' is not a destination unless the raw query uses US or visa context.
            if alias == "us" and not re.search(r"\bUS\b|\bus\s+(?:visitor|visa|embassy|passport|citizen)|\b(?:to|for|in)\s+us\b", query):
                continue
            for m in re.finditer(re.escape(f" {alias} "), q):
                start, end = m.start()+1, m.end()-1
                found.append((start, end, name))
    selected = []
    for a, b, name in sorted(found, key=lambda x: (-(x[1]-x[0]), x[0], x[2])):
        if any(a < y and x < b for x, y, _ in selected):
            continue
        selected.append((a,b,name))
    return {name for _,_,name in selected}


_POLICY_RE = re.compile(r"\b(?:visa[\s-]?free|visa regime|\d+[- ]day exemption|registration requirement[s]?|without registration|need to register|where to register|entry rules|visa requirement[s]?|visa required|visa on (?:the )?arrival|without (?:a |any )?visa|need (?:a |any )?visa|require (?:a |any )?visa|visa[- ]exempt)\b|безвиз|визасыз|без\s+виз|визу\s+по\s+прил[её]те|регистрирова|регистрац|(?:нужн\w*|требу\w*)\s+(?:ли\s+)?виз|визов\w+\s+режим", re.I)
_OPERATION_RE = re.compile(r"\b(?:fee[s]?|cost|price|how much|processing|documents?|appointment|biometrics|apply|application|interview)\b|стоимост|сколько\s+стоит|документ|рассмотр|подать|запис|биомет|собесед", re.I)
_SPECIAL_RE = re.compile(r"\b(?:transit|work visa|student visa|study visa|residence permit|dual nationality|dual citizen|minor child)\b|транзит|рабоч\w+\s+виз|студенческ\w+\s+виз|вид\s+на\s+жительств", re.I)


def passport_types(query: str) -> set[str]:
    q = query.casefold()
    result = set()
    for code, pattern in {
        "D":r"\bdiplomatic\b|дипломатическ|\bD\s+(?:passport|паспорт)",
        "S":r"\b(?:service|official)\s*(?:/\s*official\s*)?passports?\b|служебн\w*\s+паспорт|\bS\s+(?:passport|паспорт)",
        "N":r"\b(?:ordinary|regular|standard|normal)\s+(?:passport[s]?\b|(?:and|or|vs\.?)\s+(?:diplomatic|official|service))|обычн\w*\s+паспорт|\bN\s+(?:passport|паспорт)",
    }.items():
        if re.search(pattern,q,re.I): result.add(code)
    return result


@lru_cache(maxsize=4)
def _foreign_origin_pattern(names: tuple[str, ...]) -> re.Pattern:
    aliases = sorted({normalized(a) for name in names for a in [name, *ALIASES.get(name, [])]} - {""}, key=lambda a: (-len(a),a))
    alternatives = "|".join(map(re.escape,aliases))
    if not alternatives:
        return re.compile(r"(?!)")
    return re.compile(rf"\b(?:citizens?|nationals?|passport holders?)\s+(?:of|from)\s+(?:{alternatives})\b|\b(?:{alternatives})\s+(?:ordinary\s+|diplomatic\s+|official\s+|service\s+)?(?:citizens?|nationals?|passport holders?|passport)\b")


def explicit_foreign_origin(query: str, rows: list[dict]) -> bool:
    """Catch explicit non-KZ citizenship/passport phrases; ambiguity remains unknown."""
    q = normalized(query)
    names=tuple(sorted({r["country"] for r in rows}))
    if _foreign_origin_pattern(names).search(q):
        return True
    return bool(re.search(r"(?:гражданин|граждане|гражданство|паспорт)\s+(?:россии|сша|китая|индии|германии|франции|турции|кыргызстана|узбекистана)\b",q))


def _unresolved(query: str, status: str, notice: str) -> dict:
    return {"query":query, "mode":"none", "extract":[], "sources":[], "hits":[], "regime":{"status":status}, "notice":notice}


def regime_answer(query: str, index: dict) -> dict | None:
    rows = table_rows(index)
    if re.search(r"\b(?:guarantee|guaranteed|hypothetical|imaginary|fictional)\b|гарантиру|гипотетическ",query,re.I):
        return _unresolved(query,"unsupported","A frozen corpus cannot establish hypothetical future policy or guarantee an immigration decision. Consult the official authority.")
    if explicit_foreign_origin(query,rows):
        return _unresolved(query,"outside_scope","This corpus is for Kazakhstan passport holders only. Check the relevant nationality's official rules.")
    duration_question = re.search(r"\b\d+\s*(?:days?|weeks?|months?|дн(?:ей|я|и)|недел\w*|месяц\w*)\b",query,re.I) and re.search(r"passport|паспорт",query,re.I)
    if (not _POLICY_RE.search(query) and not duration_question) or _OPERATION_RE.search(query):
        return None
    if _SPECIAL_RE.search(query):
        return _unresolved(query,"missing","The general passport regime table does not establish these special-purpose requirements; verify with the destination's official authority.")
    countries = match_destinations(query,rows)
    types = passport_types(query)
    if len(countries) > 1 or len(types) > 1:
        return _unresolved(query,"ambiguous","Specify one destination and one passport type; the passport rules differ.")
    if not countries:
        # General zone questions (Schengen, entry/exit system) still go through scoped retrieval.
        if re.search(r"schengen|шенген|europe|европ",query,re.I): return None
        return _unresolved(query,"missing","No exact destination in the frozen Kazakhstan MFA visa-regime table. Do not infer another country's rule.")
    country = next(iter(countries)); passport = next(iter(types), "N")
    selected = [r for r in rows if r["country"]==country]
    if re.search(r"register|registration|регистрирова|регистрац",query,re.I) and not all("registration" in r["values"][passport].lower() for r in selected):
        return _unresolved(query,"missing","The selected passport-specific table cell does not establish registration requirements. Verify elsewhere with the destination authority.")
    values = list(dict.fromkeys(r["values"][passport] for r in selected))
    p = selected[0]["passage"]
    source = {"n":1, **{k:p[k] for k in ("source_id","title","organisation","country","url","fetched")}}
    assumption = not types
    status = "conflict" if len(values)>1 else "recorded"
    notice = ("The official frozen table contains conflicting rows for this country and passport type. Do not rely on either as a current rule; verify directly with the destination authority." if status=="conflict" else "Quoted from the Kazakhstan MFA snapshot, not live verification. Check the destination's official authority before travelling.")
    if assumption: notice = "Assuming ordinary Kazakhstan passport (N). " + notice
    return {"query":query,"mode":"regime","notice":notice,"regime":{"status":status,"country":country,"passport":passport,"values":values,"passage_ids":[r["passage"]["id"] for r in selected],"assumption":assumption},"extract":[{"text":f"{country} — {PASSPORT_LABELS[passport]} passport ({passport}): {value}","cite":1} for value in values],"sources":[source],"hits":[{"passage_id":r["passage"]["id"],"source_id":SOURCE_ID,"score":None} for r in selected]}


def scope_hits(query: str,index:dict,hits:list[dict],k:int) -> list[dict]:
    """Filter to named destination metadata rather than a foreign-policy table's body words."""
    rows=table_rows(index)
    if not rows:
        return hits[:k]  # smaller fixture/custom corpus without official table
    names=match_destinations(query,rows)
    schengen=bool(re.search(r"schengen|шенген|\betias\b|\bees\b",query,re.I))
    if re.search(r"\bds[ -]?160\b|\bb[ -]?1\s*/\s*b[ -]?2\b",query,re.I) and not names: names={"United States"}
    if not names and not schengen:
        # A generic fee or application question without a destination is not evidence-backed.
        return []
    def relevant(p):
        source_country=p.get("country","")
        if p.get("source_id")==SOURCE_ID: return False
        countries=match_destinations(source_country,rows)
        if names & countries: return True
        if schengen and not names and re.search(r"schengen",source_country,re.I): return True
        return False
    chosen=[p for p in hits if relevant(p)]
    # Don't silently represent a multi-country comparison by one country's evidence.
    present=set().union(*(match_destinations(p.get("country", ""),rows) for p in chosen)) if chosen else set()
    if len(names)>1 and not names<=present:return []
    return chosen[:k]
