// kz-visa-rag answer proxy (Cloudflare Workers, free tier).
//
// Why this exists: the static demo does retrieval client-side, but an LLM call
// needs a secret token, and a static site cannot hold one. This tiny worker
// holds the free GitHub Models token, accepts {question, passage_ids} from the
// demo, loads the cited passages from the published index (so only real corpus
// passages can be sent to the model), and returns a grounded, cited answer.
//
// Env:
//   Workers AI binding - free tier, 10k neurons/day, no billing path
//   GH_MODEL      (var)    - default "openai/gpt-4o-mini"
//   INDEX_URL     (var)    - default the GitHub Pages index.json
//   ALLOW_ORIGIN  (var)    - default "https://cerebrum101.github.io"

const PROMPT = `You are a visa information assistant for citizens of Kazakhstan.
Answer the question using ONLY the numbered source passages below.
Rules:
- Cite the passage number in square brackets, e.g. [1], for every claim.
- If the passages do not cover the question, say so plainly and advise the
  user to check the linked official source or the embassy/consulate directly.
- Answer in the language of the question.
- Be concise and factual. Never invent fees, dates or requirements.

Question: %s

Passages:
%s
`;

let indexCache = { at: 0, passages: null };
async function getPassages(env) {
  if (indexCache.passages && Date.now() - indexCache.at < 3600_000) return indexCache.passages;
  const url = env.INDEX_URL || "https://cerebrum101.github.io/kz-visa-rag/index.json";
  const r = await fetch(url);
  if (!r.ok) throw new Error("index fetch failed: " + r.status);
  const data = await r.json();
  const byId = Object.fromEntries(data.passages.map(p => [p.id, p]));
  indexCache = { at: Date.now(), passages: byId };
  return byId;
}

// Application-wide daily cap (KV-backed, fail-closed): no key, no answer.
const DAILY_CAP = 300;
async function overDailyCap(env) {
  const key = "day:" + new Date().toISOString().slice(0, 10);
  try {
    const n = parseInt(await env.RATE_KV.get(key)) || 0;
    if (n >= DAILY_CAP) return true;
    await env.RATE_KV.put(key, String(n + 1), { expirationTtl: 90000 });
    return false;
  } catch { return true; } // KV unreachable -> fail closed
}

async function turnstileOk(env, token, ip) {
  if (!env.TURNSTILE_SECRET) return false; // fail closed until configured
  try {
    const r = await fetch("https://challenges.cloudflare.com/turnstile/v0/siteverify", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ secret: env.TURNSTILE_SECRET, response: String(token || ""), remoteip: ip }),
    });
    const d = await r.json();
    return d.success === true;
  } catch { return false; }
}

const buckets = new Map(); // best-effort per-IP rate limit (per isolate)
function rateLimited(ip) {
  const now = Date.now(), windowMs = 3600_000, max = 30;
  const b = buckets.get(ip) || { n: 0, start: now };
  if (now - b.start > windowMs) { b.n = 0; b.start = now; }
  b.n++; buckets.set(ip, b);
  return b.n > max;
}

function cors(env) {
  return {
    "Access-Control-Allow-Origin": env.ALLOW_ORIGIN || "https://cerebrum101.github.io",
    "Access-Control-Allow-Methods": "POST, OPTIONS",
    "Access-Control-Allow-Headers": "Content-Type",
  };
}

export default {
  async fetch(request, env) {
    if (request.method === "OPTIONS") return new Response(null, { headers: cors(env) });
    if (request.method !== "POST" || !request.url.endsWith("/ask"))
      return new Response("kz-visa-rag proxy: POST /ask {question, passage_ids}", { status: 200, headers: cors(env) });
    const ip = request.headers.get("CF-Connecting-IP") || "?";
    if (rateLimited(ip))
      return Response.json({ error: "rate limit" }, { status: 429, headers: cors(env) });
    if (await overDailyCap(env))
      return Response.json({ error: "daily capacity reached, try tomorrow" }, { status: 429, headers: cors(env) });

    let body;
    try { body = await request.json(); } catch { return Response.json({ error: "bad json" }, { status: 400, headers: cors(env) }); }
    const question = String(body.question || "").slice(0, 500).trim();
    const ids = Array.isArray(body.passage_ids) ? body.passage_ids.slice(0, 6) : [];
    if (!question || !ids.length)
      return Response.json({ error: "question and passage_ids required" }, { status: 400, headers: cors(env) });
    if (!(await turnstileOk(env, body.turnstile_token, ip)))
      return Response.json({ error: "captcha failed" }, { status: 403, headers: cors(env) });

    const passages = await getPassages(env);
    const picked = [];
    for (const pid of ids) {
      const p = passages[pid];
      if (p) picked.push(p);
    }
    if (!picked.length)
      return Response.json({ error: "no valid passage ids" }, { status: 400, headers: cors(env) });

    const numbered = picked.map((p, i) =>
      `[${i + 1}] (${p.organisation}, fetched ${p.fetched}, ${p.url})\n${p.text}`).join("\n\n");
    // Cloudflare Workers AI free tier: 10k neurons/day hard provider-side cap,
    // no card and no billing path on the Free plan - overage just errors out.
    const model = env.AI_MODEL || "@cf/meta/llama-3.3-70b-instruct-fp8-fast";
    let out;
    try {
      out = await env.AI.run(model, {
        messages: [{ role: "user", content: PROMPT.replace("%s", question).replace("%s", numbered) }],
        max_tokens: 700,
      });
    } catch (e) {
      return Response.json({ error: "ai unavailable: " + String(e && e.message || e).slice(0, 120) },
        { status: 502, headers: cors(env) });
    }
    const text = (out && (out.response || out.result && out.result.response) || "").trim();
    if (!text) return Response.json({ error: "ai returned no answer" }, { status: 502, headers: cors(env) });
    return Response.json({
      answer: text,
      model,
      sources: picked.map((p, i) => ({ n: i + 1, organisation: p.organisation, title: p.title, url: p.url, fetched: p.fetched })),
    }, { headers: cors(env) });
  },
};
