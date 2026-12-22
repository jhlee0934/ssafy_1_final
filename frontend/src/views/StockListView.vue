<script setup>
import { computed, onUnmounted, ref, watch } from 'vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'
import { api } from '../api.js'
import AttentionStrip from '../components/stocks/AttentionStrip.vue'
import SearchBox from '../components/SearchBox.vue'
import BranchBars from '../components/stocks/BranchBars.vue'
import GradeLabel from '../components/GradeLabel.vue'
import SentimentStrip from '../components/SentimentStrip.vue'
import StarButton from '../components/StarButton.vue'
import Term from '../components/Term.vue'
import { SCREEN_TEXT, STOCK_CLUSTER_LINK, FLAG_TEXT, GRADE_NAMES, LOADING, US_PRICE_BRANCH_NOTE, displayScore, formatKrw, largeKrw, gradeOf } from '../copy.js'
import { latest } from '../portfolio.js'
import { useAuthStore } from '../stores/auth.js'
import { useFavoritesStore } from '../stores/favorites.js'
import { BRANCHES, SECTORS, SORT_COLUMNS, ZONES, listError, listParams, nextSort, orderOf, shortName, sortOf } from '../stocks.js'

const PAGE_SIZE = 50 // 명세서 4.3 /instruments 페이지 크기
const MARKETS = [{ value: '', label: '전체 시장' }, { value: 'kr', label: '국내' }, { value: 'us', label: '미국' }]
const FLAG_SHORT = { new_listing: '신규 상장', insufficient: '자료 부족', suspended: '체결 없음' }

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()
const fav = useFavoritesStore()
// 별 오류는 스토어에 있어 다른 화면으로 따라가지 않게 떠날 때 비운다
onUnmounted(() => { fav.error = null })
const data = ref(null)
const error = ref(null)
const loading = ref(false)
const turn = latest()

// 목록 조건은 주소에 둔다: 뒤로 가기와 링크 공유가 그대로 된다
const filters = computed(() => ({
  market: route.query.market ?? '',
  zone: route.query.zone ?? '',
  watch: route.query.watch === '1',
  sector: route.query.sector ?? '',
  grade: route.query.grade ?? '',
  sort: sortOf(route.query),
  order: orderOf(route.query),
}))
const page = computed(() => Number(route.query.page) || 1)
const pages = computed(() => (data.value ? Math.max(1, Math.ceil(data.value.count / PAGE_SIZE)) : 1))
const hasUs = computed(() => data.value?.results.some((r) => r.market === 'us'))
const asOfText = computed(() => {
  const a = data.value?.as_of ?? {}
  return [a.kr && `국내 ${a.kr}`, a.us && `미국 ${a.us}`].filter(Boolean).join(' · ')
})

function setFilter(key, value) {
  const query = { ...route.query, [key]: value || undefined }
  delete query.page
  router.replace({ query })
}
// push: 뒤로 가기가 이전 정렬로 돌아간다. 쪽 번호는 새 정렬의 첫 쪽으로
function sortBy(key) {
  const query = { ...route.query, ...nextSort(filters.value, key) }
  delete query.page
  for (const k of ['sort', 'order']) if (query[k] === undefined) delete query[k]
  router.push({ query })
}
// 방향은 기호 대신 글자로 쓴다(명세서 5.5)
const arrow = (key) => (filters.value.sort === key ? (filters.value.order === 'asc' ? ' 낮은 순' : ' 높은 순') : '')
const ariaSort = (key) => (filters.value.sort === key ? (filters.value.order === 'asc' ? 'ascending' : 'descending') : undefined)

// 관심도 랭킹은 한 번 받아 위쪽 띠와 관심도 열에 함께 쓴다. 검색 서버가 꺼지면(503) 띠를 숨기고 열은 '-'
const ranking = ref(null)
api('/ranking/attention').then((r) => { ranking.value = r }, () => {})
const attentionRatios = computed(() => new Map((ranking.value?.results ?? []).map((r) => [`${r.market}:${r.symbol}`, r.ratio])))
const attentionOf = (r) => attentionRatios.value.get(`${r.market}:${r.symbol}`) ?? null

function goPage(n) {
  router.push({ query: { ...route.query, page: n > 1 ? n : undefined } })
}
function resetFilters() {
  router.replace({ query: {} })
}

async function load() {
  const token = turn.next()
  loading.value = true
  try {
    const body = await api(`/instruments?${listParams(route.query)}`)
    if (!turn.isLatest(token)) return
    data.value = body
    error.value = null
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
    error.value = r.login ? SCREEN_TEXT.watchLogin : (r.message ?? e.detail ?? '목록을 불러오지 못했습니다.')
  } finally {
    if (turn.isLatest(token)) loading.value = false
  }
}
watch(() => route.query, load, { immediate: true })
</script>

<template>
  <section class="page" aria-labelledby="stocks-title">
    <header class="head">
      <h1 id="stocks-title">전체 종목</h1>
      <p v-if="data" class="muted">{{ data.count.toLocaleString('ko-KR') }}개 · 기준일 {{ asOfText }}</p>
      <!-- 임시: 머리 띠에서 검색창과 '종목 묶음'이 빠져 여기서 찾고 간다. 종목 탭 개편(다음 카드)이 지도와 사이드바 검색을 합치면 지운다 -->
      <div class="bridge">
        <SearchBox class="find" label="종목 검색" @select="(i) => router.push(`/stocks/${i.market}/${i.symbol}`)" />
        <RouterLink to="/clusters" class="link">{{ STOCK_CLUSTER_LINK }}</RouterLink>
      </div>
    </header>

    <SentimentStrip />

    <AttentionStrip v-if="ranking?.results?.length" :ranking="ranking" />

    <form class="filters" @submit.prevent>
      <label>시장
        <select :value="filters.market" @change="setFilter('market', $event.target.value)">
          <option v-for="m in MARKETS" :key="m.value" :value="m.value">{{ m.label }}</option>
        </select>
      </label>
      <label>유형
        <select :value="filters.zone" @change="setFilter('zone', $event.target.value)">
          <option v-for="z in ZONES" :key="z.value" :value="z.value">{{ z.label }}</option>
        </select>
      </label>
      <label>업종
        <select :value="filters.sector" @change="setFilter('sector', $event.target.value)">
          <option value="">전체 업종</option>
          <option v-for="s in SECTORS" :key="s" :value="s">{{ s }}</option>
        </select>
      </label>
      <label>등급
        <select :value="filters.grade" @change="setFilter('grade', $event.target.value)">
          <option value="">전체 등급</option>
          <option v-for="(g, i) in GRADE_NAMES" :key="g" :value="String(i + 1)">{{ g }}</option>
        </select>
      </label>
      <label v-if="auth.user" class="check">
        <input type="checkbox" :checked="filters.watch" @change="setFilter('watch', $event.target.checked ? '1' : '')">즐겨찾기만
      </label>
      <!-- 머리글 정렬만으로는 정렬할 수 있다는 것이 잘 보이지 않아 같은 상태를 쓰는 버튼을 위에도 둔다 -->
      <div class="sort-pick">
        <span id="sort-label">정렬</span>
        <div class="seg" role="group" aria-labelledby="sort-label">
          <button v-for="c in SORT_COLUMNS" :key="c.key" type="button" :aria-pressed="filters.sort === c.key" @click="sortBy(c.key)">{{ c.label }}<span class="dir">{{ arrow(c.key) }}</span></button>
        </div>
      </div>
    </form>

    <p v-if="fav.error" class="form-error" role="alert">{{ fav.error }}</p>
    <div v-if="error" class="form-error" role="alert">
      {{ error }}
      <button v-if="Object.keys(route.query).length" type="button" class="button secondary small" @click="resetFilters">조건 초기화</button>
    </div>

    <template v-else-if="data">
      <p class="caption">
        <Term k="risk_score" />{{ SCREEN_TEXT.scoreLegend }}
        <template v-if="hasUs"><br>{{ US_PRICE_BRANCH_NOTE }}</template>
      </p>
      <p v-if="!data.results.length" class="empty">{{ filters.watch ? SCREEN_TEXT.watchEmpty : SCREEN_TEXT.stocksEmpty }}</p>
      <div v-else class="table-scroll">
      <table class="data-table list" :aria-busy="loading">
        <thead>
          <tr>
            <!-- 별은 행 머리(th) 밖 칸에 둔다. 안에 두면 스크린리더가 칸마다 버튼 이름까지 행 머리로 읽는다 -->
            <th v-if="auth.user" scope="col" class="star-col"><span class="sr-only">즐겨찾기</span></th>
            <th scope="col">종목</th><th scope="col">업종</th>
            <th scope="col" class="num" :aria-sort="ariaSort('score')"><button type="button" class="sort" @click="sortBy('score')">{{ SORT_COLUMNS[0].label }}<span class="dir" aria-hidden="true">{{ arrow('score') }}</span></button></th>
            <!-- 요인 이름은 행마다 쓰지 않고 머리에 한 번, 아래 막대 넷과 같은 4칸 격자로 맞춘다(BranchBars compact) -->
            <th scope="col" class="factors-head">
              <Term k="risk_factors">세부 요인</Term>
              <span class="factor-names" aria-hidden="true"><span v-for="b in BRANCHES" :key="b.key">{{ b.short }}</span></span>
            </th>
            <th v-for="c in SORT_COLUMNS.slice(1)" :key="c.key" scope="col" class="num" :aria-sort="ariaSort(c.key)">
              <button type="button" class="sort" @click="sortBy(c.key)">{{ c.label }}<span class="dir" aria-hidden="true">{{ arrow(c.key) }}</span></button>
            </th>
            <th scope="col">표시</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="r in data.results" :key="`${r.market}:${r.symbol}`">
            <td v-if="auth.user" class="star-col"><StarButton :market="r.market" :symbol="r.symbol" :name="shortName(r.name, r.market)" /></td>
            <th scope="row">
              <RouterLink :to="`/stocks/${r.market}/${r.symbol}`" class="name" :title="shortName(r.name, r.market) !== r.name ? r.name : undefined">{{ shortName(r.name, r.market) }}</RouterLink>
              <span class="code">{{ r.market === 'kr' ? '국내' : '미국' }} · {{ r.symbol }}</span>
            </th>
            <td class="sector">{{ r.is_etf ? 'ETF' : (r.sector ?? '-') }}</td>
            <td class="num">
              <template v-if="r.total !== null">
                <strong>{{ displayScore(r.total) }}</strong>
                <GradeLabel class="grade" :grade="gradeOf(r.total)" />
              </template>
              <span v-else class="muted">없음</span>
            </td>
            <td><BranchBars :score="r" compact /></td>
            <td class="num"><span v-if="r.value_krw != null" :title="formatKrw(r.value_krw)">{{ largeKrw(r.value_krw) }}</span><template v-else>-</template></td>
            <!-- 랭킹은 상위 10만 준다(feed/es.py TOP). 나머지의 '-'가 '자료 없음'으로 읽히지 않게 이유를 붙인다 -->
            <td class="num"><template v-if="attentionOf(r) != null">{{ attentionOf(r).toFixed(1) }}배</template><span v-else :title="ranking ? '관심도 상위 10에 들지 않음' : undefined">-</span></td>
            <td>
              <span v-for="f in r.flags" :key="f" class="chip flag" :title="FLAG_TEXT[f]">{{ FLAG_SHORT[f] ?? f }}</span>
            </td>
          </tr>
        </tbody>
      </table>
      </div>

      <nav v-if="pages > 1" class="pager" aria-label="쪽 이동">
        <button type="button" class="button secondary small" :disabled="!data.previous" @click="goPage(page - 1)">이전</button>
        <span>{{ page }} / {{ pages }}쪽</span>
        <button type="button" class="button secondary small" :disabled="!data.next" @click="goPage(page + 1)">다음</button>
      </nav>
    </template>
    <div v-else-if="loading" aria-busy="true">
      <p class="sr-only" role="status">{{ LOADING }}</p>
      <span v-for="n in 8" :key="n" class="skeleton row-skel"></span>
    </div>
  </section>
</template>

<style scoped>
.head { display: flex; align-items: baseline; gap: var(--space-3); flex-wrap: wrap; }
.head h1 { margin: 0; }
.head p { margin: 0; }
.bridge { margin-left: auto; display: flex; align-items: center; gap: var(--space-3); flex-wrap: wrap; }
.bridge .find { width: 16rem; }
@media (max-width: 48rem) { .bridge { width: 100%; margin-left: 0; } .bridge .find { flex: 1 1 100%; width: auto; } .bridge a { display: inline-flex; align-items: center; min-height: 2.75rem; } }
.filters { display: flex; gap: var(--space-2); flex-wrap: wrap; }
.filters { align-items: flex-end; }
.filters label, .sort-pick { display: flex; flex-direction: column; gap: var(--space-1); font-size: var(--fs-sm); color: var(--text-muted); }
.filters .check { flex-direction: row; align-items: center; gap: var(--space-1); min-height: 2.25rem; color: var(--text); }
.dir { font-weight: 400; }
.list[aria-busy='true'] { opacity: 0.6; }
.list th, .list td { padding-top: var(--space-2); padding-bottom: var(--space-2); vertical-align: middle; }
.list tbody th { font-weight: 400; max-width: 16rem; }
.factors-head { vertical-align: bottom; }
.factor-names { display: grid; grid-template-columns: repeat(4, 1fr); gap: var(--space-1); min-width: 12rem; margin-top: 0.125rem; font-weight: 400; }
.list .star-col { width: 2rem; padding-right: 0; }
.name { display: block; font-weight: 600; color: var(--text); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.name:hover { color: var(--accent); }
.code { font-size: var(--fs-sm); color: var(--text-muted); }
.grade { display: block; font-size: var(--fs-sm); color: var(--text-muted); }
.row-skel { height: 2.75rem; margin-top: 2px; }
.sector { white-space: nowrap; }
.sort { padding: 0; border: 0; background: none; font: inherit; color: inherit; cursor: pointer; white-space: nowrap; }
.sort:hover { color: var(--text); }
.flag { margin: 0 var(--space-1) var(--space-1) 0; cursor: help; }
.pager { display: flex; align-items: center; gap: var(--space-3); font-size: var(--fs-sm); }
.form-error { display: flex; align-items: center; gap: var(--space-2); }
</style>
