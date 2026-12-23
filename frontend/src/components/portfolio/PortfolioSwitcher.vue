<script setup>
import { nextTick, ref } from 'vue'
import Icon from '../Icon.vue'
import { confirmBuilderLeave, confirmLeave } from '../../leave.js'
import { useAuthStore } from '../../stores/auth.js'
import { useBuilderStore } from '../../stores/builder.js'
import { usePortfolioStore } from '../../stores/portfolio.js'

defineProps({ profileName: { type: String, required: true } })

const store = usePortfolioStore()
const auth = useAuthStore()
const builder = useBuilderStore()
// 'create' | 'rename' | null. 이름 칸 하나를 두 일에 같이 쓴다
const mode = ref(null)
const name = ref('')
const nameError = ref('')
const busy = ref(false)
const nameInput = ref(null)

// 표를 고친 채로 다른 포트폴리오를 열면 고친 내용이 사라진다. 화면 이동과 같은 '저장 / 저장 안 함 / 취소' 창으로 묻는다.
// 하던 처음 구성도 다른 포트폴리오를 열면 버려지므로(builder.keepFor) 함께 묻는다
const leaveOk = async () => (await confirmLeave(store)) && confirmBuilderLeave(builder)

async function onSelect(e) {
  const id = Number(e.target.value)
  if (!(await leaveOk())) {
    e.target.value = String(store.currentId)
    return
  }
  store.load(id)
}

async function open(next) {
  if (next === 'create' && !(await leaveOk())) return
  mode.value = next
  name.value = next === 'rename' ? store.current?.name ?? '' : ''
  nameError.value = ''
  await nextTick()
  nameInput.value?.focus()
}

async function submit() {
  busy.value = true
  nameError.value = ''
  try {
    const creating = mode.value === 'create'
    if (creating) {
      await store.createPortfolio(name.value)
    } else await store.renamePortfolio(name.value)
    mode.value = null
    if (creating) {
      await nextTick()
      document.getElementById('seed-amount')?.focus()
    }
  } catch (e) {
    nameError.value = e.fields?.name?.[0] ?? e.detail
  } finally {
    busy.value = false
  }
}

async function remove() {
  const p = store.current
  if (!p) return
  // 명세서 4.3: 보유와 저장 기록(성과 화면의 바탕)이 함께 지워진다
  if (!window.confirm(`'${p.name}' 포트폴리오와 저장 기록을 지울까요? 되돌릴 수 없습니다.`)) return
  try {
    await store.deletePortfolio()
  } catch (e) {
    store.error = e.detail
  }
}
</script>

<template>
  <div class="switcher">
    <!-- 글자는 화면에서 뺐다(사용자 피드백 2026-12-21). 고르기 상자 이름은 화면 낭독기에 남긴다 -->
    <label for="portfolio-pick" class="sr-only">포트폴리오</label>
    <select id="portfolio-pick" :value="store.currentId ?? ''" :disabled="!store.portfolios.length" @change="onSelect">
      <option v-if="!store.portfolios.length" value="">기본 포트폴리오 (저장 전)</option>
      <option v-for="p in store.portfolios" :key="p.id" :value="p.id">{{ p.name }}</option>
    </select>
    <span class="badge" :class="auth.user?.risk_profile ?? 'neutral'">{{ profileName }}</span>
    <button type="button" class="button secondary small icon" aria-label="새 포트폴리오 만들기" title="새 포트폴리오 만들기" @click="open('create')"><Icon name="plus" :size="16" /></button>
    <button type="button" class="button secondary small icon" aria-label="이름 바꾸기" title="이름 바꾸기" :disabled="!store.current" @click="open('rename')"><Icon name="rename" :size="16" /></button>
    <button type="button" class="button secondary small icon" aria-label="포트폴리오 지우기" title="포트폴리오 지우기" :disabled="!store.current" @click="remove"><Icon name="trash" :size="16" /></button>

    <form v-if="mode" class="name-form" @submit.prevent="submit">
      <label for="portfolio-name">{{ mode === 'create' ? '새 포트폴리오 이름' : '바꿀 이름' }}</label>
      <input id="portfolio-name" class="input" ref="nameInput" v-model="name" maxlength="30" required
             :aria-invalid="nameError ? 'true' : undefined" aria-describedby="portfolio-name-error" />
      <button type="submit" class="button small" :disabled="busy || !name.trim()">확인</button>
      <button type="button" class="button secondary small" @click="mode = null">취소</button>
      <p v-if="nameError" id="portfolio-name-error" class="form-error" role="alert">{{ nameError }}</p>
    </form>
  </div>
</template>

<style scoped>
.switcher { display: flex; align-items: center; gap: var(--space-2); flex-wrap: wrap; }
.switcher > label, .name-form > label { font-size: var(--fs-sm); font-weight: 600; }
.badge { padding: 0.15rem 0.55rem; border: 1px solid var(--border); background: var(--background); font-size: var(--fs-sm); font-weight: 600; white-space: nowrap; }
.badge.stable { color: var(--profile-stable); }
.badge.neutral { color: var(--profile-neutral); }
.badge.aggressive { color: var(--profile-aggressive); }
.name-form { display: flex; align-items: center; gap: var(--space-2); flex-wrap: wrap; flex-basis: 100%; }
.name-form .form-error { flex-basis: 100%; margin: 0; }
/* 좁은 화면에서는 고르기 상자가 한 줄을 쓴다. 그대로 두면 지우기 단추 하나만 다음 줄로 떨어진다 */
@media (max-width: 30rem) { select { flex: 1 1 100%; } }
</style>
