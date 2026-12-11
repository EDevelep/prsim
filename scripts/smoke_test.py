#!/usr/bin/env python3
import json, os, subprocess, sys, time, urllib.request, urllib.error
root=os.path.dirname(os.path.dirname(__file__)); env=os.environ.copy(); env['PORT']='8765'; env['PRISM_DB']='/tmp/prism-smoke.db'
try: os.remove(env['PRISM_DB'])
except FileNotFoundError: pass
p=subprocess.Popen([sys.executable,os.path.join(root,'app.py')],cwd=root,env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
base='http://127.0.0.1:8765'
def req(path,body=None,key='prism_demo_pro_01'):
    data=json.dumps(body).encode() if body else None
    r=urllib.request.Request(base+path,data=data,headers={'Authorization':'Bearer '+key,'Content-Type':'application/json'})
    return urllib.request.urlopen(r,timeout=5)
try:
    for _ in range(40):
        try: req('/health'); break
        except Exception: time.sleep(.1)
    assert req('/health').status==200
    assert b'Try a chat completion' in req('/').read(); print('PASS browser console playground')
    payload={'model':'fast','messages':[{'role':'user','content':'What is a prism?'}]}
    r=req('/v1/chat/completions',payload); body=json.load(r); assert body['choices'][0]['message']['content'] and r.headers['x-prism-provider']=='mock-fast'; print('PASS completion and provider headers')
    r=req('/v1/chat/completions',{'model':'fast','messages':[{'role':'user','content':'Please tell me, what is the prism?'}]}); assert r.headers['x-prismcache']=='HIT'; print('PASS paraphrased semantic cache')
    r=req('/v1/chat/completions',{'model':'auto','stream':True,'messages':[{'role':'user','content':'Prove the Pythagorean theorem'}]}); text=r.read().decode(); assert 'data: [DONE]' in text; print('PASS stream and DONE terminator')
    try: req('/v1/chat/completions',payload,'invalid')
    except urllib.error.HTTPError as e: assert e.code==401; print('PASS invalid key rejection')
    try: req('/v1/chat/completions',{'model':'auto','messages':[{'role':'user','content':'Prove the Pythagorean theorem'}]},'prism_demo_fast_01')
    except urllib.error.HTTPError as e: assert e.code==403; print('PASS auto model allowlist')
    assert json.load(req('/v1/usage'))['by_key']; print('PASS usage persistence')
finally:
    p.terminate(); p.wait(timeout=5)

# Exercise live fallback in a fresh isolated process.
env['PORT']='8767'; env['PRISM_DB']='/tmp/prism-failover.db'; env['PRISM_FAIL_PROVIDER']='mock-fast'
try: os.remove(env['PRISM_DB'])
except FileNotFoundError: pass
p=subprocess.Popen([sys.executable,os.path.join(root,'app.py')],cwd=root,env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
try:
    base='http://127.0.0.1:8767'
    for _ in range(40):
        try: req('/health'); break
        except Exception: time.sleep(.1)
    r=req('/v1/chat/completions',{'model':'fast','messages':[{'role':'user','content':'Trigger provider failover'}]})
    assert r.headers['x-prism-provider']=='mock-smart' and r.headers['x-prism-fallback']=='true'
    print('PASS provider retry and fallback headers')
finally:
    p.terminate(); p.wait(timeout=5)
