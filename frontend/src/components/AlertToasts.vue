<script setup>
import { useRouter } from 'vue-router'
import { useAlertsStore } from '../stores/alerts.js'

const alerts = useAlertsStore()
const router = useRouter()

function open(id) {
  alerts.dismiss(id)
  router.push('/alerts')
}
</script>

<template>
  <!-- 새 알림만 읽어 주도록 영역 전체를 polite로 둔다. 토스트는 6초 뒤 사라지고 내역은 /alerts에 남는다 -->
  <div class="toasts" role="status" aria-live="polite">
    <div v-for="t in alerts.toasts" :key="t.id" class="toast">
      <button type="button" class="body" @click="open(t.id)">
        <strong>{{ t.title }}</strong>
        <span>{{ t.text }}</span>
      </button>
      <button type="button" class="close" @click="alerts.dismiss(t.id)">
        <span aria-hidden="true">×</span><span class="sr-only">알림 닫기</span>
      </button>
    </div>
  </div>
</template>

<style scoped>
.toasts {
  position: fixed; right: var(--space-3); bottom: var(--space-3); z-index: 50;
  display: flex; flex-direction: column; gap: var(--space-2); width: min(22rem, calc(100vw - 2rem));
}
.toast {
  display: flex; align-items: flex-start; background: var(--surface); border: 1px solid var(--border);
  border-left: 3px solid var(--accent); border-radius: var(--radius); box-shadow: var(--shadow-pop);
  animation: rise 160ms ease-out;
}
.body {
  flex: 1; display: flex; flex-direction: column; gap: var(--space-1); padding: 0.75rem var(--space-3);
  border: 0; background: transparent; font: inherit; text-align: left; cursor: pointer; color: var(--text);
}
.body strong { font-size: var(--fs-sm); }
.body span { font-size: var(--fs-sm); color: var(--text-muted); line-height: 1.5; text-wrap: pretty; }
.close { border: 0; background: transparent; padding: 0.6rem 0.75rem; font-size: 1.1rem; line-height: 1; color: var(--text-muted); cursor: pointer; }
.close:hover { color: var(--text); }
@keyframes rise { from { opacity: 0; transform: translateY(6px); } }
@media (prefers-reduced-motion: reduce) { .toast { animation: none; } }
</style>
