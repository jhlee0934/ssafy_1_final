import { computed, reactive, watch } from 'vue'
import { api } from './api.js'
import { periodFrom } from './performance.js'
import { latest } from './portfolio.js'

// 포트폴리오 탭의 성과 보기(명세서 5.2) 데이터. 왼쪽 칸(낙폭 차트)과 오른쪽 칸(요약·변동성 상태)이 같은 응답을 나눠 써서 화면이 들고 있다.
// active가 켜져 있을 때만 받고, 토글로 다녀와도 포트폴리오·저장본이 그대로면 다시 받지 않는다
export function usePerformance(store, active) {
  const perfTurn = latest()
  const s = reactive({
    benchmark: 'kodex200',
    months: null,
    // 기간 버튼은 응답의 마지막 종가일(as_of)에서 거꾸로 센다. 첫 응답 전이거나 평가액이 하루치뿐이면 null이고 전체만 고를 수 있다
    lastAsOf: null,
    perf: null,
    // perf를 받은 요청의 조건. AI 성과 요약이 같은 조건으로 부른다
    query: '',
    perfError: null,
    perfBusy: false,
    lastValue: computed(() => s.perf?.series.at(-1)?.value_krw),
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
      s.query = q.toString()
      s.perf = body
      if (!months) s.lastAsOf = body.series.length >= 2 ? body.as_of : null
    } catch (e) {
      if (perfTurn.isLatest(t)) s.perfError = e.detail ?? '성과를 계산하지 못했습니다.'
    } finally {
      if (perfTurn.isLatest(t)) s.perfBusy = false
    }
  }

  // 바뀐 것을 한 곳에서 본다: 포트폴리오를 바꾸면 기간도 '전체'로 돌아가는데, 따로 지켜보면 같은 요청이 두 번 나간다
  let seen = null
  watch(() => [active.value, store.currentId, store.updatedAt, s.benchmark, s.months], ([on], [was] = []) => {
    if (!on) return
    // 실패한 채 다시 열면 새로 받는다. 첫 받기가 실패하면 기간 단추가 꺼져 있어 달리 다시 받을 길이 없다
    const retry = !was && !!s.perfError
    if (!retry && seen && seen.id === store.currentId && seen.at === store.updatedAt && seen.benchmark === s.benchmark && seen.months === s.months) return
    if (seen && seen.id !== store.currentId) Object.assign(s, { months: null, lastAsOf: null, perf: null })
    seen = { id: store.currentId, at: store.updatedAt, benchmark: s.benchmark, months: s.months }
    loadPerformance()
  }, { immediate: true })

  return s
}
