import test, { mock } from 'node:test'
import assert from 'node:assert/strict'
import {
  CSV_TEMPLATE, HIGH, LOW, NEUTRAL, applyProposalRows, assetKey, clusterBars, debounce, evaluatePayload, latest, parseAmount, ratioColor,
  cellColors, contrast, sameHoldings, savePayload, toHolding, toRow, zoneOf,
} from './portfolio.js'

const SAMSUNG = { market: 'kr', symbol: '005930', name: '삼성전자', currency: 'KRW', is_etf: false, asset_class: 'equity' }
const row = (item, quantity, extra = {}) => ({ ...toRow({ ...item, quantity }), ...extra })

test('zoneOf: 명세서 3.7 입력 구역', () => {
  assert.equal(zoneOf(SAMSUNG), 'stock')
  assert.equal(zoneOf({ is_etf: true, asset_class: 'bond' }), 'bond')
  assert.equal(zoneOf({ is_etf: true, asset_class: 'equity' }), 'etf')
  assert.equal(zoneOf({ cash_currency: 'USD' }), 'cash')
})

test('assetKey와 toRow', () => {
  assert.equal(assetKey(SAMSUNG), 'kr:005930')
  assert.equal(assetKey({ cash_currency: 'KRW' }), 'cash:KRW')
  const r = toRow({ ...SAMSUNG, quantity: 10, avg_price: null, stop_price: 60000 })
  assert.deepEqual([r.key, r.zone, r.quantity, r.avg_price, r.stop_price], ['kr:005930', 'stock', 10, '', 60000])
  assert.equal(toRow(SAMSUNG).quantity, '')
})

test('parseAmount', () => {
  assert.equal(parseAmount('10'), 10)
  assert.equal(parseAmount('1,000'), 1000)
  assert.equal(parseAmount(2.5), 2.5)
  for (const v of ['', '0', '-1', '1e', 'abc', '1e16', Infinity, null, undefined]) assert.equal(parseAmount(v), null, String(v))
})

test('toHolding: 수량을 못 읽으면 null', () => {
  assert.deepEqual(toHolding(row(SAMSUNG, '10')), { market: 'kr', symbol: '005930', quantity: 10 })
  assert.deepEqual(toHolding(row({ cash_currency: 'KRW' }, '1,000')), { cash_currency: 'KRW', quantity: 1000 })
  assert.equal(toHolding(row(SAMSUNG, '')), null)
})

test('evaluatePayload: 수량이 빈 행은 빼고 keys가 holdings 자리와 맞는다', () => {
  const rows = [row(SAMSUNG, '1'), row({ ...SAMSUNG, symbol: '000660' }, ''), row({ cash_currency: 'KRW' }, '5')]
  const p = evaluatePayload(rows)
  assert.equal(p.holdings.length, 2)
  assert.deepEqual(p.keys, ['kr:005930', 'cash:KRW'])
  assert.deepEqual(evaluatePayload([]), { holdings: [], keys: [] })
})

test('savePayload: 빈 단가는 null, 현금에는 단가가 없고, 못 읽는 수량이 있으면 null', () => {
  const p = savePayload([row(SAMSUNG, '10'), row({ cash_currency: 'KRW' }, '5')])
  assert.deepEqual(p, [{ market: 'kr', symbol: '005930', quantity: 10, avg_price: null, stop_price: null },
    { cash_currency: 'KRW', quantity: 5 }])
  assert.deepEqual(savePayload([row(SAMSUNG, '1', { avg_price: '0' })])[0].avg_price, 0)
  assert.equal(savePayload([row(SAMSUNG, '1', { avg_price: '-3' })]), null)
  assert.equal(savePayload([row(SAMSUNG, '')]), null)
  assert.deepEqual(savePayload([]), [])
})

test('sameHoldings', () => {
  const a = [row(SAMSUNG, '10'), row({ cash_currency: 'KRW' }, 5)]
  assert.ok(sameHoldings(a, [a[1], { ...a[0], quantity: 10 }]))
  assert.ok(!sameHoldings(a, [a[0], { ...a[1], quantity: 6 }]))
  assert.ok(!sameHoldings(a, [a[0]]))
  assert.ok(!sameHoldings([row(SAMSUNG, '')], [row(SAMSUNG, '10')]))
})

test('latest: 마지막 토큰만 최신', () => {
  const l = latest()
  const a = l.next()
  const b = l.next()
  assert.equal(l.isLatest(a), false)
  assert.equal(l.isLatest(b), true)
})

test('debounce: 마지막 호출만 ms 뒤에 한 번', () => {
  mock.timers.enable({ apis: ['setTimeout'] })
  try {
    const calls = []
    const f = debounce((x) => calls.push(x), 400)
    f(1); f(2); f(3)
    mock.timers.tick(399)
    assert.deepEqual(calls, [])
    mock.timers.tick(1)
    assert.deepEqual(calls, [3])
    f(4); f.cancel()
    mock.timers.tick(400)
    assert.deepEqual(calls, [3])
  } finally {
    mock.timers.reset()
  }
})

test('ratioColor: 1.0 중립, 0.5~2.0에서 고정', () => {
  assert.equal(ratioColor(1), NEUTRAL)
  assert.equal(ratioColor(2), HIGH)
  assert.equal(ratioColor(9), HIGH)
  assert.equal(ratioColor(0.5), LOW)
  assert.equal(ratioColor(0.1), LOW)
  const mid = ratioColor(1.5)
  assert.match(mid, /^#[0-9a-f]{6}$/)
  assert.ok(![NEUTRAL, HIGH, LOW].includes(mid))
})

test('CSV 템플릿은 backend가 읽는 열로 시작한다', () => {
  assert.ok(CSV_TEMPLATE.startsWith('market,symbol,quantity,avg_price\n'))
})

test('cellColors: 0.5~2.0 어느 색에서도 글자 대비 4.5:1 이상(WCAG AA)', () => {
  assert.ok(Math.abs(contrast('#ffffff', '#000000') - 21) < 0.01)
  for (let r = 0.4; r <= 2.1; r += 0.05) {
    const { bg, fg } = cellColors(ratioColor(r))
    assert.ok(contrast(fg, bg) >= 4.5, `ratio ${r.toFixed(2)}: ${fg} on ${bg} = ${contrast(fg, bg).toFixed(2)}`)
  }
})

test('clusterBars: 위험 기여 내림차순, 이름 없는 대체 묶음은 groupName', () => {
  const result = { clusters: [
    { cluster_id: 'asset-cash', name: null, weight: 0.5, risk_share: 0 },
    { cluster_id: 'kr-7', name: '반도체', weight: 0.5, risk_share: 1 },
  ] }
  assert.deepEqual(clusterBars(result, 0.5), { names: ['반도체', '현금'], weight: [0.5, 0.5], risk: [1, 0], limit: 0.5 })
})

test('clusterBars: 시장만 다른 같은 업종 묶음은 국내·미국을 붙여 가른다', () => {
  const result = { clusters: [
    { cluster_id: 'kr-sector-반도체·전자', name: '반도체·전자', weight: 0.8, risk_share: 0.9 },
    { cluster_id: 'us-sector-반도체·전자', name: '반도체·전자', weight: 0.2, risk_share: 0.1 },
  ] }
  assert.deepEqual(clusterBars(result, 0.4).names, ['반도체·전자 (국내)', '반도체·전자 (미국)'])
})

test('applyProposalRows: 수량만 바꾸고 0주는 남기고 새 원화 현금은 끝에, 못 읽는 행은 그대로', () => {
  const rows = [row(SAMSUNG, '50', { avg_price: '70000' }), row({ ...SAMSUNG, symbol: '000660' }, '10'), row({ ...SAMSUNG, symbol: '035420' }, '')]
  const assets = [
    { market: 'kr', symbol: '005930', quantity_before: 50, quantity_after: 34 },
    { market: 'kr', symbol: '000660', quantity_before: 10, quantity_after: 0 },
    { cash_currency: 'KRW', quantity_before: 0, quantity_after: 1600000 },
  ]
  const out = applyProposalRows(rows, assets)
  assert.deepEqual(out.map((r) => [r.key, r.quantity]), [['kr:005930', '34'], ['kr:000660', '0'], ['kr:035420', ''], ['cash:KRW', '1600000']])
  assert.equal(rows[0].quantity, '50')
  assert.equal(out[0].avg_price, '70000')
  assert.equal(out[3].zone, 'cash')
})

test('applyProposalRows: 조정안이 붙인 카드·기준 채권 행도 끝에 더한다', () => {
  const rows = [toRow({ cash_currency: 'KRW', quantity: 1000000 })]
  const out = applyProposalRows(rows, [
    { cash_currency: 'KRW', quantity_before: 1000000, quantity_after: 150000 },
    { market: 'kr', symbol: 'C1', name: '종목C1', currency: 'KRW', is_etf: false, asset_class: 'equity', quantity_before: 0, quantity_after: 150 },
    { market: 'kr', symbol: '114260', name: 'KODEX 국고채3년', currency: 'KRW', is_etf: true, asset_class: 'bond', quantity_before: 0, quantity_after: 70 },
  ])
  assert.deepEqual(out.map((r) => [r.key, r.zone, r.quantity]), [['cash:KRW', 'cash', '150000'], ['kr:C1', 'stock', '150'], ['kr:114260', 'bond', '70']])
  assert.equal(out[2].name, 'KODEX 국고채3년')
})

test('applyProposalRows: 소수 수량과 기존 달러 현금', () => {
  const rows = [row({ ...SAMSUNG, market: 'us', symbol: 'NVDA' }, '2.5'), toRow({ cash_currency: 'USD', quantity: 1000 })]
  const out = applyProposalRows(rows, [
    { market: 'us', symbol: 'NVDA', quantity_before: 2.5, quantity_after: 1.539941 },
    { cash_currency: 'USD', quantity_before: 1000, quantity_after: 615.97 },
  ])
  assert.deepEqual(out.map((r) => r.quantity), ['1.539941', '615.97'])
})
