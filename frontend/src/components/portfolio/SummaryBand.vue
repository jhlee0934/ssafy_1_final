<script setup>
import { computed } from 'vue'
import { formatDiff, formatKrw, formatPct, monthlyLossText } from '../../copy.js'
import Term from '../Term.vue'

// 명세서 5.3의 요약 띠. saved(직전 저장 상태의 평가)와의 차이를 화살표와 숫자로 함께 쓴다
const props = defineProps({ result: { type: Object, required: true }, saved: { type: Object, default: null } })

const items = computed(() => {
  const r = props.result
  const s = props.saved
  const diff = (get, kind) => (s ? formatDiff(get(r) - get(s), kind) : { arrow: '', text: '' })
  return [
    { k: null, label: '평가액', value: formatKrw(r.total_krw), diff: diff((x) => x.total_krw, 'krw') },
    { k: 'volatility', label: '포트폴리오 위험도', value: formatPct(r.sigma_p), diff: diff((x) => x.sigma_p, 'pct') },
    { k: 'monthly_loss', label: '예상 월 손실', value: monthlyLossText(r.monthly_loss_krw), diff: diff((x) => x.monthly_loss_krw, 'krw') },
    { k: 'price_range', label: '가격 범위', value: `${formatKrw(r.price_range_krw[0])} ~ ${formatKrw(r.price_range_krw[1])}`, diff: { arrow: '', text: '' } },
    { k: 'effective_n', label: '실효 종목 수', value: r.effective_n.toFixed(1), diff: diff((x) => x.effective_n, 'num') },
    { k: 'diversification', label: '분산 효과', value: formatPct(r.diversification), diff: diff((x) => x.diversification, 'pct') },
  ]
})
const MARKET = { kr: '국내', us: '미국' }
const asOf = computed(() => Object.entries(props.result.as_of).map(([m, d]) => `${MARKET[m]} ${d}`).join(' · '))
</script>

<template>
  <section class="band" aria-label="요약">
    <dl class="items">
      <div v-for="i in items" :key="i.label" class="item">
        <dt><Term v-if="i.k" :k="i.k">{{ i.label }}</Term><template v-else>{{ i.label }}</template></dt>
        <dd class="value">{{ i.value }}</dd>
        <!-- 위험·손실이 늘어난 쪽을 색으로 판정하지 않는다. 방향은 화살표와 숫자로만 쓴다 -->
        <dd v-if="i.diff.text" class="diff" :aria-label="`직전 저장보다 ${i.diff.arrow === '▲' ? '늘어남' : '줄어듦'} ${i.diff.text}`">
          {{ i.diff.arrow }} {{ i.diff.text }}
        </dd>
      </div>
    </dl>
    <p class="meta">기준일 {{ asOf }} · <span :title="result.method">계산 방법</span></p>
  </section>
</template>

<style scoped>
.band { background: var(--surface); border: 1px solid var(--border); border-radius: 10px; padding: 1rem 1.25rem; }
.items { display: grid; grid-template-columns: repeat(auto-fit, minmax(11rem, 1fr)); gap: 1rem 1.5rem; margin: 0; }
.item { display: flex; flex-direction: column; gap: 0.2rem; }
dt { font-size: 0.8rem; color: var(--text-muted); }
dd { margin: 0; }
.value { font-size: 1.1rem; font-weight: 700; text-wrap: balance; }
.diff { font-size: 0.8rem; color: var(--text-muted); }
.meta { margin: 0.75rem 0 0; font-size: 0.75rem; color: var(--text-muted); }
.meta span { text-decoration: underline dotted; cursor: help; }
</style>
