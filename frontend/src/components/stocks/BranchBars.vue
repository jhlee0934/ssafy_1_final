<script setup>
import { computed } from 'vue'
import { SUSPENDED_BRANCH, branchValueText, gradeOf } from '../../copy.js'
import { BRANCHES } from '../../stocks.js'

// 명세서 5.2·5.4: 네 갈래 막대. 막대 색은 갈래 점수의 등급 색이고 숫자를 늘 함께 쓴다
const props = defineProps({
  score: { type: Object, required: true },
  compact: { type: Boolean, default: false },
})
const color = (v) => `var(--grade-${gradeOf(v)})`
const flags = computed(() => ({
  suspended: !!props.score.flags?.includes('suspended'),
  insufficient: !!props.score.flags?.includes('insufficient'),
}))
const text = (key, compact = props.compact) => branchValueText(key, props.score[key], { ...flags.value, compact })
</script>

<template>
  <ul class="bars" :class="{ compact }">
    <li v-for="b in BRANCHES" :key="b.key" :title="compact ? `${b.label} ${text(b.key, false)}` : undefined">
      <span class="label" :class="{ 'sr-only': compact }">{{ b.label }}</span>
      <span class="track" aria-hidden="true">
        <span v-if="score[b.key] !== null" class="fill" :style="{ width: `${score[b.key]}%`, background: color(score[b.key]) }" />
      </span>
      <span class="value" :class="{ long: text(b.key) === SUSPENDED_BRANCH }">{{ text(b.key) }}</span>
    </li>
  </ul>
</template>

<style scoped>
.bars { list-style: none; margin: 0; padding: 0; display: grid; gap: var(--space-1); }
.bars li { display: grid; grid-template-columns: 4.5rem 1fr minmax(2.5rem, auto); align-items: center; gap: var(--space-2); font-size: var(--fs-sm); }
.track { height: 0.5rem; border-radius: 999px; background: var(--background); overflow: hidden; }
.fill { display: block; height: 100%; border-radius: 999px; }
.value { text-align: right; font-variant-numeric: tabular-nums; color: var(--text-muted); }
.long { white-space: nowrap; font-size: var(--fs-xs); }
.compact { grid-template-columns: repeat(4, 1fr); gap: var(--space-1); min-width: 12rem; }
.compact li { grid-template-columns: 1fr; gap: var(--space-1); font-size: var(--fs-xs); }
.compact .track { height: 0.35rem; }
.compact .value { text-align: left; }</style>
