// Task Voice for DeepSeek Harness — Host half.
//
// Registers:
//   - the `task-voice` runtime skill (the existing skill plus a short DSH adapter),
//   - `task_voice_speak` for agent-initiated announcements,
//   - `task_voice_manage` for status, diagnostics, service start, providers and setup,
//   - a turn-end listener that speaks the explicit `task-voice` marker when trigger is `auto`.

import { readFileSync } from 'node:fs'
import { dirname, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

import { createAutoSpeaker, isSubagentSession } from './auto.js'
import { SKILL_DIR, manage, speak, writePluginStatus } from './voice.js'

const HERE = dirname(fileURLToPath(import.meta.url))
const ADAPTER = resolve(HERE, 'skill-adapter.md')
const VERSION = '0.1.0'

export const name = 'task-voice'
export const inject = ['tools', 'skills', 'systemPrompt']

const SPEAK_OUTPUT = {
  type: 'object',
  additionalProperties: false,
  required: ['ok'],
  properties: {
    ok: { type: 'boolean' },
    played: { type: 'boolean' },
    duplicate: { type: 'boolean' },
    skipped: { type: 'string' },
    seconds: { type: 'number' },
    audio: { type: 'string' },
    exitCode: { type: 'number' },
    error: { type: 'string' },
  },
}

const MANAGE_OUTPUT = {
  type: 'object',
  additionalProperties: false,
  required: ['ok'],
  properties: {
    ok: { type: 'boolean' },
    action: { type: 'string' },
    result: { type: 'object', additionalProperties: true },
    exitCode: { type: 'number' },
    error: { type: 'string' },
  },
}

const SPEAK_PARAMETERS = {
  type: 'object',
  additionalProperties: false,
  required: ['text'],
  properties: {
    text: {
      type: 'string',
      minLength: 1,
      maxLength: 160,
      description:
        'Natural spoken Chinese summary, usually 30-80 characters and never more than 160. Do not include paths, code, links, credentials or private data.',
    },
  },
}

const MANAGE_PARAMETERS = {
  type: 'object',
  additionalProperties: false,
  required: ['action'],
  properties: {
    action: {
      type: 'string',
      enum: ['status', 'doctor', 'start', 'providers', 'configure', 'configure_gui'],
      description:
        'status/doctor/start inspect or start the local backend; providers lists remote TTS providers; configure saves a voice mode (requires mode); configure_gui opens the native macOS remote setup window.',
    },
    mode: {
      type: 'string',
      enum: ['macos', 'local', 'remote'],
      description: 'Voice backend for action=configure.',
    },
    voice: {
      type: 'string',
      description:
        'Voice name for macOS, or speaker ID for the remote provider. The user must choose it; do not invent one.',
    },
    provider: {
      type: 'string',
      enum: ['volcengine'],
      description: 'Remote provider for action=configure when mode=remote. Defaults to volcengine.',
    },
    ttsVersion: {
      type: 'string',
      enum: ['2.0'],
      description: 'Remote TTS version. Defaults to 2.0.',
    },
  },
}

function loadSkillBody() {
  const adapter = readFileSync(ADAPTER, 'utf8')
  const contract = readFileSync(resolve(SKILL_DIR, 'SKILL.md'), 'utf8')
  return `${adapter}\n\n---\n\n${contract}`
}

function normalizeOptions(config) {
  const value = config !== null && typeof config === 'object' ? config : {}
  const rawTrigger = typeof value.trigger === 'string' ? value.trigger.trim().toLowerCase() : ''
  const trigger =
    rawTrigger === 'auto' || rawTrigger === 'turn-end' || rawTrigger === 'stop-hook'
      ? 'auto'
      : 'agent'
  return {
    trigger,
    python: typeof value.python === 'string' ? value.python.trim() : '',
    configPath: typeof value.configPath === 'string' ? value.configPath.trim() : '',
    timeoutMs:
      typeof value.timeoutMs === 'number' && Number.isFinite(value.timeoutMs) && value.timeoutMs > 0
        ? value.timeoutMs
        : 600_000,
    includeSubagents: value.includeSubagents === true,
    injectInstructions: value.injectInstructions !== false,
  }
}

function speakDescription(options) {
  const base =
    '用本机配置的中文语音后端朗读一段简短中文总结（macOS 系统语音、本机 CosyVoice 3 或火山 Seed TTS 2.0）。文本必须为 1～160 个字符，通常 30～80 字；不要包含路径、代码、链接、密钥或隐私。'
  if (options.trigger === 'auto') {
    return (
      base +
      ' 插件会在每轮最终回复结束时自动播报标记摘要，所以不要为最终回复调用本工具；只有阶段中间需要立即出声时才调用。用户要求静音时跳过。'
    )
  }
  return (
    base +
    ' 任务完成、阶段成果或需要用户处理的阻塞时，在最终文字回复前调用；普通问答可不播报。用户要求静音时跳过。播报失败不影响文字结果。'
  )
}

function instructionsFor(options) {
  if (options.trigger === 'auto') {
    return [
      '## Task Voice',
      '每轮最终回复末尾单独附一行 `<!-- task-voice: 简短真实的中文口头总结。 -->`。问答轮次总结回答要点，任务轮次如实说明结果，阻塞轮次说明需要用户处理的事项。通常 30～80 字，最多 160 字，不含路径、代码、链接、密钥和隐私。用户要求静音时不要加标记。',
      '插件会在本轮结束后解析该标记并异步播报。不要为最终回复再调用 `task_voice_speak`；阶段中间需要立即播报时可以调用，但不要对同一内容同时使用两种方式，中途已主动播报的内容不再附标记。',
    ].join('\n')
  }
  return [
    '## Task Voice',
    '任务完成、阶段成果或需要用户处理的阻塞时，在最终文字回复前调用 `task_voice_speak` 播报 1～3 句、通常 30～80 字、最多 160 字的口语化中文总结。普通问答可不播报；用户要求静音时跳过。播报失败不影响文字结果，如实说明即可。不要朗读路径、代码、链接、密钥或隐私。',
    '语音后端的检查、配置和启动使用 `task_voice_manage`；需要配置时先让用户选择方式，不要擅自下载模型或切换后端。',
  ].join('\n')
}

function renderSpeak(value) {
  if (value.skipped === 'muted') return [{ type: 'text', text: '已静音，未播报。' }]
  if (value.skipped === 'subagent') return [{ type: 'text', text: '子代理不单独播报，已跳过。' }]
  if (value.ok === true) {
    if (value.duplicate === true) return [{ type: 'text', text: '5 分钟内已播报过相同摘要，本次跳过。' }]
    if (value.played === false) return [{ type: 'text', text: '语音已生成，但未播放。' }]
    const seconds = typeof value.seconds === 'number' ? `（约 ${value.seconds} 秒）` : ''
    return [{ type: 'text', text: `已播报${seconds}。` }]
  }
  return [{ type: 'text', text: `播报失败：${value.error ?? '未知错误'}。文字结果不受影响。` }]
}

function renderManage(value) {
  if (value.ok !== true) {
    return [{ type: 'text', text: `task-voice 操作失败：${value.error ?? '未知错误'}` }]
  }
  const text =
    typeof value.result === 'string' ? value.result : JSON.stringify(value.result ?? null, null, 2)
  return [{ type: 'text', text }]
}

function isSubagentToolCall(ctx, exec, options) {
  if (options.includeSubagents) return false
  try {
    const session = ctx.get('sessions')?.get(exec.agent?.id)
    return session !== undefined && isSubagentSession(session)
  } catch {
    return false
  }
}

function speakTool(ctx, options) {
  return {
    name: 'task_voice_speak',
    description: speakDescription(options),
    parameters: SPEAK_PARAMETERS,
    output: {
      schema: SPEAK_OUTPUT,
      render: (_args, value) => renderSpeak(value),
      presentationMeta: (_args, value) => ({ v: 1, version: VERSION, ok: value.ok === true }),
    },
    timeoutMs: options.timeoutMs,
    isConcurrencySafe: false,
    async execute(args, exec) {
      try {
        const text = args !== null && typeof args === 'object' && typeof args.text === 'string' ? args.text : ''
        if (isSubagentToolCall(ctx, exec, options)) {
          return { ok: true, played: false, skipped: 'subagent' }
        }
        const result = await speak(options, text, {
          sessionId: typeof exec.agent?.id === 'string' ? exec.agent.id : undefined,
          signal: exec.signal,
          timeoutMs: options.timeoutMs,
        })
        const ok = result.ok === true && result.skipped === undefined
        writePluginStatus({
          trigger: 'agent',
          sessionId: typeof exec.agent?.id === 'string' ? exec.agent.id : null,
          ok,
          duplicate: result.duplicate === true,
          ...(result.skipped !== undefined ? { skipped: result.skipped } : {}),
          ...(typeof result.seconds === 'number' ? { seconds: result.seconds } : {}),
          ...(ok ? {} : { error: 'speech_failed' }),
        })
        return result
      } catch (error) {
        writePluginStatus({
          trigger: 'agent',
          sessionId: typeof exec.agent?.id === 'string' ? exec.agent.id : null,
          ok: false,
          error: 'speech_failed',
        })
        return { ok: false, error: error?.message ?? String(error) }
      }
    },
  }
}

function manageTool(ctx, options) {
  return {
    name: 'task_voice_manage',
    description:
      '检查、启动或配置 task-voice 语音后端。status/doctor 检查本机配置和资源，start 启动本地 CosyVoice 服务，providers 列出远程供应商，configure 保存声音方式，configure_gui 打开 macOS 原生远程配置窗口。不要把 API Key 传给本工具，也不要在聊天中索取密钥。',
    parameters: MANAGE_PARAMETERS,
    output: {
      schema: MANAGE_OUTPUT,
      render: (_args, value) => renderManage(value),
      presentationMeta: (_args, value) => ({
        v: 1,
        version: VERSION,
        ok: value.ok === true,
        action: value.action ?? null,
      }),
    },
    timeoutMs: options.timeoutMs,
    isConcurrencySafe: false,
    async execute(args, exec) {
      try {
        if (isSubagentToolCall(ctx, exec, options)) {
          return { ok: false, action: args?.action, error: 'task_voice_manage 只能由主代理调用' }
        }
        const action = typeof args?.action === 'string' ? args.action : ''
        const result = await manage(options, action, args ?? {}, {
          signal: exec.signal,
          timeoutMs: options.timeoutMs,
        })
        return { ...result, action }
      } catch (error) {
        return { ok: false, action: args?.action, error: error?.message ?? String(error) }
      }
    },
  }
}

function registerInstructions(ctx, options) {
  if (!options.injectInstructions) return
  ctx.effect(
    () =>
      ctx.systemPrompt.section({
        name: 'task-voice',
        order: 900,
        text: instructionsFor(options),
      }),
    'task-voice: instructions',
  )
}

function registerAuto(ctx, options) {
  if (options.trigger !== 'auto') return
  const onSessionEvent = createAutoSpeaker({
    options,
    speak,
    status: writePluginStatus,
  })
  ctx.on('session/event', onSessionEvent)
}

export function apply(ctx, config) {
  const options = normalizeOptions(config)

  ctx.effect(
    () =>
      ctx.skills.register({
        name: 'task-voice',
        description:
          '任务完成或阶段汇报时播放简短中文总结；支持 macOS 系统语音、本机 CosyVoice 3 与远程火山 Seed TTS 2.0，保存声音偏好并引导配置。',
        whenToUse:
          '在 DeepSeek Harness 中，当用户希望在任务完成、阶段成果、阻塞或每轮回复时听到中文语音播报，或需要配置、诊断 task-voice 语音后端时使用。',
        content: loadSkillBody(),
        path: resolve(SKILL_DIR, 'SKILL.md'),
        resourceBase: { kind: 'directory', path: SKILL_DIR },
        source: 'custom',
        invocation: { modelInvocable: true, userInvocable: true },
      }),
    'task-voice: skill',
  )

  ctx.effect(() => ctx.tools.register(speakTool(ctx, options)), 'task-voice: task_voice_speak')
  ctx.effect(() => ctx.tools.register(manageTool(ctx, options)), 'task-voice: task_voice_manage')

  registerInstructions(ctx, options)
  registerAuto(ctx, options)
}
