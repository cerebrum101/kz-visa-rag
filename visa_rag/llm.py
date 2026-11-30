"""Optional LLM answer composition.

Default mode is fully offline and extractive. If credentials are present in
the environment, an LLM can compose a fluent answer instead, still strictly
grounded in the retrieved passages and required to cite them.

Supported providers (first match wins):
  - Gemini:            GEMINI_API_KEY  (model via GEMINI_MODEL, default gemini-2.0-flash)
  - GitHub Models:     GITHUB_TOKEN or GH_MODELS_TOKEN  - free tier, no credit card.
                       Endpoint https://models.github.ai/inference, model via
                       GH_MODELS_MODEL (default openai/gpt-4o-mini). In GitHub
                       Actions the automatic GITHUB_TOKEN works with the
                       `models: read` permission; locally create any PAT at
                       https://github.com/settings/personal-access-tokens/new
                       (no scopes needed). GitHub Student Developer Pack
                       members get higher limits.
  - OpenAI-compatible: OPENAI_API_KEY  (OPENAI_BASE_URL default https://api.openai.com/v1,
                                        OPENAI_MODEL default gpt-4o-mini)
"""
import json
import os
import urllib.request

PROMPT = """You are a visa information assistant for citizens of Kazakhstan.
Answer the question using ONLY the numbered source passages below.
Rules:
- Cite the passage number in square brackets, e.g. [1], for every claim.
- If the passages do not cover the question, say so plainly and advise the
  user to check the linked official source or the embassy/consulate directly.
- Answer in the language of the question.
- Be concise and factual. Never invent fees, dates or requirements.

Question: {question}

Passages:
{passages}
"""


def provider() -> str | None:
    if os.environ.get("GEMINI_API_KEY"):
        return "gemini"
    if os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_MODELS_TOKEN"):
        return "github"
    if os.environ.get("OPENAI_API_KEY"):
        return "openai"
    return None


def _post(url: str, payload: dict, headers: dict) -> dict:
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json", **headers},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=45) as resp:
        return json.loads(resp.read().decode())


def generate(question: str, passages: list[dict]) -> str | None:
    p = provider()
    if p is None:
        return None
    numbered = "\n\n".join(
        f"[{i + 1}] ({h['organisation']}, fetched {h['fetched']}, {h['url']})\n{h['text']}"
        for i, h in enumerate(passages)
    )
    prompt = PROMPT.format(question=question, passages=numbered)
    try:
        if p == "gemini":
            model = os.environ.get("GEMINI_MODEL", "gemini-2.0-flash")
            url = (f"https://generativelanguage.googleapis.com/v1beta/models/"
                   f"{model}:generateContent?key={os.environ['GEMINI_API_KEY']}")
            out = _post(url, {"contents": [{"parts": [{"text": prompt}]}]}, {})
            return out["candidates"][0]["content"]["parts"][0]["text"].strip()
        if p == "github":
            token = os.environ.get("GH_MODELS_TOKEN") or os.environ["GITHUB_TOKEN"]
            out = _post(
                "https://models.github.ai/inference/chat/completions",
                {"model": os.environ.get("GH_MODELS_MODEL", "openai/gpt-4o-mini"),
                 "messages": [{"role": "user", "content": prompt}]},
                {"Authorization": f"Bearer {token}",
                 "X-GitHub-Api-Version": "2022-11-28"},
            )
            return out["choices"][0]["message"]["content"].strip()
        base = os.environ.get("OPENAI_BASE_URL", "https://api.openai.com/v1").rstrip("/")
        out = _post(
            f"{base}/chat/completions",
            {"model": os.environ.get("OPENAI_MODEL", "gpt-4o-mini"),
             "messages": [{"role": "user", "content": prompt}]},
            {"Authorization": f"Bearer {os.environ['OPENAI_API_KEY']}"},
        )
        return out["choices"][0]["message"]["content"].strip()
    except Exception:
        return None
