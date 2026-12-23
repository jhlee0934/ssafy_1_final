<script setup>
import { LineChart } from 'echarts/charts'
import { GridComponent, MarkLineComponent, MarkPointComponent, TooltipComponent } from 'echarts/components'
import { use } from 'echarts/core'
import { CanvasRenderer } from 'echarts/renderers'
import { computed, onBeforeUnmount, shallowRef, watch } from 'vue'
import VChart from 'vue-echarts'
import { signedPct } from '../../copy.js'
import { drawdownView, zoomView } from '../../performance.js'
import { chartColors } from '../../theme.js'

use([LineChart, GridComponent, TooltipComponent, MarkLineComponent, MarkPointComponent, CanvasRenderer])

// 고점 대비 낙폭 차트(명세서 5.2). 0%가 맨 위이고 두 선 모두 0%까지 옅게 채워 깊이 차이를 견준다
const props = defineProps({
  series: { type: Array, required: true },
  // 조정안을 반영한 날. 내 선 위의 점과 옅은 세로 점선
  marks: { type: Array, default: () => [] },
  benchmarkLabel: { type: String, required: true },
  label: { type: String, required: true },
})

// 기간을 바꾸면 보이는 구간을 확대·축소한다. echarts의 전환은 점을 순서대로 짝지어 다른 날짜끼리 이어 버려서 쓰지 않는다.
// 움직임 줄이기 설정에서도 움직인다(명세서 5.2): 어느 구간을 보는지 알려 주는 움직임이라 사용자가 늘 보이게 요청했다
const ZOOM_MS = 650
const view = shallowRef(drawdownView(props.series, props.marks))
let raf = 0
watch(() => [props.series, props.benchmarkLabel], ([, label], [, oldLabel]) => {
  cancelAnimationFrame(raf)
  // 움직이는 도중에 다시 고르면 지금 장면에서 이어 간다
  const from = view.value
  const to = drawdownView(props.series, props.marks)
  // 비교 지수를 바꾸면 바로 바꾼다. 서로 다른 지수 사이를 이으면 새 이름 아래 어느 지수도 아닌 값이 잠깐 보인다
  if (label !== oldLabel) {
    view.value = to
    return
  }
  let start = null
  const step = (now) => {
    start ??= now
    const x = Math.min(1, (now - start) / ZOOM_MS)
    view.value = zoomView(from, to, x < 0.5 ? 4 * x ** 3 : 1 - (2 - 2 * x) ** 3 / 2)
    if (x < 1) raf = requestAnimationFrame(step)
  }
  raf = requestAnimationFrame(step)
})
onBeforeUnmount(() => cancelAnimationFrame(raf))

const option = computed(() => {
  const c = chartColors()
  const { rows, marks, from, to, min } = view.value
  const marked = new Set(marks)
  const byDate = new Map(rows.map((r) => [r.date, r]))
  const row = (name, v, mine) => `<div class="tt-row"><span>${name}</span><strong${mine ? ' class="mine"' : ''}>${signedPct(v)}</strong></div>`
  return {
    animation: false,
    // 날짜는 UTC 자정으로 읽는다(drawdownView). 보는 사람의 시간대에 따라 하루 밀리지 않게 축도 맞춘다
    useUTC: true,
    grid: { left: 4, right: 12, top: 12, bottom: 4, containLabel: true },
    tooltip: {
      trigger: 'axis', backgroundColor: c.background, borderColor: c.border, borderRadius: 0, padding: [8, 12],
      textStyle: { color: c.muted, fontSize: 13 },
      axisPointer: { lineStyle: { color: c.muted, type: 'dashed' } },
      // 이름과 날짜는 이 앱과 서버가 정한 값이라 그대로 넣는다
      formatter: ([p]) => {
        const s = rows[p.dataIndex]
        return `<div class="tt-date"><span>${s.date}</span>${marked.has(s.date) ? '<span class="tt-tag">조정 반영</span>' : ''}</div>`
          + row('내 포트폴리오', s.mine, true) + row(props.benchmarkLabel, s.bench)
      },
    },
    xAxis: {
      type: 'time', min: from, max: to, splitLine: { show: false },
      // 0%가 위 끝이라 그대로 두면 축선과 날짜가 위로 올라간다
      axisLine: { onZero: false, show: false }, axisTick: { show: false }, axisLabel: { color: c.muted, hideOverlap: true, formatter: '{yyyy}-{MM}-{dd}' },
    },
    yAxis: {
      type: 'value', min, max: 0,
      axisLabel: { color: c.muted, formatter: (v) => (v === 0 ? '0%' : `−${Math.round(-v * 100)}%`) },
      splitLine: { lineStyle: { color: c.track } },
    },
    series: [
      {
        name: props.benchmarkLabel, type: 'line', showSymbol: false, data: rows.map((r) => [r.t, r.bench]),
        lineStyle: { width: 1.6, color: c.compare, type: 'dashed' }, itemStyle: { color: c.compare }, areaStyle: { color: c.compare, opacity: 0.22 },
      },
      {
        name: '내 포트폴리오', type: 'line', showSymbol: false, data: rows.map((r) => [r.t, r.mine]),
        lineStyle: { width: 2.4, color: c.accent }, itemStyle: { color: c.accent }, areaStyle: { color: c.accent, opacity: 0.24 },
        markLine: {
          silent: true, symbol: 'none', label: { show: false }, lineStyle: { color: c.accent, opacity: 0.2, type: 'dotted', width: 1 },
          data: marks.map((d) => ({ xAxis: Date.parse(d) })),
        },
        markPoint: {
          silent: true, symbol: 'circle', symbolSize: 8, label: { show: false }, itemStyle: { color: c.accent, borderColor: c.surface, borderWidth: 1.2 },
          data: marks.map((d) => ({ coord: [Date.parse(d), byDate.get(d)?.mine ?? 0] })),
        },
      },
    ],
  }
})
</script>

<template>
  <VChart class="chart" :option="option" autoresize role="img" :aria-label="label" />
</template>

<style scoped>
.chart { height: 21rem; width: 100%; }
/* 툴팁은 echarts가 차트 안에 만들어 scoped 표시가 붙지 않는다 */
.chart :deep(.tt-date) { display: flex; justify-content: space-between; gap: var(--space-3); min-width: 12rem; margin-bottom: var(--space-1); font-weight: 600; color: var(--text); }
.chart :deep(.tt-tag) { padding: 0 0.35rem; background: var(--accent-soft); color: var(--accent-strong); }
.chart :deep(.tt-row) { display: flex; justify-content: space-between; gap: var(--space-3); }
.chart :deep(.tt-row strong) { font-weight: 600; color: var(--text); }
.chart :deep(.tt-row .mine) { color: var(--accent-strong); }
</style>
