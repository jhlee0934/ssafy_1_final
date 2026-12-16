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

// 적립식 시뮬레이션 요청(명세서 4.3 /simulations/dca). 1주 방식은 금액을 쓰지 않아 보내지 않는다
export function dcaQuery({ market, symbol, start, mode, amount, benchmark }) {
  const q = new URLSearchParams({ market, symbol, start, mode })
  if (mode === 'amount') q.set('amount', amount)
  q.set('benchmark', benchmark)
  return q.toString()
}

// 시작 월 목록. 마지막 종가가 있는 달은 한 번밖에 못 사서 빼고, 최근 달을 앞에 둔다
export function monthOptions(lastDate, first = '2016-01') {
  const [y, m] = lastDate.split('-').map(Number)
  const [fy, fm] = first.split('-').map(Number)
  const out = []
  for (let i = y * 12 + m - 2; i >= fy * 12 + fm - 1; i--) {
    out.push(`${Math.floor(i / 12)}-${String((i % 12) + 1).padStart(2, '0')}`)
  }
  return out
}

// 시뮬레이션 드롭다운 선택지. 서버에 있는 시드·주기만 고를 수 있게 목록에서 뽑는다
export function simChoices(sims) {
  const uniq = (k) => [...new Set((sims ?? []).map((s) => s[k]))].sort((a, b) => a - b)
  return { seeds: uniq('seed_krw'), months: uniq('check_months') }
}

export function pickSim(sims, seed, months) {
  return (sims ?? []).find((s) => s.seed_krw === seed && s.check_months === months) ?? null
}

// 종목 화면의 '매월 샀다면' 바로가기. 주소에 실어야 로그인 화면을 거쳐도(?next=) 종목이 남는다
export function dcaLink({ market, symbol }) {
  return { path: '/portfolio/performance', query: { tab: 'dca', market, symbol } }
}

export function dcaFromQuery(query) {
  const { tab, market, symbol } = query ?? {}
  if (tab !== 'dca' || typeof market !== 'string' || typeof symbol !== 'string' || !market || !symbol) return null
  return { market, symbol }
}
