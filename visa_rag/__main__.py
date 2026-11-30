"""CLI: build / ask / eval / serve / corpus."""
import argparse
import json
import sys

from .answer import compose, render
from .cache import SemanticCache
from .chunk import parse_snapshot
from .index import SNAPSHOTS, build_index, load_index, save_index
from .router import route

_cache = None


def get_cache(index):
    global _cache
    if _cache is None:
        _cache = SemanticCache(index_version=index.get("built_at", ""))
    return _cache


def cmd_build(_args) -> int:
    index = build_index()
    path = save_index(index)
    print(f"indexed {len(index['passages'])} passages "
          f"from {len({p['source_id'] for p in index['passages']})} sources -> {path}")
    return 0


def cmd_ask(args) -> int:
    index = load_index()
    decision = route(args.question)
    cache = get_cache(index)
    if not args.no_cache:
        cached = cache.get(args.question)
        if cached is not None:
            cached = dict(cached)
            cached["cache_hit"] = True
            print(json.dumps(cached, ensure_ascii=False, indent=2) if args.json
                  else render(cached) + "\n\n[cache hit]")
            return 0
    result = compose(args.question, index, k=args.k, use_llm=not args.no_llm)
    result["routing"] = decision
    if not args.no_cache:
        cache.put(args.question, result)
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(render(result))
        print(f"\n[routed to: {decision['model']} "
              f"(score {decision['score']}, ~{decision['est_cost_units']} cost units)"
              + (f" — {', '.join(decision['reasons'])}" if decision["reasons"] else "") + "]")
    return 0


def cmd_eval(args) -> int:
    from .eval import main as eval_main
    return eval_main(args.eval_args)


def cmd_serve(args) -> int:
    from .serve import serve
    serve(args.port)
    return 0


def cmd_corpus(_args) -> int:
    rows = []
    for path in sorted(SNAPSHOTS.glob("*.md")):
        meta, body = parse_snapshot(path)
        rows.append((meta["source_id"], meta["country"], meta["organisation"],
                     meta.get("language", ""), meta.get("fetched", ""), len(body)))
    w = max(len(r[0]) for r in rows)
    total = 0
    for sid, country, org, lang, fetched, chars in rows:
        print(f"{sid:<{w}}  {country:<24} {org[:44]:<44} {lang:<3} {fetched} {chars:>7}")
        total += chars
    print(f"\n{len(rows)} snapshots, {total:,} chars")
    return 0


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] == "eval":
        # Route straight through so eval's own flags (--k, --min-retrieval,
        # --json) are never swallowed by the top-level parser.
        from .eval import main as eval_main
        return eval_main(argv[1:])
    ap = argparse.ArgumentParser(prog="visa_rag", description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("build").set_defaults(fn=cmd_build)
    p_ask = sub.add_parser("ask")
    p_ask.add_argument("question")
    p_ask.add_argument("--k", type=int, default=6)
    p_ask.add_argument("--json", action="store_true")
    p_ask.add_argument("--no-cache", action="store_true")
    p_ask.add_argument("--no-llm", action="store_true")
    p_ask.set_defaults(fn=cmd_ask)
    p_eval = sub.add_parser("eval", help="run the eval suite (flags: --k, --min-retrieval, --json)")
    p_eval.set_defaults(fn=cmd_eval)
    p_serve = sub.add_parser("serve")
    p_serve.add_argument("--port", type=int, default=8000)
    p_serve.set_defaults(fn=cmd_serve)
    sub.add_parser("corpus").set_defaults(fn=cmd_corpus)
    args = ap.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
