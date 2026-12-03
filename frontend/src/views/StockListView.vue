<script setup>
import { computed, ref, watch } from 'vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'
import { api } from '../api.js'
import BranchBars from '../components/stocks/BranchBars.vue'
import Term from '../components/Term.vue'
import { FLAG_TEXT, GRADE_NAMES, US_PRICE_BRANCH_NOTE, displayScore, gradeName, gradeOf } from '../copy.js'
import { latest } from '../portfolio.js'
import { SECTORS, listError, listParams } from '../stocks.js'

const PAGE_SIZE = 50 // 명세서 4.3 /instruments 페이지 크기
const MARKETS = [{ value: '', label: '전체 시장' }, { value: 'kr', label: '국내' }, { value: 'us', label: '미국' }]
const FLAG_SHORT = { new_listing: '신규 상장', insufficient: '자료 부족', suspended: '체결 없음' }

const route = useRoute()
const router = useRouter()
const data = ref(null)
const error = ref(null)
const loading = ref(false)
const turn = latest()

// 목록 조건은 주소에 둔다: 뒤로 가기와 링크 공유가 그대로 된다
const filters = computed(() => ({
  market: route.query.market ?? '',
  sector: route.query.sector ?? '',
  grade: route.query.grade ?? '',
  sort: route.query.sort ?? 'score',
  order: route.query.order ?? 'desc',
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
    error.value = r.message ?? e.detail ?? '목록을 불러오지 못했습니다.'
  } finally {
    if (turn.isLatest(token)) loading.value = false
  }
}
watch(() => route.query, load, { immediate: true })
</script>

<template>
  <section class="stocks" aria-labelledby="stocks-title">
    <header class="head">
      <h1 id="stocks-title">전체 종목</h1>
      <p v-if="data" class="muted">{{ data.count.toLocaleString('ko-KR') }}개 · 기준일 {{ asOfText }}</p>
    </header>

    <form class="filters" @submit.prevent>
      <label>시장
        <select :value="filters.market" @change="setFilter('market', $event.target.value)">
          <option v-for="m in MARKETS" :key="m.value" :value="m.value">{{ m.label }}</option>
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
      <label>정렬
        <select :value="filters.sort" @change="setFilter('sort', $event.target.value === 'score' ? '' : $event.target.value)">
          <option value="score">위험 점수</option>
          <option value="value">거래대금</option>
        </select>
      </label>
      <label>순서
        <select :value="filters.order" @change="setFilter('order', $event.target.value === 'desc' ? '' : $event.target.value)">
          <option value="desc">높은 순</option>
          <option value="asc">낮은 순</option>
        </select>
      </label>
    </form>

    <div v-if="error" class="form-error" role="alert">
      {{ error }}
      <button v-if="Object.keys(route.query).length" type="button" class="button secondary small" @click="resetFilters">조건 초기화</button>
    </div>

    <template v-else-if="data">
      <p class="legend">
        <Term k="risk_score" />는 같은 시장 종목 안에서 매긴 0~100점이고, 막대는 가격 변동·하락·유동성·재무 네 갈래입니다.
        <template v-if="hasUs"><br>{{ US_PRICE_BRANCH_NOTE }}</template>
      </p>
      <p v-if="!data.results.length" class="muted">조건에 맞는 종목이 없습니다.</p>
      <table v-else class="list" :aria-busy="loading">
        <thead>
          <tr>
            <th scope="col">종목</th><th scope="col">업종</th><th scope="col" class="num">위험 점수</th>
            <th scope="col">네 갈래</th><th scope="col">표시</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="r in data.results" :key="`${r.market}:${r.symbol}`">
            <th scope="row">
              <RouterLink :to="`/stocks/${r.market}/${r.symbol}`" class="name">{{ r.name }}</RouterLink>
              <span class="code">{{ r.market === 'kr' ? '국내' : '미국' }} · {{ r.symbol }}</span>
            </th>
            <td>{{ r.is_etf ? 'ETF' : (r.sector ?? '-') }}</td>
            <td class="num">
              <template v-if="r.total !== null">
                <strong>{{ displayScore(r.total) }}</strong>
                <span class="grade"><span class="dot" :style="{ background: `var(--grade-${gradeOf(r.total)})` }" />{{ gradeName(r.total) }}</span>
              </template>
              <span v-else class="muted">없음</span>
            </td>
            <td><BranchBars :score="r" compact /></td>
            <td>
              <span v-for="f in r.flags" :key="f" class="flag" :title="FLAG_TEXT[f]">{{ FLAG_SHORT[f] ?? f }}</span>
            </td>
          </tr>
        </tbody>
      </table>

      <nav v-if="pages > 1" class="pager" aria-label="쪽 이동">
        <button type="button" class="button secondary small" :disabled="!data.previous" @click="goPage(page - 1)">이전</button>
        <span>{{ page }} / {{ pages }}쪽</span>
        <button type="button" class="button secondary small" :disabled="!data.next" @click="goPage(page + 1)">다음</button>
      </nav>
    </template>
    <p v-else-if="loading" class="muted">불러오는 중…</p>
  </section>
</template>

<style scoped>
.stocks { display: flex; flex-direction: column; gap: 1rem; }
.head { display: flex; align-items: baseline; gap: 1rem; flex-wrap: wrap; }
.head h1 { font-size: 1.4rem; margin: 0; }
.head p { margin: 0; }
.filters { display: flex; gap: 0.75rem; flex-wrap: wrap; }
.filters label { display: flex; flex-direction: column; gap: 0.2rem; font-size: 0.8rem; color: var(--text-muted); }
.filters select { padding: 0.35rem 0.5rem; border: 1px solid var(--border); border-radius: 6px; font: inherit; color: var(--text); background: var(--surface); }
.filters select:focus-visible { outline: 2px solid var(--accent); outline-offset: 1px; }
.legend { margin: 0; font-size: 0.8rem; color: var(--text-muted); line-height: 1.6; }
.list { width: 100%; border-collapse: collapse; background: var(--surface); border: 1px solid var(--border); border-radius: 10px; font-size: 0.9rem; }
.list[aria-busy='true'] { opacity: 0.6; }
.list th, .list td { padding: 0.5rem 0.75rem; text-align: left; vertical-align: middle; border-top: 1px solid var(--border); }
.list thead th { border-top: 0; font-weight: 500; color: var(--text-muted); font-size: 0.8rem; }
.list tbody th { font-weight: 400; }
.num { text-align: right !important; white-space: nowrap; font-variant-numeric: tabular-nums; }
.name { display: block; font-weight: 600; color: var(--text); }
.code { font-size: 0.75rem; color: var(--text-muted); }
.grade { display: block; font-size: 0.75rem; color: var(--text-muted); }
.dot { display: inline-block; width: 0.5rem; height: 0.5rem; border-radius: 50%; margin-right: 0.25rem; }
.flag { display: inline-block; margin: 0 0.25rem 0.25rem 0; padding: 0.1rem 0.4rem; border-radius: 4px; background: var(--background); font-size: 0.7rem; color: var(--text-muted); cursor: help; }
.pager { display: flex; align-items: center; justify-content: center; gap: 1rem; font-size: 0.9rem; }
.form-error { display: flex; align-items: center; gap: 0.75rem; }
</style>
