---
name: task-voice
description: 任务完成或阶段汇报时播放简短中文总结；支持 macOS 系统语音、本机 CosyVoice 3 与远程火山 Seed TTS 2.0，保存模式、供应商和音色偏好，并引导安装或密钥配置。
compatibility: macOS; Python 3.10+; afplay. Local mode requires Apple Silicon, SGLang Omni, CosyVoice 3 weights and reference audio; remote mode requires websockets 15 and Volcengine credentials. Works with agents that can execute local shell commands.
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

## 模式选择与持久化

先检查已有配置，直接沿用用户保存的 `mode`，不重复询问；旧配置未包含 `mode` 时继续使用本地模型。**首次没有配置时，必须先向用户介绍下面三种方案的优缺点，并询问采用哪种；不要替用户默认选择或先下载资源。** 用户要求切换时也提供同样的选择。

| 模式 | 优点 | 代价与限制 |
| --- | --- | --- |
| `macos`：macOS 系统语音 | 无需账号、密钥或部署模型；已安装音色可离线使用，无 API 费用，资源占用小 | 音色和自然度受系统声音限制，不支持参考音频克隆；更多系统音色可能需要下载 |
| `local`：部署 CosyVoice 3 | 离线，文本留在本机，可使用参考音频定制声音 | 需要安装推理环境、下载模型和参考音频，占用磁盘与内存，启动较慢；面向 Apple Silicon |
| `remote`：远程火山 Seed TTS 2.0 | 无需本地推理环境，供应商提供多种音色 | 需要联网、账号及密钥，可能计费，播报文本会发送给供应商 |

用户选择系统语音后运行 `configure --mode macos`，可用 `--voice Tingting` 指定已安装中文音色；`/usr/bin/say -v '?'` 列出本机声音。省略音色时沿用系统默认声音，不保证默认为中文。使用 `doctor` 检查，再用短句 `speak --no-play` 生成试听文件。系统模式无需启动模型服务，也不加载远程密钥。模型模式按 [INSTALL.md](INSTALL.md) 配置；远程模式按下文引导。远程文本会发送至供应商并可能计费，不能因任何模式失败自动切换其他模式。当前仅支持 macOS；Windows 留待未来兼容。

运行 `providers` 列出可用供应商；目前只有火山 Seed TTS 2.0。按 [REMOTE.md](REMOTE.md) 引导用户注册、开通服务、取得语音 API Key，在控制台试听并选择有权限的 speaker ID。不要索取聊天中的密钥或读取其他项目凭据；推荐直接运行 `configure --gui` 打开 macOS 原生窗口，让用户填写 speaker ID 和隐藏的 API Key。窗口由系统 osascript/AppKit 显示，不要求交互终端或 MCP。只读取配置脚本返回的保存状态，不单独运行或输出内部 `setup_window.js` 的结果，不读取凭据文件内容。取消时不保存。用户也可自行设置环境变量，或在交互终端运行 `configure --set-key`。

使用 `configure` 向导，或 `configure --mode remote --provider volcengine --tts-version 2.0 --voice <speaker-ID>` 保存选择；`configure --mode local` 切回本地且保留远程偏好。首次本地安装仍需填写模板路径。配置保存后，普通播报不会再次询问。远程运行时先检查并复用 `~/.local/share/task-voice/remote-venv/bin/python`，没有环境则按远程指引安装，后续所有命令使用该解释器。

远程 `doctor`、`status`、`start` 仅检查配置、凭据是否存在和传输依赖，不联网、不启动本地模型。用户完成设置并同意测试后，用短句执行 `speak --no-play`，提供文件供试听；成功前不能声称凭据或音色已验证。真实测试失败时报告原因，不自动重试计费请求。

## 本地服务处理与异常

1. 先检查本地服务健康状态和模型名称；就绪则复用。
2. 未运行时检查配置中固定目录内的代码、环境和模型；仅在配置了参考音频时检查该文件，资源齐全才启动并等待就绪。
3. 缺失资源时向用户列出缺失项、路径和安装指引。默认推荐肥鱼 `feiyu-cute-cosyvoice3` 完整模型及其发布包配套的 `references/cute_N01.wav`，无需用户另找参考音色。模型权重目录本身不一定包含音频，需要同时取得配套文件。也可下载官方 `FunAudioLLM/Fun-CosyVoice3-0.5B-2512` 基础模型，并由用户提供参考音频及准确逐字文本。当前后端对两种模型都要求一份参考音频；自定义音色可选，参考音频不可省略。不能保证任意衍生格式都兼容。更换模型后重新启动对应服务，核对实际模型路径并试听，详见 [安装指引](INSTALL.md)。未经用户要求不要自行下载大模型或替换依赖。
4. 端口冲突时报告，不停止未知进程。并发播报使用文件锁排队。
5. 服务或播放失败时继续给出文字结果，并说明播报失败；不无限重试，不使用其他系统声音冒充模型。

本地请求必须保持 `stream: false`。远程按供应商协议接收音频，必须收到正常结束事件、完整生成并校验 WAV 后再使用 macOS afplay 播放，禁止边合成边播放。返回 `played: true` 仅表示播放器正常结束，不能据此断言用户听到了声音。

本地模型服务常驻且只监听 127.0.0.1；系统语音无需服务。日志、进程记录和音频位于 `~/.local/state/agent-talk/`；每次有效播报在生成前及写入后触发清理，WAV 最多保留最近 20 份、7 天且合计不超过 100 MiB，播放失败也会执行写入后的清理。超过一天的会话去重记录会在下一次播报时删除。没有定时清理任务，不再使用时文件不会自行删除。`server.log` 在下次启动模型服务时若达到 5 MiB 则轮转，只保留一份旧日志；运行中的服务日志仍可能继续增长。模型、参考音频和远程 Python 环境不属于音频缓存，不会自动删除。音频可能包含口头总结，不要提交或上传。

本 Skill 本身不会注册宿主的自动钩子。如需每次任务结束都调用，在项目的 CLAUDE.md 或 AGENTS.md 中明确要求执行 task-voice；仍须遵守静音指令。
