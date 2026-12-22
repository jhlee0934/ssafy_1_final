<script setup>
import { computed } from 'vue'
import { FLAG_TEXT, US_PRICE_BRANCH_NOTE, penaltyText } from '../../copy.js'
import { penaltyPoints } from '../../stocks.js'
import BranchBars from './BranchBars.vue'

// 총점과 등급은 주인공 숫자로 올렸다. 여기는 네 갈래와 페널티·플래그(명세서 5.4). 칸 이름은 종목 상세의 접힌 칸 제목이 맡는다
const props = defineProps({
  score: { type: Object, default: null },
  market: { type: String, required: true },
})
const penalty = computed(() => penaltyPoints(props.score))
const total = computed(() => props.score?.total ?? null)
</script>

<template>
  <div class="section">
    <BranchBars v-if="score" :score="score" />
    <p v-if="penalty" class="caption ink">{{ penaltyText(penalty) }}</p>
    <ul v-if="score?.flags?.length" class="flags caption">
      <li v-for="f in score.flags" :key="f">{{ FLAG_TEXT[f] ?? f }}</li>
    </ul>
    <p v-if="market === 'us' && total !== null" class="caption">{{ US_PRICE_BRANCH_NOTE }}</p>
  </div>
</template>

<style scoped>
.ink { color: var(--text); }
.flags { margin: 0; padding-left: 1.1rem; }
</style>
