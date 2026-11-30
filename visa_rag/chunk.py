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
