/* kz-visa-rag static demo: client-side mirror of the Python pipeline. */
"use strict";

const WORD = /[\p{L}\p{N}]+/gu;
const STOP = new Set(("the an of to in on at is are was were be been do does did how what when where which who whom why can could should would will shall may might must and or but if then than so as by for with from about into over after before it its this that these those you your me my we our they their he she him his her them not no yes any some much many more most such there here all each " +
"и в на с по что как это для из от до не за у о об при же ли бы то все его ее их мы вы он она они этот эта эти тот та те или но да если когда где куда откуда почему зачем так там здесь тут уже еще только даже мне мной меня вам вас нам нас сам сама свои свой своя мой моя мои твой твоя твои ваш ваша ваши наш наша наши какой какая какие который которая которые быть есть был была были будет будут можно нужно надо могу может могут " +
"le la les des une un et ou en au aux du de il elle est son sa ses votre vous pour sur avec dans par plus non oui mais tout tous lo gli del della dei per con che una sul nel alla alle dal come anche sono sie und der die das ein eine ist mit auf zu den dem sich el los las una uno por para que sus muy").split(" "));

function tokenize(text) {
  return (text.toLowerCase().match(WORD) || [])
    .filter(t => (t.length > 1 || /\d/.test(t)) && !STOP.has(t));
}

function scriptOf(tok) {
  if (/[а-яё]/.test(tok)) return "cyr";
  if (/[a-z]/.test(tok)) return "lat";
  return "other";
}

let DB = null;

function expand(tokens) {
  const out = new Map();
  for (const t of tokens) out.set(t, 1.0);
  for (const t of tokens) {
    for (const extra of (DB.synonyms[t] || [])) {
      if (!out.has(extra) && !extra.includes(" ")) {
        out.set(extra, scriptOf(extra) === scriptOf(t) ? 1.0 : 0.6);
      }
    }
  }
  return out;
}

function countriesMentioned(q) {
  const tokens = new Set(q.toLowerCase().match(WORD) || []);
  const low = q.toLowerCase();
  const found = new Set();
  for (const [country, markers] of Object.entries(DB.country_markers)) {
    for (const m of markers) {
      if (/^[a-z.]{2,5}$/.test(m)) { if (tokens.has(m.replace(/\.+$/, ""))) { found.add(country); break; } }
      else if (low.includes(m)) { found.add(country); break; }
    }
  }
  if (found.has("schengen") && ["germany","france","italy","spain","netherlands","switzerland"].some(c => found.has(c)))
    found.delete("schengen");
  return found;
}

function idf(term) {
  const n = DB.bm25.doc_len.length;
  const df = (DB.bm25.postings[term] || []).length;
  return Math.log(1 + (n - df + 0.5) / (df + 0.5));
}

function search(query, k = 6) {
  const weights = expand(tokenize(query));
  const k1 = DB.bm25.k1, b = DB.bm25.b, avgdl = DB.bm25.avgdl || 1;
  const scores = new Map();
  for (const [term, w] of weights) {
    const post = DB.bm25.postings[term];
    if (!post) continue;
    const tIdf = idf(term) * w;
    for (const [i, tf] of post) {
      const dl = DB.bm25.doc_len[i] || 1;
      const norm = 1 - b + b * dl / avgdl;
      scores.set(i, (scores.get(i) || 0) + tIdf * tf * (k1 + 1) / (tf + k1 * norm));
    }
  }
  const mentioned = countriesMentioned(query);
  let ranked = [...scores.entries()].filter(([, s]) => s > 0)
    .sort((a, b2) => b2[1] - a[1]).slice(0, Math.max(k * 6, 30));
  ranked = ranked.map(([i, s]) => {
    const p = DB.passages[i];
    if (mentioned.size) {
      const hay = (p.text + " " + p.country).toLowerCase();
      const match = [...mentioned].some(c =>
        (DB.country_markers[c] || []).some(m => new RegExp("\\b" + m.replace(/[.*+?^${}()|[\]\\]/g, "\\$&") + "\\b").test(hay)));
      s *= match ? 2.2 : (mentioned.size === 1 ? 0.55 : 1);
    }
    return [i, s];
  });
  ranked.sort((a, b2) => b2[1] - a[1]);
  return ranked.slice(0, k).map(([i, s]) => ({ ...DB.passages[i], score: s, idx: i }));
}

const INTENTS = [
  [/cost|fee|price|much|сколько|стоит|стоимость/, /(\$|€|£)\s?\d|\d[\d.,]*\s?(usd|eur|euro|gbp|доллар\w*|евро|тенге|сом)/i, 4.0],
  [/how long|processing|duration|долго|срок|рассмотр/, /\d+\s*(working |business )?(days|weeks|months)|рабочих дней|дней|недел\w*|месяц\w*/i, 3.0],
  [/where|address|located|где|адрес|находится/, /astana|almaty|астана|алматы|street|strasse|avenue|улица|проспект|floor|office/i, 2.5],
];

function intentBoost(query, sent) {
  let boost = 1;
  for (const [iq, is, m] of INTENTS)
    if (iq.test(query.toLowerCase()) && is.test(sent)) boost = Math.max(boost, m);
  return boost;
}

function splitSentences(text) {
  const out = [];
  for (let line of text.split("\n")) {
    line = line.replace(/^[#*->\s]+/, "").trim();
    if (!line) continue;
    for (const s of line.split(/(?<=[.!?])\s+/)) if (s.trim()) out.push(s.trim());
  }
  return out;
}

function stripLinks(s) { return s.replace(/\[([^\]]*)\]\(([^)]*)\)/g, (m, t, u) => t || u); }

function compose(query) {
  const hits = search(query, 6);
  if (!hits.length) return null;
  const weights = expand(tokenize(query));
  const qIdf = {};
  for (const [t, w] of weights) qIdf[t] = idf(t) * w;
  const top = hits[0].score;
  const scored = [];
  hits.forEach((hit, hIdx) => {
    if (hit.score < 0.35 * top) return;
    const pw = hit.score / top;
    for (const sent of splitSentences(hit.text)) {
      if (sent.startsWith("[") && sent.includes("·")) continue;
      const clean = stripLinks(sent);
      const alpha = [...clean].filter(c => /[a-zA-Zа-яА-ЯёЁ]/.test(c));
      if (alpha.length && alpha.filter(c => c === c.toUpperCase()).length / alpha.length > 0.6) continue;
      const toks = tokenize(clean);
      if (clean.length < 30 || clean.length > 400 || toks.length < 5) continue;
      let gain = 0;
      for (const t of new Set(toks)) gain += qIdf[t] || 0;
      if (gain <= 0) continue;
      gain *= intentBoost(query, clean);
      scored.push({ s: pw * gain / (1 + 0.03 * toks.length), sent: clean.replace(/^[*|#\s]+/, ""), hIdx });
    }
  });
  scored.sort((a, b2) => b2.s - a.s);
  const sources = [], seenSrc = new Map();
  for (const hit of hits) {
    if (!seenSrc.has(hit.source_id)) {
      seenSrc.set(hit.source_id, sources.length + 1);
      sources.push({ n: sources.length + 1, org: hit.organisation, title: hit.title, url: hit.url, fetched: hit.fetched });
    }
  }
  const extract = [], usedP = new Set(), seenN = new Set();
  for (const { sent, hIdx } of scored) {
    if (extract.length >= 4) break;
    if (usedP.has(hIdx)) continue;
    const norm = sent.toLowerCase().slice(0, 60);
    if (seenN.has(norm)) continue;
    seenN.add(norm); usedP.add(hIdx);
    extract.push({ text: sent, cite: seenSrc.get(hits[hIdx].source_id) });
  }
  return { extract, sources };
}

const SAMPLES = [
  "How much does a US B1/B2 visa cost?",
  "Какие документы нужны для визы в Японию?",
  "Where do I apply for a Netherlands Schengen visa?",
  "Do citizens of Kazakhstan need a visa for Turkey?",
  "What is the EES at the Schengen border?",
  "Address of the Chinese visa centre in Astana",
  "Do I need a visa for Georgia?",
  "How do I get an e-Visa for India?",
];

const $ = id => document.getElementById(id);
let ANSWERS = null;
let CFG = {};

function normQ(s) { return s.toLowerCase().replace(/[^\p{L}\p{N}]+/gu, " ").trim(); }

function boot() {
fetch("answers.json").then(r => r.ok ? r.json() : null).then(a => { ANSWERS = a; }).catch(() => {});
fetch("config.json").then(r => r.ok ? r.json() : {}).then(c => { CFG = c; renderTurnstile(); }).catch(() => {});
fetch("updates.json").then(r => r.ok ? r.json() : null).then(u => { if (u) renderUpdates(u); }).catch(() => {});
let TSTOKEN = null, TSWIDGET = null;
function renderTurnstile() {
  if (!CFG.ask_url || TSWIDGET !== null || !window.turnstile) return;
  TSWIDGET = turnstile.render("#cf-turnstile", {
    sitekey: "0x4AAAAAAGaVzwMcr5vqNAJL",
    callback: t => { TSTOKEN = t; },
    "expired-callback": () => { TSTOKEN = null; },
    "error-callback": () => { TSTOKEN = null; },
  });
}
if (window.turnstile) {} else { const t = setInterval(() => { if (window.turnstile) { clearInterval(t); renderTurnstile(); } }, 400); }
fetch("index.json").then(r => r.json()).then(db => {
  DB = db;
  $("status").textContent =
    `${db.passages.length} passages from ${new Set(db.passages.map(p => p.source_id)).size} official sources · snapshots of ${db.built_at}`;
  for (const s of SAMPLES) {
    const el = document.createElement("span");
    el.className = "chip"; el.textContent = s;
    el.onclick = () => { $("q").value = s; $("f").dispatchEvent(new Event("submit")); };
    $("chips").appendChild(el);
  }
});

$("f").addEventListener("submit", e => {
  e.preventDefault();
  const q = $("q").value.trim();
  if (!q || !DB) return;
  if (ANSWERS) {
    const hit = ANSWERS.answers[q] || ANSWERS.answers[Object.keys(ANSWERS.answers)
      .find(k => normQ(k) === normQ(q)) || ""];
    if (hit) { renderLLM(q, hit); return; }
  }
  if (CFG.ask_url) {
    $("status").textContent = "asking the AI (free Cloudflare Workers AI tier)…";
    askProxy(q).then(ok => { if (!ok) renderExtractive(q); })
      .catch(() => renderExtractive(q));
    return;
  }
  renderExtractive(q);
});


function renderExtractive(q) {
  $("status").textContent = "";
  const res = compose(q);
  $("answer").innerHTML = "";
  $("sources").innerHTML = "";
  if (!res) {
    $("answer").textContent = "No matching information in the snapshot corpus. Check the official sources in data/sources.json.";
    return;
  }
  for (const x of res.extract) {
    const d = document.createElement("div");
    d.className = "sent";
    d.innerHTML = `<sup>[${x.cite}]</sup> `;
    d.appendChild(document.createTextNode(x.text));
    $("answer").appendChild(d);
  }
  const h = document.createElement("p");
  h.className = "meta"; h.textContent = "Extractive answer: sentences quoted from the sources below.";
  $("answer").appendChild(h);
  for (const s of res.sources) {
    const d = document.createElement("div");
    d.className = "src";
    d.innerHTML = `[${s.n}] ${s.org} — <a href="${s.url}" target="_blank" rel="noopener">${s.title}</a> <span class="meta">(snapshot ${s.fetched})</span>`;
    $("sources").appendChild(d);
  }
}

async function askProxy(q) {
  const hits = search(q, 6);
  if (!hits.length) return false;
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), 12000);
  try {
    const r = await fetch(CFG.ask_url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question: q, passage_ids: hits.map(h => h.id), turnstile_token: TSTOKEN }),
      signal: ctrl.signal,
    });
    if (r.status === 403) { $("status").textContent = "captcha required/expired - complete the check below and ask again. Showing quoted sources instead."; return false; }
    if (r.status === 429) { $("status").textContent = "the free AI tier is at capacity right now - showing quoted sources instead."; return false; }
    if (!r.ok) return false;
    const data = await r.json();
    if (!data.answer) return false;
    $("status").textContent = "";
    renderLLM(q, { answer: data.answer, model: data.model, live: true, sources: data.sources.map(s => ({
      n: s.n, organisation: s.organisation, org: s.organisation, title: s.title, url: s.url, fetched: s.fetched })) });
    return true;
  } catch { return false; }
  finally { clearTimeout(timer); TSTOKEN = null; if (TSWIDGET !== null && window.turnstile) turnstile.reset(TSWIDGET); }
}

function renderLLM(q, hit) {
  $("answer").innerHTML = "";
  $("sources").innerHTML = "";
  const d = document.createElement("div");
  d.className = "sent";
  d.style.borderLeftColor = "#2da44e";
  d.textContent = hit.answer;
  $("answer").appendChild(d);
  const h = document.createElement("p");
  h.className = "meta";
  h.textContent = hit.live
    ? `AI-composed answer (live, ${hit.model} via free Cloudflare Workers AI tier, grounded in the sources below).`
    : `AI-composed answer (precomputed with ${hit.model}, grounded in the sources below).`;
  $("answer").appendChild(h);
  for (const s of hit.sources) {
    const el = document.createElement("div");
    el.className = "src";
    el.innerHTML = `[${s.n}] ${s.organisation} — <a href="${s.url}" target="_blank" rel="noopener">${s.title}</a> <span class="meta">(snapshot ${s.fetched})</span>`;
    $("sources").appendChild(el);
  }
}

function renderUpdates(u) {
  const box = $("updates");
  if (!box || !u.updates || !u.updates.length) {
    if (box) box.innerHTML = `<p class="meta">All ${""}sources checked ${u.checked_at ? "at " + u.checked_at.slice(0, 16).replace("T", " ") + " UTC" : "recently"}: no changes detected yet. The monitor runs every 6 hours.</p>`;
    return;
  }
  let html = `<p class="meta">Official-source changes spotted by the 6-hour monitor (latest ${u.updates.length}):</p>`;
  for (const e of u.updates.slice(0, 12)) {
    html += `<div class="upd"><b>${e.date}</b> — ${e.organisation} (<a href="${e.url}" target="_blank" rel="noopener">${e.title}</a>): +${e.added_lines}/-${e.removed_lines} lines`;
    if (e.samples && e.samples.length)
      html += `<br><span class="meta">${e.samples[0].replace(/[<>&]/g, c => ({"<":"&lt;",">":"&gt;","&":"&amp;"}[c])).slice(0, 180)}</span>`;
    html += `</div>`;
  }
  box.innerHTML = html;
}
}
if (typeof document !== "undefined") boot();
