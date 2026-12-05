"""CPU mixed-load benchmark: 30 s of live audio with five concurrent uploads."""

import argparse
import asyncio
import io
import json
import statistics
import time
import urllib.error
import urllib.request
import uuid
import wave
from pathlib import Path

from websockets.asyncio.client import connect

BYTES_PER_SECOND = 32000
PACKET_BYTES = BYTES_PER_SECOND // 4


async def benchmark(base, pcm):
    wsurl = 'ws' + base.removeprefix('http') + '/v1/transcription-streams/live?language=de&seconds=6'
    buffer = io.BytesIO()
    with wave.open(buffer, 'wb') as wav:
        wav.setparams((1, 2, 16000, 0, 'NONE', 'not compressed'))
        wav.writeframes(pcm[:12 * BYTES_PER_SECOND])
    file = buffer.getvalue()

    def request(path, upload=None):
        headers, body = {}, None
        if upload:
            boundary = uuid.uuid4().hex
            headers = {'Content-Type': 'multipart/form-data; boundary=' + boundary,
                       'Idempotency-Key': uuid.uuid4().hex}
            body = (f'--{boundary}\r\nContent-Disposition: form-data; name="audio_file"; filename="{upload}"\r\n'
                    'Content-Type: audio/wav\r\n\r\n').encode() + file + f'\r\n--{boundary}--\r\n'.encode()
        try:
            with urllib.request.urlopen(urllib.request.Request(base + path, body, headers), timeout=35) as response:
                return response.status, json.load(response)
        except urllib.error.HTTPError as error:
            return error.code, json.load(error)

    async def wait(url):
        for _ in range(180):
            code, state = await asyncio.to_thread(request, url)
            assert code == 200, code
            if state['status'] not in ('queued', 'running'):
                assert state['status'] == 'done', state['status']
                return state
            await asyncio.sleep(.5)
        raise TimeoutError(url)

    async def jobs():
        await asyncio.sleep(4)
        results = await asyncio.gather(*(asyncio.to_thread(request, '/jobs?language=de', f'parallel-{i}.wav')
                                         for i in range(5)))
        codes = sorted(code for code, _ in results)
        assert codes == [202, 202, 202, 202, 503], codes

        async def collect(code, payload):
            if code != 202:
                return {'http': code}
            state = await wait(payload['status_url'])
            return {'http': code, 'status': state['status'],
                    'finished_after_submit_s': round(state['finished_at'] - state['created_at'], 2)}

        return await asyncio.gather(*(collect(*result) for result in results))

    async def stream(mixed=False):
        async with connect(wsurl) as ws:
            assert json.loads(await asyncio.wait_for(ws.recv(), 10))['type'] == 'stream.ready'
            second = None
            if mixed:
                async with connect(wsurl) as ws2:
                    second = json.loads(await asyncio.wait_for(ws2.recv(), 10))
                    assert second.get('code') == 'busy', second
            start = time.monotonic()
            delays, first_text = [], None

            async def send():
                for pos in range(0, len(pcm), PACKET_BYTES):
                    data = pcm[pos:pos + PACKET_BYTES]
                    await asyncio.sleep(max(0, start + (pos + len(data)) / BYTES_PER_SECOND - time.monotonic()))
                    await ws.send(data)
                await ws.send('end')

            async def receive():
                nonlocal first_text
                async for message in ws:
                    elapsed = time.monotonic() - start
                    event = json.loads(message)
                    if event['type'] == 'chunk.processed':
                        delays.append(round(elapsed - event['audio_seconds'], 2))
                    if event['type'] == 'segment.final' and first_text is None:
                        first_text = round(elapsed, 2)
                    if event['type'] == 'stream.completed':
                        return
                raise RuntimeError('stream incomplete')

            results = await asyncio.wait_for(asyncio.gather(send(), receive(), *([jobs()] if mixed else [])), 110)
            assert first_text is not None and len(delays) == 5, delays
            return {'first_text_s': first_text, 'block_end_delay_s': delays,
                    'median_block_delay_s': statistics.median(delays), 'second_stream': second,
                    'jobs': results[-1] if mixed else []}

    code, result = await asyncio.to_thread(request, '/jobs?language=de', 'warmup.wav')
    assert code == 202, code
    await wait(result['status_url'])
    baseline = await stream()
    print('Stream alone:', baseline, flush=True)
    return {'baseline': baseline, 'mixed': await stream(True)}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('input', type=Path, help='30 s of mono PCM s16le, 16 kHz')
    parser.add_argument('output', type=Path)
    parser.add_argument('--base', default='http://127.0.0.1:9012')
    args = parser.parse_args()
    pcm = args.input.read_bytes()
    if len(pcm) != 30 * BYTES_PER_SECOND:
        parser.error('expected exactly 30 s of mono PCM s16le at 16 kHz')
    summary = json.dumps(asyncio.run(benchmark(args.base.rstrip('/'), pcm)), indent=2)
    args.output.write_text(summary + '\n')
    print(summary)
