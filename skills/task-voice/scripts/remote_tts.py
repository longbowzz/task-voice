"""Remote provider registry; credentials and vendor payloads never enter errors."""
import asyncio
import gzip
import io
import json
import os
from pathlib import Path
import struct
import time
import uuid
import wave

PROVIDERS = {'volcengine': {'name': '火山引擎 Seed TTS', 'versions': ['2.0']}}
URL = 'wss://openspeech.bytedance.com/api/v3/tts/bidirection'
CONNECTION_EVENTS = {1, 2, 50, 51, 52}
MAX_AUDIO = 24_000 * 2 * 180


def settings(cfg):
    remote = cfg.get('remote', {})
    if remote.get('provider') not in PROVIDERS:
        raise ValueError('请选择支持的远程供应商：volcengine')
    if remote.get('tts_version', '2.0') != '2.0':
        raise ValueError('当前只支持已确认协议的火山 TTS 2.0')
    if not isinstance(remote.get('voice'), str) or not remote['voice'].strip():
        raise ValueError('缺少火山音色 speaker ID，请运行 configure')
    return remote


def credentials(remote):
    key = os.environ.get(remote.get('api_key_env', 'VOLCENGINE_TTS_API_KEY'), '').strip()
    if key:
        return {'api_key': key}
    name = remote.get('credentials_file')
    if not name:
        return {}
    path = Path(name).expanduser()
    if not path.exists():
        return {}
    if path.stat().st_mode & 0o077:
        raise ValueError('凭据文件权限过宽，请在本机将权限设置为 600')
    try:
        data = json.loads(path.read_text())
        return {k: v.strip() for k, v in data.items()
                if k in ('api_key', 'app_id', 'access_token') and isinstance(v, str) and v.strip()}
    except (OSError, ValueError, AttributeError):
        raise ValueError('无法读取凭据文件，请检查 JSON 和文件权限') from None


def remote_doctor(cfg):
    remote = settings(cfg)
    c = credentials(remote)
    authenticated = bool(c.get('api_key') or (c.get('app_id') and c.get('access_token')))
    try:
        import websockets.asyncio.client  # noqa: F401
        transport = True
    except ImportError:
        transport = False
    return {'mode': 'remote', 'provider': remote['provider'], 'tts_version': '2.0',
            'voice': remote['voice'], 'configured': authenticated and transport,
            'credential_present': authenticated, 'transport_installed': transport,
            'network_checked': False, 'guide': str(Path(__file__).resolve().parents[1] / 'REMOTE.md')}


def packet(event, payload=None, session_id=''):
    body = struct.pack('>i', event)
    if event not in CONNECTION_EVENTS:
        sid = session_id.encode()
        body += struct.pack('>I', len(sid)) + sid
    data = json.dumps(payload or {}, ensure_ascii=False).encode()
    return b'\x11\x14\x10\x00' + body + struct.pack('>I', len(data)) + data


def unpack(data):
    if not isinstance(data, bytes) or len(data) < 4 or data[0] >> 4 != 1:
        raise ValueError('火山返回无效协议头')
    pos = (data[0] & 15) * 4
    kind, flags, compression = data[1] >> 4, data[1] & 15, data[2] & 15
    if pos < 4 or pos > len(data):
        raise ValueError('火山返回无效头长度')

    def integer(signed=False):
        nonlocal pos
        if pos + 4 > len(data):
            raise ValueError('火山协议字段被截断')
        value = int.from_bytes(data[pos:pos + 4], 'big', signed=signed)
        pos += 4
        return value

    def blob():
        nonlocal pos
        size = integer()
        if size > len(data) - pos:
            raise ValueError('火山协议内容被截断')
        value = data[pos:pos + size]
        pos += size
        return value

    code = integer() if kind == 15 else None
    if flags & 1 and kind != 15:
        integer(signed=True)
    event, sid = None, ''
    if flags & 4:
        event = integer(signed=True)
        if event in {50, 51, 52}:
            blob()
        elif event not in CONNECTION_EVENTS:
            try:
                sid = blob().decode()
            except UnicodeError:
                raise ValueError('火山返回无效会话 ID') from None
    payload = blob()
    if pos != len(data):
        raise ValueError('火山协议包含多余字段')
    if compression == 1:
        with gzip.GzipFile(fileobj=io.BytesIO(payload)) as compressed:
            payload = compressed.read(MAX_AUDIO + 1)
        if len(payload) > MAX_AUDIO:
            raise ValueError('火山解压内容超过限制')
    elif compression:
        raise ValueError('火山返回不支持的压缩格式')
    if kind == 15 or event in {51, 153}:
        raise ValueError(f'火山请求失败（类型 {kind}，事件 {event}，错误码 {code}），请检查凭据、音色权限和额度')
    return kind, event, sid, payload


async def volcengine_synthesize(cfg, text):
    remote = settings(cfg)
    c = credentials(remote)
    headers = {'X-Api-Resource-Id': 'seed-tts-2.0', 'X-Api-Connect-Id': str(uuid.uuid4()),
               'X-Api-Request-Id': str(uuid.uuid4())}
    if c.get('api_key'):
        headers['X-Api-Key'] = c['api_key']
    elif c.get('app_id') and c.get('access_token'):
        headers.update({'X-Api-App-Id': c['app_id'], 'X-Api-Access-Key': c['access_token']})
    else:
        raise ValueError('缺少火山凭据，请设置密钥环境变量或运行 configure --set-key；参阅 REMOTE.md')
    try:
        from websockets.asyncio.client import connect
        from websockets.exceptions import InvalidStatus
    except ImportError:
        raise ValueError('远程模式需要 websockets>=15,<16；请参阅 REMOTE.md 安装到运行脚本的 Python 环境') from None
    timeout = float(cfg.get('request_timeout', 180))
    if not 0 < timeout <= 600:
        raise ValueError('request_timeout 必须在 0～600 秒之间')
    deadline = time.monotonic() + timeout
    sid = str(uuid.uuid4())

    async def receive(ws, expected=None):
        for _ in range(10000):
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError()
            message = unpack(await asyncio.wait_for(ws.recv(), min(25, remaining)))
            if message[2] and message[2] != sid:
                raise ValueError('火山返回不匹配的会话 ID')
            if expected is None or message[1] == expected:
                return message
        raise ValueError('火山未返回预期事件')

    try:
        async with connect(URL, additional_headers=headers, open_timeout=min(15, timeout),
                           close_timeout=3, max_size=10 * 1024 * 1024) as ws:
            await ws.send(packet(1))
            await receive(ws, 50)
            base = {'speaker': remote['voice'], 'audio_params': {'format': 'pcm', 'sample_rate': 24000},
                    'additions': json.dumps({'context_texts': ['请用自然、清晰、简短的中文汇报语气说话。']}, ensure_ascii=False)}
            await ws.send(packet(100, {'event': 100, 'req_params': base}, sid))
            await receive(ws, 150)
            await ws.send(packet(200, {'event': 200, 'req_params': {**base, 'text': text}}, sid))
            await ws.send(packet(102, session_id=sid))
            audio = bytearray()
            for _ in range(10000):
                kind, event, _, payload = await receive(ws)
                if kind == 11:
                    audio.extend(payload)
                    if len(audio) > MAX_AUDIO:
                        raise ValueError('火山音频超过时长限制')
                if event == 152:
                    if not audio or len(audio) % 2:
                        raise ValueError('火山返回空音频或不完整 PCM')
                    break
            else:
                raise ValueError('火山未正常结束语音会话')
            await ws.send(packet(2))
            await receive(ws, 52)
    except InvalidStatus as exc:
        raise ValueError(f'火山握手失败（HTTP {exc.response.status_code}），请检查凭据、资源权限和额度') from None
    except TimeoutError:
        raise ValueError('火山连接或语音生成超时') from None
    except ValueError:
        raise
    except Exception:
        raise ValueError('火山连接或响应处理失败，请检查网络和供应商服务状态') from None
    result = io.BytesIO()
    with wave.open(result, 'wb') as wav:
        wav.setparams((1, 2, 24000, 0, 'NONE', 'not compressed'))
        wav.writeframes(audio)
    return result.getvalue()


SYNTHESIZERS = {'volcengine': volcengine_synthesize}


def remote_synthesize(cfg, text):
    remote = settings(cfg)
    return asyncio.run(SYNTHESIZERS[remote['provider']](cfg, text))
