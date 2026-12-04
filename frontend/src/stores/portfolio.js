import { defineStore } from 'pinia'
import { ApiError, api } from '../api.js'
import { applyProposalRows, assetKey, debounce, evaluatePayload, latest, parseAmount, sameHoldings, savePayload, toNumber, toRow } from '../portfolio.js'

const QUANTITY_MISSING = '수량을 넣어 주세요.'
// 조정안을 반영하면 0주 행이나 0원 현금 행이 남는다(명세서 4.3). 반영 안내는 조정안과 함께 지워지므로 행 오류로 이유를 알린다
const QUANTITY_ZERO = '수량이 0인 행은 지워야 저장할 수 있습니다.'
// 명세서 5.3: 표가 바뀌면 200ms 디바운스로 evaluate. 서버는 보유 20개에 약 80ms(캐시 찬 상태)라 지연은 대부분 이 대기다.
// 더 줄이면 타자 한 글자마다 요청이 나간다(검색 자동완성도 200ms)
const EVALUATE_DELAY = 200

// 스토어 밖에 둔다: Pinia 상태에 넣으면 반응형 프록시가 되어 타이머·AbortController가 깨진다
const turn = latest()
// 조정안은 요청한 그때의 표와 짝이다. 표가 바뀌면 늦게 온 조정안을 버린다
const proposalTurn = latest()
let inflight = null
let schedule = null

export const usePortfolioStore = defineStore('portfolio', {
  state: () => ({
    rows: [],
    saved: [],
    result: null,
    savedResult: null,
    updatedAt: null,
    loading: false,
    evaluating: false,
    saving: false,
    error: null,
    rowErrors: {},
    // 종목 대시보드의 '포트폴리오에 넣어 보기'(명세서 5.4). 주 화면 load()가 표를 저장본으로 덮으므로 그 뒤에 더한다
    pending: [],
    // 명세서 5.3의 7번 조정안. 표가 바뀌면 지운다(다른 표로 계산한 '현재 → 제안'은 틀린 숫자다)
    proposal: null,
    proposing: false,
    proposalError: null,
    // 조정안을 반영한 뒤 첫 저장까지 참. 그 저장의 스냅숏에 from_proposal을 남긴다(명세서 4.3)
    fromProposal: false,
  }),
  getters: {
    dirty: (s) => !sameHoldings(s.rows, s.saved),
    canSave: (s) => savePayload(s.rows) !== null,
  },
  actions: {
    // keepRows: 저장을 기다리는 동안 표를 고쳤으면 그 입력을 응답으로 덮지 않고 "저장하지 않은 변경"으로 남긴다
    applySaved(body, keepRows = false) {
      this.saved = body.holdings.map(toRow)
      this.savedResult = body.evaluation
      this.updatedAt = body.updated_at
      this.error = null
      this.fromProposal = false
      if (keepRows) {
        this.changed()
        return
      }
      this.rows = this.saved.map((r) => ({ ...r }))
      // 표가 저장본으로 바뀌므로 그 전 표로 계산한 조정안은 버린다(화면을 다시 열 때 load도 이 길이다)
      this.clearProposal()
      this.result = body.evaluation
      this.rowErrors = {}
      // 저장해 둔 종목을 지금 평가할 수 없으면(evaluation: null) evaluate가 그 까닭을 행에 띄운다
      if (!body.evaluation && this.rows.length) this.evaluateNow()
    },
    async load() {
      this.loading = true
      try {
        this.applySaved(await api('/portfolio'))
        for (const item of this.pending.splice(0)) this.add(item)
      } catch (e) {
        this.error = e.detail ?? '보유 자산을 불러오지 못했습니다.'
      } finally {
        this.loading = false
      }
    },
    clearProposal() {
      proposalTurn.next()
      this.proposal = null
      this.proposalError = null
      this.proposing = false
    },
    changed() {
      this.clearProposal()
      // this를 묶지 않고 부를 때마다 지금 스토어를 찾는다: 테스트처럼 Pinia를 새로 만들면 처음 스토어가 불리지 않게
      if (!schedule) schedule = debounce(() => usePortfolioStore().evaluateNow(), EVALUATE_DELAY)
      schedule()
    },
    add(item) {
      const key = assetKey(item)
      if (!this.rows.some((r) => r.key === key)) {
        this.rows.push(toRow(item))
        this.changed()
      }
      return key
    },
    queueAdd(item) {
      this.pending.push(item)
    },
    addCash(currency) {
      return this.add({ cash_currency: currency })
    },
    update(key, patch) {
      const row = this.rows.find((r) => r.key === key)
      if (!row) return
      Object.assign(row, patch)
      this.changed()
    },
    remove(key) {
      this.rows = this.rows.filter((r) => r.key !== key)
      this.changed()
    },
    replaceRows(items) {
      this.rows = items.map(toRow)
      // CSV로 표를 통째로 바꾸면 조정안에서 출발한 저장이 아니다
      this.fromProposal = false
      this.changed()
    },
    async evaluateNow() {
      schedule?.cancel()
      const { holdings, keys } = evaluatePayload(this.rows)
      const errors = {}
      for (const r of this.rows) {
        if (parseAmount(r.quantity) === null) errors[r.key] = { quantity: [toNumber(r.quantity) === 0 ? QUANTITY_ZERO : QUANTITY_MISSING] }
      }
      this.rowErrors = errors
      inflight?.abort()
      const token = turn.next()
      if (!holdings.length) {
        inflight = null
        this.result = null
        this.evaluating = false
        this.error = null
        return
      }
      const controller = new AbortController()
      inflight = controller
      this.evaluating = true
      try {
        const body = await api('/portfolio/evaluate', { method: 'POST', body: { holdings }, signal: controller.signal })
        if (!turn.isLatest(token)) return
        this.result = body
        this.error = null
      } catch (e) {
        if (e.name === 'AbortError' || !turn.isLatest(token)) return
        const rows = e instanceof ApiError ? e.fields?.holdings : null
        if (Array.isArray(rows) && rows.some((x) => x && typeof x === 'object')) {
          // 400의 fields.holdings[i]는 보낸 i번째 행이다(명세서 4.3)
          rows.forEach((fieldErrors, i) => {
            if (fieldErrors && Object.keys(fieldErrors).length) errors[keys[i]] = { ...errors[keys[i]], ...fieldErrors }
          })
          this.rowErrors = { ...errors }
          // 직전 결과는 지금 표와 다른 행으로 계산한 것이라 남겨 두면 틀린 숫자를 보여 준다
          this.result = null
          this.error = null
        } else {
          // 목록 전체 오류(문자열 배열), 503, 연결 실패: 결과는 직전 것을 그대로 둔다
          this.error = Array.isArray(rows) ? rows[0] : e.detail ?? '계산하지 못했습니다.'
        }
      } finally {
        if (turn.isLatest(token)) this.evaluating = false
      }
    },
    async save() {
      const holdings = savePayload(this.rows)
      if (holdings === null) return
      // 응답을 기다리는 동안 행을 지울 수 있으므로 보낸 순서의 키를 미리 잡아 둔다
      const keys = this.rows.map((r) => r.key)
      const sent = this.rows.map((r) => ({ ...r }))
      this.saving = true
      try {
        // 저장 응답이 평가 결과를 함께 주므로 대기 중인 재계산은 필요 없다
        schedule?.cancel()
        inflight?.abort()
        turn.next()
        const body = await api('/portfolio', { method: 'PUT', body: { holdings, from_proposal: this.fromProposal } })
        this.applySaved(body, !sameHoldings(this.rows, sent))
      } catch (e) {
        const rows = e instanceof ApiError ? e.fields?.holdings : null
        if (Array.isArray(rows)) {
          const errors = {}
          rows.forEach((fieldErrors, i) => {
            if (fieldErrors && typeof fieldErrors === 'object' && Object.keys(fieldErrors).length) errors[keys[i]] = fieldErrors
          })
          this.rowErrors = errors
          this.error = rows.find((x) => typeof x === 'string') ?? '저장하지 못한 줄이 있습니다.'
        } else {
          this.error = e.detail ?? '저장하지 못했습니다.'
        }
      } finally {
        this.saving = false
      }
    },
    async propose() {
      const { holdings } = evaluatePayload(this.rows)
      if (!holdings.length) return
      const token = proposalTurn.next()
      this.proposing = true
      this.proposalError = null
      try {
        const body = await api('/portfolio/proposal', { method: 'POST', body: { holdings } })
        if (proposalTurn.isLatest(token)) this.proposal = body
      } catch (e) {
        if (!proposalTurn.isLatest(token)) return
        const rows = e instanceof ApiError ? e.fields?.holdings : null
        this.proposalError = (Array.isArray(rows) && typeof rows[0] === 'string' ? rows[0] : e.detail) ?? '조정안을 만들지 못했습니다.'
      } finally {
        if (proposalTurn.isLatest(token)) this.proposing = false
      }
    },
    applyProposal() {
      if (!this.proposal) return
      this.rows = applyProposalRows(this.rows, this.proposal.assets)
      this.fromProposal = true
      // 재계산을 걸고 조정안을 지운다(반영한 표가 새 '현재'다)
      this.changed()
    },
    // CSV는 편집 표를 바꿔 끼운다(저장은 사용자가 따로). 행별 오류를 돌려준다
    async importCsv(file) {
      const form = new FormData()
      form.append('file', file)
      const body = await api('/portfolio/import-csv', { method: 'POST', body: form })
      if (body.rows.length) this.replaceRows(body.rows)
      return body.errors
    },
  },
})
