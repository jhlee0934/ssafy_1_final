import { computed, reactive, watch } from 'vue'
import { api } from './api.js'
import { periodFrom } from './performance.js'
import { evaluatePayload, latest } from './portfolio.js'

// 포트폴리오 탭의 성과 보기(명세서 5.2) 데이터. 왼쪽 칸(차트·표)과 오른쪽 칸(가격 범위)이 같은 응답을 나눠 써서 화면이 들고 있다.
// active가 켜져 있을 때만 받고, 토글로 다녀와도 포트폴리오·저장본이 그대로면 다시 받지 않는다
export function usePerformance(store, active) {
  const perfTurn = latest()
  const compareTurn = latest()
  const s = reactive({
    benchmark: 'kodex200',
    months: null,
    // 기간 버튼은 응답의 마지막 종가일(as_of)에서 거꾸로 센다. 첫 응답 전에는 전체만 고를 수 있다
    lastAsOf: null,
    perf: null,
    perfError: null,
    perfBusy: false,
    compare: null,
    compareError: null,
    compareBusy: false,
    lastValue: computed(() => s.perf?.series.at(-1)?.value_krw),
    // 한 달 뒤 가격 범위 막대: 범위 양끝에 5% 여백을 두고 지금 평가액을 점으로 놓는다
    range: computed(() => {
      const r = s.perf?.price_range_krw
      const v = s.lastValue
      if (!r || v == null) return null
      const lo = Math.min(r[0], v) * 0.95
      const hi = Math.max(r[1], v) * 1.05
      const at = (x) => `${(((x - lo) / (hi - lo)) * 100).toFixed(1)}%`
      return { from: at(r[0]), to: at(r[1]), now: at(v), lo: r[0], hi: r[1], value: v }
    }),
  })

  async function loadPerformance() {
    const t = perfTurn.next()
    s.perfError = null
    s.perfBusy = true
    const months = s.months
    const from = periodFrom(s.lastAsOf, months)
    const q = new URLSearchParams({ benchmark: s.benchmark, ...(from ? { from } : {}) })
    if (store.currentId != null) q.set('portfolio', store.currentId)
    try {
      const body = await api(`/portfolio/performance?${q}`)
      if (!perfTurn.isLatest(t)) return
      s.perf = body
      if (!months) s.lastAsOf = body.as_of
    } catch (e) {
      if (perfTurn.isLatest(t)) s.perfError = e.detail ?? '성과를 계산하지 못했습니다.'
    } finally {
      if (perfTurn.isLatest(t)) s.perfBusy = false
    }
  }

  // 비교표도 저장본으로 부른다. 편집 중인 표(rows)로 부르면 같은 화면의 성과 시계열(저장 이력)과 다른 보유를 견주게 된다
  async function loadCompare() {
    const t = compareTurn.next()
    s.compareError = null
    const { holdings } = evaluatePayload(store.saved)
    if (!holdings.length) {
      s.compare = null
      // 앞선 요청은 최신이 아니라 finally에서 끄지 않으므로 여기서 끈다
      s.compareBusy = false
      return
    }
    s.compareBusy = true
    try {
      const body = await api('/portfolio/benchmark', { method: 'POST', body: { holdings, benchmark: s.benchmark } })
      if (compareTurn.isLatest(t)) s.compare = body
    } catch (e) {
      if (compareTurn.isLatest(t)) s.compareError = e.fields?.holdings?.[0] ?? e.detail ?? '비교표를 계산하지 못했습니다.'
    } finally {
      if (compareTurn.isLatest(t)) s.compareBusy = false
    }
  }

  // 바뀐 것을 한 곳에서 본다: 포트폴리오를 바꾸면 기간도 '전체'로 돌아가는데, 따로 지켜보면 같은 요청이 두 번 나간다
  let seen = null
  watch(() => [active.value, store.currentId, store.updatedAt, s.benchmark, s.months], ([on], [was] = []) => {
    if (!on) return
    // 실패한 채 다시 열면 새로 받는다. 첫 받기가 실패하면 기간 단추가 꺼져 있어 달리 다시 받을 길이 없다
    const retry = !was && !!(s.perfError || s.compareError)
    const both = retry || !seen || seen.id !== store.currentId || seen.at !== store.updatedAt || seen.benchmark !== s.benchmark
    if (!both && seen.months === s.months) return
    if (seen && seen.id !== store.currentId) Object.assign(s, { months: null, lastAsOf: null, perf: null, compare: null })
    seen = { id: store.currentId, at: store.updatedAt, benchmark: s.benchmark, months: s.months }
    loadPerformance()
    if (both) loadCompare()
  }, { immediate: true })

  return s
}
