<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { CLUSTER_ZOOM_HINT, bubbleTitle, formatPct, memberTitle, regionCount, regionTitle, signedChange, volStepName } from '../../copy.js'
import { PARENT_ZOOM, STYLE_ZOOM, hazeSpots, heldKeys, guestSpot, mapLayers, mapLevel, memberSpots, openPath, starFocus, shiftBy, shiftDot, skyStep, wrap, driftAt, dotLook, warmSpots, keepInside, starField } from '../../clusters.js'
import { mix } from '../../portfolio.js'
import { shortName } from '../../stocks.js'

// 종목 묶음 지도(2차 개편): 화면을 다 쓰는 어두운 우주 판. 묶음은 반투명한 영역이고 안의 종목 점이 흐릿하게 비친다.
// 내 종목이 든 묶음은 빛나는 테두리와 퍼지는 고리, 고른 묶음은 도는 점선 궤도. 별 반짝임·고리·궤도는 움직임 줄이기 설정이면 멈춘다.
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

// 묶음 원이 화면에서 이 반지름(px)을 넘으면 흐린 점 대신 선으로 이은 소속 종목을 또렷하게 그린다
const DETAIL_PX = 70
const NAME_CLUSTER_PX = 130
const NAME_DOT_PX = 5
const FONT = 12

const box = ref(null)
const size = reactive({ w: 0, h: 0 })
const view = reactive({ tx: 0, ty: 0, k: 1 })
const reduceMotion = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches
// 깊이별 원근 이동 세기(JMC-102). 처음 값이고 사용자가 화면을 보고 조절한다(설계 docs/superpowers/specs/2026-12-21-cluster-map-depth-design.md)
// 종목 점 세기가 묶음보다 훨씬 큰 까닭: 고른 묶음은 화면 가운데에 놓여 점 몫이 거의 0이라, 0.012로는 끌어도 점끼리 차이가 보이지 않았다(사용자 피드백 2026-12-21).
// 대신 점 몫은 묶음 반지름의 DOT_CAP로 잘라 점이 묶음 밖으로 밀려 나가지 않게 한다. 0.08은 점끼리 깊이 차이가 약했다(사용자 피드백 2026-12-21)
const DEPTH_CLUSTER = reduceMotion ? 0 : 0.025
const DEPTH_DOT = reduceMotion ? 0 : 0.1
const DOT_CAP = 0.12
// 원근의 가운데는 패널이 가리지 않은 빈자리가 아니라 판 가운데다: 패널을 접고 펼 때 점이 따라 움직이지 않게
const center = computed(() => ({ x: size.w / 2, y: size.h / 2 }))

// '전체'는 가장 큰 묶음(좌표 원점)을 패널이 가리지 않은 빈자리 가운데에 두고 모든 묶음이 들어오게 맞춘다(명세서 5.2)
const reach = computed(() => ({ x: Math.max(-props.map.minX, props.map.maxX), y: Math.max(-props.map.minY, props.map.maxY) }))
const freeW = computed(() => Math.max(160, size.w - props.inset.l - props.inset.r))
const freeH = computed(() => Math.max(120, size.h - props.inset.t - props.inset.b))
const fitK = computed(() => Math.min(freeW.value / (2 * reach.value.x), freeH.value / (2 * reach.value.y)) * 0.95)
const clampK = (k) => Math.min(Math.max(k, fitK.value * 0.6), fitK.value * 40)

const fitView = () => ({ k: fitK.value, tx: props.inset.l + freeW.value / 2, ty: props.inset.t + freeH.value / 2 })
function clusterView(c, minK = 0) {
  const k = clampK(Math.max((Math.min(freeW.value, freeH.value) * 0.4) / c.r, minK))
  return { k, tx: props.inset.l + freeW.value / 2 - k * c.x, ty: props.inset.t + freeH.value / 2 - k * c.y }
}

let frame = 0
let landTimer = 0
// go(묶음 고르기·'전체'·확대 단추·처음 맞춤) 동안은 배경(별·성운)을 옮기지 않는다. 배율이 크게 바뀌는 동안 화면 가운데의 이동을 쌓으면
// 별이 화면을 쓸고 지나가고, 처음 열 때의 맞춤까지 쌓으면 성운이 한쪽 끝에 밀린 채 시작한다. 배경은 손으로 끌고 확대할 때만 따라온다
let holdSky = false
// 배경 감시는 Vue가 바뀐 값을 반영한 뒤에 돌므로, 그 뒤에 풀어야 마지막 이동까지 건너뛴다
const releaseSky = () => nextTick(() => { holdSky = false })
// 진행 중인 이동과 도착 맞춤 타이머를 함께 멈춘다. 타이머만 남으면 그 뒤의 휠·끌기·다음 이동을 앞 목적지로 되돌린다
function stopGo() {
  cancelAnimationFrame(frame)
  clearTimeout(landTimer)
  holdSky = false
}
function go(target, animate = true) {
  stopGo()
  holdSky = true
  if (!animate || reduceMotion) {
    Object.assign(view, target)
    return releaseSky()
  }
  const from = { ...view }
  const start = performance.now()
  const step = (now) => {
    const t = Math.min((now - start) / 350, 1)
    const e = 1 - (1 - t) ** 3
    for (const key of ['tx', 'ty']) view[key] = from[key] + (target[key] - from[key]) * e
    // 배율은 곱으로 보간해야 확대 속도가 고르게 보인다
    view.k = from.k * (target.k / from.k) ** e
    if (t < 1) frame = requestAnimationFrame(step)
  }
  frame = requestAnimationFrame(step)
  // 창이 가려져 requestAnimationFrame이 멈춰도 도착 자리는 맞춘다
  landTimer = setTimeout(() => {
    cancelAnimationFrame(frame)
    Object.assign(view, target)
    releaseSky()
  }, 400)
}

function zoomAt(px, py, factor) {
  stopGo()
  const k = clampK(view.k * factor)
  Object.assign(view, { tx: px - ((px - view.tx) * k) / view.k, ty: py - ((py - view.ty) * k) / view.k, k })
}
function zoomButton(factor) {
  const k = clampK(view.k * factor)
  const [cx, cy] = [props.inset.l + freeW.value / 2, props.inset.t + freeH.value / 2]
  go({ k, tx: cx - ((cx - view.tx) * k) / view.k, ty: cy - ((cy - view.ty) * k) / view.k })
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
    const f = starFocus(sc, starSpot(sc), { w: freeW.value, h: freeH.value }, NAME_CLUSTER_PX)
    const k = clampK(f.k)
    return go({ k, tx: props.inset.l + freeW.value / 2 - k * f.x, ty: props.inset.t + freeH.value / 2 - k * f.y }, animate)
  }
  // 지도에 없는 종목을 골랐으면 가짜 별을 만들지 않고, 걸러 보던 묶음이 있어도 전체 보기로 둔다
  const c = props.star ? null : byId.value.get(props.selected)
  go(c ? clusterView(c) : fitView(), animate)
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
    const [a, b] = [...pointers.values()]
    const d = Math.hypot(a.x - b.x, a.y - b.y)
    zoomAt((a.x + b.x) / 2, (a.y + b.y) / 2, d / pinch)
    pinch = d
    moved = true
  } else if (drag) {
    if (Math.hypot(p.x - drag.x, p.y - drag.y) > 4) {
      if (!moved) box.value.setPointerCapture?.(e.pointerId)
      moved = true
    }
    if (moved) {
      stopGo()
      Object.assign(view, { tx: drag.tx + p.x - drag.x, ty: drag.ty + p.y - drag.y })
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
// 2차 개편: 지도가 화면을 다 쓰므로 그냥 휠로 확대한다(페이지는 지도 밖에서 내린다)
function onWheel(e) {
  e.preventDefault()
  const p = local(e)
  stopGo()
  zoomAt(p.x, p.y, Math.exp(-e.deltaY * 0.0025))
}
const pickCluster = (c) => { if (!moved) emit('select', c.id) }
// 닫힌 영역을 누르면 그 영역에 맞춰 확대한다. 영역이 커서 맞춤 배율이 다음 단계에 못 미치면 다음 단계 배율까지 올린다
const openRegion = (r) => {
  if (!moved) go(clusterView(r, fitK.value * (r.kind === 'style' ? STYLE_ZOOM : PARENT_ZOOM) * 1.05))
}
const openStock = (m) => { if (!moved) emit('open', { market: m.market, symbol: m.symbol }) }
// 묶음·영역·종목 점·확대 단추 상자가 아닌 곳을 누르면 알린다. 끌어서 옮긴 뒤 손을 뗀 것은 누르기로 치지 않는다
function onBlank(e) {
  if (!moved && !e.target.closest?.('.cluster, .region, .member, .zoom')) emit('clear')
}

// 떠다님 시계(초). 초당 30번만 올린다: 6~12초 주기의 느린 움직임이라 더 자주 다시 그려도 눈에 차이가 없고 계산만 는다.
// 가장 가까운 점이 화면 기준 4px(선이 따라오므로 점에서 떨어지지 않는다), 먼 점은 dotLook의 sway만큼 덜. 8px는 너무 출렁였다(사용자 피드백 2026-12-21).
// 움직임 줄이기면 시계를 돌리지 않고 폭도 0이다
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
// 흐린 점이 확대했을 때와 같은 자리를 쓰도록 종목 점 자리를 쉬는 틈에 미리 계산한다(clusters.js hazeSpots).
// warmed는 한 번 채울 때마다 올려 흐린 점을 다시 그리게 한다. Safari에는 requestIdleCallback이 없어 짧은 타이머로 대신한다
const warmed = ref(0)
let warmTimer = 0
const idle = window.requestIdleCallback ?? ((fn) => setTimeout(() => { const t = performance.now(); fn({ timeRemaining: () => 8 - (performance.now() - t) }) }, 30))
const stopIdle = window.cancelIdleCallback ?? clearTimeout
let warmLeft = Infinity
function warm(deadline) {
  const left = warmSpots(props.map.clusters, () => deadline.timeRemaining() - 4)
  // 이번에 하나도 못 채웠으면 다시 그릴 것이 없다(쉬는 틈이 짧은 동안 흐린 점을 헛되이 다시 계산하지 않게)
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
    // 폭이 바뀌면 보던 묶음이 밖으로 밀리므로 고른 묶음이나 전체에 다시 맞춘다. 높이만 바뀔 때는 옮겨 둔 화면을 그대로 둔다
    if (size.w && widened) {
      focusSelected(false)
      ready = true
    }
  })
  observer.observe(box.value)
  box.value.addEventListener('wheel', onWheel, { passive: false })
})
onBeforeUnmount(() => {
  observer?.disconnect()
  box.value?.removeEventListener('wheel', onWheel)
  stopGo()
  cancelAnimationFrame(clockFrame)
  stopIdle(warmTimer)
})

const stars = computed(() => starField(size.w, size.h))

// 배경이 쌓아 온 이동(화면 px). 별은 판 밖으로 나가면 반대편에서 이어지고, 성운은 가장 먼 층(3%)이라 판 크기의 ±8%에서 멈춘다.
// 성운은 따로 쌓는다: 별 이동에서 잘라 내면 멀리 끈 뒤 돌아올 때 그만큼 되돌릴 때까지 성운이 멈춰 있다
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
// 영역 이름은 길어(상위 이름은 업종이 셋까지 붙는다) 띄어쓰기에서 두 줄로 나누고, 둘째 줄이 넘치면 자른다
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

// 점이 깊이만큼 옮겨지므로 선은 끌 때마다 옮긴 점으로 다시 잇는다(뼈대만이라 묶음당 많아야 19개, 기억해 두지 않는다).
// 종목 수 밖을 가리키는 선은 strongLinks가 이미 걸렀다
function segsOf(c, spots) {
  return c.bones.map((l) => ({
    x1: spots[l.a].x, y1: spots[l.a].y, x2: spots[l.b].x, y2: spots[l.b].y,
    // 상관 0.3(잇는 하한)에서 옅게, 0.8 이상이면 가장 진하게
    opacity: 0.12 + 0.5 * Math.min(Math.max((l.corr - 0.3) / 0.5, 0), 1),
  }))
}

// 묶음 깊이만큼 옮긴 자리. 흐린 점은 원래 좌표로 그리고 그 묶음 <g> 하나를 move만큼 옮긴다(점마다 다시 계산하지 않게)
function lift(c) {
  const p = shiftBy(c, DEPTH_CLUSTER * c.z, view, center.value)
  return { ...c, ...p, move: `translate(${p.x - c.x} ${p.y - c.y})` }
}

// 3단 지도(명세서 5.2): 배율로 스타일 → 상위 → 하위 단계를 정하고, 고른 하위 묶음이 든 스타일·상위는 배율과 상관없이 연다
// level은 문턱을 넘을 때만 값이 바뀌므로, 끌기·확대 프레임마다 다시 계산하는 것은 아래 '화면 안' 거르기뿐이다
const level = computed(() => mapLevel(view.k, fitK.value))
const path = computed(() => openPath(props.map, props.star?.clusterId ?? props.selected))
const layers = computed(() => mapLayers(props.map, level.value, path.value))
// pad: 반지름 비율 여유. 열린 묶음의 종목 점은 깊이 몫만큼 원 밖으로 나올 수 있어 그만큼 일찍 그린다(가장자리에서 점이 갑자기 사라지지 않게)
const onScreen = (c, pad = 0) => {
  const r = c.r * (1 + pad)
  return (c.x + r) * view.k + view.tx >= 0 && (c.x - r) * view.k + view.tx <= size.w && (c.y + r) * view.k + view.ty >= 0 && (c.y - r) * view.k + view.ty <= size.h
}
// 닫힌 영역 안의 하위 묶음은 이름 없이 흐리게만 비친다(누르면 영역이 열린다)
const ghostAll = computed(() => {
  warmed.value  // 쉬는 틈에 점 자리가 채워지면 흐린 점을 다시 그린다
  return layers.value.closed.map((c) => ({ ...c, ...LOOKS[c.grade ?? 0], spots: hazeOf(c) }))
})
// 화면 안팎은 옮긴 자리로 판단한다(가장자리에 걸친 묶음이 끄는 중에 갑자기 사라지지 않게)
const ghosts = computed(() => ghostAll.value.map(lift).filter(onScreen))
const regionAll = computed(() => layers.value.regions.map((r) => ({ ...r, held: r.inside.some((id) => mine.value.get(id)?.size) })))
const regions = computed(() => regionAll.value.filter(onScreen).map((r) => {
  const px = r.r * view.k
  return { ...r, px, hl: !!props.hover && r.inside.includes(props.hover), lines: px < 30 ? [] : [...wrap2(r.name, Math.max(px * 2, 90)), px >= 46 && regionCount(r.kind, r.kids.length)].filter(Boolean) }
}))
// 상위 단계에서는 열린 스타일의 테두리와 이름을 옅게 남겨 어느 스타일의 상위인지 보이게 한다
const frames = computed(() => layers.value.frames.filter(onScreen))

// 흐린 점: 확대했을 때와 같은 자리·크기·밝기(dotLook)로 그려 확대 전후 그림이 이어지게 한다. 이동·떠다님은 묶음 단위로만 한다
function hazeOf(c, isMine = () => false) {
  return hazeSpots(c).map((m) => {
    const own = isMine(m)
    const look = dotLook(m.z, own)
    return { ...m, r: m.r * look.scale, fade: look.fade, held: own }
  })
}

// 화면 밖 묶음은 그리지 않는다
const shown = computed(() => {
  warmed.value  // 위 ghostAll과 같은 까닭
  // 점 자리 기억(memberSpots·hazeSpots)은 원래 묶음 객체로 찾으므로 옮긴 사본(s)과 따로 들고 간다
  return layers.value.open.map((c) => [c, lift(c)]).filter(([, s]) => onScreen(s, DOT_CAP)).map(([c, s]) => {
    const k = view.k
    const look = LOOKS[c.grade ?? 0]
    const px = c.r * k
    const keys = mine.value.get(c.id)
    const held = keys?.size ?? 0
    const riskShare = props.held.get(c.id)?.riskShare ?? null
    // 고른 종목이 든 묶음은 배율 문턱에 걸려도 점을 또렷하게 그린다(별이 흐린 점으로 묻히지 않게)
    const starHere = !!props.star && c.id === props.star.clusterId
    const detail = px >= DETAIL_PX || starHere
    const isMine = (m) => keys?.has(`${m.market}:${m.symbol}`) ?? false
    const base = detail ? memberSpots(c) : null
    // 끼워 넣은 점은 맨 뒤에 붙인다: 선(segsOf)이 종목 번호로 이어 앞 순서가 바뀌면 안 된다
    const members = detail && starHere && !base.some(isStar) ? [...base, guestSpot(c, props.star)] : base
    const spots = detail ? members.map((m) => {
      const own = isMine(m)
      const chosen = starHere && isStar(m)
      // 고른 종목은 내 종목처럼 깊이로 흐려지거나 번지지 않는다(먼 점이면 궤도 안이 비어 보였다)
      const look = dotLook(m.z, own || chosen)
      const r = m.r * look.scale
      const at = keepInside(shiftDot(m, DEPTH_CLUSTER * c.z, DEPTH_DOT * m.z, DOT_CAP * c.r, view, center.value), s, 0.95 * c.r - r)
      return { ...m, ...look, ...at, r, held: own, chosen }
    }) : hazeOf(c, isMine)
    const names = detail && px >= NAME_CLUSTER_PX
    // 색만으로 전하지 않는다(명세서 5.5): 원이 넉넉하면 중심 종목과 변동성 단계, 더 넉넉하면 어제 등락을 쓰고, 내 묶음은 위험 기여를 쓴다
    const change = c.change != null ? `어제 ${signedChange(c.change)}` : null
    const lines = detail || px < 26 ? []
      : held ? [riskShare != null ? formatPct(riskShare) : `내 종목 ${held}`, px >= 34 && c.hubName && clip(c.hubName, px * 1.7), px >= 50 && change].filter(Boolean)
        : [px >= 30 && c.hubName && clip(c.hubName, px * 1.7), px >= 40 && clip(look.gradeName, px * 1.7), px >= 50 && change].filter(Boolean)
    return {
      ...s, ...look, detail, held, picked: c.id === props.selected, lines,
      title: detail ? clip([c.name, look.gradeName, change].filter(Boolean).join(' · '), Math.max(px * 1.6, 260)) : null,
      spots: placeNames(spots, names),
    }
  })
})
// 묶음 이름·숫자는 원 그림을 모두 그린 뒤 맨 위 층에 그린다(이웃 원과 종목 점에 덮이거나 덮지 않게).
// 크게 본 묶음의 이름은 원 안쪽 위가 아니라 원 바로 위 바깥에 둔다: 안쪽에 두면 종목 점과 이름을 가린다(사용자 피드백 2026-12-11)
const labels = computed(() => [...layered.value.flatMap((c) => {
  if (c.detail) return c.title ? [{ key: `${c.id}-t`, x: c.x, y: c.y - c.r - unit(10), text: c.title, size: unit(FONT + 1), weight: 700, fill: INK }] : []
  return c.lines.map((line, i) => ({
    key: `${c.id}-${i}`, x: c.x, y: c.y + unit((i - (c.lines.length - 1) / 2) * 16 + 4), text: line,
    size: unit(i === 0 && c.held ? FONT + 3 : FONT - 1), weight: i === 0 && c.held ? 700 : 400, fill: i === 0 && c.held ? WHITE : INK,
  }))
}), ...regions.value.flatMap((r) => r.lines.map((line, i) => {
  const count = i === r.lines.length - 1 && r.px >= 46
  return { key: `${r.id}-${i}`, x: r.x, y: r.y + unit((i - (r.lines.length - 1) / 2) * 18 + 4), text: line,
    size: unit(count ? FONT - 1 : FONT + 2), weight: count ? 400 : 700, fill: count ? MUTED : WHITE }
})), ...frames.value.map((s) => ({ key: `f-${s.id}`, x: s.x, y: s.y - s.r - unit(10), text: s.name, size: unit(FONT + 1), weight: 700, fill: MUTED }))])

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

// 내 묶음·고른 묶음을 위에 그린다(빛나는 테두리가 이웃 원에 덮이지 않게)
const layered = computed(() => [...shown.value].sort((a, b) => (a.held ? 1 : 0) + (a.picked ? 2 : 0) - (b.held ? 1 : 0) - (b.picked ? 2 : 0)))

// 가만히 있을 때의 떠다님(JMC-102): 확대한 묶음의 점·빛·이름과 선 끝이 같은 자리를 쓰도록 여기서 한꺼번에 옮긴다.
// 이름 겹침(placeNames)은 shown에서 떠다니기 전 자리로 판단해 둔다(이름이 떠다니며 나타났다 사라지지 않게).
// clock은 확대한 묶음이 있을 때만 읽히므로, 전체 보기에서는 시계가 돌아도 다시 계산하지 않는다
const drawn = computed(() => layered.value.map((c) => {
  if (!c.detail) return c
  const amp = unit(DRIFT_PX)
  const spots = c.spots.map((m) => {
    const d = driftAt(m.wob, clock.value, amp * m.sway)
    return { ...m, x: m.x + d.x, y: m.y + d.y }
  })
  // 먼 점부터 그려 가까운 점이 위에 겹친다. 선(segsOf)은 종목 번호로 잇으므로 원래 순서의 spots를 쓴다
  return { ...c, spots, byDepth: [...spots].sort((a, b) => a.z - b.z), segs: segsOf(c, spots) }
}))
</script>

<template>
  <div ref="box" class="space" @pointerdown="onDown" @pointermove="onMove" @pointerup="onUp" @pointercancel="onUp" @click="onBlank">
    <!-- 키보드·화면 낭독기로는 패널의 고르기 상자로 같은 묶음을 고른다 -->
    <svg v-if="size.w" :width="size.w" :height="size.h" aria-hidden="true">
      <defs>
        <radialGradient v-for="l in LOOKS" :id="`cm-rg-${l.g}`" :key="l.g" cx="50%" cy="50%" r="50%">
          <stop offset="0" :stop-color="l.color" stop-opacity="0.2" />
          <stop offset="0.7" :stop-color="l.color" stop-opacity="0.1" />
          <stop offset="1" :stop-color="l.color" stop-opacity="0" />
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
        <radialGradient v-for="(c, i) in NEB" :id="`cm-neb-${i}`" :key="`n${i}`" cx="50%" cy="50%" r="50%">
          <stop offset="0" :stop-color="c" :stop-opacity="i ? 0.12 : 0.22" />
          <stop offset="1" :stop-color="c" stop-opacity="0" />
        </radialGradient>
        <!-- 블러 크기는 화면 px로 고정한다: 확대된 묶음 안에서 user 단위가 배율만큼 커지므로 배율로 나눈다 -->
        <filter id="cm-glow" x="-60%" y="-60%" width="220%" height="220%"><feGaussianBlur :stdDeviation="5 / view.k" /></filter>
        <filter id="cm-haze" x="-20%" y="-20%" width="140%" height="140%"><feGaussianBlur :stdDeviation="0.9 / view.k" /></filter>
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
        <g v-for="c in ghosts" :key="`gh-${c.id}`" class="ghost">
          <circle :cx="c.x" :cy="c.y" :r="c.r" :fill="`url(#cm-rg-${c.g})`" />
          <g :transform="c.move">
            <g class="breathe" :style="c.idle">
              <g filter="url(#cm-haze)" opacity="0.4">
                <circle v-for="(m, i) in c.spots" :key="i" :cx="m.x" :cy="m.y" :r="Math.max(m.r, unit(0.8))" :fill="c.dot" :fill-opacity="m.fade" />
              </g>
            </g>
          </g>
        </g>
        <circle v-for="s in frames" :key="`f-${s.id}`" :cx="s.x" :cy="s.y" :r="s.r" fill="none" :stroke="MUTED" stroke-opacity="0.3"
                stroke-width="1" vector-effect="non-scaling-stroke" class="ghost" />
        <g v-for="r in regions" :key="`r-${r.id}`" class="region" @click="openRegion(r)">
          <title>{{ regionTitle(r.kind, r) }}</title>
          <circle v-if="r.held" :cx="r.x" :cy="r.y" :r="r.r" fill="none" :stroke="GLOW" stroke-width="5" opacity="0.35" filter="url(#cm-glow)" vector-effect="non-scaling-stroke" />
          <!-- 테두리 안 전체를 누를 수 있게 투명하게 채운다 -->
          <circle :cx="r.x" :cy="r.y" :r="r.r" fill="transparent" :stroke="r.hl ? WHITE : r.held ? GLOW : MUTED" :stroke-opacity="r.hl || r.held ? 0.9 : 0.45"
                  :stroke-width="r.kind === 'style' ? 1.5 : 1" :stroke-dasharray="r.kind === 'style' ? null : '4 4'" vector-effect="non-scaling-stroke" />
        </g>
        <g v-for="c in drawn" :key="c.id" class="cluster" @click="pickCluster(c)">
          <title>{{ bubbleTitle(c) }}</title>
          <template v-if="c.held">
            <circle :cx="c.x" :cy="c.y" :r="c.r" fill="none" :stroke="GLOW" stroke-width="5" opacity="0.35" filter="url(#cm-glow)" vector-effect="non-scaling-stroke" />
            <circle class="pulse" :cx="c.x" :cy="c.y" :r="c.r + unit(3)" fill="none" :stroke="GLOW" stroke-width="1.2" vector-effect="non-scaling-stroke" />
          </template>
          <!-- 윤곽선 없이 가장자리로 갈수록 사라지는 영역(사용자 피드백 2026-12-11). 내 묶음은 둘레의 빛과 고리로 가린다 -->
          <circle :cx="c.x" :cy="c.y" :r="c.r" :fill="`url(#cm-rg-${c.g})`" />
          <!-- 줌아웃: 소속 종목이 흐릿하게 비친다. 내 종목만 또렷한 흰 점 -->
          <g v-if="!c.detail" :transform="c.move">
            <!-- 흐린 점 묶음에 직접 걸지 않는다: 그 요소의 투명도 속성을 애니메이션이 덮어쓴다. 내 종목 흰 점은 밝기를 바꾸지 않는다 -->
            <g class="breathe" :style="c.idle">
              <g filter="url(#cm-haze)" :opacity="c.held ? 0.8 : 0.62" class="haze">
                <circle v-for="(m, i) in c.spots" :key="i" :cx="m.x" :cy="m.y" :r="Math.max(m.r, unit(0.8))" :fill="c.dot" :fill-opacity="m.fade" />
              </g>
            </g>
            <template v-for="(m, i) in c.spots" :key="`h${i}`">
              <circle v-if="m.held" :cx="m.x" :cy="m.y" :r="Math.max(m.r, unit(2.5))" :fill="WHITE" class="haze" />
            </template>
          </g>
          <circle v-if="(c.picked && !star) || c.id === hover" class="orbit" :cx="c.x" :cy="c.y" :r="c.r + unit(9)" fill="none" :stroke="WHITE" stroke-width="1"
                  stroke-dasharray="2 5" vector-effect="non-scaling-stroke" />
          <template v-if="c.detail">
            <line v-for="(s, i) in c.segs" :key="`l${i}`" :x1="s.x1" :y1="s.y1" :x2="s.x2" :y2="s.y2" :stroke="WHITE"
                  :stroke-opacity="s.opacity" stroke-width="1" vector-effect="non-scaling-stroke" />
            <g v-for="m in c.byDepth" :key="`${m.market}:${m.symbol}`" class="member" @click.stop="openStock(m)">
              <title>{{ memberTitle(m) }}</title>
              <circle v-if="m.held" :cx="m.x" :cy="m.y" :r="m.r + unit(3)" :fill="GLOW" opacity="0.3" filter="url(#cm-glow)" />
              <!-- 빛 번짐만 깜빡인다(사용자 피드백 2026-12-21). 밝기 폭은 깊이(--fade)에 곱해 먼 점의 번짐이 가까운 점보다 밝아지지 않게 한다 -->
              <circle v-else :cx="m.x" :cy="m.y" :r="m.r * 1.9" :fill="`url(#cm-halo-${c.g})`" :opacity="m.fade * 0.4"
                      :style="{ ...m.idle, '--fade': m.fade }" class="halo" />
              <!-- 반짝임은 점을 감싼 요소에 건다: 점의 투명도는 깊이별 밝기와 마우스 올림이 쓴다. 내 종목은 가장 또렷해야 해 반짝이지 않는다.
                   bloom(겹침 밝히기)도 이 요소에 건다: 투명도가 바뀌는 그룹 안쪽에 걸면 그룹 밖 이웃 점과 섞이지 않는다 -->
              <g :class="{ glint: !m.held }" :style="m.idle" class="bloom">
                <!-- 블러 필터 대신 방사형 면 하나로 흐리게 그려 점이 많아도 가볍다 -->
                <circle :cx="m.x" :cy="m.y" :r="m.r * 1.3" :fill="m.held ? 'url(#cm-dot-held)' : `url(#cm-${m.soft ? 'soft' : 'dot'}-${c.g})`" :opacity="m.fade" :style="{ '--fade': m.fade }" class="dot" />
                <!-- 선이 닿는 실제 종목 자리의 광점(사용자 피드백 2026-12-21). 크기는 화면 px로 고정해 확대해도 같은 바늘 끝만 하다 -->
                <circle :cx="m.x" :cy="m.y" :r="unit(m.spark)" :fill="m.held ? WHITE : c.spark" :opacity="Math.min(1, m.fade + 0.2)" class="spark" />
              </g>
              <!-- 가까운 점과 내 종목의 십자 빛. 바깥 g가 자리를, 안쪽 g가 크기 애니메이션을 맡는다(CSS transform이 transform 속성을 덮어쓰므로) -->
              <g v-if="m.flare" :transform="`translate(${m.x} ${m.y})`" class="spark-at">
                <!-- 내 종목은 애니메이션 최고치(0.9)보다 밝게 고정한다. 다른 점의 0.5는 움직임 줄이기에서 애니메이션 대신 쓰인다 -->
                <g :class="{ flare: !m.held }" :style="m.idle" :opacity="m.held ? 1 : 0.5">
                  <ellipse :rx="unit(m.spark * 4.5)" :ry="unit(0.45)" :fill="m.held ? WHITE : c.spark" />
                  <ellipse :rx="unit(0.45)" :ry="unit(m.spark * 4.5)" :fill="m.held ? WHITE : c.spark" />
                </g>
              </g>
              <!-- 고른 종목: 묶음을 고를 때 쓰는 점선 궤도를 별 크기로 줄여 두른다 -->
              <circle v-if="m.chosen" class="star-orbit" :cx="m.x" :cy="m.y" :r="m.r * 1.3 + unit(8)" fill="none" :stroke="WHITE" stroke-width="1.2"
                      stroke-dasharray="2 4" vector-effect="non-scaling-stroke" />
              <text v-if="m.label" :x="m.x" :y="m.y + m.r + unit(FONT + 1 + (m.chosen ? STAR_NAME_DROP : 0))" :font-size="unit(m.chosen ? FONT + 1 : FONT - 1)"
                    :font-weight="m.held || m.chosen ? 700 : 400" :fill="m.held || m.chosen ? WHITE : MUTED" :stroke="BG" :stroke-width="unit(3)" paint-order="stroke"
                    text-anchor="middle" class="label">{{ m.label }}</text>
            </g>
          </template>
        </g>
        <text v-for="l in labels" :key="l.key" :x="l.x" :y="l.y" :font-size="l.size" :font-weight="l.weight" :fill="l.fill"
              :stroke="BG" :stroke-width="unit(3)" paint-order="stroke" text-anchor="middle" class="label">{{ l.text }}</text>
      </g>
    </svg>
    <div v-if="controls" class="zoom" :style="{ right: `${inset.r + 16}px`, bottom: `${inset.b + 16}px` }" role="group" aria-label="지도 확대">
      <button type="button" @click="zoomButton(1.6)">확대</button>
      <button type="button" @click="zoomButton(1 / 1.6)">축소</button>
      <button type="button" @click="go(fitView())">전체</button>
      <span class="hint">{{ CLUSTER_ZOOM_HINT }}</span>
    </div>
  </div>
</template>

<style scoped>
.space { position: absolute; inset: 0; overflow: hidden; background: var(--surface); touch-action: none; cursor: grab; user-select: none; }
.space:active { cursor: grabbing; }
svg { display: block; }
.cluster, .member { cursor: pointer; }
.haze, .label, .ghost, .halo, .spark, .spark-at, .star-orbit { pointer-events: none; }
.region { cursor: zoom-in; }
.dot { transition: opacity 150ms; }
/* 먼 점은 깊이 때문에 이미 흐리므로(--fade) 고정값 0.8이 아니라 자기 밝기의 0.8배로 옅어져야 올린 표시가 보인다 */
.member:hover .dot { opacity: calc(var(--fade, 1) * 0.8); }
/* 떠 있는 유리 패널. 어두운 판 위라 반투명 배경에 블러를 둔다(명세서 5.5의 예외) */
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
/* 가만히 있을 때 종목 점의 반짝임과 흐린 점 묶음의 느린 밝기 변화(JMC-102). 주기·지연은 점마다 --tw·--br로 다르다. 떠다님은 drawn이 계산한다 */
/* 85%까지만 어두워지면 반짝임이 보이지 않았다(사용자 피드백 2026-12-21). 색상은 그대로라 어두워져도 다른 단계 색으로 읽히지 않는다 */
@keyframes glint { 0%, 100% { opacity: 1; } 50% { opacity: 0.6; } }
@keyframes breathe { 0%, 100% { opacity: 1; } 50% { opacity: 0.78; } }
/* 빛 번짐: 점 자체 반짝임(glint)보다 빠르고 폭이 커서 둘레가 일렁이는 느낌을 준다. 색상은 그대로라 단계 색이 바뀌어 읽히지 않는다 */
@keyframes halo { 0%, 100% { opacity: calc(var(--fade) * 0.15); } 50% { opacity: calc(var(--fade) * 0.65); } }
.glint { animation: glint var(--tw) ease-in-out var(--twd) infinite; }
.breathe { animation: breathe var(--br) ease-in-out var(--brd) infinite; }
.halo { animation: halo var(--hw) ease-in-out var(--hwd) infinite; }
/* 블룸: 구름이 겹치는 자리가 더해져 밝아진다(빛을 더하는 screen 섞기, 사용자 피드백 2026-12-21). 점마다 블러 필터를 걸지 않고 섞기만 쓴다 */
.bloom, .halo { mix-blend-mode: screen; }
/* 십자 빛: 빛 번짐과 같은 박자로 길어졌다 짧아진다. 원점(종목 자리)을 중심으로 커진다 */
@keyframes flare { 0%, 100% { transform: scale(0.55); opacity: 0.35; } 50% { transform: scale(1); opacity: 0.9; } }
.flare { animation: flare var(--hw) ease-in-out var(--hwd) infinite; }
@media (prefers-reduced-motion: reduce) { .tw, .pulse, .orbit, .star-orbit, .glint, .breathe, .halo, .flare { animation: none; } }
/* 오른쪽 사이드바가 빈자리를 줄여, 좁은 창에서는 안내 글이 왼쪽 아래 범례와 겹친다 */
@media (max-width: 80rem) { .hint { display: none; } }
/* 휴대폰: 단추를 세로로, 누르는 곳 44px */
@media (max-width: 48rem) {
  .zoom { flex-direction: column; }
  .zoom button { min-height: 2.75rem; min-width: 2.75rem; }
  .hint { display: none; }
}
</style>
