<script setup>
import { onBeforeUnmount, ref, useId } from 'vue'

// 종목 상세·적립식 폴드(명세서 5.4): grid-template-rows(0fr → 1fr)와 투명도로 부드럽게 펼치고 접는다.
// 움직임 줄이기 설정이면 즉시 바뀐다
defineProps({
  framed: { type: Boolean, default: false },
})
const emit = defineEmits(['toggle'])

const open = ref(false)
// 펼치는 동안만 내용을 자른다. 다 펼친 뒤에도 자르면 아래로 뜨는 용어 풀이(Term)가 칸 끝에서 잘린다.
// 움직임 줄이기 설정에서는 transitionend가 오지 않아 시간으로 푼다
const UNFOLD_MS = 260
const settled = ref(false)
let timer = 0
onBeforeUnmount(() => clearTimeout(timer))
const panelId = useId()

function toggle() {
  open.value = !open.value
  settled.value = false
  clearTimeout(timer)
  if (open.value) timer = setTimeout(() => { settled.value = true }, UNFOLD_MS)
  emit('toggle', open.value)
}
</script>

<template>
  <div class="sfold" :class="{ open, framed, settled }">
    <button type="button" class="sfold-head" :aria-expanded="open" :aria-controls="panelId" @click="toggle">
      <svg class="chev" viewBox="0 0 12 12" width="12" height="12" aria-hidden="true">
        <path d="M4 2.5L8 6L4 9.5" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" />
      </svg>
      <span class="sfold-summary"><slot name="summary" /></span>
    </button>
    <div :id="panelId" class="sfold-clip" :aria-hidden="!open">
      <div class="sfold-inner" :inert="!open">
        <slot />
      </div>
    </div>
  </div>
</template>

<style scoped>
.sfold { border-top: 1px solid var(--border); }
.sfold.framed { border: 1px solid var(--border); padding: 0 0.75rem; }
.sfold-head {
  display: flex; align-items: flex-start; gap: 0.5rem; width: 100%; padding: 0.625rem 0;
  border: 0; background: none; color: var(--text); font: inherit; text-align: left; cursor: pointer;
}
.chev {
  flex: none; margin-top: 0.3rem; color: var(--text-muted);
  transition: transform 240ms cubic-bezier(0.22, 1, 0.36, 1), color 150ms;
}
.sfold-head:hover .chev { color: var(--text); }
.sfold.open .chev { transform: rotate(90deg); color: var(--accent); }
.sfold-summary { flex: 1; min-width: 0; }

.sfold-clip {
  display: grid; grid-template-rows: 0fr; opacity: 0;
  transition: grid-template-rows 260ms cubic-bezier(0.22, 1, 0.36, 1), opacity 200ms ease;
}
.sfold.open .sfold-clip { grid-template-rows: 1fr; opacity: 1; }
.sfold-inner { overflow: hidden; min-width: 0; min-height: 0; }
.sfold.settled .sfold-inner { overflow: visible; }

@media (max-width: 48rem) {
  .sfold-head { min-height: 2.75rem; }
}
@media (prefers-reduced-motion: reduce) {
  .chev, .sfold-clip { transition: none; }
}
</style>
