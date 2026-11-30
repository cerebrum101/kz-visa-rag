"""Split snapshot markdown files into citable passages."""
import json
import pathlib
import re

FRONT = re.compile(r"\A---\n(.*?)\n---\n\n", re.DOTALL)


def parse_snapshot(path: pathlib.Path) -> tuple[dict, str]:
    raw = path.read_text(encoding="utf-8")
    m = FRONT.match(raw)
    if not m:
        raise ValueError(f"{path}: missing frontmatter")
    meta = {}
    for line in m.group(1).splitlines():
        key, _, val = line.partition(":")
        val = val.strip()
        try:
            meta[key.strip()] = json.loads(val)
        except (json.JSONDecodeError, ValueError):
            meta[key.strip()] = val
    return meta, raw[m.end():]


def chunk_document(meta: dict, body: str, target: int = 900, min_len: int = 120) -> list[str]:
    """Group paragraphs under their headings into ~`target`-char passages.

    Every passage is prefixed with a context line naming the country and
    organisation, so a passage retrieved on its own still identifies where
    it came from.
    """
    passages = []
    heading = ""
    buf: list[str] = []

    def flush():
        nonlocal buf
        text = "\n\n".join(buf).strip()
        buf = []
        if len(text) < min_len:
            return
        ctx = f"[{meta.get('country', '')} · {meta.get('organisation', '')}]"
        passages.append((ctx + "\n" + text).strip())

    for block in re.split(r"\n\s*\n", body):
        b = block.strip()
        if not b:
            continue
        if b.startswith("|"):
            # Markdown table: index each data row as its own passage so a
            # per-country row (e.g. the KZ MFA visa-regime table) is
            # retrievable on its own instead of being diluted in a chunk.
            for row in b.splitlines():
                cells = [c.strip() for c in row.strip().strip("|").split("|")]
                if not cells or all(set(c) <= set("-: ") for c in cells):
                    continue  # separator row
                if any(c.lower() in {"№", "no.", "country", "страна"} for c in cells):
                    heading = " | ".join(c for c in cells if c)
                    continue  # header row becomes context for the data rows
                ctx = (f"[{meta.get('country', '')} · {meta.get('organisation', '')}]"
                       + (f" ({heading})" if heading else ""))
                passages.append((ctx + "\n" + row.strip()).strip())
            continue
        if b.startswith("#"):
            flush()
            heading = b.lstrip("#").strip()
            if heading:
                buf.append(heading + ".")
            continue
        buf.append(b)
        if sum(len(x) for x in buf) >= target:
            flush()
    flush()
    return passages
