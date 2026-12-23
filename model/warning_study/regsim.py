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
                rows.append((e, p, q, pv, q*kr_raw+(1-q)*us_t, q*min(kr_raw,CAP[p])+(1-q)*us_t, FIXED[p], mdd))
df = pd.DataFrame(rows, columns=["e","p","q","pv","old","new","fixed","mdd"])

# 시장 국면: 지수(원화) 60일 σ ÷ 직전 252일 동안 60일 σ 중앙값, 지수가 200일 평균 아래
reg = {}
for m in ("kr","us"):
    c = data[m][pools[m][1]].dropna()
    r = np.log(c).diff(); v = r.rolling(60).std()
    ratio = v / v.rolling(252).median().shift(1)
    below = c < c.rolling(200).mean()
    reg[m] = pd.DataFrame({"ratio": ratio, "below": below})
def flags(e, m):
    x = reg[m].loc[:e].iloc[-1]; return x.ratio, bool(x.below)
F = {e: {m: flags(e, m) for m in ("kr","us")} for e in df.e.unique()}
def regime(row, th, trend):
    for m, sh in (("kr", row.q), ("us", 1-row.q)):
        if sh < .25: continue
        ratio, below = F[row.e][m]
        if ratio > th and (below if trend else True): return True
    return False
crisis = df.e.between("2020-01-31","2020-03-31") | df.e.between("2021-12-31","2022-09-30")
RULES = {"상대(지금)": lambda g: g.pv > g.new}
for th in (1.3, 1.5):
    RULES[f"국면σ>{th}"] = (lambda th: lambda g: g.apply(lambda r: regime(r, th, False), axis=1))(th)
    RULES[f"국면σ>{th}+하락"] = (lambda th: lambda g: g.apply(lambda r: regime(r, th, True), axis=1))(th)
print("months", df.e.nunique(), "rows", len(df))
for p in T:
    g0 = df[df.p == p]; thr = g0.mdd.quantile(.10)
    print(); print(f"== {p}: 큰 손실 = 3개월 낙폭 {thr:.1%} 이하")
    for q in QS:
        g = g0[g0.q == q]; bad = g.mdd <= thr; cr = crisis[g.index]
        rel = RULES["상대(지금)"](g)
        print(f" 국내몫 {q:.2f}  기준선 {bad.mean()*100:.0f}%")
        for name, f in RULES.items():
            w = f(g)
            for lab, ww in ((name, w),) + (((name+" 또는 상대", w | rel),) if name != "상대(지금)" else ()):
                print(f"   {lab:20s} 경고 {ww.mean()*100:5.1f}%  잡음 {(ww&bad).sum()/bad.sum()*100:5.1f}%  적중 {(ww&bad).sum()/max(ww.sum(),1)*100:5.1f}%  위기 {ww[cr].mean()*100:5.1f}%")
