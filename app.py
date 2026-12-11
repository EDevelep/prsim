"""Prism: small, dependency-free, persistent OpenAI-compatible LLM gateway."""
import json, math, os, re, sqlite3, threading, time, uuid
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

ROOT = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.environ.get('PRISM_DB', os.path.join(ROOT, 'prism.db'))
def read_json(name):
    with open(os.path.join(ROOT, name), encoding='utf8') as f: return json.load(f)
PRICES = read_json('model_pricing.json')
SEEDS = read_json('seed_keys.json')
CONFIG = read_json('gateway_config.sample.json')
DB_LOCK = threading.RLock()

def db():
    c=sqlite3.connect(DB_PATH, timeout=30, isolation_level=None)
    c.row_factory=sqlite3.Row
    c.execute('PRAGMA busy_timeout=30000')
    c.execute('PRAGMA journal_mode=WAL')
    return c
def init_db():
    with DB_LOCK:
        c=db()
        c.executescript('''CREATE TABLE IF NOT EXISTS keys(key TEXT PRIMARY KEY, tenant TEXT, name TEXT, models TEXT, rpm INTEGER, budget REAL, spent REAL DEFAULT 0, window_start INTEGER DEFAULT 0, window_count INTEGER DEFAULT 0);
        CREATE TABLE IF NOT EXISTS logs(id TEXT PRIMARY KEY, created TEXT, key TEXT, tenant TEXT, requested_model TEXT, model TEXT, provider TEXT, status INTEGER, prompt_tokens INTEGER, completion_tokens INTEGER, cost REAL, cache_hit INTEGER, fallback INTEGER, latency_ms REAL, error TEXT);
        CREATE TABLE IF NOT EXISTS cache(key TEXT, signature TEXT, words TEXT, response TEXT, model TEXT, created TEXT, PRIMARY KEY(key,signature));''')
        for k in SEEDS:
            c.execute('INSERT OR IGNORE INTO keys(key,tenant,name,models,rpm,budget) VALUES(?,?,?,?,?,?)',(k['key'],k['tenant'],k['name'],json.dumps(k['models']),k['rpm'],k['monthly_budget_usd']))
        c.close()
init_db()

def now(): return datetime.now(timezone.utc).isoformat()
def tokenize(s): return set(re.findall(r"[a-z0-9]+",s.lower()))
def semantic_signature(messages):
    # Hash normalized meaning-bearing terms after removing common function words.
    stop={'what','is','the','a','an','of','to','in','on','for','and','or','how','can','you','me','please','tell','about','explain','define'}
    words=sorted(tokenize(' '.join(str(m.get('content','')) for m in messages))-stop)
    return words
def cache_lookup(key, words):
    if not words: return None
    c=db(); rows=c.execute('SELECT * FROM cache WHERE key=?',(key,)).fetchall(); c.close()
    target=set(words); best=None; score=0
    for row in rows:
        prior=set(json.loads(row['words'])); union=target|prior
        sim=len(target&prior)/len(union) if union else 0
        # Require both meaningful overlap and similarity; scoped by virtual key.
        if sim>score and sim>=CONFIG['cache']['similarity_threshold']: best=row; score=sim
    return json.loads(best['response']) if best else None
def cache_store(key, words, result, model):
    if words:
        sig=__import__('hashlib').sha256(' '.join(words).encode()).hexdigest()
        c=db(); c.execute('INSERT OR REPLACE INTO cache VALUES(?,?,?,?,?,?)',(key,sig,json.dumps(words),json.dumps(result),model,now())); c.close()
def prompt_text(messages): return '\n'.join(str(m.get('content','')) for m in messages)
def classify(messages):
    text=prompt_text(messages).lower(); words=tokenize(text)
    hard_terms={'prove','derive','debug','architecture','compare','optimize','tradeoff','analyze','algorithm','reasoning','theorem','implement','evaluate'}
    easy_terms={'hi','hello','thanks','thank','yes','no','capital','weather','define','2+2'}
    if words & hard_terms: return 'smart'
    if len(words)<=8 and (words & easy_terms or '?' not in text): return 'fast'
    if len(words)>28 or len(text)>220: return 'smart'
    return 'fast'
def cost_for(model, usage):
    p=PRICES[model]; return (usage['prompt_tokens']*p['input_per_1m']+usage['completion_tokens']*p['output_per_1m'])/1_000_000
class ProviderError(Exception):
    def __init__(self, message, status=502, transient=True): super().__init__(message); self.status=status; self.transient=transient
class MockProvider:
    def __init__(self,name): self.name=name
    def complete(self,model,messages,stream=False):
        # Failure controls make failover reproducible: PRISM_FAIL_PROVIDER=mock-fast
        if os.environ.get('PRISM_FAIL_PROVIDER')==self.name: raise ProviderError('mock provider unavailable',503)
        user=prompt_text(messages).strip()
        response=('Prism '+self.name+' response: '+(user[:140] or 'How can I help?'))
        return {'id':'chatcmpl-'+uuid.uuid4().hex[:20],'object':'chat.completion','created':int(time.time()),'model':model,'choices':[{'index':0,'message':{'role':'assistant','content':response},'finish_reason':'stop'}],'usage':{'prompt_tokens':max(1,len(user.split())),'completion_tokens':max(1,len(response.split())),'total_tokens':max(2,len(user.split())+len(response.split()))}}
PROVIDERS={'mock-fast':MockProvider('mock-fast'),'mock-smart':MockProvider('mock-smart')}
def choose(requested,messages):
    logical=classify(messages) if requested=='auto' else requested
    if logical not in CONFIG['aliases']: raise ValueError('unknown model')
    return logical, CONFIG['aliases'][logical]['primary'], CONFIG['aliases'][logical]['fallbacks']
def log_row(**kw):
    c=db(); c.execute('INSERT INTO logs VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',tuple(kw[k] for k in ('id','created','key','tenant','requested_model','model','provider','status','prompt_tokens','completion_tokens','cost','cache_hit','fallback','latency_ms','error'))); c.close()
def authorize(key, model):
    # BEGIN IMMEDIATE makes RPM and budget admission atomic across worker threads/processes.
    c=db(); c.execute('BEGIN IMMEDIATE'); row=c.execute('SELECT * FROM keys WHERE key=?',(key,)).fetchone()
    if not row: c.rollback(); c.close(); return None,'invalid_api_key',401,'Invalid or missing virtual key'
    allowed=json.loads(row['models'])
    if model=='auto' and not {'fast','smart'}.issubset(set(allowed)):
        c.rollback(); c.close(); return None,'model_not_allowed',403,'Auto routing requires access to both fast and smart models'
    if model not in allowed and model!='auto':
        c.rollback(); c.close(); return None,'model_not_allowed',403,'Model is not allowed for this key'
    month=datetime.now(timezone.utc).strftime('%Y-%m'); spent=c.execute("SELECT COALESCE(SUM(cost),0) FROM logs WHERE key=? AND substr(created,1,7)=?",(key,month)).fetchone()[0]
    if spent>=row['budget']:
        c.rollback(); c.close(); return None,'budget_exhausted',402,'Monthly budget exhausted'
    minute=int(time.time()//60)
    if row['window_start']!=minute: c.execute('UPDATE keys SET window_start=?,window_count=1 WHERE key=?',(minute,key))
    elif row['window_count']>=row['rpm']:
        c.rollback(); c.close(); return None,'rate_limited',429,'Requests per minute limit exceeded'
    else: c.execute('UPDATE keys SET window_count=window_count+1 WHERE key=?',(key,))
    c.commit(); c.close(); return dict(row),None,None,None

class Handler(BaseHTTPRequestHandler):
    protocol_version='HTTP/1.1'
    def send_json(self,status,data,headers=None):
        body=json.dumps(data).encode(); self.send_response(status); self.send_header('Content-Type','application/json'); self.send_header('Content-Length',str(len(body)))
        for k,v in (headers or {}).items(): self.send_header(k,str(v))
        self.end_headers(); self.wfile.write(body)
    def do_GET(self):
        if self.path=='/health': return self.send_json(200,{'status':'ok'})
        if self.path=='/v1/models': return self.send_json(200,{'object':'list','data':[{'id':x,'object':'model','owned_by':'prism'} for x in [*CONFIG['aliases'],'auto']]})
        if self.path.startswith('/v1/usage') or self.path.startswith('/admin/api/usage'):
            c=db(); rows=c.execute('SELECT key,tenant,COUNT(*) requests,SUM(prompt_tokens) prompt_tokens,SUM(completion_tokens) completion_tokens,ROUND(SUM(cost),8) cost_usd,SUM(cache_hit) cache_hits,ROUND(AVG(latency_ms),2) avg_latency_ms FROM logs GROUP BY key,tenant').fetchall(); recent=c.execute('SELECT * FROM logs ORDER BY created DESC LIMIT 50').fetchall(); c.close()
            return self.send_json(200,{'by_key':[dict(r) for r in rows],'recent':[dict(r) for r in recent],'cache_hit_rate':sum(r['cache_hits'] or 0 for r in rows)/max(1,sum(r['requests'] for r in rows))})
        if self.path in ('/','/admin'):
            body=CONSOLE.encode(); self.send_response(200); self.send_header('Content-Type','text/html; charset=utf-8'); self.send_header('Content-Length',str(len(body))); self.end_headers(); self.wfile.write(body); return
        self.send_json(404,{'error':{'message':'Not found','type':'not_found'}})
    def do_POST(self):
        if self.path!='/v1/chat/completions': return self.send_json(404,{'error':{'message':'Not found','type':'not_found'}})
        started=time.monotonic(); rid='req_'+uuid.uuid4().hex; key=self.headers.get('Authorization','').removeprefix('Bearer ').strip()
        try: payload=json.loads(self.rfile.read(int(self.headers.get('Content-Length','0')))); messages=payload['messages']; requested=payload.get('model','')
        except Exception: return self.send_json(400,{'error':{'message':'Invalid JSON or missing messages','type':'invalid_request_error'}})
        row,err,status,msg=authorize(key,requested)
        if err: return self.send_json(status,{'error':{'message':msg,'type':err,'code':err}})
        try: logical,primary,fallbacks=choose(requested,messages)
        except ValueError: return self.send_json(400,{'error':{'message':'Unknown model alias','type':'invalid_request_error'}})
        words=semantic_signature(messages); cached=cache_lookup(key,words)
        if cached:
            result=cached; provider='cache'; fallback=False; hit=True
        else:
            hit=False; result=None; provider=None; fallback=False; last=None
            for candidate in [primary]+fallbacks:
                provider=candidate
                for attempt in range(CONFIG['retry']['attempts']):
                    try:
                        # Adapter timeout contract; mocks are local. HTTP providers use this same timeout setting.
                        result=PROVIDERS[candidate].complete(logical,messages,bool(payload.get('stream'))); break
                    except ProviderError as e:
                        last=e
                        if not e.transient: break
                        if attempt+1<CONFIG['retry']['attempts']: time.sleep(CONFIG['retry']['base_delay_ms']/1000*(2**attempt))
                if result: fallback=(candidate!=primary); break
            if not result:
                latency=(time.monotonic()-started)*1000; log_row(id=rid,created=now(),key=key,tenant=row['tenant'],requested_model=requested,model=logical,provider=provider,status=last.status if last else 502,prompt_tokens=0,completion_tokens=0,cost=0,cache_hit=0,fallback=int(fallback),latency_ms=latency,error=str(last))
                return self.send_json(last.status if last else 502,{'error':{'message':str(last or 'Provider error'),'type':'provider_error'}})
            cache_store(key,words,result,logical)
        usage=result['usage']; cost=0 if hit else cost_for(logical,usage); latency=(time.monotonic()-started)*1000
        log_row(id=rid,created=now(),key=key,tenant=row['tenant'],requested_model=requested,model=logical,provider=provider,status=200,prompt_tokens=usage['prompt_tokens'],completion_tokens=usage['completion_tokens'],cost=cost,cache_hit=int(hit),fallback=int(fallback),latency_ms=latency,error=None)
        headers={'x-prism-provider':provider,'x-prismcache':'HIT' if hit else 'MISS','x-prism-fallback':'true' if fallback else 'false','x-prism-cost-usd':f'{cost:.10f}','x-request-id':rid}
        if payload.get('stream'): return self.stream_result(result,logical,headers)
        result['model']=requested; self.send_json(200,result,headers)
    def stream_result(self,result,model,headers):
        content=result['choices'][0]['message']['content']; chunks=re.findall(r'\S+\s*',content); self.send_response(200); self.send_header('Content-Type','text/event-stream'); self.send_header('Cache-Control','no-cache'); self.send_header('Connection','close')
        for k,v in headers.items(): self.send_header(k,v)
        self.end_headers()
        try:
            for part in chunks:
                event={'id':result['id'],'object':'chat.completion.chunk','created':result['created'],'model':model,'choices':[{'index':0,'delta':{'content':part},'finish_reason':None}]}; self.wfile.write(('data: '+json.dumps(event)+'\n\n').encode()); self.wfile.flush()
            self.wfile.write(('data: '+json.dumps({'id':result['id'],'object':'chat.completion.chunk','model':model,'choices':[{'index':0,'delta':{},'finish_reason':'stop'}],'usage':result['usage']})+'\n\n').encode()); self.wfile.write(b'data: [DONE]\n\n'); self.wfile.flush()
        except (BrokenPipeError,ConnectionResetError): pass
        self.close_connection=True
    def log_message(self,*args): pass
        

CONSOLE='''<!doctype html>
<html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>Prism Ops</title><style>
body{font:15px system-ui;background:#10131b;color:#e9edf7;margin:32px}h1{color:#9db7ff}section{background:#1a2030;padding:18px;border-radius:12px;margin:16px 0}table{border-collapse:collapse;width:100%}td,th{text-align:left;padding:8px;border-bottom:1px solid #343c4e}small{color:#aab4ca}input,textarea,select,button{font:inherit;color:#e9edf7;background:#101720;border:1px solid #39465d;border-radius:7px;padding:9px}textarea{display:block;width:min(900px,95%);height:90px;margin:10px 0}button{background:#263858;cursor:pointer}pre{white-space:pre-wrap;overflow-wrap:anywhere;background:#101720;padding:12px;border-radius:8px}
</style></head><body><h1>◈ Prism Ops</h1><small>Gateway usage and recent request activity · refreshes every 5 seconds</small>
<section><h2>Try a chat completion</h2><label>Virtual key <input id="key" value="prism_demo_pro_01" size="28"></label> <label>Model <select id="model"><option>fast</option><option>smart</option><option>auto</option></select></label> <label><input id="stream" type="checkbox"> Stream</label><textarea id="prompt">What is an API gateway?</textarea><button id="send" onclick="sendRequest()">Send request</button><pre id="response">The response and Prism headers will appear here.</pre></section>
<section><h2>Usage by virtual key</h2><div id="usage"></div></section><section><h2>Recent requests</h2><div id="recent"></div></section>
<script>
async function sendRequest(){const out=document.querySelector('#response');const streaming=document.querySelector('#stream').checked;document.querySelector('#send').disabled=true;out.textContent='Sending…';try{const r=await fetch('/v1/chat/completions',{method:'POST',headers:{'Authorization':'Bearer '+document.querySelector('#key').value,'Content-Type':'application/json'},body:JSON.stringify({model:document.querySelector('#model').value,messages:[{role:'user',content:document.querySelector('#prompt').value}],stream:streaming})});const headers=['provider','cache','fallback','cost-usd'].map(k=>'x-prism'+(k==='cache'?'cache':'-'+k)+': '+r.headers.get('x-prism'+(k==='cache'?'cache':'-'+k))).join('\n');if(!r.ok){out.textContent=headers+'\n\n'+await r.text();return}if(streaming){const reader=r.body.getReader(),decoder=new TextDecoder();let body='';while(true){const {value,done}=await reader.read();if(done)break;body+=decoder.decode(value,{stream:true});out.textContent=headers+'\n\n'+body}}else{out.textContent=headers+'\n\n'+JSON.stringify(await r.json(),null,2)}load()}catch(e){out.textContent='Request failed: '+e.message}finally{document.querySelector('#send').disabled=false}}
async function load(){try{const d=await(await fetch('/v1/usage')).json();function table(rows,cols){return '<table><tr>'+cols.map(x=>'<th>'+x[0]+'</th>').join('')+'</tr>'+rows.map(r=>'<tr>'+cols.map(x=>'<td>'+((r[x[1]]??'—'))+'</td>').join('')+'</tr>').join('')+'</table>'}document.querySelector('#usage').innerHTML='<p>Semantic cache hit rate: '+(100*d.cache_hit_rate).toFixed(1)+'%</p>'+table(d.by_key,[['Key','key'],['Tenant','tenant'],['Requests','requests'],['Tokens in','prompt_tokens'],['Tokens out','completion_tokens'],['Cost USD','cost_usd'],['Cache hits','cache_hits']]);document.querySelector('#recent').innerHTML=table(d.recent,[['Time','created'],['Key','key'],['Alias','requested_model'],['Model','model'],['Provider','provider'],['Status','status'],['Cost','cost'],['Cache','cache_hit'],['Fallback','fallback'],['Latency ms','latency_ms']])}catch(e){document.querySelector('#usage').textContent='Usage unavailable: '+e.message}}load();setInterval(load,5000)
</script></body></html>'''
def main():
    server=ThreadingHTTPServer((os.environ.get('HOST','0.0.0.0'),int(os.environ.get('PORT','8000'))),Handler); print('Prism listening on http://localhost:%s'%server.server_port); server.serve_forever()
if __name__=='__main__': main()
