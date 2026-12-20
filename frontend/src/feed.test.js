import test from 'node:test'
import assert from 'node:assert/strict'
import { FEED_TOPICS_LABEL } from './copy.js'
import { FEED_TOPICS, UNSORTED, groupByTopic, hasTopic } from './feed.js'

test('groupByTopic: 주제가 없거나 모르는 값이면 분류 전, 빈 주제도 순서대로 남긴다', () => {
  const g = groupByTopic([{ id: 1, topic: 'financing' }, { id: 2 }, { id: 3, topic: 'x' }, { id: 4, topic: 'earnings' }])
  assert.deepEqual(g.map((x) => [x.key, x.items.map((i) => i.id)]),
    [['earnings', [4]], ['financing', [1]], ['governance', []], ['industry', []], ['other', []], [UNSORTED, [2, 3]]])
  assert.deepEqual(groupByTopic([]).map((x) => x.key), FEED_TOPICS)
})

test('hasTopic: 아는 주제가 하나라도 있을 때만 참', () => {
  assert.equal(hasTopic([]), false)
  assert.equal(hasTopic([{ id: 1 }, { id: 2, topic: 'x' }, { id: 3, topic: null }]), false)
  assert.equal(hasTopic([{ id: 1 }, { id: 2, topic: 'earnings' }]), true)
})

test('주제마다 이름이 있다', () => {
  for (const k of [...FEED_TOPICS, UNSORTED]) assert.ok(FEED_TOPICS_LABEL[k], k)
})
