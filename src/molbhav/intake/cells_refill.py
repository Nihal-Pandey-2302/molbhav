"""FS46: re-score the voice rows of eval's cascade run after the rules refill (`cascade.fill_missing`, rules-only, no SIE), on the stored transcripts; halves by md5 of the file stem (0 = fitted on, 1 = held out). Output in bench/results/cells-2026-12-14/refill.txt"""
import copy
import json
import os
from collections import Counter

import molbhav.intake.cascade as C
from molbhav.eval.extraction import load_labels, score_input, to_message
from molbhav.intake.rules import extract_rules

C.extract_quotes = lambda msg, cat: extract_rules(msg, cat)
from molbhav.intake.cascade import fill_missing
from molbhav.intake.voice_numbers import transcript
from molbhav.world import loaders

cat=loaders.load_catalogue()
L={i.input_id:i for i in load_labels()}
rows=[json.loads(l) for l in open("bench/results/cascade-eval-final-2026-12-14/results.jsonl")]  # noqa: SIM115 CI lint: behaviour-neutral, 2026-12-19
import hashlib

tot=Counter()
half=Counter()
for r in rows:
    if r["error"] or r["kind"]!=os.environ.get("KIND","voice"): continue
    it=L[r["input_id"]]; m=to_message(it); t=transcript(it)
    if not t: continue
    m.text=t
    pre=score_input(r["pred_today"],it)
    lines=copy.deepcopy(r["pred_today"])
    try: lines,filled=fill_missing(lines,m,cat)
    except Exception as e: print("ERR",e); continue  # noqa: BLE001 CI lint: behaviour-neutral, 2026-12-19
    post=score_input(lines,it)
    h=int(hashlib.md5(r['input_id'].split('/')[-1].rsplit('.',1)[0].encode()).hexdigest(),16)%2
    for name,s in(("pre",pre),("post",post)):
        for f,vs in s["fields"].items():
            for v in vs:
                tot[(name,f,v=="right")]+=1
                if f in('rate_unit',): half[(name,h,v=='right')]+=1
fs=sorted({k[1] for k in tot})
for f in fs: print(f, "pre",tot[("pre",f,True)],"post",tot[("post",f,True)],"of",tot[("pre",f,True)]+tot[("pre",f,False)])
print("all pre",sum(v for k,v in tot.items() if k[0]=="pre" and k[2]),"post",sum(v for k,v in tot.items() if k[0]=="post" and k[2]),"of",sum(v for k,v in tot.items() if k[0]=="pre"))

half2=Counter()
for r in rows:
    if r["error"] or r["kind"]!=os.environ.get("KIND","voice"): continue
    it=L[r["input_id"]]; m=to_message(it); t=transcript(it)
    if not t: continue
    m.text=t; lines=copy.deepcopy(r["pred_today"]); lines,_=fill_missing(lines,m,cat)
    sc=score_input(lines,it)
    h=int(hashlib.md5(r['input_id'].split('/')[-1].rsplit('.',1)[0].encode()).hexdigest(),16)%2
    for f in ("freight","rate_unit"):
        for v in sc["fields"].get(f,[]): half2[(f,h,v=="right")]+=1
print({k:v for k,v in sorted(half2.items())})
