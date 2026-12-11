<script setup>
import { NOT_AVAILABLE, pctOrNa } from '../../copy.js'
import Term from '../Term.vue'

const props = defineProps({
  data: { type: Object, required: true },
  benchmarkLabel: { type: String, required: true },
})
const num = (v) => (v === null || v === undefined ? NOT_AVAILABLE : v.toFixed(2))
</script>

<template>
  <!-- 비율·베타·상관은 포트폴리오를 벤치마크에 견준 값 하나라서 나란히 놓는 표와 나눈다 -->
  <dl class="relation">
    <div><dt><Term k="portfolio_sigma">예상 변동성</Term> 비율</dt><dd>{{ data.sigma_ratio == null ? NOT_AVAILABLE : `${num(data.sigma_ratio)}배` }}</dd></div>
    <div><dt><Term k="beta">베타</Term></dt><dd>{{ num(data.beta) }}</dd></div>
    <div><dt>상관계수</dt><dd>{{ num(data.correlation) }}</dd></div>
  </dl>
  <table class="data-table compare">
    <caption class="sr-only">지금 보유 구성과 {{ benchmarkLabel }} 나란히 비교</caption>
    <thead>
      <tr><th scope="col"></th><th scope="col" class="num">포트폴리오</th><th scope="col" class="num">{{ benchmarkLabel }}</th></tr>
    </thead>
    <tbody>
      <tr>
        <th scope="row"><Term k="max_drawdown">최대 낙폭</Term>(최근 252거래일, 지금 비중)</th>
        <td class="num mine">{{ pctOrNa(data.max_drawdown.portfolio) }}</td><td class="num">{{ pctOrNa(data.max_drawdown.benchmark) }}</td>
      </tr>
      <tr>
        <th scope="row">주식 비중</th>
        <td class="num mine">{{ pctOrNa(data.equity_weight.portfolio) }}</td><td class="num">{{ pctOrNa(data.equity_weight.benchmark) }}</td>
      </tr>
    </tbody>
  </table>
  <p class="caption">공통 구간 {{ data.common_start ?? '-' }}부터 · 기준일 국내 {{ data.as_of?.kr ?? '-' }}, 미국 {{ data.as_of?.us ?? '-' }}</p>
</template>

<style scoped>
.relation { display: grid; grid-template-columns: repeat(auto-fit, minmax(9rem, 1fr)); gap: var(--space-2) var(--space-3); margin: 0 0 var(--space-3); }
.relation dt { font-size: var(--fs-sm); color: var(--text-muted); }
.relation dd { margin: 0.125rem 0 0; font-weight: 600; font-variant-numeric: tabular-nums; }
.compare tbody th { font-weight: 400; font-size: var(--fs-sm); }
.mine { font-weight: 600; }
</style>
