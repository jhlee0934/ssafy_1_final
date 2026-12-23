<script setup>
import { computed, onUnmounted, reactive, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { api } from '../../api.js'
import Disclaimer from '../Disclaimer.vue'
import Num from '../Num.vue'
import SmoothFold from '../SmoothFold.vue'
import StarButton from '../StarButton.vue'
import StockLogo from '../StockLogo.vue'
import Term from '../Term.vue'
import AiCommentary from './AiCommentary.vue'
import BusinessCard from './BusinessCard.vue'
import DcaFold from './DcaFold.vue'
import GradeScale from './GradeScale.vue'
import NewsCard from './NewsCard.vue'
import PriceChart from './PriceChart.vue'
import PriceLevelCard from './PriceLevelCard.vue'
import RiskScoreCard from './RiskScoreCard.vue'
import VolCompare from './VolCompare.vue'
import {
  BUILDER_TEXT, LOADING, MARKET_NAMES, NOT_COMPUTED, OFF_MAP_TITLE, PANE_BACK, SCREEN_TEXT, SUSPENDED_PRICE_NOTE, businessGist, disclosureDigestText, displayScore, factorsGist,
  formatKrw, formatPrice, gradeName, gradeOf, kstDate, levelGist, newsGist, secFormText, offMapText, priceRangeText, suspendedText, trendText,
} from '../../copy.js'
import { logOpen } from '../../events.js'
import { latest } from '../../portfolio.js'
import { lastCloseDate, shortName } from '../../stocks.js'
import { useAuthStore } from '../../stores/auth.js'
import { useFavoritesStore } from '../../stores/favorites.js'
import { usePortfolioStore } from '../../stores/portfolio.js'

// 종목 탭 사이드바의 상세 상태(명세서 5.4). 순서: AI 해설 → 종목 위험 등급 → '매월 샀다면' 한 줄 → 접힌 칸.
// 접힌 칸은 제목 옆 한 줄 요약으로 펴지 않아도 값이 보인다
const props = defineProps({
  market: { type: String, required: true },
  symbol: { type: String, required: true },
  // 처음 구성(mode=builder)의 장바구니 키. 있으면 '넣어 보기' 대신 담기 단추를 둔다: 표에 바로 넣으면 하던 구성이 가려진다
  cart: { type: Set, default: null },
  // 지도에 없는 종목이라 지도가 같은 업종 묶음을 보이는 중인지
  near: { type: Boolean, default: false },
})
// loaded: 상세 응답(없으면 null). 화면이 지도의 별과 창 제목에 쓴다. pick: 이 종목이 든 묶음으로 목록 걸러 보기
const emit = defineEmits(['loaded', 'back', 'pick', 'toggle'])
const inCart = computed(() => !!props.cart?.has(`${inst.value?.market}:${inst.value?.symbol}`))

const router = useRouter()
const auth = useAuthStore()
const portfolio = usePortfolioStore()
const fav = useFavoritesStore()
const turn = latest()

const detail = ref(null)
const prices = ref(null)
const disclosures = ref(null)
// 명세서 4.3 digest: 뉴스·공시 요약 숫자. 본문과 따로 받아 늦거나 실패해도 다른 칸을 막지 않는다
const digest = ref(null)
// 명세서 4.3 news-summary: AI 뉴스 요약. 'loading' | 응답(요약이 없으면 summary null과 reason) | null(로그인 정보가 오기 전)
const newsSummary = ref(null)
const summaryTurn = latest()
const error = ref(null)
// 차트는 접힌 동안 칸 폭이 0이라 그릴 수 없다. 펼친 칸만 그린다
const open = reactive({ price: false })

const inst = computed(() => detail.value?.instrument)
const usdkrw = computed(() => detail.value?.fx?.usdkrw ?? null)
const fund = computed(() => detail.value?.fundamentals)
const title = computed(() => shortName(inst.value?.name, inst.value?.market))
const suspended = computed(() => !!detail.value?.score?.flags?.includes('suspended'))
const held = computed(() => (portfolio.result?.assets ?? []).some((a) => a.market === inst.value?.market && a.symbol === inst.value?.symbol))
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
// 정지 중에는 기준가가 그대로라 추세 문장이 '몇 개월째'를 늘려 가며 움직임이 있는 것처럼 읽힌다
const trend = computed(() => (!suspended.value && fund.value?.ma200_gap != null && fund.value?.ma200_days != null ? trendText(fund.value.ma200_gap, fund.value.ma200_days) : null))
// 명세서 5.4: 공시는 요약 문장을 먼저 두고 목록은 최근 3건만, 나머지는 펼쳐 본다
const DISC_FIRST = 3
const allDisclosures = ref(false)
const shownDisclosures = computed(() => (Array.isArray(disclosures.value) && !allDisclosures.value ? disclosures.value.slice(0, DISC_FIRST) : disclosures.value))

async function load() {
  const { market, symbol } = props
  const token = turn.next()
  error.value = null
  detail.value = prices.value = disclosures.value = digest.value = null
  allDisclosures.value = false
  // 앞 종목의 별을 지운다. 응답이 오면 이 종목의 묶음 자리로 다시 준다
  emit('loaded', null)
  const base = `/instruments/${market}/${encodeURIComponent(symbol)}`
  // 차트는 최근 1년(200일선 추세를 볼 만큼)
  const from = new Date(Date.now() - 365 * 864e5).toISOString().slice(0, 10)
  api(`${base}/digest`).then((r) => { if (turn.isLatest(token)) digest.value = r }, () => {})
  const [d, p, s] = await Promise.allSettled([api(base), api(`${base}/prices?from=${from}`), api(`${base}/disclosures`)])
  // 종목을 연달아 고르면 늦게 온 앞 종목의 응답이 패널과 지도의 별을 덮지 않게 한다
  if (!turn.isLatest(token)) return
  if (d.status === 'rejected') {
    const st = d.reason.status
    error.value = st === 404 ? '없는 종목이거나 위험 점수를 매기지 않는 종목입니다.' : st === 503 ? '위험 점수 배치 결과가 아직 없습니다.' : (d.reason.detail ?? '종목 정보를 불러오지 못했습니다.')
    return
  }
  detail.value = d.value
  prices.value = p.status === 'fulfilled' ? p.value : 'error'
  disclosures.value = s.status === 'fulfilled' ? s.value : 'error'
  emit('loaded', d.value)
}
watch(() => [props.market, props.symbol], load, { immediate: true })
// 로그인 정보는 화면보다 늦게 올 수 있어 종목과 따로 지켜본다. 처음 만들 때 몇 초 걸려 다른 칸을 기다리게 하지 않는다
watch(() => [props.market, props.symbol, auth.user?.email], async ([market, symbol, email]) => {
  const token = summaryTurn.next()
  newsSummary.value = email ? 'loading' : null
  if (!email) return
  try {
    const r = await api(`/instruments/${market}/${encodeURIComponent(symbol)}/news-summary`)
    if (summaryTurn.isLatest(token)) newsSummary.value = r
  } catch {
    // 횟수 제한(429)·서버 오류도 칸은 남기고 '만들 수 없음'으로 쓴다
    if (summaryTurn.isLatest(token)) newsSummary.value = { summary: null, reason: 'unavailable' }
  }
}, { immediate: true })
// 별 오류는 스토어에 있어 다른 화면으로 따라가지 않게 떠날 때 비운다
onUnmounted(() => { fav.error = null })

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
  // 주 화면이 열리며 고른 포트폴리오의 저장본을 불러온 뒤 더한다
  if (target.value != null) portfolio.setCurrent(target.value)
  portfolio.queueAdd(inst.value)
  router.push('/portfolio')
}
</script>

<template>
  <article class="view" :aria-busy="!detail && !error">
    <div class="pane-head">
      <div class="head-row">
        <button type="button" class="button small secondary" @click="emit('back')">{{ PANE_BACK }}</button>
        <button v-if="cart && inst" type="button" class="button small pick" :class="{ secondary: inCart }" :aria-pressed="inCart"
          @click="emit('toggle', inst)">{{ inCart ? BUILDER_TEXT.picked : BUILDER_TEXT.pick }}</button>
        <StarButton v-if="inst" :market="inst.market" :symbol="inst.symbol" :name="title" />
      </div>
      <template v-if="detail">
        <!-- 별은 h1 밖에 둔다. 안에 두면 제목 이름에 버튼 이름이 섞여 읽힌다 -->
        <div class="name-row"><StockLogo :market="inst.market" :symbol="inst.symbol" :size="36" collapse /><h1>{{ title }}</h1><span v-if="held" class="chip">보유</span></div>
        <p class="cap">
          {{ MARKET_NAMES[inst.market] }} · {{ inst.symbol }} · {{ inst.is_etf ? 'ETF' : (inst.sector ?? '업종 없음') }}<template v-if="inst.leveraged"> · <Term k="leverage" /></template>
          <template v-if="priceText"> · <Num :text="priceText" /></template>
        </p>
        <p v-if="title !== inst.name" class="cap">{{ inst.name }}</p>
        <!-- 소속 묶음을 누르면 목록이 그 묶음 종목으로 바뀐다(명세서 5.4). 대표 종목이 아닌 소속 종목(in_map false)도 단추가 있다 -->
        <p v-if="detail.cluster" class="cap">
          묶음: <button type="button" class="link-btn" @click="emit('pick', detail.cluster.id)">{{ detail.cluster.name }}</button>
        </p>
        <p v-else class="cap">지도에 없는 종목</p>
        <p v-if="suspended" class="suspended">{{ suspendedText(detail.forecast.last_trade) }}</p>
        <p v-if="fav.error" class="form-error" role="alert">{{ fav.error }}</p>
      </template>
    </div>

    <div class="pane-body">
      <p v-if="error" class="form-error" role="alert">{{ error }}</p>
      <!-- 불러오는 동안 주인공 숫자와 칸 자리를 잡아 둔다 -->
      <div v-else-if="!detail" class="stack">
        <p class="sr-only" role="status">{{ LOADING }}</p>
        <span class="skeleton" style="width: 14rem; height: 1.25rem"></span>
        <span class="skeleton" style="width: 16rem; height: 3.5rem"></span>
        <span class="skeleton" style="height: 12rem"></span>
      </div>
      <div v-else class="stack">
        <!-- 지도에 없는 종목은 가짜 별을 만들지 않고 까닭을 밝힌다 -->
        <p v-if="!detail.cluster" class="offmap"><strong>{{ OFF_MAP_TITLE }}</strong>{{ offMapText(detail.cluster_reason, near) }}</p>

        <AiCommentary :market="inst.market" :symbol="inst.symbol" />

        <section aria-labelledby="grade-title">
          <p id="grade-title" class="hero-label"><Term k="risk_score">종목 위험 등급</Term></p>
          <p v-if="total !== null" class="hero">{{ gradeName(total) }}<span class="unit">위험 점수 {{ displayScore(total) }}점</span></p>
          <p v-else class="hero-none">{{ NOT_COMPUTED }}</p>
          <GradeScale v-if="total !== null" class="scale" :grade="gradeOf(total)" />
          <p class="cap as-of">0~100점, 100점에 가까울수록 위험이 큽니다 · <span class="nb">기준일 {{ detail.as_of }}</span></p>
        </section>

        <DcaFold :stock="{ market: inst.market, symbol: inst.symbol, name: inst.name }" />

        <div class="folds">
          <SmoothFold @toggle="open.price = $event">
            <template #summary><span class="sum-row"><span class="fold-name">주가와 <Term k="ma200" /></span><span class="gist">{{ trend ?? priceText ?? '' }}</span></span></template>
            <div class="fold-body">
              <p v-if="priceText" class="cap"><span class="price"><Num :text="priceText" /></span><template v-if="priceDate"> · {{ priceDate }} {{ suspended ? '기준가' : '종가' }}</template></p>
              <p v-if="prices === 'error'" class="empty">{{ SCREEN_TEXT.pricesError }}</p>
              <PriceChart v-else-if="prices?.length && open.price" :prices="prices" :currency="inst.currency" :range="suspended ? null : detail.forecast.price_range" />
              <p v-else-if="prices && !prices.length" class="empty">{{ SCREEN_TEXT.pricesEmpty }}</p>
              <p v-if="suspended" class="cap">{{ SUSPENDED_PRICE_NOTE }}</p>
              <p v-else-if="trend">{{ trend }}</p>
              <p><Term k="price_range" />: {{ detail.forecast.price_range ? priceRangeText(detail.forecast.price_range, inst.currency, usdkrw) : NOT_COMPUTED }}</p>
              <p v-if="priceAsOf" class="cap">{{ priceAsOf }}</p>
            </div>
          </SmoothFold>

          <SmoothFold>
            <template #summary><span class="sum-row"><span class="fold-name"><Term k="risk_factors">세부 요인</Term></span><span class="gist">{{ factorsGist(detail.score) }}</span></span></template>
            <div class="fold-body"><RiskScoreCard :score="detail.score" :market="inst.market" /></div>
          </SmoothFold>

          <SmoothFold>
            <template #summary><span class="sum-row"><span class="fold-name">가격 수준</span><span class="gist">{{ levelGist(fund, inst.is_etf) }}</span></span></template>
            <div class="fold-body"><PriceLevelCard :fundamentals="fund" :sector="inst.sector" /></div>
          </SmoothFold>

          <SmoothFold>
            <template #summary><span class="sum-row"><span class="fold-name">업황·실적</span><span class="gist">{{ businessGist(fund) }}</span></span></template>
            <div class="fold-body">
              <VolCompare :name="title" :forecast="detail.forecast" :sector-stats="detail.sector_stats" />
              <BusinessCard :fundamentals="fund" :forecast="detail.forecast" :sector-stats="detail.sector_stats" />
            </div>
          </SmoothFold>

          <SmoothFold>
            <template #summary><span class="sum-row"><span class="fold-name">공시</span><span class="gist">{{ digest ? disclosureDigestText(digest.disclosures) : '' }}</span></span></template>
            <div class="fold-body">
              <p v-if="disclosures === 'error'" class="empty">{{ SCREEN_TEXT.disclosuresError }}</p>
              <p v-else-if="!disclosures?.length" class="empty">{{ SCREEN_TEXT.disclosuresEmpty }}</p>
              <ul v-else class="list">
                <li v-for="(d, n) in shownDisclosures" :key="n">
                  <span class="date">{{ kstDate(d.filed_at) }}</span>
                  <span class="item">
                    <a :href="d.url" target="_blank" rel="noopener noreferrer" @click="logOpen(!!auth.user, { event: 'open_disclosure', market: inst.market, symbol: inst.symbol })">{{ d.title }}</a>
                    <span v-if="secFormText(inst.market, d.title)" class="gloss">{{ secFormText(inst.market, d.title) }}</span>
                    <span v-if="d.event_type === 'dilution'" class="chip danger">희석성</span>
                  </span>
                </li>
              </ul>
              <button v-if="disclosures?.length > DISC_FIRST && !allDisclosures" type="button" class="link-btn more" @click="allDisclosures = true">
                공시 {{ disclosures.length }}건 모두 보기
              </button>
            </div>
          </SmoothFold>

          <SmoothFold>
            <template #summary><span class="sum-row"><span class="fold-name">뉴스</span><span class="gist">{{ newsGist(digest, newsSummary) }}</span></span></template>
            <div class="fold-body"><NewsCard :market="inst.market" :symbol="inst.symbol" :digest="digest" :news-summary="newsSummary" /></div>
          </SmoothFold>
        </div>

        <Disclaimer />
      </div>
    </div>

    <div v-if="detail && !cart" class="pane-foot">
      <label v-if="portfolio.portfolios.length > 1" class="target">
        <span class="cap">넣을 포트폴리오</span>
        <select v-model.number="target">
          <option v-for="p in portfolio.portfolios" :key="p.id" :value="p.id">{{ p.name }}</option>
        </select>
      </label>
      <!-- 보유를 받는 중이면 끈다: 종목 탭이 열리며 시작한 load가 담아 둔 종목을 넣은 뒤 주 화면의 load가 저장본으로 덮어 사라진다(묶음 칸의 골라 담기와 같다) -->
      <button type="button" class="button" :disabled="portfolio.loading" @click="tryInPortfolio">포트폴리오에 넣어 보기</button>
    </div>
  </article>
</template>

<style scoped>
.view { display: flex; flex-direction: column; flex: 1; min-height: 0; }
.pane-head { display: flex; flex-direction: column; gap: var(--space-1); padding: 1rem 1.25rem 0.75rem; border-bottom: 1px solid var(--border); }
.pick { margin-left: auto; }
/* position: 이유는 StockPaneList의 같은 규칙과 같다 */
.pane-body { position: relative; flex: 1; min-height: 0; overflow-y: auto; padding: 1rem 1.25rem; }
.pane-foot { display: flex; align-items: flex-end; gap: var(--space-2); padding: 0.75rem 1.25rem; border-top: 1px solid var(--border); }
.pane-foot .button { flex: 1; }
.target { display: flex; flex-direction: column; gap: var(--space-1); min-width: 0; }
.head-row { display: flex; align-items: center; justify-content: space-between; gap: var(--space-2); margin-bottom: var(--space-1); }
.name-row { display: flex; align-items: center; gap: var(--space-2); }
.name-row h1 { margin: 0; font-weight: 700; }
.cap { margin: 0; font-size: var(--fs-sm); color: var(--text-muted); }
.suspended { margin: 0; font-size: var(--fs-sm); font-weight: 600; }
.stack { display: flex; flex-direction: column; gap: 1.25rem; }
.offmap { margin: 0; padding: 0.75rem 0.875rem; background: rgb(255 255 255 / 0.03); border: 1px dashed var(--border-strong); border-radius: var(--radius-md); font-size: var(--fs-sm); }
.offmap strong { display: block; font-size: var(--fs-md); }
.hero .unit { margin-left: var(--space-2); }
.hero-none { margin: var(--space-1) 0 0; font-weight: 600; }
.scale { margin-top: var(--space-2); }
.as-of { margin-top: var(--space-2); }
.nb { white-space: nowrap; }

.folds { border-bottom: 1px solid var(--border); }
/* 화살표 옆에 이름과 한 줄 요약을 양 끝으로 둔다 */
.sum-row { display: flex; justify-content: space-between; align-items: baseline; gap: var(--space-2); width: 100%; }
.fold-name { font-weight: 600; white-space: nowrap; }
.gist { min-width: 0; font-weight: 400; font-size: var(--fs-sm); color: var(--text-muted); text-align: right; }
.fold-body { display: flex; flex-direction: column; gap: var(--space-2); padding: 0 0 0.875rem; }
.fold-body p { margin: 0; }
.price { color: var(--text); font-weight: 600; }
.list { list-style: none; margin: 0; padding: 0; border-top: 1px solid var(--border); font-size: var(--fs-sm); }
.list li { display: grid; grid-template-columns: 4.5rem minmax(0, 1fr); gap: 0.625rem; padding: var(--space-2) 0; border-bottom: 1px solid var(--border); }
.date { color: var(--text-muted); font-variant-numeric: tabular-nums; white-space: nowrap; }
.item { min-width: 0; overflow-wrap: anywhere; }
.item .chip, .gloss { margin-left: var(--space-1); }
.gloss { color: var(--text-muted); }
.list a { color: var(--text); }
.list a:hover { color: var(--accent); }
.link-btn { padding: 0; border: 0; background: none; font: inherit; color: var(--accent); cursor: pointer; text-align: left; text-decoration: underline; text-underline-offset: 3px; }
.more { align-self: flex-start; min-height: 2rem; font-size: var(--fs-sm); }

@media (max-width: 48rem) {
  .pane-head { padding: 0.75rem var(--space-3) 0.625rem; }
  .pane-body { padding: var(--space-3); }
  .pane-foot { padding: 0.625rem var(--space-3); }
  .link-btn { min-height: 2.75rem; }
}
</style>
