#!/bin/sh
# 명세서 2.7: 개발자 대시보드 넷을 불러온다. 같은 id면 덮어써 몇 번 돌려도 같다
set -eu
res=$(curl -fsS -X POST "http://kibana:5601/api/saved_objects/_import?overwrite=true" \
  -H "kbn-xsrf: true" --form file=@/opt/kibana/dashboards.ndjson)
echo "$res"
# 객체 하나라도 실패하면 응답이 200이어도 success가 false다
echo "$res" | grep -q '"success":true'
