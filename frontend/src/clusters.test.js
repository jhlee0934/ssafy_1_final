import test from 'node:test'
import assert from 'node:assert/strict'
import { clusterMap, findCluster, hazeSpots, heldKeys, memberSpots, heldByCluster, heldClusters, heldStatus, memberRows, shouldLoadHoldings } from './clusters.js'

const dist = (a, b) => Math.hypot(a.x - b.x, a.y - b.y)

const TREE = {
  as_of: '2026-12-04',
  parents: [{
    id: 'gp-1', name: '반도체 · 삼성전자', size: 43,
    children: [
      { id: 'g-3', name: '반도체 · 삼성전자', size: 40, score: 50, score_n: 3,
        members: [{ market: 'kr', symbol: '005930', name: '삼성전자', role: 'hub' }, { market: 'us', symbol: 'MU', name: 'Micron', role: 'core' }] },
      { id: 'g-5', name: '인터넷 · NAVER', size: 3, score: null, score_n: 0, members: [] },
    ],
  }],
  fallback: [],
}

test('heldByCluster handles null result', () => {
  assert.equal(heldByCluster(null).size, 0)
})

test('heldByCluster groups stock assets and skips cash', () => {
  const result = {
    assets: [{ market: 'kr', symbol: '005930', name: '삼성전자', cluster_id: 'g-3' }, { cash_currency: 'KRW', cluster_id: 'asset-cash' }],
    clusters: [{ cluster_id: 'g-3', risk_share: 0.58 }, { cluster_id: 'asset-cash', risk_share: 0 }],
  }
  const h = heldByCluster(result)
  assert.deepEqual([...h.keys()], ['g-3'])
  assert.equal(h.get('g-3').riskShare, 0.58)
  assert.deepEqual(h.get('g-3').assets, [{ market: 'kr', symbol: '005930', name: '삼성전자' }])
})

const child = (id, size, extra = {}) => ({ id, name: id, size, score: 50, hub: null, members: [], links: [], near: [], ...extra })
const flat = (...children) => ({ parents: [{ id: 'gp-1', name: '상위', size: 0, children }], fallback: [] })
const byId = (map) => Object.fromEntries(map.clusters.map((c) => [c.id, c]))

test('clusterMap puts the largest cluster at the center and keeps circles apart', () => {
  const tree = flat(child('a', 9), child('b', 100), child('c', 16), child('d', 25), child('e', 4), child('f', 36))
  const map = clusterMap(tree)
  const c = byId(map)
  assert.deepEqual([c.b.x, c.b.y], [0, 0])
  for (const p of map.clusters) {
    for (const q of map.clusters) {
      if (p.id < q.id) assert.ok(dist(p, q) >= p.r + q.r - 1e-9, `${p.id}-${q.id}`)
    }
    assert.ok(p.x - p.r >= map.minX - 1e-9 && p.x + p.r <= map.maxX + 1e-9 && p.y - p.r >= map.minY - 1e-9 && p.y + p.r <= map.maxY + 1e-9)
  }
  assert.ok(Math.abs(c.b.r ** 2 / c.a.r ** 2 - 100 / 9) < 1e-9)
})

test('clusterMap places similar clusters next to each other', () => {
  // e는 g와만 비슷하다. 비슷함을 모르면 e는 g와 떨어진 곳(가운데 가까운 빈자리)에 놓인다
  const sizes = { b: 100, c: 81, d: 64, f: 64, g: 49, h: 49, a: 36, e: 25 }
  const tree = (near) => flat(...Object.entries(sizes).map(([id, s]) => child(id, s, near && 'eg'.includes(id)
    ? { near: [{ id: id === 'e' ? 'g' : 'e', corr: 0.4 }] } : {})))
  const gap = (map) => { const c = byId(map); return dist(c.e, c.g) - c.e.r - c.g.r }
  assert.ok(gap(clusterMap(tree(true))) <= 1)
  assert.ok(gap(clusterMap(tree(false))) > 5)
})

test('clusterMap: 상관이 높은 쌍일수록 사이가 좁다(불규칙 간격)', () => {
  // a·b는 상관 0.5, a·c는 0.1, 나머지는 near에 없다
  const tree = flat(child('a', 64, { near: [{ id: 'b', corr: 0.5 }, { id: 'c', corr: 0.1 }] }), child('b', 49), child('c', 49), child('d', 49))
  const c = byId(clusterMap(tree))
  const gap = (p, q) => dist(p, q) - p.r - q.r
  assert.ok(gap(c.a, c.b) < 1)
  assert.ok(gap(c.a, c.c) > gap(c.a, c.b) + 5)
  assert.ok(gap(c.a, c.d) >= 15)
})

const CAPS = [9e14, 4e14, 2e14, 1.2e14, 9e13, null]
const MEMBERS = CAPS.map((cap, i) => ({ market: 'kr', symbol: `S${i}`, name: `종목${i}`, role: i ? 'core' : 'hub', fit: 0.4, cap }))

test('memberSpots sizes member dots by market cap and keeps them inside the circle', () => {
  const a = byId(clusterMap(flat(child('a', 50, { members: MEMBERS, links: [{ a: 0, b: 3, corr: 0.6 }] })))).a
  const spots = memberSpots(a)
  assert.equal(memberSpots(a), spots)  // 같은 원이면 다시 계산하지 않는다
  assert.equal(spots.length, 6)
  assert.deepEqual(spots.map((m) => m.symbol), MEMBERS.map((m) => m.symbol))
  for (let i = 1; i < 5; i++) assert.ok(spots[i - 1].r > spots[i].r)
  assert.ok(spots[5].r < spots[4].r)  // 시가총액이 없으면 가장 작은 크기
  for (const m of spots) assert.ok(dist(m, a) + m.r <= a.r + 1e-9, m.symbol)
  for (let i = 0; i < 6; i++) {
    for (let j = i + 1; j < 6; j++) assert.ok(dist(spots[i], spots[j]) >= spots[i].r + spots[j].r - 1e-6, `${i}-${j}`)
  }
  assert.deepEqual(a.links, [{ a: 0, b: 3, corr: 0.6 }])
  assert.equal(a.grade, 3)
})

test('memberSpots puts a lone member at the center', () => {
  const a = byId(clusterMap(flat(child('a', 2, { members: MEMBERS.slice(0, 1) })))).a
  assert.deepEqual([memberSpots(a)[0].x, memberSpots(a)[0].y], [a.x, a.y])
})

test('hazeSpots: 종목마다 원 안의 점 하나, 같은 원이면 다시 계산하지 않는다', () => {
  const a = byId(clusterMap(flat(child('a', 50, { members: MEMBERS })))).a
  const h = hazeSpots(a)
  assert.equal(hazeSpots(a), h)
  assert.equal(h.length, MEMBERS.length)
  for (const s of h) assert.ok(Math.hypot(s.x - a.x, s.y - a.y) + s.r <= a.r + 1e-9)
  assert.ok(h[0].r > h[h.length - 1].r)
})

test('clusterMap is null without clusters', () => {
  assert.equal(clusterMap({ parents: [], fallback: [] }), null)
})

test('heldKeys lists my stocks per cluster', () => {
  const held = new Map([['a', { riskShare: 0.2, assets: [{ market: 'kr', symbol: 'S2' }] }], ['b', { riskShare: null }]])
  assert.deepEqual(heldKeys(held), new Map([['a', new Set(['kr:S2'])], ['b', new Set()]]))
})

test('memberSpots pulls linked members together', () => {
  const links = [{ a: 1, b: 4, corr: 0.7 }, { a: 2, b: 5, corr: 0.7 }]
  const s = memberSpots(byId(clusterMap(flat(child('a', 50, { members: MEMBERS, links })))).a)
  const a = { r: Math.sqrt(50) }
  const gap = (i, j) => dist(s[i], s[j]) - s[i].r - s[j].r
  // 이은 쌍은 가까이 붙고(모든 종목을 조금씩 밀어내서 딱 맞닿지는 않는다), 잇지 않은 쌍은 그보다 떨어져 있다
  assert.ok(gap(1, 4) < 0.2 * a.r && gap(2, 5) < 0.2 * a.r)
  assert.ok(gap(1, 4) < gap(1, 5) && gap(2, 5) < gap(2, 4))
})

test('findCluster returns null for unknown id', () => {
  assert.equal(findCluster(TREE, 'g-999'), null)
  assert.equal(findCluster(TREE, 'gp-1'), null)
  assert.equal(findCluster(TREE, null), null)
  assert.equal(findCluster(TREE, 'g-5').parent.id, 'gp-1')
})

test('heldClusters skips ids missing from tree', () => {
  const held = new Map([['g-3', { riskShare: 0.2, assets: [] }], ['kr-sector-금융', { riskShare: 0.5, assets: [] }], ['g-5', { riskShare: 0.3, assets: [] }]])
  assert.deepEqual(heldClusters(TREE, held).map((c) => [c.id, c.riskShare]), [['g-5', 0.3], ['g-3', 0.2]])
})

test('memberRows keeps held assets outside top members', () => {
  const entry = { riskShare: 0.3, assets: [{ market: 'kr', symbol: '005930', name: '삼성전자' }, { market: 'kr', symbol: '000660', name: 'SK하이닉스' }] }
  const { members, others } = memberRows(findCluster(TREE, 'g-3').child, entry)
  assert.deepEqual(members.map((m) => [m.symbol, m.held]), [['005930', true], ['MU', false]])
  assert.deepEqual(others.map((o) => o.symbol), ['000660'])
})

test('memberRows without held entry', () => {
  const { members, others } = memberRows(findCluster(TREE, 'g-3').child, undefined)
  assert.ok(members.every((m) => !m.held))
  assert.deepEqual(others, [])
})

test('shouldLoadHoldings reloads unless the table has unsaved edits', () => {
  // 종목 대시보드를 먼저 열면 currentId만 있고 result가 비어 있다. 저장본과 같은 표면 다시 받아도 잃는 것이 없다
  assert.equal(shouldLoadHoldings({ email: 'a@x' }, false), true)
  assert.equal(shouldLoadHoldings({ email: 'a@x' }, true), false)
  assert.equal(shouldLoadHoldings(null, false), false)
})

test('heldStatus does not claim no holdings while loading or after an error', () => {
  const chip = [{ id: 'g-3' }]
  assert.equal(heldStatus({ loading: true, error: null, result: null }, []), 'loading')
  assert.equal(heldStatus({ loading: false, error: '평가 실패', result: null }, []), 'error')
  assert.equal(heldStatus({ loading: false, error: null, result: { assets: [] } }, []), 'none')
  assert.equal(heldStatus({ loading: false, error: null, result: null }, []), 'none')
  assert.equal(heldStatus({ loading: false, error: null, result: { assets: [] } }, chip), 'list')
})
