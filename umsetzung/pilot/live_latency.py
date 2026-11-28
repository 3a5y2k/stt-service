"""Measure WebSocket latency with audio packets paced in real time."""

import argparse
import asyncio
import json
import pathlib
import statistics
import subprocess
import time

from websockets.asyncio.client import connect

BYTES_PER_SECOND = 32000
PACKET_BYTES = BYTES_PER_SECOND // 4


def metrics(values):
    return ({'count': len(values), 'median_s': round(statistics.median(values), 3),
             'max_s': round(max(values), 3)} if values else {'count': 0})


async def run(args):
    pcm = subprocess.check_output(['ffmpeg', '-nostdin', '-v', 'error', '-i', args.input,
                                   '-t', str(args.seconds), '-ar', '16000', '-ac', '1', '-f', 's16le', '-'])
    duration = len(pcm) / BYTES_PER_SECOND
    if duration < args.seconds - .01:
        raise ValueError(f'Input provides only {duration:.3f}s')

    async with connect(args.url) as ws:
        ready = json.loads(await asyncio.wait_for(ws.recv(), 10))
        if ready['type'] != 'stream.ready':
            raise RuntimeError(ready)
        start = time.monotonic()
        events = [{'received_after_s': 0, **ready}]

        async def send():
            for pos in range(0, len(pcm), PACKET_BYTES):
                data = pcm[pos:pos + PACKET_BYTES]
                target = start + (pos + len(data)) / BYTES_PER_SECOND
                await asyncio.sleep(max(0, target - time.monotonic()))
                await ws.send(data)
            await ws.send('end')

        async def receive():
            async for message in ws:
                event = json.loads(message)
                events.append({'received_after_s': round(time.monotonic() - start, 3), **event})
                if event['type'] == 'stream.error':
                    raise RuntimeError(event)
                if event['type'] == 'stream.completed':
                    return
            raise RuntimeError('Missing stream.completed')

        await asyncio.wait_for(asyncio.gather(send(), receive()), duration + 60)

    blocks = [e for e in events if e['type'] == 'chunk.processed']
    segments = [e for e in events if e['type'] == 'segment.final']
    if not segments or abs(events[-1]['audio_seconds'] - duration) >= .01:
        raise RuntimeError('Incomplete run')
    per_minute = []
    for start in range(0, args.seconds, 60):
        end = start + 60
        block_window = [e for e in blocks if start < e['audio_seconds'] <= end]
        segment_window = [e for e in segments if start < e['end'] <= end]
        per_minute.append({
            'audio_interval_s': [start, min(end, args.seconds)],
            'block_end_to_output': metrics([e['received_after_s'] - e['audio_seconds'] for e in block_window]),
            'segment_end_to_output': metrics([e['received_after_s'] - e['end'] for e in segment_window]),
            'last_block_delay_s': round(block_window[-1]['received_after_s'] - block_window[-1]['audio_seconds'], 3) if block_window else None,
        })
    summary = {'audio_s': duration, 'block_s': ready['chunk_seconds'], 'first_text_s': segments[0]['received_after_s'],
               'completion_after_last_audio_s': round(events[-1]['received_after_s'] - duration, 3),
               'segments': len(segments), 'speaker_labels': sorted({e['speaker_label'] for e in segments if e.get('speaker_label')}),
               'unassigned': sum(not e.get('speaker_label') for e in segments), 'per_minute': per_minute}
    args.output.mkdir(parents=True, exist_ok=True)
    (args.output / 'ereignisse.jsonl').write_text(''.join(json.dumps(e, ensure_ascii=False) + '\n' for e in events))
    (args.output / 'messwerte.json').write_text(json.dumps(summary, indent=2) + '\n')
    print(json.dumps(summary), flush=True)


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('input')
    cli.add_argument('output', type=pathlib.Path)
    cli.add_argument('--seconds', type=int, default=180)
    cli.add_argument('--url', default='ws://127.0.0.1:9010/v1/transcription-streams/live?language=de&seconds=6')
    asyncio.run(run(cli.parse_args()))
