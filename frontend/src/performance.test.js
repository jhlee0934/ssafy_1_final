import assert from 'node:assert/strict'
import test from 'node:test'
import { appliedDates, dcaFromQuery, dcaLink, dcaQuery, drawdownAreas, monthOptions, periodFrom, pickSim, profileSims, simChoices } from './performance.js'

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

test('dcaLink·dcaFromQuery: 종목 화면에서 적립식 탭으로 종목을 실어 보낸다', () => {
  const link = dcaLink({ market: 'us', symbol: 'BRK.B', name: '버크셔' })
  assert.deepEqual(link, { path: '/portfolio/performance', query: { tab: 'dca', market: 'us', symbol: 'BRK.B' } })
  assert.deepEqual(dcaFromQuery(link.query), { market: 'us', symbol: 'BRK.B' })
  // 탭이 다르거나 종목이 빠지면 미리 고르지 않는다
  assert.equal(dcaFromQuery({ market: 'kr', symbol: '005930' }), null)
  assert.equal(dcaFromQuery({ tab: 'dca', market: 'kr' }), null)
  assert.equal(dcaFromQuery({ tab: 'dca', market: ['kr', 'us'], symbol: '005930' }), null)
  assert.equal(dcaFromQuery({}), null)
})
