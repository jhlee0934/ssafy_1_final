import test from 'node:test'
import assert from 'node:assert/strict'
import { clusterMap, findCluster, findRegion, leadStyle, mapLayers, mapLevel, openPath, hazeSpots, heldKeys, memberSpots, heldByCluster, heldClusters, heldStatus, memberRows, pickedItems, shouldLoadHoldings, seedUnit, shiftBy, shiftDot, strongLinks, dotLook, warmSpots, keepInside, starField, ballDepth, wrapName } from './clusters.js'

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

const child = (id, size, extra = {}) => ({ id, name: id, size, score: 50, sigma: 0.45, change_1d: 0.01, hub: null, members: [], links: [], near: [], ...extra })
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

test('clusterMap uses near inside a parent that is not the first one', () => {
  // 앞 상위가 있어 하위의 전체 번호와 상위 안 번호가 다를 때도 e·g가 붙어야 한다
  const sizes = { b: 100, c: 81, d: 64, f: 64, g: 49, h: 49, a: 36, e: 25 }
  const kids = Object.entries(sizes).map(([id, s]) => child(id, s, 'eg'.includes(id) ? { near: [{ id: id === 'e' ? 'g' : 'e', corr: 0.4 }] } : {}))
  const tree = { parents: [{ id: 'gp-0', name: '앞', size: 0, children: [child('p', 9), child('q', 4)] }, { id: 'gp-1', name: '뒤', size: 0, children: kids }], fallback: [] }
  const c = byId(clusterMap(tree))
  assert.ok(dist(c.e, c.g) - c.e.r - c.g.r <= 1)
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

// 스타일 2(gs-1: gp-1·gp-2, gs-2: gp-3), 상위 3, 하위 6
const STYLED = {
  styles: [{ id: 'gs-1', name: '성장·기술', size: 0, parents: ['gp-1', 'gp-2'] }, { id: 'gs-2', name: '경기 민감', size: 0, parents: ['gp-3'] }],
  parents: [
    { id: 'gp-1', name: '반도체', size: 0, style: 'gs-1', children: [child('g-1', 100, { near: [{ id: 'g-2', corr: 0.3 }] }), child('g-2', 36)] },
    { id: 'gp-2', name: '소프트웨어', size: 0, style: 'gs-1', children: [child('g-3', 49), child('g-4', 25)] },
    { id: 'gp-3', name: '금융', size: 0, style: 'gs-2', children: [child('g-5', 64), child('g-6', 16, { near: [{ id: 'g-1', corr: 0.2 }] })] },
  ],
  fallback: [],
}
const inside = (a, b) => dist(a, b) + a.r <= b.r + 1e-9

test('clusterMap groups children inside their parent and parents inside their style', () => {
  const map = clusterMap(STYLED)
  const c = byId(map)
  const p = Object.fromEntries(map.parents.map((x) => [x.id, x]))
  const s = Object.fromEntries(map.styles.map((x) => [x.id, x]))
  for (const k of map.clusters) {
    assert.ok(inside(k, p[k.parent]), k.id)
    assert.equal(k.style, p[k.parent].style)
  }
  for (const q of map.parents) assert.ok(inside(q, s[q.style]), q.id)
  for (const a of map.parents) for (const b of map.parents) if (a.id < b.id) assert.ok(dist(a, b) >= a.r + b.r - 1e-9, `${a.id}-${b.id}`)
  for (const a of map.styles) for (const b of map.styles) if (a.id < b.id) assert.ok(dist(a, b) >= a.r + b.r - 1e-9)
  assert.deepEqual(s['gs-1'].parents, ['gp-1', 'gp-2'])
  assert.deepEqual(p['gp-3'].children, ['g-5', 'g-6'])
  assert.equal(s['gs-1'].name, '성장·기술')
  assert.equal(c['g-1'].parent, 'gp-1')
  for (const r of map.styles) assert.ok(r.x - r.r >= map.minX - 1e-9 && r.x + r.r <= map.maxX + 1e-9 && r.y - r.r >= map.minY - 1e-9 && r.y + r.r <= map.maxY + 1e-9)
})

// 스타일마다 상위 하나·하위 하나. sizes는 스타일 크기 순서, near는 [하위 id, 상관] 쌍
const quadTree = (sizes, near = {}) => ({
  styles: sizes.map((_, i) => ({ id: `gs-${i + 1}`, name: `스타일${i + 1}`, size: 0, parents: [`gp-${i + 1}`] })),
  parents: sizes.map((n, i) => ({ id: `gp-${i + 1}`, name: `상위${i + 1}`, size: 0, style: `gs-${i + 1}`,
    children: [child(`g-${i + 1}`, n, { near: (near[`g-${i + 1}`] ?? []).map(([id, corr]) => ({ id, corr })) })] })),
  fallback: [],
})
const quad = (s) => `${Math.sign(s.x)},${Math.sign(s.y)}`

test('clusterMap: 스타일 넷은 사분면에 하나씩, 축을 넘지 않는다', () => {
  const map = clusterMap(quadTree([100, 64, 36, 16]))
  for (const s of map.styles) assert.ok(Math.abs(s.x) >= s.r && Math.abs(s.y) >= s.r, s.id)
  assert.equal(new Set(map.styles.map(quad)).size, 4)
  assert.equal(quad(map.styles.find((s) => s.id === 'gs-1')), '-1,-1')
  assert.deepEqual(clusterMap(quadTree([100, 64, 36, 16])), map)
})

test('clusterMap: 비슷한 스타일끼리 옆 칸, 맞은편에는 덜 비슷한 스타일', () => {
  // 1·3이 비슷하고 2·4가 비슷하다. 크기 순서대로 칸 0~3에 놓으면 두 쌍이 다 맞은편이 된다
  const map = clusterMap(quadTree([100, 64, 36, 16], { 'g-1': [['g-3', 0.3]], 'g-2': [['g-4', 0.3]] }))
  const at = Object.fromEntries(map.styles.map((s) => [s.id, quad(s)]))
  const opposite = (a, b) => at[a].split(',').every((v, i) => v === String(-Number(at[b].split(',')[i])))
  assert.ok(!opposite('gs-1', 'gs-3'))
  assert.ok(!opposite('gs-2', 'gs-4'))
})

test('clusterMap: 스타일 둘은 위쪽 두 칸, 셋은 한 칸을 비운다', () => {
  const two = clusterMap(quadTree([100, 64]))
  assert.deepEqual(two.styles.map(quad), ['-1,-1', '1,-1'])
  const three = clusterMap(quadTree([100, 64, 36]))
  assert.equal(new Set(three.styles.map(quad)).size, 3)
  for (const s of three.styles) assert.ok(Math.abs(s.x) >= s.r && Math.abs(s.y) >= s.r, s.id)
})

test('clusterMap without styles', () => {
  const map = clusterMap({ ...STYLED, styles: [], parents: STYLED.parents.map((x) => ({ ...x, style: null })) })
  assert.deepEqual(map.styles, [])
  assert.equal(map.parents.length, 3)
  for (const k of map.clusters) assert.equal(k.style, null)
})

test('mapLevel steps from style to parent to child as you zoom in', () => {
  assert.equal(mapLevel(1, 1), 'style')
  assert.equal(mapLevel(2, 1), 'parent')
  assert.equal(mapLevel(5, 1), 'child')
})

test('openPath returns the style and parent of the selected cluster', () => {
  const map = clusterMap(STYLED)
  assert.deepEqual(openPath(map, 'g-4'), { style: 'gs-1', parent: 'gp-2' })
  assert.equal(openPath(map, 'g-unknown'), null)
  assert.equal(openPath(map, null), null)
})

const ids = (xs) => xs.map((x) => x.id)

test('mapLayers closes every style at the style level', () => {
  const l = mapLayers(clusterMap(STYLED), 'style', null)
  assert.deepEqual(ids(l.regions).sort(), ['gs-1', 'gs-2'])
  assert.deepEqual(l.regions.map((r) => r.kind), ['style', 'style'])
  assert.deepEqual([...l.regions.find((r) => r.id === 'gs-1').inside].sort(), ['g-1', 'g-2', 'g-3', 'g-4'])
  assert.deepEqual(l.open, [])
  assert.equal(l.closed.length, 6)
  assert.deepEqual(l.frames, [])
})

test('mapLayers shows parents with style frames at the parent level, and every child at the child level', () => {
  const map = clusterMap(STYLED)
  const p = mapLayers(map, 'parent', null)
  assert.deepEqual(ids(p.regions).sort(), ['gp-1', 'gp-2', 'gp-3'])
  assert.deepEqual(p.regions.find((r) => r.id === 'gp-2').inside, ['g-3', 'g-4'])
  assert.deepEqual(ids(p.frames).sort(), ['gs-1', 'gs-2'])
  const c = mapLayers(map, 'child', null)
  assert.deepEqual(c.regions, [])
  assert.equal(c.open.length, 6)
  assert.deepEqual(c.closed, [])
})

test('mapLayers keeps the selected path open at the style level', () => {
  const map = clusterMap(STYLED)
  const l = mapLayers(map, 'style', openPath(map, 'g-4'))
  assert.deepEqual(ids(l.regions).sort(), ['gp-1', 'gs-2'])
  assert.deepEqual(ids(l.open).sort(), ['g-3', 'g-4'])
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
  // 원 색 단계는 변동성 중앙값의 고정 5단계(0.45는 40~50%), 어제 등락은 그대로 싣는다
  assert.equal(a.grade, 3)
  assert.equal(a.change, 0.01)
})

test('memberSpots pins the hub at the center and puts high-fit members nearer', () => {
  // 중심 종목이 목록 가운데에 있어도 가운데에 놓인다. 선이 없으면 대표성(fit) 순으로 해바라기 안쪽부터 자리를 받는다
  const fits = [0.1, 0.9, 0.2, 0.8, 0.3, 0.7, 0.15, 0.85, 0.25, 0.75]
  const members = fits.map((fit, i) => ({ market: 'kr', symbol: `F${i}`, name: `F${i}`, role: i === 4 ? 'hub' : 'core', fit, cap: 1e12 }))
  const a = byId(clusterMap(flat(child('a', 50, { members })))).a
  const spots = memberSpots(a)
  assert.deepEqual([spots[4].x, spots[4].y], [a.x, a.y])
  const near = (list) => list.reduce((s, i) => s + dist(spots[i], a), 0) / list.length
  assert.ok(near([1, 7, 3]) < near([0, 6, 2]))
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

test('hazeSpots: 자리를 계산한 묶음은 확대했을 때와 같은 점을 쓴다', () => {
  const a = byId(clusterMap(flat(child('a', 50, { members: MEMBERS, links: [{ a: 0, b: 3, corr: 0.6 }] })))).a
  const before = hazeSpots(a)
  const spots = memberSpots(a)
  assert.notEqual(before, spots)  // 계산 전에는 해바라기 배치
  assert.equal(hazeSpots(a), spots)
  for (const s of hazeSpots(a)) assert.ok(s.z >= -1 && s.z <= 1)
})

test('warmSpots: 시간이 남은 동안만 계산하고 남은 묶음 수를 준다', () => {
  const map = clusterMap(flat(child('a', 50, { members: MEMBERS }), child('b', 50, { members: MEMBERS })))
  assert.equal(warmSpots(map.clusters, () => 0), 2)
  let calls = 0
  assert.equal(warmSpots(map.clusters, () => (calls++ < 1 ? 1 : 0)), 1)
  assert.equal(warmSpots(map.clusters, () => 1), 0)
  assert.equal(hazeSpots(map.clusters[0]), memberSpots(map.clusters[0]))
})

test('strongLinks: 상관 높은 쌍부터 고리 없이 이어 n−1개를 넘지 않는다', () => {
  const links = [
    { a: 0, b: 1, corr: 0.9 }, { a: 1, b: 2, corr: 0.8 }, { a: 0, b: 2, corr: 0.7 },  // 0-2는 고리를 만든다
    { a: 2, b: 3, corr: 0.4 }, { a: 1, b: 3, corr: 0.5 }, { a: 3, b: 9, corr: 0.95 },  // 9는 종목 수 밖
  ]
  const kept = strongLinks(links, 4)
  assert.deepEqual(kept.map((l) => `${l.a}-${l.b}`), ['0-1', '1-2', '1-3'])
  assert.equal(strongLinks([], 4).length, 0)
  // 원래 목록의 순서를 바꾸지 않는다(배치가 쓴다)
  assert.equal(links[0].corr, 0.9)
  assert.equal(links[3].corr, 0.4)
})

test('dotLook: 먼 점일수록 작고 흐리며, 내 종목은 흐려지지 않는다', () => {
  const far = dotLook(-1)
  const near = dotLook(0.99)
  assert.ok(far.scale < 1 && near.scale > 1 && far.scale >= 0.87 && near.scale <= 1.13)
  assert.ok(far.fade < near.fade && far.fade >= 0.38 && near.fade <= 1)
  assert.equal(far.soft, true)
  assert.equal(near.soft, false)
  // 공 테두리 점은 깊이가 0 근처라 부호만으로 번진 면과 또렷한 면이 갈리지 않는다
  assert.equal(dotLook(-0.1).soft, false)
  assert.equal(dotLook(-0.3).soft, true)
  assert.equal(dotLook(-1, true).fade, 1)
  assert.equal(dotLook(-1, true).soft, false)
  // 광점은 가까울수록 크다
  assert.ok(far.spark < near.spark && far.spark >= 1 && near.spark <= 2)
})

test('clusterMap: 묶음의 선 뼈대(bones)는 받은 선의 최대 신장 트리다', () => {
  const links = [{ a: 0, b: 1, corr: 0.9 }, { a: 1, b: 2, corr: 0.8 }, { a: 0, b: 2, corr: 0.7 }]
  const a = byId(clusterMap(flat(child('a', 50, { members: MEMBERS.slice(0, 3), links })))).a
  assert.equal(a.links.length, 3)
  assert.deepEqual(a.bones.map((l) => `${l.a}-${l.b}`), ['0-1', '1-2'])
})

test('keepInside: 한계 밖으로 나간 점만 같은 방향으로 한계까지 당긴다', () => {
  const o = { x: 10, y: 10 }
  assert.deepEqual(keepInside({ x: 13, y: 14 }, o, 5), { x: 13, y: 14 })  // 거리 5, 그대로
  const p = keepInside({ x: 10, y: 22 }, o, 9.5)
  assert.ok(Math.abs(p.x - 10) < 1e-9 && Math.abs(p.y - 19.5) < 1e-9)
  assert.deepEqual(keepInside(o, o, 3), o)
  // 원 가장자리 점이 바깥쪽 깊이 몫을 최대로 받아도 묶음 원 안에 남는다(리뷰 지적, 실제 트리 863개 중 171개가 나갔다)
  const c = { x: 0, y: 0, r: 100 }
  const view = { tx: 0, ty: 0, k: 1 }
  const edge = { x: 89, y: 0 }
  const moved = shiftDot(edge, 0, 0.1, 0.12 * c.r, view, { x: -2000, y: 0 })
  assert.ok(moved.x > 100)  // 가두기 전에는 밖
  const kept = keepInside(moved, c, 0.95 * c.r - 6)
  assert.ok(Math.hypot(kept.x, kept.y) <= 89 + 1e-9)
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

test('seedUnit: 같은 글자면 같은 값이고 0 이상 1 미만이다', () => {
  assert.equal(seedUnit('kr:005930'), seedUnit('kr:005930'))
  assert.notEqual(seedUnit('kr:005930'), seedUnit('us:005930'))
  assert.notEqual(seedUnit('kr:005930'), seedUnit('kr:005930', 1))
  const vs = Array.from({ length: 200 }, (_, i) => seedUnit(`g-${i}`))
  assert.ok(vs.every((v) => v >= 0 && v < 1))
  // 한쪽으로 쏠리면 모든 묶음이 같은 쪽으로만 움직인다
  const low = vs.filter((v) => v < 0.5).length
  assert.ok(low > 70 && low < 130, `low ${low}`)
})

test('shiftBy: 화면 가운데의 점은 그대로, 가장자리로 갈수록 깊이만큼 벌어진다', () => {
  const view = { tx: 300, ty: 200, k: 2 }
  const center = { x: 500, y: 400 }
  // 지도 (100, 100)은 화면 (500, 400), 곧 가운데다
  assert.deepEqual(shiftBy({ x: 100, y: 100 }, 0.02, view, center), { x: 100, y: 100 })
  // 지도 (350, 100)은 화면 (1000, 400). 가운데에서 500px이니 화면 10px = 지도 5만큼 밖으로
  const near = shiftBy({ x: 350, y: 100 }, 0.02, view, center)
  assert.ok(Math.abs(near.x - 355) < 1e-9)
  assert.equal(near.y, 100)
  // 먼 층(음수)은 가운데 쪽으로
  assert.ok(Math.abs(shiftBy({ x: 350, y: 100 }, -0.02, view, center).x - 345) < 1e-9)
  // 세기 0(움직임 줄이기)이면 원래 자리
  assert.deepEqual(shiftBy({ x: 350, y: 37 }, 0, view, center), { x: 350, y: 37 })
})

test('clusterMap·memberSpots: 깊이와 움직임 주기가 범위 안이고 다시 불러도 같다', () => {
  const secs = (v) => Math.abs(parseFloat(v))
  const map = clusterMap(TREE)
  for (const c of map.clusters) {
    assert.ok(c.z >= -1 && c.z < 1)
    assert.ok(secs(c.idle['--br']) >= 8 && secs(c.idle['--br']) <= 14)
    assert.ok(c.idle['--brd'].startsWith('-') && secs(c.idle['--brd']) <= 14)
  }
  assert.deepEqual(clusterMap(TREE).clusters.map((c) => c.z), map.clusters.map((c) => c.z))
  const c = map.clusters.find((x) => x.id === 'g-3')
  const spots = memberSpots(c)
  assert.equal(spots.length, 2)
  for (const m of spots) {
    assert.ok(m.z >= -1 && m.z <= 1)
    assert.ok(secs(m.idle['--tw']) >= 4 && secs(m.idle['--tw']) <= 9)
    assert.ok(m.idle['--twd'].startsWith('-'))
  }
  assert.notEqual(spots[0].z, spots[1].z)
  assert.equal(memberSpots(c)[0].idle, spots[0].idle)
})

test('shiftDot: 묶음 깊이 이동에 점 몫을 더하고, 점 몫은 cap 길이 안으로 자른다', () => {
  const view = { tx: 300, ty: 200, k: 2 }
  const center = { x: 500, y: 400 }
  // 지도 (350, 100)은 가운데에서 지도 250만큼 오른쪽: 묶음 몫 0.02 × 250 = 5, 점 몫 0.04 × 250 = 10
  const both = shiftDot({ x: 350, y: 100 }, 0.02, 0.04, 100, view, center)
  assert.ok(Math.abs(both.x - 365) < 1e-9)
  assert.equal(both.y, 100)
  // 점 몫만 3으로 잘린다(묶음 몫 5는 그대로)
  assert.ok(Math.abs(shiftDot({ x: 350, y: 100 }, 0.02, 0.04, 3, view, center).x - 358) < 1e-9)
  // 대각선은 길이로 자른다: 점 몫 (25, 25) → 길이 5
  const diag = shiftDot({ x: 350, y: 350 }, 0, 0.1, 5, view, center)
  assert.ok(Math.abs(Math.hypot(diag.x - 350, diag.y - 350) - 5) < 1e-9)
  // 먼 점(음수)도 같은 길이로 자른다
  const far = shiftDot({ x: 350, y: 350 }, 0, -0.1, 5, view, center)
  assert.ok(Math.abs(Math.hypot(far.x - 350, far.y - 350) - 5) < 1e-9)
  // 세기 0(움직임 줄이기)이면 원래 자리
  assert.deepEqual(shiftDot({ x: 350, y: 37 }, 0, 0, 5, view, center), { x: 350, y: 37 })
})

test('고른 소속 종목은 보유 종목을 빼고 목록 순서대로 담을 항목이 된다', () => {
  const members = [
    { market: 'kr', symbol: '005930', name: '삼성전자', role: 'hub', held: false },
    { market: 'us', symbol: 'MU', name: 'Micron', role: 'core', held: false },
    { market: 'kr', symbol: '000660', name: 'SK하이닉스', role: 'core', held: true },
  ]
  assert.deepEqual(pickedItems(members, ['us:MU', 'kr:000660', 'kr:005930']), [
    { market: 'kr', symbol: '005930', name: '삼성전자', currency: 'KRW', is_etf: false, asset_class: 'equity' },
    { market: 'us', symbol: 'MU', name: 'Micron', currency: 'USD', is_etf: false, asset_class: 'equity' },
  ])
  assert.deepEqual(pickedItems(members, []), [])
})

test('starField는 판 넓이에 비례한 별을 늘 같은 자리에 두고 다섯에 하나만 반짝인다', () => {
  const big = starField(1440, 900)
  assert.equal(big.length, 260)
  assert.equal(starField(360, 360).length, 36)
  assert.deepEqual(starField(1440, 900), big)
  big.forEach((s, i) => {
    assert.equal(!!s.tw, i % 5 === 0)
    assert.ok(s.x >= 0 && s.x < 1440 && s.y >= 0 && s.y < 900)
    assert.ok(s.o >= 0.25 && s.o <= 0.9)
  })
})

// 종목 탭 통합(JMC-111)
import { guestSpot, memberIndex, sectorCluster, starFocus } from './clusters.js'

test('sectorCluster: 같은 업종 묶음 가운데 그 시장 종목이 가장 많은 것, 업종이 없으면 null', () => {
  const c = (id, name, kr, us) => ({ id, name, markets: { kr, us } })
  const tree = { parents: [{ children: [c('g-1', '금융 · 반도체·전자홀딩스', 9, 900), c('g-2', '반도체·전자 · A', 40, 10)] }, { children: [c('g-3', '반도체·전자 · B', 5, 80)] }] }
  assert.equal(sectorCluster(tree, 'us', '반도체·전자'), 'g-3')
  assert.equal(sectorCluster(tree, 'kr', '반도체·전자'), 'g-2')
  assert.equal(sectorCluster(tree, 'us', '운송'), null)
  // 이름이 겹치는 업종: '운송'이 '자동차·운송장비'로 가지 않는다
  const ship = { parents: [{ children: [c('g-4', '자동차·운송장비 · 조선', 57, 0), c('g-5', '운송 · 해운', 13, 0)] }] }
  assert.equal(sectorCluster(ship, 'kr', '운송'), 'g-5')
  assert.equal(sectorCluster(tree, 'kr', null), null)
})

test('memberIndex: 트리 대표 종목 → 하위 묶음 id', () => {
  const tree = { parents: [{ id: 'gp-1', children: [{ id: 'g-1', members: [{ market: 'kr', symbol: '005930' }] }, { id: 'g-2', members: [{ market: 'us', symbol: 'NVDA' }] }] }] }
  assert.deepEqual([...memberIndex(tree)], [['kr:005930', 'g-1'], ['us:NVDA', 'g-2']])
})

test('starFocus: 빈자리가 넉넉하면 묶음 중심에서 별 쪽으로 60%만 옮기고, 좁으면 별을 가운데에 두고 이름이 보이는 배율까지 당긴다', () => {
  const c = { x: 10, y: 20, r: 5 }
  const spot = { x: 13, y: 24 }
  const wide = starFocus(c, spot, { w: 1000, h: 800 }, 130)
  assert.deepEqual([wide.x, wide.y, wide.k].map((v) => +v.toFixed(3)), [11.8, 22.4, 70.4])
  const narrow = starFocus(c, spot, { w: 300, h: 250 }, 130)
  assert.deepEqual([narrow.x, narrow.y, narrow.k].map((v) => +v.toFixed(3)), [13, 24, 27.2])
})

test('guestSpot: 대표 종목 밖 소속 종목의 점은 묶음 원 안이고 같은 입력이면 같은 자리다', () => {
  const c = { id: 'g-1', x: 100, y: 50, r: 10, links: [], members: [
    { market: 'kr', symbol: 'A', role: 'hub', fit: 0.5, cap: 100 }, { market: 'kr', symbol: 'B', role: 'core', fit: 0.4, cap: 50 }, { market: 'kr', symbol: 'C', role: 'core', fit: 0.3, cap: 25 }] }
  const near = guestSpot(c, { market: 'kr', symbol: 'Z', role: 'core', fit: 0.5, cap: 10 })
  const far = guestSpot(c, { market: 'kr', symbol: 'Z', role: 'weak', fit: 0.05, cap: 10 })
  const etf = guestSpot(c, { market: 'kr', symbol: 'E', role: 'etf', fit: null, cap: null })
  for (const s of [near, far, etf]) {
    assert.ok(Number.isFinite(s.x) && Number.isFinite(s.y) && s.r > 0)
    assert.ok(Math.hypot(s.x - c.x, s.y - c.y) <= 0.95 * c.r - s.r + 1e-9)
    assert.equal(s.guest, true)
  }
  assert.ok(Math.hypot(near.x - c.x, near.y - c.y) < Math.hypot(far.x - c.x, far.y - c.y))
  assert.deepEqual(guestSpot(c, { market: 'kr', symbol: 'Z', role: 'weak', fit: 0.05, cap: 10 }), far)
})

test('ballDepth: 종목 점을 공 표면에 놓아 테두리는 0, 가운데는 앞이나 뒤 끝이고 중심 종목은 앞이다', () => {
  const core = { market: 'kr', symbol: 'X', role: 'core' }
  // 배치 한계(0.95r)에 닿은 점은 공의 테두리라 깊이가 없다
  assert.equal(ballDepth(core, 95, 0, 100), 0)
  assert.equal(Math.abs(ballDepth(core, 0, 0, 100)), 1)
  assert.equal(ballDepth({ ...core, role: 'hub' }, 0, 0, 100), 1)
  // 절반 거리면 √(1 − 0.5²). 앞뒤는 종목마다 정해져 다시 불러도 같다
  const half = ballDepth(core, 0, 47.5, 100)
  assert.ok(Math.abs(Math.abs(half) - Math.sqrt(0.75)) < 1e-9)
  assert.equal(ballDepth(core, 47.5, 0, 100), half)
  // 앞뒤가 고루 나뉜다
  const signs = Array.from({ length: 200 }, (_, i) => Math.sign(ballDepth({ market: 'kr', symbol: `S${i}` }, 10, 0, 100)))
  const front = signs.filter((v) => v > 0).length
  assert.ok(front > 70 && front < 130)
})

test('memberSpots: 깊이는 묶음 중심에서의 거리를 따른다(가운데 점이 가장자리 점보다 깊이 폭이 크다)', () => {
  const a = byId(clusterMap(flat(child('a', 50, { members: MEMBERS })))).a
  const spots = memberSpots(a)
  for (const m of spots) {
    const rho = Math.min(1, Math.hypot(m.x - a.x, m.y - a.y) / (0.95 * a.r))
    assert.ok(Math.abs(Math.abs(m.z) - Math.sqrt(1 - rho * rho)) < 1e-9)
  }
  assert.equal(spots[0].z, 1)  // 중심 종목은 가운데이고 앞
})

test('영역 이름은 띄어쓰기와 업종 사이에서 세 줄까지 나누고, 넘치는 마지막 줄만 자른다', () => {
  const clip = (n) => (s) => (s.length > n ? `${s.slice(0, n)}…` : s)
  assert.deepEqual(wrapName('반도체·전자/에너지', clip(20)), ['반도체·전자/에너지'])
  assert.deepEqual(wrapName('저변동 경기소비재/필수소비재', clip(7)), ['저변동', '경기소비재/', '필수소비재'])
  assert.deepEqual(wrapName('미국 금융/운송 대형', clip(6)), ['미국 금융/', '운송 대형'])
  assert.deepEqual(wrapName('고변동 미국 반도체·전자/에너지/금융', clip(7)), ['고변동 미국', '반도체·전자/', '에너지/금융'])
  assert.deepEqual(wrapName('고변동 반도체·전자/에너지/금융/운송', clip(7)), ['고변동', '반도체·전자/', '에너지/금융/…'])
})

test('findRegion: 스타일·상위 id로 그 안의 하위 묶음을 모은다', () => {
  const tree = {
    styles: [{ id: 'gs-1', name: '반도체·전자/에너지', size: 90, parents: ['gp-1', 'gp-2'] }],
    parents: [
      { id: 'gp-1', style: 'gs-1', name: '반도체', size: 60, children: [{ id: 'g-1' }, { id: 'g-2' }] },
      { id: 'gp-2', style: 'gs-1', name: '에너지', size: 30, children: [{ id: 'g-3' }] },
      { id: 'gp-3', style: 'gs-2', name: '금융', size: 10, children: [{ id: 'g-4' }] },
    ],
  }
  const ids = (r) => r.children.map((c) => c.id)
  assert.deepEqual(ids(findRegion(tree, 'gs-1')), ['g-1', 'g-2', 'g-3'])
  assert.deepEqual([findRegion(tree, 'gp-2').name, ids(findRegion(tree, 'gp-2'))], ['에너지', ['g-3']])
  // 하위 묶음 id와 없는 id는 영역이 아니다
  assert.equal(findRegion(tree, 'g-1'), null)
  assert.equal(findRegion(TREE, 'gs-9'), null)
})

test('leadStyle: 내 위험이 가장 몰린 스타일, 없으면 종목이 가장 많은 스타일', () => {
  const map = { styles: [{ id: 'a', size: 5 }, { id: 'b', size: 9 }], clusters: [{ id: 'g-1', style: 'a' }, { id: 'g-2', style: 'b' }] }
  assert.equal(leadStyle(map, new Map()).id, 'b')
  assert.equal(leadStyle(map, new Map([['g-2', { riskShare: 0.2 }], ['g-1', { riskShare: 0.6 }]])).id, 'a')
  assert.equal(leadStyle(map, new Map([['kr-sector-x', { riskShare: 1 }]])).id, 'b')
  assert.equal(leadStyle({ styles: [], clusters: [] }, new Map()), null)
})
