#!/usr/bin/env python3
"""Optional Claude Code Stop adapter. Reads only explicit speech markers."""
import argparse
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys

import voice

MARKER = re.compile(r'<!-- task-voice: ([^\r\n]*?) -->')


def extract(payload):
    if payload.get('hook_event_name') != 'Stop' or payload.get('stop_hook_active'):
        return None
    if payload.get('agent_id') or payload.get('agent_type'):
        return None
    text = payload.get('last_assistant_message')
    if not isinstance(text, str):
        return None
    matches = MARKER.findall(text)
    if len(matches) != 1:
        return None
    summary = matches[0].strip()
    # Reject obvious code, links, paths and credential material. This is not a
    # privacy classifier: the agent must choose non-sensitive speech content.
    if not 1 <= len(summary) <= 160 or any(x in summary for x in ('`', '<', '>', '/', '\\')):
        return None
    if re.search(r'https?:|api[_ -]?key|token\s*[:=]|secret\s*[:=]', summary, re.I):
        return None
    return summary


def run(payload, config, no_play=False):
    if os.environ.get('TASK_VOICE_MUTE') == '1' or (voice.STATE / 'muted').exists():
        return {'skipped': 'muted'}
    summary = extract(payload)
    if summary is None:
        return {'skipped': 'no_valid_marker'}
    if not config.is_file():
        return {'skipped': 'configure_voice_first'}
    command = [sys.executable, str(Path(__file__).with_name('voice.py')),
               '--config', str(config), 'speak']
    # Use per-turn identity so separate replies with identical summaries still
    # announce; duplicate delivery of this turn uses the existing speech lock.
    identity = str(payload.get('session_id', '')) + ':' + str(payload.get('prompt_id', ''))
    if payload.get('session_id'):
        command += ['--session-id', identity]
    if no_play:
        command.append('--no-play')
    result = subprocess.run(command, input=summary, text=True, capture_output=True, check=False)
    if result.returncode:
        # Never persist or print subprocess output: it may include provider data.
        return {'error': 'speech_failed', 'exit_code': result.returncode}
    return {'ok': True}


def settings(config):
    command = shlex.join([sys.executable, str(Path(__file__).resolve()), '--config', str(config)])
    return {'hooks': {'Stop': [{'hooks': [{'type': 'command', 'command': command,
                                          'async': True, 'timeout': 600}]}]}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', type=Path, default=voice.DEFAULT_CONFIG)
    parser.add_argument('--print-settings', action='store_true')
    parser.add_argument('--no-play', action='store_true', help='Generate WAV without playback for testing')
    args = parser.parse_args()
    config = args.config.expanduser().resolve()
    if args.print_settings:
        print(json.dumps(settings(config), ensure_ascii=False, indent=2))
        return
    try:
        # Bound incoming payload; never open transcript_path or substitute paths
        # from a truncated message. Missing markers are a safe no-op.
        raw = sys.stdin.read(1024 * 1024 + 1)
        if len(raw) > 1024 * 1024:
            result = {'skipped': 'payload_too_large'}
        else:
            payload = json.loads(raw)
            result = run(payload, config, args.no_play) if isinstance(payload, dict) else {'skipped': 'invalid_payload'}
    except Exception:
        result = {'error': 'hook_failed'}
    # Fixed-size status only; neither final replies nor keys go into this file.
    voice.STATE.mkdir(parents=True, exist_ok=True, mode=0o700)
    with voice.lock('hook-status.lock'):
        path = voice.STATE / 'stop-hook-status.json'
        path.write_text(json.dumps(result))
        path.chmod(0o600)
    # Exit zero and emit no decision/additionalContext: never restart the agent.


if __name__ == '__main__':
    main()
