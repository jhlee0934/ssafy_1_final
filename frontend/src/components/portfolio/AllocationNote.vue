<script setup>
import { computed, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { SCREEN_TEXT } from '../../copy.js'
import { useAlertsStore } from '../../stores/alerts.js'
import { usePortfolioStore } from '../../stores/portfolio.js'

// 시장 심리 구간 전환 강조 한 줄(설계 4.8). '자산 배분' 칸을 자산군 트리맵으로 합치면서 이 강조만 트리맵 위로 옮겼다
// (사용자 피드백 2026-12-21: 막대 설명 문구는 두지 않는다)
const store = usePortfolioStore()
const alerts = useAlertsStore()
const route = useRoute()
const router = useRouter()

// 전환 알림이 난 동안 강조한다(설계 4.8). 알림 내역에서 그 알림을 눌러 오면 이미 읽음이라 주소(?from=sentiment&p=id)로도 켠다.
// 주소의 값은 처음 한 번만 담고 주소에서 지운다: 남겨 두면 새로고침해도 강조가 다시 켜진다.
// 담은 값도 다른 포트폴리오를 고르면 버린다(p가 가리킨 포트폴리오에만 해당한다)
const fromAlert = ref(route.query.from === 'sentiment' ? Number(route.query.p) : null)
if (route.query.from !== undefined || route.query.p !== undefined) {
  const { from: _from, p: _p, ...rest } = route.query
  router.replace({ query: rest })
}
watch(() => store.currentId, (id) => { if (id !== fromAlert.value) fromAlert.value = null })
const switched = computed(() => (fromAlert.value !== null && fromAlert.value === store.currentId) || alerts.items.some((a) => a.type === 'sentiment' && !a.read_at))
</script>

<template>
  <p v-if="switched" class="note caption" role="status">{{ SCREEN_TEXT.sentimentSwitched }}</p>
</template>

<style scoped>
/* 심리 구간이 바뀌면 왼쪽 파랑 선과 글자로 알린다(등급 색은 상태 색으로 쓰지 않는다) */
.note { margin: 0; padding-left: var(--space-2); border-left: 3px solid var(--accent); font-weight: 600; color: var(--accent); }
</style>
