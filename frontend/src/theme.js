import { ref } from 'vue'

// 다크 모드(명세서 5.5). <html data-theme>로 styles.css의 변수 묶음을 고른다.
// 저장한 선택이 없으면 시스템 설정을 따르고, 시스템 설정이 바뀌면 따라간다. 첫 그림 전 깜빡임은 index.html의 짧은 스크립트가 막는다
export const THEME_KEY = 'theme'
export const theme = ref('light')

export function resolveTheme(stored, prefersDark) {
  return stored === 'light' || stored === 'dark' ? stored : prefersDark ? 'dark' : 'light'
}

const media = () => (typeof window === 'undefined' ? null : window.matchMedia?.('(prefers-color-scheme: dark)'))
const stored = () => {
  try { return localStorage.getItem(THEME_KEY) } catch { return null }
}

function apply(t) {
  theme.value = t
  document.documentElement.dataset.theme = t
}

export function startTheme() {
  const m = media()
  apply(resolveTheme(stored(), m?.matches))
  m?.addEventListener?.('change', (e) => { if (!stored()) apply(e.matches ? 'dark' : 'light') })
}

export function toggleTheme() {
  const next = theme.value === 'dark' ? 'light' : 'dark'
  try { localStorage.setItem(THEME_KEY, next) } catch { /* 저장이 막힌 브라우저는 이번 창에서만 바꾼다 */ }
  apply(next)
}

// 차트(ECharts·SVG)는 CSS 변수를 직접 못 읽어 여기서 한 번에 꺼낸다. 색 값은 styles.css 한곳에만 둔다(명세서 5.5).
// styles.css는 앱을 붙이기 전에 불러오므로(main.js) 차트를 그릴 때는 늘 값이 있다
export function cssVar(name) {
  if (typeof document === 'undefined') return ''
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim()
}

// theme을 읽어 두어, computed 안에서 부르면 모드를 바꿀 때 차트 색도 다시 계산된다
export function chartColors() {
  void theme.value
  return {
    text: cssVar('--text'), muted: cssVar('--text-muted'), border: cssVar('--border'),
    surface: cssVar('--surface'), track: cssVar('--track'),
    accent: cssVar('--accent'), accentSoft: cssVar('--accent-soft'), compare: cssVar('--compare'),
    stock: cssVar('--asset-stock'), bond: cssVar('--asset-bond'), cash: cssVar('--asset-cash'),
    grades: [1, 2, 3, 4, 5].map((g) => cssVar(`--grade-${g}`)),
    grade3Ring: cssVar('--grade-3-ring'),
  }
}
