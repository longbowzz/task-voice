---
name: task-voice
description: 在任务完成、阶段成果或阻塞需要汇报时，用本机 CosyVoice 3 播放简短中文总结，提醒用户阅读文字；自动复用或启动本地服务，资源缺失时提示安装。
compatibility: macOS Apple Silicon; Python 3; afplay; configured local SGLang Omni and CosyVoice 3 weights; matching reference audio. Works with agents that can execute local shell commands.
---

# 任务语音提醒

完成任务、阶段成果或需要用户处理的阻塞时，在最终文字回复前播报。普通工具调用、内部思考和子代理完成不单独播报。用户要求静音时跳过。

## 生成口头总结

由当前 Agent 写 1～3 句口语化中文，通常 30～80 字，最多 160 字。先说真实结果，再说一个关注点或下一步，必要时提醒“详细内容在文字里”。不要朗读路径、代码、Markdown、密钥或隐私内容。尚未验证时如实说明，不说全部完成。无需额外调用在线模型。

## 调用

以本 Skill 所在目录为基准定位 `scripts/voice.py`，将其解析为绝对路径后运行。不要假设当前工作目录或用户的项目位置。

```bash
python3 /absolute/path/to/task-voice/scripts/voice.py speak --text '任务已经完成，具体结果请看文字。'
```

文本含引号时优先使用 `speak --text-file /absolute/path/summary.txt` 或 stdin，禁止把文本拼成可执行 shell 代码。若宿主提供 session-id，传入 `--session-id` 用于短期去重。

配置优先级：命令行 `--config /absolute/path/config.json`、环境变量 `TASK_VOICE_CONFIG`、`~/.config/task-voice/config.json`。兼容旧安装时，最后回退到仓库根目录的 config.json。首次安装请阅读 [安装指引](INSTALL.md)，模板为 [config.example.json](config.example.json)。

```bash
python3 /absolute/path/to/task-voice/scripts/voice.py doctor
python3 /absolute/path/to/task-voice/scripts/voice.py status
python3 /absolute/path/to/task-voice/scripts/voice.py start
python3 /absolute/path/to/task-voice/scripts/voice.py speak --text '测试语音。' --no-play
```

## 服务处理与异常

1. 先检查本地服务健康状态和模型名称；就绪则复用。
2. 未运行时检查配置中固定目录内的代码、环境和模型；仅在配置了参考音频时检查该文件，资源齐全才启动并等待就绪。
3. 缺失资源时向用户列出缺失项、路径和安装指引。默认推荐肥鱼 `feiyu-cute-cosyvoice3` 完整模型及其发布包配套的 `references/cute_N01.wav`，无需用户另找参考音色。模型权重目录本身不一定包含音频，需要同时取得配套文件。也可下载官方 `FunAudioLLM/Fun-CosyVoice3-0.5B-2512` 基础模型，并由用户提供参考音频及准确逐字文本。当前后端对两种模型都要求一份参考音频；自定义音色可选，参考音频不可省略。不能保证任意衍生格式都兼容。更换模型后重新启动对应服务，核对实际模型路径并试听，详见 [安装指引](INSTALL.md)。未经用户要求不要自行下载大模型或替换依赖。
4. 端口冲突时报告，不停止未知进程。并发播报使用文件锁排队。
5. 服务或播放失败时继续给出文字结果，并说明播报失败；不无限重试，不使用其他系统声音冒充模型。

请求必须保持 `stream: false`，完整生成并校验 WAV 后再使用 macOS afplay 播放，禁止边合成边播放。返回 `played: true` 仅表示播放器正常结束，不能据此断言用户听到了声音。

服务常驻且只监听 127.0.0.1。日志、进程记录和最近 20 份 WAV 位于 `~/.local/state/agent-talk/`；音频可能包含口头总结，不要提交或上传。模型和参考声音由用户自行提供。

本 Skill 本身不会注册宿主的自动钩子。如需每次任务结束都调用，在项目的 CLAUDE.md 或 AGENTS.md 中明确要求执行 task-voice；仍须遵守静音指令。
