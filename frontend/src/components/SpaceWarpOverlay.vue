<script setup>
import { computed, nextTick, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { starField } from '../clusters.js'
import { useBuilderStore } from '../stores/builder.js'

// 주식 빈 칸 → 종목 지도 전환(명세서 5.3 '처음 구성'):
// 1) 빈 칸 안에서 검게 물들고(darken) → 2) 그 네모 칸 안에 성운·별이 먼저 떠오른 뒤(cosmos) →
// 3) 그 창이 화면 전체로 넓어지며 우주로 빨려 들어가고(expand) → 4) 종목 지도로 부드럽게 걷힌다(out).
// 화면(라우트)이 바뀌어도 끊기지 않게 App.vue에 한 번만 둔다
const builder = useBuilderStore()
const router = useRouter()

const DARKEN_MS = 340
const COSMOS_MS = 460
const EXPAND_MS = 680
const FADE_MS = 380
const PLAIN_MS = 160

// null → 'init'(투명, 칸 자리) → 'darken'(검게 물듦, 칸 자리) → 'cosmos'(칸 안에서 우주 보임) → 'expand'(전체 화면 확대) → 'out'(걷힘) → null
const phase = ref(null)
const plain = ref(false)
const size = ref({ w: 0, h: 0 })
const stars = computed(() => (phase.value && !plain.value ? starField(size.value.w, size.value.h) : []))
const framed = computed(() => phase.value === 'init' || phase.value === 'darken' || phase.value === 'cosmos')
const clip = computed(() => {
  const r = builder.warp
  if (!framed.value || plain.value || !r) return 'inset(0px 0px 0px 0px)'
  return `inset(${r.top}px ${Math.max(0, size.value.w - r.left - r.width)}px ${Math.max(0, size.value.h - r.top - r.height)}px ${r.left}px)`
})
const frameStyle = computed(() => {
  const r = builder.warp
  if (!r || plain.value) return null
  return { left: `${r.left}px`, top: `${r.top}px`, width: `${r.width}px`, height: `${r.height}px` }
})
const wait = (ms) => new Promise((r) => setTimeout(r, ms))

watch(() => builder.warp, async (rect) => {
  if (!rect || phase.value) return
  plain.value = window.matchMedia('(prefers-reduced-motion: reduce)').matches
  size.value = { w: window.innerWidth, h: window.innerHeight }
  phase.value = 'init'
  try {
    await nextTick()
    // 시작 상태를 한 프레임 그린 뒤 단계를 옮겨야 CSS 전환이 돈다
    await wait(30)
    if (plain.value) {
      phase.value = 'expand'
      await wait(PLAIN_MS)
      await router.push({ path: '/stocks', query: { mode: 'builder' } })
      await nextTick()
      await wait(50)
      phase.value = 'out'
      await wait(PLAIN_MS)
      return
    }
    phase.value = 'darken'
    await wait(DARKEN_MS)
    phase.value = 'cosmos'
    await wait(COSMOS_MS)
    phase.value = 'expand'
    await wait(EXPAND_MS)
    await router.push({ path: '/stocks', query: { mode: 'builder' } })
    await nextTick()
    // 지도는 제 판의 크기를 잰 다음 프레임에 그려진다
    await wait(70)
    phase.value = 'out'
    await wait(FADE_MS)
  } finally {
    phase.value = null
    builder.warp = null
  }
})
</script>

<template>
  <div v-if="phase" class="warp-root" aria-hidden="true">
    <div class="warp" :class="[phase, { plain }]" :style="{ clipPath: clip }">
      <svg v-if="!plain" class="cosmos-svg" :width="size.w" :height="size.h">
        <defs>
          <radialGradient id="warp-neb-0"><stop offset="0" class="neb-0" stop-opacity="0.28" /><stop offset="1" class="neb-0" stop-opacity="0" /></radialGradient>
          <radialGradient id="warp-neb-1"><stop offset="0" class="neb-1" stop-opacity="0.18" /><stop offset="1" class="neb-1" stop-opacity="0" /></radialGradient>
          <radialGradient id="warp-core" cx="50%" cy="50%" r="50%">
            <stop offset="0" class="neb-0" stop-opacity="0.34" />
            <stop offset="0.55" class="neb-1" stop-opacity="0.14" />
            <stop offset="1" class="neb-0" stop-opacity="0" />
          </radialGradient>
        </defs>
        <ellipse :cx="size.w * 0.42" :cy="size.h * 0.45" :rx="size.w * 0.38" :ry="size.h * 0.42" fill="url(#warp-neb-0)" />
        <ellipse :cx="size.w * 0.7" :cy="size.h * 0.75" :rx="size.w * 0.3" :ry="size.h * 0.3" fill="url(#warp-neb-1)" />
        <ellipse v-if="builder.warp" :cx="builder.warp.left + builder.warp.width / 2" :cy="builder.warp.top + builder.warp.height / 2"
                 :rx="Math.max(builder.warp.width * 0.65, 160)" :ry="Math.max(builder.warp.height * 0.65, 160)" fill="url(#warp-core)" />
        <circle v-for="(s, i) in stars" :key="i" class="star" :cx="s.x" :cy="s.y" :r="s.r" :opacity="s.o" />
      </svg>
    </div>
    <!-- 칸이 검게 물들고 우주가 비치는 동안 테두리에 옅은 빛을 둘러 창문을 강조한다 -->
    <div v-if="frameStyle && (phase === 'darken' || phase === 'cosmos')" class="window-rim" :class="phase" :style="frameStyle" />
  </div>
</template>

<style scoped>
/* 머리 띠(30)와 알림(50)까지 덮는다 */
.warp-root { position: fixed; inset: 0; z-index: 60; pointer-events: none; }
.warp {
  position: fixed; inset: 0; background: var(--surface);
  transition: clip-path 680ms cubic-bezier(0.22, 1, 0.36, 1), opacity 380ms ease;
}
.warp.init { opacity: 0; }
.warp.darken, .warp.cosmos, .warp.expand { opacity: 1; }
.warp.out { opacity: 0; }

.cosmos-svg {
  display: block; transform-origin: center;
  transition: opacity 440ms ease, transform 680ms cubic-bezier(0.22, 1, 0.36, 1);
}
.warp.init .cosmos-svg, .warp.darken .cosmos-svg { opacity: 0; transform: scale(0.92); }
.warp.cosmos .cosmos-svg { opacity: 1; transform: scale(1); }
.warp.expand .cosmos-svg, .warp.out .cosmos-svg { opacity: 1; transform: scale(1.08); }

.window-rim {
  position: fixed; border: 1px solid var(--accent); opacity: 0;
  transition: opacity 320ms ease;
}
.window-rim.darken { opacity: 0.35; }
.window-rim.cosmos { opacity: 0.7; }

/* 움직임 줄이기: 퍼지지 않고 짧게 덮였다 걷힌다 */
.warp.plain { transition: opacity 160ms ease; }
.warp.plain.init { opacity: 0; }
.neb-0 { stop-color: var(--map-neb-1); }
.neb-1 { stop-color: var(--map-neb-2); }
.star { fill: var(--map-star); }
</style>
