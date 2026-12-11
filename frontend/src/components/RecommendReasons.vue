<script setup>
import { computed } from 'vue'
import { RATIONALE_NOTE } from '../copy.js'
import { factText, theoryFor } from '../rationale.js'

// 명세서 5.5: 상황 키마다 사실 → 이론의 해석 순서. 이론만 따로 내지 않는다. 종목 대시보드 추천 점수 카드(JMC-67)도 쓴다
const props = defineProps({
  recommend: { type: Object, required: true },
  // 종목·추천 날짜. 같은 종목은 새로고침해도 같은 이론 문장이 나온다(설계 6.4)
  seed: { type: String, required: true },
  // 카드 여러 장을 늘어놓는 곳은 안내 문장을 목록 아래에 한 번만 둔다
  note: { type: Boolean, default: true },
})

const items = computed(() => (props.recommend.situations ?? [])
  .map((key) => ({ key, fact: factText(key, { ema: props.recommend.ema }), theory: theoryFor(key, props.seed) }))
  .filter((x) => x.fact))
</script>

<template>
  <div v-if="items.length" class="reasons">
    <ul>
      <li v-for="x in items" :key="x.key">
        <p class="fact">{{ x.fact }}</p>
        <p v-if="x.theory" class="theory">
          {{ x.theory.text }}
          <span class="info" tabindex="0" role="note" :title="x.theory.info" :aria-label="`출처: ${x.theory.info}`">출처</span>
        </p>
      </li>
    </ul>
    <p v-if="note" class="note">{{ RATIONALE_NOTE }}</p>
  </div>
</template>

<style scoped>
.reasons { display: flex; flex-direction: column; gap: var(--space-1); }
ul { margin: 0; padding: 0; list-style: none; display: flex; flex-direction: column; gap: var(--space-2); }
p { margin: 0; }
.fact { font-size: var(--fs-sm); }
.theory { font-size: var(--fs-sm); color: var(--text-muted); }
.info { cursor: help; margin-left: var(--space-1); text-decoration: underline dotted; text-underline-offset: 3px; }
.note { font-size: var(--fs-sm); color: var(--text-muted); }
</style>
