<script setup>
import { computed, onBeforeUnmount, onMounted, reactive, ref } from 'vue'
import mark from '../assets/pago-mark.svg'
import { BRAND_MEANING, HOME_PRINCIPLES, HOME_TAGLINE } from '../copy.js'
import { homeSky, skyLens } from '../sky.js'
import SkyBackdrop from './SkyBackdrop.vue'

// 로그인·가입 화면의 틀: 종목 묶음 지도와 같은 하늘(SkyBackdrop 성운·별) 위에
// iOS 리퀴드 글래스 결로 한 방향으로 흐르는 파고(波高) 유리 물결을 깔고 서비스 소개와 유리 카드를 둔다(명세서 5.2)
defineProps({ title: { type: String, required: true } })

const stage = ref(null)
const ocean = ref(null)
const grid = ref(null)
const size = reactive({ w: 0, h: 0 })
// 카드 아래 비워 둔 여백(px). 여백은 CSS(.grid)가 정하고 물결 높이가 이 값을 따른다
let room = 0
const reduceMotion = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches

// 종목 지도와 같은 천구 투영: 성운과 별이 상단·중앙에 풍부하게 걸리도록 시선을 살짝 위로 둔다
const lens = computed(() => (size.w && size.h ? skyLens(homeSky(size.w, size.h * 0.88, size.w, size.h)) : null))

let observer
let raf = 0
let startAt = 0
let palette = null
// 마우스를 움직이면 iOS 유리처럼 파도 마루의 빛 축이 부드럽게 따라간다(0~1 정규화 x)
const light = { target: 0.36, x: 0.36 }
let gaugeY = null

const parseHex = (hex) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16))
const rgba = (rgb, a) => `rgba(${rgb[0]}, ${rgb[1]}, ${rgb[2]}, ${a})`
const mixRgb = (a, b, t) => [
  Math.round(a[0] + (b[0] - a[0]) * t),
  Math.round(a[1] + (b[1] - a[1]) * t),
  Math.round(a[2] + (b[2] - a[2]) * t),
]

function readPalette() {
  const s = getComputedStyle(document.documentElement)
  const pick = (name) => parseHex(s.getPropertyValue(name).trim())
  return {
    surface: pick('--surface'),
    bg: pick('--background'),
    neb1: pick('--map-neb-1'),
    neb2: pick('--map-neb-2'),
    bond: pick('--group-bond'),
    accent: pick('--accent'),
    accentStrong: pick('--accent-strong'),
    star: pick('--map-star'),
    white: pick('--map-white'),
    muted: pick('--text-muted'),
  }
}

// iOS 리퀴드 글래스 스타일의 넓고 매끈한 5겹 유리 파동.
// 잔진동 없이 긴 파장 2개만 겹치고, 모든 층이 (k*x - v*t)로 왼쪽 → 오른쪽 한 방향으로만 유유히 흐른다
const RIBBONS = [
  { y: 0.74, amp: 0.068, k1: 0.92, k2: 1.58, speed: 0.24, phase: 0.4, tint: 'neb1', fillA: 0.16, rimA: 0.24, glow: 22, w: 0.9, silk: 0 },
  { y: 0.785, amp: 0.078, k1: 1.05, k2: 1.82, speed: 0.34, phase: 1.7, tint: 'neb2', fillA: 0.2, rimA: 0.34, glow: 28, w: 1.1, silk: 1 },
  { y: 0.835, amp: 0.088, k1: 0.86, k2: 1.46, speed: 0.46, phase: 3.1, tint: 'bond', fillA: 0.24, rimA: 0.56, glow: 36, w: 1.4, silk: 2, hero: true },
  { y: 0.89, amp: 0.074, k1: 1.14, k2: 1.94, speed: 0.58, phase: 4.5, tint: 'accent', fillA: 0.22, rimA: 0.44, glow: 30, w: 1.25, silk: 1 },
  { y: 0.945, amp: 0.056, k1: 0.78, k2: 1.32, speed: 0.72, phase: 5.6, tint: 'neb1', fillA: 0.26, rimA: 0.32, glow: 24, w: 1.0, silk: 0 },
]

const HERO = RIBBONS.find((r) => r.hero)
// 이름표가 마루 위로 차지하는 높이: 띄운 간격 16px + 글자 12px
const LABEL_H = 28

function ribbonY(x, w, h, r, t, phaseOffset = 0) {
  const nx = x / Math.max(w, 720)
  const a1 = nx * Math.PI * 2 * r.k1 - t * r.speed + r.phase + phaseOffset
  const a2 = nx * Math.PI * 2 * r.k2 - t * r.speed * 1.45 + r.phase * 1.6 + phaseOffset * 1.3
  const env = 0.84 + 0.16 * Math.sin(nx * Math.PI * 1.1 - t * r.speed * 0.42 + r.phase)
  // 완만한 곡선 위주로 마루만 살짝 살려 유리 리본처럼 매끈하게 만든다
  const wave = Math.sin(a1) * 0.64 + Math.sin(a2) * 0.28 + Math.cos(a1 - a2 * 0.5) * 0.08
  return h * r.y - wave * h * r.amp * env
}

function drawOcean(t) {
  const canvas = ocean.value
  if (!canvas || !size.w || !size.h) return
  const ctx = canvas.getContext('2d')
  if (!ctx) return
  palette ??= readPalette()
  const c = palette
  const { w } = size
  // 물결 자리는 높이의 비율이라, 판이 길어지는 휴대폰 가입 화면에서는 주 물결과 이름표가 카드 뒤로 올라간다.
  // 이름표가 가장 높이 올라와도 카드 아래 여백 안에 들도록 비율을 곱하는 높이에 상한을 둔다
  const h = Math.min(size.h, Math.max(0, room - LABEL_H) / (1 - HERO.y + HERO.amp))
  const dpr = Math.min(window.devicePixelRatio || 1, 2)
  const cw = Math.round(w * dpr)
  const ch = Math.round(size.h * dpr)
  if (canvas.width !== cw || canvas.height !== ch) {
    canvas.width = cw
    canvas.height = ch
  }
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
  ctx.clearRect(0, 0, w, size.h)
  // 아래 좌표는 모두 판 바닥에 붙인 높이 h의 띠를 기준으로 한다
  ctx.translate(0, size.h - h)

  // 마우스 광원 축을 부드럽게 추적
  light.x += (light.target - light.x) * 0.06
  const lx = w * light.x

  // 1. 수면 아래에서 은은하게 올라오는 앰비언트 반사광(하드 수평선 없이 성운과 자연스럽게 이어진다)
  ctx.save()
  ctx.translate(lx, h * 0.84)
  ctx.scale(1, 0.34)
  const ambientR = Math.max(w * 0.62, 520)
  const ambient = ctx.createRadialGradient(0, 0, 0, 0, 0, ambientR)
  ambient.addColorStop(0, rgba(c.bond, 0.17))
  ambient.addColorStop(0.35, rgba(c.neb1, 0.13))
  ambient.addColorStop(0.7, rgba(c.neb2, 0.05))
  ambient.addColorStop(1, rgba(c.surface, 0))
  ctx.fillStyle = ambient
  ctx.beginPath()
  ctx.arc(0, 0, ambientR, 0, Math.PI * 2)
  ctx.fill()
  ctx.restore()

  const segs = Math.max(90, Math.min(200, Math.round(w / 8)))
  const dx = w / segs
  const gaugeX = w * (w < 768 ? 0.25 : 0.21)
  let heroY = h * 0.83
  let heroBase = h * 0.88

  // 2. 5겹 iOS 리퀴드 글래스 리본 (뒤 → 앞)
  for (let idx = 0; idx < RIBBONS.length; idx++) {
    const r = RIBBONS[idx]
    const tint = c[r.tint]
    const pts = new Float32Array((segs + 1) * 2)
    let minY = h
    for (let i = 0; i <= segs; i++) {
      const x = i * dx
      const y = ribbonY(x, w, h, r, t)
      pts[i * 2] = x
      pts[i * 2 + 1] = y
      if (y < minY) minY = y
    }

    if (r.hero) {
      heroY = ribbonY(gaugeX, w, h, r, t)
      heroBase = h * r.y + h * r.amp * 0.45
    }

    // (a) 반투명 유리 몸체: 상단은 청록·사파이어 유리 굴절, 아래는 어두운 반투명 유리로 뒤 성운과 앞뒤 리본이 은은히 비친다
    ctx.beginPath()
    ctx.moveTo(0, h + 4)
    ctx.lineTo(pts[0], pts[1])
    for (let i = 1; i <= segs; i++) ctx.lineTo(pts[i * 2], pts[i * 2 + 1])
    ctx.lineTo(w, h + 4)
    ctx.closePath()

    const bodyDepth = Math.max(120, h - minY)
    const bodyGrad = ctx.createLinearGradient(0, minY, 0, minY + bodyDepth)
    bodyGrad.addColorStop(0, rgba(mixRgb(tint, c.accent, 0.35), r.fillA))
    bodyGrad.addColorStop(0.18, rgba(tint, r.fillA * 0.52))
    bodyGrad.addColorStop(0.55, rgba(c.bg, 0.48 + idx * 0.08))
    bodyGrad.addColorStop(1, rgba(c.surface, 0.72 + idx * 0.06))
    ctx.fillStyle = bodyGrad
    ctx.fill()

    // (b) 유리 내부 실크 결(hero 및 중간 리본 안쪽에 얇은 위상 차 곡선을 얹어 흐르는 액체 유리 질감 형성)
    if (r.silk > 0) {
      ctx.save()
      ctx.globalCompositeOperation = 'screen'
      for (let s = 1; s <= r.silk; s++) {
        ctx.beginPath()
        const yOff = s * 11
        for (let i = 0; i <= segs; i++) {
          const x = i * dx
          const y = ribbonY(x, w, h, r, t, -s * 0.22) + yOff
          if (i === 0) ctx.moveTo(x, y)
          else ctx.lineTo(x, y)
        }
        const silkGrad = ctx.createLinearGradient(0, 0, w, 0)
        const sAlpha = (r.hero ? 0.16 : 0.09) / s
        silkGrad.addColorStop(0, rgba(tint, 0))
        silkGrad.addColorStop(Math.max(0.08, light.x - 0.34), rgba(c.accent, sAlpha * 0.5))
        silkGrad.addColorStop(Math.min(0.92, Math.max(0.08, light.x)), rgba(c.star, sAlpha))
        silkGrad.addColorStop(Math.min(0.95, light.x + 0.38), rgba(c.bond, sAlpha * 0.45))
        silkGrad.addColorStop(1, rgba(tint, 0))
        ctx.strokeStyle = silkGrad
        ctx.lineWidth = 0.8
        ctx.stroke()
      }
      ctx.restore()
    }

    // (c) 마루 내부 스페큘러 반사 띠 + 프레넬 유리 테두리(screen 합성으로 iOS 유리 굴절광 구현)
    ctx.save()
    ctx.globalCompositeOperation = 'screen'

    // 마루 바로 아래로 부드럽게 퍼지는 유리 내부 광띠(ribbon bevel)
    ctx.beginPath()
    ctx.moveTo(pts[0], pts[1])
    for (let i = 1; i <= segs; i++) ctx.lineTo(pts[i * 2], pts[i * 2 + 1])
    for (let i = segs; i >= 0; i--) ctx.lineTo(pts[i * 2], pts[i * 2 + 1] + r.glow)
    ctx.closePath()
    const bevel = ctx.createLinearGradient(0, minY, 0, minY + r.glow * 2.2)
    bevel.addColorStop(0, rgba(mixRgb(tint, c.white, 0.45), r.rimA * 0.32))
    bevel.addColorStop(0.55, rgba(tint, r.rimA * 0.08))
    bevel.addColorStop(1, rgba(tint, 0))
    ctx.fillStyle = bevel
    ctx.fill()

    // 광원 축(light.x)을 중심으로 매끈하게 빛나는 프레넬 림(Rim) 하이라이트
    const rimGrad = ctx.createLinearGradient(0, 0, w, 0)
    const leftStop = Math.max(0.04, light.x - 0.38)
    const centerStop = Math.min(0.94, Math.max(0.06, light.x))
    const rightStop = Math.min(0.96, light.x + 0.4)
    rimGrad.addColorStop(0, rgba(tint, 0.04))
    rimGrad.addColorStop(leftStop, rgba(c.accent, r.rimA * 0.45))
    rimGrad.addColorStop(centerStop, rgba(c.white, Math.min(0.92, r.rimA * 1.25)))
    rimGrad.addColorStop(rightStop, rgba(c.bond, r.rimA * 0.48))
    rimGrad.addColorStop(1, rgba(tint, 0.04))

    // 부드러운 외곽 광륜
    ctx.beginPath()
    ctx.moveTo(pts[0], pts[1])
    for (let i = 1; i <= segs; i++) ctx.lineTo(pts[i * 2], pts[i * 2 + 1])
    ctx.strokeStyle = rimGrad
    ctx.lineWidth = r.w * 4.5
    ctx.globalAlpha = r.hero ? 0.22 : 0.12
    ctx.stroke()

    // 유리 모서리를 가르는 날렵한 1px대 스페큘러 선
    ctx.globalAlpha = 1
    ctx.strokeStyle = rimGrad
    ctx.lineWidth = r.w
    ctx.stroke()
    ctx.restore()
  }

  // 3. 하단 경계 부드러운 심도 페이드
  const footH = h * 0.1
  const foot = ctx.createLinearGradient(0, h - footH, 0, h)
  foot.addColorStop(0, rgba(c.surface, 0))
  foot.addColorStop(1, rgba(c.surface, 0.65))
  ctx.fillStyle = foot
  ctx.fillRect(0, h - footH, w, footH)

  // 4. 절제된 파고(波高) 유리 진주 인디케이터: 흐르는 주 리본 위 한 지점의 높이를 고요하게 비춘다
  // 움직임 줄이기면 크기가 바뀔 때 한 번만 그리므로 따라갈 다음 프레임이 없다
  gaugeY = gaugeY === null || reduceMotion ? heroY : gaugeY + (heroY - gaugeY) * 0.14
  const railBot = Math.min(h - 14, Math.max(heroBase, heroY + 28))
  const rail = ctx.createLinearGradient(gaugeX, heroY + 4, gaugeX, railBot)
  rail.addColorStop(0, rgba(c.white, 0.55))
  rail.addColorStop(1, rgba(c.accent, 0))
  ctx.strokeStyle = rail
  ctx.lineWidth = 0.85
  ctx.beginPath()
  ctx.moveTo(gaugeX, heroY + 4)
  ctx.lineTo(gaugeX, railBot)
  ctx.stroke()

  ctx.save()
  ctx.globalCompositeOperation = 'screen'
  const halo = ctx.createRadialGradient(gaugeX, heroY, 0, gaugeX, heroY, 12)
  halo.addColorStop(0, rgba(c.white, 0.85))
  halo.addColorStop(0.28, rgba(c.accentStrong, 0.42))
  halo.addColorStop(1, rgba(c.accent, 0))
  ctx.fillStyle = halo
  ctx.beginPath()
  ctx.arc(gaugeX, heroY, 12, 0, Math.PI * 2)
  ctx.fill()
  ctx.restore()

  ctx.fillStyle = rgba(c.white, 0.95)
  ctx.beginPath()
  ctx.arc(gaugeX, heroY, 2.1, 0, Math.PI * 2)
  ctx.fill()

  ctx.font = '500 12px Pretendard Variable, Pretendard, system-ui, sans-serif'
  ctx.fillStyle = rgba(c.muted, 0.78)
  ctx.textAlign = 'center'
  ctx.fillText(BRAND_MEANING, gaugeX, Math.min(heroY, gaugeY) - 16)
}

function onPointerMove(e) {
  if (e.pointerType !== 'mouse' || !size.w) return
  // 가장자리까지 극단으로 치우치지 않게 0.2~0.8 범위로 부드럽게 제한
  light.target = 0.2 + (e.clientX / size.w) * 0.6
}

function tick(now) {
  if (!startAt) startAt = now
  if (!document.hidden) drawOcean((now - startAt) / 1000)
  raf = requestAnimationFrame(tick)
}

onMounted(() => {
  observer = new ResizeObserver(([e]) => {
    Object.assign(size, { w: Math.round(e.contentRect.width), h: Math.round(e.contentRect.height) })
    room = parseFloat(getComputedStyle(grid.value).paddingBottom)
    if (reduceMotion) drawOcean(1.2)
  })
  observer.observe(stage.value)
  if (!reduceMotion) raf = requestAnimationFrame(tick)
})
onBeforeUnmount(() => {
  observer?.disconnect()
  cancelAnimationFrame(raf)
})
</script>

<template>
  <div ref="stage" class="stage" @pointermove="onPointerMove">
    <svg v-if="lens" class="sky" :width="size.w" :height="size.h" aria-hidden="true">
      <SkyBackdrop :lens="lens" :w="size.w" :h="size.h" />
    </svg>
    <canvas ref="ocean" class="ocean" aria-hidden="true" />
    <div ref="grid" class="grid">
      <section class="intro" aria-labelledby="intro-title">
        <p class="brand-big"><img :src="mark" alt="" width="48" height="48" /><span class="ko">파고</span><span class="en" aria-hidden="true">PAGO</span></p>
        <h1 id="intro-title">{{ HOME_TAGLINE }}</h1>
        <ul>
          <li v-for="p in HOME_PRINCIPLES" :key="p.title">{{ p.text }}</li>
        </ul>
      </section>
      <section class="glass card" aria-labelledby="auth-title">
        <h2 id="auth-title">{{ title }}</h2>
        <slot />
      </section>
    </div>
  </div>
</template>

<style scoped>
/* 판은 창 높이를 채우고 내용이 길면 따라 자란다(height가 아니라 min-height). 하늘이 넘치는 부분만 자른다 */
.stage { position: relative; min-height: 100dvh; overflow: hidden; background: var(--surface); color: var(--text); }
.sky, .ocean { position: absolute; inset: 0; display: block; pointer-events: none; }
.ocean { width: 100%; height: 100%; }

/* 아래 여백은 파도 수평선과 이름표가 카드에 가리지 않게 비워 둔 자리다. 낮은 창에서 30vh가 파도 높이보다 작아지지 않게 바닥을 둔다 */
.grid {
  position: relative; z-index: 1; display: grid; grid-template-columns: minmax(0, 1fr) 24rem; gap: var(--space-4) 4rem; align-items: center;
  max-width: 64rem; min-height: 100dvh; margin: 0 auto; padding: 3rem var(--space-4) max(30vh, 11rem);
}
.brand-big { display: flex; align-items: center; gap: 0.75rem; margin: 0 0 var(--space-4); }
.brand-big .ko { font-weight: 700; letter-spacing: -0.02em; }
.brand-big .en { font-size: var(--fs-sm); font-weight: 600; letter-spacing: 0.2em; color: var(--text-muted); }
.intro h1 { max-width: 26rem; margin: 0 0 var(--space-3); line-height: 1.6; text-wrap: pretty; }
.intro ul { max-width: 26rem; margin: 0; padding: 0; list-style: none; color: var(--text-muted); }
.intro li { padding: 0.625rem 0; border-top: 1px solid var(--map-line); text-wrap: pretty; }

/* 지도의 유리 패널과 같은 면. 안의 입력 칸 테두리(--border)와 단차(--background)는 유리 위에서 보이게 밝힌다 */
.glass {
  background: var(--map-panel); backdrop-filter: blur(18px); -webkit-backdrop-filter: blur(18px); border: 1px solid var(--map-line);
  border-radius: var(--radius-lg); box-shadow: inset 0 1px 0 rgb(255 255 255 / 0.12);
  --border: rgb(255 255 255 / 0.2); --background: rgb(255 255 255 / 0.06);
}
.card { padding: 1.75rem; }
.card h2 { margin: 0 0 var(--space-3); }
.card :slotted(p.muted) { margin: var(--space-3) 0 0; }
.card :slotted(p.muted + p.muted) { margin-top: var(--space-1); }

@media (max-width: 48rem) {
  .grid { grid-template-columns: minmax(0, 1fr); align-items: start; padding: var(--space-4) var(--space-3) 16rem; }
  .brand-big { margin-bottom: var(--space-3); }
}
</style>
