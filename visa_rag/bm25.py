"""Pure-Python Okapi BM25 over a passage collection."""
import math
from collections import Counter


class BM25:
    def __init__(self, k1: float = 1.5, b: float = 0.75):
        self.k1 = k1
        self.b = b
        self.postings: dict[str, list[list]] = {}
        self.doc_len: list[int] = []
        self.avgdl: float = 0.0

    def build(self, docs: list[list[str]]) -> "BM25":
        self.doc_len = [len(d) for d in docs]
        self.avgdl = sum(self.doc_len) / max(1, len(docs))
        postings: dict[str, list[list]] = {}
        for i, doc in enumerate(docs):
            for term, tf in Counter(doc).items():
                postings.setdefault(term, []).append([i, tf])
        self.postings = postings
        return self

    def idf(self, term: str) -> float:
        n = len(self.doc_len)
        df = len(self.postings.get(term, ()))
        return math.log(1 + (n - df + 0.5) / (df + 0.5))

    def search(self, query_terms: list[str], k: int = 6,
               weights: dict[str, float] | None = None) -> list[tuple[int, float]]:
        scores: dict[int, float] = {}
        for term in query_terms:
            post = self.postings.get(term)
            if not post:
                continue
            mult = weights.get(term, 1.0) if weights else 1.0
            idf = self.idf(term) * mult
            for doc_idx, tf in post:
                dl = self.doc_len[doc_idx] or 1
                norm = 1 - self.b + self.b * dl / (self.avgdl or 1)
                scores[doc_idx] = scores.get(doc_idx, 0.0) + idf * tf * (self.k1 + 1) / (tf + self.k1 * norm)
        ranked = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)
        return [(i, s) for i, s in ranked[:k] if s > 0]

    def to_dict(self) -> dict:
        return {
            "k1": self.k1,
            "b": self.b,
            "avgdl": self.avgdl,
            "doc_len": self.doc_len,
            "postings": self.postings,
        }

    @classmethod
    def from_dict(cls, d: dict) -> "BM25":
        bm = cls(d["k1"], d["b"])
        bm.avgdl = d["avgdl"]
        bm.doc_len = d["doc_len"]
        bm.postings = {t: [[i, tf] for i, tf in ps] for t, ps in d["postings"].items()}
        return bm
