<script setup>
import { useId } from 'vue'

// AI가 쓴 글을 두는 칸의 공통 틀(명세서 5.5): 화면의 수치와 섞이지 않게 한 단계 밝은 면에 담는다.
// 문장·출처·빈 상태는 안에 두는 AiLines가 그린다
defineProps({ title: { type: String, required: true } })
const id = useId()
</script>

<template>
  <section class="ai-note" :aria-labelledby="id">
    <h2 :id="id">{{ title }}</h2>
    <slot />
  </section>
</template>

<style scoped>
.ai-note { display: flex; flex-direction: column; gap: var(--space-2); min-width: 0; padding: var(--space-3); background: var(--background); border: 1px solid var(--border-subtle); border-radius: var(--radius-md); }
.ai-note h2 { margin: 0; }
</style>
