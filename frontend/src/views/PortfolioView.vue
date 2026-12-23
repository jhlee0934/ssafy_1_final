<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { onBeforeRouteLeave, useRoute, useRouter } from 'vue-router'
import Disclaimer from '../components/Disclaimer.vue'
import Icon from '../components/Icon.vue'
import PerformancePanel from '../components/performance/PerformancePanel.vue'
import PerformanceSummary from '../components/performance/PerformanceSummary.vue'
import VolatilityState from '../components/performance/VolatilityState.vue'
import ClusterAllocation from '../components/portfolio/ClusterAllocation.vue'
import DiagnosisNote from '../components/portfolio/DiagnosisNote.vue'
import BuilderStage from '../components/portfolio/BuilderStage.vue'
import SeedSetupBar from '../components/portfolio/SeedSetupBar.vue'
import HoldingsDrawer from '../components/portfolio/HoldingsDrawer.vue'
import HoldingsTreemap from '../components/portfolio/HoldingsTreemap.vue'
import SmoothFold from '../components/SmoothFold.vue'
import SentimentStrip from '../components/SentimentStrip.vue'
import PortfolioAlerts from '../components/portfolio/PortfolioAlerts.vue'
import PortfolioSwitcher from '../components/portfolio/PortfolioSwitcher.vue'
import { confirmBuilderLeave, confirmLeave, guardUnload } from '../leave.js'
import ProposalCompare from '../components/portfolio/ProposalCompare.vue'
import ProposalPanel from '../components/portfolio/ProposalPanel.vue'
import RiskDetails from '../components/portfolio/RiskDetails.vue'
import SummaryBand from '../components/portfolio/SummaryBand.vue'
import { SCREEN_TEXT, HOLDINGS_ERROR_NOTE, LOADING, NEW_MONEY_TEXT, PORTFOLIO_EMPTY, PROFILES, SAVED_BASIS_SHORT, savedBasisText } from '../copy.js'
import { CSV_TEMPLATE, portfolioCsv, rowChanges, toRow } from '../portfolio.js'
import { useAuthStore } from '../stores/auth.js'
import { useBuilderStore } from '../stores/builder.js'
import { usePortfolioStore } from '../stores/portfolio.js'
import { usePerformance } from '../usePerformance.js'

const store = usePortfolioStore()
const auth = useAuthStore()
const builder = useBuilderStore()
const profileName = computed(() => (PROFILES.find((p) => p.value === auth.user?.risk_profile) ?? PROFILES[1]).name)
const route = useRoute()
const router = useRouter()
// 처음 받기가 끝나기 전에는 스토어에 앞 방문의 값이나 빈 값이 있다. 그때 AI 진단·성과를 부르면 다른 포트폴리오로 한 번 더 나간다
const ready = ref(false)
const loading = computed(() => !ready.value || store.loading)
// 고른 보기는 주소에 둔다(명세서 5.2). 뒤로 가기와 옛 성과 주소가 그대로 통한다
const isPerf = computed(() => route.params.view === 'performance')
const perf = usePerformance(store, computed(() => isPerf.value && !loading.value))
// 막대로 견줄 수 있을 때만 값이 있다: 이틀치 이상이고 목표 변동성이 계산됐을 때
const perfVol = computed(() => (!perf.perfError && perf.perf?.target_sigma ? perf.perf.summary?.portfolio.volatility ?? null : null))
const show = (view) => router.push(view === 'perf' ? '/portfolio/performance' : '/portfolio')
// 단가·손절선만 고쳐도 저장하지 않은 변경이므로 수량만 세지 않는다
const changeCount = computed(() => {
  const { added, fields, removed } = rowChanges(store.rows, store.saved)
  return added.size + Object.keys(fields).length + removed.length
})
const hasMap = computed(() => !!store.result && store.rows.length > 0)
// 조정안을 부른 동안은 내 포트폴리오와 조정안을 나란히 보인다(명세서 5.3의 4번)
const comparing = computed(() => hasMap.value && !building.value && !isPerf.value && !!store.proposal)
const proposalSplit = ref(false)
watch(() => !!store.proposal, () => { proposalSplit.value = false })
// 처음 구성(명세서 5.3): 저장본도 편집 표도 빈 포트폴리오에서만 보인다. 직접 입력·CSV로 표에 행이 생기면 평소 화면이 되고,
// 그 행을 지우면 하던 구성으로 돌아온다. 받기에 실패해 표가 비어 보이는 때에는 띄우지 않는다.
// 서랍에서 더하고 수량을 아직 넣지 않은 행만 있으면 그릴 것이 없으므로 서랍 뒤에 보이던 판을 그대로 둔다
const isEmpty = computed(() => store.blank && !store.error)
// 첫 수량을 넣고 계산을 기다리는 동안에도 판이 사라지지 않게 빈 자산군 칸을 둔다. 계산하지 못한 까닭이 있으면 그 안내만 보인다
const waiting = computed(() => !store.result && !store.error && !Object.values(store.rowErrors).some((e) => Object.keys(e).some((f) => f !== 'quantity')))
// 추가 투자(builder.held)도 같은 판에서 한다. 표를 고치기 시작하면 담던 것이 옛 표 위의 것이 되므로 평소 화면으로 돌아간다
// 빈 칸을 채우러 가는 중(builder.back)에는 평소 트리맵 그대로다
const building = computed(() => !builder.back && (builder.held ? !store.dirty : isEmpty.value) && builder.isFor(store.rowsId))
const startBuilder = (seedKrw) => builder.start({ seedKrw, ratios: auth.user?.allocation ?? { stock: 55, bond: 30, cash: 15 }, portfolioId: store.rowsId })

// 알림 띠를 누르면 트리맵으로 간다. 점검일·심리 전환은 조정안도 부른다('조정안 보기' 단추와 같은 일)
async function onAlert(type) {
  if (isPerf.value) await show('treemap')
  if (type !== 'urgent' && hasMap.value && !building.value && !store.proposal && !store.proposing && !store.evaluating) store.propose()
  await nextTick()
  document.getElementById('holdings-map-title')?.focus()
}

// 빈 칸 자리를 넘기면 App.vue의 SpaceWarpOverlay가 그 칸을 화면 전체로 펴고 종목 지도로 옮긴다
// sky: 그 칸에 비치던 하늘의 시선, to: 지도 하늘의 시선(종목 탭이 채운다), open: 덮개가 걷히기 시작했다
const onExplore = ({ left, top, width, height, sky = null }) => { builder.warp = { left, top, width, height, sky, to: null, open: false } }
// 평소 트리맵의 빈 칸도 같은 전환으로 간다. 편집 표를 맡기고 떠나므로 저장을 묻지 않는다(아래 onBeforeRouteLeave)
async function onSlot(at) {
  if (await store.openSlot()) {
    builder.prefetchTree()
    onExplore(at)
  } else store.error ??= NEW_MONEY_TEXT.stale
}
// 지도 트리를 미리 받아 두어 덮개가 걷힐 때 지도가 이미 그려져 있게 한다
watch(building, (on) => { if (on) builder.prefetchTree() }, { immediate: true })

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
  await store.takeSlot()
  ready.value = true
  if (key) drawer.value?.open(key)
})

// 구성 판이 보이는 동안 표에 남을 수 있는 것은 수량 없는 행뿐이라 구성만 묻는다. 표까지 물으면 주식 칸을 누른 전환 도중에 창이 뜬다
onBeforeRouteLeave((to) => (building.value ? confirmBuilderLeave(builder, to) : (builder.back && to.query.mode === 'builder') || confirmLeave(store)))
guardUnload(() => store.dirty || store.proposalHasEdits || building.value)
// 눌러 온 알림은 그 방문에만 띠 위에 남긴다. 다른 화면에 다녀오면 내린다
onBeforeUnmount(() => { store.pickedAlertId = null })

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

// CSV 받기: 템플릿과 내 포트폴리오 중에서 고른다. 내보낼 자산이 없으면 고를 것이 없어 바로 템플릿을 받는다.
// 저장하지 않은 변경과 만들던 처음 구성도 화면에 보이는 그대로 내보낸다
const myCsv = computed(() => portfolioCsv(building.value ? builder.items.map(toRow) : store.rows))
const csvMenu = ref(false)
const csvRoot = ref(null)
async function onDownload() {
  if (!myCsv.value) return download(CSV_TEMPLATE, 'portfolio-template.csv')
  csvMenu.value = !csvMenu.value
  await nextTick()
  csvRoot.value?.querySelector('.csv-menu button')?.focus()
}
function pickCsv(mine) {
  closeCsv()
  if (mine) download(myCsv.value, 'my-portfolio.csv')
  else download(CSV_TEMPLATE, 'portfolio-template.csv')
}
function closeCsv() {
  csvMenu.value = false
  csvRoot.value?.querySelector('button')?.focus()
}
const onCsvOutside = (e) => { if (!csvRoot.value?.contains(e.target)) csvMenu.value = false }
onMounted(() => document.addEventListener('pointerdown', onCsvOutside))
onBeforeUnmount(() => document.removeEventListener('pointerdown', onCsvOutside))

function download(text, name) {
  // 엑셀이 한글을 깨지 않게 BOM을 붙인다
  const url = URL.createObjectURL(new Blob(['﻿' + text], { type: 'text/csv' }))
  const a = Object.assign(document.createElement('a'), { href: url, download: name })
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
        <span v-if="store.dirty" class="chip" role="status">저장하지 않은 변경 {{ changeCount }}</span>
        <span ref="csvRoot" class="csv" @keydown.esc="closeCsv">
          <button type="button" class="button secondary icon" aria-label="CSV 받기" title="CSV 받기" :aria-expanded="myCsv ? csvMenu : undefined" @click="onDownload"><Icon name="download" /></button>
          <span v-if="csvMenu && myCsv" class="csv-menu" role="group" aria-label="받을 CSV 고르기">
            <button type="button" @click="pickCsv(false)">템플릿</button>
            <button type="button" @click="pickCsv(true)">내 포트폴리오</button>
          </span>
        </span>
        <button type="button" class="button secondary icon" aria-label="CSV 올리기" title="CSV 올리기" @click="csvInput.click()"><Icon name="upload" /></button>
        <input ref="csvInput" type="file" accept=".csv,text/csv" hidden @change="onCsv" />
        <!-- 종목 수는 단추 이름에 넣지 않고 보이는 숫자로만 둔다: 이름이 숫자마다 바뀌면 낭독기가 다른 단추로 읽는다 -->
        <button type="button" class="button secondary icon wide" aria-label="보유 종목 편집" title="보유 종목 편집" aria-haspopup="dialog" @click="drawer.open()">
          <Icon name="edit" /><span class="count" aria-hidden="true">{{ store.rows.length }}</span>
        </button>
        <!-- 저장은 트리맵 위 되돌리기 옆에 있다(사용자 피드백 2026-12-23). 트리맵이 없으면(마지막 종목을 지움, 평가 실패) 그 줄도 없어 여기에 둔다 -->
        <button v-if="store.dirty && !hasMap && !isPerf" type="button" class="button icon" :aria-label="store.saving ? '저장 중' : '저장'" :title="store.saving ? '저장 중' : '저장'"
          :disabled="!store.canSave || store.saving" @click="store.save()"><Icon name="save" /></button>
      </div>
    </header>

    <div class="strip">
      <PortfolioSwitcher :profile-name="profileName" />
      <div class="switch">
        <span v-if="store.dirty && !isPerf" class="caption">{{ SAVED_BASIS_SHORT }}</span>
        <div v-slide class="seg" role="group" aria-label="보기">
          <button type="button" :aria-pressed="!isPerf" @click="show('treemap')">트리맵</button>
          <button type="button" :aria-pressed="isPerf" @click="show('perf')">성과</button>
        </div>
      </div>
    </div>

    <p v-if="store.error" class="form-error" role="alert">{{ store.error }}</p>
    <ul v-if="csvErrors.length" class="csv-errors" role="alert">
      <li v-for="m in csvErrors" :key="m">{{ m }}</li>
    </ul>
    <!-- 서랍을 오류가 남은 채 닫으면 저장 단추가 꺼진 이유를 여기서 밝힌다 -->
    <p v-if="errorKeys.length && !drawer?.opened" class="form-error" role="alert">
      {{ HOLDINGS_ERROR_NOTE }} <button type="button" class="link inline" @click="drawer.open(errorKeys[0])">편집 열기</button>
    </p>

    <PortfolioAlerts v-if="!loading" @go="onAlert" />

    <div v-if="store.dirty && isPerf" class="notice basis" role="status">
      <span>{{ savedBasisText(changeCount) }}</span>
      <span class="acts">
        <button type="button" class="button small" :disabled="!store.canSave || store.saving" @click="store.save()">{{ store.saving ? '저장 중' : '저장' }}</button>
        <button type="button" class="button secondary small" @click="show('treemap')">트리맵에서 변경 보기</button>
      </span>
    </div>

    <!-- 불러오는 동안 두 칸의 자리를 그대로 잡아 둔다 -->
    <div v-if="loading" class="board" aria-busy="true">
      <p class="sr-only" role="status">{{ LOADING }}</p>
      <div class="side wait"><span class="skeleton" style="width: 16rem; max-width: 100%; height: 3.25rem"></span><span class="skeleton" style="height: 9rem"></span></div>
      <div class="left"><span class="skeleton" style="height: 26rem"></span></div>
    </div>
    <!-- 좁은 화면은 요약 → 트리맵 → AI 진단 요약 순서다(명세서 5.3): AI 글이 길어 앞에 두면 트리맵이 첫 화면 밖으로 밀린다.
         넓은 화면에서는 격자로 오른쪽에 놓는다 -->
    <div v-else class="board" :class="{ perf: isPerf, solo: (isEmpty || building) && !isPerf, comparing }">
      <aside v-if="!(isEmpty || building) || isPerf" class="side" :aria-label="isPerf ? 'AI 성과 요약과 변동성 관리 상태' : '요약과 AI 진단 요약'">
        <SummaryBand v-if="!isPerf && hasMap" :result="store.result" :saved="store.savedResult" :after="store.proposalEdited ? store.proposalEval : store.proposal?.after" :profile-name="profileName" />
        <!-- 성과를 보고 돌아와도 진단을 다시 받지 않게 살려 둔다. 성과 주소로 바로 오면 만들지 않아 부르지도 않는다 -->
        <KeepAlive><DiagnosisNote v-if="!isPerf" /></KeepAlive>
        <template v-if="isPerf">
          <PerformanceSummary :p="perf" />
          <VolatilityState v-if="perfVol !== null" :volatility="perfVol" :target="perf.perf.target_sigma" :profile-name="profileName" />
        </template>
      </aside>
      <div class="left">
        <PerformancePanel v-if="isPerf" :p="perf" />
        <template v-else>
          <BuilderStage v-if="building" :profile-name="profileName" @explore="onExplore" />
          <SeedSetupBar v-else-if="isEmpty" :busy="builder.starting" @start="startBuilder" @manual="drawer.open()" @csv="csvInput.click()" />
          <p v-else-if="!store.rows.length" class="empty">
            {{ PORTFOLIO_EMPTY }} <button type="button" class="link inline" @click="drawer.open()">보유 종목 편집 열기</button>
          </p>
          <!-- 종목이 없어도 성향 기준 비율의 빈 자산군 칸을 보여 준다(사용자 피드백 2026-12-21).
               마지막 종목을 지운 뒤 디바운스 재계산 전까지 옛 결과가 빈 트리맵과 함께 그려지지 않게 행 유무도 본다(MR !107 리뷰) -->
          <!-- 점검 항목은 따로 칸을 두지 않고 트리맵 칸·예상 변동성 옆 느낌표로 붙인다(사용자 피드백 2026-12-21) -->
          <div v-if="!building && (hasMap || !store.rows.length || waiting)" class="map">
            <ProposalCompare v-if="comparing" v-model:split="proposalSplit" :result="store.result" :profile-name="profileName" />
            <HoldingsTreemap v-else :result="hasMap ? store.result : null" :profile-name="profileName" fill @explore="onSlot" />
          </div>
          <template v-if="hasMap && !building">
            <!-- 조정안은 위의 비교 트리맵이 보이고, 덜기·채우기 같은 상세는 그 아래에 접어 둔다(사용자 피드백 2026-12-21) -->
            <ProposalPanel :result="store.result" :profile-name="profileName" />
            <!-- 보조 지표와 근거는 기본 접힘(설계 2026-12-20). 열림 상태는 저장하지 않는다 -->
            <SmoothFold class="more">
              <template #summary>자세한 위험 분석</template>
              <SentimentStrip class="sentiment" />
              <div class="more-grid">
                <RiskDetails :result="store.result" :saved="store.savedResult" />
                <ClusterAllocation :result="store.result" :profile-name="profileName" />
              </div>
            </SmoothFold>
          </template>
        </template>
      </div>
    </div>
    <Disclaimer v-if="!loading" />
    <HoldingsDrawer ref="drawer" />
  </section>
</template>

<style scoped>
.csv { position: relative; display: inline-flex; }
.csv-menu { position: absolute; z-index: 12; top: calc(100% + 0.25rem); right: 0; display: flex; flex-direction: column; width: max-content; background: var(--background); border: 1px solid var(--border); }
.csv-menu button { min-height: 2.75rem; padding: 0 1rem; border: 0; background: none; color: var(--text); font: inherit; font-size: var(--fs-sm); text-align: left; cursor: pointer; }
.csv-menu button:hover, .csv-menu button:focus-visible { background: var(--surface); color: var(--accent); }
.actions { display: flex; align-items: center; gap: var(--space-2) 0.75rem; flex-wrap: wrap; }
.count { color: var(--text-muted); font-weight: 400; font-variant-numeric: tabular-nums; }
.inline { border: 0; background: none; padding: 0; font: inherit; cursor: pointer; text-decoration: underline; text-underline-offset: 3px; }
.strip { display: flex; align-items: flex-start; justify-content: space-between; flex-wrap: wrap; gap: var(--space-2) var(--space-3); padding-bottom: 0.875rem; border-bottom: 1px solid var(--border); }
.switch { display: flex; align-items: center; flex-wrap: wrap; gap: var(--space-2) var(--space-3); }
.basis { display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: var(--space-2) var(--space-3); }
.acts { display: flex; flex-wrap: wrap; gap: var(--space-2); }
.board { display: flex; flex-direction: column; gap: 1.75rem; }
.side { display: flex; flex-direction: column; gap: 1.75rem; min-width: 0; }
.left { min-width: 0; }
/* 옆 칸의 상자를 풀어(contents) 요약과 AI 글 사이에 트리맵을 끼운다. 성과 보기는 성과가 먼저다 */
@media (max-width: 63.99rem) {
  .side:not(.wait) { display: contents; }
  .side > :not(.summary) { order: 1; }
}
.left > .card { margin-top: 1.75rem; }
.left > * { animation: var(--a-page); }
.map { padding-bottom: 1.75rem; border-bottom: 1px solid var(--border); }
.more { border-top: 0; border-bottom: 1px solid var(--border); }
.more > :deep(.sfold-head) { padding: 1.25rem 0; }
.sentiment { padding-bottom: 1.25rem; }
/* 평가액 범위·분산 지표 | 군집별 배분. 두 칸 배치에서는 왼쪽 칸 폭이 창보다 많이 좁아 창 폭이 아니라 칸 폭으로 나눈다 */
.more-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(20rem, 100%), 1fr)); gap: var(--space-4) 3.5rem; padding-bottom: 1.75rem; }
/* 넓은 화면은 [트리맵·성과 | 요약·AI 진단 요약] 두 칸(사용자 결정 2026-12-22) */
@media (min-width: 64rem) {
  .board { display: grid; grid-template-columns: minmax(0, 1fr) 24rem; gap: 2.5rem; align-items: start; }
  /* 처음 구성에는 요약할 보유가 없어 판이 폭을 다 쓴다 */
  .board.solo { grid-template-columns: minmax(0, 1fr); }
  .side { grid-column: 2; grid-row: 1; }
  .left { grid-column: 1; grid-row: 1; }
  /* 트리맵 둘이 옆 칸까지 폭을 다 쓰고 요약·AI 글은 그 위에 가로로 둔다(사용자 요청 2026-12-23). 옆 칸을 두면 판 하나가 480px보다 좁아진다 */
  .board.comparing { grid-template-columns: minmax(0, 1fr); row-gap: 1.25rem; }
  .board.comparing .left { grid-row: 2; }
  /* 옆에 AI 글이 놓여 반쪽만 그어진 선이 된다 */
  .board.comparing .summary { padding-bottom: 0; border-bottom: 0; }
  .board.comparing .side { grid-column: 1; display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 2.5rem; align-items: start; }
}
.csv-errors { margin: 0; padding: var(--space-2) 0.875rem var(--space-2) 2rem; background: var(--danger-bg); border: 1px solid rgb(255 138 128 / 0.28); border-radius: var(--radius-sm); color: var(--danger); font-size: var(--fs-sm); }

</style>
