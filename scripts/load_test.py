#!/usr/bin/env python3
"""Concurrent load and admission check against seeded virtual key limits."""
import concurrent.futures,json,os,subprocess,sys,time,urllib.request,urllib.error
root=os.path.dirname(os.path.dirname(__file__)); env=os.environ.copy(); env['PORT']='8766'; env['PRISM_DB']='/tmp/prism-load.db'
try: os.remove(env['PRISM_DB'])
except FileNotFoundError: pass
p=subprocess.Popen([sys.executable,os.path.join(root,'app.py')],cwd=root,env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL); base='http://127.0.0.1:8766'
def go(i):
    req=urllib.request.Request(base+'/v1/chat/completions',data=json.dumps({'model':'fast','messages':[{'role':'user','content':f'Load request number {i}'}]}).encode(),headers={'Authorization':'Bearer prism_demo_limited_01','Content-Type':'application/json'})
    try:
        with urllib.request.urlopen(req,timeout=10) as r: return r.status
    except urllib.error.HTTPError as e: return e.code
try:
    for _ in range(50):
        try: urllib.request.urlopen(base+'/health',timeout=1); break
        except Exception: time.sleep(.1)
    with concurrent.futures.ThreadPoolExecutor(max_workers=20) as pool: statuses=list(pool.map(go,range(40)))
    print('Concurrent requests:',len(statuses),'accepted:',statuses.count(200),'rate limited:',statuses.count(429))
    print('Over-admission:',max(0,statuses.count(200)-2),'(key limit is 2 requests/minute)')
    print('Status counts:',{s:statuses.count(s) for s in set(statuses)})
finally: p.terminate(); p.wait(timeout=5)
