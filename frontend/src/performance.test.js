import assert from 'node:assert/strict'
import test from 'node:test'
import { appliedDates, dcaFromQuery, dcaQuery, drawdownAreas, drawdownView, gaugeFill, monthOptions, periodFrom, pickSim, profileSims, rebalanceDates, simChoices, zoomView } from './performance.js'

test('periodFrom: 개월 수만큼 앞, 달 끝은 그 달 마지막 날로 묶는다', () => {
  assert.equal(periodFrom('2026-12-04', 6), '2026-06-04')
  assert.equal(periodFrom('2026-12-04', 12), '2025-12-04')
  assert.equal(periodFrom('2026-03-31', 1), '2026-02-28')
  assert.equal(periodFrom('2026-12-04', null), null)
  assert.equal(periodFrom(null, 6), null)
})

test('drawdownAreas: 구간을 markArea 쌍으로', () => {
  assert.deepEqual(drawdownAreas([{ start: '2026-04-07', end: '2026-04-21', depth: -0.08 }]), [[{ xAxis: '2026-04-07' }, { xAxis: '2026-04-21' }]])
  assert.deepEqual(drawdownAreas(null), [])
})

test('profileSims·appliedDates', () => {
  const rows = [{ id: 1, risk_profile: 'stable' }, { id: 2, risk_profile: 'neutral' }]
  assert.deepEqual(profileSims(rows, 'neutral').map((r) => r.id), [2])
  assert.deepEqual(appliedDates([{ date: 'a', applied: true }, { date: 'b', applied: false }]), ['a'])
})

test('alignSentiment: 평가액 날짜에 맞추고 빈 날은 null', async () => {
  const { alignSentiment } = await import('./performance.js')
  const s = [{ date: '2020-01-02', kr: 73.8, us: null }, { date: '2020-01-06', kr: 70, us: 68 }]
  assert.deepEqual(alignSentiment(['2020-01-02', '2020-01-03', '2020-01-06'], s, 'kr'), [73.8, null, 70])
  assert.deepEqual(alignSentiment(['2020-01-02'], s, 'us'), [null])
  assert.deepEqual(alignSentiment(['a'], null, 'kr'), [null])
})

test('dcaQuery: 1주 방식은 금액을 빼고 보낸다', () => {
  const base = { market: 'kr', symbol: '005930', start: '2020-01', benchmark: 'kodex200' }
  assert.equal(dcaQuery({ ...base, mode: 'share', amount: 300000 }), 'market=kr&symbol=005930&start=2020-01&mode=share&benchmark=kodex200')
  assert.match(dcaQuery({ ...base, mode: 'amount', amount: 300000 }), /&amount=300000/)
})

test('monthOptions: 최근 달이 앞이고 마지막 종가 달은 빠진다', () => {
  const m = monthOptions('2026-12-15', '2026-09')
  assert.deepEqual(m, ['2026-11', '2026-10', '2026-09'])
})

const SIMS = [
  { id: 1, seed_krw: 3000000, check_months: 2 }, { id: 2, seed_krw: 3000000, check_months: 6 },
  { id: 3, seed_krw: 10000000, check_months: 2 }, { id: 4, seed_krw: 10000000, check_months: 6 },
]
test('simChoices·pickSim', () => {
  assert.deepEqual(simChoices(SIMS), { seeds: [3000000, 10000000], months: [2, 6] })
  assert.equal(pickSim(SIMS, 10000000, 6).id, 4)
  assert.equal(pickSim(SIMS, 50000000, 6), null)
})

test('dcaFromQuery: 옛 적립식 주소에서 종목을 읽는다', () => {
  assert.deepEqual(dcaFromQuery({ tab: 'dca', market: 'us', symbol: 'BRK.B' }), { market: 'us', symbol: 'BRK.B' })
  assert.equal(dcaFromQuery({ market: 'kr', symbol: '005930' }), null)
  assert.equal(dcaFromQuery({ tab: 'dca', market: 'kr' }), null)
  assert.equal(dcaFromQuery({ tab: 'dca', market: ['kr', 'us'], symbol: '005930' }), null)
  assert.equal(dcaFromQuery({}), null)
})

test('rebalanceDates: 첫 스냅숏과 직접 저장은 조정 점이 아니다', () => {
  const s = (date, from_proposal) => ({ date, from_proposal })
  assert.deepEqual(rebalanceDates([s('a', true), s('b', false), s('c', true)]), ['c'])
  assert.deepEqual(rebalanceDates(null), [])
})

const dd = (rows) => rows.map(([date, drawdown, benchmark_drawdown]) => ({ date, drawdown, benchmark_drawdown }))
test('drawdownView: 세로축은 가장 깊은 값까지 내리고, 낙폭이 없어도 접히지 않는다', () => {
  const min = (a, b) => drawdownView(dd([['2026-01-01', 0, 0], ['2026-01-02', a, b]]), []).min
  assert.deepEqual([min(-0.1993, -0.5053), min(-0.02, -0.15), min(-0.3, 0), min(0, 0)], [-0.6, -0.15, -0.3, -0.05])
})

test('zoomView: 구간이 끊기지 않고 좁아지며, 겹치는 날은 두 값 사이를 잇는다', () => {
  const all = drawdownView(dd([['2026-01-01', 0, 0], ['2026-01-05', -0.1, -0.4], ['2026-01-09', -0.2, -0.5]]), ['2026-01-05'])
  const near = drawdownView(dd([['2026-01-05', 0, 0], ['2026-01-09', -0.1, -0.2]]), [])
  const start = zoomView(all, near, 0)
  assert.deepEqual([start.from, start.to, start.min, start.rows], [all.from, all.to, all.min, all.rows])
  const half = zoomView(all, near, 0.5)
  // 고른 기간 밖의 날도 확대가 끝날 때까지 남아 있어야 선이 이어진다
  assert.equal(half.rows.length, 3)
  assert.ok(half.from > all.from && half.from < near.from && half.to === all.to)
  assert.equal(half.rows[1].mine, -0.05)
  assert.deepEqual(half.marks, ['2026-01-05'])
  assert.equal(zoomView(all, near, 1), near)
  // 축소: 넓은 기간의 앞쪽 날이 처음부터 들어 있다
  const out = zoomView(near, all, 0.01)
  assert.equal(out.rows.length, 3)
  assert.ok(Math.abs(out.from - near.from) < 86400000)
})

test('gaugeFill: 목표와 같으면 기준선 자리, 크게 넘으면 가득', () => {
  assert.equal(gaugeFill(0.2, 0.2), 60)
  assert.equal(gaugeFill(0.1, 0.2), 30)
  assert.equal(gaugeFill(0.9, 0.2), 100)
})
