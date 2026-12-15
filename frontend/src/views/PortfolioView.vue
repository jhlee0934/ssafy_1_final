<script setup>
import { computed, onMounted, ref } from 'vue'
import { onBeforeRouteLeave } from 'vue-router'
import Disclaimer from '../components/Disclaimer.vue'
import AllocationCheck from '../components/portfolio/AllocationCheck.vue'
import ClusterAllocation from '../components/portfolio/ClusterAllocation.vue'
import HoldingsDrawer from '../components/portfolio/HoldingsDrawer.vue'
import HoldingsTreemap from '../components/portfolio/HoldingsTreemap.vue'
import SentimentStrip from '../components/SentimentStrip.vue'
import PortfolioSwitcher from '../components/portfolio/PortfolioSwitcher.vue'
import ProposalPanel from '../components/portfolio/ProposalPanel.vue'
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
const hasRowErrors = computed(() => Object.keys(store.rowErrors).length > 0)

onMounted(() => store.load())

onBeforeRouteLeave(() => {
  if (store.dirty && !window.confirm('저장하지 않은 변경이 있습니다. 나갈까요?')) return false
})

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
    <p v-if="hasRowErrors" class="form-error" role="alert">
      {{ HOLDINGS_ERROR_NOTE }} <button type="button" class="link inline" @click="drawer.open()">편집 열기</button>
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
          <SummaryBand :result="store.result" :saved="store.savedResult" :profile-name="profileName" />
          <SentimentStrip class="sentiment" />
          <AllocationCheck :result="store.result" />
          <ProposalPanel :result="store.result" :profile-name="profileName" />
          <div class="maps">
            <HoldingsTreemap :result="store.result" />
            <ClusterAllocation :result="store.result" :profile-name="profileName" />
          </div>
          <WarningList :result="store.result" :profile-name="profileName" />
        </div>
        <Disclaimer />
      </template>
    </template>
    <HoldingsDrawer ref="drawer" />
  </section>
</template>

<style scoped>
.actions { display: flex; align-items: center; gap: var(--space-2) 0.75rem; flex-wrap: wrap; }
.small { border: 0; background: none; padding: 0; font: inherit; font-size: var(--fs-sm); cursor: pointer; }
.count { margin-left: 0.375rem; color: var(--text-muted); font-weight: 400; font-variant-numeric: tabular-nums; }
.inline { border: 0; background: none; padding: 0; font: inherit; cursor: pointer; text-decoration: underline; text-underline-offset: 3px; }
.loading { display: grid; grid-template-columns: minmax(0, 7fr) minmax(0, 5fr); gap: 3.5rem; }
.board { display: flex; flex-direction: column; }
/* 비율 점검의 기준이 이 지수로 움직이므로 그 바로 위에 둔다(명세서 3.6) */
.board > .sentiment { padding-top: 1.25rem; }
.board > .card { margin-top: 1.75rem; }
/* 보유 종목 그림(넓게) | 군집별 배분. 둘 다 같은 보유를 다른 눈금으로 본다 */
.maps { display: grid; grid-template-columns: minmax(0, 7fr) minmax(0, 5fr); gap: var(--space-4) 3.5rem; padding: 1.75rem 0; border-bottom: 1px solid var(--border); }
@media (max-width: 48rem) {
  .loading, .maps { grid-template-columns: minmax(0, 1fr); }
}
.csv-errors { margin: 0; padding: var(--space-2) 0.75rem var(--space-2) 2rem; background: var(--danger-bg); color: var(--danger); font-size: var(--fs-sm); }

</style>
