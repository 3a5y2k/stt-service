"""Send an audio or video file to the local WebSocket pilot (requires websockets)."""

import argparse
import asyncio
import json
import subprocess
import time

from websockets.asyncio.client import connect


async def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('input')
    cli.add_argument('--duration', type=int, default=95)
    cli.add_argument('--url', default='ws://127.0.0.1:9010/v1/transcription-streams/live?language=de')
    args = cli.parse_args()
    pcm = subprocess.check_output(['ffmpeg', '-nostdin', '-v', 'error', '-i', args.input, '-t', str(args.duration),
                                   '-ar', '16000', '-ac', '1', '-f', 's16le', '-'])
    if not pcm:
        raise SystemExit('Empty input')
    async with connect(args.url) as ws:
        ready = json.loads(await ws.recv())
        assert ready['type'] == 'stream.ready', ready
        step = ready['chunk_seconds'] * 32000
        labels, count, unassigned, delays, last_start = set(), 0, 0, [], 0.0
        # One block ahead so Nemotron receives the look-ahead before we wait
        # for the preceding block's acknowledgement.
        await ws.send(pcm[:step])
        for offset in range(0, len(pcm), step):
            started = time.monotonic()
            end = offset + step >= len(pcm)
            if end:
                await ws.send('end')
            else:
                await ws.send(pcm[offset + step:offset + 2 * step])
            while True:
                event = json.loads(await asyncio.wait_for(ws.recv(), 60))
                kind = event['type']
                if kind == 'segment.final':
                    assert event['start'] >= last_start - .01, event
                    last_start = event['start']
                    count += 1
                    assert 'speaker_label' in event and 'person_id' not in event and 'speaker_matches' not in event, event
                    if event['speaker_label']:
                        labels.add(event['speaker_label'])
                    else:
                        unassigned += 1
                elif kind == 'chunk.processed':
                    delays.append(time.monotonic() - started)
                    if not end:
                        break
                elif kind == 'stream.completed':
                    assert count and abs(event['audio_seconds'] - len(pcm) / 32000) < .01
                    print(json.dumps({'audio_seconds': event['audio_seconds'], 'segments': count,
                                      'labels': sorted(labels), 'unassigned': unassigned,
                                      'max_post_send_seconds': round(max(delays), 2)}))
                    return
                elif kind == 'stream.error':
                    raise RuntimeError(event)


if __name__ == '__main__':
    asyncio.run(main())
