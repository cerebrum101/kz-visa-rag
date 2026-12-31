"""Retrieval + answer evaluation against a hand-written question set."""
import argparse
import json
import pathlib

from .answer import compose
from .index import load_index, search

QUESTIONS = pathlib.Path(__file__).resolve().parent.parent / "eval" / "questions.json"


def run_eval(index: dict, k: int = 5, verbose: bool = True) -> dict:
    questions = json.loads(QUESTIONS.read_text())
    rows = []
    for q in questions:
        hits = search(index, q["q"], k=k)
        got_sources = [h["source_id"] for h in hits]
        retrieval_hit = any(s in got_sources for s in q["expect_sources"])
        result = compose(q["q"], index, k=k, use_llm=False)
        text = " ".join(e["text"] for e in result["extract"]).lower()
        keyword_hit = any(kw.lower() in text for kw in q.get("expect_any", []))
        cited = {s["source_id"] for e in result["extract"]
                 for s in result["sources"] if s["n"] == e["cite"]}
        forbidden_cited = sorted(cited & set(q.get("forbid_sources", [])))
        rows.append({
            "q": q["q"],
            "retrieval_hit": retrieval_hit,
            "keyword_hit": keyword_hit,
            "forbidden_cited": forbidden_cited,
            "got_sources": got_sources,
            "expect_sources": q["expect_sources"],
        })
        if verbose:
            mark = "OK " if retrieval_hit else "MISS"
            kw = "kw+" if keyword_hit else "kw-"
            print(f"[{mark} {kw}] {q['q'][:70]}  -> {got_sources[:3]}")
    n = len(rows)
    return {
        "n": n,
        "retrieval_at_k": sum(r["retrieval_hit"] for r in rows) / n,
        "extract_keyword_rate": sum(r["keyword_hit"] for r in rows) / n,
        "forbidden_citation_rate": sum(bool(r["forbidden_cited"]) for r in rows) / n,
        "k": k,
        "rows": rows,
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--k", type=int, default=5)
    ap.add_argument("--min-retrieval", type=float, default=0.80)
    ap.add_argument("--min-extract", type=float, default=0.0,
                    help="minimum share of questions whose expected fact reaches the answer")
    ap.add_argument("--max-forbidden", type=float, default=1.0,
                    help="maximum share of questions allowed to cite a source listed in forbid_sources")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    index = load_index()
    report = run_eval(index, k=args.k, verbose=not args.json)
    if args.json:
        print(json.dumps({k: v for k, v in report.items() if k != "rows"}, indent=2))
    else:
        print(f"\nretrieval@{args.k}: {report['retrieval_at_k']:.0%}  "
              f"extract keyword coverage: {report['extract_keyword_rate']:.0%}  "
              f"forbidden citations: {report['forbidden_citation_rate']:.0%}  (n={report['n']})")
    ok = (report["retrieval_at_k"] >= args.min_retrieval
          and report["extract_keyword_rate"] >= args.min_extract
          and report["forbidden_citation_rate"] <= args.max_forbidden)
    return 0 if ok else 1


if __name__ == "__main__":  # python -m visa_rag.eval used to exit 0 doing nothing
    raise SystemExit(main())
