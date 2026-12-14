import assert from 'node:assert/strict'
import test from 'node:test'

import { createAutoSpeaker } from '../dsh/auto.js'
import { assistantText, extractMarker } from '../dsh/voice.js'

const OPTIONS = {
  trigger: 'auto',
  includeSubagents: false,
  timeoutMs: 1000,
}

function message(text) {
  return [{ type: 'reasoning', text: 'internal' }, { type: 'text', text }]
}

function tick() {
  return new Promise((resolve) => setTimeout(resolve, 0))
}

test('extractMarker accepts exactly one safe summary', () => {
  assert.equal(extractMarker('已完成。\n<!-- task-voice: 修改已经完成。 -->'), '修改已经完成。')
  assert.equal(extractMarker('<!-- task-voice: 第一条 --> <!-- task-voice: 第二条 -->'), null)
  assert.equal(extractMarker('没有标记'), null)
  assert.equal(extractMarker('<!-- task-voice: a/b -->'), null)
  assert.equal(extractMarker('<!-- task-voice: https://example.com -->'), null)
  assert.equal(extractMarker(`<!-- task-voice: ${'长'.repeat(161)} -->`), null)
  assert.equal(extractMarker('<!-- task-voice: 正常摘要 -->\n<!-- task-voice: 重复 -->'), null)
})

test('assistantText joins only text blocks', () => {
  assert.equal(assistantText({ content: message('第一行') }), '第一行')
  assert.equal(assistantText({ content: [{ type: 'tool-call', name: 'bash' }] }), '')
})

test('turn-end speaks a root session marker once', async () => {
  const calls = []
  const statuses = []
  const onSessionEvent = createAutoSpeaker({
    options: OPTIONS,
    speak: async (...args) => {
      calls.push(args)
      return { ok: true, played: true, seconds: 1.5 }
    },
    status: (value) => statuses.push(value),
  })
  const session = { id: 'session-root', header: { origin: undefined, delegationDepth: 0 } }

  onSessionEvent(session, {
    type: 'assistant/message',
    data: { turn: 3, message: { content: message('完成。\n<!-- task-voice: 修改已经完成。 -->') } },
  })
  onSessionEvent(session, { type: 'turn/end', data: { turn: 3, reason: { kind: 'completed' } } })
  await tick()

  assert.equal(calls.length, 1)
  assert.equal(calls[0][1], '修改已经完成。')
  assert.equal(calls[0][2].sessionId, 'session-root:3')
  assert.equal(statuses.length, 1)
  assert.equal(statuses[0].ok, true)
  assert.equal(statuses[0].turn, 3)
})

test('turn-end skips subagents, aborted turns and turns without a marker', async () => {
  const calls = []
  const statuses = []
  const onSessionEvent = createAutoSpeaker({
    options: OPTIONS,
    speak: async (...args) => {
      calls.push(args)
      return { ok: true, played: true }
    },
    status: (value) => statuses.push(value),
  })

  const child = { id: 'session-child', header: { origin: 'subagent', delegationDepth: 1 } }
  onSessionEvent(child, {
    type: 'assistant/message',
    data: { turn: 1, message: { content: message('<!-- task-voice: 子代理 -->') } },
  })
  onSessionEvent(child, { type: 'turn/end', data: { turn: 1, reason: { kind: 'completed' } } })

  const root = { id: 'session-root', header: {} }
  onSessionEvent(root, {
    type: 'assistant/message',
    data: { turn: 2, message: { content: message('<!-- task-voice: 被中止 -->') } },
  })
  onSessionEvent(root, { type: 'turn/end', data: { turn: 2, reason: { kind: 'aborted' } } })

  onSessionEvent(root, {
    type: 'assistant/message',
    data: { turn: 3, message: { content: message('本轮没有语音标记。') } },
  })
  onSessionEvent(root, { type: 'turn/end', data: { turn: 3, reason: { kind: 'completed' } } })
  await tick()

  assert.equal(calls.length, 0)
  assert.equal(statuses.length, 1)
  assert.equal(statuses[0].skipped, 'no_valid_marker')
})

test('muted speak result is reported as skipped, not played', async () => {
  const statuses = []
  const onSessionEvent = createAutoSpeaker({
    options: OPTIONS,
    speak: async () => ({ ok: true, played: false, skipped: 'muted' }),
    status: (value) => statuses.push(value),
  })
  const session = { id: 'session-root', header: {} }
  onSessionEvent(session, {
    type: 'assistant/message',
    data: { turn: 1, message: { content: message('<!-- task-voice: 静音测试 -->') } },
  })
  onSessionEvent(session, { type: 'turn/end', data: { turn: 1, reason: { kind: 'completed' } } })
  await tick()

  assert.equal(statuses.length, 1)
  assert.equal(statuses[0].ok, false)
  assert.equal(statuses[0].skipped, 'muted')
  assert.equal(statuses[0].error, 'speech_failed')
})
