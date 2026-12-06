"""Render aggregate benchmark metrics without exposing audio or transcripts."""

import argparse
import json
from pathlib import Path
import statistics


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('results', type=Path)
    args = parser.parse_args()
    print('| Lauf | Interview-WER | Sprecherabschnitte-WER | Zeit | RAM max. | VRAM zusätzlich max. |')
    print('|---|---:|---:|---:|---:|---:|')
    for path in sorted(args.results.glob('*.json')):
        result = json.loads(path.read_text())
        if result.get('mode') == 'realtime-paced':
            continue
        suites = result['suites']

        def wer(suite):
            return f'{suites[suite]["wer"]:.2%}' if suite in suites else '–'

        wall = sum(float(item['wall_s']) for item in result['clips'])
        ram = result.get('peak_process_ram_mib')
        gpu = result.get('gpu_peak_extra_mib')
        ram = f'{ram / 1024:.2f} GiB' if ram is not None else '–'
        vram = f'{gpu / 1024:.2f} GiB' if gpu is not None else '–'
        print(f'| {path.stem} | {wer("interview-vtt")} | {wer("sprecherwechsel-vtt")} | {wall:.2f} s | {ram} | {vram} |')

    for path in sorted(args.results.glob('*.json')):
        result = json.loads(path.read_text())
        if result.get('mode') != 'realtime-paced':
            continue
        clips = result['clips']
        first = [clip['first_text_s'] for clip in clips if clip['first_text_s'] is not None]
        first_text = f'{statistics.median(first):.2f} s ({len(first)}/{len(clips)})' if first else '–'
        tail = statistics.median(clip['finish_after_audio_s'] for clip in clips)
        ram = result.get('peak_container_ram_mib', result.get('peak_process_ram_mib'))
        ram_label = 'Container-RAM' if 'peak_container_ram_mib' in result else 'Prozess-RAM'
        gpu = result.get('gpu_peak_extra_mib')
        ram_text = f'{ram / 1024:.2f} GiB' if ram is not None else '–'
        gpu_text = f'{gpu / 1024:.2f} GiB' if gpu is not None else '–'
        wer = sum(clip['errors'] for clip in clips) / sum(clip['words'] for clip in clips)
        suites = []
        for suite, label in [('interview-vtt', 'Interviews'), ('sprecherwechsel-vtt', 'Sprecherabschnitte')]:
            rows = [clip for clip in clips if clip['suite'] == suite]
            words = sum(clip['words'] for clip in rows)
            if words:
                suites.append(f'{label} {sum(clip["errors"] for clip in rows) / words:.2%}')
        by_suite = f' ({", ".join(suites)})' if suites else ''
        print(f'\n{path.stem} (Echtzeit-Zuspielung): WER gesamt {wer:.2%}{by_suite}, '
              f'erster Text median {first_text}, Nachlauf median {tail:.2f} s, '
              f'{ram_label} {ram_text}, VRAM zusätzlich {gpu_text}.')


if __name__ == '__main__':
    main()
