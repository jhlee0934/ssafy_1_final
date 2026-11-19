"""호스트 data/raw/{market}/ → HDFS /lake/raw/{market}/{source}/dt=YYYY-MM-DD/ (명세서 2.3).

    spark-submit /opt/project/pipelines/spark/raw_upload.py --market kr --dt 2026-11-19
    spark-submit … --market kr --dt 2026-11-20 --changed-since 2026-11-20T00:00:00

Airflow 컨테이너에서 돌린다. 같은 dt에 다시 올리면 덮어쓴다.
"""
import argparse
from datetime import datetime
from pathlib import Path

from pyspark.sql import SparkSession

from common import RAW

DATA = Path(__file__).resolve().parents[2] / "data" / "raw"
SKIP_SUFFIXES = {".zip", ".log"}


def local_path(jvm, f: Path):
    # as_uri()는 '$'를 %24로 바꾼다. Hadoop Path(String)은 이를 풀지 않아 BAC$E.csv를 못 찾으므로 URI로 넘긴다
    return jvm.org.apache.hadoop.fs.Path(jvm.java.net.URI(f.as_uri()))


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--market", required=True, choices=["kr", "us"])
    p.add_argument("--dt", required=True, help="YYYY-MM-DD")
    p.add_argument("--changed-since", help="수정 시각이 이 ISO 시각 뒤인 파일만 올린다")
    args = p.parse_args()
    datetime.strptime(args.dt, "%Y-%m-%d")
    since = datetime.fromisoformat(args.changed_since).timestamp() if args.changed_since else None

    # 폴더별로 묶는다: 파일마다 JVM을 부르면 수천 번 왕복한다
    by_dir: dict[Path, list[Path]] = {}
    for f in sorted((DATA / args.market).rglob("*")):
        if not f.is_file() or f.suffix in SKIP_SUFFIXES:
            continue
        if since is not None and f.stat().st_mtime <= since:
            continue
        by_dir.setdefault(f.parent, []).append(f)

    # Airflow 이미지에 hdfs 명령이 없고 Spark 워커는 호스트 data/를 보지 못한다.
    # 그래서 이 컨테이너의 local 세션 JVM에서 Hadoop FileSystem을 직접 부른다.
    spark = SparkSession.builder.master("local[1]").appName("raw_upload").getOrCreate()
    jvm, gw = spark._jvm, spark.sparkContext._gateway
    HPath = jvm.org.apache.hadoop.fs.Path
    fs = HPath(RAW).getFileSystem(spark._jsc.hadoopConfiguration())

    n = 0
    for d, files in by_dir.items():
        rel = d.relative_to(DATA / args.market).parts
        if not rel:
            # {source} 폴더 밖에 놓인 파일은 레이크 경로를 정할 수 없다
            print(f"건너뜀(source 폴더 밖): {[f.name for f in files]}")
            continue
        dst = HPath("/".join([RAW, args.market, rel[0], f"dt={args.dt}", *rel[1:]]))
        fs.mkdirs(dst)
        srcs = gw.new_array(HPath, len(files))
        for i, f in enumerate(files):
            srcs[i] = local_path(jvm, f)
        fs.copyFromLocalFile(False, True, srcs, dst)
        n += len(files)
        print(f"{dst}: {len(files)}개")
    print(f"uploaded={n}")
    spark.stop()


if __name__ == "__main__":
    main()
