import { onScopeDispose, ref, watch } from 'vue'

// 값이 바뀌면 앞 값에서 새 값으로 짧게 이어 보인다(수량을 고치거나 조정안을 켤 때 얼마나 움직였는지 보이게).
// 움직임 줄이기 설정이거나 창이 가려져 있으면(requestAnimationFrame이 멈춘다) 바로 새 값으로 둔다
const MS = 320
export const tweenAt = (from, to, t) => (t >= 1 ? to : from + (to - from) * (1 - (1 - t) ** 3))

export function useTween(get) {
  const shown = ref(get())
  let frame = 0
  watch(get, (to) => {
    cancelAnimationFrame(frame)
    const from = shown.value
    if (!Number.isFinite(from) || !Number.isFinite(to) || document.hidden || window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
      shown.value = to
      return
    }
    const start = performance.now()
    const step = (now) => {
      const t = Math.max(0, now - start) / MS
      shown.value = tweenAt(from, to, t)
      if (t < 1) frame = requestAnimationFrame(step)
    }
    frame = requestAnimationFrame(step)
  })
  onScopeDispose(() => cancelAnimationFrame(frame))
  return shown
}
