#!/usr/bin/env python3
"""Pre-compute LLM answers for the known question set (docs/answers.json).

The static Pages demo has no server, so LLM-composed answers are generated
here - in CI, using the free GitHub Models tier via the workflow's
GITHUB_TOKEN - and shipped with the site. The demo serves them for matching
questions and falls back to extractive mode otherwise.

No provider configured -> writes nothing and exits 0 (extractive still works).
"""
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from visa_rag.index import load_index  # noqa: E402
from visa_rag.answer import compose  # noqa: E402
from visa_rag import llm  # noqa: E402

EXTRA_QUESTIONS = [
    "How much does a Schengen visa through Italy cost?",
    "Where do I apply for a Netherlands Schengen visa?",
    "Do citizens of Kazakhstan need a visa for Turkey?",
    "What is the EES at the Schengen border?",
    "Address of the Chinese visa centre in Astana",
]


def main() -> int:
    if llm.provider() is None:
        print("no LLM provider configured; skipping (extractive demo unaffected)")
        return 0
    index = load_index()
    questions = [q["q"] for q in json.loads((ROOT / "eval" / "questions.json").read_text())]
    questions += [q for q in EXTRA_QUESTIONS if q not in questions]
    out = {}
    for q in questions:
        result = compose(q, index, use_llm=True)
        if result.get("llm_text"):
            out[q] = {"answer": result["llm_text"], "sources": result["sources"],
                      "model": llm.provider()}
            print(f"ok    {q[:70]}", flush=True)
        else:
            print(f"skip  {q[:70]}", flush=True)
    if out:
        (ROOT / "docs" / "answers.json").write_text(json.dumps(
            {"provider": llm.provider(), "built_at": index.get("built_at"), "answers": out}, ensure_ascii=False))
        print(f"\nwrote docs/answers.json with {len(out)} answers")
    return 0


if __name__ == "__main__":
    sys.exit(main())
