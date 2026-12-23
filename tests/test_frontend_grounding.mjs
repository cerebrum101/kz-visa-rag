import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';
import test from 'node:test';
const db=JSON.parse(fs.readFileSync(new URL('../docs/index.json',import.meta.url)));
const ctx=vm.createContext({console,URL,db});
vm.runInContext(fs.readFileSync(new URL('../docs/app.js',import.meta.url),'utf8')+'\nDB=db;',ctx);
function query(q){ctx.q=q;return JSON.parse(JSON.stringify(vm.runInContext('compose(q)',ctx))||'null')}
function regime(q,expected){const a=query(q);assert.equal(a.mode,'regime');assert.equal(a.regime.status,'recorded');assert.match(a.regime.values[0],expected);assert.equal(a.sources[0].source_id,'kz-govkz-visafree');return a;}
test('exact ordinary passport rows and assumption',()=>{
 regime('Do Kazakhstan citizens need a visa for Argentina?',/30 days/i);
 const a=regime('Do Kazakhstan citizens need a visa for Austria?',/^visa$/i);assert.equal(a.regime.passport,'N');assert.equal(a.regime.assumption,true);
 regime('Do Kazakhstan citizens need a visa for Georgia?',/90 days/i);
 regime('Do Kazakhstan citizens need a visa for UAE?',/30 days/i);
});
test('diplomatic passport differs and is explicit',()=>{const a=regime('Do Kazakhstan diplomatic passport holders need a visa for Austria?',/90 days/i);assert.equal(a.regime.passport,'D');assert.equal(a.regime.assumption,false)});
test('Canada conflicting exact records are preserved',()=>{const a=query('Do Kazakhstan citizens need a visa for Canada?');assert.equal(a.regime.status,'conflict');assert.equal(a.regime.values.length,2);assert.equal(a.regime.passage_ids.length,2);assert.match(a.notice,/Conflicting/);assert.ok(a.extract.every(x=>x.cite===1))});
test('direction, unknown destination, ambiguity and fees',()=>{
 assert.equal(query('Do Russian citizens need a visa for Austria?').regime.status,'outside_scope');
 assert.equal(query('Do Kazakhstan citizens need a visa for Mars?').regime.status,'missing');
 assert.equal(query('Do Kazakhstan citizens need a visa for Austria or Georgia?').regime.status,'ambiguous');
 assert.equal(query('What is Nigeria tourist visa fee?'),null);
 assert.equal(query('Compare UK and Schengen short stay visa fees'),null);
});
test('Russian inflection and Korean longest-span aliases',()=>{
 regime('Нужна ли виза в Сербию для граждан Казахстана?',/30 days/i);
 assert.equal(regime('Do Kazakhstan citizens need a visa for South Korea?',/30 days/i).regime.country,'Republic of Korea');
 assert.equal(regime('Do Kazakhstan citizens need a visa for North Korea?',/^visa$/i).regime.country,'DPRK (North Korea)');
});
test('U.S. punctuation and category-specific amount',()=>{
 const a=query('What is U.S. tourist visa fee?');assert.equal(a.mode,'extractive');assert.ok(a.extract.some(x=>/Non-petition-based nonimmigrant visa.*\$185/.test(x.text)));assert.ok(a.extract.every(x=>!/Though petition-based|Border crossing/i.test(x.text)));assert.ok(a.sources.every(x=>x.source_id.startsWith('us-')));
});
test('source URL and citation envelope fail closed',()=>{
 assert.equal(vm.runInContext('safeHttp("javascript:alert(1)")',ctx),null);
 assert.equal(vm.runInContext('safeHttp("https://user:pass@example.com/")',ctx),null);
 ctx.hits=[{url:'https://example.com',title:'A',fetched:'2026-01-01'}];
 ctx.reply={answer:'Claim [1]',sources:[{n:1,url:'https://example.com',title:'A',fetched:'2026-01-01'}]};
 assert.equal(vm.runInContext('validLLM(reply,hits)',ctx),true);
 ctx.reply.answer='Claim [2]';assert.equal(vm.runInContext('validLLM(reply,hits)',ctx),false);
 ctx.reply.answer='Claim [1]';ctx.reply.sources[0].url='https://elsewhere.example';assert.equal(vm.runInContext('validLLM(reply,hits)',ctx),false);
});
test('registration routing selects recorded exact table cell only',()=>{
 const a=regime('Do I need to register if I stay in Baku for 45 days?',/more than 30 days, registration/i);
 assert.equal(a.regime.country,'Azerbaijan');
 assert.equal(regime('Нужна ли регистрация в Таджикистане?',/registration with competent authorities/i).regime.country,'Tajikistan');
 assert.equal(query('Do I need registration in Georgia?').regime.status,'missing');
});
test('Dominican Republic Cyrillic alias distinct from Dominica',()=>{
 assert.equal(regime('Нужна ли виза в Доминиканскую Республику?',/60 days/).regime.country,'Dominican Republic');
 assert.equal(regime('Do I need a visa for Dominica?',/^visa$/).regime.country,'Dominica');
});
test('hypothetical guarantee, future year, special purpose and unknown scope abstain',()=>{
 for(const q of ['Can I guarantee a visa-free stay in Georgia?','Do I need a visa for Georgia in 2028?','Can I work in Georgia visa-free?','What if the rules change; do I need a visa for Austria?']){
   const a=query(q);assert.equal(a.regime.status,'outside_scope');assert.equal(a.extract.length,0);
 }
 assert.equal(query('What paperwork for Mars?'),null);
 assert.equal(query('What is the visa fee for Monaco or Canada?'),null);
});
test('Italy standard and age 6–12 fee but not conditional agreement',()=>{
 const a=query('What is the Italian Schengen tourist visa fee?');assert.equal(a.mode,'fee');assert.equal(a.extract.length,2);assert.match(a.extract[0].text,/90 euro/);assert.match(a.extract[1].text,/6 e 12 anni: 45 euro/);
 assert.equal(a.sources[0].source_id,'it-ambastana-costa');
 assert.equal(query('Italy Schengen short stay visa fee for eligible facilitation agreement citizens?'),null);
});
