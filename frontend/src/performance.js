// 성과 화면(명세서 3.8·5.2)의 순수 계산. 화면 컴포넌트는 이 결과를 그리기만 한다

// 기간 버튼: 응답 as_of(마지막 종가일)에서 months개월 앞. null이면 전체(서버가 첫 적용일로 당긴다)
export function periodFrom(asOf, months) {
  if (!months || !asOf) return null
  const [y, m, d] = asOf.split('-').map(Number)
  const t = new Date(Date.UTC(y, m - 1 - months, 1))
  // 3월 31일의 1개월 앞이 3월 3일로 넘어가지 않게 그 달 마지막 날로 묶는다
  const last = new Date(Date.UTC(t.getUTCFullYear(), t.getUTCMonth() + 1, 0)).getUTCDate()
  t.setUTCDate(Math.min(d, last))
  return t.toISOString().slice(0, 10)
}

// 고점 대비 −5% 아래 구간(drawdowns)을 echarts markArea 데이터로 바꾼다
export function drawdownAreas(drawdowns) {
  return (drawdowns ?? []).map((w) => [{ xAxis: w.start }, { xAxis: w.end }])
}

// 시뮬레이션 목록에서 내 성향 9개만 시드 → 주기 순으로(서버 순서를 그대로 둔다)
export function profileSims(results, profile) {
  return (results ?? []).filter((s) => s.risk_profile === profile)
}

// 점검 기록 중 조정안을 반영한 날. 차트에 세로 표시로 쓴다
export function appliedDates(checks) {
  return (checks ?? []).filter((c) => c.applied).map((c) => c.date)
}

// 심리 지수(시장별)를 평가액 날짜에 맞춘다. 그날 값이 없으면 null(차트는 앞뒤를 이어 그린다)
export function alignSentiment(dates, sentiment, market) {
  const byDate = new Map((sentiment ?? []).map((s) => [s.date, s]))
  return dates.map((d) => byDate.get(d)?.[market] ?? null)
}
