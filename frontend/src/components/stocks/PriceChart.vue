<script setup>
import { CustomChart, LineChart } from 'echarts/charts'
import { GridComponent, LegendComponent, TooltipComponent } from 'echarts/components'
import { use } from 'echarts/core'
import { CanvasRenderer } from 'echarts/renderers'
import { computed } from 'vue'
import VChart from 'vue-echarts'
import { formatPrice } from '../../copy.js'
import { chartColors } from '../../theme.js'

use([CustomChart, LineChart, GridComponent, LegendComponent, TooltipComponent, CanvasRenderer])

const props = defineProps({
  prices: { type: Array, required: true },
  currency: { type: String, required: true },
  // 예측 가격 범위 [lo, hi](한 달 뒤, 90%). 없으면 부채꼴을 그리지 않는다
  range: { type: Array, default: null },
})

// 한 달 뒤를 21거래일로 보고 평일 날짜를 이어 붙인다(휴장일은 무시한다. 부채꼴 끝의 위치만 정하는 눈금이다)
function nextWeekdays(from, n) {
  const out = []
  const d = new Date(`${from}T00:00:00Z`)
  while (out.length < n) {
    d.setUTCDate(d.getUTCDate() + 1)
    if (d.getUTCDay() % 6 !== 0) out.push(d.toISOString().slice(0, 10))
  }
  return out
}

const option = computed(() => {
  const c = chartColors()
  const dates = props.prices.map((p) => p.date)
  const last = props.prices.at(-1)
  const ahead = props.range && last?.close != null ? nextWeekdays(last.date, 21) : []
  const pad = (arr) => [...arr, ...ahead.map(() => null)]
  // 부채꼴: 마지막 종가 한 점에서 한 달 뒤 [lo, hi]로 벌어지는 삼각형. 세 점을 데이터로 주어 세로축 범위에도 들게 한다
  const endIdx = dates.length + ahead.length - 1
  const fan = ahead.length ? [[dates.length - 1, last.close], [endIdx, props.range[0]], [endIdx, props.range[1]]] : []
  const fmt = (v) => (v === null || v === undefined ? '-' : formatPrice(v, props.currency))
  return {
    // 마지막 날짜 이름은 축 끝에 가운데를 맞춰 절반이 밖으로 나간다(containLabel은 이 폭을 다 세지 않는다)
    grid: { left: 8, right: 36, top: 32, bottom: 8, containLabel: true },
    legend: { top: 0, left: 0, data: ['종가', '200일선', ...(ahead.length ? ['한 달 뒤 90% 범위'] : [])], textStyle: { color: c.muted } },
    tooltip: {
      trigger: 'axis',
      backgroundColor: c.background, borderColor: c.border, borderWidth: 1, textStyle: { color: c.text },
      formatter: (items) => {
        const rows = items.filter((x) => x.seriesType === 'line' && x.value != null)
        return rows.length ? `${items[0].axisValue}<br>${rows.map((x) => `${x.seriesName} ${fmt(x.value)}`).join('<br>')}` : ''
      },
    },
    xAxis: { type: 'category', data: [...dates, ...ahead], boundaryGap: false, axisLabel: { color: c.muted }, axisLine: { lineStyle: { color: c.border } } },
    yAxis: { type: 'value', scale: true, axisLabel: { color: c.muted }, splitLine: { lineStyle: { color: c.track } } },
    series: [
      ...(fan.length ? [{
        name: '한 달 뒤 90% 범위', type: 'custom', data: fan, silent: true, itemStyle: { color: c.accentSoft }, encode: { x: 0, y: 1 }, z: 1,
        renderItem: (params, api) => (params.dataIndex === 0
          ? { type: 'polygon', shape: { points: fan.map(([x, y]) => api.coord([x, y])) }, style: { fill: c.accentSoft } }
          : null),
      }] : []),
      // 이 종목(주인공)은 파랑, 비교 기준인 200일선은 회색 점선(명세서 5.5)
      { name: '종가', type: 'line', showSymbol: false, data: pad(props.prices.map((p) => p.close)), lineStyle: { width: 2, color: c.accent }, itemStyle: { color: c.accent } },
      // 상장 초기처럼 200일이 안 차 ma200이 null인 구간은 선을 끊는다
      { name: '200일선', type: 'line', showSymbol: false, data: pad(props.prices.map((p) => p.ma200)), lineStyle: { width: 1.5, color: c.compare, type: 'dashed' }, itemStyle: { color: c.compare } },
    ],
  }
})
</script>

<template>
  <VChart class="chart" :option="option" autoresize role="img" aria-label="최근 1년 종가와 200일선, 한 달 뒤 90% 가격 범위 차트" />
</template>

<style scoped>
.chart { height: 300px; width: 100%; }
</style>
