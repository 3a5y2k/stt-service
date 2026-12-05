"""Download pinned weights or run a local, single-model German ASR benchmark."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import resource
import subprocess
import shutil
import tarfile
import tempfile
import threading
import time
import urllib.request
import wave

MIB = 1024**2
RATE = 16000
CPU_MODELS = {'parakeet': 'int8', 'cohere': 'int8', 'granite-ctc': 'fp32'}
COHERE_ARCHIVE = 'sherpa-onnx-cohere-transcribe-14-lang-int8-2026-04-01'
COHERE_SHA = 'bd582588d50685a795dcd2807ab77e11361b8312d96c53884682def45ab4206d'
COHERE_FILES = ('encoder.int8.onnx', 'encoder.int8.onnx.data', 'decoder.int8.onnx', 'tokens.txt')
MODELS = {
    'parakeet': ('csukuangfj/sherpa-onnx-nemo-parakeet-tdt-0.6b-v3-int8',
                 'ed5d745623472f97cfc2e6c2916ee248798fc5a8', ['*.onnx', 'tokens.txt']),
    'qwen': ('Qwen/Qwen3-ASR-1.7B', '7278e1e70fe206f11671096ffdd38061171dd6e5',
             ['*.json', 'merges.txt', 'model-*.safetensors']),
    'voxtral': ('mistralai/Voxtral-Mini-3B-2507', '3060fe34b35ba5d44202ce9ff3c097642914f8f3',
                ['*.json', 'model-*.safetensors']),
    'voxtral-realtime': ('pavanperi/Voxtral-Mini-4B-Realtime-2602_W4A16_G128',
                         '8537651a873264ac6e7d6f7c0868942ca13b6b7d', ['*.json', 'model.safetensors']),
    'voxtral-realtime-native': ('mistralai/Voxtral-Mini-4B-Realtime-2602',
                                '2769294da9567371363522aac9bbcfdd19447add',
                                ['config.json', 'generation_config.json', 'processor_config.json', 'tekken.json', 'model.safetensors']),
    'cohere': ('k2-fsa/' + COHERE_ARCHIVE, COHERE_SHA, COHERE_FILES),
    'granite-ctc': ('ibm-granite/granite-speech-5.0-470m-turboctc', 'b8e0718e5b6d70b2e079add8a07c7689c95b89f1',
                    ['*.json', 'model.safetensors']),
    'granite': ('ibm-granite/granite-speech-5.0-2b', 'cf467f6cc2698739019113bc71739c4663b81d80',
                ['*.json', 'merges.txt', 'chat_template.jinja', 'model.safetensors']),
}


def allocator_budget(free_mib):
    # Keep 1 GiB free and another 768 MiB for CUDA outside the Torch allocator.
    return min(14_000_000_000 // MIB, free_mib - 1024) - 768


def gpu_free(device):
    value = subprocess.check_output(['nvidia-smi', '-i', device, '--query-gpu=memory.free',
                                     '--format=csv,noheader,nounits'], text=True, timeout=5)
    return int(value.strip())


def gpu_setup(name):
    device = os.environ.get('BENCH_DEVICE', '0')
    free = gpu_free(device)
    cap = allocator_budget(free)
    minimum = {'qwen': 6144, 'voxtral': 10000, 'granite': 7168, 'voxtral-realtime-native': 11000}[name]
    if cap < minimum:
        raise RuntimeError(f'{name}: {free} MiB frei, {cap} MiB für Torch zulässig; '
                           f'Start benötigt mindestens {minimum} MiB Torch-Budget.')
    os.environ['CUDA_VISIBLE_DEVICES'] = device
    import torch
    torch.cuda.set_per_process_memory_fraction(min(1, cap * MIB / torch.cuda.get_device_properties(0).total_memory))
    return torch, device, cap


def read_wav(path):
    import numpy as np
    with wave.open(str(path), 'rb') as f:
        seconds = f.getnframes() / RATE
        if (f.getframerate(), f.getnchannels(), f.getsampwidth()) != (RATE, 1, 2) or not 0 < seconds <= 45:
            raise ValueError(f'{path.name}: PCM16-Mono-WAV mit 16 kHz und höchstens 45 s erforderlich')
        samples = np.frombuffer(f.readframes(f.getnframes()), '<i2').astype('float32') / 32768
    return samples, seconds


def make_onnx(name, directory):
    import sherpa_onnx
    common = dict(tokens=str(directory / 'tokens.txt'), num_threads=int(os.environ.get('BENCH_THREADS', '6')), provider='cpu')
    if name == 'cohere':
        recognizer = sherpa_onnx.OfflineRecognizer.from_cohere_transcribe(
            encoder=str(directory / 'encoder.int8.onnx'), decoder=str(directory / 'decoder.int8.onnx'),
            language='de', **common)
    else:
        recognizer = sherpa_onnx.OfflineRecognizer.from_transducer(
            encoder=str(directory / 'encoder.int8.onnx'), decoder=str(directory / 'decoder.int8.onnx'),
            joiner=str(directory / 'joiner.int8.onnx'), model_type='nemo_transducer', **common)

    def transcribe(x, _path):
        stream = recognizer.create_stream()
        stream.accept_waveform(RATE, x)
        recognizer.decode_stream(stream)
        return stream.result.text

    return transcribe


def make_granite(name, directory, torch, device):
    from transformers import AutoModelForCTC, AutoModelForSpeechSeq2Seq, AutoProcessor
    processor = AutoProcessor.from_pretrained(directory, local_files_only=True)
    dtype = torch.float32 if device == 'cpu' else torch.bfloat16
    model_type = AutoModelForCTC if name == 'granite-ctc' else AutoModelForSpeechSeq2Seq
    model = model_type.from_pretrained(directory, dtype=dtype, local_files_only=True).to(device)
    if name == 'granite-ctc':
        def transcribe(x, _path):
            inputs = processor([x], sampling_rate=RATE, device=device).to(device, dtype=dtype)
            return processor.batch_decode(model.generate(**inputs), skip_special_tokens=True)[0]
    else:
        prompt = processor.tokenizer.apply_chat_template([{'role': 'user', 'content':
            '<|audio|>The speech is in German. Transcribe it exactly; do not translate. Can you transcribe the speech into a written format?'}],
            tokenize=False, add_generation_prompt=True)

        def transcribe(x, _path):
            inputs = processor(prompt, torch.from_numpy(x)[None], device=device, return_tensors='pt').to(device)
            ids = model.generate(**inputs, max_new_tokens=512, do_sample=False, num_beams=1)
            return processor.tokenizer.decode(ids[0, inputs['input_ids'].shape[-1]:], skip_special_tokens=True)
    return transcribe


def make_gpu(name, directory, torch, device='cuda:0', paced=False):
    dtype = torch.float32 if device == 'cpu' else torch.bfloat16
    if name == 'voxtral-realtime-native':
        from transformers import VoxtralRealtimeForConditionalGeneration, VoxtralRealtimeProcessor
        processor = VoxtralRealtimeProcessor.from_pretrained(directory, local_files_only=True)
        model = VoxtralRealtimeForConditionalGeneration.from_pretrained(
            directory, dtype=dtype, device_map=device, local_files_only=True)

        if paced:
            return make_paced_replay(processor, model, device, dtype)

        def transcribe(x, _path):
            inputs = processor(x, sampling_rate=RATE, return_tensors='pt').to(device, dtype=dtype)
            return processor.batch_decode(model.generate(**inputs), skip_special_tokens=True)[0]
        return transcribe
    if name == 'granite':
        return make_granite(name, directory, torch, device)
    if name == 'qwen':
        from qwen_asr import Qwen3ASRModel
        model = Qwen3ASRModel.from_pretrained(str(directory), dtype=dtype, device_map=device,
                                             max_inference_batch_size=1, max_new_tokens=512)

        def transcribe(x, _path):
            return model.transcribe(audio=(x, RATE), language='German')[0].text
    else:
        from transformers import AutoProcessor, VoxtralForConditionalGeneration
        processor = AutoProcessor.from_pretrained(directory, local_files_only=True)
        model = VoxtralForConditionalGeneration.from_pretrained(directory, dtype=dtype,
                                                                device_map=device, local_files_only=True)

        def transcribe(_x, path):
            inputs = processor.apply_transcription_request(language='de', audio=str(path), model_id=MODELS[name][0])
            inputs = inputs.to(device, dtype=dtype)
            tokens = model.generate(**inputs, max_new_tokens=512, do_sample=False)
            return processor.batch_decode(tokens[:, inputs.input_ids.shape[1]:], skip_special_tokens=True)[0]
    return transcribe


def make_paced_replay(processor, model, device, dtype):
    import numpy as np
    from transformers import TextStreamer

    def replay(audio, _path):
        started = time.monotonic()
        first_text = None

        class MeasuredStreamer(TextStreamer):
            def on_finalized_text(self, text, stream_end=False):
                nonlocal first_text
                if first_text is None and text.strip():
                    first_text = time.monotonic() - started

        def chunk(start, end, first=False):
            # Expose audio to the model only once its samples have arrived.
            # Model-required trailing silence is available immediately at EOF.
            time.sleep(max(0, started + min(end, len(audio)) / RATE - time.monotonic()))
            samples = audio[start:end]
            if len(samples) < end - start:
                samples = np.pad(samples, (0, end - start - len(samples)))
            return processor(samples, sampling_rate=RATE, is_streaming=True,
                             is_first_audio_chunk=first, return_tensors='pt').to(device, dtype=dtype)

        initial = chunk(0, processor.num_samples_first_audio_chunk, first=True)
        extractor = processor.feature_extractor
        padded_end = len(audio) + processor.num_right_pad_tokens * processor.raw_audio_length_per_tok

        def features():
            yield initial.input_features
            frame = processor.num_mel_frames_first_audio_chunk
            while True:
                start = frame * extractor.hop_length - extractor.win_length // 2
                end = start + processor.num_samples_per_audio_chunk
                if end > padded_end:
                    return
                yield chunk(start, end).input_features
                frame += processor.audio_length_per_tok

        tokens = model.generate(input_ids=initial.input_ids, input_features=features(),
                                num_delay_tokens=initial.num_delay_tokens,
                                max_new_tokens=1024, do_sample=False,
                                streamer=MeasuredStreamer(processor.tokenizer, skip_prompt=True,
                                                          skip_special_tokens=True))
        text = processor.batch_decode(tokens, skip_special_tokens=True)[0]
        done = time.monotonic() - started
        if done < len(audio) / RATE:
            raise RuntimeError('Streaming vor dem Ende der Audiozufuhr beendet.')
        return text, {'first_text_s': first_text, 'finish_after_audio_s': done - len(audio) / RATE}

    return replay


def make_whisper(directory):
    from app.pipeline import transcribe as whisper

    def transcribe(x, _path):
        return ' '.join(s['text'] for s in whisper(x, model_name=str(directory), language='de')['segments'])

    return transcribe


def run(name, directory, paced=False):
    import asr_benchmark as bench
    root = Path('/data').resolve()
    manifest = json.loads((root / 'manifest.json').read_text())
    if not manifest or len({row['id'] for row in manifest}) != len(manifest):
        raise ValueError('Das Manifest muss Clips mit eindeutigen IDs enthalten.')
    if not directory.is_dir():
        raise RuntimeError(f'Modell fehlt: erst den Download für {name} starten.')
    cpu = name in CPU_MODELS or os.environ.get('BENCH_CPU') == '1'
    metrics = {}
    stop = threading.Event()
    sampler = None
    device = os.environ.get('BENCH_DEVICE', '0')
    if not cpu:
        metrics['gpu_free_before_mib'] = metrics['gpu_min_free_mib'] = gpu_free(device)

        def sample_gpu():
            while not stop.wait(.25):
                try:
                    metrics['gpu_min_free_mib'] = min(metrics['gpu_min_free_mib'], gpu_free(device))
                except (OSError, subprocess.SubprocessError, ValueError):
                    return
        sampler = threading.Thread(target=sample_gpu, daemon=True)
        sampler.start()
    try:
        run_measured(name, directory, root, manifest, cpu, device, metrics, bench, paced)
    finally:
        stop.set()
        if sampler is not None:
            sampler.join(timeout=5)


def run_measured(name, directory, root, manifest, cpu, device, metrics, bench, paced=False):
    torch = None
    started = time.perf_counter()
    if name in {'parakeet', 'cohere'}:
        transcribe = make_onnx(name, directory)
    elif name == 'granite-ctc':
        import torch as cpu_torch
        cpu_torch.set_num_threads(int(os.environ.get('BENCH_THREADS', '6')))
        transcribe = make_granite(name, directory, cpu_torch, 'cpu')
    elif name == 'whisper':
        if not cpu and metrics['gpu_free_before_mib'] < 7168:
            raise RuntimeError('Zu wenig VRAM für Whisper mit Reserve')
        transcribe = make_whisper(directory)
    elif cpu:
        import torch as cpu_torch
        cpu_torch.set_num_threads(int(os.environ.get('BENCH_THREADS', '6')))
        cpu_torch.set_num_interop_threads(1)
        transcribe = make_gpu(name, directory, cpu_torch, 'cpu')
    else:
        torch, device, cap = gpu_setup(name)
        transcribe = make_gpu(name, directory, torch, paced=paced)
        torch.cuda.synchronize()
        if gpu_free(device) < 1024:
            raise RuntimeError('VRAM-Reserve nach dem Laden unterschritten.')
    constructed = time.perf_counter() - started
    rows = []
    for row in manifest:
        path = (root / row['audio']).resolve(strict=True)
        if not path.is_relative_to(root):
            raise ValueError('Audio muss im Benchmark-Eingabeordner liegen.')
        x, seconds = read_wav(path)
        reference = bench.words(row['reference'])
        if not reference:
            raise ValueError(f'Fehlender Referenztext: {row["id"]}')
        if not rows:
            transcribe(x, path)
            if torch:
                torch.cuda.synchronize()
            ready_time = time.perf_counter() - started
        if not cpu and gpu_free(device) < 1024:
            raise RuntimeError('VRAM-Reserve vor der Inferenz unterschritten.')
        started = time.perf_counter()
        text = transcribe(x, path)
        timing = {}
        if paced:
            text, timing = text
        if torch:
            torch.cuda.synchronize()
        elapsed = time.perf_counter() - started
        if not cpu and gpu_free(device) < 1024:
            raise RuntimeError('VRAM-Reserve nach der Inferenz unterschritten.')
        rows.append(dict(id=row['id'], suite=row['suite'], errors=bench.distance(reference, bench.words(text)),
                         words=len(reference), audio_s=seconds, wall_s=elapsed, **timing))
    model, revision = ('Whisper large-v3', 'local') if name == 'whisper' else MODELS[name][:2]
    precision = ('int8' if cpu else 'float16') if name == 'whisper' else CPU_MODELS.get(name, 'fp32' if cpu else 'bf16')
    usage = resource.getrusage(resource.RUSAGE_SELF)
    summary = dict(model=model, revision=revision, precision=precision, device='cpu' if cpu else 'gpu',
                   setup_s=constructed, ready_after_warmup_s=ready_time,
                   peak_process_ram_mib=usage.ru_maxrss / 1024, process_cpu_s=usage.ru_utime + usage.ru_stime,
                   suites=bench.summarize(rows), clips=rows, **metrics)
    if not cpu:
        summary['gpu_peak_extra_mib'] = max(0, metrics['gpu_free_before_mib'] - metrics['gpu_min_free_mib'])
    if torch:
        summary['torch_allocator_limit_mib'] = cap
        summary['torch_peak_reserved_mib'] = torch.cuda.max_memory_reserved() / MIB
    if cpu:
        summary['cpu_threads'] = int(os.environ.get('BENCH_THREADS', '6'))
    suffix = '-cpu' if cpu and name not in CPU_MODELS else ''
    if paced:
        summary['mode'] = 'realtime-paced'
        suffix = '-live'
    output = Path('/results') / f'{name}{suffix}.json'
    temp = output.with_suffix('.tmp')
    temp.write_text(json.dumps(summary, indent=2) + '\n')
    temp.replace(output)
    print(json.dumps(summary['suites'], indent=2))


def download_cohere(directory):
    if all((directory / f).is_file() for f in COHERE_FILES):
        return
    directory.parent.mkdir(parents=True, exist_ok=True)
    url = 'https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/' + COHERE_ARCHIVE + '.tar.bz2'
    with tempfile.TemporaryDirectory(dir=directory.parent) as tmp:
        archive = Path(tmp) / 'archive.tar.bz2'
        sha = hashlib.sha256()
        with urllib.request.urlopen(url, timeout=60) as response, archive.open('wb') as out:
            while chunk := response.read(4 * MIB):
                sha.update(chunk)
                out.write(chunk)
        if sha.hexdigest() != COHERE_SHA:
            raise ValueError('Unerwartete Prüfsumme für Cohere-Archiv')
        ready = Path(tmp) / 'model'
        ready.mkdir()
        with tarfile.open(archive, 'r|bz2') as tar:
            for member in tar:
                path = Path(member.name)
                if member.isfile() and path.parts[:-1] == (COHERE_ARCHIVE,) and path.name in COHERE_FILES:
                    with tar.extractfile(member) as src, (ready / path.name).open('xb') as target:
                        shutil.copyfileobj(src, target)
        if not all((ready / f).is_file() for f in COHERE_FILES):
            raise ValueError('Cohere-Archiv unvollständig')
        ready.rename(directory)


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('action', choices=('download', 'run', 'stream'))
    p.add_argument('model', choices=(*MODELS, 'whisper'))
    args = p.parse_args()
    if args.action == 'stream' and args.model != 'voxtral-realtime-native':
        p.error('Paced replay requires voxtral-realtime-native.')
    if args.model == 'whisper':
        if args.action != 'run':
            p.error('Whisper uses the existing local STT model directory.')
        run('whisper', Path('/whisper/whisper-large-v3'))
        raise SystemExit
    repo, revision, files = MODELS[args.model]
    directory = Path('/models') / args.model / revision
    if args.action == 'download' and args.model == 'cohere':
        download_cohere(directory)
    elif args.action == 'download':
        from huggingface_hub import snapshot_download
        snapshot_download(repo, revision=revision, allow_patterns=files, local_dir=directory, token=False)
    elif args.model == 'voxtral-realtime':
        p.error('Use compose.voxtral-realtime.yml for the streaming benchmark.')
    else:
        run(args.model, directory, paced=args.action == 'stream')
