import { gradeOf } from './copy.js'

// 군집 탐색 화면(명세서 5.2 /clusters)의 계산. 문장은 copy.js에 둔다

const key = (a) => `${a.market}:${a.symbol}`

// evaluate 결과의 종목 행을 묶음별로 모은다. 현금은 트리에 없으므로 뺀다
export function heldByCluster(result) {
  const held = new Map()
  if (!result) return held
  const share = new Map(result.clusters.map((c) => [c.cluster_id, c.risk_share]))
  for (const a of result.assets) {
    if (!a.market) continue
    if (!held.has(a.cluster_id)) held.set(a.cluster_id, { riskShare: share.get(a.cluster_id) ?? null, assets: [] })
    held.get(a.cluster_id).assets.push({ market: a.market, symbol: a.symbol, name: a.name })
  }
  return held
}

// a에서 da, b에서 db 떨어진 두 점(두 원의 교점)
function touching(a, b, da, db) {
  const [dx, dy] = [b.x - a.x, b.y - a.y]
  const d = Math.hypot(dx, dy)
  if (d === 0 || d > da + db || d < Math.abs(da - db)) return []
  const t = (da * da - db * db + d * d) / (2 * d)
  const h = Math.sqrt(Math.max(da * da - t * t, 0))
  const [mx, my] = [a.x + (t * dx) / d, a.y + (t * dy) / d]
  return [{ x: mx - (h * dy) / d, y: my + (h * dx) / d }, { x: mx + (h * dy) / d, y: my - (h * dx) / d }]
}

// 묶음 사이 간격(2차 개편, 사용자 요청 '가까운 묶음은 더 가깝게'): near 상관을 전체 최소~최대로 0~1에 놓고
// 높을수록 GAP_MIN에, 낮거나 near에 없으면 GAP_MIN + GAP_SPAN에 가깝게. 거듭제곱으로 상관이 높은 쌍만 확실히 붙인다.
// 값은 상관 0.026~0.241(중앙값 0.074)인 지금 트리에서 지도 판에 고르게 퍼지도록 맞췄다
const GAP_MIN = 0.6
const GAP_SPAN = 15
const GAP_POW = 1.6
function gapOf(sim, corrs) {
  const [lo, hi] = [Math.min(...corrs), Math.max(...corrs)]
  return (i, j) => {
    // 상관 값이 하나뿐(또는 모두 같음)이면 near에 있는 쌍은 모두 가장 가까운 쌍이다
    const s = sim(i, j)
    const rel = hi > lo ? Math.min(1, Math.max(0, (s - lo) / (hi - lo))) : s > 0 ? 1 : 0
    return GAP_MIN + GAP_SPAN * (1 - rel) ** GAP_POW
  }
}
// 화면이 옆으로 넓어서 가운데로 당길 때 위아래 거리를 더 친다
const SQUASH = 1.6
// 비슷한 원 곁에 붙이려는 힘에 견준, 가운데로 모으는 힘. 작으면 비슷한 원끼리 길게 늘어선다
const GRAVITY = 0.35

// 묶음 원 배치: 가장 큰 묶음을 가운데(0, 0)에 두고, 이미 놓인 묶음과 가장 비슷한 묶음부터 하나씩 놓는다.
// 자리는 놓인 두 원에 함께 닿는 곳 중 비슷한 묶음들에 가깝고 가운데에 가까운 곳이다
function placeClusters(items, sim, gap) {
  const order = [items.reduce((b, c, i) => (c.r > items[b].r ? i : b), 0)]
  const placed = [{ ...items[order[0]], x: 0, y: 0 }]
  const rest = new Set(items.keys())
  rest.delete(order[0])
  while (rest.size) {
    const near = (i) => Math.max(0, ...placed.map((p) => sim(i, p.i)))
    const i = [...rest].reduce((b, c) => (near(c) > near(b) || (near(c) === near(b) && items[c].r > items[b].r) ? c : b))
    rest.delete(i)
    const r = items[i].r
    const need = (p) => p.r + r + gap(i, p.i)
    const cands = placed.length === 1
      ? Array.from({ length: 24 }, (_, k) => ({ x: need(placed[0]) * Math.cos((k * Math.PI) / 12), y: need(placed[0]) * Math.sin((k * Math.PI) / 12) }))
      : placed.flatMap((a, ai) => placed.slice(ai + 1).flatMap((b) => touching(a, b, need(a), need(b))))
    const weights = placed.map((p) => sim(i, p.i))
    const total = weights.reduce((a, b) => a + b, 0)
    let best = null
    for (const c of cands) {
      if (!placed.every((p) => Math.hypot(p.x - c.x, p.y - c.y) >= need(p) - 1e-9)) continue
      const pull = total ? placed.reduce((a, p, k) => a + weights[k] * Math.hypot(p.x - c.x, p.y - c.y), 0) / total : 0
      const v = pull + (total ? GRAVITY : 1) * Math.hypot(c.x, SQUASH * c.y)
      if (!best || v < best.v) best = { ...c, v }
    }
    placed.push({ ...items[i], x: best.x, y: best.y })
  }
  return placed
}

// 확대했을 때의 종목 점: 넓이는 묶음 안 최대 시가총액 대비 비율(최소 크기는 둔다), 위치는 선으로 이은 종목끼리
// 맞닿게 당기고, 모든 종목끼리는 멀수록 약하게 밀어내 원 안에 고루 퍼지게 하는 몇 번의 계산으로 잡는다.
// 밀어내는 힘이 없으면 선이 많은 묶음(중앙값 28쌍)이 가운데 한 덩어리로 뭉친다. 같은 입력이면 언제나 같은 자리다
function placeMembers(members, links, r) {
  const n = members.length
  const maxCap = Math.max(0, ...members.map((m) => m.cap ?? 0))
  const big = 0.2 * r
  const rs = members.map((m) => big * Math.max(0.3, maxCap && m.cap ? Math.sqrt(m.cap / maxCap) : 0))
  const golden = Math.PI * (3 - Math.sqrt(5))
  const step = (0.6 * r) / Math.sqrt(Math.max(n, 1))
  const pos = members.map((_, i) => ({ x: step * Math.sqrt(i) * Math.cos(i * golden), y: step * Math.sqrt(i) * Math.sin(i * golden) }))
  const pad = 0.03 * r
  const separate = () => {
    for (let i = 0; i < n; i++) {
      for (let j = i + 1; j < n; j++) {
        const [dx, dy] = [pos[j].x - pos[i].x, pos[j].y - pos[i].y]
        const d = Math.hypot(dx, dy) || 1e-9
        const over = rs[i] + rs[j] + pad - d
        if (over > 0) {
          const [ux, uy] = [dx / d, dy / d]
          pos[i].x -= (ux * over) / 2; pos[i].y -= (uy * over) / 2
          pos[j].x += (ux * over) / 2; pos[j].y += (uy * over) / 2
        }
      }
    }
    pos.forEach((p, i) => {
      const d = Math.hypot(p.x, p.y)
      const lim = 0.95 * r - rs[i]
      if (d > lim) { p.x *= lim / d; p.y *= lim / d }
    })
  }
  // 한 번에 미는 거리: 반지름 0.3배 떨어진 쌍이면 반지름의 약 4%, 가까울수록 커지되 5%를 넘지 않는다
  const charge = 0.004 * r
  for (let it = 0; it < 300; it++) {
    for (let i = 0; i < n; i++) {
      for (let j = i + 1; j < n; j++) {
        const [dx, dy] = [pos[j].x - pos[i].x, pos[j].y - pos[i].y]
        const d = Math.max(Math.hypot(dx, dy), 0.05 * r)
        const f = Math.min((charge * r * r) / (d * d), 0.05 * r) / d / 2
        pos[i].x -= dx * f; pos[i].y -= dy * f
        pos[j].x += dx * f; pos[j].y += dy * f
      }
    }
    for (const { a, b, corr } of links) {
      if (a >= n || b >= n) continue
      const [dx, dy] = [pos[b].x - pos[a].x, pos[b].y - pos[a].y]
      const d = Math.hypot(dx, dy) || 1e-9
      const f = ((d - (rs[a] + rs[b] + pad)) * 0.25 * corr) / d
      pos[a].x += dx * f; pos[a].y += dy * f
      pos[b].x -= dx * f; pos[b].y -= dy * f
    }
    separate()
  }
  for (let it = 0; it < 100; it++) separate()
  return pos.map((p, i) => ({ ...p, r: rs[i] }))
}

// 묶음 지도(명세서 5.2 /clusters). 원 넓이 = 소속 종목 수, 단위는 √종목 수. 좌표는 가장 큰 묶음이 원점이다.
// 트리에만 달린 계산이라 보유가 바뀌어도 다시 하지 않는다(보유 표시는 heldKeys). 묶음이 없으면 null
export function clusterMap(tree) {
  const children = tree.parents.flatMap((p) => p.children)
  if (!children.length) return null
  const index = new Map(children.map((c, i) => [c.id, i]))
  const simTable = new Map()
  children.forEach((c, i) => {
    for (const { id, corr } of c.near ?? []) {
      const j = index.get(id)
      if (j === undefined) continue
      const k = i < j ? `${i}-${j}` : `${j}-${i}`
      simTable.set(k, Math.max(simTable.get(k) ?? 0, corr))
    }
  })
  const sim = (i, j) => simTable.get(i < j ? `${i}-${j}` : `${j}-${i}`) ?? 0
  const placed = placeClusters(children.map((c, i) => ({ i, r: Math.sqrt(c.size) })), sim, gapOf(sim, [...simTable.values()]))
  const clusters = placed.map(({ i, x, y, r }) => {
    const c = children[i]
    return { id: c.id, name: c.name, size: c.size, score: c.score, grade: gradeOf(c.score), hubName: c.hub?.name ?? null,
      x, y, r, links: c.links ?? [], members: c.members }
  })
  return {
    clusters,
    minX: Math.min(...clusters.map((c) => c.x - c.r)), maxX: Math.max(...clusters.map((c) => c.x + c.r)),
    minY: Math.min(...clusters.map((c) => c.y - c.r)), maxY: Math.max(...clusters.map((c) => c.y + c.r)),
  }
}

// 종목 점 자리는 묶음을 확대해 그릴 때만 계산하고 기억한다. 묶음 49개를 처음에 다 하면 0.2초쯤 걸려 화면이 멈춘다
const spotCache = new WeakMap()

// clusterMap 원 하나의 종목 점: members에 지도 좌표 x·y와 반지름 r을 더한 목록(members 순서 그대로)
export function memberSpots(c) {
  if (!spotCache.has(c)) {
    const spots = placeMembers(c.members, c.links, c.r)
    spotCache.set(c, c.members.map((m, k) => ({ ...m, x: c.x + spots[k].x, y: c.y + spots[k].y, r: spots[k].r })))
  }
  return spotCache.get(c)
}

// 줌아웃 지도의 흐릿한 종목 점(2차 개편). 자리는 계산 없이 해바라기 배치(시가총액 큰 종목이 가운데)이고 넓이만 시가총액을 따른다.
// memberSpots는 선을 따라 자리를 잡느라 묶음 49개를 다 하면 0.2초쯤 걸려, 흐리게만 보이는 점에는 쓰지 않는다
const hazeCache = new WeakMap()
export function hazeSpots(c) {
  if (!hazeCache.has(c)) {
    const n = c.members.length
    const maxCap = Math.max(0, ...c.members.map((m) => m.cap ?? 0))
    const golden = Math.PI * (3 - Math.sqrt(5))
    hazeCache.set(c, c.members.map((m, i) => {
      const d = 0.78 * c.r * Math.sqrt((i + 0.5) / n)
      const r = 0.16 * c.r * Math.max(0.3, maxCap && m.cap ? Math.sqrt(m.cap / maxCap) : 0)
      return { market: m.market, symbol: m.symbol, x: c.x + d * Math.cos(i * golden), y: c.y + d * Math.sin(i * golden), r }
    }))
  }
  return hazeCache.get(c)
}

// heldByCluster 결과 → 하위 묶음 id별 내 종목 키 집합. 지도가 묶음 테두리와 종목 고리를 그린다
export function heldKeys(held) {
  return new Map([...held].map(([id, h]) => [id, new Set((h.assets ?? []).map(key))]))
}

export function findCluster(tree, id) {
  for (const parent of tree.parents) {
    const child = parent.children.find((c) => c.id === id)
    if (child) return { parent, child }
  }
  return null
}

// 대체 묶음(kr-sector-…, asset-…)에 든 보유 자산은 트리에 고를 칸이 없으므로 칩으로 내지 않는다
export function heldClusters(tree, held) {
  return [...held.entries()]
    .map(([id, h]) => ({ found: findCluster(tree, id), id, riskShare: h.riskShare }))
    .filter((x) => x.found)
    .map(({ found, id, riskShare }) => ({ id, name: found.child.name, riskShare }))
    .sort((a, b) => (b.riskShare ?? 0) - (a.riskShare ?? 0))
}

// 주 화면을 연 적이 없거나 종목 대시보드만 열었으면(currentId만 있고 result는 빔) 다시 받는다.
// 편집 중인 표가 있으면 load()가 저장본으로 덮으므로 그 표의 결과를 그대로 쓴다
export function shouldLoadHoldings(user, dirty) {
  return Boolean(user) && !dirty
}

// '내 종목이 든 묶음' 줄의 상태. 불러오는 중이거나 평가가 실패했을 때 '없음'이라고 단정하지 않는다
export function heldStatus({ loading, error, result }, chips) {
  if (loading) return 'loading'
  if (error && !result) return 'error'
  return chips.length ? 'list' : 'none'
}

// members는 시가총액 상위 20개뿐이라, 그 밖의 보유 종목은 others로 따로 돌려준다
export function memberRows(child, heldEntry) {
  const mine = new Set((heldEntry?.assets ?? []).map(key))
  const members = child.members.map((m) => ({ ...m, held: mine.has(key(m)) }))
  const shown = new Set(child.members.map(key))
  const others = (heldEntry?.assets ?? []).filter((a) => !shown.has(key(a)))
  return { members, others }
}
