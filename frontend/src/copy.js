// 화면 문장 틀은 이 파일 한 곳에 모은다(명세서 5.5). 판정어를 쓰지 않는다: copy.test.js가 검사한다

export const GRADE_NAMES = ['매우 낮음', '낮음', '보통', '높음', '매우 높음']

// 명세서 3.2: 20점 단위 5등급, 경계값은 위 등급(20.0은 낮음). 100은 범위 밖으로 넘지 않게 5에 묶는다
export function gradeOf(score) {
  if (score === null || score === undefined || Number.isNaN(score)) return null
  return Math.min(5, Math.floor(score / 20) + 1)
}

export function gradeName(score) {
  const g = gradeOf(score)
  return g === null ? null : GRADE_NAMES[g - 1]
}

export function formatKrw(n) {
  return `${Math.round(n).toLocaleString('ko-KR')}원`
}

// 비율(0.152)을 받아 소수 첫째 자리 퍼센트로 쓴다
export function formatPct(ratio) {
  return `${(ratio * 100).toFixed(1)}%`
}

export const DISCLAIMER = '투자 권유가 아닌 참고용 정보이며, 과거 데이터 기준 예측은 실제와 다를 수 있습니다.'
export const FALLBACK_NOTE = '데이터가 부족해 시장 평균으로 계산'

// 명세서 3.6의 투자성향. 목표 변동성은 backend risk/profiles.py와 같은 값이다
export const PROFILES = [
  { value: 'stable', name: '안정형', target: 0.08, desc: '1년 동안 평가액이 오르내리는 폭을 8% 안팎으로 맞추려는 성향입니다.' },
  { value: 'neutral', name: '중립형', target: 0.14, desc: '1년 동안 평가액이 오르내리는 폭을 14% 안팎까지 받아들이는 성향입니다.' },
  { value: 'aggressive', name: '공격형', target: 0.22, desc: '1년 동안 평가액이 오르내리는 폭을 22% 안팎까지 받아들이는 성향입니다.' },
]

// 명세서 3.5의 대체 묶음 asset-<asset_class>는 이름이 없어 화면이 붙인다
export const GROUP_NAMES = { equity: '주식 ETF', bond: '채권', commodity: '원자재', cash: '현금', other: '기타' }

export function groupName(cluster) {
  if (cluster.name) return cluster.name
  return GROUP_NAMES[cluster.cluster_id.replace(/^asset-/, '')] ?? GROUP_NAMES.other
}

export function assetLabel(asset) {
  if (asset.cash_currency) return asset.cash_currency === 'KRW' ? '원화 현금' : '달러 현금'
  return asset.name || asset.symbol
}

const sameAsset = (w) => (a) => (w.cash_currency ? a.cash_currency === w.cash_currency : a.market === w.market && a.symbol === w.symbol)

// evaluate의 warnings를 문장으로(명세서 5.3). 이름 뒤 조사가 받침에 따라 달라지지 않게 '한 자산이', '묶음이'로 받는다
export function warningText(w, result, profileName) {
  const p = result.profile
  if (w.type === 'sigma_over_target') {
    return `포트폴리오 위험도 ${formatPct(result.sigma_p)}가 ${profileName} 기준 ${formatPct(p.target_sigma)}를 넘습니다`
  }
  if (w.type === 'asset_over_limit') {
    const a = result.assets.find(sameAsset(w))
    return `'${assetLabel(a)}' 한 자산이 전체 위험의 ${formatPct(a.risk_share)}를 만듭니다(기준 ${formatPct(p.asset_limit)})`
  }
  const c = result.clusters.find((x) => x.cluster_id === w.cluster_id)
  return `'${groupName(c)}' 묶음이 전체 위험의 ${formatPct(c.risk_share)}를 만듭니다(기준 ${formatPct(p.cluster_limit)})`
}

// 명세서 3.7: 안전 분류인데 예측 변동성이 10%를 넘으면 붙인다(판정어 '안전'을 쓰지 않는다)
export const SAFE_HIGH_VOL_NOTE = '변동성이 낮은 편으로 분류된 자산인데 예측 변동성이 10%를 넘습니다'

export function monthlyLossText(krw) {
  return `95% 확률로 한 달 손실 ${formatKrw(krw)} 이내`
}

// 직전 저장과의 차이(명세서 5.3). 표시 자릿수로 0이 되면 생략한다
export function formatDiff(delta, kind) {
  const abs = Math.abs(delta)
  const text = kind === 'krw' ? (Math.round(abs) === 0 ? '' : formatKrw(abs))
    : kind === 'pct' ? ((abs * 100).toFixed(1) === '0.0' ? '' : `${(abs * 100).toFixed(1)}%p`)
      : (abs.toFixed(2) === '0.00' ? '' : abs.toFixed(2))
  if (text === '') return { arrow: '', text: '' }
  return { arrow: delta > 0 ? '▲' : '▼', text }
}
