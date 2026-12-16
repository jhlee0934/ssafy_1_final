import test from 'node:test'
import assert from 'node:assert/strict'
import { SAVE_BLOCKED } from './copy.js'
import { answerLeave, askLeave, confirmLeave, leavePrompt } from './leave.js'

// 창이 뜨면 고른 답을 바로 넣는다(LeaveDialog 대신)
const answering = (choice) => {
  const stop = setInterval(() => {
    if (leavePrompt.value) {
      clearInterval(stop)
      answerLeave(choice)
    }
  }, 1)
}

test('confirmLeave: 바뀐 것이 없으면 묻지 않고 나간다', async () => {
  assert.equal(await confirmLeave({ dirty: false }), true)
  assert.equal(leavePrompt.value, null)
})

test('confirmLeave: 취소는 남고, 저장 안 함은 나간다', async () => {
  answering('cancel')
  assert.equal(await confirmLeave({ dirty: true }), false)
  answering('discard')
  assert.equal(await confirmLeave({ dirty: true }), true)
})

test('confirmLeave: 저장은 저장이 끝나야 나가고, 실패하면 남는다', async () => {
  const store = (ok) => ({ dirty: true, canSave: true, async save() { if (ok) this.dirty = false } })
  answering('save')
  assert.equal(await confirmLeave(store(true)), true)
  answering('save')
  assert.equal(await confirmLeave(store(false)), false)
})

test('confirmLeave: 저장할 수 없는 칸이면 저장하지 않고 이유를 띄운 채 남는다', async () => {
  let saved = false
  const store = { dirty: true, canSave: false, error: null, async save() { saved = true } }
  answering('save')
  assert.equal(await confirmLeave(store), false)
  assert.equal(saved, false)
  assert.equal(store.error, SAVE_BLOCKED)
})

test('confirmLeave: 저장 중이면 묻지 않고 남는다(PUT 두 번 방지)', async () => {
  assert.equal(await confirmLeave({ dirty: true, saving: true }), false)
  assert.equal(leavePrompt.value, null)
})

test('askLeave: 창이 떠 있는데 또 물으면 앞 질문은 취소로 끝난다', async () => {
  const first = askLeave()
  const second = askLeave()
  assert.equal(await first, 'cancel')
  answerLeave('discard')
  assert.equal(await second, 'discard')
})
