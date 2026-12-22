<script setup>
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { RouterLink, onBeforeRouteLeave } from 'vue-router'
import Disclaimer from '../components/Disclaimer.vue'
import Icon from '../components/Icon.vue'
import ClusterAllocation from '../components/portfolio/ClusterAllocation.vue'
import HoldingsDrawer from '../components/portfolio/HoldingsDrawer.vue'
import HoldingsTreemap from '../components/portfolio/HoldingsTreemap.vue'
import SentimentStrip from '../components/SentimentStrip.vue'
import PortfolioSwitcher from '../components/portfolio/PortfolioSwitcher.vue'
import LeaveDialog from '../components/portfolio/LeaveDialog.vue'
import { confirmLeave } from '../leave.js'
import ProposalPanel from '../components/portfolio/ProposalPanel.vue'
import RiskDetails from '../components/portfolio/RiskDetails.vue'
import SummaryBand from '../components/portfolio/SummaryBand.vue'
import { SCREEN_TEXT, HOLDINGS_ERROR_NOTE, LOADING, PERF_LINK, PORTFOLIO_EMPTY, PROFILES } from '../copy.js'
import { CSV_TEMPLATE } from '../portfolio.js'
import { useAuthStore } from '../stores/auth.js'
import { usePortfolioStore } from '../stores/portfolio.js'

const store = usePortfolioStore()
const auth = useAuthStore()
const profileName = computed(() => (PROFILES.find((p) => p.value === auth.user?.risk_profile) ?? PROFILES[1]).name)
const csvErrors = ref([])
const csvInput = ref(null)
const drawer = ref(null)
// 트리맵 수량 입력 창에서 고치는 행의 오류는 그 창이 보여 주므로 서랍 열기·안내 줄에서 뺀다
const errorKeys = computed(() => Object.keys(store.rowErrors).filter((k) => k !== store.inlineKey))
// 오류 행이 새로 생기면 서랍을 열어 그 행의 수량 칸으로 옮긴다(사용자 피드백 2026-12-15). evaluateNow는 평가마다
// rowErrors를 새 객체로 넣으므로 이전에 없던 키만 본다. 같은 오류로 서랍을 닫았으면 아래 안내 줄로 남기고 다시 열지 않는다.
// 서랍에서 입력하는 중에는 초점을 빼앗지 않도록 닫혀 있을 때만 연다
watch(() => store.rowErrors, (errors, prev) => {
  const key = Object.keys(errors).find((k) => !(k in (prev ?? {})) && k !== store.inlineKey)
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
// 전환 알림 강조는 눌러 온 그 방문에만 켠다. 다른 화면에 다녀오면 꺼진다
onBeforeUnmount(() => { store.fromSentimentId = null })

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
        <!-- 임시: 머리 띠에서 '성과'가 빠져 여기서 간다. 포트폴리오 탭 개편(다음 카드)이 성과 토글을 넣으면 지운다 -->
        <p class="caption"><RouterLink to="/portfolio/performance" class="link">{{ PERF_LINK }}</RouterLink></p>
      </div>
      <div class="actions">
        <span v-if="store.dirty" class="chip" role="status">저장하지 않은 변경</span>
        <button type="button" class="button secondary icon" aria-label="CSV 템플릿 받기" title="CSV 템플릿 받기" @click="downloadTemplate"><Icon name="download" /></button>
        <button type="button" class="button secondary icon" aria-label="CSV 올리기" title="CSV 올리기" @click="csvInput.click()"><Icon name="upload" /></button>
        <input ref="csvInput" type="file" accept=".csv,text/csv" hidden @change="onCsv" />
        <!-- 종목 수는 단추 이름에 넣지 않고 보이는 숫자로만 둔다: 이름이 숫자마다 바뀌면 낭독기가 다른 단추로 읽는다 -->
        <button type="button" class="button secondary icon wide" aria-label="보유 종목 편집" title="보유 종목 편집" aria-haspopup="dialog" @click="drawer.open()">
          <Icon name="edit" /><span class="count" aria-hidden="true">{{ store.rows.length }}</span>
        </button>
        <button type="button" class="button icon" :aria-label="store.saving ? '저장 중' : '저장'" :title="store.saving ? '저장 중' : '저장'"
          :disabled="!store.dirty || !store.canSave || store.saving" @click="store.save()"><Icon name="save" /></button>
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
      <!-- 종목이 없어도 성향 기준 비율의 빈 자산군 칸을 보여 준다(사용자 피드백 2026-12-21) -->
      <div v-if="!store.rows.length" class="map"><HoldingsTreemap :result="null" :profile-name="profileName" /></div>
      <!-- 마지막 종목을 지운 뒤 디바운스 재계산 전까지 옛 결과가 빈 트리맵과 함께 그려지지 않게 행 유무도 본다(MR !107 리뷰) -->
      <template v-if="store.result && store.rows.length">
        <div class="board">
          <SummaryBand :result="store.result" :saved="store.savedResult" :profile-name="profileName" />
          <!-- 점검 항목은 따로 칸을 두지 않고 트리맵 칸·예상 변동성 옆 느낌표로 붙인다(사용자 피드백 2026-12-21) -->
          <div class="map"><HoldingsTreemap :result="store.result" :profile-name="profileName" /></div>
          <!-- 조정안은 트리맵이 조정 뒤 모습으로 보이고, 덜기·채우기 같은 상세는 그 아래에 접어 둔다(사용자 피드백 2026-12-21) -->
          <ProposalPanel :result="store.result" :profile-name="profileName" />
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
.count { color: var(--text-muted); font-weight: 400; font-variant-numeric: tabular-nums; }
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
