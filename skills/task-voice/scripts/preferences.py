"""Persist task-voice preferences without placing credentials in config output."""
import getpass
import json
import os
from pathlib import Path
import tempfile
import subprocess
import sys


def configure_window(path):
    """Collect credentials in a native window; never return them to the caller."""
    if sys.platform != 'darwin':
        raise ValueError('原生配置窗口目前支持 macOS')
    path = Path(path).expanduser().resolve()
    cfg = json.loads(path.read_text()) if path.exists() else {}
    remote = dict(cfg.get('remote', {}))
    from remote_tts import credentials
    existing = credentials(remote)
    has_credential = bool(existing.get('api_key') or (existing.get('app_id') and existing.get('access_token')))
    initial = json.dumps({'voice': remote.get('voice', ''), 'hasCredential': has_credential})
    result = subprocess.run(
        ['/usr/bin/osascript', '-l', 'JavaScript',
         str(Path(__file__).with_name('setup_window.js')), initial],
        capture_output=True, text=True)
    if result.returncode:
        # osascript output can contain entered data; never include it in errors.
        raise ValueError('配置窗口未能完成，请检查 macOS 桌面会话是否可用。未保存配置。')
    try:
        values = json.loads(result.stdout)
        if values.get('cancelled'):
            return {'saved': False, 'cancelled': True}
        voice = values['voice'].strip()
        key = values['api_key'].strip()
    except (ValueError, KeyError, TypeError, AttributeError):
        raise ValueError('配置窗口返回无效结果。未保存配置。') from None
    if not voice:
        raise ValueError('音色 speaker ID 不可为空。未保存配置。')
    if not key and not has_credential:
        raise ValueError('首次设置需要填写 API Key。未保存配置。')
    remote.update(provider='volcengine', tts_version='2.0', voice=voice)
    remote.setdefault('api_key_env', 'VOLCENGINE_TTS_API_KEY')
    remote.setdefault('credentials_file', str(path.parent / 'volcengine-credentials.json'))
    if key:
        save_json(remote['credentials_file'], {'api_key': key})
    cfg.update(mode='remote', remote=remote)
    save_json(path, cfg)
    return {'saved': True, 'mode': 'remote', 'config': str(path),
            'network_checked': False,
            'environment_key_overrides_file': bool(os.environ.get(remote['api_key_env'])),
            'next': '配置已保存；尚未请求远程服务或验证密钥。'}


def save_json(path, value):
    """Atomically replace a private JSON file (including when it already exists)."""
    path = Path(path).expanduser()
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd, temporary = tempfile.mkstemp(prefix='.' + path.name, dir=path.parent)
    try:
        with os.fdopen(fd, 'w') as handle:
            json.dump(value, handle, ensure_ascii=False, indent=2)
            handle.write('\n')
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def choose(prompt, options, default):
    print(prompt)
    for key, label in options.items():
        print(f'  {key}: {label}')
    answer = input(f'选择 [{default}]: ').strip() or default
    if answer not in options:
        raise ValueError('无效选择')
    return answer


def configure(path, args):
    """Explicit setup only; ordinary synthesis never prompts or changes mode."""
    if args.set_key and not os.isatty(0):
        raise ValueError('隐藏输入密钥需要交互终端；请打开 macOS 终端执行此命令，不要在 Agent 的 ! 命令框执行，也不要在聊天中粘贴密钥。配置尚未保存。')
    path = Path(path).expanduser().resolve()
    cfg = json.loads(path.read_text()) if path.exists() else {}
    mode = args.mode or choose('选择语音模式', {
        'macos': 'macOS 系统声音：设置简单、免费，直接使用已安装声音；音色比较机械，不够自然、不太好听',
        'local': 'CosyVoice 3 本地模型：大肥鱼配套音色非常可爱、动听，语气比较自然，可离线使用；需下载模型和参考音频、安装环境，占用磁盘和内存',
        'remote': '火山 Seed TTS 2.0：很多种音色可选，本地无需部署模型；需要付费、联网及账号密钥，播报文本会发送给供应商',
    }, cfg.get('mode', 'macos'))
    cfg['mode'] = mode
    if mode == 'macos':
        native = dict(cfg.get('macos', {}))
        if args.voice:
            native['voice'] = args.voice
        cfg['macos'] = native
    if mode == 'remote':
        provider = args.provider or choose('选择远程供应商', {'volcengine': '火山引擎 TTS'}, 'volcengine')
        remote = dict(cfg.get('remote', {}))
        remote['provider'] = provider
        version = args.tts_version or '2.0'
        if provider != 'volcengine' or version != '2.0':
            raise ValueError('当前支持火山 Seed TTS 2.0')
        remote['tts_version'] = version
        voice = args.voice or input(f"控制台所选音色的 speaker ID [{remote.get('voice', '')}]: ").strip() or remote.get('voice')
        if not voice:
            raise ValueError('请先在火山控制台选择音色并提供 speaker ID；参阅 REMOTE.md')
        remote['voice'] = voice
        remote.setdefault('api_key_env', 'VOLCENGINE_TTS_API_KEY')
        remote.setdefault('credentials_file', str(path.parent / 'volcengine-credentials.json'))
        if args.set_key:
            if not os.isatty(0):
                raise ValueError('--set-key 需要交互终端；请在自己的终端执行，勿在聊天中粘贴密钥')
            key = getpass.getpass('火山 TTS API Key（隐藏输入，仅保存到本机私有文件）: ').strip()
            if not key:
                raise ValueError('API Key 不可为空')
            save_json(remote['credentials_file'], {'api_key': key})
        cfg['remote'] = remote
    save_json(path, cfg)
    return {'saved': True, 'mode': mode, 'config': str(path),
            'next': '运行 doctor 检查配置，再运行 speak --text 测试语音 --no-play；远程测试会发送文本并可能计费'}
