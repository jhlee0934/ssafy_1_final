<script setup>
import { computed } from 'vue'
import { GRADE_NAMES } from '../copy.js'

// 등급 색은 언제나 등급 이름 글자와 함께 쓴다(명세서 5.5). 점 하나 + 이름
const props = defineProps({ grade: { type: Number, default: null } })
const name = computed(() => (props.grade ? GRADE_NAMES[props.grade - 1] : '점수 없음'))
</script>

<template>
  <span class="grade-label"><span v-if="grade" class="swatch dot" :class="`grade-${grade}`" :style="{ background: `var(--grade-${grade})` }" aria-hidden="true"></span>{{ name }}</span>
</template>

<style scoped>
.grade-label { white-space: nowrap; }
</style>
