import common


def _mk(tmp_path, *parts, done=True):
    # Spark는 쓰기를 마친 폴더에 _SUCCESS를 남긴다. done=False는 쓰다 죽은 폴더다
    d = tmp_path.joinpath(*parts)
    d.mkdir(parents=True)
    if done:
        (d / "_SUCCESS").touch()


def test_latest_partition_picks_max(spark, tmp_path):
    _mk(tmp_path, "vol_forecast", "as_of=2026-11-28")
    _mk(tmp_path, "vol_forecast", "as_of=2026-12-01")
    assert common.latest_partition(spark, (tmp_path / "vol_forecast").as_uri()) == "2026-12-01"


def test_latest_partition_missing_path_is_none(spark, tmp_path):
    assert common.latest_partition(spark, (tmp_path / "nope").as_uri()) is None


def test_latest_partition_requires_market(spark, tmp_path):
    # 두 시장의 최신 거래일은 흔히 하루씩 다르다
    _mk(tmp_path, "vol_forecast", "as_of=2026-12-01", "market=kr")
    _mk(tmp_path, "vol_forecast", "as_of=2026-11-28", "market=us")
    path = (tmp_path / "vol_forecast").as_uri()
    assert common.latest_partition(spark, path, require="market=us") == "2026-11-28"
    assert common.latest_partition(spark, path, require="market=kr") == "2026-12-01"


def test_latest_partition_skips_unfinished(spark, tmp_path):
    _mk(tmp_path, "vol_forecast", "as_of=2026-11-28", "market=kr")
    _mk(tmp_path, "vol_forecast", "as_of=2026-12-01", "market=kr", done=False)
    path = (tmp_path / "vol_forecast").as_uri()
    assert common.latest_partition(spark, path, require="market=kr") == "2026-11-28"


def test_gold_as_of(spark, tmp_path, monkeypatch):
    monkeypatch.setattr(common, "GOLD", tmp_path.as_uri())
    _mk(tmp_path, "vol_forecast", "as_of=2026-12-01", "market=kr")
    _mk(tmp_path, "vol_forecast", "as_of=2026-11-28", "market=us")
    _mk(tmp_path, "vol_forecast", "as_of=2026-11-27", "market=kr", done=False)
    f = common.gold_as_of
    assert f(spark, "vol_forecast", "us", None) == "2026-11-28"
    assert f(spark, "vol_forecast", "kr", "2026-12-01") == "2026-12-01"
    # 준 날짜에 그 시장 폴더가 없으면 다른 날짜로 바꾸지 않는다
    assert f(spark, "vol_forecast", "us", "2026-12-01") is None
    # 쓰다 죽은 폴더는 없는 것으로 본다
    assert f(spark, "vol_forecast", "kr", "2026-11-27") is None
    # gold가 아직 없으면 None(로더가 건너뛴다)
    assert f(spark, "risk_score", "kr", None) is None


def test_text_roundtrip_and_missing(spark, tmp_path):
    path = (tmp_path / "m" / "har" / "current.json").as_uri()
    assert common.read_text(spark, path) is None
    common.write_text(spark, path, '{"b": [1.0]}')
    common.write_text(spark, path, '{"b": [2.0]}')  # 덮어쓴다
    assert common.read_text(spark, path) == '{"b": [2.0]}'


def test_latest_partition_before_excludes_that_day(spark, tmp_path):
    # 직전 군집을 찾을 때: 오늘 다시 돌려도 오늘 것이 아니라 그 앞 것을 고른다
    for d in ("2026-11-07", "2026-12-05", "2026-12-12"):
        _mk(tmp_path, "cluster", f"as_of={d}", "market=kr")
    path = (tmp_path / "cluster").as_uri()
    assert common.latest_partition(spark, path, require="market=kr", before="2026-12-05") == "2026-11-07"
    assert common.latest_partition(spark, path, require="market=kr", before="2026-11-07") is None


def test_delete_path_removes_file_and_ignores_missing(spark, tmp_path):
    # 채택 기준을 못 넘으면 train이 current.json을 지운다. 처음 학습이라 파일이 없어도 실패하지 않는다
    from common import delete_path, read_text, write_text

    path = (tmp_path / "current.json").as_uri()
    write_text(spark, path, "{}")
    delete_path(spark, path)
    assert read_text(spark, path) is None
    delete_path(spark, path)
