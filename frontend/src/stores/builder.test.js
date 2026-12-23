import test from 'node:test'
import assert from 'node:assert/strict'
import { createPinia, setActivePinia } from 'pinia'
import { budgets, evenSplit, fillQuantities, moveEdge, parseSeed, shrinkTo } from '../builder.js'
import { useAuthStore } from './auth.js'
import { useBuilderStore } from './builder.js'
import { usePortfolioStore } from './portfolio.js'
import { heldAssets, toRow } from '../portfolio.js'

const json = (status, body) => ({ ok: status < 400, status, text: async () => JSON.stringify(body) })
const RATIOS = { stock: 55, bond: 30, cash: 15 }
const quote = (symbol, price_krw, extra) => ({ market: 'kr', symbol, name: symbol, currency: 'KRW', is_etf: false, asset_class: 'equity', price_krw, ...extra })
const BOND = quote('114260', 57_300, { is_etf: true, asset_class: 'bond' })

function fresh({ quotes = [BOND], save } = {}) {
  const calls = []
  globalThis.document = { cookie: 'csrftoken=t' }
  globalThis.fetch = async (url, init) => {
    const body = init?.body ? JSON.parse(init.body) : null
    calls.push({ url, method: init?.method ?? 'GET', body })
    if (url.includes('/instruments/quotes')) return quotes ? json(200, { items: quotes }) : json(503, { detail: 'x' })
    if (url.includes('/portfolio/evaluate')) return json(200, { assets: [], warnings: [] })
    if (save && init?.method !== 'GET') return save(url, body)
    return json(200, {})
  }
  setActivePinia(createPinia())
  return { builder: useBuilderStore(), calls }
}
const total = (b) => b.items.reduce((t, i) => t + (i.cash_currency ? i.quantity : i.price_krw * i.quantity), 0)

test('세 몫의 합은 늘 시드머니와 같다', () => {
  const b = budgets(9_999_999, RATIOS)
  assert.equal(b.stock + b.bond + b.cash, 9_999_999)
})

test('경계: 담은 주식 아래로 줄지 않고 서로 넘어가지 않는다', () => {
  assert.deepEqual(moveEdge(RATIOS, 'stock', 10, 40), { ratios: { stock: 40, bond: 45, cash: 15 }, blocked: true })
  assert.deepEqual(moveEdge(RATIOS, 'stock', 99, 0), { ratios: { stock: 85, bond: 0, cash: 15 }, blocked: false })
  assert.deepEqual(moveEdge(RATIOS, 'cash', 20, 0).ratios, { stock: 55, bond: 0, cash: 45 })
})

test('균등 배분: 예산을 넘지 않고 비싼 종목도 한 주는 남는다', () => {
  const cart = [{ key: 'a', price_krw: 900 }, { key: 'b', price_krw: 100 }, { key: 'c', price_krw: 30 }]
  const q = evenSplit(cart, 1200)
  assert.ok(q.every((n) => n >= 1))
  assert.ok(cart.reduce((t, i, n) => t + i.price_krw * q[n], 0) <= 1200)
  assert.equal(evenSplit(cart, 1000), null)
})

test('예산에 맞추기: 비례로 줄이고 한 주는 남긴다', () => {
  const cart = [{ price_krw: 100, quantity: 10 }, { price_krw: 500, quantity: 1 }]
  assert.deepEqual(shrinkTo(cart, 1000), [5, 1])
  assert.deepEqual(shrinkTo(cart, 2000), [10, 1])
  assert.equal(shrinkTo(cart, 550), null)
})

test('자동 채우기: 비중대로 나누고 예산을 넘지 않는다', () => {
  const items = [{ price_krw: 100, weight: 0.2 }, { price_krw: 70, weight: 0.1 }, { price_krw: 5000, weight: 0.1 }]
  const q = fillQuantities(items, 1000)
  const sum = items.reduce((t, i, n) => t + i.price_krw * q[n], 0)
  assert.ok(sum <= 1000 && sum > 700)
  assert.equal(q[2], 0)
})

test('시드머니 입력: 쉼표는 받고 범위 밖·글자는 받지 않는다', () => {
  assert.equal(parseSeed('10,000,000'), 10_000_000)
  for (const bad of ['', '0', '99,999', '-5000000', '천만', '1e9']) assert.equal(parseSeed(bad), null)
})

test('시작하면 채권 몫을 정수 주로 담고 자투리·미배정 주식은 현금으로 간다', async () => {
  const { builder } = fresh()
  await builder.start({ seedKrw: 10_000_000, ratios: RATIOS, portfolioId: 7 })
  assert.ok(builder.isFor(7) && !builder.isFor(8))
  assert.equal(builder.starterBonds[0].quantity, Math.floor(3_000_000 / 57_300))
  assert.equal(builder.unallocatedStockKrw, 5_500_000)
  assert.equal(total(builder), 10_000_000)
  builder.reset()
})

test('채권 시세를 못 받아도 비율 나누기는 시작한다', async () => {
  const { builder } = fresh({ quotes: null })
  await builder.start({ seedKrw: 1_000_000, ratios: RATIOS })
  assert.ok(builder.active && builder.error)
  assert.equal(builder.finalCashKrw, 1_000_000)
  builder.reset()
})

test('주식을 예산보다 많이 담으면 현금에서 나가고 총액은 시드머니를 넘지 않는다', async () => {
  const { builder } = fresh()
  await builder.start({ seedKrw: 1_000_000, ratios: RATIOS })
  assert.equal(builder.addItem(quote('A', 300_000), 99), true)
  assert.equal(builder.cart[0].quantity, 3)
  assert.equal(builder.overStockKrw, 350_000)
  assert.ok(builder.finalCashKrw >= 0)
  assert.equal(total(builder), 1_000_000)
  assert.equal(builder.addItem(quote('B', 200_000)), false)
  assert.ok(builder.error)
  assert.equal(builder.setEdge('stock', 10), true)
  builder.reset()
})

test('자동 채우기: 직접 담은 종목은 두고 새 종목만 남은 예산 안에서 더한다', async () => {
  const { builder, calls } = fresh()
  await builder.start({ seedKrw: 10_000_000, ratios: RATIOS, portfolioId: 7 })
  builder.addItem(quote('A', 100_000), 5)
  const before = globalThis.fetch
  globalThis.fetch = async (url, init) => {
    if (url.includes('/portfolio/proposal')) {
      calls.push({ url, body: JSON.parse(init.body) })
      return json(200, { assets: [
        { ...quote('A', 1), quantity_before: 5, quantity_after: 2, weight_after: 0.02 },
        { ...quote('B', 1), quantity_before: 0, quantity_after: 9, weight_after: 0.3 },
        { ...BOND, quantity_before: 0, quantity_after: 9, weight_after: 0.3 },
        { cash_currency: 'KRW', quantity_before: 1, quantity_after: 1, weight_after: 0.1 }] })
    }
    if (url.includes('/instruments/quotes')) return json(200, { items: [quote('B', 300_000)] })
    return before(url, init)
  }
  await builder.autoFill()
  const sent = calls.find((c) => c.url.includes('/portfolio/proposal'))
  assert.ok(sent.url.endsWith('?portfolio=7'))
  assert.deepEqual(sent.body.base_allocation, RATIOS)
  assert.deepEqual(builder.cart.map((i) => [i.symbol, i.quantity, i.source]), [['A', 5, 'user'], ['B', 16, 'auto']])
  assert.equal(total(builder), 10_000_000)
  builder.reset()
})

test('진단: 두 조정안을 함께 부르고, 고른 안대로 저장하며, 구성을 고치면 진단을 버린다', async () => {
  const { builder, calls } = fresh()
  await builder.start({ seedKrw: 1_000_000, ratios: RATIOS, portfolioId: 7 })
  builder.addItem(quote('A', 50_000), 10)
  const evalBody = { sigma_p: 0.1, monthly_avg_loss_krw: 1, assets: [], clusters: [], allocation: {}, warnings: [] }
  const allocation = { base: {}, applied: {}, before: {} }
  globalThis.fetch = async (url, init) => {
    const body = init?.body ? JSON.parse(init.body) : null
    calls.push({ url, method: init?.method, body })
    if (url.includes('/portfolio/proposal')) {
      const to = body.preserve_holdings ? 6 : 2
      return json(200, { allocation, steps: ['allocation'], assets: [{ ...quote('A', 1), quantity_before: 10, quantity_after: to, diff_krw: (to - 10) * 50_000 }] })
    }
    if (url.includes('/portfolio/evaluate')) return json(200, evalBody)
    return json(200, { holdings: body.holdings, evaluation: evalBody, updated_at: '2026-12-22T00:00:00Z' })
  }
  await builder.diagnose()
  assert.equal(builder.comparePhase, 'morphing')
  assert.equal(builder.fullItems.find((i) => i.symbol === 'A').quantity, 2)
  assert.equal(builder.blendedItems.find((i) => i.symbol === 'A').quantity, 8)
  builder.setQuantity('kr:A', 9)
  assert.equal(builder.comparePhase, 'idle')
  await builder.diagnose()
  assert.equal(builder.choice, 'compromise')
  await builder.saveChoice()
  const put = calls.filter((c) => c.method === 'PUT').at(-1).body
  assert.equal(put.from_proposal, true)
  assert.equal(put.holdings.find((h) => h.symbol === 'A').quantity, 8)
  assert.equal(builder.active, false)
})

test('새로고침: 하던 구성을 되살리고, 버리거나 로그아웃하면 지운다', async (t) => {
  const kept = new Map()
  globalThis.sessionStorage = { getItem: (k) => kept.get(k) ?? null, setItem: (k, v) => kept.set(k, v), removeItem: (k) => kept.delete(k) }
  t.after(() => { delete globalThis.sessionStorage })
  const { builder } = fresh()
  const user = { email: 'a@example.com' }
  useAuthStore().setUser(user)
  await builder.start({ seedKrw: 1_000_000, ratios: RATIOS, portfolioId: 7 })
  builder.addItem(quote('A', 50_000), 3)
  const before = JSON.stringify(builder.items)

  setActivePinia(createPinia())
  useAuthStore().setUser(user)
  const again = useBuilderStore()
  assert.equal(again.isFor(7), true)
  assert.equal(JSON.stringify(again.items), before)
  assert.equal(usePortfolioStore().currentId, 7)

  useAuthStore().setUser(null)
  assert.equal(kept.size, 0)
  kept.set('builder.draft', '{깨진 값')
  setActivePinia(createPinia())
  useAuthStore().setUser(user)
  assert.equal(useBuilderStore().active, false)
})

test('새로고침 때 서버가 꺼져 있으면 초안을 남기고, 로그인 전(403)이거나 다른 계정이 로그인하면 지운다', async (t) => {
  const kept = new Map()
  globalThis.sessionStorage = { getItem: (k) => kept.get(k) ?? null, setItem: (k, v) => kept.set(k, v), removeItem: (k) => kept.delete(k) }
  t.after(() => { delete globalThis.sessionStorage })
  const { builder } = fresh()
  const user = { email: 'a@example.com' }
  useAuthStore().setUser(user)
  await builder.start({ seedKrw: 1_000_000, ratios: RATIOS, portfolioId: 7 })
  const draft = kept.get('builder.draft')
  const reload = async (fetchMe) => {
    kept.set('builder.draft', draft)
    globalThis.fetch = fetchMe
    setActivePinia(createPinia())
    await useAuthStore().fetchMe()
  }

  for (const down of [async () => { throw new TypeError('x') }, async () => json(502, {})]) {
    await reload(down)
    assert.equal(useAuthStore().user, null)
    assert.equal(kept.size, 1)
    useAuthStore().setUser(user)
    assert.equal(useBuilderStore().isFor(7), true)
  }
  await reload(async () => json(502, {}))
  useAuthStore().setUser({ email: 'b@example.com' })
  assert.equal(useBuilderStore().active, false)
  assert.equal(kept.size, 0)
  await reload(async () => json(403, {}))
  assert.equal(kept.size, 0)
})

test('초안은 열어 둔 빈 포트폴리오에만 남는다: 다른 포트폴리오를 열거나 그 포트폴리오에 보유를 저장하면 버린다', async () => {
  const held = [{ ...quote('A', 1), quantity: 10 }]
  const { builder } = fresh()
  const before = globalThis.fetch
  globalThis.fetch = async (url, init) => {
    if (url.endsWith('/portfolios')) return json(200, [{ id: 7, name: '가' }, { id: 8, name: '나' }])
    if (init?.method === 'PUT') return json(200, { id: 7, holdings: held, evaluation: { assets: [] }, updated_at: 'x' })
    if (url.includes('/portfolio?portfolio=')) return json(200, { id: Number(url.split('=')[1]), holdings: url.endsWith('=8') ? held : [], evaluation: null, updated_at: 'x' })
    return before(url, init)
  }
  const portfolio = usePortfolioStore()
  const start = () => builder.start({ seedKrw: 1_000_000, ratios: RATIOS, portfolioId: 7 })
  await portfolio.load(7)
  await start()
  await portfolio.load(7)
  assert.equal(builder.active, true)
  await portfolio.load(8)
  assert.equal(builder.active, false)

  // 채권 시세를 기다리는 동안 옮겨도 늦게 시작되지 않는다
  await portfolio.load(7)
  const late = start()
  await portfolio.load(8)
  await late
  assert.equal(builder.active, false)

  await portfolio.load(7)
  await start()
  portfolio.replaceRows(held)
  await portfolio.save()
  assert.equal(builder.active, false)
})

test('자동 채우기: 새 종목이 없으면 앞서 자동으로 담은 종목을 늘리고 직접 담은 종목은 두며, 늘릴 것이 없으면 알린다', async () => {
  const { builder } = fresh()
  await builder.start({ seedKrw: 10_000_000, ratios: RATIOS, portfolioId: 7 })
  builder.addItem(quote('A', 100_000), 5)
  const before = globalThis.fetch
  globalThis.fetch = async (url, init) => (url.includes('/portfolio/proposal') ? json(200, { assets: [] }) : before(url, init))
  await builder.autoFill()
  assert.equal(builder.cart.length, 1)
  assert.ok(builder.error)
  builder.addItem(quote('B', 300_000), 1, 'auto')
  await builder.autoFill()
  assert.deepEqual(builder.cart.map((i) => i.quantity), [5, 16])
  assert.equal(builder.error, null)
  assert.equal(total(builder), 10_000_000)
  builder.reset()
})

test('채권은 주식 장바구니에 담지 않는다', async () => {
  const { builder } = fresh()
  await builder.start({ seedKrw: 1_000_000, ratios: RATIOS })
  assert.equal(builder.addItem(BOND), false)
  assert.equal(builder.cart.length, 0)
  builder.reset()
})

test('저장: 구성을 편집 표로 옮겨 보내고, 성공하면 비우고 실패하면 표에 남긴다', async () => {
  let ok = false
  const { builder, calls } = fresh({
    save: (url, body) => (ok ? json(200, { holdings: body.holdings.map((h) => ({ ...BOND, ...h })), evaluation: { assets: [], warnings: [] }, updated_at: '2026-12-22T00:00:00Z' }) : json(500, { detail: 'x' })),
  })
  await builder.start({ seedKrw: 1_000_000, ratios: RATIOS })
  assert.equal(await builder.settle(), false)
  assert.ok(builder.active && usePortfolioStore().dirty)
  ok = true
  assert.equal(await builder.settle(), true)
  assert.equal(builder.active, false)
  const sent = calls.filter((c) => c.method === 'PUT').at(-1).body.holdings
  assert.equal(sent.filter((h) => h.cash_currency === 'KRW').length, 1)
  assert.equal(sent.find((h) => h.symbol === '114260').quantity * 57_300 + Number(sent.find((h) => h.cash_currency).quantity), 1_000_000)
})

test('칸 끌기: 남은 주식 몫 다음에 현금 몫을 쓰고, 채권은 그대로이며, 되돌리면 비율도 돌아온다', async () => {
  const { builder } = fresh()
  await builder.start({ seedKrw: 1_000_000, ratios: RATIOS })
  builder.addItem(quote('000001', 100_000), 2)
  const max = builder.resizeMax(builder.cart[0])
  assert.equal(max, 7)
  const before = { quantity: 2, ratios: { ...builder.ratios } }
  builder.resize('kr:000001', 5, before)
  assert.deepEqual({ ...builder.ratios }, RATIOS)
  builder.resize('kr:000001', max, before)
  assert.deepEqual({ ...builder.ratios }, { stock: 70, bond: 30, cash: 0 })
  assert.equal(total(builder), 1_000_000)
  builder.resize('kr:000001', 2, before)
  assert.deepEqual({ ...builder.ratios }, RATIOS)
  assert.equal(builder.resizedFrom['kr:000001'], 2, '여러 번 끌어도 처음 수량을 지킨다')
  builder.remove('kr:000001')
  assert.deepEqual({ ...builder.resizedFrom }, {})
})

test('금액 고치기: 종목·비율·채권을 남기고, 넘치면 줄여 알리고, 한 주씩도 못 사면 바꾸지 않는다', async () => {
  const { builder } = fresh()
  await builder.start({ seedKrw: 1_000_000, ratios: RATIOS })
  builder.addItem(quote('000001', 100_000), 4)
  assert.equal(builder.setSeed(2_000_000), true)
  assert.deepEqual([builder.seedKrw, builder.cart[0].quantity, builder.bondKey, builder.notice], [2_000_000, 4, 'kr:114260', null])
  assert.equal(builder.setSeed(400_000), true)
  assert.deepEqual([builder.seedKrw, builder.cart[0].quantity], [400_000, 2])
  assert.ok(builder.notice)
  assert.equal(total(builder), 400_000)
  assert.equal(builder.setSeed(100_000), false)
  assert.deepEqual([builder.seedKrw, builder.cart[0].quantity], [400_000, 2])
  assert.ok(builder.error)
})

test('칸 끌기: 이미 주식 몫을 넘겨 담았으면 줄이거나 제자리로 돌려도 비율이 그대로다', async () => {
  const { builder } = fresh()
  const ratios = { stock: 40, bond: 20, cash: 40 }
  await builder.start({ seedKrw: 1_000_000, ratios })
  builder.addItem(quote('000001', 10_000), 60)
  const base = { quantity: 60, ratios }
  builder.resize('kr:000001', 59, base)
  assert.deepEqual({ ...builder.ratios }, ratios)
  builder.resize('kr:000001', 65, base)
  assert.deepEqual({ ...builder.ratios }, { stock: 45, bond: 20, cash: 35 })
  builder.resize('kr:000001', 60, base)
  assert.deepEqual({ ...builder.ratios }, ratios)
  assert.equal(total(builder), 1_000_000)
})

test('금액 고치기: 주식 몫을 넘겨 담았어도 금액을 올리면 수량을 줄이지 않는다', async () => {
  const { builder } = fresh()
  await builder.start({ seedKrw: 10_000_000, ratios: { stock: 55, bond: 25, cash: 20 } })
  builder.addItem(quote('000001', 100_000), 68)
  assert.equal(builder.setSeed(11_000_000), true)
  assert.deepEqual([builder.seedKrw, builder.cart[0].quantity, builder.notice], [11_000_000, 68, null])
  assert.equal(total(builder), 11_000_000)
})

// 추가 투자(명세서 5.3): 주식 800만·채권 100만·현금 100만을 가진 포트폴리오에 새 돈 100만
const HELD_ROWS = [
  { market: 'kr', symbol: 'A', name: 'A', currency: 'KRW', is_etf: false, asset_class: 'equity', quantity: 80, avg_price: 90_000, stop_price: 70_000 },
  { market: 'kr', symbol: '114260', name: 'B', currency: 'KRW', is_etf: true, asset_class: 'bond', quantity: 20 },
  { cash_currency: 'KRW', quantity: 1_000_000 },
].map(toRow)
const held = () => heldAssets(HELD_ROWS, { assets: [
  { market: 'kr', symbol: 'A', quantity: 80, value_krw: 8_000_000, score: 60 }, { market: 'kr', symbol: '114260', quantity: 20, value_krw: 1_000_000 },
  { cash_currency: 'KRW', quantity: 1_000_000, value_krw: 1_000_000 },
] })
const adding = async (options, seedKrw = 1_000_000) => {
  const f = fresh({ quotes: [quote('114260', 50_000, { is_etf: true, asset_class: 'bond' })], ...options })
  await f.builder.start({ seedKrw, ratios: RATIOS, portfolioId: 1, held: held() })
  return f
}
const qty = (b) => Object.fromEntries(b.items.map((i) => [i.key, i.quantity]))

test('추가 투자: 새 돈만 비율대로 나누고, 가진 수량 위에 더하며, 담지 않은 주식 몫은 빈 칸으로 남는다', async () => {
  const { builder } = await adding()
  // 기준 55:30:15에서 현금을 뺀 65:35. 채권 몫 35만 = 7주를 가진 20주에 더하고, 남은 65만은 모두 주식 몫이다
  assert.deepEqual(builder.ratios, { stock: 65, bond: 35, cash: 0 })
  assert.equal(builder.unallocatedStockKrw, 650_000)
  assert.deepEqual(qty(builder), { 'kr:A': 80, 'kr:114260': 27, 'cash:KRW': 1_650_000 })
  assert.equal(total(builder), 11_000_000)
  const { amounts, ratios } = builder.mapBudget
  assert.deepEqual(amounts, { stock: 8_650_000, bond: 1_350_000, cash: 1_000_000 })
  assert.ok(Math.abs(ratios.stock + ratios.bond + ratios.cash - 100) < 1e-9)
  // 가진 종목을 더 담으면 한 줄로 합친다. 따로 보내면 서버가 중복으로 막는다
  builder.addItem(quote('A', 100_000), 2)
  assert.equal(qty(builder)['kr:A'], 82)
  assert.equal(builder.unallocatedStockKrw, 450_000)
  builder.remove('kr:A')
  assert.equal(qty(builder)['kr:A'], 80)
})

test('추가 투자: 경계는 새 돈의 비율만 바꾸고 가진 자산 안으로 들어가지 않는다', async () => {
  const { builder } = await adding()
  const at = (krw) => (krw / 11_000_000) * 100
  builder.setEdge('stock', at(8_700_000))
  assert.deepEqual(builder.ratios, { stock: 70, bond: 30, cash: 0 })
  assert.deepEqual(Object.keys(builder.mapBudget.limits), ['stock'])
  builder.setEdge('stock', 5)
  assert.deepEqual(builder.ratios, { stock: 0, bond: 100, cash: 0 })
})

test('추가 투자: 새 돈은 현금 몫으로 가지 않는다. 채권 자투리와 채권을 담지 않은 몫은 주식 몫이 된다', async () => {
  const { builder } = await adding({}, 1_030_000)
  // 채권 몫 36만 500원 → 7주 35만
  assert.deepEqual(builder.budget, { stock: 680_000, bond: 350_000, cash: 0 })
  // 채권이 정수 주라 선이 뛰어도 화살표 한 번은 비율 1%다
  const { at, step } = builder.mapBudget
  builder.setEdge('stock', at - step)
  assert.equal(builder.ratios.stock, 64)
  builder.setBond(null)
  assert.deepEqual(builder.budget, { stock: 1_030_000, bond: 0, cash: 0 })
  assert.deepEqual(builder.mapBudget.limits, {})
  const small = (await adding({}, 30_000)).builder
  assert.deepEqual(small.budget, { stock: 30_000, bond: 0, cash: 0 })
  await small.start({ seedKrw: 30_000, ratios: { stock: 0, bond: 0, cash: 100 }, portfolioId: 1, held: held() })
  assert.equal(small.ratios.stock, 100)
})

test('추가 투자: 담은 칸을 끌어도 새 돈의 비율과 채권 수량은 그대로다', async () => {
  const { builder } = await adding({}, 1_030_000)
  builder.addItem(quote('N', 50_000), 5)
  const { own } = builder.mapBudget
  builder.resize('kr:N', 4, { quantity: 5, ratios: own })
  assert.deepEqual([builder.ratios.stock, builder.starterBonds[0].quantity], [65, 7])
  // 채권을 뺀 동안 끌었어도 다시 고르면 처음 비율로 산다
  builder.setBond(null)
  builder.resize('kr:N', 6, { quantity: 4, ratios: builder.mapBudget.own })
  builder.setBond('kr:114260')
  assert.equal(builder.starterBonds[0].quantity, 7)
})

test('추가 투자: 금액을 내려도 채권을 산 나머지 안이면 담은 수량을 줄이지 않는다', async () => {
  const { builder } = await adding()
  builder.setBond(null)
  builder.addItem(quote('N', 50_000), 18)
  assert.equal(builder.setSeed(950_000), true)
  assert.deepEqual([builder.cart[0].quantity, builder.notice], [18, null])
  builder.setSeed(800_000)
  assert.equal(builder.cart[0].quantity, 16)
})

test('추가 투자: 주식은 주식 예산까지만 담겨 채권이 말없이 빠지지 않는다', async () => {
  const { builder } = await adding()
  builder.addItem(quote('N', 50_000), 99)
  assert.deepEqual([builder.cart[0].quantity, builder.starterBonds[0].quantity], [13, 7])
  builder.setQuantity('kr:N', 20)
  assert.deepEqual([builder.cart[0].quantity, builder.starterBonds[0].quantity], [13, 7])
})

test('추가 투자: 채권 자투리까지 주식으로 채운 뒤 경계를 채권 쪽으로 옮기면 막기만 하고 채권을 줄이지 않는다', async () => {
  const { builder } = await adding({ quotes: [BOND] })
  // 채권 몫 35만 → 6주 343,800원. 주식 656,200원은 65.6%라 올림한 하한(66%)이 고른 비율(65%)보다 크다
  builder.addItem(quote('N', 1_000), 656)
  const { at, step } = builder.mapBudget
  assert.equal(builder.setEdge('stock', at - step), true)
  assert.deepEqual([builder.ratios.stock, builder.starterBonds[0].quantity], [65, 6])
})

test('추가 투자: 평가 결과에 없는 종목이 있으면 시작하지 않는다(빠진 종목이 저장에서 사라진다)', () => {
  const a = { market: 'kr', symbol: 'A', quantity: 80, value_krw: 8_000_000 }
  assert.equal(heldAssets(HELD_ROWS, { assets: [a] }), null)
  // 막 끌어 수량만 다르면 한 주 값은 결과의 수량으로 센다
  assert.equal(heldAssets(HELD_ROWS.slice(0, 1), { assets: [{ ...a, quantity: 40 }] })[0].price_krw, 200_000)
  assert.equal(heldAssets(HELD_ROWS.slice(0, 1), { assets: [a] })[0].price_krw, 100_000)
})

test('추가 투자: 자동 담기는 남은 주식 예산만 새 돈으로 보내고 그 안에서 담는다', async () => {
  const { builder, calls } = await adding()
  const base = globalThis.fetch
  globalThis.fetch = async (url, init) => {
    if (url.includes('/portfolio/proposal')) {
      calls.push({ url, body: JSON.parse(init.body) })
      return json(200, { assets: [
        { ...quote('A', 0), quantity_before: 80, quantity_after: 80, diff_krw: 0, weight_after: 0.7 },
        { ...quote('N', 0), quantity_before: 0, quantity_after: 9, diff_krw: 450_000, weight_after: 0.04 },
      ] })
    }
    if (url.includes('/instruments/quotes')) return json(200, { items: [quote('N', 50_000)] })
    return base(url, init)
  }
  await builder.autoFill()
  const { body } = calls.find((c) => c.url.includes('/portfolio/proposal'))
  assert.equal(body.new_money_krw, 650_000)
  assert.deepEqual(body.base_allocation, { stock: 100, bond: 0, cash: 0 })
  assert.deepEqual(builder.cart.map((i) => [i.key, i.quantity, i.source]), [['kr:N', 13, 'auto']])
  // 주식 예산을 다 썼으면 부르지 않는다(새 돈 0원은 서버가 400으로 막는다)
  calls.length = 0
  await builder.autoFill()
  assert.ok(builder.error && !calls.some((c) => c.url.includes('/portfolio/proposal')))
})

test('추가 투자: 저장하면 단가·손절선을 지키고, 저장본이 그대로면 담던 것을 잇고 달라졌으면 버린다', async () => {
  let sent = null
  const { builder } = await adding({ save: (url, body) => { sent = body; return json(200, { id: 1, holdings: body.holdings, evaluation: null, updated_at: 'x' }) } })
  const store = usePortfolioStore()
  store.applySaved({ id: 1, holdings: HELD_ROWS.map((r) => ({ ...r })), evaluation: { assets: [] } })
  assert.ok(builder.isFor(1))
  store.currentId = 1
  assert.equal(await builder.settle(), true)
  const a = sent.holdings.find((h) => h.symbol === 'A')
  assert.deepEqual([a.quantity, a.avg_price, a.stop_price], [80, 90_000, 70_000])
  assert.equal(sent.from_proposal, false)
  assert.equal(builder.active, false)

  await builder.start({ seedKrw: 1_000_000, ratios: RATIOS, portfolioId: 1, held: held() })
  store.applySaved({ id: 1, holdings: HELD_ROWS.slice(0, 2), evaluation: { assets: [] } })
  assert.equal(builder.active, false)
})

// 평소 트리맵의 빈 칸(명세서 5.3): 주식 800만 가운데 200만을 줄여 빈 칸이 생긴 편집 표
const SAVED = { id: 1, holdings: HELD_ROWS.map((r) => ({ ...r })), evaluation: { assets: [
  { market: 'kr', symbol: 'A', quantity: 80, value_krw: 8_000_000 }, { market: 'kr', symbol: '114260', quantity: 20, value_krw: 1_000_000 }, { cash_currency: 'KRW', quantity: 1_000_000, value_krw: 1_000_000 },
] }, updated_at: 'x' }
const shrunk = async (options) => {
  const f = fresh(options)
  const store = usePortfolioStore()
  store.applySaved(SAVED)
  store.currentId = 1
  store.resize('kr:A', 60, { quantity: 80, cash: 1_000_000, price: 100_000 })
  assert.equal(await store.openSlot(), true)
  return { ...f, store }
}
const rowQty = (s) => Object.fromEntries(s.rows.map((r) => [r.key, Number(r.quantity)]))

test('빈 칸: 빈 칸 금액만 예산이 되고, 돌아오면 고치던 표에 담은 종목이 들어가며 총액이 그대로다', async () => {
  const { builder, store } = await shrunk()
  assert.deepEqual([builder.budget.stock, builder.starterBonds.length], [2_000_000, 0])
  assert.equal(total(builder), 10_000_000)
  builder.addItem(quote('N', 50_000), 30)
  builder.addItem(quote('A', 100_000), 2)
  assert.equal(total(builder), 10_000_000)
  // 주 화면이 열리며 저장본으로 표를 덮은 뒤 돌려받는다
  store.applySaved(SAVED)
  assert.ok(builder.back)
  await store.takeSlot()
  assert.deepEqual(rowQty(store), { 'kr:A': 62, 'kr:114260': 20, 'cash:KRW': 1_300_000, 'kr:N': 30 })
  assert.equal(store.freedKrw, 300_000)
  assert.equal(store.rows[0].avg_price, 90_000)
  assert.deepEqual([store.dirty, builder.active], [true, false])
  store.revert()
  assert.deepEqual(rowQty(store), { 'kr:A': 80, 'kr:114260': 20, 'cash:KRW': 1_000_000 })
})

test('빈 칸: 담지 않고 돌아와도 고치던 표가 남고, 그사이 저장본이 바뀌었으면 버린다', async () => {
  const { builder, store } = await shrunk()
  store.applySaved(SAVED)
  await store.takeSlot()
  assert.deepEqual([rowQty(store)['kr:A'], store.freedKrw], [60, 2_000_000])
  await store.openSlot()
  store.applySaved({ ...SAVED, holdings: SAVED.holdings.slice(0, 2) })
  assert.equal(builder.active, false)
  await store.takeSlot()
  assert.deepEqual(rowQty(store), { 'kr:A': 80, 'kr:114260': 20 })
})

test('빈 칸: 종목 탭에서 나가며 저장하면 고친 비중과 담은 종목이 함께 저장된다', async () => {
  let sent = null
  const { builder } = await shrunk({ save: (url, body) => { sent = body; return json(200, { id: 1, holdings: body.holdings, evaluation: null, updated_at: 'x' }) } })
  builder.addItem(quote('N', 50_000), 30)
  assert.equal(await builder.settle(), true)
  assert.deepEqual(sent.holdings.map((h) => [h.symbol ?? h.cash_currency, h.quantity]), [['A', 60], ['114260', 20], ['KRW', 1_500_000], ['N', 30]])
})
