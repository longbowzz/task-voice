// Runtime helpers for the task-voice DeepSeek Harness plugin.
// Only Node built-ins are used so the installed bundle needs no dependency resolution.

import { spawn } from 'node:child_process'
import {
  accessSync,
  chmodSync,
  constants,
  existsSync,
  mkdirSync,
  readFileSync,
  readdirSync,
  statSync,
  writeFileSync,
} from 'node:fs'
import { homedir } from 'node:os'
import { delimiter, dirname, join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

const HERE = dirname(fileURLToPath(import.meta.url))

export const PACKAGE_ROOT = resolve(HERE, '..')
export const SKILL_DIR = resolve(PACKAGE_ROOT, 'skills', 'task-voice')
export const VOICE_SCRIPT = resolve(SKILL_DIR, 'scripts', 'voice.py')
export const STATE_DIR = resolve(homedir(), '.local', 'state', 'agent-talk')
export const USER_CONFIG_PATH = resolve(homedir(), '.config', 'task-voice', 'config.json')
export const REMOTE_PYTHON = resolve(homedir(), '.local', 'share', 'task-voice', 'remote-venv', 'bin', 'python')
const MUTE_FILE = resolve(STATE_DIR, 'muted')
const STATUS_FILE = resolve(STATE_DIR, 'dsh-plugin-status.json')
const MAX_CHARS = 160
const OUTPUT_LIMIT = 1024 * 1024

export function expandHome(value) {
  if (typeof value !== 'string' || value.length === 0) return value
  if (value === '~') return homedir()
  if (value.startsWith('~/')) return resolve(homedir(), value.slice(2))
  return resolve(value)
}

function executableSpec(value) {
  if (typeof value !== 'string') return value
  if (value.includes('/') || value.startsWith('.')) return expandHome(value)
  return value
}

function isExecutable(path) {
  try {
    return statSync(path).isFile() && (accessSync(path, constants.X_OK), true)
  } catch {
    return false
  }
}

function findOnPath(name) {
  const entries = (process.env.PATH ?? '').split(delimiter).filter(Boolean)
  for (const entry of entries) {
    const candidate = join(entry, name)
    if (isExecutable(candidate)) return candidate
  }
  return undefined
}

export function resolveConfigPath(explicit) {
  if (typeof explicit === 'string' && explicit.trim() !== '') return expandHome(explicit.trim())
  const fromEnv = process.env.TASK_VOICE_CONFIG
  if (typeof fromEnv === 'string' && fromEnv.length > 0) return expandHome(fromEnv)
  if (existsSync(USER_CONFIG_PATH)) return USER_CONFIG_PATH
  // Preserve the original skill's legacy fallback (repository-root config.json).
  const legacy = resolve(PACKAGE_ROOT, 'config.json')
  if (existsSync(legacy)) return legacy
  return USER_CONFIG_PATH
}

function configuredMode(options) {
  try {
    const value = JSON.parse(readFileSync(resolveConfigPath(options.configPath), 'utf8'))
    return typeof value?.mode === 'string' ? value.mode : undefined
  } catch {
    return undefined
  }
}

function homebrewPythons() {
  const root = '/opt/homebrew/opt'
  try {
    return readdirSync(root)
      .filter((name) => /^python@3\.\d+$/.test(name))
      .sort()
      .reverse()
      .map((name) => resolve(root, name, 'bin', 'python3'))
      .filter(isExecutable)
  } catch {
    return []
  }
}

export function resolvePython(options) {
  const explicit = options.python || process.env.TASK_VOICE_PYTHON
  if (typeof explicit === 'string' && explicit.trim() !== '') {
    return executableSpec(explicit.trim())
  }

  if (configuredMode(options) === 'remote' && isExecutable(REMOTE_PYTHON)) return REMOTE_PYTHON

  // Prefer a real Homebrew/Python install over Apple's /usr/bin/python3 stub.
  const onPath = findOnPath('python3')
  if (onPath !== undefined && onPath !== '/usr/bin/python3') return onPath

  const preferred = [
    '/opt/homebrew/bin/python3',
    '/usr/local/bin/python3',
    resolve(homedir(), '.local', 'bin', 'python3'),
    ...homebrewPythons(),
  ]
  for (const candidate of preferred) {
    if (isExecutable(candidate)) return candidate
  }
  if (onPath !== undefined) return onPath
  return 'python3'
}

export function isMuted() {
  if (process.env.TASK_VOICE_MUTE === '1') return true
  return existsSync(MUTE_FILE)
}

export function extractMarker(text, maxChars = MAX_CHARS) {
  if (typeof text !== 'string') return null
  const matches = [...text.matchAll(/<!-- task-voice: ([^\r\n]*?) -->/g)]
  if (matches.length !== 1) return null
  const summary = matches[0][1].trim()
  if (Array.from(summary).length < 1 || Array.from(summary).length > maxChars) return null
  if ([...summary].some((character) => '`<>/\\'.includes(character))) return null
  if (/https?:|api[_ -]?key|token\s*[:=]|secret\s*[:=]/i.test(summary)) return null
  return summary
}

export function assistantText(message) {
  if (!Array.isArray(message?.content)) return ''
  return message.content
    .filter((block) => block?.type === 'text' && typeof block.text === 'string')
    .map((block) => block.text)
    .join('\n')
}

export function writePluginStatus(entry) {
  try {
    mkdirSync(STATE_DIR, { recursive: true, mode: 0o700 })
    const value = { at: Date.now(), trigger: 'auto', ...entry }
    writeFileSync(STATUS_FILE, JSON.stringify(value), { mode: 0o600 })
    try {
      chmodSync(STATUS_FILE, 0o600)
    } catch {
      // The status file is diagnostic only; a permission failure must not break speech.
    }
  } catch {
    // Status is best-effort and must never turn a completed turn into an error.
  }
}

export async function runVoice(options, args, { input, signal, timeoutMs } = {}) {
  const python = resolvePython(options)
  const configPath = resolveConfigPath(options.configPath)
  const limit = timeoutMs ?? options.timeoutMs ?? 600_000
  const argv = [VOICE_SCRIPT, '--config', configPath, ...args]

  return await new Promise((resolvePromise) => {
    let settled = false
    let timedOut = false
    let aborted = false
    let timer
    let child

    const finish = (value) => {
      if (settled) return
      settled = true
      if (timer !== undefined) clearTimeout(timer)
      signal?.removeEventListener('abort', onAbort)
      resolvePromise(value)
    }

    const stop = () => {
      try {
        child?.kill('SIGTERM')
      } catch {
        // The process may already have exited.
      }
      const killTimer = setTimeout(() => {
        try {
          child?.kill('SIGKILL')
        } catch {
          // Already gone.
        }
      }, 2000)
      killTimer.unref?.()
    }

    const onAbort = () => {
      aborted = true
      stop()
    }

    try {
      child = spawn(python, argv, {
        cwd: PACKAGE_ROOT,
        env: process.env,
        stdio: ['pipe', 'pipe', 'pipe'],
        windowsHide: true,
      })
    } catch (error) {
      finish({ ok: false, error: `无法启动 Python：${error?.message ?? error}`, code: 'spawn_failed' })
      return
    }

    let stdout = ''
    child.stdout.setEncoding('utf8')
    child.stderr.setEncoding('utf8')
    child.stdout.on('data', (chunk) => {
      if (stdout.length < OUTPUT_LIMIT) stdout += chunk.slice(0, OUTPUT_LIMIT - stdout.length)
    })
    // Drain stderr so a verbose child cannot block on a full pipe; its content is not exposed
    // because provider errors can contain request-specific data.
    child.stderr.resume()
    // Writing stdin after an early child exit may emit EPIPE; the close event reports the real failure.
    child.stdin.on('error', () => {})
    child.on('error', (error) => {
      finish({ ok: false, error: `无法启动 Python：${error?.message ?? error}`, code: 'spawn_failed' })
    })
    child.on('close', (code) => {
      if (aborted) {
        finish({ ok: false, error: '播报已取消', code: 'aborted' })
        return
      }
      if (timedOut) {
        finish({ ok: false, error: `语音操作超时（${Math.round(limit / 1000)} 秒）`, code: 'timeout' })
        return
      }
      let parsed
      const text = stdout.trim()
      if (text.length > 0) {
        try {
          parsed = JSON.parse(text)
        } catch {
          const lines = text.split(/\r?\n/).filter(Boolean)
          try {
            parsed = JSON.parse(lines.at(-1) ?? '')
          } catch {
            parsed = undefined
          }
        }
      }
      if (code === 0) {
        if (parsed === undefined) {
          finish({ ok: false, error: '语音脚本没有返回有效结果', code: 'invalid_output' })
          return
        }
        finish({ ok: true, result: parsed })
        return
      }
      const message =
        parsed !== null && typeof parsed === 'object' && typeof parsed.error === 'string'
          ? parsed.error
          : `语音脚本退出码 ${code}`
      finish({ ok: false, error: message, code: 'exit', exitCode: code ?? undefined, result: parsed })
    })

    if (signal !== undefined) {
      if (signal.aborted) onAbort()
      else signal.addEventListener('abort', onAbort, { once: true })
    }
    if (limit > 0) {
      timer = setTimeout(() => {
        timedOut = true
        stop()
      }, limit)
    }
    child.stdin.end(typeof input === 'string' ? input : '')
  })
}

export async function speak(options, text, { sessionId, noPlay = false, signal, timeoutMs } = {}) {
  const trimmed = typeof text === 'string' ? text.trim() : ''
  if (Array.from(trimmed).length < 1 || Array.from(trimmed).length > MAX_CHARS) {
    return { ok: false, error: '播报文本必须为 1～160 个字符' }
  }
  if (isMuted()) return { ok: true, played: false, skipped: 'muted' }

  const args = ['speak']
  if (typeof sessionId === 'string' && sessionId.length > 0) args.push('--session-id', sessionId)
  if (noPlay) args.push('--no-play')
  const result = await runVoice(options, args, {
    input: trimmed,
    signal,
    timeoutMs: timeoutMs ?? options.timeoutMs,
  })
  if (!result.ok) {
    return {
      ok: false,
      ...(result.error !== undefined ? { error: result.error } : {}),
      ...(result.exitCode !== undefined ? { exitCode: result.exitCode } : {}),
    }
  }
  const payload =
    result.result !== null && typeof result.result === 'object' && !Array.isArray(result.result)
      ? result.result
      : {}
  if (typeof payload.error === 'string') return { ok: false, error: payload.error }
  return {
    ok: true,
    ...(typeof payload.played === 'boolean' ? { played: payload.played } : { played: payload.duplicate !== true }),
    ...(payload.duplicate === true ? { duplicate: true } : {}),
    ...(typeof payload.seconds === 'number' ? { seconds: payload.seconds } : {}),
    ...(typeof payload.audio === 'string' ? { audio: payload.audio } : {}),
  }
}

export async function manage(options, action, args = {}, { signal, timeoutMs } = {}) {
  const supported = new Set(['status', 'doctor', 'start', 'providers', 'configure', 'configure_gui'])
  if (!supported.has(action)) return { ok: false, error: `不支持的操作：${String(action)}` }

  let cliArgs
  if (action === 'status' || action === 'doctor' || action === 'start') {
    cliArgs = [action]
  } else if (action === 'providers') {
    cliArgs = ['providers']
  } else if (action === 'configure_gui') {
    cliArgs = ['configure', '--gui']
  } else {
    if (!['macos', 'local', 'remote'].includes(args.mode)) {
      return { ok: false, error: 'configure 需要 mode：macos、local 或 remote' }
    }
    cliArgs = ['configure', '--mode', args.mode]
    if (typeof args.voice === 'string' && args.voice.trim() !== '') {
      cliArgs.push('--voice', args.voice.trim())
    }
    if (args.mode === 'remote') {
      if (!(typeof args.voice === 'string' && args.voice.trim() !== '')) {
        return {
          ok: false,
          error:
            'configure remote 需要先在控制台选择并传入 voice（speaker ID）；也可以改用 configure_gui 打开原生窗口填写，避免命令行交互。',
        }
      }
      const provider = typeof args.provider === 'string' && args.provider.trim() !== '' ? args.provider.trim() : 'volcengine'
      const version = typeof args.ttsVersion === 'string' && args.ttsVersion.trim() !== '' ? args.ttsVersion.trim() : '2.0'
      cliArgs.push('--provider', provider, '--tts-version', version)
    }
  }

  const result = await runVoice(options, cliArgs, { signal, timeoutMs: timeoutMs ?? options.timeoutMs })
  if (!result.ok) {
    return {
      ok: false,
      ...(result.error !== undefined ? { error: result.error } : {}),
      ...(result.exitCode !== undefined ? { exitCode: result.exitCode } : {}),
    }
  }
  return { ok: true, result: result.result }
}
