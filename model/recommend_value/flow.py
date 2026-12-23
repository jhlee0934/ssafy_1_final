"""국내 수급 갈래 실험의 값·점수 함수 (설계 docs/superpowers/specs/2026-12-05-recommend-value-flow-design.md 6.2).

raw(pipelines/collect/kis_flow.py)를 pandas로 바로 읽는다. 서비스 배치에는 아직 넣지 않았다.
"""
import pandas as pd

from recommend_score import robust_score

WINDOW = 20
BASE = 60
# 창 안에 값이 절반 미만이면(거래정지·신규 상장) 평균이 몇 날에 끌려가 비운다
MIN_IN_WINDOW = WINDOW // 2
MIN_IN_BASE = BASE // 2
# 투자자 순매수 대금은 백만 원, acml_tr_pbmn은 원 단위다(model/recommend_value/RESULT.md 수급 절)
PBMN_UNIT = 1e6
# 거래량 비중(ssts_vol_rlim)은 KIS가 수정 거래량에 수정 전 공매도 수량을 나눠 액면분할 앞이 수십 분의 1로 찍힌다
# (삼성전자 2018-05 분할 전 0.03~0.11%, 거래대금 비중 1.5~5.5%). 분할에 영향받지 않는 거래대금 비중을 쓴다
SHORT_COL = "ssts_tr_pbmn_rlim"


def _last(df: pd.DataFrame, as_of: str, n: int, skip: int = 0) -> pd.DataFrame:
    rows = df[df["date"] <= as_of]
    return rows.iloc[max(len(rows) - skip - n, 0):len(rows) - skip]


def flow_values(investor: pd.DataFrame, short: pd.DataFrame, dates: list[str]) -> pd.DataFrame:
    """종목·기준일마다 net_buy20(외국인+기관 순매수 ÷ 거래대금, 20거래일)과 short_chg20(공매도 거래대금 비중 20일 평균 − 그 앞 60일 평균)."""
    # 거래정지일은 빈 값이 아니라 0으로 온다. 창 안 값 개수 검사가 정지일을 걸러 내도록 비운다
    investor = investor.astype({"acml_tr_pbmn": float})
    investor = investor.assign(acml_tr_pbmn=investor["acml_tr_pbmn"].where(investor["acml_tr_pbmn"] > 0))
    short = short.assign(rlim=short[SHORT_COL].where(short["acml_tr_pbmn"] > 0))
    inv = {s: g.sort_values("date") for s, g in investor.groupby("symbol")}
    sh = {s: g.sort_values("date") for s, g in short.groupby("symbol")}
    rows = []
    for sym in sorted(set(inv) | set(sh)):
        for d in dates:
            net = chg = None
            if sym in inv:
                w = _last(inv[sym], d, WINDOW).dropna(subset=["acml_tr_pbmn"])
                tr = w["acml_tr_pbmn"].sum()
                if len(w) >= MIN_IN_WINDOW and tr > 0:
                    net = (w["frgn_ntby_tr_pbmn"] + w["orgn_ntby_tr_pbmn"]).sum() * PBMN_UNIT / tr
            if sym in sh:
                recent = _last(sh[sym], d, WINDOW)["rlim"]
                base = _last(sh[sym], d, BASE, skip=WINDOW)["rlim"]
                if recent.count() >= MIN_IN_WINDOW and base.count() >= MIN_IN_BASE:
                    chg = recent.mean() - base.mean()
            rows.append((sym, d, net, chg))
    return pd.DataFrame(rows, columns=["symbol", "as_of", "net_buy20", "short_chg20"]).astype(
        {"net_buy20": float, "short_chg20": float})


def score_flow(pdf: pd.DataFrame) -> pd.Series:
    """한 날짜 묶음의 s_flow(0~100). 순매수가 클수록, 공매도 비중이 줄수록 높다."""
    s = pd.concat([robust_score(pdf["net_buy20"], "iqr"), robust_score(-pdf["short_chg20"], "iqr")], axis=1)
    return s.mean(axis=1, skipna=True)


# 공매도 전면 금지 기간(model/recommend_value/RESULT.md 수급 절). 금지 중에도 시장조성자 몫이 있어 값은 남지만 뜻이 다르다
SHORT_BANS = [("2020-03-16", "2021-05-02"), ("2023-11-06", "2025-03-30")]
# short_chg20은 기준일 앞 80거래일(20 + 60)을 본다. 금지가 끝난 뒤에도 그만큼은 금지 기간 값이 섞인다
BAN_TAIL_DAYS = 120


def outside_short_bans(pdf: pd.DataFrame) -> pd.DataFrame:
    """기준일이 금지 기간이거나 금지가 끝난 뒤 BAN_TAIL_DAYS 안인 행을 뺀다."""
    d = pd.to_datetime(pdf["as_of"])
    hit = pd.Series(False, index=pdf.index)
    for a, b in SHORT_BANS:
        hit |= (d >= a) & (d <= pd.Timestamp(b) + pd.Timedelta(days=BAN_TAIL_DAYS))
    return pdf[~hit]


def flow_totals(pdf: pd.DataFrame) -> pd.DataFrame:
    """세 갈래(total)·네 갈래(total4) 균등 평균에 s_flow를 한 갈래로 더한다. s_flow가 비면 실적 결측처럼 50이다
    (명세서 3.9). total이 비면(추세·모멘텀 없음) 그대로 비운다."""
    f = pdf["s_flow"].fillna(50.0)
    return pdf.assign(total3f=(pdf["total"] * 3 + f) / 4, total4f=(pdf["total4"] * 4 + f) / 5)


def load_raw(root, symbols) -> tuple[pd.DataFrame, pd.DataFrame]:
    """kis_flow raw(종목별 CSV)를 symbol 열을 붙여 읽는다."""
    def read(kind, cols):
        parts = []
        for s in symbols:
            p = root / kind / f"{s}.csv"
            if p.exists():
                parts.append(pd.read_csv(p, usecols=["date", *cols]).assign(symbol=s))
        return pd.concat(parts, ignore_index=True)

    inv = read("investor", ["frgn_ntby_tr_pbmn", "orgn_ntby_tr_pbmn", "acml_tr_pbmn"])
    sh = read("short_sale", [SHORT_COL, "acml_tr_pbmn"])
    return inv, sh
