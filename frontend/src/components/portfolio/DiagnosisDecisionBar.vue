<script setup>
import SmoothFold from '../SmoothFold.vue'
import { computed } from 'vue'
import { BUILDER_TEXT, HERO_LOSS_LABEL, NOTHING_TO_DO, formatKrwKo, formatPct, moveText, pointDiff, proposalStepText, riseNote, allocLine, settleText } from '../../copy.js'
import { useBuilderStore } from '../../stores/builder.js'
import Term from '../Term.vue'

// 진단 비교의 결정 칸(명세서 5.3 '처음 구성'): 효과 숫자 셋 → 세 가지 선택 → 저장. 숫자는 고른 안을 바꾸면 바로 바뀐다
const builder = useBuilderStore()

const metrics = computed(() => {
  const [b, a] = [builder.beforeMetrics, builder.activeMetrics]
  const krw = a.monthly_avg_loss_krw - b.monthly_avg_loss_krw
  return [
    { k: 'portfolio_sigma', label: '예상 변동성(연)', before: formatPct(b.sigma_p), after: formatPct(a.sigma_p), diff: pointDiff(a.sigma_p - b.sigma_p) },
    { k: 'monthly_loss', label: HERO_LOSS_LABEL, before: formatKrwKo(b.monthly_avg_loss_krw), after: formatKrwKo(a.monthly_avg_loss_krw), diff: `${krw > 0 ? '+' : ''}${formatKrwKo(krw)}` },
    { k: 'risk_share', label: '가장 큰 위험 기여', before: formatPct(b.max_risk_share), after: formatPct(a.max_risk_share), diff: pointDiff(a.max_risk_share - b.max_risk_share) },
  ]
})
const choices = [
  { value: 'reject', name: BUILDER_TEXT.choiceReject, text: BUILDER_TEXT.choiceRejectNote },
  { value: 'compromise', name: BUILDER_TEXT.choiceCompromise, text: BUILDER_TEXT.choiceCompromiseNote, chip: BUILDER_TEXT.choiceDefault },
  { value: 'full', name: BUILDER_TEXT.choiceFull, text: BUILDER_TEXT.choiceFullNote },
]
const proposal = computed(() => (builder.choice === 'compromise' ? builder.compromiseProposal : builder.baseProposal))
const nothing = computed(() => builder.baseProposal.nothing_to_do)
const taken = computed(() => builder.moves.filter((m) => m.krw < 0))
const added = computed(() => builder.moves.filter((m) => m.krw > 0))
// 위험을 덜려고 누른 진단인데 숫자가 오르면 뜻밖이라 까닭을 바로 아래에 쓴다. 새 안을 계산하는 동안에는 숫자와 옮긴 금액이 어긋난다
const rise = computed(() => (builder.blending ? null : riseNote(builder.beforeMetrics.sigma_p, builder.activeMetrics.sigma_p, builder.moves)))
const cashNote = computed(() => (builder.choice === 'reject'
  ? settleText({ unallocated: builder.unallocatedStockKrw, over: builder.overStockKrw, cash: builder.finalCashKrw })
  : settleText({ unallocated: 0, over: 0, cash: builder.activeCashKrw })))
</script>

<template>
  <section class="decide" aria-label="진단 결과와 선택">
    <p v-if="nothing" class="note">{{ NOTHING_TO_DO }}</p>
    <dl class="metrics" :aria-busy="builder.blending">
      <div v-for="m in metrics" :key="m.k">
        <dt><Term :k="m.k">{{ m.label }}</Term></dt>
        <dd>{{ m.before }} → <b>{{ m.after }}</b></dd>
        <dd class="diff">{{ m.diff }}</dd>
      </div>
    </dl>

    <p v-if="rise" class="note" role="status">{{ rise }}</p>
    <fieldset class="choices">
      <legend class="sr-only">저장할 구성</legend>
      <div v-for="c in choices" :key="c.value" class="choice" :class="{ on: builder.choice === c.value }">
        <label>
          <input type="radio" name="builder-choice" :value="c.value" :checked="builder.choice === c.value" @change="builder.choose(c.value)" />
          <span><b>{{ c.name }}</b> <span v-if="c.chip" class="chip">{{ c.chip }}</span><span class="caption block">{{ c.text }}</span></span>
        </label>
        <label v-if="c.value === 'compromise'" class="slider">
          <span class="caption">조정 강도 <b>{{ Math.round(builder.blendAlpha * 100) }}%</b></span>
          <input type="range" min="0" max="100" step="5" list="blend-ticks" :value="Math.round(builder.blendAlpha * 100)" :aria-valuetext="`${Math.round(builder.blendAlpha * 100)}%`"
            @input="builder.setAlpha($event.target.value / 100)" />
          <datalist id="blend-ticks"><option v-for="t in [0, 25, 50, 75, 100]" :key="t" :value="t" /></datalist>
        </label>
      </div>
    </fieldset>

    <p v-if="builder.choice === 'compromise' && !builder.blending && !builder.moves.length" class="note" role="status">{{ BUILDER_TEXT.noMoves }}</p>
    <p v-if="builder.error" class="form-error" role="alert">{{ builder.error }}</p>
    <div class="save">
      <div>
        <p class="note" role="status">{{ cashNote }}</p>
        <slot name="ratio" />
      </div>
      <div class="acts">
        <button type="button" class="button secondary" :disabled="builder.saving" @click="builder.closeCompare()">구성 더 고치기</button>
        <button type="button" class="button" :disabled="builder.saving || builder.blending" @click="builder.saveChoice()">{{ builder.saving ? '저장 중' : '이 구성으로 저장하기' }}</button>
      </div>
    </div>

    <template v-if="builder.choice !== 'reject'">
      <SmoothFold v-if="builder.moves.length" class="fold">
        <template #summary>덜기·채우기 상세</template>
        <div class="moves">
          <div v-for="[title, rows] in [['덜기', taken], ['채우기', added]]" :key="title">
            <h3>{{ title }}</h3>
            <ul><li v-for="m in rows" :key="m.key">{{ moveText(m) }}</li></ul>
            <p v-if="!rows.length" class="caption">없음</p>
          </div>
        </div>
      </SmoothFold>
      <SmoothFold class="fold">
        <template #summary>왜 이렇게 제안했나요?</template>
        <ul class="why">
          <li>{{ allocLine('이번 기준 비율', proposal.allocation.applied) }}</li>
          <li>{{ allocLine('내 구성', proposal.allocation.before) }}</li>
          <li v-for="s in proposal.steps" :key="s">{{ proposalStepText(s) }}</li>
          <li v-if="builder.choice === 'compromise'">{{ BUILDER_TEXT.compromiseWhy }}</li>
        </ul>
      </SmoothFold>
    </template>
  </section>
</template>

<style scoped>
.decide { display: flex; flex-direction: column; gap: var(--space-3); margin-top: var(--space-3); }
.metrics { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: var(--space-3); margin: 0; padding: var(--space-3) 0; border-top: 1px solid var(--border); border-bottom: 1px solid var(--border); font-variant-numeric: tabular-nums; transition: opacity 150ms; }
.metrics[aria-busy='true'] { opacity: 0.55; }
.metrics dt { font-size: var(--fs-sm); color: var(--text-muted); }
.metrics dd { margin: 0.25rem 0 0; }
.metrics .diff { font-size: var(--fs-sm); color: var(--text-muted); }
.choices { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: var(--space-2); margin: 0; padding: 0; border: 0; }
.choice { display: flex; flex-direction: column; gap: var(--space-2); padding: 0.875rem 1rem; background: var(--background); border: 1px solid var(--border-control); border-radius: var(--radius-md); transition: border-color 150ms, background-color 150ms; }
.choice:hover { border-color: var(--border-strong); background: var(--surface-elevated); }
.choice.on { border-color: var(--accent); background: rgb(156 192 255 / 0.08); box-shadow: inset 0 0 0 1px var(--accent); }
.choice > label:first-child { display: flex; align-items: flex-start; gap: var(--space-2); cursor: pointer; }
.choice input[type='radio'] { margin: 0.25rem 0 0; flex: none; }
.block { display: block; margin-top: 0.25rem; }
.slider { display: flex; flex-direction: column; gap: 0.25rem; }
.slider input { width: 100%; accent-color: var(--accent); }
.save { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: var(--space-2) var(--space-3); }
.note { margin: 0; font-size: var(--fs-sm); }
.acts { display: flex; flex-wrap: wrap; gap: var(--space-2); }
.fold { font-size: var(--fs-sm); }
/* 두 접는 칸은 한 묶음이라 사이를 벌리지 않는다 */
.fold + .fold { margin-top: calc(-1 * var(--space-3)); }
.moves { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(260px, 100%), 1fr)); gap: var(--space-3); padding-bottom: var(--space-3); }
.moves h3 { margin: 0 0 0.25rem; }
.moves ul, .why { margin: 0; padding-left: 1.1rem; font-size: var(--fs-sm); display: flex; flex-direction: column; gap: 0.2rem; }
.why { padding-bottom: var(--space-3); }
@media (max-width: 48rem) {
  .metrics, .choices { grid-template-columns: minmax(0, 1fr); gap: var(--space-2); }
  .slider input { min-height: 2.75rem; }
}
</style>
