<script setup>
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { CLUSTER_MAP_NOTE, CLUSTER_ZOOM_HINT, GRADE_NAMES, bubbleTitle, memberTitle } from '../../copy.js'
import { heldKeys, memberSpots } from '../../clusters.js'
import { NEUTRAL, cellColors } from '../../portfolio.js'
import { shortName } from '../../stocks.js'

const props = defineProps({
  map: { type: Object, required: true },
  selected: { type: String, default: null },
  // heldByCluster 결과. 로그인하지 않았으면 빈 Map
  held: { type: Map, default: () => new Map() },
})
const emit = defineEmits(['select'])
const router = useRouter()

// 글자 대비를 맞추는 cellColors가 실제 색 값을 받아야 해서 styles.css의 변수 값을 읽는다
const root = getComputedStyle(document.documentElement)
const GRADE_COLORS = [1, 2, 3, 4, 5].map((g) => root.getPropertyValue(`--grade-${g}`).trim())
const TEXT = root.getPropertyValue('--text').trim()
const ACCENT = root.getPropertyValue('--accent').trim()

// 묶음 원이 화면에서 이 반지름(px)을 넘으면 원 대신 소속 종목을 그린다
const DETAIL_PX = 70
// 종목 이름은 묶음이 이만큼 커지고 점도 이만큼 클 때만 적는다(작으면 이름끼리 겹친다)
const NAME_CLUSTER_PX = 130
const NAME_DOT_PX = 5
const FONT = 12

const box = ref(null)
const size = reactive({ w: 0, h: 0 })
const view = reactive({ tx: 0, ty: 0, k: 1 })
const reduceMotion = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches

// '전체'는 가장 큰 묶음(좌표 원점)을 화면 가운데에 둔다(명세서 5.2). 그래서 원점에서 가장 먼 쪽 끝까지 들어오게 배율을 잡는다
const reach = computed(() => ({ x: Math.max(-props.map.minX, props.map.maxX), y: Math.max(-props.map.minY, props.map.maxY) }))
const fitK = computed(() => Math.min(size.w / (2 * reach.value.x), size.h / (2 * reach.value.y)) * 0.95)
const clampK = (k) => Math.min(Math.max(k, fitK.value * 0.8), fitK.value * 40)

const fitView = () => ({ k: fitK.value, tx: size.w / 2, ty: size.h / 2 })
function clusterView(c) {
  const k = clampK((Math.min(size.w, size.h) * 0.42) / c.r)
  return { k, tx: size.w / 2 - k * c.x, ty: size.h / 2 - k * c.y }
}

let frame = 0
function go(target, animate = true) {
  cancelAnimationFrame(frame)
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
}

function zoomAt(px, py, factor) {
  const k = clampK(view.k * factor)
  Object.assign(view, { tx: px - ((px - view.tx) * k) / view.k, ty: py - ((py - view.ty) * k) / view.k, k })
}
const zoomButton = (factor) => go({ ...view, ...scaled(factor) })
function scaled(factor) {
  const k = clampK(view.k * factor)
  const [cx, cy] = [size.w / 2, size.h / 2]
  return { k, tx: cx - ((cx - view.tx) * k) / view.k, ty: cy - ((cy - view.ty) * k) / view.k }
}

const byId = computed(() => new Map(props.map.clusters.map((c) => [c.id, c])))
let ready = false
function focusSelected(animate) {
  const c = byId.value.get(props.selected)
  go(c ? clusterView(c) : fitView(), animate)
}
watch(() => props.selected, () => { if (ready) focusSelected(true) })
// 이미 고른 묶음을 다시 고르면(지도 원·내 종목 칩) 주소가 그대로라 위 감시가 돌지 않는다. 화면이 이것으로 다시 맞춘다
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
      cancelAnimationFrame(frame)
      Object.assign(view, { tx: drag.tx + p.x - drag.x, ty: drag.ty + p.y - drag.y })
    }
  }
}
function onUp(e) {
  pointers.delete(e.pointerId)
  // 두 손가락 중 하나를 떼면 남은 손가락으로 이어서 끈다. 세 손가락에서 하나를 떼면 남은 두 손가락 거리로 집기를 다시 잡는다
  const rest = [...pointers.values()]
  pinch = rest.length === 2 ? Math.hypot(rest[0].x - rest[1].x, rest[0].y - rest[1].y) : null
  drag = rest.length === 1 ? { ...rest[0], tx: view.tx, ty: view.ty } : null
}
// 그냥 휠은 페이지를 내린다. Ctrl(맥은 ⌘)이나 트랙패드 집기(ctrlKey가 켜진 휠)일 때만 지도를 확대한다
function onWheel(e) {
  if (!e.ctrlKey && !e.metaKey) return
  e.preventDefault()
  const p = local(e)
  cancelAnimationFrame(frame)
  zoomAt(p.x, p.y, Math.exp(-e.deltaY * 0.0025))
}
const pickCluster = (c) => { if (!moved) emit('select', c.id) }
const openStock = (m) => { if (!moved) router.push(`/stocks/${m.market}/${m.symbol}`) }

let observer
onMounted(() => {
  observer = new ResizeObserver(([e]) => {
    const widened = e.contentRect.width !== size.w
    Object.assign(size, { w: e.contentRect.width, h: e.contentRect.height })
    // 폭이 바뀌면(화면 회전, 좁은 화면 경계) 보던 묶음이 밖으로 밀리므로 고른 묶음이나 전체에 다시 맞춘다.
    // 높이만 바뀔 때는 사용자가 옮겨 둔 화면을 그대로 둔다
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
  cancelAnimationFrame(frame)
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

// 등급 색은 다섯 가지와 점수 없음뿐이라 글자 대비 계산(cellColors)을 한 번씩만 한다
const LOOKS = [NEUTRAL, ...GRADE_COLORS].map((color, g) => ({ color, ...cellColors(color), gradeName: GRADE_NAMES[g - 1] ?? '점수 없음' }))
const mine = computed(() => heldKeys(props.held))

// 확대한 묶음의 선은 종목 점 자리에만 달려 있어 묶음마다 한 번만 만든다
const segCache = new WeakMap()
function segsOf(c, spots) {
  if (!segCache.has(c)) {
    segCache.set(c, c.links.filter((l) => spots[l.a] && spots[l.b]).map((l) => ({
      x1: spots[l.a].x, y1: spots[l.a].y, x2: spots[l.b].x, y2: spots[l.b].y,
      // 상관 0.3(잇는 하한)에서 옅게, 0.8 이상이면 가장 진하게
      opacity: 0.2 + 0.6 * Math.min(Math.max((l.corr - 0.3) / 0.5, 0), 1),
    })))
  }
  return segCache.get(c)
}

// 화면 밖 묶음은 그리지 않는다. 확대하면 묶음 49개 × 종목 20개를 다 그릴 까닭이 없다
const shown = computed(() => {
  const { tx, ty, k } = view
  return props.map.clusters.filter((c) => (c.x + c.r) * k + tx >= 0 && (c.x - c.r) * k + tx <= size.w
    && (c.y + c.r) * k + ty >= 0 && (c.y - c.r) * k + ty <= size.h).map((c) => {
    const look = LOOKS[c.grade ?? 0]
    const px = c.r * k
    const picked = c.id === props.selected
    const detail = px >= DETAIL_PX
    const keys = mine.value.get(c.id)
    const held = keys?.size ?? 0
    const spots = detail ? memberSpots(c) : []
    return {
      ...c, ...look, detail, held,
      // 색만으로 전하지 않는다(명세서 5.5): 고른 묶음은 강조색 굵은 테두리, 내 종목이 든 묶음은 굵은 테두리
      stroke: picked ? ACCENT : held ? TEXT : detail ? look.color : 'none',
      strokeWidth: picked ? 4 : held ? 3 : 1.5,
      lines: !detail && px >= 30 ? [c.hubName && clip(c.hubName, px * 1.6), clip(look.gradeName, px * 1.6)].filter(Boolean) : [],
      title: detail ? clip(`${c.name} · ${look.gradeName}`, px * 1.5) : null,
      names: detail && px >= NAME_CLUSTER_PX,
      spots: spots.map((m) => ({ ...m, held: keys?.has(`${m.market}:${m.symbol}`) ?? false })),
      segs: detail ? segsOf(c, spots) : [],
    }
  })
})
</script>

<template>
  <section class="card" aria-labelledby="cluster-map-title">
    <div class="head">
      <h2 id="cluster-map-title">묶음 지도</h2>
      <div class="tools" role="group" aria-label="지도 확대">
        <button type="button" aria-label="확대" @click="zoomButton(1.6)">+</button>
        <button type="button" aria-label="축소" @click="zoomButton(1 / 1.6)">−</button>
        <button type="button" @click="go(fitView())">전체</button>
      </div>
    </div>
    <div ref="box" class="box" @pointerdown="onDown" @pointermove="onMove" @pointerup="onUp" @pointercancel="onUp">
      <!-- 키보드·화면 낭독기로는 위의 고르기 상자로 같은 묶음을 고른다 -->
      <svg v-if="size.w" :width="size.w" :height="size.h" aria-hidden="true">
        <g :transform="`translate(${view.tx} ${view.ty}) scale(${view.k})`">
          <g v-for="c in shown" :key="c.id" class="cluster" @click="pickCluster(c)">
            <title>{{ bubbleTitle(c) }}</title>
            <circle :cx="c.x" :cy="c.y" :r="c.r" :fill="c.detail ? c.color : c.bg" :fill-opacity="c.detail ? 0.12 : 1"
                    :stroke="c.stroke" :stroke-width="c.strokeWidth" vector-effect="non-scaling-stroke" />
            <text v-for="(line, i) in c.lines" :key="i" :x="c.x" :y="c.y + unit((i - (c.lines.length - 1) / 2) * 16 + 4)"
                  :font-size="unit(i === 0 && c.lines.length > 1 ? FONT + 1 : FONT)" :font-weight="i === 0 && c.lines.length > 1 ? 700 : 400"
                  :fill="c.fg" text-anchor="middle">{{ line }}</text>
            <template v-if="c.detail">
              <text v-if="c.title" :x="c.x" :y="c.y - c.r + unit(22)" :font-size="unit(FONT + 1)" font-weight="700" :fill="TEXT"
                    stroke="#ffffff" :stroke-width="unit(3)" paint-order="stroke" text-anchor="middle">{{ c.title }}</text>
              <line v-for="(s, i) in c.segs" :key="`l${i}`" :x1="s.x1" :y1="s.y1" :x2="s.x2" :y2="s.y2" :stroke="TEXT"
                    :stroke-opacity="s.opacity" stroke-width="1.2" vector-effect="non-scaling-stroke" />
              <g v-for="m in c.spots" :key="`${m.market}:${m.symbol}`" class="member" @click.stop="openStock(m)">
                <title>{{ memberTitle(m) }}</title>
                <circle :cx="m.x" :cy="m.y" :r="m.r" :fill="c.color" stroke="#ffffff" stroke-width="1"
                        vector-effect="non-scaling-stroke" />
                <circle v-if="m.held" :cx="m.x" :cy="m.y" :r="m.r + unit(3)" fill="none" :stroke="TEXT" stroke-width="2"
                        vector-effect="non-scaling-stroke" />
                <text v-if="c.names && m.r * view.k >= NAME_DOT_PX" :x="m.x" :y="m.y + m.r + unit(FONT + 1)" :font-size="unit(FONT - 1)"
                      :fill="TEXT" stroke="#ffffff" :stroke-width="unit(3)" paint-order="stroke" text-anchor="middle">{{ clip(shortName(m.name, m.market) || m.symbol, 120) }}</text>
              </g>
            </template>
          </g>
        </g>
      </svg>
    </div>
    <p class="hint">{{ CLUSTER_ZOOM_HINT }}</p>
    <ul class="legend">
      <li v-for="(name, i) in GRADE_NAMES" :key="name"><span class="swatch" :style="{ background: GRADE_COLORS[i] }" />{{ name }}</li>
      <li><span class="swatch" :style="{ background: NEUTRAL }" />점수 없음</li>
    </ul>
    <p class="note">{{ CLUSTER_MAP_NOTE }}</p>
  </section>
</template>

<style scoped>
.head { display: flex; align-items: center; justify-content: space-between; gap: var(--space-2); }
.head h2 { margin: 0; }
.tools { display: flex; gap: var(--space-1); }
.tools button { min-width: 2.25rem; min-height: 2.25rem; padding: 0 var(--space-2); border: 1px solid var(--border); border-radius: var(--radius-sm); background: var(--surface); color: var(--text); font: inherit; cursor: pointer; }
@media (hover: hover) { .tools button:hover { background: var(--background); } }
.box { height: 32rem; margin-top: var(--space-2); border: 1px solid var(--border); border-radius: var(--radius-sm); background: var(--background); overflow: hidden; touch-action: none; cursor: grab; user-select: none; }
.box:active { cursor: grabbing; }
svg { display: block; }
.cluster, .member { cursor: pointer; }
.hint { margin: var(--space-1) 0 0; font-size: var(--fs-xs); color: var(--text-muted); }
.legend { display: flex; flex-wrap: wrap; gap: var(--space-1) var(--space-3); margin: var(--space-2) 0 0; padding: 0; list-style: none; font-size: var(--fs-xs); color: var(--text-muted); }
.swatch { display: inline-block; width: 0.75rem; height: 0.75rem; border-radius: 50%; margin-right: var(--space-1); vertical-align: -0.1rem; }
.note { margin: var(--space-1) 0 0; font-size: var(--fs-xs); color: var(--text-muted); }
@media (max-width: 48rem) { .box { height: 24rem; } }
</style>
