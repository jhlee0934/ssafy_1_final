<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, shallowRef, useId, watch } from 'vue'
import { useRouter } from 'vue-router'
import {
  ASSET_GROUP_NAMES, BUILDER_TEXT, GRADE_NAMES, NOTHING_TO_DO, TREEMAP_HIDDEN, TREEMAP_TEXT, stockSlotText,
  allocBasisText, assetLabel, nextCheckLine, OVER_CASH, cashResizeText, emptyNote, checkLabel, checkPlaces, formatKrwKo, formatPct, formatQuantity, gradeOf, groupLabel, statusCountText, resizeText, shortMoney, TOSS_TEXT, TOUCH_HINT,
} from '../../copy.js'
import { ASSET_GROUPS, KRW_CASH, SLOT_KEY, assetGroup, assetKey, assetSlice, cashDrag, cashStep, cellHasMark, mapHeight, markCount, dragQuantity, nearGrip, popPlace, resizePreview, toNumber } from '../../portfolio.js'
import { useAuthStore } from '../../stores/auth.js'
import { usePortfolioStore } from '../../stores/portfolio.js'
import { homeSky, skyLens } from '../../sky.js'
import { drawGlass, hasGlass, lightEntry } from '../../glass.js'
import SkyBackdrop from '../SkyBackdrop.vue'
import { flagBox, flagUrl, logoBox, logoUrl } from '../../logo.js'
import Icon from '../Icon.vue'
import AddAssetPop from './AddAssetPop.vue'
import ChangeTable from './ChangeTable.vue'
import NewMoneyForm from './NewMoneyForm.vue'

// 보유 종목 트리맵(2차 개편). 넓이는 비중, 색은 종목 위험 등급(현금은 빈 칸 회색).
// 주식·채권·현금 자산군 칸으로 묶고(사용자 피드백 2026-12-21: 군집·종목 보기와 위험 기여 넓이 전환은 뺐다), 바깥 칸은 지금 비율이다.
// '주식' 하위 칸만 '묶음' 단추로 군집별로 다시 나눌 수 있다.
// 평가 결과가 없으면(종목이 없음) 빈 자산군 칸만 그린다. 점검 항목은 그 칸의 느낌표로 보인다. 자산군 칸의 +로 종목·현금을 더한다.
// 칸 글자는 이름만 둔다(넓이가 비율, 색이 등급이라). 마우스를 올리면(휴대폰은 누르면) 칸 아래에 종목 정보 창,
// 누르면(손가락은 꾹 눌렀다 떼면) 수량 입력 창이 뜨고 입력하는 즉시 칸 넓이가 바뀐다(사용자 피드백 2026-12-21)
// fill: 두 칸으로 놓는 넓은 화면(64rem 이상)에서 판이 남은 창 높이를 채운다(사용자 결정 2026-12-22)
// embedded: 처음 구성·진단 비교(명세서 5.3)처럼 편집 표가 아닌 구성(result)만 그린다. 단추·수량 입력·점검 느낌표를 두지 않는다
// budget: 처음 구성의 { ratios(정수 %), amounts(원), unallocatedStockKrw, minStock, maxQty(끌 수 있는 종목 키 → 최대 주 수), from(크기를 바꾼 종목 키 → 바꾸기 전 주 수) }.
// 추가 투자는 가진 자산까지 더한 판이라 own(새 돈의 비율)·at(고른 비율의 자리)·limits(경계가 갈 수 있는 자리, 없는 경계는 두지 않는다)·step(새 돈 1%의 폭)·removable(버릴 수 있는 키)을 더 준다. 바깥 칸을 이 비율로 나누고 경계를 끌 수 있다
// draft: 끌어 바꿀 수 있는 조정안(명세서 5.3의 4번)의 { maxQty, from }. 뜻은 budget의 것과 같고, 차액은 원화 현금 칸이 받는다. embedded인데 budget도 draft도 없으면 보기만 한다
// reserve: fill일 때 판 아래에 남겨 둘 높이(px). highlight: 비교하는 다른 트리맵에서 올린 칸의 키
const props = defineProps({
  result: { type: Object, default: null }, profileName: { type: String, required: true }, fill: { type: Boolean, default: false },
  embedded: { type: Boolean, default: false }, budget: { type: Object, default: null }, title: { type: String, default: '보유 종목' },
  // 채울 높이: 판 위쪽부터 창 아래까지에서 범례 한 줄 자리(64px)를 뺀다
  reserve: { type: Number, default: 64 }, highlight: { type: String, default: null },
  draft: { type: Object, default: null },
})
// explore: 주식 빈 칸 누르기(그 칸의 DOMRect). ratio: 경계 끌기({ edge, pct }). resize: 처음 구성·조정안의 칸 끌기({ key, quantity, base }). discard: 처음 구성·조정안의 칸 버리기(키). hover: 마우스를 올린 칸의 키(내리면 null)
const emit = defineEmits(['explore', 'ratio', 'hover', 'resize', 'discard'])
// 비교 화면에는 트리맵이 둘이라 제목 id가 겹치지 않게 한다
const titleId = props.embedded ? useId() : 'holdings-map-title'
const router = useRouter()
const store = usePortfolioStore()
const auth = useAuthStore()
// 주 화면의 트리맵은 두 가지를 그린다(사용자 피드백 2026-12-21). 보기만 바꾸고 편집 표는 그대로다. 조정안은 ProposalCompare가 나란히 보인다.
// - 지금(바꾼) 표: 기본
// - 변경 전: 저장하지 않은 변경이 있을 때 왼쪽 위 변경 전·후 단추로 고른 동안 저장본(savedResult와 저장본 수량)
// 변경 전 보기에서는 수량 입력·+를 막는다(고칠 대상은 지금 표라서)
const nextCheck = computed(() => (auth.user?.next_check_date ? nextCheckLine(auth.user.next_check_date, auth.user.check_months) : null))
const canCompare = computed(() => !props.embedded && store.dirty && !!store.savedResult)
const savedView = ref(false)
const readOnly = computed(() => props.embedded || savedView.value)
// 편집 표가 아닌 구성에서 끌 수 있는 칸의 한도
const sizes = computed(() => props.budget ?? props.draft)
// 수량 입력 창을 연 칸의 키(아래 '수량 입력 창'). 칸 목록이 이 값을 읽어 앞에 둔다
const edit = ref(null)
watch(canCompare, (ok) => { if (!ok) savedView.value = false })
const res = computed(() => (savedView.value ? store.savedResult : props.result))
// 수량 입력 창에서 값을 지우는 중이면(빈칸) 그 행은 재계산에 실리지 않아 결과에서 빠진다. 그대로 두면 칸과 입력 창이
// 함께 사라지므로, 고치는 행이 결과에 없으면 마지막으로 본 그 자산 행을 대신 써서 칸을 지킨다
const lastSeen = new Map()
watch(() => props.result, (r) => { for (const a of r?.assets ?? []) lastSeen.set(assetKey(a), a) }, { immediate: true })
const assets = computed(() => {
  let list = res.value?.assets ?? []
  // 칸을 줄여 새로 생긴 원화 현금은 재계산이 오기 전(끄는 동안은 오지 않는다)이라 결과에 없다. 빼고 그리면 총액이 줄어 보인다
  const won = !readOnly.value && res.value ? toNumber(store.rows.find((r) => r.key === KRW_CASH)?.quantity) : null
  if (won > 0 && !list.some((a) => assetKey(a) === KRW_CASH)) {
    const total = list.reduce((t, a) => t + a.value_krw, won)
    list = [...list, { cash_currency: 'KRW', asset_class: 'cash', quantity: won, value_krw: won, weight: won / total, score: null }]
  }
  const key = edit.value
  if (readOnly.value || !key || list.some((a) => assetKey(a) === key) || !lastSeen.has(key)) return list
  return [...list, lastSeen.get(key)]
})
// 기준 비율은 비율 경고(allocation_off)와 같은 '이번 기준'(applied, 성향 기준 비율을 시장 심리로 움직인 값)이다.
// 평가 결과가 없으면(종목 없음) 심리를 섞을 시장 몫이 없어 내 정보의 성향 기준 비율(정수 %)을 쓴다
const base = computed(() => res.value?.allocation.applied
  ?? Object.fromEntries(Object.entries(auth.user?.allocation ?? {}).map(([k, v]) => [k, v / 100])))
// evaluate 행에는 is_etf가 없어(명세서 4.3) 편집 표의 행에서 읽는다. 저장본도 합쳐 읽어, 지금 표에서 지운 ETF가
// 변경 전 보기에서 '주식' 칸에 들어가지 않게 한다
const etfKeys = computed(() => new Set([...store.rows, ...store.saved].filter((r) => r.is_etf).map((r) => r.key)))

const box = ref(null)
const width = ref(640)
let observer = null
// 판의 위쪽 자리는 판 높이에 기대지 않아 되돌이가 없다
const wideScreen = window.matchMedia('(min-width: 64rem)')
const room = ref(null)
// 화면이 들어오는 움직임(transform) 중에 재도 같도록 getBoundingClientRect가 아니라 배치 자리(offsetTop)를 더한다
const pageTop = (el) => (el ? el.offsetTop + pageTop(el.offsetParent) : 0)
function measure() {
  room.value = props.fill && wideScreen.matches && box.value ? window.innerHeight - pageTop(box.value) - props.reserve : null
}
// 관찰 콜백 안에서 바로 높이를 바꾸면 같은 프레임에 크기가 또 바뀌어 브라우저가 'ResizeObserver loop' 경고를 낸다. 다음 프레임으로 미룬다
let measureFrame = 0
const measureLater = () => { cancelAnimationFrame(measureFrame); measureFrame = requestAnimationFrame(measure) }
let widthFrame = 0
// 위의 알림 띠를 펴면 판은 크기가 그대로고 자리만 밀린다. 판을 보는 observer로는 알 수 없어 문서 높이를 본다
const pageObserver = new ResizeObserver(measureLater)
onMounted(() => {
  // 관찰 콜백은 다음 장면에야 와서, 기다리면 기본 폭(640)으로 한 번 그렸다가 튄다
  width.value = Math.max(240, Math.round(box.value.clientWidth))
  measure()
  pageObserver.observe(document.body)
  window.addEventListener('resize', measure)
  observer = new ResizeObserver(([e]) => {
    cancelAnimationFrame(widthFrame)
    widthFrame = requestAnimationFrame(() => { width.value = Math.max(240, Math.round(e.contentRect.width)) })
  })
  observer.observe(box.value)
  window.addEventListener('keydown', onKey)
  window.addEventListener('scroll', closeInfo, { passive: true })
  document.addEventListener('pointerdown', onOutside)
  // Vue의 @touchmove로는 passive를 끌 수 없는 브라우저가 있어 직접 건다. 처음부터 걸려 있어야 iOS가 누르는 중에 막는 것을 받아 준다
  for (const t of ['touchmove', 'touchend']) box.value.addEventListener(t, holdTouch, { passive: false })
})
onBeforeUnmount(() => {
  observer?.disconnect()
  pageObserver.disconnect()
  cancelAnimationFrame(measureFrame)
  cancelAnimationFrame(widthFrame)
  window.removeEventListener('resize', measure)
  window.removeEventListener('keydown', onKey)
  window.removeEventListener('scroll', closeInfo)
  document.removeEventListener('pointerdown', onOutside)
  clearTimeout(animTimer)
  clearTimeout(springTimer)
  clearTimeout(tossTimer)
  clearTimeout(pressTimer)
  clearTimeout(goalTimer)
  store.setInlineKey(null)
  // 비교 화면의 트리맵이 내려갈 때 지우면 '다시 계산'이 조정할 것 없음으로 끝났을 때 팝업이 뜨기 전에 사라진다
  if (!props.embedded) store.proposalNone = false
  cancelAnimationFrame(goalFrame)
  cancelAnimationFrame(lightFrame)
})
// 자산군 보기는 넓으면 좌우로, 좁으면(휴대폰) 위아래로 나눈다(사용자 피드백 2026-12-21).
// 위아래로 나누면 칸마다 높이가 모자라 판을 높인다
const narrow = computed(() => width.value < 480)
const height = computed(() => mapHeight(width.value, room.value))
const sky = computed(() => homeSky(width.value, height.value))
const lens = computed(() => skyLens(sky.value))
// 몫이 0인 자산군 칸은 이름·'0.0%'·느낌표가 겨우 들어가는 만큼만 둔다(사용자 피드백 2026-12-21).
// 좌우로 나누면 셋을 위아래로 쌓아 '0.0%'(약 30px)에 좌우 여백 8px, 위아래로 나누면 한 줄 높이
const thin = computed(() => (narrow.value ? 24 : 46))
// 0이 아닌 자산군의 최소 길이. 좌우로 나누면 현금 칸에 '5,000만'이 들어가는 폭이다. 위아래로 나누면 이름 띠(20px)와 그 아래 칸이 함께 들어가야 해 더 길다(portfolio.js frameInner)
const least = computed(() => (narrow.value ? 50 : 62))

// 배치가 바뀔 때만 칸이 미끄러져 옮겨 간다. 창 너비가 바뀔 때까지 움직이면 칸이 판을 늦게 따라와 늘 켜 두지 않는다
const animate = ref(false)
const dragging = ref(null)
// 끄는 중인 칸의 시작 값(아래 '칸 끌기')과 고정한 줄 나눔
const sizing = shallowRef(null)
const plan = shallowRef(null)
let animTimer = 0
function settle() {
  // 경계나 칸을 끄는 동안 미끄러지면 칸이 손을 늦게 따라온다
  if (dragging.value || sizing.value) return
  animate.value = true
  clearTimeout(animTimer)
  animTimer = setTimeout(() => { animate.value = false }, 700)
}
watch(res, settle)

// 편집 표의 지금 수량. 비중 넓이는 이 수량 × 1주 값(value_krw ÷ quantity)으로 그려, 수량을 고치는 즉시
// (재계산 응답을 기다리지 않고) 칸이 바뀐다. 빈 칸·못 읽는 값이면 평가 결과 값을 그대로 쓰고, 표에서 뺀 자산은 0이다
// 원화 현금은 주식을 줄여 생긴 빈 칸(empty)을 뺀 금액이다
// 처음 구성·추가 투자는 자기 예산의 빈 칸을 따로 그린다
const empty = computed(() => (readOnly.value || props.embedded ? 0 : store.freedKrw))
const rowQty = computed(() => new Map((savedView.value ? store.saved : store.rows).map((r) => {
  const q = toNumber(r.quantity)
  return [r.key, r.key === KRW_CASH && q !== null ? q - empty.value : q]
})))
watch(rowQty, settle)
// 저장본을 보는 중에 표를 고치면(편집 서랍 등) 바꾼 트리맵으로 돌아온다
watch(() => store.rows.map((r) => `${r.key}=${r.quantity}`).join(), () => { savedView.value = false })
function toggleSaved() {
  info.value = null
  edit.value = null
  adding.value = null
  pin.value = null
  savedView.value = !savedView.value
}
const liveValue = (a) => {
  if (props.embedded) return a.value_krw
  const key = assetKey(a)
  if (!rowQty.value.has(key)) return 0
  const q = rowQty.value.get(key)
  if (q === null || !(a.quantity > 0)) return a.value_krw
  return Math.max(0, q) * (a.value_krw / a.quantity)
}
const liveTotal = computed(() => assets.value.reduce((t, a) => t + liveValue(a), empty.value))

const byKey = computed(() => new Map(assets.value.map((a) => [assetKey(a), a])))
// 비중 기준은 평가액으로 나눈다(비중은 평가액에 비례해 같은 배치다)
const items = computed(() => assets.value.map((a) => {
  const key = assetKey(a)
  return { key, value: liveValue(a), group: assetGroup(a), etf: a.is_etf ?? etfKeys.value.has(key), cluster: a.cluster_id ?? 'etc' }
}))
// '주식' 하위 칸 안을 군집으로 묶을지(사용자 피드백 2026-12-21). 단추는 그 하위 칸 띠 오른쪽 끝에 있다
const byCluster = ref(false)
watch(byCluster, settle)
// pad: 자산군 박스 색이 칸 둘레로 보이는 두께. 휴대폰은 낮은 칸에 글자가 들어갈 높이를 남기려고 얇게 둔다. subPad: 하위 칸(주식·ETF·군집)은 상자가 없어 틈만 둔다
const pad = computed(() => (narrow.value ? 3 : 5))
const layoutOf = (list, budget, slack = 0) => assetSlice(list, base.value, width.value, height.value, { dir: narrow.value ? 'col' : 'row', thin: thin.value, least: least.value, pad: pad.value, subPad: 1, byCluster: byCluster.value, budget, plan: plan.value, empty: slack })
// 칸을 끄는 동안은 정수 주 사이의 늘어짐(sizing.visual)까지 담은 배치를 그린다. 이웃 칸도 함께 밀려 겹치거나 벌어지지 않는다
const layout = computed(() => {
  const s = sizing.value
  if (s?.visual == null) return layoutOf(items.value, props.budget, empty.value)
  const next = resizePreview(s.items, s.budget, s, s.visual)
  return layoutOf(next.items, next.budget, next.empty)
})
const checks = computed(() => (res.value && !props.embedded ? checkPlaces(res.value, props.profileName) : null))
const cellChecks = (c) => checks.value?.assets.get(c.key) ?? []
// 바깥 자산군 칸에는 자산군 비율, 군집 칸에는 군집 한도 항목이 붙는다. 주식·ETF 하위 칸에는 붙지 않는다
const frameChecks = (f) => {
  if (!checks.value) return []
  if (f.level === 1) return checks.value.groups.get(f.key) ?? []
  return f.level === 3 ? checks.value.clusters.get(f.key) ?? [] : []
}
const clusterName = (id) => {
  const list = res.value?.clusters ?? []
  const c = list.find((x) => x.cluster_id === id)
  if (c) return groupLabel(c, list)
  return store.proposal?.cards?.find((x) => x.cluster_id === id)?.cluster_name ?? '기타'
}

// 느낌표: 올리면 보이고(peek) 누르면 고정된다(pin). 목록은 그 칸 바로 아래에 HTML로 띄운다(SVG 안에서는 글이 줄바꿈되지 않는다)
const peek = ref(null)
const pin = ref(null)
const openMark = computed(() => pin.value ?? peek.value)
const markId = (kind, key) => `${kind}:${key}`
function togglePin(kind, key) {
  const id = markId(kind, key)
  pin.value = pin.value === id ? null : id
}
function onKey(e) {
  if (e.key !== 'Escape') return
  store.proposalNone = false
  if (sizing.value) {
    applySize(sizing.value.from)
    endSize()
  }
  dropBack()
  pin.value = null
  edit.value = null
  adding.value = null
}
// 자산군 칸 느낌표를 올리거나 누르면 실제 칸은 그대로 두고, 그 자산군 칸에만 같은 자리·크기의 가상 상자(초록 테두리)가
// 나타나 기준 비율 길이로 늘고 준다(사용자 피드백 2026-12-21). 끄면 지금 칸 크기로 돌아간 뒤 사라진다.
// 단계: off(안 보임) → from(지금 칸 자리에 전환 없이 놓임) → to(기준 크기로 늘고 줆) → back(지금 칸으로 돌아감) → off.
// from을 한 장면 그린 뒤 to로 바꿔야 전환이 지금 칸에서 시작한다(같은 장면에서 바꾸면 처음부터 기준 크기로 그려진다)
const goalGroup = computed(() => ASSET_GROUPS.find((g) => openMark.value === markId('frame', g)) ?? null)
const GOAL_MS = 450
const goalPhase = ref('off')
// 끄는 동안(back)에도 돌아갈 칸을 알아야 해 마지막으로 켠 자산군을 따로 둔다
const goalKey = ref(null)
let goalTimer = 0
let goalFrame = 0
watch(goalGroup, (g) => {
  clearTimeout(goalTimer)
  cancelAnimationFrame(goalFrame)
  if (g) {
    goalKey.value = g
    goalPhase.value = 'from'
    goalFrame = requestAnimationFrame(() => { goalFrame = requestAnimationFrame(() => { goalPhase.value = 'to' }) })
    return
  }
  if (goalPhase.value === 'off') return
  goalPhase.value = 'back'
  goalTimer = setTimeout(() => { goalPhase.value = 'off' }, GOAL_MS)
})

const inFrame = (f) => (i) => (f.level === 3 ? i.group === 'stock' && !i.etf && i.cluster === f.key
  : f.level === 2 ? i.group === 'stock' && i.etf === (f.key === 'stock-etf') : i.group === f.key)
// 불빛은 백색이고 색은 유리가 가진다(사용자 요청 2026-12-23): 지나온 유리의 등급 색으로 보인다.
// 유리가 비켜나 맨눈에 보이는 빛은 번진 동그라미로 그리면 그림 같아(사용자 피드백 2026-12-23) 실제 눈부심을 계산해 이미지로 만든다.
// 밝기는 거리의 제곱에 반비례하고, 넘치는 밝기는 필름처럼 눌러(1-e^-x) 가운데가 저절로 하얗게 탄다
const SUN = 300
const sun = ref('')
function bakeSun() {
  const n = 512
  const canvas = document.createElement('canvas')
  canvas.width = canvas.height = n
  const ctx = canvas.getContext('2d')
  const img = ctx.createImageData(n, n)
  // 눈동자에서 갈라지는 아주 가는 결. 선으로 보이지 않게 여러 굵기를 섞어 밝기만 조금 흔든다
  const threads = [47, 113, 263].map((size) => Float32Array.from({ length: size }, () => Math.random() - 0.5))
  for (let y = 0; y < n; y++) {
    for (let x = 0; x < n; x++) {
      const [dx, dy] = [((x + 0.5) / n - 0.5) * 2 * SUN, ((y + 0.5) / n - 0.5) * 2 * SUN]
      const d = Math.hypot(dx, dy)
      if (d >= SUN) continue
      const turn = Math.atan2(dy, dx) / (Math.PI * 2) + 0.5
      let thread = 0
      for (const t of threads) {
        const at = turn * t.length
        const i = Math.floor(at) % t.length
        const f = at - Math.floor(at)
        thread += t[i] + (t[(i + 1) % t.length] - t[i]) * f * f * (3 - 2 * f)
      }
      const edge = (1 - (d / SUN) ** 2) ** 2
      const light = (30 * Math.exp(-((d / 13) ** 2)) + (2600 / (d * d + 64)) * (1 + thread * 0.2 * Math.min(1, d / 40))) * edge
      const p = (y * n + x) * 4
      img.data[p] = img.data[p + 1] = img.data[p + 2] = 255
      // 어두운 끝자락에 띠가 생기지 않게 반 단계 안에서 흩뜨린다
      img.data[p + 3] = (1 - Math.exp(-light)) * 255 + Math.random() - 0.5
    }
  }
  ctx.putImageData(img, 0, 0)
  sun.value = canvas.toDataURL()
}
const radiusOf = (c) => clamp(Math.min(c.w, c.h) * 0.12, 3, 12)
// 말린 가장자리에 글자가 걸치지 않게 큰 칸에서는 안쪽으로 들인다
const padOf = (c) => clamp(Math.min(c.w, c.h) * 0.06 - 2, 0, 6)
// 유리를 못 그리는 브라우저(WebGL 없음)에서는 등급 색 단색 칸으로 보인다
const flat = !hasGlass()
const rootStyle = getComputedStyle(document.documentElement)
const rgbOf = (name) => { const hex = rootStyle.getPropertyValue(name).trim(); return [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255) }
const GLASS_RGB = Object.fromEntries(['glass', ...[1, 2, 3, 4, 5, 'cash'].map((t) => `tile-${t}`)].map((n) => [n, rgbOf(`--${n}`)]))
const cells = computed(() => layout.value.cells.filter((c) => byKey.value.has(c.key)).map((c) => {
  const a = byKey.value.get(c.key)
  const g = a.cash_currency ? null : gradeOf(a.score)
  const tile = g ?? 'cash'
  const look = { tile, bg: flat ? `color-mix(in srgb, var(--tile-${tile}) 36%, var(--glass))` : 'transparent', fg: g ? 'var(--on-fill-light)' : 'var(--text)' }
  return { ...c, a, g, look, label: assetLabel(a), link: a.market ? `/stocks/${a.market}/${a.symbol}` : null, tight: layout.value.frames.some((f) => f.tight && f.key === assetGroup(a)) }
}))
const frames = computed(() => {
  const total = items.value.reduce((t, i) => t + Math.max(0, i.value), empty.value)
  return layout.value.frames.map((f) => {
    const share = props.budget ? props.budget.ratios[f.key] / 100 : items.value.filter(inFrame(f)).reduce((t, i) => t + Math.max(0, i.value), f.key === 'stock' ? empty.value : 0) / (total || 1)
    const name = f.level === 3 ? clusterName(f.key) : ASSET_GROUP_NAMES[f.key]
    const pct = props.budget ? `${Math.round(props.budget.ratios[f.key] * 10) / 10}%` : formatPct(share)
    // 처음 구성에서는 금액도 함께 쓴다. 이름과 나란히 들어가지 않으면 비율만 쓴다
    const long = props.budget ? `${pct} · ${formatKrwKo(props.budget.amounts[f.key])}` : pct
    const shareText = [...long].length * 9 + 60 <= f.w ? long : pct
    const marks = frameChecks(f)
    // 띠 오른쪽 끝에서 + 단추(바깥 칸, 고칠 수 있을 때만)와 느낌표가 20px씩, '주식' 하위 칸의 묶음 단추가 44px 차지한다
    const icons = (canAdd(f) ? 20 : 0) + (marks.length ? 20 : 0) + (groupable(f) ? 44 : 0)
    // 이름과 숫자가 함께 들어가지 않으면 이름만 쓴다(숫자만 있으면 어느 칸인지 모른다)
    const right = icons + 18 + [...shareText].length * 7.5
    const both = f.head ? clipTo(name, f.w - right - 9) : null
    // 유리가 한 장도 없는 자산군. 좁게 접혀도(thin) 뒤의 불빛과 별이 뚫려 보이지 않게 통째로 막는다
    const bare = f.level === 1 && !cells.value.some((c) => assetGroup(c.a) === f.key)
    return { ...f, name, share, shareText, marks, icons, bare, showShare: !!both, mini: f.level === 3 && (f.side ? f.h >= 13 : f.head && f.w >= 13 && !marks.length) ? [...name][0] : null, text: f.head ? both ?? clipTo(name, f.w - 16 - icons) : null }
  })
})
// 좁은 빈 자산군 칸(thin)은 띠 대신 이름·%·+·느낌표를 직접 놓는다: 좌우로 나누면 가운데 맞춰 위아래로, 위아래로 나누면 한 줄로
// 세로로 좁은 칸(tight)도 이름·%를 두 줄로 쓰고 +·느낌표를 그 아래 나란히 둔다. 종목 칸은 그 밑에서 시작한다(portfolio.js tightHead)
const stacked = (f) => f.level === 1 && (f.thin || f.tight)
const thinAt = (f) => {
  if (!f.tight && narrow.value) return { name: [9, f.h / 2 + 4], share: [45, f.h / 2 + 4], plus: [84, f.h / 2 - MARK / 2], mark: [104, f.h / 2 - MARK / 2], anchor: 'start' }
  // +와 느낌표가 둘 다 있으면 나란히, 하나면 가운데
  const both = canAdd(f) && f.marks.length > 0
  return { name: [f.w / 2, 16], share: [f.w / 2, 32], plus: [f.w / 2 - (both ? MARK + 1 : MARK / 2), 38], mark: [f.w / 2 + (both ? 1 : -MARK / 2), 38], anchor: 'middle' }
}
// 가상 상자는 그 자산군 칸의 시작 자리에서 기준 비율 길이(layout.goal)로 늘고 준다. 판 끝을 넘으면 안쪽으로 당긴다
const goalBoxes = computed(() => {
  if (goalPhase.value === 'off') return []
  const g = (layout.value.goal ?? []).find((x) => x.key === goalKey.value)
  const now = frames.value.find((f) => f.level === 1 && f.key === goalKey.value)
  if (!g || !now) return []
  const row = !narrow.value
  const target = row
    ? { x: Math.min(now.x, width.value - g.w), y: now.y, w: g.w, h: now.h }
    : { x: now.x, y: Math.min(now.y, height.value - g.h), w: now.w, h: g.h }
  const r = goalPhase.value === 'to' ? target : now
  const label = `${ASSET_GROUP_NAMES[g.key]} 목표 ${formatPct(g.share)}`
  return [{ key: g.key, x: r.x, y: r.y, w: r.w, h: r.h, label: target.w > 70 && target.h > 40 ? clipTo(label, target.w - 16) : null }]
})
const hidden = computed(() => assets.value.filter((a) => !(a.weight > 0)).length)

// 느낌표 원(17px)의 왼쪽 위 좌표. 그리는 자리(템플릿의 translate)와 같은 값이다
const MARK = 17
const markAt = (kind, r) => {
  if (kind === 'cell') return { x: r.x + r.w - 21, y: r.y + 4 }
  if (stacked(r)) {
    const [x, y] = thinAt(r).mark
    return { x: r.x + x, y: r.y + y }
  }
  // 느낌표는 + 단추 왼쪽이다(+가 없는 군집 칸·읽기 전용 보기는 띠 오른쪽 끝)
  const right = canAdd(r) ? 44 : 24
  // 띠보다 좁은 군집 칸에서 옆 칸으로 넘어가지 않게 한다
  return { x: Math.max(r.x, r.x + r.w - right), y: r.h >= 24 ? r.y + 2 : r.y + r.h / 2 - MARK / 2 }
}
// '주식' 하위 칸의 묶음 단추: 띠가 있고 군집 정보가 있을 때만
const groupable = (f) => f.key === 'stock-stock' && f.level === 2 && f.head && items.value.some((i) => i.cluster !== 'etc')
// 바깥 자산군 칸의 + 단추 자리(왼쪽 위). 띠 오른쪽 끝이다
const plusAt = (f) => {
  if (stacked(f)) {
    const [x, y] = thinAt(f).plus
    return { x: f.x + x, y: f.y + y }
  }
  return { x: f.x + f.w - 24, y: f.h >= 24 ? f.y + 2 : f.y + f.h / 2 - MARK / 2 }
}
// + 단추로 여는 추가 창. 단추 바로 아래에 붙이고, 창 폭(약 18rem ≈ 288px)이 오른쪽으로 들어가지 않으면 판 오른쪽 끝에 맞춘다
const adding = ref(null)
// 새 돈은 '추가 투자'로만 들어온다(사용자 결정 2026-12-23). 처음 넣을 때(평가 결과 없음)만 현금도 더할 수 있다
const canAdd = (f) => f.level === 1 && !readOnly.value && !(f.key === 'cash' && res.value)
const addRoot = ref(null)
const addPop = computed(() => {
  const f = adding.value && frames.value.find((x) => x.level === 1 && x.key === adding.value)
  if (!f) return null
  const p = plusAt(f)
  const pct = (v, of) => `${((v / of) * 100).toFixed(2)}%`
  const side = p.x + 288 <= width.value ? { left: pct(p.x, width.value) } : { right: '0%' }
  return { group: f.key, style: { ...side, top: pct(p.y + MARK, height.value) } }
})
function toggleAdd(key) {
  if (readOnly.value) return
  info.value = null
  edit.value = null
  pin.value = null
  adding.value = adding.value === key ? null : key
}
// 목록은 느낌표 바로 아래에 붙인다. 목록 폭(최대 18rem ≈ 288px)이 왼쪽으로 들어갈 자리가 있으면 느낌표 오른쪽 끝에 맞추고,
// 없으면 느낌표 왼쪽 끝에서 오른쪽으로 편다(판 밖으로 나가지 않게)
const pop = computed(() => {
  const id = openMark.value
  if (!id) return null
  const c = cells.value.find((x) => markId('cell', x.key) === id)
  const f = c ? null : frames.value.find((x) => markId('frame', x.key) === id)
  const list = c ? cellChecks(c) : f?.marks ?? []
  if (!(c || f) || !list.length) return null
  const m = markAt(c ? 'cell' : 'frame', c ?? f)
  const pct = (v, of) => `${((v / of) * 100).toFixed(2)}%`
  const side = m.x + MARK >= 288 ? { right: pct(width.value - m.x - MARK, width.value) } : { left: pct(Math.max(0, m.x), width.value) }
  return { id, list, style: { ...side, top: pct(m.y + MARK, height.value) } }
})
// 트리맵 위 숫자는 판에 그린 느낌표 개수다. 항목 수로 세면 한 칸에 둘(비중 한도 + 하락 전환)이 붙거나 느낌표를 못 그리는
// 작은 칸이 있을 때 눈으로 센 개수와 어긋난다(사용자 피드백 2026-12-21). 작은 칸의 항목은 칸 정보 창에 보인다
// 로고가 없는 종목(일부 소형주). 받아 보고서야 알 수 있어 실패한 주소를 적어 두고 다시 그리지 않는다
const noLogo = ref(new Set())
// 국기만 먼저 뜨지 않게 로고가 그려진 뒤에 겹친다
const gotLogo = ref(new Set())
// 이름 아래 둘째 줄(주 수·기본 채권 표시, !126)까지 비켜 48px 아래에 둔다. 둘째 줄이 없는 칸도 같은 자리에 두어 줄이 생겨도 로고가 튀지 않게 한다
const logoOf = (c) => {
  if (!c.a.market) return null
  const url = logoUrl(c.a.market, c.a.symbol)
  const box = noLogo.value.has(url) ? null : logoBox(c.w, c.h, (big(c) ? 58 : fits(c) ? 48 : (heldAt(c)?.y ?? -6) + 6) + padOf(c))
  return box && { url, ...box, flag: flagBox(box.size) }
}
const cellMark = (c) => cellHasMark(c, cellChecks(c).length)
const checkCount = computed(() => markCount(cells.value, frames.value, cellChecks))

// 주식 빈 칸. 저장된 포트폴리오에서는 주식을 줄인 몫이고 누르면 종목 추가 창이 열린다. 처음 구성에서는 누르면 그 자리에서 종목 화면으로 퍼져 나가도록 칸의 화면 좌표를 넘긴다
const slot = computed(() => {
  const c = layout.value.cells.find((x) => x.key === SLOT_KEY)
  if (!c) return null
  const text = stockSlotText(props.budget ? props.budget.unallocatedStockKrw : empty.value)
  const rich = c.w > 220 && c.h > 110
  const compact = !rich && c.w > 110 && c.h > 40
  return { ...c, text, rich, compact, r: radiusOf(c) }
})
const slotEl = ref(null)
// 빈 칸은 평소에 막아 두고 누르면 덮개가 그 안에 하늘을 띄운다. 판 뒤의 하늘과 같은 자리에서 이어지게 시선을 창 좌표로 함께 보낸다
function explore() {
  const { left, top, width: w, height: h } = slotEl.value.getBoundingClientRect()
  const at = box.value.getBoundingClientRect()
  emit('explore', { left, top, width: w, height: h, sky: { ...sky.value, x: at.left + sky.value.x, y: at.top + sky.value.y } })
}

// 처음 구성의 두 경계. 좌우로 나눈 판은 x, 위아래로 나눈 판(휴대폰)은 y로 잰다
const EDGE_NAMES = { stock: '주식과 채권 경계', cash: '채권과 현금 경계' }
const edges = computed(() => layout.value.edges.filter((e) => !props.budget.limits || props.budget.limits[e.key]).map((e) => {
  const r = props.budget.ratios
  const at = e.key === 'stock' ? (props.budget.at ?? r.stock) : 100 - r.cash
  const [lo, hi] = props.budget.limits?.[e.key] ?? (e.key === 'stock' ? [Math.min(props.budget.minStock, 100 - r.cash), 100 - r.cash] : [r.stock, 100])
  const own = props.budget.own ?? r
  const text = `${props.budget.own ? '새 돈 ' : ''}${e.key === 'stock' ? `주식 ${own.stock}% · 채권 ${own.bond}%` : `채권 ${own.bond}% · 현금 ${own.cash}%`}`
  const pos = `${((e.at / (narrow.value ? height.value : width.value)) * 100).toFixed(3)}%`
  return { ...e, pct: at, lo, hi, text, style: narrow.value ? { top: pos } : { left: pos } }
}))
const focusedEdge = ref(null)
// 놓으면 말풍선을 닫는다. 초점은 남아 있어(화살표로 다듬기) 초점만 보고 띄우면 옆 칸 제목을 계속 가린다. 화살표를 누르면 다시 뜬다
function endEdge() {
  dragging.value = null
  focusedEdge.value = null
}
const snap = (v, by) => Math.round(v / by) * by
function onEdgeDown(e, key) {
  e.currentTarget.setPointerCapture(e.pointerId)
  // 글자 선택을 막느라 기본 동작을 껐으므로 초점도 직접 준다(끈 뒤 화살표로 1%씩 다듬는다)
  e.currentTarget.focus({ preventScroll: true })
  dragging.value = key
}
function onEdgeMove(e, key) {
  if (dragging.value !== key) return
  const r = box.value.getBoundingClientRect()
  const ratio = narrow.value ? (e.clientY - r.top) / (r.height || 1) : (e.clientX - r.left) / (r.width || 1)
  emit('ratio', { edge: key, pct: snap(ratio * 100, (e.shiftKey ? 5 : 1) * (props.budget.step ?? 1)) })
}
function onEdgeKey(e, edge) {
  const step = { ArrowLeft: -1, ArrowUp: -1, ArrowRight: 1, ArrowDown: 1 }[e.key]
  if (!step) return
  e.preventDefault()
  focusedEdge.value = edge.key
  emit('ratio', { edge: edge.key, pct: edge.pct + step * (e.shiftKey ? 5 : 1) * (props.budget.step ?? 1) })
}

// 칸 끌기(설계 2026-12-23-treemap-resize): 칸 안쪽 변을 끌면 그 칸의 수량이 정수 주로 바뀐다. 끄는 동안 줄 나눔을 고정(plan)하고
// 놓으면 다시 정렬한다. 손가락은 스크롤과 겹치므로 꾹 눌러 칸을 잡은 뒤에만 끈다(onDown)
const GRIPS = [
  { side: 'left', axis: 'w', sign: -1 }, { side: 'right', axis: 'w', sign: 1 }, { side: 'top', axis: 'h', sign: -1 }, { side: 'bottom', axis: 'h', sign: 1 },
]
// 현금은 끌 수 있는 변이 하나뿐이라 넓게 잡고(칸 사이 틈까지) 막대로 자리를 보인다. 종목 칸은 네 변이 다 되고 가운데가 버리기라 좁게 둔다
const CASH_GRIP = { in: 14, out: 5 }
const gripRect = (c, side) => {
  if (c.a.cash_currency) {
    const { out } = CASH_GRIP
    return side === 'left' ? { x: -out, y: 0, width: out + Math.min(CASH_GRIP.in, c.w / 3), height: c.h } : { x: 0, y: -out, width: c.w, height: out + Math.min(CASH_GRIP.in, c.h / 3) }
  }
  const [tw, th] = [Math.min(8, c.w / 4), Math.min(8, c.h / 4)]
  return side === 'left' || side === 'right'
    ? { x: side === 'left' ? 0 : c.w - tw, y: 0, width: tw, height: c.h }
    : { x: tw, y: side === 'top' ? 0 : c.h - th, width: c.w - 2 * tw, height: th }
}
const cashBar = (c) => (narrow.value ? { x: c.w / 2 - 16, y: 3, width: 32, height: 4 } : { x: 3, y: c.h / 2 - 16, width: 4, height: 32 })
// 현금은 맨 끝 자산군이라 앞쪽 변만 움직인다. 나머지 변은 판 끝에 붙어 있어 끌어도 그대로다
const gripsOf = (c) => (c.a.cash_currency ? GRIPS.filter((g) => g.side === (narrow.value ? 'top' : 'left')) : GRIPS)
const quantityOf = (c) => (props.embedded ? c.a.quantity : rowQty.value.get(c.key))
const resizable = (c) => (props.embedded ? sizes.value?.maxQty?.[c.key] != null
  : !readOnly.value && c.a.value_krw > 0 && c.a.quantity > 0 && quantityOf(c) > 0
    // 현금은 주식 빈 칸과만 주고받는다. 달러는 환전이라 빈 칸으로 옮기지 않고, 현금뿐이면 판을 다 덮어 끌 것이 없다
    && !(c.a.cash_currency && (c.key !== KRW_CASH || liveTotal.value <= cashTotal.value)))
// 1주가 이보다 작게 움직이면 끊어지는 것이 보이지 않아 여러 주씩 옮긴다
const STEP_PX = 6
const sizeBase = (c) => {
  const price = c.a.value_krw / c.a.quantity
  const from = quantityOf(c)
  const cash = toNumber(store.rows.find((r) => r.key === KRW_CASH)?.quantity) ?? 0
  const max = props.embedded ? sizes.value.maxQty[c.key] : Math.max(from, Math.floor(from + cash / price))
  // 조정안에서 줄인 돈은 빈 칸이 아니라 현금이 받는다. 편집 표의 빈 칸 기록(stockMoved)이 끄는 동안의 배치에 섞이지 않게 한다
  const moved = props.embedded ? -Infinity : store.stockMoved
  return { key: c.key, price, from, cash, max, moved, empty: empty.value, ratios: props.budget?.own ?? props.budget?.ratios, quantity: from, blocked: false }
}
const cashTotal = computed(() => items.value.filter((i) => i.group === 'cash').reduce((t, i) => t + i.value, 0))
// 현금 끌기에 쓸 값. max: 빈 칸을 다 받은 금액, along: 자산군들이 비율대로 나눠 갖는 길이
function cashBase(c) {
  const cash = cashTotal.value
  const group = layout.value.frames.find((f) => f.level === 1 && f.key === 'cash')
  const len = narrow.value ? group.h : group.w
  const share = cash / (liveTotal.value || 1)
  // 최소 길이로 버티는 작은 현금은 칸 길이가 비율과 달라 판 길이로 잰다
  const along = len > least.value + 1 && share > 0 ? len / share : narrow.value ? height.value : width.value
  return { max: quantityOf(c) + empty.value, total: liveTotal.value, along, step: cashStep(liveTotal.value) }
}
function commitSize(s, quantity) {
  if (s.step) return store.moveCash(quantity)
  if (props.embedded) emit('resize', { key: s.key, quantity, base: { quantity: s.from, ratios: s.ratios } })
  else store.resize(s.key, quantity, { quantity: s.from, cash: s.cash, price: s.price })
}
function applySize(quantity, blocked = false, visual = null) {
  const s = sizing.value
  if (quantity !== s.quantity) commitSize(s, quantity)
  if (quantity !== s.quantity || blocked !== s.blocked || visual !== s.visual) sizing.value = { ...s, quantity, blocked, visual }
}
// 끌고 난 뒤 따라오는 click이 수량 입력 창을 열지 않게 한다
let sized = false

// 놓은 뒤에도 끌 때와 같은 움직임(svg.notch)으로 제자리를 찾는다
const SPRING_MS = 260
const springy = ref(false)
let springTimer = 0
function spring() {
  springy.value = true
  clearTimeout(springTimer)
  springTimer = setTimeout(() => { springy.value = false }, SPRING_MS)
}

// 칸 버리기(사용자 요청 2026-12-23): 칸 가운데를 잡아 판 밖에 놓으면 그 종목을 뺀다. 현금은 버리면 총액이 줄어 버리지 않는다. 칸째로 손을 따라오고
// 손이 판을 벗어나면 절반만 따라와 당겨지는 느낌을 주다가, TOSS_OUT만큼 벗어나는 순간 손끝으로 튀어나가고 '삭제하기'가 보인다.
// 칸은 겹침 순서와 판 밖 잘림 때문에 화면 전체를 덮는 svg(.fly)에 따로 그리고 제자리 칸은 감춘다
const TOSS_OUT = 44
// 처음 구성의 현금 몫은 경계로 정하고, 조정안은 총액이 그대로라 현금을 버리지 않는다. 추가 투자에서는 새로 담은 것만 버린다
const removable = (c) => (props.embedded ? !!sizes.value && !c.a.cash_currency && (props.budget?.removable?.includes(c.key) ?? true) : !readOnly.value && !c.a.cash_currency)
const toss = ref(null)
let grab = null
let tossTimer = 0
let popAt = 0
const clamp = (v, lo, hi) => Math.min(Math.max(v, lo), Math.max(lo, hi))
function onGrabMove(e) {
  const [dx, dy] = [e.clientX - grab.x, e.clientY - grab.y]
  if (!toss.value && Math.hypot(dx, dy) <= 8) return
  if (!toss.value) {
    sized = true
    info.value = null
    keyed.value = null
  }
  const { c } = grab
  const r = box.value.getBoundingClientRect()
  // 창 끝까지 자리가 좁은 쪽(왼쪽 여백 등)은 그 절반만 벗어나도 나간 것으로 본다. 그러지 않으면 그쪽으로는 버릴 수 없다
  // 창 너비는 스크롤바를 뺀 값(clientWidth)으로 잰다. innerWidth로 재면 스크롤바 바로 앞에서만 나간다
  const wide = document.documentElement.clientWidth
  const gap = (space) => Math.min(TOSS_OUT, Math.max(0, space) / 2)
  const out = e.clientX < r.left - gap(r.left) || e.clientX > r.right + gap(wide - r.right)
    || e.clientY < r.top - gap(r.top) || e.clientY > r.bottom + gap(window.innerHeight - r.bottom)
  // 튀는 곡선은 경계를 넘나드는 순간에만 쓴다. 계속 쓰면 손을 늦게 따라온다
  const now = performance.now()
  if (out !== !!toss.value?.out) popAt = now
  const pop = now - popAt < SPRING_MS
  if (out) {
    // 큰 칸이 그대로 나오면 화면을 덮으므로 '삭제하기'가 읽히는 크기로 줄이고 손끝에 가운데를 맞춘다. 판이 창 끝까지 찬 화면에서도
    // 문구가 잘리지 않게 창 안에 둔다
    const [w, h] = [clamp(c.w, 170, 260), clamp(c.h, 100, 180)]
    toss.value = { c, out, pop, w, h, x: clamp(e.clientX - w / 2, 4, wide - w - 4), y: clamp(e.clientY - h / 2, 4, window.innerHeight - h - 4) }
    return
  }
  const pull = (at, from, lo, hi) => { const held = clamp(at, lo, hi); return held - from + (at - held) / 2 }
  toss.value = { c, out, pop, w: c.w, h: c.h, x: r.left + c.x + pull(e.clientX, grab.x, r.left, r.right), y: r.top + c.y + pull(e.clientY, grab.y, r.top, r.bottom) }
}
// 버리지 않고 놓으면 제자리로 당겨져 돌아간 뒤 사라진다
function dropBack() {
  const t = toss.value
  grab = null
  if (!t || t.back) return
  const r = box.value.getBoundingClientRect()
  toss.value = { ...t, out: false, pop: true, back: true, w: t.c.w, h: t.c.h, x: r.left + t.c.x, y: r.top + t.c.y }
  clearTimeout(tossTimer)
  tossTimer = setTimeout(() => { toss.value = null }, SPRING_MS)
}
function onGrabUp() {
  const { c } = grab
  if (!toss.value?.out) return dropBack()
  grab = null
  toss.value = null
  spring()
  if (props.embedded) emit('discard', c.key)
  else store.discard(c.key, liveValue(c.a))
}
function onGripDown(e, c, grip) {
  if (e.pointerType === 'touch' || e.button !== 0) return
  e.preventDefault()
  e.currentTarget.setPointerCapture(e.pointerId)
  // 끈 뒤 화살표로 한 주씩 다듬는다
  e.currentTarget.parentNode.focus({ preventScroll: true })
  startSize(c, grip, e.clientX, e.clientY)
}
function startSize(c, grip, x, y) {
  sized = false
  info.value = null
  edit.value = null
  adding.value = null
  pin.value = null
  keyed.value = null
  animate.value = false
  plan.value = new Map()
  // 지금 배치로 줄 나눔을 적어 둔다
  layoutOf(items.value, props.budget, empty.value)
  const s = sizeBase(c)
  const size = c[grip.axis]
  if (c.a.cash_currency) {
    sizing.value = { ...s, ...grip, ...cashBase(c), x, y }
    return
  }
  sizing.value = { ...s, ...grip, size, x, y, items: items.value, budget: props.budget, unit: Math.max(1, Math.ceil((STEP_PX * s.from) / size)) }
}
function onGripMove(e) {
  const s = sizing.value
  if (!s) return
  const d = s.sign * (s.axis === 'w' ? e.clientX - s.x : e.clientY - s.y)
  if (Math.abs(d) < 3) return applySize(s.from)
  sized = true
  if (s.step) {
    const { quantity, blocked } = cashDrag(s, d)
    return applySize(quantity, blocked)
  }
  const target = s.size + d
  const sizeAt = (q) => {
    const next = resizePreview(s.items, s.budget, s, q)
    return layoutOf(next.items, next.budget, next.empty).cells.find((x) => x.key === s.key)?.[s.axis] ?? 0
  }
  const { quantity: q, blocked } = dragQuantity({ sizeAt, size: s.size, target, from: s.from, max: s.max, unit: s.unit })
  // 다음 주로 넘어가기 전까지는 손을 조금만(35%) 따라가며 버틴다. 넘어가는 순간 나머지를 한꺼번에 움직여 툭 끊긴다
  const size = sizeAt(q)
  const perShare = Math.max(Math.abs(sizeAt(q + s.unit) - size) / s.unit, (s.size / s.from) * 0.3)
  // 1주나 현금 한도에서 막히면 더 갈 주가 없어도 10px까지는 늘어나 막혔음을 느끼게 한다
  const most = Math.max(s.unit * 0.4, blocked || q <= 1 ? (10 * s.from) / s.size : 0)
  applySize(q, blocked, Math.max(Math.min(0.3, s.from / 2), q + clamp(((target - size) * 0.35) / perShare, -most, most)))
}
function endSize() {
  if (!sizing.value) return
  sizing.value = null
  plan.value = null
  spring()
  settle()
}
// 손가락 끌기는 칸이 받는다(onMove·onUp). 손잡이에 닿은 둘째 손가락이 첫 손가락의 끌기를 바꾸거나 끝내지 않게 한다
const gripMove = (e) => { if (e.pointerType !== 'touch') onGripMove(e) }
const gripEnd = (e) => { if (e.pointerType !== 'touch') endSize() }
const onGripClick = (e) => { if (sized) e.stopPropagation() }
// 화살표로 한 주씩(Shift는 10주). 바꾼 뒤 초점을 옮길 때까지 말풍선을 남긴다
const keyed = ref(null)
function onCellKey(e, c) {
  const dir = { ArrowRight: 1, ArrowUp: 1, ArrowLeft: -1, ArrowDown: -1 }[e.key]
  if (!dir || !resizable(c) || sizing.value) return
  e.preventDefault()
  info.value = null
  const s = sizeBase(c)
  if (c.a.cash_currency) {
    const at = cashBase(c)
    // 한 칸보다 적은 현금은 줄이다 늘지 않게 그대로 둔다
    const want = s.from + dir * at.step * (e.shiftKey ? 10 : 1)
    const q = Math.min(at.max, Math.max(Math.min(at.step, s.from), want))
    if (q !== s.from) {
      spring()
      commitSize({ ...s, ...at }, q)
    }
    keyed.value = { key: c.key, blocked: q < want }
    return
  }
  const step = e.shiftKey ? 10 : 1
  const want = dir > 0 ? Math.floor(s.from + step) : Math.max(1, Math.ceil(s.from - step))
  const q = dir > 0 ? Math.max(s.from, Math.min(want, Math.floor(s.max))) : Math.min(s.from, want)
  if (q !== s.from) {
    spring()
    commitSize(s, q)
  }
  keyed.value = { key: c.key, blocked: q < want }
}
const sizeTip = computed(() => {
  const at = sizing.value ?? keyed.value
  const c = at && cells.value.find((x) => x.key === at.key)
  if (!c) return null
  const text = c.a.cash_currency ? cashResizeText(quantityOf(c), liveWeight(c.a), at.blocked) : resizeText(quantityOf(c), liveWeight(c.a), at.blocked)
  return { text, style: below(c) }
})

const gradeText = (c) => (c.a.cash_currency ? TREEMAP_TEXT.cash : c.g ? GRADE_NAMES[c.g - 1] : TREEMAP_TEXT.noScore)
// 이름은 칸이 넉넉할 때만 칸 폭에 맞게 자른다(13px 굵은 글자: 한글 약 13px, 그 밖 약 7.5px)
const fits = (c) => c.w > 50 && c.h > 30
// 넉넉한 칸은 이름을 본문 크기(15px)로 키운다. 폭 어림값(charW)은 13px 기준이라 BIG_SCALE로 맞춘다
const big = (c) => c.w >= 130 && c.h >= 110
const BIG_SCALE = 15 / 13
const nameY = (c) => (big(c) ? 26 : 22)
const charW = (ch) => (/[ㄱ-힣→]/.test(ch) ? 13 : 7.5)
const clipTo = (text, w) => {
  let [used, out] = [0, '']
  for (const ch of text) {
    used += charW(ch)
    if (used > w) return out.length >= 2 ? `${out.trimEnd()}…` : null
    out += ch
  }
  return out
}
// 현금 칸은 통화 기호가 종목명, 금액이 주 수 자리에 온다(사용자 요청 2026-12-23)
const nameOf = (c) => (c.a.cash_currency ? (c.a.cash_currency === 'KRW' ? '₩' : '$') : c.label)
const clip = (c, mark = 0) => clipTo(nameOf(c), (c.w - 18 - mark) / (big(c) ? BIG_SCALE : 1))
const liveWeight = (a) => (props.budget && a.weight != null ? a.weight : liveTotal.value > 0 ? liveValue(a) / liveTotal.value : 0)
// 칸의 주 수(현금은 만·억 단위로 줄인 금액). 이름 아래 줄에 쓰고, 낮은 칸은 이름 옆에 자리가 남을 때만 쓴다
const heldQty = (c) => (props.embedded ? c.a.quantity : rowQty.value.get(c.key))
const amountText = (c, q) => (c.a.cash_currency ? shortMoney(q) : `${formatQuantity(q)}주`)
const heldText = (c) => (heldQty(c) > 0 ? amountText(c, heldQty(c)) : null)
const savedQty = computed(() => new Map(store.saved.map((r) => [r.key, toNumber(r.quantity)])))
// 저장하기 전까지 보일 바꾸기 전 수량. 저장된 포트폴리오는 저장본, 처음 구성·조정안은 칸을 처음 조절하기 전 값이다. 안 바뀌었으면 null
const movedFrom = (c) => {
  const from = props.embedded ? sizes.value?.from?.[c.key] : readOnly.value ? null : savedQty.value.get(c.key)
  return from > 0 && from !== heldQty(c) ? from : null
}
const textW = (text) => [...text].reduce((t, ch) => t + charW(ch), 0)
// 좁은 칸의 주 수·금액(12px) 폭. 넉넉한 어림값(charW)으로 재면 들어갈 금액도 못 쓴다
const slimW = (text) => [...text].reduce((t, ch) => t + (/[ ,.]/.test(ch) ? 3.6 : /[ㄱ-힣]/.test(ch) ? 12 : 7.2), 0)
const heldAt = (c) => {
  const now = heldText(c)
  if (!now) return null
  // 좁아서 이름도 못 쓰는 칸(폭이 최소인 현금)은 가운데에 맞춘다
  if (!fits(c)) return c.h > 30 && slimW(now) <= c.w - 2 ? { text: now, x: (c.w - slimW(now)) / 2, y: c.h > 48 ? 40 : 22 } : null
  const from = movedFrom(c)
  const before = from === null ? null : amountText(c, from)
  // 줄인 금액이 같으면(137만 → 137만) 바뀐 것이 보이지 않아 지금 값만 쓴다
  const moved = before !== null && before !== now ? (heldQty(c) > from ? 'up' : 'down') : null
  const low = c.h <= 48
  const x = low ? 10 + textW(nameOf(c)) + (moved ? 14 : 8) : moved ? 16 : 10
  const room = c.w - x - (moved ? 14 : 8) - (low && cellChecks(c).length ? 20 : 0)
  const text = (moved ? [`${before} → ${now}`, now] : [now]).find((t) => textW(t) <= room)
  // 자를 때 쓰는 어림값(charW)은 넉넉해 알약에 쓰면 오른쪽이 남는다. 빈칸·쉼표를 좁게 세고 글자를 가운데에 맞춘다
  const w = text && [...text].reduce((t, ch) => t + (/[ ,.]/.test(ch) ? 3.6 : charW(ch)), 0)
  // 현금은 금액이 빠지면 '₩'만 남아 무슨 칸인지 읽히지 않는다. 여백을 줄여서라도 쓴다
  if (!text && c.a.cash_currency && !low && slimW(now) <= c.w - 6) return { text: now, x: Math.min(10, c.w - 3 - slimW(now)), y: 41 }
  return text ? { text, x, y: low ? 22 : big(c) ? 47 : 41, moved, w } : null
}
const bondNote = (c) => (c.a.isDefault && c.h > 68 ? clipTo(BUILDER_TEXT.bondBadge, c.w - 18) : null)
const enter = (e, c) => { if (e.pointerType === 'mouse') { info.value = c.key; emit('hover', c.key) } }
const leave = (e, c) => { if (e.pointerType === 'mouse') { if (info.value === c.key) info.value = null; emit('hover', null) } }
const aria = (c) => `${c.label}, ${heldText(c) ? `${heldText(c)}, ` : ''}비중 ${formatPct(liveWeight(c.a))}, ${c.a.risk_share == null ? '' : `위험 기여 ${formatPct(c.a.risk_share)}, `}${gradeText(c)}${cellChecks(c).length ? `, ${checkLabel(cellChecks(c).length)}` : ''}`

// 칸 아래 창(정보·수량 입력)의 자리. 창 폭(약 16rem ≈ 256px)이 칸 왼쪽 끝에서 오른쪽으로 들어가면 칸 왼쪽에 맞추고,
// 아니면 판 오른쪽 끝에 맞춘다
const below = (c) => {
  const pct = (v, of) => `${((v / of) * 100).toFixed(2)}%`
  const side = c.x + 256 <= width.value ? { left: pct(c.x, width.value) } : { right: '0%' }
  // 남은 창 높이를 채운 판이 아니면(좁은 화면) 아래에 이어지는 내용이 있어 늘 칸 아래에 둔다
  const [[at, y]] = Object.entries(room.value == null ? { top: c.y + c.h } : popPlace(c, height.value))
  return { ...side, [at]: pct(y, height.value) }
}
// 정보 창: 마우스는 올린 동안, 손가락은 누를 때마다 켜고 끈다. 느낌표 목록이나 수량 입력 창이 떠 있으면 띄우지 않는다
const info = ref(null)
// 손가락으로 연 창은 떠나는 일(pointerleave)이 없어, 다른 구성으로 바꾸거나 스크롤하면 직접 닫는다
const closeInfo = () => { info.value = null }
watch(() => props.result, closeInfo)
const infoCell = computed(() => {
  if (!info.value || openMark.value || edit.value || adding.value || sizing.value || keyed.value || toss.value) return null
  const c = cells.value.find((x) => x.key === info.value)
  if (!c) return null
  const a = c.a
  const ticker = a.cash_currency ? a.cash_currency : `${a.symbol} · ${a.market === 'kr' ? '국내' : '미국'}`
  const unit = a.cash_currency ? (a.cash_currency === 'KRW' ? '원' : '달러') : '주'
  const rows = [
    ['비중', formatPct(liveWeight(a))],
    ['위험 등급', a.cash_currency ? TREEMAP_TEXT.cash : c.g ? `${GRADE_NAMES[c.g - 1]} (${Math.round(a.score)}점)` : TREEMAP_TEXT.noScore],
    ['평가액', formatKrwKo(Math.round(liveValue(a)))],
  ]
  // 조정안은 수량 변화를 보인다. 위험 기여는 조정 뒤 값이 응답에 없어 두지 않는다
  if (a.proposal) rows.unshift(['조정', `${formatQuantity(a.proposal.quantity_before)} → ${formatQuantity(a.proposal.quantity_after)}${unit}`])
  // 현금은 변동성이 없어 위험 기여·예상 변동성을 두지 않는다(사용자 피드백 2026-12-21)
  if (!a.cash_currency && !a.proposal && heldText(c)) rows.unshift(['수량', movedFrom(c) === null ? heldText(c) : `${formatQuantity(movedFrom(c))}주 → ${heldText(c)}`])
  if (!a.cash_currency && !a.proposal && a.risk_share != null) rows.push(['위험 기여', formatPct(a.risk_share)])
  if (!a.cash_currency && a.sigma != null) rows.push(['예상 변동성(연)', formatPct(a.sigma)])
  // 느낌표를 그리지 못한 작은 칸은 점검 항목을 이 창에 보인다.
  // 휴대폰에서는 작은 칸 느낌표를 누르기 어려워(44px 영역을 깔면 이웃 칸을 덮는다) 늘 이 창에 보인다
  const notes = cellMark(c) && !narrow.value ? [] : cellChecks(c)
  return { key: c.key, name: c.label, ticker, rows, notes, style: below(c) }
})

// 수량 입력 창. 입력은 편집 표의 그 행 수량을 바로 바꾸고 차액은 칸 끌기처럼 원화 현금이 받는다(store.typeQuantity → 200ms 뒤 재계산, 칸 넓이는 rowQty로 즉시)
const editInput = ref(null)
// 창의 '저장본 → 지금' 줄의 앞 값. 저장본에 없는 새 행이면 빈 값('새로')이다
const editFrom = ref('')
// 0을 넣으면 칸이 사라지므로(넓이 0) 창은 마지막으로 본 칸 자리에 남긴다
let lastEditCell = null
const editCell = computed(() => {
  if (!edit.value) return null
  const found = cells.value.find((x) => x.key === edit.value)
  const c = found ?? (lastEditCell?.key === edit.value ? lastEditCell : null)
  const row = store.rows.find((r) => r.key === edit.value)
  if (!c || !row) return null
  lastEditCell = c
  const unit = c.a.cash_currency ? (c.a.cash_currency === 'KRW' ? '원' : '달러') : '주'
  return { key: c.key, name: c.label, link: c.link, row, unit, style: below(c) }
})
// 창을 열 때의 수량·현금·한 주 값. 칠 때마다 여기서 다시 센다
let editBase = null
const editOver = ref(false)
async function openEdit(c) {
  // 현금 금액을 고치면 총액이 바뀐다. 실제 보유를 바로잡는 것은 보유 종목 편집에서 한다
  if (readOnly.value || c.a.cash_currency) return
  info.value = null
  pin.value = null
  adding.value = null
  const row = store.rows.find((r) => r.key === c.key)
  if (!row) return
  edit.value = c.key
  editOver.value = false
  editBase = c.a.value_krw > 0 && c.a.quantity > 0 ? { ...sizeBase(c), quantity: quantityOf(c) ?? 0 } : null
  editFrom.value = store.saved.find((r) => r.key === c.key)?.quantity ?? ''
  await nextTick()
  editInput.value?.focus()
  editInput.value?.select()
}
function onQty(e) {
  // 시세가 없어 한 주 값을 모르면 옮길 돈을 셀 수 없어 수량만 바꾼다
  if (!editBase) return store.update(edit.value, { quantity: e.target.value })
  const { price, from, cash, max } = editBase
  editOver.value = toNumber(e.target.value) > from + cash / price + 1e-9
  if (editOver.value) e.target.value = String(max)
  store.typeQuantity(edit.value, e.target.value, editBase)
}
watch(edit, (key, old) => {
  const row = editBase?.key === old && store.rows.find((r) => r.key === old)
  // 빈칸으로 닫으면 그 종목의 돈이 총액에서 사라지므로 열 때 수량으로 돌리고, 0이면 돈은 이미 옮겼으니 행만 뺀다
  const n = row ? toNumber(row.quantity) : null
  if (row && !(n > 0)) {
    if (n === 0) store.discard(old, 0)
    else store.typeQuantity(old, String(editBase.quantity), editBase)
  }
  store.setInlineKey(key)
  // sync: 다른 칸을 바로 누르면 openEdit이 editBase를 새 칸 것으로 바꾸기 전에 앞 칸을 마무리해야 한다
}, { flush: 'sync' })
// 창 밖(다른 칸 포함)을 누르면 닫는다. 다른 칸을 누르면 그 칸의 창이 곧 다시 열린다
const popRoot = ref(null)
// 지운 뒤 창이 사라져 초점이 갈 곳이 없으므로 트리맵 제목(tabindex=-1)으로 옮긴다
async function removeEdit() {
  const key = edit.value
  const n = toNumber(store.rows.find((r) => r.key === key)?.quantity)
  edit.value = null
  if (editBase) store.discard(key, (n >= 0 && n !== null ? n : editBase.quantity) * editBase.price)
  else store.remove(key)
  await nextTick()
  document.getElementById('holdings-map-title')?.focus()
}
function onOutside(e) {
  if (e.pointerType === 'touch' && !box.value.contains(e.target)) {
    away = true
    wakeLights()
  }
  // '조정할 게 없어요' 팝업은 어디를 누르든 닫는다
  store.proposalNone = false
  // 휴대폰에서 짧게 눌러 연 정보 창은 칸 밖을 누르면 닫는다(칸 누르기는 onClick·onUp이 다시 연다)
  if (info.value && !box.value?.contains(e.target)) info.value = null
  if (edit.value && !popRoot.value?.contains(e.target)) edit.value = null
  if (adding.value && !addRoot.value?.contains(e.target)) adding.value = null
}

// 손가락: 짧게 누르면 정보 창. 0.5초 누르면 칸이 잡히고(armed), 그대로 떼면 수량 입력 창, 움직이면 마우스처럼 변은 크기 조절·가운데는 버리기다.
// 잡히기 전에 움직이면 스크롤이라 취소한다. 입력 창은 뗄 때 연다: 누르는 중에 열면 뗄 때 따라오는 마우스 이벤트가 초점을 칸으로 옮긴다.
// 손가락으로 누른 뒤 따라오는 click은 무시한다(click은 마우스·키보드의 수량 입력 창 열기다)
const PRESS_MS = 500
const PRESS_SLOP = 8
let pressTimer = 0
let press = null
const armed = ref(null)
const coarse = window.matchMedia('(pointer: coarse)').matches
const touchHint = computed(() => (!coarse || !cells.value.some((c) => resizable(c) || removable(c)) ? null : props.embedded ? TOUCH_HINT.embedded : TOUCH_HINT.main))
function arm(el, pointerId) {
  const c = cells.value.find((x) => x.key === press.key)
  // 할 수 있는 일이 없는 칸은 잡지 않는다. 떼면 짧게 누른 것처럼 정보 창이 뜬다
  if (!c || !(resizable(c) || removable(c))) return
  press.long = true
  armed.value = c.key
  info.value = null
  // 손가락은 처음 닿은 요소(변 손잡이·로고)가 이벤트를 붙잡는다. 칸이 받아야 끄는 동안 한곳에서 처리된다
  el.setPointerCapture(pointerId)
  navigator.vibrate?.(10)
}
// 잡은 칸을 처음 움직였을 때 무엇을 할지 정한다
function startTouchDrag(c) {
  const r = box.value.getBoundingClientRect()
  const grip = resizable(c) ? nearGrip(c, press.x - r.left - c.x, press.y - r.top - c.y, gripsOf(c), !removable(c)) : null
  press.moved = true
  if (grip) startSize(c, grip, press.x, press.y)
  else if (removable(c)) {
    edit.value = null
    adding.value = null
    pin.value = null
    clearTimeout(tossTimer)
    toss.value = null
    grab = { c, x: press.x, y: press.y }
  }
}
// 잡은 뒤에는 화면이 스크롤되지 않게 한다. 브라우저가 스크롤을 시작하면 pointercancel이 와서 끌기가 끊긴다.
// touchend도 막아 뒤따르는 마우스 이벤트가 입력칸의 초점을 뺏지 않게 한다
const holdTouch = (e) => { if (press?.long && e.cancelable) e.preventDefault() }
function onDown(e, c) {
  // 둘째 손가락이 끄는 중인 칸을 바꾸지 않게 한다
  if (!e.isPrimary) return
  // 변 손잡이가 먼저 받은 누르기가 여기까지 올라온다
  if (!sizing.value && e.button === 0) dentIn(c.key)
  if (e.pointerType !== 'touch') {
    press = null
    if (sizing.value) return
    sized = false
    if (e.button !== 0 || !removable(c)) return
    clearTimeout(tossTimer)
    toss.value = null
    grab = { c, x: e.clientX, y: e.clientY }
    e.currentTarget.setPointerCapture(e.pointerId)
    return
  }
  sized = false
  press = { key: c.key, x: e.clientX, y: e.clientY, long: false, moved: false }
  clearTimeout(pressTimer)
  const { currentTarget: el, pointerId } = e
  pressTimer = setTimeout(() => arm(el, pointerId), PRESS_MS)
}
function onMove(e, c) {
  if (e.pointerType === 'touch' && !e.isPrimary) return
  // 떼고 나서도 press가 남아 있어, 마우스를 함께 쓰는 기기에서 올리기만 해도 끌리지 않게 손가락만 받는다
  if (e.pointerType === 'touch' && press?.long) {
    if (!press.moved && Math.hypot(e.clientX - press.x, e.clientY - press.y) > PRESS_SLOP) startTouchDrag(c)
    if (sizing.value) return onGripMove(e)
  }
  if (grab) return onGrabMove(e)
  // 끄는 동안 칸이 마우스 밑에서 옮겨 가면 들어옴·나감이 어긋나 다른 칸의 정보 창이 남거나 안 뜬다. 움직일 때마다 맞춘다
  if (e.pointerType === 'mouse' && !e.buttons && info.value !== c.key) enter(e, c)
  if (press && !press.long && Math.hypot(e.clientX - press.x, e.clientY - press.y) > PRESS_SLOP) { clearTimeout(pressTimer); press = null }
}
function onUp(e, c) {
  if (e.pointerType === 'touch' && !e.isPrimary) return
  armed.value = null
  if (press?.long) endSize()
  if (grab) return onGrabUp()
  if (e.pointerType !== 'touch' || !press) return
  clearTimeout(pressTimer)
  if (!press.long) info.value = info.value === c.key ? null : c.key
  else if (press.moved) return
  // 수량 입력 창이 없는 칸(편집 표가 아닌 구성, 현금)은 정보 창으로 답한다
  else if (readOnly.value || c.a.cash_currency) info.value = c.key
  else openEdit(c)
}
function onCancel() {
  clearTimeout(pressTimer)
  armed.value = null
  if (press?.long) endSize()
  press = null
  dropBack()
}
function onClick(c) {
  if (sized) { sized = false; return }
  if (press) { press = null; return }
  openEdit(c)
}

// 칸 크기는 CSS 속성으로 줘야 배치가 바뀔 때 넓이도 전환된다(SVG 속성 값은 전환되지 않는다).
// 같은 값을 속성으로도 둔다: CSS 폭·높이를 모르는 브라우저는 속성으로 그린다
const dims = (c, inset = 1) => ({ width: Math.max(c.w - 2 * inset, 0), height: Math.max(c.h - 2 * inset, 0) })
const size = (c, inset = 1) => {
  const d = dims(c, inset)
  return { width: `${d.width}px`, height: `${d.height}px` }
}

function goStock(link) {
  edit.value = null
  router.push(link)
}

// 빛은 판 뒤에 하나뿐이고 마우스를 따라다닌다(사용자 요청 2026-12-23). 누르고 있는 동안은 자리를 지켜, 유리가 비켜난 자리와 틈에서 맨빛이 보인다.
// 판 가장자리에 가까워지면 짧은 구간에서 급히 어두워져 완전히 꺼지고, 마우스가 판을 떠나도 꺼진다(사용자 요청 2026-12-23).
// 아직 올린 적이 없으면 꺼져 있고, 처음 올리면 가까운 변의 바깥에서 마우스 자리로 빠르게 들어온다(사용자 요청 2026-12-23).
// 손가락은 누른 자리에서 켜지고 떼도 남는다: 짧게 누르면 켜지기도 전에 꺼진다. 판 밖을 누르면 꺼진다(사용자 요청 2026-12-23)
// 매 장면 Vue로 다시 그리면 무거워 유리 캔버스만 다시 그리고, 다 멎으면 멈춘다
const SPREAD = 0.6
// 이 거리(px) 안쪽에서 꺼진다. 낮은 판에서는 짧은 변의 22%까지만 차지한다
const DIM = 100
const calm = window.matchMedia('(prefers-reduced-motion: reduce)')
const light = { x: null, y: null, on: 0 }
let pressed = false
let away = false
// 빛을 손가락으로 켰는가. 휴대폰의 채권·현금 칸은 통째로 가장자리 구간에 들어, 어둡게 하면 눌러도 빛이 없다
let byTouch = false
// 칸 키 → 화면에 지금 보이는 자리와 눌린 배율
const spots = new Map()
// 하이라이트가 돈 각(도). 기기를 기울이면 빛이 도는 iOS처럼 마우스를 따라 조금 돈다
let tilt = 0
const TILT = 32
const aim = ref(null)
const pane = ref(null)
const flyPane = ref(null)
// 누르면 유리가 살짝 눌렸다가 되튄다(사용자 요청 2026-12-23: 출렁이지 않게). 감쇠비가 약 0.6이라 한 번만 조금 넘친다
const DENT = { k: 520, c: 27, hold: 90 }
const dents = new Map()
function dentIn(key) {
  if (calm.matches) return
  dents.set(key, { at: 0, v: 0, ...dents.get(key), down: true, since: performance.now() })
  wakeLights()
}
// 칸 밖에서 놓거나 스크롤로 취소돼도 풀리게 창에서 듣는다
function dentOut() {
  pressed = false
  for (const d of dents.values()) d.down = false
  wakeLights()
}
// 느낌표처럼 pointerup이 위로 번지지 않게 막은 단추도 있어 내려가는 길(capture)에서 듣는다
onMounted(() => { for (const t of ['pointerup', 'pointercancel']) window.addEventListener(t, dentOut, true) })
onBeforeUnmount(() => { for (const t of ['pointerup', 'pointercancel']) window.removeEventListener(t, dentOut, true) })
// 눌린 칸의 배율. 큰 칸도 가장자리가 최대 6px만 들어간다
function dentScale(key, w, h, dt) {
  const d = dents.get(key)
  if (!d) return 1
  // 짧게 눌러도 눌린 것이 보이게 잠깐은 눌린 채로 둔다
  const to = d.down || performance.now() - d.since < DENT.hold ? 1 : 0
  const steps = Math.ceil(dt * 120)
  for (let n = 0; n < steps; n++) {
    d.v += (((to - d.at) * DENT.k - d.v * DENT.c) * dt) / steps
    d.at += (d.v * dt) / steps
  }
  if (!to && Math.abs(d.at) < 0.01 && Math.abs(d.v) < 0.1) { dents.delete(key); return 1 }
  return 1 - (d.at * 2 * clamp(Math.min(w, h) * 0.03, 1.5, 6)) / Math.max(w, h, 1)
}
let lightFrame = 0
let lightAt = 0
function aimLight(e) {
  if (e.pointerType !== 'mouse') return
  // 창 밖에서 떼면 pointerup이 오지 않아, 단추를 뗀 움직임이 오면 푼다
  if (!e.buttons) pressed = false
  // 누른 채로 움직이는 동안은 누른 순간의 자리에 둔다
  if (pressed) return
  away = false
  byTouch = false
  aimAt(e)
}
function aimAt(e) {
  const b = e.currentTarget.getBoundingClientRect()
  aim.value = { x: ((e.clientX - b.left) / b.width) * width.value, y: ((e.clientY - b.top) / b.height) * height.value }
}
function holdLight(e) {
  if (!e.isPrimary) return
  // 지난 누르기는 새로 누를 때 비운다. 칸을 버리면 그 칸이 사라져 touchend가 판까지 올라오지 않는다
  press = null
  clearTimeout(pressTimer)
  byTouch = e.pointerType === 'touch'
  pressed = true
  away = false
  aimAt(e)
}
function leaveLight(e) {
  if (e.pointerType !== 'mouse') return
  away = true
  closeInfo()
  wakeLights()
}
// 화면에 지금 보이는 칸의 자리. CSS 전환으로 미끄러지는 중이면 layout의 값(도착할 자리)과 다르다
const shownAt = (el) => {
  const m = new DOMMatrixReadOnly(getComputedStyle(el).transform)
  const box = getComputedStyle(el.firstElementChild)
  return [m.e, m.f, parseFloat(box.width), parseFloat(box.height)]
}
// 칸이 제자리에서 멀어진 정도(0~1). 집어 든 유리가 뒤 화면을 비추는 정도에 쓴다
const farOf = (c, l) => clamp(Math.hypot(l.ox - c.x, l.oy - c.y) / Math.max(60, Math.min(l.w, l.h) * 0.8), 0, 1)
// 칸 c의 유리 한 장. l은 화면에 보이는 자리(spots)
function paneOf(c, l) {
  const size = { w: l.w * l.dent, h: l.h * l.dent }
  return {
    x: l.ox + 1 + (l.w - size.w) / 2, y: l.oy + 1 + (l.h - size.h) / 2, ...size, r: radiusOf(size), tile: GLASS_RGB[`tile-${c.look.tile}`], glass: GLASS_RGB.glass,
    // 현금은 위험 등급이 없어 유리가 빛을 절반만 통과시킨다
    pass: c.look.tile === 'cash' ? 0.5 : 1,
    // 큰 칸은 길게 풀어 글자 뒤가 띠로 보이지 않게 한다
    // 이름이 안 들어가는 좁은 칸도 주 수나 통화 기호는 쓴다
    shade: fits(size) || heldAt(c) || (c.a.cash_currency && c.h > 48) ? (l.h > 320 ? 300 : 136) : 0,
  }
}
function moveLights(dt) {
  const all = (name) => box.value?.querySelectorAll(name) ?? []
  const groups = all('.cell')
  let busy = animate.value || springy.value || !!sizing.value || !!toss.value
  const list = cells.value
  if (groups.length !== list.length) return busy
  const alive = new Set(list.map((c) => c.key))
  for (const key of spots.keys()) if (!alive.has(key)) spots.delete(key)
  if (aim.value) {
    const to = { x: clamp(aim.value.x, 0, width.value), y: clamp(aim.value.y, 0, height.value) }
    // 바깥에서는 어차피 꺼져 보이므로(아래 inside) 처음부터 켜 두면 판에 들어서며 저절로 밝아진다
    // 손가락은 지나온 길이 없어, 꺼져 있었으면 누른 자리에서 바로 밝아진다
    if (byTouch && light.on < 0.05) Object.assign(light, to)
    if (light.x === null) Object.assign(light, lightEntry(to, width.value, height.value), { on: 1 })
    // 손을 바로 뒤따르되 끊겨 보이지 않을 만큼만 늦춘다
    const near = calm.matches ? 1 : 1 - Math.exp(-dt * 14)
    light.x += (to.x - light.x) * near
    light.y += (to.y - light.y) * near
    // 누른 채 판을 벗어난 것(칸 버리기)은 놓을 때까지 떠난 것으로 보지 않는다
    const on = away && !pressed ? 0 : 1
    light.on += (on - light.on) * near
    if (Math.hypot(to.x - light.x, to.y - light.y) > 0.3 || Math.abs(on - light.on) > 0.005) busy = true
    else light.on = on
  }
  // 아직 올린 적이 없으면 자리가 없다. 꺼져 있어(on 0) 어디로 두든 보이지 않는다
  const [lx, ly] = [light.x ?? 0, light.y ?? 0]
  const side = Math.min(lx, ly, width.value - lx, height.value - ly)
  const inside = byTouch ? 1 : clamp((side - 6) / Math.min(DIM, Math.min(width.value, height.value) * 0.22), 0, 1)
  const power = light.on * inside * inside * (3 - 2 * inside)
  const turn = aim.value && !calm.matches ? (aim.value.x / width.value - 0.5) * 2 * TILT : 0
  tilt += (turn - tilt) * (1 - Math.exp(-dt * 6))
  if (Math.abs(turn - tilt) > 0.2) busy = true
  list.forEach((c, i) => {
    const fly = toss.value?.c.key === c.key ? box.value.querySelector('.fly-cell') : null
    let [ox, oy, w, h] = shownAt(fly ?? groups[i])
    if (fly) {
      // 집어 든 칸은 화면 좌표로 그려져 판 좌표로 바꾼다
      const b = box.value.getBoundingClientRect()
      ox -= b.left
      oy -= b.top
    }
    // CSS 전환은 animate를 끈 뒤에도 끝까지 간다(화면이 밀려 늦게 시작하면 더 늦게). 칸이 배치한 자리에 닿기 전에 멈추면 유리가 옛 자리에 남는다
    else if (Math.max(Math.abs(ox - c.x), Math.abs(oy - c.y), Math.abs(w - dims(c).width), Math.abs(h - dims(c).height)) > 0.5) busy = true
    // 집어 들면 눌림이 풀린다
    if (fly) dents.delete(c.key)
    const dent = dentScale(c.key, w, h, dt)
    // 글자·로고도 유리와 함께 눌린다. 자리(transform)는 Vue가 쓰므로 배율은 따로 있는 scale 속성에 준다
    if (dent !== 1) Object.assign(groups[i].style, { scale: dent.toFixed(4), transformOrigin: `${ox + 1 + w / 2}px ${oy + 1 + h / 2}px` })
    else if (groups[i].style.scale) Object.assign(groups[i].style, { scale: '', transformOrigin: '' })
    if (dents.has(c.key)) busy = true
    spots.set(c.key, { ox, oy, w, h, dent })
  })
  // 맨빛도 유리에 비친 빛과 같은 세기로 켜 둔다. 집을 때 켜면 불이 들어오는 것처럼 보인다(사용자 피드백 2026-12-23)
  const lamp = box.value?.querySelector('.lamp')
  lamp?.setAttribute('transform', `translate(${lx.toFixed(1)} ${ly.toFixed(1)}) scale(0.66)`)
  lamp?.setAttribute('opacity', power.toFixed(3))
  const held = toss.value && spots.get(toss.value.c.key)
  const key = ((-128 + tilt) * Math.PI) / 180
  // 판 어디에 있어도 먼 칸까지 등급 색이 읽히게 판 크기에 맞춰 퍼진다
  const glare = { x: lx, y: ly, r: Math.hypot(width.value, height.value) * SPREAD, power }
  drawGlass(pane.value, width.value, height.value, list.filter((c) => c.key !== toss.value?.c.key).map((c) => paneOf(c, spots.get(c.key))), glare, key)
  if (held && flyPane.value) {
    // 집어 든 유리는 판 밖으로도 나가므로 제 크기의 캔버스에 따로 그려 화면 좌표로 옮긴다
    const b = box.value.getBoundingClientRect()
    const own = paneOf(toss.value.c, held)
    const [dx, dy] = [held.ox + 1, held.oy + 1]
    // 집는 순간에는 놓여 있을 때와 똑같이 보이고(사용자 피드백 2026-12-23: 갑자기 투명해진다), 제자리에서 멀어지는 만큼만 뒤 화면이 옅게 비친다
    drawGlass(flyPane.value, held.w, held.h, [{ ...own, x: 0, y: 0 }], { ...glare, x: glare.x - dx, y: glare.y - dy }, key, { canvas: pane.value, x: dx, y: dy, w: width.value, h: height.value, thru: farOf(toss.value.c, held) })
    Object.assign(flyPane.value.style, { width: `${held.w}px`, height: `${held.h}px`, borderRadius: `${own.r}px`, transform: `translate(${b.left + dx}px, ${b.top + dy}px)` })
  }
  return busy
}
function tickLights(now) {
  const dt = clamp((now - lightAt) / 1000, 0, 1)
  lightAt = now
  lightFrame = moveLights(dt) ? requestAnimationFrame(tickLights) : 0
}
function wakeLights() {
  if (lightFrame) return
  lightAt = performance.now()
  lightFrame = requestAnimationFrame(tickLights)
}
// 새로 생긴 칸은 첫 장면부터 유리가 있어야 해 그린 직후 한 번 바로 그린다
watch(cells, () => { moveLights(0); wakeLights() }, { flush: 'post' })
watch([aim, toss, animate, springy], wakeLights, { flush: 'post' })
onMounted(() => { moveLights(0) })
// 맨빛 이미지는 한 장에 수십 ms가 걸려 화면이 뜬 뒤 만든다. 처음 집어 드는 순간 멈칫하지 않는다
const bakeTimer = setTimeout(bakeSun, 200)
onBeforeUnmount(() => clearTimeout(bakeTimer))
</script>

<template>
  <section class="section" :aria-labelledby="titleId">
    <div class="section-head">
      <h2 :id="titleId" tabindex="-1">{{ title }} <span v-if="!budget" class="count">{{ assets.length }}</span></h2>
      <slot name="head" />
    </div>
    <!-- 점검 항목 수는 느낌표가 달린 이 트리맵 바로 위에 숫자와 느낌표로만 둔다(사용자 피드백 2026-12-21) -->
    <div v-if="result && !embedded" class="map-head">
      <!-- 왼쪽 위에 조정안·다음 점검일과, 저장하지 않은 변경이 있으면 변경 전·후 전환과 되돌리기 아이콘, 저장을 모은다(사용자 피드백 2026-12-21, 저장은 2026-12-23) -->
      <div class="map-bar">
        <!-- 조정안을 받으면 이 트리맵 대신 좌우 비교(ProposalCompare)가 뜬다. 끄는 단추는 거기 있다 -->
        <span class="ask">
          <button type="button" class="button small secondary" :disabled="store.proposing || store.evaluating" @click="store.propose()">
            {{ store.proposing ? '계산 중' : '조정안 보기' }}
          </button>
          <span role="status"><span v-if="store.proposalNone" class="none-pop">{{ NOTHING_TO_DO }}</span></span>
        </span>
        <NewMoneyForm />
        <!-- 다음 점검일은 조정안 단추 옆에 둔다(사용자 피드백 2026-12-21) -->
        <span v-if="nextCheck" class="next-check">{{ nextCheck }}</span>
        <template v-if="canCompare">
          <!-- 변경 전·후는 단추 하나로 오가고, 글자는 지금 보이는 쪽이다(사용자 피드백 2026-12-21) -->
          <button type="button" class="button secondary small"
            :title="savedView ? '변경 후 보기' : '변경 전 보기'" @click="toggleSaved">{{ savedView ? '변경 전' : '변경 후' }}</button>
        </template>
        <button v-if="store.canRevert" type="button" class="button secondary small icon" aria-label="저장본으로 되돌리기" title="저장본으로 되돌리기" @click="store.revert()">
            <Icon name="undo" :size="16" />
          </button>
        <!-- 저장한 적 없는 포트폴리오는 견줄 저장본이 없어도 저장은 해야 하므로 위 묶음과 따로 둔다 -->
        <button v-if="store.dirty" type="button" class="button small" :disabled="!store.canSave || store.saving" @click="store.save()">{{ store.saving ? '저장 중' : '저장' }}</button>
        <p v-if="checkCount" class="check-count" :title="statusCountText(checkCount)">
          <span aria-hidden="true">{{ checkCount }}</span><Icon name="alert" :size="16" /><span class="sr-only">{{ statusCountText(checkCount) }}</span>
        </p>
      </div>
    </div>
    <!-- 빛은 svg가 아니라 여기서 듣는다. 판 위에 뜬 경계 손잡이·입력 창으로 마우스가 가도 판을 떠난 것이 아니다 -->
    <div ref="box" class="box" @pointerdown.capture="holdLight" @pointerenter="aimLight" @pointermove="aimLight" @pointerleave="leaveLight">
      <!-- 종목 탭과 같은 하늘(사용자 요청 2026-12-23). 유리에는 비치지 않고, 유리가 비켜난 자리와 틈에서 보인다.
           빛이 움직일 때마다 성운까지 다시 칠하지 않게 칸과 다른 svg로 둔다 -->
      <svg class="sky" :width="width" :height="height" aria-hidden="true"><SkyBackdrop :lens="lens" :w="width" :h="height" /></svg>
      <!-- 유리 뒤의 전구. 유리와 제목 틀이 가리지 않는 자리와 틈으로만 보인다 -->
      <svg class="sky" :width="width" :height="height" aria-hidden="true">
        <g class="lamp">
          <image v-if="sun" :x="-SUN" :y="-SUN" :width="SUN * 2" :height="SUN * 2" :href="sun" />
        </g>
      </svg>
      <canvas ref="pane" class="pane" aria-hidden="true"></canvas>
      <svg :viewBox="`0 0 ${width} ${height}`" :width="width" :height="height" role="group" :aria-label="`${title} 트리맵`" :class="{ animate, notch: sizing || springy }">
        <!-- 묶음 칸(자산군·하위 주식/ETF·군집)과 이름 띠 -->
        <g v-for="f in frames" :key="`f-${f.key}`" class="frame" :class="{ [`group-${f.key}`]: f.level === 1, sub: f.level > 1, now: goalPhase !== 'off' && f.level === 1 && f.key === goalKey }" :style="{ transform: `translate(${f.x}px, ${f.y}px)` }">
          <rect v-if="f.bare" class="plate" x="0" y="0" :width="f.w" :height="f.h" />
          <!-- 자산군 둘레의 여백(pad + 칸 틈 1px)은 유리 사이보다 넓어 빛살이 그대로 보이므로 창틀처럼 막는다(사용자 요청 2026-12-23) -->
          <rect v-if="f.level === 1" class="sash" :x="(pad + 1) / 2" :y="(pad + 1) / 2" v-bind="dims(f, (pad + 1) / 2)" :style="size(f, (pad + 1) / 2)" :stroke-width="pad + 1" />
          <!-- 제목 줄은 불투명한 틀이라 뒤의 빛이 글자를 덮지 않는다 -->
          <rect v-if="f.text || f.showShare || stacked(f)" class="plate" x="0" y="0" :width="f.w" :height="Math.min(f.h, stacked(f) ? 54 : 20)" />
          <!-- 느낌표를 올렸을 때의 빨간 테두리라 창틀과 제목 틀 위에 그린다 -->
          <rect class="frame-box" x="2" y="2" v-bind="dims(f, 2)" :style="size(f, 2)" />
          <rect v-if="f.level === 1" class="frame-line" x="2" y="0" height="2" :width="dims(f, 2).width" :style="{ width: size(f, 2).width }" />
          <!-- 종목이 없으면 칸이 놓일 자리(머리글 20px, 여백 pad + 틈 1px)를 옅은 면으로 보인다 -->
          <rect v-if="f.level === 1 && f.head && !(f.share > 0)" class="empty-box" :x="pad + 1" y="21" :width="Math.max(f.w - 2 * pad - 2, 0)" :height="Math.max(f.h - pad - 22, 0)" />
          <text v-if="f.text" x="9" y="15" class="frame-name">{{ f.text }}</text>
          <!-- 이름이 들어가지 않는 좁거나 낮은 군집: 띠를 면으로 칠해 묶음임을 보이고 첫 글자만 쓴다. 전체 이름은 title에 있다 -->
          <template v-else-if="f.level === 3 && (f.head || f.side || f.slim)">
            <rect class="mini-head" x="1" y="2" :width="f.side ? 17 : Math.max(f.w - 2, 0)" :height="f.side ? Math.max(f.h - 4, 0) : f.slim ? 4 : 17" />
            <text v-if="f.mini" :x="f.side ? 9.5 : f.w / 2" :y="f.side ? f.h / 2 + 4.5 : 15" text-anchor="middle" class="frame-name">{{ f.mini }}</text>
          </template>
          <text v-if="f.showShare" :x="f.w - 9 - f.icons" y="15" class="frame-share" text-anchor="end">{{ f.shareText }}</text>
          <template v-if="stacked(f)">
            <text :x="thinAt(f).name[0]" :y="thinAt(f).name[1]" :text-anchor="thinAt(f).anchor" class="frame-name">{{ f.name }}</text>
            <text :x="thinAt(f).share[0]" :y="thinAt(f).share[1]" :text-anchor="thinAt(f).anchor" class="frame-share">{{ f.shareText }}</text>
          </template>
          <title>{{ f.name }} {{ f.shareText }}</title>
        </g>
        <!-- 칸 설명은 브라우저 title 대신 칸 아래 정보 창으로 띄운다(title은 느낌표 목록과 겹쳐 떴다) -->
        <!-- 터치 기기는 누르는 것이 44px 이상이라(명세서 5.5) 자산군 단추(+·느낌표·묶음)에 투명한 누르기 영역을 깐다.
             칸과 보이는 단추보다 먼저 그려, 겹치면 보이는 단추와 칸이 이기고 영역은 띠의 빈 자리만 받는다(리뷰 2026-12-22).
             칸 느낌표는 영역을 두지 않고 휴대폰에서는 칸을 누르면 뜨는 정보 창에 항목을 보인다 -->
        <g v-if="narrow || coarse" class="hits" aria-hidden="true">
          <rect v-for="f in frames.filter(groupable)" :key="`hc-${f.key}`" class="hit" :x="f.x + f.w - 49" :y="f.y - 11" width="44" height="44"
            @pointerdown.stop @click.stop="byCluster = !byCluster" />
          <rect v-for="f in frames.filter((x) => canAdd(x))" :key="`hp-${f.key}`" class="hit" :x="plusAt(f).x - 13.5" :y="plusAt(f).y - 13.5" width="44" height="44"
            @pointerdown.stop @click.stop="toggleAdd(f.key)" />
          <rect v-for="f in frames.filter((x) => x.marks.length)" :key="`hm-${f.key}`" class="hit" :x="markAt('frame', f).x - 13.5" :y="markAt('frame', f).y - 13.5" width="44" height="44"
            @click.stop="togglePin('frame', f.key)" />
        </g>
        <g v-for="c in cells" :key="c.key" :data-key="c.key" class="cell" :class="{ editing: edit === c.key || armed === c.key || highlight === c.key, tossed: toss?.c.key === c.key, tight: c.tight }" :style="{ transform: `translate(${c.x}px, ${c.y}px)`, '--in': `${padOf(c)}px`, '--r': `${radiusOf(c)}px` }"
          role="button" tabindex="0" :aria-label="embedded || c.a.cash_currency ? aria(c) : `${aria(c)}, 수량 고치기`" :aria-keyshortcuts="resizable(c) ? 'ArrowUp ArrowDown ArrowLeft ArrowRight' : undefined" :aria-expanded="embedded ? undefined : edit === c.key"
          @pointerenter="enter($event, c)" @pointerleave="leave($event, c)"
          @pointerdown="onDown($event, c)" @pointermove="onMove($event, c)" @pointerup="onUp($event, c)" @pointercancel="onCancel"
          @click="onClick(c)" @keydown.enter.prevent="openEdit(c)" @keydown.space.prevent="openEdit(c)" @keydown="onCellKey($event, c)" @blur="keyed = null" @contextmenu.prevent>
          <rect class="body" x="1" y="1" v-bind="dims(c)" :style="{ ...size(c), fill: c.look.bg }" />
          <g v-for="l in [logoOf(c)].filter(Boolean)" :key="l.url" class="logo-at" :style="{ transform: `translate(${l.x}px, ${l.y}px)` }">
            <image :href="l.url" :width="l.size" :height="l.size" @load="gotLogo.add(l.url)" @error="noLogo.add(l.url)" />
            <image v-if="gotLogo.has(l.url)" :href="flagUrl(c.a.market)" :x="l.flag.x" :y="l.flag.y" :width="l.flag.w" :height="l.flag.h" />
          </g>
          <text v-if="fits(c)" x="10" :y="nameY(c)" class="name" :class="{ big: big(c) }" :style="{ fill: c.look.fg }">{{ clip(c, (cellChecks(c).length ? 20 : 0) + padOf(c)) }}</text>
          <text v-else-if="c.a.cash_currency && c.h > 48" :x="c.w / 2" y="22" text-anchor="middle" class="name" :style="{ fill: c.look.fg }">{{ nameOf(c) }}</text>
          <template v-for="h in [heldAt(c)].filter(Boolean)" :key="h.moved">
            <!-- 바뀐 수량은 등급 색 위에서도 읽히게 어두운 알약 위에 쓴다 -->
            <rect v-if="h.moved" class="pill" :class="h.moved" :x="h.x - 7" :y="h.y - 14" :width="h.w + 14" height="19" />
            <text :x="h.moved ? h.x + h.w / 2 : h.x" :y="h.y" :text-anchor="h.moved ? 'middle' : 'start'" class="held" :class="h.moved" :style="h.moved ? null : { fill: c.look.fg }">{{ h.text }}</text>
          </template>
          <text v-if="fits(c) && bondNote(c)" x="10" :y="big(c) ? 66 : 58" class="badge" :style="{ fill: c.look.fg }">{{ bondNote(c) }}</text>
          <template v-if="resizable(c)">
            <rect v-for="g in gripsOf(c)" :key="g.side" class="grip" :class="[g.axis, { cash: c.a.cash_currency, on: sizing?.key === c.key && sizing.side === g.side }]" v-bind="gripRect(c, g.side)"
              @pointerdown="onGripDown($event, c, g)" @pointermove="gripMove" @pointerup="gripEnd" @pointercancel="gripEnd" @lostpointercapture="gripEnd" @click="onGripClick" />
            <rect v-if="c.a.cash_currency" class="grip-bar" v-bind="cashBar(c)" rx="2" />
          </template>
          <!-- 점검 느낌표. 누르기가 수량 입력 창·정보 창으로 번지지 않게 막는다. 아주 작은 칸은 칸 이름(aria)에만 개수를 둔다 -->
          <g v-if="cellMark(c)" class="mark" :transform="`translate(${c.w - 21} 4)`"
            role="button" tabindex="0" :aria-label="`${c.label} ${checkLabel(cellChecks(c).length)}`" :aria-expanded="openMark === markId('cell', c.key)"
            @pointerdown.stop @pointerup.stop @click.stop="togglePin('cell', c.key)" @pointerenter="peek = markId('cell', c.key)" @pointerleave="peek = null"
            @keydown.enter.stop.prevent="togglePin('cell', c.key)" @keydown.space.stop.prevent="togglePin('cell', c.key)">
            <circle cx="8.5" cy="8.5" r="8" /><text x="8.5" y="13" text-anchor="middle">!</text>
          </g>
        </g>
        <g v-if="slot" class="slot" :style="{ transform: `translate(${slot.x}px, ${slot.y}px)` }" role="button" tabindex="0" :aria-label="`${slot.text}, ${BUILDER_TEXT.slotTitle}`"
          @click="explore" @keydown.enter.prevent="explore" @keydown.space.prevent="explore">
          <rect ref="slotEl" class="slot-box" x="3" y="3" :rx="slot.r" v-bind="dims(slot, 3)" :style="size(slot, 3)" />
          <rect class="slot-ring" x="3" y="3" :rx="slot.r" v-bind="dims(slot, 3)" :style="size(slot, 3)" aria-hidden="true" />
          <template v-if="slot.rich">
            <text class="slot-sub" :x="slot.w / 2" :y="slot.h / 2 - 34" text-anchor="middle">{{ slot.text }}</text>
            <text class="slot-title" :x="slot.w / 2" :y="slot.h / 2 - 8" text-anchor="middle">{{ BUILDER_TEXT.slotTitle }}</text>
            <rect class="slot-cta" :x="slot.w / 2 - 72" :y="slot.h / 2 + 12" width="144" height="36" rx="18" />
            <text class="slot-cta-text" :x="slot.w / 2" :y="slot.h / 2 + 35" text-anchor="middle">{{ BUILDER_TEXT.slotCta }}</text>
          </template>
          <template v-else-if="slot.compact">
            <rect class="slot-cta" :x="slot.w / 2 - 54" :y="slot.h / 2 - 14" width="108" height="28" rx="14" />
            <text class="slot-cta-text" :x="slot.w / 2" :y="slot.h / 2 + 5" text-anchor="middle">{{ BUILDER_TEXT.slotCompactCta }}</text>
          </template>
        </g>
        <!-- 기준 비율 가상 상자(초록 테두리). 실제 칸은 움직이지 않는다. 눌리지 않게 두어 느낌표 올리기가 끊기지 않는다 -->
        <g v-if="goalBoxes.length" class="goal" :class="goalPhase" aria-hidden="true">
          <title v-if="res">{{ allocBasisText(res.allocation) }}</title>
          <g v-for="g in goalBoxes" :key="`g-${g.key}`" class="goal-box" :style="{ transform: `translate(${g.x}px, ${g.y}px)` }">
            <rect class="goal-under" x="2" y="2" v-bind="dims(g, 2)" :style="size(g, 2)" />
            <rect class="goal-line" x="2" y="2" v-bind="dims(g, 2)" :style="size(g, 2)" />
            <text v-if="g.label" x="10" :y="g.h - 10" class="goal-text">{{ g.label }}</text>
          </g>
        </g>
        <!-- '주식' 하위 칸의 군집 묶음 단추 -->
        <g v-for="f in frames.filter(groupable)" :key="`c-${f.key}`" class="chip-btn" :class="{ on: byCluster }" :transform="`translate(${f.x + f.w - 47} ${f.y + 2})`"
          role="button" tabindex="0" :aria-pressed="byCluster" aria-label="주식을 군집으로 묶기"
          @pointerdown.stop @click.stop="byCluster = !byCluster" @keydown.enter.stop.prevent="byCluster = !byCluster" @keydown.space.stop.prevent="byCluster = !byCluster">
          <title>주식을 군집으로 묶기</title>
          <rect class="chip" width="40" height="17" /><text x="20" y="13" text-anchor="middle">묶음</text>
        </g>
        <!-- 자산군 칸의 + 단추. 누르면 그 칸 아래에 추가 창(AddAssetPop). 창 밖 누르기 처리(onOutside)가 단추 누르기를 닫기로 먹지 않게 막는다 -->
        <g v-for="f in frames.filter((x) => canAdd(x))" :key="`p-${f.key}`" class="plus" :transform="`translate(${plusAt(f).x} ${plusAt(f).y})`"
          role="button" tabindex="0" :aria-label="`${f.name}에 추가`" :aria-expanded="adding === f.key"
          @pointerdown.stop @click.stop="toggleAdd(f.key)" @keydown.enter.stop.prevent="toggleAdd(f.key)" @keydown.space.stop.prevent="toggleAdd(f.key)">
          <title>{{ f.name }}에 추가</title>
          <circle cx="8.5" cy="8.5" r="8" /><path d="M8.5 4.5v8M4.5 8.5h8" />
        </g>
        <!-- 묶음 칸의 느낌표는 칸 위에 그린다(띠가 없는 작은 묶음은 종목 칸이 덮기 때문) -->
        <g v-for="f in frames.filter((x) => x.marks.length)" :key="`m-${f.key}`" class="mark" :transform="`translate(${markAt('frame', f).x} ${markAt('frame', f).y})`"
          role="button" tabindex="0" :aria-label="`${f.name} ${checkLabel(f.marks.length)}`" :aria-expanded="openMark === markId('frame', f.key)"
          @click.stop="togglePin('frame', f.key)" @pointerenter="peek = markId('frame', f.key)" @pointerleave="peek = null"
          @keydown.enter.stop.prevent="togglePin('frame', f.key)" @keydown.space.stop.prevent="togglePin('frame', f.key)">
          <circle cx="8.5" cy="8.5" r="8" /><text x="8.5" y="13" text-anchor="middle">!</text>
        </g>
      </svg>
      <!-- 처음 구성의 경계 손잡이. 보이는 선은 가늘고 누르는 자리만 넓다 -->
      <div v-for="e in edges" :key="e.key" class="edge" :class="{ col: narrow, on: dragging === e.key }" :style="e.style"
        role="slider" tabindex="0" :aria-label="EDGE_NAMES[e.key]" :aria-orientation="narrow ? 'vertical' : 'horizontal'"
        :aria-valuemin="Math.round(e.lo)" :aria-valuemax="Math.round(e.hi)" :aria-valuenow="Math.round(e.pct)" :aria-valuetext="e.text"
        @pointerdown.prevent="onEdgeDown($event, e.key)" @pointermove="onEdgeMove($event, e.key)" @pointerup="endEdge" @pointercancel="endEdge"
        @lostpointercapture="dragging = null" @keydown="onEdgeKey($event, e)" @focus="focusedEdge = e.key" @blur="focusedEdge = null">
        <span class="edge-tip" v-if="dragging === e.key || focusedEdge === e.key">{{ budget.blocked ? BUILDER_TEXT.edgeBlocked : e.text }}</span>
      </div>
      <canvas v-if="toss" ref="flyPane" class="fly-pane" aria-hidden="true"></canvas>
      <svg v-if="toss" class="fly" :class="{ out: toss.out, pop: toss.pop }" aria-hidden="true">
        <g class="fly-cell" :style="{ transform: `translate(${toss.x}px, ${toss.y}px)`, '--in': `${padOf(toss)}px`, '--r': `${radiusOf(toss)}px` }">
          <rect class="fly-body" x="1" y="1" :style="{ ...size(toss), fill: toss.c.look.bg }" />
          <text v-if="toss.out || fits(toss.c)" x="10" :y="nameY(toss)" class="name" :class="{ big: big(toss) }" :style="{ fill: toss.c.look.fg }">{{ clipTo(toss.out ? toss.c.label : nameOf(toss.c), (toss.w - 18) / (big(toss) ? BIG_SCALE : 1)) }}</text>
          <text v-else-if="toss.c.a.cash_currency && toss.h > 48" :x="toss.w / 2" y="22" text-anchor="middle" class="name" :style="{ fill: toss.c.look.fg }">{{ nameOf(toss.c) }}</text>
          <text v-for="h in [toss.out ? { x: 10, y: big(toss) ? 47 : 40, text: heldText(toss.c) } : heldAt(toss.c)].filter(Boolean)" :key="h.text" :x="h.x" :y="h.y" class="held" :style="{ fill: toss.c.look.fg }">{{ h.text }}</text>
          <!-- 로고가 사라지면 칸이 비치는 것처럼 보인다. 판 밖에서는 그 자리에 '삭제하기'가 온다 -->
          <g v-for="l in (toss.out ? [] : [logoOf(toss.c)]).filter(Boolean)" :key="l.url" class="logo-at" :style="{ transform: `translate(${l.x}px, ${l.y}px)` }">
            <image :href="l.url" :width="l.size" :height="l.size" />
            <image v-if="gotLogo.has(l.url)" :href="flagUrl(toss.c.a.market)" :x="l.flag.x" :y="l.flag.y" :width="l.flag.w" :height="l.flag.h" />
          </g>
          <g v-if="toss.out" :transform="`translate(${toss.w / 2} ${toss.h - 32})`">
            <rect class="fly-label" x="-76" y="-20" width="152" height="42" />
            <text y="-3" text-anchor="middle" class="fly-remove">{{ TOSS_TEXT.remove }}</text>
            <text y="14" text-anchor="middle" class="fly-note">{{ budget ? TOSS_TEXT.toBudget : !embedded && assetGroup(toss.c.a) === 'stock' ? TOSS_TEXT.toSlot : TOSS_TEXT.toCash }}</text>
          </g>
        </g>
      </svg>
      <p class="sr-only" role="status">{{ toss && !toss.back ? (toss.out ? TOSS_TEXT.remove : TOSS_TEXT.hint) : '' }}</p>
      <p v-if="sizeTip" class="cell-pop size-tip" :style="sizeTip.style" role="status">{{ sizeTip.text }}</p>
      <ul v-if="pop" class="check-pop map-pop" :style="pop.style" role="list">
        <li v-for="t in pop.list" :key="t">{{ t }}</li>
      </ul>
      <div v-if="addPop" ref="addRoot" class="cell-pop edit-pop add" :style="addPop.style">
        <AddAssetPop :key="addPop.group" :group="addPop.group" @done="adding = null" />
      </div>
      <div v-if="infoCell" class="cell-pop" :style="infoCell.style" role="tooltip">
        <p class="pop-name">{{ infoCell.name }} <span class="pop-ticker">{{ infoCell.ticker }}</span></p>
        <dl>
          <div v-for="[k, v] in infoCell.rows" :key="k"><dt>{{ k }}</dt><dd>{{ v }}</dd></div>
        </dl>
        <ul v-if="infoCell.notes.length" class="pop-notes">
          <li v-for="t in infoCell.notes" :key="t">{{ t }}</li>
        </ul>
      </div>
      <div v-if="editCell" ref="popRoot" class="cell-pop edit-pop" :style="editCell.style" role="dialog" :aria-label="`${editCell.name} 수량 고치기`">
        <p class="pop-name">{{ editCell.name }}</p>
        <label class="qty">
          <span>수량</span>
          <input ref="editInput" type="text" inputmode="decimal" autocomplete="off" :value="editCell.row.quantity" @input="onQty" @keydown.enter.prevent="edit = null" />
          <span>{{ editCell.unit }}</span>
        </label>
        <!-- 저장본 수량 → 지금 수량(사용자 피드백 2026-12-21). 저장본에 없는 새 행은 '새로' -->
        <p class="caption">{{ editFrom === '' ? '새로' : formatQuantity(toNumber(editFrom) ?? 0) }} → {{ toNumber(editCell.row.quantity) === null ? '?' : formatQuantity(toNumber(editCell.row.quantity)) }}{{ editCell.unit }}</p>
        <p v-if="editOver" class="form-error" role="alert">{{ OVER_CASH }}</p>
        <p v-if="store.rowErrors[editCell.key]?.quantity" class="form-error">{{ store.rowErrors[editCell.key].quantity[0] }}</p>
        <div class="pop-actions">
          <button v-if="editCell.link" type="button" class="button secondary small" @click="goStock(editCell.link)">종목 화면</button>
          <!-- 0을 넣으면 칸이 사라지고 0주 행은 저장이 막혀, 빼려면 이 단추로 행을 지운다(리뷰 2026-12-22) -->
          <button type="button" class="button secondary small icon" aria-label="보유에서 빼기" title="보유에서 빼기" @click="removeEdit">
            <Icon name="trash" :size="16" />
          </button>
          <button type="button" class="button secondary small" @click="edit = null">닫기</button>
        </div>
      </div>
    </div>
    <ul class="legend caption" aria-label="위험 등급 색">
      <li class="legend-title" aria-hidden="true">위험 등급</li>
      <li v-for="(n, i) in GRADE_NAMES" :key="n"><span class="swatch" :style="{ background: `var(--tile-${i + 1})` }"></span>{{ n }}</li>
      <li><span class="swatch" style="background: var(--tile-cash)"></span>현금</li>
    </ul>
    <!-- 넓이·색 설명 문구는 두지 않는다(사용자 피드백 2026-12-21). 꾹 누르기는 보이는 단서가 없어 터치 기기에만 알린다(사용자 승인 2026-12-23) -->
    <p v-if="touchHint" class="caption">{{ touchHint }}</p>
    <p v-if="!embedded && empty > 0" class="caption" role="status">{{ emptyNote(empty) }}</p>
    <p v-if="hidden" class="caption">{{ TREEMAP_HIDDEN(hidden) }}</p>
    <ChangeTable v-if="!embedded" />
  </section>
</template>

<style scoped>
.count { color: var(--text-muted); font-weight: 400; }
.plus { cursor: pointer; }
.plus circle { fill: transparent; }
.plus path { stroke: var(--text); stroke-width: 1.75; stroke-linecap: round; }
.plus:hover circle, .plus[aria-expanded='true'] circle { fill: var(--ink); }
.plus:hover path, .plus[aria-expanded='true'] path { stroke: var(--on-ink); }
.plus:focus-visible { outline: none; }
.plus:focus-visible circle { stroke: var(--ink); stroke-width: 2; }
.cell-pop.add { min-width: 16rem; max-width: min(18rem, 92vw); }
.legend-title { font-weight: 600; color: var(--text); }
.map-bar { display: flex; flex-wrap: wrap; align-items: center; gap: var(--space-2); }
.map-bar:empty { display: none; }
.map-bar .check-count { margin-left: auto; }
.pop-notes { margin: var(--space-1) 0 0; padding-left: 1rem; font-size: var(--fs-sm); color: var(--danger); }
.ask { position: relative; display: inline-flex; }
.none-pop { position: absolute; z-index: 12; top: calc(100% + 0.35rem); left: 0; width: max-content; max-width: 90vw; padding: 0.65rem 0.85rem; pointer-events: none;
  background: var(--background); border: 1px solid var(--border-control); border-radius: var(--radius-md); box-shadow: var(--shadow-pop); font-size: var(--fs-sm); font-weight: 600; transform-origin: top; animation: var(--a-pop); }
.next-check { font-size: var(--fs-sm); color: var(--text-muted); }
.chip-btn { cursor: pointer; }
.hit { fill: transparent; stroke: none; }
.chip-btn .chip { fill: var(--track); }
.chip-btn text { font-size: var(--fs-sm); fill: var(--text-muted); }
.chip-btn:hover text { fill: var(--text); }
.chip-btn.on .chip { fill: var(--ink); }
.chip-btn.on text, .chip-btn.on:hover text { fill: var(--on-ink); }
.chip-btn:focus-visible { outline: none; }
.chip-btn:focus-visible .chip { stroke: var(--accent); stroke-width: 2; }
.box { position: relative; width: 100%; min-width: 0; }
.map-head { display: flex; flex-direction: column; gap: var(--space-1); margin-bottom: var(--space-2); }
.map-head:empty { display: none; }
.check-count { display: inline-flex; align-items: center; gap: 0.25rem; margin: 0; font-weight: 700; color: var(--danger); font-variant-numeric: tabular-nums; }
.map-pop { position: absolute; margin-top: 0.25rem; pointer-events: none; }
.mark { cursor: pointer; }
.mark circle { fill: var(--danger); stroke: var(--surface); stroke-width: 1.5; }
.mark text { fill: var(--surface); font-size: var(--fs-sm); font-weight: 700; }
.mark:focus-visible { outline: none; }
.mark:focus-visible circle { stroke: var(--ink); stroke-width: 2.5; }
/* 기준 비율 가상 상자: 흰 선 아래에 진한 선을 깔아 밝은 화면에서도 보이게 한다.
   from은 지금 칸 자리에 전환 없이 놓이고, to·back에서 크기·자리가 450ms(GOAL_MS)로 바뀐다. 이름표는 기준 크기일 때만 */
.goal { pointer-events: none; }
.goal-box rect { fill: none; }
.goal.to .goal-box, .goal.back .goal-box { transition: transform 450ms cubic-bezier(0.2, 0.8, 0.2, 1); }
.goal.to .goal-box rect, .goal.back .goal-box rect { transition: width 450ms cubic-bezier(0.2, 0.8, 0.2, 1), height 450ms cubic-bezier(0.2, 0.8, 0.2, 1); }
.goal-under { stroke: rgb(10 13 20 / 0.45); stroke-width: 5; }
.goal-line { stroke: var(--goal); stroke-width: 3; }
/* 가상 상자가 떠 있는 동안 그 자산군의 지금 칸 테두리를 빨강으로 둔다(사용자 피드백 2026-12-21) */
.frame.now .frame-box { stroke: var(--danger); stroke-width: 2; }
.goal-text { font-size: var(--fs-sm); font-weight: 700; fill: white; paint-order: stroke; stroke: rgb(10 13 20 / 0.7); stroke-width: 3; opacity: 0; transition: opacity 150ms; }
.goal.to .goal-text { opacity: 1; transition-delay: 300ms; }
@media (prefers-reduced-motion: reduce) { .goal.to .goal-box, .goal.back .goal-box, .goal.to .goal-box rect, .goal.back .goal-box rect, .goal .goal-text { transition: none; } }
.badge { font-size: var(--fs-sm); }
.slot { cursor: pointer; }
.slot-box { fill: var(--background); stroke: var(--border-control); stroke-width: 1.5; stroke-dasharray: 6 5; transition: fill 150ms; }
/* 클릭 전 우주는 가려 두고, 테두리만 은은하게 숨 쉬어 누를 수 있는 칸임을 알린다 */
.slot-ring { fill: none; stroke: var(--accent); stroke-width: 1.75; stroke-dasharray: 6 5; pointer-events: none; animation: slot-pulse 2.6s ease-in-out infinite; }
@keyframes slot-pulse { 0%, 100% { opacity: 0.25; } 50% { opacity: 0.9; } }
.slot-sub { font-size: var(--fs-sm); font-weight: 600; fill: var(--text-muted); }
.slot-title { font-size: var(--fs-h2); font-weight: 700; fill: var(--text); }
.slot-cta { fill: var(--accent); transition: fill 150ms; }
.slot-cta-text { font-size: var(--fs-sm); font-weight: 700; fill: var(--on-accent); }
.slot:hover .slot-box { fill: var(--accent-soft); }
.slot:hover .slot-ring { animation: none; opacity: 1; }
.slot:hover .slot-sub { fill: var(--accent-strong); }
.slot:hover .slot-cta { fill: var(--accent-strong); }
.slot:focus-visible { outline: none; }
.slot:focus-visible .slot-box { stroke: var(--accent); stroke-width: 3; }
@media (prefers-reduced-motion: reduce) { .slot-ring { animation: none; opacity: 0.65; } }
.edge { position: absolute; z-index: 5; top: 0; bottom: 0; width: 12px; margin-left: -6px; cursor: col-resize; touch-action: none; }
.edge.col { top: auto; bottom: auto; left: 0; right: 0; width: auto; height: 24px; margin: -12px 0 0; cursor: row-resize; }
.edge::before { content: ''; position: absolute; left: 5px; top: 0; bottom: 0; width: 2px; background: var(--border); }
.edge::after { content: ''; position: absolute; left: 3px; top: calc(50% - 16px); width: 6px; height: 32px; border-radius: var(--radius-pill); background: var(--text); }
.edge.col::before { left: 0; right: 0; top: 11px; bottom: auto; width: auto; height: 2px; }
.edge.col::after { left: calc(50% - 16px); top: 9px; width: 32px; height: 6px; }
.edge:hover::before, .edge.on::before, .edge:focus-visible::before, .edge:hover::after, .edge.on::after, .edge:focus-visible::after { background: var(--accent); }
.edge-tip { position: absolute; top: 28px; left: 50%; z-index: 11; width: max-content; max-width: 16rem; padding: 0.375rem 0.625rem; transform: translateX(-50%); pointer-events: none;
  background: var(--background); border: 1px solid var(--border-control); border-radius: var(--radius-sm); box-shadow: var(--shadow-pop); font-size: var(--fs-sm); font-variant-numeric: tabular-nums; }
/* 아이콘(Icon.vue)도 svg라 트리맵 판에만 건다 */
.box > .sky { position: absolute; inset: 0; z-index: 0; will-change: transform; pointer-events: none; }
.box > svg { position: relative; display: block; width: 100%; height: auto; user-select: none; }
/* 자산군은 윗선 색으로 가르고(사용자 요청 2026-12-23), 하위 칸에는 색을 넣지 않는다 */
.frame-box { fill: transparent; }
.plate { fill: var(--surface); }
.sash { fill: none; stroke: var(--surface); }
.frame-line { fill: none; }
.group-stock .frame-line { fill: var(--group-stock); }
.group-bond .frame-line { fill: var(--group-bond); }
.group-cash .frame-line { fill: var(--group-cash); }
.empty-box { fill: var(--glass); }
.mini-head { fill: var(--track); rx: var(--radius-xs); }
.frame-name { font-size: var(--fs-sm); font-weight: 600; fill: var(--text); }
.frame-share { font-size: var(--fs-sm); font-weight: 600; fill: var(--text); }
.frame.sub .frame-name, .frame.sub .frame-share { font-weight: 400; fill: var(--text-muted); }
.cell { cursor: pointer; -webkit-touch-callout: none; }
.cell.editing .body { stroke: var(--ink) !important; stroke-width: 2; }
/* 칸 아래 정보 창·수량 입력 창(떠 있는 요소라 그림자, 명세서 5.5) */
.cell-pop { position: absolute; z-index: 10; width: max-content; min-width: 12rem; max-width: min(16rem, 90vw); margin-top: 0.35rem; padding: 0.65rem 0.85rem;
  background: var(--background); border: 1px solid var(--border-control); border-radius: var(--radius-md); box-shadow: var(--shadow-pop); font-size: var(--fs-sm); line-height: 1.45; }
.cell-pop { transform-origin: top; animation: var(--a-pop); }
.cell-pop[style*='bottom'] { transform-origin: bottom; margin-bottom: 0.35rem; }
.cell-pop:not(.edit-pop) { pointer-events: none; }
.pop-name { margin: 0 0 0.25rem; font-weight: 700; }
.pop-ticker { margin-left: 0.25rem; font-weight: 400; color: var(--text-muted); }
.cell-pop dl { margin: 0; }
.cell-pop dl > div { display: flex; justify-content: space-between; gap: var(--space-3); }
.cell-pop dt { color: var(--text-muted); }
.cell-pop dd { margin: 0; font-variant-numeric: tabular-nums; }
.qty { display: flex; align-items: center; gap: var(--space-2); }
.qty input { width: 8rem; min-height: 2rem; padding: 0.25rem 0.5rem; border: 1px solid var(--border-control); border-radius: var(--radius-sm); background: var(--surface); color: var(--text); font: inherit; font-variant-numeric: tabular-nums; }
.qty input:focus-visible { border-color: var(--accent); box-shadow: var(--shadow-focus); outline: none; }
.pop-actions { display: flex; justify-content: flex-end; gap: var(--space-2); margin-top: var(--space-2); }
/* 배치가 바뀌면(기준 바꾸기·자산군 느낌표로 기준 크기 보기) 칸이 새 자리·크기로 미끄러진다(사용자 요청, 명세서 5.5의 예외) */
svg.animate .cell, svg.animate .frame, svg.animate .slot { transition: transform 450ms cubic-bezier(0.2, 0.8, 0.2, 1); }
svg.animate .cell rect, svg.animate .frame rect, svg.animate .slot-box, svg.animate .slot-ring { transition: width 450ms cubic-bezier(0.2, 0.8, 0.2, 1), height 450ms cubic-bezier(0.2, 0.8, 0.2, 1); }
@media (prefers-reduced-motion: reduce) { svg.animate .cell, svg.animate .frame, svg.animate .slot, svg.animate .cell rect, svg.animate .frame rect, svg.animate .slot-box, svg.animate .slot-ring { transition: none; } }
/* 칸을 끄는 동안: 한 주가 바뀌면 새 크기를 아주 조금만 지나쳤다가 한 번에 붙는다. 되풀이해 출렁이지 않는다(사용자 요청 2026-12-23, 명세서 5.5의 예외).
   종목 칸만 튕긴다 */
svg.notch .cell, svg.notch .slot { transition: transform 240ms cubic-bezier(0.25, 1.35, 0.45, 1); }
svg.notch .cell rect, svg.notch .slot-box, svg.notch .slot-ring { transition: width 240ms cubic-bezier(0.25, 1.35, 0.45, 1), height 240ms cubic-bezier(0.25, 1.35, 0.45, 1); }
/* 자산군 칸의 머리글은 글자라 바로 새 자리로 간다. 칸이 뒤늦게 따라오면 옆 머리글이나 종목 칸 글자와 잠깐 겹친다(사용자 피드백 2026-12-23).
   그래서 끄는 동안 자산군 칸은 바로 옮기고, 머리글이 세 줄로 높아지는 좁은 자산군(tight)의 종목 칸도 미끄러지지 않는다 */
svg.notch .cell.tight, svg.animate .cell.tight { transition: none; }
/* 버리는 칸: 손에 붙어 다니고, 경계를 넘을 때와 돌아올 때 같은 곡선으로 튄다 */
.box > .fly { position: fixed; inset: 0; z-index: 30; width: 100vw; height: 100vh; pointer-events: none; }
.fly-cell { transition: transform 60ms cubic-bezier(0.2, 0.8, 0.2, 1); }
.fly.pop .fly-cell { transition: transform 240ms cubic-bezier(0.25, 1.35, 0.45, 1); }
.fly-body { transition: width 240ms cubic-bezier(0.25, 1.35, 0.45, 1), height 240ms cubic-bezier(0.25, 1.35, 0.45, 1); }
.fly-body { stroke: none; }
.fly.out .fly-body { stroke: var(--danger); stroke-width: 3; }
.fly-label { fill: var(--surface); stroke: var(--danger); stroke-width: 1; }
.fly-remove { font-size: var(--fs-sm); font-weight: 700; fill: var(--danger); }
.fly-note { font-size: var(--fs-sm); fill: var(--text-muted); }
@media (prefers-reduced-motion: reduce) {
  svg.notch .cell, svg.notch .slot, svg.notch .cell rect, svg.notch .slot rect { transition: none; }
  .fly .fly-cell, .fly.pop .fly-cell, .fly .fly-body { transition: none; }
}
.grip { fill: transparent; }
.grip.w { cursor: ew-resize; }
.grip.h { cursor: ns-resize; }
.grip:hover, .grip.on { fill: var(--ink); fill-opacity: 0.55; }
.grip.cash:hover, .grip.cash.on { fill-opacity: 0.12; }
.grip-bar { fill: var(--text-muted); pointer-events: none; transition: fill 150ms; }
.grip.cash:hover + .grip-bar, .grip.cash.on + .grip-bar { fill: var(--accent); }
.cell.tossed { opacity: 0; }
.held { font-size: var(--fs-sm); }
.held.up, .held.down { font-weight: 700; }
.held.up { fill: var(--rise); }
.held.down { fill: var(--fall); }
.pill { fill: var(--surface); stroke-width: 1; pointer-events: none; }
.pill.up { stroke: var(--rise); }
.pill.down { stroke: var(--fall); }
.size-tip { min-width: 0; font-weight: 700; font-variant-numeric: tabular-nums; }
.logo-at { pointer-events: none; }
svg.animate .logo-at { transition: transform 450ms cubic-bezier(0.2, 0.8, 0.2, 1); }
@media (prefers-reduced-motion: reduce) { svg.animate .logo-at { transition: none; } }
.lamp { pointer-events: none; }
/* 고른 칸·초점 테두리가 유리의 둥글기와 맞아야 한다 */
.body, .fly-body { rx: var(--r); }
.box > .pane { position: absolute; inset: 0; width: 100%; height: 100%; pointer-events: none; }
/* 든 유리 뒤의 화면(다른 칸의 글자·로고, 맨빛, 판 밖 글)이 불투명 유리 너머로 뿌옇게 비친다(사용자 요청 2026-12-23) */
.fly-pane { position: fixed; left: 0; top: 0; z-index: 30; pointer-events: none; -webkit-backdrop-filter: blur(9px) saturate(1.25); backdrop-filter: blur(9px) saturate(1.25); }
:is(.cell, .fly-cell) > :is(.name, .held, .badge, .pill) { transform: translate(var(--in), var(--in)); }

/* SVG 요소는 마우스로 눌러도(:focus-visible이 아니어도) 브라우저가 각진 초점 테두리를 그린다. 키보드 초점은 아래 둥근 테두리로 보인다 */
:is(.cell, .slot, .mark, .plus, .chip-btn):focus { outline: none; }
.cell:focus-visible .body { stroke: var(--ink) !important; stroke-width: 3; }
.name { font-size: var(--fs-sm); font-weight: 600; }
.name.big { font-size: var(--fs-md); font-weight: 700; }
text { pointer-events: none; font-variant-numeric: tabular-nums; }
.legend { display: flex; flex-wrap: wrap; gap: var(--space-1) var(--space-3); margin: 0; padding: 0; list-style: none; }
</style>
