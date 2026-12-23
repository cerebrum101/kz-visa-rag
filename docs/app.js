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
      if (!extra.includes(" ")) {
        out.set(extra, Math.max(out.get(extra) || 0, scriptOf(extra) === scriptOf(t) ? 1.0 : 0.6));
      }
    }
  }
  return out;
}

function normalWords(text) {
  return String(text || "").normalize("NFKD").replace(/\p{M}/gu,"").toLowerCase()
    .replace(/[^\p{L}\p{N}]+/gu," ").trim();
}
const escRe = s => s.replace(/[.*+?^${}()|[\]\\]/g,"\\$&");
function markerSpans(low, marker) {
  const m = normalWords(marker);
  if (!m) return [];
  // Country lexicon contains deliberately abbreviated Cyrillic stems;
  // prefix matches are token-bounded, never arbitrary substrings.
  const prefix = /^[а-яё]{3,}$/u.test(m);
  const pattern = new RegExp("(^| )("+escRe(m)+(prefix?"[\\p{L}]*":"")+")(?=$| )","gu");
  return [...low.matchAll(pattern)].map(x=>({start:x.index+x[1].length,end:x.index+x[0].length}));
}
function countryLabels(country) {
  const extra={us:["U.S.","U.S.A.","АҚШ"],uk:["U.K.","United Kingdom","Ұлыбритания"],japan:["Жапония"],
    china:["Қытай"],korea:["South Korea","Republic of Korea"],turkiye:["Türkiye"],uae:["United Arab Emirates"],
    russia:["Russian Federation"],germany:["Deutschland"],schengen:["European Union"]};
  return [...(DB.country_markers[country]||[]),...(extra[country]||[])];
}
function countriesMentioned(q) {
  const low = normalWords(q), found = new Set();
  for (const country of Object.keys(DB.country_markers))
    if (countryLabels(country).some(m=>markerSpans(low,m).length)) found.add(country);
  // Named member overrides generic Schengen, not the other destination in a comparison.
  if (found.has("schengen") && ["germany","france","italy","spain","netherlands","switzerland","poland","czechia","hungary"].some(c=>found.has(c)))
    found.delete("schengen");
  if (/\bds 160\b/u.test(low)) found.add("us");
  // Pronoun 'us' does not establish a US destination on its own.
  if (found.has("us") && /\b(?:tell|show|help|give) us\b/u.test(low)
      && !countryLabels("us").filter(m=>normalWords(m)!=="us").some(m=>markerSpans(low,m).length)
      && !/\b(?:us visa|us visitor|to the us|in the us|ds 160)\b/u.test(low))
    found.delete("us");
  return found;
}

const ROW_SOURCE="kz-govkz-visafree";
const ROW_ALIASES={
  "united kingdom":["uk","u.k.","britain","england","great britain","великобритан","британ","англи","ұлыбритания"],
  "united states":["us","u.s.","usa","u.s.a.","america","сша","америк","ақш"],
  "united arab emirates":["uae","u.a.e.","emirates","dubai","оаэ","эмират","дуба"],
  "turkey":["turkiye","türkiye","turkish","турц"],"russian federation":["russia","russian","росси"],
  "republic of korea":["south korea","korea","korean","коре","южная корея"],
  "dprk north korea":["north korea","dprk","северная корея","кндр"],
  "czech republic":["czechia","czech","чехи","чешск"],"japan":["japanese","япон","жапония"],
  "china":["chinese","китай","қытай"],"germany":["german","герман","немецк"],
  "france":["french","франц"],"italy":["italian","итали"],"spain":["spanish","испан"],
  "canada":["canadian","канад"],"georgia":["georgian","грузи"],"argentina":["argentinian","аргентин"],
  "austria":["austrian","австри"],"bangladesh":["бангладеш"],"nigeria":["нигери"],
  "azerbaijan":["azerbaijani","baku","азербайджан","баку"],"tajikistan":["tajik","dushanbe","таджикистан","душанбе"],"dominican republic":["dominican","доминиканская республика","доминиканскую республику","доминиканской республике","доминиканской республики","доминикан"],"dominica":["доминика","доминику","доминике"],"montenegro":["черногор"],"serbia":["serbian","серби"],"thailand":["thai","тайланд","таиланд"],
};
function rowsFromIndex() {
  const rows=[];
  for (const p of DB.passages||[]) {
    if(p.source_id!==ROW_SOURCE) continue;
    for(const line of p.text.split("\n")){
      const m=/^\|\s*\d+\.\s*\|\s*([^|]+)\|\s*([^|]*)\|\s*([^|]*)\|\s*([^|]*)\|\s*$/u.exec(line);
      if(!m)continue;
      const name=m[1].trim(),key=normalWords(name);
      const parenthetical=[...name.matchAll(/\(([^)]+)\)/g)].map(x=>x[1]);
      // Preserve the source's country labels and all passport values.
      const labels=[name,name.replace(/\s*\([^)]*\)/g,""),...parenthetical,...(ROW_ALIASES[key]||[])].filter(Boolean);
      rows.push({name,key,labels,values:{D:m[2].trim(),S:m[3].trim(),N:m[4].trim()},passage:p});
    }
  }
  return rows;
}
function matchedRows(query) {
  const low=normalWords(query), candidates=[];
  for(const r of rowsFromIndex())
    for(const label of r.labels)
      for(const span of markerSpans(low,label)) {
        if(normalWords(label)==="us"&&/\b(?:tell|show|help|give) $/.test(low.slice(0,span.start)))continue;
        candidates.push({...span,row:r,label});
      }
  // Overlapping aliases use their longest span. Same span with different row labels
  // remains ambiguous; identical country rows remain available for conflicts.
  const kept=candidates.filter(a=>!candidates.some(b=>b.start<=a.start&&b.end>=a.end&&(b.end-b.start>a.end-a.start)));
  return [...new Map(kept.map(v=>[v.row.passage.id+"|"+v.row.key,v.row])).values()];
}
function outsideScope(query) {
  const low=normalWords(query);
  for(const r of matchedRows(query)){
    for(const m of r.labels){
      const spans=markerSpans(low,m);
      for(const span of spans){
        const before=low.slice(0,span.start),after=low.slice(span.end);
        if(/(?:citizens? of|passport holders? (?:from|of)|national(?:ity|s)? of|гражданин|гражданка|граждане|гражданам|гражданина|гражданство)\s*$/u.test(before)
         || /^\s*(?:citizens?|passport holders?|passport|nationality|гражданин|гражданам|граждане|паспорт)(?=$| )/u.test(after))
          return true;
      }
    }
  }
  return false;
}
function unsafeQuestion(q) {
  const low=normalWords(q);
  // Dated snapshots cannot predict a future rule, certify entry, or guarantee approval.
  const current=Number(String(DB.built_at||"").slice(0,4));
  if ([...low.matchAll(/\b(20\d{2})\b/g)].some(m=>Number(m[1])>current)) return true;
  return /\b(?:guarantee(?:d|s)?|definitely|certain(?:ly)?|hypothetical|imaginary|fictional|next year|next summer|in the future|future rules?|what if the rules? change|will the rules? change|will i be admitted)\b|гарант|точно ли пустят|будущ|следующ[\p{L}]* год|если правила измен/u.test(low);
}
function registrationIntent(q) {
  const low=normalWords(q);
  if (/\b(?:application|appointment|event|conference|visa center|visa centre)\b|заявлен|запис[\p{L}]* на прием/u.test(low))return false;
  return /\b(?:register|registration|residence registration)\b|регистрац|зарегистрир/u.test(low);
}
function unsupportedRegimePurpose(q) {
  return /\b(?:work|working|employment|study|studying|student|transit|permanent residency|permanent residence|immigrat\w*|settle|reside|internship|volunteer)\b|работ[\p{L}]*|учеб|уч[её]б|стажиров|транзит|иммиграц|пмж|вид на жительство/u.test(normalWords(q));
}
function regimeIntent(q) {
  const low=normalWords(q);
  if(registrationIntent(q))return true;
  if(/(?:\b(?:cost|fee|fees|price|processing|documents|apply|application|appointment|biometrics|interview|address)\b|стоимост|стоит|цена|пошлин|рассмотр|документ|подат|оформ|запис|биометри|собесед)/u.test(low))return false;
  return /(?:\bneed (?:a |the )?visa\b|\bvisa (?:free|required|requirement|regime|on arrival)\b|\bwithout (?:a )?visa\b|\bvisa exempt\b|\bexempt from (?:a )?visa\b|нужн[\p{L}]* ли виз|без виз|безвиз|визов[\p{L}]* режим|виза по прибытии|визасыз)/u.test(low);
}
const PASSPORT_NAMES={D:"diplomatic passport (D)",S:"service/official passport (S)",N:"ordinary passport (N)"};
function regimeAnswer(query){
  if(!regimeIntent(query))return null;
  const low=normalWords(query), passportMatchers={
    D:/\bdiplomatic\b|дипломатическ/u,S:/\b(?:service|official) passport\b|служебн|официальн/u,N:/\bordinary passport\b|обычн|общегражданск/u
  };
  const explicit=Object.keys(passportMatchers).filter(k=>passportMatchers[k].test(low));
  const passport=explicit.length===1?explicit[0]:"N",assumption=explicit.length===0;
  const rows=matchedRows(query), keys=[...new Set(rows.map(r=>r.key))];
  const caveat="Kazakhstan MFA snapshot only; not a live eligibility decision. Verify current rules and your passport type with official authorities.";
  function abstain(status,notice){return {mode:"regime",extract:[],sources:[],regime:{status,country:null,passport,values:[],passage_ids:[],assumption},notice:notice+" "+caveat}}
  if(unsafeQuestion(query)||unsupportedRegimePurpose(query))return abstain("outside_scope","A dated visa-regime table does not determine future rules, guarantee entry, or authorize this special purpose.");
  if(outsideScope(query))return abstain("outside_scope","This snapshot is for citizens of Kazakhstan; the specified other nationality is outside scope.");
  if(explicit.length>1||keys.length>1)return abstain("ambiguous","More than one destination or passport type is named. Specify one.");
  if(!keys.length)return abstain("missing","No exact destination row matched the Kazakhstan visa-regime table.");
  const matching=rows.filter(r=>r.values[passport]), values=[...new Set(matching.map(r=>r.values[passport]))];
  if(!values.length)return abstain("missing","No recorded cell for the requested passport type.");
  if(registrationIntent(query)&&!values.every(v=>/registration/i.test(v)))return abstain("missing","The exact visa-regime row does not establish a registration requirement.");
  const first=matching[0].passage,name=matching[0].name;
  const conflict=values.length>1;
  return {mode:"regime",extract:values.map(v=>({text:name+" — "+PASSPORT_NAMES[passport]+": "+v,cite:1})),
    sources:[{n:1,source_id:first.source_id,org:first.organisation,organisation:first.organisation,title:first.title,url:first.url,fetched:first.fetched}],
    regime:{status:conflict?"conflict":"recorded",country:name,passport,values,passage_ids:matching.map(r=>r.passage.id),assumption},
    notice:(conflict?"Conflicting values appear for this exact destination and passport type; do not rely on either without independent verification. ":"")+(assumption?"Ordinary passport (N) assumed because no passport type was explicitly specified. ":"")+caveat};
}

function countryMatches(p,country) {
  if (p.source_id===ROW_SOURCE) return false; // Structured outbound regime only through regimeAnswer.
  const metadata=normalWords(p.country);
  if (country==="schengen") return /\bschengen\b/u.test(metadata)||["poland","czech republic","hungary"].includes(metadata);
  return countryLabels(country).some(m=>markerSpans(metadata,m).length);
}
function sourceScope(query) {
  const low=normalWords(query);
  if(outsideScope(query)||unsafeQuestion(query))return {countries:new Set(),special:"outside_scope"};
  const known=countriesMentioned(query);
  // If any explicit table destination is absent from the scoped source index,
  // do not answer with a second, unrelated named country.
  if(matchedRows(query).some(r=>!Array.from(known).some(c=>countryLabels(c).some(m=>r.labels.some(l=>normalWords(l)===normalWords(m))))))return {countries:new Set(),special:"outside_scope"};
  if(!/\b(?:visa|visas|passport|travel|tourist|visitor|immigration|appointment|documents?|fees?|cost|price|processing|application|apply|ees|etias|ds 160)\b|виз|паспор|документ|заявлен|стоимост|пошлин|регистрац|рассмотр/u.test(low))return {countries:new Set(),special:"outside_scope"};
  if(/\betias\b/u.test(low))return {countries:new Set(),special:"eu-etias"};
  if(/\bees\b|entry exit system/u.test(low))return {countries:new Set(),special:"eu-ees"};
  return {countries:countriesMentioned(query),special:null};
}
function idf(term) {
  const n = DB.bm25.doc_len.length;
  const df = (DB.bm25.postings[term] || []).length;
  return Math.log(1 + (n - df + 0.5) / (df + 0.5));
}

function search(query, k = 6) {
  const scope=sourceScope(query);
  if(scope.special==="outside_scope"||(!scope.special&&!scope.countries.size))return [];
  const weights = expand(tokenize(query));
  const k1 = DB.bm25.k1, b = DB.bm25.b, avgdl = DB.bm25.avgdl || 1;
  const scores = new Map();
  for (const [term, w] of weights) {
    const post = DB.bm25.postings[term];
    if (!post) continue;
    const tIdf = idf(term) * w;
    for (const [i, tf] of post) {
      const passage=DB.passages[i];
      if(scope.special ? passage.source_id!==scope.special : ![...scope.countries].some(c=>countryMatches(passage,c)))continue;
      const dl = DB.bm25.doc_len[i] || 1, norm = 1 - b + b * dl / avgdl;
      scores.set(i, (scores.get(i) || 0) + tIdf * tf * (k1 + 1) / (tf + k1 * norm));
    }
  }
  const ranked=[...scores.entries()].filter(([,s])=>s>0).sort((a,b)=>b[1]-a[1]||a[0]-b[0]);
  const chosen=[];
  if(scope.countries.size>1){
    for(const c of scope.countries){
      const row=ranked.find(([i,score])=>countryMatches(DB.passages[i],c));
      // Do not offer a purported comparison with missing destination evidence.
      if(!row)return [];
      if(!chosen.some(([i])=>i===row[0]))chosen.push(row);
    }
  }
  for(const row of ranked){if(chosen.length>=k)break;if(!chosen.some(([i])=>i===row[0]))chosen.push(row);}
  return chosen.sort((a,b)=>b[1]-a[1]||a[0]-b[0]).slice(0,k)
    .map(([i,score])=>({...DB.passages[i],score,idx:i}));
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

function italySchengenFee(query){
 const scope=sourceScope(query),low=normalWords(query);
 if(scope.special||scope.countries.size!==1||!scope.countries.has("italy")
    ||!/\b(?:cost|fees?|price|how much)\b|стоимост|стоит|пошлин/u.test(low)
    ||!/\b(?:schengen|short stay|tourist|visitor)\b|шенген|турист/u.test(low))return undefined;
 if(/\b(?:student|discount|reduced|exempt|facilitation|waiver|treaty|agreement|national|type d|long stay)\b|дет[\p{L}]*|ребен|льгот|скид|освобожд|национальн/u.test(low))return null;
 for(const p of DB.passages){
   if(p.source_id!=="it-ambastana-costa")continue;
   const line=p.text.split("\n").find(l=>/^VISTI SCHENGEN \(TIPO C\):\s*\d+\s*euro\s*$/i.test(l.trim()));
   const child=p.text.split("\n").find(l=>/per i minori di età compresa tra 6 e 12 anni:\s*45 euro/i.test(l));
   if(line&&child)return {mode:"fee",extract:[{text:line.trim(),cite:1},{text:child.trim(),cite:1}],sources:[{n:1,source_id:p.source_id,org:p.organisation,title:p.title,url:p.url,fetched:p.fetched}],notice:"Standard Type C fee and the stated ages 6–12 fee from the dated Italian embassy snapshot. Other reduced fees apply only if separately eligible; total service-provider costs may differ. Verify current fees."};
 }
 return null;
}

function compose(query) {
  const regime=regimeAnswer(query);
  if(regime)return regime;
  const exactFee=italySchengenFee(query);
  if(exactFee!==undefined)return exactFee;
  const hits = search(query, 6);
  if (!hits.length) return null;
  const costIntent=/\b(?:cost|fees?|price|how much)\b|стоимост|стоит|пошлин/u.test(normalWords(query));
  const scope=sourceScope(query);
  const visitorIntent=/\b(?:standard visitor|tourist|visitor|b1|b2)\b|турист/u.test(normalWords(query));
  const amount=INTENTS[0][1];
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
      if (costIntent && !amount.test(clean)) continue;
      // Exclude obvious fee categories that do not answer an ordinary visitor request.
      if(costIntent&&visitorIntent&&countryMatches(hit,"us")&&!/^non-petition-based nonimmigrant visa/i.test(clean)&&!/\bB[- ]?[12]\b.{0,50}(?:\$|USD)/i.test(clean))continue;
      if(costIntent&&visitorIntent&&/for academics|for medical reasons|British National \(Overseas\)|petition-based(?! nonimmigrant visa)|government employee/i.test(clean)&&!/non-petition/i.test(clean))continue;
      if(costIntent&&scope.countries.has("schengen")&&countryMatches(hit,"schengen")&&!/VISTI SCHENGEN \(TIPO C\)|short[- ]stay visa.{0,30}fee|uniform schengen visa/i.test(clean))continue;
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
      sources.push({ n: sources.length + 1, source_id: hit.source_id, org: hit.organisation, title: hit.title, url: hit.url, fetched: hit.fetched });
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
  if(scope.countries.size>1&&![...scope.countries].every(c=>[...usedP].some(i=>countryMatches(hits[i],c))))return null;
  return extract.length?{mode:"extractive",extract,sources}:null;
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

function safeHttp(url){
 try{const u=new URL(url);return ["https:","http:"].includes(u.protocol)&&!u.username&&!u.password?u.href:null}catch{return null}
}
function renderSource(s,container){
 const d=document.createElement("div");d.className="src";
 d.appendChild(document.createTextNode("["+String(s.n)+"] "+String(s.organisation||s.org||"")+" — "));
 const href=safeHttp(s.url);
 if(href){const a=document.createElement("a");a.href=href;a.target="_blank";a.rel="noopener noreferrer";a.textContent=String(s.title||href);d.appendChild(a)}
 else d.appendChild(document.createTextNode(String(s.title||"Source link unavailable")));
 const meta=document.createElement("span");meta.className="meta";meta.textContent=" (snapshot "+String(s.fetched||"date unavailable")+")";d.appendChild(meta);container.appendChild(d);
}
function validLLM(hit,hits) {
 if(!hit||typeof hit.answer!=="string"||!hit.answer.trim()||hit.answer.length>12000||!Array.isArray(hit.sources)||hit.sources.length!==hits.length)return false;
 for(let i=0;i<hits.length;i++){
   const s=hit.sources[i],p=hits[i];
   if(!s||s.n!==i+1||!safeHttp(p.url)||safeHttp(s.url)!==safeHttp(p.url)||s.title!==p.title||s.fetched!==p.fetched)return false;
 }
 const cites=[...hit.answer.matchAll(/\[(\d+)\]/g)].map(m=>Number(m[1]));
 return cites.length>0&&cites.every(n=>n>=1&&n<=hits.length);
}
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
  const local=compose(q);
  // A structured table answer, conflict, off-scope query or insufficient
  // destination evidence cannot be overridden by a stale cache or paid/live model.
  if(!local||local.mode!=="extractive"){renderExtractive(q,local);return;}
  const hits=search(q,6);
  if (ANSWERS && ANSWERS.index_sha256 && DB.index_sha256 && ANSWERS.index_sha256===DB.index_sha256 && ANSWERS.answers) {
    const hit=ANSWERS.answers[q]||ANSWERS.answers[Object.keys(ANSWERS.answers).find(k=>normQ(k)===normQ(q))||""];
    if(validLLM(hit,hits)){renderLLM(q,hit);return;}
  }
  if (CFG.ask_url) {
    $("status").textContent = "Asking the AI using the verified destination-scoped passages…";
    askProxy(q,hits).then(ok => { if (!ok) renderExtractive(q,local,true); })
      .catch(() => renderExtractive(q,local,true));
    return;
  }
  renderExtractive(q,local);

});


function renderExtractive(q,res=compose(q),keepStatus=false) {
  if(!keepStatus)$("status").textContent="";
  $("answer").textContent="";
  $("sources").textContent="";
  if(!res){
    $("answer").textContent="No matching destination-specific answer in the dated snapshots. Check the official embassy or consulate; do not infer a visa rule or fee.";
    return;
  }
  for(const x of res.extract){
    const d=document.createElement("div");d.className="sent";
    const sup=document.createElement("sup");sup.textContent="["+x.cite+"]";d.appendChild(sup);
    d.appendChild(document.createTextNode(" "+x.text));$("answer").appendChild(d);
  }
  const h=document.createElement("p");h.className="meta";
  h.textContent=res.notice||"Extractive answer: selected passages from the destination-specific sources below. Confirm applicability with the official source.";
  $("answer").appendChild(h);
  for(const source of res.sources)renderSource(source,$("sources"));
}

async function askProxy(q,hits=search(q,6)) {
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
    if (!validLLM(data,hits)) return false;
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
    ? `AI-composed answer (live, ${hit.model} via free Cloudflare Workers AI tier, source references checked; independently verify claims).`
    : `AI-composed answer (precomputed with ${hit.model}, source references checked; independently verify claims).`;
  $("answer").appendChild(h);
  for(const s of hit.sources)renderSource(s,$("sources"));
}

function renderUpdates(u) {
 const box=$("updates");if(!box)return;
 box.textContent="";
 const updates=Array.isArray(u.updates)?u.updates:[];
 const meta=document.createElement("p");meta.className="meta";
 meta.textContent=updates.length?"Official-source changes spotted by the monitor (latest "+updates.length+"):":"Sources checked "+(u.checked_at?"at "+String(u.checked_at).slice(0,16).replace("T"," ")+" UTC":"recently")+": no changes detected yet.";
 box.appendChild(meta);
 for(const e of updates.slice(0,12)){
   const d=document.createElement("div");d.className="upd";
   const b=document.createElement("b");b.textContent=String(e.date||"");d.appendChild(b);
   d.appendChild(document.createTextNode(" — "+String(e.organisation||"")+" ("));
   const href=safeHttp(e.url);
   if(href){const a=document.createElement("a");a.href=href;a.target="_blank";a.rel="noopener noreferrer";a.textContent=String(e.title||href);d.appendChild(a)}
   else d.appendChild(document.createTextNode(String(e.title||"Source link unavailable")));
   d.appendChild(document.createTextNode("): +"+String(e.added_lines||0)+"/-"+String(e.removed_lines||0)+" lines"));
   if(Array.isArray(e.samples)&&e.samples.length){d.appendChild(document.createElement("br"));const m=document.createElement("span");m.className="meta";m.textContent=String(e.samples[0]).slice(0,180);d.appendChild(m)}
   box.appendChild(d);
 }

}
}
if (typeof document !== "undefined") boot();
