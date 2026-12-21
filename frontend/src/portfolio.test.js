import test, { mock } from 'node:test'
import assert from 'node:assert/strict'
import {
  changeRows, editedKeys, nestedSquarify, quantityFor, resizeBox, scalePatch, scaledWeight, squarify, swapPatch,
  CSV_TEMPLATE, applyProposalRows, assetKey, clusterBars, debounce, evaluatePayload, latest, parseAmount,
  cellColors, contrast, mix, receipt, rowChanges, sameHoldings, savePayload, toHolding, toRow, withoutExcluded, zoneOf,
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

test('cellColors: 등급 색·회색 어느 배경에서도 글자 대비 4.5:1 이상(WCAG AA)', () => {
  assert.ok(Math.abs(contrast('#ffffff', '#000000') - 21) < 0.01)
  for (const c of ['#32856c', '#78bfa1', '#e9ddc4', '#e89960', '#c04732', '#eef1f4', '#8c959f', '#4f82d2']) {
    const { bg, fg } = cellColors(c)
    assert.ok(contrast(fg, bg) >= 4.5, `${fg} on ${bg} = ${contrast(fg, bg).toFixed(2)}`)
  }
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

test('swapPatch: 두 자산의 평가액을 맞바꾸는 정수 주 수량', () => {
  // 케이씨텍 1주 99,300원, Carlyle 1주 51,691원: 1,188,890 ÷ 99,300 ≈ 11.97 → 12주, 1,688,100 ÷ 51,691 ≈ 32.66 → 33주
  assert.deepEqual(swapPatch(KCTECH, CARLYLE), { 'kr:281820': 12, 'us:CG': 33 })
})

test('quantityFor: 원화 현금은 원, 달러 현금은 센트, 주식은 최소 1주', () => {
  assert.equal(quantityFor({ cash_currency: 'KRW', quantity: 1000, value_krw: 1000 }, 2500.4), 2500)
  assert.equal(quantityFor({ cash_currency: 'USD', quantity: 10, value_krw: 14000 }, 7000), 5)
  assert.equal(quantityFor({ cash_currency: 'USD', quantity: 10, value_krw: 14000 }, 7007), 5.01)
  assert.equal(quantityFor(KCTECH, 10), 1)
})

test('scalePatch·scaledWeight: 넓이 비율만큼 평가액을 바꾼다', () => {
  assert.deepEqual(scalePatch(KCTECH, 0.75), { 'kr:281820': 13 })
  assert.ok(Math.abs(scaledWeight(KCTECH, 4383716, 0.75) - (1266075 / (4383716 - 1688100 + 1266075))) < 1e-12)
})

test('editedKeys: 수량이 달라졌거나 더하고 뺀 행만', () => {
  const saved = [{ key: 'a', quantity: '1' }, { key: 'b', quantity: 2 }, { key: 'c', quantity: '3' }]
  const rows = [{ key: 'a', quantity: 1 }, { key: 'b', quantity: '5' }, { key: 'd', quantity: '1' }]
  assert.deepEqual(editedKeys(saved, rows).sort(), ['b', 'c', 'd'])
})

test('changeRows: 지표 다섯과 고친 자산의 수량·비중·위험 기여, 뺀 자산은 지금 값 0', () => {
  const before = { total_krw: 100, monthly_loss_krw: 10, sigma_p: 0.3, diversification: 0.2, effective_n: 4, assets: [KCTECH, CARLYLE] }
  const after = { total_krw: 90, monthly_loss_krw: 8, sigma_p: 0.25, diversification: 0.25, effective_n: 3, assets: [CARLYLE] }
  const saved = [{ key: 'kr:281820', quantity: '17' }, { key: 'us:CG', quantity: '23' }]
  const rows = [{ key: 'us:CG', quantity: '23' }]
  const out = changeRows(before, after, ['kr:281820'], saved, rows)
  assert.deepEqual(out.slice(0, 5).map((r) => [r.metric, r.before, r.after]),
    [['total_krw', 100, 90], ['monthly_loss_krw', 10, 8], ['sigma_p', 0.3, 0.25], ['diversification', 0.2, 0.25], ['effective_n', 4, 3]])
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

test('quantityFor: 소수로 가진 주식은 소수 6자리로, 정수로 가진 주식만 최소 1주', () => {
  const frac = { market: 'us', symbol: 'AAPL', quantity: 0.3, value_krw: 90000 }
  assert.equal(quantityFor(frac, 135000), 0.45)
  assert.equal(quantityFor(frac, 15000), 0.05)
  assert.equal(quantityFor({ ...frac, quantity: 3, value_krw: 900000 }, 15000), 1)
})

test('resizeBox: 끈 변만 움직이고, 왼쪽·위 변은 반대 방향이 늘어나며, 비율은 0.1~4배', () => {
  const c = { x: 100, y: 50, w: 100, h: 50 }
  assert.deepEqual(resizeBox(c, { r: true }, 50, 0), { x: 100, y: 50, w: 150, h: 50, ratio: 1.5 })
  assert.deepEqual(resizeBox(c, { l: true }, -50, 0), { x: 50, y: 50, w: 150, h: 50, ratio: 1.5 })
  assert.deepEqual(resizeBox(c, { t: true }, 0, 25), { x: 100, y: 75, w: 100, h: 25, ratio: 0.5 })
  assert.equal(resizeBox(c, { r: true, b: true }, 50, 50).ratio, 3)
  assert.equal(resizeBox(c, { r: true, b: true }, 300, 300).ratio, 4)
  const tiny = resizeBox(c, { l: true }, 500, 0)
  assert.equal(tiny.w, 8)
  assert.equal(tiny.ratio, 0.1)
})

test('nestedSquarify: 여백을 둘 수 없는 아주 작은 묶음의 종목도 빠뜨리지 않는다', () => {
  const groups = [{ id: 'big', items: [{ key: 'a', value: 1000 }] }, { id: 'tiny', items: [{ key: 'b', value: 0.5 }] }]
  const { cells } = nestedSquarify(groups, 300, 200, { pad: 3, head: 20 })
  assert.deepEqual(cells.map((c) => c.key).sort(), ['a', 'b'])
})

test('cellColors: 흰 윤기(lift)를 얹어도 흰 글자 대비 4.5:1 이상', () => {
  for (const c of ['#32856c', '#c04732']) {
    const { bg, fg } = cellColors(c, 0.12)
    assert.equal(fg, '#ffffff')
    assert.ok(contrast(fg, mix(bg, '#ffffff', 0.12)) >= 4.5, c)
  }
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
