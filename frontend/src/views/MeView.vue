<script setup>
import { computed, reactive, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import FieldError from '../components/FieldError.vue'
import { api } from '../api.js'
import { PROFILES, nextCheckText, previewText } from '../copy.js'
import { debounce } from '../portfolio.js'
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

// 설계 4.6: 기준 비율 세 칸(정수 %, 합 100)과 점검 주기. 세 칸을 고쳤을 때만 allocation을 보낸다.
// 성향만 바꾸면 서버가 저장 비율을 지우는 규칙(명세서 4.3 /auth/me)을 따르려는 것이다
const GROUPS = [['stock', '주식'], ['bond', '채권'], ['cash', '현금']]
const CHECK_MONTHS = [[2, '2개월'], [6, '6개월'], [12, '1년']]
const plan = useForm({ stock: 0, bond: 0, cash: 0, check_months: 6 })
const ratiosEdited = ref(false)
function syncPlan(user) {
  if (!user) return
  Object.assign(plan.data, user.allocation ?? {}, { check_months: user.check_months ?? 6 })
  ratiosEdited.value = false
}
syncPlan(auth.user)
// 닉네임만 저장해도 auth.user가 바뀐다. 비율·주기 값이 바뀔 때만 다시 채워 입력 중인 비율을 지우지 않는다
watch(() => JSON.stringify([auth.user?.allocation, auth.user?.check_months]), () => syncPlan(auth.user))
const ratioOf = (g) => Number(plan.data[g])
const validRatio = (v) => Number.isInteger(v) && v >= 0 && v <= 100
const total = computed(() => GROUPS.reduce((t, [g]) => t + (Number(plan.data[g]) || 0), 0))
// 빈 칸은 Number('')가 0이라 0%로 저장되므로 따로 막는다
const ratiosOk = computed(() => GROUPS.every(([g]) => String(plan.data[g]).trim() !== '' && validRatio(ratioOf(g))) && total.value === 100)
function editRatio(g, v) {
  plan.data[g] = v
  ratiosEdited.value = true
}
const savePlan = () => run(plan, () => auth.update({
  check_months: plan.data.check_months,
  ...(ratiosEdited.value ? { allocation: Object.fromEntries(GROUPS.map(([g]) => [g, ratioOf(g)])) } : {}),
}), '저장했습니다.')
const resetRatios = () => run(plan, () => auth.update({ allocation: null }), '투자성향 템플릿으로 되돌렸습니다.')

// 저장 전 비율로 적용 비율·목표 변동성을 미리 본다. 입력마다 부르지 않게 300ms 기다린다
const preview = ref(null)
const previewError = ref('')
let previewTurn = 0
const loadPreview = debounce(async () => {
  const mine = ++previewTurn
  const q = new URLSearchParams({ risk_profile: info.data.risk_profile })
  if (ratiosEdited.value) GROUPS.forEach(([g]) => q.set(g, String(ratioOf(g))))
  try {
    const body = await api(`/portfolio/allocation-preview?${q}`)
    if (mine !== previewTurn) return
    preview.value = body
    previewError.value = ''
  } catch {
    if (mine !== previewTurn) return
    preview.value = null
    previewError.value = '미리 보기를 계산할 수 없습니다.'
  }
}, 300)
watch(() => [info.data.risk_profile, plan.data.stock, plan.data.bond, plan.data.cash, ratiosEdited.value], () => {
  if (ratiosEdited.value && !ratiosOk.value) return
  loadPreview()
}, { immediate: true })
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
  <section class="page me">
    <header>
      <h1>내 정보</h1>
      <p class="caption">{{ auth.user?.email }}</p>
    </header>

    <!-- 투자 설정(자주 고치는 것) | 계정·보안. 좁으면 투자 설정이 위 -->
    <div class="cols">
    <div class="col">
    <form class="form card" @submit.prevent="saveInfo">
      <h2>기본 정보</h2>
      <label>닉네임
        <input v-model="info.data.nickname" type="text" maxlength="30" />
        <FieldError :error="info.error.value" name="nickname" />
      </label>
      <label>투자성향
        <select v-model="info.data.risk_profile">
          <!-- 목표 변동성은 시장 지수에 따라 움직여(명세서 3.6) 고정값을 쓰지 않는다. 지금 값은 아래 미리 보기가 보여 준다 -->
          <option v-for="p in PROFILES" :key="p.value" :value="p.value">
            {{ p.name }}
          </option>
        </select>
        <FieldError :error="info.error.value" name="risk_profile" />
      </label>
      <p v-if="info.error.value && !info.error.value.fields" class="form-error" role="alert">{{ info.error.value.detail }}</p>
      <button class="button" type="submit" :disabled="info.busy.value">저장</button>
      <p v-if="info.ok.value" class="form-ok" role="status">{{ info.ok.value }}</p>
    </form>

    <form class="form card" @submit.prevent="savePlan">
      <h2>자산 비율과 점검</h2>
      <p class="muted">투자성향 기준 비율을 바꿀 수 있습니다. 시장 심리 지수에 따라 이번 기준이 이 비율에서 조금 움직입니다.</p>
      <div class="ratios">
        <label v-for="[g, name] in GROUPS" :key="g">{{ name }} (%)
          <input :value="plan.data[g]" type="number" min="0" max="100" step="1" inputmode="numeric"
            @input="editRatio(g, $event.target.value)" />
        </label>
      </div>
      <!-- 입력하는 비율을 바로 그림으로 보인다. 값은 위 입력 칸에 글자로 있어 화면 낭독기에는 감춘다 -->
      <div class="mix" aria-hidden="true">
        <span v-for="[g] in GROUPS" :key="g" :style="{ flexGrow: Math.max(0, ratioOf(g)) || 0, background: `var(--asset-${g})` }"></span>
      </div>
      <p class="total" :class="{ off: !ratiosOk }" role="status">
        합계 {{ total }}%<template v-if="!ratiosOk"> · 0~100 정수로, 합이 100%가 되어야 저장할 수 있습니다</template>
      </p>
      <FieldError :error="plan.error.value" name="allocation" />
      <p v-if="preview && ratiosOk" class="preview">{{ previewText(preview) }}</p>
      <p v-else-if="previewError" class="muted">{{ previewError }}</p>
      <label>점검 주기
        <select v-model.number="plan.data.check_months">
          <option v-for="[m, name] in CHECK_MONTHS" :key="m" :value="m">{{ name }}</option>
        </select>
        <FieldError :error="plan.error.value" name="check_months" />
      </label>
      <p v-if="auth.user?.next_check_date" class="muted">다음 점검 {{ nextCheckText(auth.user.next_check_date) }}</p>
      <p v-if="plan.error.value && !plan.error.value.fields" class="form-error" role="alert">{{ plan.error.value.detail }}</p>
      <div class="row">
        <button class="button" type="submit" :disabled="plan.busy.value || !ratiosOk">저장</button>
        <button v-if="auth.user?.allocation_custom" class="button secondary" type="button" :disabled="plan.busy.value" @click="resetRatios">
          템플릿으로 되돌리기
        </button>
      </div>
      <p v-if="plan.ok.value" class="form-ok" role="status">{{ plan.ok.value }}</p>
    </form>

    </div>
    <div class="col">
    <form class="form card" @submit.prevent="savePassword">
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

    <form class="form card" @submit.prevent="removeAccount">
      <h2>탈퇴</h2>
      <p class="muted">계정과 저장한 포트폴리오·즐겨찾기가 모두 지워지고 되돌릴 수 없습니다. 확인을 위해 현재 비밀번호를 입력해 주세요.</p>
      <label>현재 비밀번호
        <input v-model="del.data.current_password" type="password" autocomplete="current-password" required />
        <FieldError :error="del.error.value" name="current_password" />
      </label>
      <p v-if="del.error.value && !del.error.value.fields" class="form-error" role="alert">{{ del.error.value.detail }}</p>
      <button class="button danger" type="submit" :disabled="del.busy.value">탈퇴하기</button>
    </form>

    <button class="button secondary logout" type="button" @click="logout">로그아웃</button>
    </div>
    </div>
  </section>
</template>

<style scoped>
.me header p, .me h1 { margin: 0; }
.cols { display: grid; gap: var(--space-4); }
.col { display: flex; flex-direction: column; gap: var(--space-4); min-width: 0; }
@media (min-width: 56rem) { .cols { grid-template-columns: minmax(0, 3fr) minmax(0, 2fr); align-items: start; } }
/* 카드 면이 입력 칸과 같은 색이라 입력 칸을 바탕색으로 가라앉힌다 */
.card { --background: var(--surface); background: var(--surface-elevated); }
h2 { margin: 0; }
/* 폼이 gap으로 간격을 두므로 문단의 기본 여백을 겹치지 않는다 */
.card p { margin: 0; }
.mix { display: flex; gap: 2px; height: 0.625rem; border-radius: var(--radius-pill); overflow: hidden; background: var(--track); }
.mix span { flex: 0 1 0; min-width: 0; transition: flex-grow var(--t-move) var(--ease-out); }
.ratios { display: grid; grid-template-columns: repeat(3, 1fr); gap: var(--space-2); }
.total { margin: 0; font-size: var(--fs-sm); font-variant-numeric: tabular-nums; }
.total.off { color: var(--danger); }
.preview { margin: 0; font-size: var(--fs-sm); }
.row { display: flex; gap: var(--space-2); flex-wrap: wrap; }
/* 넓은 폼에서 저장 버튼이 칸 폭만큼 늘어나지 않게 한다 */
.me .form > .button, .logout { align-self: flex-start; }
</style>
