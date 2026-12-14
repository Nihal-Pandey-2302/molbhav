from molbhav.contracts import QuoteLine
from molbhav.negotiate.grounded_intake import ground
T=[("Marathi stated zero","नमस्कार! ACC PPC cement 50 kg bag चा दर ₹440 प्रति bag आहे. यासाठी advance लागत नाही आणि credit days नाहीत.",dict(rate=440,rate_unit="bag",advance_pct=0,credit_days=0)),
   ("25% advance + credit 0","TMT 12 mm Fe500D rate 59,250 per tonne. Payment 25% advance, baaki credit days 0 (delivery par).",dict(rate=59250,rate_unit="tonne",advance_pct=0,credit_days=0)),
   ("no zero anywhere","TMT 12 mm Fe500D rate 59,250 per tonne, 25% advance.",dict(rate=59250,rate_unit="tonne",advance_pct=0,credit_days=0))]
for n,t,kw in T:
    q=QuoteLine("x","S","item",**kw); print(n,"-> dropped",ground(q,t))
