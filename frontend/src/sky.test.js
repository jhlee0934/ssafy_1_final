import test from 'node:test'
import assert from 'node:assert/strict'
import { SKY_REACH, clampLook, cloudAlpha, fitReach, gridLines, makeLens, mapReach, nebulaSpots, skyRadius, skyStars, toSphere, zoomAround, homeSky, skyLens } from './sky.js'

const R = 100
const C = { x: 400, y: 300 }
// 지도 지점 t를 판 가운데에 두는 view
const looking = (t, k) => ({ k, tx: C.x - k * t.x, ty: C.y - k * t.y })
const near = (a, b, tol) => assert.ok(Math.abs(a - b) <= tol, `${a} ≉ ${b}`)

test('toSphere: 원점은 극, 극에서 각은 거리 ÷ R, 늘 단위 벡터', () => {
  assert.deepEqual(toSphere({ x: 0, y: 0 }, R), [0, 0, 1])
  const d = toSphere({ x: 30, y: 40 }, R)
  near(Math.acos(d[2]), 50 / R, 1e-12)
  near(Math.hypot(...d), 1, 1e-12)
  near(Math.atan2(d[1], d[0]), Math.atan2(40, 30), 1e-12)
})

test('makeLens: 시선 지점은 판 가운데 제자리이고 가운데 배율은 k다', () => {
  for (const k of [2, 80]) {
    const t = { x: 25, y: -40 }
    const lens = makeLens(looking(t, k), C, R)
    const b = lens.bend(t)
    near(b.x, t.x, 1e-6)
    near(b.y, t.y, 1e-6)
    near(b.f, 1, 1e-3)
    // 시선 곁 두 점: 휜 뒤 거리가 지도 거리와 3% 안(극에서 멀면 지름·둘레 방향 배율이 몇 % 다르다)
    const [p, q] = [lens.bend({ x: t.x + 0.5, y: t.y }), lens.bend({ x: t.x - 0.5, y: t.y + 0.3 })]
    near(Math.hypot(p.x - q.x, p.y - q.y), Math.hypot(1, 0.3), Math.hypot(1, 0.3) * 0.03)
  }
})

test('makeLens.at: bend와 같은 자리다', () => {
  const lens = makeLens(looking({ x: 20, y: -10 }, 2), C, R)
  for (const p of [{ x: 0, y: 0 }, { x: -70, y: 40 }, { x: 90, y: 90 }]) {
    const [a, b] = [lens.at(p), lens.bend(p)]
    assert.equal(a.x, b.x)
    assert.equal(a.y, b.y)
  }
})

test('makeLens: 시선에서 먼 곳일수록 커진다(오목한 면 안쪽)', () => {
  const lens = makeLens(looking({ x: 0, y: 0 }, 3), C, R)
  // 극에서 40° 떨어진 지점
  const far = lens.bend({ x: R * (40 * Math.PI) / 180, y: 0 })
  assert.ok(far.f > 1.05, far.f)
  assert.ok(lens.bend({ x: R * 0.1, y: 0 }).f < far.f)
})

test('makeLens: 시선이 원점이면 좌우·위아래 대칭이고, 화면 아래는 지도 +y다', () => {
  const lens = makeLens(looking({ x: 0, y: 0 }, 3), C, R)
  const [a, b] = [lens.bend({ x: 50, y: 0 }), lens.bend({ x: -50, y: 0 })]
  near(a.x, -b.x, 1e-9)
  near(a.y, 0, 1e-9)
  assert.ok(lens.bend({ x: 0, y: 30 }).y > 0)
})

test('makeLens.dir: 시선 방향은 판 가운데, 시선 반대쪽은 null', () => {
  const t = { x: 10, y: 20 }
  const lens = makeLens(looking(t, 4), C, R)
  const p = lens.dir(toSphere(t, R))
  near(p.x, C.x, 1e-6)
  near(p.y, C.y, 1e-6)
  assert.ok(p.s >= 4 * R)
  assert.equal(lens.dir(toSphere(t, R).map((v) => -v)), null)
})

test('makeLens: 끝을 지나 반대편 가까이 가도 무한대로 튀지 않는다', () => {
  const lens = makeLens(looking({ x: R * 0.9, y: 0 }, 3), C, R)
  const b = lens.bend({ x: -R * 1.1, y: 0 })
  assert.ok(Number.isFinite(b.x) && Number.isFinite(b.f))
})

test('zoomAround: 확대해도 커서 밑 지점이 휜 그림에서 제자리에 남는다', () => {
  const v = looking({ x: 30, y: -20 }, 2)
  const screenOf = (p, view) => {
    const b = makeLens(view, C, R).bend(p)
    return { x: b.x * view.k + view.tx, y: b.y * view.k + view.ty }
  }
  // 시선 가까이부터 판 가장자리 근처까지(시선에서 멀수록 평면 식과 휜 그림의 차이가 크다)
  for (const p of [{ x: 30, y: -20 }, { x: -60, y: -70 }, { x: 110, y: 40 }, { x: 80, y: -90 }]) {
    const at = screenOf(p, v)
    for (const k of [3.2, 1.3]) {
      const after = zoomAround(v, C, R, at.x, at.y, k)
      near(after.k, k, 1e-9)
      const s = screenOf(p, after)
      near(s.x, at.x, 0.5)
      near(s.y, at.y, 0.5)
    }
  }
})

test('fitReach: 시선이 원점일 때 지도 거리가 화면에서 차지하는 거리', () => {
  const lens = makeLens(looking({ x: 0, y: 0 }, 1), C, R)
  near(lens.bend({ x: 60, y: 0 }).x, fitReach(60, R), 1e-6)
  assert.ok(fitReach(60, R) > 60)
})

test('clampLook: 시선이 한계 밖이면 한계까지 당기고, 안이면 그대로다', () => {
  const inside = looking({ x: 30, y: 0 }, 2)
  assert.deepEqual(clampLook(inside, C, 50), { tx: inside.tx, ty: inside.ty })
  const out = clampLook(looking({ x: 0, y: -200 }, 2), C, 50)
  near((C.x - out.tx) / 2, 0, 1e-9)
  near((C.y - out.ty) / 2, -50, 1e-9)
})

test('mapReach·skyRadius: 가장 바깥 영역 끝이 SKY_REACH에 온다', () => {
  const map = { styles: [{ x: -30, y: -40, r: 10 }, { x: 20, y: 0, r: 5 }], parents: [] }
  assert.equal(mapReach(map), 60)
  near(mapReach(map) / skyRadius(map), SKY_REACH, 1e-12)
  // 스타일 없는 트리는 상위로 잰다
  assert.equal(mapReach({ styles: [], parents: [{ x: 3, y: 4, r: 1 }] }), 6)
})

test('skyStars: 구 위 단위 벡터로 늘 같은 자리에, 다섯에 하나만 반짝인다', () => {
  const stars = skyStars(500)
  assert.equal(stars.length, 500)
  assert.deepEqual(skyStars(500), stars)
  for (const s of stars) near(Math.hypot(...s.d), 1, 1e-9)
  assert.equal(stars.filter((s) => s.tw).length, 100)
  // 북·남 반구에 고르게
  const north = stars.filter((s) => s.d[2] > 0).length
  assert.ok(north > 200 && north < 300, north)
})

test('gridLines: 사분면 축 두 줄과 극 둘레 위도 원 셋', () => {
  const lines = gridLines(R)
  assert.equal(lines.length, 5)
  const [xAxis, yAxis, ...rings] = lines
  for (const p of xAxis) assert.equal(p.y, 0)
  for (const p of yAxis) assert.equal(p.x, 0)
  near(Math.max(...xAxis.map((p) => p.x)), (R * 80 * Math.PI) / 180, 1e-9)
  rings.forEach((ring, i) => {
    for (const p of ring) near(Math.hypot(p.x, p.y), (R * (20 * (i + 1)) * Math.PI) / 180, 1e-9)
    near(ring[0].x, ring.at(-1).x, 1e-9)
  })
})

test('cloudAlpha: 가장자리는 0이고 안쪽이 더 짙으며, 같은 씨앗이면 같은 그림이다', () => {
  for (const dark of [false, true]) {
    const n = 64
    const a = cloudAlpha(n, 3, { dark })
    assert.equal(a.length, n * n)
    for (const i of [0, n - 1, n * (n - 1), n * n - 1]) assert.equal(a[i], 0)
    const mean = (pick) => { let [s, c] = [0, 0]; for (let y = 0; y < n; y++) for (let x = 0; x < n; x++) if (pick(x, y)) { s += a[y * n + x]; c++ } return s / c }
    const inner = mean((x, y) => Math.hypot(x - n / 2, y - n / 2) < n / 4)
    const rim = mean((x, y) => Math.hypot(x - n / 2, y - n / 2) > n * 0.45)
    assert.ok(inner > rim, `${inner} ${rim}`)
    assert.deepEqual(cloudAlpha(n, 3, { dark }), a)
    assert.notDeepEqual(cloudAlpha(n, 4, { dark }), a)
  }
})

test('nebulaSpots: 늘 같은 자리이고 대부분 지도(극) 가까이에 있다', () => {
  const spots = nebulaSpots(20)
  assert.equal(spots.length, 20)
  assert.deepEqual(nebulaSpots(20), spots)
  for (const s of spots) {
    near(Math.hypot(...s.d), 1, 1e-9)
    assert.ok(s.sprite >= 0 && s.sprite < 4 && s.size > 0 && s.opacity > 0 && s.opacity <= 1)
  }
  const nearPole = spots.filter((s) => s.d[2] >= Math.cos((70 * Math.PI) / 180)).length
  assert.ok(nearPole >= 16, nearPole)
})

test('homeSky는 지도를 판에 맞췄을 때와 같은 배율이고, 납작한 판도 끝까지 별이 담긴다', () => {
  const R = 100 / SKY_REACH
  const k = 700 / (2 * fitReach(100, R))
  assert.ok(Math.abs(homeSky(1200, 700).F - k * R) < 1e-6)
  // 판의 모서리가 시선에서 별을 그리는 한계(dir이 null이 되는 약 101°)보다 안쪽이다
  const wide = homeSky(1600, 240)
  assert.ok(2 * Math.atan(Math.hypot(800, 120) / (2 * wide.F)) < (101 * Math.PI) / 180)
  const p = skyLens(wide).dir([0, 0, 1])
  assert.deepEqual([p.x, p.y], [800, 120])
})
