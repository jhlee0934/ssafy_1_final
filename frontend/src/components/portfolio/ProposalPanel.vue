<script setup>
import { computed } from 'vue'
import {
  KEEP_CASH_NOTE, MARKET_NAMES, RATIONALE_NOTE, assetLabel, NOTHING_TO_DO, PROPOSAL_TO_CURATION_NOTE, formatKrw, formatPct, formatQuantity, monthlyLossText,
  proposalNote, proposalStepText, remainingText, riskyText,
} from '../../copy.js'
import { assetKey, receipt } from '../../portfolio.js'
import { usePortfolioStore } from '../../stores/portfolio.js'
import Term from '../Term.vue'
import ProposalCard from './ProposalCard.vue'

// 명세서 5.3의 7번과 설계 4.4·4.8: 버튼은 늘 켜 두고, 결과는 덜기 → 채우기 영수증 한 장으로 보여 준다.
// 카드 묶음은 채우기 칸 안에만 둔다(설계 2026-12-10 주 화면, 같은 종목이 두 곳에 다른 수량으로 보이지 않게)
const props = defineProps({ result: { type: Object, required: true }, profileName: { type: String, required: true } })
const store = usePortfolioStore()

const p = computed(() => store.proposal)
// 뺀 위험 종목은 지금 표로 계산한 evaluate 결과에서 이름·수량·평가액을 읽는다(조정안 응답에는 그 행이 없다)
const excludedLines = computed(() => store.excluded
  .map((k) => props.result.assets.find((a) => assetKey(a) === k))
  .filter(Boolean)
  .map((a) => ({ key: assetKey(a), label: assetLabel(a), before: a.quantity, krw: a.value_krw })))
const r = computed(() => (p.value && (p.value.steps.length || excludedLines.value.length) ? receipt(p.value, excludedLines.value) : null))
// 2단계(집중 완화)는 같은 자산군에 나눌 때 위험 종목을 빼지 않아 늘리기 행에 들 수 있다. 같은 화면의 경고와 엇갈리지 않게 꼬리표를 단다
const riskyKeys = computed(() => new Set((p.value?.risky ?? []).map((x) => `${x.market}:${x.symbol}`)))
const cardRows = computed(() => {
  if (!p.value) return []
  const after = new Map(p.value.assets.map((a) => [assetKey(a), a]))
  return p.value.cards.filter((c) => after.has(assetKey(c)))
})
const note = computed(() => (p.value ? proposalNote(p.value) : null))
const remaining = computed(() => (p.value ? p.value.remaining.map((w) => remainingText(w, p.value, props.result, props.profileName)) : []))
// 바꿔 볼 카드가 있을 때만 안내한다
const clusterLeft = computed(() => cardRows.value.length > 0 && p.value?.remaining.some((w) => w.type === 'cluster_over_limit'))
// 심리 지수가 현금 몫을 올렸을 때만 다음 단계를 예고한다(설계 4.8)
const keepNote = computed(() => r.value?.keepCash > 0 && p.value.allocation.applied.cash > p.value.allocation.base.cash)
const pct = (x) => `주식 ${Math.round(x.stock * 100)} · 채권 ${Math.round(x.bond * 100)} · 현금 ${Math.round(x.cash * 100)}`
const compare = computed(() => {
  if (!p.value) return []
  const { before: b, after: a } = p.value
  return [
    { k: 'portfolio_sigma', label: '예상 변동성', before: formatPct(b.sigma_p), after: formatPct(a.sigma_p) },
    { k: 'monthly_loss', label: '예상 월 손실', before: monthlyLossText(b.monthly_loss_krw), after: monthlyLossText(a.monthly_loss_krw) },
    { k: 'risk_share', label: '가장 큰 위험 기여', before: formatPct(b.max_risk_share), after: formatPct(a.max_risk_share) },
  ]
})
const asOf = computed(() => Object.entries(p.value?.as_of ?? {}).map(([m, d]) => `${MARKET_NAMES[m]} ${d}`).join(' · '))
const riskyKey = (x) => `${x.market}:${x.symbol}`
const changeOf = computed(() => new Map([...(r.value?.take ?? []).map((x) => [x.key, 'take']),
  ...(r.value?.grow ?? []).map((x) => [x.key, 'grow'])]))
</script>

<template>
  <section class="card proposal" aria-labelledby="proposal-title">
    <!-- '다시 계산'은 고른 카드를 버리고 서버가 다시 고르게 한다. 카드를 모두 뺀 뒤 되살리는 길이다 -->
    <div class="card-head">
      <h2 id="proposal-title">조정안</h2>
      <button type="button" class="button secondary" :disabled="store.proposing || store.evaluating" @click="store.propose({ cards: null })">
        {{ store.proposing ? '계산 중' : p ? '다시 계산' : '조정안 보기' }}
      </button>
    </div>
    <p v-if="store.proposalError" class="form-error" role="alert">{{ store.proposalError }}</p>

    <template v-if="p">
      <!-- 뺀 위험 종목은 서버가 보지 못해 nothing_to_do가 올 수 있다. 그때도 뺀 종목의 덜기·되돌리기·반영은 남긴다 -->
      <p v-if="p.nothing_to_do && !store.excluded.length" class="nothing">{{ NOTHING_TO_DO }}</p>
      <template v-else>
        <p class="ratio">이번 기준 {{ pct(p.allocation.applied) }}<span class="muted"> · 지금 {{ pct(p.allocation.before) }} → 조정 뒤 {{ pct(p.allocation.after) }}</span></p>
        <ul v-if="p.steps.length" class="steps">
          <li v-for="s in p.steps" :key="s">{{ proposalStepText(s) }}</li>
        </ul>
        <p v-if="note" class="note">{{ note }}</p>
        <ul v-if="remaining.length" class="remaining">
          <li v-for="t in remaining" :key="t">{{ t }}</li>
        </ul>
        <p v-if="clusterLeft" class="muted">{{ PROPOSAL_TO_CURATION_NOTE }}</p>

        <!-- 명세서 5.3의 7번: steps가 비면 바뀌는 수량이 없어 남은 초과만 보여 준다 -->
        <div v-if="r" class="receipt">
          <div class="side">
            <h3>덜기</h3>
            <table class="data-table">
              <tbody>
                <tr v-for="x in r.take" :key="x.key">
                  <th scope="row">{{ x.label }}<span v-if="store.excluded.includes(x.key)" class="chip">빼고 다시 보기</span></th>
                  <td class="num">{{ x.key === 'cash:KRW' ? '' : `${formatQuantity(x.before)} → ${formatQuantity(x.after)}` }}</td>
                  <td class="num">−{{ formatKrw(x.krw) }}</td>
                </tr>
              </tbody>
              <tfoot><tr><th scope="row">합계</th><td></td><td class="num">−{{ formatKrw(r.takeTotal) }}</td></tr></tfoot>
            </table>
          </div>
          <div class="side">
            <h3>채우기</h3>
            <div v-if="cardRows.length" class="cards">
              <p class="muted">카드 묶음 · 빼거나 바꾸면 다시 계산합니다</p>
              <ProposalCard v-for="c in cardRows" :key="assetKey(c)" :card="c" :alternatives="p.alternatives" />
              <p class="muted">{{ RATIONALE_NOTE }}</p>
            </div>
            <table class="data-table">
              <tbody>
                <tr v-for="x in r.grow" :key="x.key">
                  <th scope="row">{{ x.label }}<span v-if="riskyKeys.has(x.key)" class="chip danger">위험 종목</span></th>
                  <td class="num">{{ formatQuantity(x.before) }} → {{ formatQuantity(x.after) }}</td>
                  <td class="num">+{{ formatKrw(x.krw) }}</td>
                </tr>
                <tr v-if="r.keepCash > 0">
                  <th scope="row">현금으로 두기</th><td></td><td class="num">+{{ formatKrw(r.keepCash) }}</td>
                </tr>
              </tbody>
              <tfoot><tr><th scope="row">합계</th><td></td><td class="num">+{{ formatKrw(r.fillTotal) }}</td></tr></tfoot>
            </table>
            <p v-if="keepNote" class="muted">{{ KEEP_CASH_NOTE }}</p>
          </div>
        </div>

        <dl v-if="p.steps.length" class="compare">
          <div v-for="c in compare" :key="c.label">
            <dt><Term :k="c.k">{{ c.label }}</Term></dt>
            <dd>{{ c.before }} → {{ c.after }}</dd>
          </div>
        </dl>

        <div v-if="p.risky.length || excludedLines.length" class="risky">
          <h3>위험 종목</h3>
          <ul>
            <li v-for="x in p.risky" :key="riskyKey(x)">
              <span>{{ riskyText(x, changeOf.get(riskyKey(x))) }}</span>
              <button type="button" class="button secondary small" :disabled="store.proposing" @click="store.exclude(riskyKey(x))">
                빼고 다시 보기
              </button>
            </li>
            <!-- 뺀 종목은 서버가 보지 못해 risky에서 사라진다. 뺀 상태임을 밝히고 되돌릴 수 있게 둔다 -->
            <li v-for="x in excludedLines" :key="x.key">
              <span>{{ x.label }}</span>
              <span class="chip">뺀 상태로 계산함</span>
              <button type="button" class="button secondary small" :disabled="store.proposing" @click="store.unexclude(x.key)">되돌리기</button>
            </li>
          </ul>
        </div>

        <div v-if="p.steps.length || store.excluded.length" class="apply">
          <button type="button" class="button" @click="store.applyProposal()">반영했어요</button>
          <span class="muted">실제로 거래한 수량과 다르면 표에서 고친 뒤 저장해 주세요. 저장하면 다음 점검일을 오늘부터 다시 셉니다.</span>
        </div>
      </template>

      <!-- 면책 문구는 주 화면 아래 한 번만 둔다(명세서 5.5는 화면마다). 조정안은 결과가 있을 때만 생겨 늘 함께 보인다 -->
      <p class="meta">기준일 {{ asOf }}</p>
    </template>
  </section>
</template>

<style scoped>
.proposal { display: flex; flex-direction: column; gap: var(--space-2); }
/* 점검 카드의 '조정안 보기'가 이 칸으로 스크롤할 때 상단 고정 메뉴에 제목이 가리지 않게 */
.proposal { scroll-margin-top: 5rem; }
.data-table th .chip { margin-left: var(--space-1); }
.proposal .card-head { margin-bottom: 0; }
p { margin: 0; }
h3 { margin: 0 0 var(--space-1); font-size: var(--fs-md); }
.muted { font-size: var(--fs-sm); color: var(--text-muted); }
.nothing { font-weight: 600; }
.ratio { font-size: var(--fs-md); font-variant-numeric: tabular-nums; }
.steps, .remaining { margin: 0; padding-left: 1.1rem; font-size: 0.9rem; display: flex; flex-direction: column; gap: 0.2rem; }
.note { font-size: 0.9rem; font-weight: 600; }
.receipt { display: grid; grid-template-columns: repeat(auto-fit, minmax(300px, 1fr)); gap: var(--space-3); }
.side { display: flex; flex-direction: column; gap: var(--space-2); }
.cards { display: flex; flex-direction: column; gap: var(--space-2); }
.data-table tbody th, .data-table tfoot th { font-weight: 600; }
.data-table tfoot td, .data-table tfoot th { border-top: 2px solid var(--border); }
.compare { display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); gap: 0.5rem 1rem; margin: 0; }
.compare dt { font-size: 0.8rem; color: var(--text-muted); }
.compare dd { margin: 0.15rem 0 0; font-variant-numeric: tabular-nums; }
.risky ul { margin: 0; padding: 0; list-style: none; display: flex; flex-direction: column; gap: var(--space-2); }
.risky li { display: flex; align-items: center; gap: var(--space-2); flex-wrap: wrap; font-size: 0.9rem; }
.apply { display: flex; align-items: center; gap: 0.75rem; flex-wrap: wrap; }
.meta { font-size: var(--fs-xs); color: var(--text-muted); }
</style>
