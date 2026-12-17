# task-voice

为任务结果、阶段进展或每轮回复生成简短中文语音。可选择 Agent 主动汇报或 Claude Code Stop hook 自动播报，声音可来自 macOS 系统语音、本机 CosyVoice 3 / SGLang Omni，或远程火山引擎 Seed TTS 2.0；完整合成后通过 macOS afplay 播放。

**目前项目只支持 macOS。Windows 尚未支持，计划未来再适配。** 本地模型推理面向 Apple Silicon；系统语音和远程客户端不要求本地推理硬件。

## DeepSeek Harness 插件

本仓库同时是 DeepSeek Harness（DSH）插件包 `@longbowzz/dsh-task-voice`（已发布到 [npm](https://www.npmjs.com/package/@longbowzz/dsh-task-voice)），插件代码位于 [`dsh/`](dsh)，并复用本仓库的 `skills/task-voice`。插件提供：

- `task_voice_speak`：由 Agent 主动调用，播报简短中文总结。
- `task_voice_manage`：检查、诊断、启动、列出远程供应商和配置语音后端。
- 自动每轮播报：监听本轮结束后的最终回复，读取回复末尾显式写出的 `<!-- task-voice: ... -->` 标记并异步播放；不自动朗读全文，也不额外调用模型。
- 注册运行时 `task-voice` skill，供模型按需查阅完整说明。

当前插件版本要求 DeepSeek Harness `0.3.0-rc.3` 或兼容的 `0.3.x`（`engines.dsh` 为 `^0.3.0-rc.3`）；旧版 DSH `0.2.x` 可继续安装 `0.1.1`。

在 DSH 的插件管理器中安装 npm 包 `@longbowzz/dsh-task-voice`（或在会话中调用 `plugin_manager` 的 `install_bundle`，把 `target` 设为该包名）；开发插件时也可以直接把本仓库根目录作为包安装。默认触发方式为 `auto`（每轮最终回复播报）。插件的配置行 id 为 `task-voice`，可在 profile 的 `cordis.patch.yml` 中覆盖：

```yaml
- id: task-voice
  name: '@longbowzz/dsh-task-voice'
  config:
    trigger: agent
```

其中 `trigger: agent` 改为由 Agent 主动调用 `task_voice_speak`，`trigger: auto` 为每轮的标记自动播报；不要在同一项目中同时要求主动播报和自动标记，以免重复。插件配置项还有 `python`（运行语音客户端的解释器，留空时自动选择，远程模式优先使用已安装的 remote-venv）、`configPath`（留空时沿用 `TASK_VOICE_CONFIG`、`~/.config/task-voice/config.json`、仓库 `config.json` 的既有优先级）、`timeoutMs`（默认 600000）、`includeSubagents`（默认 false）和 `injectInstructions`（默认 true）。

声音后端（`macos` / `local` / `remote`）仍保存在 task-voice 配置中，可用 `task_voice_manage` 或原有 CLI 配置。插件的自动播报模式与 Claude Code Stop hook 相互独立；现有 `.claude/settings.local.json` 不会被 DeepSeek Harness 执行。插件会遵守 `TASK_VOICE_MUTE=1`、静音文件和同一摘要的短期去重，最近一次自动播报状态写入 `~/.local/state/agent-talk/dsh-plugin-status.json`（不含摘要和密钥）。

## 首次使用：选择触发方式与声音方案

首次使用时，Skill 会介绍两组独立选择：何时播报，以及使用哪种声音。可以一次选好两项，例如“Stop hook + 本地模型”。触发方式记录在项目指令中，声音偏好保存在用户配置中；已有明确选择时直接沿用，不会每次询问。

| 触发方式 | 何时播报 | 适用场景 |
| --- | --- | --- |
| Agent 按任务汇报 | Agent 判断任务完成、阶段成果或阻塞时，先播报再给最终文字回复；普通问答通常不播报 | 长任务、只关注重要结果、需要中途汇报；需要主动工具交互 |
| Stop hook 每轮播报 | 每轮最终回复结束后异步播报本轮短摘要，包括问答轮次；本轮结束不等于整个任务完成 | 希望每次回复都有声音提醒、经常切换窗口；可省去主动播报工具交互，摘要仍消耗 token；目前仅适配 Claude Code |

两种方式都遵守静音要求。Stop hook 安装方法见 [HOOKS.md](skills/task-voice/HOOKS.md)，与下面三种声音方案独立组合。

| 方案 | 优点 | 代价与限制 |
| --- | --- | --- |
| macOS 系统声音（`macos`） | 设置简单、免费，直接使用系统已安装的声音，无需账号、密钥或部署模型，资源占用小 | 音色比较机械，听感不够自然、不太好听；新增系统声音可能需要下载 |
| CosyVoice 3 本地模型（`local`） | 推荐搭配大肥鱼模型及配套音色：声音非常可爱、动听，语气比较自然；可离线使用，文本留在本机 | 需要下载模型和配套参考音频、安装推理环境，占用磁盘和内存，首次启动较慢 |
| 火山 Seed TTS 2.0（`remote`） | 有很多种音色可供选择，本地无需部署模型或安装推理环境 | 需要付费使用，并配置账号和密钥；需要联网，播报文本会发送给供应商 |

系统语音可直接配置，无需安装模型：

```bash
python3 /absolute/path/to/task-voice/scripts/voice.py configure --mode macos --voice Tingting
python3 /absolute/path/to/task-voice/scripts/voice.py speak --text '这是系统语音测试。' --no-play
```

用 `/usr/bin/say -v '?'` 查看已安装音色；省略 `--voice` 使用系统默认声音，不保证默认为中文。模型模式见[本地安装指引](skills/task-voice/INSTALL.md)，远程模式见下文。

不想安装本地模型时，请阅读[远程模式设置](skills/task-voice/REMOTE.md)：引导开通账号、设置密钥、试听选择音色，并保存偏好供后续任务复用。当前只接入火山 TTS 2.0；供应商通过注册表扩展，暂不支持 TTS 3.0。

Skill 位于 [`skills/task-voice`](skills/task-voice/SKILL.md)，符合 [Agent Skills 格式](https://agentskills.io/specification)。播放支持 macOS。本地模式面向 Apple Silicon，客户端仅依赖 Python 3 标准库；推理代码、依赖、模型和参考音频需要另外配置。远程模式不需本地模型，额外依赖 `websockets>=15,<16`。

## 安装 Skill 到 Claude Code / Codex 等项目

DeepSeek Harness 用户直接安装上面的插件即可，插件会自动注册 Skill。Claude Code、Codex 等宿主不在插件体系内，需要安装 Skill 目录。可以通过 npm 获取包内的 `skills/task-voice`，也可以克隆公开仓库；两种方式选其一。已有同名目录时先检查，不要覆盖。

### 通过 npm 安装

npm 安装的是整个包，Claude Code / Codex 只使用其中的 `skills/task-voice`：

```bash
npm install --prefix "$HOME/.local/share/task-voice-npm" @longbowzz/dsh-task-voice
mkdir -p .claude/skills
ln -s "$HOME/.local/share/task-voice-npm/node_modules/@longbowzz/dsh-task-voice/skills/task-voice" .claude/skills/task-voice
# Codex 项目可改用 .agents/skills/task-voice
```

### 通过 GitHub 克隆

```bash
git clone https://github.com/longbowzz/task-voice.git "$HOME/.local/share/task-voice-skill"
mkdir -p .claude/skills
ln -s "$HOME/.local/share/task-voice-skill/skills/task-voice" .claude/skills/task-voice
# Codex 项目可改用 .agents/skills/task-voice
```

用户级安装可使用 `~/.claude/skills/task-voice`、`~/.codex/skills/task-voice`，或宿主版本支持的 `~/.agents/skills/task-voice`。安装后重新加载会话，让宿主发现 Skill。

让 Skill 引导选择触发方式和声音方案，再配置并测试声音。仅选择本地模型时，才按[安装指引](skills/task-voice/INSTALL.md)复制配置模板、填写本机资源路径；系统语音和远程模式使用各自的 `configure` 命令。不同项目可共享同一配置和服务。

根据触发方式完成安装：

- **Agent 按任务汇报**：在项目的 CLAUDE.md 或 AGENTS.md 中加入以下指令。
- **Claude Code Stop hook 每轮播报**：按 [HOOKS.md](skills/task-voice/HOOKS.md) 生成配置片段，合并到宿主设置，并采用其中的摘要标记指令。不要同时保留每次最终回复前主动播报的要求，以免重复播放。Codex 当前使用 Agent 方式。

Agent 方式的指令示例：

> 每完成一项任务或需要汇报的阶段，在最终文字回复前调用 task-voice，播报简短、真实的中文总结。用户要求静音时跳过；播报失败不影响文字结果。

未配置 hook 时使用 Agent 主动调用。Stop hook 在本轮结束后异步播报最终回复中明确标出的短摘要，命令本身不额外调用大模型；它可省去主动播报的工具交互，但摘要和最终回复仍消耗 token，实际节省比例尚未测量。异步播报失败无法修改已经发出的文字回复，可按 HOOKS.md 查看最近状态。

安装或链接 Skill 不会自动安装 hook。配置片段含本机绝对路径，须检查后合并；本机设置、密钥、模型和音频不应提交。此仓库的 `.claude/settings.local.json` 与本机语音测试用 CLAUDE.md 已加入忽略规则，可复用的项目指令见 HOOKS.md。

## 默认声音与可选音色

默认推荐肥鱼 `feiyu-cute-cosyvoice3` 模型，搭配肥鱼发布包中的 `references/cute_N01.wav`，作为“星落落”（常用于 DeepSeek 娘／大肥鱼）的声音选项。使用配套音频即可，无需另外寻找参考音色；也可以换成其他参考音频。

注意：本机肥鱼发布包带有 `references/` 目录，但单独的模型权重目录不含参考音频。安装时需同时取得完整模型和配套参考文件，不能假设任意模型下载都包含音频。本仓库不分发这些资源。

也可选择官方基础模型 [`FunAudioLLM/Fun-CosyVoice3-0.5B-2512`](https://huggingface.co/FunAudioLLM/Fun-CosyVoice3-0.5B-2512)，并自行提供参考音频及准确逐字文本。当前后端对官方模型和肥鱼模型都要求一份参考音频；沿用配套音色是默认方案，自定义音色可选。模型与音频配置方法见[安装指引](skills/task-voice/INSTALL.md)。

## 行为

- 本地模型模式先检查现有服务，正常则复用；没有服务则检查固定配置路径，资源齐全后启动。系统语音和远程模式无需本地模型服务。
- 缺少资源时列出缺失项并提示安装，不自动下载大模型。
- 本地始终非流式生成；远程接收完整音频后再校验 WAV 并播放；并发调用排队。
- 每次有效播报在生成前和音频写入后清理缓存：最多最近 20 份 WAV、7 天、合计 100 MiB，位置为 `~/.local/state/agent-talk/audio/`；播放失败也不会跳过写入后的清理。
- 不安装定时任务，停用后文件不会自行消失；超过一天的会话去重记录在下一次播报时删除。
- 模型服务日志 `~/.local/state/agent-talk/server.log` 在下次启动服务时达到 5 MiB 才轮转，保留一份 `server.log.1`；运行中的日志仍可能增长。模型、参考音频和 Python 环境不自动清理。

仓库不包含本机配置、第三方代码、模型权重或参考声音。默认推荐肥鱼模型及配套参考音频，也允许使用官方基础模型或其他兼容的完整 CosyVoice 3 微调模型；任意衍生格式不保证兼容。本地模式不向在线模型服务发送摘要；远程模式会将播报文本发送至用户所选供应商，并可能产生费用。

## 相关项目与资源

- [SGLang Omni](https://github.com/sgl-project/sglang-omni)：本 Skill 使用的本地语音推理服务框架。
- [CosyVoice](https://github.com/FunAudioLLM/CosyVoice)：CosyVoice 语音合成项目，提供模型实现及相关组件。
- [Fun-CosyVoice3-0.5B-2512 官方基础模型](https://huggingface.co/FunAudioLLM/Fun-CosyVoice3-0.5B-2512)：可选的官方模型，使用当前后端时需自行配置参考音频。
- [FeiyuVoice-CosyVoice3（肥鱼声库）](https://huggingface.co/Esmerubphire/FeiyuVoice-CosyVoice3)：默认推荐声音的发布来源，包含 Cute / Gentle 两种风格及配套参考音频。包内模型布局与本 Skill 的完整检查点目录要求不同，请按[安装指引](skills/task-voice/INSTALL.md)配置，不要直接将发布包根目录作为 `model_path`。
- [星落落_oi](https://space.bilibili.com/30584746/)：肥鱼声库注明的原始音频素材创作者，署名、授权范围和使用条款请参阅[声库说明](https://huggingface.co/Esmerubphire/FeiyuVoice-CosyVoice3/blob/main/README.md)。

感谢上述项目与创作者。本 Skill 不包含第三方代码、模型或参考音频；相关资源的安装要求与使用条款以各自项目说明为准。

## 验证与限制

已进行规范字段检查、独立复制安装检查、配置选择检查、缺失资源/服务复用/启动命令验证，以及本机真实非流式合成与播放。Stop hook 已完成合成事件驱动的 macOS 系统语音验证，并在当前 Claude Code 会话中测试“Stop hook + 本地模型”，实际试听已获用户确认。

离线回归测试覆盖系统语音、远程协议与 Stop 适配器，不访问远程供应商：

```bash
python3 -m unittest discover -s skills/task-voice/scripts -p 'test_*.py' -v
```

未在全新机器上安装完整推理环境验证，也未覆盖所有 Claude Code 版本。模型可懂度和音色仍需人工试听；Stop hook 的摘要标记可能在终端中可见。

## 许可证

本仓库自己的代码和文档采用 [MIT License](LICENSE)。技能目录也附带同一许可证，便于单独分发：[skills/task-voice/LICENSE](skills/task-voice/LICENSE)。

SGLang Omni、CosyVoice、Fun-CosyVoice3、FeiyuVoice-CosyVoice3 等第三方项目、模型和参考音频不包含在本仓库中，遵循各自项目的许可证和使用条款。
