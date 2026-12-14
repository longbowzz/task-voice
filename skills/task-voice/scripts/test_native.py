"""Native mode isolation and audio retention regression checks."""
import argparse
import io
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch
import wave

import voice


class NativeTests(unittest.TestCase):
    def test_native_dispatch_and_cleanup_before_failed_playback(self):
        stream = io.BytesIO()
        with wave.open(stream, 'wb') as audio:
            audio.setparams((1, 2, 24000, 0, 'NONE', ''))
            audio.writeframes(b'\x00\x00' * 240)
        args = argparse.Namespace(text='测试', text_file=None, session_id='', no_play=False)
        with tempfile.TemporaryDirectory() as directory, patch.object(voice, 'STATE', Path(directory)):
            audio_dir = Path(directory) / 'audio'
            audio_dir.mkdir()
            for index in range(25):
                (audio_dir / f'{index}.wav').write_bytes(b'old')
            expired = Path(directory) / 'spoken-old.json'
            expired.write_text('{}')
            import os
            os.utime(expired, (time.time() - 90000,) * 2)
            with patch.object(voice, 'native_synthesize', return_value=stream.getvalue()), \
                    patch.object(voice, 'start', side_effect=AssertionError('local model started')), \
                    patch.object(voice, 'remote_synthesize', side_effect=AssertionError('remote called')), \
                    patch.object(voice.subprocess, 'run', side_effect=RuntimeError('playback failed')):
                with self.assertRaisesRegex(RuntimeError, 'playback failed'):
                    voice.speak({'mode': 'macos'}, args)
            self.assertEqual(len(list(audio_dir.glob('*.wav'))), 20)
            self.assertFalse(expired.exists())


if __name__ == '__main__':
    unittest.main()
