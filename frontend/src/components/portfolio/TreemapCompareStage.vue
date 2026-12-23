<script setup>
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { BUILDER_TEXT } from '../../copy.js'
import HoldingsTreemap from './HoldingsTreemap.vue'

// 두 구성 비교(명세서 5.3 '진단 비교'와 '조정안 보기'): 내 구성(before) 트리맵이 바꾼 안(after)으로 미끄러진 뒤 좌우로 갈라진다.
// 휴대폰은 폭이 절반이면 글자가 들어가지 않아 한 번에 하나만 보인다
// split: 이미 갈라졌는지. lineOf(key): 마우스를 올린 칸(없으면 null)의 안내 한 줄. draft: 있으면 바꾼 안의 칸만 끌 수 있다(HoldingsTreemap)
const props = defineProps({
  profileName: { type: String, required: true }, before: { type: Object, required: true }, after: { type: Object, required: true },
  beforeName: { type: String, required: true }, afterName: { type: String, required: true }, lineOf: { type: Function, required: true },
  split: { type: Boolean, required: true }, draft: { type: Object, default: null }, reserve: { type: Number, default: 380 },
})
const emit = defineEmits(['split', 'resize', 'discard'])

const MORPH_MS = 650
const phone = ref(false)
const side = ref('after')
const hover = ref(null)
// 한 장일 때 보이는 구성: 갈라지기 전에는 바꾼 안으로 바뀌는 모습, 휴대폰은 고른 쪽
const moved = ref(props.split)
// 이미 갈라진 채로 다시 열리면(성과를 보고 돌아옴) 갈라지는 움직임을 되풀이하지 않는다
const parting = !props.split
const showAfter = computed(() => (props.split ? side.value === 'after' : moved.value))
const singleTitle = computed(() => (props.split ? (side.value === 'before' ? props.beforeName : props.afterName) : BUILDER_TEXT.morphing))

let timers = []
const media = window.matchMedia('(max-width: 48rem)')
const measure = () => { phone.value = media.matches }
onMounted(() => {
  measure()
  media.addEventListener('change', measure)
  if (props.split) return
  if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
    emit('split')
    return
  }
  // 처음 구성을 한 번 그린 뒤 값을 바꿔야 칸이 미끄러진다
  timers = [setTimeout(() => { moved.value = true }, 120), setTimeout(() => emit('split'), 120 + MORPH_MS)]
})
onBeforeUnmount(() => {
  media.removeEventListener('change', measure)
  timers.forEach(clearTimeout)
  // 미끄러지는 중에 떠났다 돌아오면 바로 비교를 보인다
  if (!props.split) emit('split')
})
</script>

<template>
  <div class="compare" :aria-busy="!split">
    <div v-if="split && phone" v-slide class="seg" role="group" aria-label="볼 구성">
      <button type="button" :aria-pressed="side === 'before'" @click="side = 'before'">{{ beforeName }}</button>
      <button type="button" :aria-pressed="side === 'after'" @click="side = 'after'">{{ afterName }}</button>
    </div>
    <div v-if="split && !phone" class="two" :class="{ parting }">
      <div class="from-right">
        <HoldingsTreemap embedded fill :reserve="reserve" :title="beforeName" :result="before" :profile-name="profileName" :highlight="hover" @hover="hover = $event" />
      </div>
      <div class="from-left">
        <HoldingsTreemap embedded fill :reserve="reserve" :title="afterName" :result="after" :draft="draft" :profile-name="profileName" :highlight="hover"
          @hover="hover = $event" @resize="emit('resize', $event)" @discard="emit('discard', $event)" />
      </div>
    </div>
    <HoldingsTreemap v-else embedded fill :reserve="reserve" :title="singleTitle" :result="showAfter ? after : before" :draft="split && showAfter ? draft : null" :profile-name="profileName"
      @resize="emit('resize', $event)" @discard="emit('discard', $event)" />
    <p v-if="split && !phone" class="caption line" aria-live="polite">{{ lineOf(hover) }}</p>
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
.two > * { min-width: 0; }
.parting > * { animation: part 400ms ease-out; }
.from-right { --from: 22%; }
.from-left { --from: -22%; }
@media (prefers-reduced-motion: reduce) { .parting > * { animation: none; } }
</style>
