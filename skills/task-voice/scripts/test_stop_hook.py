import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import stop_hook


class StopHookTests(unittest.TestCase):
    def payload(self, text='修改已完成，测试通过。'):
        return {'hook_event_name': 'Stop', 'session_id': 'session', 'prompt_id': 'turn',
                'last_assistant_message': f'结果正文\n<!-- task-voice: {text} -->'}

    def test_explicit_marker_only(self):
        self.assertEqual(stop_hook.extract(self.payload()), '修改已完成，测试通过。')
        for text in ('', 'x' * 161, '访问 https://example.com', '代码 `run`', '/tmp/private', 'API_KEY=hidden'):
            self.assertIsNone(stop_hook.extract(self.payload(text)))
        self.assertIsNone(stop_hook.extract({'hook_event_name': 'Stop', 'last_assistant_message': '已完成'}))
        duplicate = self.payload()
        duplicate['last_assistant_message'] *= 2
        self.assertIsNone(stop_hook.extract(duplicate))

    def test_skip_subagents_and_recursive_stop(self):
        for extra in ({'agent_id': 'child'}, {'agent_type': 'custom'},
                      {'stop_hook_active': True}, {'hook_event_name': 'SubagentStop'}):
            self.assertIsNone(stop_hook.extract({**self.payload(), **extra}))

    def test_mute_missing_config_and_no_shell(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(stop_hook.voice, 'STATE', Path(directory)), patch.dict('os.environ', {}, clear=True):
            config = Path(directory) / 'config.json'
            self.assertEqual(stop_hook.run(self.payload(), config)['skipped'], 'configure_voice_first')
            config.write_text('{}')
            (Path(directory) / 'muted').touch()
            self.assertEqual(stop_hook.run(self.payload(), config)['skipped'], 'muted')
            (Path(directory) / 'muted').unlink()
            with patch.object(subprocess, 'run', return_value=subprocess.CompletedProcess([], 0)) as run:
                self.assertEqual(stop_hook.run(self.payload('结果已完成，保留 $(test) 原文。'), config), {'ok': True})
                self.assertIn('$(test)', run.call_args.kwargs['input'])
                self.assertNotIn('shell', run.call_args.kwargs)
                self.assertEqual(run.call_args.args[0][-2:], ['--session-id', 'session:turn'])
            with patch.object(subprocess, 'run', return_value=subprocess.CompletedProcess([], 1, 'private', 'private')):
                self.assertNotIn('private', json.dumps(stop_hook.run(self.payload(), config)))

    def test_settings_is_async_command(self):
        hook = stop_hook.settings(Path('/tmp/a b.json'))['hooks']['Stop'][0]['hooks'][0]
        self.assertEqual(hook['type'], 'command')
        self.assertTrue(hook['async'])
        self.assertIn("'/tmp/a b.json'", hook['command'])


if __name__ == '__main__':
    unittest.main()
