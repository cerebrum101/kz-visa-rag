import test from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
const text=await readFile(new URL('../proxy/worker.js',import.meta.url),'utf8');
let sequence=0;
const origin='https://cerebrum101.github.io';
const corpus=[{id:'valid#001',organisation:'Embassy',title:'Official page',fetched:'2026-12-22',url:'https://gov.kz/official',text:'Actual evidence.'},
{id:'valid#002',organisation:'Consulate',title:'Official page two',fetched:'2026-12-22',url:'https://gov.kz/second',text:'More evidence.'}];
const good={question:'What are the requirements?',passage_ids:['valid#001'],turnstile_token:'fixture-token'};
async function fixture(t,options={}){
 const worker=(await import('data:text/javascript;base64,'+Buffer.from(text+'\n// fixture '+(++sequence)).toString('base64'))).default;
 let n=options.kv===undefined?null:options.kv, puts=0,captcha=0,index=0,calls=[];
 const original=globalThis.fetch;
 globalThis.fetch=async (url,init)=>{
  assert.equal(typeof url,'string');
  if(url==='https://challenges.cloudflare.com/turnstile/v0/siteverify'){
   captcha++;if(options.captchaError)throw Error('captcha fixture failure');
   const body=JSON.parse(init.body);
   assert.equal(body.secret,'fixture-secret');assert.equal(typeof body.response,'string');
   return Response.json(options.captchaResponse??{success:true,hostname:'cerebrum101.github.io'},{status:options.captchaStatus??200});
  }
  if(url==='https://index.invalid/fixture'||url==='https://index.invalid/second'){
   index++;if(options.indexError)throw Error('index fixture failure');
   return typeof options.indexRaw==='string'?new Response(options.indexRaw):Response.json({passages:options.corpus??corpus});
  }
  throw Error('unexpected URL in offline fixture: '+url);
 };
 t.after(()=>{globalThis.fetch=original});
 const env={INDEX_URL:'https://index.invalid/fixture',ALLOW_ORIGIN:origin,TURNSTILE_SECRET:'fixture-secret',
  RATE_KV:{async get(){if(options.kvError)throw Error('private store failure');return n},async put(_,value){puts++;n=value;}},
  AI:{async run(model,request){calls.push({model,request});if(options.aiError)throw Error('SECRET_TOKEN_12345');return options.output??{response:'Visa requirement [1]'};}}};
 if(options.noSecret)delete env.TURNSTILE_SECRET;
 const f={env,calls,counts:()=>({puts,captcha,index,model:calls.length,kv:n}),async call(payload=good,config={}){
  let body=config.raw!==undefined?config.raw:JSON.stringify(payload);
  const req=new Request('https://proxy.invalid'+(config.path??'/ask'),{method:config.method??'POST',
    headers:{'content-type':config.mime??'application/json',Origin:origin,'CF-Connecting-IP':config.ip??'198.51.100.7',...config.headers},
    ...((config.method==='GET'||config.method==='OPTIONS'||config.method==='HEAD')?{}:{body})});
  return worker.fetch(req,env);
 }};
 return f;
}
async function assertStatus(promise,status){const r=await promise;assert.equal(r.status,status);return r;}
function assertNoQuota(f){assert.equal(f.counts().puts,0);assert.equal(f.counts().model,0);}

test('valid request uses real index passages and returns numbered sources',async t=>{
 const f=await fixture(t);const r=await assertStatus(f.call(),200),b=await r.json();
 assert.equal(b.answer,'Visa requirement [1]');
 assert.equal(b.sources[0].url,corpus[0].url);
 assert.deepEqual(Object.keys(b.sources[0]).sort(),['n','organisation','title','url','fetched'].sort());
 assert.equal(r.headers.get('cache-control'),'no-store');assert.equal(r.headers.get('access-control-allow-origin'),origin);
 const payload=JSON.parse(f.calls[0].request.messages[1].content);
 assert.equal(payload.question,good.question);assert.equal(payload.passages[0].text,corpus[0].text);assert.equal(payload.passages[0].n,1);
 assert.deepEqual(f.counts(),{puts:1,captcha:1,index:1,model:1,kv:'1'});
});

test('malformed or null JSON and nonobject JSON do not consume quota',async t=>{
 const f=await fixture(t);
 for(const raw of ['{','null','[]','"hello"','7'])await assertStatus(f.call(good,{raw}),400);
 assert.equal(f.counts().captcha,0);assertNoQuota(f);
});
test('strict body shape, limits and types',async t=>{
 const f=await fixture(t);
 const cases=[{...good,question:{}},{...good,question:' '},{...good,question:'x'.repeat(501)},
  {...good,passage_ids:['valid#001','valid#001']},{...good,passage_ids:[]},{...good,passage_ids:[42]},
  {...good,passage_ids:Array(7).fill('valid#001')},{...good,passage_ids:['x'.repeat(121)]},
  {...good,turnstile_token:null},{...good,turnstile_token:'x'.repeat(2049)},{...good,turnstile_token:''},
  {...good,passage_text:'malicious external evidence'}];
 for(const input of cases)await assertStatus(f.call(input),400);
 await assertStatus(f.call(good,{raw:'"'+('x'.repeat(9000))+'"'}),413);
 await assertStatus(f.call(good,{headers:{'content-length':'9000'}}),413);
 await assertStatus(f.call(good,{mime:'text/plain'}),415);
 assert.equal(f.counts().captcha,0);assertNoQuota(f);
});
test('route, method, and foreign origin handled without model or quota',async t=>{
 const f=await fixture(t);
 await assertStatus(f.call(good,{path:'/other?next=/ask'}),404);
 await assertStatus(f.call(good,{method:'GET'}),405);
 await assertStatus(f.call(good,{method:'OPTIONS'}),204);
 await assertStatus(f.call(good,{method:'OPTIONS',path:'/wrong'}),404);
 await assertStatus(f.call(good,{headers:{Origin:'https://foreign.example'}}),403);
 assert.equal(f.counts().captcha,0);assertNoQuota(f);
});
test('failed CAPTCHA or wrong hostname does not burn quota',async t=>{
 const f=await fixture(t,{captchaResponse:{success:true,hostname:'other.example'}});
 await assertStatus(f.call(),403);assert.equal(f.counts().captcha,1);assert.equal(f.counts().index,0);assertNoQuota(f);
});
test('CAPTCHA service fails closed',async t=>{
 const f=await fixture(t,{captchaError:true});await assertStatus(f.call(),403);assertNoQuota(f);
});
test('CAPTCHA missing server secret fails closed',async t=>{
 const f=await fixture(t,{noSecret:true});await assertStatus(f.call(),403);assert.equal(f.counts().captcha,0);assertNoQuota(f);
});
test('unknown prototype IDs, unknown/valid mix rejected; no model or quota',async t=>{
 const f=await fixture(t);
 for(const ids of [['__proto__'],['constructor'],['valid#001','unknown'],['unknown']])
  await assertStatus(f.call({...good,passage_ids:ids}),400);
 assert.equal(f.counts().captcha,4);assert.equal(f.counts().index,1);assertNoQuota(f);
});
test('question with replacement metacharacters stays literal',async t=>{
 const f=await fixture(t),question="Literal %s and $& and $'";
 await assertStatus(f.call({...good,question}),200);
 const u=JSON.parse(f.calls[0].request.messages[1].content);
 assert.equal(u.question,question);assert.equal(u.passages[0].text,corpus[0].text);
});
test('index fetch failure fails closed',async t=>{
 const f=await fixture(t,{indexError:true});await assertStatus(f.call(),502);assertNoQuota(f);
});
test('index URL and passage shape checked, duplicate IDs rejected',async t=>{
 const f=await fixture(t,{corpus:[corpus[0],{...corpus[0],url:'javascript:alert(1)'}]});
 await assertStatus(f.call(),502);assertNoQuota(f);
});
test('duplicate index IDs are invalid',async t=>{
 const f=await fixture(t,{corpus:[corpus[0],{...corpus[0]}]});await assertStatus(f.call(),502);assertNoQuota(f);
});
test('oversized valid-source context rejected before quota charge',async t=>{
 const ps=Array.from({length:3},(_,i)=>({...corpus[0],id:'valid#'+i,text:'a'.repeat(23_000)}));
 const f=await fixture(t,{corpus:ps});
 await assertStatus(f.call({...good,passage_ids:ps.map(p=>p.id)}),413);assertNoQuota(f);
});
test('out-of-range citation and uncited response fail closed',async t=>{
 const f=await fixture(t,{output:{response:'Hallucinated citation [99]'}});
 await assertStatus(f.call(),502);assert.equal(f.counts().puts,1);
});
test('uncited answer is not presented as grounded',async t=>{
 const f=await fixture(t,{output:{response:'Uncited claim'}});await assertStatus(f.call(),502);
});
test('zero citation is rejected',async t=>{
 const f=await fixture(t,{output:{response:'Claim [0] and [1]'}});await assertStatus(f.call(),502);
});
test('model returns malformed object, fails safely',async t=>{
 const f=await fixture(t,{output:{response:{foo:'bar'}}});await assertStatus(f.call(),502);
});
test('model errors do not leak raw provider message',async t=>{
 const f=await fixture(t,{aiError:true});
 const r=await assertStatus(f.call(),502);assert.doesNotMatch(await r.text(),/SECRET_TOKEN/);
});
test('global cap at 300 fails closed',async t=>{
 const f=await fixture(t,{kv:'300'});await assertStatus(f.call(),429);assertNoQuota(f);
});
test('malformed KV numeric value fails closed',async t=>{
 const f=await fixture(t,{kv:'29invalid'});await assertStatus(f.call(),429);assertNoQuota(f);
});
test('KV unreachable fails closed',async t=>{
 const f=await fixture(t,{kvError:true});await assertStatus(f.call(),429);assertNoQuota(f);
});
test('same-isolate concurrent near-cap requests serialize quota checks',async t=>{
 const f=await fixture(t,{kv:'299'});
 const rs=await Promise.all([f.call(good,{ip:'198.51.100.1'}),f.call(good,{ip:'198.51.100.2'})]);
 assert.deepEqual(rs.map(r=>r.status).sort(),[200,429]);assert.equal(f.counts().puts,1);assert.equal(f.counts().model,1);assert.equal(f.counts().kv,'300');
});
test('actual checked-in corpus accepted by proxy shape/size validation',async t=>{
 const live=JSON.parse(await readFile(new URL('../docs/index.json',import.meta.url),'utf8'));
 const f=await fixture(t,{corpus:live.passages});
 const r=await assertStatus(f.call({...good,passage_ids:[live.passages[0].id]}),200);
 const result=await r.json();assert.equal(result.sources[0].url,live.passages[0].url);
});

test('malformed official index JSON fails closed without quota',async t=>{
 const f=await fixture(t,{indexRaw:'{bad json'});await assertStatus(f.call(),502);assertNoQuota(f);
});
test('empty official index fails closed without quota',async t=>{
 const f=await fixture(t,{corpus:[]});await assertStatus(f.call(),502);assertNoQuota(f);
});
test('oversized index body fails closed without quota',async t=>{
 const f=await fixture(t,{indexRaw:'x'.repeat(5_000_001)});await assertStatus(f.call(),502);assertNoQuota(f);
});
test('CAPTCHA service bad HTTP status fails closed even if body says success',async t=>{
 const f=await fixture(t,{captchaStatus:500});await assertStatus(f.call(),403);assertNoQuota(f);
});
test('the per-IP 31st valid request cannot reach CAPTCHA or shared quota',async t=>{
 const f=await fixture(t,{captchaResponse:{success:false}});
 for(let i=0;i<30;i++)await assertStatus(f.call(),403);
 await assertStatus(f.call(),429);assert.equal(f.counts().captcha,30);assertNoQuota(f);
});
test('changing configured official index cannot silently reuse previous URL cache',async t=>{
 const f=await fixture(t);await assertStatus(f.call(),200);
 f.env.INDEX_URL='https://index.invalid/second';
 await assertStatus(f.call(),200);assert.equal(f.counts().index,2);
});
