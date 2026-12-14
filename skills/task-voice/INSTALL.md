# 本地语音服务安装

支持 macOS Apple Silicon；客户端只需 Python 3 标准库，播放使用系统 afplay。推理服务及模型需要单独安装，不随 Skill 分发。

## 固定目录与配置

建议统一放在 `~/.local/share/task-voice/`：

```text
~/.local/share/task-voice/
├── sglang-omni/          # 服务代码与 .venv-apple 环境
├── CosyVoice/           # 包含 third_party/Matcha-TTS
├── models/feiyu-cute-cosyvoice3/
└── references/cute_N01.wav
```

将本 Skill 的 `config.example.json` 复制为 `~/.config/task-voice/config.json`（先创建父目录），按实际位置修改。脚本支持路径中的 `~`。已有本地安装可以直接填写现有路径，不必搬移或重复下载。

也可通过 `TASK_VOICE_CONFIG` 或命令行 `--config` 指定配置。命令行参数放在子命令前：

```bash
python3 /absolute/path/to/task-voice/scripts/voice.py --config /absolute/path/config.json doctor
python3 /absolute/path/to/task-voice/scripts/voice.py start
```

`doctor` 检查文件是否存在、非空，以及命令是否可执行；不会导入模型代码或下载资源。它不保证 Python 依赖兼容或模型完整性。启动失败查看 `~/.local/state/agent-talk/server.log`。

## 下载与依赖

- SGLang Omni：https://github.com/sgl-project/sglang-omni 。本机验证的代码版本是 `579f5d089`，使用 SGLang 0.5.22 环境。参考该版本 `docs/` 中的 Apple Silicon 安装说明安装环境。该短提交号需要在上游或提供该版本的源码仓库中可解析；如果不可用，请先取得匹配源码。不要直接将最新版服务代码与旧环境混用。
- CosyVoice：https://github.com/FunAudioLLM/CosyVoice ，需下载 Matcha-TTS 子模块。按照服务版本对应的安装说明配置依赖。
- 模型：测试使用 `feiyu-cute-cosyvoice3` 完整权重，包含 llm.pt、flow.pt、hift.pt、campplus.onnx、speech_tokenizer_v3.onnx、cosyvoice3.yaml 及 CosyVoice-BlankEN。微调模型和 cute_N01.wav 没有在本仓库提供公开下载来源，请向原始提供方获取。基础模型信息：https://huggingface.co/FunAudioLLM/Fun-CosyVoice3-0.5B-2512 。基础模型与微调模型的声音和效果不能等同。
- 参考音频：cute_N01.wav 对应文本为 `我已经准备好了，我们开始吧。`，更换音频时必须更新 reference_text。
- FFmpeg 7：`brew install ffmpeg@7`，根据实际安装位置配置 ffmpeg_lib。

服务必须使用允许读取参考音频目录的启动参数。脚本已固定使用单请求、单 vocoder batch、非流式请求。不要为此安装 CUDA 专用依赖。

## 验证

依次运行 doctor、start、speak --no-play，再试听生成的文件，确认中文内容和音色；仅生成成功不能证明可懂度。确认后可运行 speak 直接播放。

Skill 会先复用就绪服务，没有服务且资源齐全时才启动，缺失资源时只提示。它不会下载模型、自动更新依赖或停止未知进程。
