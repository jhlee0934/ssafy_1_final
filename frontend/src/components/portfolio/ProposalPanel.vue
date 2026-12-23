<script setup>
import SmoothFold from '../SmoothFold.vue'
import { computed } from 'vue'
import {
  FILL_MODE_TEXT, GROUP_NAME, KEEP_CASH_NOTE, MARKET_NAMES, RATIONALE_NOTE, assetLabel, NOTHING_TO_DO, PROPOSAL_TO_CURATION_NOTE, formatKrw, formatPct, formatQuantity,
  HERO_LOSS_LABEL, lossChangeText, proposalNote, proposalStepText, remainingText, riskyText,
} from '../../copy.js'
import { assetKey, receipt } from '../../portfolio.js'
import { usePortfolioStore } from '../../stores/portfolio.js'
import Icon from '../Icon.vue'
import Term from '../Term.vue'
import ProposalCard from './ProposalCard.vue'

// 명세서 5.3의 7번과 설계 4.4·4.8: 결과는 덜기 → 채우기 영수증 한 장. 여는 버튼은 트리맵 왼쪽 위 '조정안 보기' 하나뿐이라
// 이 칸은 조정안을 부른 뒤에만 보인다.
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
// 자산군 막대: 위험 순서(주식 → 채권 → 현금)대로 진한 파랑에서 옅은 파랑. 주식 칸이 넉넉할 때만 칸 안에 글자를 쓴다
const GROUPS = [['stock', 'var(--asset-stock)'], ['bond', 'var(--asset-bond)'], ['cash', 'var(--asset-cash)']]
const allocRows = computed(() => {
  if (!p.value) return []
  const { applied, before, after } = p.value.allocation
  return [['이번 기준', applied], ['지금', before], ['조정 뒤', after]]
    .map(([label, x]) => ({ label, x, parts: GROUPS.map(([g, color]) => ({ g, color, v: x[g] })) }))
})
const compare = computed(() => {
  if (!p.value) return []
  const { before: b, after: a } = p.value
  return [
    { k: 'portfolio_sigma', label: '예상 변동성', before: formatPct(b.sigma_p), after: formatPct(a.sigma_p) },
    { k: 'risk_share', label: '가장 큰 위험 기여', before: formatPct(b.max_risk_share), after: formatPct(a.max_risk_share) },
  ]
})
// 영수증 행 막대: 가장 큰 금액 기준 비율. 덜기는 회색, 채우기는 파랑
const moveMax = computed(() => Math.max(1, ...(r.value?.take ?? []).map((x) => x.krw), ...(r.value?.grow ?? []).map((x) => x.krw), r.value?.keepCash ?? 0))
const w = (krw) => `${Math.max(2, (krw / moveMax.value) * 100).toFixed(1)}%`
const asOf = computed(() => Object.entries(p.value?.as_of ?? {}).map(([m, d]) => `${MARKET_NAMES[m]} ${d}`).join(' · '))
// 수량에 단위를 붙인다. 현금 행(cash:통화)은 수량이 금액이라 '주'를 붙이지 않는다
const qty = (x) => `${formatQuantity(x.before)} → ${formatQuantity(x.after)}${x.key.startsWith('cash:') ? '' : '주'}`
const riskyKey = (x) => `${x.market}:${x.symbol}`
const changeOf = computed(() => new Map([...(r.value?.take ?? []).map((x) => [x.key, 'take']),
  ...(r.value?.grow ?? []).map((x) => [x.key, 'grow'])]))
</script>

<template>
  <section v-if="p || store.proposing || store.proposalError" class="card proposal" aria-labelledby="proposal-title">
    <!-- '다시 계산'은 고른 카드를 버리고 서버가 다시 고르게 한다. 카드를 모두 뺀 뒤 되살리는 길이다 -->
    <div class="card-head">
      <h2 id="proposal-title">조정안</h2>
      <div class="head-actions">
        <!-- 실제로 거래한 뒤 누른다: 표에 조정안 수량을 넣고 바로 저장한다(사용자 피드백 2026-12-21) -->
        <button v-if="p && (p.steps.length || store.excluded.length)" type="button" class="button small"
          :disabled="store.proposing || store.saving" title="조정안 수량으로 저장하고 다음 점검일을 오늘부터 다시 셉니다" @click="store.applyProposalAndSave()">
          {{ store.saving ? '저장 중' : '조정안대로 저장' }}
        </button>
        <button type="button" class="button secondary small icon" :disabled="store.proposing || store.evaluating"
          :aria-label="store.proposing ? '계산 중' : '다시 계산'" :title="store.proposing ? '계산 중' : '다시 계산'" @click="store.propose({ cards: null })">
          <Icon name="refresh" :size="16" />
        </button>
        <button type="button" class="button secondary small icon" :disabled="store.proposing" aria-label="닫기" title="닫기" @click="store.clearProposal()">
          <Icon name="close" :size="16" />
        </button>
      </div>
    </div>
    <p v-if="store.proposalError" class="form-error" role="alert">{{ store.proposalError }}</p>

    <template v-if="p">
      <!-- 뺀 위험 종목은 서버가 보지 못해 nothing_to_do가 올 수 있다. 그때도 뺀 종목의 덜기·되돌리기·반영은 남긴다 -->
      <p v-if="p.nothing_to_do && !store.excluded.length" class="nothing">{{ NOTHING_TO_DO }}</p>
      <template v-else>
        <p v-if="p.steps.length" class="loss-change"><Term k="monthly_loss">{{ HERO_LOSS_LABEL }}</Term> {{ lossChangeText(p.before.monthly_avg_loss_krw, p.after.monthly_avg_loss_krw) }}</p>
        <!-- 조정 뒤 모습은 위 트리맵이 보이고, 덜기·채우기·위험 종목 같은 상세는 접어 둔다(사용자 피드백 2026-12-21) -->
        <SmoothFold class="detail">
          <template #summary>조정안 상세</template>
          <div class="detail-body">
        <!-- 명세서 5.3의 7번: 주식을 채울 때만(fill_mode가 있을 때) 채우는 방식을 고른다. 값은 서버가 auto를 푼 결과다 -->
        <div v-if="p.fill_mode === 'core' || p.fill_mode === 'hybrid'" class="fill-mode" role="group" aria-label="주식 채우는 방식">
          <button v-for="(label, mode) in FILL_MODE_TEXT" :key="mode" type="button" class="button small"
                  :class="{ secondary: p.fill_mode !== mode }" :aria-pressed="p.fill_mode === mode"
                  :disabled="store.proposing" @click="p.fill_mode !== mode && store.setFillMode(mode)">{{ label }}</button>
        </div>
        <!-- 명세서 5.3의 7번: steps가 비면 바뀌는 수량이 없어 남은 초과만 보여 준다 -->
        <div v-if="r" class="receipt">
          <div class="side">
            <h3>덜기</h3>
            <div class="table-scroll">
              <table class="data-table">
                <tbody>
                  <tr v-for="x in r.take" :key="x.key">
                    <th scope="row">{{ x.label }}<span v-if="store.excluded.includes(x.key)" class="chip">빼고 다시 보기</span></th>
                    <td class="num">{{ x.key === 'cash:KRW' ? '' : qty(x) }}</td>
                    <td class="move" aria-hidden="true"><span class="move-bar take" :style="{ width: w(x.krw) }"></span></td>
                    <td class="num">−{{ formatKrw(x.krw) }}</td>
                  </tr>
                </tbody>
                <tfoot><tr><th scope="row">합계</th><td></td><td></td><td class="num">−{{ formatKrw(r.takeTotal) }}</td></tr></tfoot>
              </table>
            </div>
          </div>
          <div class="side">
            <h3>채우기</h3>
            <div v-if="cardRows.length" class="cards">
              <p class="muted">카드 묶음 · 빼거나 바꾸면 다시 계산합니다</p>
              <ProposalCard v-for="c in cardRows" :key="assetKey(c)" :card="c" :alternatives="p.alternatives" />
              <p class="muted">{{ RATIONALE_NOTE }}</p>
            </div>
            <div class="table-scroll">
              <table class="data-table">
                <tbody>
                  <tr v-for="x in r.grow" :key="x.key">
                    <th scope="row">{{ x.label }}</th>
                    <td class="num">{{ qty(x) }}</td>
                    <td class="move" aria-hidden="true"><span class="move-bar grow" :style="{ width: w(x.krw) }"></span></td>
                    <td class="num">+{{ formatKrw(x.krw) }}</td>
                  </tr>
                  <tr v-if="r.keepCash > 0">
                    <th scope="row">현금으로 두기</th><td></td>
                    <td class="move" aria-hidden="true"><span class="move-bar grow" :style="{ width: w(r.keepCash) }"></span></td>
                    <td class="num">+{{ formatKrw(r.keepCash) }}</td>
                  </tr>
                </tbody>
                <tfoot><tr><th scope="row">합계</th><td></td><td></td><td class="num">+{{ formatKrw(r.fillTotal) }}</td></tr></tfoot>
              </table>
            </div>
            <p v-if="keepNote" class="muted">{{ KEEP_CASH_NOTE }}</p>
          </div>
        </div>

        <p v-if="note" class="note">{{ note }}</p>
        <!-- 메모가 가리키는 '아래 항목'이고 steps가 비면 이 칸의 유일한 내용이라 접지 않는다(명세서 5.3의 7번) -->
        <ul v-if="remaining.length" class="remaining">
          <li v-for="t in remaining" :key="t">{{ t }}</li>
        </ul>
        <p v-if="clusterLeft" class="muted">{{ PROPOSAL_TO_CURATION_NOTE }}</p>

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
          </div>
        </SmoothFold>

        <p v-if="p.steps.length || store.excluded.length" class="muted">실제로 거래한 뒤 '조정안대로 저장'을 누르면 표에 조정안 수량을 넣어 저장하고 다음 점검일을 오늘부터 다시 셉니다. 거래한 수량이 다르면 저장한 뒤 표에서 고쳐 주세요.</p>

        <!-- 근거는 접어 둔다(설계 2026-12-20): 결과(손실 변화·덜기·채우기)를 먼저 보이고 왜 그런지는 궁금할 때만 -->
        <SmoothFold class="why">
          <template #summary>왜 이렇게 제안했나요?</template>
          <div class="why-body">
            <div class="block">
              <h3>주식·채권·현금 비율</h3>
              <div class="pairs">
                <template v-for="row in allocRows" :key="row.label">
                  <span class="caption">{{ row.label }}</span>
                  <div class="alloc" role="img" :aria-label="`${row.label} ${pct(row.x)}`" :title="pct(row.x)">
                    <span v-for="s in row.parts" :key="s.g" class="alloc-part" :class="s.g" :style="{ flexGrow: s.v, background: s.color }">
                      {{ s.g === 'stock' && s.v >= 0.2 ? `주식 ${Math.round(s.v * 100)}%` : '' }}
                    </span>
                  </div>
                </template>
              </div>
              <ul class="caption alloc-legend">
                <li v-for="[g, color] in GROUPS" :key="g">
                  <span class="swatch" :style="{ background: color }" aria-hidden="true"></span>{{ GROUP_NAME[g] }}
                  <span class="num ink">{{ Math.round(p.allocation.before[g] * 100) }} → {{ Math.round(p.allocation.after[g] * 100) }}%</span>
                </li>
              </ul>
            </div>
            <ul v-if="p.steps.length" class="steps">
              <li v-for="s in p.steps" :key="s">{{ proposalStepText(s) }}</li>
            </ul>
            <dl v-if="p.steps.length" class="compare">
              <div v-for="c in compare" :key="c.label">
                <dt><Term :k="c.k">{{ c.label }}</Term></dt>
                <dd>{{ c.before }} → {{ c.after }}</dd>
              </div>
            </dl>
          </div>
        </SmoothFold>
      </template>

      <!-- 면책 문구는 주 화면 아래 한 번만 둔다(명세서 5.5는 화면마다). 조정안은 결과가 있을 때만 생겨 늘 함께 보인다 -->
      <p class="meta">기준일 {{ asOf }}</p>
    </template>
  </section>
</template>

<style scoped>
.head-actions { display: flex; gap: var(--space-2); }
.detail-body { display: flex; flex-direction: column; gap: var(--space-3); padding-bottom: var(--space-3); }
.fill-mode { display: flex; gap: var(--space-2); flex-wrap: wrap; }
.proposal { display: flex; flex-direction: column; gap: var(--space-3); }
.data-table th .chip { margin-left: var(--space-1); }
.proposal .card-head { margin-bottom: 0; }
p { margin: 0; }
h3 { margin: 0 0 0.375rem; }
.muted { font-size: var(--fs-sm); color: var(--text-muted); }
.nothing { font-weight: 600; }
.pairs { display: grid; grid-template-columns: 4rem minmax(0, 1fr); gap: var(--space-2) 0.75rem; align-items: center; }
.pairs > .caption { white-space: nowrap; }
.loss-change { margin: 0; font-weight: 600; }
.why-body { display: flex; flex-direction: column; gap: var(--space-3); padding-bottom: var(--space-3); }
.alloc { display: flex; gap: 3px; height: 1.75rem; border-radius: var(--radius-sm); overflow: hidden; }
.alloc-part { flex: 0 1 0; min-width: 0; display: flex; align-items: center; padding: 0 var(--space-2); border-radius: var(--radius-xs); font-size: var(--fs-sm); font-weight: 600; white-space: nowrap; overflow: hidden; color: var(--on-fill-light); }
.alloc-part:not(.stock) { padding: 0; }
.alloc-legend { margin: var(--space-2) 0 0; padding: 0; list-style: none; display: flex; gap: var(--space-1) var(--space-3); flex-wrap: wrap; }
.ink { color: var(--text); }
.steps, .remaining { margin: 0; padding-left: 1.1rem; font-size: var(--fs-sm); display: flex; flex-direction: column; gap: 0.2rem; }
.note { font-size: var(--fs-sm); font-weight: 600; }
/* min(): 300px보다 좁은 화면에서 칸이 화면 밖으로 넘치지 않게 한다 */
.receipt { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(300px, 100%), 1fr)); gap: var(--space-4); }
.move { width: 22%; min-width: 3rem; }
.move-bar { display: block; height: 0.5rem; border-radius: var(--radius-pill); }
.move-bar.take { background: var(--compare); margin-left: auto; }
.move-bar.grow { background: var(--accent); }
.side { display: flex; flex-direction: column; gap: var(--space-2); }
.cards { display: flex; flex-direction: column; gap: var(--space-2); }
.data-table tbody th, .data-table tfoot th { font-weight: 600; }
.data-table tfoot td, .data-table tfoot th { border-top: 2px solid var(--border); }
.compare { display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); gap: 0.5rem 1rem; margin: 0; }
.compare dt { font-size: var(--fs-sm); color: var(--text-muted); }
.compare dd { margin: 0.15rem 0 0; font-variant-numeric: tabular-nums; }
.risky ul { margin: 0; padding: 0; list-style: none; display: flex; flex-direction: column; gap: var(--space-2); }
.risky li { display: flex; align-items: center; gap: var(--space-2); flex-wrap: wrap; font-size: var(--fs-sm); }
.meta { font-size: var(--fs-sm); color: var(--text-muted); }
</style>
