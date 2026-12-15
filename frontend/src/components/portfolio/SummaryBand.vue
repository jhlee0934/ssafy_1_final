<script setup>
import { computed } from 'vue'
import {
  HERO_LOSS_LABEL, HERO_LOSS_NOTE, MARKET_NAMES, formatDiff, formatKrw, formatKrwKo, formatPct, manRangeText, methodText, sigmaTargetText,
} from '../../copy.js'
import Num from '../Num.vue'
import Term from '../Term.vue'

// 명세서 5.3의 3번. 주인공 숫자는 월간 예상 최대 손실 하나이고(왼쪽), 오른쪽에 변동성·평가액 범위·분산 지표를 줄로 둔다.
// saved(직전 저장 상태의 평가)와의 차이는 색이 아니라 부호와 숫자로 쓴다
const props = defineProps({
  result: { type: Object, required: true },
  saved: { type: Object, default: null },
  profileName: { type: String, required: true },
})

const none = { sign: '', text: '' }
const diff = (get, kind) => (props.saved ? formatDiff(get(props.result) - get(props.saved), kind) : none)
const lossDiff = computed(() => diff((x) => x.monthly_loss_krw, 'krw'))
const totalDiff = computed(() => diff((x) => x.total_krw, 'krw'))
const lossShare = computed(() => (props.result.total_krw > 0 ? props.result.monthly_loss_krw / props.result.total_krw : 0))

// 막대 끝은 예상 변동성과 목표 중 큰 쪽의 1.25배. 목표선이 늘 막대 안에 보이게 한다
const sigma = computed(() => props.result.sigma_p)
const target = computed(() => props.result.profile.target_sigma)
const scale = computed(() => Math.max(sigma.value, target.value) * 1.25 || 1)
const at = (v) => `${((v / scale.value) * 100).toFixed(1)}%`
const sigmaDiff = computed(() => diff((x) => x.sigma_p, 'pct'))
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
  <section class="summary" aria-labelledby="hero-title">
    <div class="loss">
      <h2 id="hero-title" class="hero-label"><Term k="monthly_loss">{{ HERO_LOSS_LABEL }}</Term></h2>
      <p class="hero"><Num :text="formatKrwKo(result.monthly_loss_krw)" /></p>
      <p class="caption">
        평가액 {{ formatKrwKo(result.total_krw) }}의 {{ formatPct(lossShare) }} · {{ HERO_LOSS_NOTE }}
        <span v-if="lossDiff.text">· 직전 저장보다 {{ lossDiff.sign }}{{ lossDiff.text }}</span>
      </p>
    </div>

    <dl class="metrics">
      <div class="metric">
        <dt><Term k="portfolio_sigma">예상 변동성</Term>(연)</dt>
        <dd class="value"><Num :text="formatPct(sigma)" /><span class="aside">목표 {{ formatPct(target) }} · {{ sigmaTargetText(sigma, target) }}</span></dd>
        <dd class="wide">
          <span class="track" role="img" :aria-label="`1년 예상 변동성 ${formatPct(sigma)}, ${profileName} 목표 ${formatPct(target)}`">
            <span class="fill" :style="{ width: at(sigma) }"></span>
            <span class="target" :style="{ left: at(target) }"></span>
          </span>
          <span class="caption">세로선은 <RouterLink to="/me" class="link">{{ profileName }}</RouterLink> 목표<template v-if="sigmaDiff.text"> · 직전 저장보다 {{ sigmaDiff.sign }}{{ sigmaDiff.text }}</template></span>
        </dd>
      </div>
      <div class="metric">
        <dt><Term k="price_range">한 달 뒤 평가액 범위</Term></dt>
        <dd class="value"><Num :text="manRangeText(range.lo, range.hi)" /></dd>
        <dd class="wide">
          <span class="range" role="img" :aria-label="`지금 평가액 ${formatKrw(result.total_krw)}, 한 달 뒤 90% 범위 ${formatKrw(range.lo)}~${formatKrw(range.hi)}`">
            <span class="band" :style="{ left: range.left, right: `calc(100% - ${range.right})` }"></span>
            <span class="now" :style="{ left: range.now }"></span>
          </span>
          <span class="caption">네모는 지금 평가액 {{ formatKrw(result.total_krw) }}<template v-if="totalDiff.text"> · 직전 저장보다 {{ totalDiff.sign }}{{ totalDiff.text }}</template></span>
        </dd>
      </div>
      <div class="metric">
        <dt><Term k="effective_n">실효 종목 수</Term> · <Term k="diversification">분산 효과</Term></dt>
        <dd class="value"><Num :text="`${result.effective_n.toFixed(1)}개`" /> · <Num :text="formatPct(result.diversification)" /></dd>
        <dd v-if="enDiff.text || divDiff.text" class="wide caption">직전 저장보다 {{ enDiff.sign }}{{ enDiff.text || '0' }}개 · {{ divDiff.sign }}{{ divDiff.text || '0.0%p' }}</dd>
      </div>
      <p class="caption asof">기준일 {{ asOf }}<template v-if="method"> · <span class="method" :title="method">계산 방법</span></template></p>
    </dl>
  </section>
</template>

<style scoped>
.summary { display: grid; grid-template-columns: minmax(0, 7fr) minmax(0, 5fr); gap: var(--space-4) 3.5rem; padding-bottom: 1.75rem; border-bottom: 1px solid var(--ink); }
.loss { display: flex; flex-direction: column; justify-content: flex-end; gap: var(--space-1); min-width: 0; }
.loss .hero { letter-spacing: -0.03em; }
.metrics { margin: 0; display: flex; flex-direction: column; }
.metric { display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: 0.125rem var(--space-3); align-items: baseline; padding: 0.75rem 0; border-bottom: 1px solid var(--border); }
.metric:first-child { padding-top: 0; }
dt { font-size: var(--fs-sm); color: var(--text-muted); }
dd { margin: 0; }
.value { font-weight: 600; text-align: right; white-space: nowrap; }
.aside { margin-left: var(--space-2); font-size: var(--fs-sm); font-weight: 400; color: var(--text-muted); }
.wide { grid-column: 1 / -1; display: flex; flex-direction: column; gap: 0.375rem; margin-top: 0.375rem; }
.track { position: relative; display: block; height: 0.375rem; background: var(--track); }
.fill { position: absolute; inset: 0 auto 0 0; background: var(--ink); }
.target { position: absolute; top: -0.3125rem; bottom: -0.3125rem; width: 2px; margin-left: -1px; background: var(--accent); }
.range { position: relative; display: block; height: 0.625rem; border-bottom: 1px solid var(--border); }
.band { position: absolute; top: 0.125rem; height: 0.375rem; background: var(--accent-soft); }
.now { position: absolute; top: 0.0625rem; width: 0.5rem; height: 0.5rem; margin-left: -0.25rem; background: var(--ink); }
.asof { margin-top: var(--space-2); }
.method { text-decoration: underline dotted; cursor: help; }
@media (max-width: 48rem) {
  .summary { grid-template-columns: minmax(0, 1fr); }
}
</style>
