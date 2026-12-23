<script setup>
import { ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import AuthStage from '../components/AuthStage.vue'
import FieldError from '../components/FieldError.vue'
import { LOGIN_REQUIRED_NOTE } from '../copy.js'
import { safeNext } from '../router/guard.js'
import { useAuthStore } from '../stores/auth.js'

const auth = useAuthStore()
const route = useRoute()
const router = useRouter()
const email = ref('')
const password = ref('')
const error = ref(null)
const busy = ref(false)

async function submit() {
  busy.value = true
  error.value = null
  try {
    await auth.login(email.value, password.value)
    router.replace(safeNext(route.query.next))
  } catch (e) {
    error.value = e
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <AuthStage title="로그인">
    <form class="form" @submit.prevent="submit">
      <p v-if="error && !error.fields" class="form-error" role="alert">{{ error.detail }}</p>
      <label>이메일
        <input v-model="email" type="email" autocomplete="email" required />
        <FieldError :error="error" name="email" />
      </label>
      <label>비밀번호
        <input v-model="password" type="password" autocomplete="current-password" required />
        <FieldError :error="error" name="password" />
      </label>
      <button class="button" type="submit" :disabled="busy">{{ busy ? '로그인 중…' : '로그인' }}</button>
    </form>
    <p class="muted">처음이신가요? <RouterLink to="/signup" class="link">가입하기</RouterLink></p>
    <p class="muted">{{ LOGIN_REQUIRED_NOTE }}</p>
  </AuthStage>
</template>
