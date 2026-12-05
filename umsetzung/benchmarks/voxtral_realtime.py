"""Experimental real-time replay of local PCM through vLLM's local WebSocket."""

import asyncio
import base64
import json
import os
from pathlib import Path
import subprocess
import threading
import time
import urllib.error
import urllib.request
import wave

from asr_benchmark import distance, words
from runner import MIB, MODELS, gpu_free

MODEL = 'voxtral-realtime'
BASE = 'http://127.0.0.1:8000'


async def replay(audio, device):
    import websockets

    async with websockets.connect('ws://127.0.0.1:8000/v1/realtime') as ws:
        hello = json.loads(await asyncio.wait_for(ws.recv(), timeout=10))
        if hello['type'] != 'session.created':
            raise RuntimeError('vLLM did not create a realtime session')
        await ws.send(json.dumps({'type': 'session.update', 'model': MODEL}))
        await ws.send(json.dumps({'type': 'input_audio_buffer.commit'}))
        started = time.perf_counter()

        async def send():
            for i in range(0, len(audio), 3200):
                data = audio[i:i+3200]
                await asyncio.sleep(max(0, started + (i+len(data))/32000 - time.perf_counter()))
                await ws.send(json.dumps({'type': 'input_audio_buffer.append', 'audio': base64.b64encode(data).decode()}))
            await ws.send(json.dumps({'type': 'input_audio_buffer.commit', 'final': True}))

        async def receive():
            first = None
            async for raw in ws:
                event = json.loads(raw)
                if event['type'] == 'error':
                    raise RuntimeError(f'vLLM realtime error: {event.get("code", "unknown")}')
                if event['type'] == 'transcription.delta' and first is None and event.get('delta', '').strip():
                    first = time.perf_counter() - started
                if event['type'] == 'transcription.done':
                    return event['text'], first, time.perf_counter() - started
            raise RuntimeError('Realtime session closed before final transcript')

        async def reserve():
            while True:
                if await asyncio.to_thread(gpu_free, device) < 1024:
                    raise RuntimeError('VRAM-Reserve unterschritten')
                await asyncio.sleep(.5)

        async with asyncio.TaskGroup() as tasks:
            sender = tasks.create_task(send())
            guard = tasks.create_task(reserve())
            result = await asyncio.wait_for(receive(), timeout=len(audio)/32000 + 45)
            await sender
            guard.cancel()
        return result


def main():
    repo, revision, _ = MODELS[MODEL]
    directory = Path('/models') / MODEL / revision
    if not (directory / 'model.safetensors').is_file():
        raise RuntimeError('Please run the download service first')
    device = os.environ.get('BENCH_DEVICE', '0')
    free = gpu_free(device)
    total = int(subprocess.check_output(['nvidia-smi', '-i', device, '--query-gpu=memory.total',
                                        '--format=csv,noheader,nounits'], text=True, timeout=5))
    # Limit vLLM's advertised budget further for driver/allocator overhead.
    budget = min(14_000_000_000 // MIB, free - 1024) - 1536
    if budget < 8192:
        raise RuntimeError(f'Not enough VRAM: {free} MiB free, {budget} MiB budget')
    root = Path('/data').resolve()
    manifest = json.loads((root / 'manifest.json').read_text())
    if not manifest or len({row['id'] for row in manifest}) != len(manifest):
        raise ValueError('Manifest must contain unique clips')
    os.environ['CUDA_VISIBLE_DEVICES'] = device
    process = subprocess.Popen(['vllm', 'serve', str(directory), '--host', '127.0.0.1', '--port', '8000',
        '--served-model-name', MODEL, '--tokenizer-mode', 'mistral', '--quantization', 'compressed-tensors',
        '--dtype', 'bfloat16', '--enforce-eager', '--max-model-len', '4096', '--max-num-seqs', '1',
        '--gpu-memory-utilization', f'{budget/total:.6f}'])
    minimum_free = [free]
    stop = threading.Event()

    def sample():
        while not stop.wait(.25):
            try:
                minimum_free[0] = min(minimum_free[0], gpu_free(device))
            except (OSError, subprocess.SubprocessError, ValueError):
                return

    sampler = threading.Thread(target=sample, daemon=True)
    sampler.start()
    started = time.monotonic()
    try:
        deadline = time.monotonic() + 240
        while True:
            if process.poll() is not None or time.monotonic() >= deadline or gpu_free(device) < 1024:
                raise RuntimeError('vLLM start failed, timed out, or fell below the VRAM reserve')
            try:
                with urllib.request.urlopen(BASE + '/health', timeout=2):
                    ready_s = time.monotonic() - started
                    break
            except urllib.error.URLError:
                time.sleep(1)
        rows = []
        for row in manifest:
            path = (root / row['audio']).resolve(strict=True)
            if not path.is_relative_to(root):
                raise ValueError('Input must be inside benchmark directory')
            with wave.open(str(path), 'rb') as wav:
                if (wav.getnchannels(), wav.getsampwidth(), wav.getframerate()) != (1, 2, 16000):
                    raise ValueError('Expected 16 kHz mono PCM16')
                if not 0 < wav.getnframes() <= 45 * 16000:
                    raise ValueError('Expected audio of at most 45 seconds')
                audio = wav.readframes(wav.getnframes())
            if not rows:
                asyncio.run(replay(audio, device))
            text, first, done = asyncio.run(replay(audio, device))
            ref = words(row['reference'])
            if not ref:
                raise ValueError('Missing reference transcript')
            rows.append(dict(id=row['id'], suite=row['suite'], audio_s=len(audio)/32000,
                             errors=distance(ref, words(text)), words=len(ref), first_text_s=first,
                             finish_after_audio_s=done-len(audio)/32000))
        results = dict(model=repo, revision=revision, precision='W4A16', mode='realtime-paced',
                       budget_mib=budget, setup_s=ready_s, gpu_free_before_mib=free,
                       gpu_min_free_mib=minimum_free[0], gpu_peak_extra_mib=max(0, free-minimum_free[0]),
                       wer=sum(r['errors'] for r in rows)/sum(r['words'] for r in rows), clips=rows)
        try:
            results['peak_container_ram_mib'] = int(Path('/sys/fs/cgroup/memory.peak').read_text()) / MIB
        except (OSError, ValueError):
            pass
        path = Path('/results/voxtral-realtime.json')
        temp = path.with_suffix('.tmp')
        temp.write_text(json.dumps(results, indent=2) + '\n')
        temp.replace(path)
        print(f'WER: {results["wer"]:.2%}')
    finally:
        stop.set()
        sampler.join(timeout=5)
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=15)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()


if __name__ == '__main__':
    main()
