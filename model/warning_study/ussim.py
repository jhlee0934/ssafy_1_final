# 미국 단독: 달러/원화 × 일간 상관/주간 상관 네 가지로 예전 시뮬레이션(달러·일간, 같은 배수 경고 43/48/53%)과 맞춰 본다
import numpy as np, pandas as pd
from market.models import PriceDaily, Instrument, FxDaily
rng=np.random.default_rng(0)
T={"stable":(.30,.50),"neutral":(.55,.30),"aggressive":(.75,.15)}; MULT={"stable":.6,"neutral":1.0,"aggressive":1.3}
stocks=list(Instrument.objects.filter(market="us",is_etf=False).values_list("id",flat=True))
pick=[int(x) for x in rng.choice(stocks,300,replace=False)]
bi=Instrument.objects.get(market="us",symbol="SPY").id; bo=Instrument.objects.get(market="us",symbol="AGG").id
rows=PriceDaily.objects.filter(instrument_id__in=pick+[bi,bo],date__gte="2015-06-01").values_list("instrument_id","date","close")
usd=pd.DataFrame.from_records(list(rows),columns=["i","d","c"]).pivot(index="d",columns="i",values="c"); usd.index=pd.to_datetime(usd.index); usd=usd.astype(float)
fx=pd.Series(dict(FxDaily.objects.values_list("date","usdkrw")),dtype=float); fx.index=pd.to_datetime(fx.index); fx=fx.sort_index()
krw=usd.mul(fx.reindex(usd.index,method="ffill"),axis=0)
def prep(c):
    d=np.log(c).diff(); d=d.where(d.abs()<.5); w=np.log(c.resample("W-FRI").last()).diff(); return d,w.where(w.abs()<.5)
P={"usd":prep(usd),"krw":prep(krw)}
res={}
for e in pd.date_range("2018-06-30","2026-11-30",freq="ME"):
    for cur,(d,w) in P.items():
        dd=d.loc[:e].tail(60); wk=w.loc[:e].tail(156)
        if len(dd)<55: continue
        sig=dd.std()*252**.5; iv=sig[bi]; cnt=dd.count(); wc=wk.count()
        ok=[s for s in pick if cnt.get(s,0)>=55 and wc.get(s,0)>=100]
        if len(ok)<20: continue
        for p,(s,b) in T.items():
            r2=np.random.default_rng(hash((e.value,p))%2**32)
            for _ in range(30):
                n=int(r2.integers(5,11)); sel=[int(x) for x in r2.choice(ok,n,replace=False)]
                wt=pd.Series(s/n,index=sel); wt[bo]=b
                pv_d=float(((dd[wt.index].fillna(0))*wt).sum(axis=1).std()*252**.5)
                C=wk[wt.index].corr(min_periods=60).fillna(0).values; np.fill_diagonal(C,1); x=wt.values*sig[wt.index].values
                pv_w=float(np.sqrt(x@C@x))
                for k,pv in (("daily",pv_d),("weekly",pv_w)):
                    res.setdefault((cur,k,p),[]).append((pv>iv*MULT[p], pv>iv*MULT[p]*1.25, pv/iv))
for key in sorted(res):
    a=np.array(res[key]); print(key, f"같은 배수 {a[:,0].mean()*100:4.1f}%  ×1.25 {a[:,1].mean()*100:4.1f}%  σp/지수σ 중앙값 {np.median(a[:,2]):.2f}  n={len(a)}")
