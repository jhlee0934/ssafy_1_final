<script setup>
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { CLUSTER_ZOOM_HINT, bubbleTitle, formatPct, memberTitle, regionCount, regionTitle, signedChange, volStepName } from '../../copy.js'
import { PARENT_ZOOM, STYLE_ZOOM, hazeSpots, heldKeys, guestSpot, mapLayers, mapLevel, memberSpots, openPath, starFocus, shiftBy, shiftDot, dotLook, warmSpots, keepInside, wrapName } from '../../clusters.js'
import { clampLook, cloudAlpha, fitReach, gridLines, makeLens, mapReach, nebulaSpots, skyRadius, skyStars, zoomAround } from '../../sky.js'
import { mix } from '../../portfolio.js'
import { shortName } from '../../stocks.js'

// 종목 묶음 지도(3차 VFX 개편): 화면을 다 쓰는 어두운 우주 판.
// 줌아웃에서는 소군집이 점이 아니라 하나의 발광 성운 덩어리로 보이고, 줌인할수록 개별 별과 상관 선이 부드럽게 맺힌다.
// 처음 열릴 때는 상위 군집 이름이 하나씩 떠오른 뒤 군집들이 차례로 밝혀진다.
// 카메라 이동·종목 줌인·휠 확대 모두 부드러운 보간을 쓴다. 움직임 줄이기 설정이면 즉시 전환한다.
// 지도는 오목한 천구 안쪽 면에 감겨(sky.js) 끌면 하늘이 돈다. 스타일 넷은 사분면에 한 칸씩 놓인다(clusters.js placeQuadrants)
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
// 성운 조각 색: 파랑·청록·회청 구름, 마지막은 바탕색 먼지 띠(덮어서 어둡게). 보라는 쓰지 않는다(명세서 5.5)
const NEB = [css('--map-neb-1'), css('--map-neb-2'), css('--map-neb-3'), BG]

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
// 종목 점 세기가 묶음보다 훨씬 큰 까닭: 고른 묶음은 화면 가운데에 놓여 점 몫이 거의 0이라, 0.012로는 끌어도 점끼리 차이가 보이지 않았다(사용자 피드백 2026-12-21).
// 대신 점 몫은 묶음 반지름의 DOT_CAP로 잘라 점이 묶음 밖으로 밀려 나가지 않게 한다. 0.08은 점끼리 깊이 차이가 약했다(사용자 피드백 2026-12-21)
// 묶음 세기 0.025는 묶음 사이 원근이 거의 느껴지지 않았다(사용자 피드백 2026-12-22). 0.06으로 올리고 먼 묶음은 흐리게 한다(CLUSTER_FADE)
const DEPTH_CLUSTER = reduceMotion ? 0 : 0.06
const DEPTH_DOT = reduceMotion ? 0 : 0.1
const DOT_CAP = 0.12
// 가장 먼 묶음(z = −1)의 밝기. 원 크기는 종목 수를 뜻해 깊이로 바꾸지 않으므로 밝기와 겹침 순서로만 원근을 낸다
const CLUSTER_FADE = 0.55
const depthFadeOf = (z) => CLUSTER_FADE + (1 - CLUSTER_FADE) * (z + 1) / 2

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

// '전체'는 지도 원점을 패널이 가리지 않은 빈자리 가운데에 두고 모든 묶음이 들어오게 맞춘다(명세서 5.2)
const reach = computed(() => ({ x: Math.max(-props.map.minX, props.map.maxX), y: Math.max(-props.map.minY, props.map.maxY) }))
const freeW = computed(() => Math.max(160, size.w - props.inset.l - props.inset.r))
const freeH = computed(() => Math.max(120, size.h - props.inset.t - props.inset.b))
// 천구(sky.js): 지도를 구 안쪽 면에 감싸 빈자리 가운데(eye)에서 본다. 가장자리가 커지는 만큼 '전체' 맞춤은 덜 확대한다
const R = computed(() => skyRadius(props.map))
const fitK = computed(() => Math.min(freeW.value / (2 * fitReach(reach.value.x, R.value)), freeH.value / (2 * fitReach(reach.value.y, R.value))) * 0.95)
// 천구 시선의 가운데는 판 가운데가 아니라 패널이 가리지 않은 빈자리 가운데다. '전체'·고른 묶음이 바로 그 자리에 오므로 시선이 원점·묶음과 맞아
// 맞춤 배율(fitReach)이 그대로 맞는다. 판 가운데로 두면 휴대폰에서 아래 시트를 펼 때 시선이 지도 끝 밖으로 밀려 지도가 몇 배로 부풀었다
// 깊이별 원근 이동(shiftBy·shiftDot)의 가운데도 eye다. 판 가운데로 두면 고른 묶음(빈자리 가운데)이 이미 멀어 점 몫이 상한(DOT_CAP)에
// 걸려 있었고, 끌어도 점이 1.5px 안에서만 움직여 공이 도는 느낌이 나지 않았다(사용자 피드백 2026-12-22)
const eye = computed(() => ({ x: props.inset.l + freeW.value / 2, y: props.inset.t + freeH.value / 2 }))
// 그릴 때 쓰는 시선 가운데. 패널·시트가 바뀌어 화면이 go()로 옮겨 가는 동안은 view와 함께 옛 자리에서 새 자리로 옮긴다:
// eye를 바로 쓰면 첫 프레임이 '옛 view + 새 시선'으로 그려져 휴대폰에서 시트를 펼 때 지도가 68px까지 튀었다
const eyeAt = reactive({ x: 0, y: 0 })
let easing = false
// post: 패널 감시(아래 inset watch)가 go()를 먼저 시작한 뒤 돈다. 옮기는 중이면 go()가 맡고, 아니면(창 크기 바뀜 등) 바로 따라간다
watch(eye, (e) => { if (!easing) Object.assign(eyeAt, e) }, { immediate: true, flush: 'post' })
const lens = computed(() => makeLens(view, eyeAt, R.value))
// 끌기·확대로 시선이 지도 끝 밖으로 나가지 않게 한다(지도가 판에서 다 사라지지 않게)
const inMap = (v) => ({ ...v, ...clampLook(v, eyeAt, mapReach(props.map)) })
const clampK = (k) => Math.min(Math.max(k, fitK.value * 0.6), fitK.value * 40)

const fitView = () => ({ k: fitK.value, tx: eye.value.x, ty: eye.value.y })
function clusterView(c, minK = 0) {
  const k = clampK(Math.max((Math.min(freeW.value, freeH.value) * 0.4) / c.r, minK))
  return { k, tx: eye.value.x - k * c.x, ty: eye.value.y - k * c.y }
}
// 확대해도 커서 밑 지점이 휜 그림에서 제자리에 남게 한다(sky.js zoomAround)
const zoomedAt = (px, py, k) => inMap(zoomAround(view, eyeAt, R.value, px, py, k))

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
  const { px, py } = wheelGoal
  if (Math.abs(ratio - 1) < 0.0006) {
    Object.assign(view, zoomedAt(px, py, wheelGoal.k))
    wheelGoal = null
    wheelFrame = 0
    return
  }
  Object.assign(view, zoomedAt(px, py, view.k * (ratio ** alpha)))
  wheelFrame = requestAnimationFrame(runWheel)
}

let frame = 0
let landTimer = 0
// go()가 view를 옮기는 중인지. 손으로 화면을 잡으면 이것만 끈다(아래 stopGo)
let flying = false
function halt() {
  cancelAnimationFrame(frame)
  clearTimeout(landTimer)
  flying = false
  easing = false
}
// 휠·끌기·핀치로 화면을 잡을 때: view 이동만 멈추고 시선 가운데는 남은 길을 마저 간다.
// 시선을 새 자리로 바로 맞추면 시트가 옮겨 가는 0.35초 안에 끌 때 화면이 한 번 튀었다(MR !123 리뷰)
function stopGo() {
  stopWheel()
  flying = false
}

// 월드 좌표 중심 기준 카메라 비행: 화면 좌표(tx, ty)를 직접 보간하면 배율이 바뀔 때 옆으로 휙 휘어진다.
// 월드 중심(wx, wy)과 log(k)를 함께 보간해 별·군집 위치로 매끄럽게 줌인·이동한다.
function go(target, animate = true, opts = {}) {
  stopWheel()
  // 앞 이동이 끝나기 전에 시트가 또 바뀌어도(휴대폰에서 묶음을 누르면 시트 내용도 바뀐다) 시선은 그리던 자리에서 이어 간다
  halt()
  if (!animate || reduceMotion) {
    Object.assign(view, target)
    Object.assign(eyeAt, eye.value)
    return
  }
  const fc = eye.value
  const fromWx = (fc.x - view.tx) / view.k
  const fromWy = (fc.y - view.ty) / view.k
  const toWx = (fc.x - target.tx) / target.k
  const toWy = (fc.y - target.ty) / target.k
  const fromK = view.k
  const toK = target.k
  const eyeFrom = { ...eyeAt }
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
  flying = true
  easing = true
  const step = (now) => {
    const t = Math.min((now - start) / dur, 1)
    const e = curve(t)
    if (flying) {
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
    }
    for (const key of ['x', 'y']) eyeAt[key] = eyeFrom[key] + (eye.value[key] - eyeFrom[key]) * e
    if (t < 1) frame = requestAnimationFrame(step)
    else halt()
  }
  frame = requestAnimationFrame(step)
  // 창이 가려져 requestAnimationFrame이 멈춰도 도착 자리는 맞춘다
  landTimer = setTimeout(() => {
    if (flying) Object.assign(view, target)
    Object.assign(eyeAt, eye.value)
    halt()
  }, dur + 60)
}

function zoomAt(px, py, factor) {
  stopGo()
  Object.assign(view, zoomedAt(px, py, clampK(view.k * factor)))
}
function zoomButton(factor) {
  finishIntro()
  const k = clampK(view.k * factor)
  const { x: cx, y: cy } = eye.value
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
    return go({ k, tx: eye.value.x - k * f.x, ty: eye.value.y - k * f.y }, animate, { arc: true, duration: 720 })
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
      stopGo()
      const want = { tx: drag.tx + p.x - drag.x, ty: drag.ty + p.y - drag.y, k: view.k }
      const got = inMap(want)
      Object.assign(view, got)
      // 지도 끝에 걸리면 끌기 기준을 지금 자리로 다시 잡는다. 그대로 두면 끝을 넘겨 끈 만큼 되돌릴 때까지 지도가 움직이지 않는다
      if (got.tx !== want.tx || got.ty !== want.ty) Object.assign(drag, { x: p.x, y: p.y, tx: got.tx, ty: got.ty })
    }
  }
}
function onUp(e) {
  pointers.delete(e.pointerId)
  // 두 손가락 중 하나를 떼면 남은 손가락으로 이어서 끈다
  const rest = [...pointers.values()]
  pinch = rest.length === 2 ? Math.hypot(rest[0].x - rest[1].x, rest[0].y - rest[1].y) : null
  drag = rest.length === 1 ? { ...rest[0], tx: view.tx, ty: view.ty } : null
}
// 스크롤 확대 스무딩: 휠을 굴릴 때마다 목표 배율을 쌓고 RAF로 부드럽게 따라간다
function onWheel(e) {
  e.preventDefault()
  finishIntro()
  const p = local(e)
  if (reduceMotion) {
    zoomAt(p.x, p.y, Math.exp(-e.deltaY * 0.0022))
    return
  }
  flying = false
  const baseK = wheelGoal ? wheelGoal.k : view.k
  wheelGoal = { k: clampK(baseK * Math.exp(-e.deltaY * 0.0022)), px: p.x, py: p.y }
  if (!wheelFrame) {
    wheelLast = performance.now()
    wheelFrame = requestAnimationFrame(runWheel)
  }
}
const pickCluster = (c) => { if (!moved) { finishIntro(); emit('select', c.id) } }
// 닫힌 영역을 누르면 그 영역에 맞춰 부드럽게 확대한다. 영역이 커서 맞춤 배율이 다음 단계에 못 미치면 다음 단계 배율까지 올린다
const openRegion = (r) => {
  if (!moved) {
    finishIntro()
    go(clusterView(r.src, fitK.value * (r.kind === 'style' ? STYLE_ZOOM : PARENT_ZOOM) * 1.08), true, { arc: true, duration: 640 })
  }
}
const openStock = (m) => { if (!moved) { finishIntro(); emit('open', { market: m.market, symbol: m.symbol }) } }
// 묶음·영역·종목 점·확대 단추 상자가 아닌 곳을 누르면 알린다. 끌어서 옮긴 뒤 손을 뗀 것은 누르기로 치지 않는다
function onBlank(e) {
  if (!moved && !e.target.closest?.('.cluster, .region, .member, .zoom')) emit('clear')
}

let observer
// 내 종목 광점이 확대했을 때와 같은 자리를 쓰도록 종목 점 자리를 쉬는 틈에 미리 계산한다(clusters.js hazeSpots).
// warmed는 한 번 채울 때마다 올려 다시 그리게 한다. Safari에는 requestIdleCallback이 없어 짧은 타이머로 대신한다
const warmed = ref(0)
let warmTimer = 0
const idle = window.requestIdleCallback ?? ((fn) => setTimeout(() => { const t = performance.now(); fn({ timeRemaining: () => 8 - (performance.now() - t) }) }, 30))
const stopIdle = window.cancelIdleCallback ?? clearTimeout
let warmLeft = Infinity
function warm(deadline) {
  const left = warmSpots(props.map.clusters, () => deadline.timeRemaining() - 4)
  // 이번에 하나도 못 채웠으면 다시 그릴 것이 없다(쉬는 틈이 짧은 동안 헛되이 다시 계산하지 않게)
  if (left < warmLeft) warmed.value++
  warmLeft = left
  warmTimer = left ? idle(warm) : 0
}
watch(() => props.map, () => { stopIdle(warmTimer); warmLeft = Infinity; warmTimer = idle(warm) }, { immediate: true })

onMounted(() => {
  spriteTimer = idle(buildSprites)
  observer = new ResizeObserver(([e]) => {
    const widened = e.contentRect.width !== size.w
    Object.assign(size, { w: e.contentRect.width, h: e.contentRect.height })
    // 폭이 바뀌면 보던 묶음이 밖으로 밀리므로 고른 묶음이나 전체에 다시 맞춘다. 높이만 바뀔 때는 옮겨 둔 화면을 그대로 둔다
    if (size.w && widened) {
      focusSelected(false)
      if (!ready && !reduceMotion) {
        if (!props.selected && !props.star) startIntro()
        else {
          introPhase.value = 'done'
          // 포트폴리오의 군집·종목 링크로 바로 왔으면 전체에서 그 자리로 다가가, 지도의 어디인지 보이게 한다
          const to = { ...view }
          Object.assign(view, fitView())
          if (to.k !== view.k) go(to, true, { arc: true, duration: 720 })
        }
        // 고른 묶음·종목이 있으면 위에서 이미 그리로 다가가는 중이다. 여기서 또 움직이면 그 이동을 끊고 전체 보기에서 멈춘다
        if (props.entry && !props.selected && !props.star) {
          const to = { ...view }
          const { x: cx, y: cy } = eye.value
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
  halt()
  finishIntro()
  stopIdle(warmTimer)
  stopIdle(spriteTimer)
})

// 별은 구 전체에 박혀 지도와 같은 시선으로 돈다. 확대는 (k / skyK)^0.15만 따라가 깊이 확대해도 별이 흩어져 사라지지 않고, 확대한 동안은 지도보다 느리게 흘러 먼 층처럼 보인다.
// 움직임 줄이기면 시선을 원점·맞춤 배율에 묶어 끌어도 따라오지 않는다
const SKY_STARS = skyStars()
// 기준 배율은 패널과 상관없이 판 전체에 지도를 맞춘 배율이다. fitK(패널이 가리지 않은 빈자리 기준)를 쓰면 패널을 펼 때 하늘 전체가 가운데로 쪼그라들었다
const skyK = computed(() => Math.min(size.w, size.h) / (2 * fitReach(mapReach(props.map), R.value)))
const skyLens = computed(() => {
  const F = skyK.value * R.value
  return reduceMotion
    ? makeLens({ k: skyK.value, tx: eyeAt.x, ty: eyeAt.y }, eyeAt, R.value, F)
    : makeLens(view, eyeAt, R.value, F * (view.k / skyK.value) ** 0.15)
})
const stars = computed(() => SKY_STARS.flatMap((s, id) => {
  const p = skyLens.value.dir(s.d)
  return p && p.x > -2 && p.x < size.w + 2 && p.y > -2 && p.y < size.h + 2 ? [{ ...s, id, x: p.x, y: p.y }] : []
}))
// 반짝이지 않는 별(다섯에 넷)은 밝기 네 단계로 묶어 path 넷으로 그린다. 별마다 원을 두면 끌 때마다 원 수백 개를 고치고 그려
// 끌기가 develop보다 무거웠다(MR !123 리뷰). 반짝이는 별은 저마다 애니메이션 박자가 달라 원으로 남긴다
const STAR_STEPS = 4
const starLayers = computed(() => {
  const paths = Array.from({ length: STAR_STEPS }, () => [])
  const twinkle = []
  for (const s of stars.value) {
    if (s.tw) twinkle.push(s)
    // 밝기 0.25~0.9(skyStars)를 네 칸으로
    else paths[Math.min(STAR_STEPS - 1, Math.floor(((s.o - 0.25) / 0.65) * STAR_STEPS))].push(`M${s.x - s.r} ${s.y}a${s.r} ${s.r} 0 1 0 ${2 * s.r} 0a${s.r} ${s.r} 0 1 0 ${-2 * s.r} 0`)
  }
  return { paths: paths.map((d, i) => ({ d: d.join(''), o: 0.25 + (0.65 * (i + 0.5)) / STAR_STEPS })), twinkle }
})
// 성운: 결 있는 조각 그림 넉 장을 처음 한 번만 캔버스로 만들고(조각당 수십 ms라 쉬는 틈에), 천구 위 고정 자리에 별과 같은 시선으로 붙인다.
// 끌 때마다 바뀌는 것은 그림의 자리·크기뿐이다. 점마다 블러 필터를 거는 방식은 끌기 중 매번 다시 그려 무거웠다
const NEB_SPOTS = nebulaSpots()
const NEB_PX = 256
const sprites = ref([])
function makeSprite(i) {
  const canvas = document.createElement('canvas')
  canvas.width = canvas.height = NEB_PX
  const ctx = canvas.getContext('2d')
  const img = ctx.createImageData(NEB_PX, NEB_PX)
  const alpha = cloudAlpha(NEB_PX, 41 + i * 7, { dark: i === 3 })
  const [r, g, b] = [1, 3, 5].map((k) => parseInt(NEB[i].slice(k, k + 2), 16))
  for (let p = 0; p < alpha.length; p++) img.data.set([r, g, b, alpha[p]], p * 4)
  ctx.putImageData(img, 0, 0)
  return canvas.toDataURL()
}
let spriteTimer = 0
function buildSprites() {
  if (sprites.value.length < NEB.length) {
    sprites.value = [...sprites.value, makeSprite(sprites.value.length)]
    spriteTimer = idle(buildSprites)
  }
}
const nebula = computed(() => NEB_SPOTS.flatMap((n, id) => {
  const href = sprites.value[n.sprite]
  const p = href && skyLens.value.dir(n.d)
  if (!p) return []
  const w = 2 * n.size * p.s
  return p.x + w < 0 || p.x - w > size.w || p.y + w < 0 || p.y - w > size.h ? [] : [{ ...n, id, href, x: p.x, y: p.y, w }]
}))
// 격자: 사분면 경계 두 축(앞 둘)과 위도 원. 휜 자리로 이은 꺾은선이다
const GRID_STEPS = computed(() => gridLines(R.value))
const grid = computed(() => GRID_STEPS.value.map((line) => `M${line.map((p) => { const b = lens.value.at(p); return `${b.x} ${b.y}` }).join('L')}`))

// 글자는 원 지름 안에 들어갈 만큼만 적고 넘치면 말줄임표로 자른다. 한글은 글자 크기, 그 밖은 0.6배 폭으로 본다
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
const LOOKS = [NO_SCORE, ...GRADE_COLORS].map((color, g) => ({
  g, color, dot: mix(color, WHITE, 0.15), light: mix(color, WHITE, 0.55), gradeName: volStepName(g),
}))
const mine = computed(() => heldKeys(props.held))

// 점이 깊이만큼 옮겨지므로 선은 끌 때마다 옮긴 점으로 다시 잇는다(뼈대만이라 묶음당 많아야 19개, 기억해 두지 않는다).
// 종목 수 밖을 가리키는 선은 strongLinks가 이미 걸렀다
function segsOf(c, spots) {
  return c.bones.map((l) => ({
    x1: spots[l.a].x, y1: spots[l.a].y, x2: spots[l.b].x, y2: spots[l.b].y,
    // 상관 0.3(잇는 하한)에서 옅게, 0.8 이상이면 가장 진하게
    opacity: 0.12 + 0.5 * Math.min(Math.max((l.corr - 0.3) / 0.5, 0), 1),
  }))
}

// 묶음 깊이만큼 옮긴 자리. 내 종목 광점은 원래 좌표로 그리고 그 묶음 <g> 하나를 move만큼 옮긴다(점마다 다시 계산하지 않게)
// 천구에서는 깊이만큼 옮긴 자리(ox, oy)를 다시 휜다. 묶음 안 그림은 묶음 하나의 확대(f)로 근사한다: 입체 사영은 좁은 곳에서 모양을 지켜 원이 원으로 남는다
// box를 주면 옮긴 중심을 그 영역 원 안(반지름 − 묶음 반지름)에 가둔다. 영역 테두리는 깊이 이동을 받지 않아, 세기 0.06에서는
// 닫힌 영역 안 흐린 묶음이 점선 테두리 밖으로 28px까지 나갔다
function lift(c, box = null) {
  const moved = shiftBy(c, DEPTH_CLUSTER * c.z, view, eyeAt)
  const o = box ? keepInside(moved, box, box.r - c.r) : moved
  const b = lens.value.bend(o)
  return { ...c, x: b.x, y: b.y, r: c.r * b.f, f: b.f, ox: o.x, oy: o.y, move: `translate(${b.x} ${b.y}) scale(${b.f}) translate(${-c.x} ${-c.y})` }
}
// src는 휘기 전 원: 영역을 눌러 열 때 맞출 자리는 휘기 전 지도 좌표다(휜 자리로 맞추면 시선에서 먼 영역이 가운데에서 어긋나게 열렸다)
const bent = (c) => {
  const b = lens.value.bend(c)
  return { ...c, x: b.x, y: b.y, r: c.r * b.f, src: c }
}

// 3단 지도 + 경계 구간 부드러운 VFX 페이드
// level은 문턱을 넘을 때만 값이 바뀌므로, 끌기·확대 프레임마다 다시 계산하는 것은 아래 '화면 안' 거르기뿐이다
const level = computed(() => mapLevel(view.k, fitK.value))
const path = computed(() => openPath(props.map, props.star?.clusterId ?? props.selected))
const layers = computed(() => mapLayers(props.map, level.value, path.value))
const zoomRatio = computed(() => view.k / (fitK.value || 1))
// 스타일·상위 경계에 가까워질수록 테두리와 베일이 부드럽게 옅어져 갑자기 뚝 끊기는 괴리를 없앤다
const regionFade = (kind) => (kind === 'style'
  ? 1 - smoothstep(STYLE_ZOOM * 0.72, STYLE_ZOOM * 1.02, zoomRatio.value) * 0.65
  : 1 - smoothstep(PARENT_ZOOM * 0.75, PARENT_ZOOM * 1.02, zoomRatio.value) * 0.65)

// pad: 반지름 비율 여유. 열린 묶음의 종목 점은 깊이 몫만큼 원 밖으로 나올 수 있어 그만큼 일찍 그린다(가장자리에서 점이 갑자기 사라지지 않게)
const onScreen = (c, pad = 0) => {
  const r = c.r * (1 + pad)
  return (c.x + r) * view.k + view.tx >= 0 && (c.x - r) * view.k + view.tx <= size.w && (c.y + r) * view.k + view.ty >= 0 && (c.y - r) * view.k + view.ty <= size.h
}
// 닫힌 영역 안 소군집: 줌아웃 시 개별 점 대신 하나의 부드러운 성운 덩어리로 비친다(누르면 영역이 열린다)
const ghostAll = computed(() => layers.value.closed.map((c, idx) => ({ ...c, ...LOOKS[c.grade ?? 0], idx })))
// 화면 안팎은 옮긴 자리로 판단한다(가장자리에 걸친 묶음이 끄는 중에 갑자기 사라지지 않게).
// 첫 화면·상위 단계의 하위 묶음은 모두 여기라, 묶음 사이 원근(먼 것 흐리게·먼 것부터)을 열린 묶음과 같은 식으로 건다
const regionOf = computed(() => new Map(layers.value.regions.flatMap((r) => r.inside.map((id) => [id, r]))))
const ghosts = computed(() => ghostAll.value.map((c) => lift(c, regionOf.value.get(c.id))).filter(onScreen).sort((a, b) => a.z - b.z).map((c) => ({ ...c, hl: c.id === props.hover, depthFade: c.id === props.hover ? 1 : depthFadeOf(c.z) })))
const regionAll = computed(() => layers.value.regions.map((r, idx) => ({ ...r, idx, held: r.inside.some((id) => mine.value.get(id)?.size) })))
// 영역 이름은 clip이 재는 글자(FONT)보다 2px 크게 그리므로 그만큼 좁게 잰다. 104px는 가장 긴 업종 이름 한 줄이 들어가는 폭이다
const regionClip = (px) => (text) => clip(text, (Math.max(px * 2, 104) * FONT) / (FONT + 2))
const regions = computed(() => regionAll.value.map(bent).filter(onScreen).map((r) => {
  const px = r.r * view.k
  const fade = regionFade(r.kind)
  return { ...r, px, fade, hl: !!props.hover && r.inside.includes(props.hover), lines: px < 30 ? [] : [...wrapName(r.name, regionClip(px)), px >= 46 && regionCount(r.kind, r.kids.length)].filter(Boolean) }
}))
// 상위 단계에서는 열린 스타일의 테두리와 이름을 옅게 남겨 어느 스타일의 상위인지 보이게 한다
const frames = computed(() => layers.value.frames.map(bent).filter(onScreen))

// 내 종목만 줌아웃 덩어리 안에서 광점으로 표시할 때 쓴다(원래 좌표: 묶음 move로 옮긴다)
function heldOnlySpots(c, isMine) {
  const keys = mine.value.get(c.id)
  if (!keys?.size) return []
  return hazeSpots(c).filter(isMine).map((m) => ({ ...m, r: Math.max(m.r, unit(2.5)) }))
}

// 화면 밖 묶음은 그리지 않는다
const shown = computed(() => {
  warmed.value  // 쉬는 틈에 점 자리가 채워지면 내 종목 광점을 다시 그린다
  // 점 자리 기억(memberSpots·hazeSpots)은 원래 묶음 객체로 찾으므로 옮긴 사본(s)과 따로 들고 간다
  return layers.value.open.map((c) => [c, lift(c)]).filter(([, s]) => onScreen(s, DOT_CAP)).map(([c, s], idx) => {
    const k = view.k
    const look = LOOKS[c.grade ?? 0]
    const px = s.r * k
    const keys = mine.value.get(c.id)
    const held = keys?.size ?? 0
    const riskShare = props.held.get(c.id)?.riskShare ?? null
    // 고른 종목이 든 묶음은 배율 문턱에 걸려도 점을 또렷하게 그린다(별이 흐린 덩어리로 묻히지 않게)
    const starHere = !!props.star && c.id === props.star.clusterId
    // 연속 줌 알파: 48px 미만은 순수 성운 덩어리(0), 48~104px 구간에서 개별 별이 부드럽게 맺힘(0→1)
    const alpha = starHere ? 1 : smoothstep(DETAIL_START_PX, DETAIL_FULL_PX, px)
    const detail = alpha > 0.02
    const isMine = (m) => keys?.has(`${m.market}:${m.symbol}`) ?? false
    const base = detail ? memberSpots(c) : null
    // 끼워 넣은 점은 맨 뒤에 붙인다: 선(segsOf)이 종목 번호로 이어 앞 순서가 바뀌면 안 된다
    const members = detail && starHere && !base.some(isStar) ? [...base, guestSpot(c, props.star)] : base
    const spots = detail ? members.map((m) => {
      const own = isMine(m)
      const chosen = starHere && isStar(m)
      // 고른 종목은 내 종목처럼 깊이로 흐려지거나 번지지 않는다(먼 점이면 궤도 안이 비어 보였다)
      const dl = dotLook(m.z, own || chosen)
      const r = m.r * dl.scale
      const at = lens.value.at(keepInside(shiftDot(m, DEPTH_CLUSTER * c.z, DEPTH_DOT * m.z, DOT_CAP * c.r, view, eyeAt), { x: s.ox, y: s.oy }, 0.95 * c.r - r))
      return { ...m, ...dl, x: at.x, y: at.y, r: r * s.f, held: own, chosen }
    }) : []
    const heldBeacons = !detail && held ? heldOnlySpots(c, isMine) : []
    const names = detail && px >= NAME_CLUSTER_PX
    // 색만으로 전하지 않는다(명세서 5.5): 원이 넉넉하면 중심 종목과 변동성 단계, 더 넉넉하면 어제 등락을 쓰고, 내 묶음은 위험 기여를 쓴다
    const change = c.change != null ? `어제 ${signedChange(c.change)}` : null
    const lines = alpha > 0.55 || px < 26 ? []
      : held ? [riskShare != null ? formatPct(riskShare) : `내 종목 ${held}`, px >= 34 && c.hubName && clip(c.hubName, px * 1.7), px >= 50 && change].filter(Boolean)
        : [px >= 30 && c.hubName && clip(c.hubName, px * 1.7), px >= 40 && clip(look.gradeName, px * 1.7), px >= 50 && change].filter(Boolean)
    const picked = c.id === props.selected
    // 내 묶음, 고른 묶음, 목록에서 마우스를 올린 묶음(궤도로 위치를 알린다)은 깊이로 흐리지 않는다.
    // 들여다볼수록(alpha → 1) 흐림을 걷어 확대 문턱에서 밝기가 갑자기 바뀌지 않게 한다
    const far = depthFadeOf(c.z)
    const depthFade = held || picked || starHere || c.id === props.hover ? 1 : far + (1 - far) * alpha
    return {
      ...s, ...look, idx, alpha, detail, held, picked, lines, depthFade,
      title: alpha > 0.45 ? clip([c.name, look.gradeName, change].filter(Boolean).join(' · '), Math.max(px * 1.6, 260)) : null,
      spots: placeNames(spots, names), heldBeacons,
    }
  })
})

// 묶음 이름·숫자는 원 그림을 모두 그린 뒤 맨 위 층에 그린다(이웃 원과 종목 점에 덮이거나 덮지 않게).
// 크게 본 묶음의 이름은 원 안쪽 위가 아니라 원 바로 위 바깥에 둔다: 안쪽에 두면 종목 점과 이름을 가린다(사용자 피드백 2026-12-11)
const labels = computed(() => [...layered.value.flatMap((c) => {
  if (c.title) return [{ key: `${c.id}-t`, x: c.x, y: c.y - c.r - unit(10), text: c.title, size: unit(FONT + (c.id === props.hover ? 3 : 1)), weight: 700, fill: c.id === props.hover ? WHITE : INK, opacity: Math.min(1, (c.alpha - 0.45) / 0.35), kind: 'cluster', idx: c.idx }]
  return c.lines.map((line, i) => ({
    key: `${c.id}-${i}`, x: c.x, y: c.y + unit((i - (c.lines.length - 1) / 2) * 16 + 4), text: line,
    size: unit(i === 0 && c.held ? FONT + 3 : FONT - 1), weight: i === 0 && (c.held || c.id === props.hover) ? 700 : 400, fill: i === 0 && (c.held || c.id === props.hover) ? WHITE : INK, opacity: 1 - c.alpha, kind: 'cluster', idx: c.idx,
  }))
}), ...regions.value.flatMap((r) => r.lines.map((line, i) => {
  const count = i === r.lines.length - 1 && r.px >= 46
  return { key: `${r.id}-${i}`, x: r.x, y: r.y + unit((i - (r.lines.length - 1) / 2) * 18 + 4), text: line,
    size: unit((count ? FONT - 1 : FONT + 2) + (r.hl ? 2 : 0)), weight: count ? 400 : 700, fill: count ? MUTED : WHITE, opacity: r.fade, kind: 'region', idx: r.idx }
})), ...frames.value.map((s, idx) => ({ key: `f-${s.id}`, x: s.x, y: s.y - s.r - unit(10), text: s.name, size: unit(FONT + 1), weight: 700, fill: MUTED, opacity: 0.8, kind: 'frame', idx }))])

// 종목 이름이 서로 겹치면 뒤의 것을 감춘다. 내 종목을 먼저, 그다음 큰 점부터 자리를 잡는다(화면 px로 잰다)
// 고른 종목의 이름은 별 둘레 궤도(반지름의 1.3배 + 8px) 밖에 쓰려고 이만큼 내린다
const STAR_NAME_DROP = 18
function placeNames(spots, on) {
  if (!on && !spots.some((m) => m.chosen)) return spots
  const k = view.k
  const boxes = []
  const rank = (m) => (m.chosen ? 2 : 0) + (m.held ? 1 : 0)
  const order = [...spots.keys()].sort((a, b) => (rank(spots[b]) - rank(spots[a])) || spots[b].r - spots[a].r)
  for (const i of order) {
    const m = spots[i]
    // 고른 종목의 이름은 묶음이 작아도, 다른 이름과 겹쳐도 쓴다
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

// 내 묶음·고른 묶음·마우스를 올린 묶음을 위에 그린다(빛나는 테두리·궤도가 이웃 원에 덮이지 않게). 나머지는 먼 묶음부터 그려 가까운 묶음이 위에 겹친다
const rankOf = (c) => (c.held ? 1 : 0) + (c.picked || c.id === props.hover ? 2 : 0)
const layered = computed(() => [...shown.value].sort((a, b) => (rankOf(a) - rankOf(b)) || a.z - b.z))

// 먼 점부터 그려 가까운 점이 위에 겹친다. 선(segsOf)은 종목 번호로 잇으므로 원래 순서의 spots를 쓴다
const drawn = computed(() => layered.value.map((c) => (c.detail ? { ...c, byDepth: [...c.spots].sort((a, b) => a.z - b.z), segs: segsOf(c, c.spots) } : c)))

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
        <!-- 종목 점은 입체 구가 아니라 구름처럼: 가운데가 짙고 둘레로 갈수록 사라지는 면(사용자 피드백 2026-12-11).
             점 반지름의 1.3배까지 퍼지므로 0.75 지점이 점 본래 크기쯤이다 -->
        <radialGradient v-for="l in LOOKS" :id="`cm-dot-${l.g}`" :key="`d${l.g}`" cx="50%" cy="50%" r="50%">
          <stop offset="0" :stop-color="l.light" stop-opacity="0.95" />
          <stop offset="0.4" :stop-color="l.dot" stop-opacity="0.82" />
          <stop offset="0.72" :stop-color="l.dot" stop-opacity="0.4" />
          <stop offset="1" :stop-color="l.dot" stop-opacity="0" />
        </radialGradient>
        <!-- 먼 점(dotLook soft): 가운데가 덜 짙고 더 넓게 번져 초점이 나간 것처럼 보이게 한다. 점마다 블러 필터를 걸지 않으려고 면을 따로 둔다 -->
        <radialGradient v-for="l in LOOKS" :id="`cm-soft-${l.g}`" :key="`s${l.g}`" cx="50%" cy="50%" r="50%">
          <stop offset="0" :stop-color="l.light" stop-opacity="0.6" />
          <stop offset="0.5" :stop-color="l.dot" stop-opacity="0.45" />
          <stop offset="1" :stop-color="l.dot" stop-opacity="0" />
        </radialGradient>
        <!-- 점 둘레의 빛 번짐. 점보다 넓고 옅게 깔려 반짝임(.halo)으로 깜빡인다 -->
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
        <!-- 판 가장자리를 바탕색으로 덮어 오목한 면의 테두리처럼 보이게 한다(성운·별 위, 지도 아래) -->
        <radialGradient id="cm-vignette" cx="50%" cy="50%" r="72%">
          <stop offset="0.55" :stop-color="BG" stop-opacity="0" />
          <stop offset="1" :stop-color="BG" stop-opacity="0.75" />
        </radialGradient>
        <!-- 블러 크기는 화면 px로 고정한다: 확대된 묶음 안에서 user 단위가 배율만큼 커지므로 배율로 나눈다 -->
        <filter id="cm-glow" x="-60%" y="-60%" width="220%" height="220%"><feGaussianBlur :stdDeviation="5 / view.k" /></filter>
        <filter id="cm-soft-glow" x="-40%" y="-40%" width="180%" height="180%"><feGaussianBlur :stdDeviation="3 / view.k" /></filter>
      </defs>
      <image v-for="n in nebula" :key="n.id" :href="n.href" :x="n.x - n.w / 2" :y="n.y - n.w / 2" :width="n.w" :height="n.w" :opacity="n.opacity"
             :transform="`rotate(${n.turn} ${n.x} ${n.y})`" preserveAspectRatio="none" />
      <g>
        <path v-for="(p, i) in starLayers.paths" :key="`sp-${i}`" :d="p.d" :fill="STAR" :opacity="p.o" />
        <circle v-for="s in starLayers.twinkle" :key="s.id" :cx="s.x" :cy="s.y" :r="s.r" :fill="STAR" :fill-opacity="s.o" class="tw" :style="s.tw" />
      </g>
      <rect :width="size.w" :height="size.h" fill="url(#cm-vignette)" />
      <g :transform="`translate(${view.tx} ${view.ty}) scale(${view.k})`">
        <!-- 천구 격자: 앞 두 줄은 사분면 경계라 조금 더 또렷한 점선 -->
        <path v-for="(d, i) in grid" :key="`grid-${i}`" :d="d" fill="none" :stroke="MUTED" :stroke-opacity="i < 2 ? 0.22 : 0.1"
              :stroke-dasharray="i < 2 ? '4 6' : null" stroke-width="1" vector-effect="non-scaling-stroke" class="ghost" />
        <!-- 닫힌 영역 안 소군집: 줌아웃에서는 개별 점 대신 발광 성운 덩어리로 표현. 깊이 흐림은 안쪽 g에 건다(리빌 애니메이션이 바깥 g의 투명도를 덮어쓴다) -->
        <g v-for="c in ghosts" :key="`gh-${c.id}`" class="ghost orb-reveal" :style="orbDelay(c.idx)">
          <g :opacity="c.depthFade">
            <g class="breathe" :style="c.idle">
              <circle :cx="c.x" :cy="c.y" :r="c.r * 1.15" :fill="`url(#cm-rg-${c.g})`" />
              <circle :cx="c.x" :cy="c.y" :r="c.r * 0.85" :fill="`url(#cm-core-${c.g})`" class="bloom" />
            </g>
            <!-- 목록에서 올린 종목의 묶음이 닫힌 영역 안에 있어도 어디인지 짚는다 -->
            <template v-if="c.hl">
              <circle :cx="c.x" :cy="c.y" :r="c.r * 0.85" :fill="`url(#cm-core-${c.g})`" class="bloom" />
              <circle class="orbit" :cx="c.x" :cy="c.y" :r="c.r + unit(6)" fill="none" :stroke="WHITE" stroke-width="1.4" stroke-dasharray="2 5" vector-effect="non-scaling-stroke" />
              <circle class="pulse" :cx="c.x" :cy="c.y" :r="c.r + unit(6)" :style="{ '--r': `${c.r + unit(6)}px` }" fill="none" :stroke="WHITE" stroke-width="1.4" vector-effect="non-scaling-stroke" />
            </template>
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
          <!-- 1이면 그룹 투명도를 걸지 않는다: 걸면 그룹이 따로 합성되어 종목 점의 빛 섞기(bloom)가 바탕과 섞이지 않는다 -->
          <g :opacity="c.depthFade < 1 ? c.depthFade : null">
            <template v-if="c.held">
              <circle :cx="c.x" :cy="c.y" :r="c.r" fill="none" :stroke="GLOW" stroke-width="5" opacity="0.35" filter="url(#cm-glow)" vector-effect="non-scaling-stroke" />
              <circle class="pulse" :cx="c.x" :cy="c.y" :r="c.r + unit(3)" :style="{ '--r': `${c.r + unit(3)}px` }" fill="none" :stroke="GLOW" stroke-width="1.2" vector-effect="non-scaling-stroke" />
            </template>
            <circle :cx="c.x" :cy="c.y" :r="c.r * 1.1" :fill="`url(#cm-rg-${c.g})`" />
            <!-- 발광 성운 덩어리: 줌인(alpha → 1)에 따라 서서히 옅어지며 안의 개별 별을 드러낸다 -->
            <g v-if="c.alpha < 0.98" :opacity="1 - c.alpha * 0.82" class="haze">
              <g class="breathe" :style="c.idle">
                <circle :cx="c.x" :cy="c.y" :r="c.r * 0.9" :fill="`url(#cm-core-${c.g})`" class="bloom" />
              </g>
              <!-- 내 종목 광점은 원래 좌표라 묶음 move(깊이 이동·휘기)로 옮긴다 -->
              <g v-if="c.heldBeacons.length" :transform="c.move">
                <circle v-for="(m, i) in c.heldBeacons" :key="`h${i}`" :cx="m.x" :cy="m.y" :r="m.r" :fill="WHITE" />
              </g>
            </g>
            <circle v-if="(c.picked && !star) || c.id === hover" class="orbit" :cx="c.x" :cy="c.y" :r="c.r + unit(9)" fill="none" :stroke="WHITE" stroke-width="1"
                    stroke-dasharray="2 5" vector-effect="non-scaling-stroke" />
            <circle v-if="c.id === hover && !c.held" class="pulse" :cx="c.x" :cy="c.y" :r="c.r + unit(9)" :style="{ '--r': `${c.r + unit(9)}px` }" fill="none" :stroke="WHITE" stroke-width="1.2" vector-effect="non-scaling-stroke" />
            <!-- 개별 종목 별과 상관 선: alpha(0→1)에 따라 부드럽게 나타난다 -->
            <g v-if="c.detail" :opacity="c.alpha">
              <line v-for="(s, i) in c.segs" :key="`l${i}`" :x1="s.x1" :y1="s.y1" :x2="s.x2" :y2="s.y2" :stroke="WHITE"
                    :stroke-opacity="s.opacity * c.alpha" stroke-width="1" vector-effect="non-scaling-stroke" />
              <g v-for="m in c.byDepth" :key="`${m.market}:${m.symbol}`" class="member" @click.stop="openStock(m)">
                <title>{{ memberTitle(m) }}</title>
                <circle v-if="m.held" :cx="m.x" :cy="m.y" :r="m.r + unit(3)" :fill="GLOW" opacity="0.3" filter="url(#cm-glow)" />
                <!-- 빛 번짐만 깜빡인다(사용자 피드백 2026-12-21). 밝기 폭은 깊이(--fade)에 곱해 먼 점의 번짐이 가까운 점보다 밝아지지 않게 한다 -->
                <circle v-else :cx="m.x" :cy="m.y" :r="m.r * 1.9" :fill="`url(#cm-halo-${c.g})`" :fill-opacity="m.fade * 0.4"
                        :style="{ ...m.idle, '--fade': m.fade }" class="halo" />
                <!-- 반짝임은 점을 감싼 요소에 건다(fill-opacity는 안쪽 면이 물려받는다): 점의 투명도는 깊이별 밝기와 마우스 올림이 쓴다. 내 종목은 가장 또렷해야 해 반짝이지 않는다.
                     bloom(겹침 밝히기)도 이 요소에 건다: 투명도가 바뀌는 그룹 안쪽에 걸면 그룹 밖 이웃 점과 섞이지 않는다 -->
                <g :class="{ glint: !m.held }" :style="m.idle" class="bloom">
                  <!-- 블러 필터 대신 방사형 면 하나로 흐리게 그려 점이 많아도 가볍다 -->
                  <circle :cx="m.x" :cy="m.y" :r="m.r * 1.3" :fill="m.held ? 'url(#cm-dot-held)' : `url(#cm-${m.soft ? 'soft' : 'dot'}-${c.g})`" :opacity="m.fade" :style="{ '--fade': m.fade }" class="dot" />
                  <!-- 선이 닿는 실제 종목 자리의 광점(사용자 피드백 2026-12-21). 크기는 화면 px로 고정해 확대해도 같은 바늘 끝만 하다 -->
                  <circle :cx="m.x" :cy="m.y" :r="unit(m.spark)" :fill="m.held ? WHITE : c.light" :opacity="Math.min(1, m.fade + 0.2)" class="spark" />
                </g>
                <!-- 내 종목의 십자 빛. 흰빛은 내 종목에만 쓴다(사용자 요청 2026-12-23): 가까운 점마다 붙이니 흰 별이 무슨 뜻인지 알 수 없었다.
                     점(반지름 1.3배)보다 길어야 흰 점에 묻히지 않는다 -->
                <g v-if="m.held" :transform="`translate(${m.x} ${m.y})`" class="spark-at flare" :style="m.idle">
                  <ellipse :rx="m.r * 1.3 + unit(16)" :ry="unit(1.1)" :fill="WHITE" />
                  <ellipse :rx="unit(1.1)" :ry="m.r * 1.3 + unit(16)" :fill="WHITE" />
                </g>
                <!-- 고른 종목: 묶음을 고를 때 쓰는 점선 궤도를 별 크기로 줄여 두른다 -->
                <circle v-if="m.chosen" class="star-orbit" :cx="m.x" :cy="m.y" :r="m.r * 1.3 + unit(8)" fill="none" :stroke="WHITE" stroke-width="1.2"
                        stroke-dasharray="2 4" vector-effect="non-scaling-stroke" />
                <text v-if="m.label" :x="m.x" :y="m.y + m.r + unit(FONT + 1 + (m.chosen ? STAR_NAME_DROP : 0))" :font-size="unit(m.chosen ? FONT + 1 : FONT - 1)"
                      :font-weight="m.held || m.chosen ? 700 : 400" :fill="m.held || m.chosen ? WHITE : MUTED" :stroke="BG" :stroke-width="unit(3)" paint-order="stroke"
                      text-anchor="middle" class="label">{{ m.label }}</text>
              </g>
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
/* 먼 점은 깊이 때문에 이미 흐리므로(--fade) 고정값 0.8이 아니라 자기 밝기의 0.8배로 옅어져야 올린 표시가 보인다 */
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

/* 떠 있는 유리 패널. 어두운 판 위라 반투명 배경에 블러를 둔다(명세서 5.5의 예외) */
.zoom { position: absolute; z-index: 3; display: flex; align-items: center; gap: 0.25rem; padding: 0.35rem; background: var(--map-panel);
  backdrop-filter: blur(16px); -webkit-backdrop-filter: blur(16px); border: 1px solid var(--map-line); border-radius: var(--radius-md); color: var(--text);
  box-shadow: inset 0 1px 0 rgb(255 255 255 / 0.08); }
.zoom button { min-height: 2.125rem; padding: 0 0.75rem; white-space: nowrap; border: 1px solid var(--border-control); border-radius: var(--radius-sm); background: rgb(255 255 255 / 0.05);
  color: var(--text); font: inherit; font-size: var(--fs-sm); font-weight: 600; cursor: pointer; transition: background-color 150ms, border-color 150ms; }
.zoom button:hover { background: rgb(255 255 255 / 0.14); border-color: var(--border-strong); }
.zoom button:focus-visible { outline: 2px solid var(--accent); outline-offset: 1px; }
.hint { padding: 0 0.5rem; font-size: var(--fs-sm); color: var(--text-muted); }
/* 끝없이 도는 애니메이션에는 opacity·transform을 쓰지 않는다: 브라우저가 요소마다(겹친 이웃까지) 합성 레이어를 따로 만드는데,
   최대로 확대하면 레이어 하나가 6000×7000px쯤이라 끌 때마다 수십 장을 다시 칠하느라 화면이 깨졌다(2026-12-23 측정 96장 8.4억 화소).
   fill-opacity·stroke-dashoffset·r은 레이어를 만들지 않고 보이는 곳만 칠한다 */
@keyframes tw { 0%, 100% { fill-opacity: 0.15; } 50% { fill-opacity: 0.95; } }
.tw { animation: tw 5s ease-in-out infinite; }
@keyframes pulse { 0% { r: var(--r); stroke-opacity: 0.85; } 100% { r: calc(var(--r) * 1.35); stroke-opacity: 0; } }
.pulse { animation: pulse 2.4s ease-out infinite; }
/* 점선 무늬(7px, 6px)의 배수만큼 밀어야 되풀이할 때 튀지 않는다 */
@keyframes orbit { to { stroke-dashoffset: -84; } }
.orbit { animation: orbit 4s linear infinite; }
.star-orbit { animation: orbit 5s linear infinite; }
/* 가만히 있을 때 종목 점의 반짝임과 성운 덩어리의 느린 밝기 변화(JMC-102). 주기·지연은 점마다 --tw·--br로 다르다. */
/* 85%까지만 어두워지면 반짝임이 보이지 않았다(사용자 피드백 2026-12-21). 색상은 그대로라 어두워져도 다른 단계 색으로 읽히지 않는다 */
@keyframes glint { 0%, 100% { fill-opacity: 1; } 50% { fill-opacity: 0.6; } }
@keyframes breathe { 0%, 100% { fill-opacity: 1; } 50% { fill-opacity: 0.78; } }
/* 빛 번짐: 점 자체 반짝임(glint)보다 빠르고 폭이 커서 둘레가 일렁이는 느낌을 준다. 색상은 그대로라 단계 색이 바뀌어 읽히지 않는다 */
@keyframes halo { 0%, 100% { fill-opacity: calc(var(--fade) * 0.15); } 50% { fill-opacity: calc(var(--fade) * 0.65); } }
.glint { animation: glint var(--tw) ease-in-out var(--twd) infinite; }
.breathe { animation: breathe var(--br) ease-in-out var(--brd) infinite; }
.halo { animation: halo var(--hw) ease-in-out var(--hwd) infinite; }
/* 블룸: 구름이 겹치는 자리가 더해져 밝아진다(빛을 더하는 screen 섞기, 사용자 피드백 2026-12-21). 점마다 블러 필터를 걸지 않고 섞기만 쓴다 */
.bloom, .halo { mix-blend-mode: screen; }
/* 내 종목의 십자 빛: 빛 번짐과 같은 박자로 밝아졌다 어두워진다 */
@keyframes flare { 0%, 100% { fill-opacity: 0.45; } 50% { fill-opacity: 1; } }
.flare { animation: flare var(--hw) ease-in-out var(--hwd) infinite; }
@media (prefers-reduced-motion: reduce) {
  .tw, .pulse, .orbit, .star-orbit, .glint, .breathe, .halo, .flare,
  .region-label, .cluster-label, .orb-reveal { animation: none; }
}
/* 오른쪽 사이드바가 빈자리를 줄여, 좁은 창에서는 안내 글이 왼쪽 아래 범례와 겹친다 */
@media (max-width: 80rem) { .hint { display: none; } }
/* 휴대폰: 단추를 세로로, 누르는 곳 44px */
@media (max-width: 48rem) {
  .zoom { flex-direction: column; }
  .zoom button { min-height: 2.75rem; min-width: 2.75rem; }
  .hint { display: none; }
}
</style>
