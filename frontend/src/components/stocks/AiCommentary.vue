<script setup>
import { ref, watch } from 'vue'
import { api } from '../../api.js'
import { COMMENTARY_LOADING, COMMENTARY_TITLE, commentaryEmptyText, commentarySourceText } from '../../copy.js'
import { latest } from '../../portfolio.js'

// AI 해설(명세서 4.3 commentary, 5.4). 문장이 없어도 칸을 숨기지 않고 까닭을 쓴다(뉴스 AI 요약 칸과 같은 방식).
// 문장은 서버가 금지어를 거른 채 주므로 BANNED_WORDS를 다시 대지 않는다(명세서 5.5)
const props = defineProps({
  market: { type: String, required: true },
  symbol: { type: String, required: true },
})
// 'loading' | 응답
const state = ref('loading')
const turn = latest()

watch(() => [props.market, props.symbol], async ([market, symbol]) => {
  const token = turn.next()
  state.value = 'loading'
  try {
    const r = await api(`/instruments/${market}/${encodeURIComponent(symbol)}/commentary`)
    if (turn.isLatest(token)) state.value = r
  } catch {
    // 횟수 제한(429)·서버 오류도 칸은 남기고 '만들 수 없음'으로 쓴다
    if (turn.isLatest(token)) state.value = { lines: null, reason: 'unavailable' }
  }
}, { immediate: true })
</script>

<template>
  <section class="ai" aria-labelledby="commentary-title">
    <h2 id="commentary-title">{{ COMMENTARY_TITLE }}</h2>
    <p v-if="state === 'loading'" class="note" role="status">{{ COMMENTARY_LOADING }}</p>
    <template v-else-if="state?.lines?.length">
      <ul class="text">
        <li v-for="(line, n) in state.lines" :key="n">{{ line }}</li>
      </ul>
      <p class="note">{{ commentarySourceText(state) }}</p>
    </template>
    <p v-else class="note">{{ commentaryEmptyText(state) }}</p>
  </section>
</template>

<style scoped>
.ai h2 { margin: 0 0 var(--space-1); }
.text { margin: 0; padding-left: 1.1rem; line-height: 1.6; }
.note { margin: var(--space-1) 0 0; font-size: var(--fs-sm); color: var(--text-muted); }
</style>
