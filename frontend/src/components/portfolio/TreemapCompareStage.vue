<script setup>
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { BUILDER_TEXT, moveText } from '../../copy.js'
import { useBuilderStore } from '../../stores/builder.js'
import HoldingsTreemap from './HoldingsTreemap.vue'

// 진단 비교(명세서 5.3 '처음 구성'): 내 구성 트리맵이 조정안으로 미끄러진 뒤 좌(내 구성)·우(고른 안)로 갈라진다.
// 휴대폰은 폭이 절반이면 글자가 들어가지 않아 한 번에 하나만 보인다
defineProps({ profileName: { type: String, required: true } })
const builder = useBuilderStore()

const MORPH_MS = 650
const phone = ref(false)
const side = ref('after')
const hover = ref(null)
const split = computed(() => builder.comparePhase === 'split')
// 한 장일 때 보이는 구성: 갈라지기 전에는 조정안으로 바뀌는 모습, 휴대폰은 고른 쪽
const moved = ref(builder.comparePhase === 'split')
const single = computed(() => {
  if (split.value) return side.value === 'before' ? builder.beforeResult : builder.activeResult
  return moved.value ? builder.activeResult : builder.beforeResult
})
const singleTitle = computed(() => (split.value ? (side.value === 'before' ? BUILDER_TEXT.mine : builder.choiceName) : BUILDER_TEXT.morphing))
const hoverLine = computed(() => {
  const m = hover.value && builder.moves.find((x) => x.key === hover.value)
  return m ? moveText(m) : BUILDER_TEXT.hoverHint
})

let timers = []
const media = window.matchMedia('(max-width: 48rem)')
const measure = () => { phone.value = media.matches }
onMounted(() => {
  measure()
  media.addEventListener('change', measure)
  if (split.value) return
  if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
    builder.comparePhase = 'split'
    return
  }
  // 처음 구성을 한 번 그린 뒤 값을 바꿔야 칸이 미끄러진다
  timers = [setTimeout(() => { moved.value = true }, 120), setTimeout(() => { builder.comparePhase = 'split' }, 120 + MORPH_MS)]
})
onBeforeUnmount(() => {
  media.removeEventListener('change', measure)
  timers.forEach(clearTimeout)
  // 미끄러지는 중에 떠났다 돌아오면 바로 비교를 보인다
  if (builder.comparePhase === 'morphing') builder.comparePhase = 'split'
})
</script>

<template>
  <div class="compare" :aria-busy="!split">
    <div v-if="split && phone" v-slide class="seg" role="group" aria-label="볼 구성">
      <button type="button" :aria-pressed="side === 'before'" @click="side = 'before'">{{ BUILDER_TEXT.mine }}</button>
      <button type="button" :aria-pressed="side === 'after'" @click="side = 'after'">{{ builder.choiceName }}</button>
    </div>
    <div v-if="split && !phone" class="two">
      <div class="from-right">
        <HoldingsTreemap embedded fill :reserve="380" :title="BUILDER_TEXT.mine" :result="builder.beforeResult" :profile-name="profileName" :highlight="hover" @hover="hover = $event" />
      </div>
      <div class="from-left">
        <HoldingsTreemap embedded fill :reserve="380" :title="builder.choiceName" :result="builder.activeResult" :profile-name="profileName" :highlight="hover" @hover="hover = $event" />
      </div>
    </div>
    <HoldingsTreemap v-else embedded fill :reserve="380" :title="singleTitle" :result="single" :profile-name="profileName" />
    <p v-if="split && !phone" class="caption line" aria-live="polite">{{ hoverLine }}</p>
  </div>
</template>

<style scoped>
.compare { display: flex; flex-direction: column; gap: var(--space-2); }
.two { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 1.5rem; }
.line { margin: 0; min-height: 1.25rem; }
.seg { align-self: flex-start; }
.seg button { min-height: 2.75rem; }
/* 한 장이 가운데에서 좌우로 갈라져 나오는 것처럼 보인다(명세서 5.5의 예외) */
/* 가운데에서 두 장이 겹치는 앞부분은 투명하게 두어 글자가 포개져 보이지 않게 한다 */
@keyframes part { from { opacity: 0; transform: translateX(var(--from)); } 55% { opacity: 0; } to { opacity: 1; transform: none; } }
.from-right, .from-left { min-width: 0; animation: part 400ms ease-out; }
.from-right { --from: 22%; }
.from-left { --from: -22%; }
@media (prefers-reduced-motion: reduce) { .from-right, .from-left { animation: none; } }
</style>
