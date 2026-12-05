"""Score German ASR output against a local JSON manifest of WAVs and references."""

import argparse
from collections import defaultdict
import json
from pathlib import Path
import re
import time
import unicodedata
import urllib.parse
import urllib.request
import uuid
import wave


def words(text):
    # Keep digits, umlauts and ß; don't equate number words with digits.
    return re.findall(r'[^\W_]+', unicodedata.normalize('NFC', text).lower())


def distance(reference, actual):
    previous = list(range(len(actual) + 1))
    for i, token in enumerate(reference, 1):
        row = [i]
        for j, other in enumerate(actual, 1):
            row.append(min(row[-1] + 1, previous[j] + 1, previous[j - 1] + (token != other)))
        previous = row
    return previous[-1]


def transcribe(base, model, path):
    boundary = uuid.uuid4().hex
    prefix = ''.join(f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'
                     for k, v in {'model': model, 'language': 'de'}.items())
    prefix += f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="clip.wav"\r\nContent-Type: audio/wav\r\n\r\n'
    body = prefix.encode() + path.read_bytes() + f'\r\n--{boundary}--\r\n'.encode()
    request = urllib.request.Request(base.rstrip('/') + '/audio/transcriptions', body,
                                     {'Content-Type': f'multipart/form-data; boundary={boundary}'})
    started = time.perf_counter()
    with urllib.request.urlopen(request, timeout=180) as response:
        text = json.load(response)['text']
    return text, time.perf_counter() - started


def summarize(results):
    bins = defaultdict(list)
    for item in results:
        bins[item['suite']].append(item)
    return {suite: {
        'clips': len(rows),
        'wer': sum(row['errors'] for row in rows) / sum(row['words'] for row in rows),
        'rtf': sum(row['wall_s'] for row in rows) / sum(row['audio_s'] for row in rows),
    } for suite, rows in bins.items()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('manifest', type=Path, help='JSON list of {id, suite, audio, reference} rows')
    parser.add_argument('output', type=Path)
    parser.add_argument('--base', default='http://127.0.0.1:9010/v1')
    parser.add_argument('--model', default='whisper-1')
    parser.add_argument('--predictions', type=Path, help='Offline runner output: {id: {text, wall_s}}')
    args = parser.parse_args()
    if not args.predictions and urllib.parse.urlparse(args.base).hostname not in {'localhost', '127.0.0.1', '::1'}:
        parser.error('Only loopback APIs are allowed for local recordings')
    manifest = json.loads(args.manifest.read_text())
    if not manifest or len({item['id'] for item in manifest}) != len(manifest):
        parser.error('Manifest must include clips with unique IDs')
    predictions = json.loads(args.predictions.read_text()) if args.predictions else None
    results = []
    for item in manifest:
        path = args.manifest.parent / item['audio']
        reference = words(item['reference'])
        if not reference:
            raise ValueError(f'Missing transcription reference: {item["id"]}')
        with wave.open(str(path), 'rb') as wav:
            audio_s = wav.getnframes() / wav.getframerate()
        if predictions is None:
            if not results:
                transcribe(args.base, args.model, path)  # warm-up, excluded from timing
            text, wall = transcribe(args.base, args.model, path)
        else:
            prediction = predictions[item['id']]
            text, wall = prediction['text'], prediction['wall_s']
        results.append(dict(id=item['id'], suite=item['suite'], errors=distance(reference, words(text)),
                            words=len(reference), audio_s=audio_s, wall_s=wall))
    summary = summarize(results)
    args.output.write_text(json.dumps({'model': args.model, 'suites': summary, 'clips': results}, indent=2) + '\n')
    print(json.dumps(summary, indent=2))


if __name__ == '__main__':
    main()
