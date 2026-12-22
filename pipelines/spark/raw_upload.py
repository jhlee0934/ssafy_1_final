"""호스트 data/raw/{market}/ → HDFS /lake/raw/{market}/{source}/dt=YYYY-MM-DD/ (명세서 2.3).

    spark-submit /opt/project/pipelines/spark/raw_upload.py --market kr --dt 2026-11-19
    spark-submit … --market kr --dt 2026-11-20 --changed-since 2026-11-20T00:00:00
    spark-submit … --ref --dt 2026-11-19      # 분류표·매핑표·캘린더 → /lake/raw/ref/dt=…/
    spark-submit … --market kr --tick --dt 2026-12-22   # data/tick/kr/20261222.jsonl.gz → /lake/tick/market=kr/dt=…/

Airflow 컨테이너에서 돌린다. 같은 dt에 다시 올리면 덮어쓴다.
"""
import argparse
from datetime import datetime
from pathlib import Path

from pyspark.sql import SparkSession

from common import RAW, TICK

DATA = Path(__file__).resolve().parents[2] / "data" / "raw"
TICK_DATA = Path(__file__).resolve().parents[2] / "data" / "tick"
COLLECT = Path(__file__).resolve().parents[1] / "collect"
# .tmp: kis_prices.py가 쓰다 멈추면 남는 반쯤 쓴 종목 파일. 올리면 silver가 종목코드 빈 행으로 읽는다
# .part: us_sec.py가 벌크 zip을 받다 끊기면 남는 조각(최대 1.5GB). daily_us가 매일 받으므로 남을 수 있다
SKIP_SUFFIXES = {".zip", ".log", ".tmp", ".part"}
# kis_flow: 국내 수급(JMC-56)은 아직 silver가 읽지 않는데 update가 매일 5천여 파일(약 520MB)을 다시 써서 dt마다 통째로 쌓인다.
# silver에서 쓰게 되면 뺀다
# etf_holdings: ETF 구성종목 월말 스냅샷도 아직 읽는 Spark 잡이 없다. 쓰게 되면 뺀다
SKIP_SOURCES = {"kis_flow", "etf_holdings"}


def local_path(jvm, f: Path):
    # as_uri()는 '$'를 %24로 바꾼다. Hadoop Path(String)은 이를 풀지 않아 BAC$E.csv를 못 찾으므로 URI로 넘긴다
    return jvm.org.apache.hadoop.fs.Path(jvm.java.net.URI(f.as_uri()))


def tick_targets(market: str, dt: str, root: Path = TICK_DATA) -> dict[str, list[Path]]:
    """그날 녹화 파일 하나(명세서 2.3 tick). 장이 없었거나 녹화가 꺼져 파일이 없으면 올릴 것이 없다."""
    f = root / market / f"{dt.replace('-', '')}.jsonl.gz"
    return {f"{TICK}/market={market}/dt={dt}": [f]} if f.is_file() else {}


def main() -> None:
    p = argparse.ArgumentParser()
    src = p.add_mutually_exclusive_group(required=True)
    src.add_argument("--market", choices=["kr", "us"])
    src.add_argument("--ref", action="store_true", help="pipelines/collect/*.csv(분류표·매핑표·캘린더)를 {RAW}/ref/dt=…/ 로 올린다")
    p.add_argument("--dt", required=True, help="YYYY-MM-DD")
    p.add_argument("--tick", action="store_true", help="--market과 함께: 그날 틱 녹화를 {TICK}/market=…/dt=…/ 로 올린다")
    p.add_argument("--changed-since", help="수정 시각이 이 ISO 시각 뒤인 파일만 올린다(--market에만 쓴다)")
    args = p.parse_args()
    datetime.strptime(args.dt, "%Y-%m-%d")
    since = datetime.fromisoformat(args.changed_since).timestamp() if args.changed_since else None

    # 올릴 곳(HDFS 폴더)별로 묶는다: 파일마다 JVM을 부르면 수천 번 왕복한다
    targets: dict[str, list[Path]] = {}
    if args.tick:
        if not args.market:
            p.error("--tick은 --market과 함께 쓴다")
        targets = tick_targets(args.market, args.dt)
    elif args.ref:
        # 몇 KB라 매번 전부 올린다. dt별로 남아 silver가 그날의 분류표를 읽는다
        targets[f"{RAW}/ref/dt={args.dt}"] = sorted(COLLECT.glob("*.csv"))
    else:
        for f in sorted((DATA / args.market).rglob("*")):
            if not f.is_file() or f.suffix in SKIP_SUFFIXES:
                continue
            if since is not None and f.stat().st_mtime <= since:
                continue
            rel = f.parent.relative_to(DATA / args.market).parts
            if not rel:
                # {source} 폴더 밖에 놓인 파일은 레이크 경로를 정할 수 없다
                print(f"건너뜀(source 폴더 밖): {f.name}")
                continue
            if rel[0] in SKIP_SOURCES:
                continue
            targets.setdefault("/".join([RAW, args.market, rel[0], f"dt={args.dt}", *rel[1:]]), []).append(f)

    # Airflow 이미지에 hdfs 명령이 없고 Spark 워커는 호스트 data/를 보지 못한다.
    # 그래서 이 컨테이너의 local 세션 JVM에서 Hadoop FileSystem을 직접 부른다.
    spark = SparkSession.builder.master("local[1]").appName("raw_upload").getOrCreate()
    jvm, gw = spark._jvm, spark.sparkContext._gateway
    HPath = jvm.org.apache.hadoop.fs.Path
    fs = HPath(RAW).getFileSystem(spark._jsc.hadoopConfiguration())

    n = 0
    for d, files in targets.items():
        dst = HPath(d)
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
