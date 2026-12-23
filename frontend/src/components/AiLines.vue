<script setup>
import { AI_SOURCE_BADGE, numberParts } from '../copy.js'

// AI 문장 목록. 숫자를 굵게 짚어 훑어 읽을 수 있게 하고, 무엇을 근거로 했는지는 '출처' 꼬리표로 문장과 가른다.
// 문장이 없으면 칸을 비우지 않고 까닭(empty)을 쓴다
defineProps({
  lines: { type: Array, default: null },
  // 만드는 중이면 그동안 보일 문장, 아니면 빈 값
  loading: { type: String, default: '' },
  empty: { type: String, default: '' },
  source: { type: String, default: '' },
})
</script>

<template>
  <div v-if="loading" class="wait" aria-busy="true">
    <p class="note" role="status">{{ loading }}</p>
    <span class="skeleton"></span><span class="skeleton short"></span>
  </div>
  <div v-else-if="lines?.length" class="lines">
    <ul>
      <li v-for="(line, n) in lines" :key="n"><template v-for="(p, i) in numberParts(line)" :key="i"><strong v-if="p.num">{{ p.text }}</strong><template v-else>{{ p.text }}</template></template></li>
    </ul>
    <p v-if="source" class="note source"><span class="chip">{{ AI_SOURCE_BADGE }}</span><span>{{ source }}</span></p>
    <slot />
  </div>
  <p v-else class="note none">{{ empty }}</p>
</template>

<style scoped>
.lines, .wait { display: flex; flex-direction: column; gap: var(--space-2); min-width: 0; }
ul { display: flex; flex-direction: column; gap: 0.375rem; margin: 0; padding-left: 1.1rem; line-height: 1.6; }
li { text-wrap: pretty; }
li::marker { color: var(--text-muted); }
strong { font-weight: 700; font-variant-numeric: tabular-nums; }
.note { margin: 0; font-size: var(--fs-sm); color: var(--text-muted); }
.source { display: flex; align-items: baseline; gap: var(--space-2); }
.source .chip { flex: none; }
.none { padding: 0.625rem 0.75rem; border: 1px dashed var(--border-control); border-radius: var(--radius-sm); }
.wait .skeleton { height: 0.875rem; }
.wait .short { width: 60%; }
</style>
