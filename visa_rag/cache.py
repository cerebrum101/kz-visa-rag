"""Semantic answer cache.

Exact-normalized hits plus approximate hits via cosine similarity over
hashed character 3-gram vectors. Caches composed answers so repeated or
near-duplicate questions skip retrieval+generation entirely. Every entry
is stamped with the index build date so a refreshed corpus invalidates
old answers.
"""
import json
import math
import re
import unicodedata


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).lower()
    return " ".join(re.findall(r"\w+", text, re.UNICODE))


def _vec(text: str, dims: int = 4096) -> dict[int, float]:
    v: dict[int, float] = {}
    padded = f"  {normalize(text)}  "
    for i in range(len(padded) - 2):
        g = padded[i:i + 3]
        h = hash(g) % dims
        v[h] = v.get(h, 0.0) + 1.0
    norm = math.sqrt(sum(x * x for x in v.values())) or 1.0
    return {k: x / norm for k, x in v.items()}


def _cos(a: dict[int, float], b: dict[int, float]) -> float:
    small, big = (a, b) if len(a) < len(b) else (b, a)
    return sum(w * big.get(k, 0.0) for k, w in small.items())


class SemanticCache:
    def __init__(self, threshold: float = 0.90, index_version: str = ""):
        self.threshold = threshold
        self.index_version = index_version
        self.entries: list[dict] = []

    def get(self, query: str) -> dict | None:
        qv = _vec(query)
        qn = normalize(query)
        best, best_sim = None, 0.0
        for e in self.entries:
            if e["index_version"] != self.index_version:
                continue
            if e["normalized"] == qn:
                return e["payload"]
            sim = _cos(qv, {int(k): v for k, v in e["vec"].items()})
            if sim > best_sim:
                best, best_sim = e, sim
        if best is not None and best_sim >= self.threshold:
            return best["payload"]
        return None

    def put(self, query: str, payload: dict) -> None:
        self.entries.append(
            {
                "normalized": normalize(query),
                "vec": {str(k): v for k, v in _vec(query).items()},
                "index_version": self.index_version,
                "payload": payload,
            }
        )

    def to_json(self) -> str:
        return json.dumps(
            {"threshold": self.threshold, "index_version": self.index_version,
             "entries": self.entries},
            ensure_ascii=False,
        )

    @classmethod
    def from_json(cls, raw: str) -> "SemanticCache":
        d = json.loads(raw)
        c = cls(d["threshold"], d["index_version"])
        c.entries = d["entries"]
        return c
