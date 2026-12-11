// 뉴스·공시 주제 묶음(2차 개편). 지금 /feed 응답에는 주제 분류가 없어 모두 '분류 전'에 담긴다.
// 서버가 행에 topic(아래 키 중 하나)을 실어 주면 그대로 나뉜다. 화면에서 제목 낱말로 짐작해 나누지 않는다(틀린 분류가 공시 성격을 잘못 전한다)
export const FEED_TOPICS = ['earnings', 'financing', 'governance', 'industry', 'other']
export const UNSORTED = 'unsorted'

// 주제 순서대로 [{key, items}]. 빈 주제도 남겨 몇 건인지(0건 포함) 보이게 한다. 분류 전은 있을 때만 맨 뒤에
export function groupByTopic(items) {
  const known = new Set(FEED_TOPICS)
  const groups = FEED_TOPICS.map((key) => ({ key, items: [] }))
  const unsorted = { key: UNSORTED, items: [] }
  for (const it of items) {
    const g = known.has(it.topic) ? groups[FEED_TOPICS.indexOf(it.topic)] : unsorted
    g.items.push(it)
  }
  return unsorted.items.length ? [...groups, unsorted] : groups
}
