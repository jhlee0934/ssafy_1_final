"""단계별 건수·최신 시각을 표로 출력한다(명세서 2.7 단계별 대조). GET /api/pipeline/status와 같은 내용이다."""
from django.core.management.base import BaseCommand

from market.pipeline_status import status

STAGE_NAME = {"collect": "수집", "hdfs": "HDFS 적재", "service_db": "서비스 원본", "search_index": "검색 색인",
              "results": "추천 결과", "gaps": "빈 가공"}


def fmt(v) -> str:
    return "-" if v is None else f"{v:,}" if isinstance(v, int) else str(v)


class Command(BaseCommand):
    help = "파이프라인 단계별 건수와 최신 시각을 표로 출력한다"

    def handle(self, *args, **opts):
        r = status()
        self.stdout.write(f"기준 {r['generated_at']}")
        for st in r["stages"]:
            self.stdout.write(f"\n[{STAGE_NAME[st['stage']]}]")
            if st["error"]:
                self.stdout.write(f"  조회 실패: {st['error']}")
                continue
            for it in st["items"]:
                name = f"{it['name']} ({it['market']})" if it["market"] else it["name"]
                # 수집 단계의 태스크 행은 실행 수가 아니라 그 태스크가 남긴 rows다. 들여 써 DAG 행과 구분한다
                if it.get("kind") == "rows":
                    name = f"  └ {it['name'].split('/', 1)[1]} rows"
                extra = f"  실패(24h) {fmt(it['failed_24h'])}" if "failed_24h" in it else ""
                self.stdout.write(f"  {name:<34} {fmt(it['count']):>14}  {it['latest_at'] or '-'}{extra}")
