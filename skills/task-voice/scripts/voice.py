#!/usr/bin/env python3
"""Task voice: local CosyVoice or remote TTS, with complete WAV playback."""
import argparse
import contextlib
import fcntl
import hashlib
import io
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import time
import urllib.request
import uuid
import wave

from preferences import configure
from remote_tts import remote_doctor, remote_synthesize

SKILL_ROOT = Path(__file__).resolve().parents[1]
ROOT = SKILL_ROOT.parent.parent
DEFAULT_CONFIG = Path(os.environ.get('TASK_VOICE_CONFIG',
    str(Path.home() / '.config/task-voice/config.json'))).expanduser()
# Keep existing installations working; new installations use the user config.
if 'TASK_VOICE_CONFIG' not in os.environ and not DEFAULT_CONFIG.exists() and (ROOT / 'config.json').exists():
    DEFAULT_CONFIG = ROOT / 'config.json'
STATE = Path.home() / '.local/state/agent-talk'
HTTP = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def output(value):
    print(json.dumps(value, ensure_ascii=False), flush=True)


@contextlib.contextmanager
def lock(name):
    STATE.mkdir(parents=True, exist_ok=True, mode=0o700)
    with (STATE / name).open('a') as handle:
        deadline = time.monotonic() + 600
        while True:
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() > deadline:
                    raise RuntimeError('等待其他播报超时')
                time.sleep(0.25)
        try:
            yield
        finally:
            fcntl.flock(handle, fcntl.LOCK_UN)


def request(cfg, path, payload=None, timeout=3):
    body = None if payload is None else json.dumps(payload).encode()
    req = urllib.request.Request(
        f"http://127.0.0.1:{cfg['port']}{path}", data=body,
        headers={'Content-Type': 'application/json'})
    with HTTP.open(req, timeout=timeout) as response:
        data = response.read()
        if path == '/v1/audio/speech' and response.headers.get('X-Finish-Reason') != 'stop':
            raise RuntimeError('语音生成未正常完成，拒绝播放')
        return data


def ready(cfg):
    try:
        health = json.loads(request(cfg, '/health'))
        data = json.loads(request(cfg, '/v1/models'))
        return health.get('running') is True and any(
            item.get('id') == cfg['model_name'] for item in data.get('data', []))
    except (OSError, ValueError):
        return False


def port_busy(cfg):
    with socket.socket() as sock:
        return sock.connect_ex(('127.0.0.1', cfg['port'])) == 0


def assets(cfg):
    """Inspect fixed configured locations without importing model code."""
    required = {
        'SGLang Omni 服务代码': Path(cfg['repo']) / 'sglang_omni/__init__.py',
        'Python 环境': Path(cfg['python']),
        '服务启动命令': Path(cfg['cli']),
        'CosyVoice 代码': Path(cfg['cosyvoice_repo']) / 'cosyvoice/cli/cosyvoice.py',
        'Matcha-TTS 代码': Path(cfg['cosyvoice_repo']) / 'third_party/Matcha-TTS/matcha/models/matcha_tts.py',
        'FFmpeg 动态库目录': Path(cfg['ffmpeg_lib']),
    }
    if cfg.get('reference_audio'):
        required['参考音频'] = Path(cfg['reference_audio'])
    for name in ('llm.pt', 'flow.pt', 'hift.pt', 'campplus.onnx',
                 'speech_tokenizer_v3.onnx', 'cosyvoice3.yaml',
                 'CosyVoice-BlankEN/config.json', 'CosyVoice-BlankEN/model.safetensors'):
        required['模型 ' + name] = Path(cfg['model_path']) / name
    missing = [{'name': name, 'path': str(path)} for name, path in required.items()
               if not path.exists() or (path.is_file() and path.stat().st_size == 0)]
    for key in ('python', 'cli'):
        if Path(cfg[key]).exists() and not os.access(cfg[key], os.X_OK):
            missing.append({'name': key + ' 不可执行', 'path': cfg[key]})
    return {'installed': not missing, 'missing': missing,
            'config': cfg.get('_config_path', str(ROOT / 'config.json')),
            'install_guide': str(SKILL_ROOT / 'INSTALL.md')}


def start(cfg):
    with lock('startup.lock'):
        if ready(cfg):
            return {'ready': True, 'reused': True}
        if port_busy(cfg):
            raise RuntimeError('端口已被占用，但服务模型不匹配或尚未就绪；不会停止已有进程')
        installation = assets(cfg)
        if not installation['installed']:
            missing = '\n'.join(f"- {item['name']}: {item['path']}" for item in installation['missing'])
            raise RuntimeError('本地语音服务尚未安装完整，请先下载并安装以下资源：\n' + missing
                               + '\n安装指引：' + installation['install_guide']
                               + '\n配置文件：' + installation['config'])
        record = STATE / ('server-' + str(cfg['port']) + '.json')
        if record.exists():
            prior = json.loads(record.read_text())
            # A recorded PID may have been reused; compare its command before waiting.
            process = subprocess.run(['ps', '-p', str(prior['pid']), '-o', 'command='],
                                     capture_output=True, text=True, check=False)
            expected = prior.get('command', [])
            if process.returncode == 0 and expected and all(
                    part in process.stdout for part in expected):
                deadline = time.monotonic() + cfg['startup_timeout']
                while time.monotonic() < deadline:
                    if ready(cfg):
                        return {'ready': True, 'reused': True, 'pid': prior['pid']}
                    try:
                        os.kill(prior['pid'], 0)
                    except ProcessLookupError:
                        break
                    time.sleep(1)
                else:
                    raise RuntimeError('已有服务仍未就绪，请查看 server.log')
        env = os.environ.copy()
        # Keep routing credentials out of the local model worker environment.
        for key in list(env):
            if any(marker in key.upper() for marker in ('API_KEY', 'AUTH_TOKEN', 'ACCESS_TOKEN')):
                env.pop(key)
        env['PATH'] = str(Path(cfg['python']).parent) + ':/opt/homebrew/bin:' + env.get('PATH', '')
        env['PYTHONPATH'] = ':'.join(cfg.get('extra_python_paths', []) + [cfg['cosyvoice_repo'], cfg['cosyvoice_repo'] + '/third_party/Matcha-TTS'])
        env['DYLD_LIBRARY_PATH'] = cfg['ffmpeg_lib']
        env['HF_HUB_OFFLINE'] = '1'
        env['TRANSFORMERS_OFFLINE'] = '1'
        env['MODELSCOPE_OFFLINE'] = '1'
        env['PYTHONDONTWRITEBYTECODE'] = '1'
        command = [cfg['cli'], 'serve', '--model-path', cfg['model_path'],
                   '--model-name', cfg['model_name'], '--host', '127.0.0.1',
                   '--port', str(cfg['port']),
                   '--tts_engine.engine.max_running_requests', '1',
                   '--vocoder.factory.max_batch_size', '1']
        if cfg.get('reference_audio'):
            command += ['--allowed-local-media-path', str(Path(cfg['reference_audio']).parent)]
        # Rotate before starting a new writer; never move a live service's log.
        log_path = STATE / 'server.log'
        if log_path.exists() and log_path.stat().st_size >= 5 * 1024 * 1024:
            log_path.replace(STATE / 'server.log.1')
        with log_path.open('ab') as log:
            proc = subprocess.Popen(command, cwd=cfg['repo'], env=env,
                                    stdin=subprocess.DEVNULL, stdout=log,
                                    stderr=subprocess.STDOUT, start_new_session=True)
        record.write_text(json.dumps({'pid': proc.pid, 'started': time.time(), 'command': command}))
        deadline = time.monotonic() + cfg['startup_timeout']
        while time.monotonic() < deadline:
            if ready(cfg):
                return {'ready': True, 'reused': False, 'pid': proc.pid}
            if proc.poll() is not None:
                raise RuntimeError(f'服务启动失败，退出码 {proc.returncode}；日志：{STATE / "server.log"}')
            time.sleep(1)
        raise RuntimeError(f'服务加载超时；进程 {proc.pid} 保留，日志：{STATE / "server.log"}')


def cleanup_audio():
    """Bound retained output even when synthesis or playback later fails."""
    audio_dir = STATE / 'audio'
    audio_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    files = sorted(audio_dir.glob('*.wav'), key=lambda p: p.stat().st_mtime, reverse=True)
    retained_bytes = 0
    now = time.time()
    for index, path in enumerate(files):
        size = path.stat().st_size
        if index >= 20 or now - path.stat().st_mtime > 7 * 86400 or retained_bytes + size > 100 * 1024 * 1024:
            path.unlink(missing_ok=True)
        else:
            retained_bytes += size
    for marker in STATE.glob('spoken-*.json'):
        if now - marker.stat().st_mtime > 86400:
            marker.unlink(missing_ok=True)


def native_synthesize(cfg, text):
    """Use installed macOS voices; no model server or network request."""
    import tempfile
    native = cfg.get('macos', {})
    with tempfile.TemporaryDirectory(prefix='native-', dir=STATE) as directory:
        path = Path(directory) / 'speech.wav'
        command = ['/usr/bin/say', '--file-format=WAVE', '--data-format=LEI16@24000', '-o', str(path)]
        if native.get('voice'):
            command += ['-v', native['voice']]
        if native.get('rate'):
            command += ['-r', str(native['rate'])]
        # Send text on stdin so it cannot become a say option.
        subprocess.run(command + ['-f', '-'], input=text, text=True, check=True,
                       capture_output=True, timeout=cfg.get('request_timeout', 180))
        return path.read_bytes()


def speak(cfg, args):
    text = Path(args.text_file).read_text() if args.text_file else args.text
    if text is None:
        text = sys.stdin.read()
    text = text.strip()
    if not text or len(text) > 160:
        raise ValueError('播报文本必须为 1～160 个字符')
    digest = hashlib.sha256(text.encode()).hexdigest()
    with lock('speech.lock'):
        cleanup_audio()
        marker = STATE / ('spoken-' + hashlib.sha256(args.session_id.encode()).hexdigest() + '.json') if args.session_id else None
        if marker and marker.exists():
            previous = json.loads(marker.read_text())
            if previous.get('digest') == digest and time.time() - previous.get('at', 0) < 300:
                return {'played': False, 'duplicate': True}
        if cfg.get('mode', 'local') == 'remote':
            data = remote_synthesize(cfg, text)
        elif cfg.get('mode') == 'macos':
            data = native_synthesize(cfg, text)
        else:
            start(cfg)
            payload = {'model': cfg['model_name'], 'input': text, 'response_format': 'wav',
                       'stream': False, 'seed': 42}
            if cfg.get('reference_audio'):
                payload['ref_audio'] = cfg['reference_audio']
                if cfg.get('reference_text'):
                    payload['ref_text'] = cfg['reference_text']
            data = request(cfg, '/v1/audio/speech', payload, cfg['request_timeout'])
        with wave.open(io.BytesIO(data), 'rb') as audio:
            if (audio.getframerate(), audio.getnchannels(), audio.getsampwidth()) != (24000, 1, 2):
                raise RuntimeError('服务返回的音频格式不符合预期')
            frames = audio.getnframes()
            seconds = frames / audio.getframerate()
            if seconds <= 0 or len(audio.readframes(frames)) != frames * 2:
                raise RuntimeError('服务返回空音频或不完整音频')
        audio_dir = STATE / 'audio'
        audio_dir.mkdir(exist_ok=True, mode=0o700)
        path = audio_dir / (uuid.uuid4().hex + '.wav')
        path.write_bytes(data)
        cleanup_audio()
        if not args.no_play:
            subprocess.run(['/usr/bin/afplay', str(path)], check=True, timeout=seconds + 15)
            if marker:
                marker.write_text(json.dumps({'digest': digest, 'at': time.time()}))
        # Bound retained audio; never include spoken text in the process log.
        for old in sorted(audio_dir.glob('*.wav'), key=lambda p: p.stat().st_mtime)[:-20]:
            old.unlink()
        return {'played': not args.no_play, 'audio': str(path), 'seconds': round(seconds, 2)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', default=str(DEFAULT_CONFIG))
    commands = parser.add_subparsers(dest='command', required=True)
    commands.add_parser('start')
    commands.add_parser('status')
    commands.add_parser('doctor')
    commands.add_parser('providers')
    setup = commands.add_parser('configure')
    setup.add_argument('--mode', choices=['macos', 'local', 'remote'])
    setup.add_argument('--provider', choices=['volcengine'])
    setup.add_argument('--tts-version', choices=['2.0'])
    setup.add_argument('--voice')
    setup.add_argument('--set-key', action='store_true')
    setup.add_argument('--gui', action='store_true', help='打开 macOS 原生远程配置窗口')
    speech = commands.add_parser('speak')
    group = speech.add_mutually_exclusive_group()
    group.add_argument('--text')
    group.add_argument('--text-file')
    speech.add_argument('--session-id', default='')
    speech.add_argument('--no-play', action='store_true')
    args = parser.parse_args()
    config_path = Path(args.config).expanduser().resolve()
    if args.command == 'providers':
        from remote_tts import PROVIDERS
        output(PROVIDERS)
        return
    if args.command == 'configure':
        if args.gui:
            from preferences import configure_window
            output(configure_window(config_path))
        else:
            output(configure(config_path, args))
        return
    if not config_path.is_file():
        raise RuntimeError(f'缺少配置：{config_path}；请先选择 macos（系统语音）、local（部署模型）或 remote（远程服务），'
                           '再运行 configure --mode <选择>；详见 SKILL.md')
    cfg = json.loads(config_path.read_text())
    cfg['_config_path'] = str(config_path.resolve())
    mode = cfg.get('mode', 'local')
    if mode not in ('macos', 'local', 'remote'):
        raise ValueError('mode 必须是 macos、local 或 remote')
    if mode == 'macos':
        if args.command in ('doctor', 'status', 'start'):
            output({'mode': 'macos', 'installed': Path('/usr/bin/say').is_file(),
                    'voice': cfg.get('macos', {}).get('voice', '系统默认'),
                    'network_checked': False, 'server_required': False})
        else:
            output(speak(cfg, args))
        return
    if mode == 'remote':
        if args.command in ('doctor', 'status', 'start'):
            output(remote_doctor(cfg))
        else:
            output(speak(cfg, args))
        return
    for key in ('repo', 'python', 'cli', 'model_path', 'cosyvoice_repo', 'ffmpeg_lib'):
        cfg[key] = str(Path(cfg[key]).expanduser())
    if cfg.get('reference_audio'):
        cfg['reference_audio'] = str(Path(cfg['reference_audio']).expanduser())
    elif cfg.get('reference_text'):
        raise ValueError('reference_text 需要同时配置 reference_audio')
    cfg['extra_python_paths'] = [str(Path(p).expanduser()) for p in cfg.get('extra_python_paths', [])]
    if not isinstance(cfg['port'], int) or not 1024 <= cfg['port'] <= 65535:
        raise ValueError('Invalid local port')
    if args.command == 'status':
        output({'ready': ready(cfg), 'url': f"http://127.0.0.1:{cfg['port']}",
                'log': str(STATE / 'server.log'), **assets(cfg)})
    elif args.command == 'doctor':
        output(assets(cfg))
    elif args.command == 'start':
        output(start(cfg))
    else:
        output(speak(cfg, args))


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        output({'error': str(exc)})
        sys.exit(1)
