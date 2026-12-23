import { factText } from './rationale.js'
import { BRANCHES, shortName, trendMonths } from './stocks.js'

// 화면 문장 틀은 이 파일 한 곳에 모은다(명세서 5.5). 판정어를 쓰지 않는다: copy.test.js가 검사한다

// 명세서 5.5와 CLAUDE.md '지켜야 할 규칙'의 판정어·권유어. 화면 문장 테스트가 모두 이 목록으로 검사한다
export const BANNED_WORDS = ['좋', '나쁘', '안전', '싸', '비싸', '사라', '팔아', '매수', '매도', '저평가', '고평가', '사세요', '파세요']

export const GRADE_NAMES = ['매우 낮음', '낮음', '보통', '높음', '매우 높음']

// 명세서 3.2: 20점 단위 5등급, 경계값은 위 등급(20.0은 낮음). 100은 범위 밖으로 넘지 않게 5에 묶는다
export function gradeOf(score) {
  if (score === null || score === undefined || Number.isNaN(score)) return null
  return Math.min(5, Math.floor(clean(score) / 20) + 1)
}

// 네 갈래 평균은 39.9999999처럼 경계 바로 아래로 떨어진다. 배치 grade_of(risk_score.py)처럼 소수 여섯째 자리에서 반올림한다
const clean = (score) => Math.round(score * 1e6) / 1e6

// 화면의 점수 숫자. 반올림하면 39.6이 '40 낮음'처럼 등급과 어긋나므로 등급과 같은 기준으로 내린다
export function displayScore(score) {
  return Math.floor(clean(score))
}

export function gradeName(score) {
  const g = gradeOf(score)
  return g === null ? null : GRADE_NAMES[g - 1]
}

export function formatKrw(n) {
  return `${Math.round(n).toLocaleString('ko-KR')}원`
}

// 편집 서랍에서 미국 종목 평가액 옆에 함께 쓴다(원화 환산만 보면 산 금액과 맞춰 보기 어렵다)
export function formatUsd(n) {
  return `$${n.toLocaleString('en-US', { maximumFractionDigits: 2 })}`
}

// 편집 서랍 행 경고(evaluate assets[].risky). 조정안과 같은 기준이고, 새 이유 코드가 와도 코드 이름을 내보이지 않는다
export function riskyRowText(reasons) {
  const known = reasons.map((x) => RISKY_REASONS[x]).filter(Boolean)
  return `${known.length ? `${known.join(', ')} ` : ''}투자성향 기준을 넘는 위험 종목으로 봅니다. 조정안에서 빼고 계산해 볼 수 있습니다.`
}

// 저장 전 바뀐 칸의 '저장값 → 지금값'(명세서 5.3 1번). 빈칸은 '없음'
export function savedValueText(before, now) {
  const v = (x) => {
    if (x === '' || x == null) return '없음'
    // 입력 원문이 숫자면 천 단위 쉼표를 붙인다(현금 금액·단가는 자릿수가 길다). 못 읽는 값은 원문 그대로
    const n = Number(String(x).replaceAll(',', ''))
    return Number.isFinite(n) && String(x).trim() !== '' ? n.toLocaleString('ko-KR', { maximumFractionDigits: 6 }) : x
  }
  return `${v(before)} → ${v(now)}`
}
export const ROW_ADDED = '새로 추가'
export const ROW_REMOVED = '저장하면 빠짐'
// 저장하지 않고 나갈 때(명세서 5.3). 저장이 실패하면 화면에 남는다
export const LEAVE_TITLE = '저장하지 않은 변경이 있습니다'
export const LEAVE_BODY = '보유 종목 편집에서 바꾼 내용을 저장할까요?'
export const LEAVE_PROPOSAL_BODY = '조정안에서 바꾼 수량으로 저장할까요? 다음 점검일도 오늘부터 다시 셉니다.'
export const LEAVE_BUILDER_BODY = '처음 구성에서 만든 내용을 저장할까요? 담지 않은 주식 예산은 현금으로 저장됩니다.'
export const LEAVE_ADD_BODY = '추가 투자로 담은 내용을 저장할까요? 담지 않은 주식 예산은 현금으로 저장됩니다.'
export const LEAVE_SLOT_BODY = '고친 비중과 빈 칸에 담은 종목을 저장할까요? 담지 않은 금액은 현금으로 저장됩니다.'
export const LEAVE_ACTIONS = { cancel: '취소', discard: '저장 안 함', save: '저장' }
export const SAVE_BLOCKED = '저장할 수 없는 칸이 있습니다. 보유 종목 편집을 확인해 주세요.'
// 화면의 표가 지금 고른 포트폴리오의 것이 아닐 때(표 받기 실패 뒤). 저장하면 다른 포트폴리오를 덮어쓰므로 막는다
export const SAVE_STALE = '보유 자산을 불러오지 못해 저장하지 않았습니다. 새로고침한 뒤 다시 시도해 주세요.'
export const UNDO_LABEL = '되돌리기'
export const RESTORE_LABEL = '되살리기'
// 현금을 직접 늘리라고 권하지 않는다: 직접 고친 현금은 지키는 규칙이라 되돌릴 때 빠지지 않아 총액이 는다
export const RESTORE_SHORT = '원화 현금이 모자라 되돌리지 않았습니다. 끌어서 늘린 다른 종목을 먼저 되돌리거나, 서랍을 닫고 트리맵의 되돌리기로 전체를 되돌려 주세요.'

// 비율(0.152)을 받아 소수 첫째 자리 퍼센트로 쓴다
export function formatPct(ratio) {
  // 반올림한 값으로 부호를 정한다. 그러지 않으면 아주 작은 음수가 '-0.0%'로 보인다.
  // -0만 0으로 바꾼다(|| 0은 NaN도 0으로 만들어 값이 빠진 것을 0%처럼 가린다)
  const r = Math.round(ratio * 1000) / 10
  return `${(Object.is(r, -0) ? 0 : r).toFixed(1)}%`
}

// 가입 비밀번호 규칙. backend AUTH_PASSWORD_VALIDATORS(Django 기본 검증기 넷)와 같은 내용이다
export const PASSWORD_RULE = '8자 이상. 숫자로만 된 비밀번호, 흔한 비밀번호, 이메일과 비슷한 비밀번호는 쓸 수 없습니다.'

// 보유 편집 서랍의 평균단가·손절선 라벨. 값은 그 종목의 거래 통화로 받는다(국내 원, 미국 달러).
// 예전 행에는 currency가 없을 수 있어 market으로 가른다
export function priceFieldLabel(name, row) {
  const usd = row.currency ? row.currency === 'USD' : row.market === 'us'
  return `${name}(${usd ? '달러' : '원'}, 선택)`
}

// 추천 카드 목록(명세서 5.3 8번). 근거 문장은 '사실 → 이론의 해석' 순서로만 나오고, 목록 아래에 이 한 줄을 둔다(지환 12/05)
export const RATIONALE_NOTE = '이론의 해석이며 앞으로의 수익을 뜻하지 않습니다.'
// 큐레이션 응답 over_target일 때 목록 위에 띄운다. 조정안은 현금으로 옮기라고 하고 카드는 예상 변동성을 낮추는 종목만 내서,

export const DISCLAIMER = '투자 권유가 아닌 참고용 정보이며, 과거 데이터 기준 예측은 실제와 다를 수 있습니다.'
export const FALLBACK_NOTE = '데이터가 부족해 시장 평균으로 계산'

// 명세서 3.6의 투자성향. 목표 변동성은 시장 지수 예측 변동성 × 배수(backend risk/profiles.py)라 여기에 숫자를 두지 않는다
export const PROFILES = [
  { value: 'stable', name: '안정형', desc: '시장 지수보다 덜 오르내리도록 맞추려는 성향입니다. 채권과 현금을 주식보다 많이 둡니다.' },
  { value: 'neutral', name: '중립형', desc: '시장 지수와 비슷하게 오르내리는 것을 받아들이는 성향입니다. 주식과 채권·현금을 고르게 둡니다.' },
  { value: 'aggressive', name: '공격형', desc: '시장 지수보다 크게 오르내리는 것도 받아들이는 성향입니다. 주식을 가장 많이 둡니다.' },
]
export const PROFILE_NOTE = '기준은 고정된 숫자가 아니라 시장 지수의 예상 변동성에 맞춰 달라집니다. 가입한 뒤 내 정보에서 바꿀 수 있습니다.'

// 명세서 3.9: 가치 갈래는 국내만이라 미국 종목 추천 점수의 근거 옆에 붙인다
export const US_BRANCHES_NOTE = '미국 종목은 가치 갈래 없이 추세·모멘텀·실적 세 갈래로 계산합니다.'

// 설계 2026-12-10 주 화면: 카드 묶음은 조정안 채우기 칸 안에만 있다. 2단계가 비중만 옮겨 남은 묶음 쏠림은 카드를 묶음 밖 후보로 바꿔 푼다
export const PROPOSAL_TO_CURATION_NOTE = '묶음 쏠림이 남으면 채우기 칸의 카드를 그 묶음 밖 후보로 바꿔 볼 수 있습니다.'

// 명세서 3.5의 대체 묶음 asset-<asset_class>는 이름이 없어 화면이 붙인다
export const GROUP_NAMES = { equity: '주식 ETF', index: '시장 지수 ETF', bond: '채권', commodity: '원자재', cash: '현금', other: '기타' }
// 명세서 5.3의 7번: 조정안이 모자란 주식 몫을 채우는 방식(응답 fill_mode). 화면은 이 둘만 고른다
export const FILL_MODE_TEXT = { core: '지수 ETF로 채우기', hybrid: '지수 ETF + 종목 카드' }

export function groupName(cluster) {
  if (cluster.name) return cluster.name
  return GROUP_NAMES[cluster.cluster_id.replace(/^asset-/, '')] ?? GROUP_NAMES.other
}

// 군집에 없는 종목은 시장별 업종 묶음(kr-sector-…, us-sector-…)이라 이름이 같을 수 있다.
// 같은 응답 안에 이름이 겹치는 묶음이 있으면 시장을 붙여 경고·진단·조정안이 같은 이름을 쓰게 한다
export const MARKET_NAMES = { kr: '국내', us: '미국' }

const sectorOf = (cluster) => groupName(cluster).split(' · ')[0]
// 군집별 배분의 한 줄. 이름은 업종만 짧게 쓰고, 업종이 겹치는 줄은 담은 종목의 시장을 앞에 붙여 가른다
export function clusterRowText(cluster, clusters, assets) {
  const name = sectorOf(cluster)
  const mine = assets.filter((a) => a.cluster_id === cluster.cluster_id && !a.cash_currency)
  const clash = clusters.some((x) => x.cluster_id !== cluster.cluster_id && sectorOf(x) === name)
  const markets = clash ? Object.keys(MARKET_NAMES).filter((m) => mine.some((a) => a.market === m)).map((m) => MARKET_NAMES[m]).join('·') : ''
  return { name, note: [markets, mine.map(assetLabel).join(', ')].filter(Boolean).join(' · ') }
}

export function groupLabel(cluster, clusters) {
  const name = groupName(cluster)
  const market = MARKET_NAMES[cluster.cluster_id.split('-')[0]]
  // 하위 군집 이름은 '업종 · 대표 종목들'이라 업종만 견준다. 업종 묶음(이름이 업종뿐)이 그 군집과 같은 것으로 읽힌다
  const clash = clusters.some((x) => x.cluster_id !== cluster.cluster_id && sectorOf(x) === name)
  return clash && market ? `${name} (${market})` : name
}

export function assetLabel(asset) {
  if (asset.cash_currency) return asset.cash_currency === 'KRW' ? '원화 현금' : '달러 현금'
  // 미국 종목은 증권 종류 꼬리말을 뗀 짧은 이름(명세서 5.5)
  return shortName(asset.name, asset.market) || asset.symbol
}

export const GROUP_NAME = { stock: '주식', bond: '채권', cash: '현금' }

const sameAsset = (w) => (a) => (w.cash_currency ? a.cash_currency === w.cash_currency : a.market === w.market && a.symbol === w.symbol)

// evaluate의 warnings를 문장으로(명세서 5.3). 이름 뒤 조사가 받침에 따라 달라지지 않게 '자산의', '묶음의'로 받는다
export function warningText(w, result, profileName) {
  const p = result.profile
  if (w.type === 'sigma_over_target') {
    return `예상 변동성 ${formatPct(result.sigma_p)}가 ${profileName} 기준 ${formatPct(p.target_sigma)}를 넘습니다`
  }
  if (w.type === 'allocation_off') {
    return `${GROUP_NAME[w.group]} 비율 ${formatPct(w.current)}가 이번 기준 ${formatPct(w.applied)}에서 5%p 넘게 벗어났습니다`
  }
  if (w.type === 'asset_over_limit') {
    const a = result.assets.find(sameAsset(w))
    return `'${assetLabel(a)}' 자산의 위험 기여 ${formatPct(a.risk_share)}가 한도 ${formatPct(p.asset_limit)}를 넘습니다`
  }
  const c = result.clusters.find((x) => x.cluster_id === w.cluster_id)
  return `'${groupLabel(c, result.clusters)}' 묶음의 위험 기여 ${formatPct(c.risk_share)}가 한도 ${formatPct(p.cluster_limit)}를 넘습니다`
}

// 명세서 3.7: 안전 분류인데 예측 변동성이 10%를 넘으면 붙인다(판정어 '안전'을 쓰지 않는다)
export const SAFE_HIGH_VOL_NOTE = '변동성이 낮은 편으로 분류된 자산인데 예측 변동성이 10%를 넘습니다'

// 조정안 수량(명세서 4.3): 소수 주식은 6자리, 달러 현금은 센트까지 온다
export function formatQuantity(q) {
  return q.toLocaleString('ko-KR', { maximumFractionDigits: 6 })
}

// 조정안 문장(명세서 5.3의 7번). '줄이세요'처럼 권유로 읽히지 않게 "~한 수량입니다"로 쓴다
const STEP_TEXT = {
  allocation: '자산군 비율을 이번 기준에 맞춘 수량입니다',
  concentration: '한 묶음에 쏠린 비중을 같은 자산군의 다른 자산으로 옮긴 수량입니다',
}

export function proposalStepText(step) {
  return STEP_TEXT[step]
}

export function proposalNote(proposal) {
  // 표를 고친 직후처럼 경고가 없는 표로 요청하면 바꿀 것이 없는 응답이 온다
  if (!proposal.unresolved) return proposal.steps.length ? null : '지금 표는 기준을 넘지 않아 바꿀 수량이 없습니다'
  if (!proposal.steps.length) {
    // 바꾼 수량이 없는 까닭은 여럿이라(원화 부족, 늘릴 자산 없음, 2단계 건너뜀, 변동성은 줄이지 않음) 응답이 밝힌 사유만 쓴다
    const reasons = new Set((proposal.unplaced || []).map((u) => u.reason))
    // 둘이 함께 오면 쓸 원화가 일부 있었는데 늘릴 자산이 없어 그대로 남은 것이라 no_growable이 직접 원인이다
    if (reasons.has('no_growable')) return '늘릴 수 있는 보유 자산이 없어 바꿀 수량이 없습니다'
    if (reasons.has('no_krw_cash')) return '모자란 자산군을 채울 원화 현금이 없어 바꿀 수량이 없습니다'
    return '지금 수량으로는 아래 항목을 풀 수 없습니다'
  }
  // 원인(거래 단위, 받을 묶음 부족)은 경우마다 달라 짐작해 쓰지 않는다
  return '이 수량으로 바꿔도 아래 항목은 기준을 넘습니다'
}

// proposal의 remaining은 evaluate warnings와 모양이 같지만 자산별 위험 기여가 없어 warningText를 쓸 수 없다.
// 묶음 이름은 같은 ID를 쓰는 evaluate clusters에서 찾는다(분할표 약속 2)
export function remainingText(w, proposal, result, profileName) {
  const p = result.profile
  if (w.type === 'sigma_over_target') {
    return `조정 뒤 예상 변동성 ${formatPct(proposal.after.sigma_p)}가 ${profileName} 기준 ${formatPct(p.target_sigma)}를 넘습니다`
  }
  if (w.type === 'allocation_off') {
    return `조정 뒤 ${GROUP_NAME[w.group]} 비율 ${formatPct(w.current)}가 이번 기준 ${formatPct(w.applied)}에서 5%p 넘게 벗어납니다`
  }
  if (w.type === 'asset_over_limit') {
    return `'${assetLabel(proposal.assets.find(sameAsset(w)))}' 한 자산의 위험 기여가 기준 ${formatPct(p.asset_limit)}를 넘습니다`
  }
  const c = result.clusters.find((x) => x.cluster_id === w.cluster_id) ?? { cluster_id: w.cluster_id }
  return `'${groupLabel(c, result.clusters)}' 묶음의 위험 기여가 기준 ${formatPct(p.cluster_limit)}를 넘습니다`
}

export function monthlyLossText(krw) {
  return `95% 확률로 한 달 손실 ${formatKrw(krw)} 이내`
}

// 직전 저장과의 차이(명세서 5.3). 표시 자릿수로 0이 되면 생략한다
export function formatDiff(delta, kind) {
  const abs = Math.abs(delta)
  const text = kind === 'krw' ? (Math.round(abs) === 0 ? '' : formatKrw(abs))
    : kind === 'pct' ? ((abs * 100).toFixed(1) === '0.0' ? '' : `${(abs * 100).toFixed(1)}%p`)
      : (abs.toFixed(2) === '0.00' ? '' : abs.toFixed(2))
  if (text === '') return { sign: '', text: '' }
  // 등락은 색이 아니라 부호로 가른다(등급 색과 겹치지 않게). 빼기는 하이픈이 아니라 U+2212
  return { sign: delta > 0 ? '+' : '−', text }
}

// 주인공 숫자·요약·문장의 큰 금액. 표는 자릿수를 맞추려고 formatKrw(쉼표 원 단위)를 그대로 쓴다
export function formatKrwKo(n) {
  const minus = n < 0 ? '−' : ''
  const abs = Math.abs(n)
  if (abs < 1e8) return `${minus}${formatKrw(abs)}`
  const man = Math.round(abs / 1e4)
  const parts = [[Math.floor(man / 1e8), '조'], [Math.floor(man / 1e4) % 1e4, '억'], [man % 1e4, '만']]
    .filter(([v]) => v > 0).map(([v, u]) => `${v.toLocaleString('ko-KR')}${u}`)
  return `${minus}${parts.join(' ')} 원`
}

// 단위는 숫자보다 작게 흐리게 쓴다(명세서 5.5). 긴 단위(%p)를 먼저 본다
const UNITS = ['%p', '%', '원', '주', '배', '점', '개']
export function splitUnit(text) {
  const unit = UNITS.find((u) => text.endsWith(u) && text.length > u.length && /[\d만억조]\s?$/.test(text.slice(0, -u.length)))
  return unit ? { num: text.slice(0, -unit.length).trimEnd(), unit } : { num: text, unit: '' }
}

export const LOADING = '불러오는 중'

// 주 화면 주인공 숫자(명세서 5.3의 3번). 평균은 나쁜 달의 규모를 가리므로 95% 값을 함께 쓴다(사용자 피드백 2026-12-23)
export const HERO_LOSS_LABEL = '손실이 난 달의 평균 손실'
// 원화 현금만 담으면 손실이 0이라 이 문구가 사실과 달라 붙이지 않는다
export const heroLossNote = (krw) => (krw > 0 ? ` · 20달 중 1달은 ${formatKrwKo(krw)}보다 클 수 있음` : '')
// 처음 구성(명세서 5.3). 자동으로 담는 것은 기준을 밝히고 바꿀 수 있음을 함께 쓴다. '추천'이 판정으로 읽히지 않게 기본값이라고 한정한다
// 추가 투자(명세서 5.3): 새 돈만 처음 구성과 같은 판에서 나눠 담는다
export const NEW_MONEY_TEXT = {
  open: '추가 투자',
  label: '새로 넣을 돈(원)',
  hint: '아직 보유 종목에 넣지 않은 돈만 적어 주세요. 현금을 뺀 주식·채권 비율로 나눈 뒤 주식은 직접 고릅니다.',
  bondNone: '담지 않음(주식으로)',
  bondQuoteError: '채권 시세를 받지 못해 새 돈을 모두 주식 몫으로 둡니다.',
  invalid: '1원부터 1조 원까지 숫자로 넣어 주세요.',
  dirty: '저장하지 않은 변경을 먼저 저장하거나 되돌려 주세요.',
  stale: '보유 종목을 다시 계산하고 있습니다. 잠시 뒤 다시 눌러 주세요.',
  submit: '비율대로 나누기',
  stop: '그만두기',
  pick: '주식 고르기',
  save: '이대로 저장',
  saveNote: '저장하면 보유 표가 바뀝니다. 이미 가진 종목을 더 담아도 평균단가는 그대로라, 거래한 뒤 보유 종목 편집에서 고쳐 주세요.',
}
export const newMoneyChange = (before, after) => `예상 변동성 ${formatPct(before)} → ${formatPct(after)}`

export const BUILDER_STEPS = ['금액 입력', '비율 나누기', '주식 칸 눌러 종목 고르기']

export const BUILDER_TEXT = {
  seedTitle: '투자할 금액으로 처음 구성하기',
  seedLead: '금액을 넣으면 투자성향의 기준 비율로 주식·채권·현금을 나눕니다. 비율은 경계를 끌어 바꿀 수 있습니다.',
  seedError: '10만 원부터 1조 원까지 숫자로 넣어 주세요.',
  bypass: '이미 가진 종목이 있으면',
  slotGuide: '경계를 끌어 비율을 맞춘 뒤, 아래 주식 칸을 눌러 종목 지도에서 담을 종목을 골라 보세요.',
  slotDoneGuide: '주식 칸을 다시 눌러 종목을 더 담거나, 아래에서 포트폴리오 진단을 받아 보세요.',
  slotTitle: '종목 지도에서 고르기',
  slotCta: '탐색하기 →',
  slotCompactCta: '주식 채우기 →',
  edgeBlocked: '담긴 주식 금액 이하로는 줄일 수 없습니다',
  bondBadge: '기본 추천(변경 가능)',
  bondNone: '담지 않음(현금으로)',
  bondQuoteError: '채권 시세를 받지 못해 채권 몫은 현금으로 둡니다.',
  seedShort: '담은 종목을 한 주씩 담기에도 주식 몫이 모자라 금액을 바꾸지 않았습니다.',
  seedCut: '새 금액의 주식 몫에 맞춰 담은 종목의 수량을 줄였습니다.',
  splitShort: '담은 종목을 한 주씩 담기에도 주식 예산이 모자랍니다.',
  ratioSaveError: '포트폴리오는 저장했지만 기준 비율은 저장하지 못했습니다. 내 정보에서 다시 바꿔 주세요.',
  done: '포트폴리오에 담기',
  filling: '군집 분산 후보로 비중 계산 중',
  cartEmpty: '묶음의 소속 종목이나 목록에서 종목을 담으세요. 묶음을 옮겨도 담은 종목은 그대로 있습니다.',
  notStock: '이 칸에는 주식과 주식 ETF만 담습니다. 채권은 포트폴리오 화면에서 고릅니다.',
  quoteError: '시세를 받지 못해 담지 못했습니다.',
  fillNone: '남은 예산으로 자동으로 더 담을 종목이 없습니다. 남은 돈은 현금으로 둡니다.',
  fillError: '자동 구성을 계산하지 못했습니다. 잠시 뒤 다시 눌러 주세요.',
  pick: '담기',
  picked: '담김(해제)',
  saveRatios: '이 비율을 내 정보의 기준 비율로도 저장',
  mine: '내 구성',
  morphing: '조정안으로 바꾸는 중',
  hoverHint: '칸에 마우스를 올리면 두 구성에서 같은 종목을 함께 표시합니다.',
  diagnose: '포트폴리오 진단하기',
  diagnosing: '위험 구조 진단 및 조정안 계산 중',
  diagnoseError: '진단을 계산하지 못했습니다. 잠시 뒤 다시 눌러 주세요.',
  choiceReject: '내 구성 유지',
  choiceRejectNote: '바꾸지 않고 저장합니다. 담지 않은 주식 예산은 현금으로 둡니다.',
  choiceCompromise: '절충안 · 내 종목 유지',
  choiceCompromiseNote: '내가 고른 종목을 남기고, 새 개별 종목 없이 지수 ETF·채권·현금으로만 맞춥니다.',
  choiceDefault: '기본 추천',
  choiceFull: '조정안 전체 적용',
  choiceFullNote: '분산 카드와 지수 ETF까지 넣어 기준 비율에 맞춥니다.',
  noMoves: '한 주 단위로 맞추면 이 안에서 바뀌는 수량이 없습니다. 강도를 높이면 바뀔 수 있습니다.',
  compromiseWhy: '고른 종목은 원래 줄일 금액의 절반까지만 줄이고 한 주는 남깁니다. 위험 종목은 이 제한을 두지 않습니다.',
  tooDear: (item) => `${shortName(item.name, item.market) || item.symbol} 한 주(${formatKrwKo(item.price_krw)})가 남은 금액보다 비쌉니다.`,
}
// 바뀐 자산 한 줄: '삼성전자 10주 → 8주 · −1,220,000원'. 현금은 수량이 금액이라 앞뒤 금액만 쓴다
export function moveText({ item, before, after, krw }) {
  const diff = `${krw > 0 ? '+' : ''}${formatKrwKo(krw)}`
  if (item.cash_currency) return `원화 현금 ${formatKrwKo(before)} → ${formatKrwKo(after)} · ${diff}`
  return `${assetLabel(item)} ${formatQuantity(before)}주 → ${formatQuantity(after)}주 · ${diff}`
}
// 비율의 차이(0.012 → '+1.2%p')
export function pointDiff(d) {
  const v = Math.round(d * 1000) / 10
  return `${v > 0 ? '+' : v < 0 ? '−' : ''}${Math.abs(v).toFixed(1)}%p`
}
// 진단 비교에서 고른 안의 변동성이 내 구성보다 오를 때 그 까닭. 늘어난 금액의 절반 이상을 현금으로 채운 경우만 쓴다(다른 까닭은 짐작하지 않는다).
// 종목끼리 바꾸며 정수 주 자투리로 현금이 조금 준 것까지 까닭으로 쓰면 틀린 설명이 된다
export function riseNote(before, after, moves) {
  if (!(Math.round((after - before) * 1000) > 0)) return null
  const cash = moves.find((m) => m.item.cash_currency && m.krw < 0)
  const added = moves.filter((m) => !m.item.cash_currency && m.krw > 0).sort((a, b) => b.krw - a.krw)
  if (!cash || !added.length || -cash.krw < added.reduce((sum, m) => sum + m.krw, 0) / 2) return null
  return `기준 비율에 맞추려고 원화 현금 ${formatKrwKo(-cash.krw)}으로 ${assetLabel(added[0].item)}${added.length > 1 ? ' 등' : ''}을 채워 예상 변동성이 ${pointDiff(after - before).slice(1)} 오릅니다. 현금은 가격이 흔들리지 않는 자산입니다.`
}
export const allocLine = (label, x) => `${label}: 주식 ${Math.round(x.stock * 100)}% · 채권 ${Math.round(x.bond * 100)}% · 현금 ${Math.round(x.cash * 100)}%`
export const autoFillLabel = (count, left) => (count ? (left ? `나머지 ${formatKrwKo(left)} 자동 채우기` : '자동 채우기') : '성향·분산 기준 자동 구성')
export const overBudgetText = (krw) => `주식 예산을 ${formatKrwKo(krw)} 초과합니다(현금에서 충당).`
export const stockSlotText = (krw) => `주식 채우기 · 남은 ${formatKrwKo(krw)}`
// 저장하면 현금이 얼마가 되는지. 주식을 예산보다 많이 담았으면 현금에서 나간 금액을 쓴다
export function settleText({ unallocated, over, cash }) {
  if (over > 0) return `주식 예산을 넘는 ${formatKrwKo(over)}은 현금에서 나가 원화 현금은 ${formatKrwKo(cash)}으로 저장됩니다.`
  if (unallocated > 0) return `주식을 담지 않은 ${formatKrwKo(unallocated)}이 원화 현금에 합쳐져 총 ${formatKrwKo(cash)}으로 저장됩니다.`
  return `원화 현금은 ${formatKrwKo(cash)}으로 저장됩니다.`
}
// 트리맵 현금 칸의 짧은 금액: 가장 큰 단위만 쓰고 그 아래는 버린다(전체 금액은 정보 창에 있다). 1만이 안 되면 그대로 쓴다
export function shortMoney(v) {
  const [size, name] = [[1e12, '조'], [1e8, '억'], [1e4, '만'], [1, '']].find(([n]) => v >= n) ?? [1, '']
  return `${Math.floor(v / size).toLocaleString('ko-KR')}${name}`
}
// 트리맵 칸을 끄는 동안의 말풍선(설계 2026-12-23-treemap-resize)
export const resizeText = (quantity, weight, blocked) => `${formatQuantity(quantity)}주 · ${formatPct(weight)}${blocked ? ' · 쓸 수 있는 원화 현금이 없습니다' : ''}`
export const cashResizeText = (amount, weight, blocked) => `${formatQuantity(amount)}원 · ${formatPct(weight)}${blocked ? " · 새로 넣는 돈은 '추가 투자'로 넣어 주세요" : ''}`
// 트리맵에서는 총액이 바뀌지 않는다(사용자 결정 2026-12-23)
export const OVER_CASH = "가진 원화 현금으로 담을 수 있는 만큼만 넣었습니다. 새로 넣는 돈은 '추가 투자'로 넣어 주세요."
// 추가 창은 입력칸만 최대 수량으로 바꾸고 아직 담지 않는다(MR !136 리뷰)
export const ADD_OVER_CASH = "가진 원화 현금으로 담을 수 있는 수량으로 바꿨습니다. 확인하고 다시 눌러 주세요. 새로 넣는 돈은 '추가 투자'로 넣어 주세요."
export const NO_CASH = "한 주를 담을 원화 현금이 없습니다. 다른 종목을 줄이거나 '추가 투자'로 새 돈을 넣어 주세요."
export const emptyNote = (krw) => `빈 칸 ${formatKrwKo(krw)}은 종목을 담지 않고 저장하면 원화 현금이 됩니다.`
// 터치 기기에서 트리맵 아래에 두는 조작 안내
export const TOUCH_HINT = {
  main: '칸을 꾹 눌렀다 떼면 수량을 넣고, 꾹 누른 채 변을 끌면 크기가, 판 밖으로 끌면 빼기가 됩니다.',
  embedded: '칸을 꾹 누른 채 변을 끌면 수량이 바뀌고, 판 밖으로 끌면 빠집니다.',
}
// 칸을 판 밖으로 끌어 버릴 때의 문구. hint는 화면 낭독기만 읽는다
export const TOSS_TEXT = { hint: '판 밖으로 끌면 삭제', remove: '삭제하기', toCash: '평가액은 현금으로', toSlot: '평가액은 빈 칸으로', toBudget: '구성에서 뺍니다' }
export const PORTFOLIO_EMPTY = '보유 종목 편집에서 종목을 더하거나 CSV를 올리면 예상 변동성이 계산됩니다.'
export const ASSET_GROUP_NAMES = { stock: '주식', bond: '채권', cash: '현금', 'stock-stock': '주식', 'stock-etf': 'ETF' }
export const CHANGE_LABELS = {
  total_krw: '평가액', monthly_avg_loss_krw: HERO_LOSS_LABEL, sigma_p: '예상 변동성(연)', diversification: '분산 효과', effective_n: '실효 종목 수',
  quantity: '수량', weight: '비중', risk_share: '위험 기여',
}
export const CHANGE_NOTE = '저장 전 값입니다. 빨강은 늘어난 값, 파랑은 줄어든 값입니다.'
// 트리맵에서 비중이 0이라 그리지 않은 자산 수
export const TREEMAP_HIDDEN = (n) => `비중이 0인 ${n}개는 그리지 않았습니다.`
export const HOLDINGS_ERROR_NOTE = '보유 종목 편집에 확인할 칸이 있습니다.'

// 한 달 뒤 평가액 범위처럼 두 금액을 나란히 쓸 때 만 원 단위로 줄인다(정확한 값은 막대 설명에)
export function manRangeText(lo, hi) {
  if (hi < 1e5) return `${formatKrw(lo)} ~ ${formatKrw(hi)}`
  const man = (v) => Math.round(v / 1e4).toLocaleString('ko-KR')
  return `${man(lo)}만 ~ ${man(hi)}만 원`
}

// 트리맵 목표 비율 가상 상자의 풀이(SVG title): 이번 기준이 어디서 왔는지. 화면 글자로는 두지 않는다(사용자 피드백 2026-12-21)
export function allocBasisText({ base, applied, sentiment }) {
  const r = (x) => ['stock', 'bond', 'cash'].map((g) => Math.round(x[g] * 100)).join(' · ')
  const same = ['stock', 'bond', 'cash'].every((g) => Math.abs(base[g] - applied[g]) < 5e-4)
  if (same || !sentiment?.zone) return `초록 상자는 이번 기준 비율로, 기본 비율 ${r(base)}입니다.`
  // '자세한 위험 분석'의 시장 심리 줄은 시장마다의 값이고 여기는 보유 시장 몫으로 섞은 값이라(명세서 3.6) 숫자가 다를 수 있음을 밝힌다
  return `초록 상자는 이번 기준 비율로, 기본 비율 ${r(base)}에 보유 시장 비중으로 섞은 ${sentimentText(sentiment)}를 반영한 값입니다.`
}

export function nextCheckLine(iso, months) {
  return `다음 점검 ${nextCheckText(iso)}${months ? ` · ${months}개월마다` : ''}`
}
// 트리맵 위 느낌표 개수(명세서 5.3의 4번). '괜찮다·조정이 필요하다' 같은 판정 대신 개수만 쓴다.
// 세는 것은 항목이 아니라 판에 그린 느낌표라 '점검할 곳'이다(한 곳에 항목이 둘일 수 있다)
export function statusCountText(n) {
  return n > 0 ? `점검할 곳 ${n}개` : '점검할 곳 없음'
}
const push = (map, key, text) => map.set(key, [...(map.get(key) ?? []), text])
// 점검 항목을 붙을 자리별로 나눈다(사용자 피드백 2026-12-21: 따로 둔 목록 대신 그 자리의 느낌표).
// 자산 키는 portfolio.js의 assetKey와 같은 모양이다(copy.js가 portfolio.js를 불러오면 순환이라 여기서 만든다)
export function checkPlaces(result, profileName) {
  const out = { sigma: [], groups: new Map(), clusters: new Map(), assets: new Map() }
  const keyOf = (a) => (a.cash_currency ? `cash:${a.cash_currency}` : `${a.market}:${a.symbol}`)
  for (const w of result.warnings) {
    const text = warningText(w, result, profileName)
    if (w.type === 'sigma_over_target') out.sigma.push(text)
    else if (w.type === 'allocation_off') push(out.groups, w.group, allocMarkText(w))
    else if (w.type === 'asset_over_limit') push(out.assets, keyOf(w), text)
    else push(out.clusters, w.cluster_id, text)
  }
  for (const a of result.assets) if (a.trend_down) push(out.assets, keyOf(a), trendDownText(a))
  return out
}
// 자산군 칸 느낌표 문구. 칸 이름이 이미 자산군이라 이름은 빼고 목표와의 차이만 짧게 쓴다(사용자 피드백 2026-12-21).
// '목표'는 가상 상자의 이름표와 같은 이번 기준(applied)이다
export function allocMarkText({ current, applied }) {
  const gap = `${(Math.abs(current - applied) * 100).toFixed(1)}%p`
  return `목표 ${formatPct(applied)}보다 ${gap} ${current > applied ? '많습니다' : '적습니다'}`
}
export const checkLabel = (n) => `점검 항목 ${n}개`
export function lossChangeText(before, after) {
  const d = after - before
  const change = d === 0 ? '변화 없음' : `${d < 0 ? '−' : '+'}${formatKrwKo(Math.abs(d))}`
  // 앞의 이름(HERO_LOSS_LABEL)은 화면에서 용어 풀이(Term)로 붙이므로 여기서는 값만 쓴다
  return `${formatKrwKo(before)} → ${formatKrwKo(after)} (${change})`
}
// 금융 화면에 쓰지 않는 홍보 문구(사용자 요청 2026-12-11)
export const MARKETING_WORDS = ['혁신', '스마트', '똑똑한', '손쉽게', '한눈에', '지금 바로', '놓치지 마세요', 'AI가 분석한']

// 명세서 5.5: 원화는 정수, 미국 종목 가격은 달러(소수 둘째)
export function formatPrice(value, currency) {
  return currency === 'USD' ? `$${value.toFixed(2)}` : formatKrw(value)
}

const won = (n) => Math.round(n).toLocaleString('ko-KR')

// 명세서 3.3·5.4: 한 달 뒤 90% 확률 범위. 미국은 원화 환산을 괄호로 함께 쓴다(환율이 없으면 생략)
export function priceRangeText([lo, hi], currency, usdkrw) {
  if (currency !== 'USD') return `90% 확률 범위 ${won(lo)}~${won(hi)}원`
  const krw = usdkrw ? `(약 ${won(lo * usdkrw)}~${won(hi * usdkrw)}원)` : ''
  return `90% 확률 범위 ${formatPrice(lo, 'USD')}~${formatPrice(hi, 'USD')}${krw}`
}

export function trendText(gap, days) {
  const { n, unit } = trendMonths(days)
  return `200일선보다 ${(Math.abs(gap) * 100).toFixed(1)}% ${gap < 0 ? '아래' : '위'}, ${n}${unit}째`
}

// 명세서 3.2의 표시 플래그. 'suspended'는 거래정지 말고 그날 체결이 없던 종목도 든다
export const FLAG_TEXT = {
  new_listing: '상장 1년이 안 되어 있는 기간으로만 계산',
  insufficient: '거래일이 60일보다 적어 점수를 내지 않음',
  suspended: '기준일에 체결이 없음(거래정지 또는 거래 없음)',
}

export function penaltyText(points) {
  return `최근 1년 희석성 공시 +${points.toFixed(1)}점`
}

// 명세서 3.2 갈래 간 상관: 미국은 가격 변동–하락 순위 상관이 평균 0.82
export const US_PRICE_BRANCH_NOTE = '미국 종목은 가격 변동과 하락 두 요인이 함께 움직이는 경우가 많습니다(순위 상관 평균 0.82). 둘 다 가격에서 나오므로 총점의 절반쯤이 가격 움직임을 반영합니다.'
export const CYCLICAL_NOTE = '경기순환 업종은 이익이 경기에 따라 크게 오르내려, 같은 기업도 시점에 따라 PER 위치가 크게 달라질 수 있습니다.'
export const NOT_COMPUTED = '산출하지 않음'
export const PER_NOT_COMPUTED_NOTE = '적자이거나 재무 자료가 없으면 산출하지 않습니다.'

export function opIncomeText(yoy) {
  return `영업이익 전년 같은 분기 대비 ${yoy < 0 ? '−' : '+'}${(Math.abs(yoy) * 100).toFixed(1)}%`
}

// 실시간·점검 알림(명세서 4.5). 서버는 type과 payload만 보내고 문장은 여기서 만든다(5.5: 문장 틀은 copy.js 한 곳).
// 본문은 사실과 금액만 담고 시점 판단 문구(사세요·지금이 기회)를 쓰지 않는다(설계 2026-12-08-profile-template 4.8)
export const SENTIMENT_ZONES = { extreme_fear: '극단적 공포', fear: '공포', neutral: '중립', greed: '탐욕', extreme_greed: '극단적 탐욕' }
export const ALERT_TITLES = {
  surge: '가격 급변', stoploss: '손절선', disclosure: '새 공시', checkup: '점검일', urgent: '확인이 필요한 변화', sentiment: '시장 심리 전환',
}
const CHECKUP_REASONS = { allocation: '자산 비율이 허용 폭을 벗어남', risky: '위험 종목', concentration: '묶음 집중 한도 초과' }

const ALERT_FALLBACK = '새 알림이 있습니다'

// 서버 payload에 필드가 빠져도(명세서 4.5와 다른 메시지) 화면이 깨지거나 'undefined'·그럴듯한 0을 쓰지 않고 기본 문장을 보인다.
// 완성된 문장을 검사하지 않고 필드를 먼저 본다: 공시 제목 같은 자유 문장에 'null'이 들어갈 수 있고, formatPct(null)은 '0.0%'가 된다
export function alertText(alert) {
  try {
    return alertBody(alert)
  } catch {
    return ALERT_FALLBACK
  }
}

// 글자 필드는 비어 있지 않은지, '#'을 붙인 숫자 필드는 유한한 숫자인지 본다. 하나라도 어긋나면 던져 기본 문장으로 간다
function need(p, keys) {
  for (const k of keys) {
    const v = p?.[k.replace('#', '')]
    if (k.startsWith('#') ? !Number.isFinite(v) : v == null || v === '') throw new Error(`alert payload: ${k}`)
  }
}

function alertBody({ type, payload: p }) {
  switch (type) {
    case 'surge':
      need(p, ['name', 'currency', '#price', '#day_return', '#multiple'])
      return `${p.name} ${formatPrice(p.price, p.currency)}(${signedPct(p.day_return)}) · 평소 하루 변동의 ${p.multiple.toFixed(1)}배`
    case 'stoploss':
      need(p, ['name', 'currency', '#price', '#stop_price'])
      return `${p.name} ${formatPrice(p.price, p.currency)} · 손절선 ${formatPrice(p.stop_price, p.currency)} 아래로 내려왔습니다`
    case 'disclosure':
      need(p, ['name', 'title'])
      return `${p.name} · ${p.title}`
    case 'checkup':
      if (!p?.reasons?.length) throw new Error('alert payload: reasons')
      return `오늘 점검에서 조정할 것이 있습니다: ${p.reasons.map((r) => CHECKUP_REASONS[r] ?? r).join(', ')}`
    case 'urgent':
      need(p, p?.reason === 'suspended' ? ['name'] : ['group', '#current', '#applied'])
      return p.reason === 'suspended'
        ? `${p.name} 거래가 정지되었습니다`
        : `${GROUP_NAME[p.group]} 비율 ${formatPct(p.current)}가 이번 기준 ${formatPct(p.applied)}에서 10%p 넘게 벗어났습니다`
    case 'sentiment': {
      need(p, ['zone', '#score'])
      const head = `시장 심리가 ${SENTIMENT_ZONES[p.zone] ?? p.zone} 구간(${Math.round(p.score)})에 들어섰습니다.`
      // 보유 금액으로 바뀌는 몫이 없으면(현금만 보유 등) 구간 진입만 알린다
      if (!p.cash_krw) return head
      need(p, ['#cash_krw', '#stock_from', '#stock_to'])
      const ratio = ` 이번 기준 주식 비율이 ${formatPct(p.stock_from)} → ${formatPct(p.stock_to)}가 되어,`
      // 기준이 오르면 현금을 채울 자리가, 내리면 현금으로 둘 몫이 생긴다(설계 4.8)
      const tail = p.cash_krw > 0 ? ` 현금 ${formatKrw(p.cash_krw)}을 채울 자리가 생겼습니다.` : ` ${formatKrw(-p.cash_krw)}을 현금으로 둘 몫이 생겼습니다.`
      return head + ratio + tail
    }
    default:
      return ALERT_FALLBACK
  }
}

// 종목 화면(명세서 5.4, JMC-67). 시험은 stock-copy.test.js

// 3.2 suspended는 거래정지 말고 그날 체결이 없던 저유동 종목도 든다
export function suspendedText(lastTrade) {
  return `거래정지 또는 거래 없음 · ${lastTrade ? `마지막 체결 ${lastTrade}` : '체결 기록 없음'}`
}
// KIS는 거래정지 중에 수정주가를 고치지 않아, 정지 중 감자·병합이 재개 뒤에야 과거 가격에 반영된다
export const SUSPENDED_PRICE_NOTE = '감자·병합은 거래 재개 뒤 과거 가격에 반영되어, 그 전까지 차트가 끊겨 보일 수 있습니다.'
export const SUSPENDED_BRANCH = '거래정지로 측정 불가'

// 정지 종목도 그날까지 자료로 점수를 낸다(3.2). 체결이 없어 빌 수 있는 것은 가격에서 나오는 세 갈래뿐이고,
// 재무 갈래가 비거나 일봉 자체가 모자라(insufficient) 빈 것은 정지 탓이 아니다
const PRICE_BRANCHES = new Set(['s_vol', 's_drawdown', 's_liquidity'])
export function branchValueText(key, value, { suspended = false, insufficient = false, compact = false } = {}) {
  if (value !== null && value !== undefined) return String(displayScore(value))
  if (suspended && !insufficient && PRICE_BRANCHES.has(key)) return compact ? '정지' : SUSPENDED_BRANCH
  return '없음'
}

// 목록 거래대금 열은 조 단위까지 커서 원 단위 정수로는 열을 넓힌다. 열 안에서만 억·조로 줄인다(정확한 값은 대시보드)
export function largeKrw(n) {
  const one = (v) => (v >= 100 ? Math.round(v).toLocaleString('ko-KR') : String(Math.round(v * 10) / 10))
  if (n >= 1e12) return `${one(n / 1e12)}조 원`
  if (n >= 1e8) return `${one(n / 1e8)}억 원`
  if (n >= 1e4) return `${Math.round(n / 1e4).toLocaleString('ko-KR')}만 원`
  return formatKrw(n)
}

// 명세서 4.3 sector_stats: peers는 업종 종목 수이고 중앙값은 값이 있는 _n개로 냈다. 둘을 섞어 쓰지 않는다
export function sectorMedianText(kind, median, n, peers) {
  if (median == null) return `업종 중앙값 ${NOT_COMPUTED} (값이 있는 종목이 5개보다 적음)`
  const pct = `${(Math.abs(median) * 100).toFixed(1)}%`
  const value = kind === 'op' ? `${median < 0 ? '−' : '+'}${pct}` : pct
  return `업종 중앙값 ${value} (값이 있는 ${n}종목, 업종 ${peers}종목)`
}

export const sectorCompareNote = (sector) => `같은 시장 '${sector}' 업종과 비교합니다.`
export const NO_SECTOR_NOTE = 'ETF이거나 업종이 없어 업종 비교를 하지 않습니다.'

// 명세서 4.4 관심도: 최근 24시간 기사 수 ÷ 직전 7일 하루 평균
export function attentionText({ ratio, count_24h }) {
  return `24시간 기사 ${count_24h}건 · 평소의 ${ratio.toFixed(1)}배`
}

// 조정안 비교(명세서 5.3의 4번 '조정안 보기')
export const PROPOSAL_COMPARE = {
  before: '내 포트폴리오', after: '조정안', off: '조정안 끄기', original: '처음 조정안', save: '이대로 저장', which: '볼 조정안', evaluating: '바꾼 수량으로 계산하는 중',
  edited: '바꾼 조정안', hint: '조정안 칸의 변을 끌면 수량이 바뀌고 차액은 현금이 받습니다. 내 포트폴리오는 바뀌지 않습니다.',
}

// 설계 4.8 점검 카드와 조정안 영수증
export const NOTHING_TO_DO = '지금은 조정할 게 없어요'
export const KEEP_CASH_NOTE = '시장 심리가 공포 구간으로 내려가면 이 현금을 채울 후보를 알려 드립니다.'

export function nextCheckText(iso) {
  const [, m, d] = iso.split('-').map(Number)
  return `${m}월 ${d}일`
}

// 지수가 없거나 오래된 시장만 있으면 zone이 null이다(명세서 3.6 sentiment)
export function sentimentText(sentiment) {
  if (!sentiment?.zone || !Number.isFinite(sentiment.score)) return '시장 심리 지수 없음'
  return `시장 심리 ${SENTIMENT_ZONES[sentiment.zone]}(${Math.round(sentiment.score)})`
}

// 종목 목록·주 화면의 시장 심리 칸(GET /market/sentiment, 명세서 3.10). 구간이 score_5d로 정해지므로 숫자도 score_5d를 쓴다
export function marketSentimentText(s) {
  if (!SENTIMENT_ZONES[s?.zone] || !Number.isFinite(s.score_5d)) return '아직 없음'
  return `${SENTIMENT_ZONES[s.zone]} ${Math.round(s.score_5d)}`
}

// '계산 방법' 툴팁(명세서 1의 방법 기록). 응답 method는 '+'로 이은 코드이고, 모르는 코드는 문장에서 뺀다
const METHOD_TEXT = {
  'har@1': '변동성 예측: 과거 하루·한 주·한 달 변동성(HAR)',
  'lgbm@1': '변동성 예측: 머신러닝(LightGBM)',
  'lw@1': '종목 간 상관: 수축 추정(Ledoit-Wolf)',
  'cluster@2': '묶음: 함께 움직이는 종목끼리',
  sector_fallback: '묶음이 없는 종목은 업종으로',
}
export function methodText(method) {
  return (method ?? '').split('+').map((m) => METHOD_TEXT[m]).filter(Boolean).join(' · ')
}

// 설계 4.4의 3: 추천용 위험 점수는 화면 총점과 달라(가격 변동 갈래 제외) 총점과 비교하지 않고 이유로 쓴다
const RISKY_REASONS = { suspended: '기준일에 체결이 없어', insufficient: '거래일이 60일보다 적어', rec_risk_over_cap: '하락·재무 점수가 높아' }
// 조정안은 위험 종목을 따로 다루지 않아 다른 종목처럼 덜기도(1단계) 늘리기도(2단계 집중 완화) 한다.
// 같은 화면의 영수증 행과 말이 어긋나지 않게 끝 문장을 그 변화에 맞춘다(MR !78 리뷰)
const RISKY_TAIL = { grow: '조정안이 이 종목을 늘렸습니다', take: '조정안이 이 종목을 줄였습니다' }
export function riskyText(r, change = null) {
  const tail = RISKY_TAIL[change] ?? '수량은 그대로 두었습니다'
  return `${r.name}: ${r.reasons.map((x) => RISKY_REASONS[x] ?? x).join(', ')} 투자성향 기준을 넘는 종목으로 봅니다. ${tail}`
}

// 설계 2026-12-15 4.1: 카드는 (시장, 스타일 묶음)마다 원화 시가총액이 가장 큰 후보다. '상위'는 순위 판정이 아니라 고른 기준을 밝힌다
export function cardRelation(card) {
  return `'${card.style_name}' 묶음의 ${card.market === 'us' ? '미국' : '국내'} 후보 중 시가총액 상위 종목`
}

// 설계 6.6: evaluate assets[].trend_down은 추천 상황 키 ma_breakdown이다. 사실 문장만 쓰고 해석은 붙이지 않는다
export function trendDownText(asset) {
  return `${asset.name}: ${factText('ma_breakdown', asset.trend_down)}`
}

// 설계 4.6 '내 정보' 미리 보기. allocation-preview 응답(명세서 4.3)
// 두 시장 지수를 내 시장 몫으로 섞은 값이라 한 시장의 지수로 읽히지 않게 시장별 숫자와 섞은 몫을 함께 쓴다
function sentimentBasis({ markets, zone, score }, share) {
  const mixed = `${SENTIMENT_ZONES[zone]} ${Math.round(score)}`
  const used = Object.keys(MARKET_NAMES).filter((m) => Number.isFinite(markets?.[m]) && share?.[m] > 0)
  if (used.length < 2) return used.length ? `${MARKET_NAMES[used[0]]} ${mixed}` : mixed
  const kr = Math.round(share.kr * 100)
  return `국내 ${Math.round(markets.kr)}·미국 ${Math.round(markets.us)} 지수를 내 시장 비중 ${kr}:${100 - kr} 비율로 섞어 ${mixed}`
}
export function previewText({ applied, target_sigma, sentiment, market_share }) {
  const ratios = `주식 ${Math.round(applied.stock * 100)}% / 채권 ${Math.round(applied.bond * 100)}% / 현금 ${Math.round(applied.cash * 100)}%`
  const tail = `${ratios}, 예상 변동성 목표 ${formatPct(target_sigma)}`
  if (!sentiment?.zone || !Number.isFinite(sentiment.score)) return `시장 심리 지수가 없어 기준 비율 그대로 ${tail}`
  return `지금 시장 심리(${sentimentBasis(sentiment, market_share)})를 반영하면 ${tail}`
}

// 성과 화면(명세서 5.2). 벤치마크 둘은 서버 값(kodex200·spy)과 같다
// only: 시뮬레이션 비교 선 이름, short: 성과 보기의 고르기 단추·범례 이름
export const BENCHMARKS = [
  { value: 'kodex200', label: 'KODEX 200', short: 'KODEX 200', only: 'KODEX 200만 보유' },
  { value: 'spy', label: 'S&P 500 (SPY)', short: 'S&P 500', only: 'S&P 500 (SPY)만 보유' },
]
export const benchmarkOf = (value) => BENCHMARKS.find((b) => b.value === value) ?? BENCHMARKS[0]
export const PERIODS = [
  { months: null, label: '전체' },
  { months: 36, label: '3년' },
  { months: 12, label: '1년' },
  { months: 6, label: '6개월' },
]
export const NO_SNAPSHOT = '저장한 보유 이력이 아직 없습니다. 포트폴리오를 저장하면 다음 종가부터 평가액이 쌓입니다.'
export const SHORT_HISTORY = '평가액이 하루치뿐이라 낙폭 차트와 기간 지표는 이틀째 종가부터 보여 드립니다.'
export const NOT_AVAILABLE = '산출하지 않음'
// 명세서 3.8·model/rebalance_sim/RESULT.md의 한계. 결과 옆에 늘 함께 둔다
export const SIM_LIMIT_NOTE = '현재 상장 종목만으로 다시 계산한 결과라 그사이 상장폐지된 종목이 빠져 있고, 배당은 넣지 않았습니다. 앞으로의 수익을 뜻하지 않습니다.'
export const SIM_TRADES_NOTE = '조정안을 그대로 따랐을 때의 수량 변화입니다.'

// 적립식 시뮬레이션(명세서 3.8, JMC-90). 평가액이 주인공 숫자라 한계 문장을 결과 바로 아래 늘 둔다
export const DCA_MODES = [
  { value: 'share', label: '매월 1주' },
  { value: 'amount', label: '매월 정액' },
]
export const DCA_AMOUNTS = [100000, 300000, 500000, 1000000]
export const DCA_LIMIT_NOTE = '현재 상장 종목만으로 다시 계산한 결과라 그사이 상장폐지된 종목은 고를 수 없고, 배당·수수료·세금은 넣지 않았습니다. 과거 결과이며 앞으로의 수익을 뜻하지 않습니다.'
// 정액이 한 주 값보다 적으면 평가액 대부분이 현금이다. 보유 주식 수와 현금을 밝혀 종목 결과로 읽히지 않게 한다
export function dcaCaption({ paid_krw, gain, shares, cash_krw, start, as_of, buys }) {
  const cash = cash_krw > 0 ? ` · 남은 현금 ${formatKrwKo(cash_krw)}` : ''
  return `지불액 ${formatKrwKo(paid_krw)} · 지불액 대비 ${signedPct(gain)} · 보유 ${shares.toLocaleString('ko-KR')}주${cash} · ${start}부터 ${as_of}까지 ${buys}개월`
}
export const DCA_NO_SHARE = '매월 금액이 이 종목 한 주 값보다 적어 이 기간에 한 주도 살 수 없었습니다. 금액을 늘리거나 매월 1주 방식으로 계산해 보세요.'

export function periodText(months) {
  return months === 12 ? '1년' : `${months}개월`
}

// 비율이 null이면(수익률 2개 미만 등) 산출하지 않음
// 수익률처럼 부호가 뜻인 비율. 빼기는 U+2212
export function signedPct(v) {
  const t = (Math.abs(v) * 100).toFixed(1)
  return `${t === '0.0' ? '' : v > 0 ? '+' : '−'}${t}%`
}

export function pctOrNa(v) {
  return v === null || v === undefined ? NOT_AVAILABLE : formatPct(v)
}

export function ratioText(a) {
  return `주식 ${Math.round(a.stock * 100)}% / 채권 ${Math.round(a.bond * 100)}% / 현금 ${Math.round(a.cash * 100)}%`
}

// 점검 기록의 그날 심리 지수 { zone, score }
export function sentimentZoneText(s) {
  return `시장 심리 ${SENTIMENT_ZONES[s.zone] ?? s.zone}(${Math.round(s.score)})`
}

// 시뮬레이션 점검 기록의 수량 변화. 신호로 읽히지 않게 동사 없이 전 → 후만 쓴다
export function tradeText(t) {
  if (t.cash_currency === 'KRW') return `원화 현금 ${formatKrw(t.quantity_before)} → ${formatKrw(t.quantity_after)}`
  if (t.cash_currency) return `달러 현금 $${formatQuantity(t.quantity_before)} → $${formatQuantity(t.quantity_after)}`
  return `${t.name?.trim() || t.symbol} ${formatQuantity(t.quantity_before)}주 → ${formatQuantity(t.quantity_after)}주`
}

// 성과 보기(명세서 5.2). 낙폭이 주인공이고 수익률은 곁 숫자다
export const perfChartNote = (marked) => `고점 대비 내려간 폭(%)입니다. 선이 0%에 가까울수록 고점에 가깝${marked ? '고, 파란 점은 조정안을 반영한 날입니다' : '습니다'}. 입출금은 빼고 계산합니다.`
export const PERF_SUMMARY_TITLE = 'AI 성과 요약'
export const PERF_SUMMARY_LOADING = '요약 만드는 중…'
const PERF_SUMMARY_EMPTY = {
  empty: '저장한 보유 이력이 없어 요약을 만들지 않았습니다.',
  short_history: '평가액이 하루치뿐이라 이틀째 종가부터 요약합니다.',
}
export const perfSummaryEmptyText = (reason) => PERF_SUMMARY_EMPTY[reason] ?? '지금은 요약을 만들 수 없습니다. 화면의 수치를 확인하세요.'
export const perfSummarySourceText = (s) => `${s.from} ~ ${s.as_of} · ${s.source === 'llm' ? 'AI가 쓴 글이니 수치를 확인하세요' : '정해 둔 문장으로 만든 요약입니다'}`
// 요약 옆 기간 꼬리표: 전체(whole. 이력이 고른 기간보다 짧을 때도 참)는 해, 나머지는 고른 기간
export function perfTag({ months, whole, from, as_of: asOf }) {
  if (months && !whole) return `최근 ${months >= 12 ? `${months / 12}년` : `${months}개월`}`
  const [a, b] = [from.slice(0, 4), asOf.slice(0, 4)]
  return a === b ? `${a}` : `${a}~${b}`
}
export const VOL_STATE_TITLE = '변동성 관리 상태'
// 목표는 시장 지수의 지금 변동성으로 정해져 날마다 움직인다(명세서 3.6). 지난 기간의 기준이 아니라는 것을 밝힌다
export function volState(volatility, target, profileName) {
  const over = volatility > target
  return {
    over,
    label: over ? '기준 상회' : '안정 범위 안',
    note: `이 기간의 실현 변동성이 ${profileName} 목표보다 ${over ? '높습니다' : '낮습니다'}. 목표 ${formatPct(target)}는 지금 시장의 변동성으로 정한 값입니다.`,
  }
}
export const SIM_CHART_NOTE = '점선 세로줄은 조정안을 반영한 점검일, 회색 음영은 고점보다 5% 넘게 내려간 구간입니다.'
export const NO_SIMULATION = '이 성향의 시뮬레이션 결과가 아직 없습니다.'
export const CHECK_STATUS = { error: '오류로 건너뜀', applied: '반영', none: '조정할 것 없음' }

export function simIntro(profileName) {
  return `${profileName} 기준 비율로 시작해 점검일마다 조정안을 그대로 따랐다고 다시 계산한 결과입니다. 시작 금액과 점검 주기를 고르면 아래 결과가 바뀝니다.`
}

// 고른 시뮬레이션 하나의 요약. 표 대신 드롭다운 아래 한 줄로 보인다(JMC-90)
export function simLine(s) {
  return `마지막 평가액 ${formatKrwKo(s.final_krw)} · 수익률 ${signedPct(s.return)} · 실현 변동성 ${pctOrNa(s.volatility)} · 최대 낙폭 ${pctOrNa(s.max_drawdown)} · 조정안 반영 ${s.applied}/${s.checks}회`
}

// 첫 화면·피드·알림 내역(명세서 5.2, JMC-69). 시험은 copy.test.js

const KST_MS = 9 * 3600 * 1000
// 실행 환경의 시간대에 기대지 않도록 KST로 옮긴 시각을 UTC 필드로 읽는다
const kstParts = (ms) => {
  const d = new Date(ms + KST_MS)
  return { y: d.getUTCFullYear(), m: d.getUTCMonth() + 1, d: d.getUTCDate() }
}

// API 시각은 UTC라 앞 10자리를 자르면 KST 0~9시 값(공시 접수일 등)이 하루 이르게 보인다
export function kstDate(iso) {
  const p = kstParts(new Date(iso).getTime())
  return `${p.y}-${String(p.m).padStart(2, '0')}-${String(p.d).padStart(2, '0')}`
}

// 피드 공시의 published_at은 접수일 KST 0시라(명세서 2장 filed_at) 상대 시각으로 쓰면 "14시간 전"처럼 사실과 달라진다.
// 그래서 dateOnly면 날짜만 쓴다
export function timeText(iso, { now = new Date(), dateOnly = false } = {}) {
  const t = new Date(iso).getTime()
  const at = kstParts(t)
  const today = kstParts(now.getTime())
  const sameDay = at.y === today.y && at.m === today.m && at.d === today.d
  const date = `${at.y === today.y ? '' : `${at.y}년 `}${at.m}월 ${at.d}일`
  if (dateOnly) return sameDay ? '오늘' : date
  const min = Math.floor((now.getTime() - t) / 60000)
  if (min < 1) return '방금'
  if (min < 60) return `${min}분 전`
  if (min < 24 * 60) return `${Math.floor(min / 60)}시간 전`
  return date
}

export const HOME_TAGLINE = '주가 대신 변동성을 예측해 포트폴리오 위험을 등급·비율·원화 금액으로 보여 줍니다'
export const BRAND_MEANING = '파고(波高): 파도의 높이'
export const LOGIN_REQUIRED_NOTE = '파고의 모든 화면은 로그인한 뒤에 보입니다.'
export const HOME_PRINCIPLES = [
  { title: '판정 대신 사실', text: '사고팔 신호나 가격 판정 대신, 위험이 어느 종목과 묶음에서 오는지 보여 줍니다' },
  { title: '한 값 대신 범위', text: '"20일 뒤 X원" 대신 일어날 수 있는 가격 범위를 보여 줍니다' },
  { title: '공식 데이터만', text: 'DART·SEC EDGAR·KIS 같은 공식 API와 공개 파일만 씁니다' },
]
export const FEED_FALLBACK_NOTE = '보유·즐겨찾기 종목이 없어 관심도가 높은 종목의 소식을 보여 줍니다.'
export const FEED_EMPTY = '아직 보여 줄 소식이 없습니다.'
export const FEED_TYPE_LABEL = { news: '뉴스', disclosure: '공시' }
export const FEED_TOPICS_LABEL = {
  earnings: '실적·재무', financing: '증자·자금 조달', governance: '지배구조·경영', industry: '업황·시장', other: '기타', unsorted: '분류 전',
}
// 피드 맨 위 요약 칸(명세서 5.2 /feed). 비었다는 문장은 summary가 보는 범위(기사 급증·최근 7일 주의 공시·24시간 이야기)만 말한다
export const FEED_BRIEF_TITLE = '오늘 내 종목 요약'
// 기사가 평소보다 많은 종목이 없다는 말은 AI 요약 칸(FEED_AI_EMPTY)이 하므로 이 줄은 공시만 말한다
export const feedQuietText = (eventDays) => `보유·즐겨찾기 종목에 최근 ${eventDays}일 주의 공시가 난 곳이 없습니다.`
export const FEED_LIST_TITLE = '원문 기사·공시'
// 서버가 관련도(4.4 function_score) 순으로 주므로 날짜가 섞여 보인다. 그 이유를 제목 옆에 밝힌다
export const FEED_LIST_ORDER = '관련도 순'
// 알림 종류는 명세서 4.5(급변·손절선·공시)와 daily_alerts(점검일·확인이 필요한 변화·시장 심리 전환)
export const ALERTS_EMPTY = '아직 받은 알림이 없습니다. 보유 종목의 장중 급변·손절선 도달, 보유·관심 종목의 새 공시, 점검일, 확인이 필요한 변화, 시장 심리 전환이 있으면 여기에 쌓입니다.'
export const ALERTS_LOAD_FAILED = '알림을 불러오지 못했습니다. 다시 시도하고 있습니다.'
export const ALERTS_TAB_EMPTY = '이 종류의 알림이 없습니다.'
// 단추의 aria-label은 안쪽 글자(배지)를 가리므로 개수를 이름에 직접 싣는다
export const bellLabel = (n) => (n ? `알림, 읽지 않음 ${n}개` : '알림')
export const ALERTS_DRAWER_NOTE = '최근 50건까지 보입니다. 누르면 읽음이 되고 해당 화면으로 갑니다.'
export const PORTFOLIO_GONE = '이 포트폴리오는 지워졌습니다.'

// 군집 탐색 화면(명세서 5.2 /clusters). 묶음은 '같이 움직이는 종목'으로 설명하고 분산 권유로 쓰지 않는다(5.3의 6번)
export const CLUSTER_INTRO = '시장 지수의 영향을 걷어 낸 뒤에도 수익률이 함께 움직인 종목끼리 묶었습니다. 업종 이름이 달라도 같은 묶음일 수 있습니다.'
// 제안서 '군집의 한계': 군집은 시장 요인을 뺀 구조라 시장 전체 하락은 막지 못한다
export const CLUSTER_SCOPE_NOTE = '시장 전체가 함께 내리는 위험은 묶음을 나눠도 줄지 않습니다. 그 위험은 포트폴리오의 예상 변동성에 담깁니다.'
export const CLUSTER_UNAVAILABLE = '군집 계산 결과가 아직 없습니다.'
export const FALLBACK_BRANCH_NOTE = '군집에 들지 못한 종목은 업종으로 묶어 보여 줍니다.'
// 핵심 소속(core)은 꼬리표를 달지 않는다
export const ROLE_NAMES = { hub: '중심', weak: '약한 소속' }

// 묶음 색(명세서 5.2 /clusters): 소속 종목 예측 변동성(연율) 중앙값의 고정 5단계. 달이 바뀌어도 같은 색이 같은 변동성을 뜻하게
// 상대 등분 대신 고정 경계를 쓴다(2026-12 하위 묶음 52개는 23~79%, 20·40·60·80% 지점 39·43·53·62%)
export const VOL_STEPS = [0.3, 0.4, 0.5, 0.65]
export const VOL_STEP_NAMES = ['30% 미만', '30~40%', '40~50%', '50~65%', '65% 이상']
export function volStep(sigma) {
  if (sigma === null || sigma === undefined || Number.isNaN(sigma)) return null
  return VOL_STEPS.filter((x) => sigma >= x).length + 1
}
export const VOL_NONE = '변동성 없음'
export const volStepName = (step) => (step ? `변동성 ${VOL_STEP_NAMES[step - 1]}` : VOL_NONE)

// 어제 등락은 사실만 쓴다(부호와 수치). 색으로 오르내림을 칠하지 않는다
export function signedChange(x) {
  // 반올림한 값으로 부호를 정한다. 그러지 않으면 -0.04%가 '-0.0%'로 보인다
  const v = Math.round(x * 1000) / 10 || 0
  return `${v > 0 ? '+' : ''}${v.toFixed(1)}%`
}
export const CLUSTER_STATS_TITLE = '소속 종목 중앙값'
// 고른 묶음 칸의 숫자 세 칸(명세서 5.2): 이름·값·근거. 값이 없으면 '-'와 이유
export function clusterStats(c) {
  const none = (x) => x === null || x === undefined
  return [
    { key: 'sigma', label: '예측 변동성(연)', value: none(c.sigma) ? '-' : formatPct(c.sigma),
      note: none(c.sigma) ? '예측 있는 종목 없음' : `${VOL_STEP_NAMES[volStep(c.sigma) - 1]} · ${c.sigma_n}종목` },
    { key: 'change', label: '어제 등락', value: none(c.change_1d) ? '-' : signedChange(c.change_1d),
      note: none(c.change_1d) ? '종가 있는 종목 없음' : `${c.change_1d_n}종목` },
    { key: 'score', label: '위험 점수', value: none(c.score) ? '-' : `${displayScore(c.score)}점`,
      note: none(c.score) ? '점수 있는 종목 없음' : `${gradeName(c.score)} · ${c.score_n}종목` },
  ]
}
// 위험 기여 띠에서 묶음 몫을 뺀 나머지(명세서 5.2): 채권·현금과 지도에 없는 종목의 몫
export const OFF_MAP_SHARE = '이 지도에 없는 자산(채권·현금·묶음 밖 종목)'

export function heldRiskText(riskShare) {
  return `내 포트폴리오 위험 기여 ${formatPct(riskShare)}`
}

export const CLUSTER_MAP_NOTE = '처음에는 같이 움직이는 상위 묶음을 다시 모은 스타일 묶음이 보이고(이름은 그 묶음에 유난히 몰린 업종), 누르거나 확대하면 그 안의 상위 묶음, 다시 그 안의 묶음이 열립니다. 원 하나가 종목 묶음입니다. 원 넓이는 소속 종목 수, 색은 소속 종목 예측 변동성(연율) 중앙값의 단계이고, '
  + '서로 비슷하게 움직이는 묶음일수록 가까이 놓았습니다. 확대하면 묶음 안 종목(시가총액 상위)이 보입니다. 가운데가 중심 종목이고 묶음을 잘 대표하는 종목일수록 가까이 놓았습니다. 점 넓이는 시가총액, '
  + '선은 시장 영향을 걷어 낸 뒤에도 특히 같이 움직인 종목끼리 이은 것입니다. 빛나는 테두리는 내 종목이 든 묶음(가운데 숫자는 그 묶음의 위험 기여), 점선 궤도는 고른 묶음, 십자로 빛나는 흰 별은 내 종목입니다. '
  + '점 설명의 대표성은 그 종목이 같은 묶음 다른 종목과 평균적으로 얼마나 같이 움직였는지(상관, 1에 가까울수록 함께)입니다.'
export const CLUSTER_ZOOM_HINT = '확대하면 스타일 → 상위 → 묶음 순으로 열림 · 끌어서 이동'
// 종목 묶음 지도(2차 개편) 패널 문구
export const CLUSTER_MAP_LEAD = '가까울수록 수익률이 비슷하게 움직인 묶음입니다. 원 크기는 종목 수, 색은 소속 종목 예측 변동성 중앙값입니다.'
export const CLUSTER_MINE_LEGEND = '내 종목이 든 묶음'
// 처음 구성 중에는 장바구니에 담은 종목, 평소에는 지금 포트폴리오의 종목
export const mineStarLegend = (building) => (building ? '담은 종목' : '내 종목')
export const CLUSTER_COLOR_LEGEND = '색: 예측 변동성(연, 중앙값)'
export const CLUSTER_CURATION_TITLE = '분산 후보 · 다른 묶음의 종목'
export const CLUSTER_CURATION_NOTE = '조정안의 분산 후보와 같은 기준으로, 내 종목이 없는 묶음에서 고른 종목입니다.'


export function bubbleTitle(c) {
  // c.grade는 지도 원의 색 단계(변동성 단계, clusterMap)다
  const lines = [c.name, `${c.size}종목 · ${volStepName(c.grade)}`]
  if (c.change != null) lines.push(`어제 등락 중앙값 ${signedChange(c.change)}`)
  if (c.held) lines.push(`내 종목 ${c.held}개`)
  return lines.join('\n')
}

// 지도에서 닫힌 영역(스타일·상위 묶음) 아래 줄과 마우스를 올렸을 때의 설명
export function regionCount(kind, n) {
  return kind === 'style' ? `상위 묶음 ${n}개` : `묶음 ${n}개`
}
export function regionTitle(kind, r) {
  return `${r.name}\n${regionCount(kind, kind === 'style' ? r.parents.length : r.children.length)} · 누르면 펼쳐집니다`
}

export function clusterOption(c) {
  return `${c.name} (${c.size}종목 · ${volStepName(volStep(c.sigma))})`
}

export function memberTitle(m) {
  return [m.name, m.cap ? `시가총액 ${largeKrw(m.cap)}` : null, m.fit == null ? null : `대표성 ${m.fit.toFixed(2)}`, ROLE_NAMES[m.role],
    m.held ? '보유' : null].filter(Boolean).join(' · ')
}

// 트리의 members는 핵심 소속만(약한 소속 제외) 시가총액 순으로 최대 20개다(명세서 4.3)
export function membersNote(shown, size) {
  return size > shown ? `소속 ${size}종목 중 핵심 소속 ${shown}개를 시가총액 순으로 보여 줍니다` : null
}

// 명세서 5.2: 소속 종목을 골라 한 번에 담기. 수량은 '넣어 보기'처럼 빈칸으로 담는다
export const clusterAddPicked = (n) => (n ? `고른 ${n}개 포트폴리오에 담기` : '담을 종목을 고르세요')
export const CLUSTER_ADD_NOTE = '수량은 포트폴리오 화면에서 넣고 저장해야 반영됩니다.'

// 화면에 직접 쓰던 빈 상태·안내 문장(금지어 테스트가 함께 본다)
export const SCREEN_TEXT = {
  newsEmpty: '최근 뉴스가 없습니다.',
  clustersEmpty: '지금 보여 줄 묶음이 없습니다.',
  clustersNoneHeld: '내 종목이 든 묶음이 없습니다.',
  feedLead: '보유·즐겨찾기 종목과 최근에 열어 본 종목의 소식을 모았습니다.',
  portfolioLead: '보유 종목을 바꾸면 예상 변동성을 바로 다시 계산합니다. 저장해야 다음에도 남습니다.',
  pricesError: '차트 자료를 불러오지 못했습니다.',
  pricesEmpty: '최근 1년 일봉이 없습니다.',
  disclosuresError: '공시를 불러오지 못했습니다.',
  disclosuresEmpty: '최근 공시가 없습니다.',
  stocksEmpty: '조건에 맞는 종목이 없습니다. 시장·유형·업종·등급 조건을 바꿔 보세요.',
  watchEmpty: '조건에 맞는 즐겨찾기 종목이 없습니다. 종목 이름 옆 별을 누르면 즐겨찾기에 담깁니다.',
  scoreLegend: '위험 점수는 같은 시장 종목 안에서 매긴 0~100점이고, 막대는 가격 변동·하락·유동성·재무 세부 요인입니다.',
  myRiskShare: '내 포트폴리오 위험 기여',
  withEdits: '(저장 전 편집 포함)',
}
// 트리맵 칸 설명과 넓이 전환의 읽기용 이름
export const TREEMAP_TEXT = { cash: '현금', noScore: '점수 없음' }

// 즐겨찾기 별을 눌렀는데 서버가 이유 없이 실패했을 때(한도 초과처럼 이유가 있으면 서버 문장을 쓴다)
export const FAVORITE_ERROR = '즐겨찾기를 바꾸지 못했습니다. 잠시 뒤 다시 눌러 주세요.'

// 명세서 2장 event_type(자체 분류)의 화면 이름. 요약 문장(digest)과 피드 요약에 쓴다
export const EVENT_NAMES = {
  dilution: '희석성 공시',
  shelf: '증권 일괄신고',
  delisting_notice: '상장 유지 요건 통지',
  bankruptcy: '파산·회생',
  restatement: '재무제표 정정',
  auditor_change: '감사인 변경',
  late_filing: '보고서 제출 지연',
}
// SEC 공시 제목은 양식 코드(와 8-K의 항목 번호)뿐이라 무슨 문서인지 짧게 풀어 쓴다. 코드 목록은 us_sec.py FILING_FORMS와 같다
const SEC_FORMS = {
  '10-K': '연간 보고서', '10-Q': '분기 보고서', '8-K': '주요 사항 공시', '20-F': '외국 기업 연간 보고서', '40-F': '캐나다 기업 연간 보고서', '6-K': '외국 기업 수시 보고',
  'S-1': '증권 신고서', 'S-3': '증권 일괄신고서', 'S-3ASR': '증권 일괄신고서', 'F-1': '외국 기업 증권 신고서', 'F-3': '외국 기업 증권 일괄신고서',
  '424B1': '투자 설명서', '424B2': '투자 설명서', '424B3': '투자 설명서', '424B4': '투자 설명서', '424B5': '투자 설명서',
  'SC 13D': '지분 대량 보유 보고', 'NT 10-K': '연간 보고서 제출 지연 통지', 'NT 10-Q': '분기 보고서 제출 지연 통지', '25-NSE': '일부 증권 상장 종료 통지',
}
export function secFormText(market, title) {
  if (market !== 'us' || !title) return null
  // 'NT 10-K'·'SC 13D'는 두 낱말이고, '8-K 2.02,9.01'은 뒤가 항목 번호다
  const words = title.split(' ')
  return SEC_FORMS[words.slice(0, 2).join(' ')] ?? SEC_FORMS[words[0]] ?? null
}
const eventName = (t) => EVENT_NAMES[t] ?? '기타 주의 공시'
const md = (iso) => kstDate(iso).slice(5).replace('-', '/')

// 명세서 4.3 digest: 숫자를 옮긴 사실 문장만 쓴다(기사 내용을 해석하지 않는다). 뉴스 검색 서버가 꺼졌으면 null
// asOf는 건수 창의 끝(직전 01시). 그 뒤 매시 들어온 기사는 건수에 없어, 0건이어도 '없다'고만 쓰지 않고
// '최근 24시간' 대신 몇 시까지인지 쓴다: 매시 세는 AI 요약의 건수와 나란히 놓이면 서로 틀린 숫자로 보였다(0건과 288건)
export function newsDigestText(n, asOf) {
  if (!n) return null
  if (!n.count_7d) {
    if (n.latest_at && asOf && new Date(n.latest_at) > new Date(asOf)) return `${md(asOf)} 01시까지 7일 동안 기사가 없었고, 그 뒤 새 기사가 있습니다.`
    return n.latest_at ? `최근 7일 기사가 없습니다. 마지막 기사는 ${md(n.latest_at)}입니다.` : '받은 기사가 없습니다.'
  }
  const head = `${slotText(asOf)}까지 24시간 기사 ${n.count_24h}건, 7일 ${n.count_7d}건`
  return n.ratio != null ? `${head}으로 평소(직전 7일 하루 평균)의 ${n.ratio.toFixed(1)}배입니다.` : `${head}입니다.`
}

// 접힌 '뉴스' 제목 옆 한 줄. AI 요약이 센 건수가 있으면 펼쳤을 때 보이는 그 숫자를 그대로 쓴다
export function newsGist(digest, summary) {
  if (summary?.to && summary.count != null) return `${slotText(summary.to)}까지 24시간 기사 ${summary.count}건`
  return newsDigestText(digest?.news, digest?.as_of) ?? ''
}
// 위 건수 문장 옆의 풀이. 매시 세는 AI 요약과 창 끝이 다른 까닭을 밝힌다
export const DIGEST_BASIS = '평소와 견주는 건수는 하루 한 번 01시까지로 셉니다'

export function disclosureDigestText(d) {
  if (!d) return null
  if (!d.count) return `최근 ${d.days}일 공시가 없습니다.`
  const kinds = d.events.map((e) => `${eventName(e.event_type)} ${e.count}건`).join(', ')
  return `최근 ${d.days}일 공시 ${d.count}건${kinds ? `, 이 중 ${kinds}` : ''}입니다. 가장 최근은 ${md(d.latest.filed_at)} '${d.latest.title}'입니다.`
}

// 명세서 4.3 digest stories: 비슷한 제목끼리 묶은 이야기. 제목은 기사 원문 그대로 옮긴다
export const STORIES_TITLE = '최근 24시간 많이 다뤄진 이야기'
export const storyCountText = (n) => `같은 이야기 기사 ${n}건`
// 명세서 4.3 news-summary sources: AI 요약 아래 접어 둔 근거 기사 목록의 제목
export const aiSourcesLabel = (n) => `근거 기사 ${n}건`
// 피드는 내 종목 기사를 함께 묶어, 이야기마다 어느 종목 기사인지(많은 순 2개, 더 있으면 '등')를 붙인다
export const FEED_STORIES_TITLE = '내 종목 뉴스에서 많이 다뤄진 이야기 (최근 24시간)'
export function storyWhoText(st) {
  const names = st.symbols.slice(0, 2).map((x) => shortName(x.name ?? x.symbol, x.market)).join('·')
  return `${names}${st.symbols.length > 2 ? ' 등' : ''} · 기사 ${st.count}건`
}

// 명세서 4.3 news-summary. AI가 쓴 문장이라 기사 수·기사 창과 함께 원문 확인을 적는다
export const NEWS_SUMMARY_LOADING = '요약 만드는 중…'
// AI 요약(종목 요약·브리핑)은 매시 HH:20에 그 시각 정각까지 24시간으로 새로 만든다. 창 끝 'MM/DD HH시'
const slotText = (iso) => `${md(iso)} ${String(new Date(new Date(iso).getTime() + KST_MS).getUTCHours()).padStart(2, '0')}시`
// 요약이 없을 때도 칸을 남겨, 기능이 고장 난 것인지 요약할 거리가 없는 것인지 알 수 있게 한다
export function newsSummaryEmptyText(s) {
  // 피드의 '평소보다 많음'은 01시 기준이라, 이 건수가 몇 시까지인지 밝혀 서로 어긋나 보이지 않게 한다
  if (s?.reason === 'few_articles') return `${slotText(s.to)}까지 24시간 기사가 ${s.count}건이라 요약하지 않았습니다. ${s.min_count ?? 5}건 이상이면 요약합니다.`
  // 하루는 02시 KST부터라 0~2시에 상한에 걸리면 같은 날 02시에 다시 만든다('내일'이 아니다)
  if (s?.reason === 'daily_limit') return '오늘 만들 수 있는 요약을 다 써서 요약하지 않았습니다. 다음 02시 뒤에 다시 만듭니다.'
  return '지금은 요약을 만들 수 없습니다. 아래 기사 원문을 확인하세요.'
}
// 피드 AI 요약 칸(명세서 5.2 /feed). 종목 대시보드처럼 칸을 늘 두고 요약이 없으면 까닭을 쓴다
export const FEED_AI_TITLE = 'AI 뉴스 요약'
export const FEED_AI_LEAD = '기사가 평소보다 많은 내 종목만 요약합니다.'
export const FEED_AI_EMPTY = '기사가 평소보다 많은 내 종목이 없어 요약하지 않았습니다.'
export function newsSummarySourceText(s) {
  return `기사 ${s.count}건 기준 · ${slotText(s.to)}까지 24시간 · AI 요약, 원문을 확인하세요`
}

// 명세서 4.3 news-briefing: 시장 브리핑(첫 화면·피드 맨 위). 몇 시까지의 기사인지 밝힌다
// 창은 달력의 '오늘'이 아니라 매시 회차까지 24시간이다
export const BRIEFING_TITLE = '시장 뉴스 브리핑'
export function briefingEmptyText(s) {
  if (s?.reason === 'few_articles') {
    // 건수는 넘었는데 비슷한 제목끼리 묶인 이야기가 없으면 시장 흐름이라 할 것이 없다
    if (s.count >= (s.min_count ?? 20)) return '많이 다뤄진 이야기가 없어 요약하지 않았습니다.'
    return `${slotText(s.to)}까지 24시간 기사가 ${s.count}건이라 요약하지 않았습니다. ${s.min_count ?? 20}건 이상이면 요약합니다.`
  }
  if (s?.reason === 'daily_limit') return '오늘 만들 수 있는 요약을 다 써서 요약하지 않았습니다. 다음 02시 뒤에 다시 만듭니다.'
  return '지금은 브리핑을 만들 수 없습니다.'
}
// AI 요약(종목 요약·시장 브리핑)은 소식마다 '- '로 시작하는 한 줄이다. 모델이 머리표를 빼거나 '•'를 써도 줄 단위로 항목을 만든다
// 번호는 뒤에 공백이 올 때만 뗀다('2.5% 올랐다'의 숫자를 지우지 않게). '**강조**'의 별표도 머리표로 보지 않는다
export const summaryItems = (text) => (text ?? '').split('\n').map((l) => l.replace(/^\s*(?:[-•·]|\*(?!\*)|\d+[.)](?=\s))\s*/, '').trim()).filter(Boolean)
// AI 문장 속 '숫자+단위'를 갈라 화면이 굵게 짚게 한다. 문장은 서버 것 그대로이고 나누기만 한다.
// 기간(1개월·3년·1주일)은 핵심 수치가 아니라 뺀다
export const AI_SOURCE_BADGE = '출처'
// 숫자나 % 바로 뒤의 '-'는 범위(10-20%, 10%-20%)라 부호로 보지 않고, '5건설사'의 '건'은 단위가 아니다
const AI_NUMBER = /(?:(?<![\d%])[+\-−])?\d[\d,]*(?:\.\d+)?(?:(?:조|억|만)\s?\d[\d,]*(?:\.\d+)?)*\s?(?:조|억|만)?\s?(?:%p|%|원|달러|점|배|건(?!설)|개(?!월)|종목)/g
export function numberParts(text) {
  const parts = []
  let at = 0
  for (const m of (text ?? '').matchAll(AI_NUMBER)) {
    if (m.index > at) parts.push({ text: text.slice(at, m.index), num: false })
    parts.push({ text: m[0], num: true })
    at = m.index + m[0].length
  }
  if (at < (text ?? '').length) parts.push({ text: text.slice(at), num: false })
  return parts
}
// 기사가 많아 최신 3,000건에서 잘렸으면(capped) 24시간을 다 덮지 못하므로 그렇게 적는다
export const briefingSourceText = (s) =>
  `기사 ${s.count}건 기준 · ${slotText(s.to)}까지 ${s.capped ? '최근 기사(24시간 중 일부)' : '24시간'} · AI 요약, 원문을 확인하세요`

// 요약의 기준 시각. 뉴스 건수는 관심도와 같은 01시 회차까지 센다(명세서 4.4)
export const digestAsOfText = (iso) => `기사 건수 기준 ${md(iso)} 01시`

// 명세서 4.4 피드 summary. 내 종목이 없으면(대체 목록) 줄이 없다
export function feedSummaryLines(s) {
  if (!s) return []
  const lines = []
  if (s.busy.length) {
    lines.push(`기사가 평소보다 많은 종목: ${s.busy.map((r) => `${shortName(r.name ?? r.symbol, r.market)} ${r.ratio.toFixed(1)}배`).join(', ')} (${digestAsOfText(s.as_of)})`)
  }
  if (s.events.length) {
    lines.push(`최근 ${s.event_days}일 주의 공시: ${s.events.map((e) => `${shortName(e.name ?? e.symbol, e.market)} ${eventName(e.event_type)}(${md(e.filed_at)})`).join(', ')}`)
  }
  return lines
}

export const NOT_FOUND_TEXT = '주소가 바뀌었거나 없는 페이지입니다.'

// 종목 탭(명세서 5.2 /stocks, 5.4): 지도 배경 위 사이드바의 목록·종목 상세
export const STOCKS_TITLE = '종목'
export const PANE_WIDE = '표로 넓게'
export const PANE_NARROW = '좁게'
export const PANE_BACK = '목록'
export const SCOPES = [{ value: 'all', label: '전체' }, { value: 'mine', label: '내 종목' }, { value: 'fav', label: '즐겨찾기' }]
export const MINE_EMPTY = '포트폴리오에 담은 종목이 없습니다.'
export const PICKED_CLUSTER_NOTE = '이 묶음의 시가총액 상위 종목입니다. 지도의 빈 곳을 누르면 전체 목록으로 돌아갑니다.'
export const PICKED_REGION_NOTE = '이 묶음 안 하위 묶음마다 시가총액 상위 종목입니다. 하위 묶음 이름을 누르면 그 묶음만 봅니다.'
export const STAR_LEGEND = '고른 종목·묶음'
export const OFF_MAP_TITLE = '이 종목은 지도에 없습니다'

// 명세서 4.3 cluster_reason: 묶음이 없는 까닭. 가짜 별을 만들지 않고 지도가 지금 어디를 보이는지 함께 알린다.
// near: 같은 업종 묶음으로 다가갔는지
export function offMapText(reason, near = false) {
  if (reason === 'sector') return `같이 움직이는 묶음에 들지 못해 업종으로만 묶인 종목입니다. ${near ? '지도는 같은 업종 종목이 가장 많은 묶음을 보입니다.' : '지도는 전체 보기로 두었습니다.'}`
  if (reason === 'no_clusters') return CLUSTER_UNAVAILABLE
  return '시장 지수 ETF·채권·업종이 없는 종목은 종목 묶음에 넣지 않습니다. 지도는 전체 보기로 두었습니다.'
}

// AI 해설(명세서 4.3 commentary). 문장은 서버가 금지어를 거른 채 준다. 여기는 칸 이름과 문장이 없을 때의 까닭뿐이다
export const COMMENTARY_TITLE = 'AI 해설'
export const COMMENTARY_LOADING = '해설 만드는 중…'
export function commentaryEmptyText(c) {
  return c?.reason === 'no_score' ? '위험 점수가 없는 종목이라 해설을 만들지 않았습니다.' : '지금은 해설을 만들 수 없습니다. 아래 수치를 확인하세요.'
}
export function commentarySourceText(c) {
  return `위험 점수 ${c.as_of} 기준 · ${c.source === 'llm' ? 'AI가 쓴 글이니 아래 수치를 확인하세요' : '정해 둔 문장으로 만든 해설입니다'}`
}

// 접힌 칸 제목 옆 한 줄 요약(명세서 5.4). 펴지 않아도 그 칸의 값이 보이게 한다
export function factorsGist(score) {
  if (!score) return NOT_COMPUTED
  return BRANCHES.map((b) => `${b.short} ${score[b.key] == null ? '없음' : displayScore(score[b.key])}`).join(' · ')
}
export function levelGist(fund, isEtf) {
  if (isEtf) return 'ETF는 산출하지 않음'
  if (fund?.per == null) return NOT_COMPUTED
  return `PER ${fund.per.toFixed(1)}배${fund.pbr != null ? ` · PBR ${fund.pbr.toFixed(1)}배` : ''}`
}
export const businessGist = (fund) => (fund?.op_income_yoy != null ? opIncomeText(fund.op_income_yoy) : NOT_COMPUTED)

// '매월 샀다면' 한 줄 결과(명세서 5.4): 조건을 묻는 줄과 답하는 줄
export function dcaAskText({ start, mode, amount }) {
  return `${start}부터 매월 ${mode === 'share' ? '1주' : formatKrwKo(amount)}씩 샀다면`
}
export function dcaAnswerText({ final_krw, paid_krw, gain }) {
  return `평가액 ${formatKrwKo(final_krw)} / 지불액 ${formatKrwKo(paid_krw)} (${signedPct(gain)})`
}

// 포트폴리오 탭(명세서 5.3): AI 진단 요약, 알림 띠, 성과 보기의 저장본 안내. 진단 문장은 서버가 금지어를 거른 채 준다(4.6)
export const DIAGNOSIS_TITLE = 'AI 진단 요약'
export const DIAGNOSIS_LOADING = '진단 만드는 중…'
const DIAGNOSIS_EMPTY = {
  empty: '저장한 보유 종목이 없어 진단을 만들지 않았습니다.',
  invalid_holdings: '저장한 종목 가운데 지금 평가할 수 없는 것이 있어 진단을 만들지 못했습니다.',
}
export const diagnosisEmptyText = (reason) => DIAGNOSIS_EMPTY[reason] ?? '지금은 진단을 만들 수 없습니다. 화면의 수치를 확인하세요.'
export function diagnosisSourceText(d, dirty) {
  const dates = Object.entries(d.as_of ?? {}).map(([m, day]) => `${MARKET_NAMES[m]} ${day}`).join(' · ')
  return [dates ? `저장본 · ${dates} 기준` : '저장본 기준', d.source === 'llm' ? 'AI가 쓴 글이니 수치를 확인하세요' : '정해 둔 문장으로 만든 진단입니다',
    ...(dirty ? ['저장하지 않은 변경은 들어 있지 않습니다'] : [])].join(' · ')
}
export const SAVED_BASIS_SHORT = '성과는 저장본 기준으로 보입니다'
export const savedBasisText = (n) => `성과는 저장본 기준입니다. 저장하지 않은 변경 ${n}건은 수익률·차트에 들어 있지 않습니다.`
export const PF_ALERTS_NOTE = '이 포트폴리오의 점검일·급한 변화·시장 심리 전환만 보입니다. 가격·공시 알림은 종 아이콘에 있습니다.'
export const PF_ALERTS_NONE = '읽지 않은 포트폴리오 알림이 없습니다.'
export const olderAlertsText = (n, open) => (open ? '지난 알림 접기' : `지난 알림 ${n}건 보기`)
// 점검일·심리 전환은 조정안으로, 급한 변화(비율 이탈·거래정지)는 그 칸이 보이는 트리맵으로 간다
export const alertGoText = (type) => (type === 'urgent' ? '트리맵에서 보기' : '조정안 보기')
