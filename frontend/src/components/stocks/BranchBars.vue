<script setup>
import { displayScore, gradeOf } from '../../copy.js'
import { BRANCHES } from '../../stocks.js'

// 명세서 5.2·5.4: 네 갈래 막대. 막대 색은 갈래 점수의 등급 색이고 숫자를 늘 함께 쓴다
defineProps({
  score: { type: Object, required: true },
  compact: { type: Boolean, default: false },
})
const color = (v) => `var(--grade-${gradeOf(v)})`
</script>

<template>
  <ul class="bars" :class="{ compact }">
    <li v-for="b in BRANCHES" :key="b.key" :title="compact ? `${b.label} ${score[b.key] === null ? '없음' : displayScore(score[b.key])}` : undefined">
      <span class="label" :class="{ sr: compact }">{{ b.label }}</span>
      <span class="track" aria-hidden="true">
        <span v-if="score[b.key] !== null" class="fill" :style="{ width: `${score[b.key]}%`, background: color(score[b.key]) }" />
      </span>
      <span class="value">{{ score[b.key] === null ? '없음' : displayScore(score[b.key]) }}</span>
    </li>
  </ul>
</template>

<style scoped>
.bars { list-style: none; margin: 0; padding: 0; display: grid; gap: 0.35rem; }
.bars li { display: grid; grid-template-columns: 4.5rem 1fr 2.5rem; align-items: center; gap: 0.5rem; font-size: 0.85rem; }
.track { height: 0.5rem; border-radius: 999px; background: var(--background); overflow: hidden; }
.fill { display: block; height: 100%; border-radius: 999px; }
.value { text-align: right; font-variant-numeric: tabular-nums; color: var(--text-muted); }
.compact { grid-template-columns: repeat(4, 1fr); gap: 0.35rem; min-width: 12rem; }
.compact li { grid-template-columns: 1fr; gap: 0.1rem; font-size: 0.7rem; }
.compact .track { height: 0.35rem; }
.compact .value { text-align: left; }
.sr { position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0); }
</style>
