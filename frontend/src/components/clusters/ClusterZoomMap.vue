<script setup>
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { CLUSTER_ZOOM_HINT, bubbleTitle, formatPct, memberTitle, regionCount, regionTitle, signedChange, volStepName } from '../../copy.js'
import { PARENT_ZOOM, STYLE_ZOOM, hazeSpots, heldKeys, mapLayers, mapLevel, memberSpots, openPath } from '../../clusters.js'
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
})
const emit = defineEmits(['select'])
const router = useRouter()

// SVG 속성에 쓸 실제 색 값. styles.css의 변수에서 읽는다
const root = getComputedStyle(document.documentElement)
const css = (name) => root.getPropertyValue(name).trim()
const GRADE_COLORS = [1, 2, 3, 4, 5].map((g) => css(`--grade-${g}`))
// 점수 없는 묶음은 등급 색이 아닌 회색
const NO_SCORE = css('--map-none')
const WHITE = css('--map-white')
const INK = css('--map-ink')
const MUTED = css('--map-muted')
const GLOW = css('--map-glow')
const STAR = css('--map-star')
const BG = css('--map-bg')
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
// 진행 중인 이동과 도착 맞춤 타이머를 함께 멈춘다. 타이머만 남으면 그 뒤의 휠·끌기·다음 이동을 앞 목적지로 되돌린다
function stopGo() {
  cancelAnimationFrame(frame)
  clearTimeout(landTimer)
}
function go(target, animate = true) {
  stopGo()
  if (!animate || reduceMotion) return Object.assign(view, target)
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
  landTimer = setTimeout(() => { cancelAnimationFrame(frame); Object.assign(view, target) }, 400)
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
function focusSelected(animate) {
  const c = byId.value.get(props.selected)
  go(c ? clusterView(c) : fitView(), animate)
}
watch(() => props.selected, () => { if (ready) focusSelected(true) })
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
const openStock = (m) => { if (!moved) router.push(`/stocks/${m.market}/${m.symbol}`) }

let observer
onMounted(() => {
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
})

// 별: 판 크기에 비례한 수를 늘 같은 자리에(씨앗 고정 난수). 다섯에 하나만 반짝인다
function seeded(seed) {
  return () => {
    seed = (seed + 0x6d2b79f5) | 0
    let t = Math.imul(seed ^ (seed >>> 15), 1 | seed)
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296
  }
}
const stars = computed(() => {
  const rnd = seeded(7)
  const n = Math.round(Math.min(260, (size.w * size.h) / 3600))
  return Array.from({ length: n }, (_, i) => ({
    x: rnd() * size.w, y: rnd() * size.h, r: [0.5, 0.6, 0.7, 0.9, 1.1, 1.4][Math.floor(rnd() * 6)], o: 0.25 + rnd() * 0.65,
    tw: i % 5 === 0 ? { animationDelay: `-${(rnd() * 6).toFixed(1)}s`, animationDuration: `${(3 + rnd() * 4).toFixed(1)}s` } : null,
  }))
})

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
  g, color, dot: mix(color, WHITE, 0.15), light: mix(color, WHITE, 0.55), gradeName: volStepName(g),
}))
const mine = computed(() => heldKeys(props.held))

const segCache = new WeakMap()
function segsOf(c, spots) {
  if (!segCache.has(c)) {
    segCache.set(c, c.links.filter((l) => spots[l.a] && spots[l.b]).map((l) => ({
      x1: spots[l.a].x, y1: spots[l.a].y, x2: spots[l.b].x, y2: spots[l.b].y,
      // 상관 0.3(잇는 하한)에서 옅게, 0.8 이상이면 가장 진하게
      opacity: 0.12 + 0.5 * Math.min(Math.max((l.corr - 0.3) / 0.5, 0), 1),
    })))
  }
  return segCache.get(c)
}

// 3단 지도(명세서 5.2): 배율로 스타일 → 상위 → 하위 단계를 정하고, 고른 하위 묶음이 든 스타일·상위는 배율과 상관없이 연다
// level은 문턱을 넘을 때만 값이 바뀌므로, 끌기·확대 프레임마다 다시 계산하는 것은 아래 '화면 안' 거르기뿐이다
const level = computed(() => mapLevel(view.k, fitK.value))
const path = computed(() => openPath(props.map, props.selected))
const layers = computed(() => mapLayers(props.map, level.value, path.value))
const onScreen = (c) => (c.x + c.r) * view.k + view.tx >= 0 && (c.x - c.r) * view.k + view.tx <= size.w
  && (c.y + c.r) * view.k + view.ty >= 0 && (c.y - c.r) * view.k + view.ty <= size.h
// 닫힌 영역 안의 하위 묶음은 이름 없이 흐리게만 비친다(누르면 영역이 열린다)
const ghostAll = computed(() => layers.value.closed.map((c) => ({ ...c, ...LOOKS[c.grade ?? 0], spots: hazeSpots(c) })))
const ghosts = computed(() => ghostAll.value.filter(onScreen))
const regionAll = computed(() => layers.value.regions.map((r) => ({ ...r, held: r.inside.some((id) => mine.value.get(id)?.size) })))
const regions = computed(() => regionAll.value.filter(onScreen).map((r) => {
  const px = r.r * view.k
  return { ...r, px, lines: px < 30 ? [] : [...wrap2(r.name, Math.max(px * 2, 90)), px >= 46 && regionCount(r.kind, r.kids.length)].filter(Boolean) }
}))
// 상위 단계에서는 열린 스타일의 테두리와 이름을 옅게 남겨 어느 스타일의 상위인지 보이게 한다
const frames = computed(() => layers.value.frames.filter(onScreen))

// 화면 밖 묶음은 그리지 않는다
const shown = computed(() => {
  return layers.value.open.filter(onScreen).map((c) => {
    const k = view.k
    const look = LOOKS[c.grade ?? 0]
    const px = c.r * k
    const keys = mine.value.get(c.id)
    const held = keys?.size ?? 0
    const riskShare = props.held.get(c.id)?.riskShare ?? null
    const detail = px >= DETAIL_PX
    const spots = detail ? memberSpots(c) : hazeSpots(c)
    const isMine = (m) => keys?.has(`${m.market}:${m.symbol}`) ?? false
    const names = detail && px >= NAME_CLUSTER_PX
    // 색만으로 전하지 않는다(명세서 5.5): 원이 넉넉하면 중심 종목과 변동성 단계, 더 넉넉하면 어제 등락을 쓰고, 내 묶음은 위험 기여를 쓴다
    const change = c.change != null ? `어제 ${signedChange(c.change)}` : null
    const lines = detail || px < 26 ? []
      : held ? [riskShare != null ? formatPct(riskShare) : `내 종목 ${held}`, px >= 34 && c.hubName && clip(c.hubName, px * 1.7), px >= 50 && change].filter(Boolean)
        : [px >= 30 && c.hubName && clip(c.hubName, px * 1.7), px >= 40 && clip(look.gradeName, px * 1.7), px >= 50 && change].filter(Boolean)
    return {
      ...c, ...look, detail, held, picked: c.id === props.selected, lines,
      title: detail ? clip([c.name, look.gradeName, change].filter(Boolean).join(' · '), Math.max(px * 1.6, 260)) : null,
      spots: placeNames(spots.map((m) => ({ ...m, held: isMine(m) })), names),
      segs: detail ? segsOf(c, spots) : [],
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
function placeNames(spots, on) {
  if (!on) return spots
  const k = view.k
  const boxes = []
  const order = [...spots.keys()].sort((a, b) => (spots[b].held - spots[a].held) || spots[b].r - spots[a].r)
  for (const i of order) {
    const m = spots[i]
    if (!m.held && m.r * k < NAME_DOT_PX) continue
    const text = clip(shortName(m.name, m.market) || m.symbol, 120)
    if (!text) continue
    const w = [...text].reduce((t, ch) => t + charWidth(ch) * ((FONT - 1) / FONT), 0) + 4
    const box = { l: m.x * k - w / 2, r: m.x * k + w / 2, t: (m.y + m.r) * k + 1, b: (m.y + m.r) * k + FONT + 4 }
    if (boxes.some((o) => box.l < o.r && box.r > o.l && box.t < o.b && box.b > o.t)) continue
    boxes.push(box)
    spots[i] = { ...m, label: text }
  }
  return spots
}

// 내 묶음·고른 묶음을 위에 그린다(빛나는 테두리가 이웃 원에 덮이지 않게)
const layered = computed(() => [...shown.value].sort((a, b) => (a.held ? 1 : 0) + (a.picked ? 2 : 0) - (b.held ? 1 : 0) - (b.picked ? 2 : 0)))
</script>

<template>
  <div ref="box" class="space" @pointerdown="onDown" @pointermove="onMove" @pointerup="onUp" @pointercancel="onUp">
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
      <ellipse :cx="size.w * 0.42" :cy="size.h * 0.45" :rx="size.w * 0.38" :ry="size.h * 0.42" fill="url(#cm-neb-0)" />
      <ellipse :cx="size.w * 0.7" :cy="size.h * 0.75" :rx="size.w * 0.3" :ry="size.h * 0.3" fill="url(#cm-neb-1)" />
      <g>
        <circle v-for="(s, i) in stars" :key="i" :cx="s.x" :cy="s.y" :r="s.r" :fill="STAR" :opacity="s.o" :class="{ tw: s.tw }" :style="s.tw" />
      </g>
      <g :transform="`translate(${view.tx} ${view.ty}) scale(${view.k})`">
        <g v-for="c in ghosts" :key="`gh-${c.id}`" class="ghost">
          <circle :cx="c.x" :cy="c.y" :r="c.r" :fill="`url(#cm-rg-${c.g})`" />
          <g filter="url(#cm-haze)" opacity="0.4">
            <circle v-for="(m, i) in c.spots" :key="i" :cx="m.x" :cy="m.y" :r="Math.max(m.r, unit(0.8))" :fill="c.dot" />
          </g>
        </g>
        <circle v-for="s in frames" :key="`f-${s.id}`" :cx="s.x" :cy="s.y" :r="s.r" fill="none" :stroke="MUTED" stroke-opacity="0.3"
                stroke-width="1" vector-effect="non-scaling-stroke" class="ghost" />
        <g v-for="r in regions" :key="`r-${r.id}`" class="region" @click="openRegion(r)">
          <title>{{ regionTitle(r.kind, r) }}</title>
          <circle v-if="r.held" :cx="r.x" :cy="r.y" :r="r.r" fill="none" :stroke="GLOW" stroke-width="5" opacity="0.35" filter="url(#cm-glow)" vector-effect="non-scaling-stroke" />
          <!-- 테두리 안 전체를 누를 수 있게 투명하게 채운다 -->
          <circle :cx="r.x" :cy="r.y" :r="r.r" fill="transparent" :stroke="r.held ? GLOW : MUTED" :stroke-opacity="r.held ? 0.9 : 0.45"
                  :stroke-width="r.kind === 'style' ? 1.5 : 1" :stroke-dasharray="r.kind === 'style' ? null : '4 4'" vector-effect="non-scaling-stroke" />
        </g>
        <g v-for="c in layered" :key="c.id" class="cluster" @click="pickCluster(c)">
          <title>{{ bubbleTitle(c) }}</title>
          <template v-if="c.held">
            <circle :cx="c.x" :cy="c.y" :r="c.r" fill="none" :stroke="GLOW" stroke-width="5" opacity="0.35" filter="url(#cm-glow)" vector-effect="non-scaling-stroke" />
            <circle class="pulse" :cx="c.x" :cy="c.y" :r="c.r + unit(3)" fill="none" :stroke="GLOW" stroke-width="1.2" vector-effect="non-scaling-stroke" />
          </template>
          <!-- 윤곽선 없이 가장자리로 갈수록 사라지는 영역(사용자 피드백 2026-12-11). 내 묶음은 둘레의 빛과 고리로 가린다 -->
          <circle :cx="c.x" :cy="c.y" :r="c.r" :fill="`url(#cm-rg-${c.g})`" />
          <!-- 줌아웃: 소속 종목이 흐릿하게 비친다. 내 종목만 또렷한 흰 점 -->
          <template v-if="!c.detail">
            <g filter="url(#cm-haze)" :opacity="c.held ? 0.8 : 0.62" class="haze">
              <circle v-for="(m, i) in c.spots" :key="i" :cx="m.x" :cy="m.y" :r="Math.max(m.r, unit(0.8))" :fill="c.dot" />
            </g>
            <template v-for="(m, i) in c.spots" :key="`h${i}`">
              <circle v-if="m.held" :cx="m.x" :cy="m.y" :r="Math.max(m.r, unit(2.5))" :fill="WHITE" class="haze" />
            </template>
          </template>
          <circle v-if="c.picked" class="orbit" :cx="c.x" :cy="c.y" :r="c.r + unit(9)" fill="none" :stroke="WHITE" stroke-width="1"
                  stroke-dasharray="2 5" vector-effect="non-scaling-stroke" />
          <template v-if="c.detail">
            <line v-for="(s, i) in c.segs" :key="`l${i}`" :x1="s.x1" :y1="s.y1" :x2="s.x2" :y2="s.y2" :stroke="WHITE"
                  :stroke-opacity="s.opacity" stroke-width="1" vector-effect="non-scaling-stroke" />
            <g v-for="m in c.spots" :key="`${m.market}:${m.symbol}`" class="member" @click.stop="openStock(m)">
              <title>{{ memberTitle(m) }}</title>
              <circle v-if="m.held" :cx="m.x" :cy="m.y" :r="m.r + unit(3)" :fill="GLOW" opacity="0.3" filter="url(#cm-glow)" />
              <!-- 블러 필터 대신 방사형 면 하나로 흐리게 그려 점이 많아도 가볍다 -->
              <circle :cx="m.x" :cy="m.y" :r="m.r * 1.3" :fill="m.held ? 'url(#cm-dot-held)' : `url(#cm-dot-${c.g})`" class="dot" />
              <text v-if="m.label" :x="m.x" :y="m.y + m.r + unit(FONT + 1)" :font-size="unit(FONT - 1)"
                    :font-weight="m.held ? 700 : 400" :fill="m.held ? WHITE : MUTED" :stroke="BG" :stroke-width="unit(3)" paint-order="stroke"
                    text-anchor="middle" class="label">{{ m.label }}</text>
            </g>
          </template>
        </g>
        <text v-for="l in labels" :key="l.key" :x="l.x" :y="l.y" :font-size="l.size" :font-weight="l.weight" :fill="l.fill"
              :stroke="BG" :stroke-width="unit(3)" paint-order="stroke" text-anchor="middle" class="label">{{ l.text }}</text>
      </g>
    </svg>
    <div class="zoom" :style="{ right: `${inset.r + 16}px`, bottom: `${inset.b + 16}px` }" role="group" aria-label="지도 확대">
      <button type="button" @click="zoomButton(1.6)">확대</button>
      <button type="button" @click="zoomButton(1 / 1.6)">축소</button>
      <button type="button" @click="go(fitView())">전체</button>
      <span class="hint">{{ CLUSTER_ZOOM_HINT }}</span>
    </div>
  </div>
</template>

<style scoped>
.space { position: absolute; inset: 0; overflow: hidden; background: var(--map-bg); touch-action: none; cursor: grab; user-select: none; }
.space:active { cursor: grabbing; }
svg { display: block; }
.cluster, .member { cursor: pointer; }
.haze, .label, .ghost { pointer-events: none; }
.region { cursor: zoom-in; }
.dot { transition: opacity 150ms; }
.member:hover .dot { opacity: 0.8; }
/* 떠 있는 유리 패널. 어두운 판 위라 반투명 배경에 블러를 둔다(명세서 5.5의 예외) */
.zoom { position: absolute; z-index: 3; display: flex; align-items: center; gap: 0.375rem; padding: 0.375rem; background: var(--map-panel);
  backdrop-filter: blur(14px); -webkit-backdrop-filter: blur(14px); border: 1px solid var(--map-line); color: var(--map-ink); }
.zoom button { min-height: 2.25rem; padding: 0 0.75rem; white-space: nowrap; border: 1px solid rgb(255 255 255 / 0.28); background: rgb(255 255 255 / 0.04);
  color: var(--map-ink); font: inherit; font-size: var(--fs-sm); font-weight: 600; cursor: pointer; transition: background-color 150ms; }
.zoom button:hover { background: rgb(255 255 255 / 0.12); }
.zoom button:focus-visible { outline: 2px solid var(--map-glow); outline-offset: 1px; }
.hint { padding: 0 0.5rem; font-size: var(--fs-sm); color: var(--map-muted); }
@keyframes tw { 0%, 100% { opacity: 0.15; } 50% { opacity: 0.95; } }
.tw { animation: tw 5s ease-in-out infinite; }
@keyframes pulse { 0% { transform: scale(1); opacity: 0.85; } 100% { transform: scale(1.35); opacity: 0; } }
.pulse { transform-box: fill-box; transform-origin: center; animation: pulse 2.4s ease-out infinite; }
@keyframes spin { to { transform: rotate(360deg); } }
.orbit { transform-box: fill-box; transform-origin: center; animation: spin 40s linear infinite; }
@media (prefers-reduced-motion: reduce) { .tw, .pulse, .orbit { animation: none; } }
/* 휴대폰: 단추를 세로로, 누르는 곳 44px */
@media (max-width: 48rem) {
  .zoom { flex-direction: column; }
  .zoom button { min-height: 2.75rem; min-width: 2.75rem; }
  .hint { display: none; }
}
</style>
