import test from 'node:test'
import assert from 'node:assert/strict'
import { LEAVE_PROPOSAL_BODY, SAVE_BLOCKED } from './copy.js'
import { answerLeave, askLeave, confirmBuilderLeave, confirmLeave, confirmSwitch, leavePrompt } from './leave.js'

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

test('confirmLeave: 조정안에서 바꾼 수량만 있어도 묻고, 저장은 바꾼 쪽을 표에 넣어 저장한다', async () => {
  const store = (ok) => ({
    dirty: false, proposalHasEdits: true, proposalOriginal: true, canSave: true, error: null, seen: null,
    async save() { throw new Error('바꾼 수량이 실리지 않는 저장') },
    async applyProposalAndSave() { this.seen = this.proposalOriginal; this.proposalHasEdits = false; this.dirty = !ok },
  })
  const asked = confirmLeave(store(true))
  assert.equal(leavePrompt.value.body, LEAVE_PROPOSAL_BODY)
  answerLeave('cancel')
  assert.equal(await asked, false)
  answering('discard')
  assert.equal(await confirmLeave(store(true)), true)
  const s = store(true)
  answering('save')
  assert.equal(await confirmLeave(s), true)
  assert.equal(s.seen, false)
  // 저장에 실패하면 표에 넣은 채 남는다
  answering('save')
  assert.equal(await confirmLeave(store(false)), false)
  // 바꾼 결과가 저장본과 같아 dirty가 아니어도 저장에 실패했으면 남는다
  answering('save')
  assert.equal(await confirmLeave({ ...store(true), fromProposal: true }), false)
})

test('confirmLeave: 묻는 동안 조정안을 새로 받았으면 보지 못한 조정안을 저장하지 않고 남는다', async () => {
  let saved = false
  const store = { dirty: false, proposalHasEdits: true, async applyProposalAndSave() { saved = true } }
  const asked = confirmLeave(store)
  store.proposalHasEdits = false
  answerLeave('save')
  assert.equal(await asked, false)
  assert.equal(saved, false)
})

test('confirmBuilderLeave: 처음 구성 안에서는 묻지 않고, 밖으로 나가면 묻는다', async () => {
  const builder = () => ({ active: true, comparePhase: 'idle', reset() { this.active = false }, async settle() { return true }, async saveChoice() { return 'choice' } })
  const to = (path, query = {}) => ({ path, query })
  assert.equal(await confirmBuilderLeave({ active: false }, to('/me')), true)
  for (const t of [to('/portfolio'), to('/stocks', { mode: 'builder' }), to('/stocks/kr/005930', { mode: 'builder' })]) {
    assert.equal(await confirmBuilderLeave(builder(), t), true)
  }
  answering('cancel')
  assert.equal(await confirmBuilderLeave(builder(), to('/stocks')), false)
  const b = builder()
  answering('discard')
  assert.equal(await confirmBuilderLeave(b, to('/feed')), true)
  assert.equal(b.active, false)
  answering('save')
  assert.equal(await confirmBuilderLeave(builder(), to('/me')), true)
  answering('save')
  assert.equal(await confirmBuilderLeave({ ...builder(), comparePhase: 'split' }, to('/me')), 'choice')
})

test('askLeave: 창이 떠 있는데 또 물으면 앞 질문은 취소로 끝난다', async () => {
  const first = askLeave()
  const second = askLeave()
  assert.equal(await first, 'cancel')
  answerLeave('discard')
  assert.equal(await second, 'discard')
})

test('confirmSwitch: 수량 없는 행만 있으면 만들던 구성만 한 번 묻고, 표에 넣은 것이 있으면 둘 다 묻는다', async () => {
  const builder = () => ({ active: true, reset() { this.active = false }, settle: async () => true })
  const blank = { blank: true, dirty: true, canSave: false }
  const asked = confirmSwitch(blank, builder())
  answerLeave('save')
  assert.equal(await asked, true)
  assert.equal(blank.error, undefined)
  const both = confirmSwitch({ blank: false, dirty: true }, builder())
  answerLeave('discard')
  await new Promise((r) => setTimeout(r))
  assert.ok(leavePrompt.value, '구성도 묻는다')
  answerLeave('cancel')
  assert.equal(await both, false)
})
