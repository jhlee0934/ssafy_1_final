<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'
import { api } from '../api.js'
import ClusterDetail from '../components/clusters/ClusterDetail.vue'
import ClusterZoomMap from '../components/clusters/ClusterZoomMap.vue'
import { clusterMap, findCluster, heldByCluster, heldClusters, heldStatus, shouldLoadHoldings } from '../clusters.js'
import {
  SCREEN_TEXT,
  CLUSTER_CURATION_NOTE, CLUSTER_CURATION_TITLE, CLUSTER_INTRO, CLUSTER_LOGIN_HINT, CLUSTER_MAP_LEAD, CLUSTER_MAP_NOTE, CLUSTER_MINE_LEGEND,
  CLUSTER_PICK_HINT, CLUSTER_PICKED_LEGEND, CLUSTER_SCOPE_NOTE, CLUSTER_UNAVAILABLE, FALLBACK_BRANCH_NOTE, GRADE_NAMES, LOADING, MARKET_NAMES,
  CLUSTER_COLOR_LEGEND, OFF_MAP_SHARE, VOL_NONE, VOL_STEP_NAMES, clusterOption, formatPct, timeText,
} from '../copy.js'
import { evaluatePayload } from '../portfolio.js'
import { useAuthStore } from '../stores/auth.js'
import { usePortfolioStore } from '../stores/portfolio.js'
import { shortName } from '../stocks.js'

// 종목 묶음(2차 개편): 화면을 다 쓰는 어두운 지도 위에 접을 수 있는 유리 패널 두 장(왼쪽 목록, 오른쪽 고른 묶음).
// 휴대폰은 위 띠와 아래 시트. 패널 안은 밝은 화면의 공통 컴포넌트를 쓰고 색 변수만 어두운 값으로 바꾼다
const route = useRoute()
const router = useRouter()
const auth = useAuthStore()
const portfolio = usePortfolioStore()
const tree = ref(null)
const error = ref(null)

const held = computed(() => (auth.user ? heldByCluster(portfolio.result) : new Map()))
// 배치는 트리에만 달려 있어 보유가 늦게 와도 다시 계산하지 않는다
const map = computed(() => (tree.value ? clusterMap(tree.value) : null))
const chips = computed(() => (tree.value ? heldClusters(tree.value, held.value) : []))
const status = computed(() => heldStatus(portfolio, chips.value))
const selected = computed(() => route.query.c ?? null)
// 달마다 다시 나뉘어 옛 주소의 묶음이 없으면 고르지 않은 상태로 둔다
const found = computed(() => (tree.value && selected.value ? findCluster(tree.value, selected.value) : null))
const count = computed(() => tree.value?.parents.reduce((n, p) => n + p.children.length, 0) ?? 0)

const zoomMap = ref(null)
// replace: 묶음을 여러 번 골라도 뒤로 가기 기록이 쌓이지 않는다
function select(id) {
  // 휴대폰은 아래 시트를 이름·위험 기여 한 줄로만 열어 지도를 가리지 않는다. 펴기로 자세히 본다
  if (id) detailOpen.value = !phone.value
  if (id && id === selected.value) zoomMap.value?.refocus()
  else router.replace({ query: { ...route.query, c: id || undefined } })
}

// 명세서 5.2: 고른 종목을 지금 포트폴리오에 담는다. 주 화면이 저장본을 불러온 뒤 더한다(종목 화면 '넣어 보기'와 같다).
// 비로그인이면 라우터 가드가 로그인으로 보냈다가 돌아오고, 담아 둔 목록은 스토어에 남는다
function addPicked(items) {
  for (const item of items) portfolio.queueAdd(item)
  router.push('/portfolio')
}

// 패널 접기. 휴대폰 위 띠는 처음에 접어 지도를 넓게 보인다
const phone = ref(false)
const indexOpen = ref(true)
const detailOpen = ref(true)
const stage = ref(null)
const indexEl = ref(null)
const detailEl = ref(null)
const stageH = ref(560)
const box = reactive({ index: 0, detail: 0 })

// 지도 판 높이는 창에서 머리 띠를 뺀 만큼에서 PEEK만 덜 쓴다. 지도는 휠·끌기를 확대·이동으로 쓰므로,
// 아래 업종 묶음 표가 있다는 것을 보이고 그 띠에서 페이지를 내릴 수 있게 남긴다
const PEEK = 72
function measure() {
  phone.value = window.matchMedia('(max-width: 48rem)').matches
  if (stage.value) stageH.value = Math.max(phone.value ? 480 : 520, window.innerHeight - stage.value.getBoundingClientRect().top - window.scrollY - PEEK)
}
let panelObserver = null
function observePanels() {
  panelObserver?.disconnect()
  panelObserver = new ResizeObserver(() => {
    box.index = indexEl.value?.offsetHeight ?? 0
    box.detail = detailEl.value?.offsetHeight ?? 0
  })
  for (const el of [indexEl.value, detailEl.value]) if (el) panelObserver.observe(el)
}
watch([found, tree], () => nextTick(observePanels))
// 패널이 가린 가장자리. 데스크톱은 왼쪽(목록)·오른쪽(고른 묶음) 폭, 휴대폰은 위 띠·아래 시트 높이
const inset = computed(() => phone.value
  ? { l: 0, r: 0, t: box.index, b: found.value ? box.detail : 0 }
  : { l: indexOpen.value ? 380 : 0, r: found.value && detailOpen.value ? 420 : 0, t: 0, b: 0 })

onMounted(async () => {
  measure()
  if (phone.value) indexOpen.value = false
  window.addEventListener('resize', measure)
  if (shouldLoadHoldings(auth.user, portfolio.dirty)) portfolio.load()
  try {
    tree.value = await api('/clusters/tree')
  } catch (e) {
    error.value = e.status === 503 ? CLUSTER_UNAVAILABLE : e.detail ?? '군집 정보를 불러오지 못했습니다.'
  }
  await nextTick()
  measure()
  observePanels()
})
onBeforeUnmount(() => {
  window.removeEventListener('resize', measure)
  panelObserver?.disconnect()
})

// 내 묶음별 위험 기여 띠. 위험 기여가 큰 묶음일수록 진한 빛 색
const stripShade = (i) => ({ opacity: Math.max(0.25, 1 - i * 0.22) })
// 띠는 실제 비율로 그린다(묶음 몫의 합이 100%가 아니다). 남는 자리는 채권·현금·지도에 없는 종목의 몫이다(명세서 5.2)
const offMap = computed(() => Math.max(0, 1 - chips.value.reduce((s, c) => s + Math.max(c.riskShare ?? 0, 0), 0)))

// 분산 후보(조정안과 같은 큐레이션, 명세서 4.3). 내 묶음을 고르면 한 번 받고, 보유가 바뀌기 전까지 다시 부르지 않는다(분당 10회 한도)
const curation = ref(null)
let curationFor = ''
watch([found, () => portfolio.result], async () => {
  if (!found.value || !held.value.has(found.value.child.id)) return
  const { holdings } = evaluatePayload(portfolio.rows)
  const sig = JSON.stringify(holdings)
  if (!holdings.length || sig === curationFor) return
  curationFor = sig
  let body = null
  try {
    body = await api('/portfolio/curation', { method: 'POST', body: { holdings } })
  } catch { /* 후보 없이 묶음만 보인다 */ }
  // 늦게 온 옛 보유의 응답이 새 응답을 덮지 않게, 지금 보유로 보낸 요청의 응답만 쓴다
  if (sig === curationFor) curation.value = body
})
// 후보는 내 종목이 든 묶음을 골랐을 때만 보인다(그 묶음과 다른 묶음의 종목)
const candidates = computed(() => (found.value && held.value.has(found.value.child.id)
  ? (curation.value?.items ?? []).filter((i) => i.cluster_id !== found.value.child.id).slice(0, 3)
  : []))

const to = (s) => `/stocks/${s.market}/${s.symbol}`
const label = (s) => shortName(s.name, s.market) || s.symbol
// 고르기 상자는 optgroup을 겹칠 수 없어 스타일 이름을 상위 묶음 이름 앞에 붙인다
const groupLabel = (p) => [tree.value?.styles?.find((s) => s.id === p.style)?.name, p.name].filter(Boolean).join(' › ')
const hubOf = (name) => name?.split(' · ')[1]?.split(',')[0]?.trim() ?? name
</script>

<template>
  <div class="clusters">
    <p v-if="error" class="form-error page-pad" role="alert">{{ error }}</p>
    <div v-else ref="stage" class="stage" :style="{ height: `${stageH}px` }">
      <p v-if="!tree" class="sr-only" role="status">{{ LOADING }}</p>
      <ClusterZoomMap v-if="map" ref="zoomMap" :map="map" :held="held" :selected="found ? selected : null" :inset="inset" @select="select" />
      <p v-else-if="tree" class="glass empty-map">{{ SCREEN_TEXT.clustersEmpty }}</p>

      <section ref="indexEl" class="glass index" aria-labelledby="clusters-title">
        <div class="head">
          <p class="lab">종목 묶음<template v-if="tree"> · {{ timeText(tree.as_of, { dateOnly: true }) }} 기준</template></p>
          <button type="button" class="dbtn small" :aria-expanded="indexOpen" aria-controls="clusters-index-body" @click="indexOpen = !indexOpen">{{ indexOpen ? '접기' : '펴기' }}</button>
        </div>
        <h1 id="clusters-title">같이 움직이는 종목 묶음 <span class="n">{{ count || '' }}</span></h1>
        <div v-if="phone && status === 'list'" class="chip-row" aria-label="내 종목이 든 묶음">
          <button v-for="c in chips" :key="c.id" type="button" class="mine-chip" :aria-pressed="c.id === selected" @click="select(c.id)">
            {{ hubOf(c.name) }}<b v-if="c.riskShare != null" class="n"> {{ formatPct(c.riskShare) }}</b>
          </button>
        </div>
        <div v-show="indexOpen" id="clusters-index-body" class="body">
          <p class="cap">{{ CLUSTER_MAP_LEAD }}</p>
          <label class="pick">
            <span class="lab">묶음 고르기</span>
            <select :value="found ? selected : ''" :disabled="!tree" @change="select($event.target.value)">
              <option value="">고르지 않음</option>
              <optgroup v-for="p in tree?.parents ?? []" :key="p.id" :label="groupLabel(p)">
                <option v-for="c in p.children" :key="c.id" :value="c.id">{{ clusterOption(c) }}</option>
              </optgroup>
            </select>
          </label>
          <div v-if="auth.user && !phone" class="mine">
            <!-- 위험 기여는 포트폴리오마다 따로 계산한 값이라 지금 고른 포트폴리오 기준임을 밝힌다 -->
            <p class="lab">{{ SCREEN_TEXT.myRiskShare }}<template v-if="portfolio.current && !portfolio.loading"> · {{ portfolio.current.name }} 기준<template v-if="portfolio.dirty">{{ SCREEN_TEXT.withEdits }}</template></template></p>
            <p v-if="status === 'loading'" class="cap">{{ LOADING }}</p>
            <p v-else-if="status === 'error'" class="cap">{{ portfolio.error }}</p>
            <p v-else-if="status === 'none'" class="cap">{{ SCREEN_TEXT.clustersNoneHeld }}</p>
            <template v-else>
              <div class="strip" aria-hidden="true">
                <span v-for="(c, i) in chips" :key="c.id" :style="{ width: `${Math.max(c.riskShare ?? 0, 0) * 100}%`, ...stripShade(i) }"></span>
                <span v-if="offMap > 0.0005" class="off" :style="{ width: `${offMap * 100}%` }"></span>
              </div>
              <ul class="mine-list">
                <li v-for="(c, i) in chips" :key="c.id">
                  <button type="button" :aria-pressed="c.id === selected" @click="select(c.id)">
                    <span class="sq" :style="stripShade(i)"></span><span class="nm">{{ c.name }}</span><span class="n">{{ c.riskShare != null ? formatPct(c.riskShare) : '-' }}</span>
                  </button>
                </li>
                <li v-if="offMap > 0.0005" class="off-row">
                  <span class="sq off"></span><span class="nm">{{ OFF_MAP_SHARE }}</span><span class="n">{{ formatPct(offMap) }}</span>
                </li>
              </ul>
            </template>
          </div>
          <p v-else-if="!auth.user" class="cap">{{ CLUSTER_LOGIN_HINT }}</p>
          <ul class="legend" aria-label="색과 표시의 뜻">
            <li class="legend-title">{{ CLUSTER_COLOR_LEGEND }}</li>
            <li v-for="(n, i) in VOL_STEP_NAMES" :key="n"><span class="swatch dot" :style="{ background: `var(--grade-${i + 1})` }"></span>{{ n }}</li>
            <li><span class="swatch dot" style="background: var(--map-none)"></span>{{ VOL_NONE }}</li>
            <li><span class="ring mine-ring"></span>{{ CLUSTER_MINE_LEGEND }}</li>
            <li><span class="ring picked-ring"></span>{{ CLUSTER_PICKED_LEGEND }}</li>
          </ul>
        </div>
      </section>

      <aside v-if="found" ref="detailEl" class="glass picked-pane" :class="{ closed: !detailOpen }" aria-label="고른 묶음">
        <div class="head">
          <p class="lab">고른 묶음</p>
          <span class="head-actions">
            <button type="button" class="dbtn small" :aria-expanded="detailOpen" @click="detailOpen = !detailOpen">{{ detailOpen ? '접기' : '펴기' }}</button>
            <button type="button" class="dbtn small" @click="select('')">닫기</button>
          </span>
        </div>
        <p v-if="!detailOpen" class="closed-name">{{ found.child.name }}<template v-if="held.get(found.child.id)?.riskShare != null"> · <b class="n">{{ formatPct(held.get(found.child.id).riskShare) }}</b></template></p>
        <div v-show="detailOpen" class="detail-body">
          <ClusterDetail :found="found" :held="held.get(found.child.id)" :busy="portfolio.loading" @add="addPicked" />
          <section v-if="candidates.length" class="cands" aria-labelledby="cands-title">
            <h3 id="cands-title">{{ CLUSTER_CURATION_TITLE }}</h3>
            <ul>
              <li v-for="c in candidates" :key="`${c.market}:${c.symbol}`">
                <span class="who"><RouterLink :to="to(c)">{{ label(c) }}</RouterLink><span class="cap">{{ c.cluster_name }}</span></span>
                <span class="grade"><span class="swatch dot" :style="{ background: `var(--grade-${c.grade})` }"></span>{{ GRADE_NAMES[c.grade - 1] }}</span>
              </li>
            </ul>
            <p class="cap">{{ CLUSTER_CURATION_NOTE }}</p>
          </section>
        </div>
      </aside>
      <p v-else-if="tree && !phone" class="glass pick-hint">{{ CLUSTER_PICK_HINT }}</p>
    </div>

    <div v-if="tree" class="page page-pad below">
      <section v-if="tree.fallback.length" class="section" aria-labelledby="fallback-title">
        <h2 id="fallback-title">업종 묶음</h2>
        <p class="caption">{{ FALLBACK_BRANCH_NOTE }}</p>
        <div class="table-scroll">
          <table class="data-table">
            <thead>
              <tr><th scope="col" class="keep">시장</th><th scope="col" class="keep">업종</th><th scope="col" class="num">종목 수</th><th scope="col">대표 종목</th></tr>
            </thead>
            <tbody>
              <tr v-for="f in tree.fallback" :key="f.id">
                <td class="keep">{{ MARKET_NAMES[f.market] }}</td>
                <th scope="row" class="keep">{{ f.sector }}</th>
                <td class="num">{{ f.size }}</td>
                <td class="tops">
                  <template v-for="(s, i) in f.top" :key="`${s.market}:${s.symbol}`">{{ i ? ', ' : '' }}<RouterLink :to="to(s)">{{ label(s) }}</RouterLink></template>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>
      <p class="caption">{{ CLUSTER_INTRO }}</p>
      <p class="caption">{{ CLUSTER_MAP_NOTE }}</p>
      <p class="caption">{{ CLUSTER_SCOPE_NOTE }}</p>
    </div>
  </div>
</template>

<style scoped>
.page-pad { max-width: 72rem; margin: 0 auto; padding: var(--space-4); }
.stage { position: relative; overflow: hidden; background: var(--map-bg); }
/* 유리 패널: 어두운 판 위 반투명 배경에 블러(명세서 5.5의 예외). 안의 공통 컴포넌트가 어두운 색을 쓰도록 색 변수를 바꾼다 */
.glass {
  position: absolute; z-index: 4; margin: 0; background: var(--map-panel); backdrop-filter: blur(14px); -webkit-backdrop-filter: blur(14px);
  border: 1px solid var(--map-line); color: var(--map-ink);
  /* 라이트 모드에서도 어두운 패널이라 스크롤바·고르기 상자를 어두운 모양으로 그리게 한다 */
  color-scheme: dark;
  --text: var(--map-ink); --text-muted: var(--map-muted); --border: var(--map-line); --surface: var(--map-bg);
  --background: rgb(255 255 255 / 0.06); --accent: var(--map-glow); --track: rgb(255 255 255 / 0.12);
}
.glass a { color: var(--map-ink); }
.glass a:hover { color: var(--map-glow); }
.glass select { width: 100%; background: var(--map-bg); color: var(--map-ink); border-color: rgb(255 255 255 / 0.28); }
.lab, .cap { margin: 0; font-size: var(--fs-sm); color: var(--map-muted); }
.n { font-variant-numeric: tabular-nums; }
.head { display: flex; justify-content: space-between; align-items: center; gap: var(--space-2); }
.head-actions { display: flex; gap: 0.375rem; }
.dbtn { min-height: 2rem; padding: 0 0.75rem; border: 1px solid rgb(255 255 255 / 0.28); background: rgb(255 255 255 / 0.04); color: var(--map-ink);
  font: inherit; font-size: var(--fs-sm); font-weight: 600; cursor: pointer; transition: background-color 150ms; }
.dbtn:hover { background: rgb(255 255 255 / 0.12); }
.glass button:focus-visible, .glass select:focus-visible, .glass a:focus-visible, .glass input:focus-visible { outline: 2px solid var(--map-glow); outline-offset: 1px; }

.index { left: 24px; top: 20px; width: 340px; max-height: calc(100% - 40px); overflow-y: auto; padding: 1.125rem 1.25rem; }
.index h1 { margin: 0.125rem 0 0; font-size: var(--fs-md); font-weight: 700; line-height: 1.3; }
.index h1 .n { color: var(--map-glow); font-weight: 400; }
.body { display: flex; flex-direction: column; gap: var(--space-3); margin-top: var(--space-2); }
.pick { display: flex; flex-direction: column; gap: var(--space-1); }
.mine { display: flex; flex-direction: column; gap: var(--space-1); }
.strip { display: flex; gap: 2px; height: 10px; margin: 0.25rem 0; }
.strip span, .sq { background: var(--map-glow); }
.strip .off, .sq.off { background: var(--map-muted); opacity: 0.35; }
.legend-title { width: 100%; }
.mine-list { list-style: none; margin: 0; padding: 0; font-size: var(--fs-sm); }
.mine-list button { display: flex; align-items: center; gap: var(--space-2); width: 100%; padding: 0.375rem 0; border: 0; border-top: 1px solid var(--map-line);
  background: none; color: var(--map-ink); font: inherit; text-align: left; cursor: pointer; }
.mine-list button[aria-pressed='true'] { font-weight: 600; color: var(--map-glow); }
.sq { flex: none; width: 8px; height: 8px; }
.off-row { display: flex; align-items: center; gap: var(--space-2); padding: 0.375rem 0; border-top: 1px solid var(--map-line); color: var(--map-muted); }
.nm { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.legend { display: flex; flex-wrap: wrap; gap: 0.375rem var(--space-3); margin: 0; padding: 0; list-style: none; font-size: var(--fs-sm); color: var(--map-muted); }
.legend li { display: inline-flex; align-items: center; gap: 0.375rem; }
.ring { display: inline-block; width: 12px; height: 12px; border-radius: 50%; }
.mine-ring { border: 1.5px solid var(--map-glow); }
.picked-ring { border: 1px dashed var(--map-ink); }

.picked-pane { right: 24px; top: 20px; bottom: 24px; width: 380px; display: flex; flex-direction: column; padding: 1.125rem 1.25rem; }
.picked-pane.closed { bottom: auto; }
.detail-body { flex: 1; min-height: 0; overflow-y: auto; margin-top: var(--space-1); }
.closed-name { margin: var(--space-1) 0 0; font-weight: 600; }
.cands { margin-top: var(--space-3); }
.cands h3 { margin: 0 0 var(--space-1); font-size: var(--fs-md); }
.cands ul { list-style: none; margin: 0 0 var(--space-1); padding: 0; font-size: var(--fs-sm); }
.cands li { display: flex; justify-content: space-between; gap: var(--space-2); padding: 0.4rem 0; border-top: 1px solid var(--map-line); }
.who { display: flex; flex-direction: column; min-width: 0; }
.who a { font-weight: 600; }
.grade { display: inline-flex; align-items: center; gap: 0.375rem; white-space: nowrap; }
.pick-hint { right: 24px; top: 20px; width: 300px; padding: 0.875rem 1rem; font-size: var(--fs-sm); color: var(--map-muted); }
.empty-map { left: 50%; top: 50%; padding: 1rem; transform: translate(-50%, -50%); }
.below { display: flex; flex-direction: column; gap: var(--space-2); }
.tops { font-size: var(--fs-sm); }
.keep { white-space: nowrap; }

/* 휴대폰: 목록은 위 띠(내 묶음 칩 한 줄), 고른 묶음은 아래 시트 */
@media (max-width: 48rem) {
  .index { left: 0; right: 0; top: 0; width: auto; max-height: 70%; padding: 0.625rem var(--space-3); border-width: 0 0 1px; }
  .index h1 { font-size: var(--fs-md); }
  .chip-row { display: flex; gap: 0.375rem; overflow-x: auto; margin-top: var(--space-2); padding-bottom: 2px; }
  .mine-chip { flex: none; display: inline-flex; align-items: center; gap: 0.375rem; min-height: 2.75rem; padding: 0 0.625rem; border: 1px solid rgb(255 255 255 / 0.28); background: none; color: var(--map-ink);
    font: inherit; font-size: var(--fs-sm); cursor: pointer; }
  .mine-chip[aria-pressed='true'] { border-color: var(--map-glow); }
  .picked-pane { left: 0; right: 0; top: auto; bottom: 0; width: auto; max-height: 60%; padding: 0.625rem var(--space-3) var(--space-3); border-width: 1px 0 0; }
  .picked-pane.closed { bottom: 0; }
  .dbtn { min-height: 2.75rem; }
  .page-pad { padding: var(--space-3); }
}
</style>
