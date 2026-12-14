"""Offline protocol, persistence and routing tests; no vendor requests."""
import argparse
import asyncio
import io
import json
import os
from pathlib import Path
import struct
import sys
import tempfile
import types
import unittest
from unittest.mock import patch
import wave

import preferences
import remote_tts as remote
import voice


def response(event, payload=b'{}', sid='session', kind=9):
    identity = b'connection' if event in {50, 51, 52} else sid.encode()
    return bytes([0x11, (kind << 4) | 4, 0x10, 0]) + struct.pack('>iI', event, len(identity)) + identity + struct.pack('>I', len(payload)) + payload


class Tests(unittest.TestCase):
    def test_protocol_rejects_truncation_and_secret_error(self):
        good = response(152)
        self.assertEqual(remote.unpack(good)[1], 152)
        for length in range(len(good)):
            with self.assertRaises(ValueError):
                remote.unpack(good[:length])
        error = b'\x11\xf0\x10\x00' + struct.pack('>II', 401, 11) + b'secret-data'
        with self.assertRaises(ValueError) as caught:
            remote.unpack(error)
        self.assertNotIn('secret-data', str(caught.exception))

    def test_save_and_switch_preserves_settings(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'config.json'
            preferences.save_json(path, {'repo': '/existing/model'})
            args = argparse.Namespace(mode='remote', provider='volcengine', tts_version='2.0', voice='speaker', set_key=False)
            preferences.configure(path, args)
            args.mode = 'local'
            preferences.configure(path, args)
            value = json.loads(path.read_text())
            self.assertEqual(value['repo'], '/existing/model')
            self.assertEqual(value['remote']['voice'], 'speaker')
            self.assertEqual(value['mode'], 'local')
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)

    def test_remote_speak_never_starts_local_model(self):
        data = io.BytesIO()
        with wave.open(data, 'wb') as wav:
            wav.setparams((1, 2, 24000, 0, 'NONE', 'not compressed'))
            wav.writeframes(b'\0\0' * 240)
        with tempfile.TemporaryDirectory() as directory, patch.object(voice, 'STATE', Path(directory)), patch.object(voice, 'start') as start, patch.object(voice, 'remote_synthesize', return_value=data.getvalue()):
            args = argparse.Namespace(text='测试', text_file=None, session_id='', no_play=True)
            result = voice.speak({'mode': 'remote'}, args)
            self.assertFalse(result['played'])
            self.assertTrue(Path(result['audio']).exists())
            start.assert_not_called()

    def test_remote_flow_and_incomplete_audio(self):
        class FakeSocket:
            def __init__(self, odd=False):
                self.events = iter([response(50), response(150), response(352, b'\0' if odd else b'\0\0\1\0', kind=11), response(152), response(52)])
                self.sent = []
            async def send(self, value):
                self.sent.append(value)
            async def recv(self):
                return next(self.events)
            async def __aenter__(self):
                return self
            async def __aexit__(self, *args):
                pass
        class InvalidStatus(Exception):
            pass
        cfg = {'remote': {'provider': 'volcengine', 'voice': 'speaker'}}
        for odd in (False, True):
            socket = FakeSocket(odd)
            modules = {'websockets': types.ModuleType('websockets'), 'websockets.asyncio': types.ModuleType('websockets.asyncio'), 'websockets.asyncio.client': types.SimpleNamespace(connect=lambda *a, **k: socket), 'websockets.exceptions': types.SimpleNamespace(InvalidStatus=InvalidStatus)}
            with patch.dict(sys.modules, modules), patch.object(remote, 'credentials', return_value={'api_key': 'test-only'}), patch.object(remote.uuid, 'uuid4', return_value='session'):
                if odd:
                    with self.assertRaisesRegex(ValueError, '不完整'):
                        asyncio.run(remote.volcengine_synthesize(cfg, '测试'))
                else:
                    data = asyncio.run(remote.volcengine_synthesize(cfg, '测试'))
                    with wave.open(io.BytesIO(data)) as wav:
                        self.assertEqual(wav.getnframes(), 2)
                    self.assertEqual([struct.unpack('>i', value[4:8])[0] for value in socket.sent], [1, 100, 200, 102, 2])

    def test_window_save_and_cancel_keep_secrets_out_of_result(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'config.json'
            preferences.save_json(path, {'repo': '/existing/model'})
            result = types.SimpleNamespace(returncode=0, stdout=json.dumps({'voice': 'speaker', 'api_key': 'fake-window-secret'}))
            with patch.object(preferences.sys, 'platform', 'darwin'), patch.object(preferences.subprocess, 'run', return_value=result) as run:
                saved = preferences.configure_window(path)
                self.assertNotIn('fake-window-secret', json.dumps(saved))
                self.assertNotIn('fake-window-secret', str(run.call_args))
            cfg = json.loads(path.read_text())
            self.assertEqual(cfg['repo'], '/existing/model')
            self.assertEqual(cfg['mode'], 'remote')
            secret_path = Path(cfg['remote']['credentials_file'])
            self.assertEqual(json.loads(secret_path.read_text())['api_key'], 'fake-window-secret')
            self.assertEqual(secret_path.stat().st_mode & 0o777, 0o600)
            before = path.read_bytes()
            with patch.object(preferences.sys, 'platform', 'darwin'), patch.object(remote, 'credentials', return_value={}), patch.object(preferences.subprocess, 'run', return_value=types.SimpleNamespace(returncode=0, stdout='{"cancelled":true}')):
                self.assertEqual(preferences.configure_window(path), {'saved': False, 'cancelled': True})
            self.assertEqual(path.read_bytes(), before)

    def test_env_secret_precedes_private_file(self):
        with patch.dict(os.environ, {'VOLCENGINE_TTS_API_KEY': 'test-only'}):
            self.assertEqual(remote.credentials({'credentials_file': '/nonexistent'})['api_key'], 'test-only')


if __name__ == '__main__':
    unittest.main()
