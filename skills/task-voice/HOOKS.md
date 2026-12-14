# 可选：Claude Code Stop hook

触发方式与语音后端相互独立。三种后端（macos / local / remote）都可由 Agent 主动调用，也可由 Claude Code 的命令式 Stop hook 调用。默认仍为主动调用，不会自动修改宿主配置。Codex 暂时继续使用主动调用，本适配器仅针对 Claude Code。

## 成本与取舍

主动调用需要模型生成工具调用、接收工具结果，然后继续输出最终回复。命令式 Stop hook 是本地程序，不调用大模型，能省掉这部分工具交互，但最终回复和其中的简短摘要仍消耗 token。实际节省取决于缓存、上下文和模型，没有测量过固定比例。prompt / agent 类型 hook 可能另行调用模型，不适合以节省 token 为目的使用。

Stop 表示本轮回复结束，不能证明任务成功；用户提问、需要处理的阻塞也可能结束一轮。异步 hook 不等待声音播放，文字结果可先显示，播放失败也无法在这份已经发出的回复里报告。阶段中间要立即播报，仍可主动调用；应避免对同一阶段同时使用两种方式。

本实现要求 Agent 显式选择最多 160 字的播报摘要，不自动朗读最终回复全文，不读取会话记录，不额外调用模型摘要。相比直接截取全文，这需要生成一个小标记，但更容易控制播报内容。标记是文本协议，未必在所有终端中隐藏；用户可在原始回复中看到它。缺少标记、多个标记或明显的链接、路径、凭据字样均跳过。规则过滤不是隐私识别器，Agent 仍需避免把隐私写入摘要。远程后端会把摘要发送给已配置的供应商，可能计费。

## 配置

1. 先完成三选一的语音配置和测试。没有配置时 hook 只跳过，不弹窗、不默认选择、不下载资源。
2. 用实际用于语音的 Python 解释器生成配置片段。远程模式使用已安装 websockets 的解释器：

```bash
~/.local/share/task-voice/remote-venv/bin/python /absolute/path/to/task-voice/scripts/stop_hook.py --print-settings
# macOS 系统语音 / 本地模型客户端也可用 python3
```

输出包含绝对解释器、脚本和配置路径，以及 `async: true`。脚本移动后需重新生成。此命令只打印片段，不写任何 settings 文件。

3. 检查目标项目的 `.claude/settings.local.json`，将片段中的 Stop 项合并到已有 `hooks.Stop` 数组中；保留所有其他配置和 hook，避免重复安装。如要用于所有项目，可改为合并到 `~/.claude/settings.json`。新建项目本地配置时将它加入 `.gitignore`。用 `/hooks` 检查加载情况，必要时重启会话。不要把整份已有配置或密钥粘贴到聊天中。
4. 将原先“每次最终回复前主动执行 task-voice”的指令改成下面这一段，避免重复播放：

> 本项目已配置 task-voice Stop hook。每轮最终回复末尾单独附上一行 `<!-- task-voice: 这里是简短真实的中文口头总结。 -->`。问答轮次总结回答要点，任务轮次如实说明结果，阻塞轮次说明需要用户处理的事项。通常 30～80 字，最多 160 字，不含路径、代码、链接、密钥和隐私。用户要求静音时不要加标记。无需为这次最终回复再调用 speak。阶段中间已主动播报的相同内容不要再次附标记。

例如最终回复原始文本：

```text
修改已完成，七项测试通过。

<!-- task-voice: 修改已经完成，七项测试通过。你可以继续检查实际使用效果。 -->
```

这是命令 hook，不设置阻止停止的 decision，也不反馈 additionalContext，因此不会为了播报让 Agent 再次生成回复。子代理事件和 `stop_hook_active` 继续轮次跳过。较长回复在宿主截断后若丢失标记，也会跳过；不尝试读取宿主返回的路径。

## 静音、状态与关闭

- 本轮静音：Agent 遵守用户指令，不写标记。
- 持续静音：创建空文件 `~/.local/state/agent-talk/muted`；取消时只删除这个自己创建的空文件。也可在启动 Claude Code 前设置 `TASK_VOICE_MUTE=1`，取消该变量后重启宿主。此开关只针对 hook。
- 诊断：`~/.local/state/agent-talk/stop-hook-status.json` 仅保留最近一次状态，不记录摘要、密钥或供应商原始错误。`speech_failed` 时手动运行 voice.py doctor 检查；不会自动重试付费请求。
- 同一 session / prompt 的相同文本沿用播报器五分钟去重；旧宿主没有 prompt_id 时，相同摘要可能在五分钟内被跳过。主动调用与 hook 之间不保证自动去重，应按上述指令只选择一种。
- 禁用：从选定 settings 文件移除本适配器那一项，保留其他 Stop hook；同时恢复主动调用指令。可用 `/hooks` 查看。仅删除脚本而不移除配置会留下失效命令。

测试可用合成 Stop payload 通过 stdin 调用脚本；`--no-play` 仍会生成音频，远程模式仍可能计费。自动化测试使用 mock，不访问供应商。本仓库已测试适配器与真实系统语音的合成 payload，并在当前 Claude Code 会话验证 Stop hook 与本地模型组合，用户确认试听正常；尚未覆盖所有宿主版本。

参考：[Claude Code hooks 官方文档](https://code.claude.com/docs/en/hooks)。
