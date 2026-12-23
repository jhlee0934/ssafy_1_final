<script setup>
import { computed } from 'vue'
import { GRADE_NAMES, SUSPENDED_BRANCH, branchValueText, gradeOf } from '../../copy.js'
import { BRANCHES } from '../../stocks.js'
import Term from '../Term.vue'

// 명세서 5.2·5.4: 세부 요인(네 갈래) 막대. 막대 색은 갈래 점수가 속한 20점 구간의 등급 색이고(5.5), 숫자와 등급 이름을 늘 함께 쓴다
const props = defineProps({
  score: { type: Object, required: true },
  compact: { type: Boolean, default: false },
})
const band = (v) => gradeOf(v)
const flags = computed(() => ({
  suspended: !!props.score.flags?.includes('suspended'),
  insufficient: !!props.score.flags?.includes('insufficient'),
}))
const text = (key, compact = props.compact) => branchValueText(key, props.score[key], { ...flags.value, compact })
const has = (key) => props.score[key] !== null && props.score[key] !== undefined
const title = (b) => `${b.label} ${text(b.key, false)}${has(b.key) ? ` ${GRADE_NAMES[band(props.score[b.key]) - 1]}` : ''}`
</script>

<template>
  <ul class="bars" :class="{ compact }">
    <li v-for="b in BRANCHES" :key="b.key" :title="compact ? title(b) : undefined">
      <span v-if="compact" class="label sr-only">{{ b.label }}</span>
      <span v-else class="label"><Term :k="b.term">{{ b.label }}</Term></span>
      <span class="track" aria-hidden="true">
        <span v-if="has(b.key)" class="fill" :class="{ ring: band(score[b.key]) === 3 }"
          :style="{ width: `${Math.max(score[b.key], 1.5)}%`, background: `var(--grade-${band(score[b.key])})` }" />
      </span>
      <span class="value" :class="{ long: text(b.key) === SUSPENDED_BRANCH }">
        {{ text(b.key) }}<template v-if="!compact && has(b.key)">점 <span class="grade">{{ GRADE_NAMES[band(score[b.key]) - 1] }}</span></template>
        <span v-if="compact && has(b.key)" class="sr-only"> {{ GRADE_NAMES[band(score[b.key]) - 1] }}</span>
      </span>
    </li>
  </ul>
</template>

<style scoped>
.bars { list-style: none; margin: 0; padding: 0; display: grid; gap: var(--space-1); }
.bars li { display: grid; grid-template-columns: 4.5rem 1fr 6.5rem; align-items: center; gap: 0.625rem; font-size: var(--fs-sm); padding: 0.2rem 0; }
.track { height: 0.5rem; background: var(--track); border-radius: var(--radius-pill); overflow: hidden; display: flex; }
.fill { display: block; height: 100%; border-radius: var(--radius-pill); transition: width var(--t-move) var(--ease-out), background-color var(--t-fade); }
.fill.ring { box-shadow: inset 0 0 0 1px var(--grade-3-ring); }
.value { text-align: right; font-variant-numeric: tabular-nums; white-space: nowrap; }
.grade { color: var(--text-muted); }
.long { color: var(--text-muted); white-space: normal; }
.compact { grid-template-columns: repeat(4, 1fr); gap: var(--space-1); min-width: 12rem; }
.compact li { grid-template-columns: 1fr; gap: var(--space-1); padding: 0; }
.compact .track { height: 0.375rem; }
.compact .value { text-align: left; color: var(--text-muted); }
</style>
