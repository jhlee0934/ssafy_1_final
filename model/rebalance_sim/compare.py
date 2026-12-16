"""카드 규칙 수정(JMC-89) 전후의 시뮬레이션 비교와 채택 판정. 설계 docs/superpowers/specs/2026-12-15-curation-leader-ivol-design.md 4.5.

    python model/rebalance_sim/compare.py <기준선.json> <새.json> > data/sim/compare.md

두 파일은 `manage.py dumpdata simulation.Simulation` 결과다. 지수 변형은 카드를 쓰지 않아 새 파일에 없으면 기준선 것을 쓴다.
"""
import json
import statistics
import sys

PROFILES = ("stable", "neutral", "aggressive")
SEEDS = (3_000_000, 10_000_000, 50_000_000)
MONTHS = (2, 6, 12)
# 설계 4.5: 최대 낙폭이 지금 규칙보다 2%p 넘게 깊어지면 채택하지 않는다(돌리기 전에 고정한 값)
MDD_SLACK = 0.02


def load(path) -> dict[tuple[str, int, int, str], dict]:
    with open(path, encoding="utf-8") as f:
        rows = json.load(f)
    return {(r["fields"]["risk_profile"], r["fields"]["seed_krw"], r["fields"]["check_months"], r["fields"]["variant"]):
            r["fields"] for r in rows}


def verdict(before: dict, after: dict) -> tuple[bool, list[dict]]:
    """설계 4.5: 시드 1,000만 원·2개월 관리의 세 성향 모두 수익률이 높고 낙폭이 2%p 넘게 깊어지지 않아야 채택."""
    rows = []
    for p in PROFILES:
        b, a = (x[(p, 10_000_000, 2, "managed")]["summary"] for x in (before, after))
        # 낙폭은 음수로 저장된다. 경계값(정확히 2%p)이 부동소수 오차로 떨어지지 않게 아주 작은 여유를 둔다
        ok = a["return"] > b["return"] and a["max_drawdown"] >= b["max_drawdown"] - MDD_SLACK - 1e-12
        rows.append({"profile": p, "return_before": b["return"], "return_after": a["return"],
                     "mdd_before": b["max_drawdown"], "mdd_after": a["max_drawdown"], "ok": ok})
    return all(r["ok"] for r in rows), rows


def held_card_stocks(run: dict) -> int:
    """마지막 점검 뒤에도 가진, 카드로 산 종목 수. 관리 변형은 새 종목을 카드로만 산다."""
    checks = run["checks"]
    if not checks:
        return 0
    bought = {(c["market"], c["symbol"]) for x in checks for c in x["cards"]}
    held = {(h["market"], h["symbol"]) for h in checks[-1]["holdings"] if "symbol" in h}
    return len(bought & held)


def top_weight(run: dict):
    ws = [x["top_weight"] for x in run["checks"] if x.get("top_weight") is not None]
    return statistics.median(ws) if ws else None


def first_cards(run: dict) -> int:
    return len(run["checks"][0]["cards"]) if run["checks"] else 0


def pct(x) -> str:
    return "-" if x is None else f"{x * 100:+.1f}%"


def report(before: dict, after: dict) -> str:
    ok, rows = verdict(before, after)
    out = ["## 채택 기준 (1,000만 원·2개월 관리)", "",
           "| 성향 | 수익률 전 | 수익률 후 | 최대 낙폭 전 | 최대 낙폭 후 | 통과 |", "|---|---|---|---|---|---|"]
    out += [f"| {r['profile']} | {pct(r['return_before'])} | {pct(r['return_after'])} | {pct(r['mdd_before'])} | "
            f"{pct(r['mdd_after'])} | {'예' if r['ok'] else '아니오'} |" for r in rows]
    out += ["", "## 관리·조정 안 함 36개", "",
            "| 성향 | 시드 | 주기 | 변형 | 수익률 전 | 수익률 후 | 변동성 전 | 변동성 후 | 낙폭 전 | 낙폭 후 | 지수 대비 전 | 지수 대비 후 |",
            "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    detail = ["", "## 카드와 종목", "",
              "| 성향 | 시드 | 주기 | 첫 점검 카드 수 전 | 후 | 마지막 카드 종목 수 전 | 후 | 가장 큰 종목 비중 중앙값 후 |",
              "|---|---|---|---|---|---|---|---|"]
    # '조정 안 함'은 주기가 없어 0으로 저장된다. 지수 대비는 2개월 지수 변형과 비교한다(지수 변형도 처음에만 산다)
    runs = [(p, seed, m, "managed") for p in PROFILES for seed in SEEDS for m in MONTHS] + \
           [(p, seed, 0, "hold") for p in PROFILES for seed in SEEDS]
    for key in runs:
        p, seed, m, v = key
        b, a = before.get(key), after.get(key)
        if b is None or a is None:
            continue
        index = (after.get((p, seed, m or 2, "index")) or before.get((p, seed, m or 2, "index")) or {}).get("summary")
        bs, as_ = b["summary"], a["summary"]

        def gap(s):
            return None if index is None else s["return"] - index["return"]

        out.append(f"| {p} | {seed // 10_000:,}만 | {m} | {v} | {pct(bs['return'])} | {pct(as_['return'])} | "
                   f"{pct(bs['volatility'])} | {pct(as_['volatility'])} | {pct(bs['max_drawdown'])} | "
                   f"{pct(as_['max_drawdown'])} | {pct(gap(bs))} | {pct(gap(as_))} |")
        if v == "managed":
            tw = top_weight(a)
            detail.append(f"| {p} | {seed // 10_000:,}만 | {m} | {first_cards(b)} | {first_cards(a)} | "
                          f"{held_card_stocks(b)} | {held_card_stocks(a)} | {'-' if tw is None else f'{tw * 100:.1f}%'} |")
    return "\n".join([*out, *detail, "", f"판정: {'채택' if ok else '채택 안 함'}"])


if __name__ == "__main__":
    # Windows에서 파일로 돌리면 콘솔 코드페이지(cp949)로 써져 표가 깨진다
    sys.stdout.reconfigure(encoding="utf-8")
    print(report(load(sys.argv[1]), load(sys.argv[2])))
