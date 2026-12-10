import { onUnmounted, ref } from 'vue'

// 화면을 열어 둔 동안 '방금'·'n분 전'이 그대로 굳지 않게 1분마다 지금 시각을 바꾼다(피드·알림 내역의 timeText)
export function useNow() {
  const now = ref(new Date())
  const timer = setInterval(() => { now.value = new Date() }, 60000)
  onUnmounted(() => clearInterval(timer))
  return now
}
