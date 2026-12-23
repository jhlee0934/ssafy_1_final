"""군집 의미를 LLM에 물어 사람 판정을 넓힌다(설계 2026-12-04-joint-cluster 5.7). 개발 중 실험 전용이다.

    docker exec -w /opt/project/model/cluster_eval jmc-airflow-scheduler-1 pip install --user anthropic
    docker exec -w /opt/project/model/cluster_eval jmc-airflow-scheduler-1 python llm_review.py --as-of 2026-11-27

키는 저장소 .env의 개발용 팀 키 ANTHROPIC_API_KEY다. 서비스 배치는 이 스크립트를 부르지 않는다(서비스는 BYOK).
anthropic SDK는 실험에서만 쓰므로 Airflow·Spark 이미지 의존성(requirements.txt)에 넣지 않고 위처럼 따로 깐다.
결과는 labels/llm_{as_of}.csv에 쌓는다. 같은 군집 구성(members_hash)은 다시 묻지 않는다.
"""
import argparse
import hashlib
import json
import os
import re

import numpy as np
import pandas as pd

from joint import HERE, OUT, universe_at
from cluster_tree import build_tree

ROOT = HERE.parents[1]
MODEL = "claude-opus-5-5"
MAX_TOKENS = 2048
TOP = 30
COLS = ["cluster_id", "members_hash", "n", "theme", "summary", "confidence", "model"]
PROMPT = """다음은 주간 수익률이 함께 움직여 한 군집으로 묶인 상장 주식이다(국내·미국 섞임, 시가총액 순).
이 종목들에 사업상 공통 주제(같은 산업, 같은 공급망, 같은 테마)가 있는지 판단하라.
투자 의견이나 가격 전망은 쓰지 않는다.

{members}

JSON 한 개로만 답하라: {{"theme": true 또는 false, "summary": "공통 주제 한 줄(없으면 빈 문자열)", "confidence": "상" 또는 "중" 또는 "하"}}"""


def parse_reply(text: str) -> dict | None:
    """LLM 답을 검사한다. 형식이 틀리면 None이고 부르는 쪽이 그 군집을 건너뛰고 센다."""
    body = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip())
    try:
        d = json.loads(body)
    except json.JSONDecodeError:
        return None
    if not (isinstance(d, dict) and isinstance(d.get("theme"), bool) and isinstance(d.get("summary"), str)
            and d.get("confidence") in ("상", "중", "하")):
        return None
    return {"theme": d["theme"], "summary": d["summary"], "confidence": d["confidence"]}


def members_hash(keys: list[str]) -> str:
    return hashlib.sha1(",".join(sorted(keys)).encode()).hexdigest()[:12]


def _api_key() -> str | None:
    # 컨테이너에는 .env가 환경변수로 들어오지 않는다. 필요한 키 하나만 파일에서 읽고 출력하지 않는다
    if os.environ.get("ANTHROPIC_API_KEY"):
        return os.environ["ANTHROPIC_API_KEY"]
    env = ROOT / ".env"
    if env.exists():
        for line in env.read_text(encoding="utf-8").splitlines():
            if line.startswith("ANTHROPIC_API_KEY=") and line.split("=", 1)[1].strip():
                return line.split("=", 1)[1].strip().strip('"')
    return None


def _sic_desc() -> dict[str, str]:
    prof = pd.read_csv(ROOT / "data/raw/us/sec/company_profile.csv", dtype=str, keep_default_na=False)
    return {t: r.sic_desc for r in prof.itertuples() for t in r.tickers.split("|") if t}


def ask(client, prompt: str) -> tuple[str | None, str]:
    """(답 글자, 답한 모델). 정책상 거절되면 글자는 None이다."""
    # 거절되면 서버가 같은 요청을 다른 모델로 다시 돌린다(server-side fallback). 답한 모델은 response.model에 남는다
    r = client.beta.messages.create(model=MODEL, max_tokens=MAX_TOKENS, output_config={"effort": "low"},
                                    betas=["server-side-fallback-2026-07-01"], fallbacks="default",
                                    messages=[{"role": "user", "content": prompt}])
    if r.stop_reason == "refusal":
        return None, r.model
    return "".join(b.text for b in r.content if b.type == "text"), r.model


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--as-of", required=True, action="append", help="여러 번 줄 수 있다. 그 이하 마지막 시점을 쓴다")
    args = p.parse_args()
    key = _api_key()
    if not key:
        print("개발용 팀 키(.env ANTHROPIC_API_KEY)가 없다")
        return
    import anthropic

    client = anthropic.Anthropic(api_key=key)
    panel = dict(np.load(OUT / "joint_panel.npz"))
    point_days = panel["weeks"][panel["points"]]
    sic = _sic_desc()
    for as_of in args.as_of:
        p_idx = int(np.flatnonzero(point_days <= np.datetime64(as_of))[-1])
        day = str(point_days[p_idx])
        path = HERE / "labels" / f"llm_{day}.csv"
        done = pd.read_csv(path, dtype=str) if path.exists() else pd.DataFrame(columns=COLS)
        seen = set(done.members_hash)
        E, u = universe_at(panel, p_idx, "value")
        m = build_tree(E, u, {}, {}).members
        info = pd.DataFrame({"key": [f"{a}:{b}" for a, b in zip(u.market, u.symbol)], "name": u.name,
                             "sector": u.sector, "cap": u.cap_krw}).set_index("key")
        rows, bad = [], 0
        for cid, g in m[m.role.isin(["hub", "core"])].groupby("cluster_id"):
            keys = list(g.market + ":" + g.symbol)
            h = members_hash(keys)
            if h in seen:
                continue
            top = info.loc[keys].sort_values("cap", ascending=False).head(TOP)
            lines = [f"- {k.split(':')[0]} | {r.name} | {sic.get(k.split(':')[1], '') if k.startswith('us:') else r.sector or ''}"
                     for k, r in top.iterrows()]
            text, model = ask(client, PROMPT.format(members="\n".join(lines)))
            got = parse_reply(text) if text is not None else None
            if got is None:
                bad += 1
                continue
            rows.append({"cluster_id": cid, "members_hash": h, "n": len(keys), **got, "model": model})
        out = pd.concat([done, pd.DataFrame(rows, columns=COLS)], ignore_index=True)
        out.to_csv(path, index=False)
        print(f"llm_review as_of={day} asked={len(rows) + bad} written={len(rows)} skipped_bad={bad} total={len(out)}")


if __name__ == "__main__":
    main()
