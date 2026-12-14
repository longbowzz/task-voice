// Turn-end marker handling for the task-voice DSH plugin.
// Kept free of Cordis so the decision logic can be tested directly.

import { assistantText, extractMarker } from './voice.js'

export function isSubagentSession(session) {
  const header = session?.header
  return header?.origin === 'subagent' || (typeof header?.delegationDepth === 'number' && header.delegationDepth > 0)
}

export function createAutoSpeaker({
  options,
  speak,
  status = () => {},
  isSubagent = isSubagentSession,
}) {
  const latest = new Map()

  return function onSessionEvent(session, event) {
    try {
      if (!options.includeSubagents && isSubagent(session)) return

      if (event.type === 'turn/start') {
        latest.delete(session.id)
        return
      }

      if (event.type === 'assistant/message') {
        const text = assistantText(event.data?.message)
        if (text.length > 0) latest.set(session.id, { turn: event.data?.turn, text })
        return
      }

      if (event.type !== 'turn/end') return

      const tracked = latest.get(session.id)
      latest.delete(session.id)
      if (tracked === undefined || tracked.turn !== event.data?.turn) return

      const reason = event.data?.reason?.kind
      if (reason !== 'completed' && reason !== 'max-tokens') return

      const summary = extractMarker(tracked.text)
      if (summary === null) {
        status({
          sessionId: String(session.id),
          turn: event.data.turn,
          ok: false,
          skipped: 'no_valid_marker',
        })
        return
      }

      const turn = event.data.turn
      void Promise.resolve()
        .then(() => speak(options, summary, { sessionId: `${session.id}:${turn}`, timeoutMs: options.timeoutMs }))
        .then((result) => {
          const ok = result?.ok === true && result?.skipped === undefined
          status({
            sessionId: String(session.id),
            turn,
            ok,
            duplicate: result?.duplicate === true,
            ...(result?.skipped !== undefined ? { skipped: result.skipped } : {}),
            ...(typeof result?.seconds === 'number' ? { seconds: result.seconds } : {}),
            ...(ok ? {} : { error: 'speech_failed' }),
          })
        })
        .catch(() => {
          status({ sessionId: String(session.id), turn, ok: false, error: 'speech_failed' })
        })
    } catch {
      // The session/event feed contains observer failures; never affect the turn.
    }
  }
}
