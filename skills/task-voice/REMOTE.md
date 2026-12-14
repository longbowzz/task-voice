# 远程语音设置

不想安装本地模型时，可选择远程模式。当前供应商只有火山引擎，接入 Seed TTS 2.0，使用与参考项目相同的双向 WebSocket 协议。暂未接入 TTS 3.0；不要将 API 路径中的 v3 当作模型版本。

远程模式会将播报文本发送至火山引擎，并可能产生费用。不会发送完整对话、代码或本地参考音频。请在了解供应商的数据处理和价格规则后使用。

## 开通账号、密钥和音色

1. 从[火山引擎官网](https://www.volcengine.com/)注册账号，进入[控制台](https://console.volcengine.com/)，按控制台要求完成认证。
2. 找到豆包语音／语音合成服务，开通 Seed TTS 2.0，检查额度、计费和资源授权。服务文档入口为[语音技术文档](https://www.volcengine.com/docs/6561)。控制台名称可能变化，以当前官方页面为准。
3. 在对应语音服务中创建或取得 API Key。这里需要能够访问语音合成的 API Key，不能直接用火山账号的通用 AccessKey/SecretKey 替代。如果账号仍使用旧版 App ID + Access Token，可采用下面的兼容配置。
4. 在音色列表中试听，选择支持 Seed TTS 2.0 且账号有权限的声音，复制其 **speaker ID**，不要只复制显示名称。参考实现的默认 ID 是 `zh_female_vv_uranus_bigtts`，是否可用以账号权限为准；Skill 不替用户决定音色。

不要在聊天中粘贴密钥，不要把密钥放进命令行参数、仓库或配置模板。Agent 不应读取其他项目的 .env 来代填密钥。

## 安装远程客户端

本地模式仍只需 Python 标准库。远程模式额外使用 `websockets>=15,<16`。建议单独创建环境，无需安装任何语音模型：

```bash
python3 -m venv "$HOME/.local/share/task-voice/remote-venv"
"$HOME/.local/share/task-voice/remote-venv/bin/python" -m pip install 'websockets>=15,<16'
```

下文的 `python3` 请替换成该环境中的 Python 绝对路径，Agent 后续也应使用该解释器。`doctor` 会检查当前解释器是否安装传输依赖。安装在固定目录时，Agent 可先检查并复用它。

## 保存选择

推荐让 Agent 直接打开 macOS 原生配置窗口，无需切换终端，也不需要 MCP 服务或额外界面依赖：

```bash
python3 /absolute/path/to/task-voice/scripts/voice.py configure --gui
```

窗口提供 speaker ID 和隐藏的 API Key 输入框。点击「保存」后切换至远程模式，保留已有本地设置；点击「取消」不写入配置。密钥通过脚本内部私有管道传递，独立保存至权限为 600 的本机凭据文件，不进入命令行参数或 Agent 输出。已有凭据时可留空保留。保存本身不会联网或计费，也不代表密钥已验证。不要单独运行内部 `setup_window.js`，其输出只应由配置脚本捕获。凭据文件是本机明文文件，具有相应文件权限的程序仍可读取。

也可在交互终端使用命令行向导，选择 `remote`、供应商和音色：

```bash
python3 /absolute/path/to/task-voice/scripts/voice.py configure
```

也可一次指定偏好；以下示例音色需要先在控制台确认可用：

```bash
python3 /absolute/path/to/task-voice/scripts/voice.py configure \
  --mode remote --provider volcengine --tts-version 2.0 \
  --voice zh_female_vv_uranus_bigtts
```

选择保存在 `~/.config/task-voice/config.json`，后续播报直接复用。使用 `--config` 或 `TASK_VOICE_CONFIG` 时保存至指定位置。已有本地路径会保留；切换回来运行 `configure --mode local`。首次选择本地模式还需按 [INSTALL.md](INSTALL.md) 配置模型路径。

密钥有两种方式：

- 推荐由用户在自己的终端或密钥管理工具中设置 `VOLCENGINE_TTS_API_KEY`，并确保启动 Agent 的进程继承它。环境变量优先于凭据文件。
- 若不方便管理环境变量，在自己的交互终端中运行相同的 `configure` 命令并增加 `--set-key`，通过隐藏输入填写。请打开 macOS「终端」执行，不要在 Agent 的 `!` 命令框运行需要交互输入的向导；该执行方式可能没有可读终端并返回 EOF。不要把密钥发给 Agent。密钥独立存入配置同目录的 `volcengine-credentials.json`，权限为 600，配置文件不包含密钥。

旧账号可由用户自行创建权限为 600 的凭据 JSON，内容为 `app_id`、`access_token` 两个字段，并在配置的 `remote.credentials_file` 中填写其绝对路径。不要把字段值贴进聊天。只允许在自己的本机编辑器中填写。API Key 存在时优先使用 API Key。

远程配置字段示例见 [config.remote.example.json](config.remote.example.json)。请使用绝对凭据路径或以 `~` 开头的路径。运行 `providers` 可列出当前可选供应商和版本。

## 检查与试听

```bash
python3 /absolute/path/to/task-voice/scripts/voice.py doctor
python3 /absolute/path/to/task-voice/scripts/voice.py speak --text '远程语音配置完成，这是一次测试。' --no-play
```

`doctor`、`status` 和远程模式的 `start` 只做本机检查，不发请求、不验证额度；`configured: true` 仅表示本机配置和传输依赖齐全。`speak` 才会实际发送文本并可能计费。用户明确选择远程、完成凭据设置并同意测试后，Agent 应执行短句测试，并提供输出 WAV 路径供试听。听取用户对音色和可懂度的反馈后再按需调整，不把离线测试称为远程验证成功。

API 会分块返回 PCM，客户端收到正常结束事件后才生成完整 WAV，再交给 afplay 播放。不会边生成边播放；本地 CosyVoice 始终保持 `stream: false`。请求失败不会自动切换供应商或本地模型，不会自动重试计费请求；检查密钥、Seed TTS 2.0 资源权限、speaker ID、网络及额度后再重试。

配置和凭据不随仓库分发。生成的音频可能包含播报内容，仍仅保留最近 20 份。
