<script setup>
import { reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import AuthStage from '../components/AuthStage.vue'
import FieldError from '../components/FieldError.vue'
import { PASSWORD_RULE, PROFILES, PROFILE_NOTE } from '../copy.js'
import { useAuthStore } from '../stores/auth.js'

const auth = useAuthStore()
const router = useRouter()
const form = reactive({ email: '', password: '', nickname: '', risk_profile: 'neutral' })
// 비밀번호 찾기가 없어 잘못 친 채 가입하면 다시 들어올 길이 없다. 비교는 화면에서만 하고 backend로 보내지 않는다
const confirm = ref('')
const error = ref(null)
const busy = ref(false)

async function submit() {
  if (form.password !== confirm.value) {
    error.value = { fields: { confirm: ['비밀번호가 서로 다릅니다.'] } }
    return
  }
  busy.value = true
  error.value = null
  try {
    await auth.signup({ ...form })
    router.replace('/portfolio')
  } catch (e) {
    error.value = e
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <AuthStage title="가입">
    <form class="form" @submit.prevent="submit">
      <p v-if="error && !error.fields" class="form-error" role="alert">{{ error.detail }}</p>
      <label>이메일
        <input v-model="form.email" type="email" autocomplete="email" required />
        <FieldError :error="error" name="email" />
      </label>
      <label>비밀번호
        <input v-model="form.password" type="password" autocomplete="new-password" required />
        <span class="caption">{{ PASSWORD_RULE }}</span>
        <FieldError :error="error" name="password" />
      </label>
      <label>비밀번호 확인
        <input v-model="confirm" type="password" autocomplete="new-password" required />
        <FieldError :error="error" name="confirm" />
      </label>
      <label>닉네임
        <input v-model="form.nickname" type="text" maxlength="30" autocomplete="nickname" />
        <FieldError :error="error" name="nickname" />
      </label>
      <fieldset class="profiles">
        <legend>투자성향</legend>
        <label v-for="p in PROFILES" :key="p.value" class="profile" :class="{ selected: form.risk_profile === p.value }">
          <input v-model="form.risk_profile" type="radio" name="risk_profile" :value="p.value" />
          <span class="profile-name">{{ p.name }}</span>
          <span class="profile-desc">{{ p.desc }}</span>
        </label>
        <p class="profile-note">{{ PROFILE_NOTE }}</p>
        <FieldError :error="error" name="risk_profile" />
      </fieldset>
      <button class="button" type="submit" :disabled="busy">{{ busy ? '가입 중…' : '가입하기' }}</button>
    </form>
    <p class="muted">이미 계정이 있으신가요? <RouterLink to="/login" class="link">로그인</RouterLink></p>
  </AuthStage>
</template>

<style scoped>
.profiles { border: 0; padding: 0; margin: 0; display: flex; flex-direction: column; gap: 0.5rem; }
.profiles legend { font-size: var(--fs-sm); margin-bottom: var(--space-1); }
.profile {
  display: grid; grid-template-columns: auto 1fr; column-gap: 0.6rem; row-gap: 0.2rem;
  padding: 0.75rem 0.875rem; border: 1px solid var(--border-control); border-radius: var(--radius-md); background: rgb(255 255 255 / 0.03); cursor: pointer;
  transition: border-color 150ms, background-color 150ms;
}
.profile:hover { border-color: var(--border-strong); background: rgb(255 255 255 / 0.06); }
.profile input { grid-row: span 2; margin-top: 0.2rem; accent-color: var(--accent); }
/* 고른 칸은 파랑 테두리와 은은한 파랑 면으로 구분한다 */
.profile.selected { border-color: var(--accent); background: rgb(156 192 255 / 0.09); box-shadow: inset 0 0 0 1px var(--accent); }
.profile-name { font-weight: 600; }
.profile-desc { color: var(--text-muted); font-size: var(--fs-sm); }
.profile-note { margin: 0; color: var(--text-muted); font-size: var(--fs-sm); }
</style>
