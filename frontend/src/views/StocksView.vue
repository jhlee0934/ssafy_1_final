<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { onBeforeRouteLeave, onBeforeRouteUpdate, useRoute, useRouter } from 'vue-router'
import { api } from '../api.js'
import ClusterZoomMap from '../components/clusters/ClusterZoomMap.vue'
import SkyBackdrop from '../components/SkyBackdrop.vue'
import { homeSky, skyLens } from '../sky.js'
import BuilderCartBar from '../components/stocks/BuilderCartBar.vue'
import StockPaneDetail from '../components/stocks/StockPaneDetail.vue'
import StockPaneList from '../components/stocks/StockPaneList.vue'
import { clusterMap, findCluster, findRegion, heldByCluster, heldClusters, heldStatus, memberIndex, sectorCluster, shouldLoadHoldings } from '../clusters.js'
import { CLUSTER_COLOR_LEGEND, CLUSTER_MINE_LEGEND, CLUSTER_UNAVAILABLE, LOADING, SCREEN_TEXT, STAR_LEGEND, VOL_NONE, VOL_STEP_NAMES, mineStarLegend, timeText } from '../copy.js'
import { confirmBuilderLeave, guardUnload } from '../leave.js'
import { evaluatePayload } from '../portfolio.js'
import { clearedQuery, paneMode, shortName, stockTo } from '../stocks.js'
import { useAuthStore } from '../stores/auth.js'
import { useBuilderStore } from '../stores/builder.js'
import { usePortfolioStore } from '../stores/portfolio.js'

// 종목 탭(명세서 5.2 /stocks, JMC-111): 화면을 다 쓰는 어두운 묶음 지도가 배경이고 오른쪽 유리 패널이 목록 ↔ 종목 상세로 바뀐다.
// 휴대폰은 지도가 위, 패널이 아래 시트. 상태(고른 묶음 c, 넓게 wide, 범위·필터·정렬·쪽)는 주소에 둔다
const route = useRoute()
const router = useRouter()
const auth = useAuthStore()
const portfolio = usePortfolioStore()
const builder = useBuilderStore()
// 처음 구성에서 넘어오면 미리 받은 트리로 첫 그림부터 지도를 그린다(전환 덮개가 걷힐 때 비어 있지 않게)
const tree = ref(route.query.mode === 'builder' && builder.active ? builder.tree : null)
const treeError = ref(null)

// 처음 구성 중(명세서 5.3)이면 담기 화면이 된다. 저장했거나 버려서 구성이 없으면 주소에 mode가 남아 있어도 평소 화면이다
const building = computed(() => route.query.mode === 'builder' && builder.active)
// 상단 '종목'을 누르면 같은 화면에서 mode만 빠지므로 update도 본다
const leaveBuilder = (to) => !building.value || confirmBuilderLeave(builder, to)
onBeforeRouteLeave(leaveBuilder)
onBeforeRouteUpdate(leaveBuilder)
guardUnload(() => building.value)
const cart = computed(() => (building.value ? new Set(builder.cart.map((i) => i.key)) : null))
const held = computed(() => {
  if (!building.value) return heldByCluster(portfolio.result)
  // 담은 종목을 지도에서 '내 종목'과 같은 흰 점·빛나는 테두리로 보인다. 대표 종목 밖은 묶음을 몰라 빠진다
  const by = new Map()
  for (const i of builder.cart) {
    const id = index.value.get(i.key)
    if (id) by.set(id, { riskShare: null, assets: [...(by.get(id)?.assets ?? []), i] })
  }
  return by
})
// 배치는 트리에만 달려 있어 보유가 늦게 와도 다시 계산하지 않는다
const map = computed(() => (tree.value ? clusterMap(tree.value) : null))
const chips = computed(() => (tree.value ? heldClusters(tree.value, held.value) : []))
const status = computed(() => heldStatus(portfolio, chips.value))
const index = computed(() => (tree.value ? memberIndex(tree.value) : new Map()))

const selected = computed(() => route.query.c ?? null)
// 달마다 다시 나뉘어 옛 주소의 묶음이 없으면 고르지 않은 상태로 둔다
const found = computed(() => (tree.value && selected.value ? findCluster(tree.value, selected.value) : null))
// 지도에서 닫힌 영역(스타일·상위)을 눌렀으면 그 영역. 목록은 그 안 묶음들의 대표 종목을 보인다
const region = computed(() => (tree.value && selected.value && !found.value ? findRegion(tree.value, selected.value) : null))
// 묶음을 고른 동안은 넓게 펴지 않는다(주소에 wide가 남아 있어도): 펼 표가 없고(대표 종목 스무 개뿐) 방금 확대한 지도를 패널이 가린다.
// 묶음을 풀면 넓은 표로 돌아간다
const mode = computed(() => {
  const m = paneMode(route.params, route.query)
  return m === 'wide' && (found.value || region.value) ? 'list' : m
})

// 고른 종목의 상세 응답(상세 패널이 준다). 지도의 별과 창 제목에 쓴다
const detail = ref(null)
const star = computed(() => {
  if (mode.value !== 'detail') return null
  const { market, symbol } = route.params
  const inst = detail.value?.instrument
  // 주소의 코드는 대소문자를 가리지 않는다(명세서 4.3). 앞 종목의 응답이 남아 있을 때는 쓰지 않는다
  if (inst && inst.market === market && inst.symbol.toUpperCase() === symbol.toUpperCase()) {
    const c = detail.value.cluster
    return { market: inst.market, symbol: inst.symbol, name: inst.name, clusterId: c?.id ?? null, near: c || !tree.value ? null : sectorCluster(tree.value, inst.market, inst.sector), role: c?.role, fit: c?.fit, cap: c?.cap }
  }
  // 대표 종목은 트리에서 묶음을 알 수 있어 응답을 기다리지 않고 먼저 다가간다. 그 밖은 응답이 올 때까지 지도를 그대로 둔다
  const id = index.value.get(`${market}:${symbol}`)
  return id ? { market, symbol, clusterId: id } : null
})
// 상세를 떠나면 응답을 버린다: 남겨 두면 같은 종목을 다시 열 때 옛 응답으로 별을 그렸다가 지웠다가 다시 그린다
watch(mode, (m) => { if (m !== 'detail') detail.value = null })
function onLoaded(d) {
  detail.value = d
  if (d) document.title = `${shortName(d.instrument.name, d.instrument.market)} · 파고`
}
// 목록 행에 마우스를 올리면 그 종목이 든 묶음을 지도에서 강조한다(대표 종목만 묶음을 안다)
const hoverId = ref(null)
const onHover = (s) => { hoverId.value = s ? index.value.get(`${s.market}:${s.symbol}`) ?? null : null }

const zoomMap = ref(null)
// 조건을 그대로 싣고 간다: '목록'이나 뒤로 가기로 돌아오면 보던 묶음·필터·쪽이 남는다
const openStock = (s) => router.push(stockTo(s, route.query))
const back = () => router.push({ path: '/stocks', query: route.query })
function pick(id) {
  if (id && id === selected.value && mode.value !== 'detail') return zoomMap.value?.refocus()
  const to = { path: '/stocks', query: { ...clearedQuery(route.query), c: id || undefined } }
  // 목록에서는 replace: 묶음을 여러 번 골라도 뒤로 가기 기록이 쌓이지 않는다. 상세에서 묶음으로 넘어갈 때는 종목으로 돌아올 수 있게 push
  return mode.value === 'detail' ? router.push(to) : router.replace(to)
}
// 지도의 빈 곳: 걸러 보기와 고른 종목을 풀고 처음의 전체 목록·전체 보기로
function clear() {
  if (!selected.value && mode.value !== 'detail') return
  router.push({ path: '/stocks', query: clearedQuery(route.query) })
}
const setWide = (on) => router.replace({ query: { ...route.query, wide: on ? '1' : undefined } })
// 지도의 대표 종목은 트리가 준 원화가로 바로 담는다. 트리 members는 주식뿐이라 자산군·통화를 시장으로 채운다(clusters.js pickedItems와 같다)
function toggle(s) {
  const id = index.value.get(`${s.market}:${s.symbol}`)
  const m = id && findCluster(tree.value, id).child.members.find((x) => x.market === s.market && x.symbol === s.symbol)
  builder.toggle(m?.price_krw ? { ...m, currency: m.market === 'kr' ? 'KRW' : 'USD', is_etf: false, asset_class: 'equity' } : { market: s.market, symbol: s.symbol })
}
// 명세서 5.2: 고른 종목을 지금 포트폴리오에 담는다. 주 화면이 저장본을 불러온 뒤 더한다(종목 상세 '넣어 보기'와 같다)
function addPicked(items) {
  for (const item of items) portfolio.queueAdd(item)
  router.push('/portfolio')
}

const phone = ref(false)
const stage = ref(null)
const paneEl = ref(null)
const stageH = ref(560)
const paneH = ref(0)

// 지도 판은 창에서 머리 띠를 뺀 전부다. 지도는 휠·끌기를 확대·이동으로 쓰므로 페이지가 따로 스크롤되지 않게 한다
function measure() {
  phone.value = window.matchMedia('(max-width: 48rem)').matches
  if (stage.value) stageH.value = Math.max(480, window.innerHeight - stage.value.getBoundingClientRect().top - window.scrollY)
}
let paneObserver = null
// 패널이 가린 가장자리. 데스크톱은 오른쪽 패널 폭(400 + 여백 24), 휴대폰은 아래 시트 높이
// 처음 구성의 장바구니 바가 가리는 높이. 재지 않고 정해 둔다: 담거나 펼 때마다 바뀌면 지도가 그때마다 다시 맞춰져 움직인다
const BAR = { phone: 168, desktop: 246 }
const barH = computed(() => (building.value ? BAR[phone.value ? 'phone' : 'desktop'] : 0))
// 처음 구성에서는 범례가 왼쪽 위로 올라가 다가간 묶음의 제목과 겹친다. 묶음에 다가간 동안은 범례 아래(20 + 약 122px)로 비켜 맞춘다.
// 종목에 다가가면 묶음 제목이 별 위 어디에나 올 수 있어 비켜서는 피하지 못하므로 범례를 숨긴다
const LEGEND = 150
const legendH = computed(() => (building.value && !phone.value && (found.value || region.value) && !star.value ? LEGEND : 0))
const liveInset = computed(() => (phone.value ? { l: 0, r: 0, t: 0, b: paneH.value + barH.value } : { l: 0, r: 424, t: legendH.value, b: barH.value }))
// 표로 넓게 편 동안은 지도가 거의 다 가려진다. 가림 폭을 좁은 패널 기준으로 붙들어, 좁히면 보던 자리 그대로다
const inset = ref(liveInset.value)
watch([liveInset, mode], () => { if (mode.value !== 'wide') inset.value = liveInset.value })

// 지도를 기다리는 동안에도 지도와 같은 하늘을 같은 자리에 둔다
const waitW = window.innerWidth
const waitLens = computed(() => skyLens(homeSky(waitW - inset.value.r, stageH.value - inset.value.b, waitW, stageH.value)))
// 전환 덮개(SpaceWarpOverlay)에 지도 하늘의 자리를 창 좌표로 알린다. 화면이 들어오는 움직임(transform) 중에 재도 같도록 배치 자리를 더한다
function landSky(at) {
  if (!builder.warp) return
  const to = { ...at, y: at.y - window.scrollY }
  for (let el = stage.value; el; el = el.offsetParent) { to.x += el.offsetLeft; to.y += el.offsetTop }
  builder.warp.to = to
}

onMounted(async () => {
  measure()
  window.addEventListener('resize', measure)
  paneObserver = new ResizeObserver(() => { paneH.value = paneEl.value?.offsetHeight ?? 0 })
  paneObserver.observe(paneEl.value)
  if (shouldLoadHoldings(auth.user, portfolio.dirty)) portfolio.load()
  try {
    tree.value ??= await api('/clusters/tree')
  } catch (e) {
    treeError.value = e.status === 503 ? CLUSTER_UNAVAILABLE : e.detail ?? '군집 정보를 불러오지 못했습니다.'
  }
  await nextTick()
  measure()
})
onBeforeUnmount(() => {
  window.removeEventListener('resize', measure)
  paneObserver?.disconnect()
})

// 분산 후보(조정안과 같은 큐레이션, 명세서 4.3). 내 묶음을 고르면 한 번 받고, 보유가 바뀌기 전까지 다시 부르지 않는다(분당 10회 한도)
const curation = ref(null)
let curationFor = ''
watch([found, () => portfolio.result], async () => {
  if (building.value || !found.value || !held.value.has(found.value.child.id)) return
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
</script>

<template>
  <div ref="stage" class="stage" :data-view="mode" :class="{ building }" :style="{ height: `${stageH}px`, '--bar': `${barH}px` }">
    <p v-if="!tree && !treeError" class="sr-only" role="status">{{ LOADING }}</p>
    <Transition name="wait">
      <svg v-if="!tree && !treeError" class="wait" aria-hidden="true"><SkyBackdrop :lens="waitLens" :w="waitW" :h="stageH" /></svg>
    </Transition>
    <ClusterZoomMap v-if="map" ref="zoomMap" :map="map" :held="held" :selected="found || region ? selected : null" :star="star"
      :hover="mode === 'detail' ? null : hoverId" :inset="inset" :controls="mode !== 'wide'" :veiled="!!builder.warp && !builder.warp.open" @sky="landSky" @select="pick" @open="openStock" @clear="clear" />
    <!-- 트리를 못 받아도 목록과 종목 상세는 그대로 쓴다 -->
    <p v-else-if="treeError || tree" class="glass empty-map">{{ treeError ?? SCREEN_TEXT.clustersEmpty }}</p>

    <!-- 지도의 묶음 색(변동성 단계)과 목록의 점 색(종목 위험 등급)이 같은 다섯 색이라 범례를 늘 지도 곁에 둔다 -->
    <ul v-if="map && !(building && star)" class="glass legend" aria-label="지도의 색과 표시의 뜻">
      <li class="legend-title">{{ CLUSTER_COLOR_LEGEND }} · {{ timeText(tree.as_of, { dateOnly: true }) }} 기준</li>
      <li v-for="(n, i) in VOL_STEP_NAMES" :key="n"><span class="swatch dot" :style="{ background: `var(--grade-${i + 1})` }"></span>{{ n }}</li>
      <li><span class="swatch dot" style="background: var(--map-none)"></span>{{ VOL_NONE }}</li>
      <li><span class="mine-star"></span>{{ mineStarLegend(building) }}</li>
      <li><span class="ring mine-ring"></span>{{ CLUSTER_MINE_LEGEND }}</li>
      <li><span class="ring picked-ring"></span>{{ STAR_LEGEND }}</li>
    </ul>

    <aside ref="paneEl" class="glass pane" aria-label="종목">
      <!-- v-show: 상세에서 돌아왔을 때 목록의 스크롤 자리와 받은 쪽이 남는다 -->
      <StockPaneList v-show="mode !== 'detail'" :tree="tree" :found="found" :region="region" :held="held" :chips="chips" :held-state="status" :candidates="candidates" :wide="mode === 'wide'" :active="mode !== 'detail'"
        :cart="cart" @toggle="toggle" @open="openStock" @hover="onHover" @pick="pick" @wide="setWide" @add="addPicked" />
      <StockPaneDetail v-if="mode === 'detail'" :market="route.params.market" :symbol="route.params.symbol" :cart="cart" :near="!!star?.near" @toggle="toggle" @loaded="onLoaded" @back="back" @pick="pick" />
    </aside>
    <BuilderCartBar v-if="building" class="glass cart-bar" :phone="phone" @open="openStock" @done="router.push('/portfolio')" />
  </div>
</template>

<style scoped>
.stage { position: relative; overflow: hidden; background: var(--surface);
  /* 유리 패널이 --background를 반투명으로 바꿔 쓰므로, 패널 안에서 떠 있는 면(검색 목록·용어 설명)이 쓸 불투명한 값을 미리 잡아 둔다 */
  --float: var(--background); }
/* 유리 패널: 어두운 판 위 반투명 배경에 블러(명세서 5.5의 예외). 안의 공통 컴포넌트가 유리 위에서 선과 단차를 그리게 그 변수만 바꾼다 */
.glass {
  position: absolute; z-index: 4; margin: 0; background: var(--map-panel); backdrop-filter: blur(16px); -webkit-backdrop-filter: blur(16px);
  border: 1px solid var(--map-line); border-radius: var(--radius-lg); color: var(--text);
  box-shadow: inset 0 1px 0 rgb(255 255 255 / 0.08);
  --border: var(--map-line); --background: rgb(255 255 255 / 0.06); --track: rgb(255 255 255 / 0.12);
}
.glass :deep(a) { color: var(--text); }
.glass :deep(a:hover) { color: var(--accent); }
.glass :deep(select), .glass :deep(.input), .glass :deep(input[type='search']) { background: rgb(3 5 10 / 0.72); color: var(--text); border-color: var(--border-control); }
.glass :deep(:is(button, select, a, input, summary, [tabindex]):focus-visible) { outline: 2px solid var(--accent); outline-offset: 1px; }
/* 떠 있는 면은 한 단계 밝은 불투명한 면이어야 아래 목록이 비치지 않는다(명세서 5.5) */
.glass :deep(:is([role='listbox'], [role='tooltip'])) { background: var(--float); }

/* 오른쪽 사이드바. 예전 '고른 묶음' 패널 자리를 400px로 넓혀 쓴다 */
.pane { right: 24px; top: 20px; bottom: 24px; width: 400px; display: flex; flex-direction: column; min-height: 0; overflow: hidden; transition: width var(--t-move) var(--ease-out); }
/* 폭은 24px 여백까지 다 쓴다. 한쪽에 틈이 남으면 가려진 지도가 조각으로 비친다 */
.stage[data-view='wide'] .pane { width: calc(100% - 48px); }
/* 목록 ↔ 상세: 들어오는 쪽만 짧게 미끄러진다(상세는 오른쪽, 목록은 왼쪽에서) */
@keyframes pane-in { from { opacity: 0; transform: translateX(var(--from, -10px)); } }
.pane > * { animation: pane-in var(--t-move) var(--ease-out); }
.stage[data-view='detail'] .pane > * { --from: 10px; }

/* 지도를 기다리는 별빛. 지도가 뜨면 그 위로 걷힌다 */
.wait { position: absolute; inset: 0; z-index: 2; width: 100%; height: 100%; pointer-events: none; }
.wait-leave-active { transition: opacity var(--t-move) ease; }
.wait-leave-to { opacity: 0; }
@media (prefers-reduced-motion: reduce) { .pane > * { animation: none; } }

.legend { left: 24px; bottom: 16px; display: flex; flex-wrap: wrap; gap: 0.25rem var(--space-3); max-width: 22rem; padding: 0.625rem 0.875rem; list-style: none;
  border-radius: var(--radius-md); font-size: var(--fs-sm); color: var(--text-muted); z-index: 3; }
.legend li { display: inline-flex; align-items: center; gap: 0.375rem; white-space: nowrap; }
.legend-title { width: 100%; }
.ring { display: inline-block; width: 12px; height: 12px; border-radius: 50%; }
.mine-ring { border: 1.5px solid var(--accent); }
/* 지도의 흰 별을 작게 옮긴 표시 */
.mine-star { position: relative; width: 14px; height: 14px; }
.mine-star::before, .mine-star::after { content: ''; position: absolute; inset: 6.5px 0; background: var(--text); }
.mine-star::after { inset: 0 6.5px; }
.picked-ring { border: 1px dashed var(--text); }
/* 표로 넓게 편 동안은 범례가 패널에 반쯤 가려진다 */
.stage[data-view='wide'] .legend { display: none; }
/* 패널이 가리지 않은 빈자리 가운데 */
.empty-map { left: calc((100% - 424px) / 2); top: 50%; padding: 1rem; transform: translate(-50%, -50%); }

/* 처음 구성의 장바구니 바: 데스크톱은 지도 아래 왼쪽, 휴대폰은 시트 아래 맨 끝 */
/* 높이를 지도가 비켜 둔 높이(--bar)에 맞춰, 담은 종목이 늘어도 지도 이름표와 확대 단추를 덮지 않는다 */
.cart-bar { left: 24px; right: 448px; bottom: 24px; height: calc(var(--bar) - 24px); z-index: 5; }
.building .legend { top: 20px; bottom: auto; }

/* 휴대폰: 지도는 위, 사이드바는 아래 시트 */
@media (max-width: 48rem) {
  .pane { left: 0; right: 0; top: auto; bottom: 0; width: auto; transition: none; height: 58%; border-width: 1px 0 0; border-radius: var(--radius-lg) var(--radius-lg) 0 0; }
  .stage[data-view='detail'] .pane { height: 64%; }
  .cart-bar { left: 0; right: 0; bottom: 0; height: auto; border-width: 1px 0 0; border-radius: 0; }
  .stage.building .pane { bottom: var(--bar); height: 48%; }
  .stage[data-view='wide'] .pane { width: auto; height: 100%; border-radius: 0; }
  .legend { display: none; }
  .empty-map { left: 50%; top: 21%; }
  /* 누르는 것은 44px 이상(명세서 5.5). 공통 작은 단추·고르기 단추는 32px이라 패널 안에서 키운다 */
  .pane :deep(:is(.button.small, .seg button, select)) { min-height: 2.75rem; }
}
</style>
