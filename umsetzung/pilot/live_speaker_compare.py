"""Compare live speaker labels against a diarization timeline, not against ground truth."""

import argparse
from collections import Counter, defaultdict
from functools import lru_cache
import json
from pathlib import Path


def compare(reference, live, duration):
    # Sweep all boundaries so overlapping segments are never double counted.
    boundaries = defaultdict(list)
    boundaries[0.0]
    boundaries[duration]
    for source, rows in enumerate((reference, live)):
        for a, b, label in rows:
            a, b = max(0.0, a), min(duration, b)
            if b > a:
                boundaries[a].append((source, label, 1))
                boundaries[b].append((source, label, -1))

    active = [Counter(), Counter()]
    durations = Counter()
    overlaps = defaultdict(Counter)
    last = 0.0
    for point in sorted(boundaries):
        seconds = point - last
        offline, online = active
        if len(offline) > 1:
            durations['offline_multiple_speakers'] += seconds
        elif offline:
            durations['offline_single_speaker'] += seconds
            if not online:
                durations['no_live_segment'] += seconds
            elif len(online) != 1 or None in online:
                durations['live_unassigned_or_ambiguous'] += seconds
            elif seconds:
                overlaps[next(iter(online))][next(iter(offline))] += seconds
        for source, label, delta in boundaries[point]:
            active[source][label] += delta
            if not active[source][label]:
                del active[source][label]
        last = point

    live_labels = sorted(overlaps)
    ref_labels = sorted({label for row in overlaps.values() for label in row})

    @lru_cache(None)
    def match(index, used):
        if index == len(live_labels):
            return 0.0, ()
        label = live_labels[index]
        best, pairs = match(index + 1, used)
        for i, target in enumerate(ref_labels):
            if used & (1 << i) or not overlaps[label][target]:
                continue
            other, tail = match(index + 1, used | (1 << i))
            score = overlaps[label][target] + other
            if score > best:
                best, pairs = score, ((label, target), *tail)
        return best, pairs

    matched, mapping = match(0, 0)
    comparable = sum(sum(row.values()) for row in overlaps.values())
    return {
        'audio_s': duration,
        'duration_s': {key: round(durations[key], 3) for key in (
            'offline_single_speaker', 'offline_multiple_speakers', 'no_live_segment', 'live_unassigned_or_ambiguous')},
        'comparable_s': round(comparable, 3),
        'agreement_s': round(matched, 3),
        'agreement_percent_of_comparable': round(100 * matched / comparable, 2) if comparable else None,
        'label_mapping_live_to_offline': dict(mapping),
        'overlap_s': {label: {key: round(value, 3) for key, value in sorted(row.items())}
                      for label, row in sorted(overlaps.items())},
    }


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('reference', type=Path, help='Offline timeline JSON with [start,end,label] rows')
    cli.add_argument('events', type=Path, help='WebSocket events from live_latency.py')
    args = cli.parse_args()
    events = [json.loads(line) for line in args.events.read_text().splitlines() if line.strip()]
    if not events or events[-1]['type'] != 'stream.completed':
        cli.error('The recorded stream did not complete')
    live = [(e['start'], e['end'], e.get('speaker_label')) for e in events if e['type'] == 'segment.final']
    print(json.dumps(compare(json.loads(args.reference.read_text()), live, events[-1]['audio_seconds']), indent=2))


if __name__ == '__main__':
    main()
