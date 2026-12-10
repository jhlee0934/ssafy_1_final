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
import Term from '../components/Term.vue'
import { NOT_COMPUTED, SUSPENDED_PRICE_NOTE, formatKrw, formatPrice, priceRangeText, suspendedText, trendText } from '../copy.js'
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
const loginFirst = () => router.push({ path: '/login', query: { next: route.fullPath } })

async function load() {
  const { market, symbol } = route.params
  const token = turn.next()
  error.value = null
  detail.value = prices.value = disclosures.value = null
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

const fmtDate = (iso) => iso.slice(0, 10)
</script>

<template>
  <p v-if="error" class="form-error" role="alert">{{ error }}</p>
  <p v-else-if="!detail" class="muted">불러오는 중…</p>
  <article v-else class="page">
    <header class="page-head">
      <div>
        <h1>{{ title }}</h1>
        <p v-if="title !== inst.name" class="muted full-name">{{ inst.name }}</p>
        <p class="muted">
          {{ inst.market === 'kr' ? '국내' : '미국' }} · {{ inst.symbol }} · {{ inst.is_etf ? 'ETF' : (inst.sector ?? '업종 없음') }}
          <template v-if="inst.leveraged"> · <Term k="leverage" /></template>
        </p>
        <p v-if="suspended" class="suspended">{{ suspendedText(detail.forecast.last_trade) }}</p>
      </div>
      <div class="actions">
        <button type="button" class="button secondary" :aria-pressed="watched" :disabled="watchBusy" @click="toggleWatch">
          {{ watched ? '관심 종목에서 빼기' : '관심 종목에 담기' }}
        </button>
        <template v-if="portfolio.portfolios.length > 1">
          <label for="add-target" class="pick-label">넣을 포트폴리오</label>
          <select id="add-target" v-model.number="target">
            <option v-for="p in portfolio.portfolios" :key="p.id" :value="p.id">{{ p.name }}</option>
          </select>
        </template>
        <button type="button" class="button" @click="tryInPortfolio">포트폴리오에 넣어 보기</button>
      </div>
      <p v-if="watchError" class="form-error" role="alert">{{ watchError }}</p>
    </header>

    <div class="grid">
      <RiskScoreCard :score="detail.score" :market="inst.market" :as-of="detail.as_of" />

      <section class="card wide" aria-labelledby="price-title">
        <h2 id="price-title">주가와 <Term k="ma200" /></h2>
        <p v-if="priceText" class="price">{{ priceText }} <span v-if="priceDate" class="muted">({{ priceDate }} {{ suspended ? '기준가' : '종가' }})</span></p>
        <p v-if="prices === 'error'" class="muted">차트 자료를 불러오지 못했습니다.</p>
        <PriceChart v-else-if="prices?.length" :prices="prices" :currency="inst.currency" />
        <p v-else-if="prices" class="muted">최근 1년 일봉이 없습니다.</p>
        <p v-if="suspended" class="line muted">{{ SUSPENDED_PRICE_NOTE }}</p>
        <!-- 정지 중에는 기준가가 그대로라 추세 문장이 '몇 개월째'를 늘려 가며 움직임이 있는 것처럼 읽힌다 -->
        <p v-else-if="fund?.ma200_gap != null && fund?.ma200_days != null" class="line">{{ trendText(fund.ma200_gap, fund.ma200_days) }}</p>
        <p class="line">
          <Term k="price_range" />:
          {{ detail.forecast.price_range ? priceRangeText(detail.forecast.price_range, inst.currency, usdkrw) : NOT_COMPUTED }}
        </p>
        <p v-if="priceAsOf" class="as-of">{{ priceAsOf }}</p>
        <Disclaimer />
      </section>

      <PriceLevelCard :fundamentals="fund" :sector="inst.sector" />
      <BusinessCard :fundamentals="fund" :forecast="detail.forecast" :sector-stats="detail.sector_stats" />

      <section class="card" aria-labelledby="disc-title">
        <h2 id="disc-title">최근 공시</h2>
        <p v-if="disclosures === 'error'" class="muted">공시를 불러오지 못했습니다.</p>
        <p v-else-if="!disclosures?.length" class="muted">최근 공시가 없습니다.</p>
        <ul v-else class="disc">
          <li v-for="(d, n) in disclosures" :key="n">
            <span class="date">{{ fmtDate(d.filed_at) }}</span>
            <a :href="d.url" target="_blank" rel="noopener noreferrer" @click="logOpen(!!auth.user, { event: 'open_disclosure', market: inst.market, symbol: inst.symbol })">{{ d.title }}</a>
            <span v-if="d.event_type === 'dilution'" class="chip danger">희석성</span>
          </li>
        </ul>
      </section>

      <NewsCard :market="inst.market" :symbol="inst.symbol" />
    </div>
  </article>
</template>

<style scoped>
.actions { display: flex; align-items: center; gap: var(--space-2); flex-wrap: wrap; }
.pick-label { font-size: var(--fs-sm); font-weight: 600; }
.button[aria-pressed='true'] { background: var(--background); }
/* 명세서 5.4 배치: [위험 점수 | 주가] → [가격 수준 | 업황·실적] → [공시 | 뉴스]. 6칸 격자에서 카드마다 칸 수를 준다 */
.grid { display: grid; grid-template-columns: repeat(6, minmax(0, 1fr)); gap: var(--space-3); align-items: start; }
.grid > * { grid-column: span 3; min-width: 0; }
.grid > :first-child { grid-column: span 2; }
.grid > .wide { grid-column: span 4; }
@media (max-width: 48rem) { .grid > *, .grid > :first-child, .grid > .wide { grid-column: 1 / -1; } }
.full-name { font-size: var(--fs-xs); }
.suspended { margin: var(--space-1) 0 0; font-size: var(--fs-sm); font-weight: 600; color: var(--grade-4); }
.price { margin: 0 0 var(--space-2); font-size: var(--fs-figure); font-weight: 600; font-variant-numeric: tabular-nums; }
.line { margin: var(--space-2) 0 0; font-size: var(--fs-md); }
.disc { list-style: none; margin: 0; padding: 0; font-size: var(--fs-sm); }
.disc li { display: flex; gap: var(--space-2); align-items: baseline; padding: var(--space-1) 0; border-top: 1px solid var(--border); }
.disc li:first-child { border-top: 0; }
.date { color: var(--text-muted); font-variant-numeric: tabular-nums; white-space: nowrap; }
.disc a { color: var(--text); }
</style>
