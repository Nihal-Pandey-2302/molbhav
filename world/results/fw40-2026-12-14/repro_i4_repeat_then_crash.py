import json,sys,tempfile,shutil
from pathlib import Path
from molbhav.sim import money_fuzz as m
base=dict(sid="S10",rate=51000.0,rate2=52500.0,credit=15,adv=0.0,date="2026-12-17",qty=2.0,n=1,force=True,k=0)
def st(op,**k): d=dict(base,op=op); d.update(k); return d
variants={
 "crash_raw_after_approve":[st("quote"),st("accept"),st("tick"),st("approve"),st("crash_raw"),st("tick",n=3),st("approve")],
 "crash_after_approve":[st("quote"),st("accept"),st("tick"),st("approve"),st("crash"),st("tick",n=3),st("approve")],
 "orig":[st("quote"),st("accept"),st("tick"),st("approve"),st("repeat_same"),st("crash_raw"),st("tick",n=3),st("approve")],
}
for k,v in variants.items():
    d=Path(tempfile.mkdtemp())
    try: r=m.run_steps(d,v)
    except Exception as e: r=e
    print(k, type(r).__name__, getattr(r,'inv',None), str(r)[:150]); shutil.rmtree(d,ignore_errors=True)
