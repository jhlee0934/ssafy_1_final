import test from 'node:test'
import assert from 'node:assert/strict'
import { branchValueText } from './copy.js'
import { BRANCHES, CYCLICAL_SECTORS, SECTORS, listParams, newsError, nextSort, sortOf, penaltyPoints, shortName, trendMonths } from './stocks.js'

test('newsError: 검색 서버가 꺼진 503과 나머지 실패', () => {
  assert.equal(newsError(503), '뉴스 검색 서버에 연결할 수 없습니다.')
  assert.equal(newsError(500), '뉴스를 불러오지 못했습니다.')
  assert.equal(newsError(0), '뉴스를 불러오지 못했습니다.')
})

test('nextSort: 같은 머리는 순서만 뒤집고 다른 머리는 높은 순부터, 기본값(거래대금)은 주소에서 뺀다', () => {
  // 거래대금·관심도는 높은 순만 있다(JMC-85)
  assert.deepEqual(nextSort({ sort: 'value', order: 'desc' }, 'value'), { sort: undefined, order: undefined })
  assert.deepEqual(nextSort({ sort: 'attention', order: 'desc' }, 'attention'), { sort: 'attention', order: undefined })
  assert.deepEqual(nextSort({ sort: 'score', order: 'asc' }, 'value'), { sort: undefined, order: undefined })
  assert.deepEqual(nextSort({ sort: 'value', order: 'asc' }, 'score'), { sort: 'score', order: undefined })
  assert.deepEqual(nextSort({ sort: 'score', order: 'desc' }, 'score'), { sort: 'score', order: 'asc' })
})

test('sortOf: 정렬이 없으면 거래대금, order만 있는 예전 주소는 위험 점수', () => {
  assert.equal(sortOf({}), 'value')
  assert.equal(sortOf({ order: 'asc' }), 'score')
  assert.equal(sortOf({ sort: 'value', order: 'asc' }), 'value')
})

test('shortName: 미국 종목명의 증권 종류 꼬리말을 뗀다', () => {
  assert.equal(shortName('Apple Inc. - Common Stock', 'us'), 'Apple Inc.')
  assert.equal(shortName('Alphabet Inc. - Class A Common Stock', 'us'), 'Alphabet Inc. (A)')
  assert.equal(shortName('Berkshire Hathaway Inc. New Common Stock', 'us'), 'Berkshire Hathaway Inc.')
  assert.equal(shortName('ASML Holding N.V. - New York Registry Shares', 'us'), 'ASML Holding N.V.')
  assert.equal(shortName('Taiwan Semiconductor Manufacturing Company Ltd.', 'us'), 'Taiwan Semiconductor Manufacturing Company Ltd.')
})

test('shortName: 국내 종목은 (주)·주식회사를 뗀다', () => {
  assert.equal(shortName('(주)케이씨텍', 'kr'), '케이씨텍')
  assert.equal(shortName('삼성전자(주)', 'kr'), '삼성전자')
  assert.equal(shortName('주식회사 탑엔지니어링', 'kr'), '탑엔지니어링')
  assert.equal(shortName('삼성전자우', 'kr'), '삼성전자우')
})

test('shortName: Series A/C도 Class처럼 남겨 같은 회사 두 종목을 가른다', () => {
  assert.equal(shortName('Liberty Media Corporation - Series A Liberty Formula One Common Stock', 'us'), 'Liberty Media Corporation (A)')
  assert.equal(shortName('Liberty Media Corporation - Series C Liberty Formula One Common Stock', 'us'), 'Liberty Media Corporation (C)')
})

test('branchValueText: 정지 문구는 가격 세 갈래에만, 자료 부족이면 쓰지 않는다', () => {
  const sus = { suspended: true, insufficient: false }
  assert.equal(branchValueText('s_vol', null, sus), '거래정지로 측정 불가')
  assert.equal(branchValueText('s_vol', null, { ...sus, compact: true }), '정지')
  assert.equal(branchValueText('s_financial', null, sus), '없음')
  assert.equal(branchValueText('s_vol', null, { suspended: true, insufficient: true }), '없음')
  assert.equal(branchValueText('s_vol', null, {}), '없음')
  assert.equal(branchValueText('s_vol', 41.7, sus), '41')
})

test('shortName: 줄일 수 없는 이름은 그대로 둔다', () => {
  assert.equal(shortName('Common Stock', 'us'), 'Common Stock')
  assert.equal(shortName('삼성전자 - 우선주', 'kr'), '삼성전자 - 우선주')
  assert.equal(shortName(null, 'us'), null)
})

test('listParams: 예전 정렬 주소(order만)는 위험 점수로 요청한다', () => {
  assert.equal(listParams({ order: 'asc' }).toString(), 'sort=score&order=asc')
  // 예전 거래대금·관심도 낮은 순 주소는 높은 순으로 요청한다
  assert.equal(listParams({ sort: 'value', order: 'asc' }).toString(), 'sort=value')
  assert.equal(listParams({ sort: 'attention', order: 'asc' }).toString(), 'sort=attention')
  assert.equal(listParams({ zone: 'bond', watch: '1' }).toString(), 'zone=bond&watch=1&sort=value')
})

test('listParams: 목록 쿼리만 남기고 빈 값은 빼며, 정렬이 없으면 거래대금으로 요청한다', () => {
  assert.equal(listParams({ market: 'us', sector: '', page: '2', x: '1' }).toString(), 'market=us&sort=value&page=2')
  assert.equal(listParams({}).toString(), 'sort=value')
  assert.equal(listParams({ market: 'kr', sort: 'score', order: 'asc', grade: '' }).toString(), 'market=kr&sort=score&order=asc')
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

// 종목 탭 통합(JMC-111)
import { clearedQuery, holdingRows, paneMode, scopeOf, scopeQuery, stockTo } from './stocks.js'

test('종목 탭 주소 상태: 상세·넓게·범위·빈 곳 누르기', () => {
  assert.equal(paneMode({ market: 'kr', symbol: '005930' }, { wide: '1' }), 'detail')
  assert.equal(paneMode({}, { wide: '1' }), 'wide')
  assert.equal(paneMode({}, {}), 'list')
  assert.equal(scopeOf({ mine: '1', watch: '1' }), 'mine')
  assert.equal(scopeOf({ watch: '1' }), 'fav')
  assert.equal(scopeOf({}), 'all')
  assert.deepEqual(scopeQuery({ watch: '1', page: '3', c: 'g-1' }, 'mine'), { c: 'g-1', mine: '1' })
  assert.deepEqual(scopeQuery({ mine: '1', sort: 'score' }, 'all'), { sort: 'score' })
  assert.deepEqual(clearedQuery({ c: 'g-1', page: '2', sort: 'score' }), { sort: 'score' })
  assert.deepEqual(stockTo({ market: 'us', symbol: 'BRK.B' }, { c: 'g-1' }), { path: '/stocks/us/BRK.B', query: { c: 'g-1' } })
})

test('holdingRows: 평가 결과의 종목 행만, 결과가 없으면 빈 목록', () => {
  assert.deepEqual(holdingRows(null), [])
  const result = { assets: [{ market: 'kr', symbol: '005930', name: '삼성전자', score: 38 }, { cash_currency: 'KRW', name: '원화 현금' }, { market: 'us', symbol: 'TLT', name: 'TLT' }] }
  assert.deepEqual(holdingRows(result), [
    { market: 'kr', symbol: '005930', name: '삼성전자', total: 38, held: true },
    { market: 'us', symbol: 'TLT', name: 'TLT', total: null, held: true },
  ])
  // 평가 결과가 없으면 편집 표의 종목 행을 점수 없이 준다(현금 행은 뺀다)
  assert.deepEqual(holdingRows(null, [{ key: 'kr:005930', market: 'kr', symbol: '005930', name: '삼성전자', quantity: '3' }, { key: 'cash:KRW', cash_currency: 'KRW', quantity: '1000' }]),
    [{ market: 'kr', symbol: '005930', name: '삼성전자', total: null, held: true }])
})
