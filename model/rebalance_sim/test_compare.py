from compare import verdict


def run(ret, mdd):
    return {"summary": {"return": ret, "max_drawdown": mdd, "volatility": 0.1}, "checks": []}


def book(rows):
    return {(p, 10_000_000, 2, "managed"): run(*v) for p, v in rows.items()}


BEFORE = book({"stable": (0.449, -0.123), "neutral": (0.546, -0.236), "aggressive": (0.500, -0.330)})


def test_verdict_passes_when_all_three_improve_within_two_points():
    after = book({"stable": (0.50, -0.143), "neutral": (0.60, -0.20), "aggressive": (0.51, -0.349)})
    assert verdict(BEFORE, after)[0] is True


def test_verdict_fails_on_deeper_drawdown():
    after = book({"stable": (0.50, -0.146), "neutral": (0.60, -0.20), "aggressive": (0.51, -0.33)})
    ok, rows = verdict(BEFORE, after)
    assert ok is False and [r["ok"] for r in rows] == [False, True, True]


def test_verdict_fails_when_return_is_not_higher():
    after = book({"stable": (0.50, -0.12), "neutral": (0.546, -0.20), "aggressive": (0.51, -0.33)})
    assert verdict(BEFORE, after)[0] is False
