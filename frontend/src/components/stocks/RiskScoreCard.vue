<script setup>
import { computed } from 'vue'
import { FLAG_TEXT, NOT_COMPUTED, US_PRICE_BRANCH_NOTE, displayScore, gradeName, gradeOf, penaltyText } from '../../copy.js'
import { penaltyPoints } from '../../stocks.js'
import Term from '../Term.vue'
import BranchBars from './BranchBars.vue'

const props = defineProps({
  score: { type: Object, default: null },
  market: { type: String, required: true },
  asOf: { type: String, default: null },
})
const penalty = computed(() => penaltyPoints(props.score))
const total = computed(() => props.score?.total ?? null)
</script>

<template>
  <section class="card" aria-labelledby="score-title">
    <h2 id="score-title"><Term k="risk_score" /></h2>
    <template v-if="total !== null">
      <p class="total">
        <strong>{{ displayScore(total) }}</strong><span class="of">/100</span>
        <span class="grade"><span class="dot" :style="{ background: `var(--grade-${gradeOf(total)})` }" />{{ gradeName(total) }}</span>
      </p>
      <BranchBars :score="score" />
      <p v-if="penalty" class="note">{{ penaltyText(penalty) }}</p>
    </template>
    <p v-else class="muted">{{ NOT_COMPUTED }}</p>
    <ul v-if="score?.flags?.length" class="flags">
      <li v-for="f in score.flags" :key="f">{{ FLAG_TEXT[f] ?? f }}</li>
    </ul>
    <p v-if="market === 'us' && total !== null" class="note muted">{{ US_PRICE_BRANCH_NOTE }}</p>
    <p v-if="asOf" class="as-of">기준일 {{ asOf }}</p>
  </section>
</template>

<style scoped>
.total { display: flex; align-items: baseline; gap: var(--space-1); margin: 0 0 var(--space-2); }
.total strong { font-size: 2rem; font-variant-numeric: tabular-nums; }
.of { color: var(--text-muted); }
.grade { margin-left: var(--space-2); font-weight: 600; }
.dot { display: inline-block; width: 0.6rem; height: 0.6rem; border-radius: 50%; margin-right: var(--space-1); }
.note { font-size: var(--fs-xs); margin: var(--space-2) 0 0; line-height: 1.5; }
.flags { margin: var(--space-2) 0 0; padding-left: 1.1rem; font-size: var(--fs-xs); color: var(--grade-4); }
</style>
