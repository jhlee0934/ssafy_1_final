<script setup>
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { DRAG_HINTS, GRADE_NAMES, HOLDINGS_MAP_NOTE, TREEMAP_DRAG_NOTE, TREEMAP_GROUPING, TREEMAP_HIDDEN, TREEMAP_TEXT, assetLabel, formatPct, gradeOf, groupLabel, resizeHint } from '../../copy.js'
import { assetKey, cellColors, nestedSquarify, resizeBox, scalePatch, scaledWeight, squarify, swapPatch } from '../../portfolio.js'
import { usePortfolioStore } from '../../stores/portfolio.js'
import { cssVar } from '../../theme.js'
import ChangeTable from './ChangeTable.vue'

// 보유 종목 트리맵(2차 개편). 넓이는 비중 또는 위험 기여, 색은 종목 위험 등급(현금은 빈 칸 회색). 군집으로 묶어 볼 수 있다.
// echarts 대신 SVG로 그린다: 칸을 끌어 비중을 바꾸는 편집이 칸 하나하나의 좌표를 다뤄야 해서다.
// 끌어서 편집: 칸 안쪽을 끌어 다른 칸 위에 놓으면 두 자산의 평가액을 맞바꾸고, 트리맵 밖 멀리 놓으면 빼고, 그 밖에는 탄성 있게 제자리로 돌아간다.
// 칸 가장자리(8px 안)를 끌면 넓이 비율만큼 평가액을 늘리거나 줄인다. 키보드·화면 낭독기는 같은 일을 편집 서랍에서 한다
const props = defineProps({ result: { type: Object, required: true } })
const router = useRouter()
const store = usePortfolioStore()
const basis = ref('weight')
const grouped = ref(true)

const svg = ref(null)
const box = ref(null)
const width = ref(640)
let observer = null
onMounted(() => {
  observer = new ResizeObserver(([e]) => { width.value = Math.max(240, Math.round(e.contentRect.width)) })
  observer.observe(box.value)
  window.addEventListener('keydown', onKey)
})
onBeforeUnmount(() => {
  observer?.disconnect()
  window.removeEventListener('keydown', onKey)
  clearTimeout(backTimer)
  clearTimeout(animTimer)
})
// 좁은 화면은 정사각에 가깝게, 넓은 화면은 가로로 긴 판
const height = computed(() => Math.round(Math.min(380, Math.max(260, width.value * 0.54))))

// 놓자마자 새 배치로 옮겨 가게 하는 임시 값(원화 평가액). 비중 기준일 때만 쓰고 새 평가 결과가 오면 버린다.
// 비중은 평가액에 비례하므로 넓이를 평가액으로 나눠도 같은 배치다
const preview = ref(null)
// 재계산이 실패해 결과가 그대로여도 임시 배치를 버린다(칸 넓이와 칸 안 숫자가 어긋나지 않게)
watch(() => store.evaluating, (v) => { if (!v) preview.value = null })
// 임시 배치가 있거나 계산 중이면 다음 편집을 받지 않는다: 칸이 든 평가액(c.a)이 아직 옛 결과라 수량을 틀리게 계산한다.
// 재계산이 실패해 표와 결과가 어긋난 동안(error)도 같다
const busy = computed(() => store.evaluating || preview.value !== null || (store.dirty && !!store.error))
const valueOf = (a) => {
  if (basis.value !== 'weight') return a.risk_share
  const k = assetKey(a)
  return preview.value?.has(k) ? preview.value.get(k) : a.value_krw
}

// 배치가 바뀔 때만 칸이 미끄러져 옮겨 간다. 창 너비가 바뀔 때까지 움직이면 칸이 판을 늦게 따라와 늘 켜 두지 않는다
const animate = ref(false)
let animTimer = 0
function settle() {
  animate.value = true
  clearTimeout(animTimer)
  animTimer = setTimeout(() => { animate.value = false }, 700)
}
watch(() => props.result, () => { preview.value = null; settle() })
watch([basis, grouped], settle)

const byKey = computed(() => new Map(props.result.assets.map((a) => [assetKey(a), a])))
const clusterNames = computed(() => new Map(props.result.clusters.map((c) => [c.cluster_id, groupLabel(c, props.result.clusters)])))
const layout = computed(() => {
  const items = props.result.assets.map((a) => ({ key: assetKey(a), value: valueOf(a), group: a.cluster_id ?? 'etc' }))
  if (!grouped.value || !props.result.clusters.length) return { frames: [], cells: squarify(items, width.value, height.value) }
  const ids = [...new Set(items.map((i) => i.group))]
  return nestedSquarify(ids.map((id) => ({ id, items: items.filter((i) => i.group === id) })), width.value, height.value)
})
// 칸 위 흰 윤기의 가장 짙은 불투명도. 윤기 그라데이션(#tm-sheen) 첫 색과 같은 값
const SHEEN_LIFT = 0.12
// 등급 칸의 배경·글자색: 윤기가 가장 밝은 위쪽(이름 글자 자리)에서도 글자 대비 4.5:1을 넘게 배경을 고른다(cellColors).
// 그래서 1·5등급 칸은 범례 견본보다 살짝 어둡다. 등급 색은 두 모드에서 같아(명세서 5.5) 한 번만 고른다.
// 현금·점수 없음 칸은 모드마다 다른 빈 칸 색이라 보통 글자색
const GRADE_CELL = [1, 2, 3, 4, 5].map((g) => cellColors(cssVar(`--grade-${g}`), SHEEN_LIFT))
const cells = computed(() => layout.value.cells.map((c) => {
  const a = byKey.value.get(c.key)
  const g = a.cash_currency ? null : gradeOf(a.score)
  const look = g ? GRADE_CELL[g - 1] : { bg: 'var(--track)', fg: 'var(--text)' }
  return { ...c, a, g, look, label: assetLabel(a), link: a.market ? `/stocks/${a.market}/${a.symbol}` : null }
}))
const frames = computed(() => {
  const total = layout.value.cells.length ? props.result.assets.reduce((t, a) => t + Math.max(0, valueOf(a)), 0) : 0
  return layout.value.frames.map((f) => {
    const share = props.result.assets.filter((a) => (a.cluster_id ?? 'etc') === f.key).reduce((t, a) => t + Math.max(0, valueOf(a)), 0) / (total || 1)
    const name = clusterNames.value.get(f.key) ?? '기타'
    // 이름과 숫자가 함께 들어가지 않으면 이름만 쓴다(숫자만 있으면 어느 군집인지 모른다)
    const both = f.head ? clipTo(name, f.w - 66) : null
    return { ...f, name, share, showShare: !!both, text: f.head ? both ?? clipTo(name, f.w - 16) : null }
  })
})
// 임시 배치가 아니라 평가 결과로 센다(뺀 칸이 결과가 오기 전에 '0 이하'로 잘못 세어지지 않게)
const hidden = computed(() => props.result.assets.filter((a) => !(a[basis.value] > 0)).length)

const fill = (c) => c.look.bg
const ink = (c) => c.look.fg
const gradeText = (c) => (c.a.cash_currency ? TREEMAP_TEXT.cash : c.g ? GRADE_NAMES[c.g - 1] : TREEMAP_TEXT.noScore)
const valueText = (c) => formatPct(c.a[basis.value])
// 글자는 칸이 넉넉할 때만. 이름은 칸 폭에 맞게 자른다(13px 굵은 글자: 한글 약 13px, 그 밖 약 7.5px)
const fits = (c) => c.w > 70 && c.h > 44
// '38.5%'(약 38px)에 좌우 여백을 더해 46px보다 좁은 칸에는 값도 쓰지 않는다(이웃 칸으로 넘치지 않게)
const small = (c) => !fits(c) && c.w > 46 && c.h > 20
const charW = (ch) => (/[ㄱ-힣]/.test(ch) ? 13 : 7.5)
const clipTo = (text, w) => {
  let [used, out] = [0, '']
  for (const ch of text) {
    used += charW(ch)
    if (used > w) return out.length >= 2 ? `${out.trimEnd()}…` : null
    out += ch
  }
  return out
}
const clip = (c) => clipTo(c.label, c.w - 18)
const aria = (c) => `${c.label}, 비중 ${formatPct(c.a.weight)}, 위험 기여 ${formatPct(c.a.risk_share)}, ${gradeText(c)}`

// 끌기 상태. 4px 넘게 움직여야 끌기로 보고, 그 전에 손을 떼면 누르기(종목 화면 이동)다
const MOVE_PX = 4
// 트리맵 테두리에서 이만큼(화면 px) 넘게 나가 놓으면 뺀다. 옆 칸(군집별 배분)까지의 간격보다 넉넉히 커서
// 트리맵 바로 옆에 잘못 놓아 빠지는 일이 없게 한다. 끄는 중 Esc로 취소할 수 있다
const REMOVE_PX = 96
// 칸 가장자리에서 이만큼(화면 px) 안을 누르면 크기 조절, 그보다 안쪽은 옮기기
const EDGE_PX = 8
const drag = ref(null)
const back = ref(null)
const hover = ref(null)
let backTimer = 0
// 제자리로 돌아가는 시간. CSS 전환(.cell.returning)과 같은 값
const BACK_MS = 420

const scale = () => width.value / svg.value.getBoundingClientRect().width
function point(e) {
  const r = svg.value.getBoundingClientRect()
  const s = scale()
  return { x: (e.clientX - r.left) * s, y: (e.clientY - r.top) * s, out: Math.max(r.left - e.clientX, e.clientX - r.right, r.top - e.clientY, e.clientY - r.bottom) }
}
const hit = (p, except) => cells.value.find((c) => c.key !== except && p.x >= c.x && p.x <= c.x + c.w && p.y >= c.y && p.y <= c.y + c.h)
// 누른 자리가 어느 가장자리에 붙었는지. 작은 칸은 옮기기만 한다(가장자리만 남아 안쪽을 잡을 수 없어서)
function edgesAt(p, c) {
  if (c.w < 40 || c.h < 30) return null
  const m = EDGE_PX * scale()
  const e = { l: p.x - c.x < m, r: c.x + c.w - p.x < m, t: p.y - c.y < m, b: c.y + c.h - p.y < m }
  return e.l || e.r || e.t || e.b ? e : null
}
const CURSORS = { lt: 'nwse-resize', rb: 'nwse-resize', rt: 'nesw-resize', lb: 'nesw-resize', l: 'ew-resize', r: 'ew-resize', t: 'ns-resize', b: 'ns-resize' }
const cursorOf = (e) => CURSORS[`${e.l ? 'l' : e.r ? 'r' : ''}${e.t ? 't' : e.b ? 'b' : ''}`]

function down(e, c) {
  if (e.button !== 0) return
  clearTimeout(backTimer)
  back.value = null
  svg.value.setPointerCapture(e.pointerId)
  const p = point(e)
  const edges = busy.value ? null : edgesAt(p, c)
  // 계산 중에도 누르기(종목 화면 이동)는 받고 편집만 막는다('locked')
  const mode = busy.value ? 'locked' : edges ? 'resize' : 'move'
  drag.value = { key: c.key, mode, edges, x0: p.x, y0: p.y, dx: 0, dy: 0, moved: false, target: null, out: false }
}

function onKey(e) {
  if (e.key !== 'Escape' || !drag.value) return
  const d = drag.value
  drag.value = null
  if (d.moved && d.mode === 'move') springBack(d)
}

function move(e) {
  const d = drag.value
  const p = point(e)
  if (!d) {
    const c = hit(p)
    const edges = c && !busy.value && edgesAt(p, c)
    hover.value = edges ? { key: c.key, edges, cursor: cursorOf(edges) } : null
    return
  }
  d.dx = p.x - d.x0
  d.dy = p.y - d.y0
  if (!d.moved && Math.hypot(d.dx, d.dy) * (1 / scale()) < MOVE_PX) return
  d.moved = true
  if (d.mode === 'move') {
    d.out = p.out > REMOVE_PX
    d.target = d.out ? null : hit(p, d.key)?.key ?? null
  }
}

function up() {
  const d = drag.value
  if (!d) return
  drag.value = null
  const c = cells.value.find((x) => x.key === d.key)
  if (!d.moved) {
    if (c?.link) router.push(c.link)
    return
  }
  // 끄는 사이 새 결과가 와서 그 칸이 사라졌을 수 있다(예: 위험 기여 기준에서 0 이하가 됨)
  if (!c || d.mode === 'locked') return
  if (d.mode === 'resize') {
    const r = resizeBox(c, d.edges, d.dx, d.dy).ratio
    if (Math.abs(r - 1) <= 0.02) return
    commit(new Map([[c.key, c.a.value_krw * r]]))
    return store.setQuantities(scalePatch(c.a, r))
  }
  if (d.out) {
    commit(new Map([[c.key, 0]]))
    return store.remove(d.key)
  }
  if (d.target) {
    const t = byKey.value.get(d.target)
    // 끌던 칸은 놓은 자리에서, 맞바뀐 칸은 제자리에서 서로의 새 자리로 미끄러져 간다
    commit(new Map([[c.key, t.value_krw], [d.target, c.a.value_krw]]))
    return store.setQuantities(swapPatch(c.a, t))
  }
  springBack(d)
}

function commit(values) {
  // 위험 기여 기준에서도 채운다: 배치는 비중 기준일 때만 읽지만(valueOf), 재계산 전 편집 잠금(busy)이 이 값에 걸려 있다
  preview.value = new Map([...(preview.value ?? []), ...values])
  settle()
}

// 놓은 칸을 제자리로: 끄는 동안 칸에 걸린 이동을 0으로 바꾸고, 살짝 지나쳤다 돌아오는 곡선의 CSS 전환에 맡긴다.
// requestAnimationFrame 용수철은 창이 가려지면 멈춰 칸이 엉뚱한 자리에 남고, 다음 끌기가 그 자리에서 거리를 재 잘못 뺄 수 있어 쓰지 않는다.
// 움직임 줄이기 설정이면 전환 없이 바로 돌아간다(스타일)
function springBack(d) {
  back.value = { key: d.key, dx: 0, dy: 0 }
  backTimer = setTimeout(() => { back.value = null }, BACK_MS + 30)
}

const lifted = computed(() => {
  const d = drag.value?.moved && drag.value.mode === 'move' ? drag.value : back.value
  return d ? { key: d.key, dx: d.dx, dy: d.dy, out: !!d.out } : null
})
const resizing = computed(() => {
  const d = drag.value
  if (!d || d.mode !== 'resize') return null
  const c = cells.value.find((x) => x.key === d.key)
  if (!c) return null
  const b = resizeBox(c, d.edges, d.dx, d.dy)
  // 말풍선 폭(222px)에 '38.5% → 29.1%'를 남기고 이름을 자른다
  return { c, ...b, edges: d.edges, text: d.moved ? resizeHint(clipTo(c.label, 90) ?? '', c.a.weight, scaledWeight(c.a, props.result.total_krw, b.ratio)) : null }
})
// 가장자리 강조: 크기를 조절 중이면 그 칸, 아니면 마우스가 올라간 가장자리
const edgeLines = computed(() => {
  const src = resizing.value ?? (hover.value && !drag.value ? { ...cells.value.find((c) => c.key === hover.value.key), edges: hover.value.edges } : null)
  if (!src?.edges) return []
  const { x, y, w, h, edges: e } = src
  return [e.l && [x, y, x, y + h], e.r && [x + w, y, x + w, y + h], e.t && [x, y, x + w, y], e.b && [x, y + h, x + w, y + h]].filter(Boolean)
})
const cursor = computed(() => (drag.value?.mode === 'resize' ? cursorOf(drag.value.edges) : drag.value?.moved && drag.value.mode === 'move' ? 'grabbing'
  : busy.value ? (store.evaluating ? 'progress' : 'not-allowed') : hover.value?.cursor))
const hint = computed(() => {
  const d = drag.value
  if (!d?.moved || d.mode !== 'move') return null
  const text = d.out ? DRAG_HINTS.remove : d.target ? DRAG_HINTS.swap : null
  return text && { text, x: Math.min(width.value - 8, d.x0 + d.dx + 14), y: d.y0 + d.dy + 22, danger: d.out }
})
// 끄는 칸은 맨 위에 그린다(SVG는 나중에 그린 것이 위)
const ordered = computed(() => {
  const k = lifted.value?.key
  return k ? [...cells.value.filter((c) => c.key !== k), ...cells.value.filter((c) => c.key === k)] : cells.value
})
const place = (c) => {
  const l = lifted.value?.key === c.key ? lifted.value : null
  return { transform: `translate(${c.x + (l?.dx ?? 0)}px, ${c.y + (l?.dy ?? 0)}px)` }
}
// 칸 크기는 CSS 속성으로 줘야 배치가 바뀔 때 넓이도 전환된다(SVG 속성 값은 전환되지 않는다).
// 같은 값을 속성으로도 둔다: CSS 폭·높이를 모르는 브라우저는 속성으로 그린다
const dims = (c, inset = 1) => ({ width: Math.max(c.w - 2 * inset, 0), height: Math.max(c.h - 2 * inset, 0) })
const size = (c, inset = 1) => {
  const d = dims(c, inset)
  return { width: `${d.width}px`, height: `${d.height}px` }
}

function open(c) {
  if (c.link) router.push(c.link)
}
</script>

<template>
  <section class="section" aria-labelledby="holdings-map-title">
    <div class="section-head">
      <h2 id="holdings-map-title">보유 종목 <span class="count">{{ result.assets.length }}</span></h2>
      <div class="controls">
        <div v-if="result.clusters.length" class="seg" role="group" :aria-label="TREEMAP_GROUPING.label">
          <button type="button" :aria-pressed="!grouped" @click="grouped = false">{{ TREEMAP_GROUPING.flat }}</button>
          <button type="button" :aria-pressed="grouped" @click="grouped = true">{{ TREEMAP_GROUPING.cluster }}</button>
        </div>
        <div class="seg" role="group" :aria-label="TREEMAP_TEXT.basisLabel">
          <button type="button" :aria-pressed="basis === 'weight'" @click="basis = 'weight'">비중</button>
          <button type="button" :aria-pressed="basis === 'risk_share'" @click="basis = 'risk_share'">위험 기여</button>
        </div>
      </div>
    </div>
    <div ref="box" class="box">
      <svg ref="svg" :viewBox="`0 0 ${width} ${height}`" :width="width" :height="height" role="group" aria-label="보유 종목 트리맵"
        :class="{ dragging: drag?.moved && drag.mode !== 'locked', animate }" :style="{ cursor }" @pointermove="move" @pointerup="up" @pointercancel="drag = null" @pointerleave="hover = null">
        <defs>
          <!-- 칸 위에 얹는 옅은 윤기. 위는 밝게, 아래는 살짝 어둡게(사용자 요청, 명세서 5.5의 예외) -->
          <linearGradient id="tm-sheen" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0" stop-color="white" stop-opacity="0.12" />
            <stop offset="0.4" stop-color="white" stop-opacity="0.03" />
            <stop offset="1" stop-color="black" stop-opacity="0.08" />
          </linearGradient>
        </defs>
        <!-- 군집 묶음 칸과 이름 띠 -->
        <g v-for="f in frames" :key="`f-${f.key}`" class="frame" :style="{ transform: `translate(${f.x}px, ${f.y}px)` }">
          <rect class="frame-box" x="1" y="1" rx="8" v-bind="dims(f)" :style="size(f)" />
          <text v-if="f.text" x="9" y="15" class="frame-name">{{ f.text }}</text>
          <text v-if="f.showShare" :x="f.w - 9" y="15" class="frame-share" text-anchor="end">{{ formatPct(f.share) }}</text>
          <title>{{ f.name }} {{ formatPct(f.share) }}</title>
        </g>
        <!-- 끄는 칸의 원래 자리 -->
        <template v-if="lifted">
          <template v-for="c in cells" :key="`spot-${c.key}`">
            <rect v-if="c.key === lifted.key" class="spot" :x="c.x + 2" :y="c.y + 2" rx="5" :width="Math.max(c.w - 4, 0)" :height="Math.max(c.h - 4, 0)" />
          </template>
        </template>
        <rect v-if="lifted?.out" class="remove-zone" x="-6" y="-6" rx="8" :width="width + 12" :height="height + 12" />
        <g v-for="c in ordered" :key="c.key" class="cell" :class="{ link: c.link, lifted: lifted?.key === c.key, returning: back?.key === c.key, out: lifted?.key === c.key && lifted.out, dim: drag?.moved && drag.mode === 'move' && drag.key !== c.key && drag.target !== c.key }"
          :style="place(c)" :role="c.link ? 'link' : 'img'" :tabindex="c.link ? 0 : undefined" :aria-label="aria(c)"
          @pointerdown="down($event, c)" @keydown.enter="open(c)">
          <title>{{ aria(c) }}</title>
          <rect class="body" x="1" y="1" rx="5" v-bind="dims(c)" :style="{ ...size(c), fill: fill(c), stroke: c.g === 3 ? 'var(--grade-3-ring)' : 'none' }" />
          <rect class="sheen" x="1" y="1" rx="5" v-bind="dims(c)" :style="size(c)" />
          <rect v-if="drag?.target === c.key" class="target" x="2" y="2" rx="5" v-bind="dims(c, 2)" :style="size(c, 2)" />
          <template v-if="fits(c)">
            <text x="10" y="22" class="name" :style="{ fill: ink(c) }">{{ clip(c) }}</text>
            <text x="10" y="40" class="val" :style="{ fill: ink(c) }">{{ valueText(c) }}<template v-if="c.w > 120"> · {{ gradeText(c) }}</template></text>
          </template>
          <text v-else-if="small(c)" x="5" y="15" class="val" :style="{ fill: ink(c) }">{{ valueText(c) }}</text>
          <!-- 크기 조절 손잡이 표시. 누르는 곳은 가장자리 전체라 이 표시는 눌리지 않는다 -->
          <path v-if="c.w >= 40 && c.h >= 30 && !lifted" class="grip" :d="`M${c.w - 12} ${c.h - 5}L${c.w - 5} ${c.h - 12}M${c.w - 8} ${c.h - 5}L${c.w - 5} ${c.h - 8}`" />
        </g>
        <line v-for="(l, i) in edgeLines" :key="`e${i}`" class="edge" :x1="l[0]" :y1="l[1]" :x2="l[2]" :y2="l[3]" />
        <rect v-if="resizing?.text" class="resize" :x="resizing.x + 1" :y="resizing.y + 1" rx="5" :width="resizing.w - 2" :height="resizing.h - 2" />
        <g v-if="resizing?.text" class="tip" :transform="`translate(${Math.max(0, Math.min(resizing.x + 8, width - 230))} ${Math.min(resizing.y + resizing.h + 8, height - 34)})`">
          <rect width="222" height="28" rx="4" /><text x="10" y="19">{{ resizing.text }}</text>
        </g>
        <g v-if="hint" class="tip" :class="{ danger: hint.danger }" :transform="`translate(${Math.min(hint.x, width - 260)} ${hint.y})`">
          <rect width="252" height="28" rx="4" /><text x="10" y="19">{{ hint.text }}</text>
        </g>
      </svg>
    </div>
    <ul class="legend caption" aria-label="색의 뜻">
      <li v-for="(n, i) in GRADE_NAMES" :key="n"><span class="swatch" :class="`grade-${i + 1}`" :style="{ background: `var(--grade-${i + 1})` }"></span>{{ n }}</li>
      <li><span class="swatch" style="background: var(--track)"></span>현금</li>
    </ul>
    <p class="caption">
      <!-- 템플릿 안 맨 앞 공백은 Vue가 지워 앞 문장과 붙으므로 공백을 식 안에 넣는다 -->
      {{ HOLDINGS_MAP_NOTE[basis] }}<template v-if="hidden">{{ ' ' + TREEMAP_HIDDEN[basis](hidden) }}</template>
    </p>
    <!-- 넓이·색의 뜻만 본문에 두고 조작 설명은 접는다(설계 2026-12-20) -->
    <details class="how caption">
      <summary>조작 방법</summary>
      <template v-if="grouped && frames.length">{{ TREEMAP_GROUPING.note + ' ' }}</template>{{ TREEMAP_DRAG_NOTE }}
    </details>
    <ChangeTable />
  </section>
</template>

<style scoped>
.count { color: var(--text-muted); font-weight: 400; }
.controls { display: flex; flex-wrap: wrap; gap: var(--space-2); }
.box { width: 100%; min-width: 0; }
/* 끄는 칸이 트리맵 밖으로 나가도 보이게 넘침을 연다 */
svg { display: block; width: 100%; height: auto; overflow: visible; touch-action: none; user-select: none; }
/* 휴대폰은 세로로 끌면 페이지를 내리고 가로로 끌 때만 칸을 옮긴다(트리맵이 화면 폭을 다 차지해 스크롤이 막히지 않게) */
@media (pointer: coarse) { svg { touch-action: pan-y; } }
.frame-box { fill: var(--background); stroke: var(--border); stroke-width: 1; }
.frame-name { font-size: var(--fs-sm); font-weight: 600; fill: var(--text); }
.frame-share { font-size: var(--fs-sm); fill: var(--text-muted); }
.cell { cursor: grab; }
svg.dragging .cell { cursor: grabbing; }
/* 배치가 바뀌면(맞바꾸기·크기 조절·빼기·기준 바꾸기) 칸이 새 자리로 미끄러진다(사용자 요청, 명세서 5.5의 예외) */
svg.animate .cell:not(.lifted), svg.animate .frame { transition: transform 450ms cubic-bezier(0.2, 0.8, 0.2, 1); }
svg.animate rect { transition: width 450ms cubic-bezier(0.2, 0.8, 0.2, 1), height 450ms cubic-bezier(0.2, 0.8, 0.2, 1); }
@media (prefers-reduced-motion: reduce) { svg.animate .cell, svg.animate .frame, svg.animate rect { transition: none; } }
.body { transition: opacity 150ms; }
.sheen { fill: url(#tm-sheen); stroke: rgb(255 255 255 / 0.35); stroke-width: 1; pointer-events: none; }
.cell.link:hover .body { opacity: 0.88; }
.cell.dim { opacity: 0.55; }
/* 떠 있는 칸만 그림자(명세서 5.5의 떠 있는 요소) */
.cell.lifted { filter: drop-shadow(0 8px 16px rgb(10 13 20 / 0.28)); }
.cell.lifted .body { stroke: var(--ink) !important; stroke-width: 2; }
.cell.returning { transition: transform 420ms cubic-bezier(0.34, 1.56, 0.64, 1); }
@media (prefers-reduced-motion: reduce) { .cell.returning { transition: none; } }
.cell.out { opacity: 0.55; }
.cell.out .body { stroke: var(--danger) !important; }
.cell:focus-visible { outline: none; }
.cell:focus-visible .body { stroke: var(--ink) !important; stroke-width: 3; }
.spot { fill: var(--background); stroke: var(--text); stroke-width: 1; stroke-dasharray: 4 3; }
.remove-zone { fill: none; stroke: var(--danger); stroke-width: 1.5; stroke-dasharray: 6 4; }
.target { fill: var(--accent); fill-opacity: 0.14; stroke: var(--accent); stroke-width: 3; pointer-events: none; }
.grip { fill: none; stroke: var(--ink); stroke-width: 1.5; stroke-linecap: round; opacity: 0; pointer-events: none; transition: opacity 150ms; }
.cell:hover .grip, .cell:focus-visible .grip { opacity: 0.7; }
@media (pointer: coarse) { .grip { opacity: 0.7; } }
.edge { stroke: var(--accent); stroke-width: 3; stroke-linecap: round; pointer-events: none; }
.resize { fill: none; stroke: var(--accent); stroke-width: 2; stroke-dasharray: 5 3; pointer-events: none; }
.tip { pointer-events: none; }
.tip rect { fill: var(--ink); }
.tip.danger rect { fill: var(--danger); }
.tip text { fill: var(--on-ink); font-size: var(--fs-sm); font-weight: 600; }
.name { font-size: var(--fs-sm); font-weight: 600; }
.val { font-size: var(--fs-sm); }
text { pointer-events: none; font-variant-numeric: tabular-nums; }
.legend { display: flex; flex-wrap: wrap; gap: var(--space-1) var(--space-3); margin: 0; padding: 0; list-style: none; }
.how > summary { cursor: pointer; font-weight: 600; }
</style>
