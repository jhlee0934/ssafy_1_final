<script setup>
import { computed } from 'vue'
import { SCREEN_TEXT } from '../../copy.js'
import { useAlertsStore } from '../../stores/alerts.js'
import { usePortfolioStore } from '../../stores/portfolio.js'

// 시장 심리 구간 전환 강조 한 줄(설계 4.8). '자산 배분' 칸을 자산군 트리맵으로 합치면서 이 강조만 트리맵 위로 옮겼다
// (사용자 피드백 2026-12-21: 막대 설명 문구는 두지 않는다)
const store = usePortfolioStore()
const alerts = useAlertsStore()

// 전환 알림이 난 동안 강조한다(설계 4.8). 알림 서랍에서 그 알림을 눌러 오면 이미 읽음이라 스토어의 표시(fromSentimentId)로도 켠다.
// 이 컴포넌트는 다시 받는 동안 내려갔다 다시 뜨므로 표시를 여기 두지 않는다
const switched = computed(() => (store.fromSentimentId !== null && store.fromSentimentId === store.currentId) || alerts.items.some((a) => a.type === 'sentiment' && !a.read_at))
</script>

<template>
  <p v-if="switched" class="note caption" role="status">{{ SCREEN_TEXT.sentimentSwitched }}</p>
</template>

<style scoped>
/* 심리 구간이 바뀌면 왼쪽 파랑 선과 글자로 알린다(등급 색은 상태 색으로 쓰지 않는다) */
.note { margin: 0; padding-left: var(--space-2); border-left: 3px solid var(--accent); font-weight: 600; color: var(--accent); }
</style>
