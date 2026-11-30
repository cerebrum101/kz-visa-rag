import pathlib
import sys

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from visa_rag.answer import compose, render
from visa_rag.bm25 import BM25
from visa_rag.cache import SemanticCache
from visa_rag.chunk import chunk_document, parse_snapshot
from visa_rag.index import build_index, search
from visa_rag.router import route
from visa_rag.text import tokenize

META = {
    "source_id": "demo-uk",
    "title": "Demo UK page",
    "url": "https://example.gov/uk",
    "organisation": "Demo Gov UK",
    "country": "United Kingdom",
    "language": "en",
    "fetched": "2026-12-01",
}


def test_tokenize():
    assert tokenize("B1/B2 visa, США!") == ["b1", "b2", "visa", "сша"]


def test_chunk_adds_context_and_respects_headings():
    body = "# Fees\n\nThe visa fee is 100 USD paid online.\n\n# Documents\n\n" + \
           "Bring a valid passport with two blank pages. " * 8
    passages = chunk_document(META, body, target=200, min_len=30)
    assert len(passages) == 2
    assert all(p.startswith("[United Kingdom · Demo Gov UK]") for p in passages)
    assert "Fees" in passages[0]


def test_parse_snapshot_roundtrip(tmp_path):
    f = tmp_path / "x.md"
    f.write_text(
        "---\nsource_id: x\ntitle: \"T\"\nurl: https://e.example\n"
        "organisation: \"O\"\ncountry: \"C\"\nlanguage: en\nfetched: 2026-12-01\n"
        "tags: [\"a\"]\n---\n\nBody text here.\n"
    )
    meta, body = parse_snapshot(f)
    assert meta["source_id"] == "x" and meta["tags"] == ["a"]
    assert body.strip() == "Body text here."


def test_bm25_ranks_relevant_doc_first():
    bm = BM25().build([
        tokenize("schengen visa france documents appointment"),
        tokenize("japan tourist visa embassy astana ticket"),
    ])
    hits = bm.search(tokenize("japan visa astana"), k=1)
    assert hits[0][0] == 1


def test_router_routes_simple_and_complex():
    assert route("UK visa fee?")["model"] == "small"
    complex_q = route("Compare Schengen visa via France vs Germany and Japan tourist visa: "
                      "which is cheaper and faster in 2027?")
    assert complex_q["model"] == "large"
    assert complex_q["est_cost_units"] > route("UK visa fee?")["est_cost_units"]


def test_cache_exact_and_paraphrase():
    c = SemanticCache(threshold=0.85, index_version="v1")
    c.put("How much is the UK visitor visa?", {"answer": 1})
    assert c.get("How much is the UK visitor visa?") == {"answer": 1}
    assert c.get("how much is the uk visitor visa") == {"answer": 1}
    assert c.get("What documents for a Japan tourist visa?") is None
    other = SemanticCache(threshold=0.85, index_version="v2")
    other.entries = c.entries
    assert other.get("How much is the UK visitor visa?") is None


def _demo_index(tmp_path):
    d = tmp_path / "snap"
    d.mkdir()
    (d / "a.md").write_text(
        "---\nsource_id: demo-uk\ntitle: \"Demo UK page\"\nurl: https://example.gov/uk\n"
        "organisation: \"Demo Gov UK\"\ncountry: \"United Kingdom\"\nlanguage: en\n"
        "fetched: 2026-12-01\ntags: [\"uk\"]\n---\n\n"
        "# Visitor visa\n\nA Standard Visitor visa costs 115 GBP for up to 6 months. "
        "You can apply online 3 months before travel and need a valid passport. " * 4
    )
    return build_index(d)


def test_search_and_compose_citations(tmp_path):
    index = _demo_index(tmp_path)
    hits = search(index, "how much is a UK visitor visa", k=3)
    assert hits and hits[0]["source_id"] == "demo-uk"
    result = compose("how much is a UK visitor visa", index, use_llm=False)
    assert result["extract"], "extract should not be empty"
    assert result["sources"][0]["url"] == "https://example.gov/uk"
    assert result["sources"][0]["fetched"] == "2026-12-01"
    assert result["extract"][0]["cite"] == 1
    assert "115 GBP" in render(result)
