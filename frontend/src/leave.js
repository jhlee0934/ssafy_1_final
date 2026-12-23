import { onBeforeUnmount, onMounted, ref } from 'vue'
import { LEAVE_ADD_BODY, LEAVE_BODY, LEAVE_BUILDER_BODY, LEAVE_PROPOSAL_BODY, LEAVE_SLOT_BODY, SAVE_BLOCKED } from './copy.js'

// 저장하지 않은 변경을 두고 나갈 때 묻는 창(명세서 5.3). window.confirm은 버튼이 둘뿐이라 '저장'을 고를 수 없다.
// 화면 이동(라우터)과 포트폴리오 바꾸기가 같은 창을 쓰도록 모듈 하나에 둔다. LeaveDialog.vue가 그린다
export const leavePrompt = ref(null)

export function askLeave(body = LEAVE_BODY) {
  // 창이 떠 있는 동안 브라우저 뒤로 가기로 또 물으면 앞의 질문은 취소로 끝낸다(안 그러면 앞 Promise가 영영 끝나지 않는다)
  leavePrompt.value?.resolve('cancel')
  return new Promise((resolve) => {
    leavePrompt.value = { resolve, body }
  })
}

export function answerLeave(choice) {
  leavePrompt.value?.resolve(choice)
  leavePrompt.value = null
}

// 나가도 되면 true. 'save'는 저장이 끝나 더는 바뀐 것이 없을 때만 나간다(저장 실패·저장할 수 없는 칸이면 남는다)
export async function confirmLeave(store) {
  // 조정안 트리맵에서 바꾼 수량은 편집 표에 없어 dirty로는 알 수 없다. 나가면 조정안과 함께 사라진다(MR !137 리뷰)
  const edits = store.proposalHasEdits
  if (!store.dirty && !edits) return true
  // 저장 중이면 그 응답을 기다린다. 여기서 또 저장하면 PUT이 두 번 나간다
  if (store.saving) return false
  const choice = await askLeave(edits ? LEAVE_PROPOSAL_BODY : LEAVE_BODY)
  if (choice === 'discard') return true
  if (choice !== 'save') return false
  if (edits) {
    // 창이 떠 있는 동안 '다시 계산' 응답이 오면 바꾼 수량은 사라지고 보지 못한 조정안만 남는다. 그것을 저장하지 않는다
    if (!store.proposalHasEdits) return false
    // 물은 것은 바꾼 수량이다. 처음 조정안을 보던 중이어도 바꾼 쪽을 저장한다
    store.proposalOriginal = false
    await store.applyProposalAndSave()
    // 바꾼 결과가 저장본과 같으면 저장에 실패해도 dirty가 아니다. fromProposal은 저장이 끝나야 풀린다
    return !store.dirty && !store.fromProposal
  }
  // save()는 저장할 수 없는 칸이 있으면 말없이 끝나므로, 창만 닫히고 아무 일도 없어 보이지 않게 이유를 띄운다
  if (!store.canSave) {
    store.error = SAVE_BLOCKED
    return false
  }
  await store.save()
  return !store.dirty
}

// 처음 구성(명세서 5.3)은 주 화면과 담기 화면(/stocks?mode=builder)을 오가며 만든다. 그 밖으로 나갈 때만 묻는다
const inBuilder = (to) => to?.path.startsWith('/portfolio') || (to?.path.startsWith('/stocks') && to.query.mode === 'builder')

export async function confirmBuilderLeave(builder, to) {
  if (!builder.active || inBuilder(to)) return true
  if (builder.saving) return false
  const choice = await askLeave(builder.back ? LEAVE_SLOT_BODY : builder.held ? LEAVE_ADD_BODY : LEAVE_BUILDER_BODY)
  if (choice === 'discard') {
    builder.reset()
    return true
  }
  if (choice !== 'save') return false
  // 진단을 비교하던 중이면 고른 안을, 아니면 지금 구성을 저장한다
  return builder.comparePhase === 'split' ? builder.saveChoice() : builder.settle()
}

// 다른 포트폴리오로 바꿀 때. 표에 수량 없는 행만 있으면 저장할 수 있는 것은 만들던 구성뿐이라 그것만 묻는다
export async function confirmSwitch(store, builder) {
  if (builder.active && store.blank) return confirmBuilderLeave(builder)
  return (await confirmLeave(store)) && confirmBuilderLeave(builder)
}

// 새로고침·탭 닫기는 브라우저가 정한 문구의 확인 창만 띄울 수 있다. 화면의 setup에서 부른다
export function guardUnload(unsaved) {
  const onUnload = (e) => {
    if (!unsaved()) return
    e.preventDefault()
    // 옛 Chrome·Safari는 preventDefault만으로는 창을 띄우지 않는다
    e.returnValue = ''
  }
  onMounted(() => window.addEventListener('beforeunload', onUnload))
  onBeforeUnmount(() => window.removeEventListener('beforeunload', onUnload))
}
