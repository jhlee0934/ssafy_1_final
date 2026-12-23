<script setup>
import { LineChart } from 'echarts/charts'
import { AxisPointerComponent, GridComponent, LegendComponent, MarkAreaComponent, MarkLineComponent, TooltipComponent } from 'echarts/components'
import { use } from 'echarts/core'
import { CanvasRenderer } from 'echarts/renderers'
import { computed } from 'vue'
import VChart from 'vue-echarts'
import { formatKrw } from '../../copy.js'
import { alignSentiment, drawdownAreas } from '../../performance.js'
import { chartColors } from '../../theme.js'

use([LineChart, GridComponent, LegendComponent, TooltipComponent, MarkAreaComponent, MarkLineComponent, AxisPointerComponent, CanvasRenderer])

const props = defineProps({
  series: { type: Array, required: true },
  drawdowns: { type: Array, default: () => [] },
  benchmarkLabel: { type: String, required: true },
  // 명세서 3.8: 오른쪽 끝에 20거래일 가격 범위(평가액 기준). 없으면 그리지 않는다
  priceRange: { type: Array, default: null },
  // 시뮬레이션: 같은 시간축 아래 칸에 심리 지수, 조정안을 반영한 점검일 세로 표시
  sentiment: { type: Array, default: null },
  marks: { type: Array, default: () => [] },
  label: { type: String, required: true },
})

const dates = computed(() => props.series.map((p) => p.date))
// 툴팁 값 표시는 선마다 정한다(평가액은 원, 심리 지수는 0~100 숫자)
const unit = (e, r) => 10 ** (Math.floor(Math.log10(Math.max(e.max, r[1]) - Math.min(e.min, r[0]) || 1)) - 1)
const won = { valueFormatter: (v) => (v === null || v === undefined ? '-' : formatKrw(v)) }
const score = { valueFormatter: (v) => (v === null || v === undefined ? '-' : String(Math.round(v))) }

const option = computed(() => {
  const c = chartColors()
  const MUTED = c.muted
  const withSentiment = !!props.sentiment?.length
  const last = dates.value.at(-1)
  const value = {
    name: '평가액', type: 'line', showSymbol: false, tooltip: won, data: props.series.map((p) => p.value_krw),
    // 내 평가액(주인공)은 파랑, 벤치마크(비교 기준)는 회색 점선(명세서 5.5)
    lineStyle: { width: 2, color: c.accent }, itemStyle: { color: c.accent },
    // 하락 구간 음영은 색으로 좋고 나쁨을 말하지 않도록 옅은 회색으로 둔다
    markArea: { silent: true, itemStyle: { color: c.track, opacity: 0.8 }, data: drawdownAreas(props.drawdowns) },
    markLine: {
      silent: true, symbol: 'none',
      data: [
        ...props.marks.map((d) => ({ xAxis: d, lineStyle: { color: c.compare, type: 'dotted' }, label: { show: false } })),
        ...(props.priceRange && last ? [[
          { coord: [last, props.priceRange[0]], lineStyle: { color: c.accent, width: 3 }, label: { formatter: '한 달 뒤\n평가액 범위', position: 'end', color: c.accent } },
          { coord: [last, props.priceRange[1]] },
        ]] : []),
      ],
    },
  }
  const bench = {
    name: props.benchmarkLabel, type: 'line', showSymbol: false, tooltip: won, data: props.series.map((p) => p.benchmark_krw),
    lineStyle: { width: 1.5, color: c.compare, type: 'dashed' }, itemStyle: { color: c.compare },
  }
  const axis = { type: 'category', data: dates.value, boundaryGap: false, axisLabel: { color: MUTED } }
  // echarts는 markLine이 축 범위 밖이면 선을 통째로 그리지 않는다. 가격 범위가 보이게 축에 포함한다
  const range = props.priceRange
  const money = {
    type: 'value', scale: true,
    // 함수로 주면 축 끝이 그 값 그대로(예: 2,073만)라 데이터 폭의 자릿수 단위로 내리고 올린다
    ...(range && {
      min: (e) => { const u = unit(e, range); return Math.floor(Math.min(e.min, range[0]) / u) * u },
      max: (e) => { const u = unit(e, range); return Math.ceil(Math.max(e.max, range[1]) / u) * u },
    }),
    axisLabel: { color: MUTED, formatter: (v) => `${Math.round(v / 10000).toLocaleString('ko-KR')}만` }, splitLine: { lineStyle: { color: c.track } } }
  const base = {
    legend: { top: 0, left: 0, textStyle: { color: MUTED } },
    tooltip: { trigger: 'axis', backgroundColor: c.background, borderColor: c.border, borderWidth: 1, textStyle: { color: c.text } },
  }
  if (!withSentiment) {
    return { ...base, grid: { left: 8, right: 48, top: 32, bottom: 8, containLabel: true }, xAxis: axis, yAxis: money, series: [value, bench] }
  }
  // 심리 지수는 날짜가 평가액과 어긋날 수 있어 평가액 날짜에 맞춰 놓고, 빈 날은 앞뒤를 잇는다
  const pick = (k) => alignSentiment(dates.value, props.sentiment, k)
  return {
    ...base,
    axisPointer: { link: [{ xAxisIndex: 'all' }] },
    grid: [
      { left: 8, right: 48, top: 32, height: '58%', containLabel: true },
      { left: 8, right: 48, top: '74%', bottom: 8, containLabel: true },
    ],
    xAxis: [axis, { ...axis, gridIndex: 1, axisLabel: { show: false } }],
    yAxis: [money, { type: 'value', gridIndex: 1, min: 0, max: 100, interval: 50, name: '심리 지수', nameTextStyle: { color: MUTED, align: 'left' }, axisLabel: { color: MUTED }, splitLine: { lineStyle: { color: c.track } } }],
    series: [
      value, bench,
      // 심리 지수는 등급·자산군과 다른 뜻이라 새 색 없이 글자색 실선(국내)과 회색 점선(미국)으로 가른다
      { name: '심리 지수(국내)', type: 'line', xAxisIndex: 1, yAxisIndex: 1, showSymbol: false, connectNulls: true, tooltip: score, data: pick('kr'), lineStyle: { width: 1, color: c.text }, itemStyle: { color: c.text } },
      { name: '심리 지수(미국)', type: 'line', xAxisIndex: 1, yAxisIndex: 1, showSymbol: false, connectNulls: true, tooltip: score, data: pick('us'), lineStyle: { width: 1, color: c.compare, type: 'dashed' }, itemStyle: { color: c.compare } },
    ],
  }
})
</script>

<template>
  <VChart :class="['chart', { tall: sentiment?.length }]" :option="option" autoresize role="img" :aria-label="label" />
</template>

<style scoped>
.chart { height: 300px; width: 100%; }
.chart.tall { height: 420px; }
</style>
