# 섞인 포트폴리오 경고 비율 시뮬레이션. backend 컨테이너에서 manage.py shell < 로 실행한다.
# 예전 배수 시뮬레이션(시장 하나씩)과 같은 틀: 매월 말, 템플릿 비율, 주식은 무작위 개별 종목 같은 비중, 채권은 114260·AGG,
# 예측 대신 60일 실현 σ. 다른 점: 서비스처럼 상관은 주간(W-FRI) 원화 수익률 156주, 미국은 원화 기준.
import numpy as np, pandas as pd
from market.models import PriceDaily, Instrument, FxDaily

rng = np.random.default_rng(0)
T = {"stable": (.30, .50), "neutral": (.55, .30), "aggressive": (.75, .15)}
MULT = {"stable": .6, "neutral": 1.0, "aggressive": 1.3}
CAP = {"stable": .15, "neutral": .25, "aggressive": .35}
QS = [1.0, .75, .5, .25, 0.0]  # 국내 몫
N_PER = 30
POOL = 300


def closes(ids):
    rows = PriceDaily.objects.filter(instrument_id__in=ids, date__gte="2015-06-01").values_list("instrument_id", "date", "close")
    f = pd.DataFrame.from_records(list(rows), columns=["i", "d", "c"]).pivot(index="d", columns="i", values="c")
    f.index = pd.to_datetime(f.index)
    return f.astype(float)


fx = pd.Series(dict(FxDaily.objects.values_list("date", "usdkrw")), dtype=float)
fx.index = pd.to_datetime(fx.index)
fx = fx.sort_index()

pools, data = {}, {}
for m, idx, bond in (("kr", "069500", "114260"), ("us", "SPY", "AGG")):
    stocks = list(Instrument.objects.filter(market=m, is_etf=False).values_list("id", flat=True))
    pick = [int(x) for x in rng.choice(stocks, min(POOL, len(stocks)), replace=False)]
    bi = Instrument.objects.get(market=m, symbol=idx).id
    bo = Instrument.objects.get(market=m, symbol=bond).id
    c = closes(pick + [bi, bo])
    if m == "us":
        # 명세서 3.4: 미국 자산의 원화 값 = 달러 종가 × 그날 이하 마지막 환율
        c = c.mul(fx.reindex(c.index, method="ffill"), axis=0)
    c.columns = [f"{m}:{x}" for x in c.columns]
    data[m] = c
    pools[m] = ([f"{m}:{x}" for x in pick if f"{m}:{x}" in c.columns], f"{m}:{bi}", f"{m}:{bo}")

allc = pd.concat([data["kr"], data["us"]], axis=1)
daily = {m: np.log(data[m]).diff() for m in data}
for m in daily:
    daily[m] = daily[m].where(daily[m].abs() < 0.5)  # 자료 오류·분할 제거
weekly = np.log(allc.resample("W-FRI").last()).diff()
weekly = weekly.where(weekly.abs() < 0.5)



# 리뷰 반영 검증(2026-12-08): 부트스트랩·위기 제외, 배수·미국 계수 함께 맞추기, σ 기준선, 고정 포트폴리오 추적
dr = pd.concat([daily["kr"], daily["us"]], axis=1).sort_index()
ends = pd.date_range("2018-06-30", "2026-08-31", freq="ME")
ik, iu = pools["kr"][1], pools["us"][1]
M = {}
for e in ends:
    sig, ok = {}, {}
    for m in ("kr","us"):
        w = daily[m].loc[:e].tail(60); cnt = w.count(); sig.update((w.std()*252**.5).to_dict())
        ok[m] = [s for s in pools[m][0] if cnt.get(s,0) >= 55]
    wk = weekly.loc[:e].tail(156); wcnt = wk.count()
    for m in ok: ok[m] = [s for s in ok[m] if wcnt.get(s,0) >= 100]
    if min(len(v) for v in ok.values()) < 20: continue
    fwd = dr.loc[(dr.index > e) & (dr.index <= e + pd.DateOffset(months=3))]
    rho = wk[[ik,iu]].dropna().corr().iloc[0,1]
    M[e] = dict(sig=sig, ok=ok, wk=wk, fwd=fwd, rho=rho)

def port_pv(e, cols, wv):
    d = M[e]; sv = np.array([d["sig"].get(x, np.nan) for x in cols])
    C = d["wk"][cols].corr(min_periods=60).fillna(0).values; np.fill_diagonal(C,1)
    x = np.nan_to_num(wv*sv); return float(np.sqrt(max(x@C@x,0)))
def fwd_stats(e, cols, wv):
    pr = (np.exp(M[e]["fwd"][cols].fillna(0))-1) @ wv; path = np.cumprod(1+pr.values)
    mdd = float((path/np.maximum.accumulate(np.r_[1,path])[1:]-1).min()) if len(path) else 0.0
    return mdd, (float(pr.std()*252**.5) if len(pr)>20 else np.nan)
def make(q, s, b, ok):
    n = int(rng.integers(5,11)); n_kr = 0 if q==0 else (n if q==1 else max(2, round(n*q))); n_us = 0 if q==1 else (n if q==0 else max(2, n-n_kr))
    wt = {}
    for m,k,sh in (("kr",n_kr,q),("us",n_us,1-q)):
        if k==0: continue
        for x in rng.choice(ok[m], k, replace=False): wt[x] = s*sh/k
        wt[pools[m][2]] = b*sh
    return list(wt), np.array(list(wt.values()))

rows = []
for e, d in M.items():
    for p,(s,b) in T.items():
        for q in QS:
            for _ in range(N_PER):
                cols, wv = make(q, s, b, d["ok"])
                mdd, fs = fwd_stats(e, cols, wv)
                rows.append((e,p,q,port_pv(e,cols,wv),mdd,fs,d["sig"][ik],d["sig"][iu],d["rho"]))
df = pd.DataFrame(rows, columns=["e","p","q","pv","mdd","fs","sk","su","rho"])
def target(df, k=1.0, c=1.25, blend=True):
    mult = df.p.map(MULT); cap = df.p.map(CAP)
    a = df.q*np.minimum(df.sk*mult*k, cap*k); bb = (1-df.q)*df.su*mult*k*c
    return np.sqrt(a**2+bb**2+2*a*bb*df.rho) if blend else a+bb
df["new"] = target(df, blend=False)
thr = df.groupby("p").mdd.transform(lambda x: x.quantile(.10)); df["bad"] = df.mdd <= thr

def metrics(g, col):
    w = g.pv > g[col]; bad = g.bad; vb = g.fs > g[col]
    return dict(rate=w.mean(), rec=(w&bad).sum()/max(bad.sum(),1), prec=(w&bad).sum()/max(w.sum(),1),
                base=bad.mean(), sprec=(w&vb).sum()/max(w.sum(),1), sbase=(~w&vb).sum()/max((~w).sum(),1))

print("months", df.e.nunique(), "rows", len(df))
# 1) 배수 k·미국 계수 c를 함께: 국내 몫별 경고 비율이 평평하고 평균이 지금 규칙과 같게
print("\n[배수·미국 계수 격자] 성향별 국내 몫 100/75/50/25/0% 경고 비율")
best = {}
for p in T:
    g = df[df.p==p]; cur = (g.pv>g.new).mean()
    cand = []
    for k in np.arange(.80,1.41,.04):
        for c in np.arange(.80,1.51,.05):
            t = target(g,k,c); r = [(g.pv[g.q==q] > t[g.q==q]).mean() for q in QS]
            cand.append((np.std(r)+3*abs(np.mean(r)-cur), k, c, r))
    cand.sort(key=lambda x: x[0]); best[p] = cand[0]
    rnow = [(g.pv[g.q==q] > g.new[g.q==q]).mean() for q in QS]
    print(f" {p}: 지금 " + " / ".join(f"{x*100:.0f}" for x in rnow) + f"  (평균 {np.mean(rnow)*100:.1f}%)")
    for sc,k,c,r in cand[:3]:
        print(f"   ③ k={k:.2f} c={c:.2f}: " + " / ".join(f"{x*100:.0f}" for x in r) + f"  (평균 {np.mean(r)*100:.1f}%)")
for p in T:
    g = df.p==p; _,k,c,_ = best[p]; df.loc[g,"flat"] = target(df[g],k,c)
    t3 = target(df[g]); kk = np.quantile(df.pv[g]/t3, 1-(df.pv[g]>df.new[g]).mean()); df.loc[g,"t3m"] = t3*kk

# 2) 주요 지표 + σ 기준선
print("\n[중립형 지표] 경고/잡음/맞음/기준선 | σ맞음/σ기준선(경고 안 뜬 쪽)")
for q in QS:
    g = df[(df.p=="neutral")&(df.q==q)]
    for col,nm in (("new","지금"),("t3m","③×1.08"),("flat","③평평")):
        m = metrics(g,col)
        print(f" {q:.2f} {nm:7s} {m['rate']*100:5.1f} {m['rec']*100:5.1f} {m['prec']*100:5.1f} {m['base']*100:5.1f} | {m['sprec']*100:5.1f} {m['sbase']*100:5.1f}")

# 3) 3개월 블록 부트스트랩(달 묶음 재표집) 90% 구간
months = sorted(df.e.unique()); blocks = [months[i:i+3] for i in range(0,len(months),3)]
byE = {e:g for e,g in df.groupby("e")}
def boot(fn, B=500):
    r2 = np.random.default_rng(1); out=[]
    for _ in range(B):
        pick = r2.integers(0,len(blocks),len(blocks)); g = pd.concat([byE[e] for i in pick for e in blocks[i]]); out.append(fn(g))
    return np.nanpercentile(out,[5,95])
def prec(g,col): w=g.pv>g[col]; return (w&g.bad).sum()/max(w.sum(),1)
def rec(g,col): w=g.pv>g[col]; return (w&g.bad).sum()/max(g.bad.sum(),1)
print("\n[부트스트랩 90% 구간, 중립형]")
for q in (1.0,.5,0.0):
    sub = df[(df.p=="neutral")&(df.q==q)]; byE = {e:g for e,g in sub.groupby("e")}
    for nm,fn in (("지금 맞음", lambda g: prec(g,"new")), ("③평평 맞음", lambda g: prec(g,"flat")),
                  ("맞음 차(③평평−지금)", lambda g: prec(g,"flat")-prec(g,"new")),
                  ("잡음 차(③평평−지금)", lambda g: rec(g,"flat")-rec(g,"new")),
                  ("기준선", lambda g: g.bad.mean())):
        lo,hi = boot(fn); print(f" 국내몫 {q:.2f} {nm:20s} {lo*100:6.1f} ~ {hi*100:6.1f}%")
# 국내 국면 경고(국내만 가진 포트폴리오)
c = data["kr"][ik].dropna(); v = np.log(c).diff().rolling(60).std(); ratio = v/v.rolling(252).median().shift(1)
sub = df[(df.p=="neutral")&(df.q==1.0)].copy(); sub["reg"] = sub.e.map(lambda e: ratio.loc[:e].iloc[-1] > 1.3)
byE = {e:g for e,g in sub.groupby("e")}
lo,hi = boot(lambda g: (g.reg&g.bad).sum()/max(g.reg.sum(),1)); print(f" 국내 국면σ>1.3 맞음        {lo*100:6.1f} ~ {hi*100:6.1f}%")
lo,hi = boot(lambda g: (g.reg&g.bad).sum()/max(g.reg.sum(),1) - prec(g,"new")); print(f" 국내 국면 − 지금 맞음 차    {lo*100:6.1f} ~ {hi*100:6.1f}%")

# 4) 위기 하나씩 빼기(그 기간을 이후 3개월에 포함하는 월말 제외)
print("\n[위기 제외, 중립형 맞음/잡음]")
for nm,(a,z) in (("전체",(None,None)),("2020 제외",("2019-11-30","2020-06-30")),("2022 제외",("2021-10-31","2022-12-31"))):
    g0 = df[df.p=="neutral"] if a is None else df[(df.p=="neutral") & ~df.e.between(a,z)]
    line=[]
    for q in (1.0,.5,0.0):
        g=g0[g0.q==q]; line.append(f"{q:.1f}: 지금 {prec(g,'new')*100:4.1f}/{rec(g,'new')*100:4.1f} ③평평 {prec(g,'flat')*100:4.1f}/{rec(g,'flat')*100:4.1f} 기준 {g.bad.mean()*100:4.1f}")
    print(f" {nm:9s} " + " | ".join(line))

# 5) 고정 포트폴리오 추적: 2019-06 월말에 만든 같은 비중 포트폴리오를 매월 평가(종목이 빠지면 그 달 제외)
print("\n[고정 포트폴리오 추적, 중립형] 연간 켜짐 횟수 / 평균 지속(개월) / 1개월 만에 꺼진 비율 / 켜진 달 비율")
e0 = pd.Timestamp("2019-06-30"); later = [e for e in M if e >= e0]
sk = {e: M[e]["sig"][ik] for e in later}; su = {e: M[e]["sig"][iu] for e in later}; rh = {e: M[e]["rho"] for e in later}
p="neutral"; s,b = T[p]; _,kf,cf,_ = best[p]; k3 = df[df.p==p].eval("t3m/new").median()
for q in QS:
    res = {nm:[] for nm in ("지금","③평평","③평평+④")}
    for _ in range(60):
        cols, wv = make(q, s, b, M[e0]["ok"])
        pv = np.array([port_pv(e,cols,wv) for e in later])
        one = pd.DataFrame({"q":[q]*len(later),"sk":[sk[e] for e in later],"su":[su[e] for e in later],"rho":[rh[e] for e in later],"p":[p]*len(later)})
        tn = target(one, blend=False).values; tf = target(one,kf,cf).values
        for nm, on in (("지금", pv>tn), ("③평평", pv>tf)):
            res[nm].append(on)
        st=False; h=[]
        for x,t in zip(pv,tf):
            st = (x>t) if not st else (x>0.9*t); h.append(st)
        res["③평평+④"].append(np.array(h))
    line=[]
    for nm, arrs in res.items():
        starts=runs=0; lens=[]; short=0
        for a in arrs:
            a=a.astype(int); d=np.diff(np.r_[0,a,0]); st=np.where(d==1)[0]; en=np.where(d==-1)[0]
            L=en-st; lens+=list(L); short+=(L==1).sum(); starts+=len(st)
        yrs = len(later)/12*len(arrs)
        line.append(f"{nm} {starts/yrs:.2f}회 {np.mean(lens) if lens else 0:.1f}개월 {short/max(len(lens),1)*100:.0f}% {np.mean([a.mean() for a in arrs])*100:.0f}%")
    print(f" {q:.2f}: " + " | ".join(line))
