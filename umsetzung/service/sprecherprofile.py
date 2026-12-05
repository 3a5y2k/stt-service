"""Local, explicitly enrolled voice profiles; scores never assign identities."""

import contextlib
import functools
import json
import os
import sqlite3
import uuid
from collections import Counter, defaultdict
from math import ceil

import numpy as np
import torch
from pyannote.audio import Inference, Model

RATE = 16000
VERSION = "pyannote-community-1-wespeaker@3533c8c"
DB_PATH = os.getenv("SPEAKER_DB_PATH", "/profiles/speakers.sqlite3")


@contextlib.contextmanager
def db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("PRAGMA secure_delete=ON")
        conn.executescript("""
        CREATE TABLE IF NOT EXISTS profiles (id TEXT PRIMARY KEY, name TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS samples (
            id TEXT PRIMARY KEY, person_id TEXT NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
            seconds REAL NOT NULL, model TEXT NOT NULL, vector TEXT NOT NULL, pcm BLOB NOT NULL
        );
        CREATE TABLE IF NOT EXISTS assignments (
            job_id TEXT NOT NULL, label TEXT NOT NULL,
            person_id TEXT NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
            expires_at REAL NOT NULL, PRIMARY KEY (job_id, label)
        );
        """)
        with conn:
            yield conn
    finally:
        conn.close()


@functools.lru_cache(maxsize=1)
def extractor():
    model = Model.from_pretrained('/models/community-1/embedding/pytorch_model.bin', token=False)
    return Inference(model, window='whole', device=torch.device('cpu'))


def unit(vector):
    vector = np.asarray(vector, dtype=np.float32)
    norm = np.linalg.norm(vector)
    return vector / norm if np.isfinite(norm) and norm > 0 else None


def embed(samples):
    if len(samples) < RATE * 2 or np.sqrt(np.mean(samples ** 2)) < .001:
        return None
    # Cap the individual inference window, keeping CPU and RAM bounded.
    with torch.inference_mode():
        raw = extractor()({'waveform': torch.from_numpy(samples[:RATE * 12].copy())[None, :],
                           'sample_rate': RATE})
    return unit(np.asarray(raw).reshape(-1))


def clean_spans(turns, lo, hi):
    """Merge same-speaker overlaps and exclude cross-speaker overlaps."""
    events = defaultdict(Counter)
    for a, b, label in turns:
        a, b = max(lo, a), min(hi, b)
        if a < b:
            events[a][label] += 1
            events[b][label] -= 1
    active = Counter()
    spans = defaultdict(list)
    previous = lo
    for t, changes in sorted(events.items()):
        if previous < t and len(active) == 1:
            label = next(iter(active))
            group = spans[label]
            if group and group[-1][1] == previous:
                group[-1] = (group[-1][0], t)
            else:
                group.append((previous, t))
        active.update(changes)
        for label in changes:
            if not active[label]:
                del active[label]
        previous = t
    return spans


def embedding_windows(audio, turns, interval=None):
    """Collect up to three usable windows from distinct speech spans first."""
    lo, hi = interval if interval is not None else (0, len(audio) / RATE)
    grouped = clean_spans(turns, max(0, lo), min(hi, len(audio) / RATE))
    output = {}
    for label, spans in grouped.items():
        if not label:
            continue
        groups = []
        for a, b in sorted(spans, key=lambda span: span[1] - span[0], reverse=True)[:12]:
            start, end = ceil((a + .05) * RATE), int((b - .05) * RATE)
            if end - start < 2 * RATE:
                continue
            count = ceil((end - start) / (8 * RATE))
            edges = [start + (end - start) * i // count for i in range(count + 1)]
            groups.append(iter(zip(edges, edges[1:])))
        vectors = []
        attempts = 0
        while groups and len(vectors) < 3 and attempts < 12:
            group = groups.pop(0)
            span = next(group, None)
            if span is None:
                continue
            groups.append(group)
            a, b = span
            attempts += 1
            x = embed(audio[a:b])
            if x is not None:
                vectors.append(x)
        if vectors:
            output[label] = np.stack(vectors).tolist()
    return output


def enroll(person_id, samples, sample_id=None):
    vector = embed(samples)
    if vector is None:
        raise ValueError('at least two seconds of usable single-speaker audio required')
    with db() as conn:
        if not conn.execute('SELECT 1 FROM profiles WHERE id=?', (person_id,)).fetchone():
            return None
        pcm = np.clip(samples * 32768, -32768, 32767).astype('<i2').tobytes()
        values = (len(samples) / RATE, VERSION, json.dumps(vector.tolist()), pcm)
        if sample_id is not None:
            if not conn.execute('UPDATE samples SET seconds=?,model=?,vector=?,pcm=? WHERE id=? AND person_id=?',
                                (*values, sample_id, person_id)).rowcount:
                return None
        else:
            if conn.execute('SELECT count(*) FROM samples WHERE person_id=?', (person_id,)).fetchone()[0] >= 20:
                raise ValueError('maximum of 20 samples per profile')
            sample_id = uuid.uuid4().hex
            conn.execute('INSERT INTO samples VALUES (?,?,?,?,?,?)', (sample_id, person_id, *values))
    return sample_id


def stored_profiles():
    profiles = {}
    with db() as conn:
        for r in conn.execute('SELECT p.id,p.name,s.vector FROM profiles p JOIN samples s ON p.id=s.person_id WHERE s.model=?', (VERSION,)):
            profiles.setdefault((r['id'], r['name']), []).append(json.loads(r['vector']))
    return profiles


def rank(labels, vectors):
    profiles = stored_profiles()
    result = {}
    for label in sorted(set(labels)):
        query = vectors.get(label)
        scores = []
        if query:
            for (person_id, name), refs in profiles.items():
                comparisons = np.asarray(query) @ np.asarray(refs).T
                # Average the strongest two references and all query windows.
                best = np.sort(comparisons, axis=1)[:, -2:]
                scores.append(dict(person_id=person_id, display_name=name,
                                   similarity_score=round(float(np.clip(best.mean(), -1, 1)), 4)))
        scores.sort(key=lambda e: (-e['similarity_score'], e['person_id']))
        result[label] = {'status': 'unverified' if scores else ('no_profiles' if not profiles else 'insufficient_audio'),
                         'candidates': scores[:3]}
    return result
