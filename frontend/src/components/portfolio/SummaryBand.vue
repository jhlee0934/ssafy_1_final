<script setup>
import { computed } from 'vue'
import {
  HERO_LOSS_LABEL, HERO_LOSS_NOTE, checkPlaces, formatDiff, formatKrwKo, formatPct,
} from '../../copy.js'
import CheckMark from '../CheckMark.vue'
import Num from '../Num.vue'
import Term from '../Term.vue'
import { useAuthStore } from '../../stores/auth.js'
import { useTween } from '../../tween.js'

// 명세서 5.3의 3번. 주인공 숫자는 월간 예상 최대 손실 하나이고, 바로 옆에 예상 변동성과 목표 변동성을 작게 붙인다.
// 월간 손실은 예상 변동성을 한 달·95%로 줄여 원화로 바꾼 값이라 같은 위험을 두 단위로 보인다(사용자 피드백 2026-12-21).
// 목표를 넘으면 예상 변동성 옆 느낌표가 점검 항목을 보여 준다.
// 평가액 범위·분산 지표·기준일은 '자세한 위험 분석'(RiskDetails)으로 접었다(설계 2026-12-20).
// saved(직전 저장 상태의 평가)와의 차이는 색이 아니라 부호와 숫자로 쓴다
const props = defineProps({
  result: { type: Object, required: true },
  saved: { type: Object, default: null },
  profileName: { type: String, required: true },
  // 성과 보기: 그 화면의 주인공 숫자는 수익률이라 여기는 한 단계 작게 쓴다
  compact: { type: Boolean, default: false },
})

// 맨 위 줄은 내 투자 성향과 평가액을 크게 보인다. 성향 글자색은 성향마다 다르다(사용자 피드백 2026-12-21)
const auth = useAuthStore()
const profileClass = computed(() => `profile-${auth.user?.risk_profile ?? 'neutral'}`)
const none = { sign: '', text: '' }
const diff = (get, kind) => (props.saved ? formatDiff(get(props.result) - get(props.saved), kind) : none)
const lossDiff = computed(() => diff((x) => x.monthly_loss_krw, 'krw'))
const lossShare = computed(() => (props.result.total_krw > 0 ? props.result.monthly_loss_krw / props.result.total_krw : 0))

const target = computed(() => props.result.profile.target_sigma)
const sigmaChecks = computed(() => checkPlaces(props.result, props.profileName).sigma)
const sigmaDiff = computed(() => diff((x) => x.sigma_p, 'pct'))
const totalNow = useTween(() => props.result.total_krw)
const lossNow = useTween(() => props.result.monthly_loss_krw)
const sigmaNow = useTween(() => props.result.sigma_p)
</script>

<template>
  <section class="summary" :class="{ compact }" aria-labelledby="hero-title">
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
    <h2 id="hero-title" class="hero-label"><Term k="monthly_loss">{{ HERO_LOSS_LABEL }}</Term></h2>
    <div class="hero-row">
      <p class="hero"><Num :text="formatKrwKo(Math.round(lossNow))" /></p>
      <dl class="side">
        <div>
          <dt><Term k="portfolio_sigma">예상 변동성</Term>(연)</dt>
          <dd><CheckMark :items="sigmaChecks" /><Num :text="formatPct(sigmaNow)" /></dd>
        </div>
        <div>
          <dt>목표(<RouterLink to="/me" class="link">{{ profileName }}</RouterLink>)</dt>
          <dd>{{ formatPct(target) }}</dd>
        </div>
      </dl>
    </div>
    <p class="caption">
      평가액의 {{ formatPct(lossShare) }} · {{ HERO_LOSS_NOTE }}
      <span v-if="lossDiff.text">· 직전 저장보다 {{ lossDiff.sign }}{{ lossDiff.text }}</span>
      <span v-if="sigmaDiff.text">· 예상 변동성 직전 저장보다 {{ sigmaDiff.sign }}{{ sigmaDiff.text }}</span>
    </p>
  </section>
</template>

<style scoped>
.summary { display: flex; flex-direction: column; gap: var(--space-1); padding-bottom: 1.75rem; border-bottom: 1px solid var(--ink); }
.big { display: flex; flex-wrap: wrap; gap: var(--space-2) 2.5rem; margin: 0 0 var(--space-3); }
.big > div { display: flex; flex-direction: column; gap: 0.125rem; }
.big dd { font-size: var(--fs-lg); font-weight: 700; line-height: 1.1; letter-spacing: -0.03em; }
.compact { padding-bottom: var(--space-4); }
.compact .big { margin-bottom: var(--space-2); }
.compact .big dd, .compact .hero-row .hero { font-size: var(--fs-h1); }
.compact .hero :deep(.unit) { font-size: var(--fs-sm); }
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
dt { color: var(--text-muted); }
dd { margin: 0; display: inline-flex; align-items: center; gap: 0.25rem; font-weight: 600; white-space: nowrap; }
</style>
