import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync, readdirSync, statSync } from 'node:fs'
import { join, relative, sep } from 'node:path'
import { fileURLToPath } from 'node:url'
import { HOT, PEAK, SHADE, SHADE_TINT } from './glass.js'
import { mix } from './portfolio.js'

// 화면 규칙(명세서 5.5)을 파일 내용으로 확인한다
const SRC = fileURLToPath(new URL('.', import.meta.url))
// 떠 있는 요소(드롭다운, 토스트, 툴팁, 점검 느낌표 목록 .check-pop, 대화상자, 트리맵 칸 아래 정보·수량 입력 창)만 그림자를 쓴다
const SHADOW_OK = new Set(['styles.css', 'components/AlertToasts.vue', 'components/SearchBox.vue', 'components/Term.vue', 'components/portfolio/HoldingsTreemap.vue', 'components/portfolio/LeaveDialog.vue'])
// 이모지와 장식 기호(체크, 반짝이, 경고, 세모 화살표, 엑스, 동그라미 i, 괘선). 화살표 →, 가운뎃점 ·, 빼기 −, 곱하기 ×는 글자로 쓴다
const PICTO = /[\u2300-\u23FF\u2460-\u24FF\u2500-\u257F\u25A0-\u25FF\u2600-\u27BF\u2B00-\u2BFF\uFE0F]|[\u{1F000}-\u{1FAFF}]/u
const MOTION_PROPS = new Set(['opacity', 'color', 'background-color', 'border-color', 'fill', 'box-shadow'])

function walk(dir) {
  return readdirSync(dir).flatMap((name) => {
    const p = join(dir, name)
    return statSync(p).isDirectory() ? walk(p) : [p]
  })
}
const files = walk(SRC)
  .map((p) => ({ path: p, rel: relative(SRC, p).split(sep).join('/') }))
  .filter((f) => /\.(vue|css|js)$/.test(f.rel) && !f.rel.endsWith('.test.js'))
  .map((f) => ({ ...f, text: readFileSync(f.path, 'utf8') }))

// 걸린 곳을 '파일:줄 내용'으로 모은다
function hits(re, pick = () => true) {
  const out = []
  for (const f of files.filter(pick)) {
    f.text.split('\n').forEach((line, i) => {
      if (re.test(line)) out.push(`${f.rel}:${i + 1} ${line.trim()}`)
    })
  }
  return out
}

// 2차 개편에서 완화한 예외: 종목 탭의 묶음 지도(지도 컴포넌트와 그 위 유리 패널을 둔 화면)는 어두운 우주 판이라 반투명 영역(방사형 그라데이션)·흐린 종목 점·유리 패널(블러)과
// 별 반짝임·내 묶음 고리·고른 묶음 궤도 애니메이션, 깊이별 이동과 종목 점 반짝임·빛 번짐·광점·십자 빛·겹침 블룸(JMC-102)을 쓴다(사용자 요청, 명세서 5.5). 그 파일들 밖에서는 여전히 금지다.
// SkyBackdrop은 지도의 하늘(성운·별)만 떼어 낸 것이고 트리맵 뒤와 빈 칸 → 지도 전환도 이것을 쓴다(사용자 요청 2026-12-23)
const SPACE_MAP = new Set(['components/clusters/ClusterZoomMap.vue', 'views/StocksView.vue', 'components/SkyBackdrop.vue'])
// 트리맵에서 집어 든 칸은 뒤 화면을 뿌옇게 비추는 불투명 유리다(사용자 요청 2026-12-23)
// 알림 서랍은 지도 위에서만 유리 패널(블러)로 보인다(사용자 결정 2026-12-22). 그라데이션은 여전히 금지다
const GLASS = new Set(['components/AlertDrawer.vue', 'components/portfolio/HoldingsTreemap.vue'])
// 로그인·가입 화면은 지도와 같은 하늘(성운 그라데이션·유리 카드·파고 물결 VFX)을 깐다(사용자 결정 2026-12-22, 명세서 5.5)
const SKY = new Set(['components/AuthStage.vue'])
// 처음 시작하는 사용자에게 종목 탭 사이드바의 참고 종목을 흐르는 빛(그라데이션 스윕)으로 강조한다(사용자 요청 2026-12-22)
// styles.css는 자리 표시(.skeleton)의 옅은 빛 한 줄만이다(아래 테스트가 센다)
const SHIMMER = new Set(['styles.css', 'components/stocks/StockPaneList.vue', 'components/clusters/ClusterDetail.vue'])

test('그라데이션·블러를 쓰지 않는다(종목 묶음 지도·알림 서랍 유리·로그인 하늘·빛 흐름 예외)', () => {
  assert.deepEqual(hits(/gradient|backdrop-filter|blur\(/i, (f) => !SPACE_MAP.has(f.rel) && !GLASS.has(f.rel) && !SKY.has(f.rel) && !SHIMMER.has(f.rel)), [])
  assert.deepEqual(hits(/gradient/i, (f) => GLASS.has(f.rel)), [])
  const shared = hits(/gradient/i, (f) => f.rel === 'styles.css')
  assert.ok(shared.length === 1 && shared[0].includes('.skeleton::after'), shared.join())
  assert.deepEqual(hits(/backdrop-filter|blur\(/i, (f) => SHIMMER.has(f.rel)), [])
})

test('이모지·장식 기호를 쓰지 않는다', () => {
  assert.deepEqual(hits(PICTO), [])
})

test('그림자는 떠 있는 요소(--shadow-pop)와 포커스 링(--shadow-focus)에만 쓴다(안쪽 테두리 inset은 그림자가 아니다)', () => {
  const bad = hits(/box-shadow\s*:/).filter((h) => !/inset/.test(h))
    .filter((h) => !/var\(--shadow-focus\)/.test(h))
    .filter((h) => !(SHADOW_OK.has(h.split(':')[0]) && /var\(--shadow-pop\)/.test(h)))
  assert.deepEqual(bad, [])
})

test('모서리 반경은 정의된 토큰(--radius-*)과 50%·0만 쓴다', () => {
  const tokenVal = /^(?:(?:var\(--radius-(?:xs|sm|md|lg|pill)\)|50%|0)(?:\s+|$))+$/
  const bad = hits(/border-radius\s*:/).filter((h) => {
    const val = h.match(/border-radius\s*:\s*([^;}"]+)/)?.[1]?.trim() ?? ''
    return !tokenVal.test(val)
  })
  assert.deepEqual(bad, [])
})

test('글자 크기는 다섯 토큰만 쓴다(성과 보기의 곁 숫자 --fs-metric 예외)', () => {
  const bad = hits(/font-size\s*:/, (f) => !f.rel.endsWith('.js'))
    .filter((h) => !/font-size\s*:\s*(var\(--fs-(sm|md|h2|h1|lg)\)|inherit)/.test(h))
    // 주인공 숫자 옆 두 값에만 쓰는 중간 크기(사용자 결정 2026-12-23). 다른 화면으로 번지면 위계가 흐려진다
    .filter((h) => !/^components\/performance\/PerformancePanel\.vue:.*font-size\s*:\s*var\(--fs-metric\)/.test(h))
  assert.deepEqual(bad, [])
})

// 2차 개편에서 완화한 예외(사용자 요청, 명세서 5.5): 트리맵에서 놓은 칸이 제자리로 돌아가는 탄성 이동과,
// 맞바꾸기·크기 조절 뒤 칸이 새 자리·크기로 미끄러지는 이동(위치·폭·높이, 500ms 이하)
const MOTION_EXCEPTIONS = new Set(['components/portfolio/HoldingsTreemap.vue transition: transform 420ms cubic-bezier(0.34, 1.56, 0.64, 1)'])
// 처음 구성: 주식 빈 칸에 비치던 하늘이 화면 전체로 퍼지는 전환, 종목 상세 폴드 펼침(SmoothFold)
const LAYOUT_MOTION = {
  'styles.css': { props: new Set(['transform']), ms: 150 },
  'components/portfolio/HoldingsTreemap.vue': { props: new Set(['transform', 'width', 'height']), ms: 500 },
  'components/SpaceWarpOverlay.vue': { props: new Set(['clip-path', 'opacity']), ms: 1000 },
  'components/SmoothFold.vue': { props: new Set(['grid-template-rows', 'opacity', 'transform', 'color']), ms: 260 },
  'components/clusters/ClusterZoomMap.vue': { props: new Set(['opacity', 'stroke-opacity', 'stroke']), ms: 300 },
}

// 공용 모션 토큰(사용자 요청 2026-12-23). 자리·크기가 바뀌는 전환은 이 토큰으로만 쓴다.
// 토큰은 움직임 줄이기 설정에서 0ms·none이 되므로, 토큰을 쓴 곳은 파일마다 따로 끄지 않아도 된다
const TOKEN_PROPS = new Set([...MOTION_PROPS, 'transform', 'width', 'left', 'right', 'flex-grow', 'overlay', 'display'])
const MOTION_CSS = readFileSync(join(SRC, 'styles.css'), 'utf8')

test('공용 모션 토큰은 300ms 이하이고 움직임 줄이기 설정에서 모두 꺼진다', () => {
  const names = [...MOTION_CSS.matchAll(/^ {2}(--[ta]-[\w]+):/gm)].map((m) => m[1])
  assert.ok(names.length >= 6)
  const off = MOTION_CSS.match(/@media \(prefers-reduced-motion: reduce\) \{\s*:root \{([^}]*)\}/)[1]
  for (const n of names) assert.match(off, new RegExp(`${n}: (0ms|none);`), n)
  for (const m of MOTION_CSS.matchAll(/^ {2}--t-\w+: (\d+)ms/gm)) assert.ok(Number(m[1]) <= 300, m[0])
})

// 즐겨찾기 별·진단 비교 좌우 분할·사이드바 빛 흐름·로그인 파고 물결 VFX 예외(사용자 요청 2026-12-22)
const KEYFRAME_TRANSFORM_OK = new Set([
  'styles.css', // 공용 등장 움직임(pop-in, page-in, shimmer)
  'components/StarButton.vue', 'components/portfolio/TreemapCompareStage.vue',
  'components/stocks/StockPaneList.vue', 'components/clusters/ClusterDetail.vue',
])
const VFX_KEYFRAMES_OK = new Set([...SPACE_MAP, 'components/AuthStage.vue'])

test('움직임은 색·투명도만 200ms 이하로, 자리·크기는 공용 토큰이나 정해 둔 예외로만', () => {
  const bad = []
  for (const f of files) {
    const allowed = KEYFRAME_TRANSFORM_OK.has(f.rel) ? ['opacity', 'transform'] : ['opacity']
    for (const m of VFX_KEYFRAMES_OK.has(f.rel) ? [] : f.text.matchAll(/@keyframes\s+[\w-]+\s*\{([\s\S]*?)\}\s*\}/g)) {
      const props = [...m[1].matchAll(/([a-z-]+)\s*:/g)].map((x) => x[1])
      if (props.some((p) => !allowed.includes(p))) bad.push(`${f.rel} @keyframes ${props.join(',')}`)
    }
    for (const m of f.text.matchAll(/transition\s*:\s*([^;}"]+)/g)) {
      if (m[1].trim() === 'none' || MOTION_EXCEPTIONS.has(`${f.rel} transition: ${m[1].trim()}`)) continue
      // cubic-bezier(…) 안의 쉼표로 나뉘지 않게 먼저 지운다
      for (const part of m[1].replace(/cubic-bezier\([^)]*\)/g, 'ease').split(',')) {
        const [prop, dur] = part.trim().split(/\s+/)
        if (/^var\(--t-(fade|move)\)$/.test(dur)) {
          if (!TOKEN_PROPS.has(prop)) bad.push(`${f.rel} transition: ${part.trim()}`)
          continue
        }
        const ms = dur?.endsWith('ms') ? parseFloat(dur) : parseFloat(dur) * 1000
        const own = LAYOUT_MOTION[f.rel]
        const layout = own?.props.has(prop) && ms <= own.ms
        if (!layout && (!MOTION_PROPS.has(prop) || !(ms <= 200))) bad.push(`${f.rel} transition: ${part.trim()}`)
      }
    }
  }
  assert.deepEqual(bad, [])
})

test('묶음 지도의 끝없는 애니메이션은 합성 레이어를 만드는 속성을 쓰지 않는다', () => {
  // opacity·transform을 쓰면 최대 확대에서 거대한 레이어가 수십 장 생겨 끌 때 화면이 깨졌다(2026-12-23)
  const css = files.find((f) => f.rel === 'components/clusters/ClusterZoomMap.vue').text
  const endless = [...css.matchAll(/animation:\s*([\w-]+)[^;]*\binfinite\b/g)].map((m) => m[1])
  assert.ok(endless.length >= 7)
  for (const name of new Set(endless)) {
    const frames = css.match(new RegExp(`@keyframes ${name} (.*)`))[1]
    assert.doesNotMatch(frames, /[{\s](opacity|transform|filter)\s*:/, name)
  }
})

// #rrggbb를 색상(도)과 채도로 바꿔 보라·남보라(250~300도)를 잡는다
function hsl(hex) {
  const [r, g, b] = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255)
  const max = Math.max(r, g, b); const min = Math.min(r, g, b); const d = max - min
  if (d === 0) return { h: 0, s: 0 }
  const l = (max + min) / 2
  const s = d / (1 - Math.abs(2 * l - 1))
  const h = max === r ? ((g - b) / d) % 6 : max === g ? (b - r) / d + 2 : (r - g) / d + 4
  return { h: (h * 60 + 360) % 360, s }
}

test('보라색을 쓰지 않고, .vue에는 hex 색을 직접 쓰지 않는다', () => {
  const purple = []
  for (const f of files) {
    for (const m of f.text.matchAll(/#[0-9a-fA-F]{6}\b/g)) {
      const { h, s } = hsl(m[0])
      if (h >= 250 && h <= 300 && s >= 0.25) purple.push(`${f.rel} ${m[0]}`)
    }
  }
  assert.deepEqual(purple, [])
  assert.deepEqual(hits(/#[0-9a-fA-F]{3,6}\b/, (f) => f.rel.endsWith('.vue')), [])
})

// 다크 단일 테마(명세서 5.5): 글자 토큰이 바탕 위에서 읽히는지 styles.css의 :root 값으로 계산한다(WCAG 대비)
const TOKENS = Object.fromEntries(
  [...files.find((f) => f.rel === 'styles.css').text.match(/:root\s*\{([\s\S]*?)\n\}/)[1].matchAll(/(--[\w-]+)\s*:\s*(#[0-9a-fA-F]{6})\b/g)]
    .map((m) => [m[1], m[2]]),
)
function luminance(hex) {
  const [r, g, b] = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255)
    .map((c) => (c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4))
  return 0.2126 * r + 0.7152 * g + 0.0722 * b
}
const PAIRS = [
  ['--text', '--surface'], ['--text', '--background'], ['--text', '--surface-elevated'], ['--text', '--surface-hover'],
  ['--text-muted', '--surface'], ['--text-muted', '--background'], ['--text-muted', '--surface-elevated'],
  ['--accent', '--surface'], ['--accent', '--background'], ['--on-accent', '--accent'], ['--accent-strong', '--accent-soft'], ['--on-ink', '--ink'],
  ['--header-muted', '--header-bg'], ['--danger', '--surface'], ['--danger', '--danger-bg'],
  ['--rise', '--surface'], ['--fall', '--surface'],
  ['--profile-stable', '--surface'], ['--profile-neutral', '--surface'], ['--profile-aggressive', '--surface'],
]

test('글자 토큰은 바탕 위 대비 4.5:1 이상이다', () => {
  for (const [fg, bg] of PAIRS) {
    const [a, b] = [luminance(TOKENS[fg]), luminance(TOKENS[bg])].sort((x, y) => y - x)
    const ratio = (a + 0.05) / (b + 0.05)
    assert.ok(ratio >= 4.5, `${fg} on ${bg} ${ratio.toFixed(2)}`)
  }
})

test('트리맵 글자 뒤 유리는 두 빛의 한가운데가 겹쳐도 흰 글자 대비 4.5:1 이상이다', () => {
  const glass = TOKENS['--glass']
  const tiles = [1, 2, 3, 4, 5].map((g) => TOKENS[`--tile-${g}`])
  for (const own of tiles) for (const other of tiles) {
    const lit = mix(mix(glass, own, PEAK), other, PEAK)
    // 제 불빛의 흰 알맹이가 글자 바로 뒤로 온 경우
    const core = mix(mix(glass, own, PEAK), mix(own, '#ffffff', HOT), HOT)
    for (const under of [lit, core]) {
      const ratio = 1.05 / (luminance(mix(under, mix(glass, own, SHADE_TINT), SHADE)) + 0.05)
      assert.ok(ratio >= 4.5, `${own} ${other} ${ratio.toFixed(2)}`)
    }
  }
})

test('테마는 한 벌이다', () => {
  assert.deepEqual(hits(/data-theme|prefers-color-scheme/), [])
})

test('v-html·innerHTML은 API가 이스케이프한 검색 강조에만 쓴다', () => {
  // 명세서 4.3: highlight는 API가 이름을 이스케이프한 뒤 <em>만 넣은 값이다. 다른 값을 HTML로 그리면 종목명·기사 제목이 그대로 실행된다
  const used = hits(/v-html="|innerHTML\s*=/).map((h) => h.replace(/:\d+ /, ' '))
  assert.deepEqual(used, ['components/SearchBox.vue <span v-if="item.highlight" class="name" v-html="item.highlight" />'])
})

test('접는 칸은 SmoothFold만 쓴다(명세서 5.5)', () => {
  assert.deepEqual(hits(/<details|<summary/), [])
})
