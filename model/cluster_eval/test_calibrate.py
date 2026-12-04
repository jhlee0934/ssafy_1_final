import numpy as np
import pandas as pd

import calibrate
import llm_review
from cluster_tree import Tree


def tree(core: list[str], weak: list[str] = ()):
    rows = [(k.split(":")[0], k.split(":")[1], "g-1", "core") for k in core]
    rows += [(k.split(":")[0], k.split(":")[1], "g-1", "weak") for k in weak]
    return Tree(members=pd.DataFrame(rows, columns=["market", "symbol", "cluster_id", "role"]), nodes=None, stats={})


def labels(rows):
    return pd.DataFrame(rows, columns=["cluster", "symbol", "market", "label"])


def test_survival_majority_rule():
    # 설계 5.7: 판정 군집 구성 종목의 50% 이상이 통과 군집의 핵심 소속이면 살아남는다. 약한 소속은 세지 않는다
    lab = labels([("1", s, "kr", "의미") for s in "ABCD"] + [("2", s, "us", "잡음") for s in "WXYZ"])
    got = calibrate.survival(tree(["kr:A", "kr:B", "us:W"], weak=["us:X"]), lab).set_index("cluster")
    assert got.loc["1"].tolist() == ["의미", 4, True] and got.loc["2"].tolist() == ["잡음", 4, False]


def test_score():
    surv = pd.DataFrame({"label": ["잡음", "잡음", "의미", "부분"], "n": 4, "survived": [True, False, True, False]})
    assert calibrate.score(surv) == {"noise_pass": 0.5, "meaning_keep": 1.0, "partial_keep": 0.0}


def test_pick_prefers_targets_then_fewest_changes():
    rows = pd.DataFrame([
        {"l_ind": 3.0, "c_ind": 0.15, "c_theme": 0.2, "n_big": 2, "top_big": 200, "noise_pass": 0.1, "meaning_keep": 0.95},
        {"l_ind": 4.0, "c_ind": 0.15, "c_theme": 0.2, "n_big": 2, "top_big": 200, "noise_pass": 0.03, "meaning_keep": 0.9},
        {"l_ind": 4.0, "c_ind": 0.2, "c_theme": 0.2, "n_big": 2, "top_big": 200, "noise_pass": 0.0, "meaning_keep": 0.9},
    ])
    best, missed = calibrate.pick(rows)
    assert best["c_ind"] == 0.2 and missed == []  # 보존율이 같으면 잡음 통과가 적은 쪽
    best, missed = calibrate.pick(rows.iloc[:1])
    assert best["l_ind"] == 3.0 and missed == ["noise_pass"]


def test_parse_llm_reply_rejects_bad_json():
    assert llm_review.parse_reply('{"theme": true, "summary": "메모리 반도체", "confidence": "상"}') == {
        "theme": True, "summary": "메모리 반도체", "confidence": "상"}
    assert llm_review.parse_reply('```json\n{"theme": false, "summary": "", "confidence": "중"}\n```')["theme"] is False
    for bad in ["공통 주제 없음", '{"theme": "yes", "summary": "x", "confidence": "상"}',
                '{"theme": true, "summary": "x", "confidence": "높음"}', '{"theme": true}']:
        assert llm_review.parse_reply(bad) is None


def test_members_hash_ignores_order():
    assert llm_review.members_hash(["kr:A", "us:B"]) == llm_review.members_hash(["us:B", "kr:A"])
