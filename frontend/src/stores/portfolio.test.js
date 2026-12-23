import test from 'node:test'
import assert from 'node:assert/strict'
import { createPinia, setActivePinia } from 'pinia'
import { SAVE_BLOCKED, SAVE_STALE } from '../copy.js'
import { useBuilderStore } from './builder.js'
import { usePortfolioStore } from './portfolio.js'

const json = (status, body) => ({ ok: status < 400, status, text: async () => JSON.stringify(body) })
const stock = (symbol, quantity) => ({ market: 'kr', symbol, name: symbol, currency: 'KRW', is_etf: false, asset_class: 'equity', quantity })

function fresh(fetchImpl) {
  globalThis.document = { cookie: 'csrftoken=t' }
  globalThis.fetch = fetchImpl
  setActivePinia(createPinia())
  return usePortfolioStore()
}

test('행 오류로 계산이 실패하면 이전 결과를 지운다(표와 다른 숫자를 보이지 않는다)', async () => {
  let reply = json(200, { assets: [], warnings: [] })
  const store = fresh(async () => reply)
  store.add(stock('005930', '10'))
  await store.evaluateNow()
  assert.ok(store.result)
  store.add(stock('000660', '1'))
  reply = json(400, { detail: 'x', fields: { holdings: [{}, { symbol: ['시세가 없습니다.'] }] } })
  await store.evaluateNow()
  assert.equal(store.result, null)
  assert.deepEqual(store.rowErrors['kr:000660'].symbol, ['시세가 없습니다.'])
})

test('저장 중에 행을 지워도 저장 오류는 보낸 행에 붙는다', async () => {
  let release
  const store = fresh(() => new Promise((r) => { release = r }))
  for (const s of ['000001', '000002', '000003']) store.add(stock(s, '1'))
  const saving = store.save()
  await new Promise((r) => setTimeout(r, 0))
  store.remove('kr:000001')
  release(json(400, { detail: 'x', fields: { holdings: [{}, {}, { symbol: ['없는 종목입니다.'] }] } }))
  await saving
  assert.deepEqual(Object.keys(store.rowErrors), ['kr:000003'])
})

test('저장 응답을 기다리는 동안 고친 입력은 응답에 덮이지 않는다', async () => {
  let release
  let calls = 0
  const store = fresh(() => (++calls === 1 ? new Promise((r) => { release = r }) : Promise.resolve(json(200, { assets: [], warnings: [] }))))
  store.add(stock('000001', '10'))
  const saving = store.save()
  await new Promise((r) => setTimeout(r, 0))
  store.update('kr:000001', { quantity: '20' })
  release(json(200, { holdings: [stock('000001', '10')], evaluation: { assets: [], warnings: [] }, updated_at: '2026-12-03T00:00:00Z' }))
  await saving
  assert.equal(store.rows[0].quantity, '20')
  assert.equal(store.saved[0].quantity, '10')
  assert.equal(store.dirty, true)
})

test('새로 만든 스토어의 디바운스 재계산은 그 스토어의 행을 보낸다', async () => {
  const first = fresh(async () => json(200, { assets: [], warnings: [] }))
  first.add(stock('000001', '1'))
  const bodies = []
  const second = fresh(async (url, init) => { bodies.push(init.body); return json(200, { assets: [], warnings: [] }) })
  second.add(stock('000002', '1'))
  await new Promise((r) => setTimeout(r, 600))
  assert.equal(bodies.length, 1)
  assert.match(bodies[0], /000002/)
})

test('넣어 보기로 담은 종목은 주 화면을 열어 불러온 뒤에도 남는다', async () => {
  const store = fresh(async (url) => (url.endsWith('/portfolios') ? json(200, [])
    : json(200, { holdings: [stock('005930', '1')], evaluation: { assets: [], warnings: [] }, updated_at: 'x' })))
  store.queueAdd(stock('005930', ''))
  store.queueAdd(stock('000660', ''))
  // 첫 종목의 키를 돌려준다. 이미 있던 종목이어도 그 키다(주 화면이 그 행을 서랍에서 연다)
  assert.equal(await store.load(), 'kr:005930')
  assert.deepEqual(store.rows.map((r) => r.key), ['kr:005930', 'kr:000660'])
  assert.deepEqual(store.pending, [])
  assert.equal(store.dirty, true)
})

test('조정안: 요청 본문은 evaluate와 같고, 반영하면 수량만 바뀌고 저장에 from_proposal이 실린다', async () => {
  const sent = []
  const store = fresh(async (url, init) => {
    sent.push([url, JSON.parse(init.body ?? 'null')])
    if (url.endsWith('/portfolio/proposal')) return json(200, { steps: ['rebalance'], unresolved: false, remaining: [], assets: [
      { market: 'kr', symbol: '005930', quantity_before: 10, quantity_after: 6 },
      { cash_currency: 'KRW', quantity_before: 0, quantity_after: 400000 },
    ] })
    if (init.method === 'PUT') return json(200, { id: 1, name: '기본 포트폴리오', holdings: [], evaluation: null, updated_at: null })
    if (url.endsWith('/portfolios')) return json(200, [{ id: 1, name: '기본 포트폴리오' }])
    return json(200, { assets: [], warnings: [] })
  })
  store.add(stock('005930', '10'))
  await store.propose()
  assert.deepEqual(sent.at(-1), ['/api/portfolio/proposal', { holdings: [{ market: 'kr', symbol: '005930', quantity: 10 }], fill_mode: 'auto' }])
  assert.equal(store.proposal.steps[0], 'rebalance')
  store.applyProposal()
  assert.deepEqual(store.rows.map((r) => [r.key, r.quantity]), [['kr:005930', '6'], ['cash:KRW', '400000']])
  assert.equal(store.proposal, null)
  assert.equal(store.fromProposal, true)
  await store.save()
  assert.equal(sent.find(([, body]) => body && 'from_proposal' in body)[1].from_proposal, true)
  assert.equal(store.fromProposal, false)
})

test('이대로 저장: 0이 된 행은 지우고 바로 from_proposal로 저장한다', async () => {
  const sent = []
  const store = fresh(async (url, init) => {
    sent.push([url, JSON.parse(init.body ?? 'null')])
    if (url.endsWith('/portfolio/proposal')) return json(200, { steps: ['allocation'], unresolved: false, remaining: [], assets: [
      { market: 'kr', symbol: '005930', quantity_before: 10, quantity_after: 0 },
      { market: 'kr', symbol: '000660', quantity_before: 1, quantity_after: 3 },
    ] })
    if (init.method === 'PUT') return json(200, { id: 1, name: '기본 포트폴리오', holdings: [], evaluation: null, updated_at: null })
    if (url.endsWith('/portfolios')) return json(200, [{ id: 1, name: '기본 포트폴리오' }])
    return json(200, { assets: [], warnings: [] })
  })
  store.add(stock('005930', '10'))
  store.add(stock('000660', '1'))
  await store.propose()
  await store.applyProposalAndSave()
  const put = sent.find(([, body]) => body && 'from_proposal' in body)[1]
  assert.deepEqual(put.holdings.map((h) => [h.symbol, h.quantity]), [['000660', 3]])
  assert.equal(put.from_proposal, true)
})

function memoryStorage(init = {}) {
  const m = new Map(Object.entries(init))
  return { getItem: (k) => (m.has(k) ? m.get(k) : null), setItem: (k, v) => m.set(k, String(v)), removeItem: (k) => m.delete(k) }
}

function proposalStore(t, bodies, stored = {}) {
  globalThis.localStorage = memoryStorage(stored)
  // 실패해도 다음 테스트로 새지 않게 끝나면 지운다
  t.after(() => { delete globalThis.localStorage })
  const store = fresh(async (url, init) => {
    if (url.includes('/proposal')) { bodies.push(JSON.parse(init.body)); return json(200, { steps: [], unresolved: false, remaining: [], assets: [], cards: [], fill_mode: 'core' }) }
    return json(200, { assets: [], warnings: [] })
  })
  store.add(stock('005930', '10'))
  return store
}

test('채우기 모드를 고르지 않았으면 auto로 보낸다', async (t) => {
  const bodies = []
  const store = proposalStore(t, bodies)
  await store.propose()
  assert.equal(bodies.at(-1).fill_mode, 'auto')
})

test('setFillMode는 고른 모드를 저장하고 고른 카드 없이 다시 부른다', async (t) => {
  const bodies = []
  const store = proposalStore(t, bodies)
  store.proposalCards = [{ market: 'kr', symbol: 'C1' }]
  await store.setFillMode('core')
  assert.equal(globalThis.localStorage.getItem('proposal.fillMode'), 'core')
  assert.equal(bodies.at(-1).fill_mode, 'core')
  assert.equal('cards' in bodies.at(-1), false)
})

test('저장된 채우기 모드가 core·hybrid가 아니면 쓰지 않는다', (t) => {
  const store = proposalStore(t, [], { 'proposal.fillMode': 'stock' })
  assert.equal(store.fillMode, null)
})

test('stale proposal: 요청 중 표를 고치면 늦게 온 조정안은 버린다', async () => {
  let release
  const store = fresh((url) => (url.endsWith('/proposal') ? new Promise((r) => { release = r }) : json(200, { assets: [], warnings: [] })))
  store.add(stock('005930', '10'))
  const p = store.propose()
  await new Promise((r) => setTimeout(r, 0))
  store.update('kr:005930', { quantity: '20' })
  release(json(200, { steps: [], unresolved: false, remaining: [], assets: [] }))
  await p
  assert.equal(store.proposal, null)
  assert.equal(store.proposing, false)
})

test('조정안 오류(503)는 proposalError에 두고 evaluate 결과는 건드리지 않는다', async () => {
  const store = fresh(async (url) => (url.endsWith('/proposal') ? json(503, { detail: '배치 결과가 아직 없습니다.' }) : json(200, { assets: [], warnings: [] })))
  store.add(stock('005930', '10'))
  await store.evaluateNow()
  await store.propose()
  assert.equal(store.proposalError, '배치 결과가 아직 없습니다.')
  assert.ok(store.result)
})

test('load로 표가 저장본으로 바뀌면 이전 조정안을 지운다', async () => {
  const store = fresh(async (url, init) => {
    if (url.endsWith('/proposal')) return json(200, { steps: ['rebalance'], unresolved: false, remaining: [], assets: [] })
    if (url.endsWith('/portfolios')) return json(200, [])
    if (url.endsWith('/api/portfolio') && (init.method ?? 'GET') === 'GET') return json(200, { holdings: [stock('005930', 10)], evaluation: { assets: [], warnings: [] }, updated_at: null })
    return json(200, { assets: [], warnings: [] })
  })
  store.add(stock('005930', '50'))
  await store.propose()
  assert.ok(store.proposal)
  await store.load()
  assert.equal(store.proposal, null)
})

test('CSV로 표를 바꿔 끼우면 from_proposal 표시를 끈다', () => {
  const store = fresh(async () => json(200, { assets: [], warnings: [] }))
  store.fromProposal = true
  store.replaceRows([stock('005930', 1)])
  assert.equal(store.fromProposal, false)
})

test('수량이 0인 행은 지워야 저장된다는 오류를 띄운다', async () => {
  const store = fresh(async () => json(200, { assets: [], warnings: [] }))
  store.add(stock('005930', '0'))
  store.add(stock('000660', ''))
  await store.evaluateNow()
  assert.deepEqual(store.rowErrors['kr:005930'].quantity, ['수량이 0인 행은 지워야 저장할 수 있습니다.'])
  assert.deepEqual(store.rowErrors['kr:000660'].quantity, ['수량을 넣어 주세요.'])
})

const saved = (id, holdings = []) => ({ id, name: `p${id}`, holdings, evaluation: null, updated_at: 't' })

test('포트폴리오를 고르면 그 id로 불러오고 저장·조정안도 같은 id로 보낸다', async () => {
  const urls = []
  const store = fresh(async (url, init) => {
    urls.push(`${init?.method ?? 'GET'} ${url}`)
    if (url.endsWith('/portfolios')) return json(200, [{ id: 1, name: '연금' }, { id: 2, name: '여윳돈' }])
    if (url.includes('/proposal')) return json(200, { steps: [], unresolved: false, remaining: [], assets: [] })
    if (url.startsWith('/api/portfolio?') || url === '/api/portfolio') return json(200, saved(url.endsWith('=2') ? 2 : 1))
    return json(200, { assets: [], warnings: [] })
  })
  await store.load(2)
  assert.equal(store.currentId, 2)
  assert.equal(store.current.name, '여윳돈')
  store.add(stock('005930', '1'))
  await store.propose()
  await store.save()
  assert.ok(urls.includes('POST /api/portfolio/proposal?portfolio=2'))
  assert.ok(urls.includes('PUT /api/portfolio?portfolio=2'))
})

test('기억해 둔 포트폴리오가 지워졌으면(404) 첫 포트폴리오를 불러온다', async () => {
  const store = fresh(async (url) => {
    if (url.endsWith('/portfolios')) return json(200, [{ id: 1, name: '기본 포트폴리오' }])
    if (url.endsWith('?portfolio=9')) return json(404, { detail: '포트폴리오가 없습니다.' })
    return json(200, saved(1))
  })
  await store.load(9)
  assert.equal(store.currentId, 1)
  assert.equal(store.error, null)
})

test('포트폴리오가 없을 때 저장하면 서버가 만든 기본 포트폴리오를 고른다', async () => {
  let made = false
  const store = fresh(async (url, init) => {
    if (url.endsWith('/portfolios')) return json(200, made ? [{ id: 5, name: '기본 포트폴리오' }] : [])
    if (init?.method === 'PUT') { made = true; return json(200, saved(5, [stock('005930', 1)])) }
    if (url === '/api/portfolio') return json(200, { id: null, name: null, holdings: [], evaluation: null, updated_at: null })
    return json(200, { assets: [], warnings: [] })
  })
  await store.load()
  assert.equal(store.currentId, null)
  store.add(stock('005930', '1'))
  await store.save()
  assert.equal(store.currentId, 5)
  assert.deepEqual(store.portfolios.map((p) => p.id), [5])
})

test('지우면 첫 포트폴리오로 돌아간다', async () => {
  const urls = []
  let list = [{ id: 1, name: 'a' }, { id: 2, name: 'b' }]
  const store = fresh(async (url, init) => {
    urls.push(`${init?.method ?? 'GET'} ${url}`)
    if (init?.method === 'DELETE') { list = list.filter((p) => p.id !== 2); return { ok: true, status: 204, text: async () => '' } }
    if (url.endsWith('/portfolios')) return json(200, list)
    return json(200, saved(url.endsWith('=2') ? 2 : 1))
  })
  await store.load(2)
  await store.deletePortfolio()
  assert.ok(urls.includes('DELETE /api/portfolios/2'))
  assert.equal(urls.at(-2), 'GET /api/portfolio')
  assert.equal(store.currentId, 1)
})

test('loadList: 기억해 둔 포트폴리오가 목록에 있으면 그것을, 없으면 첫 포트폴리오를 고른다(표는 그대로)', async () => {
  const store = fresh(async () => json(200, [{ id: 3, name: 'a' }, { id: 4, name: 'b' }]))
  store.add(stock('005930', '1'))
  await store.loadList()
  assert.equal(store.currentId, 3)
  store.currentId = 4
  await store.loadList()
  assert.equal(store.currentId, 4)
  assert.equal(store.rows.length, 1)
})

test('loadList(true): 표를 보이는 중이면 보던 포트폴리오가 지워졌어도 저장 대상을 옮기지 않는다', async () => {
  const puts = []
  let gone = false
  const store = fresh(async (url, init) => {
    if (init?.method === 'PUT') { puts.push(url); return json(404, { detail: 'x' }) }
    if (url.endsWith('/portfolios')) return json(200, gone ? [{ id: 3, name: 'a' }] : [{ id: 3, name: 'a' }, { id: 9, name: 'b' }])
    return json(200, { id: 9, holdings: [], evaluation: { assets: [], warnings: [] } })
  })
  await store.load(9)
  store.add(stock('005930', '1'))
  // 다른 기기에서 9를 지웠다
  gone = true
  await store.loadList(true)
  assert.equal(store.currentId, 9)
  assert.equal(store.portfolios.length, 1)
  // 화면의 표는 9의 것이다. 목록의 첫 포트폴리오(3)에 저장되면 안 된다
  await store.save()
  assert.equal(puts.length, 1)
  assert.match(puts[0], /[?&]portfolio=9$/)
  // 저장하지 못한 까닭이 화면에 남는다(서랍이 이것을 보고 닫힌다)
  assert.ok(store.error)
  assert.equal(store.dirty, true)
})

test('다른 포트폴리오를 고른 뒤 표 받기가 실패하면 앞 표를 그 포트폴리오에 저장하지 않는다', async () => {
  const puts = []
  let failLoad = false
  const store = fresh(async (url, init) => {
    if (init?.method === 'PUT') { puts.push(url); return json(200, { id: 2, holdings: [], evaluation: null }) }
    if (url.endsWith('/portfolios')) return json(200, [{ id: 1, name: 'a' }, { id: 2, name: 'b' }])
    if (failLoad) return json(502, { detail: 'x' })
    return json(200, { id: 1, holdings: [{ ...stock('005930', '10'), avg_price: null, stop_price: null }], evaluation: { assets: [], warnings: [] } })
  })
  await store.load(1)
  assert.equal(store.rows.length, 1)
  // 다른 화면에서 2번 포트폴리오의 알림을 누른 길: 대상부터 바뀌고 주 화면이 표를 받는다
  store.setCurrent(2)
  failLoad = true
  await store.load()
  assert.equal(store.currentId, 2)
  assert.equal(store.rows.length, 1)
  store.update(store.rows[0].key, { quantity: '11' })
  await store.save()
  assert.deepEqual(puts, [])
  assert.ok(store.error)
  // 다시 받으면 저장할 수 있다
  failLoad = false
  await store.load(1)
  store.update(store.rows[0].key, { quantity: '12' })
  await store.save()
  assert.equal(puts.length, 1)
  assert.match(puts[0], /[?&]portfolio=1$/)
})

const PROPOSAL = (extra = {}) => ({ cards: [], alternatives: [], assets: [], steps: [], remaining: [], risky: [], ...extra })

test('카드를 빼면 남은 카드 목록으로 다시 부르고, 표를 고치면 고른 카드가 사라진다', async () => {
  const bodies = []
  const store = fresh(async (url, init) => {
    if (url.includes('proposal')) bodies.push(JSON.parse(init.body))
    return json(200, url.includes('proposal') ? PROPOSAL({ cards: [{ market: 'us', symbol: 'ED' }, { market: 'kr', symbol: '017670' }] }) : { assets: [], warnings: [] })
  })
  store.add(stock('005930', '10'))
  await store.evaluateNow()
  await store.propose()
  assert.equal(bodies.at(-1).cards, undefined)
  await store.removeCard('us:ED')
  assert.deepEqual(bodies.at(-1).cards, [{ market: 'kr', symbol: '017670' }])
  await store.swapCard('kr:017670', { market: 'us', symbol: 'AGG' })
  assert.deepEqual(bodies.at(-1).cards, [{ market: 'us', symbol: 'AGG' }])
  store.update('kr:005930', { quantity: '11' })
  assert.equal(store.proposalCards, null)
  assert.deepEqual(store.excluded, [])
  assert.equal(store.proposal, null)
})

test('바꾼 카드가 후보에서 빠지면 fields.cards 문장을 띄우고 서버 선택으로 돌린다', async () => {
  let reply = json(200, PROPOSAL({ cards: [{ market: 'us', symbol: 'ED' }] }))
  const store = fresh(async () => reply)
  store.add(stock('005930', '10'))
  await store.evaluateNow()
  await store.propose()
  reply = json(400, { detail: 'x', fields: { cards: [{ symbol: ['지금 후보에 없는 종목입니다.'] }] } })
  await store.swapCard('us:ED', { market: 'kr', symbol: '017670' })
  assert.equal(store.proposalError, '지금 후보에 없는 종목입니다.')
  assert.equal(store.proposalCards, null)
})

test('위험 종목을 빼면 그 행 없이 다시 부르고, 반영하면 표에서도 지운다', async () => {
  const bodies = []
  const store = fresh(async (url, init) => {
    if (url.includes('proposal')) bodies.push(JSON.parse(init.body))
    return json(200, url.includes('proposal')
      ? PROPOSAL({ steps: ['allocation'], assets: [{ market: 'kr', symbol: 'B', quantity_before: 1, quantity_after: 1, diff_krw: 0 },
        { cash_currency: 'KRW', currency: 'KRW', quantity_before: 700000, quantity_after: 700000, diff_krw: 0 }] })
      : { assets: [], warnings: [] })
  })
  store.add(stock('A', '1'))
  store.add(stock('B', '1'))
  await store.evaluateNow()
  store.result = { assets: [{ market: 'kr', symbol: 'A', value_krw: 700000 }], warnings: [] }
  await store.propose()
  await store.exclude('kr:A')
  assert.deepEqual(bodies.at(-1).holdings, [{ market: 'kr', symbol: 'B', quantity: 1 }, { cash_currency: 'KRW', quantity: 700000 }])
  store.applyProposal()
  assert.deepEqual(store.rows.map((r) => r.key), ['kr:B', 'cash:KRW'])
  assert.equal(store.fromProposal, true)
})

test('빼고 다시 보기 요청이 실패하면 뺀 상태를 확정하지 않는다(옛 조정안을 반영해 평가액이 사라지지 않게)', async () => {
  let reply = json(200, PROPOSAL({ steps: ['allocation'], risky: [{ market: 'kr', symbol: 'A', name: 'A', reasons: ['suspended'] }] }))
  const store = fresh(async () => reply)
  store.add(stock('A', '1'))
  await store.evaluateNow()
  store.result = { assets: [{ market: 'kr', symbol: 'A', value_krw: 700000 }], warnings: [] }
  await store.propose()
  const before = store.proposal
  reply = json(429, { detail: '요청이 너무 많습니다.' })
  await store.exclude('kr:A')
  assert.deepEqual(store.excluded, [])
  assert.equal(store.proposal, before)
  assert.equal(store.proposalError, '요청이 너무 많습니다.')
  reply = json(429, { detail: 'x' })
  await store.removeCard('us:ED')
  assert.equal(store.proposalCards, null)
})

test('한 종목의 수량을 트리맵 입력 창에서 지우는 동안에는 직전 결과를 지키고, 창을 닫으면 지운다', async () => {
  const store = fresh(async () => json(200, { assets: [], warnings: [] }))
  store.add(stock('005930', '10'))
  await store.evaluateNow()
  store.setInlineKey('kr:005930')
  store.update('kr:005930', { quantity: '' })
  await store.evaluateNow()
  assert.ok(store.result)
  store.setInlineKey(null)
  assert.equal(store.result, null)
})

test('입력 창을 닫아도 보낼 행이 남아 있으면 결과를 그대로 둔다', async () => {
  const store = fresh(async () => json(200, { assets: [], warnings: [] }))
  store.add(stock('005930', '10'))
  await store.evaluateNow()
  store.setInlineKey('kr:005930')
  store.setInlineKey(null)
  assert.ok(store.result)
})

test('눌러 온 알림 표시는 그 포트폴리오에만 남고 다른 것을 고르면 버린다', () => {
  const store = fresh(async () => json(200, {}))
  store.setCurrent(1)
  // 지금 보는 포트폴리오가 아니면 남기지 않는다(다시 받기가 실패해 앞 포트폴리오가 남은 경우)
  store.markPicked(2, 50)
  assert.equal(store.pickedAlertId, null)
  store.markPicked(1, 50)
  assert.equal(store.pickedAlertId, 50)
  // 같은 포트폴리오를 다시 받아도(load가 setCurrent를 부른다) 남는다
  store.setCurrent(1)
  assert.equal(store.pickedAlertId, 50)
  store.setCurrent(2)
  assert.equal(store.pickedAlertId, null)
  // 되돌아와도 다시 켜지지 않는다
  store.setCurrent(1)
  assert.equal(store.pickedAlertId, null)
})

test('칸 끌기: 원화 현금이 차액을 받고, 0원이면 행을 지우며, 되돌리면 처음 값이다', () => {
  const store = fresh(async () => json(200, { assets: [], warnings: [] }))
  store.add(stock('000001', 2.5))
  store.addCash('KRW')
  store.update('cash:KRW', { quantity: '1,000' })
  const base = { quantity: 2.5, cash: 1000, price: 200.4 }
  const read = () => store.rows.map((r) => [r.key, r.quantity])
  store.resize('kr:000001', 5, base)
  assert.deepEqual(read(), [['kr:000001', 5], ['cash:KRW', 499]])
  store.resize('kr:000001', 2.5, base)
  assert.deepEqual(read(), [['kr:000001', 2.5], ['cash:KRW', 1000]])
  store.resize('kr:000001', 5, { quantity: 2.5, cash: 500, price: 200 })
  assert.deepEqual(read(), [['kr:000001', 5]])
  assert.ok(store.canSave)
  store.resize('kr:000001', 1, { quantity: 5, cash: 0, price: 200 })
  assert.deepEqual(read(), [['kr:000001', 1], ['cash:KRW', 800]])
})

test('칸 버리기: 행을 지우고 평가액을 원화 현금이 받는다', () => {
  const store = fresh(async () => json(200, { assets: [], warnings: [] }))
  store.add(stock('000001', 2))
  store.add(stock('000002', 1))
  store.discard('kr:000001', 1000.4)
  assert.deepEqual(store.rows.map((r) => [r.key, r.quantity]), [['kr:000002', 1], ['cash:KRW', 1000]])
  store.discard('kr:000002', 500)
  assert.deepEqual(store.rows.map((r) => [r.key, r.quantity]), [['cash:KRW', 1500]])
})

test('한 종목 되돌리기: 끌거나 버리며 현금이 주고받은 돈까지 되돌려 총액이 부풀지 않는다', () => {
  const store = fresh(async () => json(200, { assets: [], warnings: [] }))
  store.applySaved({ id: 1, holdings: [stock('000001', 4), stock('000002', 1), { cash_currency: 'KRW', quantity: 500 }], evaluation: { assets: [] }, updated_at: null })
  const read = () => Object.fromEntries(store.rows.map((r) => [r.key, Number(r.quantity)]))
  const start = read()
  const saved = (key) => store.saved.find((r) => r.key === key)
  store.discard('kr:000001', 400)
  assert.equal(read()['cash:KRW'], 900)
  store.restore(saved('kr:000001'))
  assert.deepEqual(read(), start)
  // 두 번 끌고(현금을 다 써 행이 사라짐) 버린 뒤 되살려도 같다
  store.resize('kr:000001', 6, { quantity: 4, cash: 500, price: 100 })
  store.resize('kr:000001', 9, { quantity: 6, cash: 300, price: 100 })
  assert.equal(read()['cash:KRW'], undefined)
  store.discard('kr:000001', 900)
  store.restore(saved('kr:000001'))
  assert.deepEqual(read(), start)
  // 현금을 직접 고쳤으면 그 값을 지킨다
  store.discard('kr:000001', 400)
  store.update('cash:KRW', { quantity: 700 })
  store.restore(saved('kr:000001'))
  assert.deepEqual(read(), { ...start, 'cash:KRW': 700 })
})

const FIXED = [stock('000001', 4), stock('000002', 1), { cash_currency: 'KRW', quantity: 500 }]
const fixed = (reply = async () => json(200, { assets: [], warnings: [] })) => {
  const store = fresh(reply)
  store.applySaved({ id: 1, holdings: FIXED, evaluation: { assets: [] }, updated_at: null })
  return { store, cash: () => Number(store.rows.find((r) => r.key === 'cash:KRW')?.quantity ?? 0) }
}

test('빈 칸: 줄인 주식은 빈 칸으로 남고, 늘리면 빈 칸을 먼저 쓰고, 저장하면 현금이 된다', async () => {
  let sent = null
  const { store, cash } = fixed(async (url, init) => { if (init?.method === 'PUT') { sent = JSON.parse(init.body); return json(200, { id: 1, holdings: sent.holdings, evaluation: null, updated_at: null }) } return json(200, { assets: [], warnings: [] }) })
  store.resize('kr:000001', 1, { quantity: 4, cash: 500, price: 100 })
  assert.deepEqual([store.freedKrw, cash()], [300, 800], '표에는 저장할 모습인 현금으로 둔다')
  store.resize('kr:000002', 3, { quantity: 1, cash: 800, price: 100 })
  assert.deepEqual([store.freedKrw, cash()], [100, 600])
  store.discard('kr:000002', 300)
  assert.equal(store.freedKrw, 400)
  store.currentId = 1
  await store.save()
  assert.equal(sent.holdings.find((h) => h.cash_currency).quantity, 900)
  assert.equal(store.freedKrw, 0)
})

test('현금 칸 끌기: 빈 칸과만 주고받아 표의 현금도 총액도 그대로다', () => {
  const { store, cash } = fixed()
  store.moveCash(200)
  assert.deepEqual([store.freedKrw, cash()], [300, 500])
  store.resize('kr:000001', 1, { quantity: 4, cash: 500, price: 100 })
  assert.deepEqual([store.freedKrw, cash()], [600, 800])
  store.moveCash(800)
  assert.deepEqual([store.freedKrw, cash()], [0, 800])
  assert.equal(store.restore(store.saved.find((r) => r.key === 'kr:000001')), 'kr:000001')
  assert.deepEqual([store.freedKrw, cash()], [0, 500])
})

test('수량 입력·추가: 차액을 원화 현금이 받아 총액이 그대로다', () => {
  const { store, cash } = fixed()
  const base = { quantity: 4, cash: 500, price: 100 }
  for (const [text, left] of [['1', 800], ['', 800], ['-3', 800], ['7', 200], ['4', 500]]) {
    store.typeQuantity('kr:000001', text, base)
    assert.deepEqual([store.rows[0].quantity, cash()], [text, left])
  }
  store.typeQuantity('kr:000001', '1.', base)
  assert.deepEqual([store.rows[0].quantity, cash()], ['1.', 800], '치는 중의 점을 지운 값으로 바꾸지 않는다')
  store.buy(stock('000003'), 2, 100)
  assert.deepEqual([store.freedKrw, cash()], [100, 600])
  store.buy(stock('000002'), 2, 100)
  assert.deepEqual([store.rows.find((r) => r.key === 'kr:000002').quantity, cash()], [2, 500])
})

test('한 종목 되돌리기: A를 줄여 B를 늘렸으면 어느 순서로 되돌려도 총액이 그대로다', () => {
  const store = fresh(async () => json(200, { assets: [], warnings: [] }))
  const read = () => Object.fromEntries(store.rows.map((r) => [r.key, Number(r.quantity)]))
  const total = () => { const q = read(); return ((q['kr:A'] ?? 0) + (q['kr:B'] ?? 0)) * 100 + (q['cash:KRW'] ?? 0) }
  const restore = (key) => store.restore(store.saved.find((r) => r.key === key))
  const shrink = { resize: () => store.resize('kr:A', 1, { quantity: 4, cash: 50, price: 100 }), discard: () => store.discard('kr:A', 400) }
  for (const how of ['resize', 'discard']) {
    for (const order of [['kr:A', 'kr:B'], ['kr:B', 'kr:A']]) {
      store.applySaved({ id: 1, holdings: [stock('A', 4), stock('B', 1), { cash_currency: 'KRW', quantity: 50 }], evaluation: { assets: [] }, updated_at: null })
      const start = read()
      shrink[how]()
      store.resize('kr:B', 4, { quantity: 1, cash: read()['cash:KRW'], price: 100 })
      const before = read()
      if (order[0] === 'kr:A') {
        // B에 쓴 돈이 돌아오기 전이라 막히고 표는 그대로다
        assert.equal(restore('kr:A'), null)
        assert.equal(store.restoreShort, 'kr:A')
        assert.deepEqual(read(), before)
        // 안내 문구가 권하는 다른 길: 전체 되돌리기
        store.revert()
        assert.equal(store.restoreShort, null)
        assert.deepEqual(read(), start)
        shrink[how]()
        store.resize('kr:B', 4, { quantity: 1, cash: read()['cash:KRW'], price: 100 })
      }
      restore('kr:B')
      assert.equal(store.restoreShort, null)
      assert.equal(total(), 550)
      assert.equal(restore('kr:A'), 'kr:A')
      assert.deepEqual(read(), start)
    }
  }
})

test('조정안 트리맵에서 바꾼 수량은 표를 건드리지 않고 다시 평가되며, 이대로 저장에 실린다', async () => {
  const sent = []
  const A = { market: 'kr', symbol: 'A' }
  const evaluation = { total_krw: 1000, sigma_p: 0.2, monthly_avg_loss_krw: 50, clusters: [], warnings: [], assets: [
    { ...A, value_krw: 600, quantity: 6, risk_share: 1 }, { cash_currency: 'KRW', value_krw: 400, quantity: 400, risk_share: 0 }] }
  const store = fresh(async (url, init) => {
    const body = init?.body && JSON.parse(init.body)
    sent.push([url, body])
    if (url.includes('proposal')) return json(200, PROPOSAL({ steps: ['allocation'], allocation: { after: { stock: 0.4, bond: 0, cash: 0.6 } }, after: { sigma_p: 0.1 }, assets: [
      { ...A, asset_class: 'equity', quantity_before: 6, quantity_after: 4, weight_after: 0.4, diff_krw: -200 },
      { cash_currency: 'KRW', quantity_before: 400, quantity_after: 600, weight_after: 0.6, diff_krw: 200 }] }))
    if (body && 'from_proposal' in body) return json(200, { id: null, holdings: body.holdings, evaluation, updated_at: 'x' })
    return json(200, url.includes('evaluate') ? evaluation : [])
  })
  store.add(stock('A', '6'))
  store.addCash('KRW')
  store.update('cash:KRW', { quantity: '400' })
  await store.evaluateNow()
  await store.propose()
  store.editProposalQuantity('kr:A', 5)
  assert.equal(store.rows[0].quantity, '6')
  // 다시 계산하기 전에는 바꾸기 전 지표를 보이지 않는다
  assert.equal(store.proposalNow.after, null)
  await store.evaluateProposal()
  assert.deepEqual(sent.at(-1)[1].holdings, [{ ...A, quantity: 5 }, { cash_currency: 'KRW', quantity: 500 }])
  assert.deepEqual(store.proposalNow.after, { sigma_p: 0.2, monthly_avg_loss_krw: 50, max_risk_share: 1 })
  // 처음 조정안을 보는 동안은 저장도 그쪽이고, 돌아오면 바꾼 수량이 남아 있다
  store.proposalOriginal = true
  assert.equal(store.proposalNow, store.proposal)
  await store.evaluateProposal()
  assert.equal(sent.at(-1)[1].holdings[0].quantity, 5)
  store.proposalOriginal = false
  assert.equal(store.proposalNow.assets[0].quantity_after, 5)
  // 조정안의 수량으로 돌아오면 바꾼 것이 아니다
  store.editProposalQuantity('kr:A', 4)
  assert.equal(store.proposalEdited, false)
  assert.equal(store.proposalNow.after.sigma_p, 0.1)
  store.editProposalQuantity('kr:A', 0)
  await store.applyProposalAndSave()
  assert.deepEqual(sent.find(([, b]) => b && 'from_proposal' in b)[1], { holdings: [{ cash_currency: 'KRW', quantity: 1000 }], from_proposal: true })
  assert.equal(store.proposalEdited, false)
})

test('조정할 것이 없으면 조정안을 띄우지 않고 표시만 남기며, 표를 고치면 사라진다', async () => {
  const store = fresh(async (url) => json(200, url.includes('proposal') ? PROPOSAL({ nothing_to_do: true }) : { assets: [], warnings: [] }))
  store.add(stock('A', '1'))
  await store.propose()
  assert.deepEqual([store.proposal, store.proposalNone], [null, true])
  // 카드를 직접 고르던 중이면 비교 화면을 지킨다
  await store.propose({ cards: [] })
  assert.ok(store.proposal)
  assert.equal(store.proposalNone, false)
  await store.propose({ cards: null })
  store.update('kr:A', { quantity: '2' })
  assert.equal(store.proposalNone, false)
})

test('이대로 저장: 저장을 보내지 못하면 재계산 뒤에도 까닭이 남는다', async () => {
  const puts = []
  const store = fresh(async (url, init) => {
    if (init?.method === 'PUT') puts.push(url)
    return json(200, url.includes('proposal') ? PROPOSAL({ steps: ['allocation'] }) : { assets: [], warnings: [] })
  })
  const settled = () => new Promise((r) => setTimeout(r, 300))
  store.add(stock('A', '6'))
  store.update('kr:A', { avg_price: 'x' })
  await store.propose()
  assert.ok(store.proposal)
  await store.applyProposalAndSave()
  await settled()
  assert.equal(store.error, SAVE_BLOCKED)
  store.update('kr:A', { avg_price: '' })
  await store.propose()
  store.rowsId = 99
  await store.applyProposalAndSave()
  await settled()
  assert.equal(store.error, SAVE_STALE)
  assert.deepEqual(puts, [])
})

test('저장 중에 다시 불러도 PUT은 한 번만 나간다', async () => {
  let release
  const puts = []
  const store = fresh((url, { method } = {}) => {
    if (method === 'PUT') puts.push(url)
    return new Promise((r) => { release = r })
  })
  store.add(stock('005930', '1'))
  const first = store.save()
  await store.save()
  await new Promise((r) => setTimeout(r, 0))
  release(json(200, { id: null, holdings: [stock('005930', 1)], evaluation: { assets: [] }, updated_at: 'x' }))
  await first
  assert.equal(puts.length, 1)
  assert.equal(store.saving, false)
})

test('현금 행이 비었으면 수량이 아니라 금액을 넣으라고 한다', async () => {
  const store = fresh(async () => json(200, { assets: [], warnings: [] }))
  const key = store.addCash('KRW')
  await store.evaluateNow()
  assert.deepEqual(store.rowErrors[key].quantity, ['금액을 넣어 주세요.'])
  store.update(key, { quantity: '0' })
  await store.evaluateNow()
  assert.deepEqual(store.rowErrors[key].quantity, ['금액이 0인 행은 지워야 저장할 수 있습니다.'])
})

test('현금 칸만 끌어 빈 칸을 만들어도 저장본으로 되돌릴 수 있다', () => {
  const store = fresh(async () => json(200, { assets: [], warnings: [] }))
  store.applySaved({ id: null, holdings: [stock('005930', 1), { cash_currency: 'KRW', quantity: 1000 }], evaluation: { assets: [] }, updated_at: 'x' })
  assert.equal(store.canRevert, false)
  store.moveCash(400)
  assert.deepEqual([store.dirty, store.freedKrw, store.canRevert], [false, 600, true])
  store.revert()
  assert.deepEqual([store.freedKrw, store.canRevert], [0, false])
})

test('다른 포트폴리오를 받기 시작하면 하던 구성을 바로 버린다', async () => {
  const store = fresh(() => new Promise(() => {}))
  const builder = useBuilderStore()
  Object.assign(builder, { active: true, portfolioId: 1, seedKrw: 1000 })
  store.load(1)
  assert.equal(builder.active, true)
  store.load(2)
  assert.equal(builder.active, false)
})
