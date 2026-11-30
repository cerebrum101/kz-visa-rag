# kz-visa-rag

A retrieval-augmented assistant that answers visa questions **for citizens of Kazakhstan** using
only snapshots of **official sources**: embassies and consulates in Kazakhstan, government visa
pages, and the official visa application centres operating in the country (VFS Global, TLScontact,
BLS, CVASC). Every answer cites the exact source passage it came from, with the URL and the date
the page was snapshotted.

**Live demo (static, runs fully client-side):** https://cerebrum101.github.io/kz-visa-rag/

Ask in English or Russian. The corpus is multilingual (EN, RU, FR, IT, KO, ZH).

## Why

Visa information for Kazakhstanis is scattered across dozens of embassy sites, each in a different
language and format, and aggregators are often outdated or wrong. This project pulls the primary
sources into one searchable, citable corpus and answers strictly from it, with dates on every
snapshot so staleness is visible instead of hidden.

## Quickstart

```bash
git clone https://github.com/cerebrum101/kz-visa-rag && cd kz-visa-rag

python -m visa_rag build          # build the BM25 index from data/snapshots
python -m visa_rag ask "How much does a US B1/B2 visa cost?"
python -m visa_rag ask "Какие документы нужны для туристической визы в Японию?"
python -m visa_rag eval           # retrieval + answer evaluation (26 questions)
python -m visa_rag serve --port 8000   # local demo: UI + /api/ask?q=...
python -m visa_rag corpus         # list the snapshot corpus
```

The core runtime is **Python standard library only**. Re-fetching snapshots needs
`pip install -r requirements-dev.txt`, then `python scripts/fetch_sources.py`.

### Answer modes

- **Extractive (default, offline):** the strongest sentences from the top passages are quoted with
  numbered citations. No hallucination surface: every sentence is verbatim from a cited source.
- **LLM-composed (optional):** set `GEMINI_API_KEY` or `OPENAI_API_KEY` and the same passages are
  composed into a fluent answer under a strict prompt (cite every claim, answer only from the
  passages, say when the sources don't cover the question). Citations point to the same source list.

## How it works

```
data/sources.json ──> scripts/fetch_sources.py ──> data/snapshots/*.md   (official pages, dated)
                                                        │
                                              chunking (~900 chars, context line
                                              [country · organisation] per passage)
                                                        │
                                pure-Python BM25 (Okapi, k1=1.5 b=0.75)
                                                        │
        multilingual query expansion (hand-built EN/RU/FR/IT/KO/ZH lexicon;
        same-script variants weigh 1.0, cross-language bridges 0.6)
                                                        │
              country-aware rerank (named destination boosted, off-country damped)
                                                        │
                     intent-aware sentence extraction (fee/date/address patterns)
                                                        │
                                   cited answer ([1] → source URL + snapshot date)
```

### Components

| Module | What it does |
| --- | --- |
| `visa_rag/bm25.py` | Okapi BM25, serializable postings index |
| `visa_rag/synonyms.py` | 32-group multilingual expansion lexicon with script-aware weights |
| `visa_rag/router.py` | Cost-aware routing: query complexity score routes simple questions to the free extractive path, multi-country/comparison questions to the LLM path (illustrative cost units: 1 vs 20) |
| `visa_rag/cache.py` | Semantic answer cache: exact-normalized + cosine over hashed char-3-gram vectors, stamped with the index build date so a refreshed corpus invalidates stale answers |
| `visa_rag/answer.py` | Sentence-level extraction with fee/duration/address intent boosts; citation numbering by retrieval rank |
| `visa_rag/llm.py` | Optional Gemini / OpenAI-compatible composition, strict grounding prompt |
| `visa_rag/eval.py` | 26-question eval: retrieval@k hit rate + extract keyword coverage, CI-gated |
| `visa_rag/serve.py` | Stdlib HTTP server: static demo + JSON API |
| `docs/` | Static demo (GitHub Pages): the same pipeline reimplemented in client-side JS over the exported index |

## Evaluation

Run on 2026-12-01 against 324 passages from 36 official snapshots
(26 hand-written questions in English, Russian and French, each with expected sources and keywords):

- **retrieval@5: 100%** — an expected source is in the top 5 passages for every question
- **extract keyword coverage: 58%** — share of questions where the extracted sentences contain an
  expected keyword (a strict lower bound on answer quality: correct content may rank below the
  keyword-matching sentence in extractive mode)
- unit tests: `python -m pytest tests -q` (7 tests: tokenizer, chunking, BM25 ranking, cache,
  router, end-to-end compose with citations)
- CI: GitHub Actions runs tests + build + eval with a retrieval floor of 85%

Known limitations (honest ones):

- BM25 is lexical. Multi-hop comparisons ("which is cheaper, UK or Schengen, and how long does
  each take") retrieve the right pages but extractive composition is shallow — this is where the
  LLM mode or a graph index (GraphRAG-style) would go next.
- CJK sources tokenize per character; Korean/Chinese retrieval is coarser.
- Table-heavy pages (fee tables) read as fragments; row-to-column context is not modelled.
- The corpus covers the destinations Kazakhstanis ask about most; adding a source is one entry in
  `data/sources.json` + `python scripts/fetch_sources.py && python -m visa_rag build`.

## Corpus

36 official sources (2026-12-01): US (travel.state.gov, kz.usembassy.gov, official scheduling),
UK (GOV.UK ×5), Schengen (Germany, France + TLScontact + France-visas, Italy ×3, Netherlands,
Switzerland, Spain/BLS ×2, EU EES/ETIAS, VFS centre pages), Japan (embassy in KZ + MOFA),
South Korea (embassy notice), China (embassy + CVASC Astana ×2), Canada (IRCC ×3), Australia
(Home Affairs), Turkiye (MFA), Kazakhstan MFA travel advice. Full list with per-source dates:
`python -m visa_rag corpus` or `data/sources.json`.

Only official domains are admitted: `*.gov`, `*.gov.uk`, `*.usembassy.gov`, `*.diplo.de`,
`*.esteri.it`, `*.diplomatie.gouv.fr`, `france-visas.gouv.fr`, `*.eda.admin.ch`, `*.mofa.go.kr`,
`*.emb-japan.go.jp`, `*.mofa.go.jp`, `*.canada.ca`, `*.homeaffairs.gov.au`, `*.europa.eu`,
`*.gov.kz`, `*.mfa.gov.tr`, `*.china-embassy.gov.cn`, and the official application centres
(`visa.vfsglobal.com`, `visas-fr.tlscontact.com`, `kz.blsspainvisa.com`, `visaforchina.cn`).

## Roadmap

- [ ] GraphRAG-style multi-hop index for comparison questions
- [ ] Embedding retrieval (multilingual-e5) alongside BM25, hybrid fusion
- [ ] Scheduled re-fetch with diff detection and a "sources changed since snapshot" report
- [ ] Australia/UK centre pages that need a JS browser to read (current Australia snapshot is thin)

## Disclaimer

Not legal advice and not an official service. Visa rules change without notice; each answer shows
the snapshot date, and the linked official page is always the authority. Verify with the embassy,
consulate or official visa centre before applying.

## License

MIT © Atay Kim
