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


FIXED = {"stable": .08, "neutral": .14, "aggressive": .22}
dr = pd.concat([daily["kr"], daily["us"]], axis=1).sort_index()
ends = pd.date_range("2018-06-30", "2026-08-31", freq="ME")
rows = []
for e in ends:
    sig, ok = {}, {}
    for m in ("kr", "us"):
        w = daily[m].loc[:e].tail(60)
        cnt = w.count(); sig.update((w.std() * 252 ** .5).to_dict())
        ok[m] = [s for s in pools[m][0] if cnt.get(s, 0) >= 55]
    wk = weekly.loc[:e].tail(156); wcnt = wk.count()
    for m in ok: ok[m] = [s for s in ok[m] if wcnt.get(s, 0) >= 100]
    if min(len(v) for v in ok.values()) < 20: continue
    fwd = dr.loc[(dr.index > e) & (dr.index <= e + pd.DateOffset(months=3))]
    iv = {m: sig[pools[m][1]] for m in ("kr", "us")}
    for p, (s, b) in T.items():
        for q in QS:
            for _ in range(N_PER):
                n = int(rng.integers(5, 11))
                n_kr = 0 if q == 0 else (n if q == 1 else max(2, round(n * q)))
                n_us = 0 if q == 1 else (n if q == 0 else max(2, n - n_kr))
                wt = {}
                for m, k, share in (("kr", n_kr, q), ("us", n_us, 1 - q)):
                    if k == 0: continue
                    for x in rng.choice(ok[m], k, replace=False): wt[x] = s * share / k
                    wt[pools[m][2]] = b * share
                cols = list(wt); wv = np.array([wt[x] for x in cols]); sv = np.array([sig[x] for x in cols])
                C = wk[cols].corr(min_periods=60).fillna(0).values; np.fill_diagonal(C, 1)
                d = wv * sv; pv = float(np.sqrt(max(d @ C @ d, 0)))
                kr_raw = iv["kr"] * MULT[p]; us_t = iv["us"] * MULT[p] * 1.25
                pr = (np.exp(fwd[cols].fillna(0)) - 1) @ wv
                path = np.cumprod(1 + pr.values)
                mdd = float((path / np.maximum.accumulate(np.r_[1, path])[1:] - 1).min()) if len(path) else 0.0
                fs = float(pr.std()*252**.5) if len(pr)>20 else np.nan
                rows.append((e, p, q, pv, q*min(kr_raw,CAP[p])+(1-q)*us_t, mdd, fs, min(kr_raw,CAP[p]), us_t))

df = pd.DataFrame(rows, columns=["e","p","q","pv","new","mdd","fs","ak","bu"])
# ① 장기 지수 σ: 60일 σ의 직전 504거래일 중앙값. ③ 두 지수의 주간 상관(156주)
L, RHO = {}, {}
for m in ("kr","us"):
    c = data[m][pools[m][1]].dropna(); v = np.log(c).diff().rolling(60).std()*252**.5
    L[m] = v.rolling(504, min_periods=250).median()
ik, iu = pools["kr"][1], pools["us"][1]
for e in df.e.unique():
    wk = weekly.loc[:e].tail(156)[[ik, iu]].dropna()
    RHO[e] = wk.corr().iloc[0,1]
lk = {e: L["kr"].loc[:e].iloc[-1] for e in df.e.unique()}; lu = {e: L["us"].loc[:e].iloc[-1] for e in df.e.unique()}
mult = df.p.map(MULT); a = df.e.map(lk)*mult; b = df.e.map(lu)*mult*1.25; r = df.e.map(RHO); q = df.q
df["t1"] = q*a + (1-q)*b
df["t3"] = np.sqrt((q*df.ak)**2 + ((1-q)*df.bu)**2 + 2*q*(1-q)*df.ak*df.bu*r)
df["t13"] = np.sqrt((q*a)**2 + ((1-q)*b)**2 + 2*q*(1-q)*a*b*r)
# 같은 전체 경고 비율에서 비교하려고 성향별로 지금 규칙의 경고 비율에 맞춘 배율도 본다
for col in ("t3","t13"):
    df[col+"m"] = df[col]
    for p in T:
        g = df.p==p; target = (df.pv[g] > df.new[g]).mean()
        k = np.quantile(df.pv[g]/df[col][g], 1-target); df.loc[g, col+"m"] = df[col][g]*k
        print(p, col, "맞춘 배율", round(k,2))
crisis = df.e.between("2020-01-31","2020-03-31") | df.e.between("2021-12-31","2022-09-30")
NAMES = {"new":"지금 규칙","t3":"③","t3m":"③(비율맞춤)","t13m":"①+③(비율맞춤)"}
for p in T:
    g0 = df[df.p==p]; thr = g0.mdd.quantile(.10)
    print(); print(f"== {p}: 큰 손실 = 3개월 낙폭 {thr:.1%} 이하")
    for qq in QS:
        g = g0[g0.q==qq]; bad = g.mdd<=thr; cr = crisis[g.index]
        print(f" 국내몫 {qq:.2f} 기준선 {bad.mean()*100:.0f}%")
        for col, nm in NAMES.items():
            w = g.pv > g[col]; vb = g.fs > g[col]
            print(f"   {nm:14s} 경고 {w.mean()*100:5.1f}%  잡음 {(w&bad).sum()/bad.sum()*100:5.1f}%  적중 {(w&bad).sum()/max(w.sum(),1)*100:5.1f}%  위기 {w[cr].mean()*100:5.1f}%  σ적중 {(w&vb).sum()/max(w.sum(),1)*100:5.1f}%  σ잡음 {(w&vb).sum()/max(vb.sum(),1)*100:5.1f}%")
