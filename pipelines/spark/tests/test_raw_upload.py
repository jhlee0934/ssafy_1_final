import raw_upload


def test_local_path_finds_file_with_dollar(spark, tmp_path):
    # 미국 우선주 파일 이름(BAC$E.csv)에 '$'가 들어간다
    f = tmp_path / "BAC$E.csv"
    f.write_text("x", encoding="utf-8")
    p = raw_upload.local_path(spark._jvm, f)
    assert p.getFileSystem(spark._jsc.hadoopConfiguration()).exists(p)
