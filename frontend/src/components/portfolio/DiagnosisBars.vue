<script setup>
import { BarChart } from 'echarts/charts'
import { GridComponent, LegendComponent, MarkLineComponent, TooltipComponent } from 'echarts/components'
import { use } from 'echarts/core'
import { CanvasRenderer } from 'echarts/renderers'
import { computed } from 'vue'
import VChart from 'vue-echarts'
import { formatPct } from '../../copy.js'
import { clusterBars } from '../../portfolio.js'
import Term from '../Term.vue'

use([BarChart, GridComponent, LegendComponent, MarkLineComponent, TooltipComponent, CanvasRenderer])

// 명세서 5.3의 6번 집중 진단: 묶음마다 비중과 위험 기여를 나란히 두어, 덩치보다 위험을 더 만드는 묶음이 보이게 한다
const props = defineProps({ result: { type: Object, required: true }, profileName: { type: String, required: true } })

const bars = computed(() => clusterBars(props.result, props.result.profile.cluster_limit))
// 묶음 하나에 막대 두 줄이라 묶음 수에 맞춰 높이를 늘린다
const height = computed(() => `${bars.value.names.length * 56 + 90}px`)
const label = { show: true, position: 'right', formatter: ({ value }) => formatPct(value), fontSize: 11 }

const option = computed(() => ({
  tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' }, valueFormatter: formatPct },
  legend: { top: 0, data: ['비중', '위험 기여'] },
  grid: { left: 8, right: 56, top: 52, bottom: 8, containLabel: true },
  // 음의 상관 자산이 있으면 위험 기여가 100%를 넘을 수 있어 고정하지 않는다
  xAxis: { type: 'value', max: ({ max }) => Math.max(1, max), axisLabel: { formatter: (v) => `${Math.round(v * 100)}%` } },
  yAxis: { type: 'category', inverse: true, data: bars.value.names, axisLabel: { width: 140, overflow: 'truncate' } },
  series: [
    // 늘고 준 것을 색으로 판정하지 않게 붉은색을 쓰지 않는다. 뜻은 범례와 글자로 전한다
    { name: '비중', type: 'bar', data: bars.value.weight, itemStyle: { color: '#94a3b8' }, label },
    {
      name: '위험 기여',
      type: 'bar',
      data: bars.value.risk,
      itemStyle: { color: '#1d4ed8' },
      label,
      markLine: {
        symbol: 'none',
        silent: true,
        lineStyle: { type: 'dashed', color: '#374151' },
        // 세로축을 뒤집어(inverse) 선의 'start'가 위쪽이다. insideEnd*는 선을 따라 세로로 서서 막대와 겹친다
        label: { formatter: `${props.profileName} 묶음 기준 ${formatPct(bars.value.limit)}`, position: 'start', fontSize: 11 },
        data: [{ xAxis: bars.value.limit }],
      },
    },
  ],
}))
</script>

<template>
  <section v-if="result.clusters.length" class="diagnosis" aria-labelledby="diagnosis-title">
    <h2 id="diagnosis-title">집중 진단</h2>
    <p class="muted">묶음마다 <Term k="risk_share">위험 기여</Term>가 비중보다 크면, 덩치보다 위험을 더 만드는 묶음입니다.</p>
    <VChart class="chart" :style="{ height }" :option="option" autoresize aria-hidden="true" />
    <!-- 막대는 canvas라 화면 낭독기가 읽지 못해 같은 수치를 표로 둔다 -->
    <table class="sr-only">
      <caption>묶음별 비중과 위험 기여</caption>
      <thead><tr><th scope="col">묶음</th><th scope="col">비중</th><th scope="col">위험 기여</th></tr></thead>
      <tbody>
        <tr v-for="(n, i) in bars.names" :key="i"><th scope="row">{{ n }}</th><td>{{ formatPct(bars.weight[i]) }}</td><td>{{ formatPct(bars.risk[i]) }}</td></tr>
      </tbody>
    </table>
  </section>
</template>

<style scoped>
.diagnosis { background: var(--surface); border: 1px solid var(--border); border-radius: 10px; padding: 1rem 1.25rem; }
h2 { font-size: 1rem; margin: 0 0 0.25rem; }
.muted { margin: 0 0 0.5rem; font-size: 0.85rem; }
.chart { width: 100%; }
.sr-only { position: absolute; width: 1px; height: 1px; padding: 0; margin: -1px; overflow: hidden; clip: rect(0, 0, 0, 0); white-space: nowrap; border: 0; }
</style>
