<script setup>
import { computed } from 'vue'
import {
  HERO_LOSS_LABEL, checkPlaces, formatDiff, formatKrwKo, formatPct, heroLossNote,
} from '../../copy.js'
import CheckMark from '../CheckMark.vue'
import Num from '../Num.vue'
import Term from '../Term.vue'
import { useAuthStore } from '../../stores/auth.js'
import { useTween } from '../../tween.js'

// 명세서 5.3의 3번. 주인공 숫자는 손실이 난 달의 평균 손실 하나이고, 바로 옆에 예상 변동성과 목표 변동성을 작게 붙인다.
// 월간 손실은 예상 변동성을 한 달로 줄여 원화로 바꾼 값이라 같은 위험을 두 단위로 보인다(사용자 피드백 2026-12-21).
// 목표를 넘으면 예상 변동성 옆 느낌표가 점검 항목을 보여 준다.
// 평가액 범위·분산 지표·기준일은 '자세한 위험 분석'(RiskDetails)으로 접었다(설계 2026-12-20).
// saved(직전 저장 상태의 평가)와의 차이는 색이 아니라 부호와 숫자로 쓴다
const props = defineProps({
  result: { type: Object, required: true },
  saved: { type: Object, default: null },
  // 조정안을 켠 동안 트리맵과 같은 조정 뒤 값(조정안 응답의 after)을 보인다. 총액은 그대로다
  after: { type: Object, default: null },
  profileName: { type: String, required: true },
})

// 맨 위 줄은 내 투자 성향과 평가액을 크게 보인다. 성향 글자색은 성향마다 다르다(사용자 피드백 2026-12-21)
const auth = useAuthStore()
const profileClass = computed(() => `profile-${auth.user?.risk_profile ?? 'neutral'}`)
const shown = computed(() => (props.after ? { ...props.result, ...props.after } : props.result))
const basis = computed(() => (props.after ? props.result : props.saved))
const none = { sign: '', text: '' }
const diff = (get, kind) => (basis.value ? formatDiff(get(shown.value) - get(basis.value), kind) : none)
const lossDiff = computed(() => diff((x) => x.monthly_avg_loss_krw, 'krw'))
const lossShare = computed(() => (shown.value.total_krw > 0 ? shown.value.monthly_avg_loss_krw / shown.value.total_krw : 0))

const target = computed(() => props.result.profile.target_sigma)
// 조정 뒤 남는 점검 항목은 조정안 상세에 있다(트리맵과 같다)
const sigmaChecks = computed(() => (props.after ? [] : checkPlaces(props.result, props.profileName).sigma))
const sigmaDiff = computed(() => diff((x) => x.sigma_p, 'pct'))
const totalNow = useTween(() => props.result.total_krw)
const lossNow = useTween(() => shown.value.monthly_avg_loss_krw)
const sigmaNow = useTween(() => shown.value.sigma_p)
</script>

<template>
  <section class="summary" aria-labelledby="hero-title">
    <dl class="big">
      <div>
        <dt>내 투자 성향</dt>
        <dd><RouterLink to="/me" class="profile" :class="profileClass">{{ profileName }}</RouterLink></dd>
      </div>
      <div>
        <dt>평가액</dt>
        <dd><Num :text="formatKrwKo(Math.round(totalNow))" /></dd>
      </div>
    </dl>
    <h2 id="hero-title" class="hero-label"><Term k="monthly_loss">{{ HERO_LOSS_LABEL }}</Term><span v-if="after"> · 조정안대로 바꾼 뒤</span></h2>
    <div class="hero-row">
      <p class="hero"><Num :text="formatKrwKo(Math.round(lossNow))" /></p>
      <dl class="side">
        <div>
          <dt><Term k="portfolio_sigma" class="sigma">예상 변동성</Term>(연)</dt>
          <dd><CheckMark :items="sigmaChecks" /><Num :text="formatPct(sigmaNow)" /></dd>
        </div>
        <div>
          <dt>목표(<RouterLink to="/me" class="link">{{ profileName }}</RouterLink>)</dt>
          <dd>{{ formatPct(target) }}</dd>
        </div>
      </dl>
    </div>
    <p class="caption">
      평가액의 {{ formatPct(lossShare) }}{{ heroLossNote(shown.monthly_loss_krw) }}
      <span v-if="lossDiff.text">· {{ after ? '지금' : '직전 저장' }}보다 {{ lossDiff.sign }}{{ lossDiff.text }}</span>
      <span v-if="sigmaDiff.text">· 예상 변동성 {{ after ? '지금' : '직전 저장' }}보다 {{ sigmaDiff.sign }}{{ sigmaDiff.text }}</span>
    </p>
  </section>
</template>

<style scoped>
.summary { display: flex; flex-direction: column; gap: var(--space-1); padding-bottom: 1.75rem; border-bottom: 1px solid var(--ink); }
.big { display: flex; flex-wrap: wrap; gap: var(--space-2) 2.5rem; margin: 0 0 var(--space-3); }
.big > div { display: flex; flex-direction: column; gap: 0.125rem; }
.big dd { font-size: var(--fs-lg); font-weight: 700; line-height: 1.1; letter-spacing: -0.03em; }
.profile { text-decoration: none; }
.profile:hover { text-decoration: underline; }
.profile-stable { color: var(--profile-stable); }
.profile-neutral { color: var(--profile-neutral); }
.profile-aggressive { color: var(--profile-aggressive); }
.hero-row { display: flex; flex-wrap: wrap; align-items: baseline; gap: var(--space-2) var(--space-4); }
.hero-row .hero { margin: 0; letter-spacing: -0.03em; }
/* 주인공 숫자 옆의 작은 두 값 */
.side { display: flex; flex-wrap: wrap; gap: var(--space-1) var(--space-3); margin: 0; font-size: var(--fs-sm); }
.side > div { display: inline-flex; align-items: center; gap: 0.25rem; }
/* 풀이를 낱말 바로 아래에 띄우면 '평가액의 n%' 줄을 덮어, 요약 칸의 글 아래(가로 자리는 낱말 그대로)에 띄운다 */
.summary { position: relative; }
.sigma { position: static; }
.sigma :deep(.tip) { left: auto; top: calc(100% - 1.5rem); margin-left: -4rem; }
dt { color: var(--text-muted); }
dd { margin: 0; display: inline-flex; align-items: center; gap: 0.25rem; font-weight: 600; white-space: nowrap; }
</style>
