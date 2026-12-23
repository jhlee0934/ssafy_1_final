import { seeded } from './clusters.js'

// 종목 묶음 지도의 천구(사용자 요청 2026-12-22, 설계 docs/superpowers/specs/2026-12-22-cluster-map-sky-dome-design.md).
// 평면 지도를 구 안쪽 면에 감싸고 구 가운데에서 본다. 지도 화면의 view {tx, ty, k}는 그대로 두고 '빈자리 가운데(center)의 지도 지점 = 시선', 'k = 초점'으로 읽어
// 묶음 고르기·'전체'·패널 맞춤 계산이 바뀌지 않게 한다. DOM을 쓰지 않는다

// 지도 끝(가장 바깥 영역)이 극에서 떨어진 각. 클수록 많이 휜다. 55°는 끌 때 휘는 느낌이 조금 셌다(사용자 피드백 2026-12-23)
export const SKY_REACH = (45 * Math.PI) / 180

// 판의 가장 바깥 영역 끝까지의 거리(지도 단위). 스타일이 없는 트리는 상위로 잰다
export function mapReach(map) {
  const outer = map.styles.length ? map.styles : map.parents
  return Math.max(...outer.map((c) => Math.hypot(c.x, c.y) + c.r))
}
export const skyRadius = (map) => mapReach(map) / SKY_REACH

// 지도 지점 → 구 위 단위 벡터. 원점이 극(+z)이고 극에서의 각이 원점 거리 ÷ R(등거리 방위 감기)
export function toSphere(p, R) {
  const rho = Math.hypot(p.x, p.y)
  if (rho === 0) return [0, 0, 1]
  const th = rho / R
  return [(Math.sin(th) * p.x) / rho, (Math.sin(th) * p.y) / rho, Math.cos(th)]
}

const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2]
const unit = (a) => { const n = Math.hypot(...a); return a.map((v) => v / n) }

// 렌즈: bend(p)는 지도 지점을 휜 자리를 다시 지도 단위로(지도 그룹의 translate·scale 안에 그대로 그리게) 주고,
// f는 그 자리의 확대 배율 ÷ k다. dir(d)는 구 위 방향(별·성운)의 화면 자리와 그 자리의 px/라디안(s)이다.
// 투영은 입체 사영: 원이 원으로 남고 시선에서 멀수록 부드럽게 커져 오목한 면 안쪽을 보는 느낌이 난다.
// F(px/라디안)를 따로 주면 별처럼 지도와 다른 배율로 같은 시선을 본다
export function makeLens(view, center, R, F = null) {
  const t = { x: (center.x - view.tx) / view.k, y: (center.y - view.ty) / view.k }
  // 등거리 감기는 극에서 θ 떨어진 곳의 가로(둘레 방향)를 sinθ/θ만큼 줄인다. 시선 자리의 평균 배율이 k가 되게 초점을 √(θ/sinθ)만큼 늘린다
  const th = Math.hypot(t.x, t.y) / R
  F ??= view.k * R * (th > 1e-6 ? Math.sqrt(th / Math.sin(th)) : 1)
  const f = toSphere(t, R)
  // 화면 오른쪽 = 시선 지점에서 지도 +x 방향. 지도 축에 맞춰 두어 돌려도 화면이 기울지 않는다
  const h = R * 1e-4
  const [a, b] = [toSphere({ x: t.x + h, y: t.y }, R), toSphere({ x: t.x - h, y: t.y }, R)]
  const dx = [a[0] - b[0], a[1] - b[1], a[2] - b[2]]
  const ex = unit(dx.map((v, i) => v - dot(dx, f) * f[i]))
  const ey = [f[1] * ex[2] - f[2] * ex[1], f[2] * ex[0] - f[0] * ex[2], f[0] * ex[1] - f[1] * ex[0]]
  // 1 + Z를 0.1 밑으로 두지 않는다: 시선 반대편 가까운 지점이 무한대로 튀지 않게(그 자리는 어차피 판 밖이다)
  const screen = (d) => {
    const s = (2 * F) / Math.max(1 + dot(d, f), 0.1)
    return { x: center.x + s * dot(d, ex), y: center.y + s * dot(d, ey), z: dot(d, f), s }
  }
  const e = Math.max(R * 1e-4, 1e-9)
  return {
    // 자리만(배율 없이). 격자·종목 점은 끌 때마다 수백 개를 휘므로 배율용 투영 두 번을 아낀다
    at(p) {
      const q = screen(toSphere(p, R))
      return { x: (q.x - view.tx) / view.k, y: (q.y - view.ty) / view.k }
    },
    bend(p) {
      const q = screen(toSphere(p, R))
      const qx = screen(toSphere({ x: p.x + e, y: p.y }, R))
      const qy = screen(toSphere({ x: p.x, y: p.y + e }, R))
      const scale = Math.sqrt(Math.hypot(qx.x - q.x, qx.y - q.y) * Math.hypot(qy.x - q.x, qy.y - q.y)) / e
      return { x: (q.x - view.tx) / view.k, y: (q.y - view.ty) / view.k, f: scale / view.k }
    },
    // 시선에서 100°쯤 넘게 떨어진 방향은 그리지 않는다
    dir: (d) => (dot(d, f) < -0.2 ? null : screen(d)),
  }
}

// 지도 없이 하늘만 그릴 때의 시선 {x, y, F}. 보는 방향은 지도의 '전체' 보기와 같은 극이고, F는 지도를 판 전체에 맞췄을 때의 px/라디안이라
// (ClusterZoomMap의 skyK·R과 같은 값: 지도 크기가 약분된다) 지도와 별 간격이 같다
export function homeSky(freeW, freeH, w = freeW, h = freeH) {
  const F = Math.min(w, h) / (4 * Math.tan(SKY_REACH / 2))
  // 아주 납작한 판은 끝이 시선에서 100° 넘게 벌어져 별이 비므로(makeLens dir) 끝까지 담기는 만큼 키운다
  return { x: freeW / 2, y: freeH / 2, F: Math.max(F, Math.hypot(w, h) / 4.6) }
}
export const skyLens = ({ x, y, F }) => makeLens({ tx: x, ty: y, k: 1 }, { x, y }, 1, F)

// 시선이 원점일 때 지도 거리 reach가 화면에서 차지하는 거리(배율 1). '전체' 맞춤이 가장자리가 커지는 만큼 덜 확대하게 한다
export const fitReach = (reach, R) => 2 * R * Math.tan(reach / (2 * R))

// 2차원 뉴턴법으로 f(x) = 0을 푼다. 휘기는 가장자리에서 방향마다 늘어나는 정도가 달라, 한 배율로 나눠 고치면 맴돌며 늦게 맞았다
function solve2(f, x, h) {
  for (let i = 0; i < 8; i++) {
    const r = f(x)
    if (Math.hypot(r[0], r[1]) < 1e-3) break
    const [a, b] = [f([x[0] + h, x[1]]), f([x[0], x[1] + h])]
    const [j00, j01, j10, j11] = [(a[0] - r[0]) / h, (b[0] - r[0]) / h, (a[1] - r[1]) / h, (b[1] - r[1]) / h]
    const det = j00 * j11 - j01 * j10
    if (!det) break
    x = [x[0] - (j11 * r[0] - j01 * r[1]) / det, x[1] - (j00 * r[1] - j10 * r[0]) / det]
  }
  return x
}

// 배율 k로 바꾸되 화면 (px, py)에 그려진 지도 지점이 그 자리에 남는 view. 평면 식(px − (px − tx)·k'/k)은 휘기 전 자리를 지켜,
// 휜 그림에서는 시선에서 먼 커서일수록 확대할 때 밑의 지점이 밀렸다(MR !123 리뷰)
export function zoomAround(view, center, R, px, py, k) {
  const off = (p, v) => {
    const b = makeLens(v, center, R).bend({ x: p[0], y: p[1] })
    return [b.x * v.k + v.tx - px, b.y * v.k + v.ty - py]
  }
  const p = solve2((q) => off(q, view), [(px - view.tx) / view.k, (py - view.ty) / view.k], R * 1e-3)
  const [tx, ty] = solve2((t) => off(p, { k, tx: t[0], ty: t[1] }), [px - p[0] * k, py - p[1] * k], 0.01)
  return { k, tx, ty }
}

// 시선 지점이 원점에서 limit을 넘지 않게 tx·ty를 고친다. 끌어서 지도가 판 밖으로 다 사라지지 않게
export function clampLook(view, center, limit) {
  const t = { x: (center.x - view.tx) / view.k, y: (center.y - view.ty) / view.k }
  const d = Math.hypot(t.x, t.y)
  if (d <= limit) return { tx: view.tx, ty: view.ty }
  return { tx: center.x - (view.k * t.x * limit) / d, ty: center.y - (view.k * t.y * limit) / d }
}

// 별: 구 전체에 고르게(z를 −1~1에서 고르게 뽑으면 넓이가 고르다). 크기·밝기·반짝임 규칙은 starField(로그인 화면)와 같다.
// 1250개면 넓게 볼 때(1280×800) 판에 보이는 수가 예전 별(판 넓이 비례, 많아야 260개)과 비슷하다. 보이는 수가 390개쯤이면 끌기가 무거웠다(MR !123 리뷰).
// SKY_REACH를 줄이면 판에 담기는 하늘이 좁아져 같은 수로는 별이 성겨진다(55°일 때는 800개였다)
export function skyStars(n = 1250) {
  const rnd = seeded(17)
  return Array.from({ length: n }, (_, i) => {
    const z = 2 * rnd() - 1
    const a = 2 * Math.PI * rnd()
    const w = Math.sqrt(1 - z * z)
    const r = [0.5, 0.6, 0.7, 0.9, 1.1, 1.4][Math.floor(rnd() * 6)]
    return {
      d: [w * Math.cos(a), w * Math.sin(a), z], r, o: 0.25 + rnd() * 0.65,
      tw: i % 5 === 0 ? { animationDelay: `-${(rnd() * 6).toFixed(1)}s`, animationDuration: `${(3 + rnd() * 4).toFixed(1)}s` } : null,
    }
  })
}

// 천구 격자(지도 단위 꺾은선): 사분면 경계인 두 축과 극(지도 원점) 둘레 위도 원 20·40·60°. 구 위에서 축은 대원, 위도 원은 극을 둘러싼 원이라
// 돌리면 휘어 보여 오목한 면을 알아보게 한다
const DEG = Math.PI / 180
export function gridLines(R) {
  const axis = Array.from({ length: 65 }, (_, i) => R * (-80 + 2.5 * i) * DEG)
  const ring = (deg) => Array.from({ length: 97 }, (_, i) => {
    const a = (2 * Math.PI * i) / 96
    return { x: R * deg * DEG * Math.cos(a), y: R * deg * DEG * Math.sin(a) }
  })
  return [axis.map((x) => ({ x, y: 0 })), axis.map((y) => ({ x: 0, y })), ring(20), ring(40), ring(60)]
}

// 격자점마다 0~1의 고정 값(정수 해시). 성운 조각 한 장에 수십만 번 불려 seedUnit(글자 해시)보다 가벼운 것을 쓴다
function lattice(x, y, s) {
  let h = (Math.imul(x, 374761393) + Math.imul(y, 668265263) + Math.imul(s, 1442695041)) | 0
  h = Math.imul(h ^ (h >>> 13), 1274126177)
  return ((h ^ (h >>> 16)) >>> 0) / 4294967296
}
function valueNoise(x, y, s) {
  const [ix, iy] = [Math.floor(x), Math.floor(y)]
  const [fx, fy] = [x - ix, y - iy]
  const [u, v] = [fx * fx * (3 - 2 * fx), fy * fy * (3 - 2 * fy)]
  const top = lattice(ix, iy, s) + (lattice(ix + 1, iy, s) - lattice(ix, iy, s)) * u
  const bottom = lattice(ix, iy + 1, s) + (lattice(ix + 1, iy + 1, s) - lattice(ix, iy + 1, s)) * u
  return top + (bottom - top) * v
}
// 5겹을 겹쳐(fbm) 큰 덩어리 안에 잔결이 보이게 한다. 0~1
function fbm(x, y, s) {
  let [sum, amp, norm] = [0, 0.5, 0]
  for (let o = 0; o < 5; o++) {
    sum += amp * valueNoise(x * 2 ** o, y * 2 ** o, s + o * 101)
    norm += amp
    amp *= 0.5
  }
  return sum / norm
}

// 성운 조각 한 장의 투명도(size × size, 0~255). 잡음 좌표를 다른 잡음으로 한 번 비틀어 구름이 물결치듯 번지게 하고, 둥글게 감쇠시켜 가장자리를 0으로 만든다.
// dark면 잡음이 0.5를 지나는 가는 줄만 남겨 먼지 띠(바탕색으로 덮어 어둡게 그릴 것)를 만든다
export function cloudAlpha(size, seed, { dark = false } = {}) {
  const out = new Uint8ClampedArray(size * size)
  const cells = 3.5
  for (let y = 0; y < size; y++) {
    for (let x = 0; x < size; x++) {
      const [nx, ny] = [(x / size) * cells, (y / size) * cells]
      const warp = fbm(nx + 7.3, ny + 2.1, seed + 13) - 0.5
      const n = fbm(nx + 1.6 * warp, ny + 1.6 * warp, seed)
      const d = Math.hypot(x - size / 2 + 0.5, y - size / 2 + 0.5) / (size / 2)
      const fall = Math.max(0, 1 - d) ** 1.4
      const shape = dark ? Math.max(0, 1 - Math.abs(2 * n - 1) * 3.2) ** 2 : Math.min(1, Math.max(0, (n - 0.32) / 0.5)) ** 1.3
      out[y * size + x] = Math.round(255 * shape * fall)
    }
  }
  return out
}

// 성운 조각을 붙일 천구 위 자리: 85%는 극(지도) 둘레 70° 안에 모아 넓게 볼 때 늘 몇 장이 보이게 하고, 나머지는 하늘 어디든.
// size는 각 반지름(라디안), sprite는 조각 그림 번호(0·1·2 색 구름, 3 먼지 띠), turn은 돌림 각(도)
export function nebulaSpots(n = 14) {
  const rnd = seeded(29)
  const close = Math.round(n * 0.85)
  const cos70 = Math.cos(70 * DEG)
  return Array.from({ length: n }, (_, i) => {
    const z = i < close ? cos70 + (1 - cos70) * rnd() : 2 * rnd() - 1
    const a = 2 * Math.PI * rnd()
    const w = Math.sqrt(1 - z * z)
    return { d: [w * Math.cos(a), w * Math.sin(a), z], size: 0.22 + 0.4 * rnd(), sprite: i % 4, opacity: 0.35 + 0.45 * rnd(), turn: Math.round(360 * rnd()) }
  })
}
