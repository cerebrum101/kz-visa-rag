#!/usr/bin/env python3
"""Export the index + lexicons into docs/index.json for the static demo.

The GitHub Pages demo runs the same pipeline client-side in JavaScript:
weighted BM25 over the passage postings, multilingual query expansion,
country boost and intent-boosted sentence extraction.
"""
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from visa_rag.index import BUILD  # noqa: E402
from visa_rag.router import COUNTRY_MARKERS  # noqa: E402
from visa_rag.synonyms import LOOKUP  # noqa: E402

def main() -> None:
    index = json.loads(BUILD.read_text())
    payload = {
        "built_at": index["built_at"],
        "passages": index["passages"],
        "bm25": index["bm25"],
        "synonyms": {k: sorted(v) for k, v in LOOKUP.items()},
        "country_markers": COUNTRY_MARKERS,
    }
    out = ROOT / "docs" / "index.json"
    out.write_text(json.dumps(payload, ensure_ascii=False))
    print(f"wrote {out} ({out.stat().st_size // 1024} KB, {len(index['passages'])} passages)")

if __name__ == "__main__":
    main()
