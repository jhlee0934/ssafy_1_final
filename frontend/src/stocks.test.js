import test from 'node:test'
import assert from 'node:assert/strict'
import { BRANCHES, CYCLICAL_SECTORS, SECTORS, listParams, penaltyPoints, trendMonths } from './stocks.js'

test('listParams: 목록 쿼리만 남기고 빈 값은 뺀다', () => {
  assert.equal(listParams({ market: 'us', sector: '', page: '2', x: '1' }).toString(), 'market=us&page=2')
  assert.equal(listParams({}).toString(), '')
})

test('penaltyPoints: 총점과 값이 있는 갈래 평균의 차이', () => {
  assert.ok(Math.abs(penaltyPoints({ total: 57.4, s_vol: 50, s_drawdown: 50, s_liquidity: 50, s_financial: 50 }) - 7.4) < 1e-9)
  assert.equal(penaltyPoints({ total: 50, s_vol: 50, s_drawdown: null, s_liquidity: 50, s_financial: null }), null)
  assert.equal(penaltyPoints({ total: 50, s_vol: null, s_drawdown: null, s_liquidity: null, s_financial: null }), null)
  assert.equal(penaltyPoints(null), null)
})

test('trendMonths: 21거래일 미만은 거래일, 이상은 개월', () => {
  assert.deepEqual(trendMonths(5), { n: 5, unit: '거래일' })
  assert.deepEqual(trendMonths(150), { n: 7, unit: '개월' })
  assert.deepEqual(trendMonths(21), { n: 1, unit: '개월' })
})

test('업종·갈래 목록', () => {
  assert.equal(SECTORS.length, 15)
  for (const s of CYCLICAL_SECTORS) assert.ok(SECTORS.includes(s), s)
  assert.deepEqual(BRANCHES.map((b) => b.key), ['s_vol', 's_drawdown', 's_liquidity', 's_financial'])
})

test('lastCloseDate: 기준일 이후 일봉은 현재가 날짜로 쓰지 않는다', async () => {
  const { lastCloseDate } = await import('./stocks.js')
  const prices = [{ date: '2026-11-30', close: 1 }, { date: '2026-12-01', close: 2 }, { date: '2026-12-02', close: 3 }, { date: '2026-12-03', close: null }]
  assert.equal(lastCloseDate(prices, '2026-12-01'), '2026-12-01')
  assert.equal(lastCloseDate(prices, '2026-12-05'), '2026-12-02')
  assert.equal(lastCloseDate('error', '2026-12-01'), null)
})

test('listError: 없는 쪽·잘못된 쪽 번호는 첫 쪽으로, 나머지는 문구', async () => {
  const { listError } = await import('./stocks.js')
  assert.deepEqual(listError(404, { page: '999' }), { firstPage: true })
  assert.deepEqual(listError(404, { page: 'abc' }), { firstPage: true })
  assert.equal(listError(400, { grade: '9' }).message, '목록 조건이 올바르지 않습니다.')
  assert.equal(listError(503, {}).message, '위험 점수 배치 결과가 아직 없습니다.')
})
