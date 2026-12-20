<script setup>
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { onBeforeRouteLeave } from 'vue-router'
import Disclaimer from '../components/Disclaimer.vue'
import AllocationCheck from '../components/portfolio/AllocationCheck.vue'
import ClusterAllocation from '../components/portfolio/ClusterAllocation.vue'
import HoldingsDrawer from '../components/portfolio/HoldingsDrawer.vue'
import HoldingsTreemap from '../components/portfolio/HoldingsTreemap.vue'
import SentimentStrip from '../components/SentimentStrip.vue'
import PortfolioSwitcher from '../components/portfolio/PortfolioSwitcher.vue'
import LeaveDialog from '../components/portfolio/LeaveDialog.vue'
import { confirmLeave } from '../leave.js'
import ProposalPanel from '../components/portfolio/ProposalPanel.vue'
import RiskDetails from '../components/portfolio/RiskDetails.vue'
import StatusLine from '../components/portfolio/StatusLine.vue'
import SummaryBand from '../components/portfolio/SummaryBand.vue'
import WarningList from '../components/portfolio/WarningList.vue'
import { SCREEN_TEXT, HOLDINGS_ERROR_NOTE, LOADING, PORTFOLIO_EMPTY, PROFILES } from '../copy.js'
import { CSV_TEMPLATE } from '../portfolio.js'
import { useAuthStore } from '../stores/auth.js'
import { usePortfolioStore } from '../stores/portfolio.js'

const store = usePortfolioStore()
const auth = useAuthStore()
const profileName = computed(() => (PROFILES.find((p) => p.value === auth.user?.risk_profile) ?? PROFILES[1]).name)
const csvErrors = ref([])
const csvInput = ref(null)
const drawer = ref(null)
const errorKeys = computed(() => Object.keys(store.rowErrors))
// 오류 행이 새로 생기면 서랍을 열어 그 행의 수량 칸으로 옮긴다(사용자 피드백 2026-12-15). evaluateNow는 평가마다
// rowErrors를 새 객체로 넣으므로 이전에 없던 키만 본다. 같은 오류로 서랍을 닫았으면 아래 안내 줄로 남기고 다시 열지 않는다.
// 서랍에서 입력하는 중에는 초점을 빼앗지 않도록 닫혀 있을 때만 연다
watch(() => store.rowErrors, (errors, prev) => {
  const key = Object.keys(errors).find((k) => !(k in (prev ?? {})))
  if (key && drawer.value && !drawer.value.opened) drawer.value.open(key)
}, { flush: 'post' })

onMounted(async () => {
  // 종목 화면 '넣어 보기'로 왔으면 그 행의 수량 칸을 연다. 이미 있던 종목은 행 오류가 나지 않아 아래 watch로는 열리지 않는다
  const key = await store.load()
  if (key) drawer.value?.open(key)
})

onBeforeRouteLeave(() => confirmLeave(store))
// 새로고침·탭 닫기는 브라우저가 정한 문구의 확인 창만 띄울 수 있다
const onUnload = (e) => {
  if (!store.dirty) return
  e.preventDefault()
  // 옛 Chrome·Safari는 preventDefault만으로는 창을 띄우지 않는다
  e.returnValue = ''
}
onMounted(() => window.addEventListener('beforeunload', onUnload))
onBeforeUnmount(() => window.removeEventListener('beforeunload', onUnload))

async function onCsv(e) {
  const file = e.target.files?.[0]
  e.target.value = ''
  if (!file) return
  csvErrors.value = []
  try {
    const errors = await store.importCsv(file)
    csvErrors.value = errors.map((x) => `줄 ${x.line}: ${x.message}`)
  } catch (err) {
    csvErrors.value = [err.fields?.file?.[0] ?? err.detail]
  }
}

function downloadTemplate() {
  // 엑셀이 한글을 깨지 않게 BOM을 붙인다
  const url = URL.createObjectURL(new Blob(['﻿' + CSV_TEMPLATE], { type: 'text/csv' }))
  const a = Object.assign(document.createElement('a'), { href: url, download: 'portfolio-template.csv' })
  a.click()
  URL.revokeObjectURL(url)
}
</script>

<template>
  <section class="page">
    <header class="page-head">
      <div>
        <h1>포트폴리오</h1>
        <p class="caption">{{ SCREEN_TEXT.portfolioLead }}</p>
      </div>
      <div class="actions">
        <span v-if="store.dirty" class="chip" role="status">저장하지 않은 변경</span>
        <button type="button" class="link small" @click="downloadTemplate">템플릿 받기</button>
        <button type="button" class="button secondary" @click="csvInput.click()">CSV 올리기</button>
        <input ref="csvInput" type="file" accept=".csv,text/csv" hidden @change="onCsv" />
        <button type="button" class="button secondary" aria-haspopup="dialog" @click="drawer.open()">
          보유 종목 편집 <span class="count">{{ store.rows.length }}</span>
        </button>
        <button type="button" class="button" :disabled="!store.dirty || !store.canSave || store.saving" @click="store.save()">
          {{ store.saving ? '저장 중' : '저장' }}
        </button>
      </div>
    </header>

    <PortfolioSwitcher />

    <p v-if="store.error" class="form-error" role="alert">{{ store.error }}</p>
    <ul v-if="csvErrors.length" class="csv-errors" role="alert">
      <li v-for="m in csvErrors" :key="m">{{ m }}</li>
    </ul>
    <!-- 서랍을 오류가 남은 채 닫으면 저장 단추가 꺼진 이유를 여기서 밝힌다 -->
    <p v-if="errorKeys.length && !drawer?.opened" class="form-error" role="alert">
      {{ HOLDINGS_ERROR_NOTE }} <button type="button" class="link inline" @click="drawer.open(errorKeys[0])">편집 열기</button>
    </p>

    <!-- 불러오는 동안 주인공 숫자와 지표 자리를 그대로 잡아 둔다 -->
    <div v-if="store.loading" class="loading" aria-busy="true">
      <p class="sr-only" role="status">{{ LOADING }}</p>
      <div><span class="skeleton" style="width: 10rem; height: 1rem"></span><span class="skeleton" style="width: 16rem; height: 3.25rem; margin-top: 0.5rem"></span></div>
      <span class="skeleton" style="height: 9rem"></span>
    </div>
    <template v-else>
      <p v-if="!store.rows.length" class="empty">
        {{ PORTFOLIO_EMPTY }} <button type="button" class="link inline" @click="drawer.open()">보유 종목 편집 열기</button>
      </p>
      <template v-if="store.result">
        <div class="board">
          <StatusLine :result="store.result" :profile-name="profileName" />
          <SummaryBand :result="store.result" :saved="store.savedResult" :profile-name="profileName" />
          <AllocationCheck :result="store.result" />
          <ProposalPanel :result="store.result" :profile-name="profileName" />
          <WarningList :result="store.result" :profile-name="profileName" />
          <div class="map"><HoldingsTreemap :result="store.result" /></div>
          <!-- 보조 지표와 근거는 기본 접힘(설계 2026-12-20). 열림 상태는 저장하지 않는다 -->
          <details class="more">
            <summary>자세한 위험 분석</summary>
            <SentimentStrip class="sentiment" />
            <div class="more-grid">
              <RiskDetails :result="store.result" :saved="store.savedResult" />
              <ClusterAllocation :result="store.result" :profile-name="profileName" />
            </div>
          </details>
        </div>
        <Disclaimer />
      </template>
    </template>
    <HoldingsDrawer ref="drawer" />
    <LeaveDialog />
  </section>
</template>

<style scoped>
.actions { display: flex; align-items: center; gap: var(--space-2) 0.75rem; flex-wrap: wrap; }
.small { border: 0; background: none; padding: 0; font: inherit; font-size: var(--fs-sm); cursor: pointer; }
.count { margin-left: 0.375rem; color: var(--text-muted); font-weight: 400; font-variant-numeric: tabular-nums; }
.inline { border: 0; background: none; padding: 0; font: inherit; cursor: pointer; text-decoration: underline; text-underline-offset: 3px; }
.loading { display: grid; grid-template-columns: minmax(0, 7fr) minmax(0, 5fr); gap: 3.5rem; }
.board { display: flex; flex-direction: column; }
.board > .card { margin-top: 1.75rem; }
.map { padding: 1.75rem 0; border-bottom: 1px solid var(--border); }
.more { border-bottom: 1px solid var(--border); }
.more > summary { padding: 1.25rem 0; font-weight: 600; cursor: pointer; }
.more > .sentiment { padding-bottom: 1.25rem; }
/* 평가액 범위·분산 지표 | 군집별 배분 */
.more-grid { display: grid; grid-template-columns: minmax(0, 7fr) minmax(0, 5fr); gap: var(--space-4) 3.5rem; padding-bottom: 1.75rem; }
@media (max-width: 48rem) {
  .loading, .more-grid { grid-template-columns: minmax(0, 1fr); }
}
.csv-errors { margin: 0; padding: var(--space-2) 0.75rem var(--space-2) 2rem; background: var(--danger-bg); color: var(--danger); font-size: var(--fs-sm); }

</style>
