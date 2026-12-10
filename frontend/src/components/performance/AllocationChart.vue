<script setup>
import { LineChart } from 'echarts/charts'
import { GridComponent, LegendComponent, TooltipComponent } from 'echarts/components'
import { use } from 'echarts/core'
import { CanvasRenderer } from 'echarts/renderers'
import { computed } from 'vue'
import VChart from 'vue-echarts'
import { GROUP_NAME, formatPct } from '../../copy.js'

use([LineChart, GridComponent, LegendComponent, TooltipComponent, CanvasRenderer])

const props = defineProps({ series: { type: Array, required: true } })
const COLORS = { stock: '#2f5fb3', bond: '#8a6d1f', cash: '#9aa3ad' }

const option = computed(() => ({
  grid: { left: 8, right: 16, top: 32, bottom: 8, containLabel: true },
  legend: { top: 0, left: 0 },
  tooltip: { trigger: 'axis', valueFormatter: (v) => (v === null || v === undefined ? '-' : formatPct(v)) },
  xAxis: { type: 'category', data: props.series.map((p) => p.date), boundaryGap: false, axisLabel: { color: '#656d76' } },
  yAxis: { type: 'value', min: 0, max: 1, axisLabel: { color: '#656d76', formatter: (v) => `${Math.round(v * 100)}%` }, splitLine: { lineStyle: { color: '#eef1f4' } } },
  series: ['stock', 'bond', 'cash'].map((g) => ({
    name: GROUP_NAME[g], type: 'line', stack: 'mix', showSymbol: false, areaStyle: { opacity: 0.5 },
    data: props.series.map((p) => p[g]), lineStyle: { width: 0 }, itemStyle: { color: COLORS[g] },
  })),
}))
</script>

<template>
  <VChart class="chart" :option="option" autoresize role="img" aria-label="날짜별 자산군 비율(주식·채권·현금) 누적 차트" />
</template>

<style scoped>
.chart { height: 220px; width: 100%; }
</style>
