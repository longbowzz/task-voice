# DeepSeek Harness 运行约定（本节优先于下文）

你正在 DeepSeek Harness 中，`task-voice` 插件已经安装。请遵守以下约定：

- **不要在 DeepSeek Harness 中安装 Claude Code Stop hook，也不要修改项目指令来要求主动播报。** 触发方式由插件配置决定：
  - `agent`：任务完成、阶段成果或需要用户处理的阻塞时，先调用 `task_voice_speak`，再给最终文字回复。
  - `auto`：插件在本轮结束后读取最终回复中的 `task-voice` 标记并异步播报。按系统提示在每轮最终回复末尾写一行标记，不要为最终回复调用 `task_voice_speak`。
- **用插件工具代替下文的 `scripts/voice.py` 命令。** 播报用 `task_voice_speak({ text })`；状态、诊断、启动、供应商和配置用 `task_voice_manage({ action, ... })`。不要直接运行脚本或自行安装 hook。
- 下文中的“调用”“Stop hook”“项目指令”和 Claude Code 相关说明不适用于本插件；声音模式、首次选择、缺失资源、远程密钥和故障处理仍然适用。
- 声音方式仍保存在 task-voice 配置中（`macos`、`local` 或 `remote`）。首次没有配置时，先按原文介绍三种方案并让用户选择；已有明确选择时直接沿用。不要替用户默认选择或擅自下载模型。
- 用户选择 `macos` 时，用 `task_voice_manage({ action: 'configure', mode: 'macos', voice? })` 保存选择；系统音色省略时使用系统默认声音。
- 用户选择 `remote` 时，优先用 `task_voice_manage({ action: 'configure_gui' })` 打开 macOS 原生窗口，由用户填写 speaker ID 和隐藏的 API Key。取消时不保存。不要把密钥交给工具参数，也不要在聊天中索取或读取凭据。
- 用户选择 `local` 时，按 [INSTALL.md](INSTALL.md) 配置或确认已有路径，再用 `task_voice_manage({ action: 'configure', mode: 'local' })` 保存选择。资源缺失时列出缺失项和路径，不自动下载大模型。
- `task_voice_manage` 的 status/doctor/start 只检查本机配置和资源；远程模式不会因这些操作联网，也不会自动切换供应商或重试计费请求。
- 用户要求静音时跳过播报和标记。插件会同时遵守 `TASK_VOICE_MUTE=1` 和 `~/.local/state/agent-talk/muted`。
- 自动播报最近一次状态写在 `~/.local/state/agent-talk/dsh-plugin-status.json`，不包含摘要、密钥或供应商原始错误。
- 播报失败时继续给出文字结果并说明失败，不要把失败说成成功，也不要用其他声音冒充所选后端。
