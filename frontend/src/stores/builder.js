import { defineStore } from 'pinia'
import { api } from '../api.js'
import { BOND_CHOICES, addTo, amountOf, budgets, evenSplit, fillQuantities, moveEdge, shrinkTo, stretchStock } from '../builder.js'
import { BUILDER_TEXT, NEW_MONEY_TEXT } from '../copy.js'
import { ASSET_GROUPS, KRW_CASH, assetGroup, assetKey, blendProposalRows, debounce, latest, metricsOf, rowMoves, sameHoldings, toRow } from '../portfolio.js'
import { useAuthStore } from './auth.js'
import { scoped, usePortfolioStore } from './portfolio.js'

// 빈 포트폴리오를 처음 구성하는 동안의 상태(명세서 5.3 '처음 구성'). 저장할 때까지 편집 표(stores/portfolio.js)를 건드리지 않는다:
// 표에 미리 넣으면 주 화면의 load()가 저장본(빈 표)으로 덮고, 고르는 동안 '저장하지 않은 변경' 창이 뜬다
const EVALUATE_DELAY = 200
const turn = latest()
const startTurn = latest()
const fillTurn = latest()
const diagnoseTurn = latest()
const blendTurn = latest()
let schedule = null
let blendLater = null

// 새로고침해도 하던 구성을 잇는다. 탭을 닫으면 사라지게 sessionStorage에 두고, 저장·초기화·로그아웃 때 지운다(reset).
// 시세로 다시 셀 수 있는 것(평가·진단 결과)은 두지 않는다
const DRAFT_KEY = 'builder.draft'
const DRAFT_FIELDS = ['active', 'portfolioId', 'held', 'back', 'seedKrw', 'ratios', 'cart', 'bondKey', 'bondQuotes', 'saveRatiosToProfile', 'resizedFrom']
const storage = () => (typeof sessionStorage === 'undefined' ? null : sessionStorage)

const ITEM_FIELDS = ['market', 'symbol', 'name', 'currency', 'is_etf', 'asset_class', 'price_krw']
const toItem = (q, extra) => ({ key: assetKey(q), ...Object.fromEntries(ITEM_FIELDS.map((f) => [f, q[f]])), ...extra })
const toHolding = (i) => (i.cash_currency ? { cash_currency: i.cash_currency, quantity: i.quantity } : { market: i.market, symbol: i.symbol, quantity: i.quantity })

const evaluateItems = (items) => api('/portfolio/evaluate', { method: 'POST', body: { holdings: items.map(toHolding) } })

export async function fetchQuotes(items) {
  const body = await api('/instruments/quotes', { method: 'POST', body: { items: items.map(({ market, symbol }) => ({ market, symbol })) } })
  // 1원보다 싼 종목은 원화 환산가가 0이 되어 살 수 있는 수를 셀 수 없다
  return body.items.filter((i) => i.price_krw > 0)
}

export const useBuilderStore = defineStore('builder', {
  state: () => ({
    active: false,
    portfolioId: null,
    // 추가 투자(명세서 5.3)면 이미 가진 자산이고, 처음 구성이면 null이다. 이때 seedKrw·ratios·cart는 모두 새 돈의 것이다.
    // 종목 탭에서 새로고침하면 편집 표가 비어 있을 수 있어 표를 보지 않고 여기에 따로 둔다
    held: null,
    // 평소 트리맵의 빈 칸을 채우러 왔으면(명세서 5.3) 떠날 때의 편집 표 { rows, saved, cashMoved, fromProposal }. 이때 seedKrw는 빈 칸 금액이고
    // 채권 몫이 없다. 주 화면은 열릴 때 저장본으로 표를 덮으므로 여기 두었다가 돌려준다(stores/portfolio.js takeSlot)
    back: null,
    seedKrw: 0,
    ratios: { stock: 55, bond: 30, cash: 15 },
    // 저장할 때 이 비율을 내 정보의 기준 비율로도 남길지
    saveRatiosToProfile: false,
    // 담은 주식·ETF: { key, market, symbol, name, currency, is_etf, asset_class, price_krw, quantity, source: 'user' | 'auto' }
    cart: [],
    // 트리맵에서 크기를 바꾼 종목의 바꾸기 전 주 수(키 → 수). 저장할 때까지 칸에 '3주 → 5주'로 보인다
    resizedFrom: {},
    // 고를 수 있는 채권의 시세와 고른 채권 키(null이면 채권 몫을 현금으로 둔다)
    bondQuotes: [],
    bondKey: null,
    // 지금 구성의 POST /portfolio/evaluate 결과(등급 색·예상 변동성). 금액은 늘 위 장바구니에서 센다
    evaluation: null,
    // 종목 지도 트리를 미리 받아 둔 것(빈 칸을 누르면 기다림 없이 지도가 뜬다)과 전환 중인 빈 칸 자리(SpaceWarpOverlay)
    tree: null,
    warp: null,
    // 진단 비교(명세서 5.3): 'idle' | 'loading' | 'morphing' | 'split'
    comparePhase: 'idle',
    baseProposal: null,
    compromiseProposal: null,
    // 안마다 POST /portfolio/evaluate 결과. 세 안을 같은 계산으로 견주려고 조정안 응답의 숫자를 섞어 쓰지 않는다
    beforeEval: null,
    fullEval: null,
    blendEval: null,
    choice: 'compromise',
    blendAlpha: 0.5,
    blending: false,
    starting: false,
    filling: false,
    saving: false,
    error: null,
    // 오류가 아닌 알림(금액을 줄여 수량이 바뀜). 구성을 다시 고치면 지운다
    notice: null,
  }),
  getters: {
    // 추가 투자는 현금 몫이 없다(사용자 결정 2026-12-23): 채권은 실제로 사는 정수 주 값만 두고 자투리까지 모두 주식 몫이다
    budget() {
      if (!this.held) return budgets(this.seedKrw, this.ratios)
      return { stock: this.seedKrw - this.allocatedBondKrw, bond: this.allocatedBondKrw, cash: 0 }
    },
    allocatedStockKrw: (s) => amountOf(s.cart),
    unallocatedStockKrw() { return Math.max(0, this.budget.stock - this.allocatedStockKrw) },
    // 주식을 예산보다 많이 담은 금액. 현금 몫에서 나간다
    overStockKrw() { return Math.max(0, this.allocatedStockKrw - this.budget.stock) },
    // 채권 수량은 따로 두지 않고 채권 몫에서 늘 다시 센다: 경계를 끌 때마다 바뀐다.
    // 주식을 예산보다 많이 담았으면 남은 시드머니까지만 산다
    starterBonds() {
      const q = this.bondQuotes.find((b) => assetKey(b) === this.bondKey)
      if (!q) return []
      const quantity = Math.floor(Math.min(budgets(this.seedKrw, this.ratios).bond, this.seedKrw - this.allocatedStockKrw) / q.price_krw)
      return quantity > 0 ? [toItem(q, { quantity, isDefault: true })] : []
    },
    allocatedBondKrw() { return amountOf(this.starterBonds) },
    // 저장·진단에 보내는 원화 현금: 현금 몫 + 담지 않은 주식 몫 + 채권을 정수 주로 사고 남은 돈. 총액이 늘 시드머니와 같다
    finalCashKrw() { return this.seedKrw - this.allocatedStockKrw - this.allocatedBondKrw },
    minStockPct() { return this.seedKrw ? Math.ceil((this.allocatedStockKrw / this.seedKrw) * 100) : 0 },
    items() {
      const cash = this.finalCashKrw > 0 ? [{ key: KRW_CASH, cash_currency: 'KRW', quantity: this.finalCashKrw }] : []
      return addTo(this.held ?? [], [...this.cart, ...this.starterBonds, ...cash])
    },
    heldKrw: (s) => Object.fromEntries(ASSET_GROUPS.map((g) => [g, amountOf((s.held ?? []).filter((h) => assetGroup(h) === g))])),
    // 트리맵이 나누는 금액·비율(%). 추가 투자는 가진 자산까지 더한 판이라 새 돈의 비율(ratios)과 다르다
    mapBudget() {
      if (!this.held) return { ratios: this.ratios, amounts: this.budget, minStock: this.minStockPct }
      const amounts = Object.fromEntries(ASSET_GROUPS.map((g) => [g, this.heldKrw[g] + this.budget[g]]))
      const total = amounts.stock + amounts.bond + amounts.cash
      const pct = (krw) => (krw / total) * 100
      const { stock } = this.heldKrw
      const own = Math.round((this.budget.stock / this.seedKrw) * 100)
      return {
        amounts, own: { stock: own, bond: 100 - own }, step: pct(this.seedKrw) / 100, minStock: pct(stock + this.allocatedStockKrw),
        ratios: Object.fromEntries(ASSET_GROUPS.map((g) => [g, pct(amounts[g])])),
        // 경계는 새 돈의 주식|채권 하나뿐이다. 채권이 정수 주라 판의 선은 뛰므로, 화살표가 한 칸씩 가게 고른 비율의 자리(at)를 따로 준다
        at: pct(stock + (this.seedKrw * this.ratios.stock) / 100),
        limits: this.bondKey ? { stock: [pct(stock + this.allocatedStockKrw), pct(stock + this.seedKrw)] } : {},
      }
    },
    // 트리맵이 그리는 평가 결과 모양. 현금 칸은 저장될 금액이 아니라 현금 몫이다(빈 주식 칸이 따로 보이므로)
    mapResult() {
      const seen = new Map((this.evaluation?.assets ?? []).map((a) => [assetKey(a), a]))
      const total = this.seedKrw + this.heldKrw.stock + this.heldKrw.bond + this.heldKrw.cash
      const cash = this.budget.cash > 0 ? [{ key: KRW_CASH, cash_currency: 'KRW', asset_class: 'cash', price_krw: 1, quantity: this.budget.cash }] : []
      const own = addTo(this.held ?? [], [...this.cart, ...this.starterBonds, ...cash]).map((i) => {
        const a = seen.get(i.key) ?? i
        const value = i.price_krw * i.quantity
        return { ...i, value_krw: value, weight: value / total, score: a.score ?? null, sigma: a.sigma ?? null, cluster_id: a.cluster_id ?? null }
      })
      const applied = Object.fromEntries(Object.entries(this.ratios).map(([g, v]) => [g, v / 100]))
      return { assets: own, allocation: { applied }, clusters: this.evaluation?.clusters ?? [] }
    },
    fullItems() { return blendProposalRows(this.items, this.baseProposal?.assets ?? [], 1, this.seedKrw) },
    blendedItems() { return blendProposalRows(this.items, this.compromiseProposal?.assets ?? [], this.blendAlpha, this.seedKrw) },
    activeItems() { return { reject: this.items, compromise: this.blendedItems, full: this.fullItems }[this.choice] },
    activeCashKrw() { return this.activeItems.find((i) => i.cash_currency)?.quantity ?? 0 },
    activeEval() { return { reject: this.beforeEval, compromise: this.blendEval, full: this.fullEval }[this.choice] },
    beforeMetrics() { return metricsOf(this.beforeEval) },
    activeMetrics() { return metricsOf(this.activeEval) },
    choiceName() { return { reject: BUILDER_TEXT.choiceReject, compromise: BUILDER_TEXT.choiceCompromise, full: BUILDER_TEXT.choiceFull }[this.choice] },
    moves() { return rowMoves(this.items, this.activeItems) },
    beforeResult() { return this.beforeEval && this.withTarget(this.beforeEval) },
    // 고른 안의 트리맵. 칸 정보에 '10 → 8주'를 보이게 바뀐 수량을 함께 싣는다
    activeResult() {
      if (!this.activeEval) return null
      const by = new Map(this.moves.map((m) => [m.key, m]))
      const assets = this.activeEval.assets.map((a) => {
        const m = by.get(assetKey(a))
        return m && !a.cash_currency ? { ...a, proposal: { quantity_before: m.before, quantity_after: m.after } } : a
      })
      return this.withTarget({ ...this.activeEval, assets })
    },
    // 평가 결과의 기준 비율은 내 정보의 것이라, 끌어 정한 비율로 계산한 조정안의 기준으로 바꿔 넣는다
    withTarget() { return (r) => ({ ...r, allocation: { ...r.allocation, base: this.baseProposal.allocation.base, applied: this.baseProposal.allocation.applied } }) },
  },
  actions: {
    isFor(portfolioId) { return this.active && this.portfolioId === (portfolioId ?? null) },
    // 초안은 열어 둔 빈 포트폴리오 하나에만 속한다. 저장본을 받을 때마다(stores/portfolio.js applySaved) 불러, 다른 포트폴리오를 열었거나
    // 그 포트폴리오에 보유를 저장했으면 버린다. 남겨 두면 나중에 '저장'을 고를 때 지금 열린 포트폴리오의 보유를 초안으로 덮는다
    // 추가 투자는 시작할 때의 보유 위에 더하는 것이라, 저장본이 그때와 달라졌으면 버린다
    keepFor(portfolioId, saved) {
      const same = this.back ? sameHoldings(this.back.saved, saved) : this.held ? sameHoldings(this.held.map(toRow), saved) : !saved.length
      if ((this.active || this.starting) && (!same || this.portfolioId !== (portfolioId ?? null))) this.reset()
    },
    reset() {
      turn.next()
      startTurn.next()
      fillTurn.next()
      this.closeCompare()
      schedule?.cancel()
      this.$reset()
      storage()?.removeItem(DRAFT_KEY)
    },
    persist() {
      if (!this.active) return
      try {
        const draft = Object.fromEntries(DRAFT_FIELDS.map((f) => [f, this[f]]))
        storage()?.setItem(DRAFT_KEY, JSON.stringify({ ...draft, owner: useAuthStore().user?.email }))
      } catch { /* 저장 공간이 막혀 있어도 구성은 그대로 쓴다 */ }
    },
    // 로그인이 확인된 뒤에만 부른다(stores/auth.js)
    restore() {
      if (this.active) return
      let draft = null
      try {
        draft = JSON.parse(storage()?.getItem(DRAFT_KEY) ?? 'null')
      } catch { /* 읽을 수 없는 값은 없는 것으로 본다 */ }
      // 서버 장애로 남은 초안은 다음에 로그인한 사람이 다른 계정일 수 있다(stores/auth.js fetchMe)
      if (draft && draft.owner !== useAuthStore().user?.email) {
        storage()?.removeItem(DRAFT_KEY)
        return
      }
      if (!draft?.active || !(draft.seedKrw > 0) || !Array.isArray(draft.cart) || !Array.isArray(draft.bondQuotes) || !draft.ratios) return
      for (const f of DRAFT_FIELDS) if (f in draft) this[f] = draft[f]
      // 고른 포트폴리오는 탭끼리 함께 쓰는 값이라 다른 탭이 바꿨을 수 있다. 하던 구성의 포트폴리오를 연다
      if (draft.portfolioId != null) usePortfolioStore().currentId = draft.portfolioId
      this.changed()
    },
    // 평소 트리맵의 빈 칸 채우기. held의 원화 현금에는 빈 칸 금액이 들어 있어 떼어 낸다
    startSlot({ freedKrw, held, back, portfolioId }) {
      this.reset()
      const seedKrw = Math.floor(freedKrw)
      Object.assign(this, {
        active: true, portfolioId, back, seedKrw, ratios: { stock: 100, bond: 0, cash: 0 },
        held: held.map((h) => (h.key === KRW_CASH ? { ...h, quantity: h.quantity - seedKrw } : h)).filter((h) => h.quantity > 0),
      })
      this.changed()
    },
    async start({ seedKrw, ratios, portfolioId = null, held = null }) {
      this.reset()
      const token = startTurn.next()
      Object.assign(this, { starting: true, portfolioId: portfolioId ?? null, held })
      let quotes = []
      try {
        quotes = await fetchQuotes(BOND_CHOICES)
      } catch { /* 채권 시세가 없어도 비중 나누기는 그대로 쓴다 */ }
      // 시세를 기다리는 동안 다시 시작했거나 로그아웃했다
      if (!startTurn.isLatest(token)) return
      // 추가 투자는 기준 비율에서 현금을 뺀 주식:채권으로 나눈다. 기준이 모두 현금이면 고를 칸이 남게 주식으로 둔다
      const risky = ratios.stock + ratios.bond
      const stock = risky ? Math.round((ratios.stock * 100) / risky) : 100
      Object.assign(this, { starting: false, active: true, seedKrw, ratios: held ? { stock, bond: 100 - stock, cash: 0 } : { ...ratios }, bondQuotes: quotes })
      // 기본은 첫 번째(국내) 채권이다. 그 시세만 빠졌으면 다음 것을 쓴다. 추가 투자는 이미 가진 채권을 먼저 고른다
      const keys = BOND_CHOICES.map(assetKey).filter((k) => quotes.some((q) => assetKey(q) === k))
      const first = keys.find((k) => held?.some((h) => h.key === k)) ?? keys[0]
      this.bondKey = first ?? null
      if (!first) this.error = held ? NEW_MONEY_TEXT.bondQuoteError : BUILDER_TEXT.bondQuoteError
      this.changed()
    },
    changed() {
      this.notice = null
      // 구성이 바뀌면 그 전 구성으로 계산한 진단은 틀린 숫자다
      if (this.comparePhase !== 'idle') this.closeCompare()
      this.persist()
      if (!schedule) schedule = debounce(() => useBuilderStore().evaluateNow(), EVALUATE_DELAY)
      schedule()
    },
    async evaluateNow() {
      schedule?.cancel()
      const token = turn.next()
      if (!this.held && !this.cart.length && !this.starterBonds.length) {
        this.evaluation = null
        return
      }
      try {
        const body = await api('/portfolio/evaluate', { method: 'POST', body: { holdings: this.items.map(toHolding) } })
        if (turn.isLatest(token)) this.evaluation = body
      } catch { /* 등급 색이 늦을 뿐이라 담기·저장을 막지 않는다. 저장이 실패하면 그때 이유를 보인다 */ }
    },
    // 경계 옮기기. 담은 주식 때문에 막혔으면 true
    setEdge(edge, pct) {
      let own = pct
      let min = this.minStockPct
      if (this.held) {
        // 채권 자투리까지 담으면 하한이 고른 비율보다 커진다. 그대로 쓰면 막으면서 비율을 밀어 올려 채권이 준다
        min = Math.min(min, this.ratios.stock)
        // 판의 자리(가진 자산 포함 총액의 %)를 새 돈 안의 비율로 바꾼다
        const { stock, bond, cash } = this.heldKrw
        own = ((((stock + bond + cash + this.seedKrw) * pct) / 100 - stock) / this.seedKrw) * 100
      }
      const next = moveEdge(this.ratios, edge, own, min)
      if (next.ratios.stock !== this.ratios.stock || next.ratios.bond !== this.ratios.bond) {
        this.ratios = next.ratios
        this.changed()
      }
      return next.blocked
    },
    // 금액만 바꾼다. 종목·비율·채권 선택은 남기고, 금액을 내려 담은 주식이 새 주식 몫보다 크면 비례로 줄인다. 한 주씩도 못 사면 바꾸지 않는다.
    // 올릴 때는 주식 몫을 넘겨 담은 구성이어도 수량을 둔다: 금액을 올렸는데 수량이 줄면 뜻밖이다(MR !126 리뷰)
    setSeed(seedKrw) {
      let limit = budgets(seedKrw, this.ratios).stock
      if (this.held) {
        // 추가 투자의 주식 몫은 비율이 아니라 채권을 정수 주로 사고 남은 돈이다(budget)
        const bond = this.bondQuotes.find((b) => assetKey(b) === this.bondKey)?.price_krw
        limit = seedKrw - (bond ? Math.floor(budgets(seedKrw, this.ratios).bond / bond) * bond : 0)
      }
      const q = seedKrw < this.seedKrw ? shrinkTo(this.cart, limit) : this.cart.map((i) => i.quantity)
      if (!q) {
        this.error = BUILDER_TEXT.seedShort
        return false
      }
      const cut = this.cart.some((i, n) => i.quantity !== q[n])
      Object.assign(this, { seedKrw, error: null, cart: this.cart.map((i, n) => ({ ...i, quantity: q[n] })) })
      this.changed()
      if (cut) this.notice = BUILDER_TEXT.seedCut
      return true
    },
    // 트리맵 칸 끌기로 늘릴 수 있는 가장 많은 주 수: 남은 주식 몫과 현금 몫까지(채권 몫은 건드리지 않는다)
    resizeMax(item) {
      return Math.max(item.quantity, item.quantity + Math.floor((this.budget.stock + this.budget.cash - this.allocatedStockKrw) / item.price_krw))
    },
    // base({ quantity, ratios }): 끌기 시작 때의 값. 그때보다 늘린 금액만 현금 몫에서 가져와, 되돌리면 비율도 그대로 돌아온다
    // (이미 주식 몫을 넘겨 담은 구성도 끌기만으로 비율이 바뀌지 않는다)
    resize(key, quantity, base) {
      const item = this.cart.find((i) => i.key === key)
      if (!item) return
      this.resizedFrom[key] ??= item.quantity
      item.quantity = quantity
      this.error = null
      // 추가 투자는 가져올 현금 몫이 없다. 판이 주는 비율도 채권 자투리를 주식으로 센 표시용이라, 저장하면 채권 수량이 바뀐다
      if (!this.held) {
        const grown = (quantity - base.quantity) * item.price_krw
        const room = Math.max(0, budgets(this.seedKrw, base.ratios).stock - (this.allocatedStockKrw - grown))
        this.ratios = stretchStock(base.ratios, base.ratios.stock + Math.ceil((Math.max(0, grown - room) * 100) / this.seedKrw))
      }
      this.changed()
    },
    setBond(key) {
      this.bondKey = key || null
      this.error = null
      this.changed()
    },
    // 이 종목을 살 수 있는 가장 많은 주 수. 예산을 넘는 몫은 현금에서 나가므로 시드머니 전체가 한도다.
    // 추가 투자는 현금 몫이 없어 넘기면 채권이 빠지므로 주식 예산이 한도다
    maxQuantity(item) {
      const others = this.allocatedStockKrw - (this.cart.find((i) => i.key === item.key)?.quantity ?? 0) * item.price_krw
      return Math.max(0, Math.floor(((this.held ? this.budget.stock : this.seedKrw) - others) / item.price_krw))
    },
    has(key) { return this.cart.some((i) => i.key === key) },
    // 담았으면 true. 한 주 값이 남은 시드머니보다 비싸면 담지 않고 이유를 남긴다
    addItem(quote, quantity = 1, source = 'user') {
      const item = toItem(quote, { source })
      if (this.has(item.key)) return true
      if (assetGroup(item) !== 'stock') {
        this.error = BUILDER_TEXT.notStock
        return false
      }
      const max = this.maxQuantity(item)
      if (max < 1) {
        this.error = BUILDER_TEXT.tooDear(item)
        return false
      }
      this.error = null
      this.cart.push({ ...item, quantity: Math.min(quantity, max) })
      this.changed()
      return true
    },
    setQuantity(key, quantity) {
      const item = this.cart.find((i) => i.key === key)
      if (!item) return
      const n = Math.floor(Number(quantity))
      item.quantity = Math.max(1, Math.min(Number.isFinite(n) ? n : 1, this.maxQuantity(item)))
      this.changed()
    },
    remove(key) {
      this.cart = this.cart.filter((i) => i.key !== key)
      delete this.resizedFrom[key]
      this.error = null
      this.changed()
    },
    splitEvenly() {
      const q = evenSplit(this.cart, this.budget.stock)
      if (!q) {
        this.error = BUILDER_TEXT.splitShort
        return
      }
      this.error = null
      this.cart = this.cart.map((i, n) => ({ ...i, quantity: q[n] }))
      this.changed()
    },
    // 주식 예산을 넘긴 만큼 수량을 줄인다
    fitBudget() {
      const q = shrinkTo(this.cart, this.budget.stock)
      if (!q) {
        this.error = BUILDER_TEXT.splitShort
        return
      }
      this.error = null
      this.cart = this.cart.map((i, n) => ({ ...i, quantity: q[n] }))
      this.changed()
    },
    // 목록·지도·상세의 담기 단추. 지도의 대표 종목은 트리가 원화가를 줘 바로 담고, 그 밖은 시세를 받아 담는다
    async toggle(s) {
      const key = assetKey(s)
      if (this.has(key)) return this.remove(key)
      let quote = s.price_krw > 0 && s.asset_class ? s : null
      if (!quote) {
        const seed = this.seedKrw
        const id = this.portfolioId
        try {
          quote = (await fetchQuotes([s]))[0]
        } catch { /* 아래에서 알린다 */ }
        // 기다리는 동안 로그아웃했거나 다른 구성을 시작했다
        if (!this.isFor(id) || this.seedKrw !== seed) return
      }
      if (!quote) {
        this.error = BUILDER_TEXT.quoteError
        return
      }
      this.addItem(quote)
    },
    // 지금 구성의 조정안. 끌어 정한 비율은 내 정보에 저장하지 않고 이 계산에만 싣는다(명세서 4.3)
    propose(extra) {
      return api(scoped('/portfolio/proposal', this.portfolioId), {
        method: 'POST', body: { holdings: this.items.map(toHolding), base_allocation: { ...this.ratios }, ...extra },
      })
    },
    // 남은 주식 예산을 조정안이 새로 넣는 종목(분산 카드·지수 ETF)으로 채운다. 직접 담은 종목은 건드리지 않는다
    async autoFill() {
      const token = fillTurn.next()
      const left = Math.floor(this.unallocatedStockKrw)
      if (this.held && left < 1) {
        this.error = BUILDER_TEXT.fillNone
        return
      }
      this.filling = true
      this.error = null
      try {
        // 추가 투자는 남은 주식 예산만 새 돈으로 보낸다. 보통 조정안은 가진 종목을 줄이는 안이라, 주식이 이미 많으면 새로 담을 것이 없다
        const body = await this.propose(this.held ? {
          fill_mode: 'auto', holdings: addTo(this.held, [...this.cart, ...this.starterBonds]).map(toHolding),
          new_money_krw: left, base_allocation: { stock: 100, bond: 0, cash: 0 },
        } : { fill_mode: 'auto' })
        const isNew = (a) => (this.held ? a.quantity_after > a.quantity_before : !a.quantity_before && a.quantity_after > 0)
        const fresh = body.assets.filter((a) => a.market && assetGroup(a) === 'stock' && isNew(a))
        const quotes = fresh.length ? await fetchQuotes(fresh) : []
        if (!fillTurn.isLatest(token)) return
        // 기다리는 동안 담은 종목은 빼고, 지금 남은 예산으로 나눈다
        const added = quotes.filter((q) => !this.has(assetKey(q)))
          .map((q) => {
            const a = fresh.find((x) => assetKey(x) === assetKey(q))
            return { ...q, weight: this.held ? a.diff_krw : a.weight_after }
          })
        // 모자란 몫이 비율 허용 폭(5%p) 안이거나 이미 담은 지수 ETF만 늘리는 조정안이면 새 종목이 없다. 앞서 자동으로 담은 종목을 늘린다
        const items = added.length ? added : this.cart.filter((i) => i.source === 'auto').map((i) => ({ ...i, weight: i.price_krw * i.quantity }))
        const n = fillQuantities(items, this.unallocatedStockKrw)
        const picked = items.map((item, k) => ({ item, quantity: n[k] })).filter((x) => x.quantity > 0)
        for (const { item, quantity } of picked) {
          if (added.length) this.addItem(item, quantity, 'auto')
          else this.setQuantity(item.key, item.quantity + quantity)
        }
        if (!picked.length) this.error = BUILDER_TEXT.fillNone
      } catch (e) {
        if (fillTurn.isLatest(token)) this.error = e.detail ?? BUILDER_TEXT.fillError
      } finally {
        if (fillTurn.isLatest(token)) this.filling = false
      }
    },
    // '포트폴리오 진단하기': 전체 조정안과 내 종목 유지 절충안을 함께 부르고, 화면이 견줄 평가까지 받은 뒤 연다
    async diagnose() {
      const token = diagnoseTurn.next()
      this.comparePhase = 'loading'
      this.error = null
      try {
        const [base, compromise, before] = await Promise.all([
          this.propose({ fill_mode: 'auto' }), this.propose({ preserve_holdings: true, fill_mode: 'core' }), evaluateItems(this.items),
        ])
        if (!diagnoseTurn.isLatest(token)) return
        Object.assign(this, { baseProposal: base, compromiseProposal: compromise, beforeEval: before, choice: 'compromise', blendAlpha: 0.5 })
        const [full, blend] = await Promise.all([evaluateItems(this.fullItems), evaluateItems(this.blendedItems)])
        if (!diagnoseTurn.isLatest(token)) return
        Object.assign(this, { fullEval: full, blendEval: blend, comparePhase: 'morphing' })
      } catch (e) {
        if (!diagnoseTurn.isLatest(token)) return
        this.closeCompare()
        this.error = e.detail ?? BUILDER_TEXT.diagnoseError
      }
    },
    closeCompare() {
      diagnoseTurn.next()
      blendTurn.next()
      blendLater?.cancel()
      Object.assign(this, { comparePhase: 'idle', baseProposal: null, compromiseProposal: null, beforeEval: null, fullEval: null, blendEval: null, blending: false, error: null })
    },
    choose(choice) { this.choice = choice },
    // 강도를 옮기면 절충안을 고른 것으로 본다. 평가는 손을 멈춘 뒤 한 번만 부른다
    setAlpha(alpha) {
      this.blendAlpha = alpha
      this.choice = 'compromise'
      this.blending = true
      if (!blendLater) blendLater = debounce(() => useBuilderStore().evaluateBlend(), EVALUATE_DELAY)
      blendLater()
    },
    async evaluateBlend() {
      const token = blendTurn.next()
      try {
        const body = await evaluateItems(this.blendedItems)
        if (blendTurn.isLatest(token)) Object.assign(this, { blendEval: body, error: null })
      } catch (e) {
        if (blendTurn.isLatest(token)) this.error = e.detail ?? BUILDER_TEXT.diagnoseError
      } finally {
        if (blendTurn.isLatest(token)) this.blending = false
      }
    },
    saveChoice() {
      const fromProposal = this.choice === 'full' || (this.choice === 'compromise' && this.blendAlpha > 0)
      return this.settle(this.activeItems, fromProposal)
    },
    async prefetchTree() {
      if (this.tree) return
      try {
        this.tree = await api('/clusters/tree')
      } catch { /* 종목 화면이 다시 받고 이유를 보인다 */ }
    },
    // 고른 구성을 편집 표에 넣고 저장한다. 저장에 실패하면 표에 저장하지 않은 변경으로 남아 주 화면의 저장 단추로 다시 저장할 수 있다
    async settle(items = this.items, fromProposal = this.back?.fromProposal ?? false) {
      const portfolio = usePortfolioStore()
      const ratios = this.saveRatiosToProfile ? { ...this.ratios } : null
      this.saving = true
      try {
        portfolio.replaceRows(items.map(toRow))
        portfolio.fromProposal = fromProposal
        await portfolio.save()
        if (portfolio.dirty) {
          // 종목 탭에서 나가며 저장했으면 주 화면의 오류 줄이 보이지 않아 장바구니에도 띄운다
          this.error = portfolio.error
          return false
        }
        if (ratios) {
          try {
            await useAuthStore().update({ allocation: ratios })
          } catch {
            portfolio.error = BUILDER_TEXT.ratioSaveError
          }
        }
        this.reset()
        return true
      } finally {
        this.saving = false
      }
    },
  },
})
