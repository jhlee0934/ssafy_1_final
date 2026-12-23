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

ends = pd.date_range("2018-06-30", "2026-11-30", freq="ME")
rows = []
for e in ends:
    sig, ok = {}, {}
    for m in ("kr", "us"):
        w = daily[m].loc[:e].tail(60)
        if len(w) < 55:
            break
        cnt = w.count()
        sig.update((w.std() * 252 ** .5).to_dict())
        ok[m] = [s for s in pools[m][0] if cnt.get(s, 0) >= 55]
    if len(ok) < 2:
        continue
    wk = weekly.loc[:e].tail(156)
    wcnt = wk.count()
    for m in ok:
        ok[m] = [s for s in ok[m] if wcnt.get(s, 0) >= 100]
    if min(len(v) for v in ok.values()) < 20:
        continue
    iv = {m: sig[pools[m][1]] for m in ("kr", "us")}
    for p, (s, b) in T.items():
        for q in QS:
            for _ in range(N_PER):
                n = int(rng.integers(5, 11))
                n_kr = 0 if q == 0 else (n if q == 1 else max(2, round(n * q)))
                n_us = 0 if q == 1 else (n if q == 0 else max(2, n - n_kr))
                wt = {}
                for m, k, share in (("kr", n_kr, q), ("us", n_us, 1 - q)):
                    if k == 0:
                        continue
                    for x in rng.choice(ok[m], k, replace=False):
                        wt[x] = s * share / k
                    # 설계 4.4 1번: 기준 채권 ETF는 시장 몫대로
                    wt[pools[m][2]] = b * share
                cols = list(wt)
                wv = np.array([wt[x] for x in cols])
                sv = np.array([sig[x] for x in cols])
                C = wk[cols].corr(min_periods=60).fillna(0).values
                np.fill_diagonal(C, 1)
                d = wv * sv
                pv = float(np.sqrt(max(d @ C @ d, 0)))
                kr_raw = iv["kr"] * MULT[p]
                us_t = iv["us"] * MULT[p] * 1.25
                old = q * kr_raw + (1 - q) * us_t
                new = q * min(kr_raw, CAP[p]) + (1 - q) * us_t
                rows.append((e, p, q, pv, old, new, iv["kr"], iv["us"], kr_raw > CAP[p]))

df = pd.DataFrame(rows, columns=["e", "p", "q", "pv", "old", "new", "ivk", "ivu", "capped"])
df.to_pickle("/tmp/mixsim.pkl")
print("months", df.e.nunique(), "rows", len(df))
for p in T:
    print(f"\n== {p}  (배수 {MULT[p]}, 국내 상한 {CAP[p]:.0%})")
    print("  국내몫  경고율(상한 전)  경고율(상한 후)  σp/목표 중앙값(후)  σp 중앙값")
    for q in QS:
        g = df[(df.p == p) & (df.q == q)]
        print(f"  {q:4.2f}   {(g.pv > g.old).mean()*100:6.1f}%        {(g.pv > g.new).mean()*100:6.1f}%"
              f"          {(g.pv / g.new).median():.2f}            {g.pv.median():.3f}")
m = df.drop_duplicates("e")
print("\n국내 지수σ 중앙값", round(m.ivk.median(), 3), " SPY 원화σ 중앙값", round(m.ivu.median(), 3))
for p in T:
    g = df[df.p == p].drop_duplicates("e")
    print(f"{p}: 국내 상한이 걸린 달 {g.capped.mean()*100:.0f}%,  국내 항 < 미국 항인 달 "
          f"{(np.minimum(g.ivk*MULT[p], CAP[p]) < g.ivu*MULT[p]*1.25).mean()*100:.0f}%")
