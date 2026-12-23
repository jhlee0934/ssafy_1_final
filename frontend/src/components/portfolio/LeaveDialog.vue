<script setup>
import { nextTick, ref, watch } from 'vue'
import { LEAVE_ACTIONS, LEAVE_TITLE } from '../../copy.js'
import { answerLeave, leavePrompt } from '../../leave.js'

const dialog = ref(null)
const saveButton = ref(null)

watch(leavePrompt, async (p) => {
  if (!p) return dialog.value?.open && dialog.value.close()
  dialog.value?.showModal()
  await nextTick()
  saveButton.value?.focus()
})
// Esc로 닫으면 취소다. close 이벤트는 버튼으로 닫을 때도 오지만 그때는 이미 답이 정해져 아무 일도 없다
// close는 늦게 올 수 있다. 그 사이 새로 물어 창이 다시 열렸으면 앞 창의 것이라 무시한다(안 그러면 새 질문이 바로 취소된다)
const onClose = () => { if (!dialog.value?.open) answerLeave('cancel') }
</script>

<template>
  <dialog ref="dialog" class="leave" aria-labelledby="leave-title" aria-describedby="leave-body" @close="onClose">
    <h2 id="leave-title">{{ LEAVE_TITLE }}</h2>
    <p id="leave-body">{{ leavePrompt?.body }}</p>
    <div class="actions">
      <button type="button" class="button secondary small" @click="answerLeave('cancel')">{{ LEAVE_ACTIONS.cancel }}</button>
      <button type="button" class="button secondary small" @click="answerLeave('discard')">{{ LEAVE_ACTIONS.discard }}</button>
      <button ref="saveButton" type="button" class="button small" @click="answerLeave('save')">{{ LEAVE_ACTIONS.save }}</button>
    </div>
  </dialog>
</template>

<style scoped>
.leave { max-width: min(26rem, calc(100vw - 2rem)); padding: 1.375rem 1.5rem; border: 1px solid var(--border-control); border-radius: var(--radius-lg); background: var(--background); color: var(--text); box-shadow: var(--shadow-pop); animation: var(--a-pop); }
.leave::backdrop { background: rgb(0 0 0 / 0.55); }
.leave h2 { margin: 0 0 var(--space-2); font-size: var(--fs-md); }
.leave p { margin: 0 0 var(--space-4); }
.actions { display: flex; justify-content: flex-end; gap: var(--space-2); }
</style>
