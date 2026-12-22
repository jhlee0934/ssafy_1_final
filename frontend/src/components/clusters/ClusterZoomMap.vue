<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { CLUSTER_ZOOM_HINT, bubbleTitle, formatPct, memberTitle, regionCount, regionTitle, signedChange, volStepName } from '../../copy.js'
import { PARENT_ZOOM, STYLE_ZOOM, hazeSpots, heldKeys, guestSpot, mapLayers, mapLevel, memberSpots, openPath, starFocus, shiftBy, shiftDot, skyStep, wrap, driftAt, dotLook, warmSpots, keepInside, starField } from '../../clusters.js'
import { mix } from '../../portfolio.js'
import { shortName } from '../../stocks.js'

// 종목 묶음 지도(3차 VFX 개편): 화면을 다 쓰는 어두운 우주 판.
// 줌아웃에서는 소군집이 점이 아니라 하나의 발광 성운 덩어리로 보이고, 줌인할수록 개별 별과 상관 선이 부드럽게 맺힌다.
// 처음 열릴 때는 상위 군집 이름이 하나씩 떠오른 뒤 군집들이 차례로 밝혀진다.
// 카메라 이동·종목 줌인·휠 확대 모두 부드러운 보간을 쓴다. 움직임 줄이기 설정이면 즉시 전환한다.
// 그라데이션·블러·변형 애니메이션은 이 파일에서만 쓴다(명세서 5.5의 예외)
const props = defineProps({
  map: { type: Object, required: true },
  selected: { type: String, default: null },
  // heldByCluster 결과. 로그인하지 않았으면 빈 Map
  held: { type: Map, default: () => new Map() },
  // 떠 있는 패널이 가린 가장자리(px). 고른 묶음은 가리지 않은 빈자리 가운데로 옮긴다
  inset: { type: Object, default: () => ({ l: 0, r: 0, t: 0, b: 0 }) },
  // 고른 종목(명세서 5.2 /stocks): { market, symbol, name, clusterId, role, fit, cap }. clusterId가 없으면 지도에 없는 종목이라 전체 보기로 둔다
  star: { type: Object, default: null },
  // 목록 행에 마우스를 올린 종목이 든 하위 묶음 id. 지도에서 어디인지 궤도로 알린다
  hover: { type: String, default: null },
  // 사이드바를 표로 넓게 펴면 지도가 거의 가려져 확대 단추를 감춘다
  controls: { type: Boolean, default: true },
  // 처음 구성의 빈 칸에서 넘어왔으면 조금 멀리서 다가오며 연다(명세서 5.5)
  entry: { type: Boolean, default: false },
})
// open: 종목 점 누르기, clear: 묶음 밖 빈 곳 누르기. 주소는 화면이 만든다(묶음 걸러 보기·필터를 남겨야 한다)
const emit = defineEmits(['select', 'open', 'clear'])

// SVG 속성에 쓸 실제 색 값. styles.css의 변수에서 읽는다
const root = getComputedStyle(document.documentElement)
const css = (name) => root.getPropertyValue(name).trim()
const GRADE_COLORS = [1, 2, 3, 4, 5].map((g) => css(`--grade-${g}`))
// 점수 없는 묶음은 등급 색이 아닌 회색
const NO_SCORE = css('--map-none')
const WHITE = css('--map-white')
const INK = css('--text')
const MUTED = css('--text-muted')
const GLOW = css('--accent')
const STAR = css('--map-star')
const BG = css('--surface')
const NEB = [css('--map-neb-1'), css('--map-neb-2')]

// 줌아웃(성운 덩어리) → 줌인(개별 종목 식별) 연속 전환 구간(px)
const DETAIL_START_PX = 48
const DETAIL_FULL_PX = 104
const NAME_CLUSTER_PX = 128
const NAME_DOT_PX = 5
const FONT = 12

const smoothstep = (lo, hi, x) => {
  const t = Math.min(Math.max((x - lo) / (hi - lo), 0), 1)
  return t * t * (3 - 2 * t)
}

const box = ref(null)
const size = reactive({ w: 0, h: 0 })
const view = reactive({ tx: 0, ty: 0, k: 1 })
const reduceMotion = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches
// 깊이별 원근 이동 세기(JMC-102). 처음 값이고 사용자가 화면을 보고 조절한다(설계 docs/superpowers/specs/2026-12-21-cluster-map-depth-design.md)
const DEPTH_CLUSTER = reduceMotion ? 0 : 0.025
const DEPTH_DOT = reduceMotion ? 0 : 0.1
const DOT_CAP = 0.12
// 원근의 가운데는 패널이 가리지 않은 빈자리가 아니라 판 가운데다: 패널을 접고 펼 때 점이 따라 움직이지 않게
const center = computed(() => ({ x: size.w / 2, y: size.h / 2 }))

// 첫 등장 순차 리빌: 상위 군집 문자가 먼저 하나씩 떠오른 뒤 군집과 고리가 차례로 밝혀진다
const introPhase = ref(reduceMotion ? 'done' : 'idle')
let introTimers = []
function finishIntro() {
  introTimers.forEach(clearTimeout)
  introTimers = []
  introPhase.value = 'done'
}
function startIntro() {
  if (reduceMotion) { introPhase.value = 'done'; return }
  introTimers.forEach(clearTimeout)
  introPhase.value = 'labels'
  introTimers = [
    setTimeout(() => { introPhase.value = 'glows' }, 460),
    setTimeout(() => { introPhase.value = 'done' }, 1550),
  ]
}

// '전체'는 가장 큰 묶음(좌표 원점)을 패널이 가리지 않은 빈자리 가운데에 두고 모든 묶음이 들어오게 맞춘다(명세서 5.2)
const reach = computed(() => ({ x: Math.max(-props.map.minX, props.map.maxX), y: Math.max(-props.map.minY, props.map.maxY) }))
const freeW = computed(() => Math.max(160, size.w - props.inset.l - props.inset.r))
const freeH = computed(() => Math.max(120, size.h - props.inset.t - props.inset.b))
const fitK = computed(() => Math.min(freeW.value / (2 * reach.value.x), freeH.value / (2 * reach.value.y)) * 0.95)
const clampK = (k) => Math.min(Math.max(k, fitK.value * 0.6), fitK.value * 40)

const freeCenter = () => ({ x: props.inset.l + freeW.value / 2, y: props.inset.t + freeH.value / 2 })
const fitView = () => ({ k: fitK.value, tx: props.inset.l + freeW.value / 2, ty: props.inset.t + freeH.value / 2 })
function clusterView(c, minK = 0) {
  const k = clampK(Math.max((Math.min(freeW.value, freeH.value) * 0.4) / c.r, minK))
  return { k, tx: props.inset.l + freeW.value / 2 - k * c.x, ty: props.inset.t + freeH.value / 2 - k * c.y }
}

// 부드러운 휠 확대 스무딩(목표 배율·커서 기준점으로 매 프레임 지수 보간)
let wheelGoal = null
let wheelFrame = 0
let wheelLast = 0
function stopWheel() {
  cancelAnimationFrame(wheelFrame)
  wheelFrame = 0
  wheelGoal = null
}
function runWheel(now) {
  if (!wheelGoal) { wheelFrame = 0; return }
  const dt = Math.min((now - wheelLast) / 1000, 0.05)
  wheelLast = now
  const alpha = 1 - Math.exp(-dt * 15)
  const ratio = wheelGoal.k / view.k
  if (Math.abs(ratio - 1) < 0.0006) {
    const k = wheelGoal.k
    const { px, py } = wheelGoal
    Object.assign(view, { tx: px - ((px - view.tx) * k) / view.k, ty: py - ((py - view.ty) * k) / view.k, k })
    wheelGoal = null
    wheelFrame = 0
    return
  }
  const nextK = view.k * (ratio ** alpha)
  const { px, py } = wheelGoal
  Object.assign(view, { tx: px - ((px - view.tx) * nextK) / view.k, ty: py - ((py - view.ty) * nextK) / view.k, k: nextK })
  wheelFrame = requestAnimationFrame(runWheel)
}

let frame = 0
let landTimer = 0
// go(묶음 고르기·'전체'·확대 단추·처음 맞춤) 동안은 배경(별·성운)을 옮기지 않는다.
let holdSky = false
const releaseSky = () => nextTick(() => { holdSky = false })
function stopGo() {
  cancelAnimationFrame(frame)
  clearTimeout(landTimer)
  holdSky = false
}

// 월드 좌표 중심 기준 카메라 비행: 화면 좌표(tx, ty)를 직접 보간하면 배율이 바뀔 때 옆으로 휙 휘어진다.
// 월드 중심(wx, wy)과 log(k)를 함께 보간해 별·군집 위치로 매끄럽게 줌인·이동한다.
function go(target, animate = true, opts = {}) {
  stopWheel()
  stopGo()
  holdSky = true
  if (!animate || reduceMotion) {
    Object.assign(view, target)
    return releaseSky()
  }
  const fc = freeCenter()
  const fromWx = (fc.x - view.tx) / view.k
  const fromWy = (fc.y - view.ty) / view.k
  const toWx = (fc.x - target.tx) / target.k
  const toWy = (fc.y - target.ty) / target.k
  const fromK = view.k
  const toK = target.k
  // 먼 다른 별로 옮겨 갈 때는 중간에 살짝 시야를 열었다가 별 위치로 빨려 들어가듯 줌인한다
  const distWorld = Math.hypot(toWx - fromWx, toWy - fromWy)
  const span = Math.max(freeW.value, freeH.value) / Math.min(fromK, toK)
  const farJump = opts.arc && distWorld > span * 0.45 && fromK > fitK.value * 1.4
  const dipK = farJump ? Math.max(fitK.value * 1.15, Math.min(fromK, toK) * 0.58) : null
  const dur = opts.duration ?? Math.round(Math.min(820, Math.max(480, 480 + Math.min(distWorld / (span || 1), 1.5) * 200)))
  const start = performance.now()
  const easeInOut = (t) => (t < 0.5 ? 4 * t * t * t : 1 - ((-2 * t + 2) ** 3) / 2)
  const easeOut = (t) => 1 - (1 - t) ** 3
  const curve = opts.arc ? easeInOut : easeOut
  const step = (now) => {
    const t = Math.min((now - start) / dur, 1)
    const e = curve(t)
    const wx = fromWx + (toWx - fromWx) * e
    const wy = fromWy + (toWy - fromWy) * e
    let k = fromK * ((toK / fromK) ** e)
    if (dipK) {
      // 포물선 딥(t=0.5에서 최대): 먼 별 이동 시 휙휙 튀지 않고 자연스럽게 아크 줌인
      const arc = 4 * t * (1 - t)
      const baseLog = Math.log(k)
      const dipLog = Math.log(dipK)
      k = Math.exp(baseLog + (dipLog - baseLog) * arc * 0.55)
    }
    Object.assign(view, { k, tx: fc.x - wx * k, ty: fc.y - wy * k })
    if (t < 1) frame = requestAnimationFrame(step)
  }
  frame = requestAnimationFrame(step)
  landTimer = setTimeout(() => {
    cancelAnimationFrame(frame)
    Object.assign(view, target)
    releaseSky()
  }, dur + 60)
}

function zoomAt(px, py, factor) {
  stopWheel()
  stopGo()
  const k = clampK(view.k * factor)
  Object.assign(view, { tx: px - ((px - view.tx) * k) / view.k, ty: py - ((py - view.ty) * k) / view.k, k })
}
function zoomButton(factor) {
  finishIntro()
  const k = clampK(view.k * factor)
  const [cx, cy] = [props.inset.l + freeW.value / 2, props.inset.t + freeH.value / 2]
  go({ k, tx: cx - ((cx - view.tx) * k) / view.k, ty: cy - ((cy - view.ty) * k) / view.k }, true, { duration: 420 })
}

const byId = computed(() => new Map(props.map.clusters.map((c) => [c.id, c])))
let ready = false
const starKey = computed(() => (props.star ? `${props.star.market}:${props.star.symbol}` : null))
const isStar = (m) => `${m.market}:${m.symbol}` === starKey.value
// 고른 종목의 점: 대표 종목이면 그 자리, 대표 종목 밖 소속이면 끼워 넣은 자리(clusters.js guestSpot)
const starSpot = (c) => memberSpots(c).find(isStar) ?? guestSpot(c, props.star)
function focusSelected(animate) {
  const sc = props.star && byId.value.get(props.star.clusterId)
  if (sc) {
    finishIntro()
    const f = starFocus(sc, starSpot(sc), { w: freeW.value, h: freeH.value }, NAME_CLUSTER_PX)
    const k = clampK(f.k)
    return go({ k, tx: props.inset.l + freeW.value / 2 - k * f.x, ty: props.inset.t + freeH.value / 2 - k * f.y }, animate, { arc: true, duration: 720 })
  }
  // 지도에 없는 종목을 골랐으면 가짜 별을 만들지 않고, 걸러 보던 묶음이 있어도 전체 보기로 둔다
  const c = props.star ? null : byId.value.get(props.selected)
  if (c) finishIntro()
  go(c ? clusterView(c) : fitView(), animate, { arc: !!c, duration: c ? 620 : 540 })
}
// clusterId까지 보는 까닭: 대표 종목 밖 소속은 종목 상세 응답이 와야 묶음을 알아 그때 다시 맞춘다
watch(() => [props.selected, starKey.value, props.star?.clusterId].join(), () => { if (ready) focusSelected(true) })
// 패널을 접거나 펴면 빈자리가 바뀌므로 고른 묶음을 다시 그 가운데로
watch(() => [props.inset.l, props.inset.r, props.inset.t, props.inset.b].join(), () => { if (ready) focusSelected(true) })
// 이미 고른 묶음을 다시 고르면 주소가 그대로라 위 감시가 돌지 않는다. 화면이 이것으로 다시 맞춘다
defineExpose({ refocus: () => focusSelected(true) })

// 끌기·두 손가락 확대. 조금이라도 끌었으면 손을 뗄 때의 클릭(묶음 고르기·종목 이동)을 무시한다
const pointers = new Map()
let drag = null
let pinch = null
let moved = false
const local = (e) => {
  const r = box.value.getBoundingClientRect()
  return { x: e.clientX - r.left, y: e.clientY - r.top }
}
function onDown(e) {
  if (e.target.closest?.('button')) return
  pointers.set(e.pointerId, local(e))
  if (pointers.size === 1) {
    moved = false
    drag = { ...local(e), tx: view.tx, ty: view.ty }
  } else if (pointers.size === 2) {
    const [a, b] = [...pointers.values()]
    pinch = Math.hypot(a.x - b.x, a.y - b.y)
    drag = null
  }
}
function onMove(e) {
  if (!pointers.has(e.pointerId)) return
  const p = local(e)
  pointers.set(e.pointerId, p)
  if (pinch && pointers.size === 2) {
    finishIntro()
    const [a, b] = [...pointers.values()]
    const d = Math.hypot(a.x - b.x, a.y - b.y)
    zoomAt((a.x + b.x) / 2, (a.y + b.y) / 2, d / pinch)
    pinch = d
    moved = true
  } else if (drag) {
    if (Math.hypot(p.x - drag.x, p.y - drag.y) > 4) {
      if (!moved) box.value.setPointerCapture?.(e.pointerId)
      moved = true
      finishIntro()
    }
    if (moved) {
      stopWheel()
      stopGo()
      Object.assign(view, { tx: drag.tx + p.x - drag.x, ty: drag.ty + p.y - drag.y })
    }
  }
}
function onUp(e) {
  pointers.delete(e.pointerId)
  const rest = [...pointers.values()]
  pinch = rest.length === 2 ? Math.hypot(rest[0].x - rest[1].x, rest[0].y - rest[1].y) : null
  drag = rest.length === 1 ? { ...rest[0], tx: view.tx, ty: view.ty } : null
}
// 스크롤 확대 스무딩: 휠을 굴릴 때마다 목표 배율을 쌓고 RAF로 부드럽게 따라간다
function onWheel(e) {
  e.preventDefault()
  finishIntro()
  const p = local(e)
  stopGo()
  if (reduceMotion) {
    zoomAt(p.x, p.y, Math.exp(-e.deltaY * 0.0022))
    return
  }
  const baseK = wheelGoal ? wheelGoal.k : view.k
  wheelGoal = { k: clampK(baseK * Math.exp(-e.deltaY * 0.0022)), px: p.x, py: p.y }
  if (!wheelFrame) {
    wheelLast = performance.now()
    wheelFrame = requestAnimationFrame(runWheel)
  }
}
const pickCluster = (c) => { if (!moved) { finishIntro(); emit('select', c.id) } }
// 닫힌 영역을 누르면 그 영역에 맞춰 부드럽게 확대한다
const openRegion = (r) => {
  if (!moved) {
    finishIntro()
    go(clusterView(r, fitK.value * (r.kind === 'style' ? STYLE_ZOOM : PARENT_ZOOM) * 1.08), true, { arc: true, duration: 640 })
  }
}
const openStock = (m) => { if (!moved) { finishIntro(); emit('open', { market: m.market, symbol: m.symbol }) } }
function onBlank(e) {
  if (!moved && !e.target.closest?.('.cluster, .region, .member, .zoom')) emit('clear')
}

const DRIFT_PX = reduceMotion ? 0 : 4
const clock = ref(0)
let clockFrame = 0
let clockAt = 0
function runClock(now) {
  if (now - clockAt >= 33) {
    clockAt = now
    clock.value = now / 1000
  }
  clockFrame = requestAnimationFrame(runClock)
}

let observer
const warmed = ref(0)
let warmTimer = 0
const idle = window.requestIdleCallback ?? ((fn) => setTimeout(() => { const t = performance.now(); fn({ timeRemaining: () => 8 - (performance.now() - t) }) }, 30))
const stopIdle = window.cancelIdleCallback ?? clearTimeout
let warmLeft = Infinity
function warm(deadline) {
  const left = warmSpots(props.map.clusters, () => deadline.timeRemaining() - 4)
  if (left < warmLeft) warmed.value++
  warmLeft = left
  warmTimer = left ? idle(warm) : 0
}
watch(() => props.map, () => { stopIdle(warmTimer); warmLeft = Infinity; warmTimer = idle(warm) }, { immediate: true })

onMounted(() => {
  if (!reduceMotion) clockFrame = requestAnimationFrame(runClock)
  observer = new ResizeObserver(([e]) => {
    const widened = e.contentRect.width !== size.w
    Object.assign(size, { w: e.contentRect.width, h: e.contentRect.height })
    if (size.w && widened) {
      focusSelected(false)
      if (!ready && !reduceMotion) {
        if (!props.selected && !props.star) startIntro()
        else introPhase.value = 'done'
        if (props.entry) {
          const to = { ...view }
          const [cx, cy] = [props.inset.l + freeW.value / 2, props.inset.t + freeH.value / 2]
          Object.assign(view, { k: to.k * 0.9, tx: cx - (cx - to.tx) * 0.9, ty: cy - (cy - to.ty) * 0.9 })
          go(to, true, { duration: 760 })
        }
      }
      ready = true
    }
  })
  observer.observe(box.value)
  box.value.addEventListener('wheel', onWheel, { passive: false })
})
onBeforeUnmount(() => {
  observer?.disconnect()
  box.value?.removeEventListener('wheel', onWheel)
  stopWheel()
  stopGo()
  finishIntro()
  cancelAnimationFrame(clockFrame)
  stopIdle(warmTimer)
})

const stars = computed(() => starField(size.w, size.h))

const sky = reactive({ x: 0, y: 0 })
const neb = reactive({ x: 0, y: 0 })
const clampTo = (v, m) => Math.max(-m, Math.min(m, v))
if (!reduceMotion) {
  watch(() => [view.tx, view.ty, view.k], ([tx, ty, k], [ptx, pty, pk]) => {
    if (holdSky) return
    const next = skyStep(sky, { tx: ptx, ty: pty, k: pk }, { tx, ty, k }, center.value)
    Object.assign(neb, { x: clampTo(neb.x + (next.x - sky.x) * 0.03, size.w * 0.08), y: clampTo(neb.y + (next.y - sky.y) * 0.03, size.h * 0.08) })
    Object.assign(sky, next)
  })
}

const charWidth = (ch) => (/[ㄱ-힣一-鿿]/.test(ch) ? FONT : FONT * 0.6)
function clip(text, max) {
  let [w, out] = [0, '']
  for (const ch of text) {
    w += charWidth(ch)
    if (w > max) return out.length >= 2 ? `${out.trimEnd()}…` : null
    out += ch
  }
  return out
}
const unit = (px) => px / view.k
function wrap2(text, max) {
  if (clip(text, max) === text) return [text]
  const words = text.split(' ')
  let first = ''
  while (words.length > 1 && clip(`${first} ${words[0]}`.trim(), max) === `${first} ${words[0]}`.trim()) first = `${first} ${words.shift()}`.trim()
  return first ? [first, clip(words.join(' '), max)].filter(Boolean) : [clip(text, max)].filter(Boolean)
}

const LOOKS = [NO_SCORE, ...GRADE_COLORS].map((color, g) => ({
  g, color, dot: mix(color, WHITE, 0.15), light: mix(color, WHITE, 0.55), spark: mix(color, WHITE, 0.85), gradeName: volStepName(g),
}))
const mine = computed(() => heldKeys(props.held))

function segsOf(c, spots) {
  return c.bones.map((l) => ({
    x1: spots[l.a].x, y1: spots[l.a].y, x2: spots[l.b].x, y2: spots[l.b].y,
    opacity: 0.12 + 0.5 * Math.min(Math.max((l.corr - 0.3) / 0.5, 0), 1),
  }))
}

function lift(c) {
  const p = shiftBy(c, DEPTH_CLUSTER * c.z, view, center.value)
  return { ...c, ...p, move: `translate(${p.x - c.x} ${p.y - c.y})` }
}

// 3단 지도 + 경계 구간 부드러운 VFX 페이드
const level = computed(() => mapLevel(view.k, fitK.value))
const path = computed(() => openPath(props.map, props.star?.clusterId ?? props.selected))
const layers = computed(() => mapLayers(props.map, level.value, path.value))
const zoomRatio = computed(() => view.k / (fitK.value || 1))
// 스타일·상위 경계에 가까워질수록 테두리와 베일이 부드럽게 옅어져 갑자기 뚝 끊기는 괴리를 없앤다
const regionFade = (kind) => (kind === 'style'
  ? 1 - smoothstep(STYLE_ZOOM * 0.72, STYLE_ZOOM * 1.02, zoomRatio.value) * 0.65
  : 1 - smoothstep(PARENT_ZOOM * 0.75, PARENT_ZOOM * 1.02, zoomRatio.value) * 0.65)

const onScreen = (c, pad = 0) => {
  const r = c.r * (1 + pad)
  return (c.x + r) * view.k + view.tx >= 0 && (c.x - r) * view.k + view.tx <= size.w && (c.y + r) * view.k + view.ty >= 0 && (c.y - r) * view.k + view.ty <= size.h
}
// 닫힌 영역 안의 하위 묶음은 줌아웃 시 개별 점 대신 하나의 부드러운 성운 덩어리로 비친다
const ghostAll = computed(() => layers.value.closed.map((c, idx) => ({ ...c, ...LOOKS[c.grade ?? 0], idx })))
const ghosts = computed(() => ghostAll.value.map(lift).filter(onScreen))
const regionAll = computed(() => layers.value.regions.map((r, idx) => ({ ...r, idx, held: r.inside.some((id) => mine.value.get(id)?.size) })))
const regions = computed(() => regionAll.value.filter(onScreen).map((r) => {
  const px = r.r * view.k
  const fade = regionFade(r.kind)
  return { ...r, px, fade, hl: !!props.hover && r.inside.includes(props.hover), lines: px < 30 ? [] : [...wrap2(r.name, Math.max(px * 2, 90)), px >= 46 && regionCount(r.kind, r.kids.length)].filter(Boolean) }
}))
const frames = computed(() => layers.value.frames.filter(onScreen))

// 내 종목만 줌아웃 덩어리 안에서 광점으로 표시할 때 쓴다
function heldOnlySpots(c, isMine) {
  const keys = mine.value.get(c.id)
  if (!keys?.size) return []
  return hazeSpots(c).filter(isMine).map((m) => ({ ...m, r: Math.max(m.r, unit(2.5)) }))
}

// 화면 밖 묶음은 그리지 않는다
const shown = computed(() => {
  warmed.value
  return layers.value.open.map((c) => [c, lift(c)]).filter(([, s]) => onScreen(s, DOT_CAP)).map(([c, s], idx) => {
    const k = view.k
    const look = LOOKS[c.grade ?? 0]
    const px = c.r * k
    const keys = mine.value.get(c.id)
    const held = keys?.size ?? 0
    const riskShare = props.held.get(c.id)?.riskShare ?? null
    const starHere = !!props.star && c.id === props.star.clusterId
    // 연속 줌 알파: 48px 미만은 순수 성운 덩어리(0), 48~104px 구간에서 개별 별이 부드럽게 맺힘(0→1)
    const alpha = starHere ? 1 : smoothstep(DETAIL_START_PX, DETAIL_FULL_PX, px)
    const detail = alpha > 0.02
    const isMine = (m) => keys?.has(`${m.market}:${m.symbol}`) ?? false
    const base = detail ? memberSpots(c) : null
    const members = detail && starHere && !base.some(isStar) ? [...base, guestSpot(c, props.star)] : base
    const spots = detail ? members.map((m) => {
      const own = isMine(m)
      const chosen = starHere && isStar(m)
      const dl = dotLook(m.z, own || chosen)
      const r = m.r * dl.scale
      const at = keepInside(shiftDot(m, DEPTH_CLUSTER * c.z, DEPTH_DOT * m.z, DOT_CAP * c.r, view, center.value), s, 0.95 * c.r - r)
      return { ...m, ...dl, ...at, r, held: own, chosen }
    }) : []
    const heldBeacons = !detail && held ? heldOnlySpots(c, isMine) : []
    const names = detail && px >= NAME_CLUSTER_PX
    const change = c.change != null ? `어제 ${signedChange(c.change)}` : null
    const lines = alpha > 0.55 || px < 26 ? []
      : held ? [riskShare != null ? formatPct(riskShare) : `내 종목 ${held}`, px >= 34 && c.hubName && clip(c.hubName, px * 1.7), px >= 50 && change].filter(Boolean)
        : [px >= 30 && c.hubName && clip(c.hubName, px * 1.7), px >= 40 && clip(look.gradeName, px * 1.7), px >= 50 && change].filter(Boolean)
    return {
      ...s, ...look, idx, alpha, detail, held, picked: c.id === props.selected, lines,
      title: alpha > 0.45 ? clip([c.name, look.gradeName, change].filter(Boolean).join(' · '), Math.max(px * 1.6, 260)) : null,
      spots: placeNames(spots, names), heldBeacons,
    }
  })
})

const labels = computed(() => [...layered.value.flatMap((c) => {
  if (c.title) return [{ key: `${c.id}-t`, x: c.x, y: c.y - c.r - unit(10), text: c.title, size: unit(FONT + 1), weight: 700, fill: INK, opacity: Math.min(1, (c.alpha - 0.45) / 0.35), kind: 'cluster', idx: c.idx }]
  return c.lines.map((line, i) => ({
    key: `${c.id}-${i}`, x: c.x, y: c.y + unit((i - (c.lines.length - 1) / 2) * 16 + 4), text: line,
    size: unit(i === 0 && c.held ? FONT + 3 : FONT - 1), weight: i === 0 && c.held ? 700 : 400, fill: i === 0 && c.held ? WHITE : INK, opacity: 1 - c.alpha, kind: 'cluster', idx: c.idx,
  }))
}), ...regions.value.flatMap((r) => r.lines.map((line, i) => {
  const count = i === r.lines.length - 1 && r.px >= 46
  return { key: `${r.id}-${i}`, x: r.x, y: r.y + unit((i - (r.lines.length - 1) / 2) * 18 + 4), text: line,
    size: unit(count ? FONT - 1 : FONT + 2), weight: count ? 400 : 700, fill: count ? MUTED : WHITE, opacity: r.fade, kind: 'region', idx: r.idx }
})), ...frames.value.map((s, idx) => ({ key: `f-${s.id}`, x: s.x, y: s.y - s.r - unit(10), text: s.name, size: unit(FONT + 1), weight: 700, fill: MUTED, opacity: 0.8, kind: 'frame', idx }))])

const STAR_NAME_DROP = 18
function placeNames(spots, on) {
  if (!on && !spots.some((m) => m.chosen)) return spots
  const k = view.k
  const boxes = []
  const rank = (m) => (m.chosen ? 2 : 0) + (m.held ? 1 : 0)
  const order = [...spots.keys()].sort((a, b) => (rank(spots[b]) - rank(spots[a])) || spots[b].r - spots[a].r)
  for (const i of order) {
    const m = spots[i]
    if (!m.chosen && (!on || (!m.held && m.r * k < NAME_DOT_PX))) continue
    const text = clip(shortName(m.name, m.market) || m.symbol, m.chosen ? 200 : 120)
    if (!text) continue
    const w = [...text].reduce((t, ch) => t + charWidth(ch) * ((FONT - 1) / FONT), 0) + 4
    const drop = m.chosen ? STAR_NAME_DROP : 0
    const box = { l: m.x * k - w / 2, r: m.x * k + w / 2, t: (m.y + m.r) * k + 1 + drop, b: (m.y + m.r) * k + FONT + 4 + drop }
    if (!m.chosen && boxes.some((o) => box.l < o.r && box.r > o.l && box.t < o.b && box.b > o.t)) continue
    boxes.push(box)
    spots[i] = { ...m, label: text }
  }
  return spots
}

const layered = computed(() => [...shown.value].sort((a, b) => (a.held ? 1 : 0) + (a.picked ? 2 : 0) - (b.held ? 1 : 0) - (b.picked ? 2 : 0)))

const drawn = computed(() => layered.value.map((c) => {
  if (!c.detail) return c
  const amp = unit(DRIFT_PX) * c.alpha
  const spots = c.spots.map((m) => {
    const d = driftAt(m.wob, clock.value, amp * m.sway)
    return { ...m, x: m.x + d.x, y: m.y + d.y }
  })
  return { ...c, spots, byDepth: [...spots].sort((a, b) => a.z - b.z), segs: segsOf(c, spots) }
}))

// 순차 리빌용 지연 스타일
const orbDelay = (idx) => ({ '--d': `${Math.min(idx, 12) * 75}ms` })
const labelDelay = (idx) => ({ '--d': `${Math.min(idx, 8) * 120}ms` })
</script>

<template>
  <div ref="box" class="space" :data-intro="introPhase" @pointerdown="onDown" @pointermove="onMove" @pointerup="onUp" @pointercancel="onUp" @click="onBlank">
    <!-- 키보드·화면 낭독기로는 패널의 고르기 상자로 같은 묶음을 고른다 -->
    <svg v-if="size.w" :width="size.w" :height="size.h" aria-hidden="true">
      <defs>
        <!-- 군집 외곽 성운 -->
        <radialGradient v-for="l in LOOKS" :id="`cm-rg-${l.g}`" :key="l.g" cx="50%" cy="50%" r="50%">
          <stop offset="0" :stop-color="l.color" stop-opacity="0.28" />
          <stop offset="0.65" :stop-color="l.color" stop-opacity="0.12" />
          <stop offset="1" :stop-color="l.color" stop-opacity="0" />
        </radialGradient>
        <!-- 줌아웃 시 소군집을 점 대신 하나의 발광 덩어리로 보여 주는 중심 성단 그라데이션 -->
        <radialGradient v-for="l in LOOKS" :id="`cm-core-${l.g}`" :key="`c${l.g}`" cx="50%" cy="50%" r="50%">
          <stop offset="0" :stop-color="l.light" stop-opacity="0.72" />
          <stop offset="0.32" :stop-color="l.dot" stop-opacity="0.46" />
          <stop offset="0.68" :stop-color="l.color" stop-opacity="0.18" />
          <stop offset="1" :stop-color="l.color" stop-opacity="0" />
        </radialGradient>
        <!-- 상위·스타일 영역의 부드러운 성운 베일(원 테두리만 둥둥 떠 보이는 괴리 완화) -->
        <radialGradient id="cm-region-veil" cx="50%" cy="50%" r="50%">
          <stop offset="0" :stop-color="GLOW" stop-opacity="0.09" />
          <stop offset="0.72" :stop-color="GLOW" stop-opacity="0.04" />
          <stop offset="1" :stop-color="GLOW" stop-opacity="0" />
        </radialGradient>
        <radialGradient id="cm-region-hl" cx="50%" cy="50%" r="50%">
          <stop offset="0" :stop-color="GLOW" stop-opacity="0.2" />
          <stop offset="0.7" :stop-color="GLOW" stop-opacity="0.08" />
          <stop offset="1" :stop-color="GLOW" stop-opacity="0" />
        </radialGradient>
        <radialGradient v-for="l in LOOKS" :id="`cm-dot-${l.g}`" :key="`d${l.g}`" cx="50%" cy="50%" r="50%">
          <stop offset="0" :stop-color="l.light" stop-opacity="0.95" />
          <stop offset="0.4" :stop-color="l.dot" stop-opacity="0.82" />
          <stop offset="0.72" :stop-color="l.dot" stop-opacity="0.4" />
          <stop offset="1" :stop-color="l.dot" stop-opacity="0" />
        </radialGradient>
        <radialGradient v-for="l in LOOKS" :id="`cm-soft-${l.g}`" :key="`s${l.g}`" cx="50%" cy="50%" r="50%">
          <stop offset="0" :stop-color="l.light" stop-opacity="0.6" />
          <stop offset="0.5" :stop-color="l.dot" stop-opacity="0.45" />
          <stop offset="1" :stop-color="l.dot" stop-opacity="0" />
        </radialGradient>
        <radialGradient v-for="l in LOOKS" :id="`cm-halo-${l.g}`" :key="`h${l.g}`" cx="50%" cy="50%" r="50%">
          <stop offset="0.3" :stop-color="l.light" stop-opacity="0.35" />
          <stop offset="0.6" :stop-color="l.dot" stop-opacity="0.12" />
          <stop offset="1" :stop-color="l.dot" stop-opacity="0" />
        </radialGradient>
        <radialGradient id="cm-dot-held" cx="50%" cy="50%" r="50%">
          <stop offset="0" :stop-color="WHITE" />
          <stop offset="0.45" :stop-color="WHITE" stop-opacity="0.9" />
          <stop offset="0.75" :stop-color="GLOW" stop-opacity="0.4" />
          <stop offset="1" :stop-color="GLOW" stop-opacity="0" />
        </radialGradient>
        <radialGradient v-for="(c, i) in NEB" :id="`cm-neb-${i}`" :key="`n${i}`" cx="50%" cy="50%" r="50%">
          <stop offset="0" :stop-color="c" :stop-opacity="i ? 0.12 : 0.22" />
          <stop offset="1" :stop-color="c" stop-opacity="0" />
        </radialGradient>
        <filter id="cm-glow" x="-60%" y="-60%" width="220%" height="220%"><feGaussianBlur :stdDeviation="5 / view.k" /></filter>
        <filter id="cm-soft-glow" x="-40%" y="-40%" width="180%" height="180%"><feGaussianBlur :stdDeviation="3 / view.k" /></filter>
      </defs>
      <g :transform="`translate(${neb.x} ${neb.y})`">
        <ellipse :cx="size.w * 0.42" :cy="size.h * 0.45" :rx="size.w * 0.38" :ry="size.h * 0.42" fill="url(#cm-neb-0)" />
        <ellipse :cx="size.w * 0.7" :cy="size.h * 0.75" :rx="size.w * 0.3" :ry="size.h * 0.3" fill="url(#cm-neb-1)" />
      </g>
      <g>
        <circle v-for="(s, i) in stars" :key="i" :cx="wrap(s.x + sky.x * s.f, size.w)" :cy="wrap(s.y + sky.y * s.f, size.h)" :r="s.r" :fill="STAR"
                :opacity="s.o" :class="{ tw: s.tw }" :style="s.tw" />
      </g>
      <g :transform="`translate(${view.tx} ${view.ty}) scale(${view.k})`">
        <!-- 닫힌 영역 안 소군집: 줌아웃에서는 개별 점 대신 발광 성운 덩어리로 표현 -->
        <g v-for="c in ghosts" :key="`gh-${c.id}`" class="ghost orb-reveal" :style="orbDelay(c.idx)">
          <g :transform="c.move">
            <g class="breathe" :style="c.idle">
              <circle :cx="c.x" :cy="c.y" :r="c.r * 1.15" :fill="`url(#cm-rg-${c.g})`" />
              <circle :cx="c.x" :cy="c.y" :r="c.r * 0.85" :fill="`url(#cm-core-${c.g})`" class="bloom" />
            </g>
          </g>
        </g>
        <circle v-for="s in frames" :key="`f-${s.id}`" :cx="s.x" :cy="s.y" :r="s.r" fill="none" :stroke="MUTED" stroke-opacity="0.24"
                stroke-width="1" vector-effect="non-scaling-stroke" class="ghost" />
        <!-- 상위·스타일 영역: 부드러운 성운 베일 + 외곽 빛무리 VFX -->
        <g v-for="r in regions" :key="`r-${r.id}`" class="region orb-reveal" :style="{ ...orbDelay(r.idx), opacity: r.fade }" @click="openRegion(r)">
          <title>{{ regionTitle(r.kind, r) }}</title>
          <circle :cx="r.x" :cy="r.y" :r="r.r" :fill="r.hl || r.held ? 'url(#cm-region-hl)' : 'url(#cm-region-veil)'" class="region-veil" />
          <circle :cx="r.x" :cy="r.y" :r="r.r" fill="none" :stroke="r.hl || r.held ? GLOW : MUTED" :stroke-width="r.hl || r.held ? 5 : 3"
                  :opacity="r.hl || r.held ? 0.38 : 0.16" filter="url(#cm-soft-glow)" vector-effect="non-scaling-stroke" />
          <circle :cx="r.x" :cy="r.y" :r="r.r" fill="transparent" :stroke="r.hl ? WHITE : r.held ? GLOW : MUTED" :stroke-opacity="r.hl || r.held ? 0.85 : 0.42"
                  :stroke-width="r.kind === 'style' ? 1.4 : 1" :stroke-dasharray="r.kind === 'style' ? null : '5 5'" vector-effect="non-scaling-stroke" class="region-ring" />
        </g>
        <!-- 열린 소군집: 줌아웃은 한 덩어리 성운, 줌인할수록 개별 종목 별과 선이 연속 페이드인 -->
        <g v-for="c in drawn" :key="c.id" class="cluster orb-reveal" :style="orbDelay(c.idx)" @click="pickCluster(c)">
          <title>{{ bubbleTitle(c) }}</title>
          <template v-if="c.held">
            <circle :cx="c.x" :cy="c.y" :r="c.r" fill="none" :stroke="GLOW" stroke-width="5" opacity="0.35" filter="url(#cm-glow)" vector-effect="non-scaling-stroke" />
            <circle class="pulse" :cx="c.x" :cy="c.y" :r="c.r + unit(3)" fill="none" :stroke="GLOW" stroke-width="1.2" vector-effect="non-scaling-stroke" />
          </template>
          <circle :cx="c.x" :cy="c.y" :r="c.r * 1.1" :fill="`url(#cm-rg-${c.g})`" />
          <!-- 발광 성운 덩어리: 줌인(alpha → 1)에 따라 서서히 옅어지며 안의 개별 별을 드러낸다 -->
          <g v-if="c.alpha < 0.98" :transform="c.move" :opacity="1 - c.alpha * 0.82" class="haze">
            <g class="breathe" :style="c.idle">
              <circle :cx="c.x" :cy="c.y" :r="c.r * 0.9" :fill="`url(#cm-core-${c.g})`" class="bloom" />
            </g>
            <circle v-for="(m, i) in c.heldBeacons" :key="`h${i}`" :cx="m.x" :cy="m.y" :r="m.r" :fill="WHITE" />
          </g>
          <circle v-if="(c.picked && !star) || c.id === hover" class="orbit" :cx="c.x" :cy="c.y" :r="c.r + unit(9)" fill="none" :stroke="WHITE" stroke-width="1"
                  stroke-dasharray="2 5" vector-effect="non-scaling-stroke" />
          <!-- 개별 종목 별과 상관 선: alpha(0→1)에 따라 부드럽게 나타난다 -->
          <g v-if="c.detail" :opacity="c.alpha">
            <line v-for="(s, i) in c.segs" :key="`l${i}`" :x1="s.x1" :y1="s.y1" :x2="s.x2" :y2="s.y2" :stroke="WHITE"
                  :stroke-opacity="s.opacity * c.alpha" stroke-width="1" vector-effect="non-scaling-stroke" />
            <g v-for="m in c.byDepth" :key="`${m.market}:${m.symbol}`" class="member" @click.stop="openStock(m)">
              <title>{{ memberTitle(m) }}</title>
              <circle v-if="m.held" :cx="m.x" :cy="m.y" :r="m.r + unit(3)" :fill="GLOW" opacity="0.3" filter="url(#cm-glow)" />
              <circle v-else :cx="m.x" :cy="m.y" :r="m.r * 1.9" :fill="`url(#cm-halo-${c.g})`" :opacity="m.fade * 0.4"
                      :style="{ ...m.idle, '--fade': m.fade }" class="halo" />
              <g :class="{ glint: !m.held }" :style="m.idle" class="bloom">
                <circle :cx="m.x" :cy="m.y" :r="m.r * 1.3" :fill="m.held ? 'url(#cm-dot-held)' : `url(#cm-${m.soft ? 'soft' : 'dot'}-${c.g})`" :opacity="m.fade" :style="{ '--fade': m.fade }" class="dot" />
                <circle :cx="m.x" :cy="m.y" :r="unit(m.spark)" :fill="m.held ? WHITE : c.spark" :opacity="Math.min(1, m.fade + 0.2)" class="spark" />
              </g>
              <g v-if="m.flare" :transform="`translate(${m.x} ${m.y})`" class="spark-at">
                <g :class="{ flare: !m.held }" :style="m.idle" :opacity="m.held ? 1 : 0.5">
                  <ellipse :rx="unit(m.spark * 4.5)" :ry="unit(0.45)" :fill="m.held ? WHITE : c.spark" />
                  <ellipse :rx="unit(0.45)" :ry="unit(m.spark * 4.5)" :fill="m.held ? WHITE : c.spark" />
                </g>
              </g>
              <circle v-if="m.chosen" class="star-orbit" :cx="m.x" :cy="m.y" :r="m.r * 1.3 + unit(8)" fill="none" :stroke="WHITE" stroke-width="1.2"
                      stroke-dasharray="2 4" vector-effect="non-scaling-stroke" />
              <text v-if="m.label" :x="m.x" :y="m.y + m.r + unit(FONT + 1 + (m.chosen ? STAR_NAME_DROP : 0))" :font-size="unit(m.chosen ? FONT + 1 : FONT - 1)"
                    :font-weight="m.held || m.chosen ? 700 : 400" :fill="m.held || m.chosen ? WHITE : MUTED" :stroke="BG" :stroke-width="unit(3)" paint-order="stroke"
                    text-anchor="middle" class="label">{{ m.label }}</text>
            </g>
          </g>
        </g>
        <text v-for="l in labels" :key="l.key" :x="l.x" :y="l.y" :font-size="l.size" :font-weight="l.weight" :fill="l.fill" :opacity="l.opacity"
              :stroke="BG" :stroke-width="unit(3)" paint-order="stroke" text-anchor="middle"
              class="label" :class="l.kind === 'region' ? 'region-label' : 'cluster-label'" :style="labelDelay(l.idx)">{{ l.text }}</text>
      </g>
    </svg>
    <div v-if="controls" class="zoom" :style="{ right: `${inset.r + 16}px`, bottom: `${inset.b + 16}px` }" role="group" aria-label="지도 확대">
      <button type="button" @click="zoomButton(1.6)">확대</button>
      <button type="button" @click="zoomButton(1 / 1.6)">축소</button>
      <button type="button" @click="go(fitView(), true, { arc: true, duration: 600 })">전체</button>
      <span class="hint">{{ CLUSTER_ZOOM_HINT }}</span>
    </div>
  </div>
</template>

<style scoped>
.space { position: absolute; inset: 0; overflow: hidden; background: var(--surface); touch-action: none; cursor: grab; user-select: none; }
.space:active { cursor: grabbing; }
svg { display: block; }
.cluster, .member { cursor: pointer; }
.haze, .label, .ghost, .halo, .spark, .spark-at, .star-orbit, .region-veil { pointer-events: none; }
.region { cursor: zoom-in; transition: opacity 280ms ease; }
.region-ring { transition: stroke-opacity 240ms ease, stroke 240ms ease; }
.region:hover .region-ring { stroke-opacity: 0.9; }
.dot { transition: opacity 150ms; }
.member:hover .dot { opacity: calc(var(--fade, 1) * 0.8); }

/* 첫 등장 순차 리빌: 1) 상위 군집 문자 떠오름(labels) → 2) 군집·영역 빛무리 하나씩 밝혀짐(glows) */
@keyframes reveal-text {
  from { opacity: 0; transform: translateY(8px); }
  to { opacity: 1; transform: none; }
}
@keyframes reveal-orb {
  from { opacity: 0; transform: scale(0.86); }
  to { opacity: 1; transform: scale(1); }
}
.space[data-intro='idle'] .region-label,
.space[data-intro='idle'] .cluster-label,
.space[data-intro='idle'] .orb-reveal { opacity: 0; }
.space[data-intro='labels'] .orb-reveal,
.space[data-intro='labels'] .cluster-label { opacity: 0; }
.space[data-intro='labels'] .region-label {
  animation: reveal-text 520ms cubic-bezier(0.22, 1, 0.36, 1) var(--d, 0ms) both;
}
.space[data-intro='glows'] .orb-reveal {
  transform-box: fill-box; transform-origin: center;
  animation: reveal-orb 680ms cubic-bezier(0.22, 1, 0.36, 1) var(--d, 0ms) both;
}
.space[data-intro='glows'] .cluster-label {
  animation: reveal-text 480ms ease var(--d, 0ms) both;
}

.zoom { position: absolute; z-index: 3; display: flex; align-items: center; gap: 0.375rem; padding: 0.375rem; background: var(--map-panel);
  backdrop-filter: blur(14px); -webkit-backdrop-filter: blur(14px); border: 1px solid var(--map-line); color: var(--text); }
.zoom button { min-height: 2.25rem; padding: 0 0.75rem; white-space: nowrap; border: 1px solid rgb(255 255 255 / 0.28); background: rgb(255 255 255 / 0.04);
  color: var(--text); font: inherit; font-size: var(--fs-sm); font-weight: 600; cursor: pointer; transition: background-color 150ms; }
.zoom button:hover { background: rgb(255 255 255 / 0.12); }
.zoom button:focus-visible { outline: 2px solid var(--accent); outline-offset: 1px; }
.hint { padding: 0 0.5rem; font-size: var(--fs-sm); color: var(--text-muted); }
@keyframes tw { 0%, 100% { opacity: 0.15; } 50% { opacity: 0.95; } }
.tw { animation: tw 5s ease-in-out infinite; }
@keyframes pulse { 0% { transform: scale(1); opacity: 0.85; } 100% { transform: scale(1.35); opacity: 0; } }
.pulse { transform-box: fill-box; transform-origin: center; animation: pulse 2.4s ease-out infinite; }
@keyframes spin { to { transform: rotate(360deg); } }
.orbit { transform-box: fill-box; transform-origin: center; animation: spin 40s linear infinite; }
.star-orbit { transform-box: fill-box; transform-origin: center; animation: spin 14s linear infinite; }
@keyframes glint { 0%, 100% { opacity: 1; } 50% { opacity: 0.6; } }
@keyframes breathe { 0%, 100% { opacity: 1; } 50% { opacity: 0.78; } }
@keyframes halo { 0%, 100% { opacity: calc(var(--fade) * 0.15); } 50% { opacity: calc(var(--fade) * 0.65); } }
.glint { animation: glint var(--tw) ease-in-out var(--twd) infinite; }
.breathe { animation: breathe var(--br) ease-in-out var(--brd) infinite; }
.halo { animation: halo var(--hw) ease-in-out var(--hwd) infinite; }
.bloom, .halo { mix-blend-mode: screen; }
@keyframes flare { 0%, 100% { transform: scale(0.55); opacity: 0.35; } 50% { transform: scale(1); opacity: 0.9; } }
.flare { animation: flare var(--hw) ease-in-out var(--hwd) infinite; }
@media (prefers-reduced-motion: reduce) {
  .tw, .pulse, .orbit, .star-orbit, .glint, .breathe, .halo, .flare,
  .region-label, .cluster-label, .orb-reveal { animation: none; }
}
@media (max-width: 80rem) { .hint { display: none; } }
@media (max-width: 48rem) {
  .zoom { flex-direction: column; }
  .zoom button { min-height: 2.75rem; min-width: 2.75rem; }
  .hint { display: none; }
}
</style>
