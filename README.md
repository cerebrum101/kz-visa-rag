# kz-visa-rag

A retrieval-augmented assistant that answers visa questions **for citizens of Kazakhstan** using
only snapshots of **official sources**: embassies and consulates in Kazakhstan, government visa
pages, and the official visa application centres operating in the country (VFS Global, TLScontact,
BLS, CVASC). Every answer cites the exact source passage it came from, with the URL and the date
the page was snapshotted.

**Live demo:** https://cerebrum101.github.io/kz-visa-rag/ - retrieval runs client-side; questions
without a precomputed answer go to a small always-on proxy (Cloudflare Worker) that answers with a
live LLM call, protected by Turnstile CAPTCHA, per-IP and global daily caps (see "Live answer proxy").

Ask in English or Russian. The corpus is multilingual (EN, RU, FR, IT, KO, ZH).

## Live answer proxy

The static demo answers from local retrieval first. For any other question it calls a small
Cloudflare Worker (`proxy/worker.js`, deployed at `https://kz-visa-rag-ask.ataykimwork.workers.dev`)
that composes a cited answer with Workers AI (`@cf/meta/llama-3.3-70b-instruct-fp8-fast`).

Abuse and cost protection, all fail-closed:

- **Turnstile CAPTCHA** (managed mode) verified server-side on every `/ask` call; no token, no answer.
- **Per-IP limit:** 30 answers/hour (in-isolate best effort).
- **Global daily cap:** 300 answers/day across all visitors, backed by Workers KV; a KV error
  closes the endpoint rather than opening it.
- **Provider-side hard cap:** Workers AI free tier is 10,000 neurons/day with no card attached,
  so overage errors out - there is no billing path. If any layer trips, the demo falls back to
  quoting the source passages directly and says why.
- The worker only accepts passage IDs that exist in the published index, so it cannot be turned
  into a general-purpose LLM proxy with arbitrary context.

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
- **LLM-composed (live):** the demo's ask proxy calls [Cloudflare Workers AI](https://developers.cloudflare.com/workers-ai/) (free tier, no card). For offline/precomputed composition set `GEMINI_API_KEY` (free [Gemini API](https://ai.google.dev/) tier)
  tier - no credit card, any PAT works, higher limits with the GitHub Student Developer Pack),
  `GEMINI_API_KEY` or `OPENAI_API_KEY`, and the same passages are composed into a fluent answer
  under a strict prompt (cite every claim, answer only from the passages, say when the sources
  don't cover the question). Citations point to the same source list.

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
| `visa_rag/llm.py` | Optional Gemini / OpenAI-compatible composition, strict grounding prompt (GitHub Models provider disabled: service retired 2026-07-30) |
| `scripts/check_updates.py` | Re-fetches every official source, diffs against the snapshots, logs changes to `data/updates.json` |
| `scripts/precompute_answers.py` | Generates LLM answers for the known question set in CI into `docs/answers.json` when `GEMINI_API_KEY` is configured; skips cleanly otherwise |
| `.github/workflows/update.yml` | The 24/7 monitor: every 6 hours re-checks all sources, rebuilds the index and demo, refreshes LLM answers, commits only on change |
| `visa_rag/eval.py` | 32-question eval: retrieval@k hit rate + extract keyword coverage, CI-gated |
| `visa_rag/serve.py` | Stdlib HTTP server: static demo + JSON API |
| `docs/` | Static demo (GitHub Pages): the same pipeline reimplemented in client-side JS over the exported index |

## Evaluation

Run on 2026-12-01 against 701 passages from 46 official snapshots
(32 hand-written questions in English, Russian and French, each with expected sources and keywords):

- **retrieval@5: 100%** (32/32: an expected source is in the top 5 for every question)
- **extract keyword coverage: 56%** (extractive mode quotes sentences verbatim and may rank a
  correct-but-keyword-free sentence first; the LLM mode turns retrieved passages into complete
  answers - see Answer modes)
- unit tests: `python -m pytest tests -q` (10 tests: tokenizer, chunking, BM25 ranking, cache,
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

46 official sources (2026-12-01): US (travel.state.gov, kz.usembassy.gov, official scheduling),
UK (GOV.UK ×5), Schengen (Germany, France + TLScontact + France-visas, Italy ×3, Netherlands,
Switzerland, Spain/BLS ×2, EU EES/ETIAS, VFS centre pages), Japan (embassy in KZ + MOFA),
South Korea (embassy notice), China (embassy + CVASC Astana ×2), Canada (IRCC ×3), Australia
(Home Affairs), Turkiye (MFA), Kazakhstan MFA travel advice + the MFA's full visa-regime
table for KZ citizens (~170 countries), India (embassy in Astana + e-Visa portal), Thailand
(embassy in Astana), Egypt (e-Visa FAQ), Poland (consular pages ×2), Czech Republic (embassy in
Astana), Hungary (embassy in Astana), Indonesia (e-Visa). Full list with per-source dates:
`python -m visa_rag corpus` or `data/sources.json`.

Only official domains are admitted: `*.gov`, `*.gov.uk`, `*.usembassy.gov`, `*.diplo.de`,
`*.esteri.it`, `*.diplomatie.gouv.fr`, `france-visas.gouv.fr`, `*.eda.admin.ch`, `*.mofa.go.kr`,
`*.emb-japan.go.jp`, `*.mofa.go.jp`, `*.canada.ca`, `*.homeaffairs.gov.au`, `*.europa.eu`,
`*.gov.kz`, `*.mfa.gov.tr`, `*.china-embassy.gov.cn`, and the official application centres
(`visa.vfsglobal.com`, `visas-fr.tlscontact.com`, `kz.blsspainvisa.com`, `visaforchina.cn`).

## Live monitoring

A scheduled GitHub Actions job (`update.yml`, every 6 hours, $0) re-fetches every official
source, diffs the text against the stored snapshot, and appends any change to the updates feed
shown on the demo page (`docs/updates.json`). That is how new fees, requirement changes and
consulate announcements surface within hours instead of going stale. The same job refreshes the
live AI answers via the Cloudflare Worker proxy (Workers AI free tier); precomputed answers when a Gemini key is configured in CI
(`models: read` on the automatic `GITHUB_TOKEN`, no key or card needed). Note: GitHub pauses
scheduled workflows after 60 days of repo inactivity - any commit re-arms them.

### Running the LLM path yourself

| Option | Cost | How |
| --- | --- | --- |
| Cloudflare Workers AI (live proxy) | free (10k neurons/day, no card) | no key needed; runs inside the Worker with the `AI` binding |
| Gemini API (precompute, optional) | free tier | `GEMINI_API_KEY`; add as an Actions secret to regenerate `answers.json` |
| Gemini / OpenAI-compatible | paid | `GEMINI_API_KEY`, or `OPENAI_API_KEY` (+ `OPENAI_BASE_URL` for proxies) |
| Small model on a cheap VPS | ~$4/mo | point `OPENAI_BASE_URL` at your own vLLM/Ollama endpoint |

## Roadmap

- [x] Scheduled re-fetch with diff detection and a "sources changed" feed (every 6h, Actions)
- [x] Live LLM answers via the Cloudflare Worker proxy (Workers AI free tier), CAPTCHA- and quota-protected
- [ ] GraphRAG-style multi-hop index for comparison questions
- [ ] Embedding retrieval (multilingual-e5) alongside BM25, hybrid fusion
- [ ] On-demand LLM answering for arbitrary questions (needs a tiny always-on proxy, e.g. a free Cloudflare Worker holding the token - the static site alone cannot keep a secret)

## Disclaimer

Not legal advice and not an official service. Visa rules change without notice; each answer shows
the snapshot date, and the linked official page is always the authority. Verify with the embassy,
consulate or official visa centre before applying.

## License

MIT © Atay Kim
