<script setup>
import { LineChart } from 'echarts/charts'
import { GridComponent, LegendComponent, TooltipComponent } from 'echarts/components'
import { use } from 'echarts/core'
import { CanvasRenderer } from 'echarts/renderers'
import { computed } from 'vue'
import VChart from 'vue-echarts'
import { GROUP_NAME, formatPct } from '../../copy.js'
import { chartColors } from '../../theme.js'

use([LineChart, GridComponent, LegendComponent, TooltipComponent, CanvasRenderer])

const props = defineProps({ series: { type: Array, required: true } })
// 자산군은 위험 순서대로 진한 파랑 → 옅은 파랑(명세서 5.5)
const option = computed(() => {
  const c = chartColors()
  const COLORS = { stock: c.stock, bond: c.bond, cash: c.cash }
  return {
    grid: { left: 8, right: 16, top: 32, bottom: 8, containLabel: true },
    legend: { top: 0, left: 0, textStyle: { color: c.muted } },
    tooltip: { trigger: 'axis', valueFormatter: (v) => (v === null || v === undefined ? '-' : formatPct(v)) },
    xAxis: { type: 'category', data: props.series.map((p) => p.date), boundaryGap: false, axisLabel: { color: c.muted } },
    yAxis: { type: 'value', min: 0, max: 1, axisLabel: { color: c.muted, formatter: (v) => `${Math.round(v * 100)}%` }, splitLine: { show: false } },
    series: ['stock', 'bond', 'cash'].map((g) => ({
      name: GROUP_NAME[g], type: 'line', stack: 'mix', showSymbol: false, areaStyle: { opacity: 1 },
      data: props.series.map((p) => p[g]), lineStyle: { width: 0 }, itemStyle: { color: COLORS[g] },
    })),
  }
})
</script>

<template>
  <VChart class="chart" :option="option" autoresize role="img" aria-label="날짜별 자산군 비율(주식·채권·현금) 누적 차트" />
</template>

<style scoped>
.chart { height: 220px; width: 100%; }
</style>
