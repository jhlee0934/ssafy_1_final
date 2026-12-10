import assert from 'node:assert/strict'
import test from 'node:test'
import { appliedDates, drawdownAreas, periodFrom, profileSims } from './performance.js'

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
