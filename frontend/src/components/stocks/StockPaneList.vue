<script setup>
import SmoothFold from '../SmoothFold.vue'
import { computed, onUnmounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { api } from '../../api.js'
import ClusterDetail from '../clusters/ClusterDetail.vue'
import MyClusterShares from '../clusters/MyClusterShares.vue'
import GradeLabel from '../GradeLabel.vue'
import SearchBox from '../SearchBox.vue'
import StockLogo from '../StockLogo.vue'
import StockWideTable from './StockWideTable.vue'
import {
  BUILDER_TEXT, CLUSTER_CURATION_NOTE, CLUSTER_CURATION_TITLE, CLUSTER_INTRO, CLUSTER_MAP_LEAD, CLUSTER_MAP_NOTE, CLUSTER_SCOPE_NOTE, FALLBACK_BRANCH_NOTE, LOADING, MARKET_NAMES,
  MINE_EMPTY, PANE_NARROW, PANE_WIDE, PICKED_CLUSTER_NOTE, PICKED_REGION_NOTE, SCOPES, SCREEN_TEXT, STOCKS_TITLE, clusterOption, displayScore, formatKrwKo, gradeOf, timeText,
} from '../../copy.js'
import { latest } from '../../portfolio.js'
import { DEFAULT_SORT, holdingRows, listError, listParams, orderOf, scopeOf, scopeQuery, shortName, sortOf } from '../../stocks.js'
import { useFavoritesStore } from '../../stores/favorites.js'
import { usePortfolioStore } from '../../stores/portfolio.js'

// 종목 탭 사이드바의 목록 상태(명세서 5.2 /stocks). 조건은 주소에 두어 뒤로 가기와 링크 공유가 그대로 된다.
// 묶음을 고르면 목록 대신 그 묶음의 대표 종목(트리 members)을 보인다: 목록 API에 묶음 필터가 없다
const props = defineProps({
  tree: { type: Object, default: null },
  // 고른 묶음(findCluster 결과). 없으면 전체 목록
  found: { type: Object, default: null },
  // 지도에서 누른 닫힌 영역(findRegion 결과). found와 함께 오지 않는다
  region: { type: Object, default: null },
  // heldByCluster 결과(묶음 id → { riskShare, assets })
  held: { type: Map, default: () => new Map() },
  chips: { type: Array, default: () => [] },
  heldState: { type: String, default: 'none' },
  candidates: { type: Array, default: () => [] },
  wide: { type: Boolean, default: false },
  // 목록이 보이는 중인지. 상세 상태에서는 v-show로 감춰져 있다
  active: { type: Boolean, default: true },
  // 처음 구성(mode=builder)의 장바구니 키. 있으면 행마다 담기 단추를 두고 넓은 표·'내 종목'은 감춘다(담을 수 없는 자리다)
  cart: { type: Set, default: null },
})
const emit = defineEmits(['open', 'hover', 'pick', 'wide', 'add', 'toggle'])

const PAGE_SIZE = 50 // 명세서 4.3 /instruments 페이지 크기
const SORTS = [
  { value: 'value', label: '거래대금 높은 순' },
  { value: 'score', label: '위험 점수 높은 순' },
  { value: 'score-asc', label: '위험 점수 낮은 순' },
  { value: 'attention', label: '관심도 높은 순' },
]

const route = useRoute()
const router = useRouter()
const fav = useFavoritesStore()
const portfolio = usePortfolioStore()
// 별 오류는 스토어에 있어 다른 화면으로 따라가지 않게 떠날 때 비운다
onUnmounted(() => { fav.error = null })

const scope = computed(() => scopeOf(route.query))
const scopes = computed(() => (props.cart ? SCOPES.filter((s) => s.value !== 'mine') : SCOPES))
const data = ref(null)
const error = ref(null)
const loading = ref(false)
const turn = latest()
// 목록을 받은 때의 즐겨찾기 묶음(스토어는 별이 바뀔 때마다 새 Set으로 갈아 끼운다)
let favAtLoad = null

// 목록 API에 보낼 조건. 묶음을 골랐거나 '내 종목'이면 부르지 않는다. 문자열로 지켜봐 c·wide처럼 화면만 쓰는 키가 바뀔 때는 다시 받지 않는다
const listKey = computed(() => (props.found || props.region || scope.value === 'mine' ? null : listParams(route.query).toString()))
async function load(key) {
  if (key === null) return
  const token = turn.next()
  loading.value = true
  try {
    const body = await api(`/instruments?${key}`)
    if (!turn.isLatest(token)) return
    data.value = body
    error.value = null
    favAtLoad = fav.keys
  } catch (e) {
    if (!turn.isLatest(token)) return
    const r = listError(e.status, route.query)
    if (r.firstPage) {
      // push면 뒤로 가기가 다시 없는 쪽으로 돌아와 갇힌다
      const query = { ...route.query }
      delete query.page
      return router.replace({ query })
    }
    data.value = null
    error.value = r.message ?? e.detail ?? '목록을 불러오지 못했습니다.'
  } finally {
    if (turn.isLatest(token)) loading.value = false
  }
}
watch(listKey, load, { immediate: true })
// 즐겨찾기 범위: 상세에서 별을 바꾸고 돌아오면 조건(listKey)이 같아 다시 받지 않으므로, 받은 뒤 별이 바뀌었으면 돌아올 때 다시 받는다.
// 목록을 보는 중에 바로 다시 받지는 않는다(넓은 표에서 별을 누른 행이 손 아래에서 사라진다)
watch(() => props.active, (on) => {
  if (on && scope.value === 'fav' && favAtLoad !== fav.keys) load(listKey.value)
})

// 관심도 랭킹은 넓은 표만 쓴다(띠와 관심도 열). 처음 넓게 펼 때 한 번 받고, 검색 서버가 꺼지면(503) 띠를 숨기고 열은 '-'
const ranking = ref(null)
let rankingAsked = false
watch(() => props.wide, (on) => {
  if (!on || rankingAsked) return
  rankingAsked = true
  api('/ranking/attention').then((r) => { ranking.value = r }, () => {})
}, { immediate: true })

const mine = computed(() => holdingRows(portfolio.result, portfolio.rows))
// 트리 members에는 위험 점수가 없어 등급 자리에 1주 가격을 쓴다. 묶음마다 첫 행 위에 그 묶음 이름을 둔다
const regionRows = computed(() => (props.region?.children ?? []).flatMap((c) => c.members.map((m, i) => ({ ...m, head: i ? null : c }))))
const rows = computed(() => (props.region ? regionRows.value : scope.value === 'mine' ? mine.value : data.value?.results ?? []))
const heldSet = computed(() => new Set([...props.held.values()].flatMap((h) => h.assets.map((a) => `${a.market}:${a.symbol}`))))
const isHeld = (r) => r.held || heldSet.value.has(`${r.market}:${r.symbol}`)
// 처음 시작하는 사용자(처음 구성 또는 보유 없음): 위험 점수가 낮은 상위 3종목에 흐르는 빛 강조를 둔다(매수 신호 없이 위험 등급 기준)
const isStarter = computed(() => Boolean(props.cart) || (!portfolio.loading && !portfolio.rows.length))
const starterKeys = computed(() => {
  if (!isStarter.value || scope.value === 'mine') return new Set()
  return new Set(rows.value.filter((r) => r.total != null && gradeOf(r.total) <= 2 && !isHeld(r)).slice(0, 3).map((r) => `${r.market}:${r.symbol}`))
})
const isStarterPick = (r) => starterKeys.value.has(`${r.market}:${r.symbol}`)
const sectorOf = (r) => (r.is_etf ? 'ETF' : r.sector ?? null)
const count = computed(() => (props.found ? props.found.child.size : props.region ? props.region.size : scope.value === 'mine' ? mine.value.length : data.value?.count ?? null))
const page = computed(() => Number(route.query.page) || 1)
const pages = computed(() => (data.value ? Math.max(1, Math.ceil(data.value.count / PAGE_SIZE)) : 1))
const asOfText = computed(() => {
  const a = data.value?.as_of ?? {}
  return [a.kr && `국내 ${a.kr}`, a.us && `미국 ${a.us}`].filter(Boolean).join(' · ')
})

const sortValue = computed(() => (sortOf(route.query) === 'score' && orderOf(route.query) === 'asc' ? 'score-asc' : sortOf(route.query)))
// push: 뒤로 가기가 이전 정렬로 돌아간다. 쪽 번호는 새 정렬의 첫 쪽으로
function setSort(value) {
  const [key, asc] = value.split('-')
  const query = { ...route.query, sort: key === DEFAULT_SORT ? undefined : key, order: asc ? 'asc' : undefined }
  delete query.page
  router.push({ query })
}
const setScope = (s) => router.replace({ query: scopeQuery(route.query, s) })
const goPage = (n) => router.push({ query: { ...route.query, page: n > 1 ? n : undefined } })
// 목록 조건만 지운다. 고른 묶음·넓게 보기는 목록 조건이 아니라 남긴다
function resetFilters() {
  const { c, wide, mode } = route.query
  router.replace({ query: { c, wide, mode } })
}

// 위험 기여는 포트폴리오마다 따로 계산한 값이라 지금 고른 포트폴리오 기준임을 밝힌다
const portfolioLabel = computed(() => (portfolio.current && !portfolio.loading ? `${portfolio.current.name} 기준${portfolio.dirty ? SCREEN_TEXT.withEdits : ''}` : ''))
// 고르기 상자는 optgroup을 겹칠 수 없어 스타일 이름을 상위 묶음 이름 앞에 붙인다
const groupLabel = (p) => [props.tree?.styles?.find((s) => s.id === p.style)?.name, p.name].filter(Boolean).join(' › ')
const label = (s) => shortName(s.name, s.market) || s.symbol
// 묶음 숫자(중앙값·어제 등락)의 기준일. 명세서 5.5: 계산값 옆에 기준일을 쓴다
const treeAsOf = computed(() => (props.tree?.as_of ? timeText(props.tree.as_of, { dateOnly: true }) : ''))
</script>

<template>
  <section class="view" aria-labelledby="stocks-title">
    <div class="pane-head">
      <div class="head-row">
        <h1 id="stocks-title">{{ STOCKS_TITLE }} <span v-if="count != null" class="n">{{ count.toLocaleString('ko-KR') }}</span></h1>
        <!-- 묶음을 고른 동안은 표로 펼 목록이 없다(대표 종목 스무 개뿐) -->
        <button v-if="!found && !region && !cart" type="button" class="button small secondary" @click="emit('wide', !wide)">{{ wide ? PANE_NARROW : PANE_WIDE }}</button>
      </div>
      <!-- 목록 API에 이름 검색이 없어 목록을 거르지 않고, 고르면 바로 그 종목 상세를 연다 -->
      <SearchBox label="종목 검색" @select="emit('open', $event)" />
      <div v-if="!found && !region" class="tools">
        <div v-slide class="seg" role="group" aria-label="보기 범위">
          <button v-for="s in scopes" :key="s.value" type="button" :aria-pressed="scope === s.value" @click="setScope(s.value)">{{ s.label }}</button>
        </div>
        <label v-if="!wide && scope !== 'mine'"><span class="sr-only">정렬</span>
          <select :value="sortValue" @change="setSort($event.target.value)">
            <option v-for="s in SORTS" :key="s.value" :value="s.value">{{ s.label }}</option>
          </select>
        </label>
      </div>
      <!-- 키보드·화면 낭독기로 묶음을 고르는 유일한 길이다(지도는 aria-hidden) -->
      <label class="pick">
        <span class="cap">묶음 고르기</span>
        <select :value="found?.child.id ?? region?.id ?? ''" :disabled="!tree" @change="emit('pick', $event.target.value)">
          <option value="">고르지 않음</option>
          <option v-if="region" :value="region.id">{{ region.name }}</option>
          <optgroup v-for="p in tree?.parents ?? []" :key="p.id" :label="groupLabel(p)">
            <option v-for="c in p.children" :key="c.id" :value="c.id">{{ clusterOption(c) }}</option>
          </optgroup>
        </select>
      </label>
    </div>

    <div class="pane-body">
      <p v-if="fav.error" class="form-error" role="alert">{{ fav.error }}</p>

      <template v-if="found">
        <ClusterDetail :found="found" :as-of="treeAsOf" :held="held.get(found.child.id)" :busy="portfolio.loading" :cart="cart" @toggle="emit('toggle', $event)" @add="emit('add', $event)" @open="emit('open', $event)" />
        <SmoothFold v-if="candidates.length" class="fold">
          <template #summary>{{ CLUSTER_CURATION_TITLE }}</template>
          <ul class="cands">
            <li v-for="c in candidates" :key="`${c.market}:${c.symbol}`">
              <span class="who"><button type="button" class="name-btn" @click="emit('open', c)">{{ label(c) }}</button><span class="cap">{{ c.cluster_name }}</span></span>
              <span class="grade"><GradeLabel :grade="c.grade" /></span>
            </li>
          </ul>
          <p class="cap">{{ CLUSTER_CURATION_NOTE }}</p>
        </SmoothFold>
        <p class="cap note">{{ PICKED_CLUSTER_NOTE }} <button type="button" class="link-btn" @click="emit('pick', '')">묶음 풀기</button></p>
      </template>

      <template v-else>
        <MyClusterShares v-if="!wide && !cart && !region" :chips="chips" :state="heldState" :error="portfolio.error" :portfolio-label="portfolioLabel" @pick="emit('pick', $event)" />

        <p v-if="region" class="cap note">{{ PICKED_REGION_NOTE }} <button type="button" class="link-btn" @click="emit('pick', '')">묶음 풀기</button></p>
        <template v-else-if="scope === 'mine'">
          <p v-if="portfolio.loading && !mine.length" class="empty row-pad" role="status">{{ LOADING }}</p>
          <!-- 보유를 받지 못했을 때 '없음'이라고 단정하지 않는다 -->
          <p v-else-if="!mine.length && portfolio.error" class="empty row-pad">{{ portfolio.error }}</p>
          <p v-else-if="!mine.length" class="empty row-pad">{{ MINE_EMPTY }}</p>
        </template>
        <div v-else-if="error" class="form-error" role="alert">
          {{ error }}
          <button type="button" class="button secondary small" @click="resetFilters">조건 초기화</button>
        </div>
        <div v-else-if="!data" aria-busy="true">
          <p class="sr-only" role="status">{{ LOADING }}</p>
          <span v-for="n in 8" :key="n" class="skeleton row-skel"></span>
        </div>
        <p v-else-if="!data.results.length" class="empty row-pad">{{ scope === 'fav' ? SCREEN_TEXT.watchEmpty : SCREEN_TEXT.stocksEmpty }}</p>

        <!-- 0건이어도 그린다: 필터가 표와 함께 사라지면 조건을 되돌릴 곳이 없다 -->
        <StockWideTable v-if="wide && scope !== 'mine' && data" :data="data" :is-held="isHeld" :loading="loading" :ranking="ranking" @open="emit('open', $event)" />
        <!-- 목록을 벗어나면 지도의 묶음 강조를 푼다 -->
        <ul v-else-if="rows.length" class="slist" :aria-busy="loading" @pointerleave="emit('hover', null)">
          <template v-for="(r, idx) in rows" :key="`${r.market}:${r.symbol}`">
          <li v-if="r.head" class="group"><button type="button" class="name-btn" @click="emit('pick', r.head.id)">{{ r.head.name }}</button> <span class="cap">{{ r.head.size }}종목</span></li>
          <li :class="{ pickable: cart, 'starter-hl': isStarterPick(r) }" :style="isStarterPick(r) ? { '--sd': `${(idx % 3) * 0.7}s` } : null">
            <button type="button" class="srow" @click="emit('open', r)" @pointerenter="emit('hover', r)" @focus="emit('hover', r)" @blur="emit('hover', null)">
              <StockLogo :market="r.market" :symbol="r.symbol" />
              <span class="who">
                <span class="nm">{{ label(r) }}<span v-if="isHeld(r)" class="chip">{{ cart ? '담음' : '보유' }}</span><span v-else-if="isStarterPick(r)" class="chip starter-chip">위험 낮음</span></span>
                <span class="meta">{{ MARKET_NAMES[r.market] }} · {{ r.symbol }}<template v-if="sectorOf(r)"> · {{ sectorOf(r) }}</template></span>
              </span>
              <!-- 점 색은 종목 위험 등급이다(지도의 묶음 색은 변동성 단계). 색에는 늘 등급 이름을 함께 쓴다(명세서 5.5) -->
              <span class="grade">
                <template v-if="region">{{ r.price_krw ? formatKrwKo(r.price_krw) : '' }}</template>
                <template v-else-if="r.total != null"><GradeLabel :grade="gradeOf(r.total)" /> <b class="n">{{ displayScore(r.total) }}</b></template>
                <span v-else class="cap">점수 없음</span>
              </span>
            </button>
            <button v-if="cart" type="button" class="button small secondary" :aria-pressed="cart.has(`${r.market}:${r.symbol}`)" :aria-label="`${label(r)} ${BUILDER_TEXT.pick}`"
              @click="emit('toggle', r)">{{ cart.has(`${r.market}:${r.symbol}`) ? '빼기' : BUILDER_TEXT.pick }}</button>
          </li>
          </template>
        </ul>

        <nav v-if="!region && scope !== 'mine' && data && pages > 1" class="pager" aria-label="쪽 이동">
          <button type="button" class="button secondary small" :disabled="!data.previous" @click="goPage(page - 1)">이전</button>
          <span>{{ page }} / {{ pages }}쪽</span>
          <button type="button" class="button secondary small" :disabled="!data.next" @click="goPage(page + 1)">다음</button>
        </nav>
        <p v-if="!region && scope !== 'mine' && asOfText" class="cap note">기준일 {{ asOfText }}</p>

        <!-- 지도 아래에 있던 업종 묶음 표와 지도 설명(사용자 결정 2026-12-22: 표로 넓게 아래에 접어 둔다) -->
        <SmoothFold v-if="wide && tree" class="fold">
          <template #summary>업종 묶음</template>
          <p class="cap">{{ FALLBACK_BRANCH_NOTE }}</p>
          <div v-if="tree.fallback.length" class="table-scroll">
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
                    <template v-for="(s, i) in f.top" :key="`${s.market}:${s.symbol}`">{{ i ? ', ' : '' }}<button type="button" class="name-btn" @click="emit('open', s)">{{ label(s) }}</button></template>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
          <p class="cap">{{ CLUSTER_MAP_LEAD }}</p>
          <p class="cap">{{ CLUSTER_INTRO }}</p>
          <p class="cap">{{ CLUSTER_MAP_NOTE }}</p>
          <p class="cap">{{ CLUSTER_SCOPE_NOTE }}</p>
        </SmoothFold>
      </template>
    </div>
  </section>
</template>

<style scoped>
.view { display: flex; flex-direction: column; flex: 1; min-height: 0; }
.pane-head { display: flex; flex-direction: column; gap: var(--space-2); padding: 1rem 1.25rem 0.75rem; border-bottom: 1px solid var(--border); }
/* 목록이 아래로 이어진다는 표시로 끝 1.75rem을 흐린다. 안쪽 여백이 같은 높이라 맨 끝까지 내리면 마지막 줄은 흐려지지 않는다 */
/* position: 안의 .sr-only(absolute)가 바깥 패널을 기준으로 놓이면 패널이 그만큼 늘어나, 초점이 옮겨 갈 때 패널째 밀려 머리가 잘린다 */
.pane-body { position: relative; flex: 1; min-height: 0; overflow-y: auto; padding: 0 1.25rem 1.75rem; -webkit-mask-image: linear-gradient(black calc(100% - 1.75rem), transparent); mask-image: linear-gradient(black calc(100% - 1.75rem), transparent); }
.head-row { display: flex; align-items: center; justify-content: space-between; gap: var(--space-2); }
.head-row h1 { margin: 0; font-weight: 700; }
.head-row .n { font-size: var(--fs-md); color: var(--accent); font-weight: 400; }
.n { font-variant-numeric: tabular-nums; }
.cap { margin: 0; font-size: var(--fs-sm); color: var(--text-muted); }
.note { padding: 0.75rem 0 0; }
.tools { display: flex; align-items: center; justify-content: space-between; gap: var(--space-2); flex-wrap: wrap; }
.pick { display: flex; flex-direction: column; gap: var(--space-1); }
.pick select { width: 100%; }
.row-pad { padding: 1rem 0; }
.form-error { display: flex; align-items: center; gap: var(--space-2); margin-top: var(--space-2); }

/* 압축 목록: 한 줄에 이름·시장·코드·업종, 오른쪽에 등급 점과 이름·점수. 나머지 열은 '표로 넓게'에서 본다 */
.slist { list-style: none; margin: 0; padding: 0; }
.slist[aria-busy='true'] { opacity: 0.6; }
.slist li { position: relative; border-bottom: 1px solid var(--border); overflow: hidden; }
/* 처음 시작하는 사용자의 위험 등급이 낮은 참고 종목: 흐르는 빛 하이라이팅(명세서 5.5 예외) */
.slist li.starter-hl { border-left: 2px solid var(--accent); border-radius: var(--radius-sm); padding-left: 0.5rem; background: rgb(156 192 255 / 0.06); }
.slist li.starter-hl::after {
  content: ''; position: absolute; inset: 0; pointer-events: none;
  background: linear-gradient(108deg, transparent 22%, rgb(156 192 255 / 0.16) 48%, rgb(255 255 255 / 0.1) 52%, transparent 78%);
  transform: translateX(-110%);
  animation: light-sweep 3.8s ease-in-out var(--sd, 0s) infinite;
}
.starter-chip { border-color: var(--accent); color: var(--accent); }
@keyframes light-sweep {
  0%, 35% { transform: translateX(-110%); opacity: 0; }
  55% { opacity: 1; }
  85%, 100% { transform: translateX(120%); opacity: 0; }
}
@media (prefers-reduced-motion: reduce) { .slist li.starter-hl::after { animation: none; } }
.slist .group { padding: var(--space-3) 0 var(--space-1); font-size: var(--fs-sm); }
.srow { display: grid; grid-template-columns: auto minmax(0, 1fr) auto; gap: var(--space-2); align-items: center; width: 100%; min-height: 3.25rem; padding: 0.5rem 0.5rem;
  border: 0; border-radius: var(--radius-sm); background: none; color: var(--text); font: inherit; text-align: left; cursor: pointer; transition: background-color 150ms; }
.srow:hover, .srow:focus-visible { background: var(--background); }
.who { display: flex; flex-direction: column; min-width: 0; }
.nm { font-weight: 600; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.nm .chip { margin-left: 0.375rem; font-weight: 400; }
.meta { font-size: var(--fs-sm); color: var(--text-muted); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.grade { display: inline-flex; align-items: center; gap: 0.375rem; font-size: var(--fs-sm); white-space: nowrap; }
.grade b { min-width: 1.4rem; text-align: right; }
.slist .pickable { display: grid; grid-template-columns: minmax(0, 1fr) auto; align-items: center; gap: var(--space-2); }
.row-skel { height: 2.75rem; margin-top: 2px; }
.pager { display: flex; align-items: center; gap: var(--space-3); padding-top: 0.75rem; font-size: var(--fs-sm); }

.fold { margin-top: var(--space-3); }
.fold .cap { margin-bottom: var(--space-2); }
.cands { list-style: none; margin: 0 0 var(--space-1); padding: 0; font-size: var(--fs-sm); }
.cands li { display: flex; justify-content: space-between; gap: var(--space-2); padding: 0.4rem 0; border-top: 1px solid var(--border); }
.name-btn, .link-btn { padding: 0; border: 0; background: none; font: inherit; color: var(--text); cursor: pointer; text-align: left; transition: color 150ms; }
.name-btn { font-weight: 600; }
.name-btn:hover, .link-btn:hover { color: var(--accent); }
.link-btn { color: var(--accent); text-decoration: underline; text-underline-offset: 3px; }
.tops { font-size: var(--fs-sm); }
.tops .name-btn { font-weight: 400; }
.keep { white-space: nowrap; }

@media (max-width: 48rem) {
  .pane-head { padding: 0.75rem var(--space-3) 0.625rem; }
  .pane-body { padding: 0 var(--space-3) 1.75rem; }
  .srow { min-height: 3.5rem; }
  .name-btn, .link-btn { min-height: 2.75rem; }
  .cands .name-btn, .tops .name-btn { display: inline-flex; align-items: center; }
}
</style>
