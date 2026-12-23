// 차트(ECharts·SVG)는 CSS 변수를 직접 못 읽어 여기서 한 번에 꺼낸다. 색 값은 styles.css 한곳에만 둔다(명세서 5.5).
// styles.css는 앱을 붙이기 전에 불러오므로(main.js) 차트를 그릴 때는 늘 값이 있다
export function cssVar(name) {
  if (typeof document === 'undefined') return ''
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim()
}

export function chartColors() {
  return {
    text: cssVar('--text'), muted: cssVar('--text-muted'), border: cssVar('--border'),
    surface: cssVar('--surface'), background: cssVar('--background'), track: cssVar('--track'),
    accent: cssVar('--accent'), accentSoft: cssVar('--accent-soft'), compare: cssVar('--compare'),
    stock: cssVar('--asset-stock'), bond: cssVar('--asset-bond'), cash: cssVar('--asset-cash'),
    grades: [1, 2, 3, 4, 5].map((g) => cssVar(`--grade-${g}`)),
    grade3Ring: cssVar('--grade-3-ring'),
  }
}
