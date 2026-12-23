<script setup>
import { computed } from 'vue'
import { VOL_STATE_TITLE, formatPct, volState } from '../../copy.js'
import { GAUGE_LIMIT, gaugeFill } from '../../performance.js'

// 변동성 관리 상태(명세서 5.2): 고른 기간의 실현 변동성이 투자성향 목표(target_sigma)의 어디쯤인지 막대 하나로 보인다
const props = defineProps({
  volatility: { type: Number, required: true },
  target: { type: Number, required: true },
  profileName: { type: String, required: true },
})
const state = computed(() => volState(props.volatility, props.target, props.profileName))
</script>

<template>
  <section class="vol" aria-labelledby="vol-title">
    <h2 id="vol-title">{{ VOL_STATE_TITLE }}</h2>
    <p class="row"><span>{{ profileName }} 목표 기준 대비</span><strong :class="{ over: state.over }">{{ state.label }}</strong></p>
    <div class="track" role="img" :aria-label="`실현 변동성 ${formatPct(volatility)}, ${profileName} 목표 ${formatPct(target)}`">
      <span class="fill" :style="{ width: `${gaugeFill(volatility, target)}%` }"></span>
      <span class="limit" :style="{ left: `${GAUGE_LIMIT}%` }"></span>
    </div>
    <p class="caption">{{ state.note }}</p>
  </section>
</template>

<style scoped>
.vol { display: flex; flex-direction: column; gap: 0.75rem; padding-top: 1.25rem; border-top: 1px solid var(--border); }
.vol h2, .row { margin: 0; }
.row { display: flex; justify-content: space-between; align-items: baseline; gap: var(--space-2); font-size: var(--fs-sm); color: var(--text-muted); }
.row strong { font-weight: 600; color: var(--profile-stable); }
.row .over { color: var(--profile-neutral); }
.track { position: relative; height: 0.5rem; background: var(--track); }
.fill { display: block; height: 100%; background: var(--accent); }
.limit { position: absolute; top: -4px; bottom: -4px; width: 2px; background: var(--profile-neutral); }
</style>
