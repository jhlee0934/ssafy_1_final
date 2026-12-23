<script setup>
import { computed, nextTick, reactive, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { homeSky, skyLens } from '../sky.js'
import { useBuilderStore } from '../stores/builder.js'
import SkyBackdrop from './SkyBackdrop.vue'

// 주식 빈 칸 → 종목 지도 전환(명세서 5.3 '처음 구성'). 빈 칸은 평소에 막혀 있고, 누르면(사용자 요청 2026-12-23)
// 1) 칸 안에 우주가 서서히 드러나고(window) → 2) 칸이 화면 전체로 넓어지는 동안 하늘이 지도의 시선 자리로 날아가고(expand)
// → 3) 지도의 하늘과 별 하나하나가 겹친 뒤 덮개만 걷는다(out). 하늘은 그대로 있고 패널과 종목 별만 서서히 떠오른다.
// 화면(라우트)이 바뀌어도 끊기지 않게 App.vue에 한 번만 둔다
const builder = useBuilderStore()
const router = useRouter()

const WINDOW_MS = 1100
const EXPAND_MS = 900
const FADE_MS = 900
const PLAIN_MS = 160
// 지도를 못 받았거나 창이 가려져 프레임이 멈춰도 덮개가 남지 않게 이만큼만 기다린다
const LAND_MS = 2200
// 시선이 목표로 다가가는 빠르기(임계 감쇠 스프링). 지도가 뜬 뒤 목표가 바뀌어도 꺾이지 않고 이어 간다
const PULL = 6

// null → 'init'(투명, 칸 자리) → 'window'(칸 자리) → 'expand'(전체 화면) → 'out'(걷힘) → null
const phase = ref(null)
const plain = ref(false)
const size = ref({ w: 0, h: 0 })
const cam = reactive({ x: 0, y: 0, F: 1 })
const lens = computed(() => skyLens(cam))
const clip = computed(() => {
  const r = builder.warp
  if (!r || plain.value || (phase.value !== 'init' && phase.value !== 'window')) return 'inset(0px 0px 0px 0px)'
  return `inset(${r.top}px ${Math.max(0, size.value.w - r.left - r.width)}px ${Math.max(0, size.value.h - r.top - r.height)}px ${r.left}px)`
})
const wait = (ms) => new Promise((r) => setTimeout(r, ms))

// 지도가 뜨기 전의 어림 목표: 종목 탭은 오른쪽 목록(약 424px)과 아래 담기 바가 가려 빈자리 가운데가 왼쪽 위로 치우친다.
// 정확한 자리는 지도가 뜨면 warp.to로 온다
function guess() {
  const { w, h } = size.value
  const wide = w > 768
  return homeSky(w - (wide ? 424 : 0), h - 180, w, h)
}

let frame = 0
// 시선을 옮긴다. 지도의 하늘과 거의 겹치면(2px) 알리고, 남은 만큼은 덮개가 걷히는 동안 마저 좁힌다: 다 멈출 때까지 기다리면 빈 하늘이 1초 넘게 서 있었다
function fly() {
  const speed = { x: 0, y: 0, F: 0 }
  let last = performance.now()
  return new Promise((done) => {
    const step = (now) => {
      const to = builder.warp?.to ?? guess()
      // 지도를 처음 그리느라 멈춘 프레임 뒤에 별이 훌쩍 건너뛰지 않게 한 번에 1/30초까지만 나아간다
      const dt = Math.min(Math.max(now - last, 0) / 1000, 1 / 30) / 4
      last = now
      for (let i = 0; i < 4; i++) {
        for (const k of ['x', 'y', 'F']) {
          speed[k] += (PULL * PULL * (to[k] - cam[k]) - 2 * PULL * speed[k]) * dt
          cam[k] += speed[k] * dt
        }
      }
      if (builder.warp?.to && ['x', 'y', 'F'].every((k) => Math.abs(to[k] - cam[k]) < 2)) done()
      frame = requestAnimationFrame(step)
    }
    frame = requestAnimationFrame(step)
  })
}

watch(() => builder.warp, async (warp) => {
  if (!warp || phase.value) return
  plain.value = window.matchMedia('(prefers-reduced-motion: reduce)').matches
  size.value = { w: window.innerWidth, h: window.innerHeight }
  Object.assign(cam, warp.sky ?? homeSky(size.value.w, size.value.h))
  phase.value = 'init'
  const enter = () => router.push({ path: '/stocks', query: { mode: 'builder' } })
  try {
    await nextTick()
    // 시작 상태를 한 프레임 그린 뒤 단계를 옮겨야 CSS 전환이 돈다
    await wait(30)
    if (plain.value) {
      phase.value = 'expand'
      await wait(PLAIN_MS)
      await enter()
      await nextTick()
      await wait(50)
      builder.warp.open = true
      phase.value = 'out'
      await wait(PLAIN_MS)
      return
    }
    phase.value = 'window'
    await wait(WINDOW_MS)
    phase.value = 'expand'
    const landed = fly().then(() => true)
    await wait(EXPAND_MS)
    await enter()
    const near = await Promise.race([landed, wait(LAND_MS)])
    if (!near && builder.warp.to) Object.assign(cam, builder.warp.to)
    // 지도의 종목 별은 이때부터 떠오른다(ClusterZoomMap veiled)
    builder.warp.open = true
    phase.value = 'out'
    await wait(FADE_MS)
  } finally {
    cancelAnimationFrame(frame)
    phase.value = null
    builder.warp = null
  }
})
</script>

<template>
  <div v-if="phase" class="warp" :class="[phase, { plain }]" :style="{ clipPath: clip }" aria-hidden="true">
    <svg v-if="!plain" :width="size.w" :height="size.h"><SkyBackdrop :lens="lens" :w="size.w" :h="size.h" /></svg>
  </div>
</template>

<style scoped>
/* 머리 띠(30)와 알림(50)까지 덮는다. 날아가는 동안에는 밑의 화면이 눌리지 않게 막고, 걷힐 때는 바로 쓸 수 있게 비킨다 */
.warp {
  position: fixed; inset: 0; z-index: 60; background: var(--surface);
  transition: clip-path 900ms cubic-bezier(0.6, 0, 0.2, 1), opacity 180ms ease;
}
.warp svg { display: block; }
.warp.init { opacity: 0; }
.warp.window { transition: opacity 1000ms ease-in-out; }
.warp.out { opacity: 0; pointer-events: none; transition: opacity 900ms ease; }
/* 움직임 줄이기: 퍼지지 않고 짧게 덮였다 걷힌다 */
.warp.plain { transition: opacity 160ms ease; }
</style>
