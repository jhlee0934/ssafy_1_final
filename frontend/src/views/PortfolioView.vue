<script setup>
import { computed, onMounted, ref } from 'vue'
import { onBeforeRouteLeave } from 'vue-router'
import Disclaimer from '../components/Disclaimer.vue'
import CheckupCard from '../components/portfolio/CheckupCard.vue'
import DiagnosisBars from '../components/portfolio/DiagnosisBars.vue'
import HoldingsEditor from '../components/portfolio/HoldingsEditor.vue'
import PortfolioSwitcher from '../components/portfolio/PortfolioSwitcher.vue'
import ProposalPanel from '../components/portfolio/ProposalPanel.vue'
import RiskTreemap from '../components/portfolio/RiskTreemap.vue'
import SummaryBand from '../components/portfolio/SummaryBand.vue'
import WarningList from '../components/portfolio/WarningList.vue'
import { PROFILES } from '../copy.js'
import { CSV_TEMPLATE } from '../portfolio.js'
import { useAuthStore } from '../stores/auth.js'
import { usePortfolioStore } from '../stores/portfolio.js'

const store = usePortfolioStore()
const auth = useAuthStore()
const profileName = computed(() => (PROFILES.find((p) => p.value === auth.user?.risk_profile) ?? PROFILES[1]).name)
const csvErrors = ref([])
const csvInput = ref(null)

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
        <p class="muted">종목을 넣고 빼면 예상 변동성이 바로 다시 계산됩니다. 저장해야 다음에도 남습니다.</p>
      </div>
      <div class="actions">
        <span v-if="store.dirty" class="unsaved" role="status">저장하지 않은 변경</span>
        <RouterLink class="button secondary" to="/portfolio/performance">성과 보기</RouterLink>
        <button type="button" class="button secondary" @click="csvInput.click()">CSV 올리기</button>
        <input ref="csvInput" type="file" accept=".csv,text/csv" hidden @change="onCsv" />
        <button type="button" class="button secondary" @click="downloadTemplate">템플릿 받기</button>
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

    <p v-if="store.loading" class="muted">불러오는 중…</p>
    <template v-else>
      <p v-if="!store.rows.length" class="empty">검색으로 종목을 더하거나 CSV를 올려 주세요.</p>
      <template v-if="store.result">
        <CheckupCard :result="store.result" />
        <SummaryBand :result="store.result" :saved="store.savedResult" />
        <WarningList :result="store.result" :profile-name="profileName" />
        <RiskTreemap :result="store.result" />
        <DiagnosisBars :result="store.result" :profile-name="profileName" />
        <ProposalPanel :result="store.result" :profile-name="profileName" />
      </template>
      <HoldingsEditor />
      <Disclaimer v-if="store.result" />
    </template>
  </section>
</template>

<style scoped>
.actions { display: flex; align-items: center; gap: 0.5rem; flex-wrap: wrap; }
.unsaved { font-size: 0.85rem; color: var(--grade-4); font-weight: 600; }
.csv-errors { margin: 0; padding: 0.6rem 0.75rem 0.6rem 2rem; border-radius: 6px; background: var(--danger-bg); color: var(--grade-5); font-size: 0.85rem; }
.empty { margin: 0; padding: 1rem; border: 1px dashed var(--border); border-radius: var(--radius); color: var(--text-muted); text-align: center; }
</style>
