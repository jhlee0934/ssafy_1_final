// 종목 로고(명세서 4.3 GET /logos). 없는 로고는 404다. 심볼에 $가 든 우선주가 있어 이스케이프한다
export const logoUrl = (market, symbol) => `/api/logos/${market}/${encodeURIComponent(symbol)}`

// 트리맵 칸 가운데에 둘 로고의 자리와 크기. 글자 줄 아래로만 내려 겹치지 않게 하고, 너무 작아지면 두지 않는다(null)
// text: 칸 위쪽 글자 줄이 차지하는 높이(글자가 없는 작은 칸은 0)
export function logoBox(w, h, text = 0) {
  const size = Math.floor(Math.min(56, w * 0.5, h * 0.5, h - text - 8))
  if (size < 16) return null
  return { x: (w - size) / 2, y: Math.max((h - size) / 2, text), size }
}
