<script setup>
import { reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import FieldError from '../components/FieldError.vue'
import { PROFILES, formatPct } from '../copy.js'
import { useAuthStore } from '../stores/auth.js'

const auth = useAuthStore()
const router = useRouter()

// 폼마다 따로 상태를 둔다. 한 폼의 오류가 다른 폼에 보이지 않게 하려는 것이다
function useForm(initial) {
  return { data: reactive(initial), error: ref(null), ok: ref(''), busy: ref(false) }
}
const info = useForm({ nickname: auth.user?.nickname ?? '', risk_profile: auth.user?.risk_profile ?? 'neutral' })
const pw = useForm({ current_password: '', password: '' })
const pwConfirm = ref('')
const del = useForm({ current_password: '' })

async function run(form, action, okText) {
  form.busy.value = true
  form.error.value = null
  form.ok.value = ''
  try {
    await action()
    form.ok.value = okText
  } catch (e) {
    form.error.value = e
  } finally {
    form.busy.value = false
  }
}

const saveInfo = () => run(info, () => auth.update({ ...info.data }), '저장했습니다.')
async function savePassword() {
  if (pw.data.password !== pwConfirm.value) {
    pw.ok.value = ''
    pw.error.value = { fields: { confirm: ['비밀번호가 서로 다릅니다.'] } }
    return
  }
  await run(pw, async () => {
    await auth.update({ ...pw.data })
    pw.data.current_password = ''
    pw.data.password = ''
    pwConfirm.value = ''
  }, '비밀번호를 바꿨습니다.')
}
const removeAccount = () => run(del, async () => {
  await auth.remove(del.data.current_password)
  router.replace('/')
}, '')

async function logout() {
  await auth.logout()
  router.replace('/login')
}
</script>

<template>
  <section class="form-page">
    <h1>내 정보</h1>
    <p class="muted">{{ auth.user?.email }}</p>

    <form class="form block" @submit.prevent="saveInfo">
      <h2>기본 정보</h2>
      <label>닉네임
        <input v-model="info.data.nickname" type="text" maxlength="30" />
        <FieldError :error="info.error.value" name="nickname" />
      </label>
      <label>투자성향
        <select v-model="info.data.risk_profile">
          <option v-for="p in PROFILES" :key="p.value" :value="p.value">
            {{ p.name }} (목표 변동성 {{ formatPct(p.target) }})
          </option>
        </select>
        <FieldError :error="info.error.value" name="risk_profile" />
      </label>
      <p v-if="info.error.value && !info.error.value.fields" class="form-error" role="alert">{{ info.error.value.detail }}</p>
      <button class="button" type="submit" :disabled="info.busy.value">저장</button>
      <p v-if="info.ok.value" class="form-ok" role="status">{{ info.ok.value }}</p>
    </form>

    <form class="form block" @submit.prevent="savePassword">
      <h2>비밀번호 바꾸기</h2>
      <label>현재 비밀번호
        <input v-model="pw.data.current_password" type="password" autocomplete="current-password" required />
        <FieldError :error="pw.error.value" name="current_password" />
      </label>
      <label>새 비밀번호
        <input v-model="pw.data.password" type="password" autocomplete="new-password" required />
        <FieldError :error="pw.error.value" name="password" />
      </label>
      <label>새 비밀번호 확인
        <input v-model="pwConfirm" type="password" autocomplete="new-password" required />
        <FieldError :error="pw.error.value" name="confirm" />
      </label>
      <p v-if="pw.error.value && !pw.error.value.fields" class="form-error" role="alert">{{ pw.error.value.detail }}</p>
      <button class="button" type="submit" :disabled="pw.busy.value">비밀번호 바꾸기</button>
      <p v-if="pw.ok.value" class="form-ok" role="status">{{ pw.ok.value }}</p>
    </form>

    <form class="form block" @submit.prevent="removeAccount">
      <h2>탈퇴</h2>
      <p class="muted">계정과 저장한 포트폴리오·관심 종목이 모두 지워지고 되돌릴 수 없습니다. 확인을 위해 현재 비밀번호를 입력해 주세요.</p>
      <label>현재 비밀번호
        <input v-model="del.data.current_password" type="password" autocomplete="current-password" required />
        <FieldError :error="del.error.value" name="current_password" />
      </label>
      <p v-if="del.error.value && !del.error.value.fields" class="form-error" role="alert">{{ del.error.value.detail }}</p>
      <button class="button danger" type="submit" :disabled="del.busy.value">탈퇴하기</button>
    </form>

    <button class="button secondary" type="button" @click="logout">로그아웃</button>
  </section>
</template>

<style scoped>
.block { padding: 1.25rem; margin-bottom: 1rem; border: 1px solid var(--border); border-radius: 8px; background: var(--surface); }
h2 { font-size: 1.05rem; margin: 0; }
select { padding: 0.55rem 0.75rem; border: 1px solid var(--border); border-radius: 6px; font: inherit; background: var(--surface); }
</style>
