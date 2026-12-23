import { volStep } from './copy.js'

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
// 한 번에 가운데로 당기는 비율 ÷ 대표성(fit). fit 0.5면 한 번에 1.5%
const PULL = 0.03
function placeMembers(members, links, r) {
  const n = members.length
  const maxCap = Math.max(0, ...members.map((m) => m.cap ?? 0))
  const big = 0.2 * r
  const rs = members.map((m) => big * Math.max(0.3, maxCap && m.cap ? Math.sqrt(m.cap / maxCap) : 0))
  const golden = Math.PI * (3 - Math.sqrt(5))
  const step = (0.6 * r) / Math.sqrt(Math.max(n, 1))
  // 중심 종목(role hub)은 가운데에 고정하고, 나머지는 대표성(fit)이 높은 순으로 해바라기 안쪽 자리부터 받는다(명세서 5.2)
  const hub = members.findIndex((m) => m.role === 'hub')
  const order = members.map((_, i) => i).filter((i) => i !== hub).sort((a, b) => (members[b].fit ?? -1) - (members[a].fit ?? -1))
  if (hub >= 0) order.unshift(hub)
  const pos = Array(n)
  order.forEach((i, k) => { pos[i] = { x: step * Math.sqrt(k) * Math.cos(k * golden), y: step * Math.sqrt(k) * Math.sin(k * golden) } })
  // 두 점을 밀고 당길 때 나눠 갖는 몫. 중심 종목은 움직이지 않고 상대가 다 움직인다
  const share = (i, j) => (i === hub ? [0, 1] : j === hub ? [1, 0] : [0.5, 0.5])
  const pad = 0.03 * r
  const separate = () => {
    for (let i = 0; i < n; i++) {
      for (let j = i + 1; j < n; j++) {
        const [dx, dy] = [pos[j].x - pos[i].x, pos[j].y - pos[i].y]
        const d = Math.hypot(dx, dy) || 1e-9
        const over = rs[i] + rs[j] + pad - d
        if (over > 0) {
          const [ux, uy] = [dx / d, dy / d]
          const [si, sj] = share(i, j)
          pos[i].x -= ux * over * si; pos[i].y -= uy * over * si
          pos[j].x += ux * over * sj; pos[j].y += uy * over * sj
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
        const f = Math.min((charge * r * r) / (d * d), 0.05 * r) / d
        const [si, sj] = share(i, j)
        pos[i].x -= dx * f * si; pos[i].y -= dy * f * si
        pos[j].x += dx * f * sj; pos[j].y += dy * f * sj
      }
    }
    for (const { a, b, corr } of links) {
      if (a >= n || b >= n) continue
      const [dx, dy] = [pos[b].x - pos[a].x, pos[b].y - pos[a].y]
      const d = Math.hypot(dx, dy) || 1e-9
      const f = ((d - (rs[a] + rs[b] + pad)) * 0.5 * corr) / d
      const [sa, sb] = share(a, b)
      pos[a].x += dx * f * sa; pos[a].y += dy * f * sa
      pos[b].x -= dx * f * sb; pos[b].y -= dy * f * sb
    }
    // 서로 미는 힘만 있으면 300번 뒤 처음 순서가 지워진다. 대표성만큼 가운데(중심 종목)로 약하게 당겨 그 순서를 남긴다
    pos.forEach((p, i) => {
      if (i === hub) return
      const k = PULL * Math.max(members[i].fit ?? 0, 0)
      p.x -= p.x * k; p.y -= p.y * k
    })
    separate()
  }
  for (let it = 0; it < 100; it++) separate()
  return pos.map((p, i) => ({ ...p, r: rs[i] }))
}

// 묶음 지도(명세서 5.2 /clusters). 원 넓이 = 소속 종목 수, 단위는 √종목 수. 좌표는 가장 큰 묶음이 원점이다.
// 트리에만 달린 계산이라 보유가 바뀌어도 다시 하지 않는다(보유 표시는 heldKeys). 묶음이 없으면 null
// 영역(상위·스타일 묶음)의 테두리와 안쪽 원 사이 여백(지도 단위, 하위 원 반지름은 √종목 수)
const REGION_PAD = 1.5
// 지도 단계(명세서 5.2 /clusters): 전체 맞춤 배율의 이 배수 미만이면 스타일 묶음, 그다음 상위 묶음, 그 위는 하위 묶음과 종목
export const STYLE_ZOOM = 1.8
export const PARENT_ZOOM = 4

export function mapLevel(k, fitK) {
  return k < fitK * STYLE_ZOOM ? 'style' : k < fitK * PARENT_ZOOM ? 'parent' : 'child'
}

// 고른 하위 묶음이 든 스타일·상위. 지도는 배율과 상관없이 이 둘을 열어 둔다
export function openPath(map, id) {
  const c = id ? map.clusters.find((x) => x.id === id) : null
  return c ? { style: c.style, parent: c.parent } : null
}

// 단계와 고른 경로로 정해지는 층: 열린 하위 묶음(open), 닫힌 영역 안에 흐리게 비칠 하위(closed), 닫힌 영역(regions, inside는 안의 하위 id),
// 상위 단계에서 옅게 남길 스타일 테두리(frames). 화면 위치와 무관해 지도를 끌 때마다 다시 계산하지 않는다
export function mapLayers(map, level, path) {
  const styleOpen = (id) => !id || level !== 'style' || path?.style === id
  const opened = new Set(map.parents.filter((p) => styleOpen(p.style) && (level === 'child' || path?.parent === p.id)).map((p) => p.id))
  return {
    open: map.clusters.filter((c) => opened.has(c.parent)),
    closed: map.clusters.filter((c) => !opened.has(c.parent)),
    regions: [
      ...map.styles.filter((s) => !styleOpen(s.id))
        .map((s) => ({ ...s, kind: 'style', kids: s.parents, inside: map.clusters.filter((c) => c.style === s.id).map((c) => c.id) })),
      ...map.parents.filter((p) => styleOpen(p.style) && !opened.has(p.id)).map((p) => ({ ...p, kind: 'parent', kids: p.children, inside: p.children })),
    ],
    frames: level === 'parent' ? map.styles.filter((s) => styleOpen(s.id)) : [],
  }
}

// 원 여러 개를 하나의 영역으로 놓는다: 가장 큰 원이 영역의 원점이고(placeClusters), 반지름은 안쪽 원의 가장 먼 끝 + 여백
function placeGroup(items, sim) {
  const corrs = []
  items.forEach((a, i) => items.forEach((b, j) => { if (i < j && sim(i, j) > 0) corrs.push(sim(i, j)) }))
  const placed = placeClusters(items.map((x, i) => ({ i, r: x.r })), sim, corrs.length ? gapOf(sim, corrs) : () => GAP_MIN + GAP_SPAN)
  const r = Math.max(...placed.map((q) => Math.hypot(q.x, q.y) + q.r)) + REGION_PAD
  return { placed, r }
}

// 스타일 영역과 사분면 축 사이 여백(지도 단위)
export const QUAD_GAP = 4
// 사분면 칸: 0 왼쪽 위, 1 오른쪽 위, 2 오른쪽 아래, 3 왼쪽 아래. 맞은편은 (0,2)·(1,3)
const QUADS = [[-1, -1], [1, -1], [1, 1], [-1, 1]]

function permutations(xs) {
  return xs.length <= 1 ? [xs] : xs.flatMap((x, i) => permutations([...xs.slice(0, i), ...xs.slice(i + 1)]).map((p) => [x, ...p]))
}

// 스타일 묶음(많아야 4개, 명세서 3.5의 K_STYLE)을 사분면에 하나씩 놓는다(사용자 결정 2026-12-22: 첫 화면에서 네 성격이 나뉘어 보이게).
// 맞은편 쌍의 비슷함 합이 가장 작은 배치를 골라 비슷한 스타일끼리 옆 칸에 둔다. 큰 스타일부터 칸 0·1·2·3 순으로 훑어 같은 비용이면 먼저 나온 배치라
// 가장 큰 스타일이 왼쪽 위이고 같은 트리면 늘 같은 그림이다. 영역 중심을 대각선 위 r + 여백에 두어 원이 축을 넘지 않는다
function placeQuadrants(groups, sim) {
  const order = [...groups.keys()].sort((a, b) => groups[b].r - groups[a].r || a - b)
  const slots = [0, 1, 2, 3]
  let best = null
  for (const perm of permutations(slots)) {
    const at = new Map(order.map((g, k) => [perm[k], g]))
    const cost = [[0, 2], [1, 3]].reduce((a, [p, q]) => a + (at.has(p) && at.has(q) ? sim(at.get(p), at.get(q)) : 0), 0)
    if (!best || cost < best.cost - 1e-12) best = { cost, at }
  }
  return [...best.at].map(([slot, i]) => {
    const d = groups[i].r + QUAD_GAP
    return { i, x: QUADS[slot][0] * d, y: QUADS[slot][1] * d, r: groups[i].r }
  })
}

// 묶음 지도: 하위 원을 상위마다, 상위를 스타일마다, 스타일을 판 위에 놓는다(3단 확대, 명세서 5.2).
// 같은 상위 안 하위끼리와, 상위·스타일끼리는 near 상관(묶음 쌍의 최대값)이 높을수록 가깝다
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
  const gap = gapOf(sim, [...simTable.values()])
  // 묶음 쌍의 비슷함 = 안쪽 하위 원 쌍의 최대값
  const between = (a, b) => Math.max(0, ...a.flatMap((i) => b.map((j) => sim(i, j))))

  const parents = tree.parents.filter((p) => p.children.length).map((p) => {
    const idx = p.children.map((c) => index.get(c.id))
    // placeClusters는 items의 자리 번호로 sim을 부르므로 상위 안 번호를 전체 하위 번호로 바꿔 준다
    const local = (a, b) => sim(idx[a], idx[b])
    const placed = placeClusters(idx.map((g, k) => ({ i: k, r: Math.sqrt(children[g].size) })), local, (a, b) => gap(idx[a], idx[b]))
      .map((q) => ({ ...q, i: idx[q.i] }))
    return { p, idx, placed, r: Math.max(...placed.map((q) => Math.hypot(q.x, q.y) + q.r)) + REGION_PAD }
  })
  // 스타일 행이 없는 옛 트리는 상위를 한 무리로 놓고 스타일 단계를 그리지 않는다
  const styleIds = (tree.styles ?? []).map((s) => s.id)
  const groupOf = (p) => (styleIds.includes(p.style) ? p.style : null)
  const keys = [...new Set(parents.map((g) => groupOf(g.p)))]
  const groups = keys.map((key) => {
    const members = parents.filter((g) => groupOf(g.p) === key)
    const { placed, r } = placeGroup(members, (i, j) => between(members[i].idx, members[j].idx))
    return { key, members, placed, r, idx: members.flatMap((g) => g.idx) }
  })
  const top = groups.length > 1 && groups.every((g) => g.key)
    ? placeQuadrants(groups, (i, j) => between(groups[i].idx, groups[j].idx))
    : groups.length > 1 ? placeGroup(groups, (i, j) => between(groups[i].idx, groups[j].idx)).placed
      : [{ i: 0, x: 0, y: 0, r: groups[0].r }]

  const clusters = []
  const parentOut = []
  const styleOut = []
  for (const t of top) {
    const g = groups[t.i]
    if (g.key) {
      const s = tree.styles.find((x) => x.id === g.key)
      styleOut.push({ id: s.id, name: s.name, size: s.size, x: t.x, y: t.y, r: g.r, parents: g.members.map((m) => m.p.id) })
    }
    for (const q of g.placed) {
      const m = g.members[q.i]
      const [px, py] = [t.x + q.x, t.y + q.y]
      parentOut.push({ id: m.p.id, name: m.p.name, size: m.p.size, style: g.key, x: px, y: py, r: m.r, children: m.p.children.map((c) => c.id) })
      for (const c of m.placed) {
        const k = children[c.i]
        clusters.push({ id: k.id, name: k.name, size: k.size, score: k.score, grade: volStep(k.sigma), change: k.change_1d ?? null, hubName: k.hub?.name ?? null,
          parent: m.p.id, style: g.key, x: px + c.x, y: py + c.y, r: c.r, links: k.links ?? [], bones: strongLinks(k.links ?? [], k.members.length), members: k.members, z: depthOf(k.id),
          idle: { '--br': secs(8 + 6 * seedUnit(k.id, 1)), '--brd': secs(-14 * seedUnit(k.id, 2)) } })
      }
    }
  }
  // 판의 범위는 가장 바깥 영역으로 잰다('전체'가 스타일 영역을 다 담게)
  const outer = styleOut.length ? styleOut : parentOut
  return {
    clusters, parents: parentOut, styles: styleOut,
    minX: Math.min(...outer.map((c) => c.x - c.r)), maxX: Math.max(...outer.map((c) => c.x + c.r)),
    minY: Math.min(...outer.map((c) => c.y - c.r)), maxY: Math.max(...outer.map((c) => c.y + c.r)),
  }
}

// 지도 깊이(JMC-102, 설계 docs/superpowers/specs/2026-12-21-cluster-map-depth-design.md).
// Math.random을 쓰지 않는다: 새로 고쳐도 같은 묶음·종목은 같은 깊이와 박자여야 한다
export function seedUnit(key, salt = 0) {
  let h = 0x811c9dc5
  for (const ch of String(key)) h = Math.imul(h ^ ch.codePointAt(0), 16777619)
  let t = (h + Math.imul(salt + 1, 0x6d2b79f5)) | 0
  t = Math.imul(t ^ (t >>> 15), 1 | t)
  t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t
  return ((t ^ (t >>> 14)) >>> 0) / 4294967296
}
const depthOf = (key) => seedUnit(key) * 2 - 1
// 애니메이션 지연은 음수로 준다: 처음부터 주기 중간에서 시작해 한꺼번에 깜빡이지 않게
const secs = (v) => `${v < 0 ? '-' : ''}${Math.abs(v).toFixed(1)}s`

// 원근 이동: 화면 가운데에서 먼 점일수록 깊이 d만큼 더 벌어진다. 지도 좌표를 받아 지도 좌표를 준다(화면 위치는 view로만 정해져 놓은 뒤 되돌릴 것이 없다)
export function shiftBy(p, d, view, center) {
  return { x: p.x + d * (p.x + (view.tx - center.x) / view.k), y: p.y + d * (p.y + (view.ty - center.y) / view.k) }
}

// 종목 점: 묶음 깊이만큼 옮긴 뒤 점 자기 깊이 몫을 더한다. 점 몫은 cap(지도 단위) 길이로 자른다:
// 고른 묶음은 화면 가운데에 놓여 점 몫이 작아 세기를 크게 줘야 보이는데, 자르지 않으면 가장자리에서 점이 묶음 밖으로 밀려 나간다
export function shiftDot(p, dCluster, dDot, cap, view, center) {
  const base = shiftBy(p, dCluster, view, center)
  const dx = dDot * (p.x + (view.tx - center.x) / view.k)
  const dy = dDot * (p.y + (view.ty - center.y) / view.k)
  const len = Math.hypot(dx, dy)
  const f = len > cap ? cap / len : 1
  return { x: base.x + dx * f, y: base.y + dy * f }
}

// 점 중심 p를 o에서 lim 안으로 가둔다. shiftDot의 상한(cap)만으로는 원 가장자리의 작은 점(중심이 0.89r까지)이 바깥쪽 몫을 받아
// 묶음 원 밖(최대 1.01r)으로 나갔다(실제 트리 863개 중 171개). 배치(placeMembers)가 지키던 한계 0.95r − 점 반지름을 옮긴 뒤에도 지킨다
export function keepInside(p, o, lim) {
  const [dx, dy] = [p.x - o.x, p.y - o.y]
  const d = Math.hypot(dx, dy)
  if (d <= lim || d === 0) return p
  const f = Math.max(lim, 0) / d
  return { x: o.x + dx * f, y: o.y + dy * f }
}

// 종목 점 자리는 묶음을 확대해 그릴 때만 계산하고 기억한다. 묶음 49개를 처음에 다 하면 0.2초쯤 걸려 화면이 멈춘다
const spotCache = new WeakMap()

// clusterMap 원 하나의 종목 점: members에 지도 좌표 x·y와 반지름 r을 더한 목록(members 순서 그대로)
export function memberSpots(c) {
  if (!spotCache.has(c)) {
    const spots = placeMembers(c.members, c.links, c.r)
    spotCache.set(c, c.members.map((m, k) => ({ ...m, x: c.x + spots[k].x, y: c.y + spots[k].y, r: spots[k].r, ...spotExtras(key(m)), z: ballDepth(m, spots[k].x, spots[k].y, c.r) })))
  }
  return spotCache.get(c)
}

// 종목 점 깊이(명세서 5.2, 사용자 결정 2026-12-22): 묶음을 공으로 보고 점을 그 표면에 놓는다. 평면 자리(상관 배치)는 그대로 두고
// 깊이만 중심에서의 거리로 정해 테두리는 0, 가운데는 앞(+1)이나 뒤(−1). 종목마다 따로 뽑던 깊이는 이웃 점이 제각각 움직여 점 구름처럼 보였다.
// 앞뒤는 종목 키로 고정한다. 중심 종목은 가운데라 뒤로 가면 가장 흐려지므로 앞에 둔다. dx·dy는 묶음 중심에서의 거리, 0.95r은 배치 한계
export function ballDepth(m, dx, dy, r) {
  const rho = Math.min(1, Math.hypot(dx, dy) / (0.95 * r))
  const front = m.role === 'hub' || seedUnit(key(m), 11) < 0.5
  return (front ? 1 : -1) * Math.sqrt(1 - rho * rho)
}

// 가만히 있을 때의 박자. 종목 키로만 정해져 대표 종목 점과 끼워 넣은 점(guestSpot)이 같은 식을 쓴다
function spotExtras(k) {
  // 빛 번짐(--hw)은 점 반짝임(--tw)과 박자를 달리해 점과 둘레가 같이 깜빡이지 않게 한다
  const idle = { '--tw': secs(4 + 5 * seedUnit(k, 1)), '--twd': secs(-9 * seedUnit(k, 2)), '--hw': secs(2.5 + 3 * seedUnit(k, 7)), '--hwd': secs(-5.5 * seedUnit(k, 8)) }
  return { idle }
}

// 대표 종목(트리 members, 시가총액 상위 20) 밖 소속 종목의 점. 트리에 좌표 재료가 없어 종목 상세의 role·fit·cap으로 놓는다(명세서 4.3).
// 대표 종목 자리는 그대로 두고 빈 곳에 끼워 넣는다: 다시 배치하면 종목을 고를 때마다 묶음 그림이 바뀐다
export function guestSpot(c, m) {
  const k = key(m)
  const spots = memberSpots(c)
  const maxCap = Math.max(0, ...c.members.map((x) => x.cap ?? 0))
  // 크기는 placeMembers와 같은 식. 대표 종목보다 큰 값이 와도 가장 큰 점을 넘지 않게 1에서 자른다
  const r = 0.2 * c.r * Math.max(0.3, maxCap && m.cap ? Math.min(1, Math.sqrt(m.cap / maxCap)) : 0)
  // 대표성이 높을수록 가운데에 가깝다(fit 0.5 이상이면 0.45r, 0이면 0.85r). 원 가장자리 한계는 placeMembers와 같다
  const d = Math.min(c.r * (0.45 + 0.4 * (1 - Math.min(Math.max((m.fit ?? 0) / 0.5, 0), 1))), 0.95 * c.r - r)
  const start = 2 * Math.PI * seedUnit(k, 9)
  let best = null
  for (let i = 0; i < 24; i++) {
    const a = start + (i * Math.PI) / 12
    const p = { x: c.x + d * Math.cos(a), y: c.y + d * Math.sin(a) }
    const room = Math.min(Infinity, ...spots.map((s) => Math.hypot(s.x - p.x, s.y - p.y) - s.r))
    if (!best || room > best.room) best = { ...p, room }
  }
  return { ...m, x: best.x, y: best.y, r, guest: true, ...spotExtras(k), z: ballDepth(m, best.x - c.x, best.y - c.y, c.r) }
}

// 종목 클로즈업(사용자 결정 2026-12-22): 묶음 전체가 보이는 배율보다 조금 당기고 가운데를 묶음 중심에서 별 쪽으로 60% 옮긴다.
// 휴대폰처럼 빈자리가 좁아 그 배율로는 종목 이름이 안 보이면, 묶음 전체는 포기하고 이름이 보이는 배율까지 당겨 별을 가운데에 둔다
export function starFocus(c, spot, free, namePx) {
  const whole = (Math.min(free.w, free.h) * 0.44) / c.r
  const pull = whole * c.r >= namePx ? 0.6 : 1
  return { x: c.x + (spot.x - c.x) * pull, y: c.y + (spot.y - c.y) * pull, k: Math.max(whole, (namePx + 6) / c.r) }
}

// 트리 대표 종목 → 그 종목이 든 하위 묶음 id. 목록 행에 마우스를 올렸을 때 지도에서 강조할 묶음과,
// 종목 상세 응답을 기다리지 않고 먼저 다가갈 묶음을 찾는다
export function memberIndex(tree) {
  return new Map(tree.parents.flatMap((p) => p.children.flatMap((c) => c.members.map((m) => [key(m), c.id]))))
}

// 묶음에 들지 못한 종목이 다가갈 묶음: 같은 업종 묶음(이름의 첫 토막이 업종이다) 가운데 그 시장 종목이 가장 많은 것.
// 소속이 아니므로 별은 그리지 않는다. 업종이 없는 ETF·채권은 null이라 전체 보기로 남는다
export function sectorCluster(tree, market, sector) {
  if (!sector) return null
  const same = tree.parents.flatMap((p) => p.children).filter((c) => c.name.split(' · ')[0] === sector && c.markets?.[market] > 0)
  return same.sort((a, b) => b.markets[market] - a.markets[market])[0]?.id ?? null
}

// 줌아웃 지도의 흐릿한 종목 점. 확대했을 때와 같은 자리·크기(memberSpots)를 쓴다: 해바라기 배치를 따로 쓰니 확대 전후 그림이
// 딴판이었다(사용자 피드백 2026-12-21). 다만 memberSpots는 묶음당 중앙 4ms·최대 15ms(49개 0.2초)라 처음에 한꺼번에 하지 않고
// warmSpots가 쉬는 틈에 채운다. 채워지기 전에만 계산 없는 해바라기 배치(시가총액 큰 종목이 가운데)를 잠깐 쓴다
const hazeCache = new WeakMap()
export function hazeSpots(c) {
  if (spotCache.has(c)) return spotCache.get(c)
  if (!hazeCache.has(c)) {
    const n = c.members.length
    const maxCap = Math.max(0, ...c.members.map((m) => m.cap ?? 0))
    const golden = Math.PI * (3 - Math.sqrt(5))
    hazeCache.set(c, c.members.map((m, i) => {
      const d = 0.78 * c.r * Math.sqrt((i + 0.5) / n)
      const r = 0.16 * c.r * Math.max(0.3, maxCap && m.cap ? Math.sqrt(m.cap / maxCap) : 0)
      const [dx, dy] = [d * Math.cos(i * golden), d * Math.sin(i * golden)]
      return { market: m.market, symbol: m.symbol, x: c.x + dx, y: c.y + dy, r, z: ballDepth(m, dx, dy, c.r) }
    }))
  }
  return hazeCache.get(c)
}

// 아직 종목 점 자리를 계산하지 않은 묶음을, 남은 시간(timeLeft() ms)이 있는 동안 하나씩 계산한다. 남은 묶음 수를 준다
export function warmSpots(clusters, timeLeft) {
  let left = clusters.filter((c) => !spotCache.has(c))
  while (left.length && timeLeft() > 0) memberSpots(left.shift())
  return left.length
}

// 확대한 묶음의 선은 상관이 높은 쌍부터 이어 모든 종목이 한 번씩 닿는 뼈대(최대 신장 트리)만 남긴다. 받은 선을 다 그리면
// 묶음당 중앙 28개라 엉킨 실처럼 보였다(사용자 피드백 2026-12-21). 종목 수 n이면 많아야 n−1개. 자리 잡기(placeMembers)는 모든 선을 쓴다
export function strongLinks(links, n) {
  const root = Array.from({ length: n }, (_, i) => i)
  const find = (i) => (root[i] === i ? i : (root[i] = find(root[i])))
  return links.filter((l) => l.a < n && l.b < n).sort((x, y) => y.corr - x.corr).filter(({ a, b }) => {
    const [ra, rb] = [find(a), find(b)]
    if (ra === rb) return false
    root[ra] = rb
    return true
  })
}

// 종목 점 깊이감(z: −1 멀다 ~ +1 가깝다). 배경 별처럼 먼 점은 작고 흐리고 번진다: 밝기 ±8%·크기 차이만으로는
// 모든 점이 한 평면에 붙어 보였고, 반지름 ±10%·밝기 50%·먼 3분의 1만 번짐도 약했다(사용자 피드백 2026-12-21).
// 크기는 반지름 ±13%까지만(점 넓이가 시가총액을 뜻한다). 내 종목은 흐려지거나 번지지 않는다.
// spark는 선이 닿는 종목 자리의 광점 반지름(화면 px)이다
// 번짐(soft)은 z < −0.25부터: 공 표면 깊이(ballDepth)에서 테두리 점은 z가 0 근처라, 부호만으로 가르면 나란한 두 점이 다른 모양이 된다
export function dotLook(z, held = false) {
  const near = (z + 1) / 2
  return {
    scale: 1 + 0.13 * z, fade: held ? 1 : 0.38 + 0.62 * near, soft: !held && z < -0.25,
    spark: 1.1 + 0.9 * near,
  }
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

// 지도에서 닫힌 영역(스타일 gs-…, 상위 gp-…)을 눌렀을 때 목록이 보일 것: 그 안의 하위 묶음들(명세서 5.2)
export function findRegion(tree, id) {
  const style = tree.styles?.find((s) => s.id === id)
  const parents = tree.parents.filter((p) => (style ? p.style === id : p.id === id))
  if (!parents.length) return null
  const { name, size } = style ?? parents[0]
  return { id, name, size, children: parents.flatMap((p) => p.children) }
}

// 전체 보기에서 확대할 때 다가갈 스타일: 내 위험이 가장 몰린 묶음이 든 스타일, 내 종목이 없으면 종목이 가장 많은 스타일
export function leadStyle(map, held) {
  const top = [...held].sort(([, a], [, b]) => (b.riskShare ?? 0) - (a.riskShare ?? 0)).map(([id]) => map.clusters.find((c) => c.id === id)).find(Boolean)
  return map.styles.find((s) => s.id === top?.style) ?? [...map.styles].sort((a, b) => b.size - a.size)[0] ?? null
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

// 고른 소속 종목을 '넣어 보기'와 같은 담을 항목으로 바꾼다(명세서 5.2). 트리 members는 hub·core 주식뿐이라(ETF는 빠진다,
// 명세서 4.3) 통화·자산군을 시장으로 채운다. 편집 표의 구역과 달러 금액 표시가 이 값을 쓴다
export function pickedItems(members, keys) {
  const want = new Set(keys)
  return members.filter((m) => want.has(key(m)) && !m.held)
    .map(({ market, symbol, name }) => ({ market, symbol, name, currency: market === 'kr' ? 'KRW' : 'USD', is_etf: false, asset_class: 'equity' }))
}

// 씨앗을 고정한 난수(mulberry32). 별·물결처럼 다시 그려도 같은 자리에 있어야 하는 장식에 쓴다
export function seeded(seed) {
  return () => {
    seed = (seed + 0x6d2b79f5) | 0
    let t = Math.imul(seed ^ (seed >>> 15), 1 | seed)
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296
  }
}

// 별: 판 크기에 비례한 수를 늘 같은 자리에. 다섯에 하나만 반짝인다. 종목 묶음 지도와 로그인·가입 화면이 같이 쓴다
export function starField(w, h) {
  const rnd = seeded(7)
  const n = Math.round(Math.min(260, (w * h) / 3600))
  return Array.from({ length: n }, (_, i) => {
    const r = [0.5, 0.6, 0.7, 0.9, 1.1, 1.4][Math.floor(rnd() * 6)]
    return {
      // 작은 별이 먼 층: 지도를 끈 거리의 5% / 10% / 18%만 따라 움직인다(JMC-102)
      x: rnd() * w, y: rnd() * h, r, f: r <= 0.6 ? 0.05 : r <= 0.9 ? 0.1 : 0.18, o: 0.25 + rnd() * 0.65,
      tw: i % 5 === 0 ? { animationDelay: `-${(rnd() * 6).toFixed(1)}s`, animationDuration: `${(3 + rnd() * 4).toFixed(1)}s` } : null,
    }
  })
}

// 지도의 영역 이름을 띄어쓰기와 업종 사이 '/'에서 세 줄까지 나눈다. 업종을 '/'로 이은 이름은 띄어쓰기만으로는 휴대폰의 작은 원에서 뒤 업종이 잘렸다.
// clip은 한 줄에 들어갈 만큼만 남기는 함수다(넘치면 말줄임표). 마지막 줄만 남은 글자를 모두 넣어 자른다
export function wrapName(text, clip, max = 3) {
  const parts = text.split(/(?<=[ /])/)
  const lines = []
  while (parts.length && lines.length < max - 1) {
    let line = parts.shift()
    while (parts.length && clip((line + parts[0]).trim()) === (line + parts[0]).trim()) line += parts.shift()
    lines.push(clip(line.trim()))
  }
  if (parts.length) lines.push(clip(parts.join('')))
  return lines.filter(Boolean)
}
