import { defineStore } from 'pinia'
import { ApiError, api } from '../api.js'
import { KRW_CASH, SLOT_KEY, assetGroup, applyProposalRows, withoutZeroRows, assetKey, debounce, editProposal, evaluatePayload, heldAssets, latest, metricsOf, parseAmount, sameHoldings, savePayload, toNumber, toRow, withoutExcluded } from '../portfolio.js'
import { SAVE_BLOCKED, SAVE_STALE } from '../copy.js'
import { useAuthStore } from './auth.js'
import { useBuilderStore } from './builder.js'

const QUANTITY_MISSING = '수량을 넣어 주세요.'
// 현금 행은 칸 이름이 '금액'이다
const AMOUNT_MISSING = '금액을 넣어 주세요.'
// 조정안을 반영하면 0주 행이나 0원 현금 행이 남는다(명세서 4.3). 반영 안내는 조정안과 함께 지워지므로 행 오류로 이유를 알린다
const QUANTITY_ZERO = '수량이 0인 행은 지워야 저장할 수 있습니다.'
const AMOUNT_ZERO = '금액이 0인 행은 지워야 저장할 수 있습니다.'
// 명세서 5.3: 표가 바뀌면 200ms 디바운스로 evaluate. 서버는 보유 20개에 약 80ms(캐시 찬 상태)라 지연은 대부분 이 대기다.
// 더 줄이면 타자 한 글자마다 요청이 나간다(검색 자동완성도 200ms)
const EVALUATE_DELAY = 200

// 스토어 밖에 둔다: Pinia 상태에 넣으면 반응형 프록시가 되어 타이머·AbortController가 깨진다
const turn = latest()
// 조정안은 요청한 그때의 표와 짝이다. 표가 바뀌면 늦게 온 조정안을 버린다
const proposalTurn = latest()
const editTurn = latest()
let inflight = null
let schedule = null
let editSchedule = null

// 고른 포트폴리오를 새로고침 뒤에도 잇는다. 다른 계정이 남긴 id면 서버가 404를 줘 첫 포트폴리오로 돌아간다
const CURRENT_KEY = 'portfolio.current'
const storage = () => (typeof localStorage === 'undefined' ? null : localStorage)
const rememberedId = () => {
  const id = Number(storage()?.getItem(CURRENT_KEY))
  return Number.isInteger(id) && id > 0 ? id : null
}
// 명세서 5.3의 7번: 화면은 core·hybrid만 고르고 계정이 아닌 브라우저에 둔다(서버에 저장하지 않는다). 고르지 않았으면 서버 기본 auto
const FILL_MODE_KEY = 'proposal.fillMode'
const rememberedFillMode = () => {
  const mode = storage()?.getItem(FILL_MODE_KEY)
  return mode === 'core' || mode === 'hybrid' ? mode : null
}
// 명세서 4.3: id를 빼면 서버가 가장 먼저 만든 포트폴리오를 쓴다
export const scoped = (path, id) => (id == null ? path : `${path}?portfolio=${id}`)

// 원화 현금 행을 left로 맞춘다. 0원 행은 저장이 막혀(QUANTITY_ZERO) 지운다
function putCash(store, left) {
  const cash = store.rows.find((r) => r.key === KRW_CASH)
  if (left > 0 && cash) cash.quantity = left
  else if (left > 0) store.rows.push(toRow({ cash_currency: 'KRW', quantity: left }))
  else if (cash) store.rows = store.rows.filter((r) => r !== cash)
}
const cashOf = (store) => toNumber(store.rows.find((r) => r.key === KRW_CASH)?.quantity) ?? 0

export const usePortfolioStore = defineStore('portfolio', {
  state: () => ({
    // 명세서 4.2: 계정마다 이름 붙인 포트폴리오 여러 개. currentId가 편집·평가·조정안의 대상이다
    portfolios: [],
    currentId: null,
    // 지금 표(rows)가 속한 포트폴리오. 받기·저장이 성공할 때만 바뀐다. currentId와 다르면 저장하지 않는다(save)
    rowsId: null,
    // 방금 누른 포트폴리오 알림(명세서 5.3 알림 띠). 누르면 읽음이 되어 띠에서 내려가므로 따로 남긴다.
    // 알림 서랍에서 눌러 다른 화면·포트폴리오에서 넘어와도 이어지게 컴포넌트가 아닌 여기에 둔다
    pickedAlertId: null,
    rows: [],
    saved: [],
    // 트리맵에서 끌거나 버린 종목이 원화 현금에 더한 금액(키 → 원, 늘렸으면 음수). 그 종목만 되돌릴 때 현금도 함께 되돌린다.
    // 현금을 직접 고치거나 표를 통째로 바꾸면 그 값이 기준이라 비운다
    cashMoved: {},
    // 원화 현금이 모자라 되돌리지 못한 행의 키. 편집 서랍이 그 행에 까닭을 띄우고, 표가 바뀌면 지운다
    restoreShort: null,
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
    // 조정안 트리맵에서 끌어 바꾼 수량(키 → 수량, 0이면 뺌)과 그 구성의 evaluate 결과(받기 전이면 null). 편집 표는 바꾸지 않는다
    proposalEdits: {},
    proposalEval: null,
    // 바꾼 조정안을 둔 채 처음 조정안을 보는 중인지(토글). 저장도 보이는 쪽을 한다
    proposalOriginal: false,
    // 조정할 것이 없다는 답을 받았다. 비교 화면 대신 '조정안 보기' 단추 아래에 한 줄만 띄운다
    proposalNone: false,
    // 설계 4.4: 사용자가 카드를 빼거나 바꾸면 고른 카드 목록을 실어 다시 부른다. null이면 서버가 고른다
    proposalCards: null,
    // '빼고 다시 보기'로 원화 현금으로 바꿔 계산한 위험 종목 키. 편집 표는 바꾸지 않는다
    excluded: [],
    // 트리맵 수량 입력 창에서 고치는 중인 행의 키. 그 행의 수량 오류(지우고 새로 치는 중의 빈칸)로 편집 서랍을 열지 않는다
    inlineKey: null,
    fillMode: rememberedFillMode(),
    // 조정안을 반영한 뒤 첫 저장까지 참. 그 저장의 스냅숏에 from_proposal을 남긴다(명세서 4.3)
    fromProposal: false,
  }),
  getters: {
    dirty: (s) => !sameHoldings(s.rows, s.saved),
    // 저장본이 없고 수량을 넣은 행도 없다. 종목만 더해 둔 행은 저장할 수 없으므로 만들던 구성을 밀어내지 않는다
    blank: (s) => !s.saved.length && !s.rows.some((r) => parseAmount(r.quantity) !== null),
    // 현금 칸만 끌어 만든 빈 칸은 표의 금액이 그대로라 dirty가 아니지만 화면은 저장본과 다르다
    canRevert() { return !!this.savedResult && (this.dirty || this.freedKrw > 0) },
    canSave: (s) => savePayload(s.rows) !== null,
    proposalHasEdits: (s) => Object.keys(s.proposalEdits).length > 0,
    // 지금 보이는 것이 바꾼 조정안인가
    proposalEdited() { return this.proposalHasEdits && !this.proposalOriginal },
    // 저장할 것이 있는가: 서버가 바꾼 단계, 뺀 위험 종목, 트리맵에서 직접 바꾼 수량
    proposalMoved() { return !!this.proposal && (this.proposal.steps.length > 0 || this.excluded.length > 0 || this.proposalEdited) },
    // 화면이 보이고 저장하는 조정안. 끌어 바꾼 뒤의 지표(after)와 남은 초과는 서버가 다시 계산해 주기 전까지 비운다:
    // 바꾸기 전 숫자를 남기면 지금 트리맵과 다른 구성의 값이 된다
    proposalNow() {
      if (!this.proposal || !this.proposalEdited || !this.result) return this.proposal
      const e = this.proposalEval
      return { ...editProposal(this.proposal, this.proposalEdits, this.result), nothing_to_do: false, after: e && metricsOf(e), remaining: e?.warnings ?? [], unresolved: !!e?.warnings.length }
    },
    // 주식과 원화 현금이 주고받은 합(+면 주식을 줄인 돈). 현금 칸을 끌어 빈 칸과 주고받은 돈은 SLOT_KEY에 적는다
    stockMoved: (s) => {
      const group = new Map([...s.saved, ...s.rows].map((r) => [r.key, assetGroup(r)]))
      return Object.entries(s.cashMoved).reduce((t, [k, v]) => t + (k === SLOT_KEY || (group.get(k) ?? 'stock') === 'stock' ? v : 0), 0)
    },
    // 주식을 줄여 생긴 빈 칸(원, 사용자 결정 2026-12-23). 표에는 이미 원화 현금으로 들어 있고 트리맵에서만 떼어 보인다:
    // 그래서 저장하면 그대로 현금이 되고, 평가·조정안도 저장할 모습으로 계산한다
    freedKrw() { return Math.min(Math.max(0, this.stockMoved), cashOf(this)) },
    current: (s) => s.portfolios.find((p) => p.id === s.currentId) ?? null,
  },
  actions: {
    // keepRows: 저장을 기다리는 동안 표를 고쳤으면 그 입력을 응답으로 덮지 않고 "저장하지 않은 변경"으로 남긴다
    applySaved(body, keepRows = false) {
      this.saved = body.holdings.map(toRow)
      this.cashMoved = {}
      this.restoreShort = null
      this.rowsId = body.id ?? null
      this.savedResult = body.evaluation
      this.updatedAt = body.updated_at
      this.error = null
      this.fromProposal = false
      useBuilderStore().keepFor(this.rowsId, this.saved)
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
    setCurrent(id) {
      // 다른 포트폴리오를 고르면 버린다. 되돌아와도 다시 켜지지 않는다
      if (id !== this.currentId) this.pickedAlertId = null
      this.currentId = id
      if (id == null) storage()?.removeItem(CURRENT_KEY)
      else storage()?.setItem(CURRENT_KEY, String(id))
    },
    markPicked(portfolioId, alertId) {
      if (portfolioId === this.currentId) this.pickedAlertId = alertId
    },
    // 종목 화면의 '넣을 포트폴리오' 상자용. 주 화면을 열기 전이라 표는 건드리지 않는다
    // keepCurrent: 주 화면이 표를 보이는 중에 부를 때(알림 서랍). 보던 포트폴리오가 다른 기기에서 지워졌어도 currentId를 옮기지 않는다:
    // 옮기면 화면의 표가 그 포트폴리오에 저장된다. 그대로 두면 저장은 404 오류로 끝난다
    async loadList(keepCurrent = false) {
      this.portfolios = await api('/portfolios')
      if (!keepCurrent && !this.portfolios.some((p) => p.id === this.currentId)) {
        const id = rememberedId()
        this.currentId = this.portfolios.some((p) => p.id === id) ? id : this.portfolios[0]?.id ?? null
      }
    },
    // '넣어 보기'·묶음 화면에서 담아 둔 종목을 더했으면 첫 종목의 키를 돌려준다(이미 있던 종목이어도). 주 화면이 그 행을 서랍에서 연다.
    // 여러 개를 담았을 때 목록 맨 위에서 열어야 아래로 차례로 수량을 넣는다
    async load(id = this.currentId ?? rememberedId()) {
      this.loading = true
      // 다른 포트폴리오에서 하던(또는 시작하는 중인) 구성이 받는 동안 비치지 않게 먼저 버린다. 받은 뒤의 확인은 keepFor가 한다
      const builder = useBuilderStore()
      if (id != null && builder.portfolioId != null && builder.portfolioId !== id) builder.reset()
      let added = null
      try {
        let body
        try {
          body = await api(scoped('/portfolio', id))
        } catch (e) {
          // 다른 탭에서 지웠거나 다른 계정이 남긴 id다. 첫 포트폴리오로 돌아간다
          if (e.status !== 404 || id == null) throw e
          body = await api('/portfolio')
        }
        this.portfolios = await api('/portfolios')
        this.setCurrent(body.id)
        this.applySaved(body)
        for (const item of this.pending.splice(0)) {
          const key = this.add(item)
          added ??= key
        }
      } catch (e) {
        this.error = e.detail ?? '보유 자산을 불러오지 못했습니다.'
      } finally {
        this.loading = false
      }
      return added
    },
    clearProposal() {
      proposalTurn.next()
      this.resetProposalEdits()
      this.proposalNone = false
      this.proposal = null
      this.proposalError = null
      this.proposing = false
      this.proposalCards = null
      this.excluded = []
    },
    resetProposalEdits() {
      editTurn.next()
      editSchedule?.cancel()
      this.proposalEdits = {}
      this.proposalOriginal = false
      this.proposalEval = null
      this.proposalError = null
    },
    // 조정안 트리맵의 칸 끌기·버리기(0). 조정안의 수량으로 돌아오면 바꾼 것이 아니다
    editProposalQuantity(key, quantity) {
      const own = this.proposal?.assets.find((a) => assetKey(a) === key)
      if (!own) return
      const { [key]: _, ...rest } = this.proposalEdits
      this.proposalEdits = quantity === own.quantity_after ? rest : { ...rest, [key]: quantity }
      this.proposalEval = null
      this.proposalError = null
      editTurn.next()
      if (!editSchedule) editSchedule = debounce(() => usePortfolioStore().evaluateProposal(), EVALUATE_DELAY)
      if (this.proposalHasEdits) editSchedule()
      else editSchedule.cancel()
    },
    async evaluateProposal() {
      const token = editTurn.next()
      // 기다리는 사이 처음 조정안으로 바꿔 볼 수 있어 proposalNow가 아니라 바꾼 조정안에서 읽는다
      const holdings = editProposal(this.proposal, this.proposalEdits, this.result).assets.filter((a) => a.quantity_after > 0)
        .map((a) => (a.cash_currency ? { cash_currency: a.cash_currency, quantity: a.quantity_after } : { market: a.market, symbol: a.symbol, quantity: a.quantity_after }))
      try {
        const body = await api('/portfolio/evaluate', { method: 'POST', body: { holdings } })
        if (editTurn.isLatest(token)) this.proposalEval = body
      } catch (e) {
        if (editTurn.isLatest(token)) this.proposalError = e.detail ?? '바꾼 조정안을 계산하지 못했습니다.'
      }
    },
    changed() {
      this.clearProposal()
      this.restoreShort = null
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
      if (key === KRW_CASH) this.cashMoved = {}
      this.changed()
    },
    // 트리맵 칸 끌기: 수량을 바꾸고 차액은 원화 현금이 받아 총액이 그대로다(설계 2026-12-23-treemap-resize).
    // base({ quantity, cash, price }): 끌기 시작 때의 값. 거기서 다시 세어야 한 주씩 옮길 때마다 반올림이 쌓이지 않는다
    resize(key, quantity, base) {
      const row = this.rows.find((r) => r.key === key)
      if (!row) return
      row.quantity = quantity
      const left = quantity === base.quantity ? base.cash : Math.max(0, Math.round(base.cash - (quantity - base.quantity) * base.price))
      this.cashMoved[key] = (this.cashMoved[key] ?? 0) + left - cashOf(this)
      putCash(this, left)
      this.changed()
    },
    // 수량 입력 창에서 치는 값. 치는 중의 글자('1.', 빈칸)를 지키면서 차액은 칸 끌기와 같이 센다. 못 읽는 값이면 현금은 마지막으로 읽은 값에 둔다
    typeQuantity(key, text, base) {
      const row = this.rows.find((r) => r.key === key)
      if (!row) return
      const n = toNumber(text)
      if (n !== null && n >= 0) this.resize(key, n, base)
      else this.changed()
      row.quantity = text
    },
    // 트리맵 + 단추. 총액이 그대로이게 원화 현금(빈 칸 포함)으로 담는다. price는 한 주의 원화 값
    buy(item, quantity, price) {
      const key = assetKey(item)
      const from = toNumber(this.rows.find((r) => r.key === key)?.quantity) ?? 0
      this.add(item)
      this.resize(key, quantity, { quantity: from, cash: cashOf(this), price })
    },
    // 트리맵 빈 칸 누르기: 편집 표를 맡기고 빈 칸 금액을 예산으로 종목 탭의 담기 화면을 연다. 열 수 없으면 false
    async openSlot() {
      const held = () => (this.result ? heldAssets(this.rows, this.result) : null)
      // 막 담은 종목은 아직 계산 전이라 결과에 없다. 한 번 계산하고 다시 본다
      if (!held()) await this.evaluateNow()
      const assets = held()
      if (!assets || this.saving || this.freedKrw < 1) return false
      const copy = (rows) => rows.map((r) => ({ ...r }))
      useBuilderStore().startSlot({
        freedKrw: this.freedKrw, held: assets, portfolioId: this.rowsId,
        back: { rows: copy(this.rows), saved: copy(this.saved), cashMoved: { ...this.cashMoved }, fromProposal: this.fromProposal },
      })
      return true
    },
    // 종목 탭에서 돌아왔다: 맡긴 편집 표에 담은 종목을 원화 현금(빈 칸)으로 더한다. 저장은 사용자가 누른다
    async takeSlot() {
      const builder = useBuilderStore()
      if (!builder.back || !builder.isFor(this.rowsId)) return
      const { back, cart } = builder
      this.rows = back.rows.map((r) => ({ ...r }))
      this.cashMoved = { ...back.cashMoved }
      this.fromProposal = back.fromProposal
      builder.reset()
      for (const i of cart) this.buy(i, (toNumber(this.rows.find((r) => r.key === i.key)?.quantity) ?? 0) + i.quantity, i.price_krw)
      await this.evaluateNow()
    },
    // 트리맵 현금 칸 끌기: 현금 칸에 quantity원을 두고 나머지 원화 현금은 주식 빈 칸으로 보인다. 표의 금액은 그대로다
    moveCash(quantity) {
      this.cashMoved[SLOT_KEY] = (this.cashMoved[SLOT_KEY] ?? 0) + cashOf(this) - quantity - this.stockMoved
    },
    // 트리맵 칸을 판 밖에 버리기. 칸 끌기와 같은 규칙으로 평가액은 원화 현금이 받아 총액이 그대로다
    discard(key, krw) {
      const got = Math.round(krw)
      this.rows = this.rows.filter((r) => r.key !== key)
      this.cashMoved[key] = (this.cashMoved[key] ?? 0) + got
      putCash(this, cashOf(this) + got)
      this.changed()
    },
    // 한 종목만 저장본(item)으로 되돌린다: 뺀 행은 되살리고 바뀐 수량은 돌린다. 끌거나 버리며 현금이 받은 돈을 두면 총액이 그만큼 부푼다
    restore(item) {
      const { key } = item
      const left = cashOf(this) - (this.cashMoved[key] ?? 0)
      // 줄이거나 버려 받은 현금을 다른 종목을 늘리는 데 썼다. 0원으로 자르고 되돌리면 없던 돈이 생기므로 막는다(MR !126 리뷰)
      if (key !== KRW_CASH && this.cashMoved[key] && Math.round(left) < 0) {
        this.restoreShort = key
        return null
      }
      const row = this.rows.find((r) => r.key === key)
      if (row) row.quantity = item.quantity
      else this.rows.push(toRow(item))
      if (key === KRW_CASH) this.cashMoved = {}
      else if (this.cashMoved[key]) putCash(this, left)
      delete this.cashMoved[key]
      this.changed()
      return key
    },
    // 저장본으로 되돌리기(트리맵 왼쪽 위 되돌리기 아이콘)
    revert() {
      this.rows = this.saved.map((r) => ({ ...r }))
      this.cashMoved = {}
      // 저장본은 조정안을 반영하기 전 표라, 남겨 두면 손으로 고친 저장이 조정안 반영으로 기록된다(설계 4.8)
      this.fromProposal = false
      this.changed()
    },
    setInlineKey(key) {
      const closing = this.inlineKey && !key
      const left = this.inlineKey !== key && this.rowErrors[this.inlineKey]
      this.inlineKey = key
      // 비운 채 닫거나 다른 칸으로 옮기면 미뤄 둔 계산을 한다
      if (left) this.changed()
      // 빈칸·0으로 둔 채 닫으면 보낼 행이 없는데도 지켜 둔 옛 결과가 남으므로 지운다. result만 비우면 앞서 나간
      // 요청의 응답이 옛 결과를 다시 넣을 수 있어, 요청 취소까지 하는 evaluateNow의 빈 목록 경로(동기)로 지운다
      if (closing && !evaluatePayload(this.rows).holdings.length) this.evaluateNow()
    },
    remove(key) {
      this.rows = this.rows.filter((r) => r.key !== key)
      if (key === KRW_CASH) this.cashMoved = {}
      this.changed()
    },
    replaceRows(items) {
      this.rows = items.map(toRow)
      this.cashMoved = {}
      // CSV로 표를 통째로 바꾸면 조정안에서 출발한 저장이 아니다
      this.fromProposal = false
      this.changed()
    },
    async evaluateNow() {
      schedule?.cancel()
      const { holdings, keys } = evaluatePayload(this.rows)
      const errors = {}
      for (const r of this.rows) {
        if (parseAmount(r.quantity) === null) {
          const zero = toNumber(r.quantity) === 0
          errors[r.key] = { quantity: [r.cash_currency ? (zero ? AMOUNT_ZERO : AMOUNT_MISSING) : zero ? QUANTITY_ZERO : QUANTITY_MISSING] }
        }
      }
      this.rowErrors = errors
      // 수량 입력 창을 비우고 다시 치는 중이면 앞 결과를 둔다. 그 종목을 빼고 계산하면 총액이 잠깐 줄어 보인다
      if (this.result && this.inlineKey && errors[this.inlineKey]?.quantity[0] === QUANTITY_MISSING) return
      inflight?.abort()
      const token = turn.next()
      if (!holdings.length) {
        inflight = null
        // 하나뿐인 종목의 수량을 입력 창에서 지우고 다시 치는 중이면 결과를 지우지 않는다. 지우면 트리맵째 내려가
        // 입력 창과 초점이 사라진다(MR !107 리뷰). 창을 닫을 때 setInlineKey가 마저 지운다
        if (!this.inlineKey) this.result = null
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
      // 저장 단추는 여러 곳(서랍·트리맵·머리글·나가기 창)에 있고, 꺼지는 것은 다음 화면 갱신 때라 그 전에 또 불릴 수 있다
      if (this.saving) return
      // 다른 포트폴리오를 고른 뒤 표 받기가 실패하면(502 등) 앞 포트폴리오의 표가 화면에 남는다. 그 표를 새 대상에 저장하지 않는다
      if (this.rowsId !== (this.currentId ?? null)) {
        this.error = SAVE_STALE
        return
      }
      const holdings = savePayload(this.rows)
      if (holdings === null) return
      // 응답을 기다리는 동안 행을 지울 수 있으므로 보낸 순서의 키를 미리 잡아 둔다
      const keys = this.rows.map((r) => r.key)
      const sent = this.rows.map((r) => ({ ...r }))
      const fromProposal = this.fromProposal
      this.saving = true
      try {
        // 저장 응답이 평가 결과를 함께 주므로 대기 중인 재계산은 필요 없다
        schedule?.cancel()
        inflight?.abort()
        turn.next()
        // 끊은 요청은 finally에서 evaluating을 풀지 않는다(isLatest가 아니라서). 트리맵 편집 잠금이 남지 않게 여기서 푼다
        this.evaluating = false
        const body = await api(scoped('/portfolio', this.currentId), { method: 'PUT', body: { holdings, from_proposal: fromProposal } })
        this.applySaved(body, !sameHoldings(this.rows, sent))
        // '반영했어요' 저장은 서버가 점검 기준일을 오늘로 바꾼다(설계 4.8). 점검 카드의 다음 점검일을 다시 받는다
        // fetchMe는 실패하면 로그아웃으로 보므로 쓰지 않는다. 저장은 끝났으니 실패하면 옛 점검일을 둔다
        if (fromProposal) api('/auth/me').then((u) => { useAuthStore().user = u }).catch(() => {})
        if (body.id !== this.currentId) {
          // 포트폴리오가 하나도 없을 때 저장하면 서버가 기본 포트폴리오를 만든다
          this.setCurrent(body.id)
          this.portfolios = await api('/portfolios')
        } else if (this.current) {
          this.current.updated_at = body.updated_at
        }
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
    // next: 바꿔 볼 고른 카드(cards, null이면 서버가 고름)·뺀 위험 종목(excluded). 응답이 성공했을 때만 상태로 확정한다.
    // 먼저 바꾸면 요청이 실패(분당 10회 제한의 429 등)해도 옛 조정안과 새 상태가 짝지어져, 반영할 때 뺀 종목 평가액이 사라진다
    async propose(next = {}) {
      const cards = 'cards' in next ? next.cards : this.proposalCards
      const excluded = next.excluded ?? this.excluded
      const { holdings: rows } = evaluatePayload(this.rows)
      if (!rows.length) return
      const holdings = withoutExcluded(rows, excluded, this.result?.assets ?? [])
      const body = { ...(cards ? { holdings, cards } : { holdings }), fill_mode: this.fillMode ?? 'auto' }
      const token = proposalTurn.next()
      this.proposing = true
      this.proposalNone = false
      this.proposalError = null
      try {
        // 되돌리기 기준(직전 '반영했어요' 저장)이 포트폴리오마다 달라 어느 것을 편집 중인지 함께 보낸다
        const reply = await api(scoped('/portfolio/proposal', this.currentId), { method: 'POST', body })
        if (proposalTurn.isLatest(token)) {
          this.resetProposalEdits()
          // 직접 카드를 고르거나 종목을 빼던 중이면 되살릴 단추가 있는 비교 화면을 지킨다
          this.proposalNone = !!reply.nothing_to_do && !cards && !excluded.length
          this.proposal = this.proposalNone ? null : reply
          this.proposalCards = cards
          this.excluded = excluded
        }
      } catch (e) {
        if (!proposalTurn.isLatest(token)) return
        const fields = e instanceof ApiError ? e.fields : null
        // 바꿔 넣은 카드가 그사이 후보에서 빠지면 400 fields.cards[i].symbol이다(명세서 4.3). 서버가 다시 고르게 둔다
        const cardError = Array.isArray(fields?.cards) ? fields.cards.find((x) => x?.symbol)?.symbol?.[0] : null
        if (cardError) this.proposalCards = null
        const listError = Array.isArray(fields?.holdings) && typeof fields.holdings[0] === 'string' ? fields.holdings[0] : null
        this.proposalError = cardError ?? listError ?? e.detail ?? '조정안을 만들지 못했습니다.'
      } finally {
        if (proposalTurn.isLatest(token)) this.proposing = false
      }
    },
    // 모드를 바꾸면 고른 카드는 버리고 서버가 다시 고르게 한다(core는 카드를 쓰지 않는다)
    setFillMode(mode) {
      this.fillMode = mode
      try { storage()?.setItem(FILL_MODE_KEY, mode) } catch { /* 저장이 막힌 브라우저는 이번 창에서만 쓴다 */ }
      return this.propose({ cards: null })
    },
    pickedCards() {
      return this.proposalCards ?? (this.proposal?.cards ?? []).map(({ market, symbol }) => ({ market, symbol }))
    },
    removeCard(key) {
      return this.propose({ cards: this.pickedCards().filter((c) => assetKey(c) !== key) })
    },
    swapCard(key, alt) {
      return this.propose({ cards: this.pickedCards().map((c) => (assetKey(c) === key ? { market: alt.market, symbol: alt.symbol } : c)) })
    },
    exclude(key) {
      return this.propose({ excluded: this.excluded.includes(key) ? this.excluded : [...this.excluded, key] })
    },
    unexclude(key) {
      return this.propose({ excluded: this.excluded.filter((k) => k !== key) })
    },
    applyProposal() {
      if (!this.proposal) return
      // 뺀 위험 종목은 조정안 응답에 행이 없다(원화 현금으로 바꿔 계산했다). 거래한 것으로 보고 표에서도 지운다
      const gone = new Set(this.excluded)
      this.cashMoved = {}
      this.rows = applyProposalRows(this.rows.filter((r) => !gone.has(r.key)), this.proposalNow.assets)
      this.fromProposal = true
      // 재계산을 걸고 조정안을 지운다(반영한 표가 새 '현재'다)
      this.changed()
    },
    // '이대로 저장'(사용자 피드백 2026-12-21): 표에 조정안 수량을 넣고 바로 저장한다. from_proposal 저장이라
    // 서버가 점검 기준일을 오늘로 바꾼다. 조정안대로 거래했다는 뜻이라 0인 행(다 덜어 낸 종목·다 쓴 현금, 직접 0을 넣은 행도)은
    // 모두 지운다: 남기면 저장이 0주 행에 막혀 조정안만 사라진다(리뷰 2026-12-22). 그 밖의 표 오류면 표에 넣은 상태로 남는다
    async applyProposalAndSave() {
      this.applyProposal()
      this.rows = withoutZeroRows(this.rows)
      // 저장을 보내지 못하는 두 경우다. applyProposal이 예약한 재계산이 까닭을 지우므로 먼저 끝내고 띄운다
      const blocked = this.rowsId !== (this.currentId ?? null) ? SAVE_STALE : this.canSave ? null : SAVE_BLOCKED
      if (blocked) {
        await this.evaluateNow()
        this.error = blocked
        return
      }
      await this.save()
    },
    // 아래 셋은 실패하면 ApiError를 그대로 던진다. 화면이 이름 칸 옆에 fields.name을 띄운다
    async createPortfolio(name) {
      const p = await api('/portfolios', { method: 'POST', body: { name } })
      await this.load(p.id)
    },
    async renamePortfolio(name) {
      const p = await api(`/portfolios/${this.currentId}`, { method: 'PATCH', body: { name } })
      this.portfolios = this.portfolios.map((x) => (x.id === p.id ? p : x))
    },
    async deletePortfolio() {
      await api(`/portfolios/${this.currentId}`, { method: 'DELETE' })
      this.setCurrent(null)
      await this.load(null)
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
