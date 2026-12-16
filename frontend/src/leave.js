import { ref } from 'vue'
import { SAVE_BLOCKED } from './copy.js'

// 저장하지 않은 변경을 두고 나갈 때 묻는 창(명세서 5.3). window.confirm은 버튼이 둘뿐이라 '저장'을 고를 수 없다.
// 화면 이동(라우터)과 포트폴리오 바꾸기가 같은 창을 쓰도록 모듈 하나에 둔다. LeaveDialog.vue가 그린다
export const leavePrompt = ref(null)

export function askLeave() {
  // 창이 떠 있는 동안 브라우저 뒤로 가기로 또 물으면 앞의 질문은 취소로 끝낸다(안 그러면 앞 Promise가 영영 끝나지 않는다)
  leavePrompt.value?.resolve('cancel')
  return new Promise((resolve) => {
    leavePrompt.value = { resolve }
  })
}

export function answerLeave(choice) {
  leavePrompt.value?.resolve(choice)
  leavePrompt.value = null
}

// 나가도 되면 true. 'save'는 저장이 끝나 더는 바뀐 것이 없을 때만 나간다(저장 실패·저장할 수 없는 칸이면 남는다)
export async function confirmLeave(store) {
  if (!store.dirty) return true
  // 저장 중이면 그 응답을 기다린다. 여기서 또 저장하면 PUT이 두 번 나간다
  if (store.saving) return false
  const choice = await askLeave()
  if (choice === 'discard') return true
  if (choice !== 'save') return false
  // save()는 저장할 수 없는 칸이 있으면 말없이 끝나므로, 창만 닫히고 아무 일도 없어 보이지 않게 이유를 띄운다
  if (!store.canSave) {
    store.error = SAVE_BLOCKED
    return false
  }
  await store.save()
  return !store.dirty
}
