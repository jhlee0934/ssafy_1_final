import test, { mock } from 'node:test'
import assert from 'node:assert/strict'
import { lightEntry } from './glass.js'
import {
  SLOT_KEY, assetGroup, assetSlice, cellHasMark, changeRows, markCount, proposalView, editProposal, proposalMax, withoutZeroRows, editedKeys, nestedSquarify, squarify,
  CSV_TEMPLATE, portfolioCsv, cashDrag, cashStep, dragQuantity, nearGrip, resizePreview, resizeQuantity, applyProposalRows, assetKey, clusterBars, debounce, evaluatePayload, latest, mapHeight, parseAmount, popPlace, blendProposalRows, rowMoves,
  receipt, rowChanges, sameHoldings, savePayload, toHolding, toRow, withoutExcluded, zoneOf,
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

test('CSV 템플릿은 backend가 읽는 열로 시작한다', () => {
  assert.ok(CSV_TEMPLATE.startsWith('market,symbol,quantity,avg_price\n'))
})

test('clusterBars: 위험 기여 내림차순, 이름 없는 대체 묶음은 groupName', () => {
  const result = { clusters: [
    { cluster_id: 'asset-cash', name: null, weight: 0.5, risk_share: 0 },
    { cluster_id: 'kr-7', name: '반도체', weight: 0.5, risk_share: 1 },
  ] }
  assert.deepEqual(clusterBars(result, 0.5), { ids: ['kr-7', 'asset-cash'], names: ['반도체', '현금'], weight: [0.5, 0.5], risk: [1, 0], exempt: [false, false], limit: 0.5 })
  // 명세서 3.6: 시장 전체 지수 ETF 묶음은 한도를 보지 않는다
  const index = { clusters: [{ cluster_id: 'asset-index', name: null, weight: 1, risk_share: 1 }] }
  assert.deepEqual(clusterBars(index, 0.5).exempt, [true])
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

test('receipt: 덜기와 채우기 합이 같고 카드·늘리기·현금으로 두기를 나눈다', () => {
  const p = { cards: [{ market: 'us', symbol: 'ED' }], assets: [
    { market: 'kr', symbol: '005930', name: '삼성전자', quantity_before: 40, quantity_after: 34, diff_krw: -2340000 },
    { market: 'kr', symbol: '114260', name: 'KODEX 국고채3년', quantity_before: 0, quantity_after: 10, diff_krw: 1340000 },
    { market: 'us', symbol: 'ED', name: 'Consolidated Edison', quantity_before: 0, quantity_after: 3, diff_krw: 440000 },
    { cash_currency: 'KRW', quantity_before: 0, quantity_after: 560000, diff_krw: 560000 }] }
  const r = receipt(p)
  assert.deepEqual(r.take.map((x) => x.key), ['kr:005930'])
  assert.deepEqual(r.cards.map((x) => x.key), ['us:ED'])
  assert.deepEqual(r.grow.map((x) => x.key), ['kr:114260'])
  assert.equal(r.keepCash, 560000)
  assert.equal(r.takeTotal, 2340000)
  assert.equal(r.fillTotal, 2340000)
})

test('receipt: 채울 때 쓴 원화 현금은 덜기의 원화 현금에서 행', () => {
  const r = receipt({ cards: [], assets: [{ cash_currency: 'KRW', quantity_before: 1e6, quantity_after: 0, diff_krw: -1e6 },
    { market: 'kr', symbol: '114260', name: 'x', quantity_before: 0, quantity_after: 7, diff_krw: 1e6 }] })
  assert.equal(r.take[0].label, '원화 현금에서')
  assert.equal(r.keepCash, 0)
  assert.equal(r.takeTotal, r.fillTotal)
})

test('withoutExcluded: 뺀 종목 평가액을 원화 현금에 더하고, 행이 없으면 만든다', () => {
  const h = [{ market: 'kr', symbol: 'A', quantity: 3 }, { market: 'kr', symbol: 'B', quantity: 1 }]
  const assets = [{ market: 'kr', symbol: 'A', value_krw: 300000 }]
  assert.deepEqual(withoutExcluded(h, ['kr:A'], assets), [{ market: 'kr', symbol: 'B', quantity: 1 }, { cash_currency: 'KRW', quantity: 300000 }])
  assert.equal(withoutExcluded([...h, { cash_currency: 'KRW', quantity: 5 }], ['kr:A'], assets).at(-1).quantity, 300005)
  assert.equal(withoutExcluded(h, [], assets), h)
})

test('receipt: 뺀 위험 종목은 덜기에 0주 행으로 들어가고 그 돈은 원화 현금 차이에 더해 두 합계가 같다', () => {
  // 서버는 뺀 종목을 원화 현금 70만 원으로 바꾼 표로 계산했다. 그 현금 중 50만 원을 채권에 썼다
  const p = { cards: [], assets: [
    { cash_currency: 'KRW', quantity_before: 700000, quantity_after: 200000, diff_krw: -500000 },
    { market: 'kr', symbol: '114260', name: '채권', quantity_before: 0, quantity_after: 8, diff_krw: 500000 }] }
  const r = receipt(p, [{ key: 'kr:A', label: 'A', before: 100, krw: 700000 }])
  assert.deepEqual(r.take.map((x) => [x.key, x.after, x.krw]), [['kr:A', 0, 700000]])
  assert.equal(r.keepCash, 200000)
  assert.equal(r.takeTotal, 700000)
  assert.equal(r.fillTotal, 700000)
})

test('receipt: 서버 행별 반올림으로 차이 합이 0이 아니어도 두 합계가 같다', () => {
  const r = receipt({ cards: [], assets: [
    { market: 'kr', symbol: 'A', name: 'A', quantity_before: 3, quantity_after: 2, diff_krw: -1001 },
    { market: 'kr', symbol: 'B', name: 'B', quantity_before: 0, quantity_after: 1, diff_krw: 500 },
    { cash_currency: 'KRW', quantity_before: 0, quantity_after: 502, diff_krw: 502 }] })
  assert.equal(r.keepCash, 501)
  assert.equal(r.takeTotal, r.fillTotal)
})

test('squarify: 칸 넓이는 값에 비례하고 전체 면을 겹침 없이 채운다', () => {
  const cells = squarify([{ key: 'a', value: 6 }, { key: 'b', value: 6 }, { key: 'c', value: 4 }, { key: 'd', value: 3 },
    { key: 'e', value: 2 }, { key: 'f', value: 2 }, { key: 'g', value: 1 }], 600, 400)
  const area = Object.fromEntries(cells.map((c) => [c.key, c.w * c.h]))
  assert.ok(Math.abs(area.a - 600 * 400 * (6 / 24)) < 1e-6)
  assert.ok(Math.abs(cells.reduce((t, c) => t + c.w * c.h, 0) - 600 * 400) < 1e-6)
  for (const c of cells) assert.ok(c.x >= -1e-9 && c.y >= -1e-9 && c.x + c.w <= 600 + 1e-9 && c.y + c.h <= 400 + 1e-9)
  for (const p of cells) for (const q of cells) {
    if (p === q) continue
    const overlap = Math.min(p.x + p.w, q.x + q.w) - Math.max(p.x, q.x) > 1e-6 && Math.min(p.y + p.h, q.y + q.h) - Math.max(p.y, q.y) > 1e-6
    assert.ok(!overlap, `${p.key}·${q.key} 겹침`)
  }
})

test('squarify: 0 이하 값은 빼고, 모두 0이면 빈 목록', () => {
  assert.deepEqual(squarify([{ key: 'a', value: 1 }, { key: 'b', value: -0.01 }], 100, 50).map((c) => c.key), ['a'])
  assert.deepEqual(squarify([{ key: 'a', value: 0 }], 100, 50), [])
})

const KCTECH = { market: 'kr', symbol: '281820', name: '(주)케이씨텍', quantity: 17, value_krw: 1688100, weight: 0.385, risk_share: 0.842 }
const CARLYLE = { market: 'us', symbol: 'CG', name: 'The Carlyle Group Inc.', quantity: 23, value_krw: 1188890, weight: 0.271, risk_share: 0.115 }

test('editedKeys: 수량이 달라졌거나 더하고 뺀 행만', () => {
  const saved = [{ key: 'a', quantity: '1' }, { key: 'b', quantity: 2 }, { key: 'c', quantity: '3' }]
  const rows = [{ key: 'a', quantity: 1 }, { key: 'b', quantity: '5' }, { key: 'd', quantity: '1' }]
  assert.deepEqual(editedKeys(saved, rows).sort(), ['b', 'c', 'd'])
})

test('changeRows: 지표 다섯과 고친 자산의 수량·비중·위험 기여, 뺀 자산은 지금 값 0', () => {
  const before = { total_krw: 100, monthly_avg_loss_krw: 10, sigma_p: 0.3, diversification: 0.2, effective_n: 4, assets: [KCTECH, CARLYLE] }
  const after = { total_krw: 90, monthly_avg_loss_krw: 8, sigma_p: 0.25, diversification: 0.25, effective_n: 3, assets: [CARLYLE] }
  const saved = [{ key: 'kr:281820', quantity: '17' }, { key: 'us:CG', quantity: '23' }]
  const rows = [{ key: 'us:CG', quantity: '23' }]
  const out = changeRows(before, after, ['kr:281820'], saved, rows)
  assert.deepEqual(out.slice(0, 5).map((r) => [r.metric, r.before, r.after]),
    [['total_krw', 100, 90], ['monthly_avg_loss_krw', 10, 8], ['sigma_p', 0.3, 0.25], ['diversification', 0.2, 0.25], ['effective_n', 4, 3]])
  assert.deepEqual(out.slice(5).map((r) => [r.name, r.metric, r.kind, r.before, r.after]),
    [['케이씨텍', 'quantity', 'qty', 17, 0], ['케이씨텍', 'weight', 'pct', 0.385, 0], ['케이씨텍', 'risk_share', 'pct', 0.842, 0]])
})

test('nestedSquarify: 묶음 칸 안에 그 묶음 종목만 들어가고, 띠는 넉넉한 칸에만 둔다', () => {
  const groups = [
    { id: 'g-1', items: [{ key: 'a', value: 4 }, { key: 'b', value: 2 }] },
    { id: 'g-2', items: [{ key: 'c', value: 3 }, { key: 'd', value: 0 }] },
    { id: 'cash', items: [{ key: 'e', value: 0.2 }] },
  ]
  const { frames, cells } = nestedSquarify(groups, 400, 200, { pad: 3, head: 20 })
  assert.deepEqual(frames.map((f) => f.key), ['g-1', 'g-2', 'cash'])
  assert.deepEqual(cells.map((c) => c.key).sort(), ['a', 'b', 'c', 'e'])
  for (const c of cells) {
    const f = frames.find((x) => x.key === c.group)
    assert.ok(c.x >= f.x + 2.99 && c.x + c.w <= f.x + f.w - 2.99, c.key)
    assert.ok(c.y >= f.y + (f.head ? 19.99 : 2.99) && c.y + c.h <= f.y + f.h - 2.99, c.key)
  }
  assert.equal(frames[0].head, true)
  assert.equal(frames.find((f) => f.key === 'cash').head, false)
})

test('nestedSquarify: 여백을 둘 수 없는 아주 작은 묶음의 종목도 빠뜨리지 않는다', () => {
  const groups = [{ id: 'big', items: [{ key: 'a', value: 1000 }] }, { id: 'tiny', items: [{ key: 'b', value: 0.5 }] }]
  const { cells } = nestedSquarify(groups, 300, 200, { pad: 3, head: 20 })
  assert.deepEqual(cells.map((c) => c.key).sort(), ['a', 'b'])
})

test('rowChanges: 바뀐 칸은 저장값, 새 행·뺀 행은 따로', () => {
  const saved = [toRow({ market: 'kr', symbol: 'A', quantity: 10, avg_price: 100 }), toRow({ market: 'kr', symbol: 'B', quantity: 5 }), toRow({ cash_currency: 'KRW', quantity: 1000 })]
  const rows = [{ ...saved[0], quantity: '10.0', avg_price: '120' }, { ...saved[2] }, toRow({ market: 'us', symbol: 'C' })]
  const c = rowChanges(rows, saved)
  // '10'과 '10.0'은 같은 값이라 바뀐 칸이 아니다
  assert.deepEqual(c.fields, { 'kr:A': { avg_price: 100 } })
  assert.deepEqual([...c.added], ['us:C'])
  assert.deepEqual(c.removed.map((r) => r.key), ['kr:B'])
  assert.deepEqual(rowChanges(saved, saved), { added: new Set(), fields: {}, removed: [] })
  // 빈 평균단가에 못 읽는 값을 넣으면 서랍 표시와 '저장하지 않은 변경' 판정이 같이 바뀜으로 본다
  const bad = [{ ...saved[1], avg_price: 'abc' }, saved[0], saved[2]]
  assert.deepEqual(rowChanges(bad, saved).fields, { 'kr:B': { avg_price: '' } })
  assert.equal(sameHoldings(bad, saved), false)
})

const BASE = { stock: 0.55, bond: 0.3, cash: 0.15 }
const near = (a, b) => Math.abs(a - b) < 1e-6

test('assetSlice: 종목이 없으면 기준 비율대로, 기준도 없으면 똑같이 나눈다', () => {
  const { frames, cells, goal } = assetSlice([], BASE, 300, 200)
  assert.equal(cells.length, 0)
  assert.deepEqual(frames.map((f) => [f.key, Math.round(f.x), Math.round(f.w)]), [['stock', 0, 165], ['bond', 165, 90], ['cash', 255, 45]])
  for (const none of [undefined, {}, { stock: 0, bond: 0, cash: 0 }]) {
    assert.deepEqual(assetSlice([], none, 300, 200).frames.map((f) => [f.key, f.x, f.w]), [['stock', 0, 100], ['bond', 100, 100], ['cash', 200, 100]])
  }
  assert.deepEqual(goal.map((g) => [g.key, Math.round(g.x), Math.round(g.w), g.h]), [['stock', 0, 165, 200], ['bond', 165, 90, 200], ['cash', 255, 45, 200]])
})

test('assetSlice: 처음 구성(budget)은 정한 비율로 나누고 담지 않은 주식 몫을 빈 칸으로 남긴다', () => {
  const ratios = { stock: 55, bond: 30, cash: 15 }
  const cart = [{ key: 'kr:005930', value: 1_375_000, group: 'stock', etf: false }, { key: 'kr:114260', value: 2_900_000, group: 'bond', etf: true }]
  const { frames, cells, edges } = assetSlice(cart, BASE, 1000, 400, { budget: { ratios, unallocatedStockKrw: 4_125_000 } })
  assert.deepEqual(frames.map((f) => [f.key, f.level, Math.round(f.w)]), [['stock', 1, 550], ['bond', 1, 300], ['cash', 1, 150]], '담은 금액이 아니라 비율이고 하위 칸이 없다')
  assert.deepEqual(edges.map((e) => [e.key, Math.round(e.at)]), [['stock', 550], ['cash', 850]])
  const [slot, own] = [SLOT_KEY, 'kr:005930'].map((k) => cells.find((c) => c.key === k))
  assert.ok(near((slot.w * slot.h) / (own.w * own.h), 3), '빈 칸과 담은 칸의 넓이는 금액 비율')
  const full = assetSlice(cart, BASE, 1000, 400, { budget: { ratios, unallocatedStockKrw: 0 } })
  assert.ok(!full.cells.some((c) => c.key === SLOT_KEY), '다 담으면 빈 칸이 없다')
  assert.deepEqual(assetSlice(cart, BASE, 1000, 400).edges, [])
})

test('assetSlice: 이름과 비율이 한 줄에 안 들어가는 좁은 바깥 칸은 띠를 높인다(tight)', () => {
  const items = [{ key: 'kr:005930', value: 90, group: 'stock' }, { key: 'cash:KRW', value: 10, group: 'cash' }]
  const { frames, cells } = assetSlice(items, BASE, 700, 300, { thin: 46 })
  const cash = frames.find((f) => f.key === 'cash')
  assert.ok(cash.tight && !cash.head && !frames.find((f) => f.key === 'stock').tight)
  assert.ok(cells.find((c) => c.key === 'cash:KRW').y >= 58, '종목 칸이 두 줄 글자를 덮지 않는다')
})

test('assetSlice: 종목이 있으면 바깥 칸은 지금 비율이고, 주식 칸만 주식·ETF로 감싼다', () => {
  const items = [
    { key: 'kr:005930', value: 300, group: 'stock', etf: false },
    { key: 'kr:069500', value: 100, group: 'stock', etf: true },
    { key: 'kr:148070', value: 400, group: 'bond', etf: true },
    { key: 'cash:KRW', value: 200, group: 'cash' },
  ]
  const { frames, cells } = assetSlice(items, BASE, 1000, 300)
  const top = frames.filter((f) => f.level === 1)
  assert.ok(near(top[0].w, 400) && near(top[1].w, 400) && near(top[2].w, 200))
  assert.deepEqual(frames.filter((f) => f.level === 2).map((f) => f.key).sort(), ['stock-etf', 'stock-stock'])
  const stock = top[0]
  for (const c of cells.filter((x) => x.key.startsWith('kr:0'))) assert.ok(c.x >= stock.x - 1e-9 && c.x + c.w <= stock.x + stock.w + 1e-9, c.key)
})

test('withoutZeroRows: 정확히 0인 행만 빼고 못 읽는 칸은 남긴다', () => {
  const rows = [{ key: 'a', quantity: '0' }, { key: 'b', quantity: '3' }, { key: 'c', quantity: '' }, { key: 'd', quantity: '0.0' }]
  assert.deepEqual(withoutZeroRows(rows).map((r) => r.key), ['b', 'c'])
})

test('proposalView: 넓이는 weight_after × 지금 총액이고 0주 행은 빼고 새 카드는 카드에서 점수를 읽는다', () => {
  const result = { total_krw: 1000, clusters: [], assets: [
    { market: 'kr', symbol: 'A', value_krw: 600, score: 70, sigma: 0.3, cluster_id: 'g-1' },
    { cash_currency: 'KRW', value_krw: 400 },
  ] }
  // 위험 종목 B를 빼고 계산한 조정안: 서버 출발값의 원화 현금에는 B 금액이 들어 있어 diff_krw로 더하면 틀린다
  const proposal = { allocation: { applied: {} }, cards: [{ market: 'us', symbol: 'C', score: 20, cluster_id: 'g-2' }], assets: [
    { market: 'kr', symbol: 'A', weight_after: 0.3, quantity_after: 3, diff_krw: -300 },
    { cash_currency: 'KRW', weight_after: 0.5, quantity_after: 500, diff_krw: -100 },
    { market: 'kr', symbol: 'D', weight_after: 0, quantity_after: 0, diff_krw: 0 },
    { market: 'us', symbol: 'C', weight_after: 0.2, quantity_after: 2, diff_krw: 200 },
  ] }
  const v = proposalView(proposal, result)
  assert.deepEqual(v.assets.map((a) => [assetKey(a), a.value_krw]), [['kr:A', 300], ['cash:KRW', 500], ['us:C', 200]])
  assert.equal(v.assets[0].score, 70)
  assert.equal(v.assets[2].score, 20)
  assert.equal(v.assets[2].cluster_id, 'g-2')
})

test('editProposal: 바꾼 수량의 차액은 원화 현금이 받아 총액이 그대로고, 새로 붙은 종목을 빼면 산 금액이 0이 된다', () => {
  const result = { total_krw: 1000, clusters: [], assets: [
    { market: 'kr', symbol: 'A', value_krw: 600, quantity: 6 }, { cash_currency: 'KRW', value_krw: 400, quantity: 400 },
  ] }
  const proposal = { steps: [], allocation: { applied: {}, after: { stock: 0.6, bond: 0, cash: 0.4 } }, cards: [{ market: 'us', symbol: 'C', quantity: 2, amount_krw: 200 }], assets: [
    { market: 'kr', symbol: 'A', asset_class: 'equity', weight_after: 0.4, quantity_before: 6, quantity_after: 4, diff_krw: -200 },
    { market: 'us', symbol: 'C', asset_class: 'equity', weight_after: 0.2, quantity_before: 0, quantity_after: 2, diff_krw: 200 },
    { cash_currency: 'KRW', weight_after: 0.4, quantity_before: 400, quantity_after: 400, diff_krw: 0 },
  ] }
  const p = editProposal(proposal, { 'kr:A': 5, 'us:C': 0 }, result)
  assert.deepEqual(p.assets.map((a) => [a.quantity_after, a.diff_krw]), [[5, -100], [0, 0], [500, 100]])
  assert.equal(p.cards[0].quantity, 0)
  const near = (a, b) => assert.ok(Math.abs(a - b) < 1e-9, `${a} ${b}`)
  near(p.assets.reduce((t, a) => t + a.weight_after, 0), 1)
  near(p.allocation.after.stock, 0.5)
  near(p.allocation.after.cash, 0.5)
  // 서버의 조정안은 그대로 둔다(되돌리기의 기준)
  assert.equal(proposal.assets[0].quantity_after, 4)
  assert.equal(proposal.allocation.after.cash, 0.4)
  // 남은 현금 400원으로 100원짜리를 4주 더 늘릴 수 있다
  assert.deepEqual(proposalMax(proposalView(proposal, result).assets), { 'kr:A': 8, 'us:C': 6 })
  // 원화 현금 행이 없던 조정안은 줄인 만큼 새로 생긴다
  const none = editProposal({ ...proposal, assets: proposal.assets.slice(0, 2) }, { 'kr:A': 3 }, result)
  assert.deepEqual([none.assets[2].cash_currency, none.assets[2].quantity_after], ['KRW', 100])
})

test('lightEntry: 빛은 마우스에서 가장 가까운 변의 바깥에서 출발한다', () => {
  assert.deepEqual(lightEntry({ x: 30, y: 200 }, 800, 400), { x: -40, y: 200 })
  assert.deepEqual(lightEntry({ x: 790, y: 200 }, 800, 400), { x: 840, y: 200 })
  assert.deepEqual(lightEntry({ x: 400, y: 50 }, 800, 400), { x: 400, y: -40 })
  assert.deepEqual(lightEntry({ x: 400, y: 380 }, 800, 400), { x: 400, y: 440 })
})

test('markCount: 느낌표 개수는 항목 수가 아니라 그린 느낌표 수다', () => {
  const big = { key: 'a', w: 100, h: 60 }
  const tiny = { key: 'b', w: 20, h: 60 }
  const items = { a: ['한도', '하락 전환'], b: ['한도'] }
  const frames = [{ marks: ['비율'] }, { marks: [] }]
  assert.equal(markCount([big, tiny], frames, (c) => items[c.key]), 2)
  assert.equal(cellHasMark(tiny, 1), false)
})

test('assetSlice: byCluster면 주식 하위 칸 안을 군집 칸(level 3)으로 묶고 ETF 칸은 그대로', () => {
  const items = [
    { key: 'kr:005930', value: 300, group: 'stock', etf: false, cluster: 'g-1' },
    { key: 'kr:000660', value: 200, group: 'stock', etf: false, cluster: 'g-1' },
    { key: 'us:ED', value: 100, group: 'stock', etf: false, cluster: 'g-2' },
    { key: 'kr:069500', value: 100, group: 'stock', etf: true, cluster: 'etc' },
  ]
  const { frames, cells } = assetSlice(items, BASE, 1000, 400, { byCluster: true })
  assert.deepEqual(frames.filter((f) => f.level === 3).map((f) => f.key).sort(), ['g-1', 'g-2'])
  assert.equal(cells.length, 4)
  const sub = frames.find((f) => f.key === 'stock-stock')
  for (const c of cells.filter((x) => !x.key.endsWith('069500'))) assert.ok(c.x >= sub.x - 1e-9 && c.x + c.w <= sub.x + sub.w + 1e-9, c.key)
  assert.ok(!assetSlice(items, BASE, 1000, 400).frames.some((f) => f.level === 3))
})

test('assetSlice: 아주 좁은 군집 칸에도 이름 띠 자리를 둔다', () => {
  const items = [
    { key: 'a', value: 1000, group: 'stock', etf: false, cluster: 'g-1' },
    { key: 'b', value: 12, group: 'stock', etf: false, cluster: 'g-2' },
  ]
  const { frames, cells } = assetSlice(items, BASE, 1000, 400, { byCluster: true, subPad: 1 })
  const f = frames.find((x) => x.key === 'g-2')
  assert.ok(f.w < 64, `${f.w}`)
  assert.equal(f.head, true)
  assert.ok(Math.abs(cells.find((c) => c.key === 'b').y - f.y - 20) < 1e-9)
  // 띠를 위에 둘 수 없게 낮은 칸은 왼쪽에 둔다
  const low = assetSlice(items, BASE, 400, 1000, { dir: 'col', byCluster: true, subPad: 1 })
  const g = low.frames.find((x) => x.key === 'g-2')
  assert.ok(g.h < 34, `${g.h}`)
  assert.equal(g.side, true)
  assert.ok(Math.abs(low.cells.find((c) => c.key === 'b').x - g.x - 20) < 1e-9)
})

test('assetSlice: 폭과 높이가 모두 모자란 군집 칸에도 얇은 띠를 둔다', () => {
  const items = [400, 300, 200, 100, 60, 30, 9, 8, 7, 6].map((value, i) => ({ key: `s${i}`, value, group: 'stock', etf: false, cluster: `g-${i}` }))
  items.push({ key: 'e', value: 800, group: 'stock', etf: true }, { key: 'b', value: 600, group: 'bond' }, { key: 'c', value: 300, group: 'cash' })
  let tiny = 0
  for (const w of [500, 700, 900]) {
    const { frames, cells } = assetSlice(items, BASE, w, 450, { byCluster: true, subPad: 1 })
    for (const f of frames.filter((x) => x.level === 3 && x.w >= 13 && x.h >= 13)) {
      assert.ok(f.head || f.side || f.slim, `${f.w}x${f.h}`)
      if (!f.slim) continue
      tiny += 1
      const c = cells.find((x) => x.key === f.key.replace('g-', 's'))
      assert.ok(c.y >= f.y + 6 - 1e-9 && c.y + c.h <= f.y + f.h + 1e-9)
    }
  }
  assert.ok(tiny > 0)
})

test('assetSlice: 좁은 화면(col)은 위아래로 나눈다', () => {
  const { frames, goal } = assetSlice([], BASE, 300, 400, { dir: 'col' })
  assert.ok(frames.every((f) => f.x === 0 && f.w === 300))
  assert.ok(near(goal[0].h, 220) && goal.every((g) => g.w === 300))
})

test('assetSlice: 몫이 0인 자산군도 thin 칸으로 남고 나머지가 남은 길이를 비율대로 나눈다', () => {
  const items = [{ key: 'kr:005930', value: 90, group: 'stock' }, { key: 'cash:KRW', value: 10, group: 'cash' }]
  const { frames } = assetSlice(items, BASE, 408, 200, { thin: 8 })
  assert.deepEqual(frames.filter((f) => f.level === 1).map((f) => [f.key, Math.round(f.w), f.thin]), [['stock', 360, false], ['bond', 8, true], ['cash', 40, false]])
  const zero = assetSlice([{ key: 'cash:KRW', value: 10, group: 'cash' }], { stock: 0.7, bond: 0.3, cash: 0 }, 400, 200, { thin: 8 })
  assert.deepEqual(zero.frames.map((f) => [f.key, f.thin]), [['stock', true], ['bond', true], ['cash', false]])
  assert.deepEqual(zero.goal.map((g) => [g.key, g.thin, Math.round(g.w)]), [['stock', false, 274], ['bond', false, 118], ['cash', true, 8]], '기준 0%인 자산군도 좁은 칸으로 남는다')
})

test('assetGroup은 백엔드 asset_group과 같은 규칙', () => {
  assert.equal(assetGroup({ cash_currency: 'USD' }), 'cash')
  assert.equal(assetGroup({ asset_class: 'cash' }), 'cash')
  assert.equal(assetGroup({ asset_class: 'bond' }), 'bond')
  assert.equal(assetGroup({ asset_class: 'commodity' }), 'stock')
  assert.equal(assetGroup({ asset_class: 'equity' }), 'stock')
})

test('mapHeight: 좁으면 480, 채우면 남은 높이(최소 420), 아니면 폭에 맞춘 높이', () => {
  assert.equal(mapHeight(400, 900), 480)
  assert.equal(mapHeight(1000, 610.4), 610)
  assert.equal(mapHeight(1000, 200), 420)
  assert.equal(mapHeight(1000, null), 380)
  assert.equal(mapHeight(480, null), 260)
})

const own = (symbol, quantity, price_krw) => ({ key: `kr:${symbol}`, market: 'kr', symbol, quantity, price_krw })
const after = (symbol, q0, q1, price) => ({ market: 'kr', symbol, name: symbol, currency: 'KRW', is_etf: false, asset_class: 'equity', quantity_before: q0, quantity_after: q1, diff_krw: (q1 - q0) * price })
const sumOf = (rows) => rows.reduce((t, r) => t + (r.cash_currency ? r.quantity : r.price_krw * r.quantity), 0)

test('blendProposalRows: 0이면 내 구성, 1이면 조정안, 사이는 정수 주이고 총액이 같다', () => {
  const before = [own('A', 10, 50_000), own('B', 1, 300_000), { key: 'cash:KRW', cash_currency: 'KRW', quantity: 200_000 }]
  const next = [after('A', 10, 4, 50_000), after('B', 1, 0, 300_000), after('C', 0, 7, 100_000), { cash_currency: 'KRW', quantity_after: 100_000 }]
  const q = (rows) => Object.fromEntries(rows.map((r) => [r.symbol ?? 'cash', r.quantity]))
  assert.deepEqual(q(blendProposalRows(before, next, 0, 1_000_000)), { A: 10, B: 1, cash: 200_000 })
  assert.deepEqual(q(blendProposalRows(before, next, 1, 1_000_000)), { A: 4, C: 7, cash: 100_000 })
  for (const alpha of [0, 0.25, 0.5, 0.75, 1]) {
    const rows = blendProposalRows(before, next, alpha, 1_000_000)
    assert.equal(sumOf(rows), 1_000_000)
    assert.ok(rows.every((r) => Number.isInteger(r.quantity) && r.quantity > 0))
  }
})

test('blendProposalRows: 비싼 종목이 함께 올림돼 돈이 모자라면 한 주씩 되돌린다', () => {
  const before = [{ key: 'cash:KRW', cash_currency: 'KRW', quantity: 1_000_000 }]
  const rows = blendProposalRows(before, [after('A', 0, 1, 600_000), after('B', 0, 1, 500_000)], 0.5, 1_000_000)
  assert.deepEqual(rows.map((r) => r.symbol ?? r.quantity), ['B', 500_000])
})

test('rowMoves: 바뀐 자산만 수량과 금액으로', () => {
  const m = rowMoves([own('A', 10, 100), own('B', 1, 100)], [own('A', 8, 100), own('B', 1, 100), { key: 'cash:KRW', cash_currency: 'KRW', quantity: 200 }])
  assert.deepEqual(m.map((x) => [x.key, x.before, x.after, x.krw]), [['kr:A', 10, 8, -200], ['cash:KRW', 0, 200, 200]])
})

test('popPlace: 칸 아래 → 칸 위 → 칸 안 순으로, 판 아래 끝을 넘지 않는 자리', () => {
  assert.deepEqual(popPlace({ y: 0, h: 100 }, 500), { top: 100 })
  assert.deepEqual(popPlace({ y: 300, h: 200 }, 500), { bottom: 200 })
  // 판 높이를 다 쓰는 칸은 이름 두 줄 바로 아래, 그럴 높이가 없으면 칸 아래 끝에 맞춘다
  assert.deepEqual(popPlace({ y: 20, h: 480 }, 500), { top: 76 })
  assert.deepEqual(popPlace({ y: 200, h: 100 }, 420), { bottom: 120 })
})

test('portfolioCsv: 템플릿과 같은 형식이고 수량을 못 읽는 행은 빼며 남는 행이 없으면 null', () => {
  const rows = [row(SAMSUNG, '1,000', { avg_price: '70,000' }), row({ ...SAMSUNG, symbol: '000660' }, ''), row({ ...SAMSUNG, market: 'us', symbol: 'AAPL' }, 2.5), toRow({ cash_currency: 'KRW', quantity: 500 })]
  assert.equal(portfolioCsv(rows), 'market,symbol,quantity,avg_price\nkr,005930,1000,70000\nus,AAPL,2.5,\ncash,KRW,500,\n')
  assert.equal(portfolioCsv([row(SAMSUNG, '')]), null)
  assert.equal(portfolioCsv([]), null)
})

test('squarify: plan을 주면 값의 순서가 뒤집혀도 자리를 지키고 넓이는 값에 비례한다', () => {
  const plan = new Map()
  const of = (a, b, c) => [{ key: 'a', value: a }, { key: 'b', value: b }, { key: 'c', value: c }]
  squarify(of(5, 3, 2), 200, 100, plan, 's')
  const cells = squarify([...of(1, 3, 6), { key: 'new', value: 2 }], 200, 100, plan, 's')
  assert.deepEqual(cells.map((c) => c.key), ['a', 'b', 'c', 'new'])
  for (const [k, v] of [['a', 1], ['b', 3], ['c', 6], ['new', 2]]) {
    const c = cells.find((x) => x.key === k)
    assert.ok(Math.abs(c.w * c.h - (v / 12) * 20000) < 1e-6)
    assert.ok(c.x >= -1e-9 && c.y >= -1e-9 && c.x + c.w <= 200 + 1e-6 && c.y + c.h <= 100 + 1e-6)
  }
})

test('resizeQuantity: 변이 손에 가장 가까운 정수, 1주와 최대에서 멈추고 안 변하는 변에서도 튀지 않는다', () => {
  const at = { sizeAt: (q) => q * 10, size: 100, from: 10, max: 50 }
  assert.equal(resizeQuantity({ ...at, target: 124 }), 12)
  assert.equal(resizeQuantity({ ...at, target: 126 }), 13)
  assert.equal(resizeQuantity({ ...at, target: 5 }), 1)
  assert.equal(resizeQuantity({ ...at, target: -30 }), 1)
  assert.equal(resizeQuantity({ ...at, target: 900 }), 50)
  assert.ok(resizeQuantity({ ...at, sizeAt: () => 100, target: 110, max: 1e6 }) <= 14)
  assert.equal(resizeQuantity({ ...at, sizeAt: (q) => q * 40, from: 2.5, target: 118 }), 3)
})

test('resizePreview: 저장된 포트폴리오는 총액이, 처음 구성은 채권 몫이 그대로다', () => {
  const sum = (r) => r.items.reduce((t, i) => t + i.value, 0)
  const move = { key: 'a', price: 10, from: 5 }
  const a = { key: 'a', value: 50, group: 'stock' }
  assert.equal(sum(resizePreview([a, { key: 'cash:KRW', value: 30, group: 'cash' }], null, move, 7)), 80)
  // 줄인 30은 빈 칸으로, 채권을 줄인 돈은 현금으로 간다. 늘리면 빈 칸을 먼저 쓰고 현금을 쓴다
  const cash = { key: 'cash:KRW', value: 30, group: 'cash' }
  const after = (items, m, q) => { const r = resizePreview(items, null, m, q); return [r.items.find((i) => i.key === 'cash:KRW').value, r.empty] }
  assert.deepEqual(after([a, cash], move, 2), [30, 30])
  assert.deepEqual(after([a], move, 2), [0, 30])
  assert.deepEqual(after([{ ...a, group: 'bond' }, cash], move, 2), [60, 0])
  assert.deepEqual(after([a, cash], { ...move, moved: 20, empty: 20 }, 9), [10, 0])
  const budget = { ratios: { stock: 50, bond: 30, cash: 20 }, amounts: { stock: 100, bond: 60, cash: 40 }, unallocatedStockKrw: 10 }
  const next = resizePreview([a], budget, move, 8).budget
  assert.deepEqual(next.ratios, { stock: 60, bond: 30, cash: 10 })
  assert.equal(next.unallocatedStockKrw, 0)
  // 주식 몫 40에 50을 담았으면 1주(10) 줄여도 빈 칸이 없고 비율도 그대로다
  const over = { ratios: { stock: 20, bond: 30, cash: 50 }, amounts: { stock: 40, bond: 60, cash: 100 }, unallocatedStockKrw: 0 }
  assert.deepEqual(resizePreview([a], over, move, 4).budget, over)
  assert.equal(resizePreview([a], over, move, 3).budget.unallocatedStockKrw, 10)
})

test('dragQuantity: 1주보다 적거나 소수인 수량도 줄이다 늘지 않고, 살 수 있을 때만 늘어난다', () => {
  const drag = (from, max, target, unit) => dragQuantity({ sizeAt: (q) => (q * 100) / from, size: 100, from, max, target, unit })
  assert.deepEqual(drag(0.5, 0.5, 80), { quantity: 0.5, blocked: false })
  assert.deepEqual(drag(0.5, 0.5, 150), { quantity: 0.5, blocked: true })
  assert.deepEqual(drag(0.5, 3, 200), { quantity: 1, blocked: false })
  assert.deepEqual(drag(2.5, 2.9, 150), { quantity: 2.5, blocked: true })
  assert.deepEqual(drag(2.5, 3, 125), { quantity: 3, blocked: true })
  assert.deepEqual(drag(2.6, 9, 98), { quantity: 2.6, blocked: false })
  assert.deepEqual(drag(10, 12, 300), { quantity: 12, blocked: true })
  assert.deepEqual(drag(100, 1000, 113, 5), { quantity: 115, blocked: false })
})

test('assetSlice: 아주 작은 자산군도 least보다 짧아지지 않고 판을 빈틈없이 채운다', () => {
  const items = [{ key: 'kr:005930', value: 940_000, group: 'stock' }, { key: 'kr:114260', value: 57_000, group: 'bond' }, { key: 'cash:KRW', value: 3000, group: 'cash' }]
  const top = (o) => assetSlice(items, BASE, 700, 400, { thin: 46, least: 46, ...o }).frames.filter((f) => f.level === 1)
  // 현금을 46px로 떼면 채권(5.7%)도 46px 아래로 내려가 함께 떼야 한다
  assert.deepEqual(top().map((f) => [f.key, Math.round(f.w), f.thin]), [['stock', 608, false], ['bond', 46, false], ['cash', 46, false]])
  assert.ok(top()[2].tight, '이름·비율·단추를 위아래로 쌓는다')
  const col = top({ dir: 'col', least: 50 })
  assert.ok(near(col[2].h, 50) && col[2].head, '위아래로 나누면 이름 띠가 들어간다')
  assert.ok(near(col.reduce((t, f) => t + f.h, 0), 400))
})

test('cashDrag: 총액은 그대로 두고 빈 칸과만 주고받는다. 빈 칸을 다 받으면 막히고 한 칸은 남긴다', () => {
  assert.equal(cashStep(19_364_034), 10_000)
  assert.equal(cashStep(50_000), 10)
  assert.equal(cashStep(500), 1)
  const at = { from: 1_000_000, max: 1_605_000, total: 10_000_000, along: 1000, step: 10_000 }
  assert.deepEqual(cashDrag(at, 50), { quantity: 1_500_000, blocked: false })
  assert.deepEqual(cashDrag(at, 100), { quantity: 1_605_000, blocked: true })
  assert.deepEqual(cashDrag(at, -50), { quantity: 500_000, blocked: false })
  assert.equal(cashDrag(at, -900).quantity, 10_000)
  assert.equal(cashDrag({ ...at, from: 7 }, -5).quantity, 7, '한 칸보다 적은 현금은 줄이다 늘지 않는다')
  assert.deepEqual(cashDrag({ ...at, max: 1_000_000 }, 30), { quantity: 1_000_000, blocked: true }, '빈 칸이 없으면 늘지 않는다')
})

test('assetSlice: 주식을 줄인 빈 칸은 주식 칸 안에 남아 자산군 비율이 그대로다', () => {
  const at = (stock, empty) => assetSlice([{ key: 'kr:A', value: stock, group: 'stock' }, { key: 'cash:KRW', value: 200, group: 'cash' }], BASE, 1000, 400, { empty })
  const top = (r) => r.frames.filter((f) => f.level === 1).map((f) => Math.round(f.w))
  assert.deepEqual(top(at(600, 200)), top(at(800, 0)))
  const { cells } = at(600, 200)
  const [slot, own] = [SLOT_KEY, 'kr:A'].map((k) => cells.find((c) => c.key === k))
  assert.ok(slot.w * slot.h > 0.2 * own.w * own.h && slot.x >= own.x + own.w - 1)
  // 주식을 모두 빼도 빈 칸이 주식 칸을 채운다
  assert.deepEqual(at(0, 800).cells.filter((c) => c.w * c.h > 0).map((c) => c.key), [SLOT_KEY, 'cash:KRW'])
})

test('nearGrip: 손가락은 변 가까이면 그 변, 가운데면 없음. 작은 칸에도 가운데가 남고 현금은 어디든 변이다', () => {
  const grips = [{ side: 'left', axis: 'w' }, { side: 'right', axis: 'w' }, { side: 'top', axis: 'h' }, { side: 'bottom', axis: 'h' }]
  const at = (c, x, y, ...rest) => nearGrip(c, x, y, ...(rest.length ? rest : [grips]))?.side ?? null
  const big = { w: 200, h: 120 }
  assert.deepEqual([at(big, 180, 60), at(big, 100, 5), at(big, 100, 60)], ['right', 'top', null])
  assert.equal(at(big, 195, 115), 'right')
  assert.deepEqual([at({ w: 36, h: 36 }, 18, 18), at({ w: 36, h: 36 }, 30, 18)], [null, 'right'])
  assert.equal(at(big, 100, 100, [grips[2]], true), 'top')
})
