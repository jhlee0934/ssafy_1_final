<script setup>
import { GRADE_NAMES } from '../../copy.js'

// 다섯 등급을 한 줄 눈금으로 놓고 이 종목 등급만 크게 표시한다. 칸마다 등급 이름을 글자로 쓴다(명세서 5.5)
defineProps({ grade: { type: Number, required: true } })
</script>

<template>
  <div class="scale" role="img" :aria-label="`5단계 중 ${grade}단계 ${GRADE_NAMES[grade - 1]}`">
    <span v-for="(name, i) in GRADE_NAMES" :key="name" class="cell" :class="{ on: i + 1 === grade }">
      <span class="chip-color" :class="`g${i + 1}`" :style="{ background: `var(--grade-${i + 1})` }"></span>
      <span class="name">{{ name }}</span>
    </span>
  </div>
</template>

<style scoped>
.scale { display: grid; grid-template-columns: repeat(5, minmax(0, 1fr)); gap: var(--space-1); align-items: end; }
.cell { display: flex; flex-direction: column; gap: var(--space-1); min-width: 0; }
.chip-color { height: 0.5rem; border-radius: var(--radius-pill); opacity: 0.45; }
.chip-color.g3 { box-shadow: inset 0 0 0 1px var(--grade-3-ring); }
.on .chip-color { height: 0.75rem; opacity: 1; outline: 2px solid var(--text); outline-offset: 2px; }
.name { font-size: var(--fs-sm); color: var(--text-muted); text-align: center; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.on .name { color: var(--text); font-weight: 600; }
</style>
