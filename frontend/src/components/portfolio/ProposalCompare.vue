<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import { PROPOSAL_COMPARE, moveText, nextCheckLine } from '../../copy.js'
import { assetKey, proposalMax, proposalView } from '../../portfolio.js'
import { useAuthStore } from '../../stores/auth.js'
import { usePortfolioStore } from '../../stores/portfolio.js'
import Icon from '../Icon.vue'
import TreemapCompareStage from './TreemapCompareStage.vue'

// 조정안 보기(명세서 5.3의 4번, 사용자 요청 2026-12-23): 왼쪽은 내 포트폴리오(보기만), 오른쪽은 끌어서 바꿀 수 있는 조정안.
// 바꾼 수량은 스토어의 proposalEdits에만 있고, '이대로 저장'을 누를 때까지 편집 표를 건드리지 않는다
const props = defineProps({ result: { type: Object, required: true }, profileName: { type: String, required: true } })
// 이 조정안으로 이미 갈라졌는지. 성과를 보고 돌아오면 이 컴포넌트가 새로 만들어지므로 주 화면이 지닌다
const split = defineModel('split', { type: Boolean, required: true })
const store = usePortfolioStore()
const auth = useAuthStore()

const nextCheck = computed(() => (auth.user?.next_check_date ? nextCheckLine(auth.user.next_check_date, auth.user.check_months) : null))
const after = computed(() => proposalView(store.proposalNow, props.result))
// 다시 계산하는 동안 바꾼 것은 응답이 오면 사라지고, 처음 조정안을 보는 중에 끌면 바꿔 둔 것과 섞이므로 그동안은 끌지 못하게 한다
const draft = computed(() => (store.proposing || store.proposalOriginal ? null : {
  maxQty: proposalMax(after.value.assets),
  from: Object.fromEntries(store.proposal.assets.filter((a) => assetKey(a) in store.proposalEdits).map((a) => [assetKey(a), a.quantity_after])),
}))
const lineOf = (key) => {
  const a = store.proposalNow.assets.find((x) => assetKey(x) === key)
  return a && a.quantity_before !== a.quantity_after
    ? moveText({ item: a, before: a.quantity_before, after: a.quantity_after, krw: a.diff_krw }) : PROPOSAL_COMPARE.hint
}

// 누른 단추가 화면과 함께 바뀌므로 초점을 이어 준다. 그 사이 다른 곳으로 옮긴 초점은 빼앗지 않는다
const off = ref(null)
const lost = () => !document.activeElement || document.activeElement === document.body
onMounted(async () => {
  await nextTick()
  if (lost()) off.value?.focus({ preventScroll: true })
})
onBeforeUnmount(async () => {
  await nextTick()
  if (lost()) document.getElementById('holdings-map-title')?.focus({ preventScroll: true })
})
</script>

<template>
  <div class="proposal-compare">
    <div class="bar">
      <button ref="off" type="button" class="button secondary small" @click="store.clearProposal()">{{ PROPOSAL_COMPARE.off }}</button>
      <!-- 실제로 거래한 뒤 누른다: 표에 보이는 조정안 수량을 넣고 바로 저장한다(사용자 피드백 2026-12-21) -->
      <button v-if="store.proposalMoved" type="button" class="button small" :disabled="store.proposing || store.saving"
        title="보이는 조정안 수량으로 저장하고 다음 점검일을 오늘부터 다시 셉니다" @click="store.applyProposalAndSave()">{{ store.saving ? '저장 중' : PROPOSAL_COMPARE.save }}</button>
      <!-- 고른 카드를 버리고 서버가 다시 고르게 한다. 카드를 모두 뺀 뒤 되살리는 길이다 -->
      <button type="button" class="button secondary small icon" :disabled="store.proposing || store.evaluating"
        :aria-label="store.proposing ? '계산 중' : '다시 계산'" :title="store.proposing ? '계산 중' : '다시 계산'" @click="store.propose({ cards: null })">
        <Icon name="refresh" :size="16" />
      </button>
      <!-- 수량을 바꾸면 생긴다. 바꾼 것을 버리지 않고 처음 조정안과 오가며 견준다(사용자 요청 2026-12-23) -->
      <div v-if="store.proposalHasEdits" v-slide class="seg" role="group" :aria-label="PROPOSAL_COMPARE.which">
        <button type="button" :aria-pressed="store.proposalOriginal" @click="store.proposalOriginal = true">{{ PROPOSAL_COMPARE.original }}</button>
        <button type="button" :aria-pressed="!store.proposalOriginal" @click="store.proposalOriginal = false">{{ PROPOSAL_COMPARE.edited }}</button>
      </div>
      <span v-if="nextCheck" class="caption">{{ nextCheck }}</span>
    </div>
    <TreemapCompareStage :profile-name="profileName" :before="result" :after="after" :before-name="PROPOSAL_COMPARE.before" :after-name="store.proposalEdited ? PROPOSAL_COMPARE.edited : PROPOSAL_COMPARE.after"
      :line-of="lineOf" :split="split" :draft="draft" :reserve="110" @split="split = true"
      @resize="store.editProposalQuantity($event.key, $event.quantity)" @discard="store.editProposalQuantity($event, 0)" />
  </div>
</template>

<style scoped>
.proposal-compare { display: flex; flex-direction: column; gap: var(--space-2); }
/* 토글이 생겨도 트리맵이 밀리지 않게 줄 높이를 잡아 둔다 */
.bar { display: flex; flex-wrap: wrap; align-items: center; gap: var(--space-2); min-height: 2.75rem; }
</style>
