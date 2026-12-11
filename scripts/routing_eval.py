#!/usr/bin/env python3
import json, os, sys
sys.path.insert(0,os.path.dirname(os.path.dirname(__file__)))
from app import classify
cases=json.load(open(os.path.join(os.path.dirname(os.path.dirname(__file__)),'routing_eval.json')))
correct=0
for i,c in enumerate(cases,1):
    actual=classify([{'role':'user','content':c['prompt']}]); ok=actual==c['expected']; correct+=ok
    print(f"{i:02d} {'PASS' if ok else 'FAIL'} expected={c['expected']} actual={actual} | {c['prompt']}")
print(f"Accuracy: {correct}/{len(cases)} = {correct/len(cases):.1%}")
