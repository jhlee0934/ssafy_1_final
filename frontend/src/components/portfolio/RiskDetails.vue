<script setup>
import { computed } from 'vue'
import { MARKET_NAMES, formatDiff, formatKrw, formatPct, manRangeText, methodText } from '../../copy.js'
import Num from '../Num.vue'
import Term from '../Term.vue'

// '자세한 위험 분석' 안의 보조 지표(설계 2026-12-20). 요약 칸(SummaryBand)에서 옮겨 왔고 계산은 그대로다
const props = defineProps({ result: { type: Object, required: true }, saved: { type: Object, default: null } })

const none = { sign: '', text: '' }
const diff = (get, kind) => (props.saved ? formatDiff(get(props.result) - get(props.saved), kind) : none)
const totalDiff = computed(() => diff((x) => x.total_krw, 'krw'))
// 한 달 뒤 평가액 범위: 범위 양끝에 15%씩 여백을 두고 지금 평가액 점을 찍는다
const range = computed(() => {
  const [lo, hi] = props.result.price_range_krw
  const pad = (hi - lo) * 0.15 || 1
  const pos = (v) => `${(((v - (lo - pad)) / (hi - lo + 2 * pad)) * 100).toFixed(1)}%`
  return { lo, hi, left: pos(lo), right: pos(hi), now: pos(props.result.total_krw) }
})
const enDiff = computed(() => diff((x) => x.effective_n, 'num'))
const divDiff = computed(() => diff((x) => x.diversification, 'pct'))
const method = computed(() => methodText(props.result.method))
const asOf = computed(() => Object.entries(props.result.as_of).map(([m, d]) => `${MARKET_NAMES[m]} ${d}`).join(' · '))
</script>

<template>
  <dl class="metrics">
    <div class="metric">
      <dt><Term k="price_range">한 달 뒤 평가액 범위</Term></dt>
      <dd class="value"><Num :text="manRangeText(range.lo, range.hi)" /></dd>
      <dd class="wide">
        <span class="range" role="img" :aria-label="`지금 평가액 ${formatKrw(result.total_krw)}, 한 달 뒤 90% 범위 ${formatKrw(range.lo)}~${formatKrw(range.hi)}`">
          <span class="band" :style="{ left: range.left, right: `calc(100% - ${range.right})` }"></span>
          <span class="now" :style="{ left: range.now }"></span>
        </span>
        <span class="caption">파란 점은 지금 평가액 {{ formatKrw(result.total_krw) }}<template v-if="totalDiff.text"> · 직전 저장보다 {{ totalDiff.sign }}{{ totalDiff.text }}</template></span>
      </dd>
    </div>
    <div class="metric">
      <dt><Term k="effective_n">실효 종목 수</Term> · <Term k="diversification">분산 효과</Term></dt>
      <dd class="value"><Num :text="`${result.effective_n.toFixed(1)}개`" /> · <Num :text="formatPct(result.diversification)" /></dd>
      <dd v-if="enDiff.text || divDiff.text" class="wide caption">직전 저장보다 {{ enDiff.sign }}{{ enDiff.text || '0' }}개 · {{ divDiff.sign }}{{ divDiff.text || '0.0%p' }}</dd>
    </div>
    <p class="caption asof">기준일 {{ asOf }}<template v-if="method"> · <span class="method" :title="method">계산 방법</span></template></p>
  </dl>
</template>

<style scoped>
.metrics { margin: 0; display: flex; flex-direction: column; }
.metric { display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: 0.125rem var(--space-3); align-items: baseline; padding: 0.75rem 0; border-bottom: 1px solid var(--border); }
dt { font-size: var(--fs-sm); color: var(--text-muted); }
dd { margin: 0; }
.value { font-weight: 600; text-align: right; white-space: nowrap; }
.wide { grid-column: 1 / -1; display: flex; flex-direction: column; gap: 0.375rem; margin-top: 0.375rem; }
/* 성과 보기의 PriceRange와 같은 모양(레일 위 띠, 파란 점) */
.range { position: relative; display: block; height: 1.5rem; }
.range::before { content: ''; position: absolute; left: 0; right: 0; top: 0.5rem; height: 0.5rem; background: var(--track); border-radius: var(--radius-pill); }
.band { position: absolute; top: 0.5rem; height: 0.5rem; background: var(--accent); opacity: 0.35; border-radius: var(--radius-pill); }
.now { position: absolute; top: 0.25rem; width: 0.875rem; height: 0.875rem; margin-left: -0.4375rem; border-radius: 50%; background: var(--accent); border: 2px solid var(--surface); }
.band, .now { transition: left var(--t-move) var(--ease-out), right var(--t-move) var(--ease-out); }
.asof { margin-top: var(--space-2); }
.method { text-decoration: underline dotted; cursor: help; }
</style>
