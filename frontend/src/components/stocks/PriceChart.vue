<script setup>
import { LineChart } from 'echarts/charts'
import { GridComponent, LegendComponent, TooltipComponent } from 'echarts/components'
import { use } from 'echarts/core'
import { CanvasRenderer } from 'echarts/renderers'
import { computed } from 'vue'
import VChart from 'vue-echarts'
import { formatPrice } from '../../copy.js'

use([LineChart, GridComponent, LegendComponent, TooltipComponent, CanvasRenderer])

const props = defineProps({
  prices: { type: Array, required: true },
  currency: { type: String, required: true },
})

const option = computed(() => ({
  grid: { left: 8, right: 8, top: 32, bottom: 8, containLabel: true },
  legend: { top: 0, left: 0, data: ['종가', '200일선'] },
  tooltip: {
    trigger: 'axis',
    valueFormatter: (v) => (v === null || v === undefined ? '-' : formatPrice(v, props.currency)),
  },
  xAxis: { type: 'category', data: props.prices.map((p) => p.date), boundaryGap: false, axisLabel: { color: '#656d76' } },
  yAxis: { type: 'value', scale: true, axisLabel: { color: '#656d76' }, splitLine: { lineStyle: { color: '#eef1f4' } } },
  series: [
    { name: '종가', type: 'line', showSymbol: false, data: props.prices.map((p) => p.close), lineStyle: { width: 1.5, color: '#1f2328' }, itemStyle: { color: '#1f2328' } },
    // 상장 초기처럼 200일이 안 차 ma200이 null인 구간은 선을 끊는다
    { name: '200일선', type: 'line', showSymbol: false, data: props.prices.map((p) => p.ma200), lineStyle: { width: 1.5, color: '#2f5fb3', type: 'dashed' }, itemStyle: { color: '#2f5fb3' } },
  ],
}))
</script>

<template>
  <VChart class="chart" :option="option" autoresize role="img" aria-label="최근 1년 종가와 200일선 차트" />
</template>

<style scoped>
.chart { height: 280px; width: 100%; }
</style>
