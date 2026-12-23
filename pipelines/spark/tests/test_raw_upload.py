import raw_upload


def test_local_path_finds_file_with_dollar(spark, tmp_path):
    # 미국 우선주 파일 이름(BAC$E.csv)에 '$'가 들어간다
    f = tmp_path / "BAC$E.csv"
    f.write_text("x", encoding="utf-8")
    p = raw_upload.local_path(spark._jvm, f)
    assert p.getFileSystem(spark._jsc.hadoopConfiguration()).exists(p)


def test_tick_targets_picks_that_days_file(tmp_path):
    (tmp_path / "kr").mkdir()
    f = tmp_path / "kr" / "20261222.jsonl.gz"
    f.write_bytes(b"x")
    (tmp_path / "kr" / "20261221.jsonl.gz").write_bytes(b"y")
    out = raw_upload.tick_targets("kr", "2026-12-22", tmp_path)
    assert out == {f"{raw_upload.TICK}/market=kr/dt=2026-12-22": [f]}


def test_tick_targets_empty_when_no_recording(tmp_path):
    # 휴장일이 아닌데 녹화가 꺼져 있던 날도 실패하지 않고 올릴 것이 없다
    assert raw_upload.tick_targets("kr", "2026-12-22", tmp_path) == {}
