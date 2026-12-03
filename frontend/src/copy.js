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
