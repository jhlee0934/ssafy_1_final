<script setup>
import { nextTick, ref, useId } from 'vue'
import { formatSeed, parseSeed } from '../../builder.js'
import { NEW_MONEY_TEXT as T } from '../../copy.js'
import { heldAssets } from '../../portfolio.js'
import { useAuthStore } from '../../stores/auth.js'
import { useBuilderStore } from '../../stores/builder.js'
import { usePortfolioStore } from '../../stores/portfolio.js'

// 추가 투자(명세서 5.3): 금액을 받아 처음 구성과 같은 판(BuilderStage)을 연다. 가진 자산 위에 새 돈만 나눠 담는다
const store = usePortfolioStore()
const builder = useBuilderStore()
const auth = useAuthStore()
const id = useId()
const open = ref(false)
const text = ref('')
const error = ref(null)
const input = ref(null)
const trigger = ref(null)

async function toggle() {
  open.value = !open.value
  error.value = null
  if (!open.value) return
  await nextTick()
  input.value?.focus()
}
function close() {
  open.value = false
  trigger.value?.focus()
}
function submit() {
  const seedKrw = parseSeed(text.value, 1)
  // 저장하지 않은 표 위에서 시작하면 새로고침할 때 그 변경만 사라져 담던 것과 어긋난다
  error.value = seedKrw === null ? T.invalid : store.dirty ? T.dirty : null
  if (error.value) return
  const held = heldAssets(store.rows, store.result)
  if (!held) {
    error.value = T.stale
    store.evaluateNow()
    return
  }
  builder.start({ seedKrw, ratios: auth.user?.allocation ?? { stock: 55, bond: 30, cash: 15 }, portfolioId: store.rowsId, held })
}
</script>

<template>
  <div class="new-money">
    <button ref="trigger" type="button" class="button secondary small" :aria-expanded="open" :aria-controls="id"
      :disabled="store.proposing || store.evaluating || builder.starting" @click="toggle">{{ T.open }}</button>
    <form v-if="open" :id="id" class="form" novalidate @submit.prevent="submit" @keydown.esc.stop="close">
      <label :for="`${id}-krw`">{{ T.label }}</label>
      <div class="line">
        <input :id="`${id}-krw`" ref="input" :value="text" type="text" inputmode="numeric" autocomplete="off"
          :aria-invalid="!!error" :aria-describedby="`${id}-hint`" @input="text = formatSeed($event.target.value); $event.target.value = text; error = null" />
        <button type="submit" class="button small" :disabled="store.evaluating || builder.starting">{{ builder.starting ? '나누는 중' : T.submit }}</button>
      </div>
      <p :id="`${id}-hint`" class="hint">{{ T.hint }}</p>
      <p v-if="error" class="form-error" role="alert">{{ error }}</p>
    </form>
  </div>
</template>

<style scoped>
.new-money { display: contents; }
/* 단추 줄 아래 한 줄을 통째로 쓴다. 띄우면 트리맵 칸을 가린다 */
.form { order: 1; flex: 1 0 100%; display: flex; flex-direction: column; gap: var(--space-1); }
.form label { font-size: var(--fs-sm); font-weight: 600; }
.line { display: flex; gap: var(--space-2); max-width: 22rem; }
.line input { flex: 1; min-width: 0; text-align: right; font-variant-numeric: tabular-nums; }
.line .button { flex: none; }
.hint { margin: 0; font-size: var(--fs-sm); color: var(--text-muted); }
.form-error { margin: 0; }
</style>
