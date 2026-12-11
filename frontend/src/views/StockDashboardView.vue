<script setup>
import { computed, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { api } from '../api.js'
import Disclaimer from '../components/Disclaimer.vue'
import BusinessCard from '../components/stocks/BusinessCard.vue'
import NewsCard from '../components/stocks/NewsCard.vue'
import { logOpen } from '../events.js'
import PriceChart from '../components/stocks/PriceChart.vue'
import PriceLevelCard from '../components/stocks/PriceLevelCard.vue'
import RiskScoreCard from '../components/stocks/RiskScoreCard.vue'
import VolCompare from '../components/stocks/VolCompare.vue'
import Num from '../components/Num.vue'
import Term from '../components/Term.vue'
import GradeScale from '../components/stocks/GradeScale.vue'
import { SCREEN_TEXT, LOADING, NOT_COMPUTED, SUSPENDED_PRICE_NOTE, displayScore, formatKrw, formatPrice, gradeName, gradeOf, kstDate, priceRangeText, suspendedText, trendText } from '../copy.js'
import { latest } from '../portfolio.js'
import { lastCloseDate, shortName } from '../stocks.js'
import { useAuthStore } from '../stores/auth.js'
import { usePortfolioStore } from '../stores/portfolio.js'

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()
const portfolio = usePortfolioStore()
const turn = latest()

const detail = ref(null)
const prices = ref(null)
const disclosures = ref(null)
const error = ref(null)
const watched = ref(false)
const watchBusy = ref(false)
const watchError = ref(null)

const inst = computed(() => detail.value?.instrument)
const usdkrw = computed(() => detail.value?.fx?.usdkrw ?? null)
const fund = computed(() => detail.value?.fundamentals)
const title = computed(() => shortName(inst.value?.name, inst.value?.market))
const suspended = computed(() => !!detail.value?.score?.flags?.includes('suspended'))
const priceText = computed(() => {
  const p = detail.value?.forecast.price
  if (p === null || p === undefined) return null
  const base = formatPrice(p, inst.value.currency)
  return inst.value.currency === 'USD' && usdkrw.value ? `${base}(약 ${formatKrw(p * usdkrw.value)})` : base
})
// 명세서 4.3: price는 기준일 전 365일 안의 최신 종가라 기준일 종가가 아닐 수 있다. 날짜는 일봉에서 찾는다
const priceDate = computed(() => lastCloseDate(prices.value, detail.value.as_of))
// 명세서 5.5: 계산값 옆에 기준일. 가격 범위·추세·환율은 기준일이 서로 다를 수 있어 따로 쓴다
const priceAsOf = computed(() => {
  const d = detail.value
  return [
    d.forecast.price_range && d.forecast.as_of && `가격 범위 기준일 ${d.forecast.as_of}`,
    fund.value?.ma200_gap != null && `추세 기준일 ${fund.value.as_of}`,
    inst.value.currency === 'USD' && d.fx && `환율 ${formatKrw(d.fx.usdkrw)}/달러 (${d.fx.date})`,
  ].filter(Boolean).join(' · ')
})
const total = computed(() => detail.value?.score?.total ?? null)
// 공시는 1년치가 20건을 넘기도 해 처음엔 최근 몇 건만 보이고 나머지는 펼쳐 본다
const DISC_FIRST = 6
const allDisclosures = ref(false)
const shownDisclosures = computed(() => (Array.isArray(disclosures.value) && !allDisclosures.value ? disclosures.value.slice(0, DISC_FIRST) : disclosures.value))
const loginFirst = () => router.push({ path: '/login', query: { next: route.fullPath } })

async function load() {
  const { market, symbol } = route.params
  const token = turn.next()
  error.value = null
  detail.value = prices.value = disclosures.value = null
  allDisclosures.value = false
  const base = `/instruments/${market}/${encodeURIComponent(symbol)}`
  // 차트는 최근 1년(200일선 추세를 볼 만큼)
  const from = new Date(Date.now() - 365 * 864e5).toISOString().slice(0, 10)
  const [d, p, s, w] = await Promise.allSettled([
    api(base), api(`${base}/prices?from=${from}`), api(`${base}/disclosures`), auth.user ? api('/watchlist') : Promise.resolve([]),
  ])
  if (!turn.isLatest(token)) return
  if (d.status === 'rejected') {
    const st = d.reason.status
    error.value = st === 404 ? '없는 종목이거나 위험 점수를 매기지 않는 종목입니다.' : st === 503 ? '위험 점수 배치 결과가 아직 없습니다.' : (d.reason.detail ?? '종목 정보를 불러오지 못했습니다.')
    return
  }
  detail.value = d.value
  prices.value = p.status === 'fulfilled' ? p.value : 'error'
  disclosures.value = s.status === 'fulfilled' ? s.value : 'error'
  const i = d.value.instrument
  watched.value = w.status === 'fulfilled' && w.value.some((x) => x.market === i.market && x.symbol === i.symbol)
}
watch(() => [route.params.market, route.params.symbol], load, { immediate: true })

async function toggleWatch() {
  if (!auth.user) return loginFirst()
  watchBusy.value = true
  watchError.value = null
  try {
    const { market, symbol } = inst.value
    const list = await api('/watchlist', { method: watched.value ? 'DELETE' : 'POST', body: { market, symbol } })
    watched.value = (list ?? []).some((x) => x.market === market && x.symbol === symbol)
  } catch (e) {
    watchError.value = e.detail ?? '관심 종목을 바꾸지 못했습니다.'
  } finally {
    watchBusy.value = false
  }
}

// 넣을 포트폴리오. 고르지 않으면 주 화면에서 보던 포트폴리오다
const target = ref(null)
watch(() => auth.user?.email, async (email) => {
  if (!email) return
  try {
    await portfolio.loadList()
    target.value = portfolio.currentId
  } catch {
    // 목록을 못 받으면 상자 없이 예전처럼 보던 포트폴리오에 넣는다
  }
}, { immediate: true })

function tryInPortfolio() {
  // 주 화면이 열리며 고른 포트폴리오의 저장본을 불러온 뒤 더한다. 비로그인이면 라우터 가드가 로그인으로 보냈다가 돌아온다
  if (target.value != null) portfolio.setCurrent(target.value)
  portfolio.queueAdd(inst.value)
  router.push('/portfolio')
}
</script>

<template>
  <p v-if="error" class="form-error" role="alert">{{ error }}</p>
  <!-- 불러오는 동안 머리말·주인공 숫자·차트 자리를 잡아 둔다 -->
  <div v-else-if="!detail" class="page" aria-busy="true">
    <p class="sr-only" role="status">{{ LOADING }}</p>
    <span class="skeleton" style="width: 14rem; height: 1.25rem"></span>
    <span class="skeleton" style="width: 18rem; height: 3.5rem"></span>
    <span class="skeleton" style="height: 18rem"></span>
  </div>
  <article v-else class="page">
    <header class="head">
      <div class="who">
        <h1>{{ title }}
          <span class="meta">
            {{ inst.market === 'kr' ? '국내' : '미국' }} · {{ inst.symbol }} · {{ inst.is_etf ? 'ETF' : (inst.sector ?? '업종 없음') }}
            <template v-if="inst.leveraged"> · <Term k="leverage" /></template>
          </span>
        </h1>
        <p v-if="title !== inst.name" class="caption">{{ inst.name }}</p>
        <p v-if="suspended" class="suspended">{{ suspendedText(detail.forecast.last_trade) }}</p>
        <div class="hero-row">
          <div>
            <p class="hero-label"><Term k="risk_score">종목 위험 등급</Term></p>
            <p v-if="total !== null" class="hero">{{ gradeName(total) }}<span class="unit">위험 점수 {{ displayScore(total) }}점</span></p>
            <p v-else class="hero-none">{{ NOT_COMPUTED }}</p>
          </div>
          <GradeScale v-if="total !== null" class="scale" :grade="gradeOf(total)" />
        </div>
        <p class="caption">0~100점, 100점에 가까울수록 위험이 큽니다 · 기준일 {{ detail.as_of }}</p>
      </div>
      <div class="actions">
        <button type="button" class="button secondary" :aria-pressed="watched" :disabled="watchBusy" @click="toggleWatch">
          {{ watched ? '관심 종목에서 빼기' : '관심 종목에 담기' }}
        </button>
        <template v-if="portfolio.portfolios.length > 1">
          <label for="add-target" class="caption">넣을 포트폴리오</label>
          <select id="add-target" v-model.number="target">
            <option v-for="p in portfolio.portfolios" :key="p.id" :value="p.id">{{ p.name }}</option>
          </select>
        </template>
        <button type="button" class="button" @click="tryInPortfolio">포트폴리오에 넣어 보기</button>
        <p v-if="watchError" class="form-error" role="alert">{{ watchError }}</p>
      </div>
    </header>

    <div class="split body">
      <div class="stack">
        <section class="section" aria-labelledby="price-title">
          <div class="section-head">
            <h2 id="price-title">주가와 <Term k="ma200" /></h2>
            <p v-if="priceText" class="caption"><span class="price"><Num :text="priceText" /></span>
              <template v-if="priceDate"> · {{ priceDate }} {{ suspended ? '기준가' : '종가' }}</template></p>
          </div>
          <p v-if="prices === 'error'" class="empty">{{ SCREEN_TEXT.pricesError }}</p>
          <PriceChart v-else-if="prices?.length" :prices="prices" :currency="inst.currency" :range="suspended ? null : detail.forecast.price_range" />
          <p v-else-if="prices" class="empty">{{ SCREEN_TEXT.pricesEmpty }}</p>
          <p v-if="suspended" class="caption">{{ SUSPENDED_PRICE_NOTE }}</p>
          <!-- 정지 중에는 기준가가 그대로라 추세 문장이 '몇 개월째'를 늘려 가며 움직임이 있는 것처럼 읽힌다 -->
          <p v-else-if="fund?.ma200_gap != null && fund?.ma200_days != null">{{ trendText(fund.ma200_gap, fund.ma200_days) }}</p>
          <p>
            <Term k="price_range" />:
            {{ detail.forecast.price_range ? priceRangeText(detail.forecast.price_range, inst.currency, usdkrw) : NOT_COMPUTED }}
          </p>
          <p v-if="priceAsOf" class="caption">{{ priceAsOf }}</p>
        </section>

        <section class="section ruled" aria-labelledby="disc-title">
          <h2 id="disc-title">최근 공시</h2>
          <p v-if="disclosures === 'error'" class="empty">{{ SCREEN_TEXT.disclosuresError }}</p>
          <p v-else-if="!disclosures?.length" class="empty">{{ SCREEN_TEXT.disclosuresEmpty }}</p>
          <ul v-else class="list">
            <li v-for="(d, n) in shownDisclosures" :key="n">
              <span class="date">{{ kstDate(d.filed_at) }}</span>
              <span class="item">
                <a :href="d.url" target="_blank" rel="noopener noreferrer" @click="logOpen(!!auth.user, { event: 'open_disclosure', market: inst.market, symbol: inst.symbol })">{{ d.title }}</a>
                <span v-if="d.event_type === 'dilution'" class="chip danger">희석성</span>
              </span>
            </li>
          </ul>
          <button v-if="disclosures?.length > DISC_FIRST && !allDisclosures" type="button" class="more link" @click="allDisclosures = true">
            공시 {{ disclosures.length }}건 모두 보기
          </button>
        </section>

        <NewsCard :market="inst.market" :symbol="inst.symbol" />
      </div>

      <aside class="stack" aria-label="위험 점수와 업종 비교">
        <VolCompare :name="title" :forecast="detail.forecast" :sector-stats="detail.sector_stats" />
        <RiskScoreCard :score="detail.score" :market="inst.market" />
        <PriceLevelCard :fundamentals="fund" :sector="inst.sector" />
        <BusinessCard :fundamentals="fund" :forecast="detail.forecast" :sector-stats="detail.sector_stats" />
      </aside>
    </div>
    <Disclaimer />
  </article>
</template>

<style scoped>
.head { display: flex; justify-content: space-between; align-items: flex-start; gap: var(--space-3) var(--space-4); flex-wrap: wrap; }
.who { flex: 1 1 22rem; min-width: 0; }
h1 { margin: 0; }
.meta { margin-left: var(--space-1); font-size: var(--fs-sm); font-weight: 400; color: var(--text-muted); }
.suspended { margin: var(--space-1) 0 0; font-size: var(--fs-sm); font-weight: 600; }
.hero-row { display: flex; align-items: flex-end; gap: var(--space-2) var(--space-4); flex-wrap: wrap; margin: var(--space-2) 0 var(--space-1); }
.hero .unit { margin-left: var(--space-2); }
.hero-none { margin: var(--space-1) 0 0; font-weight: 600; }
.scale { flex: 1 1 16rem; max-width: 22rem; }
.actions { display: flex; align-items: center; gap: var(--space-2); flex-wrap: wrap; justify-content: flex-end; }
.actions .form-error { flex-basis: 100%; }
.button[aria-pressed='true'] { background: var(--background); }
.body { border-top: 1px solid var(--border); padding-top: var(--space-4); }
.section p { margin: 0; }
.price { color: var(--text); font-weight: 600; }
.list { list-style: none; margin: 0; padding: 0; border-top: 1px solid var(--border); font-size: var(--fs-sm); }
.list li { display: grid; grid-template-columns: 4.5rem minmax(0, 1fr); gap: 0.625rem; padding: var(--space-2) 0; border-bottom: 1px solid var(--border); }
.date { color: var(--text-muted); font-variant-numeric: tabular-nums; white-space: nowrap; }
.item { min-width: 0; overflow-wrap: anywhere; }
.item .chip { margin-left: var(--space-1); }
.list a { color: var(--text); }
.more { align-self: flex-start; min-height: 2rem; border: 0; background: none; padding: 0; font: inherit; font-size: var(--fs-sm); cursor: pointer; }
.list a:hover { color: var(--accent); }
</style>
