# task-voice

为任务完成或阶段汇报生成简短中文语音，使用本机 CosyVoice 3 / SGLang Omni 服务，完整合成后通过 macOS afplay 播放。

Skill 位于 [`skills/task-voice`](skills/task-voice/SKILL.md)，符合 [Agent Skills 格式](https://agentskills.io/specification)。目标环境为 macOS Apple Silicon，客户端仅依赖 Python 3 标准库。推理代码、依赖、模型和参考音频需要另外配置；可沿用模型发布包配套的参考音频，无需另找音色。

## 安装到其他项目

将此私有仓库克隆到一个长期保留的位置，需要当前 GitHub 账号具备访问权限：

```bash
gh repo clone longbowzz/task-voice "$HOME/.local/share/task-voice-skill"
```

在目标项目中选择相应的宿主目录创建软链接（已有同名目录时先检查，不要覆盖）：

```bash
mkdir -p .claude/skills
ln -s "$HOME/.local/share/task-voice-skill/skills/task-voice" .claude/skills/task-voice
# Codex 项目可改用 .agents/skills/task-voice
```

用户级安装可使用 `~/.claude/skills/task-voice`、`~/.codex/skills/task-voice`，或宿主版本支持的 `~/.agents/skills/task-voice`。安装后重新加载会话，让宿主发现 Skill。

阅读 [安装指引](skills/task-voice/INSTALL.md)，将配置模板复制到 `~/.config/task-voice/config.json` 并填写本机资源路径。不同项目可共享同一配置和服务。

在项目的 CLAUDE.md 或 AGENTS.md 中加入：

> 每完成一项任务或需要汇报的阶段，在最终文字回复前调用 task-voice，播报简短、真实的中文总结。用户要求静音时跳过；播报失败不影响文字结果。

这是一项 Agent 执行指令；Skill 不会自行安装宿主 Stop hook。

## 默认声音与可选音色

默认推荐肥鱼 `feiyu-cute-cosyvoice3` 模型，搭配肥鱼发布包中的 `references/cute_N01.wav`，作为“星落落”（常用于 DeepSeek 娘／大肥鱼）的声音选项。使用配套音频即可，无需另外寻找参考音色；也可以换成其他参考音频。

注意：本机肥鱼发布包带有 `references/` 目录，但单独的模型权重目录不含参考音频。安装时需同时取得完整模型和配套参考文件，不能假设任意模型下载都包含音频。本仓库不分发这些资源。

也可选择官方基础模型 [`FunAudioLLM/Fun-CosyVoice3-0.5B-2512`](https://huggingface.co/FunAudioLLM/Fun-CosyVoice3-0.5B-2512)，并自行提供参考音频及准确逐字文本。当前后端对官方模型和肥鱼模型都要求一份参考音频；沿用配套音色是默认方案，自定义音色可选。模型与音频配置方法见[安装指引](skills/task-voice/INSTALL.md)。

## 行为

- 先检查现有服务，正常则复用；没有服务则检查固定配置路径，资源齐全后启动。
- 缺少资源时列出缺失项并提示安装，不自动下载大模型。
- 始终非流式生成、校验完整 WAV 后播放；并发调用排队。
- 默认只保留最近 20 份音频，存于 `~/.local/state/agent-talk/audio/`，不进入仓库。

仓库不包含本机配置、第三方代码、模型权重或参考声音。默认推荐肥鱼模型及配套参考音频，也允许使用官方基础模型或其他兼容的完整 CosyVoice 3 微调模型；任意衍生格式不保证兼容。客户端不会向在线模型服务发送摘要。

## 相关项目与资源

- [SGLang Omni](https://github.com/sgl-project/sglang-omni)：本 Skill 使用的本地语音推理服务框架。
- [CosyVoice](https://github.com/FunAudioLLM/CosyVoice)：CosyVoice 语音合成项目，提供模型实现及相关组件。
- [Fun-CosyVoice3-0.5B-2512 官方基础模型](https://huggingface.co/FunAudioLLM/Fun-CosyVoice3-0.5B-2512)：可选的官方模型，使用当前后端时需自行配置参考音频。
- [FeiyuVoice-CosyVoice3（肥鱼声库）](https://huggingface.co/Esmerubphire/FeiyuVoice-CosyVoice3)：默认推荐声音的发布来源，包含 Cute / Gentle 两种风格及配套参考音频。包内模型布局与本 Skill 的完整检查点目录要求不同，请按[安装指引](skills/task-voice/INSTALL.md)配置，不要直接将发布包根目录作为 `model_path`。
- [星落落_oi](https://space.bilibili.com/30584746/)：肥鱼声库注明的原始音频素材创作者，署名、授权范围和使用条款请参阅[声库说明](https://huggingface.co/Esmerubphire/FeiyuVoice-CosyVoice3/blob/main/README.md)。

感谢上述项目与创作者。本 Skill 不包含第三方代码、模型或参考音频；相关资源的安装要求与使用条款以各自项目说明为准。

## 验证与限制

已进行规范字段检查、独立复制安装检查、配置选择检查、缺失资源/服务复用/启动命令验证，以及本机真实非流式合成与播放。未在全新机器上安装完整推理环境验证；模型可懂度需要人工试听。
