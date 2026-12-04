<script setup>
import { computed } from 'vue'
import {
  MARKET_NAMES, assetLabel, formatKrw, formatPct, formatQuantity, monthlyLossText, proposalNote, proposalStepText, remainingText,
} from '../../copy.js'
import { assetKey } from '../../portfolio.js'
import { usePortfolioStore } from '../../stores/portfolio.js'
import Term from '../Term.vue'

// 명세서 5.3의 7번 조정안. 버튼은 경고가 있을 때만 켜고(분할표 약속 3), '편집 표에 반영'은 수량만 옮긴다
const props = defineProps({ result: { type: Object, required: true }, profileName: { type: String, required: true } })
const store = usePortfolioStore()

const p = computed(() => store.proposal)
const hasWarnings = computed(() => props.result.warnings.length > 0)
const note = computed(() => (p.value ? proposalNote(p.value) : null))
const remaining = computed(() => (p.value ? p.value.remaining.map((w) => remainingText(w, p.value, props.result, props.profileName)) : []))
const compare = computed(() => {
  if (!p.value) return []
  const { before: b, after: a } = p.value
  return [
    { k: 'volatility', label: '포트폴리오 위험도', before: formatPct(b.sigma_p), after: formatPct(a.sigma_p) },
    { k: 'monthly_loss', label: '예상 월 손실', before: monthlyLossText(b.monthly_loss_krw), after: monthlyLossText(a.monthly_loss_krw) },
    { k: 'risk_share', label: '가장 큰 위험 기여', before: formatPct(b.max_risk_share), after: formatPct(a.max_risk_share) },
  ]
})
const asOf = computed(() => Object.entries(p.value?.as_of ?? {}).map(([m, d]) => `${MARKET_NAMES[m]} ${d}`).join(' · '))
// 금액 차이는 늘고 준 방향을 부호로만 쓴다(색으로 판정하지 않는다)
const diffText = (krw) => (krw === 0 ? '변화 없음' : `${krw > 0 ? '+' : '−'}${formatKrw(Math.abs(krw))}`)
</script>

<template>
  <section class="proposal" aria-labelledby="proposal-title">
    <div class="head">
      <h2 id="proposal-title">조정안</h2>
      <button type="button" class="button secondary" :disabled="!hasWarnings || store.proposing || store.evaluating" @click="store.propose()">
        {{ store.proposing ? '계산 중' : '조정안 보기' }}
      </button>
    </div>
    <p v-if="!hasWarnings" class="muted">경고가 있을 때 조정안을 볼 수 있습니다.</p>
    <p v-if="store.proposalError" class="form-error" role="alert">{{ store.proposalError }}</p>

    <template v-if="p">
      <ul v-if="p.steps.length" class="steps">
        <li v-for="s in p.steps" :key="s">{{ proposalStepText(s) }}</li>
      </ul>
      <p v-if="note" class="note">{{ note }}</p>
      <ul v-if="remaining.length" class="remaining">
        <li v-for="t in remaining" :key="t">{{ t }}</li>
      </ul>

      <!-- 명세서 5.3의 7번: steps가 비면 바뀌는 수량이 없어 남은 초과만 보여 준다 -->
      <dl v-if="p.steps.length" class="compare">
        <div v-for="c in compare" :key="c.label">
          <dt><Term :k="c.k">{{ c.label }}</Term></dt>
          <dd>{{ c.before }} → {{ c.after }}</dd>
        </div>
      </dl>

      <template v-if="p.steps.length">
        <table class="assets">
          <thead>
            <tr><th scope="col">자산</th><th scope="col" class="num">현재 → 제안 수량</th><th scope="col" class="num">비중</th><th scope="col" class="num">금액 차이</th></tr>
          </thead>
          <tbody>
            <tr v-for="a in p.assets" :key="assetKey(a)">
              <th scope="row">{{ assetLabel(a) }}</th>
              <td class="num">{{ formatQuantity(a.quantity_before) }} → {{ formatQuantity(a.quantity_after) }}</td>
              <td class="num">{{ formatPct(a.weight_before) }} → {{ formatPct(a.weight_after) }}</td>
              <td class="num">{{ diffText(a.diff_krw) }}</td>
            </tr>
          </tbody>
        </table>
        <div class="apply">
          <button type="button" class="button" @click="store.applyProposal()">편집 표에 반영</button>
          <span class="muted">수량만 바뀌고, 저장은 따로 해야 남습니다.</span>
        </div>
      </template>

      <!-- 면책 문구는 주 화면 아래 한 번만 둔다(명세서 5.5는 화면마다). 조정안은 결과가 있을 때만 생겨 늘 함께 보인다 -->
      <p class="meta">기준일 {{ asOf }}</p>
    </template>
  </section>
</template>

<style scoped>
.proposal { background: var(--surface); border: 1px solid var(--border); border-radius: 10px; padding: 1rem 1.25rem; display: flex; flex-direction: column; gap: 0.6rem; }
.head { display: flex; justify-content: space-between; align-items: center; gap: 1rem; }
h2 { font-size: 1rem; margin: 0; }
p { margin: 0; }
.muted { font-size: 0.85rem; }
.steps, .remaining { margin: 0; padding-left: 1.1rem; font-size: 0.9rem; display: flex; flex-direction: column; gap: 0.2rem; }
.note { font-size: 0.9rem; font-weight: 600; }
.compare { display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); gap: 0.5rem 1rem; margin: 0; }
.compare dt { font-size: 0.8rem; color: var(--text-muted); }
.compare dd { margin: 0.15rem 0 0; font-variant-numeric: tabular-nums; }
.assets { width: 100%; border-collapse: collapse; font-size: 0.9rem; }
.assets th, .assets td { padding: 0.45rem 0.6rem; text-align: left; border-top: 1px solid var(--border); }
.assets thead th { border-top: 0; font-weight: 500; color: var(--text-muted); font-size: 0.8rem; }
.assets tbody th { font-weight: 600; }
.assets .num { text-align: right; font-variant-numeric: tabular-nums; white-space: nowrap; }
.apply { display: flex; align-items: center; gap: 0.75rem; flex-wrap: wrap; }
.meta { font-size: 0.75rem; color: var(--text-muted); }
</style>
