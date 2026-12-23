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

// 낙폭 차트의 조정 반영 점. 첫 스냅숏은 조정이 아니라 시작 보유라 뺀다(서버 요약도 같게 센다)
export function rebalanceDates(snapshots) {
  return (snapshots ?? []).slice(1).filter((s) => s.from_proposal).map((s) => s.date)
}

// 낙폭 차트 한 장면: 날짜(ms)마다의 두 낙폭, 보이는 구간 [from, to], 세로축 바닥(0%가 맨 위)
export function drawdownView(series, marks) {
  const rows = series.map((s) => ({ t: Date.parse(s.date), date: s.date, mine: s.drawdown, bench: s.benchmark_drawdown }))
  const low = Math.min(...rows.flatMap((r) => [r.mine, r.bench]))
  const step = low < -0.25 ? 0.1 : 0.05
  // 현금만 담아 낙폭이 없어도 축이 접히지 않게 한 칸은 둔다. 0.3 ÷ 0.1 같은 나눗셈 오차는 미리 덜어 낸다
  const steps = Math.max(1, Math.ceil(-low / step - 1e-9))
  return { rows, marks, from: rows[0].t, to: rows.at(-1).t, min: -Number((steps * step).toFixed(2)) }
}

const mix = (a, b, k) => a + (b - a) * k

// 기간을 바꿀 때 a에서 b로 가는 중간 장면(k는 0~1). 선을 갈아 끼우지 않고 보이는 구간을 좁히거나 넓혀 확대·축소로 보이게 한다.
// 낙폭은 고른 기간의 첫날부터 고점을 새로 세어 같은 날짜라도 값이 조금 다르므로, 겹치는 날은 두 값 사이를 잇는다
export function zoomView(a, b, k) {
  if (k >= 1) return b
  const old = new Map(a.rows.map((r) => [r.t, r]))
  const rows = b.rows.map((r) => {
    const o = old.get(r.t)
    old.delete(r.t)
    return o ? { ...r, mine: mix(o.mine, r.mine, k), bench: mix(o.bench, r.bench, k) } : r
  })
  const to = mix(a.to, b.to, k)
  // 폭은 비율로 줄인다. 같은 양씩 줄이면 5년 → 6개월에서 끝 무렵에만 갑자기 커져 보인다
  const span = (a.to - a.from) ** (1 - k) * (b.to - b.from) ** k
  return {
    rows: [...old.values(), ...rows].sort((x, y) => x.t - y.t),
    marks: [...new Set([...a.marks, ...b.marks])], from: to - span, to, min: mix(a.min, b.min, k),
  }
}

// 변동성 막대: 목표를 막대의 60% 자리에 두고 실현 변동성을 같은 자로 채운다. 목표의 1.67배부터는 가득 찬다
export const GAUGE_LIMIT = 60
export const gaugeFill = (volatility, target) => Math.min(100, (volatility / target) * GAUGE_LIMIT)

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

// 적립식이 성과 화면의 탭이던 때의 주소(?tab=dca&market=&symbol=)에서 종목을 읽는다. 라우터가 그 종목 상세로 보낸다
export function dcaFromQuery(query) {
  const { tab, market, symbol } = query ?? {}
  if (tab !== 'dca' || typeof market !== 'string' || typeof symbol !== 'string' || !market || !symbol) return null
  return { market, symbol }
}
