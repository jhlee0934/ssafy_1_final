<script setup>
import { computed } from 'vue'
import { FLAG_TEXT, US_PRICE_BRANCH_NOTE, penaltyText } from '../../copy.js'
import { penaltyPoints } from '../../stocks.js'
import Term from '../Term.vue'
import BranchBars from './BranchBars.vue'

// 총점과 등급은 화면 머리의 주인공 숫자로 올렸다. 여기는 네 갈래와 페널티·플래그(명세서 5.4)
const props = defineProps({
  score: { type: Object, default: null },
  market: { type: String, required: true },
})
const penalty = computed(() => penaltyPoints(props.score))
const total = computed(() => props.score?.total ?? null)
</script>

<template>
  <section class="section ruled" aria-labelledby="score-title">
    <h2 id="score-title"><Term k="risk_factors">세부 요인</Term></h2>
    <BranchBars v-if="score" :score="score" />
    <p v-if="penalty" class="caption ink">{{ penaltyText(penalty) }}</p>
    <ul v-if="score?.flags?.length" class="flags caption">
      <li v-for="f in score.flags" :key="f">{{ FLAG_TEXT[f] ?? f }}</li>
    </ul>
    <p v-if="market === 'us' && total !== null" class="caption">{{ US_PRICE_BRANCH_NOTE }}</p>
  </section>
</template>

<style scoped>
.ink { color: var(--text); }
.flags { margin: 0; padding-left: 1.1rem; }
</style>
