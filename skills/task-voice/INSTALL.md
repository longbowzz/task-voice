# 本地语音服务安装

首次使用应先让用户选择 macOS 系统语音、部署本地模型或远程模型。系统语音使用 `configure --mode macos`，无需以下推理安装步骤；不想部署但希望使用供应商声音可选[远程模式](REMOTE.md)。三种模式的选择均会保存，已有配置继续使用。目前项目仅支持 macOS，Windows 未来适配。

支持 macOS Apple Silicon；客户端只需 Python 3 标准库，播放使用系统 afplay。推理服务及模型需要单独安装，不随 Skill 分发。

## 固定目录与配置

建议统一放在 `~/.local/share/task-voice/`：

```text
~/.local/share/task-voice/
├── sglang-omni/          # 服务代码与 .venv-apple 环境
├── CosyVoice/           # 包含 third_party/Matcha-TTS
├── models/feiyu-cute-cosyvoice3/
└── FeiyuVoice-CosyVoice3/references/cute_N01.wav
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
- 模型：默认推荐肥鱼 `feiyu-cute-cosyvoice3` 完整模型及发布包配套参考音频；也可选官方基础模型，见下文。
- 参考音频：当前后端必需。默认使用配套 `cute_N01.wav`，模板提供本机已验证配套文件的文本；若所取得的音频不同，必须核对并修改逐字文本。自定义音色可选。
- FFmpeg 7：`brew install ffmpeg@7`，根据实际安装位置配置 ffmpeg_lib。

服务使用允许读取所配置参考音频目录的启动参数。脚本固定使用单请求、单 vocoder batch、非流式请求。不要为此安装 CUDA 专用依赖。

## 选择和下载语音模型

默认推荐肥鱼模型及配套参考音频，作为“星落落”（常用于 DeepSeek 娘／大肥鱼）的声音选项。本机肥鱼完整发布包包含 `references/cute_N01.wav`，而单独的模型权重目录不含音频。请从 [Esmerubphire/FeiyuVoice-CosyVoice3](https://huggingface.co/Esmerubphire/FeiyuVoice-CosyVoice3) 取得模型和配套参考文件，按模板填写各自路径；本仓库不托管这些文件。发布包中的 Cute 微调权重为 `models/feiyu_cute_F6_0040.pt`，基础组件位于 `models/Fun-CosyVoice3-0.5B-2512/`；本 Skill 需要包含全部所需组件、且将所选 LLM 权重命名为 `llm.pt` 的完整检查点目录。不要直接把发布包根目录当作 `model_path`，也不要覆盖下载的原始权重。

若希望使用官方基础模型，可选择 [FunAudioLLM/Fun-CosyVoice3-0.5B-2512](https://huggingface.co/FunAudioLLM/Fun-CosyVoice3-0.5B-2512)。先检查本地是否已有完整模型；已有则复用路径，不重复下载。如需下载且已安装 Hugging Face CLI，可以运行：

```bash
hf download FunAudioLLM/Fun-CosyVoice3-0.5B-2512 \
  --local-dir "$HOME/.local/share/task-voice/models/Fun-CosyVoice3-0.5B-2512"
```

此命令下载整个模型仓库，文件较大；Skill 只提供指引，不自动执行。运行环境的安装方式以模型及后端文档为准。

更换模型时更新配置：

- `model_path`：所下载模型的本地目录；目录名不限，不要求包含 feiyu。
- `reference_audio` 与 `reference_text`：肥鱼默认使用发布包配套音频及其准确文本；选择官方基础模型时，请自行提供有权使用的参考音频及准确逐字文本。两种模型在当前后端都要求一份参考音频，留空会返回 HTTP 400：`exactly one speech reference is required`。仅填写文本而不提供音频也不可用。
- `model_name`：服务对外使用的模型 ID，启动参数与客户端必须一致；它不必等于模型的本地目录名。当前后端默认使用 `FunAudioLLM/Fun-CosyVoice3-0.5B-2512`。

“基于 CosyVoice 3”本身不能保证兼容：当前后端要求完整的 CosyVoice 3 检查点和匹配的架构/词表/音频组件。仅含 LoRA/增量权重的仓库、GGUF/其他转换格式或需要定制代码的模型不能直接套用；需先按其说明合并或适配。CosyVoice 1/2 也不属于本 Skill 当前的兼容范围。

当前资源检查要求 llm.pt、flow.pt、hift.pt、campplus.onnx、speech_tokenizer_v3.onnx、cosyvoice3.yaml 以及 CosyVoice-BlankEN/config.json 和 model.safetensors。文件齐全只是初步检查；换模型后必须重新启动对应服务并试听，不要把旧模型的运行服务当成新模型已经生效。若有进程占用端口，先核对进程归属，再由使用者维护服务或选择另一个配置端口。

## 验证

依次运行 doctor、start、speak --no-play，再试听生成的文件，确认中文内容和音色；仅生成成功不能证明可懂度。确认后可运行 speak 直接播放。

Skill 会先复用就绪服务，没有服务且资源齐全时才启动，缺失资源时只提示。它不会下载模型、自动更新依赖或停止未知进程。
