"""큐레이션 후보의 거르기와 줄 세우기(설계 6.3 거르기 1~4번, 고르기 6번). 수익률은 읽지 않는다:
수익률은 views가 고르는 순서대로 조금씩 읽는다(고르기 9번)."""
from dataclasses import dataclass
from functools import reduce
from operator import or_

from django.db.models import Q

from market.models import RiskScore
from market.recommend import current_weights, latest, payload
from risk.curation import rec_risk_score
from risk.data import latest_as_of
from risk.groups import Candidate, curation_candidates
from risk.profiles import Profile


@dataclass(frozen=True)
class Ranked:
    cand: Candidate
    score: float  # 균등 위험 점수(명세서 3.2 총점). 카드에 보이는 값이다
    grade: int | None
    recommend: dict

    # select(설계 6.3 고르기 7·8번)가 후보의 가지·하위 군집을 읽는다
    @property
    def branch(self) -> str:
        return self.cand.branch

    @property
    def cluster_id(self) -> str:
        return self.cand.cluster_id


def _at(as_of: dict) -> Q:
    return reduce(or_, (Q(instrument__market=m, as_of=d) for m, d in as_of.items()))


def ranked_candidates(held_groups: set[str], held_assets: set[tuple[str, str]], profile: Profile) -> list[Ranked]:
    cands = curation_candidates(held_groups, held_assets)
    if not cands:
        return []
    ids = [c.instrument_id for c in cands]
    # 위험 점수는 예측과 같은 as_of를 읽는다(load_assets와 같은 기준). 시장마다 한 번씩만 읽는다
    risks = {r.instrument_id: r for r in RiskScore.objects.filter(_at(latest_as_of()), instrument_id__in=ids)}
    recs = latest(ids)
    # 설계 6.5: 시장 심리 지수로 갈래 비중을 바꾼 총점으로 줄 세운다
    weights = current_weights()
    out = []
    for c in cands:
        r, rec = risks.get(c.instrument_id), recs.get(c.instrument_id)
        # 설계 6.3 거르기 2·3번: 거래정지·이력 부족과 점수를 모르는 후보는 상한을 지키는지 알 수 없어 뺀다
        if r is None or rec is None or rec.total is None or r.total is None or r.suspended or r.insufficient:
            continue
        rec_payload = payload(rec, weights.get(c.market))
        # 60일 평균 아래로 막 내려선 종목은 뺀다. 이 문구는 보유 종목 경고용(설계 6.6)이라 추천 카드의 근거로 달 수 없다
        if "ma_breakdown" in rec_payload["situations"]:
            continue
        rr = rec_risk_score(r.s_drawdown, r.s_liquidity, r.s_financial, r.s_event)
        if rr is None or rr > profile.rec_risk_cap:
            continue
        out.append(Ranked(c, r.total, r.grade, rec_payload))
    # 같은 요청은 늘 같은 카드가 나오도록 시장·종목코드로 동점을 가른다
    return sorted(out, key=lambda x: (-x.recommend["total"], x.cand.market, x.cand.symbol))


def risky_holdings(instrument_ids: list[int], profile: Profile) -> dict[int, dict]:
    """보유 종목 중 추천 후보를 거르는 기준에 걸리는 것(설계 4.4 3번). 점수를 모르면 위험 종목으로 보지 않는다(계획 결정 4)."""
    if not instrument_ids:
        return {}
    out = {}
    for r in RiskScore.objects.filter(_at(latest_as_of()), instrument_id__in=instrument_ids):
        rr = rec_risk_score(r.s_drawdown, r.s_liquidity, r.s_financial, r.s_event)
        reasons = [k for k, hit in (("suspended", r.suspended), ("insufficient", r.insufficient),
                                    ("rec_risk_over_cap", rr is not None and rr > profile.rec_risk_cap)) if hit]
        if reasons:
            out[r.instrument_id] = {"reasons": reasons, "rec_risk_score": rr}
    return out
