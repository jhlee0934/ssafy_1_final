<script setup>
import { pctOrNa } from '../../copy.js'
import Term from '../Term.vue'

// 명세서 3.8: 수익률만 보면 "덜 벌었다"만 남으므로 실현 변동성과 최대 낙폭을 나란히 둔다
defineProps({
  summary: { type: Object, required: true },
  benchmarkLabel: { type: String, required: true },
  caption: { type: String, required: true },
})
const ROWS = [
  { key: 'return', label: '기간 수익률' },
  { key: 'volatility', label: '실현 변동성(연환산)', term: 'volatility' },
  { key: 'max_drawdown', label: '최대 낙폭', term: 'max_drawdown' },
]
</script>

<template>
  <table class="data-table metrics">
    <caption class="sr-only">{{ caption }}</caption>
    <thead>
      <tr><th scope="col"></th><th scope="col" class="num">포트폴리오</th><th scope="col" class="num">{{ benchmarkLabel }}</th></tr>
    </thead>
    <tbody>
      <tr v-for="r in ROWS" :key="r.key">
        <th scope="row"><Term v-if="r.term" :k="r.term">{{ r.label }}</Term><template v-else>{{ r.label }}</template></th>
        <td class="num mine">{{ pctOrNa(summary.portfolio[r.key]) }}</td>
        <td class="num">{{ pctOrNa(summary.benchmark[r.key]) }}</td>
      </tr>
    </tbody>
  </table>
</template>

<style scoped>
.metrics tbody th { font-weight: 400; }
.mine { font-weight: 600; }
</style>
