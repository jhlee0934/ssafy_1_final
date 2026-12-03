<script setup>
import { TreemapChart } from 'echarts/charts'
import { TooltipComponent } from 'echarts/components'
import { use } from 'echarts/core'
import { CanvasRenderer } from 'echarts/renderers'
import { computed, ref } from 'vue'
import VChart from 'vue-echarts'
import { RouterLink, useRouter } from 'vue-router'
import { assetLabel, formatPct } from '../../copy.js'
import { cellColors, ratioColor } from '../../portfolio.js'

use([TreemapChart, TooltipComponent, CanvasRenderer])

const props = defineProps({ result: { type: Object, required: true } })
const router = useRouter()
const view = ref('treemap')
const sort = ref({ key: 'risk_share', dir: 'desc' })

const escape = (s) => s.replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`)
const link = (a) => (a.market ? `/stocks/${a.market}/${a.symbol}` : null)

// 명세서 5.3: 트리맵은 칸 크기가 이미 비중이라 색은 color_ratio(덩치에 비해 위험을 얼마나 더 만드는가)
const option = computed(() => ({
  tooltip: {
    formatter: ({ data }) => `${escape(data.name)}<br>비중 ${formatPct(data.asset.weight)} · 위험 기여 ${formatPct(data.asset.risk_share)}`,
  },
  series: [{
    type: 'treemap',
    roam: false,
    nodeClick: false,
    breadcrumb: { show: false },
    left: 0, right: 0, top: 0, bottom: 0,
    label: {
      show: true,
      fontSize: 12,
      lineHeight: 16,
      formatter: ({ data }) => `{b|${data.name}}\n비중 ${formatPct(data.asset.weight)}\n위험 기여 ${formatPct(data.asset.risk_share)}`,
      rich: { b: { fontWeight: 700, fontSize: 13, lineHeight: 18 } },
    },
    itemStyle: { borderColor: '#ffffff', borderWidth: 2, gapWidth: 2 },
    data: props.result.assets.map((a) => {
      const { bg, fg } = cellColors(ratioColor(a.color_ratio))
      return { name: assetLabel(a), value: a.weight, asset: a, itemStyle: { color: bg }, label: { color: fg } }
    }),
  }],
}))

// 명세서 5.3: 표는 칸 크기가 없으므로 비중 × 위험 기여 하나로 색을 칠한다. 종목 평균을 중립으로 두고 0.5~2배에서 고정한다
const rows = computed(() => {
  const assets = props.result.assets
  const mean = assets.reduce((s, a) => s + a.weight * a.risk_share, 0) / (assets.length || 1)
  const list = assets.map((a) => ({
    asset: a,
    name: assetLabel(a),
    to: link(a),
    ...cellColors(ratioColor(mean > 0 ? (a.weight * a.risk_share) / mean : 1)),
  }))
  const { key, dir } = sort.value
  return list.sort((x, y) => (x.asset[key] - y.asset[key]) * (dir === 'asc' ? 1 : -1))
})

function sortBy(key) {
  sort.value = { key, dir: sort.value.key === key && sort.value.dir === 'desc' ? 'asc' : 'desc' }
}
const ariaSort = (key) => (sort.value.key === key ? (sort.value.dir === 'asc' ? 'ascending' : 'descending') : 'none')

function onClick({ data }) {
  // 현금은 대시보드가 없다
  const to = data?.asset && link(data.asset)
  if (to) router.push(to)
}
</script>

<template>
  <section class="treemap" aria-labelledby="risk-view-title">
    <header class="head">
      <h2 id="risk-view-title">비중과 위험 기여</h2>
      <div class="toggle" role="group" aria-label="보기">
        <button type="button" :aria-pressed="view === 'treemap'" @click="view = 'treemap'">트리맵</button>
        <button type="button" :aria-pressed="view === 'table'" @click="view = 'table'">표</button>
      </div>
    </header>

    <template v-if="view === 'treemap'">
      <VChart class="chart" :option="option" autoresize @click="onClick" />
      <p class="legend">
        칸 크기는 비중입니다. 색은 비중보다 위험을 많이 만들수록 붉고, 적게 만들수록 푸릅니다(위험 기여 ÷ 비중, 0.5배~2배).
      </p>
    </template>
    <template v-else>
      <table class="risk-table">
        <thead>
          <tr>
            <th scope="col">종목</th>
            <th scope="col" class="num" :aria-sort="ariaSort('weight')">
              <button type="button" @click="sortBy('weight')">비중</button>
            </th>
            <th scope="col" class="num" :aria-sort="ariaSort('risk_share')">
              <button type="button" @click="sortBy('risk_share')">위험 기여</button>
            </th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="r in rows" :key="r.to ?? r.name" :style="{ background: r.bg, color: r.fg }">
            <th scope="row"><RouterLink v-if="r.to" :to="r.to">{{ r.name }}</RouterLink><span v-else>{{ r.name }}</span></th>
            <td class="num">{{ formatPct(r.asset.weight) }}</td>
            <td class="num">{{ formatPct(r.asset.risk_share) }}</td>
          </tr>
        </tbody>
      </table>
      <p class="legend">
        색은 비중 × 위험 기여가 종목 평균보다 클수록 붉고(2배 이상 가장 붉음), 작을수록 푸릅니다(절반 이하 가장 푸름). 평균과 같으면 회색입니다.
      </p>
    </template>
  </section>
</template>

<style scoped>
.treemap { background: var(--surface); border: 1px solid var(--border); border-radius: 10px; padding: 1rem 1.25rem; }
.head { display: flex; justify-content: space-between; align-items: center; margin-bottom: 0.75rem; }
h2 { font-size: 1rem; margin: 0; }
.toggle { display: inline-flex; border: 1px solid var(--border); border-radius: 6px; overflow: hidden; }
.toggle button { border: 0; background: transparent; padding: 0.3rem 0.75rem; font: inherit; font-size: 0.85rem; cursor: pointer; color: var(--text-muted); }
.toggle button[aria-pressed='true'] { background: var(--background); color: var(--text); font-weight: 600; }
.toggle button:focus-visible, .risk-table button:focus-visible { outline: 2px solid var(--accent); outline-offset: -2px; }
.chart { height: 360px; width: 100%; }
.risk-table { width: 100%; border-collapse: collapse; font-size: 0.9rem; }
.risk-table th, .risk-table td { padding: 0.45rem 0.6rem; text-align: left; border-top: 2px solid var(--surface); }
.risk-table thead th { border-top: 0; font-weight: 500; color: var(--text-muted); font-size: 0.8rem; }
.risk-table .num { text-align: right; font-variant-numeric: tabular-nums; white-space: nowrap; }
.risk-table thead button { border: 0; background: transparent; font: inherit; color: inherit; cursor: pointer; padding: 0; }
.risk-table thead th[aria-sort='ascending'] button::after { content: ' ▲'; }
.risk-table thead th[aria-sort='descending'] button::after { content: ' ▼'; }
.risk-table tbody th { font-weight: 600; }
.risk-table a { color: inherit; }
.legend { margin: 0.5rem 0 0; font-size: 0.75rem; color: var(--text-muted); }
</style>
