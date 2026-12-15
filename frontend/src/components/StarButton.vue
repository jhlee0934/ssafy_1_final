<script setup>
import { computed, ref, watch } from 'vue'
import { useAuthStore } from '../stores/auth.js'
import { useFavoritesStore } from '../stores/favorites.js'

// 종목 즐겨찾기 별(목록 행·종목 화면 머리). 빈 별을 누르면 바로 담기고 색이 찬다.
// 로그인하지 않았으면 누를 때 need-login을 보내고, 부르는 쪽(종목 화면)이 로그인 화면으로 보낸다. 목록은 로그인했을 때만 별을 그린다
const props = defineProps({
  market: { type: String, required: true },
  symbol: { type: String, required: true },
  name: { type: String, default: '' },
})
const emit = defineEmits(['need-login'])
const auth = useAuthStore()
const fav = useFavoritesStore()
// 별이 여럿이어도 스토어가 한 번만 받는다
watch(() => auth.user?.email, (email) => { if (email) fav.load() }, { immediate: true })
const on = computed(() => fav.has(props.market, props.symbol))
// 스크린리더 이름은 고정하고 담김 여부는 aria-pressed로만 알린다('해제, 눌림'처럼 겹쳐 읽히지 않게). 툴팁은 할 일을 보여 준다
const label = computed(() => `${props.name || props.symbol} 즐겨찾기`)
const tip = computed(() => `${label.value}${on.value ? ' 해제' : '에 추가'}`)
// 누를 때마다 애니메이션을 처음부터 다시 돌리려고 키를 바꾼다(같은 클래스를 다시 붙이면 브라우저가 다시 돌리지 않는다)
const pop = ref(0)

function press() {
  if (!auth.user) return emit('need-login')
  pop.value += 1
  fav.toggle(props.market, props.symbol)
}
</script>

<template>
  <button type="button" class="star" :class="{ on }" :aria-pressed="on" :aria-label="label" :title="tip" @click.stop.prevent="press">
    <svg :key="pop" :class="{ pop: pop > 0 }" viewBox="0 0 24 24" width="20" height="20" aria-hidden="true">
      <path d="M12 2.8l2.84 5.76 6.36.92-4.6 4.49 1.08 6.33L12 17.31l-5.68 2.99 1.08-6.33-4.6-4.49 6.36-.92z" />
    </svg>
  </button>
</template>

<style scoped>
.star { display: inline-flex; align-items: center; justify-content: center; width: 2rem; height: 2rem; padding: 0; border: 0; background: none; cursor: pointer; color: var(--text-muted); flex: none; }
.star:hover { color: var(--star); }
path { fill: transparent; stroke: currentColor; stroke-width: 1.6; stroke-linejoin: round; transition: fill 150ms, color 150ms; }
.on { color: var(--star); }
.on path { fill: var(--star); }
/* 누를 때 한 번 커졌다 돌아온다(사용자 요청 2026-12-15, 명세서 5.5의 움직임 예외) */
.pop { animation: star-pop 320ms cubic-bezier(0.34, 1.56, 0.64, 1); }
@keyframes star-pop {
  0% { transform: scale(1); }
  40% { transform: scale(1.35); }
  100% { transform: scale(1); }
}
/* 명세서 5.5: 휴대폰 너비에서 누르는 것은 44px 이상 */
@media (max-width: 48rem) {
  .star { width: 2.75rem; height: 2.75rem; }
}
@media (prefers-reduced-motion: reduce) {
  .pop { animation: none; }
}
</style>
