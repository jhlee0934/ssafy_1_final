<script setup>
import { ref, watch } from 'vue'
import { api } from '../../api.js'
import { DIAGNOSIS_LOADING, DIAGNOSIS_TITLE, diagnosisEmptyText, diagnosisSourceText } from '../../copy.js'
import { latest } from '../../portfolio.js'
import { scoped, usePortfolioStore } from '../../stores/portfolio.js'
import AiLines from '../AiLines.vue'
import AiNote from '../AiNote.vue'

// AI 진단 요약(명세서 4.6, 5.3). 서버가 저장본을 진단하므로 편집할 때마다가 아니라 포트폴리오를 바꾸거나 저장했을 때만 받는다.
// 문장이 없어도 칸을 숨기지 않고 까닭을 쓴다(종목 AI 해설과 같은 방식)
const store = usePortfolioStore()
// 'loading' | 응답
const state = ref('loading')
const turn = latest()

watch(() => [store.currentId, store.updatedAt], async ([id]) => {
  const token = turn.next()
  state.value = 'loading'
  try {
    const r = await api(scoped('/portfolio/diagnosis', id))
    if (turn.isLatest(token)) state.value = r
  } catch {
    // 횟수 제한(429)·배치 결과 없음(503)도 칸은 남긴다
    if (turn.isLatest(token)) state.value = { lines: null, reason: 'unavailable' }
  }
}, { immediate: true })
</script>

<template>
  <AiNote :title="DIAGNOSIS_TITLE">
    <AiLines v-if="state === 'loading'" :loading="DIAGNOSIS_LOADING" />
    <AiLines v-else :lines="state.lines" :source="diagnosisSourceText(state, store.dirty)" :empty="diagnosisEmptyText(state.reason)" />
  </AiNote>
</template>
