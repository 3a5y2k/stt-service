"""Speaker profiles, matching and stateful WebSocket transcription."""

import asyncio
from contextlib import asynccontextmanager
import io
import logging
import subprocess
import tempfile
import time
import uuid
import wave
from pathlib import Path

import numpy as np
import pandas as pd
import torch
import whisperx
from fastapi import APIRouter, File, Form, HTTPException, Query, UploadFile, WebSocket
from fastapi.responses import Response
from pydantic import BaseModel, StringConstraints
from typing import Annotated

from app import jobs as jobs_mod, pipeline
from app.api_auth import authorized
from app.queue import run_in_queue, run_live_in_queue
from app.nemotron_diarize import NemotronStream
from app.speaker_profiles import RATE, VERSION, db, embed, embedding_windows, enroll, rank

router = APIRouter()
log = logging.getLogger(__name__)
stream_slot = asyncio.Semaphore(1)
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]


class Profile(BaseModel):
    display_name: Name


class Assignment(BaseModel):
    person_id: str


@router.post('/v1/speakers', status_code=201)
def create_profile(body: Profile):
    pid = uuid.uuid4().hex
    with db() as conn:
        conn.execute('INSERT INTO profiles VALUES (?,?)', (pid, body.display_name))
    return {'person_id': pid, 'display_name': body.display_name}


@router.get('/v1/speakers')
def list_profiles():
    with db() as conn:
        return [dict(r) for r in conn.execute('''
            SELECT p.id AS person_id,p.name AS display_name,count(s.id) AS sample_count
            FROM profiles p LEFT JOIN samples s ON s.person_id=p.id GROUP BY p.id ORDER BY p.name,p.id
        ''')]


@router.delete('/v1/speakers/{person_id}', status_code=204)
def delete_profile(person_id: str):
    with db() as conn:
        if not conn.execute('DELETE FROM profiles WHERE id=?', (person_id,)).rowcount:
            raise HTTPException(404, 'Profil nicht vorhanden')


@router.get('/v1/speakers/{person_id}/samples')
def list_samples(person_id: str):
    with db() as conn:
        if not conn.execute('SELECT 1 FROM profiles WHERE id=?', (person_id,)).fetchone():
            raise HTTPException(404, 'Profil nicht vorhanden')
        return [dict(r) for r in conn.execute('SELECT id AS sample_id,seconds,model FROM samples WHERE person_id=?', (person_id,))]


@router.delete('/v1/speakers/{person_id}/samples/{sample_id}', status_code=204)
def delete_sample(person_id: str, sample_id: str):
    with db() as conn:
        if not conn.execute('DELETE FROM samples WHERE id=? AND person_id=?', (sample_id, person_id)).rowcount:
            raise HTTPException(404, 'Probe nicht vorhanden')


@router.get('/v1/speakers/{person_id}/samples/{sample_id}/audio')
def sample_audio(person_id: str, sample_id: str):
    with db() as conn:
        row = conn.execute('SELECT pcm FROM samples WHERE person_id=? AND id=?', (person_id, sample_id)).fetchone()
    if row is None:
        raise HTTPException(404, 'Probe nicht vorhanden')
    buf = io.BytesIO()
    with wave.open(buf, 'wb') as w:
        w.setparams((1, 2, RATE, 0, 'NONE', 'not compressed'))
        w.writeframes(row['pcm'])
    return Response(buf.getvalue(), media_type='audio/wav', headers={'Cache-Control': 'no-store'})


def decode_sample(path, start, seconds):
    # Input protocols limited to the local uploaded file; never fetch media URLs.
    args = ['ffmpeg', '-nostdin', '-v', 'error', '-protocol_whitelist', 'file', '-ss', str(start),
            '-i', str(path), '-t', str(seconds), '-map', '0:a:0', '-ac', '1', '-ar', str(RATE), '-f', 's16le', '-']
    result = subprocess.run(args, capture_output=True, check=True, timeout=20)
    return np.frombuffer(result.stdout, dtype='<i2').astype(np.float32) / 32768


async def uploaded_clip(file, start, duration):
    with tempfile.TemporaryDirectory(prefix='speaker-clip-') as tmp:
        path = Path(tmp) / 'upload'
        size = 0
        with path.open('wb') as f:
            while chunk := await file.read(1024 * 1024):
                size += len(chunk)
                if size > 32 * 1024 * 1024:
                    raise HTTPException(413, 'Datei zu groß; bitte einen Ausschnitt hochladen')
                f.write(chunk)
        try:
            return await asyncio.to_thread(decode_sample, path, start, duration)
        except subprocess.SubprocessError as exc:
            raise HTTPException(422, 'Keine verwertbare Audiospur') from exc


def check_voice(samples):
    if len(samples) < RATE * 2:
        return 'insufficient_audio'
    turns = pipeline.load_diarize_pipeline().turns(samples)
    active = {}
    for a, b, label in turns:
        active[label] = active.get(label, 0) + max(0, min(b, len(samples) / RATE) - a)
    if not active or max(active.values()) < 2:
        return 'insufficient_audio'
    # Ignore brief glitches, but reject another voice or meaningful overlap.
    if sum(value >= .25 for value in active.values()) > 1 or any(
        min(b, y) - max(a, x) >= .12 for i, (a, b, k) in enumerate(turns)
        for x, y, other in turns[i + 1:] if k != other
    ):
        return 'multiple_speakers'
    return None


def identify(samples):
    issue = check_voice(samples)
    if issue:
        return {'status': issue, 'candidates': []}
    vector = embed(samples)
    if vector is None:
        return {'status': 'insufficient_audio', 'candidates': []}
    return rank(['clip'], {'clip': [vector]})['clip']


@router.post('/v1/speaker-matches')
async def match_clip(file: UploadFile = File(...), start: float = Form(0, ge=0, le=7200),
                     duration: float | None = Form(None, ge=2, le=10)):
    samples = await uploaded_clip(file, start, duration if duration is not None else 10.2)
    if len(samples) > 10 * RATE:
        raise HTTPException(422, 'Für den Abgleich einen Ausschnitt von höchstens 10 Sekunden angeben')
    result = await run_in_queue(identify, samples)
    return {**result, 'model': VERSION, 'score_type': 'cosine_similarity', 'calibrated': False}


async def interval_audio(file, duration):
    # The caller submits only the cut audio, starting at sample zero.
    samples = await uploaded_clip(file, 0, duration)
    if len(samples) < max(2, duration - .05) * RATE:
        raise HTTPException(422, 'Das Zeitintervall reicht über das Ende der Aufnahme hinaus')
    return samples


def identify_interval(samples, start, turns=None):
    if turns is None:
        turns = pipeline.load_diarize_pipeline().turns(samples)
        offset = 0
    else:
        offset = start
    length = len(samples) / RATE
    clipped = [(max(0, a - offset), min(length, b - offset), label) for a, b, label in turns
               if label and min(length, b - offset) > max(0, a - offset)]
    matches = rank([label for _, _, label in clipped], embedding_windows(samples, clipped))
    for label, result in matches.items():
        result['segments'] = [{'start': round(a + start, 3), 'end': round(b + start, 3)}
                              for a, b, speaker in clipped if speaker == label]
    return {'speaker_matches': matches, 'model': VERSION, 'score_type': 'cosine_similarity', 'calibrated': False}


@router.post('/v1/speaker-matches/interval')
async def match_interval(file: UploadFile = File(...), start: float = Form(0, ge=0, le=7200),
                         duration: float = Form(..., ge=2, le=60)):
    if start + duration > 7200.001:
        raise HTTPException(422, 'Zeitintervall liegt außerhalb des zulässigen Bereichs')
    samples = await interval_audio(file, duration)
    return await run_in_queue(identify_interval, samples, start)


@router.get('/v1/speaker-matches/interval')
def interval_capabilities():
    return {'job_match_interval': True}


def enroll_checked(person_id, samples, sample_id):
    issue = check_voice(samples)
    if issue:
        raise HTTPException(422, 'Mehrere Stimmen erkannt' if issue == 'multiple_speakers' else 'Zu wenig verwertbare Sprache')
    try:
        return enroll(person_id, samples, sample_id)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


async def save_sample(person_id, file, start, duration, confirmed, sample_id=None):
    if not confirmed:
        raise HTTPException(422, 'Freigabe einer sauberen Einsprecherprobe erforderlich (confirmed=true)')
    samples = await uploaded_clip(file, start, duration)
    saved = await run_in_queue(enroll_checked, person_id, samples, sample_id)
    if saved is None:
        raise HTTPException(404, 'Profil oder Probe nicht vorhanden')
    return {'sample_id': saved, 'model': VERSION, 'seconds': len(samples) / RATE}


@router.post('/v1/speakers/{person_id}/samples', status_code=201)
async def add_sample(person_id: str, file: UploadFile = File(...), start: float = Form(0, ge=0, le=7200),
                     duration: float = Form(12, ge=2, le=12), confirmed: bool = Form(False)):
    return await save_sample(person_id, file, start, duration, confirmed)


@router.put('/v1/speakers/{person_id}/samples/{sample_id}')
async def replace_sample(person_id: str, sample_id: str, file: UploadFile = File(...),
                         start: float = Form(0, ge=0, le=7200), duration: float = Form(12, ge=2, le=12),
                         confirmed: bool = Form(False)):
    return await save_sample(person_id, file, start, duration, confirmed, sample_id)


@router.get('/jobs/{job_id}/speaker-turns')
def job_turns(job_id: str):
    job, _, _ = job_labels(job_id)
    return {'turns': job.load_result()['result'].get('_speaker_turns')}


def job_labels(job_id):
    from app.main import get_jobs
    try:
        job = get_jobs().store.get(job_id)
        if job.status != jobs_mod.DONE:
            raise HTTPException(409, 'Ergebnis noch nicht verfügbar')
        result = job.load_result()['result']
    except (jobs_mod.JobNotFound, OSError):
        raise HTTPException(404, 'Job nicht vorhanden') from None
    labels = {s['speaker'] for s in result.get('segments', []) if s.get('speaker')}
    return job, labels, result.get('_profile_vectors', {})


@router.get('/jobs/{job_id}/speaker-matches')
def job_matches(job_id: str):
    job, labels, vectors = job_labels(job_id)
    with db() as conn:
        conn.execute('DELETE FROM assignments WHERE expires_at < ?', (time.time(),))
        assignments = {r['label']: {'person_id': r['id'], 'display_name': r['name']} for r in conn.execute(
            'SELECT a.label,p.id,p.name FROM assignments a JOIN profiles p ON p.id=a.person_id WHERE a.job_id=?', (job_id,))}
    return {'job_id': job_id, 'speaker_matches': rank(labels, vectors) if job.params.get('match_speakers') else None,
            'match_interval': job.params.get('match_interval'),
            'confirmed_assignments': assignments}


@router.post('/jobs/{job_id}/speaker-matches/interval')
async def match_job_interval(job_id: str, file: UploadFile = File(...), start: float = Form(..., ge=0, le=7200),
                             duration: float = Form(..., ge=2, le=60)):
    data = job_turns(job_id)
    if data['turns'] is None:
        raise HTTPException(409, 'Für diesen Auftrag sind keine Sprechersegmente verfügbar')
    if start + duration > 7200.001:
        raise HTTPException(422, 'Zeitintervall liegt außerhalb des zulässigen Bereichs')
    samples = await interval_audio(file, duration)
    return await run_in_queue(identify_interval, samples, start, data['turns'])


@router.put('/jobs/{job_id}/speakers/{label}')
def assign_profile(job_id: str, label: str, body: Assignment):
    job, labels, _ = job_labels(job_id)
    if label not in labels:
        raise HTTPException(404, 'Label nicht vorhanden')
    with db() as conn:
        if not conn.execute('SELECT 1 FROM profiles WHERE id=?', (body.person_id,)).fetchone():
            raise HTTPException(404, 'Profil nicht vorhanden')
        conn.execute('INSERT OR REPLACE INTO assignments VALUES (?,?,?,?)',
                     (job_id, label, body.person_id, job.expires_at()))
    return {'speaker_label': label, 'person_id': body.person_id}


def live_block(pcm, turns, language, hotwords):
    x = np.frombuffer(pcm, dtype='<i2').astype(np.float32) / 32768
    if len(x) < RATE // 4 or np.sqrt(np.mean(x ** 2)) < .001:
        return []
    result = pipeline.align(x, pipeline.transcribe(x, language=language, hotwords=hotwords))
    if turns:
        df = pd.DataFrame(turns, columns=['start', 'end', 'speaker'])
        result = whisperx.assign_word_speakers(df, result, fill_nearest=False)
    from app.qwen3_backend import resegment_by_speaker
    return resegment_by_speaker(result).get('segments', [])


@router.websocket('/v1/transcription-streams/live')
async def live(ws: WebSocket, seconds: int = Query(6, ge=3, le=8),
               language: str = Query('de', pattern='^(de|en)$'), hotwords: str = Query('', max_length=300)):
    if not authorized(ws.headers.get('authorization')):
        await ws.close(code=1008, reason='API token required')
        return
    host = ws.headers.get('host', '')
    if ws.headers.get('origin') not in (None, 'http://' + host, 'https://' + host):
        await ws.close(code=1008)
        return
    await ws.accept()
    if stream_slot.locked():
        await ws.send_json({'type': 'stream.error', 'code': 'busy'})
        await ws.close(code=1013)
        return
    async with stream_slot:
        await ws.send_json({'type': 'stream.ready', 'stream_id': uuid.uuid4().hex,
                            'format': 'pcm_s16le', 'sample_rate': RATE, 'channels': 1, 'chunk_seconds': seconds})
        buf = bytearray()
        offset, counter, received = 0.0, 0, 0
        state = None
        logits = None
        hop = RATE // 100  # Nemotron's output frame advances by 10 ms.
        limit = seconds * RATE * 2
        try:
            end = False
            while not end:
                packet = await asyncio.wait_for(ws.receive(), 30)
                if packet['type'] == 'websocket.disconnect':
                    return
                data = packet.get('bytes')
                if data is not None and 0 < len(data) <= limit and len(data) % 2 == 0:
                    received += len(data)
                    buf.extend(data)
                elif packet.get('text') == 'end':
                    end = True
                else:
                    await ws.send_json({'type': 'stream.error', 'code': 'invalid_pcm'})
                    await ws.close(code=1003)
                    return
                if received > 1800 * RATE * 2:
                    await ws.send_json({'type': 'stream.error', 'code': 'session_limit'})
                    await ws.close(code=1008)
                    return
                if state is None and data:
                    state = NemotronStream(await run_live_in_queue(pipeline.load_diarize_pipeline))
                if state is not None and (end or len(state.pending) + len(data) >= 2 * state.chunk_samples):
                    chunks = await run_live_in_queue(state.push, data or b'', end)
                    if chunks:
                        logits = torch.cat(chunks if logits is None else [logits, *chunks], dim=1)
                elif state is not None:
                    state.pending.extend(data)
                while buf and (end or (len(buf) >= limit and logits is not None and logits.shape[1] * 2 * hop >= limit)):
                    pcm = bytes(buf[:limit]); del buf[:limit]
                    block_seconds = len(pcm) / (2 * RATE)
                    frames = (len(pcm) + 2 * hop - 1) // (2 * hop)
                    turns = []
                    if logits is not None and logits.shape[1]:
                        turns = [(a, min(b, block_seconds), label) for a, b, label in state.turns(logits[:, :frames])
                                 if a < block_seconds]
                        logits = logits[:, frames:].clone()
                    segments = await run_live_in_queue(live_block, pcm, turns, language, hotwords or None)
                    for segment in segments:
                        counter += 1
                        await ws.send_json({'type': 'segment.final', 'segment_id': counter,
                                            'start': round(offset + segment['start'], 3),
                                            'end': round(offset + segment['end'], 3),
                                            'speaker_label': segment.get('speaker'),
                                            'text': segment['text'].strip()})
                    offset += block_seconds
                    await ws.send_json({'type': 'chunk.processed', 'audio_seconds': round(offset, 3)})
            await ws.send_json({'type': 'stream.completed', 'audio_seconds': round(offset, 3)})
            await ws.close()
        except asyncio.TimeoutError:
            await ws.close(code=1008, reason='audio timeout')
        except Exception:
            log.exception('Live session failed')
            await ws.close(code=1011)
