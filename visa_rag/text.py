"""Shared text utilities."""
import re

_WORD = re.compile(r"\w+", re.UNICODE)

STOPWORDS = {
    # English
    "the", "an", "of", "to", "in", "on", "at", "is", "are", "was", "were", "be",
    "been", "do", "does", "did", "how", "what", "when", "where", "which", "who",
    "whom", "why", "can", "could", "should", "would", "will", "shall", "may",
    "might", "must", "and", "or", "but", "if", "then", "than", "so", "as", "by",
    "for", "with", "from", "about", "into", "over", "after", "before", "between",
    "it", "its", "this", "that", "these", "those", "you", "your", "yours", "me",
    "my", "mine", "we", "our", "ours", "they", "their", "theirs", "he", "she",
    "him", "his", "her", "hers", "them", "not", "no", "yes", "any", "some",
    "much", "many", "more", "most", "such", "there", "here", "all", "each",
    # Russian
    "и", "в", "на", "с", "по", "что", "как", "это", "для", "из", "от", "до",
    "не", "за", "у", "о", "об", "при", "же", "ли", "бы", "то", "все", "его",
    "ее", "их", "мы", "вы", "он", "она", "оно", "они", "этот", "эта", "эти",
    "тот", "та", "те", "или", "но", "да", "нет", "если", "когда", "где", "куда",
    "откуда", "почему", "зачем", "так", "там", "здесь", "тут", "уже",
    "еще", "только", "даже", "мне", "мной", "меня", "вам", "вас", "нам", "нас",
    "сам", "сама", "свои", "свой", "своя", "мой", "моя", "мои", "твой", "твоя",
    "твои", "ваш", "ваша", "ваши", "наш", "наша", "наши", "какой", "какая",
    "какие", "который", "которая", "которые", "быть", "есть", "был", "была",
    "были", "будет", "будут", "можно", "нужно", "надо", "могу", "может", "могут",
    # French / Italian / Spanish / German (common)
    "le", "la", "les", "des", "une", "un", "et", "ou", "en", "au", "aux", "du",
    "de", "il", "elle", "il", "est", "son", "sa", "ses", "votre", "vous", "pour",
    "sur", "avec", "dans", "par", "plus", "non", "oui", "mais", "tout", "tous",
    "lo", "gli", "del", "della", "dei", "per", "con", "che", "una", "sul", "nel",
    "alla", "alle", "dal", "come", "sul", "anche", "sono", "sie", "und", "der",
    "die", "das", "ein", "eine", "ist", "mit", "auf", "zu", "den", "dem", "sich",
    "el", "los", "las", "una", "uno", "por", "para", "del", "que", "sus", "muy",
}


def tokenize(text: str) -> list[str]:
    """Lowercase unicode word tokens, stopwords removed. CJK tokenizes per character."""
    return [
        t
        for t in (tok.lower() for tok in _WORD.findall(text))
        if (len(t) > 1 or t.isdigit()) and t not in STOPWORDS
    ]


_MD_LINK = re.compile(r"\[([^\]]*)\]\(([^)]*)\)")


def strip_md_links(text: str) -> str:
    return _MD_LINK.sub(lambda m: m.group(1) or m.group(2), text)


_SENT = re.compile(r"(?<=[.!?])\s+")


def split_sentences(text: str) -> list[str]:
    out = []
    for line in text.splitlines():
        line = line.strip().lstrip("#*->").strip()
        if not line:
            continue
        out.extend(s.strip() for s in _SENT.split(line) if s.strip())
    return out
